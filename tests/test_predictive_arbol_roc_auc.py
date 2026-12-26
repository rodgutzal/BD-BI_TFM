"""Pruebas de lo que la pantalla de clasificación dice y dibuja: árbol del Random Forest, curva ROC y los dos AUC.

Contexto: el árbol del RF llevaba una figura fija de 20x10 pulgadas, fondo blanco y letra de 9 pt que el navegador
reducía hasta 2,8 px (a ventana estrecha); la ROC no era cuadrada en ningún ancho (la diagonal de azar salía a 26° y a
51°, nunca a 45°); y la tarjeta «AUC — RF (CV temporal)» y el AUC de la leyenda de la ROC, que miden cosas distintas,
se mostraban sin aclaración. Aquí se comprueba, sin navegador, lo que se puede medir desde Python.
"""

import io
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import matplotlib.image as mpimg
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("streamlit")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sklearn.ensemble import RandomForestClassifier
from sklearn.tree import DecisionTreeClassifier
from streamlit.testing.v1 import AppTest

from streamlit_app.dashboards import predictive_modeling_dashboard as pm
from tests.test_analyst_tabs import _abrir, entorno  # noqa: F401  (entorno es un fixture)
from tests.test_predictive_modeling_ondemand import APP, llamadas  # noqa: F401  (llamadas es un fixture)

NOMBRES = (
    ["distance_km", "origin_temperature", "origin_humidity", "destination_temperature", "hora_sin", "hora_cos"]
    + [f"origin_{x}" for x in ("Msida", "Valletta", "Sliema", "St Julians", "Mosta")]
    + [f"destination_{x}" for x in ("Gzira", "Sliema", "Naxxar", "Marsa")]
    + ["data_source_tomtom", "origin_weather_grp_parcialmente_nublado", "destination_weather_grp_lluvia"]
)


@pytest.fixture(scope="module")
def bosque():
    """Un Random Forest pequeño, sin límite de profundidad, con nombres de variable como los del dashboard."""
    rng = np.random.default_rng(0)
    X = pd.DataFrame(rng.normal(size=(3000, len(NOMBRES))), columns=NOMBRES)
    y = ((X.iloc[:, 0] + X.iloc[:, 8] + 0.7 * X.iloc[:, 16] + rng.normal(size=3000) * 0.8) > 0).astype(int)
    return RandomForestClassifier(n_estimators=7, random_state=1).fit(X, y)


def _cajas_por_fila(fig):
    """Rectángulos en píxeles de las cajas del árbol dibujado, agrupados por fila."""
    renderer = fig.canvas.get_renderer()
    filas: dict[float, list] = {}
    for a in fig.axes[0].texts:
        caja = a.get_bbox_patch()
        if caja is not None:
            e = caja.get_window_extent(renderer)
            filas.setdefault(round(((e.y0 + e.y1) / 2) / fig.bbox.height, 3), []).append(e)
    return filas


# --------------------------------------------------------------------------
# Árbol: tamaño medido y legible
# --------------------------------------------------------------------------


@pytest.mark.parametrize("profundidad", [2, 3, 4, 5])
def test_las_cajas_del_arbol_no_se_tocan(bosque, profundidad):
    """En ninguna fila del árbol se solapan dos cajas, a ninguna de las profundidades del deslizador.

    Con la figura fija de 20x10 y letra de 9 pt las cajas de un árbol de 5 niveles se pisaban; el tamaño sale ahora
    de medir cuánto ocupan las cajas, y este test comprueba el resultado sobre la figura final, no sobre el cálculo.
    """
    fig, _ = pm._plot_tree_figure(bosque, NOMBRES, profundidad)
    fig.canvas.draw()
    for fila in _cajas_por_fila(fig).values():
        fila = sorted(fila, key=lambda e: e.x0)
        for izq, der in zip(fila, fila[1:]):
            assert izq.x1 < der.x0, f"cajas solapadas a profundidad {profundidad}: {izq.x1:.0f} >= {der.x0:.0f}"


@pytest.fixture(scope="module")
def bosque_casi_puro():
    """Un «bosque» de un árbol con un nodo de 10.000 muestras del que solo 3 son de la otra clase, y que se divide."""
    x0 = np.repeat([0.0, 1.0], 10_000)
    x1 = np.zeros(20_000)
    y = x0.astype(int)
    x1[-3:] = 1.0
    y[-3:] = 0
    X = pd.DataFrame({"distance_km": x0, "hora_sin": x1})
    return SimpleNamespace(estimators_=[DecisionTreeClassifier(random_state=0).fit(X, y)])


def _proporciones_de_las_cajas_que_se_dividen(fig):
    """Las proporciones `[Normal, Alta demora]` escritas en cada caja con regla (`<=`), o sea, en cada nodo con hijos."""
    textos = [a.get_text() for a in fig.axes[0].texts if "<=" in a.get_text()]
    return [[float(n) for n in re.search(r"\[(.+)\]", t).group(1).split(",")] for t in textos]


@pytest.mark.parametrize("modelo, columnas", [("bosque", NOMBRES), ("bosque_casi_puro", ["distance_km", "hora_sin"])])
def test_ningun_nodo_que_se_divide_se_muestra_como_puro(request, modelo, columnas):
    """En ninguna caja con hijos se lee una proporción 0 o 1: sklearn no divide un nodo puro, así que sería falso.

    Regresión encontrada en la revisión en el navegador: con `precision=2` la caja del 8 % del modelo real mostraba
    `[0.0, 1.0]` y se seguía dividiendo. `bosque_casi_puro` (3 de 10.000) falla también con `precision=3`.
    """
    fig, _ = pm._plot_tree_figure(request.getfixturevalue(modelo), columnas, 5)
    cajas = _proporciones_de_las_cajas_que_se_dividen(fig)
    assert cajas and all(0 < p < 1 for caja in cajas for p in caja), cajas
    assert not any(a.get_text().startswith("#") for a in fig.axes[0].texts)  # el número de nodo no se ve
    if modelo == "bosque_casi_puro":
        assert [0.0003, 0.9997] in cajas


@pytest.mark.parametrize(
    "proporciones, esperado",
    [
        ([0.45, 0.55], None),  # a 2 decimales no miente: se deja el texto de sklearn
        ([0.0, 1.0], None),  # puro de verdad
        ([0.004362, 0.995638], "[0.004, 0.996]"),
        ([0.000328, 0.999672], "[0.0003, 0.9997]"),
        ([0.999999975, 0.000000025], "[0.99999998, 0.00000002]"),
    ],
)
def test_los_decimales_de_una_caja_salen_de_sus_proporciones(proporciones, esperado):
    """Por extrema que sea la mezcla se añaden decimales: ninguna precisión fija lo garantizaría."""
    assert pm._proporciones_sin_fingir_pureza(proporciones) == esperado


def test_el_tamano_se_deriva_de_la_profundidad_y_no_es_el_fijo_de_antes(bosque):
    """Ni la figura ni la letra son constantes: cambian con la profundidad que se muestra.

    La figura fija de 20x10 pulgadas era la causa del desperdicio (20 pulgadas de ancho para 8 hojas). Más niveles
    exigen más ancho por pulgada de letra, así que la letra, para un mismo ancho final, tiene que bajar.
    """
    info = {p: pm._plot_tree_figure(bosque, NOMBRES, p)[1] for p in (2, 3, 4, 5)}
    assert all(i["figsize"] != (20, 10) for i in info.values())
    assert len({round(i["figsize"][1], 1) for i in info.values()}) > 1
    letras = [info[p]["fontsize"] for p in (2, 3, 4, 5)]
    assert letras == sorted(letras, reverse=True) and len(set(letras)) == 4


def test_la_profundidad_inicial_se_lee_en_una_ventana_de_portatil(bosque):
    """El valor con que se abre el deslizador da letra >= TEXTO_MIN_PX en un contenedor de 862 px (ventana de 1366).

    Con 3 niveles la letra salía a 7,3 px en esa ventana (medido en la app): lo que se ve nada más abrir debe
    leerse en cualquier ventana, y quien quiera más profundidad la pide y, si no cabe, descarga el PNG.
    """
    assert pm.PROFUNDIDAD_ARBOL_INICIAL == 2
    _, info = pm._plot_tree_figure(bosque, NOMBRES, pm.PROFUNDIDAD_ARBOL_INICIAL)
    assert info["texto_en_contenedor"](862) >= pm.TEXTO_MIN_PX


def test_la_imagen_servida_es_la_que_dice_el_pie(bosque):
    """El ancho que el pie da para la imagen es el servido (tope de st.image), no el de la figura a escala 1.

    El pie decía 1.420 px y la imagen real medía 1.460: un número en pantalla que no era el entregado.
    """
    fig, info = pm._plot_tree_figure(bosque, NOMBRES, 3)
    assert info["imagen_servida_px"] == min(info["png_ancho_px"], pm.ANCHO_MAX_IMAGEN_STREAMLIT)
    texto = pm._texto_arbol(len(bosque.estimators_), bosque.max_depth, info, 3)
    assert f"se sirve a {info['imagen_servida_px']:,.0f} px" in texto


def test_el_tope_de_ancho_es_el_que_streamlit_aplica_de_verdad(bosque):
    """El tope de ancho del proyecto (1460) es el que Streamlit declara Y el que aplica al servir el PNG del árbol.

    El test de arriba compara el pie con la propia constante del proyecto, y el dashboard cae en 1460 en silencio si el
    import falla: Streamlit podía mover o cambiar el tope con la suite en verde y el pie diciendo un ancho falso. Por eso
    aquí se importa de Streamlit sin `importorskip` (mismo criterio que `test_streamlit_media_gzip.py`: romper es la
    señal de que hay que revisarlo) y se pasa el PNG real por la función que lo reescala. Son módulos privados.
    """
    from streamlit.elements.lib import image_utils
    from streamlit.elements.lib.layout_utils import LayoutConfig

    assert pm.ANCHO_MAX_IMAGEN_STREAMLIT == image_utils.MAXIMUM_CONTENT_WIDTH == 1460
    fig, info = pm._plot_tree_figure(bosque, NOMBRES, 3)
    servido = image_utils._ensure_image_size_and_format(pm._png_arbol(fig), LayoutConfig(width="stretch"), "PNG")
    assert mpimg.imread(io.BytesIO(servido)).shape[1] == pytest.approx(info["imagen_servida_px"], abs=1)


@pytest.mark.parametrize(
    "valor, esperado",
    [(0.9996, "0.9996"), (0.99999961, "0.9999996"), (0.9934, "0.993"), (1.0, "1.000"), (0.5, "0.500")],
)
def test_un_auc_no_exactamente_uno_nunca_se_muestra_como_1_000(valor, esperado):
    """`_formatear_auc` añade decimales en vez de redondear a «1.000» un AUC que no es 1.

    La tarjeta mostraba 1.000 para ≈0,9996: un AUC «perfecto» que invita a creer que el modelo lo es. Solo un 1 exacto
    sale como 1.000.
    """
    assert pm._formatear_auc(valor) == esperado


def test_la_letra_informada_coincide_con_la_imagen_que_sube_streamlit(bosque):
    """La letra final que se calcula coincide con la medida sobre un PNG guardado como lo hace `_png_arbol` (dpi 200, recorte).

    Si el cálculo no se contrastara con la imagen real, el pie de la pantalla podría decir un tamaño falso.
    """
    fig, info = pm._plot_tree_figure(bosque, NOMBRES, 3)
    buf = io.BytesIO()
    fig.savefig(buf, bbox_inches="tight", dpi=200, format="png")
    buf.seek(0)
    ancho_png = mpimg.imread(buf).shape[1]
    contenedor = 1402
    medido = info["fontsize"] * 200 / 72 * contenedor / ancho_png
    assert medido == pytest.approx(info["texto_en_contenedor"](contenedor), rel=0.03)


def test_el_arbol_usa_el_fondo_oscuro_de_la_app_y_trazos_claros(bosque):
    """Fondo de figura y de ejes oscuros (el del tema de Streamlit) y flechas y True/False claros.

    Era blanco puro (#ffffff) sobre el fondo oscuro: un bloque deslumbrante a 18,9:1. Y las flechas salían en negro
    (`text.color` de matplotlib), invisibles sobre el fondo nuevo, así que se pintan claras. Los valores son los del
    tema oscuro de Streamlit 1.69, medidos en el navegador: fondo rgb(23,22,20) y texto rgb(237,235,232).
    """
    fig, _ = pm._plot_tree_figure(bosque, NOMBRES, 3)
    assert fig.get_facecolor()[:3] == pytest.approx((23 / 255, 22 / 255, 20 / 255), abs=0.01)
    assert fig.axes[0].get_facecolor()[:3] == pytest.approx((23 / 255, 22 / 255, 20 / 255), abs=0.01)
    buf = io.BytesIO()
    fig.savefig(buf, bbox_inches="tight", dpi=200, format="png")
    buf.seek(0)
    assert mpimg.imread(buf)[0, 0, :3] == pytest.approx((23 / 255, 22 / 255, 20 / 255), abs=0.01)
    flechas = [a.arrow_patch for a in fig.axes[0].texts if a.arrow_patch is not None]
    assert flechas and all(
        f.get_edgecolor()[:3] == pytest.approx((237 / 255, 235 / 255, 232 / 255), abs=0.01) for f in flechas
    )
    etiquetas = [a for a in fig.axes[0].texts if a.get_bbox_patch() is None]  # «True» / «False» de la raíz
    assert etiquetas and all(a.get_color() == pm.TRAZO_ARBOL for a in etiquetas)


def test_el_pie_dice_que_es_uno_de_n_y_que_la_vista_esta_recortada(bosque):
    """El pie dice que es el primero de los N árboles, que el RF no tiene max_depth y que la vista está recortada.

    Sin eso la imagen sugiere que el bosque ES ese árbol. N, la profundidad real y las hojas salen del modelo.
    """
    _, info = pm._plot_tree_figure(bosque, NOMBRES, 3)
    texto = pm._texto_arbol(len(bosque.estimators_), bosque.max_depth, info, 3)
    assert "primero de los 7" in texto and "estimators_[0]" in texto
    assert "no tiene límite de profundidad" in texto
    assert f"este tiene {info['profundidad_real']} niveles" in texto and "primeros 3" in texto
    assert "300" not in texto  # el 300 estaba a fuego en el texto anterior


def test_el_pie_dice_que_los_umbrales_numericos_estan_estandarizados(bosque):
    """El pie avisa de que los umbrales de las columnas numéricas son z, y nombra cuáles.

    El bosque se entrena sobre `NUM_COLS` estandarizadas, así que `distance_km <= 0.26` son desviaciones típicas y sin
    el aviso se lee como kilómetros. Se nombran las columnas porque las demás (dummies, horas) no van estandarizadas.
    """
    _, info = pm._plot_tree_figure(bosque, NOMBRES, 3)
    texto = pm._texto_arbol(len(bosque.estimators_), bosque.max_depth, info, 3)
    assert "unidades estandarizadas (z" in texto
    assert all(f"`{columna}`" in texto for columna in pm.NUM_COLS)


def test_el_pie_no_afirma_que_no_hay_limite_si_el_bosque_si_lo_tiene():
    """Si el bosque tuviera max_depth, el pie no dice que no lo tiene: la frase depende del modelo."""
    info = {
        "profundidad_real": 4,
        "hojas_reales": 9,
        "imagen_px": 1420,
        "png_ancho_px": 2840,
        "imagen_servida_px": 1460,
        "texto_px": 9.0,
        "contenedor_minimo_px": 1000,
    }
    info["texto_en_contenedor"] = lambda c: 9.0 * c / 1420
    texto = pm._texto_arbol(50, 4, info, 3)
    assert "no tiene límite" not in texto and "como máximo 4 niveles" in texto


def test_el_pie_dice_desde_que_ancho_de_contenedor_se_lee_la_profundidad_elegida(bosque):
    """El pie da el ancho mínimo de contenedor calculado para la profundidad elegida y ofrece la descarga.

    Es lo accionable para el lector (ensanchar la ventana o descargar): dice desde cuántos px se lee, no solo
    cuánto mide la letra. El número sale de `info`, no está escrito a fuego.
    """
    _, info = pm._plot_tree_figure(bosque, NOMBRES, 4)
    texto = pm._texto_arbol(len(bosque.estimators_), bosque.max_depth, info, 4)
    assert f"{info['contenedor_minimo_px']:,.0f} px de ancho" in texto
    assert "descarga el PNG" in texto and f"{info['png_ancho_px']:,.0f} px" in texto


def test_el_png_descargable_es_un_png_a_tamano_natural(bosque):
    """`_png_arbol` entrega bytes de un PNG real, con el ancho natural (dpi 200) y no el reescalado a 1400 px.

    Es el archivo que se descarga para leer el árbol en pantallas donde el navegador lo reduce.
    """
    fig, info = pm._plot_tree_figure(bosque, NOMBRES, 3)
    png = pm._png_arbol(fig)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    ancho = mpimg.imread(io.BytesIO(png)).shape[1]
    assert ancho == pytest.approx(info["png_ancho_px"], rel=0.01)
    assert ancho > pm.ANCHO_ARBOL_PX  # natural, no reducido al ancho de contenedor


def test_la_pantalla_ofrece_la_descarga_del_png_del_arbol(llamadas):  # noqa: F811
    """En la app hay un botón de descarga PNG con el nombre que lleva la profundidad, y la imagen del árbol."""
    at = AppTest.from_string(APP, default_timeout=300)
    at.run()
    at.button(key="pm_btn_clf").click().run()
    assert not at.exception, [e.value for e in at.exception]
    botones = at.get("download_button")
    assert botones, "falta el botón de descarga del árbol"
    assert "Descargar el árbol en PNG" in botones[0].proto.label
    assert at.get("image"), "falta la imagen del árbol"


# --------------------------------------------------------------------------
# ROC cuadrada
# --------------------------------------------------------------------------


def test_la_roc_es_cuadrada_y_la_leyenda_queda_fuera_del_area_de_dibujo():
    """La ROC ancla el eje Y al X en proporción 1:1 (diagonal de azar a 45°) y la leyenda va debajo, sin AUC.

    Medido en la app: el área era 440x240 (26,1°) y 175x240 (51,0°) porque la leyenda con el AUC se comía 265 de
    440 px. Con `scaleanchor` el área es cuadrada a cualquier ancho; el AUC pasó a un pie bajo el gráfico.
    """
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 300)
    fig = pm._figura_roc(y, [("Random Forest", rng.random(300)), ("Regresión logística", rng.random(300))])
    assert fig.layout.yaxis.scaleanchor == "x" and fig.layout.yaxis.scaleratio == 1
    assert fig.layout.xaxis.constrain == "domain" and fig.layout.yaxis.constrain == "domain"
    assert list(fig.layout.xaxis.range) == [0, 1] and list(fig.layout.yaxis.range) == [0, 1]
    assert fig.layout.legend.orientation == "h" and fig.layout.legend.y < 0  # debajo del área, no dentro
    assert [t.name for t in fig.data] == ["Random Forest", "Regresión logística", "Azar"]
    assert not any("AUC" in t.name for t in fig.data)


# --------------------------------------------------------------------------
# Dos AUC
# --------------------------------------------------------------------------


def test_el_texto_de_los_dos_auc_explica_que_miden_cosas_distintas_sin_numeros_a_fuego():
    """El texto distingue CV dentro del entrenamiento de AUC sobre el test, y no escribe ningún AUC concreto.

    Hoy salen 0.999 (tarjeta) y 0.993 (ROC) sin que nada diga que son medidas distintas. El texto debe seguir
    siendo cierto si los números cambian, así que solo lleva lo que se deriva del ajuste: filas y pliegues.
    """
    texto = pm._texto_dos_auc(12_345, 3_087)
    assert "validación cruzada temporal" in texto and "dentro del entrenamiento" in texto
    assert "12,345" in texto and "3,087" in texto and f"{pm.N_PLIEGUES_CV} pliegues" in texto
    assert "test" in texto and "sin validación cruzada" in texto and "No tienen por qué coincidir" in texto
    assert not re.search(r"\d\.\d{3}", texto), "ningún AUC escrito a fuego"


def test_la_pantalla_de_clasificacion_muestra_las_aclaraciones_y_el_auc_del_test(llamadas):  # noqa: F811
    """En la app: el aviso de los dos AUC, el AUC del test bajo la ROC y el pie del árbol con N derivado del modelo."""
    at = AppTest.from_string(APP, default_timeout=300)
    at.run()
    at.button(key="pm_btn_clf").click().run()
    assert not at.exception, [e.value for e in at.exception]
    captions = " ".join(c.value for c in at.caption)
    assert "Hay dos AUC y no miden lo mismo" in captions
    assert re.search(
        r"AUC en el test \(\d[\d,]* filas, sin validación cruzada\): Random Forest \*\*0\.\d{3}\*\*", captions
    )
    assert "Qué es este árbol" in captions and "primero de los 300" in captions  # n_estimators del modelo real
    tarjeta = [m for m in at.metric if m.label.startswith("AUC (CV")][0]
    assert "CV temporal" in tarjeta.label and f"{pm.N_PLIEGUES_CV} pliegues" in tarjeta.help
    assert "no usa el test" in tarjeta.help
    assert at.slider(key="pm_tree_depth").value == pm.PROFUNDIDAD_ARBOL_INICIAL


# --------------------------------------------------------------------------
# Analyst: modelos guardados frente a modelos en vivo
# --------------------------------------------------------------------------


@pytest.fixture
def sin_estadistica(monkeypatch):
    """Vacía la pestaña de pruebas estadísticas: estos tests miran otra cosa y esa pestaña lanzaba ~10 avisos de
    statsmodels (adfuller, kpss) que no vienen de lo que se prueba aquí."""
    from streamlit_app.dashboards import analyst_dashboard as ad

    monkeypatch.setattr(ad, "render_statistical_tests", lambda: None)


def _textos(at):
    return " ".join([e.value for e in at.info] + [c.value for c in at.caption] + [m.value for m in at.markdown])


def test_el_aviso_manda_a_train_ensemble_models_y_no_a_train_models(entorno, sin_estadistica):  # noqa: F811
    """Con `models/` vacío el aviso nombra `train_ensemble_models.py`, no `train_models.py`.

    `train_models.py` entrena el TravelTimePredictor (src/models/trained/), no los `*_ensemble.pkl` que esta tabla
    cuenta (README, «Entrenar»). El aviso de al lado ya decía `train_ensemble_models.py`: eran incoherentes.
    """
    _, tmp = entorno
    (tmp / "models").mkdir()
    at = _abrir()
    assert not at.exception, [e.value for e in at.exception]
    aviso = [i.value for i in at.info if "No saved ensemble models" in i.value]
    assert aviso and "train_ensemble_models.py" in aviso[0]
    assert not re.search(r"(?<!ensemble_)train_models\.py", _textos(at))


def test_la_pantalla_distingue_modelos_guardados_de_modelos_en_vivo(entorno, sin_estadistica):  # noqa: F811
    """La pantalla separa los `*_ensemble.pkl` del disco de los modelos de Modelado Predictivo, de abajo.

    Antes «no hay modelos» y «❌ Not Trained» seguían igual tras entrenar los modelos de abajo: hablaban de cosas
    distintas y nada lo decía. Ahora cada bloque dice de qué habla, y el de abajo, qué guarda y qué no.
    """
    at = _abrir()
    assert not at.exception, [e.value for e in at.exception]
    texto = _textos(at)
    assert "Saved ensemble models (on disk)" in texto and "the forecast and the clustering are not saved" in texto
    assert "Live models (Modelado Predictivo)" in texto
    assert "Saved-model status by route" in texto
    orden = [m.value for m in at.markdown]
    assert orden.index("#### Saved ensemble models (on disk)") < orden.index("#### Live models (Modelado Predictivo)")
