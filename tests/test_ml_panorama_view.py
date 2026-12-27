"""Tests de la fase 2b, parte sin interfaz (src/ml/panorama_view.py): opciones de competencia, perfil personalizado con sus
avisos, panorama recalculado con ese perfil, brecha precalculada que no cambia con el perfil y filtro de oportunidad."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ml import business_profiles as bp  # noqa: E402
from src.ml import grid, panorama  # noqa: E402
from src.ml import panorama_view as pv  # noqa: E402
from src.ml import places
from src.ml.cell_counts import CellCounts, selector, selector_except  # noqa: E402

DATA_ML = ROOT / "data" / "ml"
FOOD = bp.get_default_profile("food_drink")


def punto(fila, col, cat, sub):
    lat, lon = grid.cell_center(fila, col)
    return {"category": cat, "subcategory": sub, "latitude": float(lat), "longitude": float(lon)}


@pytest.fixture(scope="module")
def counts():
    filas = (
        [punto(10, 10 + i, "food_drink", "restaurant") for i in range(6)]
        + [punto(10, 10 + i, "food_drink", "bar") for i in range(3)]
        + [punto(11, 10 + i, "business", "convenience") for i in range(4)]
        + [punto(11, 10, "business", "company")]
        + [punto(12, 10 + i, "edificio", "apartments") for i in range(5)]
        + [punto(12, 10, "transporte", "bus_stop")]
        + [punto(12, 10, "leisure", "")]
    )
    return CellCounts.from_pois(pd.DataFrame(filas))


@pytest.fixture(scope="module")
def datos():
    return panorama.read_panorama(DATA_ML), panorama.read_counts(DATA_ML)


@pytest.fixture(scope="module")
def datos_con_brecha(datos_ml_con_brecha):
    """Como `datos`, pero con una brecha SINTÉTICA: la tabla publicada ya no trae brecha (docs/DATOS_Y_LICENCIAS.md)."""
    return panorama.read_panorama(datos_ml_con_brecha), panorama.read_counts(datos_ml_con_brecha)


# ---- oferta de local industrial y alojamiento (fase 2) -----------------------------------------------------------
def test_las_naves_se_cuentan_en_la_celda_y_su_anillo_y_no_tocan_el_panorama_publicado(datos):
    """Lo que quedó de la «logística» al medir lo que hay: como categoría de negocio no se sostiene (8 POIs en toda
    la rejilla), pero hay 466 edificios industriales y 13 naves. Eso no es competencia ni mercado ni proveedores, así
    que NO es una cuarta lente: es un dato de la celda, como `pois_vecindad`.

    Se calcula en la VISTA justamente para no tocar el esquema de `panorama.csv`, y este test lo fija."""
    guardado, counts = datos
    vista = pv.compute_view(counts, bp.get_default_profile("alojamiento"), guardado, "alojamiento")
    assert "naves_vecindad" in vista and "pct_naves_vecindad" in vista
    assert "naves_vecindad" not in guardado.columns  # el artefacto publicado NO gana columnas
    assert (vista["naves_vecindad"] >= 0).all() and vista["naves_vecindad"].max() > 0
    assert vista["pct_naves_vecindad"].between(0, 1).all()


def test_una_vista_sin_celdas_no_rompe_el_calculo_de_naves(counts):
    """Si no hay celdas que mirar, se devuelve la tabla tal cual en vez de fallar al indexar la rejilla."""
    assert pv.attach_naves(pd.DataFrame(), counts).empty


def test_el_alojamiento_si_aparece_entre_las_opciones_de_competencia(datos):
    """`available_pairs` esconde las categorías de contexto porque no son comercios, pero `alojamiento` es a la vez
    contexto y categoría del recolector desde la fase 2. Si se filtrara solo por `CONTEXTO`, el usuario no podría ver
    ni ajustar la competencia de su propio perfil de alojamiento, que son precisamente los hoteles."""
    _, counts = datos
    opciones = pv.available_pairs(counts)
    assert any(e.startswith("alojamiento: ") for e in opciones), sorted(opciones)[:5]
    # El resto del contexto sigue fuera: edificios y paradas no son competencia de nadie.
    assert not any(e.startswith(("edificio: ", "transporte: ", "industria: ")) for e in opciones)


# ---- opciones ----------------------------------------------------------------------------------------------------
def test_expand_selectors_separa_las_subcategorias_y_etiqueta_el_resto():
    """Cada subcategoría de un selector queda por separado; una categoría entera y un «todo salvo» tienen su etiqueta."""
    e = pv.expand_selectors(
        [selector("business", "bakery", "pastry"), selector("food_drink"), selector_except("business", "company", "it")]
    )
    assert "business: bakery" in e and "business: pastry" in e
    assert "food_drink (toda la categoría)" in e
    assert any(k.startswith("business (todo salvo 2 subcategorías") and "company" in k for k in e)
    assert e["business: bakery"] == selector("business", "bakery")


def test_expandir_no_cambia_lo_que_se_cuenta(counts):
    """La unión de los selectores expandidos cuenta lo mismo que los originales: dividir no altera el perfil."""
    for perfil in bp.DEFAULT_PROFILES.values():
        for original in (perfil.competencia_directa, perfil.competencia_indirecta):
            expandidos = tuple(pv.expand_selectors(original).values())
            np.testing.assert_array_equal(counts.grid(original), counts.grid(expandidos))


def test_available_pairs_omite_el_contexto_y_lo_vacio(counts):
    """Edificios y transporte no son comercios: no se ofrecen como competencia. La subcategoría vacía se etiqueta."""
    pares = pv.available_pairs(counts)
    assert "food_drink: restaurant" in pares and "business: convenience" in pares
    assert not any(k.startswith(("edificio", "transporte")) for k in pares)
    assert "leisure: (sin subcategoría)" in pares and pares["leisure: (sin subcategoría)"].matches("leisure", "")


def test_competition_options_incluye_los_defectos_y_son_disjuntos(counts):
    """Los valores por defecto de directa e indirecta están entre las opciones y no se solapan."""
    opciones, directa, indirecta = pv.competition_options(FOOD, counts)
    assert set(directa) | set(indirecta) <= set(opciones) and not set(directa) & set(indirecta)
    assert directa == ["food_drink (toda la categoría)"] and "business: convenience" in indirecta
    assert "food_drink: bar" in opciones  # se puede añadir algo más fino


def _por_defecto(counts, perfil=FOOD):
    opciones, directa, indirecta = pv.competition_options(perfil, counts)
    return opciones, directa, indirecta, list(perfil.segmentos), list(perfil.proveedores)


# ---- perfil personalizado ----------------------------------------------------------------------------------------
def test_sin_cambios_devuelve_el_perfil_por_defecto_sin_avisos(counts):
    """Si el usuario no toca nada, el perfil es el de por defecto (no personalizado) y no hay ningún aviso."""
    perfil, avisos = pv.custom_profile(FOOD, *_por_defecto(counts))
    assert perfil is FOOD and not perfil.personalizado and avisos == []


def test_el_orden_de_la_seleccion_no_cuenta_como_cambio(counts):
    """Elegir lo mismo en otro orden no hace personalizado el perfil."""
    opciones, directa, indirecta, seg, prov = _por_defecto(counts)
    perfil, avisos = pv.custom_profile(
        FOOD, opciones, directa, list(reversed(indirecta)), list(reversed(seg)), list(reversed(prov))
    )
    assert not perfil.personalizado and avisos == []


def test_cambiar_un_segmento_personaliza_el_perfil(counts):
    """Quitar un segmento da un perfil personalizado con ese segmento menos, sin avisos si es razonable."""
    opciones, directa, indirecta, seg, prov = _por_defecto(counts)
    perfil, avisos = pv.custom_profile(FOOD, opciones, directa, indirecta, [s for s in seg if s != "turistas"], prov)
    assert perfil.personalizado and "turistas" not in perfil.segmentos and avisos == []


def test_quitar_todos_los_segmentos_conserva_los_de_por_defecto_y_avisa(counts):
    """Una lente que el perfil tiene no puede quedar vacía: se conserva y se avisa."""
    opciones, directa, indirecta, seg, prov = _por_defecto(counts)
    perfil, avisos = pv.custom_profile(FOOD, opciones, directa, indirecta, [], prov)
    assert set(perfil.segmentos) == set(FOOD.segmentos) and any("no puede quedar vacía" in a for a in avisos)


def test_quitar_toda_la_competencia_directa_avisa(counts):
    """Sin competencia directa se conserva la de por defecto, con aviso."""
    opciones, directa, indirecta, seg, prov = _por_defecto(counts)
    perfil, avisos = pv.custom_profile(FOOD, opciones, [], indirecta, seg, prov)
    assert perfil.competencia_directa == FOOD.competencia_directa and any("competencia directa" in a for a in avisos)


def test_quitar_mas_de_la_mitad_de_la_competencia_avisa_del_optimismo(counts):
    """Quitar la competencia indirecta (3 de 4 elementos) supera el umbral y avisa de que el panorama será más optimista."""
    opciones, directa, indirecta, seg, prov = _por_defecto(counts)
    perfil, avisos = pv.custom_profile(FOOD, opciones, directa, [], seg, prov)
    assert perfil.personalizado and any("más de la mitad" in a for a in avisos)
    assert pv.deviation(perfil, FOOD) == pytest.approx(0.75)


def test_anadir_competencia_no_avisa_de_optimismo(counts):
    """Añadir competencia hace el panorama más conservador: personaliza el perfil pero sin aviso."""
    opciones, directa, indirecta, seg, prov = _por_defecto(counts)
    perfil, avisos = pv.custom_profile(FOOD, opciones, directa, indirecta + ["leisure: (sin subcategoría)"], seg, prov)
    assert perfil.personalizado and avisos == [] and pv.deviation(perfil, FOOD) == 0.0


def test_un_elemento_en_directa_e_indirecta_cuenta_solo_como_directa(counts):
    """Si se elige en las dos, se avisa y solo cuenta una vez (en la directa)."""
    opciones, directa, indirecta, seg, prov = _por_defecto(counts)
    perfil, avisos = pv.custom_profile(FOOD, opciones, directa + ["business: convenience"], indirecta, seg, prov)
    assert any("directa e indirecta a la vez" in a for a in avisos)
    assert selector("business", "convenience") in perfil.competencia_directa
    assert not any(s.matches("business", "convenience") for s in perfil.competencia_indirecta)


def test_same_profile_distingue_competencia_segmentos_y_proveedores():
    """Cualquiera de las tres definiciones distinta hace que los perfiles no sean el mismo."""
    from dataclasses import replace

    base = FOOD
    assert pv.same_profile(base, replace(base, personalizado=True))
    assert not pv.same_profile(base, replace(base, segmentos=base.segmentos[:-1]))
    assert not pv.same_profile(base, replace(base, proveedores=base.proveedores[:-1]))
    assert not pv.same_profile(base, replace(base, competencia_indirecta=()))


# ---- panorama con el perfil --------------------------------------------------------------------------------------
def test_la_tabla_publicada_ya_no_tiene_brecha_en_ninguna_categoria(datos):
    guardado, _ = datos
    for clave in bp.DEFAULT_PROFILES:
        assert pv.gap_table(guardado, clave) == (None, "", False), clave


def test_gap_table_solo_existe_para_las_categorias_con_brecha(datos_con_brecha):
    """Con una brecha (sintética) en food_drink y business (no validada), hospital no tiene."""
    guardado, _ = datos_con_brecha
    for clave in ("food_drink", "business"):
        tabla, modelo, validada = pv.gap_table(guardado, clave)
        assert (
            tabla is not None and list(tabla.columns) == list(panorama.COLUMNAS_BRECHA) and modelo and validada is False
        )
    assert pv.gap_table(guardado, "hospital") == (None, "", False)


def test_la_vista_por_defecto_coincide_con_la_tabla_guardada(datos):
    """Recalcular el perfil por defecto desde los conteos da las lentes del panorama guardado."""
    guardado, counts = datos
    for clave, perfil in bp.DEFAULT_PROFILES.items():
        vista = pv.compute_view(counts, perfil, guardado, clave)
        g = guardado[guardado["perfil"] == clave].set_index("cell_id")
        assert list(vista.index) == list(g.index)
        for col in ("competencia_directa", "mercado_total", "proveedores_total", "confianza"):
            np.testing.assert_allclose(
                vista[col].to_numpy(dtype=float), g[col].to_numpy(dtype=float), rtol=1e-5, equal_nan=True
            )


def test_un_perfil_distinto_cambia_las_lentes_pero_no_la_brecha(datos_con_brecha):
    """Quitar la competencia indirecta baja la competencia directa+indirecta pero la brecha sigue siendo la precalculada."""
    guardado, counts = datos_con_brecha
    base = pv.compute_view(counts, FOOD, guardado, "food_drink")
    opciones, directa, _ = pv.competition_options(FOOD, counts)
    perfil, _ = pv.custom_profile(FOOD, opciones, directa, [], FOOD.segmentos, FOOD.proveedores)
    vista = pv.compute_view(counts, perfil, guardado, "food_drink")
    assert (vista["competencia_indirecta"] == 0).all() and (base["competencia_indirecta"] > 0).any()
    pd.testing.assert_frame_equal(vista[list(panorama.COLUMNAS_BRECHA)], base[list(panorama.COLUMNAS_BRECHA)])
    assert not vista["brecha_validada"].any()


def test_un_segmento_menos_cambia_el_mercado(datos):
    """Con solo «residentes» el índice de mercado es el de residentes escalado, distinto del combinado."""
    guardado, counts = datos
    perfil, _ = pv.custom_profile(FOOD, *_por_defecto(counts)[:3], ["residentes"], FOOD.proveedores)
    base, vista = pv.compute_view(counts, FOOD, guardado, "food_drink"), pv.compute_view(
        counts, perfil, guardado, "food_drink"
    )
    assert "mercado_turistas" not in vista and "mercado_turistas" in base
    assert not np.allclose(base["mercado_total"], vista["mercado_total"])


# ---- filtro de oportunidad y capas -------------------------------------------------------------------------------
def _vista_min(mercado, competencia, confianza, conteo=None):
    """`conteo` es la competencia directa; sin él todas tienen competidores y solo decide el percentil."""
    return pd.DataFrame(
        {
            "pct_mercado_total": mercado,
            "pct_competencia_directa": competencia,
            "confianza_nivel": confianza,
            "competencia_directa": [1.0] * len(mercado) if conteo is None else conteo,
        }
    )


def test_filtro_de_oportunidad_en_los_umbrales():
    """Mercado ≥ 0,75 y competencia ≤ 0,25 (inclusivos) y confianza no baja."""
    v = _vista_min([0.75, 0.74, 0.9, 0.9, 0.9], [0.25, 0.1, 0.26, 0.0, 0.0], ["alta", "alta", "alta", "baja", "media"])
    assert pv.opportunity_mask(v).tolist() == [True, False, False, False, True]


def test_filtro_de_oportunidad_ignora_las_celdas_sin_datos():
    """Un NaN en un percentil nunca cuenta como oportunidad."""
    v = _vista_min([np.nan, 0.9], [0.1, np.nan], ["alta", "alta"])
    assert not pv.opportunity_mask(v).any()


def test_sin_competidor_es_competencia_baja_aunque_el_percentil_del_empate_pase_del_cuartil():
    """Regresión: con 6 de cada 10 celdas a cero, el rango medio del empate es 0,305 > 0,25 y el filtro por percentil no
    podía marcar NINGUNA celda de la categoría, por alto que fuera su mercado."""
    conteo = pd.Series([0.0] * 60 + [float(i) for i in range(1, 41)])
    mercado = [0.9 if i % 10 == 0 else 0.1 for i in range(100)]
    v = _vista_min(mercado, panorama.percentile_rank(conteo), ["alta"] * 100, conteo)
    assert v.loc[v["competencia_directa"] == 0, "pct_competencia_directa"].min() > pv.UMBRAL_COMPETENCIA_BAJA
    assert list(v.index[pv.opportunity_mask(v)]) == [0, 10, 20, 30, 40, 50]


@pytest.mark.parametrize(
    "marcadas, discrimina",
    [(9, True), (10, True), (11, False), (0, True)],
    ids=["por-debajo", "el-tercio-justo", "por-encima", "ninguna-marcada"],
)
def test_la_estrella_no_discrimina_si_marca_mas_de_un_tercio_de_las_de_mercado_alto(marcadas, discrimina):
    """El criterio en sus dos lados y en el borde: justo un tercio todavía discrimina. El denominador son las 30 celdas de
    mercado alto y confianza suficiente, no las 100: las de mercado bajo no diluyen la proporción."""
    conteo = [0.0] * marcadas + [5.0] * (100 - marcadas)
    pct = [0.1] * marcadas + [0.9] * (100 - marcadas)
    v = _vista_min([0.9] * 30 + [0.1] * 70, pct, ["alta"] * 100, conteo)
    assert pv.star_counts(v) == (marcadas, 30)
    assert (pv.motivo_estrella_no_discrimina(v) == "") is discrimina
    assert pv.star_mask(v).sum() == (marcadas if discrimina else 0)
    assert pv.opportunity_mask(v).sum() == marcadas  # la máscara cruda no se toca


def _vista_que_no_discrimina(conteo, pct):
    """100 celdas, 30 de mercado alto; el filtro deja pasar las que tengan cero competidores o percentil bajo."""
    return _vista_min([0.9] * 30 + [0.1] * 70, pct, ["alta"] * 100, conteo)


def test_el_aviso_culpa_al_empate_a_cero_solo_cuando_esas_celdas_bastan_para_superar_el_limite():
    """Con 60 celdas a cero, 15 de ellas de mercado alto, los ceros solos ya pasan del tercio: el aviso dice primero lo
    que lo dispara (15 de 30) y después la causa, con la proporción de celdas sin competidor."""
    motivo = pv.motivo_estrella_no_discrimina(
        _vista_que_no_discrimina([0.0] * 15 + [5.0] * 40 + [0.0] * 45, [0.3] * 100)
    )
    assert motivo.startswith("el filtro dejaría pasar 15 de las 30 celdas de mercado alto")
    assert "La causa son las celdas sin ningún competidor directo" in motivo
    assert "60 de 100 (60.0%)" in motivo and "ya suman 15 de esas 30" in motivo


@pytest.mark.parametrize("con_cero", [0, 5], ids=["sin-ningun-cero", "ceros-que-no-bastan"])
def test_el_aviso_no_culpa_al_empate_a_cero_si_no_es_la_causa(con_cero):
    """Regresión del code-review: con un perfil reponderado puede pasar del tercio por el percentil, sin celdas a cero, y
    el aviso decía «0 de 100 celdas (0 %) no tienen ningún competidor, así que...». Tampoco se le atribuye cuando hay
    algún cero pero por sí solos no llegan al límite."""
    conteo = [0.0] * con_cero + [5.0] * (100 - con_cero)
    v = _vista_que_no_discrimina(conteo, [0.1] * 15 + [0.9] * 85)
    motivo = pv.motivo_estrella_no_discrimina(v)
    assert motivo.startswith("el filtro dejaría pasar 15 de las 30 celdas de mercado alto")
    assert "competidor" not in motivo and "así que" not in motivo


def test_el_limite_que_dice_el_aviso_sale_de_la_constante(monkeypatch):
    """Si alguien cambia `UMBRAL_NO_DISCRIMINA`, la pantalla no puede seguir afirmando el umbral antiguo."""
    v = _vista_que_no_discrimina([5.0] * 100, [0.1] * 18 + [0.9] * 82)
    assert "el límite es 33.3%" in pv.motivo_estrella_no_discrimina(v)
    monkeypatch.setattr(pv, "UMBRAL_NO_DISCRIMINA", 0.5)
    motivo = pv.motivo_estrella_no_discrimina(v)
    assert "el límite es 50.0%" in motivo and "tercio" not in motivo


def test_sin_celdas_de_mercado_alto_no_hay_estrella_ni_aviso():
    """Denominador 0 (mercado alto solo con confianza baja): no se divide, no se marca y no se avisa de nada."""
    v = _vista_min([0.9, 0.1], [0.1, 0.1], ["baja", "alta"], [0.0, 0.0])
    assert pv.star_counts(v) == (0, 0)
    assert pv.motivo_estrella_no_discrimina(v) == "" and not pv.star_mask(v).any()


@pytest.mark.parametrize(
    "categoria, discrimina", [("leisure", True), ("alojamiento", True), ("mall", False), ("taller", False)]
)
def test_con_los_datos_publicados_mall_y_taller_avisan_y_leisure_y_alojamiento_marcan(categoria, discrimina):
    """Las cuatro categorías que el filtro viejo dejaba sin ninguna ★. El aviso lleva la proporción real de celdas sin
    competidor, y donde la ★ no discrimina ni la tabla por zona ni el CSV dicen «0» o «False».

    Los datos se cargan como en la pantalla, sin las celdas del mar ANTES de calcular los percentiles: con ellas dentro
    el empate a cero de `alojamiento` no pasa de 0,25 y el test no vería el fallo."""
    from streamlit_app.dashboards.panorama_section import load_data

    guardado, counts, _ = load_data(DATA_ML)
    perfil = bp.get_default_profile(categoria)
    vista = pv.compute_view(counts, perfil, guardado, categoria)
    motivo = pv.motivo_estrella_no_discrimina(vista)
    assert (motivo == "") is discrimina and bool(pv.star_mask(vista).any()) is discrimina
    resumen = pv.zone_summary(vista)["Celdas ★"]
    exportado = pv.export_frame(vista, list(vista.index[:3]), perfil)["oportunidad_estrella"]
    if discrimina:
        assert resumen.sum() > 0 and exportado.notna().all()
    else:
        sin = int((vista["competencia_directa"] == 0).sum())
        assert f"({sin / len(vista):.1%})" in motivo and "sin ningún competidor" in motivo
        assert (resumen == "—").all() and exportado.isna().all()


def test_la_tabla_publicada_no_ofrece_la_capa_de_brecha(datos):
    guardado, counts = datos
    for clave, perfil in bp.DEFAULT_PROFILES.items():
        assert pv.CAPA_BRECHA not in pv.available_layers(pv.compute_view(counts, perfil, guardado, clave)), clave


def test_capas_disponibles_omiten_lo_que_no_tiene_datos(datos_con_brecha):
    """La brecha solo es una capa si la categoría la tiene; una lente toda NaN no se ofrece."""
    guardado, counts = datos_con_brecha
    con = pv.compute_view(counts, FOOD, guardado, "food_drink")
    sin = pv.compute_view(counts, bp.get_default_profile("hospital"), guardado, "hospital")
    assert pv.CAPA_BRECHA in pv.available_layers(con) and pv.CAPA_BRECHA not in pv.available_layers(sin)
    assert pv.available_layers(con)[0] == "Competencia directa (conteo ponderado)"
    sin_mercado = sin.assign(mercado_total=np.nan)
    assert "Mercado (índice 0-1)" not in pv.available_layers(sin_mercado)


def test_layer_values_devuelve_la_columna_correcta(datos_con_brecha):
    """Cada capa muestra su columna; la de brecha, la brecha relativa."""
    guardado, counts = datos_con_brecha
    v = pv.compute_view(counts, FOOD, guardado, "food_drink")
    for capa, (col, _) in pv.CAPAS.items():
        assert pv.layer_values(v, capa)[0].equals(v[col])
    assert pv.layer_values(v, pv.CAPA_BRECHA)[0].equals(v["brecha_relativa"])


def test_cell_label_dice_la_calle_y_el_pueblo_y_sin_ellos_la_zona():
    """La etiqueta de la lista de celdas dice dónde está, con la calle por delante."""
    fila = pd.Series({"zona_cercana": "Sliema", "dist_zona_m": 412.4, "calle": "Triq it-Torri", "localidad": "Sliema"})
    assert pv.cell_label("r30c10", fila) == "Triq it-Torri, Sliema · r30c10"
    assert pv.cell_label("r30c10", pd.Series({"zona_cercana": "Sliema"})) == "cerca de Sliema · r30c10"


def test_el_modulo_no_importa_scikit_learn():
    """La interfaz usa este módulo en el contenedor del dashboard, que no carga scikit-learn."""
    import subprocess

    codigo = (
        "import sys; sys.path.insert(0, sys.argv[1]); import src.ml.panorama_view; "
        "sys.exit(1 if any(m.split('.')[0] == 'sklearn' for m in sys.modules) else 0)"
    )
    assert subprocess.run([sys.executable, "-c", codigo, str(ROOT)]).returncode == 0


# ---- lugar, celdas por zona y exportación ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def vista_comida(datos):
    guardado, conteos = datos
    return pv.attach_places(pv.compute_view(conteos, FOOD, guardado, "food_drink"), places.read_places(DATA_ML))


def test_el_radio_de_la_zona_es_el_del_puntaje_por_zona():
    """Las celdas de una zona se toman con el mismo radio con el que el puntaje cuenta su competencia."""
    from src.location_scoring import DEFAULT_POI_RADIUS_M

    assert pv.RADIO_ZONA_M == DEFAULT_POI_RADIUS_M


def test_attach_places_trae_calle_y_localidad_y_sin_archivo_quedan_vacias(vista_comida):
    assert vista_comida["localidad"].ne("").mean() > 0.95
    assert vista_comida["calle"].ne("").mean() > 0.85
    sin = pv.attach_places(vista_comida.drop(columns=["localidad", "calle"]), None)
    assert (sin["localidad"] == "").all() and (sin["calle"] == "").all()


def test_place_label_prefiere_la_calle_y_cae_a_la_zona_cuando_no_hay_nada(vista_comida):
    """La calle es lo que distingue una celda de su vecina; dentro de una zona la localidad se repite."""
    fila = vista_comida[(vista_comida["calle"] != "") & (vista_comida["localidad"] != "")].iloc[0]
    assert pv.place_label(fila) == f"{fila['calle']}, {fila['localidad']}"
    assert pv.cell_label(fila.name, fila) == f"{fila['calle']}, {fila['localidad']} · {fila.name}"
    solo_calle = fila.copy()
    solo_calle["localidad"] = ""
    assert pv.place_label(solo_calle) == fila["calle"]
    solo_loc = fila.copy()
    solo_loc["calle"] = ""
    assert pv.place_label(solo_loc) == fila["localidad"]
    ninguna = fila.copy()
    ninguna["calle"], ninguna["localidad"] = "", ""
    assert pv.place_label(ninguna) == f"cerca de {fila['zona_cercana']}"


def test_dentro_de_una_zona_la_calle_distingue_celdas_que_la_localidad_repetia(vista_comida):
    """El motivo del cambio: en Birkirkara la columna decía «Birkirkara» fila tras fila."""
    sub = pv.candidate_cells(vista_comida, "Birkirkara").head(12)
    etiquetas = pv.candidates_table(sub)["Lugar"]
    assert sub["localidad"].nunique() <= 3  # el pueblo apenas cambia dentro del radio de la zona
    assert etiquetas.nunique() >= len(sub) - 2  # la calle sí: casi una distinta por celda


def test_zone_cells_son_las_del_radio_y_una_celda_puede_estar_en_dos_zonas(vista_comida):
    from src.locations import LOCATIONS

    msida = pv.zone_cells(vista_comida, "Msida")
    d = grid.haversine_m(
        LOCATIONS["Msida"].latitude,
        LOCATIONS["Msida"].longitude,
        vista_comida["lat"].to_numpy(),
        vista_comida["lon"].to_numpy(),
    )
    assert msida.sum() == (d <= pv.RADIO_ZONA_M).sum() > 0
    assert (msida & pv.zone_cells(vista_comida, "Gzira")).any()  # están a menos de 1,5 km: se solapan
    with pytest.raises(ValueError):
        pv.zone_cells(vista_comida, "Atlantis")


def test_candidate_cells_pone_las_estrella_primero_y_excluye_la_confianza_baja(vista_comida):
    sub = pv.candidate_cells(vista_comida, "Valletta")
    assert (
        len(sub) > 0
        and (sub["confianza_nivel"] != "baja").all()
        and pv.zone_cells(vista_comida, "Valletta")[sub.index].all()
    )
    estrella = list(sub["oportunidad"])
    assert estrella == sorted(estrella, reverse=True)  # primero las ★, luego el resto
    resto = sub.loc[~sub["oportunidad"], "mercado_total"].dropna()
    assert resto.is_monotonic_decreasing  # y por mercado de mayor a menor
    assert set(pv.candidate_cells(vista_comida, "Valletta").index) <= set(pv.candidate_cells(vista_comida, None).index)


def test_candidates_table_trae_lugar_lentes_y_enlace(vista_comida):
    tabla = pv.candidates_table(pv.candidate_cells(vista_comida, "Valletta").head(5))
    assert list(tabla.columns) == [
        "★",
        "Lugar",
        "Competencia directa",
        "Mercado (0-1)",
        "Proveedores",
        "Confianza",
        "Mapa",
    ]
    assert tabla.index.name == "Celda" and tabla["Mapa"].str.startswith("https://www.openstreetmap.org/?mlat=").all()
    assert (tabla["Lugar"] != "").all()


def test_candidates_table_sin_columnas_de_lugar_rotula_con_la_zona(vista_comida):
    sin = vista_comida.drop(columns=["localidad", "calle"])
    tabla = pv.candidates_table(pv.candidate_cells(sin, "Valletta").head(3))
    assert tabla["Lugar"].str.startswith("cerca de ").all()


def test_export_frame_lleva_la_calle(vista_comida):
    ids = list(pv.candidate_cells(vista_comida, "Birkirkara").index[:3])
    df = pv.export_frame(vista_comida, ids, FOOD)
    assert list(df.columns[:2]) == ["calle", "localidad"]
    assert df["calle"].eq(vista_comida.loc[ids, "calle"]).all()


@pytest.mark.parametrize("categoria, discrimina", [("leisure", True), ("mall", False)])
def test_zone_summary_tiene_una_fila_por_zona_con_las_estrella_que_hay(categoria, discrimina):
    """Las dos ramas de «Celdas ★»: donde la ★ discrimina, el recuento de cada zona (nunca más que sus celdas activas);
    donde no, «—» en todas las filas. La versión anterior solo miraba una categoría que discrimina y comparaba la columna
    con un número, que con «—» es un TypeError: la garantía no llegaba a la rama nueva."""
    from src.locations import LOCATIONS
    from streamlit_app.dashboards.panorama_section import load_data

    guardado, counts, _ = load_data(DATA_ML)
    vista = pv.compute_view(counts, bp.get_default_profile(categoria), guardado, categoria)
    resumen = pv.zone_summary(vista)
    assert list(resumen.index) == list(LOCATIONS)
    assert (resumen["Celdas activas"] > 0).all()
    if not discrimina:
        assert (resumen["Celdas ★"] == "—").all()
        return
    assert (resumen["Celdas ★"] <= resumen["Celdas activas"]).all() and resumen["Celdas ★"].sum() > 0
    for zona in resumen.index:  # coincide con contarlas a mano
        dentro = pv.zone_cells(vista, zona)
        assert resumen.loc[zona, "Celdas ★"] == pv.star_mask(vista)[dentro].sum()


def test_export_frame_lleva_el_perfil_y_solo_las_celdas_pedidas(vista_comida):
    ids = list(pv.candidate_cells(vista_comida, "Valletta").index[:3])
    df = pv.export_frame(vista_comida, ids + ["r99c99"], FOOD)  # un id que no existe se ignora
    assert list(df.index) == ids and df.index.name == "cell_id"
    assert (df["perfil"] == FOOD.nombre).all() and not df["perfil_personalizado"].any()
    assert {
        "localidad",
        "lat",
        "lon",
        "competencia_directa",
        "mercado_total",
        "confianza_nivel",
        "enlace_mapa",
        "fuente",
    } <= set(df.columns)
    assert df["fuente"].str.contains("OpenStreetMap").all()


def test_export_csv_se_puede_releer_con_acentos(vista_comida):
    ids = list(pv.candidate_cells(vista_comida, None).index[:4])
    datos = pv.export_csv(pv.export_frame(vista_comida, ids, FOOD))
    assert datos.startswith(b"\xef\xbb\xbf")  # BOM para Excel
    releido = pd.read_csv(__import__("io").BytesIO(datos), encoding="utf-8-sig", index_col="cell_id")
    assert list(releido.index) == ids and releido["localidad"].notna().all()


def test_export_csv_conserva_las_coordenadas_con_precision_de_celda(vista_comida):
    """Regresión del code-review: con %.6g lat/lon perdían ~10 m (35,897432 → 35,8974)."""
    ids = list(vista_comida.index[:3])
    datos = pv.export_csv(pv.export_frame(vista_comida, ids, FOOD))
    releido = pd.read_csv(
        __import__("io").BytesIO(datos), encoding="utf-8-sig", index_col="cell_id", dtype={"lat": str, "lon": str}
    )
    assert all(len(v.split(".")[1]) == 6 for v in releido["lat"]) and all(
        len(v.split(".")[1]) == 6 for v in releido["lon"]
    )
    assert np.allclose(releido["lat"].astype(float), vista_comida.loc[ids, "lat"], atol=1e-6)


def test_candidates_table_con_localidad_pero_sin_calle_rotula_con_la_localidad(vista_comida):
    sin = vista_comida.drop(columns="calle")
    tabla = pv.candidates_table(pv.candidate_cells(sin, "Valletta").head(3))
    assert (tabla["Lugar"] == "Valletta").all()


def test_export_frame_tiene_el_mismo_encabezado_sea_cual_sea_la_seleccion(vista_comida):
    """Code-review: las columnas se decidían sobre las celdas elegidas, así que el encabezado cambiaba de una
    exportación a otra y dos CSV no se podían juntar."""
    todas = list(vista_comida.index[:40])
    una = [todas[0]]
    assert list(pv.export_frame(vista_comida, una, FOOD).columns) == list(
        pv.export_frame(vista_comida, todas, FOOD).columns
    )
    cols = list(pv.export_frame(vista_comida, una, FOOD).columns)
    for lente in [c for c in cols if c.startswith("pct_")]:  # cada percentil conserva su lente de base
        assert lente.removeprefix("pct_") in cols
