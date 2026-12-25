"""Pruebas de `src/fuentes.py`: qué fuentes se admiten y cómo se filtra por ellas."""

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.database import RouteDatabase
from src.fuentes import filtro_fuente, validar_fuente


@pytest.mark.parametrize("fuente", ["ors", "tomtom", None])
def test_validar_fuente_admite_las_dos_fuentes_y_sin_filtrar(fuente):
    """None es «sin filtrar» y lo usan las pantallas que mezclan proveedores: rechazarlo las rompería."""
    validar_fuente(fuente)


@pytest.mark.parametrize("fuente", ["google", "ORS", "", "ors' OR 1=1 --"])
def test_validar_fuente_rechaza_lo_demas_y_dice_cuales_valen(fuente):
    """La fuente va escrita dentro del SQL, así que solo pasa la coincidencia exacta; el mensaje nombra las válidas para
    que quien se equivoque no tenga que abrir el código."""
    with pytest.raises(ValueError, match="las válidas son ors, tomtom"):
        validar_fuente(fuente)


@pytest.mark.parametrize(
    "columnas, esperado",
    [("origin TEXT, data_source TEXT", "data_source = 'ors'"), ("origin TEXT", "")],
    ids=["con_columna", "sin_columna"],
)
def test_filtro_fuente_solo_filtra_si_la_tabla_tiene_la_columna(columnas, esperado):
    """El paquete de entrada del ML trae `route_measurements` ya agregada y sin `data_source`: una condición
    incondicional haría fallar su lectura."""
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute(f"CREATE TABLE route_measurements ({columnas})")
        assert filtro_fuente(conn, "ors") == esperado
    finally:
        conn.close()


def test_las_estadisticas_con_fuente_invalida_no_llegan_a_abrir_sqlite(tmp_path, monkeypatch):
    """Regresión de code-review: la fuente se validaba con la conexión ya abierta y fuera del `try`, y quedaba sin
    cerrar. Se espía `sqlite3.connect` y no `_connect` para ver también una apertura que no pase por él, y se cuentan
    aperturas en vez de esperar un `ResourceWarning`, que depende de la recolección de basura. La llamada válida del
    principio demuestra que el espía intercepta: sin ella, una lista vacía no probaría nada.

    **Se solapa a propósito** con `test_database.py::test_una_fuente_invalida_se_rechaza_sin_abrir_la_base`, que
    cubre la misma regresión espiando `_connect`. No son redundantes del todo: aquel pasaría si alguien abriera la
    base sin usar `_connect`, y este no. Si algún día sobra uno, sobra aquel, no este."""
    db = RouteDatabase(tmp_path / "t.csv", tmp_path / "t.db")
    conectar, aperturas = sqlite3.connect, []

    def espiar(*args, **kwargs):
        aperturas.append(args)
        return conectar(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", espiar)
    db.get_all_routes_statistics(fuente="ors")
    assert aperturas

    aperturas.clear()
    with pytest.raises(ValueError):
        db.get_all_routes_statistics(fuente="google")
    assert aperturas == []
