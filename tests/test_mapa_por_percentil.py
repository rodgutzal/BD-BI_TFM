"""Tests del selector «Color por: valor / percentil» de los mapas de celdas (PR #103). El modo cambia solo el COLOR: el
hover sigue diciendo el valor bruto, y el percentil que se pinta es el de la vista, el mismo que usa la ★."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ml import business_profiles as bp  # noqa: E402
from src.ml import panorama_view as pv  # noqa: E402
from streamlit_app.dashboards import panorama_section as ps  # noqa: E402
from streamlit_app.dashboards import recommendation_dashboard as rd  # noqa: E402

DATA_ML = ROOT / "data" / "ml"
MERCADO = "Mercado (índice 0-1)"
COMPETENCIA = "Competencia directa (conteo ponderado)"

APP_SECCION = """
import sys
sys.path.insert(0, {raiz!r})
from streamlit_app.dashboards.panorama_section import render_panorama_section
render_panorama_section("food_drink", None)
"""

APP_RECO = """
import sys
sys.path.insert(0, {raiz!r})
import pandas as pd
from src.ml import business_profiles as bp
from src.ml import panorama_view as pv
from streamlit_app.dashboards import panorama_section as ps
from streamlit_app.dashboards import recommendation_dashboard as rd
from pathlib import Path
ruta = Path({datos!r})
guardado, counts, _ = ps.load_data(ruta)
v = pv.compute_view(counts, bp.get_default_profile("food_drink"), guardado, "food_drink")
v = pv.attach_coast(v, ps.load_coast(ruta))
pano = ps.Panorama(vista=v, perfil=bp.get_default_profile("food_drink"), marcadas=[])
rd.render_score_map(pd.DataFrame({{"score": [0.5]}}, index=["Valletta"]), pano, "Valletta", "food_drink")
"""


@pytest.fixture(autouse=True)
def limpiar():
    st.cache_data.clear()
    st.cache_resource.clear()
    yield
    st.cache_data.clear()
    st.cache_resource.clear()


@pytest.fixture(scope="module")
def vista():
    """Vista real del panorama de comida y bebida con la costa aplicada, la misma que dibuja la pantalla."""
    guardado, counts, _ = ps.load_data(DATA_ML)
    v = pv.compute_view(counts, bp.get_default_profile("food_drink"), guardado, "food_drink")
    return pv.attach_coast(v, ps.load_coast(DATA_ML))


def _celdas(fig):
    """Trazas de coroplético con valor (sin las grises): tierra y borde en tierra."""
    return [t for t in fig.data if t.type == "choroplethmap" and t.name != "sin datos"]


def _z_por_celda(fig) -> pd.Series:
    """Valor de color que llevan las trazas, por celda: lo que Plotly pinta de verdad."""
    return pd.concat([pd.Series(list(t.z), index=list(t.locations)) for t in _celdas(fig)])


def _pano(vista):
    return ps.Panorama(vista=vista, perfil=bp.get_default_profile("food_drink"), marcadas=[])


def _mapa_zona(vista, capa, por_percentil):
    return rd.build_score_map(
        pd.DataFrame({"score": [0.5]}, index=["Valletta"]), _pano(vista), "Valletta", capa, False, por_percentil
    )


# ---- qué columna alimenta el color ----------------------------------------------------------------------------------
def test_por_percentil_el_color_sale_de_la_columna_pct_y_esta_va_de_0_a_1(vista):
    """El selector cambia la columna que alimenta el color: valor bruto con «Valor», `pct_*` con «Percentil». Y un
    percentil está en 0-1 por definición; si no, la escala fija 0-1 recortaría o desperdiciaría el color."""
    bruto, _ = pv.layer_color(vista, MERCADO, False)
    pct, _ = pv.layer_color(vista, MERCADO, True)
    assert bruto.equals(vista["mercado_total"]) and pct.equals(vista["pct_mercado_total"])
    assert pct.min() >= 0 and pct.max() <= 1


def test_la_brecha_no_tiene_percentil_y_se_pinta_siempre_con_su_valor(vista):
    """La brecha es exploratoria y no tiene `pct_*`: pedirla por percentil devuelve su valor, sin error."""
    vista = vista.copy()
    vista["brecha_relativa"] = np.linspace(-1.0, 2.0, len(vista))  # la categoría real puede no traerla
    valores, titulo = pv.layer_color(vista, pv.CAPA_BRECHA, True)
    assert valores.equals(pv.layer_values(vista, pv.CAPA_BRECHA)[0]) and "percentil" not in titulo


# ---- rango y barra de color -----------------------------------------------------------------------------------------
def test_con_percentil_zmin_0_zmax_1_y_las_dos_trazas_lo_comparten(vista):
    """Trampa del #100: sin rango fijo cada traza normaliza el suyo y el mismo percentil sale de distinto color en tierra
    y en borde. En percentil el rango es 0-1 (el de la definición), común a las dos trazas, no el de los datos."""
    tierra, borde = _celdas(ps.build_map(vista, MERCADO, None, por_percentil=True))
    assert (tierra.zmin, tierra.zmax) == (borde.zmin, borde.zmax) == (0.0, 1.0)
    assert not tierra.zauto and not borde.zauto


def test_con_valor_el_rango_sigue_siendo_el_de_los_datos(vista):
    """Regresión: el modo por defecto no cambia, el rango es el mínimo y máximo del valor bruto."""
    tierra, borde = _celdas(ps.build_map(vista, MERCADO, None))
    esperado = (float(vista["mercado_total"].min()), float(vista["mercado_total"].max()))
    assert (tierra.zmin, tierra.zmax) == (borde.zmin, borde.zmax) == esperado


def test_el_titulo_de_la_barra_de_color_dice_percentil_solo_en_ese_modo(vista):
    """Leer un percentil como una cantidad es el riesgo del modo: el título de la barra lo dice."""
    valor = _celdas(ps.build_map(vista, MERCADO, None))[0].colorbar.title.text
    pct = _celdas(ps.build_map(vista, MERCADO, None, por_percentil=True))[0].colorbar.title.text
    assert "percentil" not in valor.lower() and "percentil" in pct.lower()


# ---- el hover ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("por_percentil", [False, True], ids=["valor", "percentil"])
def test_el_hover_lleva_el_valor_bruto_en_los_dos_modos(vista, por_percentil):
    """Dos cosas a la vez informan más que una: el color dice la posición y el cursor dice la cantidad. Si el hover
    pasara a decir el percentil, en este modo no habría forma de saber cuántos locales hay."""
    for fig in (
        ps.build_map(vista, MERCADO, None, por_percentil=por_percentil),
        _mapa_zona(vista, MERCADO, por_percentil),
    ):
        for t in _celdas(fig):
            for celda, texto in zip(t.locations, t.hovertext):
                assert f"{vista.loc[celda, 'mercado_total']:.2f}" in texto


# ---- los dos mapas -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("por_percentil", [False, True], ids=["valor", "percentil"])
def test_el_mapa_de_la_zona_usa_el_mismo_modo_que_el_del_panorama(vista, por_percentil):
    """Si un mapa pintara por percentil y el otro por valor, la misma celda tendría dos colores en dos pantallas. Se
    comparan los valores de color que lleva cada celda en ambos mapas."""
    pano = _z_por_celda(ps.build_map(vista, MERCADO, None, por_percentil=por_percentil))
    zona = _z_por_celda(_mapa_zona(vista, MERCADO, por_percentil))
    assert len(zona) > 0
    assert np.allclose(pano[zona.index].to_numpy(), zona.to_numpy())
    columna = "pct_mercado_total" if por_percentil else "mercado_total"
    assert np.allclose(zona.to_numpy(), vista.loc[zona.index, columna].to_numpy())


# ---- la propiedad que justifica la decisión --------------------------------------------------------------------------
@pytest.mark.parametrize("categoria, discrepa", [("business", False), ("leisure", True)])
def test_la_estrella_se_pinta_con_mercado_alto_y_competencia_baja_o_sin_competidores(categoria, discrepa):
    """La vista recalcula los percentiles sobre las celdas que se ven y con el perfil elegido, y la ★ lee esas mismas
    columnas: una celda ★ se ve arriba en mercado (>= 0,75). En competencia NO siempre se ve en el cuarto inferior: las
    celdas sin competidor llevan ★ aunque el rango medio de su empate pase de 0,25, como en `leisure` (más de la mitad a
    cero). La única excepción admitida es esa. `business` es el caso en que color y ★ coinciden del todo."""
    guardado, counts, _ = ps.load_data(DATA_ML)
    vista = pv.compute_view(counts, bp.get_default_profile(categoria), guardado, categoria)
    vista = pv.attach_coast(vista, ps.load_coast(DATA_ML))
    estrella = pv.star_mask(vista)
    assert estrella.any()
    colores_m = _z_por_celda(ps.build_map(vista, MERCADO, None, por_percentil=True))
    colores_c = _z_por_celda(ps.build_map(vista, COMPETENCIA, None, por_percentil=True))
    ids = estrella[estrella].index
    assert (colores_m[ids] >= pv.UMBRAL_MERCADO_ALTO).all()
    encima = colores_c[ids] > pv.UMBRAL_COMPETENCIA_BAJA
    assert bool(encima.any()) is discrepa
    assert (vista.loc[encima[encima].index, "competencia_directa"] == 0).all()
    # y el color sale de la columna de la vista, que es la que lee la ★
    assert np.allclose(colores_m.sort_index().to_numpy(), vista.loc[colores_m.sort_index().index, "pct_mercado_total"])


def test_el_color_sigue_la_columna_de_la_vista_aunque_cambie(vista):
    """Si se altera `pct_mercado_total` de la vista, el color y la ★ cambian juntos: demuestra que el color no se lee de
    ninguna otra fuente (p. ej. el panorama guardado), que no cambiaría."""
    v = vista.copy()
    celda = v.index[0]
    v.loc[celda, "pct_mercado_total"] = 0.123
    assert pv.layer_color(v, MERCADO, True)[0][celda] == 0.123
    assert _z_por_celda(ps.build_map(v, MERCADO, None, por_percentil=True))[celda] == 0.123


# ---- la interfaz ---------------------------------------------------------------------------------------------------
def _abrir(script):
    at = AppTest.from_string(script, default_timeout=120)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _hay_pie(at):
    return any("Color por **percentil**" in c.value for c in at.caption)


def test_en_el_panorama_el_modo_por_defecto_es_valor_y_sin_pie():
    """Nadie debe encontrar la pantalla distinta sin tocarla: por defecto, valor bruto y sin el pie de percentil."""
    at = _abrir(APP_SECCION.format(raiz=str(ROOT)))
    modo = next(r for r in at.radio if r.label == "Color por")
    assert modo.value == ps.MODO_VALOR and modo.options == ps.MODOS_COLOR
    assert not _hay_pie(at)


def test_en_el_panorama_el_pie_sale_solo_en_modo_percentil():
    """El pie explica cómo leer el percentil; en valor bruto sobraría y confundiría."""
    at = _abrir(APP_SECCION.format(raiz=str(ROOT)))
    next(r for r in at.radio if r.label == "Color por").set_value(ps.MODO_PERCENTIL).run()
    assert not at.exception, [e.value for e in at.exception]
    assert _hay_pie(at)
    next(r for r in at.radio if r.label == "Color por").set_value(ps.MODO_VALOR).run()
    assert not _hay_pie(at)


def test_en_recomendacion_el_modo_por_defecto_es_valor_y_el_pie_sale_solo_en_percentil():
    """Lo mismo en el mapa de la zona: valor por defecto, pie solo con percentil."""
    at = _abrir(APP_RECO.format(raiz=str(ROOT), datos=str(DATA_ML)))
    modo = next(r for r in at.radio if r.label == "Color por")
    assert modo.value == ps.MODO_VALOR and not _hay_pie(at)
    modo.set_value(ps.MODO_PERCENTIL).run()
    assert not at.exception, [e.value for e in at.exception]
    assert _hay_pie(at)


def test_el_texto_del_pie_dice_de_cuantas_celdas_sale_y_que_no_es_una_cantidad():
    """El pie nombra el universo del percentil (las celdas que se ven) y avisa de que no es una cantidad."""
    t = ps.texto_percentil(1107)
    assert "1.107" in t and "no** «aquí hay 80 locales»" in t
    # los dos malentendidos que el modo invita se avisan; la promesa sobre la ★ (que un mapa de una sola capa no entrega:
    # cuando se escribió eran 5 celdas entre 278 oscuras) no está
    assert "25 %" in t and "más oscuro es **más competencia**" in t
    assert "★" not in t and "izquierda" not in t


def test_el_pie_del_mapa_de_la_zona_aclara_que_el_percentil_es_del_panorama_completo():
    """Junto a un mapa de 107 celdas, «1.107 celdas» invita a leer un percentil entre esas 107, y es entre las del
    panorama entero. El pie de la zona lo precisa; el del panorama, que dibuja las 1.107, no lo necesita; los dos dicen
    su recuento real y no son el mismo texto."""
    panorama, zona = ps.texto_percentil(1107), ps.texto_percentil(1107, 107)
    assert "no solo entre las 107 que dibuja este mapa" in zona and "1.107" in zona
    assert "no solo entre" not in panorama and "1.107" in panorama and "107 que dibuja" not in panorama
    assert ps.texto_percentil(1107, 1107) == panorama and zona != panorama


def test_en_recomendacion_el_pie_lleva_el_recuento_de_la_zona_y_el_del_panorama():
    """En la pantalla real el pie de la zona dice cuántas celdas dibuja el mapa (las de Valletta) y de cuántas es el
    percentil (las del panorama entero)."""
    at = _abrir(APP_RECO.format(raiz=str(ROOT), datos=str(DATA_ML)))
    next(r for r in at.radio if r.label == "Color por").set_value(ps.MODO_PERCENTIL).run()
    pie = next(c.value for c in at.caption if "Color por **percentil**" in c.value)
    assert "1.224" in pie and "no solo entre las" in pie and "que dibuja este mapa" in pie


def test_el_titulo_de_la_barra_en_percentil_no_alarga_su_linea_mas_larga(vista):
    """Al pasar a percentil el mapa se encogía porque el título era más largo y la barra ocupaba más ancho. En dos líneas
    la más larga es la del título de siempre. (El ancho real en pantalla no se mide aquí.)"""
    _, base = pv.layer_color(vista, COMPETENCIA, False)
    _, pct = pv.layer_color(vista, COMPETENCIA, True)
    assert max(len(s) for s in pct.split("<br>")) == len(base)
