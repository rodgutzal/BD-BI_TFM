"""Pruebas del sistema de puntuación de zonas (MCDA) de location_scoring.py.

Usan una RouteDatabase real sobre un directorio temporal (no mocks), para
ejercitar también los métodos de database.py que consume el módulo.
"""

import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import location_scoring as ls
from src.database import RouteDatabase
from src.location_scoring import (
    DEFAULT_WEIGHTS,
    FOOD_DRINK_OSM_COVERAGE,
    _haversine_m,
    _normalize_minmax,
    recommend_for_category,
    recommend_locations,
    score_zones,
    zone_accessibility,
    zone_competition,
    zone_demand,
)
from src.locations import LOCATIONS


@pytest.fixture
def db(tmp_path):
    return RouteDatabase(tmp_path / "t.csv", tmp_path / "t.db")


def _poi(i, category, zona, dlat=0.0):
    loc = LOCATIONS[zona]
    return {
        "osm_type": "node",
        "osm_id": i,
        "category": category,
        "subcategory": "x",
        "name": f"poi{i}",
        "latitude": loc.latitude + dlat,
        "longitude": loc.longitude,
    }


# ---------------------------------------------------------------------------
# utilidades
# ---------------------------------------------------------------------------


def test_haversine_conocida():
    # 0.01 grados de latitud ~ 1112 m
    """La distancia haversine da el valor conocido (0,01 grados de latitud son unos 1112 m) y 0 para el mismo punto."""
    assert _haversine_m(35.0, 14.0, 35.01, 14.0) == pytest.approx(1112, abs=5)
    assert _haversine_m(35.9, 14.5, 35.9, 14.5) == 0


def test_normalize_minmax_basico():
    """La normalización min-max lleva el mínimo a 0, el máximo a 1 y el punto medio a 0,5."""
    out = _normalize_minmax(pd.Series([10.0, 20.0, 30.0]))
    assert list(out) == [0.0, 0.5, 1.0]


def test_normalize_minmax_sin_variacion_queda_en_medio_no_en_cero():
    """Si todos los valores son iguales, la normalización los deja en 0,5 y no en 0."""
    out = _normalize_minmax(pd.Series([5.0, 5.0, 5.0]))
    assert list(out) == [0.5, 0.5, 0.5]


def test_normalize_minmax_conserva_nan():
    """La normalización min-max conserva los NaN y normaliza el resto."""
    out = _normalize_minmax(pd.Series([1.0, float("nan"), 3.0]))
    assert out.iloc[0] == 0.0 and out.iloc[2] == 1.0
    assert math.isnan(out.iloc[1])


# ---------------------------------------------------------------------------
# dimensiones
# ---------------------------------------------------------------------------


def test_demanda_sin_demografia_es_nan_no_cero(db):
    """Sin datos demográficos, la demanda de cada zona es NaN, no 0."""
    out = zone_demand(db)
    assert list(out.index) == list(LOCATIONS)
    assert out["demanda"].isna().all()


def test_demanda_lee_poblacion_guardada(db):
    """La demanda de una zona es su población guardada; las zonas sin dato quedan en NaN."""
    db.save_demographics([{"zone_name": "Sliema", "population": 23000}])
    out = zone_demand(db)
    assert out.loc["Sliema", "demanda"] == 23000
    assert math.isnan(out.loc["Msida", "demanda"])


def test_competencia_cuenta_solo_dentro_del_radio(db):
    # 2 comercios en Sliema, 1 a ~2.2 km (fuera del radio de 1.500 m)
    """La competencia cuenta solo los comercios dentro del radio de la zona y la marca como observada."""
    db.save_pois(
        [
            _poi(1, "business", "Sliema"),
            _poi(2, "business", "Sliema", dlat=0.001),
            _poi(3, "business", "Sliema", dlat=0.02),
        ]
    )
    out = zone_competition(db, "business")
    assert out.loc["Sliema", "competencia"] == 2
    assert out.loc["Sliema", "metodo_competencia"] == "observado"
    assert out.loc["Marsaskala", "competencia"] == 0


def test_competencia_filtra_por_categoria(db):
    """La competencia solo cuenta los POIs de la categoría pedida."""
    db.save_pois([_poi(1, "business", "Sliema"), _poi(2, "school", "Sliema")])
    assert zone_competition(db, "school").loc["Sliema", "competencia"] == 1


def test_competencia_food_drink_se_corrige_por_cobertura_de_osm(db):
    """En restauración y bares, la competencia se corrige dividiendo entre la cobertura de OpenStreetMap y lo indica en el método."""
    db.save_pois([_poi(i, "food_drink", "Sliema", dlat=0.0001 * i) for i in range(1, 7)])
    out = zone_competition(db, "food_drink")
    assert out.loc["Sliema", "competencia_cruda"] == 6
    assert out.loc["Sliema", "competencia"] == pytest.approx(6 / FOOD_DRINK_OSM_COVERAGE)
    assert out.loc["Sliema", "metodo_competencia"] == "corregido_por_cobertura"


def test_competencia_sin_pois_es_cero(db):
    """Sin POIs, la competencia de todas las zonas es 0."""
    assert (zone_competition(db, "business")["competencia"] == 0).all()


def _medicion(ts, origin, destination, minutos):
    return {
        "timestamp": ts.isoformat(),
        "origin": origin,
        "destination": destination,
        "data_source": "tomtom",
        "travel_time_min": minutos,
        "distance_km": 3.0,
    }


def test_accesibilidad_promedia_rutas_que_tocan_la_zona(db):
    """La accesibilidad de una zona es el tiempo de viaje medio de las rutas que la tocan; una zona sin rutas queda en NaN."""
    ahora = datetime.now(timezone.utc)
    db.save_records_to_sqlite(
        [
            _medicion(ahora - timedelta(minutes=5), "Msida", "Gzira", 10.0),
            _medicion(ahora - timedelta(minutes=10), "Msida", "Gzira", 14.0),  # prom. ruta = 12
            _medicion(ahora - timedelta(minutes=5), "Msida", "Sliema", 20.0),
        ]
    )
    out = zone_accessibility(db)
    assert out.loc["Gzira", "tiempo_viaje_prom"] == pytest.approx(12.0)
    assert out.loc["Msida", "tiempo_viaje_prom"] == pytest.approx(16.0)  # (12 + 20) / 2, como origen
    assert math.isnan(out.loc["Birkirkara", "tiempo_viaje_prom"])


# ---------------------------------------------------------------------------
# score_zones
# ---------------------------------------------------------------------------


def _features(**cols):
    zonas = ["A", "B", "C"]
    base = {"demanda": [100.0, 200.0, 300.0], "competencia": [5.0, 5.0, 5.0], "tiempo_viaje_prom": [10.0, 10.0, 10.0]}
    base.update(cols)
    return pd.DataFrame(base, index=pd.Index(zonas, name="zone_name"))


def test_pesos_por_defecto_suman_uno():
    """Los seis criterios tienen peso de fábrica y suman 1. Los tres de la base pesan más que las tres lentes del
    panorama: la población y la competencia son medidas directas, las lentes son proxies de OpenStreetMap."""
    assert sum(DEFAULT_WEIGHTS.values()) == pytest.approx(1.0)
    assert set(DEFAULT_WEIGHTS) == {c.clave for c in ls.CRITERIOS}
    base = DEFAULT_WEIGHTS["demanda"] + DEFAULT_WEIGHTS["competencia"] + DEFAULT_WEIGHTS["accesibilidad"]
    assert base > 0.5


def test_pesos_que_no_suman_uno_lanzan_error():
    """Unos pesos que no suman 1 lanzan `ValueError`."""
    with pytest.raises(ValueError):
        score_zones(_features(), {"demanda": 0.5, "competencia": 0.5, "accesibilidad": 0.5})


def test_mas_demanda_mejora_el_puntaje():
    """A igualdad de lo demás, más demanda mejora el puntaje de la zona."""
    out = score_zones(_features())
    assert list(out.index) == ["C", "B", "A"]


def test_mas_competencia_empeora_el_puntaje():
    """A igualdad de lo demás, más competencia empeora el puntaje."""
    out = score_zones(_features(demanda=[100.0, 100.0, 100.0], competencia=[1.0, 5.0, 9.0]))
    assert list(out.index) == ["A", "B", "C"]


def test_mas_tiempo_de_viaje_empeora_el_puntaje():
    """A igualdad de lo demás, más tiempo de viaje empeora el puntaje."""
    out = score_zones(_features(demanda=[100.0] * 3, tiempo_viaje_prom=[5.0, 15.0, 30.0]))
    assert list(out.index) == ["A", "B", "C"]


def test_zona_sin_dato_se_trata_como_neutral_no_como_la_peor():
    """Una zona sin dato en una dimensión se trata como neutral (0,5), no como la peor, y se anota cuántas dimensiones tenían dato."""
    out = score_zones(_features(demanda=[100.0, float("nan"), 300.0]))
    assert out.loc["B", "demanda_norm"] != out.loc["B", "demanda_norm"]  # NaN en la columna normalizada
    # pero el puntaje usa 0.5 en esa dimensión: queda entre la peor (A) y la mejor (C)
    assert out.loc["A", "score"] < out.loc["B", "score"] < out.loc["C", "score"]
    assert out.loc["B", "dimensiones_con_dato"] == 2
    assert out.loc["A", "dimensiones_con_dato"] == 3


def test_un_peso_en_cero_ignora_esa_dimension():
    """Un peso en 0 hace que esa dimensión no influya en el puntaje."""
    out = score_zones(_features(), {"demanda": 0.0, "competencia": 0.5, "accesibilidad": 0.5})
    # sin demanda ni variación en las otras dos, las tres zonas empatan
    assert out["score"].nunique() == 1


def test_el_puntaje_queda_entre_0_y_1():
    """El puntaje de cada zona queda entre 0 y 1."""
    out = score_zones(_features(competencia=[1.0, 5.0, 9.0], tiempo_viaje_prom=[5.0, 15.0, 30.0]))
    assert out["score"].between(0, 1).all()


# ---------------------------------------------------------------------------
# recommend_locations (extremo a extremo)
# ---------------------------------------------------------------------------


def test_recomienda_de_extremo_a_extremo(db):
    """La recomendación de extremo a extremo devuelve todas las zonas ordenadas por puntaje y con el desglose completo, no solo el puntaje final."""
    db.save_demographics([{"zone_name": z, "population": 1000 * (i + 1)} for i, z in enumerate(LOCATIONS)])
    db.save_pois([_poi(1, "food_drink", "Sliema")])
    db.save_records_to_sqlite([_medicion(datetime.now(timezone.utc) - timedelta(minutes=5), "Msida", "Gzira", 10.0)])
    out = recommend_locations(db, "quiero abrir una pizzería")

    assert set(out.index) == set(LOCATIONS)
    assert (out["categoria"] == "food_drink").all()
    assert out["score"].is_monotonic_decreasing
    # el desglose completo está presente, no solo el puntaje final: lo crudo, lo normalizado y lo que aportó cada uno
    for col in (
        "demanda",
        "competencia",
        "competencia_cruda",
        "tiempo_viaje_prom",
        "demanda_norm",
        "competencia_norm",
        "accesibilidad_norm",
        "aporte_demanda",
        "aporte_competencia",
        "aporte_accesibilidad",
        "dimensiones_con_dato",
    ):
        assert col in out.columns
    # el puntaje es exactamente la suma de lo que aportó cada criterio: nada se cuela por fuera
    aportes = [c for c in out.columns if c.startswith("aporte_")]
    assert out["score"].round(9).equals(out[aportes].sum(axis=1).round(9))


def test_recomendar_con_texto_incomprensible_lanza_error(db):
    """Un texto que no se entiende como negocio lanza `ValueError`."""
    with pytest.raises(ValueError):
        recommend_locations(db, "asdfgh qwerty")


def test_recomendar_acepta_pesos_personalizados(db):
    """Con pesos personalizados, todo el peso en demanda hace ganar a la zona más poblada."""
    db.save_demographics([{"zone_name": z, "population": 1000 * (i + 1)} for i, z in enumerate(LOCATIONS)])
    solo_demanda = {"demanda": 1.0, "competencia": 0.0, "accesibilidad": 0.0}
    out = recommend_locations(db, "farmacia", weights=solo_demanda)
    # con todo el peso en demanda, gana la zona más poblada (la última guardada)
    assert out.index[0] == list(LOCATIONS)[-1]


class _ModeloFalso:
    """Un modelo de texto que siempre responde la misma categoría (para no depender del modelo real)."""

    def __init__(self, categoria):
        self.categoria = categoria

    def clasificar(self, texto):
        return self.categoria, 0.9


def test_recomendar_con_modelo_usa_el_modelo_solo_si_las_palabras_clave_no_reconocen(db):
    """Un texto que las palabras clave no reconocen se interpreta con el modelo; uno que sí reconocen ignora al modelo."""
    out = recommend_locations(db, "zzz qqq", modelo_texto=_ModeloFalso("sport"))
    assert out["categoria"].iloc[0] == "sport"
    out = recommend_locations(db, "una farmacia", modelo_texto=_ModeloFalso("sport"))
    assert out["categoria"].iloc[0] == "hospital"


def test_recomendar_sin_modelo_sigue_fallando_con_un_texto_que_las_palabras_clave_no_reconocen(db):
    """Sin modelo (el comportamiento por defecto) un texto desconocido da el mismo error de siempre."""
    with pytest.raises(ValueError):
        recommend_locations(db, "zzz qqq")


def test_recomendar_por_categoria_da_lo_mismo_que_recomendar_por_texto(db):
    """`recommend_for_category` es la segunda mitad de `recommend_locations`: para la misma categoría, el mismo resultado."""
    por_texto = recommend_locations(db, "farmacia")
    por_categoria = recommend_for_category(db, "hospital")
    assert por_texto.equals(por_categoria)


# ---------------------------------------------------------------------------
# criterios, lentes del panorama y filtro de zonas
# ---------------------------------------------------------------------------
def _medianas(**cols):
    base = {
        "mercado_mediana": [0.1, 0.2, 0.3],
        "proveedores_mediana": [1.0, 2.0, 3.0],
        "diversidad_mediana": [0.2, 0.4, 0.6],
    }
    base.update(cols)
    return pd.DataFrame(base, index=pd.Index(["A", "B", "C"], name="zone_name"))


def _features6(**cols):
    """Las tres de la base más las tres lentes; `cols` puede sobrescribir cualquiera de las seis."""
    de_lentes = {k: v for k, v in cols.items() if k.endswith("_mediana")}
    de_base = {k: v for k, v in cols.items() if not k.endswith("_mediana")}
    return _features(**de_base).join(_medianas(**de_lentes))


def test_criterios_disponibles_son_los_que_tienen_columna_con_datos():
    """Sin las lentes del panorama quedan los tres de la base; con ellas, los seis."""
    assert [c.clave for c in ls.criterios_disponibles(_features())] == ["demanda", "competencia", "accesibilidad"]
    assert [c.clave for c in ls.criterios_disponibles(_features6())] == [c.clave for c in ls.CRITERIOS]
    # una columna presente pero toda vacía no cuenta: no se puede puntuar con ella
    vacia = _features6(mercado_mediana=[float("nan")] * 3)
    assert "mercado" not in [c.clave for c in ls.criterios_disponibles(vacia)]


def test_pesos_por_defecto_se_renormalizan_a_los_criterios_que_haya():
    """Sin data/ml, los tres de la base se reparten el total conservando sus proporciones."""
    tres = ls.criterios_disponibles(_features())
    pesos = ls.pesos_por_defecto(tres)
    assert sum(pesos.values()) == pytest.approx(1.0)
    assert pesos["demanda"] / pesos["competencia"] == pytest.approx(0.30 / 0.25)
    assert sum(ls.pesos_por_defecto(ls.CRITERIOS).values()) == pytest.approx(1.0)


def test_con_las_seis_dimensiones_el_puntaje_las_usa_todas():
    out = score_zones(_features6())
    for criterio in ls.CRITERIOS:
        assert f"aporte_{criterio.clave}" in out.columns
    assert out["criterios_puntuados"].iloc[0] == 6
    aportes = [c for c in out.columns if c.startswith("aporte_")]
    assert out["score"].round(9).equals(out[aportes].sum(axis=1).round(9))


def test_mas_proveedores_y_mas_diversidad_mejoran_el_puntaje():
    """Las lentes nuevas van en el sentido natural: más es mejor, sin invertir."""
    iguales = dict(demanda=[100.0] * 3, competencia=[5.0] * 3, tiempo_viaje_prom=[10.0] * 3)
    solo_prov = {"proveedores": 1.0}
    out = score_zones(_features6(**iguales), solo_prov)
    assert list(out.index) == ["C", "B", "A"]
    out_div = score_zones(_features6(**iguales), {"diversidad": 1.0})
    assert list(out_div.index) == ["C", "B", "A"]


def test_un_criterio_sin_datos_se_deja_fuera_y_el_resto_se_reparte_su_peso():
    """Puntuarlo con 0,5 para todas sería inventarse un dato; se omite y se avisa en el log."""
    sin_rutas = _features(tiempo_viaje_prom=[float("nan")] * 3)
    out = score_zones(sin_rutas, {"demanda": 0.5, "competencia": 0.25, "accesibilidad": 0.25})
    assert "aporte_accesibilidad" not in out.columns
    assert out["criterios_puntuados"].iloc[0] == 2
    # los dos que quedan conservan su proporción (0.5 : 0.25 -> 2/3 : 1/3)
    assert out.loc["C", "aporte_demanda"] == pytest.approx(2 / 3 * out.loc["C", "demanda_norm"])


def test_si_ningun_criterio_pedido_tiene_datos_se_lanza_error():
    vacias = _features(demanda=[float("nan")] * 3, competencia=[float("nan")] * 3, tiempo_viaje_prom=[float("nan")] * 3)
    with pytest.raises(ValueError, match="Ningún criterio"):
        score_zones(vacias, {"demanda": 1.0})


def test_si_al_quitar_los_criterios_sin_datos_todo_lo_que_queda_pesa_cero_se_lanza_error():
    """Caso de borde: el único criterio con peso no tiene datos y el que sí los tiene pesa 0. No hay nada que ordenar."""
    sin_rutas = _features(tiempo_viaje_prom=[float("nan")] * 3)
    with pytest.raises(ValueError, match="cero"):
        score_zones(sin_rutas, {"demanda": 0.0, "accesibilidad": 1.0})


def test_filtrar_zonas_no_cambia_el_puntaje_solo_las_filas():
    """Se puntúa sobre todas y luego se filtra: si normalizáramos sobre el subconjunto, el mismo sitio cambiaría de
    nota según con quién se le compare."""
    todas = score_zones(_features())
    dos = ls.filter_zones(todas, ["A", "C"])
    assert list(dos.index) == ["C", "A"]
    assert dos.loc["A", "score"] == todas.loc["A", "score"]
    assert ls.filter_zones(todas, None).equals(todas)


def test_build_zone_features_une_las_lentes_del_panorama(db):
    """Con `medianas`, la tabla de features trae también las columnas de las lentes, listas para puntuar."""
    medianas = pd.DataFrame(
        {"mercado_mediana": 0.5, "proveedores_mediana": 2.0, "diversidad_mediana": 0.3},
        index=pd.Index(list(LOCATIONS), name="zone_name"),
    )
    con = ls.build_zone_features(db, "food_drink", medianas=medianas)
    assert {"mercado_mediana", "proveedores_mediana", "diversidad_mediana"} <= set(con.columns)
    sin = ls.build_zone_features(db, "food_drink")
    assert "mercado_mediana" not in sin.columns


def test_el_resultado_trae_el_peso_usado_de_cada_criterio_puntuado():
    """Cada criterio puntuado deja su `peso_<clave>`, igual al pasado (aquí ya suman 1), constante en todas las filas.
    Importa porque así `aporte = peso × normalizado` se comprueba leyendo solo el resultado, sin reconstruir los pesos.
    """
    pesos = {"demanda": 0.5, "competencia": 0.3, "accesibilidad": 0.2}
    out = score_zones(_features(competencia=[1.0, 5.0, 9.0], tiempo_viaje_prom=[5.0, 15.0, 30.0]), pesos)
    for clave, peso in pesos.items():
        assert out[f"peso_{clave}"].tolist() == pytest.approx([peso] * 3)
        assert out[f"aporte_{clave}"].tolist() == pytest.approx((peso * out[f"{clave}_norm"].fillna(0.5)).tolist())


def test_el_peso_del_resultado_es_el_efectivo_tras_renormalizar_y_quitar_lo_que_no_tiene_datos():
    """Sin rutas, la accesibilidad se omite y los otros dos se reparten su peso (0,5 : 0,25 -> 2/3 : 1/3). El
    `peso_<clave>` debe ser ese peso EFECTIVO, el que produjo el aporte, no el 0,5 que se pidió; y no hay columna para
    el criterio omitido."""
    sin_rutas = _features(tiempo_viaje_prom=[float("nan")] * 3)
    out = score_zones(sin_rutas, {"demanda": 0.5, "competencia": 0.25, "accesibilidad": 0.25})
    assert out["peso_demanda"].tolist() == pytest.approx([2 / 3] * 3)
    assert out["peso_competencia"].tolist() == pytest.approx([1 / 3] * 3)
    assert "peso_accesibilidad" not in out.columns
