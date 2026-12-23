"""Tests de «árbol de decisión contra red neuronal y boosting» (docs/DISENO_ML_RECOMENDACION.md §3.N): el candidato
`arbol` y su CV interna por bloques, el nivel corregido de los intervalos, el filtro de fuente ORS y el JSON de
agregados. Todo con datos sintéticos: la comparación real se ejecuta una sola vez y después de la revisión."""

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sklearn.tree import DecisionTreeRegressor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.locations import LOCATIONS  # noqa: E402
from src.ml import data_access, grid, inputs_bundle, models, validation  # noqa: E402

_spec = importlib.util.spec_from_file_location("validate_location_model", ROOT / "tools" / "validate_location_model.py")
vlm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vlm)


@pytest.fixture(autouse=True)
def resultado_por_defecto(tmp_path, monkeypatch):
    """Ningún test puede escribir el resultado oficial en docs/: el destino por defecto se desvía a un temporal."""
    destino = tmp_path / "docs" / "RESULTADO.json"
    monkeypatch.setattr(vlm, "RESULTADO_POR_DEFECTO", destino)
    return destino


def _datos(n_filas=18, n_cols=22, semilla=0):
    """X, y de una rejilla: el conteo sube por escalones de una variable, que un árbol poco profundo no puede seguir."""
    rng = np.random.default_rng(semilla)
    filas, cols = np.meshgrid(np.arange(n_filas) + 10, np.arange(n_cols) + 10, indexing="ij")
    ids = [grid.cell_id(f, c) for f, c in zip(filas.ravel(), cols.ravel())]
    X = pd.DataFrame(rng.uniform(0, 1, (len(ids), 4)), columns=list("abcd"), index=pd.Index(ids, name="cell_id"))
    y = rng.poisson(0.2 + np.floor(X["a"].to_numpy() * 8) + 3 * (X["b"].to_numpy() > 0.5)).astype(float)
    return X, y


def _evaluacion(y, oof):
    return validation.Evaluation(
        list(oof),
        np.asarray(y, float),
        {k: np.asarray(v, float) for k, v in oof.items()},
        np.repeat(np.arange(len(y) // 5), 5),
        pd.DataFrame(),
        5,
    )


# ---- candidato y su CV interna -----------------------------------------------------------------------------------


def test_el_arbol_es_el_tercer_candidato_con_los_hiperparametros_preregistrados(monkeypatch):
    """§3.N fija el criterio de Poisson, la hoja mínima de 20, la semilla de la repetición y la rejilla de
    profundidades: cambiarlos después de ver resultados invalidaría el preregistro."""
    assert models.CANDIDATOS == ("boosting", "mlp", "arbol") and "arbol" in models.TODOS
    assert models.PROFUNDIDADES == (2, 3, 4, 5, 6, 8)
    creados = []
    monkeypatch.setattr(models, "DecisionTreeRegressor", lambda **kw: creados.append(kw) or DecisionTreeRegressor(**kw))
    X, y = _datos(10, 12)
    f, c = validation.positions(X.index)
    models.fit_predict("arbol", X, y, X, seed=7, bloques=validation.block_labels(f, c))
    assert {(k["criterion"], k["min_samples_leaf"], k["random_state"]) for k in creados} == {("poisson", 20, 7)}
    assert {k["max_depth"] for k in creados} == set(models.PROFUNDIDADES)


def test_la_cv_interna_nunca_ve_el_pliegue_de_prueba_ni_parte_un_bloque(monkeypatch):
    """La profundidad se elige solo con el entrenamiento: ninguna celda del pliegue exterior entra en la CV, y en cada
    pliegue interno los bloques que se ajustan y los que se predicen son disjuntos."""
    X, y = _datos(14, 18)
    filas, cols = validation.positions(X.index)
    llamadas = []  # (celdas ajustadas, celdas predichas, seed)

    class Espia(DecisionTreeRegressor):
        def fit(self, A, b, **kw):
            self.ajustadas = set(A.index)
            return super().fit(A, b, **kw)

        def predict(self, A, **kw):
            llamadas.append((self.ajustadas, set(A.index), self.random_state))
            return super().predict(A, **kw)

    monkeypatch.setattr(models, "DecisionTreeRegressor", Espia)
    validation.evaluate(X, y, nombres=("arbol",), repeats=2, n_folds=4, seed=1)
    # 2 repeticiones × 4 pliegues × (6 profundidades × 5 pliegues internos + la predicción exterior)
    assert len(llamadas) == 2 * 4 * (6 * 5 + 1)
    for bloque in range(8):
        grupo = llamadas[bloque * 31 : (bloque + 1) * 31]
        ajuste_final, prueba, seed = grupo[-1]
        assert not ajuste_final & prueba
        rng = np.random.default_rng(seed)
        desplazamiento = (int(rng.integers(0, 4)), int(rng.integers(0, 4)))
        de = dict(zip(X.index, validation.block_labels(filas, cols, desplazamiento)))
        for ajustadas, predichas, _ in grupo[:-1]:
            assert (ajustadas | predichas) <= ajuste_final and not (ajustadas | predichas) & prueba
            assert not {de[c] for c in ajustadas} & {de[c] for c in predichas}


def test_evaluate_pasa_los_bloques_desplazados_de_la_repeticion(monkeypatch):
    """§3.N: los bloques de la CV interna son los desplazados, los mismos que definen el pliegue exterior, y no los de
    la cuadrícula sin desplazar (que sigue siendo la del bootstrap)."""
    X, y = _datos(14, 18)
    filas, cols = validation.positions(X.index)
    recibidos = []

    def falso(nombre, X_train, y_train, X_test, seed=0, bloques=None, info=None):
        recibidos.append((list(X_train.index), np.asarray(bloques), seed))
        return np.ones(len(X_test))

    monkeypatch.setattr(models, "fit_predict", falso)
    ev = validation.evaluate(X, y, nombres=("arbol",), repeats=4, n_folds=4, seed=0)
    fijos = dict(zip(X.index, validation.block_labels(filas, cols)))
    alguno_distinto = False
    for celdas, bloques, seed in recibidos:
        rng = np.random.default_rng(seed)
        desplazamiento = (int(rng.integers(0, 4)), int(rng.integers(0, 4)))
        de = dict(zip(X.index, validation.block_labels(filas, cols, desplazamiento)))
        np.testing.assert_array_equal(bloques, [de[c] for c in celdas])
        alguno_distinto |= any(de[c] != fijos[c] for c in celdas)
    assert alguno_distinto  # si no, el test pasaría también con la cuadrícula sin desplazar
    np.testing.assert_array_equal(ev.bloques, list(fijos.values()))


def test_la_prediccion_del_arbol_para_una_celda_no_usa_su_propio_valor():
    """Comprobación de fuga por comportamiento: alterar el conteo real de una celda no cambia su predicción."""
    X, y = _datos(14, 18)
    alterada = y.copy()
    alterada[40] += 500
    a = validation.evaluate(X, y, nombres=("arbol",), repeats=2, n_folds=4, seed=1)
    b = validation.evaluate(X, alterada, nombres=("arbol",), repeats=2, n_folds=4, seed=1)
    np.testing.assert_array_equal(a.oof["arbol"][:, 40], b.oof["arbol"][:, 40])


def test_la_profundidad_elegida_es_la_de_menor_desviacion_y_en_empate_la_menor():
    """La elección coincide con recalcular a mano la desviación por bloques de cada profundidad de la rejilla."""
    X, y = _datos()
    f, c = validation.positions(X.index)
    bloques = validation.block_labels(f, c)
    pliegues = validation.assign_folds(bloques, 5, np.random.default_rng(0))
    desviacion = {}
    for d in models.PROFUNDIDADES:
        pred = np.empty(len(y))
        for k in range(5):
            fuera = pliegues == k
            arbol = DecisionTreeRegressor(criterion="poisson", min_samples_leaf=20, max_depth=d, random_state=0)
            pred[fuera] = arbol.fit(X[~fuera], y[~fuera]).predict(X[fuera])
        desviacion[d] = validation.poisson_deviance(y, pred).mean()
    info = {}
    models.fit_predict("arbol", X, y, X, bloques=bloques, info=info)
    assert info["profundidad"] == min(models.PROFUNDIDADES, key=desviacion.get)
    assert info["profundidad"] > 2 and info["cv_interna"] is True
    # sin señal que repartir (conteo constante) todas empatan: gana la menos profunda
    models.fit_predict("arbol", X, np.full(len(y), 3.0), X, bloques=bloques, info=info)
    assert info["profundidad"] == 2 and info["profundidad_real"] == 0


def test_los_llamadores_antiguos_siguen_funcionando_sin_pasar_bloques():
    """El argumento es aditivo: todos los modelos se llaman como antes, y el árbol sin bloques degrada de forma
    declarada y determinista a profundidad 3, sin inventar una CV al azar."""
    X, y = _datos(10, 12)
    for nombre in models.TODOS:
        assert len(models.fit_predict(nombre, X.iloc[:80], y[:80], X.iloc[80:], 3)) == len(X) - 80
    info = {}
    sin = models.fit_predict("arbol", X, y, X, info=info)
    assert info == {"profundidad": 3, "profundidad_real": 3, "cv_interna": False}
    fijo = DecisionTreeRegressor(criterion="poisson", min_samples_leaf=20, max_depth=3, random_state=0).fit(X, y)
    np.testing.assert_allclose(sin, fijo.predict(X))
    np.testing.assert_allclose(sin, models.fit_predict("arbol", X, y, X, bloques=np.zeros(len(y))))  # un solo bloque
    assert len(models.fit_predict_ensemble("arbol", X, y, X, n=2)["esperado"]) == len(X)


def test_el_arbol_admite_variables_con_huecos():
    """La accesibilidad puede ser NaN en algunas celdas; el árbol la trata de forma nativa, sin imputar."""
    X, y = _datos(10, 12)
    X.iloc[::3, 0] = np.nan
    f, c = validation.positions(X.index)
    p = models.fit_predict("arbol", X, y, X, bloques=validation.block_labels(f, c))
    assert np.isfinite(p).all() and (p >= models.MIN_ESPERADO).all()


def test_evaluate_registra_la_profundidad_de_cada_repeticion_y_pliegue():
    """§3.N publica la profundidad elegida en cada repetición y pliegue (un árbol único es inestable)."""
    X, y = _datos(14, 18)
    ev = validation.evaluate(X, y, nombres=("media", "arbol"), repeats=2, n_folds=4, seed=1)
    assert [(p["repeticion"], p["pliegue"]) for p in ev.profundidades] == [(r, f) for r in range(2) for f in range(4)]
    assert all(p["profundidad"] in models.PROFUNDIDADES and p["cv_interna"] for p in ev.profundidades)


# ---- nivel de los intervalos y criterio de empate ----------------------------------------------------------------


def _con_ruido():
    rng = np.random.default_rng(0)
    y = rng.poisson(3.0, 200).astype(float)
    base = np.full(200, 3.0)
    oof = {n: [base] for n in models.TODOS}
    for n in models.CANDIDATOS:
        oof[n] = [np.clip(base + rng.normal(0, 1, 200), 0.1, None)]
    return _evaluacion(y, oof)


def test_el_nivel_llega_al_bootstrap_en_decide_y_compare_models():
    """Con Bonferroni el intervalo tiene que ser más ancho que al 95 %; el valor por defecto sigue siendo 95 %."""
    ev = _con_ruido()

    def ancho(r):
        return r["ic_sup"] - r["ic_inf"]

    al95 = validation.decide(ev)["comparaciones"]["arbol"]
    corregido = validation.decide(ev, nivel=0.9833)["comparaciones"]["arbol"]
    assert ancho(corregido) > ancho(al95) and corregido["diferencia"] == al95["diferencia"]
    assert al95 == validation.decide(ev, nivel=0.95)["comparaciones"]["arbol"]
    par95 = validation.compare_models(ev, "arbol", "boosting")
    assert ancho(validation.compare_models(ev, "arbol", "boosting", nivel=0.9833)) > ancho(par95)
    assert par95 == validation.compare_models(ev, "arbol", "boosting", nivel=0.95)


def _decidir(y, oof):
    ev = _evaluacion(y, oof)
    return ev, validation.decide(ev, n_boot=500, nivel=vlm.NIVEL_IC)


def test_el_arbol_se_adopta_solo_si_mejora_a_la_linea_base_y_no_pierde_contra_el_ganador():
    """§3.N exige las dos condiciones. El caso que la primera redacción dejaba pasar: un árbol indistinguible del
    ganador que NO supera a la línea base trivial no se adopta."""
    y = np.tile([0.0, 1.0, 2.0, 3.0, 4.0], 20)
    base = np.full(100, 2.0)
    mejor = base + 0.1 * (y - 2)  # mejora pequeña e igual en todos los bloques: intervalo entero bajo 0
    # acierta del todo en los bloques pares y falla mucho en los impares: demasiado variable para distinguirlo de nada
    erratico = np.where((np.arange(100) // 5) % 2 == 0, y, 5.0)

    ev, d = _decidir(y, {"media": [base], "boosting": [mejor], "arbol": [erratico]})
    assert d["ganador"] == "boosting" and d["comparaciones"]["arbol"]["veredicto"] == "indistinguible"
    pareada, adopta = vlm.comparar_arbol(ev, d, 500, 0)
    assert pareada["veredicto"] == "indistinguible" and not adopta
    assert pareada == validation.compare_models(ev, "arbol", "boosting", 500, 0, 1 - 0.05 / 3)

    ev, d = _decidir(y, {"media": [base], "boosting": [mejor], "arbol": [mejor]})  # cumple las dos
    pareada, adopta = vlm.comparar_arbol(ev, d, 500, 0)
    assert d["comparaciones"]["arbol"]["veredicto"] == "mejora" and pareada["veredicto"] == "indistinguible" and adopta

    ev, d = _decidir(y, {"media": [base], "boosting": [y + 0.05], "arbol": [mejor]})  # mejora, pero pierde
    pareada, adopta = vlm.comparar_arbol(ev, d, 500, 0)
    assert d["comparaciones"]["arbol"]["veredicto"] == "mejora" and pareada["veredicto"] == "peor" and not adopta

    ev, d = _decidir(y, {"media": [base], "boosting": [base], "arbol": [y + 0.05]})  # gana el propio árbol
    assert vlm.comparar_arbol(ev, d, 500, 0) == (None, True)
    ev, d = _decidir(y, {"media": [base], "boosting": [base], "arbol": [base]})  # nadie gana: no se publica ML
    assert vlm.comparar_arbol(ev, d, 500, 0) == (None, False)


# ---- filtro de fuente ORS ----------------------------------------------------------------------------------------


def _base_con_fuentes(path, con_columna=True):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE pois (category TEXT, subcategory TEXT, name TEXT, latitude REAL, longitude REAL)")
    con.execute("INSERT INTO pois VALUES ('school', 'school', 's', 35.9, 14.48)")
    con.execute("CREATE TABLE zone_demographics (zone_name TEXT, population INTEGER)")
    columna = ", data_source TEXT" if con_columna else ""
    con.execute(f"CREATE TABLE route_measurements (origin TEXT, destination TEXT, travel_time_min REAL{columna})")
    filas = [("Msida", "Gzira", 10.0, "ors"), ("Msida", "Gzira", 30.0, "tomtom")]
    for fila in filas:
        fila = fila if con_columna else fila[:3]
        con.execute(f"INSERT INTO route_measurements VALUES ({','.join('?' * len(fila))})", fila)
    con.commit()
    con.close()
    return path


def test_la_base_completa_solo_promedia_las_mediciones_de_ors(tmp_path):
    """La base viva mezcla ORS y TomTom; la accesibilidad del ML sale solo de ORS (10 min, no la media de 20)."""
    zonas = data_access.load_zone_table(_base_con_fuentes(tmp_path / "m.db"))
    assert zonas.loc["Msida", "tiempo_viaje_prom"] == pytest.approx(10.0)


def test_el_paquete_nace_filtrado_y_se_lee_sin_la_columna_de_fuente(tmp_path):
    """El paquete filtra al construirse y no lleva `data_source`: un WHERE incondicional al leerlo fallaría."""
    paquete = tmp_path / "p.sqlite"
    inputs_bundle.export_bundle(_base_con_fuentes(tmp_path / "m.db"), paquete)
    rutas = inputs_bundle._leer(paquete, "SELECT * FROM route_measurements")
    assert "data_source" not in rutas.columns
    assert rutas["travel_time_min"].tolist() == [10.0] and rutas["n_mediciones"].tolist() == [1]
    assert data_access.filtro_ors(paquete) == ""
    assert data_access.load_zone_table(paquete).loc["Msida", "tiempo_viaje_prom"] == pytest.approx(10.0)
    assert inputs_bundle.verify_bundle(paquete) == []
    assert inputs_bundle.read_manifest(paquete)["rutas.fuente"] == "ors"


def test_exportar_una_base_sin_columna_de_fuente_no_deja_las_rutas_vacias(tmp_path):
    """El exportador convierte un fallo de consulta en tabla vacía; con un WHERE fijo se perderían las rutas sin
    ningún aviso."""
    paquete = tmp_path / "p.sqlite"
    inputs_bundle.export_bundle(_base_con_fuentes(tmp_path / "m.db", con_columna=False), paquete)
    assert data_access.load_zone_table(paquete).loc["Msida", "tiempo_viaje_prom"] == pytest.approx(20.0)
    assert inputs_bundle.read_manifest(paquete)["rutas.fuente"] == "sin_declarar"


# ---- herramienta y JSON de agregados -----------------------------------------------------------------------------


@pytest.fixture
def paquete(tmp_path):
    """Paquete sintético con contexto, que es la entrada que exige el protocolo."""
    rng = np.random.default_rng(0)
    db = tmp_path / "mobility.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE pois (category TEXT, subcategory TEXT, name TEXT, latitude REAL, longitude REAL)")
    contexto = []
    for i in range(900):
        lat, lon = grid.cell_center(int(rng.integers(12, 34)), int(rng.integers(10, 32)))
        cat = ["food_drink", "business", "school", "sport"][int(rng.integers(0, 4))]
        con.execute("INSERT INTO pois VALUES (?,?,?,?,?)", (cat, "x", f"p{i}", float(lat), float(lon)))
        contexto.append({"category": "edificio", "subcategory": "yes", "latitude": lat, "longitude": lon})
    con.execute("CREATE TABLE zone_demographics (zone_name TEXT, population INTEGER)")
    con.executemany("INSERT INTO zone_demographics VALUES (?,?)", [(z, 5000) for z in LOCATIONS])
    con.execute(
        "CREATE TABLE route_measurements (origin TEXT, destination TEXT, travel_time_min REAL, data_source TEXT)"
    )
    con.commit()
    con.close()
    out = tmp_path / "ml_inputs.sqlite"
    inputs_bundle.export_bundle(db, out, pd.DataFrame(contexto))
    return out


_RAPIDO = ["--repeats", "2", "--folds", "3", "--boot", "40"]


def _hojas(valor):
    if isinstance(valor, dict):
        for k, v in valor.items():
            yield k
            yield from _hojas(v)
    elif isinstance(valor, list):
        for v in valor:
            yield from _hojas(v)
    else:
        yield valor


def _listas(valor):
    if isinstance(valor, dict):
        valor = list(valor.values())
    elif isinstance(valor, list):
        yield valor
    else:
        return
    for v in valor:
        yield from _listas(v)


def test_el_json_guarda_los_agregados_del_protocolo_y_nada_por_celda(paquete, resultado_por_defecto, capsys):
    """§3.N versiona solo agregados: ni identificadores de celda ni series con un valor por celda. Lleva los sha256
    de las entradas, las comparaciones, las profundidades y el descriptivo del contexto."""
    assert vlm.main(["--db", str(paquete), *_RAPIDO]) == 0
    salida = capsys.readouterr().out
    assert "IC 98.33 %" in salida and "IC 95 %" in salida and "Resultado agregado guardado" in salida
    r = json.loads(resultado_por_defecto.read_text(encoding="utf-8"))
    assert set(r["objetivos"]) == {"food_drink", "business"}
    assert r["procedencia"]["entrada_sha256"] == inputs_bundle.file_hash(paquete)
    assert r["fuente_de_las_rutas"] == "ors"
    assert r["sha256_de_las_tablas"]["pois"] == inputs_bundle.read_manifest(paquete)["tabla.pois.sha256"]
    for o in r["objetivos"].values():
        assert {"boosting", "mlp", "arbol", "solo_edificios", "boosting_poi"} <= set(o["modelos"])
        assert {"desviacion", "desviacion_sd"} <= set(o["modelos"]["arbol"])
        assert o["nivel_ic"] == pytest.approx(1 - 0.05 / 3)
        assert set(o["comparaciones_contra_la_mejor_baseline"]) == set(models.CANDIDATOS)
        assert o["aporte_del_contexto"]["nivel_ic"] == 0.95 and len(o["profundidades_del_arbol"]) == 2 * 3
        n = o["celdas_activas"]
        assert n > 100 and all(len(lista) < 10 for lista in _listas(o))
    assert not [h for h in _hojas(r) if isinstance(h, str) and h[:1] == "r" and "c" in h and h[1:2].isdigit()]


def test_run_target_usa_el_nivel_corregido_salvo_en_el_descriptivo_del_contexto(paquete, monkeypatch):
    """Los tres candidatos van al 98,33 % y «¿aporta el contexto?», que no entra en la multiplicidad, al 95 %."""
    original, niveles = validation.block_bootstrap_mean, []

    def espia(d, bloques, n_boot=2000, seed=0, nivel=0.95):
        niveles.append(nivel)
        return original(d, bloques, n_boot, seed, nivel)

    monkeypatch.setattr(validation, "block_bootstrap_mean", espia)
    assert vlm.main(["--db", str(paquete), "--target", "food_drink", *_RAPIDO]) == 0
    assert niveles[:3] == [pytest.approx(1 - 0.05 / 3)] * 3 and niveles.count(0.95) == 1


def test_una_pasada_de_prueba_no_escribe_el_resultado_oficial(paquete, tmp_path, resultado_por_defecto, capsys):
    """Sin paquete, o con un solo objetivo, no se toca el archivo oficial; --salida permite guardar en otro sitio."""
    assert vlm.main(["--db", str(paquete), "--target", "food_drink", *_RAPIDO]) == 0
    assert vlm.main(["--db", str(tmp_path / "mobility.db"), *_RAPIDO]) == 0
    assert "Resultado NO guardado" in capsys.readouterr().out and not resultado_por_defecto.exists()
    otro = tmp_path / "otro.json"
    assert vlm.main(["--db", str(paquete), "--target", "food_drink", "--salida", str(otro), *_RAPIDO]) == 0
    assert list(json.loads(otro.read_text(encoding="utf-8"))["objetivos"]) == ["food_drink"]
    assert not resultado_por_defecto.exists()


@pytest.mark.parametrize("sentencia", ["DELETE FROM manifest", "UPDATE manifest SET valor = 'sin_declarar'"])
def test_la_ejecucion_oficial_rechaza_antes_de_entrenar_un_paquete_que_no_declara_ors(
    paquete, tmp_path, resultado_por_defecto, monkeypatch, capsys, sentencia
):
    """Un paquete anterior al filtro (sin la clave) o exportado de una base sin fuente pasa verify_bundle, así que la
    ejecución oficial lo rechaza por el manifiesto y sin llegar a mostrar ninguna cifra."""
    con = sqlite3.connect(paquete)
    con.execute(f"{sentencia} WHERE clave = 'rutas.fuente'")
    con.commit()
    con.close()
    assert inputs_bundle.verify_bundle(paquete) == []
    with monkeypatch.context() as m:
        m.setattr(validation, "evaluate", lambda *a, **k: pytest.fail("no debe entrenar"))
        assert vlm.main(["--db", str(paquete), *_RAPIDO]) == 1
        assert vlm.main(["--db", str(paquete), "--salida", str(resultado_por_defecto), *_RAPIDO]) == 1
    assert "no declara rutas solo de ORS" in capsys.readouterr().out and not resultado_por_defecto.exists()
    prueba = tmp_path / "prueba.json"
    assert vlm.main(["--db", str(paquete), "--target", "food_drink", "--salida", str(prueba), *_RAPIDO]) == 0
    assert json.loads(prueba.read_text(encoding="utf-8"))["fuente_de_las_rutas"] != "ors"
