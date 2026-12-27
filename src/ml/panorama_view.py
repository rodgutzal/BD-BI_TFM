"""Lógica del panorama por celda para la pantalla de Recomendación (fase 2b), sin Streamlit: se puede probar sin abrir la
interfaz y no importa scikit-learn.

Qué hace:
  - Construye las opciones y el perfil personalizado: qué cuenta como competencia directa e indirecta, a quién vende el
    negocio y qué proveedores le importan (partiendo del perfil por defecto; ver business_profiles.apply_overrides).
  - Recalcula el panorama con ese perfil desde los conteos precalculados (data/ml/cell_counts.csv), sin la base.
  - Le une la brecha de oferta precalculada, que NO se recalcula: es del perfil estándar de la categoría.
  - Marca las celdas «de mercado alto y competencia baja» con un filtro transparente (percentiles), no con un puntaje.
"""

from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from src.locations import LOCATIONS
from src.ml import grid
from src.ml.business_profiles import (
    PROVEEDORES_POI,
    SEGMENTOS_POI,
    BusinessProfile,
    _elementos,
    apply_overrides,
    desviacion_competencia,
)
from src.ml.cell_counts import CellCounts, Selector, selector
from src.ml.extension import RADIO_ZONA_M  # el mismo radio con el que el puntaje por zona cuenta su competencia
from src.ml.osm_context import CONTEXTO
from src.ml.panorama import COLUMNAS_BRECHA, build_panorama, percentile_rank
from src.poi_client import CATEGORY_TAGS

# Capas del mapa: etiqueta → (columna con el valor, columna con el percentil). Las tres lentes por separado; la brecha
# va aparte y etiquetada (sección «capa exploratoria»).
CAPAS = {
    "Competencia directa (conteo ponderado)": ("competencia_directa", "pct_competencia_directa"),
    "Mercado (índice 0-1)": ("mercado_total", "pct_mercado_total"),
    "Proveedores (conteo ponderado)": ("proveedores_total", "pct_proveedores_total"),
    "Diversidad de proveedores (0-1)": ("proveedores_diversidad", "pct_proveedores_diversidad"),
}
CAPA_BRECHA = "Brecha de oferta — EXPLORATORIA, no validada"
UMBRAL_MERCADO_ALTO = 0.75
UMBRAL_COMPETENCIA_BAJA = 0.25
# La ★ «no discrimina» si el filtro marcaría más de este tercio de las celdas que ya pasan mercado y confianza: la
# condición de competencia tiene que descartar al menos dos tercios para que marcar diga algo. El denominador son esas
# celdas y no todas, porque lo que se juzga es cuánto aporta la competencia sobre lo demás. Medido con los datos del
# 27-dic-2026 (perfil por defecto): leisure 17 % y alojamiento 23 % quedan dentro; mall 49 % y taller 65 %, fuera.
UMBRAL_NO_DISCRIMINA = 1 / 3
TODA_LA_CATEGORIA = " (toda la categoría)"


# ---------------------------------------------------------------------------
# Opciones de competencia
# ---------------------------------------------------------------------------
def expand_selectors(selectors: Sequence[Selector]) -> Dict[str, Selector]:
    """Etiqueta legible → selector, con cada subcategoría por separado. La unión de los selectores resultantes es la
    misma que la de los originales."""
    out: Dict[str, Selector] = {}
    for s in selectors:
        if s.subcategories is not None:
            for sub in sorted(s.subcategories):
                out[f"{s.category}: {sub}"] = selector(s.category, sub)
        elif s.excluding:
            muestra = ", ".join(sorted(s.excluding)[:3])
            out[f"{s.category} (todo salvo {len(s.excluding)} subcategorías, p. ej. {muestra})"] = s
        else:
            out[f"{s.category}{TODA_LA_CATEGORIA}"] = s
    return out


def available_pairs(counts: CellCounts) -> Dict[str, Selector]:
    """(categoría: subcategoría) que existen en los datos, sin las categorías de contexto de OSM (edificios, transporte...),
    que no son comercios. Sirven para AÑADIR competencia a un perfil.

    `alojamiento` es la excepción y está a propósito: desde la fase 2 es a la vez categoría de contexto y categoría
    del recolector (ver `poi_client.CATEGORY_TAGS`). Si se filtrara solo por `CONTEXTO`, el usuario no podría ver ni
    ajustar la competencia de su propio perfil de alojamiento, que son precisamente los hoteles."""
    recolectadas = set(CATEGORY_TAGS)
    out: Dict[str, Selector] = {}
    for categoria, sub in counts.pairs():
        if (categoria in CONTEXTO and categoria not in recolectadas) or counts.arrays[(categoria, sub)].sum() <= 0:
            continue
        out[f"{categoria}: {sub}" if sub else f"{categoria}: (sin subcategoría)"] = (
            selector(categoria, sub) if sub else Selector(categoria, frozenset({""}))
        )
    return out


def competition_options(base: BusinessProfile, counts: CellCounts):
    """(opciones, por defecto directa, por defecto indirecta): `opciones` es etiqueta → selector, con la competencia por
    defecto del perfil y todo lo que se puede añadir; los otros dos son las etiquetas por defecto de cada tipo."""
    directa = expand_selectors(base.competencia_directa)
    indirecta = expand_selectors(base.competencia_indirecta)
    opciones = {**available_pairs(counts), **indirecta, **directa}
    return opciones, list(directa), list(indirecta)


def same_profile(a: BusinessProfile, b: BusinessProfile) -> bool:
    """¿Definen lo mismo? Compara los elementos atómicos de la competencia, y los segmentos y proveedores como conjuntos."""
    return (
        _elementos(a.competencia_directa) == _elementos(b.competencia_directa)
        and _elementos(a.competencia_indirecta) == _elementos(b.competencia_indirecta)
        and set(a.segmentos) == set(b.segmentos)
        and set(a.proveedores) == set(b.proveedores)
    )


def custom_profile(
    base: BusinessProfile,
    opciones: Dict[str, Selector],
    directa: Sequence[str],
    indirecta: Sequence[str],
    segmentos: Sequence[str],
    proveedores: Sequence[str],
) -> Tuple[BusinessProfile, List[str]]:
    """Perfil con los ajustes del usuario y los avisos que corresponden. Si no cambia nada respecto al por defecto,
    devuelve el perfil por defecto (no personalizado) y ningún aviso.

    Un elemento elegido como competencia directa e indirecta a la vez cuenta solo como directa (si no, se contaría dos
    veces); se avisa."""
    avisos: List[str] = []
    en_ambas = [e for e in directa if e in set(indirecta)]
    if en_ambas:
        avisos.append(
            "Elegiste como competencia directa e indirecta a la vez: "
            + ", ".join(en_ambas)
            + ". Cuenta solo como directa."
        )
    ind = [e for e in indirecta if e not in set(directa)]
    perfil, extra = apply_overrides(
        base,
        competencia_directa=tuple(opciones[e] for e in directa),
        competencia_indirecta=tuple(opciones[e] for e in ind),
        segmentos=tuple(segmentos),
        proveedores=tuple(proveedores),
    )
    avisos += extra
    if same_profile(perfil, base) and not avisos:
        return base, []
    return perfil, avisos


def deviation(perfil: BusinessProfile, base: BusinessProfile) -> float:
    """Fracción de la competencia por defecto que el perfil ya no incluye (ver business_profiles.desviacion_competencia)."""
    return desviacion_competencia(perfil, base)


# ---------------------------------------------------------------------------
# Panorama con el perfil elegido
# ---------------------------------------------------------------------------
def gap_table(guardado: pd.DataFrame, categoria: str) -> Tuple[Optional[pd.DataFrame], str, bool]:
    """Brecha precalculada de `categoria` desde panorama.csv: (tabla indexada por cell_id, modelo, validada). Si esa
    categoría no tiene brecha, (None, '', False)."""
    sub = guardado[guardado["perfil"] == categoria]
    if sub.empty or sub["esperado"].isna().all():
        return None, "", False
    return (
        sub.set_index("cell_id")[list(COLUMNAS_BRECHA)],
        str(sub["modelo_brecha"].iloc[0]),
        bool(sub["brecha_validada"].iloc[0]),
    )


# Oferta de local industrial: naves y edificios industriales cartografiados (categoría de contexto `edificio`).
#
# Es lo que quedó de la «logística» de la fase 2 cuando se midió lo que hay. Como CATEGORÍA de negocio no se sostiene:
# en toda la rejilla hay 1 POI `logistics`, 1 `storage_rental`, 1 `wholesale`, 3 `trade` y 2 `truck`, ocho en total, y
# una lente de competencia sobre ocho POIs no dice nada. Lo que sí hay en cantidad son EDIFICIOS: 466 industriales y
# 13 naves. Eso no es competencia ni mercado ni proveedores, así que NO es una cuarta lente: es un dato de la celda,
# como `pois_vecindad`, y responde a otra pregunta —«¿hay nave por aquí?»— no a «¿cuánta competencia tengo?».
#
# Se calcula en la VISTA y no en `panorama.build_panorama` a propósito: así no cambia el esquema de `panorama.csv`
# publicado ni hay que relajar el guardia de fidelidad de `tools/resplit_panorama_categories.py`. Sale del
# `cell_counts.csv` publicado, que ya trae esas columnas del contexto de OSM.
NAVES: Tuple[Selector, ...] = (selector("edificio", "warehouse", "industrial"),)


def attach_naves(vista: pd.DataFrame, counts: CellCounts) -> pd.DataFrame:
    """Añade `naves_vecindad` (naves y edificios industriales en la celda y su anillo) y su percentil.

    Mismo radio que las lentes y que `pois_vecindad`: la celda más sus 8 vecinas, para que una nave justo al otro lado
    del límite de la celda no desaparezca."""
    if vista.empty or "fila" not in vista or "col" not in vista:
        return vista
    matriz = counts.grid(NAVES)
    filas, cols = vista["fila"].to_numpy(), vista["col"].to_numpy()
    vista = vista.copy()
    vista["naves_vecindad"] = (grid.ring_sum(matriz, 0) + grid.ring_sum(matriz, 1))[filas, cols]
    vista["pct_naves_vecindad"] = percentile_rank(vista["naves_vecindad"])
    return vista


def compute_view(counts: CellCounts, perfil: BusinessProfile, guardado: pd.DataFrame, categoria: str) -> pd.DataFrame:
    """Panorama de las celdas activas con `perfil`, recalculado desde los conteos, con la brecha precalculada de la
    categoría (que no depende del perfil), más la oferta de local industrial de cada celda (ver `attach_naves`)."""
    brecha, modelo, validada = gap_table(guardado, categoria)
    return attach_naves(build_panorama(counts, perfil, brecha, modelo, validada), counts)


def _pasa_mercado_y_confianza(vista: pd.DataFrame) -> pd.Series:
    """Las dos condiciones de la ★ que no son la competencia."""
    return (vista["pct_mercado_total"] >= UMBRAL_MERCADO_ALTO) & (vista["confianza_nivel"] != "baja")


def opportunity_mask(vista: pd.DataFrame) -> pd.Series:
    """Celdas de mercado alto y competencia baja: percentil de mercado ≥ 0,75, confianza no baja y, de competencia
    directa, ningún competidor o percentil ≤ 0,25. Es un FILTRO, no un puntaje: lo que se pide, a la vista.

    El «ningún competidor» va aparte porque el percentil de los empates es el rango medio: si más de la mitad de las
    celdas está a cero, ese empate cae por encima de 0,25 y, solo con el percentil, ninguna celda de la categoría podía
    llevar ★ (leisure, mall, taller y alojamiento). No se cambia `percentile_rank`, que también alimenta el umbral de
    mercado. En las categorías con muchos ceros la condición de competencia se vuelve «sin competidores» y puede dejar
    pasar demasiado: es la máscara CRUDA, lo que la pantalla marca es `star_mask`."""
    competencia_baja = (vista["competencia_directa"] == 0) | (
        vista["pct_competencia_directa"] <= UMBRAL_COMPETENCIA_BAJA
    )
    return _pasa_mercado_y_confianza(vista) & competencia_baja


def star_counts(vista: pd.DataFrame) -> Tuple[int, int]:
    """(celdas que cumplen el filtro, celdas que pasan mercado y confianza): el numerador y el denominador con los que
    se decide si la ★ discrimina. Sobre toda la vista, no sobre una zona: es una propiedad de la categoría."""
    return int(opportunity_mask(vista).sum()), int(_pasa_mercado_y_confianza(vista).sum())


def motivo_estrella_no_discrimina(vista: pd.DataFrame) -> str:
    """Por qué la ★ no señala nada en esta vista, con sus cifras, o cadena vacía si sí discrimina. Sin ninguna celda de
    mercado alto y confianza suficiente no hay nada que juzgar (ni ★ ni aviso).

    Dice primero lo que de verdad dispara la regla (cuántas celdas dejaría pasar el filtro). El empate a cero solo se
    nombra como causa si las celdas sin competidor bastan por sí solas para superar el límite: con un perfil reponderado
    se puede pasar de él solo por el percentil, y culpar entonces a los ceros sería falso."""
    marcadas, candidatas = star_counts(vista)
    if not candidatas or marcadas / candidatas <= UMBRAL_NO_DISCRIMINA:
        return ""
    motivo = (
        f"el filtro dejaría pasar {_miles(marcadas)} de las {_miles(candidatas)} celdas de mercado alto y confianza "
        f"suficiente ({marcadas / candidatas:.1%}; el límite es {UMBRAL_NO_DISCRIMINA:.1%})"
    )
    sin = vista["competencia_directa"] == 0
    sin_marcadas = int((opportunity_mask(vista) & sin).sum())
    if sin_marcadas / candidatas > UMBRAL_NO_DISCRIMINA:
        motivo += (
            ". La causa son las celdas sin ningún competidor directo, que cuentan como competencia baja: son "
            f"{_miles(int(sin.sum()))} de {_miles(len(vista))} ({sin.mean():.1%}) y, solo ellas, ya suman "
            f"{_miles(sin_marcadas)} de esas {_miles(candidatas)}"
        )
    return motivo


def _miles(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def star_mask(vista: pd.DataFrame) -> pd.Series:
    """Celdas que llevan ★ en pantalla y en el CSV: las de `opportunity_mask`, o ninguna si el filtro no discrimina."""
    mascara = opportunity_mask(vista)
    return mascara & False if motivo_estrella_no_discrimina(vista) else mascara


def cell_label(cell_id: str, fila: pd.Series) -> str:
    """Etiqueta de la celda para elegirla: «Triq il-Kbira, Birkirkara · r23c20»."""
    return f"{place_label(fila)} · {cell_id}"


# ---------------------------------------------------------------------------
# Lugar, celdas por zona y exportación
# ---------------------------------------------------------------------------
MAX_FILAS_TABLA = 15
FUENTE_DATOS = "© colaboradores de OpenStreetMap (ODbL)"


def attach_places(vista: pd.DataFrame, lugares: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Añade `calle` (la vía con nombre más cercana) y `localidad` (el consejo local de OSM), vacías si no se conocen.
    Sin `lugares` (archivo ausente o alterado) ambas quedan vacías y la pantalla rotula con la zona de referencia."""
    out = vista.copy()
    for col in ("localidad", "calle"):
        disponible = lugares is not None and col in lugares
        out[col] = lugares[col].reindex(out.index).fillna("") if disponible else ""
    return out


AVISO_CERCANA = "Borde en tierra: la celda solo toca la costa"


def attach_coast(vista: pd.DataFrame, costa: Optional[pd.Series]) -> pd.DataFrame:
    """Añade `costa` (`tierra` o `cercana`) a cada celda; vacía si no se conoce (archivo ausente o alterado)."""
    out = vista.copy()
    out["costa"] = costa.reindex(out.index).fillna("") if costa is not None else ""
    return out


def coast_hover(fila: pd.Series) -> str:
    """Línea de aviso para el hover de una celda `cercana` («<br>…»), o cadena vacía para el resto. Se marca porque cuenta
    en el panorama pero parte de su superficie es agua: sus conteos no son los de una celda de tierra entera."""
    return f"<br>{AVISO_CERCANA}" if fila.get("costa", "") == "cercana" else ""


def place_label(fila: pd.Series) -> str:
    """Dónde está la celda, en palabras: «Triq il-Kbira, Birkirkara». Sin calle, solo la localidad; sin ninguna de las
    dos (celdas de mar o sin vías con nombre cerca), la zona de referencia."""
    calle = fila.get("calle", "") if hasattr(fila, "get") else ""
    localidad = fila.get("localidad", "") if hasattr(fila, "get") else ""
    calle = calle if isinstance(calle, str) else ""
    localidad = localidad if isinstance(localidad, str) else ""
    if calle and localidad:
        return f"{calle}, {localidad}"
    return calle or localidad or f"cerca de {fila['zona_cercana']}"


def map_link(lat: float, lon: float) -> str:
    return f"https://www.openstreetmap.org/?mlat={lat:.5f}&mlon={lon:.5f}#map=18/{lat:.5f}/{lon:.5f}"


def zone_cells(vista: pd.DataFrame, zona: str) -> pd.Series:
    """Máscara de las celdas cuyo centro está a `RADIO_ZONA_M` o menos del centro de la zona. Una celda puede caer en
    varias zonas (Msida, Gzira, Sliema y St Julian's están a menos de 1,5 km entre sí): no se reparte."""
    if zona not in LOCATIONS:
        raise ValueError(f"Zona desconocida: {zona!r}")
    loc = LOCATIONS[zona]
    d = grid.haversine_m(loc.latitude, loc.longitude, vista["lat"].to_numpy(), vista["lon"].to_numpy())
    return pd.Series(d <= RADIO_ZONA_M, index=vista.index)


def candidate_cells(vista: pd.DataFrame, zona: Optional[str] = None) -> pd.DataFrame:
    """Celdas para revisar primero: las de la zona (todas si `zona` es None) con confianza no baja, ★ primero y luego por
    mercado de mayor a menor. NO es un puntaje: ★ es el filtro de siempre y el resto, solo el orden de una lente. Trae
    `oportunidad` (bool)."""
    dentro = zone_cells(vista, zona) if zona else pd.Series(True, index=vista.index)
    sub = vista[dentro & (vista["confianza_nivel"] != "baja")].copy()
    sub["oportunidad"] = star_mask(vista).reindex(sub.index)
    return sub.sort_values(["oportunidad", "mercado_total"], ascending=[False, False], kind="stable")


def candidates_table(sub: pd.DataFrame) -> pd.DataFrame:
    """Tabla legible de `candidate_cells`, indexada por cell_id. Sin las columnas de lugar (vista sin `attach_places`)
    rotula con la zona de referencia."""
    tabla = pd.DataFrame(
        {
            "★": sub["oportunidad"].map({True: "★", False: ""}),
            "Lugar": sub.apply(place_label, axis=1) if len(sub) else pd.Series(dtype=str),
            "Competencia directa": sub["competencia_directa"],
            "Mercado (0-1)": sub["mercado_total"],
            "Proveedores": sub["proveedores_total"],
            "Confianza": sub["confianza_nivel"],
            "Mapa": [map_link(la, lo) for la, lo in zip(sub["lat"], sub["lon"])],
        },
        index=sub.index,
    )
    tabla.index.name = "Celda"
    return tabla


def zone_summary(vista: pd.DataFrame) -> pd.DataFrame:
    """Las lentes resumidas por zona (celdas a `RADIO_ZONA_M` o menos): celdas activas, cuántas son ★, mediana de cada
    lente y confianza media. Indexada por zona. Mediana, no suma: las zonas tienen distinto número de celdas. Donde la ★
    no discrimina la columna lleva «—»: un 0 se leería como «aquí no hay oportunidades»."""
    estrella, sin_estrella = star_mask(vista), bool(motivo_estrella_no_discrimina(vista))
    filas = {}
    for zona in LOCATIONS:
        dentro = zone_cells(vista, zona)
        sub = vista[dentro]
        filas[zona] = {
            "Celdas activas": int(dentro.sum()),
            "Celdas ★": "—" if sin_estrella else int(estrella[dentro].sum()),
            "Competencia directa (mediana)": sub["competencia_directa"].median(),
            "Mercado (índice mediano)": sub["mercado_total"].median(),
            "Proveedores (mediana)": sub["proveedores_total"].median(),
            "Confianza (media, 0-1)": sub["confianza"].mean(),
        }
    out = pd.DataFrame.from_dict(filas, orient="index")
    out.index.name = "Zona"
    return out


# Lente de celda → nombre de la columna por zona que consume el puntaje (src/location_scoring.py).
LENTES_POR_ZONA = {
    "mercado_total": "mercado_mediana",
    "proveedores_total": "proveedores_mediana",
    "proveedores_diversidad": "diversidad_mediana",
}


def zone_lens_medians(vista: pd.DataFrame) -> pd.DataFrame:
    """Mediana de cada lente entre las celdas de cada zona, con los nombres que espera el puntaje por zona.

    Mediana y no suma: las zonas tienen muy distinto número de celdas, y una suma premiaría a la más extensa en vez de
    a la mejor. Una zona sin celdas con dato queda en NaN, que el puntaje trata como «no lo sabemos», no como cero."""
    filas = {}
    for zona in LOCATIONS:
        sub = vista[zone_cells(vista, zona)]
        filas[zona] = {
            destino: (sub[origen].median() if origen in sub else np.nan) for origen, destino in LENTES_POR_ZONA.items()
        }
    out = pd.DataFrame.from_dict(filas, orient="index")
    out.index.name = "zone_name"
    return out


def export_frame(vista: pd.DataFrame, ids: Sequence[str], perfil: BusinessProfile) -> pd.DataFrame:
    """Filas de `ids` listas para exportar: identificación, lentes y percentiles del perfil usado, confianza y enlace."""
    sub = vista.loc[[i for i in ids if i in vista.index]]
    # Qué columnas salen se decide sobre TODA la vista, no sobre las celdas elegidas: si no, el encabezado cambiaría de
    # una exportación a otra (una lente vacía solo en esas celdas desaparecería) y dos CSV no se podrían juntar.
    lentes = [
        c for c in sub.columns if c.startswith(("competencia_", "mercado_", "proveedores_")) and vista[c].notna().any()
    ]
    pcts = [c for c in sub.columns if c.startswith("pct_")]
    out = pd.DataFrame(index=sub.index)
    out["calle"] = sub["calle"] if "calle" in sub else ""
    out["localidad"] = sub["localidad"] if "localidad" in sub else ""
    out["zona_referencia"], out["dist_zona_m"] = sub["zona_cercana"], sub["dist_zona_m"]
    out["lat"], out["lon"] = sub["lat"], sub["lon"]
    # `naves_vecindad` va con los datos de celda (no es una lente) pero TIENE que salir si sale su percentil: un
    # `pct_` sin su columna base deja un CSV en el que no se puede comprobar de dónde viene el número. Lo cazó el
    # test que fija que cada percentil conserva su base.
    de_celda = ["confianza", "confianza_nivel", "pois_vecindad"]
    de_celda += [c for c in ("naves_vecindad",) if c in sub.columns]
    out = pd.concat([out, sub[lentes + pcts + de_celda]], axis=1)
    # Vacía, no False, donde la ★ no discrimina: un False se leería como «esta celda no es oportunidad».
    out["oportunidad_estrella"] = pd.NA if motivo_estrella_no_discrimina(vista) else star_mask(vista).reindex(sub.index)
    out["perfil"], out["perfil_personalizado"] = perfil.nombre, bool(perfil.personalizado)
    out["enlace_mapa"] = [map_link(la, lo) for la, lo in zip(sub["lat"], sub["lon"])]
    out["fuente"] = FUENTE_DATOS
    out.index.name = "cell_id"
    return out


def export_csv(df: pd.DataFrame) -> bytes:
    """CSV en UTF-8 con BOM (Excel lee bien los acentos). Las coordenadas van con 6 decimales (~0,1 m): con `%.6g` como el
    resto de cifras perderían ~10 m."""
    df = df.copy()
    for col in ("lat", "lon"):
        if col in df:
            df[col] = df[col].map("{:.6f}".format)
    return df.to_csv(float_format="%.6g", lineterminator="\n").encode("utf-8-sig")


def layer_values(vista: pd.DataFrame, capa: str) -> Tuple[pd.Series, str]:
    """(valores, título) de la capa del mapa. La de brecha es la brecha relativa, en desviaciones típicas."""
    if capa == CAPA_BRECHA:
        return vista["brecha_relativa"], "Brecha relativa"
    columna, _ = CAPAS[capa]
    return vista[columna], capa.split(" (")[0]


def layer_color(vista: pd.DataFrame, capa: str, por_percentil: bool = False) -> Tuple[pd.Series, str]:
    """(valores, título de la barra de color) con que se PINTA la capa; el valor que se DICE (hover) sigue siendo el de
    `layer_values`. Con `por_percentil` se pinta la columna `pct_*` que `CAPAS` empareja con cada lente.

    Es la columna `pct_*` de la propia vista y no la del `panorama.csv` guardado, a propósito: la vista recalcula los
    percentiles sobre las celdas que se ven (sin las del mar) y con el perfil del usuario, y `opportunity_mask` (la ★)
    lee esa misma columna. Pintar los guardados (sobre todas las celdas activas, con el perfil por defecto) haría que el
    color y la ★ salieran de poblaciones distintas. La brecha no tiene percentil: se pinta siempre con su valor.

    Aun así, en competencia el color y la ★ no dicen lo mismo: una celda sin competidores lleva ★ aunque su percentil
    (el rango medio del empate a cero) pase de 0,25. Hoy se nota apenas: el máximo que lleva ★ es 0,2529 (`leisure`,
    datos del 27-dic-2026), porque donde el empate llega a 0,35 (`mall`, `taller`) la ★ no se marca. El color es la
    posición entre celdas; la ★ además acepta el cero."""
    valores, titulo = layer_values(vista, capa)
    if not por_percentil or capa == CAPA_BRECHA:
        return valores, titulo
    return (
        vista[CAPAS[capa][1]],
        f"{titulo}<br>percentil",
    )  # dos líneas: la línea más larga es la de siempre y la barra no ensancha


def available_layers(vista: pd.DataFrame) -> List[str]:
    """Capas con datos: se omite la que es toda NaN y la brecha si la categoría no la tiene."""
    capas = [c for c, (col, _) in CAPAS.items() if col in vista and vista[col].notna().any()]
    if vista["brecha_relativa"].notna().any():
        capas.append(CAPA_BRECHA)
    return capas


def segment_names() -> List[str]:
    return list(SEGMENTOS_POI)


def supplier_names() -> List[str]:
    return list(PROVEEDORES_POI)
