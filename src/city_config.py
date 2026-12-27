"""Configuración de la ciudad: lo que hay que cambiar para apuntar el proyecto a otro sitio. Hoy, Malta.

Es un módulo de Python y no un YAML por coherencia con `src/config.py` y para no añadir un analizador. Aquí solo hay
valores ELEGIDOS; lo que se deduce de ellos (tamaño en grados de la celda, filas, columnas) lo calcula
`src/ml/extension.py`. No importa nada del proyecto, para que `src.locations` siga siendo ligero.

Cambiar esto NO basta para replicar el proyecto (docs/REPLICABILIDAD.md):
  - Cambiar la rejilla deja rancios los artefactos por celda de `data/ml/`: cada manifiesto graba la rejilla con que se
    generó y al leerlo se compara (`grid.problema_de_rejilla`). Hay que regenerarlos. La descarga histórica de
    `data/osm_history/` se ata a la caja exacta (`download_osm_history.problema_de_area`): la nueva va en otra carpeta.
  - Hay números MEDIDOS en Malta que no son configuración y no están aquí a propósito: copiarlos a otra ciudad sería
    inventarse el dato. Van marcados con «MEDICIÓN LOCAL» donde se definen y enumerados en `MEDICIONES_LOCALES`.
  - El idioma del texto libre (palabras clave, catálogo de sectores y frases de entrenamiento, en español) no es un
    parámetro: cambiarlo es reescribir esos datos. Por eso no hay aquí una clave que aparente hacerlo.
"""

from typing import Dict, List, Tuple

# ---------------------------------------------------------------------------
# Localidades y rutas
# ---------------------------------------------------------------------------
# nombre -> (latitud, longitud). El orden importa: es el de las tablas por zona.
LOCALIDADES: Dict[str, Tuple[float, float]] = {
    "Msida": (35.8970, 14.4890),
    "Gzira": (35.9059, 14.4950),
    "Sliema": (35.9122, 14.5040),
    "Valletta": (35.8989, 14.5146),
    "St Julian's": (35.9181, 14.4898),
    "Birkirkara": (35.8972, 14.4611),
    "Marsaskala": (35.8620, 14.5670),
}

# Los intervalos de muestreo (src/route_extraction.py) están calculados para ESTE número de rutas dentro de las cuotas
# gratuitas: con otra cantidad hay que recalcularlos.
# Lo mismo con Foursquare: las llamadas de cada refresco crecen con las localidades y con la longitud de las rutas
# (`foursquare_client.build_search_points`) y nada las frena: el recolector (`src/poi_extraction_foursquare.py`) las cuenta
# y avisa en el log al pasar de `FREE_TIER_MONTHLY_LIMIT`, DESPUÉS de haberlas hecho. Antes de recolectar, cuenta los
# puntos (ver DEFAULT_CORRIDOR_SPACING_KM).
# Rutas de urban-mobility-analytics1 (hub Msida, todas cubiertas por TomTom)
_RUTAS_HUB: List[Tuple[str, str]] = [
    ("Msida", "Gzira"),
    ("Msida", "Sliema"),
    ("Msida", "Valletta"),
    ("Msida", "St Julian's"),
    ("Msida", "Birkirkara"),
    ("Msida", "Marsaskala"),
]
# Rutas adicionales de BD_BI_TFM (hub Msida/Valletta, originalmente ORS) que no estaban ya en la lista anterior.
_RUTAS_EXTRA: List[Tuple[str, str]] = [
    ("Valletta", "Marsaskala"),
    ("Valletta", "Sliema"),
    ("Valletta", "Birkirkara"),
    ("Sliema", "St Julian's"),
    ("Birkirkara", "Valletta"),
    ("Marsaskala", "Valletta"),
]
# Unión de ambos proyectos, sin duplicados, preservando orden.
RUTAS: List[Tuple[str, str]] = _RUTAS_HUB + _RUTAS_EXTRA

# ---------------------------------------------------------------------------
# Extensión de la rejilla (grados). El tamaño de celda NO está aquí: es una decisión de método, no de la ciudad.
# ---------------------------------------------------------------------------
# Abarca los POIs conocidos (lat 35,847-35,932; lon 14,446-14,572) con margen.
SOUTH, NORTH = 35.840, 35.940
WEST, EAST = 14.440, 14.580

# ---------------------------------------------------------------------------
# Fuentes externas
# ---------------------------------------------------------------------------
NIVEL_LOCALIDAD: int = 8  # admin_level de OSM de los consejos locales de Malta
IDIOMA_NOMBRES_OSM: str = "en"  # se prefiere `name:<idioma>`; si falta, `name` (el nombre local)
PAIS_DATA_COMMONS: str = "country/MLT"  # su serie da la tasa de crecimiento que lleva la población a un año común

# (sur, oeste, norte, este) para pedir la línea de costa. Debe contener el territorio ENTERO, no solo la rejilla:
# recortados, los tramos de costa no cierran. Verificado para el archipiélago maltés: 93 tramos cierran en 36 anillos.
BBOX_COSTA: Tuple[float, float, float, float] = (35.76, 14.15, 36.11, 14.62)

# Zona pequeña y muy editada con la que se comprueba que un espejo de Overpass respeta `[date:]` (centro de
# Sliema/Gzira), y cuántos elementos como mínimo debe devolver. El mínimo depende de la zona: van juntos.
CANARIO_BBOX: Tuple[float, float, float, float] = (35.895, 14.480, 35.915, 14.510)
CANARIO_MIN_ELEMENTOS: int = 20

# ---------------------------------------------------------------------------
# Lo que NO es configuración
# ---------------------------------------------------------------------------
# Medido o ajustado sobre datos de Malta. Para otra ciudad su valor es DESCONOCIDO hasta volver a medirlo; no se traen
# aquí para que nadie los tome por una opción. Un test exige que cada uno lleve su marca donde se define.
MEDICIONES_LOCALES: Tuple[str, ...] = (
    "src.location_scoring.FOOD_DRINK_OSM_COVERAGE",
    "src.foursquare_client._CATEGORY_RULES",
    "src.forecasting.ORDER",
    "src.forecasting.SEASONAL_ORDER",
    "src.forecasting.VALIDATION_NOTE",
)
