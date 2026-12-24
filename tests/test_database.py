"""Pruebas para el módulo de base de datos."""

import sys
import tempfile
from pathlib import Path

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


def test_las_estadisticas_de_todas_las_rutas_salen_solo_del_indice():
    """`get_all_routes_statistics` es casi todo el coste del puntaje por zona y la fila de `route_measurements` es ancha.
    Se exige el plan de la consulta REAL: un índice al que le falte una columna leída se usa igual, pero volviendo a la
    tabla fila a fila, que medido es más lento que no tenerlo. También debe aparecer en una base que ya existía."""
    import sqlite3

    with tempfile.TemporaryDirectory() as tmpdir:
        RouteDatabase(Path(tmpdir) / "t.csv", Path(tmpdir) / "t.db").init_sqlite()
        conn = sqlite3.connect(Path(tmpdir) / "t.db")
        conn.execute("DROP INDEX IF EXISTS idx_ruta_par_tiempo")  # una base de antes de este índice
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
        db.get_all_routes_statistics(hours=24)
        consulta = next(s for s in ejecutadas if "GROUP BY origin, destination" in s)

        conn = sqlite3.connect(Path(tmpdir) / "t.db")
        plan = " | ".join(fila[3] for fila in conn.execute("EXPLAIN QUERY PLAN " + consulta))
        conn.close()
        assert "USING COVERING INDEX idx_ruta_par_tiempo" in plan and "TEMP B-TREE" not in plan, plan


def _columnas_del_indice(ruta):
    import sqlite3

    conn = sqlite3.connect(ruta)
    try:
        return [fila[2] for fila in conn.execute("PRAGMA index_info(idx_ruta_par_tiempo)")]
    finally:
        conn.close()


def test_un_indice_con_el_mismo_nombre_y_menos_columnas_se_recrea(tmp_path):
    """Regresión de code-review: `CREATE INDEX IF NOT EXISTS` mira el nombre, no las columnas, y un índice de cuatro
    se quedaba para siempre; medido, es más lento que no tener índice. Uno ya correcto no se toca: reconstruirlo en cada
    arranque bloquearía al recolector."""
    import sqlite3

    ruta = tmp_path / "t.db"
    RouteDatabase(tmp_path / "t.csv", ruta).init_sqlite()
    buenas = _columnas_del_indice(ruta)
    conn = sqlite3.connect(ruta)
    conn.execute("DROP INDEX idx_ruta_par_tiempo")
    conn.execute(
        "CREATE INDEX idx_ruta_par_tiempo ON route_measurements(origin, destination, timestamp, travel_time_min)"
    )
    conn.close()

    RouteDatabase(tmp_path / "t.csv", ruta).init_sqlite()
    assert len(buenas) == 6 and _columnas_del_indice(ruta) == buenas

    db, ejecutadas = RouteDatabase(tmp_path / "t.csv", ruta), []
    conectar = db._connect

    def espiar():
        c = conectar()
        c.set_trace_callback(ejecutadas.append)
        return c

    db._connect = espiar
    db.init_sqlite()
    assert ejecutadas and not any("DROP INDEX" in s for s in ejecutadas)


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
    escritor.execute("DROP INDEX idx_ruta_par_tiempo")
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
        assert "No se pudo crear idx_ruta_par_tiempo" in caplog.text
    finally:
        escritor.execute("ROLLBACK")
        escritor.close()

    RouteDatabase(tmp_path / "t.csv", ruta).init_sqlite()
    assert len(_columnas_del_indice(ruta)) == 6


if __name__ == "__main__":
    test_database_init()
    test_save_records_to_csv()
    test_save_records_to_sqlite()
    test_query_measurements()
    print("✓ All database tests passed")
