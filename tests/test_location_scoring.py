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


def _medicion(ts, origin, destination, minutos, fuente="ors"):
    return {
        "timestamp": ts.isoformat(),
        "origin": origin,
        "destination": destination,
        "data_source": fuente,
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


def test_la_accesibilidad_no_mezcla_fuentes(db):
    """La accesibilidad sale solo de ORS: las mediciones de TomTom no mueven el valor ni rellenan una zona sin ORS.
    Si alguien vuelve a mezclar, el valor de cada zona pasa a depender de cuántas mediciones haya de cada proveedor."""
    ahora = datetime.now(timezone.utc)
    db.save_records_to_sqlite(
        [
            _medicion(ahora - timedelta(minutes=5), "Msida", "Gzira", 10.0),
            _medicion(ahora - timedelta(minutes=6), "Msida", "Gzira", 30.0, "tomtom"),
            _medicion(ahora - timedelta(minutes=5), "Valletta", "Sliema", 25.0, "tomtom"),
        ]
    )
    out = zone_accessibility(db)
    assert out.loc["Gzira", "tiempo_viaje_prom"] == pytest.approx(10.0)
    assert math.isnan(out.loc["Valletta", "tiempo_viaje_prom"])


# ---------------------------------------------------------------------------
# score_zones
# ---------------------------------------------------------------------------


def _features(**cols):
    zonas = ["A", "B", "C"]
    base = {"demanda": [100.0, 200.0, 300.0], "competencia": [5.0, 5.0, 5.0], "tiempo_viaje_prom": [10.0, 10.0, 10.0]}
    base.update(cols)
    return pd.DataFrame(base, index=pd.Index(zonas, name="zone_name"))


def test_pesos_por_defecto_suman_uno():
    """`DEFAULT_WEIGHTS` suma 1 y `score_zones` lo acepta tal cual (code-review: al entrar el coste sumaba 1,15 y lanzaba
    `ValueError`). Los tres de la base pesan más que las tres lentes del panorama: la población y la competencia son
    medidas directas, las lentes son proxies de OpenStreetMap."""
    assert sum(DEFAULT_WEIGHTS.values()) == pytest.approx(1.0, abs=1e-6)
    assert list(score_zones(_features(), DEFAULT_WEIGHTS).index) == ["C", "B", "A"]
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
    """Sin las lentes del panorama quedan los tres de la base; con ellas, los seis. El coste solo existe con su artefacto."""
    assert [c.clave for c in ls.criterios_disponibles(_features())] == ["demanda", "competencia", "accesibilidad"]
    assert [c.clave for c in ls.criterios_disponibles(_features6())] == [
        c.clave for c in ls.CRITERIOS if c.clave != "coste"
    ]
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
    for criterio in ls.criterios_disponibles(_features6()):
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


# ---------------------------------------------------------------------------
# sensibilidad_de_pesos
# ---------------------------------------------------------------------------


def _dos_zonas():
    """P tiene toda la demanda y la peor competencia; Q al revés. Con dos criterios el puntaje de cada zona es una recta
    que se calcula a mano: moviendo el peso de la demanda, P = t y Q = 1 − t, que se cruzan en t = 0,5."""
    return pd.DataFrame(
        {"demanda": [100.0, 0.0], "competencia": [9.0, 1.0]}, index=pd.Index(["P", "Q"], name="zone_name")
    )


def _pesos_reescalados(pesos, clave, t):
    """La regla que la función dice aplicar, escrita aparte para puntuar de verdad con `score_zones`."""
    resto = 1 - pesos[clave]
    return {k: (t if k == clave else w * (1 - t) / resto) for k, w in pesos.items()}


def test_sensibilidad_caso_hecho_a_mano_da_la_frontera_exacta():
    """Con P = t y Q = 1 − t (demanda) y P = 1 − u, Q = u (competencia), P gana para t ≥ 0,5 y para u ≤ 0,5. Un despeje
    mal hecho (otra fórmula de B, o reescalar mal) falla aquí por un número concreto, no solo si revienta."""
    f = _dos_zonas()
    out = score_zones(f, {"demanda": 0.6, "competencia": 0.4})
    r = ls.sensibilidad_de_pesos(out, ls.criterios_disponibles(f), "P")
    d, c = r["criterios"]
    assert d["clave"] == "demanda" and d["desde"] == pytest.approx(0.5) and d["hasta"] == pytest.approx(1.0)
    assert d["gana_antes"] == "Q" and d["gana_despues"] is None
    assert d["margen"] == pytest.approx(0.1) and d["sentido"] == "bajar" and d["decide"] is True
    assert c["desde"] == pytest.approx(0.0) and c["hasta"] == pytest.approx(0.5)
    assert c["gana_antes"] is None and c["gana_despues"] == "Q"
    assert c["margen"] == pytest.approx(0.1) and c["sentido"] == "subir"
    assert r["estado"] == "ok" and r["mas_fragil"] in {"demanda", "competencia"}


def test_sensibilidad_cada_frontera_es_de_verdad_una_frontera():
    """EL test: se re-puntúa con `score_zones` y los pesos reescalados en t − ε y t + ε de cada frontera, y la ganadora
    tiene que ser la zona dentro del rango y la que la función dice fuera de él. Es lo que separa un despeje defendible de
    uno que solo parece razonable. Cuatro zonas, tres criterios, un dato ausente (neutral) y pesos no triviales."""
    f = pd.DataFrame(
        {
            "demanda": [120.0, 300.0, 80.0, float("nan")],
            "competencia": [4.0, 9.0, 1.0, 5.0],
            "tiempo_viaje_prom": [12.0, 7.0, 20.0, 9.0],
        },
        index=pd.Index(["A", "B", "C", "D"], name="zone_name"),
    )
    pesos = {"demanda": 0.2, "competencia": 0.5, "accesibilidad": 0.3}
    out = score_zones(f, pesos)
    ganadora = out.index[0]
    r = ls.sensibilidad_de_pesos(out, ls.criterios_disponibles(f), ganadora)
    eps = 1e-6
    fronteras = 0
    for item in r["criterios"]:
        assert score_zones(f, _pesos_reescalados(pesos, item["clave"], item["peso"])).index[0] == ganadora
        for t, fuera, dentro in (
            (item["desde"], item["gana_antes"], item["desde"] + eps),
            (item["hasta"], item["gana_despues"], item["hasta"] - eps),
        ):
            if fuera is None:
                continue
            fronteras += 1
            assert score_zones(f, _pesos_reescalados(pesos, item["clave"], dentro)).index[0] == ganadora
            lado = t - eps if dentro > t else t + eps
            assert score_zones(f, _pesos_reescalados(pesos, item["clave"], lado)).index[0] == fuera
    assert fronteras >= 1, "el caso debe tener al menos una frontera, o el test no demuestra nada"


def _out_a_mano(zonas):
    """Un `out` mínimo con la demanda y la competencia al 0,5 cada una, de `{zona: (a, b)}` con la recta de la zona en t
    (peso de la demanda) `b + t·(a − b)`. El puntaje es el de t = 0,5 y `sensibilidad_de_pesos` solo lee eso."""
    filas = {z: {"score": 0.5 * a + 0.5 * b, "demanda_norm": a, "competencia_norm": a} for z, (a, b) in zonas.items()}
    out = pd.DataFrame.from_dict(filas, orient="index").sort_values("score", ascending=False)
    out["peso_demanda"] = out["peso_competencia"] = 0.5
    return out


def _limites_de_demanda(zonas):
    out = _out_a_mano(zonas)
    assert out.index[0] == "Z", "la zona medida debe ser la ganadora del `out` a mano"
    r = ls.sensibilidad_de_pesos(out, [ls.POR_CLAVE["demanda"], ls.POR_CLAVE["competencia"]], "Z")
    return r["criterios"][0]


def test_sensibilidad_desempate_hacia_abajo_gana_el_de_menor_pendiente():
    """Dos rivales cortan a Z en el mismo t = 0,2 por debajo del peso. Justo por debajo gana el de MENOR pendiente (R2,
    -0,3, vale 0,63 en t = 0,1 frente a 0,59 de R1). R1 va antes en el `out` para que quedarse con el primero listado,
    que es el error probable, falle aquí. La lógica estaba escrita sin ejercer."""
    d = _limites_de_demanda({"Z": (1.0, 0.5), "R1": (0.68, 0.58), "R2": (0.36, 0.66)})
    assert d["desde"] == pytest.approx(0.2) and d["gana_antes"] == "R2"
    assert d["gana_despues"] is None and d["hasta"] == pytest.approx(1.0)


def test_sensibilidad_desempate_hacia_arriba_gana_el_de_mayor_pendiente():
    """Dos rivales cortan a Z en el mismo t = 0,8 por encima del peso. Justo por encima gana el de MAYOR pendiente (R4,
    0,7, frente a 0,5 de R3). R3 va antes en el `out`, para que quedarse con el primero listado falle."""
    d = _limites_de_demanda({"Z": (0.7, 0.3), "R3": (0.72, 0.22), "R4": (0.76, 0.06)})
    assert d["hasta"] == pytest.approx(0.8) and d["gana_despues"] == "R4"
    assert d["gana_antes"] is None and d["desde"] == pytest.approx(0.0)


def test_sensibilidad_desempate_tolera_cortes_casi_iguales_en_t():
    """Regresión de code-review: la comparación de cortes usaba la tolerancia de PENDIENTE (1e-12), una magnitud distinta
    a la de `t`. Aquí R1 corta a Z en 0,2 + 5e-11 y R2 en 0,2: con 1e-12 R1 era el único «empatado» y se nombraba a R1;
    con la tolerancia sobre t (1e-9) son el mismo punto y gana por debajo el de menor pendiente, R2."""
    t1 = 0.2 + 5e-11
    b1 = (0.5 + 0.5 * t1) - 0.1 * t1  # recta de pendiente 0,1 que corta a Z (0,5 + 0,5·t) en t1
    d = _limites_de_demanda({"Z": (1.0, 0.5), "R1": (b1 + 0.1, b1), "R2": (0.36, 0.66)})
    assert d["desde"] == pytest.approx(0.2) and d["gana_antes"] == "R2"


def test_sensibilidad_sin_ningun_cambio_se_dice_aparte_del_rango():
    """Una zona que es la mejor en todos los criterios gana con cualquier peso: `decide` es False, sin margen ni
    zona rival. Es el caso más valioso y no debe poder confundirse con un rango «de 0 a 1» de un criterio que sí decide.
    """
    f = pd.DataFrame(
        {"demanda": [300.0, 200.0, 100.0], "competencia": [1.0, 5.0, 9.0]},
        index=pd.Index(list("ABC"), name="zone_name"),
    )
    out = score_zones(f, {"demanda": 0.5, "competencia": 0.5})
    r = ls.sensibilidad_de_pesos(out, ls.criterios_disponibles(f), "A")
    assert all(not i["decide"] and i["margen"] is None and i["gana_antes"] is None for i in r["criterios"])
    assert all(i["desde"] == 0.0 and i["hasta"] == 1.0 for i in r["criterios"])
    assert r["mas_fragil"] is None


def test_sensibilidad_una_sola_zona_o_zona_ausente_devuelve_none():
    """Sin con quién compararse no hay sensibilidad: None (no un dict vacío), como `build_comparison`. Una zona que no
    está en la tabla tampoco revienta."""
    f = _dos_zonas()
    out = score_zones(f, {"demanda": 0.6, "competencia": 0.4})
    cs = ls.criterios_disponibles(f)
    assert ls.sensibilidad_de_pesos(out.iloc[:1], cs, "P") is None
    assert ls.sensibilidad_de_pesos(out, cs, "Atlantis") is None


def test_sensibilidad_solo_mide_a_la_ganadora():
    """Pedir el rango de quien NO gana lanza ValueError: un «rango en que gana» de una zona que hoy pierde respondería otra
    pregunta, y devolverlo en silencio sería inventar un resultado."""
    f = _dos_zonas()
    out = score_zones(f, {"demanda": 0.6, "competencia": 0.4})
    with pytest.raises(ValueError):
        ls.sensibilidad_de_pesos(out, ls.criterios_disponibles(f), "Q")


def test_sensibilidad_con_un_solo_criterio_no_calcula_nada():
    """Con un criterio puntuado su peso es 1: moverlo no deja suma que reescalar. Se dice (`un_criterio`) y no se inventa
    un rango."""
    f = _dos_zonas()
    out = score_zones(f, {"demanda": 1.0})
    r = ls.sensibilidad_de_pesos(out, ls.criterios_disponibles(f), out.index[0])
    assert r["estado"] == "un_criterio" and r["criterios"] == [] and r["mas_fragil"] is None


def test_sensibilidad_con_peso_uno_no_divide_por_cero():
    """Con demanda = 1 y competencia = 0 (ambas en `out`), reescalar el resto de demanda divide por 1 − 1 = 0. Esa fila
    queda `peso_total` sin rango; la de competencia (peso 0) sí se calcula y no revienta."""
    f = _dos_zonas()
    out = score_zones(f, {"demanda": 1.0, "competencia": 0.0})
    r = ls.sensibilidad_de_pesos(out, ls.criterios_disponibles(f), out.index[0])
    d, c = r["criterios"]
    assert d["estado"] == "peso_total" and "desde" not in d
    assert c["estado"] == "calculada" and math.isfinite(c["desde"]) and math.isfinite(c["hasta"])


def test_sensibilidad_zonas_identicas_no_se_cortan_ni_revientan():
    """Dos zonas con exactamente los mismos datos dan rectas idénticas: no hay cruce, la ganadora (la primera del orden)
    no cambia nunca y el cálculo no divide por una pendiente cero."""
    f = pd.DataFrame(
        {"demanda": [10.0, 10.0, 0.0], "competencia": [1.0, 1.0, 9.0]}, index=pd.Index(list("ABC"), name="zone_name")
    )
    out = score_zones(f, {"demanda": 0.5, "competencia": 0.5})
    r = ls.sensibilidad_de_pesos(out, ls.criterios_disponibles(f), out.index[0])
    assert all(not i["decide"] for i in r["criterios"])


def test_un_radio_mayor_que_el_recolectado_avisa(db, caplog):
    """El recolector solo garantiza POIs hasta `RADIO_ZONA_M`: con un radio mayor las zonas del borde cuentan de menos y el
    número no lo delata. Con el radio por defecto no hay nada que avisar."""
    with caplog.at_level("WARNING", logger=ls.__name__):
        zone_competition(db, "business")
        assert not caplog.records
        zone_competition(db, "business", radius_m=3000)
    assert "3000" in caplog.text and "competidores de menos" in caplog.text
