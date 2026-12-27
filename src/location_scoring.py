"""Puntuación de zonas para apoyar la decisión de dónde abrir un negocio.

Qué es y qué NO es: es un ranking por criterios explícitos (demanda,
competencia, accesibilidad), no un modelo predictivo de machine learning —
no existen datos históricos de resultados de negocio (ventas, cierres,
supervivencia) con los que entrenar algo así. Es la técnica estándar para
este tipo de problema: análisis de decisión multicriterio (MCDA), en su
variante más simple, suma ponderada sobre criterios normalizados.

Las 3 dimensiones, con lo que ya existe en el proyecto:
    - demanda:       población de la zona (zone_demographics, ya reconciliada
                      a un año común — ver src/demographics_extraction.py)
    - competencia:    cuántos POIs de la categoría elegida hay cerca de la
                      zona (tabla `pois`, Overpass)
    - accesibilidad:  qué tan bien conectada está la zona con el resto
                      (route_measurements, vía get_all_routes_statistics,
                      solo OpenRouteService: ver src/fuentes.py)

Corrección conocida: Overpass ve ~61% de los restaurantes reales que ve
Foursquare (FOOD_DRINK_OSM_COVERAGE, más abajo; medido en
tools/compare_overpass_foursquare.py, en los únicos puntos donde Foursquare
no estaba topado en 50 resultados). Para la categoría food_drink, el conteo
de competencia se corrige dividiendo por ese factor — un solo número por
zona, marcado como corregido, no como observado directo. La constante es la
única fuente del valor: si se vuelve a medir, se cambia solo allí.
"""

import logging
import math
from dataclasses import dataclass
from typing import Dict, Optional, Sequence, Tuple

import pandas as pd

from src import coste_zona as cz
from src.fuentes import FUENTE_ACCESIBILIDAD
from src.locations import LOCATIONS
from src.ml.extension import RADIO_ZONA_M
from src.ml.text_hibrido import interpretar

logger = logging.getLogger(__name__)

# MEDICIÓN LOCAL (Malta), NO es configuración: en otra ciudad este número es DESCONOCIDO, no una opción.
# No es reproducible desde el repositorio (el log que necesita no se versiona; docs/REPLICABILIDAD.md §5).
# Medido en tools/compare_overpass_foursquare.py, sección A1 (círculos donde
# Foursquare no estaba topado en 50 resultados, único punto de comparación
# confiable) — no es una constante universal, es una observación puntual de
# Malta y puede no generalizar igual a zonas mucho más densas que donde se
# midió (cerca de Marsaskala, la menos densa de las 7).
FOOD_DRINK_OSM_COVERAGE = 0.611

DEFAULT_POI_RADIUS_M = RADIO_ZONA_M  # mismo radio que foursquare_client.py; el recolector pide al menos hasta aquí
DEFAULT_ROUTE_HOURS = 24 * 365 * 10  # "todo el histórico" (ver analyst_dashboard.py)


@dataclass(frozen=True)
class Criterio:
    """Una dimensión del puntaje: de qué columna sale, hacia dónde es mejor y cómo se le explica al usuario.

    `invertir` dice que MENOS es mejor (competencia, tiempo de viaje, coste). Al normalizar se le da la vuelta, así que
    todas las columnas acaban orientadas igual —más alto = mejor para el negocio— y los pesos se leen siempre como
    «cuánto me importa esto», sin convenciones de signo que recordar."""

    clave: str
    etiqueta: str  # para el deslizador, donde cabe el matiz
    corta: str  # para los encabezados de tabla, donde no
    columna: str
    invertir: bool
    peso_defecto: float
    ayuda: str


# Las tres primeras salen de la base (demografía, POIs, rutas). Las tres siguientes son lentes del panorama por celda,
# agregadas por zona: existen solo si data/ml/ está disponible, y usan el perfil POR DEFECTO de la categoría. El coste
# sale de un artefacto local que no se versiona (src/coste_zona.py): sin él no existe. Pesa 0,15, por debajo de
# población y competencia, porque es un proxy de venta residencial y no el alquiler de un local.
CRITERIOS = (
    Criterio(
        "demanda",
        "Población (censo)",
        "Población",
        "demanda",
        False,
        0.30,
        "Habitantes de la zona, de las cifras oficiales ya reconciliadas a un año común.",
    ),
    Criterio(
        "competencia",
        "Evitar competencia",
        "Baja competencia",
        "competencia",
        True,
        0.25,
        "Negocios de la misma categoría a 1.500 m del centro de la zona. Menos es mejor.",
    ),
    Criterio(
        "accesibilidad",
        "Accesibilidad",
        "Accesibilidad",
        "tiempo_viaje_prom",
        True,
        0.20,
        "Tiempo de viaje medio, sin tráfico en vivo (OpenRouteService), de las rutas que tocan la zona. Menos es mejor.",
    ),
    Criterio(
        "mercado",
        "Mercado por segmento (proxy OSM)",
        "Mercado por segmento",
        "mercado_mediana",
        False,
        0.10,
        "Cuánto de lo que genera tus clientes (residentes, oficinistas, estudiantes, turistas, vida nocturna) hay en "
        "las celdas de la zona. Es un proxy de OpenStreetMap, NO el censo: mide otra cosa que la población.",
    ),
    Criterio(
        "proveedores",
        "Proveedores cerca",
        "Proveedores",
        "proveedores_mediana",
        False,
        0.10,
        "Proveedores del tipo que le importa a la categoría, en las celdas de la zona.",
    ),
    Criterio(
        "diversidad",
        "Diversidad de proveedores",
        "Diversidad",
        "diversidad_mediana",
        False,
        0.05,
        "Qué fracción de los tipos de proveedor están presentes. Distingue «muchos de lo mismo» de «surtido completo».",
    ),
    # La pantalla sustituye etiqueta y ayuda por las del manifiesto, que llevan el año (coste_zona.con_texto).
    Criterio(
        "coste",
        "Coste bajo: precio de venta residencial, no alquiler (proxy experimental)",
        # La corta también dice «venta» y «residencial»: es lo que se lee en el resumen, el gráfico y las tablas, antes
        # de llegar al aviso, y «coste» a secas se entendería como el alquiler del local.
        "Venta residencial barata (proxy)",
        cz.COLUMNA,
        True,
        0.15,
        "Nivel relativo de precios de venta de vivienda en la localidad (experimental). No es el alquiler de un local.",
    ),
)
POR_CLAVE = {c.clave: c for c in CRITERIOS}


def criterios_disponibles(features: pd.DataFrame) -> Tuple[Criterio, ...]:
    """Los criterios que esta tabla puede puntuar: su columna existe y alguna zona tiene dato. Sin `data/ml/` quedan
    solo los tres de la base, y la pantalla ofrece esos."""
    return tuple(c for c in CRITERIOS if c.columna in features and features[c.columna].notna().any())


def pesos_por_defecto(criterios: Sequence[Criterio]) -> Dict[str, float]:
    """Los pesos de fábrica de esos criterios, renormalizados para sumar 1: si faltan las lentes del panorama, los tres
    de la base se reparten el total en la misma proporción."""
    total = sum(c.peso_defecto for c in criterios)
    if total <= 0:
        return {c.clave: 1 / len(criterios) for c in criterios} if criterios else {}
    return {c.clave: c.peso_defecto / total for c in criterios}


# Renormalizados, para que `score_zones` los acepte: los `peso_defecto` de todos los criterios suman más de 1.
DEFAULT_WEIGHTS = pesos_por_defecto(CRITERIOS)


def _haversine_m(lat1, lon1, lat2, lon2) -> float:
    p = math.pi / 180
    a = (
        math.sin((lat2 - lat1) * p / 2) ** 2
        + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    )
    return 2 * 6371000 * math.asin(math.sqrt(a))


def zone_demand(db) -> pd.DataFrame:
    """Población por zona (`zone_demographics`, ya reconciliada a un año
    común — ver --reconcile en demographics_extraction.py). Una zona sin
    demografía cargada queda con NaN, no con 0 — 0 significaría "sin
    demanda", que es una afirmación distinta a "no lo sabemos"."""
    demo = db.get_demographics()
    rows = []
    for zone in LOCATIONS:
        match = demo[demo.zone_name == zone] if not demo.empty else demo
        rows.append({"zone_name": zone, "demanda": float(match.iloc[0]["population"]) if len(match) else float("nan")})
    return pd.DataFrame(rows).set_index("zone_name")


def zone_competition(db, category: str, radius_m: float = DEFAULT_POI_RADIUS_M) -> pd.DataFrame:
    """Cuántos POIs de `category` (una de las 7 de Overpass) hay dentro de
    `radius_m` del centro de cada zona. Para food_drink, corrige por
    FOOD_DRINK_OSM_COVERAGE (ver docstring del módulo) y deja constancia en
    `metodo`."""
    if radius_m > RADIO_ZONA_M:
        logger.warning(
            f"Radio de {radius_m:.0f} m mayor que {RADIO_ZONA_M} m: el recolector solo garantiza POIs hasta ahí, así que "
            "las zonas cercanas al borde pueden contar competidores de menos"
        )
    pois = db.get_pois(categories=[category])
    corregido = category == "food_drink"
    rows = []
    for zone, loc in LOCATIONS.items():
        if pois.empty:
            crudo = 0
        else:
            dist = pois.apply(lambda r: _haversine_m(loc.latitude, loc.longitude, r.latitude, r.longitude), axis=1)
            crudo = int((dist <= radius_m).sum())
        valor = crudo / FOOD_DRINK_OSM_COVERAGE if corregido else crudo
        rows.append(
            {
                "zone_name": zone,
                "competencia": valor,
                "competencia_cruda": crudo,
                "metodo_competencia": "corregido_por_cobertura" if corregido else "observado",
            }
        )
    return pd.DataFrame(rows).set_index("zone_name")


def zone_accessibility(db, hours: int = DEFAULT_ROUTE_HOURS) -> pd.DataFrame:
    """Tiempo de viaje promedio de las rutas que tocan cada zona (como
    origen o como destino) — un proxy de qué tan conectada está. Se usa
    get_all_routes_statistics(), que ya existe y agrega en una sola
    consulta (ver la corrección de rendimiento de los dashboards).

    Solo ORS: la accesibilidad es estructural (cómo de lejos está la zona), no el atasco del momento, y mezclar
    fuentes haría depender el valor de la proporción de mediciones que haya de cada una. Una base sin mediciones de ORS
    deja el criterio sin dato; no se sustituye en silencio por TomTom."""
    stats = db.get_all_routes_statistics(hours=hours, fuente=FUENTE_ACCESIBILIDAD)
    rows = []
    for zone in LOCATIONS:
        touching = stats[(stats.origin == zone) | (stats.destination == zone)]
        rows.append(
            {
                "zone_name": zone,
                "tiempo_viaje_prom": float(touching["avg_travel_time"].mean()) if len(touching) else float("nan"),
            }
        )
    return pd.DataFrame(rows).set_index("zone_name")


def _normalize_minmax(series: pd.Series) -> pd.Series:
    """0-1. Una columna sin variación (todas las zonas iguales, o ninguna
    zona con dato) no debe dividir por 0 y tampoco debe leerse como "todas
    en el peor caso" -> se deja en 0.5 para las zonas que sí tienen valor.
    Las zonas SIN dato (NaN) se conservan como NaN aquí — se resuelven en
    score_zones(), donde "no lo sabemos" se trata como neutral (0.5), no
    como el peor resultado posible (0)."""
    lo, hi = series.min(), series.max()
    if pd.isna(lo) or pd.isna(hi) or hi == lo:
        return series.apply(lambda v: 0.5 if pd.notna(v) else v)
    return (series - lo) / (hi - lo)


def build_zone_features(
    db,
    category: str,
    radius_m: float = DEFAULT_POI_RADIUS_M,
    hours: int = DEFAULT_ROUTE_HOURS,
    medianas: Optional[pd.DataFrame] = None,
) -> pd.DataFrame:
    """Una fila por zona con los criterios crudos (sin normalizar).

    `medianas`: las lentes del panorama ya agregadas por zona (ver panorama_view.zone_lens_medians). Sin ellas la tabla
    trae solo los tres criterios de la base y el puntaje usa esos."""
    df = zone_demand(db).join(zone_competition(db, category, radius_m)).join(zone_accessibility(db, hours))
    if medianas is not None:
        df = df.join(medianas)
    df["categoria"] = category
    return df


def unir_coste(features: pd.DataFrame, coste: cz.CosteZona) -> pd.DataFrame:
    """La tabla por zona con la columna del coste, si el artefacto local está completo; si no, la tabla tal cual. Es el
    único sitio donde se une, para que la pantalla y `recommend_for_category` no puedan puntuar tablas distintas."""
    return features if coste.valores is None else features.join(coste.valores)


def score_zones(features: pd.DataFrame, weights: Optional[Dict[str, float]] = None) -> pd.DataFrame:
    """Normaliza y combina los criterios disponibles. Los de «menos es mejor» se invierten (1 - normalizado) antes de
    ponderar, así todos quedan orientados igual.

    Sin `weights` usa los de fábrica de los criterios disponibles, renormalizados: una tabla sin las lentes del
    panorama se puntúa con los tres de la base, sin que el usuario tenga que saberlo. Con `weights` explícitos, nombrar
    un criterio que esta tabla no puede puntuar NO es un error: se anota un `warning` en el log, se deja fuera y los
    demás se reparten su peso, así que el orden puede diferir del que se pidió y quien llama solo lo sabe por el log (o
    mirando qué columnas `peso_<clave>` vuelven). Sí se lanza `ValueError` si los pesos pedidos no suman 1, si ninguno
    de los nombrados tiene datos o si los que quedan suman cero.

    Añade, por cada criterio puntuado, `<clave>_norm` (0-1, ya orientado) y `aporte_<clave>` (peso × normalizado), para
    que la pantalla pueda enseñar de dónde sale cada puntaje en vez de un número suelto. Añade también `peso_<clave>`:
    el peso efectivo (tras renormalizar y quitar los criterios sin datos), constante en todas las filas, de modo que
    `aporte_<clave> = peso_<clave> × <clave>_norm` (con 0,5 donde falta el dato) se pueda comprobar leyendo solo el
    resultado."""
    disponibles = criterios_disponibles(features)
    if weights is None:
        weights = pesos_por_defecto(disponibles)
    if not weights:
        raise ValueError("No hay ningún criterio con datos para puntuar las zonas")
    if abs(sum(weights.values()) - 1.0) > 1e-6:
        raise ValueError(f"Los pesos deben sumar 1.0 (suman {sum(weights.values())})")
    # Un criterio del que esta tabla no sabe nada (p. ej. accesibilidad sin rutas guardadas) se deja fuera y el resto se
    # reparte su peso: puntuarlo con 0,5 para todas las zonas sería inventarse un dato. Se anota en el log, y la
    # pantalla no llega aquí con criterios que no haya ofrecido.
    claves = {c.clave for c in disponibles}
    omitidos = sorted(k for k in weights if k not in claves)
    if omitidos:
        logger.warning("Criterios sin datos, se dejan fuera del puntaje: %s", ", ".join(omitidos))
        weights = {k: v for k, v in weights.items() if k in claves}
    if not weights:
        raise ValueError("Ningún criterio de los pedidos tiene datos en esta tabla")
    total = sum(weights.values())
    if total <= 0:
        raise ValueError("Todos los pesos son cero: no hay nada que puntuar")
    weights = {k: v / total for k, v in weights.items()}

    df = features.copy()
    df["score"] = 0.0
    for clave, peso in weights.items():
        criterio = POR_CLAVE[clave]
        norm = _normalize_minmax(df[criterio.columna])
        if criterio.invertir:
            norm = 1 - norm
        df[f"{clave}_norm"] = norm
        # «No lo sabemos» entra como neutral (0.5), no como el peor caso: una zona sin dato no debe hundirse por eso.
        df[f"aporte_{clave}"] = peso * norm.fillna(0.5)
        # El peso que de verdad se usó (ya renormalizado y sin los criterios omitidos), no el que se pidió: es constante
        # en las filas, igual que `criterios_puntuados`, pero así el resultado se explica solo, sin que quien lo lea
        # tenga que reconstruir los pesos que se pasaron.
        df[f"peso_{clave}"] = peso
        df["score"] = df["score"] + df[f"aporte_{clave}"]
    # Cuántos de los criterios puntuados tenían dato real para esa zona, para avisar si un puntaje se apoya en menos
    # información que otro.
    columnas = [POR_CLAVE[k].columna for k in weights]
    df["dimensiones_con_dato"] = df[columnas].notna().sum(axis=1)
    df["criterios_puntuados"] = len(weights)

    return df.sort_values("score", ascending=False)


def filter_zones(scored: pd.DataFrame, zonas: Optional[Sequence[str]]) -> pd.DataFrame:
    """Deja solo las zonas elegidas. Se aplica DESPUÉS de puntuar, a propósito: así el puntaje de cada zona sigue
    midiendo lo mismo (su posición entre las 7) y filtrar solo quita filas. Si normalizáramos sobre el subconjunto, el
    mismo sitio cambiaría de nota según con quién se le compare, que es justo lo que confunde. `None` o vacío no
    filtra."""
    if not zonas:
        return scored
    elegidas = [z for z in zonas if z in scored.index]
    return scored.loc[elegidas].sort_values("score", ascending=False)


_TOL_PENDIENTE = 1e-12  # dos rectas con pendientes más cercanas que esto se tratan como paralelas
_TOL_CORTE = 1e-9  # tolerancia sobre t (no sobre pendientes): dos cortes a menos de esto se tratan como el mismo punto
_TOL_FRONTERA = 1e-9  # una frontera a menos de esto de 0 o de 1 no cuenta como frontera: es el borde del rango


def _limites_de_victoria(zona, nombres, base, pendiente, peso):
    """Dónde, sobre t en [0, 1], la recta de `zona` es la más alta. Devuelve (desde, hasta, quien_gana_antes,
    quien_gana_despues); las dos últimas son None si el rango llega al borde (0 o 1) por ese lado.

    Cada rival j limita a `zona` con UNA desigualdad lineal, `s_zona(t) ≥ s_j(t)`, así que el rango es la intersección de
    semirrectas: un intervalo, sin rejilla y sin cruces que se escapen entre dos puntos. Un rival con pendiente igual
    (rectas paralelas) no la corta nunca. Si dos rivales cortan en el mismo t, gana al otro lado el de mayor puntaje
    justo ahí: el de menor pendiente hacia abajo, el de mayor hacia arriba."""
    inferiores, superiores = [], []
    for j in nombres:
        if j == zona:
            continue
        c, m = base[zona] - base[j], pendiente[zona] - pendiente[j]
        if abs(m) <= _TOL_PENDIENTE:
            continue
        (inferiores if m > 0 else superiores).append((-c / m, j))
    # En t = peso la zona ya es la ganadora (lo comprueba quien llama): los límites no pueden dejarla fuera, y si el
    # ruido de coma flotante lo intentara, se encoge hacia el peso actual en vez de devolver un rango sin ella.
    desde = min(max([0.0] + [t for t, _ in inferiores]), peso)
    hasta = max(min([1.0] + [t for t, _ in superiores]), peso)
    antes = despues = None
    if desde > _TOL_FRONTERA:
        empatados = [j for t, j in inferiores if t >= desde - _TOL_CORTE]
        antes = min(empatados, key=lambda j: (pendiente[j], nombres.index(j)))
    if hasta < 1 - _TOL_FRONTERA:
        empatados = [j for t, j in superiores if t <= hasta + _TOL_CORTE]
        despues = min(empatados, key=lambda j: (-pendiente[j], nombres.index(j)))
    return desde, hasta, antes, despues


def sensibilidad_de_pesos(out: pd.DataFrame, criterios: Sequence[Criterio], zona: str) -> Optional[dict]:
    """Cuánto aguanta la zona ganadora cuando se mueve, de uno en uno, el peso de cada criterio.

    Para cada criterio `k` se lleva su peso a un valor `t` en [0, 1] y los demás se reescalan proporcionalmente
    (`w_i · (1 − t) / (1 − w_k)`) para que sigan sumando 1; dejarlos fijos rompería la suma y los puntajes dejarían de ser
    comparables. Con esa regla el puntaje de cada zona es una RECTA en `t`: `t·A + (1−t)·B`, donde `A` es el normalizado de
    la zona en `k` (0,5 si falta el dato, igual que en `score_zones`) y `B = (score − w_k·A)/(1 − w_k)` es su puntaje con
    el resto reescalado. Como son rectas, los cruces se despejan exactos: no hay rejilla ni resolución que elegir, y no
    puede escaparse un cruce estrecho. Solo se lee `out` (`score`, `<clave>_norm`, `peso_<clave>`): ni base ni
    `build_zone_features`.

    `zona` debe ser la ganadora de `out` (la primera fila): lo que se mide es hasta dónde aguanta ESA. Otra zona de
    `out` lanza `ValueError`, porque un «rango» para quien no gana no respondería a la pregunta; una zona que no está, o
    una sola zona en `out`, devuelve `None` (no hay con quién compararla), igual que `build_comparison`.

    Devuelve `{"zona", "estado", "criterios", "mas_fragil"}`. `estado` es `"ok"` o `"un_criterio"`: con un solo criterio
    puntuado su peso es 1 por construcción y moverlo no deja suma que reescalar, así que no se calcula nada. Cada
    elemento de `criterios` trae `clave`, `etiqueta`, `peso`, `estado` y, si es `"calculada"`:
    - `desde`/`hasta`: el rango de peso en que `zona` sigue ganando (siempre contiene el peso actual);
    - `decide`: False si la ganadora NO cambia para ningún `t` en [0, 1]. Es el caso más tranquilizador: ese criterio, él
      solo, no decide nada. Va marcado aparte para que nadie lo lea como un «rango de 0 a 1» cualquiera;
    - `gana_antes`/`gana_despues`: quién gana por debajo de `desde` / por encima de `hasta` (None si no hay tal lado);
    - `margen` y `sentido` (`"bajar"`/`"subir"`): cuánto peso falta, en esa dirección, para que cambie la ganadora, el más
      cercano de los dos lados; None si no decide.
    Un criterio con `w_k = 1` (el resto con peso 0) no tiene a quién reescalar: queda `"peso_total"`, sin rango.
    `mas_fragil` es la clave del criterio con menor `margen`, o None si ninguno decide.

    Empates: una frontera es el punto donde dos puntajes se igualan y ahí se cede el paso (el rango es cerrado en la
    zona elegida, donde empata todavía se la cuenta como ganadora, como hace el orden de `out`). Rectas idénticas nunca
    se cortan y no limitan. Los cruces fuera de [0, 1] no existen: el peso de un criterio no puede ser negativo ni pasar
    de 1, así que el rango se recorta a [0, 1] y un cruce fuera de él no cuenta como frontera.

    Mide solo la robustez del ORDEN frente a los pesos, moviendo un criterio cada vez. No dice si la recomendación es
    correcta, ni qué pasa si se mueven dos pesos a la vez."""
    if zona not in out.index or len(out) < 2:
        return None
    if zona != out.index[0]:
        raise ValueError(f"Solo se mide la sensibilidad de la ganadora ({out.index[0]}), no la de {zona}")
    puntuados = [c for c in criterios if f"{c.clave}_norm" in out and f"peso_{c.clave}" in out]
    if len(puntuados) < 2:
        return {"zona": zona, "estado": "un_criterio", "criterios": [], "mas_fragil": None}

    nombres = list(out.index)
    resultado = []
    for criterio in puntuados:
        peso = float(out[f"peso_{criterio.clave}"].iloc[0])
        fila = {"clave": criterio.clave, "etiqueta": criterio.corta, "peso": peso}
        if 1 - peso <= _TOL_FRONTERA:
            resultado.append({**fila, "estado": "peso_total"})
            continue
        a = out[f"{criterio.clave}_norm"].fillna(0.5).astype(float)
        b = (out["score"] - peso * a) / (1 - peso)
        base, pendiente = b.to_dict(), (a - b).to_dict()
        desde, hasta, antes, despues = _limites_de_victoria(zona, nombres, base, pendiente, peso)
        margenes = []
        if antes is not None:
            margenes.append((peso - desde, "bajar"))
        if despues is not None:
            margenes.append((hasta - peso, "subir"))
        margen, sentido = min(margenes) if margenes else (None, None)
        resultado.append(
            {
                **fila,
                "estado": "calculada",
                "desde": desde,
                "hasta": hasta,
                "decide": bool(margenes),
                "gana_antes": antes,
                "gana_despues": despues,
                "margen": margen,
                "sentido": sentido,
            }
        )
    con_margen = [r for r in resultado if r.get("margen") is not None]
    fragil = min(con_margen, key=lambda r: r["margen"])["clave"] if con_margen else None
    return {"zona": zona, "estado": "ok", "criterios": resultado, "mas_fragil": fragil}


def recommend_for_category(
    db,
    category: str,
    weights: Optional[Dict[str, float]] = None,
    radius_m: float = DEFAULT_POI_RADIUS_M,
    medianas: Optional[pd.DataFrame] = None,
) -> pd.DataFrame:
    """Features por zona y puntaje para una categoría ya decidida (ya sea interpretada del texto o elegida por el
    usuario). `medianas`: las lentes del panorama por zona, si están disponibles.

    El coste se lee aquí del artefacto local, como hace la pantalla: sin esto, los pesos que ella produce (que incluyen
    `coste`) perdían ese criterio al pasarlos por aquí y devolvían otro orden."""
    features = build_zone_features(db, category, radius_m, medianas=medianas)
    coste = cz.read_coste()
    if coste.presente and coste.valores is None:
        motivo = coste.problema or f"sin valor: {', '.join(coste.sin_valor)}"
        logger.warning("El artefacto local de coste no se puede usar (%s): se puntúa sin ese criterio", motivo)
    features = unir_coste(features, coste)
    if features["demanda"].isna().all():
        logger.warning("Ninguna zona tiene demografía cargada — el score de demanda será neutral (0.5) para todas")
    return score_zones(features, weights)


def recommend_locations(
    db,
    business_type_text: str,
    weights: Optional[Dict[str, float]] = None,
    radius_m: float = DEFAULT_POI_RADIUS_M,
    modelo_texto=None,
) -> pd.DataFrame:
    """Punto de entrada de extremo a extremo: texto libre -> categoría ->
    features por zona -> puntaje. Lanza ValueError si el texto no se pudo
    interpretar (no adivina una categoría al azar).

    La categoría sale del sistema híbrido de src/ml/text_hibrido.py: palabras clave primero y, solo si no
    reconocen el negocio, el clasificador entrenado `modelo_texto` (si se da; sin él, solo palabras clave)."""
    interpretacion = interpretar(business_type_text, modelo_texto)
    category = interpretacion.categoria
    if interpretacion.fuera is not None:
        # No es que no se entienda: se entiende y no se puede analizar. Decir «sé más específico» mandaría al usuario
        # a reformular algo que nunca va a funcionar, así que se devuelve el porqué.
        actividad = interpretacion.fuera
        raise ValueError(
            f"{actividad.nombre} es una actividad del sector {actividad.sector}, y este sistema no puede recomendar "
            f"dónde ubicarla. {actividad.motivo} Haría falta: {actividad.haria_falta}"
        )
    if category is None:
        raise ValueError(
            f"No pude identificar el tipo de negocio en: '{business_type_text}'. "
            "Prueba con una descripción más específica (ej. 'restaurante', 'farmacia', 'gimnasio')."
        )
    logger.info(f"'{business_type_text}' -> categoría: {category} ({interpretacion.fuente})")
    return recommend_for_category(db, category, weights, radius_m)
