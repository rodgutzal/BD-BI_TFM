"""Configuración común de pytest."""

import os

# Matplotlib elige por defecto el backend gráfico Tk cuando existe (p. ej. en Windows). Los
# tests de dashboards ejecutan scripts de Streamlit en un hilo (AppTest) y dibujan figuras
# (plot_tree): con Tk eso termina con "Tcl_AsyncDelete: async handler deleted by the wrong
# thread" y el proceso de pytest se cae al cerrar (código de salida 3) aunque todos los tests
# pasen. Los tests nunca necesitan una ventana, así que se fuerza el backend sin interfaz.
os.environ.setdefault("MPLBACKEND", "Agg")


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def artefactos_de_modelado_aislados(tmp_path_factory, monkeypatch):
    """Modelado Predictivo guarda y carga modelos en `models/`: sin esto, cualquier test que entrene escribiría en la
    carpeta del repositorio y uno posterior cargaría ese modelo (o uno real del usuario) en vez de entrenar."""
    try:
        from streamlit_app.dashboards import predictive_modeling_dashboard as pm
    except ImportError:  # sin streamlit instalado no hay pantalla que aislar
        return None
    carpeta = tmp_path_factory.mktemp("modelos")
    monkeypatch.setattr(pm, "DIR_ARTEFACTOS", carpeta)
    pm._leer_artefacto.clear()
    pm._arbol_en_cache.clear()  # se indexa por contenido: un test que sustituya el dibujo recibiría el de otro
    return carpeta


@pytest.fixture(scope="session")
def carpeta_sin_coste(tmp_path_factory):
    """Una carpeta vacía para toda la sesión: nadie escribe en ella, así que no hace falta una por test."""
    return tmp_path_factory.mktemp("sin_coste")


@pytest.fixture(autouse=True)
def coste_por_zona_aislado(carpeta_sin_coste, monkeypatch):
    """El coste por zona es un archivo local que cada usuario puede tener o no en `data/ml/`: sin esto, los tests de la
    pantalla y de la API darían un resultado distinto en la máquina que lo tiene. Quien quiera probar CON artefacto pide
    `con_y_sin_coste`."""
    try:
        from src import coste_zona
    except ImportError:  # que un fallo de importación lo digan los tests que lo usan, no el setup de toda la suite
        return
    monkeypatch.setattr(coste_zona, "DIRECTORIO", carpeta_sin_coste)


@pytest.fixture(params=[False, True], ids=["sin_coste", "con_coste"])
def con_y_sin_coste(request, tmp_path, monkeypatch, coste_por_zona_aislado):
    """Los dos estados en que puede estar la pantalla en la máquina de un usuario. Devuelve None sin artefacto y el
    manifiesto con él; los índices son SINTÉTICOS (ninguna cifra de la NSO puede entrar en el repositorio)."""
    if not request.param:
        return None
    from src import coste_zona
    from src.locations import LOCATIONS

    directorio = tmp_path / "con_coste"
    filas = {zona: (zona, 60.0 + 17 * i) for i, zona in enumerate(LOCATIONS)}
    manifiesto = coste_zona.write_coste(directorio, filas, {"anio": 2041, "sin_valor": {}})
    monkeypatch.setattr(coste_zona, "DIRECTORIO", directorio)
    return manifiesto


@pytest.fixture(scope="session")
def datos_ml_con_brecha(tmp_path_factory):
    """Una copia de `data/ml/` con una brecha de oferta SINTÉTICA (solo food_drink y business), para probar el comportamiento
    de la capa opcional de brecha. La tabla versionada ya NO publica brecha (docs/DATOS_Y_LICENCIAS.md): estos valores no son
    reales ni salen de ningún modelo; solo ejercitan la pantalla y la vista."""
    import sys
    from pathlib import Path

    import numpy as np

    raiz = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(raiz))
    from src.ml import panorama

    tabla = panorama.read_panorama(raiz / "data" / "ml")
    counts = panorama.read_counts(raiz / "data" / "ml")
    rng = np.random.default_rng(0)
    for clave in ("food_drink", "business"):
        filas = tabla["perfil"] == clave
        n = int(filas.sum())
        brecha = rng.normal(0, 1, n)
        tabla.loc[filas, "esperado"] = rng.uniform(1, 20, n)
        tabla.loc[filas, "brecha_relativa"] = brecha
        tabla.loc[filas, "brecha_p10"] = brecha - 0.3
        tabla.loc[filas, "brecha_p90"] = brecha + 0.3
        tabla.loc[filas, "modelo_brecha"] = "boosting"
    destino = tmp_path_factory.mktemp("ml_con_brecha")
    manifiesto = {
        "procedencia": {"commit": "sintetico"},
        "parametros": {"con_brecha": True},
        "brecha": {c: {"ganador": None, "modelo_brecha": "boosting"} for c in ("food_drink", "business")},
        "advertencia": "BRECHA SINTÉTICA DE PRUEBA",
    }
    panorama.write_outputs(destino, tabla.set_index("cell_id"), counts, manifiesto)
    return destino
