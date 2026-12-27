"""Rejilla geográfica de ~250 m sobre el área de la ciudad que cubren las zonas monitorizadas.

Es la unidad del asistente de recomendación (ver docs/DISENO_ML_RECOMENDACION.md): cada celda recibe indicadores
de competencia, mercado y proveedores. La rejilla es FIJA (no depende de los datos) para que los identificadores de
celda sean estables entre ejecuciones y entre máquinas. Su extensión se elige en `src/city_config.py`, así que dos
configuraciones pueden dar el mismo identificador a lugares distintos: por eso cada artefacto por celda graba la huella
de su rejilla (`huella_rejilla`) y quien lo lee la compara (`problema_de_rejilla`).

Geometría: 250 m en latitud son 250 / 111 320 grados; en longitud se corrige por el coseno de la latitud de
referencia (centro del área), así que las celdas son casi cuadradas. Fila 0 = sur, columna 0 = oeste. El tamaño de
celda, el paso en grados y el número de filas y columnas se calculan en `src/ml/extension.py`, que no carga scipy.
"""

import functools
import math
from typing import Mapping, Optional, Tuple

import numpy as np
import pandas as pd
from scipy import ndimage

from src.ml import extension

# La geometría se calcula en `extension`, que no carga scipy; aquí se le da nombre porque es a la rejilla a quien se le
# pregunta.
CELL_SIZE_M = extension.CELL_SIZE_M
SOUTH, NORTH = extension.SOUTH, extension.NORTH
WEST, EAST = extension.WEST, extension.EAST
_M_PER_DEG_LAT = extension.M_PER_DEG_LAT
DLAT, DLON = extension.DLAT, extension.DLON
N_ROWS, N_COLS = extension.N_ROWS, extension.N_COLS
SHAPE: Tuple[int, int] = (N_ROWS, N_COLS)

# Peso de cada anillo de vecindad al sumar indicadores: la celda cuenta entera, su vecindad inmediata (8 celdas
# alrededor, hasta ~250-350 m) a la mitad y el siguiente anillo (16 celdas, hasta ~500-700 m) a la cuarta parte.
RING_WEIGHTS = (1.0, 0.5, 0.25)

CLAVE_REJILLA = "rejilla"  # clave del manifiesto de cada artefacto indexado por celda
# La rejilla que estaba escrita en este módulo antes de existir la clave. Un manifiesto sin ella solo puede haberse
# generado con esta (las constantes no cambiaron desde que se crearon), así que se le atribuye: los artefactos ya
# versionados siguen valiendo con Malta y quedan rancios con cualquier otra. Es un LITERAL a propósito: calcularlo desde
# la configuración daría por buenos los artefactos antiguos en cualquier ciudad, que es justo lo que se quiere impedir.
REJILLA_SIN_CLAVE = "sur=35.840000000 oeste=14.440000000 dlat=0.002245778 dlon=0.002772073 filas=45 columnas=51"


def huella_rejilla() -> str:
    """Resume lo que decide a qué lugar señala cada `cell_id`: origen, paso en grados y número de filas y columnas.

    No entran `NORTH`, `EAST` ni `CELL_SIZE_M` tal cual, sino a través de lo que producen: mover el borde este sin ganar
    una columna deja las mismas celdas y no debe dar por rancio nada. Nueve decimales de grado (~0,1 mm) absorben la
    última cifra del coseno, que puede variar entre plataformas. Es texto y no un hash para que el aviso enseñe en qué
    difieren."""
    origen_y_paso = f"sur={SOUTH:.9f} oeste={WEST:.9f} dlat={DLAT:.9f} dlon={DLON:.9f}"
    return f"{origen_y_paso} filas={N_ROWS} columnas={N_COLS}"


def problema_de_rejilla(manifiesto: Mapping, regenerar_con: str) -> Optional[str]:
    """None si el artefacto de `manifiesto` se generó con la rejilla configurada; si no, por qué no se usa y qué hacer."""
    grabada, actual = manifiesto.get(CLAVE_REJILLA, REJILLA_SIN_CLAVE), huella_rejilla()
    if grabada == actual:
        return None
    return (
        "artefacto rancio: se generó con otra rejilla y sus cell_id señalan otros lugares, así que no se usa "
        f"(artefacto: {grabada}; configuración actual: {actual}). Regenéralo con {regenerar_con} o restaura la "
        "extensión en src/city_config.py"
    )


def cell_index(lat, lon):
    """(fila, columna) de cada punto; (-1, -1) si cae fuera de la rejilla o no tiene coordenadas válidas.

    Acepta escalares o arrays; devuelve arrays de enteros."""
    lat = np.atleast_1d(np.asarray(lat, dtype=float))
    lon = np.atleast_1d(np.asarray(lon, dtype=float))
    with np.errstate(invalid="ignore"):
        fila = np.floor((lat - SOUTH) / DLAT)
        col = np.floor((lon - WEST) / DLON)
        dentro = np.isfinite(fila) & np.isfinite(col) & (fila >= 0) & (fila < N_ROWS) & (col >= 0) & (col < N_COLS)
    return np.where(dentro, fila, -1).astype(int), np.where(dentro, col, -1).astype(int)


def cell_id(fila: int, col: int) -> str:
    """Identificador legible y estable: r{fila}c{columna}, p. ej. 'r23c20'."""
    return f"r{int(fila):02d}c{int(col):02d}"


def parse_cell_id(identificador: str) -> Tuple[int, int]:
    """Inversa de cell_id()."""
    if not (identificador.startswith("r") and "c" in identificador):
        raise ValueError(f"Identificador de celda no válido: {identificador!r}")
    fila, col = identificador[1:].split("c")
    return int(fila), int(col)


def cell_center(fila, col):
    """(latitud, longitud) del centro de la celda."""
    return SOUTH + (np.asarray(fila) + 0.5) * DLAT, WEST + (np.asarray(col) + 0.5) * DLON


def cell_bounds(fila, col):
    """(sur, oeste, norte, este) de la celda: sus cuatro lados, para dibujarla como el cuadrado que es."""
    sur = SOUTH + np.asarray(fila) * DLAT
    oeste = WEST + np.asarray(col) * DLON
    return sur, oeste, sur + DLAT, oeste + DLON


@functools.lru_cache(maxsize=1)
def _cell_features() -> dict:
    """Una `Feature` por celda de la rejilla, por identificador. La rejilla es fija durante el proceso, así que sus
    polígonos se construyen una sola vez por proceso y no en cada repintado de la pantalla."""
    out = {}
    for fila in range(N_ROWS):
        for col in range(N_COLS):
            sur, oeste, norte, este = (float(v) for v in cell_bounds(fila, col))
            identificador = cell_id(fila, col)
            out[identificador] = {
                "type": "Feature",
                "id": identificador,
                "properties": {"cell_id": identificador},
                # GeoJSON es (lon, lat) y el anillo exterior va en sentido antihorario y CERRADO: el primer punto se repite.
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[oeste, sur], [este, sur], [este, norte], [oeste, norte], [oeste, sur]]],
                },
            }
    return out


def cells_geojson(cell_ids=None) -> dict:
    """`FeatureCollection` con el cuadrado de cada celda, para el coroplético del mapa (se casa por `properties.cell_id`).

    Sin `cell_ids` devuelve toda la rejilla. Quien dibuja pasa solo las celdas de cada traza: plotly serializa el GeoJSON
    entero dentro de la figura, y mandar las 2.295 celdas en cada traza para pintar unas decenas sería peso muerto."""
    todas = _cell_features()
    ids = todas if cell_ids is None else [c for c in cell_ids if c in todas]
    return {"type": "FeatureCollection", "features": [todas[c] for c in ids]}


def cells_frame() -> pd.DataFrame:
    """Todas las celdas de la rejilla: cell_id, fila, col, lat y lon del centro (una fila por celda)."""
    filas, cols = np.meshgrid(np.arange(N_ROWS), np.arange(N_COLS), indexing="ij")
    filas, cols = filas.ravel(), cols.ravel()
    lat, lon = cell_center(filas, cols)
    return pd.DataFrame(
        {"cell_id": [cell_id(f, c) for f, c in zip(filas, cols)], "fila": filas, "col": cols, "lat": lat, "lon": lon}
    )


def count_grid(filas, cols) -> np.ndarray:
    """Matriz (N_ROWS, N_COLS) con cuántos puntos caen en cada celda. Ignora los índices -1 (fuera)."""
    filas, cols = np.asarray(filas), np.asarray(cols)
    ok = (filas >= 0) & (cols >= 0)
    contador = np.zeros(SHAPE, dtype=float)
    np.add.at(contador, (filas[ok], cols[ok]), 1.0)
    return contador


def ring_kernel(anillo: int) -> np.ndarray:
    """Núcleo de 1 y 0 que selecciona exactamente las celdas a distancia de Chebyshev `anillo`
    (0 = la propia celda, 1 = las 8 vecinas, 2 = las 16 siguientes)."""
    lado = 2 * anillo + 1
    idx = np.abs(np.arange(lado) - anillo)
    distancia = np.maximum(idx[:, None], idx[None, :])
    return (distancia == anillo).astype(float)


def ring_sum(grid: np.ndarray, anillo: int) -> np.ndarray:
    """Suma, para cada celda, de los valores de `grid` en el anillo `anillo` (los bordes cuentan como 0)."""
    return ndimage.convolve(grid, ring_kernel(anillo), mode="constant", cval=0.0)


def neighborhood_sum(grid: np.ndarray, weights=RING_WEIGHTS) -> np.ndarray:
    """Suma ponderada por anillos: weights[0] * celda + weights[1] * anillo 1 + weights[2] * anillo 2 ..."""
    total = np.zeros_like(grid, dtype=float)
    for anillo, peso in enumerate(weights):
        total += peso * ring_sum(grid, anillo)
    return total


def active_mask(total_grid: np.ndarray, anillo: int = 1) -> np.ndarray:
    """Celdas con algún POI (de cualquier categoría) en la celda o en su vecindad de `anillo` anillos.

    Sirve para dejar fuera el mar y el interior despoblado: sin edificios cartografiados (fase 1b) es la mejor
    aproximación a 'celda donde podría haber un negocio'."""
    activo = np.zeros(total_grid.shape, dtype=float)
    for a in range(anillo + 1):
        activo += ring_sum(total_grid, a)
    return activo > 0


def haversine_m(lat1, lon1, lat2, lon2):
    """Distancia en metros (vectorizable)."""
    p = math.pi / 180
    a = (
        np.sin((np.asarray(lat2) - lat1) * p / 2) ** 2
        + np.cos(np.asarray(lat1) * p) * np.cos(np.asarray(lat2) * p) * np.sin((np.asarray(lon2) - lon1) * p / 2) ** 2
    )
    return 2 * 6371000 * np.arcsin(np.sqrt(a))
