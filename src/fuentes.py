"""Qué proveedor de rutas alimenta cada propósito, y cómo se filtra por él.

`route_measurements` mezcla ORS y TomTom y no son intercambiables: ORS no lleva tráfico en vivo (su velocidad por par
varía 0,00-0,42 km/h entre horas, un rango que no llega ni a solaparse con el de TomTom;
docs/ANALITICA_MOVILIDAD.md §1 y §2.3). Por eso la fuente
se elige según la pregunta y no hay un valor global.

Vive aparte, sin pandas, porque lo usan tanto `src/database.py` como la lectura del ML (`src/ml/data_access.py`) y el
chequeo de la columna debe existir una sola vez.
"""

import sqlite3
from typing import Optional

FUENTES = ("ors", "tomtom")
FUENTE_ACCESIBILIDAD = "ors"  # propiedad estructural de una zona: un tiempo sin tráfico es más estable
FUENTE_TRAFICO = "tomtom"  # velocidad y congestión: la única fuente que varía por hora


def validar_fuente(fuente: Optional[str]) -> None:
    """Rechaza una fuente que no esté en FUENTES (None, «sin filtrar», vale).

    Separada de `filtro_fuente` para poder llamarla ANTES de abrir la base: un argumento erróneo no debe costar una
    conexión, y menos una que quede abierta."""
    if fuente is not None and fuente not in FUENTES:
        raise ValueError(f"Fuente desconocida: {fuente!r}; las válidas son {', '.join(FUENTES)}")


def filtro_fuente(conn: sqlite3.Connection, fuente: Optional[str]) -> str:
    """Condición SQL que deja solo las mediciones de `fuente`, o cadena vacía si no se pide o no hay columna de fuente.

    La comprobación de la columna es obligatoria: la tabla `route_measurements` del paquete de entrada del ML ya viene
    agregada y SIN `data_source` (se filtró al construirlo), y una condición incondicional fallaría contra él. La
    fuente se valida contra FUENTES porque va escrita en el SQL."""
    validar_fuente(fuente)
    if fuente is None:
        return ""
    columnas = {fila[1] for fila in conn.execute("PRAGMA table_info(route_measurements)")}
    return f"data_source = '{fuente}'" if "data_source" in columnas else ""
