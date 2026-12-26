"""Pruebas de los textos que explican los modelos de la pantalla de Modelado Predictivo.

El asesor pidió «entender y explicar los modelos mostrados»: cada gráfica dice qué mide, cómo se lee y qué sería un
mal resultado. Aquí se comprueba que las cifras de esos textos salen del objeto que se les pasa, que no afirman lo que
el código no hace (en particular, una fuente única de datos) y que llegan a la pantalla. Todos los datos son
sintéticos.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("streamlit")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from statsmodels.tsa.arima import model as modelo_arima
from streamlit.testing.v1 import AppTest

from streamlit_app.dashboards import predictive_modeling_dashboard as pm
from tests.test_predictive_modeling_ondemand import APP, llamadas  # noqa: F401  (llamadas es un fixture)


def test_el_texto_de_procedencia_declara_la_mezcla_y_quien_recibe_el_proveedor():
    """Con dos fuentes nombra ambas y distingue qué modelos reciben el proveedor y cuáles no.

    La carga filtra solo por fecha: afirmar una fuente única sería falso, y callar la mezcla deja al lector creyendo
    que una diferencia entre corredores es de la movilidad cuando puede ser de quién midió.
    """
    texto = pm._texto_procedencia(np.array(["ors", "tomtom", "ors"]), ["tomtom", "ors"])
    assert "Se mezclan ORS y TomTom" in texto
    assert "Clasificación y regresión reciben el proveedor" in texto
    assert "el clustering y el forecast no" in texto
    assert "solo TomTom" not in texto and "todas son de" not in texto and "no hay mezcla" not in texto
    assert pm.DATE_CUTOFF in texto


def test_el_texto_de_procedencia_no_inventa_una_mezcla_con_una_sola_fuente():
    """Con una sola fuente no dice que se mezclan ni que el proveedor entra como variable.

    `get_dummies(drop_first=True)` con un único valor no genera columna, así que decir lo contrario sería falso.
    """
    texto = pm._texto_procedencia(["ors", "ors"], ["ors"])
    assert "todas son de ORS" in texto and "TomTom" not in texto
    assert "Se mezclan" not in texto and "reciben el proveedor" not in texto


def test_la_matriz_dice_cada_celda_el_umbral_y_la_clase_que_nunca_se_predice():
    """Las cuatro cifras van a su celda y, si una columna está a cero, el texto nombra la clase que falta."""
    texto = pm._texto_confusion(np.array([[71, 13], [5, 29]]))
    assert "71 normales" in texto and "29 demoras detectadas" in texto
    assert "13 falsas alarmas" in texto and "5 demoras no detectadas" in texto
    assert "umbral fijo de 0,5" in texto and "Aquí ocurre" not in texto

    assert "nunca predice «Alta demora»" in pm._texto_confusion(np.array([[10, 0], [4, 0]]))
    assert "nunca predice «Normal»" in pm._texto_confusion(np.array([[0, 10], [0, 4]]))


def test_la_roc_dice_los_auc_recibidos_como_se_lee_y_que_seria_malo():
    """El pie da los AUC del ajuste y la referencia del azar, sin la que no se sabe desde dónde un AUC es malo."""
    texto = pm._texto_roc(1234, 0.8123, 0.7456)
    assert "1,234 filas" in texto and "**0.812**" in texto and "**0.746**" in texto
    assert "falsos positivos" in texto and "AUC ≈ 0,5" in texto


@pytest.mark.parametrize("funcion", [pm._texto_importancia_rf, pm._texto_importancia_gbr])
def test_las_importancias_salen_del_modelo_y_no_se_venden_como_causa(funcion):
    """La primera variable, su peso y el número de columnas vienen de las importancias; se niega el efecto causal."""
    importancias = pd.Series({"hora_sin": 0.2, "distance_km": 0.7, "dia_semana": 0.1})
    texto = funcion(importancias, 2)
    assert "`distance_km`" in texto and "70.0%" in texto and "2 de 3 columnas" in texto
    assert "No es un efecto causal" in texto and "get_dummies" in texto


def test_cada_modelo_de_importancias_nombra_su_propia_medida():
    """El bosque clasificador mide impureza Gini y el Gradient Boosting error cuadrático: no son la misma cosa."""
    importancias = pd.Series({"a": 1.0})
    assert "Gini" in pm._texto_importancia_rf(importancias, 1)
    gbr = pm._texto_importancia_gbr(importancias, 1)
    assert "error cuadrático" in gbr and "Gini" not in gbr


def test_la_regresion_compara_los_dos_modelos_con_sus_cifras():
    """La comparación sale de las métricas: si el Gradient Boosting mejora dice que baja, y si no, que empeora."""
    lineal = {"RMSE": 4.0, "MAE": 3.0, "R2": 0.4}
    mejor = pm._texto_regresion(lineal, {"RMSE": 3.0, "MAE": 2.0, "R2": 0.6})
    assert "baja el MAE de 3.00 a 2.00 min" in mejor and "1.50 veces" in mejor
    assert "R² 0.600 frente a 0.400" in mejor and "R² negativo.**" not in mejor

    peor = pm._texto_regresion(lineal, {"RMSE": 6.0, "MAE": 5.0, "R2": -0.2})
    assert "sube el MAE de 3.00 a 5.00 min" in peor and "Gradient Boosting tiene R² negativo" in peor

    igual = pm._texto_regresion(lineal, {"RMSE": 4.0, "MAE": 3.001, "R2": 0.4})
    assert "deja el MAE igual" in igual


def test_el_pronostico_dice_ancho_de_banda_y_distancia_a_la_referencia():
    """El ancho del intervalo y la separación respecto a la media horaria se calculan, en puntos porcentuales."""
    horas = pd.date_range("2026-09-01", periods=2, freq="h", tz="UTC")
    media = pd.Series([0.30, 0.50], index=horas)
    intervalo = pd.DataFrame({"lower": [0.20, 0.40], "upper": [0.40, 0.70]}, index=horas)
    texto = pm._texto_forecast(media, intervalo, pd.Series([0.28, 0.46], index=horas))
    assert "25.0 puntos porcentuales" in texto and "3.0 puntos de media" in texto
    assert "intervalo de predicción al 80%" in texto and "el eje es el porcentaje" in texto


def test_el_codo_calcula_la_bajada_en_el_k_elegido_y_no_finge_un_codo():
    """La bajada de inercia sale de la curva; en los extremos no se inventa la que no existe."""
    wss = [100.0, 50.0, 40.0]
    texto = pm._texto_codo(wss, 2)
    assert "De k=1 a k=2 baja un 50%" in texto and "de 2 a 3, un 20%" in texto
    assert "Siempre baja" in texto and "es un juicio" in texto
    assert "de 3 a 4" not in pm._texto_codo(wss, 3)
    assert "De k=" not in pm._texto_codo(wss, 5)
    assert "De k=" not in pm._texto_codo([0.0, 0.0], 2)


def test_las_cargas_avisan_de_que_el_signo_es_arbitrario():
    """Sin ese aviso un «+» se lee como «mejor»; el umbral citado es el que usan las frases interpretativas."""
    texto = pm._texto_cargas()
    assert "signo de una componente es arbitrario" in texto and f"±{pm.CARGA_RELEVANTE}" in texto


def test_las_medias_reales_avisan_de_los_grupos_de_un_solo_corredor():
    """Una media de un solo corredor no es un patrón; el aviso sale de los tamaños y no aparece si no los hay."""
    assert "1 grupo(s) con un solo corredor" in pm._texto_medias_reales(pd.Series([1, 4]))
    sin_solos = pm._texto_medias_reales(pd.Series([2, 3]))
    assert "un solo corredor" not in sin_solos and "unidades reales" in sin_solos
    assert "Los 7 corredores" in pm._texto_tabla_corredores(7)


def test_las_explicaciones_llegan_a_la_pantalla(llamadas):  # noqa: F811
    """Con las cuatro secciones entrenadas, cada uno de los textos nuevos está pintado y las ayudas puestas.

    Una función de texto correcta que nadie llama dejaría la pantalla tan muda como antes.
    """
    at = AppTest.from_string(APP, default_timeout=300)
    at.run()
    at.button(key="pm_btn_all").click().run()
    assert not at.exception, [e.value for e in at.exception]  # antes de buscar el interruptor: si no, sale un KeyError
    at.toggle(key="pm_reg_nube").set_value(True).run()  # la nube y su pie solo se pintan cuando se piden
    assert not at.exception, [e.value for e in at.exception]
    captions = " ".join(c.value for c in at.caption)
    for fragmento in (
        "Se mezclan ORS y TomTom",
        "AUC ≈ 0,5",
        "impureza (Gini)",
        "umbral fijo de 0,5",
        "proxy de la longitud del trayecto",
        "horas en total",
        "En minutos:",
        "predicción perfecta",
        "error cuadrático en los cortes",
        "Cómo leer la gráfica",
        "Siempre baja",
        "Una **carga**",
        "en unidades reales",
        "corredores ordenados por grupo",
    ):
        assert fragmento in captions, fragmento
    ayudas = {m.label: m.help for m in at.metric}
    for etiqueta, fragmentos in {
        "Registros modelados": ("una por corredor, ciclo y proveedor", pm.DATE_CUTOFF, "las que no tienen clima"),
        "Corredores": ("origen → destino distintos", "ida y vuelta cuentan como dos"),
        "Rango temporal": ("entre la primera y la última medición", "no son días con datos"),
        "% Alta demora": ("pasa de 20 min", "Cuenta registros, no corredores", "todas las fuentes"),
    }.items():
        for fragmento in fragmentos:
            assert fragmento in ayudas[etiqueta], (etiqueta, fragmento)
    ayuda_k = at.slider(key="pm_cluster_k").help
    assert "los pies del codo y la silueta" in ayuda_k
    assert "no cambian las cargas del PCA" in ayuda_k


def test_el_clima_de_un_extremo_nunca_sale_como_identidad_del_corredor():
    """Regresión de revisión: filtrar por el prefijo `origin_`/`destination_` colaba clima como «corredor».

    Con las importancias más altas en temperatura, humedad y grupo de clima, solo pueden salir las columnas formadas
    con los valores de `origin` y `destination`.
    """
    d = pd.DataFrame({"origin": ["Msida", "Valletta"], "destination": ["Gzira", "Sliema"]})
    importancias = pd.Series(
        {
            "origin_temperature": 0.30,
            "origin_weather_grp_Despejado": 0.25,
            "destination_humidity": 0.20,
            "destination_weather_grp_lluvia": 0.15,
            "destination_Sliema": 0.04,
            "origin_Valletta": 0.06,
        }
    )
    assert pm._corredores_principales(importancias, d) == ["origin_Valletta", "destination_Sliema"]
    assert pm._corredores_principales(importancias.iloc[:4], d) == []


def test_casi_perfecto_solo_se_dice_cuando_el_auc_llega_al_umbral():
    """En el umbral o por encima el aviso dice «casi perfecto», con la cifra del ajuste."""
    for auc in (pm.AUC_CASI_PERFECTO, 0.9996):
        texto = pm._texto_aviso_auc(auc, ["origin_Msida"])
        assert "casi perfecto" in texto and pm._formatear_auc(auc) in texto
        assert "proxy de la longitud" in texto and "origin_Msida" in texto


def test_por_debajo_del_umbral_se_mantiene_el_aviso_sin_exagerar_el_auc():
    """Regresión de revisión: la pantalla decía «casi perfecto» saliera el AUC que saliera."""
    texto = pm._texto_aviso_auc(0.81, ["origin_Msida"])
    assert "casi perfecto" not in texto and "0.810" in texto
    assert "identidad del corredor" in texto and "proxy de la longitud" in texto


def test_las_horas_interpoladas_no_cuentan_como_medidas(monkeypatch):
    """Regresión de revisión: el recuento se hacía sobre la serie ya interpolada, bajo un «sin rellenarlos».

    Serie sintética de 6 días con un hueco de 2 h y otro de 8 h: faltan 10 horas, se interpolan 2 + 3. Se espía lo que
    recibe el ARIMA porque el tablero interpola por su cuenta: si `fit_sarima` dejara de hacerlo, el texto de la
    pantalla («en la serie que recibe el modelo») pasaría a ser falso sin que nada más lo notara.
    """
    horas = pd.date_range("2026-09-01", periods=144, freq="h", tz="UTC")
    faltan = set(horas[30:32]) | set(horas[60:68])
    medidas = [h for h in horas if h not in faltan]
    d = pd.DataFrame(
        {"timestamp": medidas, "mobility_level": ["Alta demora" if h.hour in (7, 8) else "Normal" for h in medidas]}
    )
    recibidas = []
    arima = modelo_arima.ARIMA

    def espia(y, *args, **kwargs):
        recibidas.append(y.copy())
        return arima(y, *args, **kwargs)

    monkeypatch.setattr(modelo_arima, "ARIMA", espia)  # `fit_sarima` lo importa en cada llamada
    pm._fit_temporal.clear()  # con el ajuste en caché el espía no vería nada
    res = pm._fit_temporal(d)
    assert len(recibidas) == 1
    np.testing.assert_allclose(recibidas[0].to_numpy(), res["series"].to_numpy() * pm.forecasting.SCALE)
    assert int(recibidas[0].isna().sum()) == 5  # las 5 últimas horas del hueco largo
    assert len(res["series"]) == 144
    assert res["observed_hours"] == 134 and res["interpolated_hours"] == 5
    assert int(res["series"].notna().sum()) == 139

    texto = pm._texto_huecos(144, res["observed_hours"], res["interpolated_hours"], pm.MAX_HUECO_HORAS)
    assert "134 tienen mediciones (93%)" in texto and "(5 horas en total)" in texto
    assert "en la serie que recibe el modelo" in texto and "sin rellenar" not in texto


def test_el_eje_del_pronostico_se_lee_en_porcentaje(llamadas):  # noqa: F811
    """Regresión de revisión: el eje decía «% Alta demora» sobre valores de 0 a 1."""
    at = AppTest.from_string(APP, default_timeout=300)
    at.run()
    at.button(key="pm_btn_temporal").click().run()
    assert not at.exception, [e.value for e in at.exception]
    figura = json.loads(at.get("plotly_chart")[0].proto.spec)
    assert figura["layout"]["yaxis"]["tickformat"] == "~%"
    assert figura["layout"]["yaxis"]["hoverformat"] == ".1%"
    assert figura["data"][0]["name"] == "Observado (con interpolación)"
    subtitulo = next(c.value for c in at.caption if c.value.startswith("Serie horaria"))
    assert f"solo se interpolan hasta {pm.MAX_HUECO_HORAS} horas" in subtitulo
    assert "el resto el modelo lo trata como datos faltantes" in subtitulo
    assert "no se rellenan" not in subtitulo


def test_si_los_casos_completos_traen_un_solo_proveedor_no_se_dice_que_los_modelos_lo_reciben(
    llamadas, monkeypatch
):  # noqa: F811
    """Regresión de revisión: la carga mezcla fuentes, pero el clima falta en todas las filas de una.

    Clasificación y regresión se ajustan sobre los casos completos, donde `get_dummies(drop_first=True)` no emite
    ninguna columna de proveedor, y la pantalla decía que lo recibían.
    """
    df = pm.load_modeling_data().copy()
    df.loc[df["data_source"] == "tomtom", "origin_weather"] = np.nan
    monkeypatch.setattr(pm, "load_modeling_data", lambda: df)

    completas = pm._complete_cases(pm._engineer_features(df))
    assert not [c for c in pm._design_matrix(completas).columns if c.startswith("data_source")]

    at = AppTest.from_string(APP, default_timeout=300)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    texto = next(c.value for c in at.caption if "Con qué datos se entrena" in c.value)
    assert "Se mezclan ORS y TomTom" in texto and "son todas de ORS" in texto
    assert "el proveedor no entra como variable" in texto
    assert "reciben el proveedor como variable" not in texto

    assert "son ninguna" in pm._texto_procedencia(["ors", "tomtom"], [])


def test_el_pronostico_arranca_acercado_sin_recortar_la_serie(llamadas):  # noqa: F811
    """La vista inicial abarca el pronóstico y un tramo de historia derivado de él; las trazas llevan todo.

    Con la serie entera a la vista las horas pronosticadas ocupaban unos pocos píxeles y el pie pedía compararlas.
    """
    at = AppTest.from_string(APP, default_timeout=300)
    at.run()
    at.button(key="pm_btn_temporal").click().run()
    assert not at.exception, [e.value for e in at.exception]
    figura = json.loads(at.get("plotly_chart")[0].proto.spec)
    observado, pronostico = figura["data"][0], figura["data"][1]
    inicio, fin = (pd.Timestamp(x) for x in figura["layout"]["xaxis"]["range"])
    horas = len(pronostico["x"]) + pm.forecasting.SEASONAL_PERIOD
    assert inicio == pd.Timestamp(pronostico["x"][0]) - pd.Timedelta(hours=horas)
    assert fin == pd.Timestamp(pronostico["x"][-1])
    assert pd.Timestamp(observado["x"][0]) < inicio, "la historia anterior sigue en la gráfica"
    assert any(f"las {horas} h anteriores" in c.value for c in at.caption)


def test_la_tabla_de_corredores_ensena_todas_las_filas_que_su_pie_cuenta(llamadas, monkeypatch):  # noqa: F811
    """Regresión de revisión: el pie contaba doce corredores y la tabla enseñaba diez con desplazamiento."""
    df = pm.load_modeling_data().copy()
    df["origin"] = [f"O{i % 12}" for i in range(len(df))]
    df["destination"] = [f"D{i % 12}" for i in range(len(df))]
    monkeypatch.setattr(pm, "load_modeling_data", lambda: df)
    # AppTest no expone el alto del elemento: se anota con qué argumentos se pide la tabla.
    pedidas = []
    original = pm.st.dataframe

    def anotar(datos, *args, **kwargs):
        if "ruta" in getattr(datos, "data", datos).columns:
            pedidas.append((len(datos.data), kwargs.get("height")))
        return original(datos, *args, **kwargs)

    monkeypatch.setattr(pm.st, "dataframe", anotar)
    at = AppTest.from_string(APP, default_timeout=300)
    at.run()
    at.button(key="pm_btn_cluster").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert pedidas == [(12, "content")]
    assert any("Los 12 corredores" in c.value for c in at.caption)


def test_una_columna_de_corredor_sin_importancia_no_sirve_de_ejemplo():
    """Regresión de revisión: con importancia 0 el aviso decía que una columna que no aporta «informa por sí sola»."""
    d = pd.DataFrame({"origin": ["Msida", "Valletta"], "destination": ["Gzira", "Sliema"]})
    importancias = pd.Series({"distance_km": 0.9, "origin_Valletta": 0.1, "destination_Sliema": 0.0})
    assert pm._corredores_principales(importancias, d) == ["origin_Valletta"]


def test_sin_ningun_ejemplo_de_corredor_el_aviso_no_se_muestra():
    """Si ninguna columna de corredor aporta, no hay aviso: ni un «(p. ej. )» vacío ni una afirmación sin apoyo."""
    d = pd.DataFrame({"origin": ["Msida"], "destination": ["Gzira"]})
    rutas = pm._corredores_principales(pd.Series({"distance_km": 1.0, "origin_Msida": 0.0}), d)
    assert rutas == []
    for auc in (0.81, 0.9996):
        assert pm._texto_aviso_auc(auc, rutas) == ""
