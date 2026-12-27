"""Extensión de la rejilla y radio de zona, sin nada numérico detrás.

Están aparte de `src/ml/grid.py` porque el recolector de POIs los necesita para saber qué pedir y `grid` carga scipy:
su contenedor tiene 256 MB y no va a calcular vecindades. Por lo mismo, aquí solo se importa `math` y la configuración.
"""

import math

from src import city_config

CELL_SIZE_M = 250.0

SOUTH, NORTH = city_config.SOUTH, city_config.NORTH
WEST, EAST = city_config.WEST, city_config.EAST

M_PER_DEG_LAT = 111_320.0
_REF_LAT = (SOUTH + NORTH) / 2
DLAT = CELL_SIZE_M / M_PER_DEG_LAT
DLON = CELL_SIZE_M / (M_PER_DEG_LAT * math.cos(math.radians(_REF_LAT)))
N_ROWS = math.ceil((NORTH - SOUTH) / DLAT)
N_COLS = math.ceil((EAST - WEST) / DLON)

# Borde real de la rejilla. No son `NORTH` ni `EAST`: filas y columnas se redondean hacia arriba y lo sobrepasan.
BORDE_NORTE = SOUTH + N_ROWS * DLAT
BORDE_ESTE = WEST + N_COLS * DLON

# Radio con el que se cuenta la competencia alrededor de cada localidad. Está con la extensión porque también decide hasta
# dónde hay que pedir: un círculo que se salga de lo consultado cuenta de menos sin avisar.
RADIO_ZONA_M = 1500
