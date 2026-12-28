"""Tests de la aplicación del filtro de costa (PR #99): las celdas `mar` salen del panorama, las `cercana` se conservan y se
dicen, y sin el archivo de costa la pantalla se comporta como antes. La clasificación en sí está en test_ml_coast.py."""

import json
import shutil
import sys
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ml import business_profiles as bp  # noqa: E402
from src.ml import grid, panorama  # noqa: E402
from src.ml import panorama_view as pv  # noqa: E402
from src.ml import places
from streamlit_app.dashboards import panorama_section as ps  # noqa: E402
from streamlit_app.dashboards import recommendation_dashboard as rd  # noqa: E402

DATA_ML = ROOT / "data" / "ml"

APP_SECCION = """
import sys
sys.path.insert(0, {raiz!r})
from streamlit_app.dashboards.panorama_section import render_panorama_section
render_panorama_section("food_drink", {datos!r})
"""


@pytest.fixture(autouse=True)
def limpiar():
    st.cache_data.clear()
    st.cache_resource.clear()
    yield
    st.cache_data.clear()
    st.cache_resource.clear()


@pytest.fixture
def sin_costa(tmp_path):
    """Copia de data/ml/ sin los archivos de costa: lo que pasa en una copia de trabajo que no trae data/ml/ entera."""
    destino = tmp_path / "ml"
    shutil.copytree(DATA_ML, destino, ignore=shutil.ignore_patterns("cell_coast*"))
    return destino


@pytest.fixture
def costa_alterada(tmp_path):
    """Copia de data/ml/ con cell_coast.csv cambiado a mano: ya no cuadra con el hash de su manifiesto."""
    destino = tmp_path / "ml"
    shutil.copytree(DATA_ML, destino)
    csv = destino / "cell_coast.csv"
    csv.write_text(csv.read_text(encoding="utf-8").replace("mar", "tierra"), encoding="utf-8", newline="\n")
    return destino


def test_una_costa_forzada_no_filtra_y_la_pantalla_lo_avisa(tmp_path):
    """Regresión de code-review: con un artefacto escrito con `--permitir-costa-abierta` el pie presentaba el recorte como
    un resultado normal. Ahora no se filtra, se avisa de por qué y el pie dice que no se filtró."""
    destino = tmp_path / "ml"
    shutil.copytree(DATA_ML, destino)
    ruta = destino / "cell_coast_manifest.json"
    manifiesto = json.loads(ruta.read_text(encoding="utf-8"))
    manifiesto.update({"costa_abierta_forzada": True, "tramos_sin_cerrar": 1})
    ruta.write_text(json.dumps(manifiesto), encoding="utf-8")

    at = AppTest.from_string(APP_SECCION.format(raiz=str(ROOT), datos=str(destino)), default_timeout=60).run()

    assert not at.exception
    # Aparte del de costa puede salir el de la caja de las calles, que depende de cuándo
    # se regeneraron los datos copiados.
    (aviso,) = [w.value for w in at.warning if places.CAJA_SIN_CONFIRMAR not in w.value]
    assert len([w for w in at.warning if places.CAJA_SIN_CONFIRMAR in w.value]) <= 1  # y ese, como mucho una vez
    # Lo que pidió la revisión en el navegador: dos párrafos, la consecuencia delante y la acción en el segundo, para que
    # quien lea solo el principio se entere de que el puntaje cambia.
    consecuencia, accion = aviso.split("\n\n")
    assert consecuencia.startswith("**El mar no se está filtrando:**")
    for pieza in (
        "su línea de costa no cierra",
        "marcaría tierra firme como mar",
        "Se muestran todas las celdas, también las del mar",
        "cambia el puntaje de arriba",
    ):
        assert pieza in consecuencia, pieza
    for pieza in (
        "Si la costa de la ciudad cierra (isla o archipiélago), regenéralo con `tools/build_coastline.py`",
        "no cierra en ninguna caja local",
        "borra `data/ml/cell_coast.csv` y su manifiesto",
    ):
        assert pieza in accion, pieza
    (pie,) = [c.value for c in at.caption if c.value.startswith("Filtro de costa no aplicado")]
    assert "la línea de costa con que se generó no cierra" in pie and "1.257" in pie


def _borrar(nombre):
    return lambda d: (d / nombre).unlink()


def _otra_rejilla(directorio):
    ruta = directorio / "cell_coast_manifest.json"
    manifiesto = json.loads(ruta.read_text(encoding="utf-8"))
    manifiesto[grid.CLAVE_REJILLA] = "otra"
    ruta.write_text(json.dumps(manifiesto), encoding="utf-8")


@pytest.mark.parametrize(
    "estropear, causa",
    [
        (_borrar("cell_coast.csv"), "no hay data/ml/cell_coast.csv"),
        (_borrar("cell_coast_manifest.json"), "falta data/ml/cell_coast_manifest.json"),
        (_otra_rejilla, "se generó con otra rejilla"),
        (lambda d: (d / "cell_coast.csv").write_text("x", encoding="utf-8"), "no coincide con su manifiesto"),
        (lambda d: (d / "cell_coast_manifest.json").write_text("{", encoding="utf-8"), "no se puede leer"),
    ],
    ids=["sin_csv", "sin_manifiesto", "otra_rejilla", "hash", "manifiesto_roto"],
)
def test_el_pie_dice_la_causa_concreta_de_que_no_se_filtre(tmp_path, estropear, causa):
    """Regresión de la revisión en el navegador: el pie enumeraba todas las causas posibles, y cuando es la única señal
    (sin el CSV no hay aviso) no se sabía cuál había tocado."""
    destino = tmp_path / "ml"
    shutil.copytree(DATA_ML, destino)
    estropear(destino)
    motivo = ps.motivo_sin_filtro_costa(destino)
    assert causa in motivo
    pie = ps.texto_filtro_costa(None, 1139, motivo)
    assert pie.startswith("Filtro de costa no aplicado") and causa in pie


@pytest.mark.parametrize(
    "estropear",
    [_borrar("cell_coast.csv"), lambda d: (d / "cell_coast.csv").write_text("x", encoding="utf-8")],
    ids=["csv_ausente", "csv_alterado"],
)
def test_restaurar_el_csv_de_costa_vuelve_a_filtrar_sin_reiniciar(tmp_path, estropear):
    """Regresión de la revisión: la caché se invalidaba solo con el manifiesto, así que un CSV ausente o alterado al
    cargar dejaba la app sin filtrar aunque se restaurara, y el pie culpaba a un manifiesto que estaba bien."""
    destino = tmp_path / "ml"
    shutil.copytree(DATA_ML, destino)
    csv = destino / "cell_coast.csv"
    original = csv.read_bytes()
    estropear(destino)
    assert ps.load_coast(destino) is None

    csv.write_bytes(original)

    assert ps.load_coast(destino) is not None


def n_activas(guardado, counts):
    return guardado["cell_id"].nunique(), int(counts.active_mask().sum())


def test_con_el_archivo_de_costa_quedan_1224_celdas_y_ninguna_es_mar():
    """Las 33 celdas `mar` se van de las dos tablas que alimentan al panorama (la guardada y los conteos), y no queda ninguna
    en el conjunto activo: es el efecto que prometió el PR #98."""
    guardado, counts, manifiesto = ps.load_data(DATA_ML)
    assert n_activas(guardado, counts) == (1224, 1224)
    assert manifiesto["filtro_costa"] == {"activas_antes": 1257, "mar": 33, "cercana": 77}
    costa = ps.load_coast(DATA_ML)
    assert not (costa.reindex(guardado["cell_id"].unique()) == places.COSTA_MAR).any()
    vista = pv.compute_view(counts, bp.get_default_profile("food_drink"), guardado, "food_drink")
    assert len(vista) == 1224
    assert (pv.attach_coast(vista, costa)["costa"] == places.COSTA_CERCANA).sum() == 77


def test_excluir_celdas_no_toca_los_conteos_de_sus_vecinas():
    """Las celdas excluidas solo dejan de ser filas del panorama; sus conteos siguen sumando a la vecindad de las de tierra.
    Si se pusieran a cero, la confianza y las lentes de la costa cambiarían sin que la costa lo justificara."""
    guardado, counts, _ = ps.load_data(DATA_ML)
    original = panorama.read_counts(DATA_ML)
    for clave, matriz in original.arrays.items():
        assert (counts.arrays[clave] == matriz).all()
    perfil = bp.get_default_profile("food_drink")
    antes = pv.compute_view(original, perfil, panorama.read_panorama(DATA_ML), "food_drink")
    despues = pv.compute_view(counts, perfil, guardado, "food_drink")
    comunes = despues.index
    for col in ("pois_vecindad", "confianza", "competencia_directa", "mercado_total"):
        assert (antes.loc[comunes, col].fillna(-1) == despues[col].fillna(-1)).all(), col


def test_sin_el_archivo_de_costa_no_se_filtra_nada(sin_costa):
    """La degradación elegante: data/ml/ puede no estar entero en una copia de trabajo. Sin cell_coast.csv ni manifiesto,
    load_coast da None y quedan las 1.257 celdas de antes, sin avisos de filtro en el manifiesto."""
    assert ps.load_coast(sin_costa) is None
    guardado, counts, manifiesto = ps.load_data(sin_costa)
    assert n_activas(guardado, counts) == (1257, 1257)
    assert "filtro_costa" not in manifiesto


def test_con_un_manifiesto_de_costa_que_no_cuadra_no_se_filtra_nada(costa_alterada):
    """Un cell_coast.csv que no coincide con su hash no se usa: filtrar con datos alterados sería peor que no filtrar.
    Quedan las 1.257 celdas y load_coast da None."""
    assert ps.load_coast(costa_alterada) is None
    guardado, counts, manifiesto = ps.load_data(costa_alterada)
    assert n_activas(guardado, counts) == (1257, 1257)
    assert "filtro_costa" not in manifiesto


def test_el_hover_de_una_cercana_lleva_el_aviso_y_el_de_una_tierra_no():
    """El mapa dice, al pasar el cursor, que una celda `cercana` es de borde (cuenta, pero no es toda tierra); la de tierra
    entera no lleva aviso. Se mira el hovertext real que dibuja build_map, no solo el ayudante."""
    guardado, counts, _ = ps.load_data(DATA_ML)
    costa = ps.load_coast(DATA_ML)
    vista = pv.attach_coast(
        pv.compute_view(counts, bp.get_default_profile("food_drink"), guardado, "food_drink"), costa
    )
    cercana = vista.index[vista["costa"] == "cercana"][0]
    tierra = vista.index[vista["costa"] == "tierra"][0]
    fig = ps.build_map(vista, pv.available_layers(vista)[0], None)
    por_celda = {t.split(" · ")[0].split("<br>")[0]: t for traza in fig.data for t in (traza.hovertext or [])}
    assert pv.AVISO_CERCANA in por_celda[cercana]
    assert pv.AVISO_CERCANA not in por_celda[tierra]


def test_el_hover_no_avisa_si_la_vista_no_conoce_la_costa():
    """Sin archivo de costa la vista no trae `costa`: ninguna celda lleva el aviso (no se inventa un borde que no se midió)."""
    assert pv.coast_hover({}) == ""
    assert pv.coast_hover({"costa": ""}) == ""
    assert pv.coast_hover({"costa": "tierra"}) == ""
    assert pv.coast_hover({"costa": "cercana"}).startswith("<br>")


def test_las_dos_pantallas_ven_el_mismo_conjunto_de_celdas(monkeypatch):
    """La sección del panorama y el puntaje por zona de Recomendación calculan sus vistas desde `load_data`: las dos reciben
    1.224 celdas activas. Si alguna leyera los conteos por su cuenta y se saltara el filtro, vería 1.257."""
    vistas = []
    original = pv.compute_view

    def espiar(counts, *args, **kwargs):
        vistas.append(int(counts.active_mask().sum()))
        return original(counts, *args, **kwargs)

    monkeypatch.setattr(pv, "compute_view", espiar)
    at = AppTest.from_string(APP_SECCION.format(raiz=str(ROOT), datos=str(DATA_ML)), default_timeout=120)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    en_seccion = list(vistas)
    vistas.clear()
    rd._medianas_por_zona("food_drink")
    assert en_seccion and vistas
    assert set(en_seccion) == set(vistas) == {1224}


def test_el_pie_del_mapa_dice_el_filtro_con_sus_cifras():
    """Bajo el mapa hay una frase que explica el filtro con las cifras: 1.257 antes, 33 quitadas, 1.224 quedan, 77 de borde
    conservadas. Sin ella, la baja de 1.257 a 1.224 celdas sería un cambio silencioso."""
    at = AppTest.from_string(APP_SECCION.format(raiz=str(ROOT), datos=str(DATA_ML)), default_timeout=120)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    pie = [c.value for c in at.caption if c.value.startswith("Filtro de costa:")]
    assert len(pie) == 1
    for cifra in ("1.257", "33", "1.224", "77", "borde", "ODbL"):
        assert cifra in pie[0], cifra


def test_sin_costa_el_pie_dice_que_no_se_filtro(sin_costa):
    """Sin archivo de costa el pie lo dice, para que «1.257 celdas» no se lea como «1.257 celdas de tierra»."""
    at = AppTest.from_string(APP_SECCION.format(raiz=str(ROOT), datos=str(sin_costa)), default_timeout=120)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    pie = [c.value for c in at.caption if c.value.startswith("Filtro de costa no aplicado")]
    assert len(pie) == 1 and "1.257" in pie[0]


def test_el_pie_no_suma_las_de_borde_a_las_que_quedan():
    """Las 77 de borde están DENTRO de las 1.107, no son adicionales; la frase decía «quedan 1.107. Se conservan 77», que se
    leía como 1.184. Ahora dice «De ellas, 77»."""
    pie = ps.texto_filtro_costa({"activas_antes": 1139, "mar": 32, "cercana": 77}, 1107)
    assert "quedan 1.107. De ellas, 77 tocan tierra solo por el borde" in pie


def test_las_cifras_de_celdas_llevan_punto_de_millar_en_toda_la_pantalla():
    """El pie del filtro escribía «1.107» y la nota de ★ y el pie de datos «1107»: la misma cifra, dos formatos."""
    at = AppTest.from_string(APP_SECCION.format(raiz=str(ROOT), datos=str(DATA_ML)), default_timeout=120)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    todo = " ".join(c.value for c in at.caption)
    assert "1224" not in todo and "1.224 celdas" in todo
    assert ps.miles(999) == "999" and ps.miles(1107) == "1.107"


@pytest.mark.parametrize("zona", ["Valletta", "Sliema"])
def test_el_mapa_de_zona_avisa_del_borde_igual_que_el_del_panorama(zona):
    """El mapa de las celdas de la zona recomendada no llevaba el aviso, y en Valletta (34 de 83 celdas) y Sliema (25 de 76) es
    cerca de un tercio del mapa o más. Se prueba con zonas que SÍ tienen celdas de borde: con Birkirkara (ninguna) daría un falso
    verde. Y el texto es el mismo que el del otro mapa."""
    guardado, counts, _ = ps.load_data(DATA_ML)
    vista = pv.attach_coast(
        pv.compute_view(counts, bp.get_default_profile("food_drink"), guardado, "food_drink"), ps.load_coast(DATA_ML)
    )
    capa = pv.available_layers(vista)[0]
    pano = ps.Panorama(vista=vista, perfil=bp.get_default_profile("food_drink"), marcadas=[])
    fig = rd.build_score_map(pd.DataFrame({"score": [0.5]}, index=[zona]), pano, zona, capa)
    textos = [t for traza in fig.data for t in (traza.hovertext or []) if isinstance(t, str) and " · " in t]
    en_zona = vista[pv.zone_cells(vista, zona)]
    n_borde = int((en_zona["costa"] == "cercana").sum())
    assert n_borde > 0
    assert sum(pv.AVISO_CERCANA in t for t in textos) == n_borde
    assert len(textos) == len(en_zona)
