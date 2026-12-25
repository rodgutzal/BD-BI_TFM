"""Pruebas para el módulo de base de datos."""

import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.database import RouteDatabase


def _pois_guardados(db):
    import sqlite3

    conn = sqlite3.connect(db.db_path)
    try:
        return dict(conn.execute("SELECT category, COUNT(*) FROM pois GROUP BY category").fetchall())
    finally:
        conn.close()


def test_los_pois_guardados_se_reetiquetan_cuando_una_categoria_se_separa_del_cajon():
    """Las categorías de la fase 3 (`belleza`, `taller`) salieron del cajón `business`, pero las filas ya guardadas
    conservaban su categoría vieja y nada las tocaría hasta la siguiente pasada completa del recolector. Mientras
    tanto `zone_competition` las buscaba por la categoría nueva y devolvía 0 en las siete zonas: la pantalla
    puntuaba una competencia inexistente. Lo encontró un code-review.

    Se puede arreglar sin red porque `subcategory` guarda el valor de la etiqueta que decidió la categoría."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db = RouteDatabase(Path(tmpdir) / "t.csv", Path(tmpdir) / "t.db")
        db.init_poi_table()
        db.save_pois(
            [
                # Guardados como los dejó una recolección ANTERIOR a la fase 3.
                {
                    "osm_type": "node",
                    "osm_id": 1,
                    "category": "business",
                    "subcategory": "hairdresser",
                    "name": "Peluquería",
                    "latitude": 35.9,
                    "longitude": 14.5,
                },
                {
                    "osm_type": "node",
                    "osm_id": 2,
                    "category": "business",
                    "subcategory": "car_repair",
                    "name": "Taller",
                    "latitude": 35.9,
                    "longitude": 14.5,
                },
                {
                    "osm_type": "node",
                    "osm_id": 3,
                    "category": "business",
                    "subcategory": "clothes",
                    "name": "Ropa",
                    "latitude": 35.9,
                    "longitude": 14.5,
                },
                # Una categoría específica NO puede perder filas por coincidencia de valor bajo otra clave.
                {
                    "osm_type": "node",
                    "osm_id": 4,
                    "category": "hospital",
                    "subcategory": "pharmacy",
                    "name": "Farmacia",
                    "latitude": 35.9,
                    "longitude": 14.5,
                },
            ]
        )
        db.init_poi_table(force=True)  # la migración corre al inicializar
        assert _pois_guardados(db) == {"belleza": 1, "taller": 1, "business": 1, "hospital": 1}

        # Idempotente: una segunda pasada no mueve nada más.
        db.init_poi_table(force=True)
        assert _pois_guardados(db) == {"belleza": 1, "taller": 1, "business": 1, "hospital": 1}


def test_database_init():
    """Verifica que la base de datos se inicializa correctamente."""
    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path = Path(tmpdir) / "test.csv"
        db_path = Path(tmpdir) / "test.db"

        db = RouteDatabase(csv_path, db_path)
        db.init_sqlite()

        assert db_path.exists()


def test_save_records_to_csv():
    """Verifica que se guardan registros en CSV."""
    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path = Path(tmpdir) / "test.csv"
        db_path = Path(tmpdir) / "test.db"

        db = RouteDatabase(csv_path, db_path)

        records = [
            {
                "timestamp": "2026-07-19T00:00:00+00:00",
                "origin": "Msida",
                "destination": "Gzira",
                "distance_km": 1.5,
                "travel_time_min": 5.0,
                "no_traffic_time_min": 4.8,
                "traffic_delay_min": 0.2,
            }
        ]

        db.save_records_to_csv(records)
        assert csv_path.exists()


def test_save_records_to_sqlite():
    """Verifica que se guardan registros en SQLite."""
    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path = Path(tmpdir) / "test.csv"
        db_path = Path(tmpdir) / "test.db"

        db = RouteDatabase(csv_path, db_path)

        records = [
            {
                "timestamp": "2026-07-19T00:00:00+00:00",
                "origin": "Msida",
                "destination": "Gzira",
                "distance_km": 1.5,
                "travel_time_min": 5.0,
                "no_traffic_time_min": 4.8,
                "traffic_delay_min": 0.2,
            }
        ]

        db.save_records_to_sqlite(records)
        assert db_path.exists()


def test_query_measurements():
    """Verifica que se pueden consultar mediciones."""
    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path = Path(tmpdir) / "test.csv"
        db_path = Path(tmpdir) / "test.db"

        db = RouteDatabase(csv_path, db_path)

        records = [
            {
                "timestamp": "2026-07-19T00:00:00+00:00",
                "origin": "Msida",
                "destination": "Gzira",
                "distance_km": 1.5,
                "travel_time_min": 5.0,
                "no_traffic_time_min": 4.8,
                "traffic_delay_min": 0.2,
            }
        ]

        db.save_records_to_sqlite(records)
        result = db.query_measurements(origin="Msida", destination="Gzira")

        assert len(result) == 1
        assert result.iloc[0]["origin"] == "Msida"


@pytest.mark.parametrize("fuente", [None, "ors", "tomtom"])
def test_las_estadisticas_de_todas_las_rutas_salen_solo_del_indice(fuente):
    """`get_all_routes_statistics` es casi todo el coste del puntaje por zona y la fila de `route_measurements` es ancha.
    Se exige el plan de la consulta REAL: un índice al que le falte una columna leída se usa igual, pero volviendo a la
    tabla fila a fila, que medido es más lento que no tenerlo. También debe aparecer en una base que ya existía.

    Con filtro de fuente no basta con que `data_source` esté en el índice: SQLite prefería `idx_data_source` y la
    consulta dejaba de estar cubierta; por eso el caso filtrado se exige aparte."""
    import sqlite3

    with tempfile.TemporaryDirectory() as tmpdir:
        RouteDatabase(Path(tmpdir) / "t.csv", Path(tmpdir) / "t.db").init_sqlite()
        conn = sqlite3.connect(Path(tmpdir) / "t.db")
        conn.execute("DROP INDEX IF EXISTS idx_ruta_par_tiempo_fuente")  # una base de antes de este índice
        conn.close()

        db = RouteDatabase(Path(tmpdir) / "t.csv", Path(tmpdir) / "t.db")
        db.init_sqlite()
        ejecutadas = []
        conectar = db._connect

        def espiar():
            c = conectar()
            c.set_trace_callback(ejecutadas.append)
            return c

        db._connect = espiar
        db.get_all_routes_statistics(hours=24, fuente=fuente)
        consulta = next(s for s in ejecutadas if "GROUP BY origin, destination" in s)

        conn = sqlite3.connect(Path(tmpdir) / "t.db")
        plan = " | ".join(fila[3] for fila in conn.execute("EXPLAIN QUERY PLAN " + consulta))
        conn.close()
        assert "USING COVERING INDEX idx_ruta_par_tiempo_fuente" in plan and "TEMP B-TREE" not in plan, plan


def _columnas_del_indice(ruta):
    import sqlite3

    conn = sqlite3.connect(ruta)
    try:
        return [fila[2] for fila in conn.execute("PRAGMA index_info(idx_ruta_par_tiempo_fuente)")]
    finally:
        conn.close()


def _indices_de_rutas(ruta):
    import sqlite3

    conn = sqlite3.connect(ruta)
    try:
        nombres = [fila[1] for fila in conn.execute("PRAGMA index_list(route_measurements)")]
        return sorted(n for n in nombres if n.startswith("idx_ruta"))
    finally:
        conn.close()


_SEIS = ["origin", "destination", "timestamp", "travel_time_min", "traffic_delay_min", "average_speed_kmh"]


@pytest.mark.parametrize("viejas", [_SEIS, _SEIS[:4]], ids=["seis", "cuatro"])
def test_el_indice_anterior_de_una_base_existente_se_sustituye_por_el_de_la_fuente(tmp_path, viejas):
    """Es el estado real de `data/mobility.db` antes de este cambio (seis columnas) y el de la regresión de code-review
    (cuatro): con `IF NOT EXISTS` sobre el mismo nombre se quedarían para siempre y las consultas filtradas volverían a
    la tabla. Las columnas se escriben literales: quien las cambie tiene que cambiar también el nombre del índice. Una
    base ya al día no se toca: reconstruirlo en cada arranque bloquearía al recolector."""
    import sqlite3

    ruta = tmp_path / "t.db"
    RouteDatabase(tmp_path / "t.csv", ruta).init_sqlite()
    conn = sqlite3.connect(ruta)
    conn.execute("DROP INDEX idx_ruta_par_tiempo_fuente")
    conn.execute(f"CREATE INDEX idx_ruta_par_tiempo ON route_measurements({', '.join(viejas)})")
    conn.close()

    RouteDatabase(tmp_path / "t.csv", ruta).init_sqlite()
    assert _indices_de_rutas(ruta) == ["idx_ruta_par_tiempo_fuente"]
    assert _columnas_del_indice(ruta) == _SEIS + ["data_source"]

    def version_del_esquema():
        conn = sqlite3.connect(ruta)
        try:
            return conn.execute("PRAGMA schema_version").fetchone()[0]
        finally:
            conn.close()

    antes = version_del_esquema()
    RouteDatabase(tmp_path / "t.csv", ruta).init_sqlite()
    assert version_del_esquema() == antes


def test_si_crear_el_indice_nuevo_falla_la_tabla_conserva_el_anterior(tmp_path, caplog):
    """Regresión de code-review: el `DROP` se confirmaba solo y un `CREATE` fallido dejaba la base sin índice, con los
    dashboards en recorrido completo (peor que antes de intentarlo). El fallo es un error real de SQLite, no un doble:
    `max_page_count` impide crecer al fichero, así que el índice de siete columnas no cabe aunque se libere antes el de
    seis."""
    import sqlite3

    ruta = tmp_path / "t.db"
    base = RouteDatabase(tmp_path / "t.csv", ruta)
    base.save_records_to_sqlite(
        [
            {"timestamp": f"2026-12-01T00:00:00.{i:06d}", "origin": "A", "destination": "B", "data_source": "tomtom"}
            for i in range(3000)
        ]
    )
    conn = sqlite3.connect(ruta)
    conn.execute("DROP INDEX IF EXISTS idx_ruta_par_tiempo_fuente")
    conn.execute("DROP INDEX IF EXISTS idx_ruta_par_tiempo")
    conn.execute(f"CREATE INDEX idx_ruta_par_tiempo ON route_measurements({', '.join(_SEIS)})")
    conn.execute("VACUUM")  # sin paginas libres que el CREATE pudiera reutilizar
    paginas = conn.execute("PRAGMA page_count").fetchone()[0]
    assert conn.execute("PRAGMA freelist_count").fetchone()[0] == 0
    conn.close()

    db = RouteDatabase(tmp_path / "t.csv", ruta)
    conectar = db._connect

    def sin_sitio():
        c = conectar()
        c.execute(f"PRAGMA max_page_count={paginas}")
        return c

    db._connect = sin_sitio
    db.init_sqlite()

    assert "database or disk is full" in caplog.text
    assert _indices_de_rutas(ruta) == ["idx_ruta_par_tiempo"]


def test_con_la_base_bloqueada_las_lecturas_siguen_aunque_no_se_cree_el_indice(tmp_path, caplog):
    """Regresión de code-review: si otro proceso retiene el candado de escritura al crear el índice, el
    `database is locked` salía de `init_sqlite` y tiraba la pantalla. Se lee sin índice, se avisa en el log y lo crea
    la siguiente apertura."""
    import sqlite3

    ruta = tmp_path / "t.db"
    base = RouteDatabase(tmp_path / "t.csv", ruta)
    base.save_records_to_sqlite(
        [{"timestamp": "2026-12-01T00:00:00+00:00", "origin": "A", "destination": "B", "travel_time_min": 5.0}]
    )
    escritor = sqlite3.connect(ruta, isolation_level=None)
    escritor.execute("DROP INDEX idx_ruta_par_tiempo_fuente")
    escritor.execute("BEGIN IMMEDIATE")
    try:
        db = RouteDatabase(tmp_path / "t.csv", ruta)
        conectar = db._connect

        def sin_esperar():
            c = conectar()
            c.execute("PRAGMA busy_timeout=50")  # los 10 s reales solo alargarían el test
            return c

        db._connect = sin_esperar
        stats = db.get_all_routes_statistics(hours=24 * 365 * 10)
        assert len(stats) == 1 and _columnas_del_indice(ruta) == []
        assert "No se pudo renovar el índice de rutas" in caplog.text
    finally:
        escritor.execute("ROLLBACK")
        escritor.close()

    RouteDatabase(tmp_path / "t.csv", ruta).init_sqlite()
    assert len(_columnas_del_indice(ruta)) == 7


def test_el_filtro_de_fuente_solo_cuenta_las_mediciones_de_esa_fuente(tmp_path):
    """Sin `fuente` se mezclan las dos, como hasta ahora; con ella, ni los recuentos ni las medias ven la otra."""
    db = RouteDatabase(tmp_path / "t.csv", tmp_path / "t.db")
    ahora = datetime.now(timezone.utc).isoformat()
    db.save_records_to_sqlite(
        [
            {"timestamp": ahora, "origin": "Msida", "destination": "Gzira", "data_source": f, "travel_time_min": t}
            for f, t in (("ors", 10.0), ("tomtom", 30.0))
        ]
    )

    def resumen(fuente):
        fila = db.get_all_routes_statistics(hours=1, fuente=fuente).iloc[0]
        return int(fila["measurements"]), fila["avg_travel_time"]

    assert resumen(None) == (2, 20.0)
    assert resumen("ors") == (1, 10.0)
    assert resumen("tomtom") == (1, 30.0)


def test_una_fuente_invalida_se_rechaza_sin_abrir_la_base(tmp_path):
    """Regresión de code-review: la fuente se validaba después de `_connect` y fuera del `try`, así que cada llamada
    errónea dejaba una conexión abierta (en Windows con WAL retiene `-wal` y `-shm`). Se exige que no se abra ninguna:
    así falla en cuanto la validación vuelva a quedar detrás de la conexión."""
    db = RouteDatabase(tmp_path / "t.csv", tmp_path / "t.db")
    db.init_sqlite()
    conectar, abiertas = db._connect, []

    def espiar():
        abiertas.append(conectar())
        return abiertas[-1]

    db._connect = espiar
    with pytest.raises(ValueError):
        db.get_all_routes_statistics(fuente="ors' OR 1=1 --")
    assert abiertas == []


if __name__ == "__main__":
    test_database_init()
    test_save_records_to_csv()
    test_save_records_to_sqlite()
    test_query_measurements()
    print("✓ All database tests passed")
