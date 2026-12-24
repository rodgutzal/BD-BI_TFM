"""
Valida los modelos de oferta esperada del asistente de recomendación (fase 1 de docs/DISENO_ML_RECOMENDACION.md).

Para cada categoría objetivo (food_drink y business, las únicas con datos suficientes) entrena, con VALIDACIÓN CRUZADA
ESPACIAL por bloques de ~1 km repetida, el boosting de Poisson, la red MLP y un árbol de decisión, y los compara con
las líneas base (media, solo distancia, solo población, solo densidad urbana y, con contexto, solo edificios). Aplica
las reglas fijadas de antemano (§3.N): un modelo solo se publica si mejora a la mejor línea base con el intervalo de
confianza (bootstrap de bloques, corregido por Bonferroni) por debajo de 0; y el árbol se adopta en lugar del ganador
solo si cumple las DOS condiciones, (a) mejorar él mismo a la mejor línea base y (b) no perder contra el ganador en la
comparación pareada. Sin (a) bastaría con ser indistinguible del ganador para publicar un árbol que no se ha demostrado
mejor que algo trivial.

El resultado agregado se guarda en docs/RESULTADO_ARBOL_CONTRA_RED.json solo cuando la ejecución es la del protocolo en
lo que la herramienta puede comprobar: paquete de entrada verificado, con su contexto y los dos objetivos. Con cualquier
otra entrada no se escribe nada, salvo que se pida con --salida a otro archivo. Para escribir ese archivo, también si su
ruta se pide a mano, hacen falta además que el manifiesto declare rutas solo de ORS, tiempos de viaje y población en todas
las zonas y los parámetros preregistrados; y si el archivo ya existe, --repetir. Si no se cumple algo de esto, la herramienta sale con
error ANTES de entrenar.

Además calcula la BRECHA DE OFERTA fuera de muestra (esperado − observado: cada celda se predice con un modelo que no
vio su bloque) y la contrasta con Foursquare, una fuente independiente:
  - AUC: ¿la oferta esperada distingue las celdas donde Foursquare tiene locales?
  - Artefacto de cartografía: de las celdas con mayor brecha, ¿cuántas tienen más locales en Foursquare que en OSM?
    (si muchas, el supuesto déficit puede ser solo falta de mapeo en OSM).

La entrada es de SOLO LECTURA: abre la base con `immutable=1`. Con el stack apagado.

Uso (desde la raíz del proyecto):
    python tools/validate_location_model.py                       # food_drink y business, 10 repeticiones (~1-2 min)
    python tools/validate_location_model.py --target food_drink --repeats 5
"""

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.locations import LOCATIONS  # noqa: E402
from src.ml import (  # noqa: E402
    business_profiles,
    data_access,
    features,
    grid,
    inputs_bundle,
    models,
    osm_context,
    validation,
)
from src.ml.cell_counts import CellCounts  # noqa: E402

DEFAULT_DB = ROOT / "data" / "mobility.db"
TARGETS = ("food_drink", "business")
RESULTADO_POR_DEFECTO = ROOT / "docs" / "RESULTADO_ARBOL_CONTRA_RED.json"
# Bonferroni sobre los candidatos (§3.N): 98,33 % con tres. El descriptivo del contexto no es candidato y va al 95 %.
NIVEL_IC = 1 - 0.05 / len(models.CANDIDATOS)
NIVEL_DESCRIPTIVO = 0.95
# Parámetros preregistrados (§3.N): son los valores por defecto y los únicos con los que se escribe el resultado oficial.
PARAMETROS_PROTOCOLO = {"repeats": 10, "folds": 5, "boot": 2000, "seed": 0, "k": 50}
# Qué categorías de Foursquare se corresponden con cada objetivo de Overpass (contraste aproximado).
FSQ_MAP = {"food_drink": ("restaurant",), "business": ("retail", "services")}


def prepare(counts: CellCounts, target, zonas: pd.DataFrame, categorias=features.CATEGORIAS):
    """(X, y) sobre las celdas activas: variables SIN el objetivo y conteo real del objetivo en cada celda."""
    X = features.build_features(counts, target, zonas, categorias=categorias)
    y = features.target_counts(counts, target).reindex(X.index).to_numpy()
    return X, y


def fsq_cell_counts(fsq: pd.DataFrame, categorias, index) -> np.ndarray:
    """Locales de Foursquare de esas categorías en cada celda de `index`."""
    sub = fsq[fsq["category"].isin(categorias)]
    filas, cols = grid.cell_index(sub["latitude"].to_numpy(), sub["longitude"].to_numpy())
    matriz = grid.count_grid(filas, cols)
    f, c = validation.positions(index)
    return matriz[f, c]


def comparar_arbol(ev: validation.Evaluation, decision: dict, n_boot: int, seed: int):
    """Criterio de empate preregistrado (§3.N): (comparación pareada árbol − ganador, ¿se adopta el árbol?).

    Se adopta solo si cumple las DOS condiciones: (a) el propio árbol es «mejora» contra la mejor línea base, y (b) no
    pierde contra el ganador. Sin (a), bastaría ser indistinguible del ganador para publicar un árbol que no se ha
    demostrado mejor que algo trivial. La pareada se calcula aunque falle (a), porque es lo que dice cuánto cuesta la
    legibilidad. Es None sin ganador (no hay contra quién) y cuando gana el propio árbol."""
    ganador = decision["ganador"]
    supera_base = decision["comparaciones"]["arbol"]["veredicto"] == "mejora"
    if ganador is None or ganador == "arbol":
        return None, ganador == "arbol"
    pareada = validation.compare_models(ev, "arbol", ganador, n_boot, seed, NIVEL_IC)
    return pareada, supera_base and pareada["veredicto"] != "peor"


def run_target(
    clave: str,
    counts: CellCounts,
    zonas: pd.DataFrame,
    fsq: pd.DataFrame,
    repeats: int,
    n_folds: int,
    n_boot: int,
    seed: int,
    k_top: int,
    progress=None,
    con_contexto: bool = False,
) -> dict:
    """Valida un objetivo y devuelve todo lo que luego se imprime (y se puede probar).

    `con_contexto`: `counts` incluye el contexto de la fase 1b. Entonces las variables añaden edificios, alojamiento,
    transporte e industria, se suma la línea base `solo_edificios` y se evalúa `boosting_poi` (sin contexto) para medir
    si el contexto aporta algo."""
    perfil = business_profiles.get_default_profile(clave)
    objetivo = list(perfil.competencia_directa)
    categorias = features.CATEGORIAS + osm_context.CONTEXTO if con_contexto else features.CATEGORIAS
    nombres = models.TODOS + models.OPCIONALES if con_contexto else models.TODOS
    baselines = models.BASELINES + (("solo_edificios",) if con_contexto else ())
    X, y = prepare(counts, objetivo, zonas, categorias)
    ev = validation.evaluate(
        X, y, nombres=nombres, repeats=repeats, n_folds=n_folds, seed=seed, k_top=k_top, progress=progress
    )
    decision = validation.decide(ev, baselines=baselines, n_boot=n_boot, seed=seed, nivel=NIVEL_IC)
    pareada, adopta_arbol = comparar_arbol(ev, decision, n_boot, seed)
    aporte = (
        validation.compare_models(ev, "boosting", "boosting_poi", n_boot, seed, NIVEL_DESCRIPTIVO)
        if con_contexto
        else None
    )
    # La brecha usa el candidato ganador; si ninguno gana, el mejor de los candidatos solo como referencia informativa.
    resumen = validation.summarize(ev)
    referencia = decision["ganador"] or min(models.CANDIDATOS, key=lambda m: resumen.loc[m, "desviacion"])
    esperado = ev.oof[referencia].mean(axis=0)
    brecha = esperado - ev.y
    fsq_n = fsq_cell_counts(fsq, FSQ_MAP[clave], X.index)
    return {
        "clave": clave,
        "perfil": perfil,
        "X": X,
        "y": ev.y,
        "evaluacion": ev,
        "resumen": resumen,
        "decision": decision,
        "arbol_contra_ganador": pareada,
        "adopta_arbol": adopta_arbol,
        "aporte_contexto": aporte,
        "con_contexto": con_contexto,
        "modelo_brecha": referencia,
        "esperado": esperado,
        "brecha": brecha,
        "fsq": fsq_n,
        "auc": {m: validation.auc_presence(ev.oof[m].mean(axis=0), fsq_n > 0) for m in ev.nombres} if len(fsq) else {},
        "artefacto": validation.gap_artifact_share(brecha, ev.y, fsq_n, k_top) if len(fsq) else None,
    }


def zona_mas_cercana(fila, col) -> str:
    lat, lon = grid.cell_center(fila, col)
    return min(LOCATIONS, key=lambda z: grid.haversine_m(LOCATIONS[z].latitude, LOCATIONS[z].longitude, lat, lon))


def faltas_para_el_resultado_oficial(args, con_contexto: bool, zonas: pd.DataFrame, destino: Path) -> list:
    """Qué impide escribir el resultado oficial (§3.N); lista vacía si nada.

    Tiempos de viaje y población se miran en los datos además de en el manifiesto: `fit_predict` descarta sin avisar
    una variable que sea toda NaN, y lo que correría sería otra comparación. Se exigen las siete zonas en las dos, no
    «alguna»: con huecos la variable no queda NaN (`features._kernel_zonas` omite la zona y renormaliza los pesos), así
    que cambiaría de valor sin ninguna señal. Las siete tenían dato de ambas cuando se fijó el protocolo."""
    es_paquete = inputs_bundle.is_bundle(args.db)
    manifiesto = inputs_bundle.read_manifest(args.db) if es_paquete else {}
    sin_tiempo = list(zonas.index[zonas["tiempo_viaje_prom"].isna()])
    sin_poblacion = list(zonas.index[zonas["demanda"].isna()])
    condiciones = [
        (es_paquete, "la entrada no es un paquete verificado"),
        (
            con_contexto and not args.contexto,
            "hace falta el contexto de OSM que lleva el propio paquete (sin --contexto)",
        ),
        (args.target == "all", "hacen falta los dos objetivos (sin --target)"),
        (
            manifiesto.get(inputs_bundle.CLAVE_FUENTE_RUTAS) == inputs_bundle.FUENTE_ORS,
            "el manifiesto no declara rutas solo de ORS (vuelve a exportar con tools/export_ml_inputs.py)",
        ),
        (not sin_tiempo, f"zonas sin tiempo de viaje: {', '.join(sin_tiempo)}"),
        (not sin_poblacion, f"zonas sin población: {', '.join(sin_poblacion)}"),
        # Sobrescribir en silencio borraría la evidencia de que hubo una repetición, que §3.N obliga a declarar.
        (
            args.repetir or not destino.exists(),
            "ya existe un resultado oficial: si hay que repetirlo, decláralo con --repetir",
        ),
    ]
    condiciones += [
        (getattr(args, nombre) == valor, f"el protocolo fija --{nombre} {valor}")
        for nombre, valor in PARAMETROS_PROTOCOLO.items()
    ]
    return [falta for cumple, falta in condiciones if not cumple]


def porcentaje(nivel: float) -> str:
    return f"{nivel * 100:.4g} %"


def agregados(r: dict) -> dict:
    """Lo que de un objetivo se puede versionar (§3.N): solo agregados, NADA por celda. Se construye campo a campo, y
    no quitando cosas a `r`, para que un campo nuevo de `run_target` no se publique por descuido."""
    d = r["decision"]
    modelos = {
        nombre: {k: (None if pd.isna(v) else float(v)) for k, v in fila.items()}
        for nombre, fila in r["resumen"].iterrows()
    }
    aporte = r["aporte_contexto"]
    return {
        "celdas_activas": len(r["y"]),
        "modelos": modelos,
        "mejor_baseline": d["mejor_baseline"],
        "nivel_ic": NIVEL_IC,
        "comparaciones_contra_la_mejor_baseline": d["comparaciones"],
        "ganador": d["ganador"],
        "arbol_contra_ganador": r["arbol_contra_ganador"],
        "adopta_arbol": r["adopta_arbol"],
        "aporte_del_contexto": {"nivel_ic": NIVEL_DESCRIPTIVO, **aporte} if aporte else None,
        "profundidades_del_arbol": r["evaluacion"].profundidades,
    }


def repeticiones_anteriores(destino: Path) -> list:
    """Huellas de los resultados que este sustituye, para que la repetición quede declarada en el propio archivo y no
    solo en el historial de git."""
    if not destino.exists():
        return []
    huella = {"sha256": inputs_bundle.file_hash(destino), "ejecutado": None}
    try:
        previo = json.loads(destino.read_text(encoding="utf-8"))
        huella["ejecutado"] = previo["procedencia"]["ejecutado"]
        return previo.get("repeticiones_anteriores", []) + [huella]
    except (ValueError, KeyError, TypeError):  # ilegible: se anota igualmente que había algo
        return [huella]


def guardar_resultado(destino: Path, args, con_contexto: bool, objetivos: dict) -> None:
    """Escribe el JSON de agregados con los sha256 de las entradas, que es lo que permite reproducirlo."""
    spec = importlib.util.spec_from_file_location("export_ml_inputs", ROOT / "tools" / "export_ml_inputs.py")
    exportador = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(exportador)
    manifiesto = inputs_bundle.read_manifest(args.db) if inputs_bundle.is_bundle(args.db) else {}
    resultado = {
        "protocolo": "docs/DISENO_ML_RECOMENDACION.md §3.N",
        "procedencia": inputs_bundle.provenance(args.db, exportador.git_commit()),
        "fuente_de_las_rutas": manifiesto.get(inputs_bundle.CLAVE_FUENTE_RUTAS),
        "sha256_de_las_tablas": {
            t: manifiesto[f"tabla.{t}.sha256"] for t in inputs_bundle.TABLAS if f"tabla.{t}.sha256" in manifiesto
        },
        "parametros": {
            "repeats": args.repeats,
            "folds": args.folds,
            "boot": args.boot,
            "seed": args.seed,
            "k": args.k,
            "bloque_celdas": validation.BLOCK_CELLS,
            "profundidades_del_arbol": list(models.PROFUNDIDADES),
            "con_contexto": con_contexto,
            "contexto_de_directorio": bool(args.contexto),
        },
        "repeticiones_anteriores": repeticiones_anteriores(destino),
        "objetivos": objetivos,
    }
    destino.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(resultado, ensure_ascii=False, indent=2, allow_nan=False)
    destino.write_text(texto + "\n", encoding="utf-8", newline="\n")


def imprimir(r: dict, repeats: int, k_top: int) -> None:
    y, X = r["y"], r["X"]
    print(
        f"\n{'=' * 78}\n{r['perfil'].nombre} ({r['clave']}): {int(y.sum())} locales en {len(y)} celdas activas "
        f"({int((y > 0).sum())} con al menos uno; máx. {int(y.max())} en una celda)\n{'=' * 78}"
    )
    print(
        f"Validación espacial: {repeats} repeticiones, bloques de {validation.BLOCK_CELLS}x{validation.BLOCK_CELLS} celdas (~1 km)."
    )
    print(f"   {'modelo':16} {'desviación':>11} {'± sd':>7} {'Spearman':>9} {'precisión@' + str(k_top):>13}")
    for modelo, f in r["resumen"].iterrows():
        marca = (
            "  <- candidato"
            if modelo in models.CANDIDATOS
            else ("  (referencia sin contexto)" if modelo == "boosting_poi" else "")
        )
        print(
            f"   {modelo:16} {f['desviacion']:>11.3f} {f['desviacion_sd']:>7.3f} {f['spearman']:>9.3f} {f['precision_k']:>13.2f}{marca}"
        )
    d = r["decision"]
    print(
        f"\nMejor línea base: {d['mejor_baseline']}. Diferencia de desviación por celda (candidato − línea base; "
        f"negativa = mejor), IC {porcentaje(NIVEL_IC)} por bootstrap de bloques (Bonferroni sobre "
        f"{len(models.CANDIDATOS)} candidatos):"
    )
    for c, f in d["comparaciones"].items():
        print(f"   {c:10} {f['diferencia']:+.3f}  [{f['ic_inf']:+.3f}, {f['ic_sup']:+.3f}]  -> {f['veredicto']}")
    if d["ganador"]:
        print(
            f"\nDECISIÓN: se puede publicar «{d['ganador']}» (mejora a la mejor línea base con el intervalo por debajo de 0)."
        )
    else:
        print(
            "\nDECISIÓN: NINGÚN candidato mejora a la mejor línea base con claridad -> NO se publica puntaje de ML; se queda el MCDA."
        )
    if r["arbol_contra_ganador"]:
        p = r["arbol_contra_ganador"]
        print(
            f"\nÁrbol − {d['ganador']} (pareada, IC {porcentaje(NIVEL_IC)}): {p['diferencia']:+.3f}  "
            f"[{p['ic_inf']:+.3f}, {p['ic_sup']:+.3f}]  -> {p['veredicto']}"
        )
    if d["ganador"]:
        if r["adopta_arbol"]:
            motivo = "se ADOPTA el árbol (mejora a la mejor línea base y no pierde contra el ganador)."
        elif d["comparaciones"]["arbol"]["veredicto"] != "mejora":
            motivo = "el árbol NO se adopta: no mejora a la mejor línea base."
        else:
            motivo = "el árbol NO se adopta: pierde contra el ganador."
        print("CRITERIO DE EMPATE: " + motivo)
    if r["aporte_contexto"]:
        a = r["aporte_contexto"]
        print(
            f"\n¿Aporta el contexto (edificios, alojamiento, transporte, industria)? boosting con contexto − boosting solo con POIs: "
            f"{a['diferencia']:+.3f}  [{a['ic_inf']:+.3f}, {a['ic_sup']:+.3f}] (IC {porcentaje(NIVEL_DESCRIPTIVO)}, "
            f"descriptivo)  -> {a['veredicto']}"
        )
    if r["auc"]:
        print(
            "\nContraste con Foursquare (fuente independiente). AUC de la oferta esperada fuera de muestra para las celdas "
            "con locales en Foursquare:"
        )
        print("   " + "  ".join(f"{m}={a:.3f}" for m, a in sorted(r["auc"].items(), key=lambda kv: -kv[1])))
        a = r["artefacto"]
        print(
            f"   Entre las {k_top} celdas con mayor brecha ({r['modelo_brecha']}), {a['top_k']:.0%} tienen más locales en Foursquare que en OSM "
            f"(referencia entre todas las celdas con locales: {a['referencia']:.0%}) -> "
            + ("posible falta de mapeo en OSM" if a["top_k"] > a["referencia"] + 0.1 else "no parece falta de mapeo")
        )
    else:
        print("\n(sin datos de Foursquare: no se hace el contraste independiente)")
    f, c = validation.positions(X.index)
    relativa = validation.brecha_relativa(r["esperado"], y)
    for titulo, serie in (
        ("absoluta (esperado − observado)", r["brecha"]),
        ("RELATIVA (en desviaciones típicas)", relativa),
    ):
        print(f"\nCordura: 5 celdas con mayor brecha {titulo} ({r['modelo_brecha']}, fuera de muestra):")
        print(
            f"   {'celda':8} {'zona cercana':13} {'a (m)':>6} {'observado':>10} {'esperado':>9} {'abs.':>7} {'rel.':>6}"
        )
        for i in np.argsort(-serie, kind="stable")[:5]:
            print(
                f"   {X.index[i]:8} {zona_mas_cercana(f[i], c[i]):13} {X['dist_centro_m'].iloc[i]:>6.0f} {y[i]:>10.0f} "
                f"{r['esperado'][i]:>9.1f} {r['brecha'][i]:>+7.1f} {relativa[i]:>+6.1f}"
            )
    top_dist = float(np.median(X["dist_centro_m"].to_numpy()[np.argsort(-r["brecha"], kind="stable")[:k_top]]))
    print(
        f"   distancia mediana al centro de zona: celdas de mayor brecha {top_dist:.0f} m | todas las celdas "
        f"{float(np.median(X['dist_centro_m'])):.0f} m"
    )
    print("   (sin edificios ni población por celda —fase 1b— no se puede comprobar que esas celdas tengan gente)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "--db",
        default=str(DEFAULT_DB),
        help=f"ruta de la base o del paquete de entrada de " f"tools/export_ml_inputs.py (default: {DEFAULT_DB})",
    )
    ap.add_argument("--target", choices=TARGETS + ("all",), default="all")
    ap.add_argument(
        "--repeats", type=int, default=PARAMETROS_PROTOCOLO["repeats"], help="repeticiones de la validación espacial"
    )
    ap.add_argument("--folds", type=int, default=PARAMETROS_PROTOCOLO["folds"])
    ap.add_argument(
        "--boot", type=int, default=PARAMETROS_PROTOCOLO["boot"], help="remuestreos del bootstrap de bloques"
    )
    ap.add_argument(
        "--k", type=int, default=PARAMETROS_PROTOCOLO["k"], help="k de la precisión@k y del análisis de la brecha"
    )
    ap.add_argument("--seed", type=int, default=PARAMETROS_PROTOCOLO["seed"])
    ap.add_argument(
        "--contexto",
        default=None,
        help="directorio con el contexto de OSM descargado con tools/download_osm_context.py (fase 1b); "
        "sin él se usa el que lleve el paquete de entrada, si lo lleva",
    )
    ap.add_argument(
        "--salida",
        default=None,
        help="archivo JSON de agregados (default: docs/RESULTADO_ARBOL_CONTRA_RED.json, solo si la ejecución es la "
        "del protocolo §3.N)",
    )
    ap.add_argument(
        "--repetir", action="store_true", help="declara una repetición y permite sustituir el resultado oficial"
    )
    args = ap.parse_args(argv)

    pois = data_access.load_pois(args.db)
    zonas = data_access.load_zone_table(args.db)
    fsq = data_access.load_pois_foursquare(args.db)
    if inputs_bundle.is_bundle(args.db):  # paquete de entrada (fase 1c): se comprueba antes de usarlo
        problemas = inputs_bundle.verify_bundle(args.db)
        if problemas:
            print("El paquete de entrada no coincide con su manifiesto:\n  " + "\n  ".join(problemas))
            return 1
        print(f"Paquete de entrada íntegro (creado {inputs_bundle.read_manifest(args.db).get('creado')})")
    contexto = data_access.load_context(args.db, args.contexto)
    # Deduplicado: desde la fase 2 `alojamiento` está en las dos fuentes (ver osm_context.combinar_sin_duplicar).
    todos = osm_context.combinar_sin_duplicar(pois, contexto)
    counts = CellCounts.from_pois(todos)
    print(
        f"POIs de Overpass: {len(pois)} | Foursquare: {len(fsq)} | zonas con población: {int(zonas['demanda'].notna().sum())}/{len(zonas)}"
    )
    con_contexto = contexto is not None and not contexto.empty
    if args.contexto or con_contexto:
        resumen_ctx = contexto.groupby("category").size().to_dict() if con_contexto else {}
        print(
            f"Contexto de OSM (fase 1b): {resumen_ctx if con_contexto else 'directorio sin datos válidos: se valida sin contexto'}"
        )
    destino = Path(args.salida) if args.salida else None
    # Una pasada de prueba no debe pisar el resultado oficial: el destino por defecto exige la entrada del protocolo.
    if destino is None and inputs_bundle.is_bundle(args.db) and con_contexto and not args.contexto:
        destino = RESULTADO_POR_DEFECTO if args.target == "all" else None
    # Las condiciones se exigen también si la ruta oficial se pide a mano: si no, una pasada parcial la pisaría.
    if destino and destino.resolve() == RESULTADO_POR_DEFECTO.resolve():
        faltas = faltas_para_el_resultado_oficial(args, con_contexto, zonas, destino)
        if faltas:
            print("No se ejecuta, esto no es la ejecución del protocolo:\n  " + "\n  ".join(faltas))
            print("Para una pasada de prueba, usa --salida con otro archivo.")
            return 1
    objetivos = {}
    for clave in (TARGETS if args.target == "all" else (args.target,)):
        t0 = time.perf_counter()
        r = run_target(
            clave,
            counts,
            zonas,
            fsq,
            args.repeats,
            args.folds,
            args.boot,
            args.seed,
            args.k,
            progress=lambda i, n: print(f"\r   {clave}: repetición {i}/{n}", end="", flush=True),
            con_contexto=con_contexto,
        )
        print(f"\r   {clave}: {time.perf_counter() - t0:.0f} s{' ' * 20}")
        imprimir(r, args.repeats, args.k)
        objetivos[clave] = agregados(r)
    if destino:
        guardar_resultado(destino, args, con_contexto, objetivos)
        print(f"\nResultado agregado guardado en {destino}")
    else:
        print(
            "\nResultado NO guardado: hace falta un paquete verificado con su contexto y los dos objetivos "
            "(o indicar --salida)."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
