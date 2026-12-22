"""Tests del coroplético de celdas (PR #100): cada celda se dibuja como el cuadrado de 250 m que es, en dos trazas
(tierra y borde en tierra) que comparten escala. La geometría es de `src/ml/grid.py`; el dibujo, de panorama_section."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ml import business_profiles as bp  # noqa: E402
from src.ml import grid  # noqa: E402
from src.ml import panorama_view as pv  # noqa: E402
from streamlit_app.dashboards import panorama_section as ps  # noqa: E402
from streamlit_app.dashboards import recommendation_dashboard as rd  # noqa: E402

DATA_ML = ROOT / "data" / "ml"


@pytest.fixture(autouse=True)
def limpiar():
    st.cache_data.clear()
    st.cache_resource.clear()
    yield
    st.cache_data.clear()
    st.cache_resource.clear()


@pytest.fixture(scope="module")
def vista():
    """Vista real del panorama de comida y bebida con la costa aplicada: tiene celdas `tierra` y `cercana`."""
    guardado, counts, _ = ps.load_data(DATA_ML)
    v = pv.compute_view(counts, bp.get_default_profile("food_drink"), guardado, "food_drink")
    return pv.attach_coast(v, ps.load_coast(DATA_ML))


def _celdas(fig):
    """Las trazas de coroplético con valor (sin las grises de «sin datos»): primero tierra, luego borde en tierra."""
    return [t for t in fig.data if t.type == "choroplethmap" and t.name != "sin datos"]


# ---- el GeoJSON de la rejilla ---------------------------------------------------------------------------------------
def test_el_geojson_tiene_una_feature_por_celda_con_el_anillo_cerrado_y_su_id():
    """El coroplético casa cada valor con su polígono por `properties.cell_id`: si falta una celda, no se pinta; si el
    anillo no cierra (primer punto repetido al final), el polígono es inválido para el renderizador."""
    gj = grid.cells_geojson()
    assert gj["type"] == "FeatureCollection" and len(gj["features"]) == grid.N_ROWS * grid.N_COLS
    ids = [f["properties"]["cell_id"] for f in gj["features"]]
    assert len(set(ids)) == len(ids) and ids[0] == "r00c00"
    for f in gj["features"]:
        assert f["type"] == "Feature" and f["geometry"]["type"] == "Polygon"
        (anillo,) = f["geometry"]["coordinates"]
        assert len(anillo) == 5 and anillo[0] == anillo[-1]


def test_cada_poligono_se_corresponde_con_los_limites_de_su_celda():
    """El cuadrado dibujado es el que `cell_bounds` da para esa celda, en orden (lon, lat) de GeoJSON; un polígono
    desplazado o con lat/lon cambiadas pintaría el valor en otra parte del mapa sin que nada fallara."""
    for f in grid.cells_geojson()["features"]:
        sur, oeste, norte, este = grid.cell_bounds(*grid.parse_cell_id(f["properties"]["cell_id"]))
        (anillo,) = f["geometry"]["coordinates"]
        esperado = [[oeste, sur], [este, sur], [este, norte], [oeste, norte], [oeste, sur]]
        assert np.allclose(anillo, esperado, rtol=0, atol=1e-12)


def test_el_geojson_se_construye_una_vez_y_un_subconjunto_solo_lleva_lo_pedido():
    """Plotly mete el GeoJSON entero en la figura: cada traza lleva solo sus celdas, y las features no se reconstruyen en
    cada repintado (la rejilla es fija)."""
    assert grid.cells_geojson()["features"][0] is grid.cells_geojson()["features"][0]
    sub = grid.cells_geojson(["r10c10", "r00c00", "no_existe"])
    assert [f["properties"]["cell_id"] for f in sub["features"]] == ["r10c10", "r00c00"]


# ---- las dos trazas de celdas ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("capa_brecha", [False, True], ids=["lente", "brecha"])
def test_las_dos_trazas_comparten_zmin_y_zmax(capa_brecha):
    """Sin rango fijo, cada traza normaliza el suyo y el MISMO valor sale de distinto color en la de tierra y en la de
    borde: un error de lectura grave y silencioso. El rango se calcula sobre el conjunto completo, no sobre cada
    subconjunto; para la brecha (RdBu_r) es simétrico, que es lo que `zmid=0` daría si se pudiera combinar."""
    ids = grid.cells_frame()["cell_id"].iloc[:40].tolist()
    con = pd.DataFrame({"costa": ["cercana"] * 10 + ["tierra"] * 30}, index=ids)
    # los valores extremos caen en una sola traza: con rango propio, la otra traza vería un rango distinto
    valores = pd.Series(np.linspace(-1.0, 3.0, 40), index=ids)
    capa = pv.CAPA_BRECHA if capa_brecha else "otra"
    tierra, borde = [t for t in ps.trazas_celdas(con, valores, "Lente", capa, [""] * 40) if t.type == "choroplethmap"]
    assert (tierra.zmin, tierra.zmax) == (borde.zmin, borde.zmax)
    esperado = (-3.0, 3.0) if capa_brecha else (-1.0, 3.0)
    assert (tierra.zmin, tierra.zmax) == esperado
    assert not tierra.zauto and not borde.zauto


def test_solo_una_traza_enseña_la_barra_de_color(vista):
    """Dos barras de color en el mismo mapa no se leen: la escala es una, así que la barra también."""
    tierra, borde = _celdas(ps.build_map(vista, pv.available_layers(vista)[0], None))
    assert [tierra.showscale, borde.showscale] == [True, False]


def test_las_celdas_cercana_van_en_la_traza_con_borde_y_las_tierra_en_la_otra(vista):
    """El marcado de las celdas de borde sale de separar las trazas: la `cercana` lleva contorno visible y la `tierra`
    no. Si se cruzaran, el mapa marcaría como borde celdas que son tierra entera."""
    fig = ps.build_map(vista, pv.available_layers(vista)[0], None)
    tierra, borde = _celdas(fig)
    assert borde.marker.line.width == 2 and borde.marker.line.color == "#1a1a1a"
    assert tierra.marker.line.width == 1 and tierra.marker.line.color != borde.marker.line.color
    en_borde, en_tierra = set(borde.locations), set(tierra.locations)
    assert en_borde and en_tierra and not en_borde & en_tierra
    assert {vista.loc[c, "costa"] for c in en_borde} == {"cercana"}
    assert "cercana" not in {vista.loc[c, "costa"] for c in en_tierra}


def test_el_mapa_dibuja_las_1107_celdas_sin_las_de_mar(vista):
    """El filtro de costa se conserva: lo que se dibuja (con valor o gris «sin datos») son exactamente las celdas de la
    vista, 1.107, no las 1.139 anteriores al filtro."""
    fig = ps.build_map(vista, pv.available_layers(vista)[0], None)
    dibujadas = [c for t in fig.data if t.type == "choroplethmap" for c in t.locations]
    assert len(dibujadas) == len(set(dibujadas)) == len(vista) == 1107


def test_el_hover_sigue_llevando_el_aviso_de_borde_en_las_dos_trazas(vista):
    """El hover de una celda `cercana` conserva el aviso del PR #99 con el nuevo dibujo, y el de una `tierra` no lo
    lleva. Se mira el `hovertext` alineado con `locations`, que es lo que Plotly enseña al pasar el cursor."""
    tierra, borde = _celdas(ps.build_map(vista, pv.available_layers(vista)[0], None))
    assert len(borde.hovertext) == len(borde.locations) > 0
    assert all(pv.AVISO_CERCANA in t for t in borde.hovertext)
    assert not any(pv.AVISO_CERCANA in t for t in tierra.hovertext)
    assert all(t.startswith(c) for c, t in zip(tierra.locations, tierra.hovertext))  # el texto es de su celda


def test_el_mapa_de_la_zona_usa_el_mismo_dibujo_que_el_del_panorama(vista):
    """Los dos mapas de celdas cambian a la vez: dejar uno con puntos y otro con cuadrados repetiría la incoherencia que
    ya se corrigió en el hover. En Valletta hay celdas de borde, así que salen las dos trazas, con el mismo rango."""
    capa = pv.available_layers(vista)[0]
    pano = ps.Panorama(vista=vista, perfil=bp.get_default_profile("food_drink"), marcadas=[])
    fig = rd.build_score_map(pd.DataFrame({"score": [0.5]}, index=["Valletta"]), pano, "Valletta", capa)
    tierra, borde = _celdas(fig)
    assert (tierra.zmin, tierra.zmax) == (borde.zmin, borde.zmax)
    assert borde.marker.line.width > 0 and tierra.marker.opacity == borde.marker.opacity == ps.OPACIDAD_CELDAS
    assert not [t for t in fig.data if t.type == "scattermap" and t.name not in ("zonas", "celda marcada")]


def test_una_celda_cercana_sin_datos_lleva_borde_y_una_de_tierra_no(vista):
    """Coherencia defensiva (hoy no se ve: cada capa es todo-o-nada): una celda `cercana` sin valor lleva el mismo borde
    que las demás de borde, partiendo la traza gris en dos; si no, el borde dependería de si la celda tiene dato."""
    v = vista.copy()
    cerc = v.index[v["costa"] == "cercana"][0]
    tier = v.index[v["costa"] == "tierra"][0]
    v.loc[[cerc, tier], "mercado_total"] = np.nan
    capa = next(c for c in pv.available_layers(v) if c.startswith("Mercado"))
    grises = [t for t in ps.build_map(v, capa, None).data if t.name == "sin datos"]
    por_celda = {c: t for t in grises for c in t.locations}
    assert (por_celda[cerc].marker.line.width, por_celda[cerc].marker.line.color) == (2, "#1a1a1a")
    assert (por_celda[tier].marker.line.width, por_celda[tier].marker.line.color) == (1, "rgba(224,220,220,0.5)")
    assert pv.AVISO_CERCANA in por_celda[cerc].hovertext[list(por_celda[cerc].locations).index(cerc)]


def test_las_lineas_de_las_celdas_son_las_medidas(vista):
    """Los cuatro valores (1 px y rgba(224,220,220,0.5) en tierra; 2 px y #1a1a1a en borde) salen de una medición del
    render de MapLibre (arista entre celdas, ΔE 7,85 frente a 22,74 sin línea): cambiar cualquiera sin repetirla
    devuelve la cuadrícula oscura o la sube. Se fijan los literales a propósito, en las trazas con valor."""
    tierra, borde = _celdas(ps.build_map(vista, pv.available_layers(vista)[0], None))
    assert (tierra.marker.line.width, tierra.marker.line.color) == (1, "rgba(224,220,220,0.5)")
    assert (borde.marker.line.width, borde.marker.line.color) == (2, "#1a1a1a")
    assert tierra.marker.opacity == borde.marker.opacity == 0.5


def test_la_barra_de_color_no_invade_la_barra_de_herramientas(vista):
    """El título de la barra chocaba con la barra de herramientas de Plotly (arriba a la derecha): la barra queda más
    corta y anclada abajo, dejando libre la esquina."""
    tierra, _ = _celdas(ps.build_map(vista, pv.available_layers(vista)[0], None))
    assert tierra.colorbar.len < 1 and tierra.colorbar.y == 0 and tierra.colorbar.yanchor == "bottom"


def test_las_celdas_sin_datos_siguen_en_gris_fijo_y_como_cuadrados(vista):
    """«Sin dato» no es «valor bajo»: va en un gris fijo que no depende de la escala, y también como cuadrado."""
    v = vista.copy()
    celda = v.index[0]
    v.loc[celda, "mercado_total"] = np.nan
    capa = next(c for c in pv.available_layers(v) if c.startswith("Mercado"))
    gris = next(t for t in ps.build_map(v, capa, None).data if t.name == "sin datos")
    assert gris.type == "choroplethmap" and list(gris.locations) == [celda]
    assert {c for _, c in gris.colorscale} == {ps.GRIS_SIN_DATOS} and not gris.showscale
