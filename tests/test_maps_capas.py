"""Tests de las capas del mapa de Maps: rutas, pines de POIs y mapa de calor, con interruptores independientes.

Se comprueba qué trazas lleva la figura que se entrega a plotly (tipo y número), no el aspecto. El coroplético de
celdas no está en Maps a propósito (ver `render_map_section`), así que aquí no se prueba.
"""

import math
import sys
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from src.database import RouteDatabase  # noqa: E402
from src.locations import LOCATIONS, ROUTES  # noqa: E402
from streamlit_app.dashboards import maps_dashboard as mp  # noqa: E402

APP_MAPS = (
    f"import sys\nsys.path.insert(0, r'{ROOT}')\nfrom streamlit_app.dashboards import maps_dashboard as m\nm.main()\n"
)


@pytest.fixture
def db(tmp_path, monkeypatch):
    """Base temporal con POIs de dos categorías de Overpass y dos de Foursquare, cada una en coordenadas propias."""
    base = RouteDatabase(tmp_path / "t.csv", tmp_path / "m.db")
    base.init_sqlite()
    st.cache_data.clear()
    monkeypatch.setattr(mp, "get_database", lambda: base)
    base.save_pois(
        [
            {
                "osm_type": "node",
                "osm_id": 1,
                "category": "school",
                "name": "E1",
                "latitude": 35.90,
                "longitude": 14.50,
            },
            {
                "osm_type": "node",
                "osm_id": 2,
                "category": "school",
                "name": "E2",
                "latitude": 35.91,
                "longitude": 14.51,
            },
            {
                "osm_type": "node",
                "osm_id": 3,
                "category": "hospital",
                "name": "H1",
                "latitude": 35.92,
                "longitude": 14.52,
            },
            {"osm_type": "node", "osm_id": 4, "category": "mall", "name": "M1", "latitude": 35.93, "longitude": 14.53},
        ]
    )
    base.save_pois_foursquare(
        [
            {"fsq_place_id": "a", "category": "retail", "name": "R1", "latitude": 35.80, "longitude": 14.40},
            {"fsq_place_id": "b", "category": "services", "name": "S1", "latitude": 35.81, "longitude": 14.41},
        ]
    )
    yield base
    st.cache_data.clear()


def _figura(monkeypatch, db, **kw):
    """Llama a `render_map_section` y devuelve la figura entregada a plotly."""
    entregadas = []
    monkeypatch.setattr(mp.st, "plotly_chart", lambda fig, **_kw: entregadas.append(fig))
    mp.render_map_section(db, ROUTES[:2], kw.pop("cats", ["school", "hospital"]), kw.pop("fuente", "overpass"), **kw)
    assert len(entregadas) == 1
    return entregadas[0]


def _lineas_de_color(fig):
    """Las líneas que colorean rutas, sin los rebordes oscuros que van debajo."""
    return [t for t in fig.data if getattr(t, "mode", None) == "lines" and t.name != mp.NOMBRE_TRAZA_REBORDE]


def _tipos(fig):
    return [t.type for t in fig.data]


def test_el_estado_por_defecto_es_rutas_y_pines_con_el_calor_apagado(db, monkeypatch):
    """Sin tocar los interruptores no hay trazas de densidad: la pantalla no cambia para quien no la toca."""
    fig = _figura(monkeypatch, db)
    assert "densitymap" not in _tipos(fig)
    assert len(_lineas_de_color(fig)) == 2
    assert mp.POI_CATEGORY_STYLE["school"]["label"] in [t.name for t in fig.data]


def test_los_interruptores_de_la_pantalla_nacen_con_rutas_y_pines_encendidos_y_calor_apagado(db):
    """Los tres checkbox reales de la pantalla: rutas y pines marcados, calor desmarcado (el contrato del defecto)."""
    at = AppTest.from_string(APP_MAPS, default_timeout=120)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert [(c.label, c.value) for c in at.checkbox] == [
        ("Rutas", True),
        ("Pines de infraestructura", True),
        ("Mapa de calor de infraestructura", False),
    ]


def test_cada_interruptor_anade_y_quita_exactamente_sus_trazas(db, monkeypatch):
    """Rutas y pines son `scattermap`; el calor es `densitymap`. Encender o apagar una capa no toca las otras: si el
    calor retirara pines, o los pines arrastraran rutas, las capas no serían independientes."""
    solo_rutas = _figura(monkeypatch, db, mostrar_pines=False)
    assert set(_tipos(solo_rutas)) == {"scattermap"}
    n_rutas = len(solo_rutas.data)  # 2 rutas (reborde y color cada una) + la traza de ubicaciones
    assert n_rutas == 5

    solo_pines = _figura(monkeypatch, db, mostrar_rutas=False)
    # la traza de ubicaciones (siempre presente) y una por categoría (school, hospital)
    assert _tipos(solo_pines) == ["scattermap"] * 3
    assert not [t for t in solo_pines.data if t.mode == "lines"]

    solo_calor = _figura(monkeypatch, db, mostrar_rutas=False, mostrar_pines=False, mostrar_calor=True)
    assert _tipos(solo_calor) == ["scattermap", "densitymap"]  # las ubicaciones y el calor

    todas = _figura(monkeypatch, db, mostrar_calor=True)
    assert sorted(_tipos(todas)) == sorted(["scattermap"] * (n_rutas + 2) + ["densitymap"])


def test_el_mapa_de_calor_no_lleva_z_porque_cada_poi_cuenta_uno(db, monkeypatch):
    """Sin `z` y con el radio de la constante: el calor es densidad pura, no una magnitud ponderada."""
    fig = _figura(monkeypatch, db, mostrar_rutas=False, mostrar_pines=False, mostrar_calor=True)
    calor = next(t for t in fig.data if t.type == "densitymap")
    assert calor.z is None
    assert calor.radius == mp.HEAT_RADIUS_PX


def test_la_escala_del_calor_es_fija_y_se_lee_como_un_recuento_de_pois(db, monkeypatch):
    """zmin y zmax van fijos: sin ellos el pico de cada foco valdría siempre el color máximo y un foco de 54 POIs
    saldría igual que uno de 18 (la capa no diría cuántos). Sin `z` cada POI pesa 1/(zmax-zmin) y el núcleo de
    MapLibre aporta 1/√(2π) de ese peso, así que el tope se alcanza con zmax·√(2π) POIs coincidentes: ese es el
    recuento que expresa la constante."""
    fig = _figura(monkeypatch, db, mostrar_rutas=False, mostrar_pines=False, mostrar_calor=True)
    calor = next(t for t in fig.data if t.type == "densitymap")
    assert calor.zmin == 0
    assert calor.zmax == pytest.approx(mp.HEAT_ZMAX)
    assert calor.zmax * math.sqrt(2 * math.pi) == pytest.approx(mp.HEAT_POIS_PARA_SATURAR)
    assert mp.HEAT_ZMAX == pytest.approx(10, abs=0.1)  # el equivalente a zmax≈10 con el que se midió


def test_el_radio_y_la_opacidad_del_calor_son_los_medidos(db, monkeypatch):
    """10 px (único radio útil a zoom de isla y de zona) y 0,5 (a 0,7 los rótulos de la tesela quedaban a 1,6:1)."""
    fig = _figura(monkeypatch, db, mostrar_rutas=False, mostrar_pines=False, mostrar_calor=True)
    calor = next(t for t in fig.data if t.type == "densitymap")
    assert calor.radius == 10
    assert calor.opacity == 0.5


@pytest.mark.parametrize(
    "pines, calor, sale",
    [(True, True, True), (True, False, False), (False, True, False), (False, False, False)],
)
def test_el_pie_de_zooms_distintos_sale_solo_con_pines_y_calor_a_la_vez(db, monkeypatch, pines, calor, sale):
    """Con los dos encendidos el calor queda tapado por los pines a zoom de isla y el mapa parece igual con y sin él:
    quien marque la casilla pensaría que no funciona. El pie explica que sirven a zooms distintos, y solo sale cuando
    las dos casillas están encendidas (no con una sola ni con ninguna)."""
    pies = []
    monkeypatch.setattr(mp.st, "caption", lambda texto, *a, **k: pies.append(texto))
    _figura(monkeypatch, db, mostrar_pines=pines, mostrar_calor=calor)
    assert any("zooms distintos" in p for p in pies) == sale


@pytest.mark.parametrize(
    "fuente, cats, n",
    [("overpass", ["school"], 2), ("overpass", ["school", "hospital"], 3), ("foursquare", ["retail", "services"], 2)],
)
def test_el_pie_dice_el_recuento_real_de_lo_que_se_dibuja(db, monkeypatch, fuente, cats, n):
    """La cifra del pie es la de los POIs seleccionados (varias selecciones, ambas fuentes), no una escrita a mano:
    con otra categoría o con Foursquare un número fijo sería el de otra pantalla. Y no presupone una categoría."""
    pies = []
    monkeypatch.setattr(mp.st, "caption", lambda texto, *a, **k: pies.append(texto))
    _figura(monkeypatch, db, fuente=fuente, cats=cats, mostrar_calor=True)
    pie = next(p for p in pies if "zooms distintos" in p)
    assert f"los {n} POIs" in pie
    assert "2.039" not in pie and "Comercios" not in pie


def test_el_pie_sin_pois_que_contar_no_lleva_cifra(db, monkeypatch):
    """Sin fuente o sin categorías no hay recuento: la frase queda en términos generales, sin ningún número."""
    pies = []
    monkeypatch.setattr(mp.st, "caption", lambda texto, *a, **k: pies.append(texto))
    _figura(monkeypatch, db, fuente=None, cats=[], mostrar_calor=True)
    pie = next(p for p in pies if "zooms distintos" in p)
    assert not any(c.isdigit() for c in pie)


def test_apagar_rutas_conserva_los_nombres_de_las_siete_zonas_y_quita_las_lineas(db, monkeypatch):
    """Las ubicaciones son el marco de referencia del proyecto, no un dato de tráfico: el interruptor de rutas quita
    las líneas, no los rótulos de las zonas. Sin ellas quedaría un mapa de Malta sin un solo punto de referencia."""
    fig = _figura(monkeypatch, db, mostrar_rutas=False, mostrar_pines=False)
    assert not [t for t in fig.data if t.mode == "lines"]
    ubicaciones = [t for t in fig.data if t.name == mp.NOMBRE_TRAZA_UBICACIONES]
    assert len(ubicaciones) == 1
    assert sorted(ubicaciones[0].text) == sorted(LOCATIONS.keys())
    assert len(ubicaciones[0].text) == 7


def test_apagar_todas_las_capas_no_revienta_y_avisa_aunque_las_ubicaciones_sigan(db, monkeypatch):
    """Con las tres apagadas no hay excepción y se avisa. El aviso depende de los interruptores, no de que la figura
    esté vacía: las ubicaciones siempre están, así que la figura nunca queda sin trazas."""
    avisos = []
    monkeypatch.setattr(mp.st, "info", lambda texto, *a, **k: avisos.append(texto))
    fig = _figura(monkeypatch, db, mostrar_rutas=False, mostrar_pines=False, mostrar_calor=False)
    assert [t.name for t in fig.data] == [mp.NOMBRE_TRAZA_UBICACIONES]
    assert any("ninguna capa" in a for a in avisos)


@pytest.mark.parametrize(
    "kw, esperado",
    [
        (dict(fuente=None, cats=[], mostrar_calor=True), "necesita una fuente de infraestructura"),
        (dict(fuente="overpass", cats=[], mostrar_calor=True), "necesita al menos una categoría"),
        (dict(fuente="overpass", cats=[]), "ninguna categoría"),
    ],
)
def test_si_se_piden_pois_sin_fuente_o_sin_categorias_la_pantalla_dice_por_que_no_pinta(db, monkeypatch, kw, esperado):
    """Una pantalla que no muestra algo tiene que decir por qué: calor sin fuente o sin categorías, y pines con fuente
    pero sin categorías, avisan en vez de quedarse callados."""
    avisos = []
    monkeypatch.setattr(mp.st, "info", lambda texto, *a, **k: avisos.append(texto))
    _figura(monkeypatch, db, **kw)
    assert any(esperado in a for a in avisos), avisos


def test_la_pantalla_arranca_con_overpass_y_los_pines_dibujan_sin_tocar_nada(db, monkeypatch):
    """Visibilidad (#104): con «Ninguna» por defecto las casillas de pines y de calor no dibujaban nada y el mapa de calor
    era invisible. Sin tocar ningún control, la fuente es Overpass y los pines de sus categorías por defecto están."""
    figuras = []
    monkeypatch.setattr(mp.st, "plotly_chart", lambda fig, **_kw: figuras.append(fig))
    at = AppTest.from_string(APP_MAPS, default_timeout=120)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    fuente = next(r for r in at.radio if r.label == "Fuente de infraestructura")
    assert fuente.value == "Overpass (OSM)" and fuente.value != "Ninguna"
    nombres = [t.name for t in figuras[-1].data]
    assert mp.POI_CATEGORY_STYLE["school"]["label"] in nombres
    assert mp.POI_CATEGORY_STYLE["hospital"]["label"] in nombres


def test_con_la_fuente_por_defecto_el_calor_dibuja_al_encenderlo_y_no_salta_ningun_aviso(db, monkeypatch):
    """Con el arranque nuevo basta marcar el calor para verlo (antes pedía elegir fuente), y el aviso de «fuente sin
    categorías» no sale: las categorías por defecto vienen marcadas."""
    figuras = []
    monkeypatch.setattr(mp.st, "plotly_chart", lambda fig, **_kw: figuras.append(fig))
    at = AppTest.from_string(APP_MAPS, default_timeout=120)
    at.run()
    next(c for c in at.checkbox if c.label.startswith("Mapa de calor")).check().run()
    assert not at.exception, [e.value for e in at.exception]
    assert "densitymap" in [t.type for t in figuras[-1].data]
    assert not [i for i in at.info if "categor" in i.value or "fuente" in i.value]


def test_el_estado_por_defecto_no_anade_avisos_nuevos(db, monkeypatch):
    """Sin fuente ni categorías (quien elige «Ninguna» a mano) los pines no avisan: es el contrato de #102, y no se
    cambia aquí. Lo que cambió en #104 es que «Ninguna» ya no es el arranque."""
    avisos = []
    monkeypatch.setattr(mp.st, "info", lambda texto, *a, **k: avisos.append(texto))
    _figura(monkeypatch, db, fuente=None, cats=[])
    assert avisos == []


@pytest.mark.parametrize("fuente, cats", [("overpass", ["school", "hospital"]), ("foursquare", ["retail", "services"])])
def test_el_calor_usa_los_mismos_pois_que_los_pines(db, monkeypatch, fuente, cats):
    """Misma fuente y mismas categorías (parametrizado por fuente): los puntos del calor son exactamente los de los
    pines. Si el calor leyera de otra fuente, las capas no se compondrían y el selector único sería mentira."""
    fig = _figura(monkeypatch, db, fuente=fuente, cats=cats, mostrar_rutas=False, mostrar_calor=True)
    calor = next(t for t in fig.data if t.type == "densitymap")
    pines = [t for t in fig.data if t.type == "scattermap" and t.name != mp.NOMBRE_TRAZA_UBICACIONES]
    puntos_calor = set(zip(calor.lat, calor.lon))
    puntos_pines = {p for t in pines for p in zip(t.lat, t.lon)}
    assert puntos_calor == puntos_pines and len(puntos_calor) > 0


def test_el_calor_respeta_las_categorias_elegidas(db, monkeypatch):
    """Si se elige solo `hospital`, el calor lleva un único punto: no mezcla las categorías no elegidas."""
    fig = _figura(monkeypatch, db, cats=["hospital"], mostrar_rutas=False, mostrar_pines=False, mostrar_calor=True)
    calor = next(t for t in fig.data if t.type == "densitymap")
    assert list(zip(calor.lat, calor.lon)) == [(35.92, 14.52)]


def test_si_la_capa_de_calor_falla_el_mapa_de_rutas_y_los_pines_se_dibujan(db, monkeypatch):
    """Aislamiento: una capa de calor que añade algo y luego falla no deja restos, no tumba el mapa y se avisa."""

    def calor_roto(fig, *_a, **_k):
        fig.add_densitymap(lat=[35.9], lon=[14.5], name="calor a medias")
        raise RuntimeError("se cayó el calor")

    avisos = []
    monkeypatch.setattr(mp, "render_heat_layer", calor_roto)
    monkeypatch.setattr(mp.st, "warning", lambda texto, *a, **k: avisos.append(texto))
    fig = _figura(monkeypatch, db, mostrar_calor=True)
    assert "densitymap" not in _tipos(fig)
    assert len(_lineas_de_color(fig)) == 2  # las rutas siguen
    assert mp.POI_CATEGORY_STYLE["school"]["label"] in [t.name for t in fig.data]  # y los pines también
    assert any("el mapa de calor" in a and "se cayó el calor" in a for a in avisos)


def test_si_fallan_los_pines_el_calor_se_dibuja(db, monkeypatch):
    """El aislamiento es por capa en las dos direcciones: pines rotos no se llevan el calor ni las rutas."""

    def pines_rotos(fig, *_a, **_k):
        raise RuntimeError("pines rotos")

    monkeypatch.setattr(mp, "render_poi_layer", pines_rotos)
    monkeypatch.setattr(mp.st, "warning", lambda *a, **k: None)
    fig = _figura(monkeypatch, db, mostrar_calor=True)
    assert "densitymap" in _tipos(fig)
    assert len(_lineas_de_color(fig)) == 2
