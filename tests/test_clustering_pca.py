"""Pruebas del clustering de corredores: qué son PC1 y PC2, silueta junto al codo y gráficas por cluster.

El asesor pidió definir qué es PC1 y PC2, pensar en gráficas por cluster aparte del PCA y dar un argumento
para la elección de k. Lo que se prueba aquí es que cada cifra mostrada se calcula de los datos (nada a
fuego: un pie de gráfico que decía «los 2.039 POIs» mentía con cualquier otra selección) y que los casos
con pocos corredores no revientan.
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

from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler
from streamlit.testing.v1 import AppTest

from streamlit_app.dashboards import predictive_modeling_dashboard as pm

FEATS = ["distancia_media", "duracion_media", "velocidad_media", "pct_alta_demora"]


def _datos_corredores(especificacion, filas=20, seed=0):
    """Mediciones sintéticas: una tupla (distancia, minutos, km/h, fracción de alta demora) por corredor."""
    rng = np.random.default_rng(seed)
    partes = []
    for i, (dist, minutos, vel, alta) in enumerate(especificacion):
        n_alta = int(round(alta * filas))
        partes.append(
            pd.DataFrame(
                {
                    "origin": f"O{i}",
                    "destination": f"D{i}",
                    "distance_km": dist + rng.normal(0, 0.05, filas),
                    "travel_time_min": minutos + rng.normal(0, 0.2, filas),
                    "average_speed_kmh": vel + rng.normal(0, 0.3, filas),
                    "mobility_level": ["Alta demora"] * n_alta + ["Movilidad normal"] * (filas - n_alta),
                }
            )
        )
    return pd.concat(partes, ignore_index=True)


# Dos familias bien separadas (cortos/rápidos y largos/lentos) más dos intermedios: hay estructura real.
ESPEC = [
    (2.0, 6.0, 25.0, 0.0),
    (2.5, 6.5, 24.0, 0.0),
    (3.0, 7.0, 26.0, 0.05),
    (5.0, 11.0, 30.0, 0.05),
    (5.5, 12.0, 29.0, 0.10),
    (12.0, 23.0, 33.0, 0.85),
    (12.5, 23.5, 32.0, 0.90),
    (13.0, 24.0, 34.0, 0.80),
]


@pytest.fixture
def d():
    return _datos_corredores(ESPEC)


def _estandarizado(res):
    return StandardScaler().fit_transform(res["agg"][FEATS])


def test_la_varianza_mostrada_procede_del_pca_ajustado(d):
    """La varianza explicada coincide con un PCA ajustado aparte sobre los mismos datos estandarizados y
    cambia si cambian los datos: no es una constante. Importa porque es el número que rotula los ejes."""
    res = pm._fit_clustering(d, 3)
    esperado = PCA(n_components=2, random_state=42).fit(_estandarizado(res)).explained_variance_ratio_
    np.testing.assert_allclose(res["varianza"], esperado)

    otro = pm._fit_clustering(_datos_corredores(ESPEC[::-1][:6] + [(8.0, 30.0, 10.0, 0.5)], seed=3), 3)
    assert not np.allclose(otro["varianza"], res["varianza"])


def test_las_cargas_son_cuatro_variables_por_dos_componentes(d):
    """Las cargas tienen 4 filas (las variables con que se agrupa) y 2 columnas, y son `components_.T`
    del PCA ajustado: así la tabla mostrada es la evidencia real de lo que dice la frase interpretativa."""
    res = pm._fit_clustering(d, 3)
    cargas = res["cargas"]
    assert cargas.shape == (4, 2)
    assert list(cargas.index) == FEATS and list(cargas.columns) == ["PC1", "PC2"]
    pca = PCA(n_components=2, random_state=42).fit(_estandarizado(res))
    np.testing.assert_allclose(cargas.to_numpy(), pca.components_.T)


def test_la_silueta_se_calcula_para_el_mismo_rango_de_k_que_se_dibuja(d):
    """Hay silueta para cada k del codo salvo k=1 (no definida): 2..max_k, con max_k = min(10, n-1)."""
    res = pm._fit_clustering(d, 3)
    assert res["max_k"] == min(10, len(res["agg"]) - 1) == 7
    assert list(res["siluetas"]) == list(range(2, res["max_k"] + 1))
    assert len(res["wss"]) == res["max_k"]
    assert all(-1 <= s <= 1 for s in res["siluetas"].values())


def test_el_k_de_silueta_maxima_no_se_confunde_con_el_elegido(d):
    """Con k=5 elegido el texto nombra el k de silueta máxima y dice que no coinciden; con ese k óptimo
    dice que coinciden. Importa porque codo y silueta son criterios distintos y la pantalla no debe fingir."""
    siluetas = pm._fit_clustering(d, 5)["siluetas"]
    mejor = max(siluetas, key=siluetas.get)
    assert mejor != 5
    discrepa = pm._texto_silueta(siluetas, 5)
    assert f"k={mejor}" in discrepa and "No coinciden" in discrepa and f"{siluetas[5]:.3f}" in discrepa
    coincide = pm._texto_silueta(siluetas, mejor)
    assert f"k={mejor}" in coincide and "Coincide" in coincide and "No coinciden" not in coincide


def test_texto_silueta_con_k_fuera_de_rango_o_sin_silueta():
    """Si el k elegido no tiene silueta (k >= n) o no hay ninguna, el texto lo dice en vez de inventar un valor."""
    assert "no está definida" in pm._texto_silueta({2: 0.5, 3: 0.4}, 6)
    assert "no se puede calcular" in pm._texto_silueta({}, 3)


def test_el_perfil_por_cluster_usa_medias_estandarizadas(d):
    """El perfil es la media de z por cluster: ponderado por tamaño suma 0 en cada variable (propiedad de
    los datos estandarizados) y difiere de las medias en unidades reales, que se ofrecen aparte."""
    res = pm._fit_clustering(d, 3)
    z, tam = res["perfil_z"], res["tamanos"]
    np.testing.assert_allclose((z.mul(tam, axis=0)).sum() / tam.sum(), 0, atol=1e-9)
    assert list(z.columns) == FEATS and list(z.index) == list(tam.index)
    assert res["perfil_real"]["distancia_media"].max() > 5  # km reales, no z
    assert tam.sum() == len(res["agg"])


def test_interpretacion_todas_las_cargas_positivas_y_parecidas():
    """Cuatro cargas positivas de magnitud parecida: el eje «crece con las cuatro variables a la vez»."""
    cargas = pd.Series([0.53, 0.52, 0.45, 0.50], index=FEATS)
    texto = pm._interpretar_componente("PC1", cargas, 0.886)
    assert "crece con las cuatro variables a la vez" in texto and "pesos parecidos" in texto
    assert "88.6%" in texto and "opone" not in texto


def test_interpretacion_con_las_cargas_invertidas_cambia_el_verbo():
    """Regresión de un fallo hallado en revisión: PCA puede devolver -v en vez de v, y la frase decía «crece»
    junto a cargas negativas, lo que invierte la lectura del gráfico. Con signo global invertido debe decir
    «decrece»; la rama de signos mezclados intercambia los lados (y no se toca)."""
    cargas = pd.Series([0.53, 0.52, 0.45, 0.50], index=FEATS)
    directa = pm._interpretar_componente("PC1", cargas, 0.886)
    invertida = pm._interpretar_componente("PC1", -cargas, 0.886)
    assert "crece con" in directa and "decrece" not in directa
    assert "decrece con las cuatro variables a la vez" in invertida and "(-0.53)" in invertida
    parcial = pm._interpretar_componente("PC1", pd.Series([-0.9, -0.4, 0.1, 0.1], index=FEATS), 0.7)
    assert "decrece con estas variables a la vez" in parcial
    mixta = pd.Series([-0.07, -0.18, 0.85, -0.49], index=FEATS)
    assert "opone velocidad media (+0.85) a % de alta demora (-0.49)" in pm._interpretar_componente("PC2", mixta, 0.1)
    assert "opone % de alta demora (+0.49) a velocidad media (-0.85)" in pm._interpretar_componente("PC2", -mixta, 0.1)


def test_interpretacion_opone_velocidad_a_demora_y_es_funcion_de_las_cargas():
    """Velocidad positiva y demora negativa: el eje las opone. Cambiar los signos cambia la frase
    (mutación: si el texto fuera fijo, ambas coincidirían)."""
    cargas = pd.Series([-0.07, -0.18, 0.85, -0.49], index=FEATS)
    texto = pm._interpretar_componente("PC2", cargas, 0.10)
    assert "opone velocidad media (+0.85) a % de alta demora (-0.49)" in texto
    assert "Apenas interviene: distancia media, duración media" in texto
    todas_positivas = pm._interpretar_componente("PC2", cargas.abs(), 0.10)
    assert todas_positivas != texto and "opone" not in todas_positivas


def test_interpretacion_con_pesos_desiguales_y_sin_variable_relevante():
    """Pesos muy distintos entre cargas relevantes se dicen desiguales; sin ninguna relevante no se nombra nada."""
    desiguales = pm._interpretar_componente("PC1", pd.Series([0.9, 0.35, 0.1, 0.1], index=FEATS), 0.7)
    assert "pesos desiguales" in desiguales
    ninguna = pm._interpretar_componente("PC1", pd.Series([0.2, 0.2, 0.2, 0.2], index=FEATS), 0.7)
    assert "ninguna variable pesa" in ninguna


def test_texto_de_varianza_se_calcula_de_la_varianza():
    """El porcentaje acumulado y el perdido salen de las varianzas dadas; con poca varianza se avisa."""
    alto = pm._texto_varianza(np.array([0.6, 0.35]))
    assert "95.0%" in alto and "5.0%" in alto and "apenas pierde" in alto
    bajo = pm._texto_varianza(np.array([0.4, 0.2]))
    assert "60.0%" in bajo and "engañan" in bajo


# --- casos degenerados: la suite y los datos reales pueden traer muy pocos corredores ---------------


@pytest.mark.parametrize("n_corredores", [1, 2, 3])
def test_pocos_corredores_no_revientan(n_corredores):
    """Con 1, 2 o 3 corredores el ajuste devuelve un resultado (nunca una excepción) y el rango de
    silueta respeta 2 <= k <= n-1: con 3 corredores solo k=2; con 1 o 2, ninguno."""
    res = pm._fit_clustering(_datos_corredores(ESPEC[:n_corredores]), 2)
    assert set(res["siluetas"]) <= set(range(2, n_corredores))
    assert len(res["siluetas"]) == max(0, n_corredores - 2)
    if n_corredores == 1:
        assert res["motivo"] and not res["agrupado"]
    else:
        assert res["agrupado"] and res["varianza"] is not None


def test_k_mayor_que_los_corredores_no_revienta_y_lo_dice():
    """Con 3 corredores y k=6, k-means no puede agrupar: antes lanzaba ValueError. Ahora el resultado trae
    el motivo y la evidencia que sí se puede calcular (codo, PCA)."""
    res = pm._fit_clustering(_datos_corredores(ESPEC[:3]), 6)
    assert not res["agrupado"] and "supera" in res["motivo"]
    assert res["cargas"].shape == (4, 2)


def test_filas_identicas_no_revientan_ni_dan_nan():
    """Con todos los corredores idénticos la varianza total es 0: no hay PCA ni silueta, pero no hay excepción
    ni NaN disfrazado de porcentaje."""
    d_ident = pd.DataFrame(
        {
            "origin": [f"O{i}" for i in range(4)],
            "destination": [f"D{i}" for i in range(4)],
            "distance_km": 5.0,
            "travel_time_min": 10.0,
            "average_speed_kmh": 30.0,
            "mobility_level": "Movilidad normal",
        }
    )
    res = pm._fit_clustering(d_ident, 2)
    assert (res["agg"][FEATS].nunique() == 1).all()  # las cuatro variables constantes
    assert res["varianza"] is None and res["cargas"] is None
    assert res["siluetas"] == {}


# --- pantalla -----------------------------------------------------------------------------------------


def _app(d, tmp_path):
    ruta = tmp_path / "d.pkl"
    d.to_pickle(ruta)
    script = f"""
import sys
import pandas as pd
sys.path.insert(0, r'{ROOT}')
from streamlit_app.dashboards import predictive_modeling_dashboard as pm
pm.render_clustering(pd.read_pickle(r'{ruta}'))
"""
    at = AppTest.from_string(script, default_timeout=120)
    at.run()
    return at


def _figuras(at):
    return [json.loads(p.proto.spec) for p in at.get("plotly_chart")]


def test_la_pantalla_rotula_ejes_con_la_varianza_calculada(d, tmp_path):
    """Los títulos de los ejes del plano PCA llevan el porcentaje de varianza del PCA ajustado, y hay
    gráficas de codo, silueta, plano, perfil y tamaño: cinco figuras."""
    at = _app(d, tmp_path)
    assert not at.exception, [e.value for e in at.exception]
    var = pm._fit_clustering(d, 3)["varianza"]
    figuras = _figuras(at)
    assert len(figuras) == 5
    plano = next(f for f in figuras if "PCA" in f["layout"]["title"]["text"])
    assert plano["layout"]["xaxis"]["title"]["text"] == f"PC1 ({var[0]:.1%} de la varianza)"
    assert plano["layout"]["yaxis"]["title"]["text"] == f"PC2 ({var[1]:.1%} de la varianza)"
    assert plano["layout"]["height"] >= 600


def test_la_tabla_incluye_las_cuatro_variables_y_las_cargas(d, tmp_path):
    """La tabla de corredores trae velocidad_media (antes mostraba 3 de las 4 variables del clustering)
    y se muestra la tabla de cargas con sus cuatro variables."""
    at = _app(d, tmp_path)
    tablas = [df.value for df in at.dataframe]
    corredores = next(t for t in tablas if "ruta" in t.columns)
    assert set(FEATS) <= set(corredores.columns)
    cargas = next(t for t in tablas if "PC1" in t.columns)
    assert len(cargas) == 4


def test_la_pantalla_con_pocos_corredores_lo_dice_en_vez_de_fallar(tmp_path):
    """Con 1 corredor y con 3 (k=3 por defecto = n, silueta no definida) la pantalla se pinta sin excepción."""
    uno = _app(_datos_corredores(ESPEC[:1]), tmp_path)
    assert not uno.exception, [e.value for e in uno.exception]
    assert any("No se puede agrupar" in w.value for w in uno.warning)
    tres = _app(_datos_corredores(ESPEC[:3]), tmp_path)
    assert not tres.exception, [e.value for e in tres.exception]
    assert any("no está definida" in c.value for c in tres.caption)
