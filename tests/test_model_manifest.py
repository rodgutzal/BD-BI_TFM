"""Tests de los artefactos de modelo con manifiesto (src/model_manifest.py): procedencia y verificación, los dos
entrenadores que escriben `.pkl`, que ningún modelo llegue a git, y la pantalla que carga de disco sin fuga.

Todos los datos son sintéticos.
"""

import base64
import hashlib
import json
import os
import pickle
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import plotly.io as pio
import pytest

pytest.importorskip("streamlit")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402
from sklearn.ensemble import RandomForestClassifier  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

import train_ensemble_models  # noqa: E402
import train_models  # noqa: E402
from src import model_manifest as mm  # noqa: E402
from src.database import RouteDatabase  # noqa: E402
from src.models.travel_time_model import TravelTimePredictor  # noqa: E402
from streamlit_app.dashboards import analyst_dashboard as ad  # noqa: E402
from streamlit_app.dashboards import predictive_modeling_dashboard as pm  # noqa: E402
from tests.test_predictive_modeling_dashboard import _datos  # noqa: E402

APP = f"""
import sys
sys.path.insert(0, r'{ROOT}')
from streamlit_app.dashboards import predictive_modeling_dashboard as pm
pm.render()
"""
PATRONES_IGNORADOS = [
    "models/*.pkl",
    "models/*.manifest.json",
    "src/models/trained/*.pkl",
    "src/models/trained/*.manifest.json",
    "models/*.tmp",
    "src/models/trained/*.tmp",
]


# ---------------------------------------------------------------------------
# El manifiesto y su verificación
# ---------------------------------------------------------------------------


@pytest.fixture
def artefacto(tmp_path):
    """Un artefacto cualquiera recién guardado."""
    ruta = tmp_path / "m.pkl"
    _escribir(ruta)
    return ruta


def _escribir(ruta, objeto=b"contenido del modelo", n=30, **opciones):
    return mm.guardar_artefacto(ruta, objeto, mm.resumen_datos(_datos(n=n, filas_sin_clima=())), **opciones)


def _retocar(ruta, cambio):
    """Reescribe el archivo con el manifiesto EMBEBIDO cambiado y la longitud recalculada."""
    manifiesto, objeto = mm.leer_manifiesto(ruta), mm.cargar_artefacto(ruta)
    cambio(manifiesto)
    _montar(ruta, pickle.dumps(manifiesto) + pickle.dumps(objeto))


def _montar(ruta, cuerpo):
    """Un archivo con la cabecera CORRECTA (longitud y sha256) para `cuerpo`, sea lo que sea."""
    total = len(mm.MAGIA) + 8 + 32 + len(cuerpo)
    ruta.write_bytes(mm.MAGIA + total.to_bytes(8, "big") + hashlib.sha256(cuerpo).digest() + cuerpo)


def _alterar(ruta, antes, despues):
    """Cambia bytes sin cambiar la longitud: el archivo sigue deserializando."""
    original = ruta.read_bytes()
    assert len(antes) == len(despues) and original.count(antes) == 1
    ruta.write_bytes(original.replace(antes, despues))
    pickle.loads(original.replace(antes, despues)[len(mm.MAGIA) + 40 :])


def test_el_manifiesto_lleva_procedencia_y_datos_y_ninguna_metrica(artefacto):
    """Los campos son exactamente los acordados: una métrica de más (un RMSE en minutos) sería una cifra derivada de
    los datos dentro del modelo o en la copia que lo acompaña."""
    dentro = mm.leer_manifiesto(artefacto)
    copia = json.loads(mm.ruta_manifiesto(artefacto).read_text(encoding="utf-8"))
    assert mm.ruta_manifiesto(artefacto).name == "m.pkl.manifest.json"
    assert set(dentro) == {"formato", "procedencia", "datos"}
    assert set(copia) == set(dentro) | {"archivo"} and {k: copia[k] for k in dentro} == dentro
    assert set(copia["archivo"]) == {"nombre", "bytes", "sha256_contenido"}
    assert (
        copia["archivo"]["sha256_contenido"] == hashlib.sha256(artefacto.read_bytes()[len(mm.MAGIA) + 40 :]).hexdigest()
    )
    assert copia["archivo"]["bytes"] == artefacto.stat().st_size
    assert set(dentro["procedencia"]) == {"commit", "ejecutado_utc", "python", "versiones"}
    assert set(dentro["procedencia"]["versiones"]) == {"numpy", "pandas", "scikit-learn"}  # xgboost solo si se usó
    assert set(dentro["datos"]) == {"filas", "timestamp_min", "timestamp_max", "filas_por_fuente"}
    assert dentro["datos"]["filas"] == 30 and dentro["datos"]["filas_por_fuente"] == {"ors": 20, "tomtom": 10}
    assert pd.Timestamp(dentro["datos"]["timestamp_max"]) == _datos(n=30)["timestamp"].max()
    assert mm.verificar_artefacto(artefacto) == [] == mm.anotar(artefacto)
    assert mm.cargar_artefacto(artefacto) == b"contenido del modelo"


def test_sin_artefacto_no_es_lo_mismo_que_artefacto_roto(tmp_path, artefacto):
    """«Nunca se entrenó» y «hay algo y está mal» se distinguen: una copia huérfana cuenta como artefacto roto."""
    assert not mm.existe_artefacto(tmp_path / "nada.pkl")
    assert "no hay artefacto" in mm.verificar_artefacto(tmp_path / "nada.pkl")[0]
    artefacto.unlink()
    assert mm.existe_artefacto(artefacto)
    assert any("falta el archivo" in p for p in mm.verificar_artefacto(artefacto))


@pytest.mark.parametrize(
    "estropear, esperado",
    [
        (lambda r: r.write_bytes(r.read_bytes()[:-5]), "incompleto"),
        (lambda r: r.write_bytes(r.read_bytes()[:14]), "incompleto"),
        (lambda r: r.write_bytes(r.read_bytes()[:4]), "manifiesto dentro"),
        (lambda r: r.write_bytes(pickle.dumps({"model": None})), "manifiesto dentro"),
        (lambda r: _montar(r, b"x" * 11), "no se pudo leer"),
        (lambda r: _alterar(r, b"del modelo", b"del MODELO"), "sha256"),
        (lambda r: _alterar(r, b"timestamp_max", b"timestamp_maX"), "sha256"),
        (lambda r: _retocar(r, lambda m: m.update(formato=99)), "formato"),
        (lambda r: _retocar(r, lambda m: m["procedencia"]["versiones"].update({"scikit-learn": "0.1"})), "0.1"),
        (lambda r: _retocar(r, lambda m: m.pop("datos")), "no se pudo leer"),
    ],
    ids=[
        "truncado",
        "truncado-en-la-cabecera",
        "truncado-en-la-marca",
        "pickle-suelto",
        "cabecera-rota",
        "modelo-alterado",
        "manifiesto-alterado",
        "formato",
        "version-sklearn",
        "sin-datos",
    ],
)
def test_cada_defecto_del_artefacto_se_nombra(artefacto, estropear, esperado):
    """Cada forma de estar mal devuelve un problema que dice cuál es, y nunca una excepción: un archivo a medias tiene
    que acabar en un mensaje."""
    estropear(artefacto)
    problemas = mm.verificar_artefacto(artefacto)
    assert problemas and any(esperado in p for p in problemas), problemas


def test_un_archivo_alterado_no_se_deserializa(artefacto, monkeypatch):
    """El sha256 de la cabecera se comprueba antes de tocar ningún pickle."""
    _alterar(artefacto, b"del modelo", b"del MODELO")
    cargas = []
    monkeypatch.setattr(mm.pickle, "load", lambda *a: cargas.append(a))
    assert [c for c, _ in mm.diagnosticar(artefacto)] == ["contenido"] and cargas == []


def _copia_de_otro_guardado(ruta):
    copia = mm.ruta_manifiesto(ruta).read_bytes()
    _escribir(ruta, b"contenido del MODELO")  # misma longitud: solo el sha256 distingue una copia de la otra
    assert json.loads(copia)["archivo"]["bytes"] == ruta.stat().st_size
    mm.ruta_manifiesto(ruta).write_bytes(copia)


@pytest.mark.parametrize(
    "estropear, nota",
    [
        (lambda r: mm.ruta_manifiesto(r).unlink(), "copia_ausente"),
        (lambda r: mm.ruta_manifiesto(r).write_text("{", encoding="utf-8"), "copia_rancia"),
        (_copia_de_otro_guardado, "copia_rancia"),
    ],
    ids=["ausente", "ilegible", "de-otro-guardado"],
)
def test_una_copia_que_no_cuadra_es_una_nota_y_no_invalida_el_modelo(artefacto, estropear, nota):
    """Manda lo que va dentro del artefacto: la copia de al lado es para personas."""
    estropear(artefacto)
    assert mm.verificar_artefacto(artefacto) == []
    assert [codigo for codigo, _ in mm.anotar(artefacto)] == [nota]


@pytest.mark.parametrize("libreria", ["numpy", "pandas", "scikit-learn"])
def test_otra_version_de_cualquiera_de_las_tres_librerias_rechaza_el_artefacto(artefacto, libreria):
    """Vale para todos los artefactos, también los ensembles (sin esquema): los tres ponen objetos dentro del pickle."""
    _retocar(artefacto, lambda m: m["procedencia"]["versiones"].update({libreria: "0.0.1"}))
    (problema,) = mm.verificar_artefacto(artefacto)
    assert f"{libreria} 0.0.1" in problema


@pytest.mark.parametrize("cual", [1, 2], ids=["el-del-artefacto", "el-de-la-copia"])
def test_un_corte_en_cualquiera_de_los_renombrados_deja_un_modelo_utilizable(artefacto, monkeypatch, cual):
    """Regresión de QA: con el manifiesto renombrado antes que el `.pkl`, un corte entre los dos (en Windows basta otro
    lector abierto) dejaba una pareja que no casaba y se perdían el modelo anterior y el nuevo."""
    reemplazar, llamadas = os.replace, []

    def cortar(origen, destino):
        llamadas.append(destino)
        if len(llamadas) == cual:
            raise OSError("interrumpido")
        reemplazar(origen, destino)

    monkeypatch.setattr(mm.os, "replace", cortar)
    try:
        _escribir(artefacto, b"modelo nuevo", n=40)
    except OSError:
        pass
    assert len(llamadas) == cual
    assert mm.verificar_artefacto(artefacto) == []
    esperado = (b"contenido del modelo", 30) if cual == 1 else (b"modelo nuevo", 40)
    assert (mm.cargar_artefacto(artefacto), mm.leer_manifiesto(artefacto)["datos"]["filas"]) == esperado
    assert [c for c, _ in mm.anotar(artefacto)] == ([] if cual == 1 else ["copia_rancia"])
    assert not list(artefacto.parent.glob("*.tmp"))


def test_la_longitud_se_compara_con_el_archivo_abierto_y_no_con_la_ruta(artefacto, monkeypatch):
    """Regresión de QA: en Linux otro guardado puede renombrar encima entre la apertura y el `stat`, y un modelo entero
    se rechazaba como incompleto. En Windows ese renombrado no puede ocurrir, así que se inyecta el desajuste: mirar la
    ruta da otro tamaño que mirar el descriptor."""
    real = os.stat

    def otro_archivo_en_la_ruta(ruta, *args, **kwargs):
        estado = real(ruta, *args, **kwargs)
        if str(ruta) != str(artefacto):
            return estado
        campos = list(estado)
        campos[6] += 100  # st_size
        return os.stat_result(campos)

    monkeypatch.setattr(os, "stat", otro_archivo_en_la_ruta)
    assert artefacto.stat().st_size != len(artefacto.read_bytes())  # la inyección alcanza a quien mire la ruta
    assert mm.diagnosticar(artefacto) == [] == mm.anotar(artefacto)


@pytest.mark.parametrize("con_manifiesto", [True, False], ids=["con-manifiesto", "pickle-corriente"])
def test_el_contenido_entero_va_a_disco_antes_de_renombrar(tmp_path, monkeypatch, con_manifiesto):
    """Regresión de QA: sin `flush` y `fsync`, un corte de corriente tras el renombrado podía dejar un archivo vacío en
    lugar del modelo anterior. Al sincronizar, el temporal ya tiene byte a byte lo que acabará publicado."""
    ruta = tmp_path / "m.pkl"
    pasos, sincronizar, reemplazar = [], os.fsync, os.replace

    def fsync(descriptor):
        (temporal,) = tmp_path.glob("m.pkl.*.tmp")
        pasos.append(("fsync", temporal.read_bytes()))
        sincronizar(descriptor)

    def replace(origen, destino):
        if Path(destino) == ruta:
            pasos.append(("replace", Path(origen).read_bytes()))
        reemplazar(origen, destino)

    monkeypatch.setattr(mm.os, "fsync", fsync)
    monkeypatch.setattr(mm.os, "replace", replace)
    if con_manifiesto:
        _escribir(ruta)
    else:
        mm.guardar_artefacto(ruta, b"contenido del modelo")
    assert [paso for paso, _ in pasos] == ["fsync", "replace"]
    assert pasos[0][1] == pasos[1][1] == ruta.read_bytes()


@pytest.mark.parametrize(
    "instalado, codigo",
    [("2.0.0", None), ("9.9.9", "version"), (None, "falta_libreria")],
    ids=["la-misma", "otra", "sin-xgboost"],
)
def test_un_artefacto_con_xgboost_exige_el_mismo_xgboost(tmp_path, monkeypatch, instalado, codigo):
    """La imagen Docker no lleva xgboost: un ensemble entrenado con él en el host se daba por disponible allí y no se
    podía cargar."""
    ruta = tmp_path / "m.pkl"
    monkeypatch.setitem(sys.modules, "xgboost", SimpleNamespace(__version__="2.0.0"))
    _escribir(ruta, usa_xgboost=True)
    # None en sys.modules hace que `import xgboost` falle como si no estuviera instalado
    monkeypatch.setitem(sys.modules, "xgboost", instalado and SimpleNamespace(__version__=instalado))
    problemas = mm.diagnosticar(ruta)
    assert [c for c, _ in problemas] == ([codigo] if codigo else [])
    for c, valores in problemas:
        assert "xgboost 2.0.0" in mm.PROBLEMAS[c].format(**valores)
        assert "xgboost 2.0.0" in ad._PROBLEMS[c].format(**valores)


# ---------------------------------------------------------------------------
# Los dos entrenadores que escriben .pkl
# ---------------------------------------------------------------------------


def _base(tmp_path, n=120):
    inicio = datetime(2026, 9, 1, tzinfo=timezone.utc)
    ruta = tmp_path / "data" / "mobility.db"
    ruta.parent.mkdir()
    RouteDatabase(tmp_path / "t.csv", ruta).save_records_to_sqlite(
        [
            {
                "timestamp": (inicio + timedelta(hours=i)).isoformat(),
                "origin": "Msida",
                "destination": "Gzira",
                "data_source": "tomtom" if i % 3 == 0 else "ors",
                "travel_time_min": 10.0 + (i % 7),
                "no_traffic_time_min": 9.0,
                "distance_km": 3.0,
                "origin_temperature": 20.0 + (i % 5),
                "origin_humidity": 50.0,
            }
            for i in range(n)
        ]
    )
    return ruta


def _comprobar(ruta_pkl):
    assert mm.verificar_artefacto(ruta_pkl) == [] == mm.anotar(ruta_pkl)
    datos = mm.leer_manifiesto(ruta_pkl)["datos"]
    assert datos["filas"] == 120 and datos["filas_por_fuente"] == {"ors": 80, "tomtom": 40}


def test_train_ensemble_models_escribe_el_manifiesto(tmp_path, monkeypatch):
    """El entrenador del ensemble deja cada `.pkl` con un manifiesto que describe sus filas, y la API lo sigue
    pudiendo cargar."""
    _base(tmp_path)
    monkeypatch.setattr(train_ensemble_models, "ROOT_DIR", tmp_path)
    train_ensemble_models.train_all_routes()
    _comprobar(tmp_path / "models" / "Msida_Gzira_ensemble.pkl")
    cargado = train_ensemble_models.EnsemblePredictor("Msida_Gzira", tmp_path / "models")
    assert cargado.load()["status"] == "loaded" and cargado.is_trained


def test_train_models_escribe_el_manifiesto(tmp_path, monkeypatch):
    """El entrenador del modelo simple por ruta, igual."""
    monkeypatch.setattr(train_models, "DB_PATH", _base(tmp_path))
    monkeypatch.setattr(train_models, "MODELS_DIR", tmp_path / "trained")
    assert train_models.main() == 0
    ruta = tmp_path / "trained" / "Msida_Gzira_model.pkl"
    _comprobar(ruta)
    assert TravelTimePredictor(ruta).load(ruta)


@pytest.mark.parametrize("familia", ["ensemble", "simple"])
def test_los_entrenadores_no_escriben_encima_del_modelo_anterior(tmp_path, monkeypatch, familia):
    """Abrían el `.pkl` vivo y volcaban encima: un corte a medias dejaba el único modelo truncado."""
    if familia == "ensemble":
        predictor = train_ensemble_models.EnsemblePredictor("Msida_Gzira", tmp_path)
        ruta = tmp_path / "Msida_Gzira_ensemble.pkl"
        guardar = predictor.save
    else:
        ruta = tmp_path / "m.pkl"
        predictor = TravelTimePredictor(ruta)
        predictor.is_trained = True
        guardar = lambda: predictor.save(ruta)  # noqa: E731
    ruta.write_bytes(b"el modelo de antes")

    def a_medias(objeto, archivo, *_):
        archivo.write(b"trozo")
        raise OSError("disco lleno")

    monkeypatch.setattr(mm.pickle, "dump", a_medias)
    resultado = guardar()
    assert resultado is False or "error" in resultado
    assert ruta.read_bytes() == b"el modelo de antes" and list(tmp_path.glob("*.tmp")) == []


# ---------------------------------------------------------------------------
# Nada de esto llega a git ni a la imagen
# ---------------------------------------------------------------------------


def _git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


def _es_de_modelo(nombre: str) -> bool:
    """El modelo, la copia de su manifiesto y los temporales de ambos: todo lo que lleva `.pkl` como extensión."""
    return re.search(r"\.pkl(\.|$)", nombre) is not None


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="sin repositorio git")
def test_ningun_modelo_ni_su_manifiesto_esta_versionado():
    """El repositorio es público y un modelo entrenado sobre las mediciones es un derivado que no se puede publicar."""
    versionados = _git("ls-files").stdout.splitlines()
    assert versionados
    assert [f for f in versionados if _es_de_modelo(f)] == []
    # el filtro tiene que ver las cuatro formas: con solo mirar la terminación, un temporal versionado pasaba
    for sufijo in ("", mm.SUFIJO, ".0a1b.tmp", mm.SUFIJO + ".0a1b.tmp"):
        assert _es_de_modelo("models/m.pkl" + sufijo), sufijo


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="sin repositorio git")
@pytest.mark.parametrize(
    "ruta",
    [
        f"{carpeta}/{nombre}{sufijo}"
        for carpeta, nombre in [
            ("models", "Msida_Gzira_ensemble.pkl"),
            ("models", pm.ARTEFACTOS["clf"]),
            ("models", pm.ARTEFACTOS["reg"]),
            ("src/models/trained", "Msida_Gzira_model.pkl"),
        ]
        for sufijo in ("", mm.SUFIJO, ".0a1b.tmp", mm.SUFIJO + ".0a1b.tmp")
    ],
)
def test_git_ignora_cada_artefacto_y_su_manifiesto(ruta):
    """Un `.json` dentro de models/ no estaba ignorado: un `git add` de la carpeta lo habría publicado."""
    assert _git("check-ignore", "--no-index", "-q", ruta).returncode == 0, ruta


def test_dockerignore_deja_fuera_de_la_imagen_modelos_y_manifiestos():
    """`COPY . .` hornearía en la imagen cualquier archivo de modelo que no esté excluido."""
    lineas = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert set(PATRONES_IGNORADOS) <= set(lineas)


# ---------------------------------------------------------------------------
# Modelado Predictivo: cargar de disco sin fuga
# ---------------------------------------------------------------------------


def _ingenieria(n):
    return pm._engineer_features(_datos(n=n, filas_sin_clima=()))


def _guardar(clave, d):
    """Entrena con `d` y guarda el modelo en la carpeta aislada de la prueba."""
    ajustar = pm._fit_classification if clave == "clf" else pm._fit_regression
    res = ajustar(d)
    assert pm._guardar_modelo(clave, res)
    return res


def _cargar(clave):
    ruta = pm._ruta_artefacto(clave)
    artefacto, manifiesto, problemas = pm._leer_artefacto(
        str(ruta), clave, mm.huella_archivos(ruta), pm._esquema(clave)
    )
    assert problemas == []
    return artefacto, manifiesto


@pytest.mark.parametrize("clave", ["clf", "reg"])
def test_un_modelo_cargado_no_evalua_ninguna_fila_de_entrenamiento(clave, monkeypatch):
    """La base crece y el corte 80/20 de hoy avanza sobre filas con las que el modelo guardado se entrenó: evaluarlo
    así sería fuga. Las filas que llegan a la evaluación son todas, y solo, las posteriores a su `timestamp_max`."""
    _guardar(clave, _ingenieria(240))
    artefacto, manifiesto = _cargar(clave)
    hasta = pd.Timestamp(manifiesto["datos"]["timestamp_max"])
    hoy = _ingenieria(600)  # la misma historia con 360 filas más: su 80 % llega muy dentro de lo nuevo
    vistas = []
    original = pm._matriz_del_modelo
    monkeypatch.setattr(pm, "_matriz_del_modelo", lambda d, a: vistas.append(d) or original(d, a))

    res, motivo = pm._evaluar_guardado(clave, artefacto, manifiesto, hoy)

    assert motivo == ""
    entrenamiento = hoy.sort_values("timestamp").iloc[: manifiesto["datos"]["filas"]]
    assert entrenamiento["timestamp"].max() == hasta
    assert (vistas[0]["timestamp"] > hasta).all()
    assert not set(vistas[0]["timestamp"]) & set(entrenamiento["timestamp"])
    assert res["n_test"] == len(res["y_test"]) == int((hoy["timestamp"] > hasta).sum()) == 408


def test_recien_guardado_el_modelo_de_disco_da_lo_mismo_que_en_memoria():
    """Con los mismos datos, lo posterior al entrenamiento es el 20 % de prueba: la codificación y el escalado
    reconstruidos desde el artefacto deben dar exactamente las mismas predicciones."""
    d = _ingenieria(240)
    for clave, campos in (("clf", ("y_test", "prob_rf", "prob_logit")), ("reg", ("y_test", "pred_lm", "pred_gbr"))):
        en_memoria = _guardar(clave, d)
        de_disco, _ = pm._evaluar_guardado(clave, *_cargar(clave), d)
        for campo in campos:
            np.testing.assert_allclose(de_disco[campo], en_memoria[campo], err_msg=f"{clave}.{campo}")


def test_la_codificacion_no_depende_de_que_niveles_haya_en_las_filas_evaluadas():
    """Evaluando un solo corredor, `drop_first` quitaría su columna y lo convertiría en el de referencia."""
    _guardar("reg", _ingenieria(240))
    artefacto, _ = _cargar("reg")
    d = _ingenieria(240)
    solo_valletta = d[d["origin"] == "Valletta"]
    assert (pm._matriz_del_modelo(solo_valletta, artefacto)["origin_Valletta"]).all()


def test_un_nivel_que_el_modelo_no_vio_queda_fuera_de_la_evaluacion():
    """Un corredor nuevo se codificaría en silencio como el de referencia: se excluye y se cuenta."""
    _guardar("reg", _ingenieria(240))
    hoy = _ingenieria(400)
    hoy.loc[390:, "origin"] = "Mdina"
    res, _ = pm._evaluar_guardado("reg", *_cargar("reg"), hoy)
    assert res["sin_nivel"] == 10 and res["n_test"] == int(len(hoy) - res["sin_nivel"] - res["n_train"])


def test_sin_un_ciclo_diario_posterior_no_hay_metricas():
    """Con pocas horas posteriores se dice por qué, en vez de enseñar un número que no significa nada."""
    _guardar("reg", _ingenieria(240))
    artefacto, manifiesto = _cargar("reg")
    ultimo = pd.Timestamp(manifiesto["datos"]["timestamp_max"])
    d = _ingenieria(400)
    pocas = d[d["timestamp"] < ultimo + pd.Timedelta(hours=pm.MIN_HORAS_EVALUACION)]
    res, motivo = pm._evaluar_guardado("reg", artefacto, manifiesto, pocas)
    assert res is None and "reentrena" in motivo
    justo = d[d["timestamp"] <= ultimo + pd.Timedelta(hours=pm.MIN_HORAS_EVALUACION)]
    assert pm._evaluar_guardado("reg", artefacto, manifiesto, justo)[0] is not None


@pytest.fixture
def pantalla(monkeypatch):
    """La pantalla con datos sintéticos que se pueden hacer crecer (`datos["n"]`) y un registro de ajustes."""
    datos = {"n": 240}
    ajustes = []
    monkeypatch.setattr(pm, "load_modeling_data", lambda: _datos(n=datos["n"], filas_sin_clima=()))
    for nombre in ("_fit_classification", "_fit_regression"):
        original = getattr(pm, nombre)
        original.clear()

        def envoltorio(d, _nombre=nombre, _original=original):
            ajustes.append(_nombre)
            return _original(d)

        envoltorio.clear = original.clear
        monkeypatch.setattr(pm, nombre, envoltorio)
    return datos, ajustes


def _abrir():
    at = AppTest.from_string(APP, default_timeout=300)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _infos(at):
    return " ".join(i.value for i in at.info)


def test_al_volver_a_entrar_se_carga_de_disco_sin_reentrenar(pantalla):
    """El punto del paso: tras un reinicio (sesión y caché vacías) el modelo se muestra sin entrenar, diciendo que
    viene de disco y de cuándo es, y con la evaluación limitada a lo posterior."""
    datos, ajustes = pantalla
    at = _abrir()
    at.button(key="pm_btn_reg").click().run()
    assert ajustes == ["_fit_regression"] and "Entrenado en esta sesión y guardado" in _infos(at)
    assert pm._ruta_artefacto("reg").exists() and mm.verificar_artefacto(pm._ruta_artefacto("reg")) == []

    st.cache_resource.clear()
    datos["n"] = 600
    ajustes.clear()
    at = _abrir()
    assert ajustes == []
    assert "cargado de disco" in _infos(at) and "solo se evalúa con mediciones posteriores" in _infos(at)
    fecha = mm.leer_manifiesto(pm._ruta_artefacto("reg"))["datos"]["timestamp_max"]
    assert pm._fecha(fecha) in _infos(at)
    assert any("RMSE" in m.value for m in at.markdown)


def test_la_clasificacion_de_disco_no_dice_que_el_test_es_el_20_por_ciento(pantalla):
    """Con la base crecida el test ya no es «el 20 % más reciente»: el texto lo dice como es."""
    datos, _ = pantalla
    _abrir().button(key="pm_btn_clf").click().run()
    datos["n"] = 600
    at = _abrir()
    textos = " ".join(c.value for c in at.caption)
    assert "las posteriores a las de entrenamiento" in textos and "20% más reciente" not in textos
    assert "las posteriores" in _infos(at)


def _textos_de_particion(at):
    particiones = [i.value for i in at.info if "Partición cronológica" in i.value]
    return particiones, [c.value for c in at.caption if "Hay dos AUC" in c.value]


@pytest.mark.parametrize("primera, segunda", [("clf", "reg"), ("reg", "clf")])
def test_entrenar_la_otra_seccion_no_cambia_el_texto_de_la_primera(pantalla, primera, segunda):
    """Regresión de revisión visual: al entrenar una sección, el aviso de partición de la otra pasaba de «las más
    recientes» a «las posteriores», con las mismas cifras, y parecía otra partición. Tampoco cambia en otra sesión."""
    at = _abrir()
    at.button(key=f"pm_btn_{primera}").click().run()
    antes, auc_antes = _textos_de_particion(at)
    at.button(key=f"pm_btn_{segunda}").click().run()
    for despues, auc_despues in (_textos_de_particion(at), _textos_de_particion(_abrir())):
        assert len(antes) == 1 and antes[0] in despues
        assert auc_antes == (auc_despues if primera == "clf" else [])


def test_el_boton_reentrena_y_rehace_el_artefacto(pantalla):
    """Cargar de disco no impide rehacerlo: el botón entrena con los datos de hoy y sustituye el manifiesto."""
    datos, ajustes = pantalla
    _abrir().button(key="pm_btn_reg").click().run()
    antes = mm.leer_manifiesto(pm._ruta_artefacto("reg"))["datos"]["filas"]
    datos["n"] = 600
    ajustes.clear()
    at = _abrir()
    at.button(key="pm_retrain_reg").click().run()
    assert not at.exception and ajustes == ["_fit_regression"]
    assert mm.leer_manifiesto(pm._ruta_artefacto("reg"))["datos"]["filas"] > antes


def _nubes(at):
    """Figuras del gráfico real vs. predicho que la pantalla manda dibujar."""
    figuras = [json.loads(g.proto.spec) for g in at.get("plotly_chart")]
    return [f for f in figuras if f["layout"].get("title", {}).get("text") == "Gradient Boosting: real vs. predicho"]


def _valores(valores):
    """Plotly serializa los arrays de numpy en binario (`bdata`), no como lista."""
    if isinstance(valores, dict):
        return np.frombuffer(base64.b64decode(valores["bdata"]), dtype=valores["dtype"])
    return np.asarray(valores)


def test_la_nube_de_puntos_no_se_dibuja_hasta_que_se_pide(pantalla):
    """Regresión de revisión visual: con el modelo en disco, cada apertura dibujaba un punto SVG por fila del test en
    una pestaña oculta y el navegador se congelaba. Apagado no se manda ninguno y se dice por qué; encendido van
    todos, no una muestra."""
    datos, _ = pantalla
    _guardar("reg", _ingenieria(240))
    datos["n"] = 600
    at = _abrir()
    control = at.toggle(key="pm_reg_nube")
    assert _nubes(at) == [] and control.value is False
    textos = [c.value for c in at.caption]
    # el conteo va en el pie, que envuelve: en el rótulo se recortaba a 1100 px y menos
    assert any("408 puntos" in t and "no se dibuja al abrir" in t for t in textos)
    assert control.label == "Dibujar la nube"
    assert not any("Cada punto es una medición" in t for t in textos)  # no describe un gráfico que no está
    assert any("Qué mide" in t and "error cuadrático" in t for t in textos)  # las importancias siguen
    control.set_value(True).run()
    assert not at.exception
    (figura,) = _nubes(at)
    (puntos,) = [t for t in figura["data"] if t["mode"] == "markers"]
    assert len(_valores(puntos["x"])) == len(_valores(puntos["y"])) == 408
    textos = [c.value for c in at.caption]
    assert any("Cada punto es una medición" in t for t in textos)
    assert not any("no se dibuja al abrir" in t for t in textos)


def test_la_nube_dibuja_lo_que_dicen_su_pie_y_sus_ejes(pantalla):
    """Regresión del QA: con los ejes intercambiados o sin la diagonal, el pie («la línea roja discontinua es la
    predicción perfecta») y los rótulos Real/Predicho describirían otro gráfico sin que nada fallara. El tema oscuro
    se fija porque es el de los demás gráficos de la sección."""
    datos, _ = pantalla
    _guardar("reg", _ingenieria(240))
    datos["n"] = 600
    at = _abrir()
    at.toggle(key="pm_reg_nube").set_value(True).run()
    assert not at.exception
    res, _ = pm._evaluar_guardado("reg", *_cargar("reg"), _ingenieria(600))
    (figura,) = _nubes(at)
    trazas = {t["mode"]: t for t in figura["data"]}
    np.testing.assert_allclose(_valores(trazas["markers"]["x"]), res["y_test"])
    np.testing.assert_allclose(_valores(trazas["markers"]["y"]), res["pred_gbr"])
    assert figura["layout"]["xaxis"]["title"]["text"].startswith("Real")
    assert figura["layout"]["yaxis"]["title"]["text"].startswith("Predicho")
    ideal = trazas["lines"]
    assert ideal["line"] == {"color": "red", "dash": "dash"}
    extremos = [min(res["y_test"]), max(res["y_test"])]
    np.testing.assert_allclose(_valores(ideal["x"]), extremos)
    np.testing.assert_allclose(_valores(ideal["y"]), extremos)
    oscuro = pio.templates["plotly_dark"].layout.paper_bgcolor
    assert figura["layout"]["template"]["layout"]["paper_bgcolor"] == oscuro


def test_solo_el_espacio_tras_el_icono_se_vuelve_duro():
    """Endurecer todos los espacios impediría que el rótulo citado envolviera y lo desbordaría de la columna."""
    assert pm._en_prosa("▶ Entrenar: Regresión lineal") == "▶\u00a0Entrenar: Regresión lineal"


def test_si_no_hay_filas_posteriores_suficientes_la_pantalla_lo_dice_y_ofrece_reentrenar(pantalla):
    """Sin evaluación posible no aparecen métricas; sí el motivo y el botón."""
    pm._guardar_modelo("reg", pm._fit_regression(_ingenieria(600)))  # entrenado «más allá» de lo que hay hoy
    at = _abrir()
    assert any("No se muestran métricas" in w.value for w in at.warning)
    assert not any("RMSE: `" in m.value for m in at.markdown)
    assert "pm_retrain_reg" in {b.key for b in at.button}


def test_un_artefacto_truncado_no_se_usa_y_se_dice(pantalla):
    """Un archivo a medias no se deserializa, y el fallo no pasa por «no hay modelo»."""
    _, ajustes = pantalla
    _guardar("reg", _ingenieria(240))
    ruta = pm._ruta_artefacto("reg")
    ruta.write_bytes(ruta.read_bytes()[:-100])
    ajustes.clear()
    at = _abrir()
    assert any("no se usa" in e.value and "incompleto" in e.value for e in at.error)
    assert ajustes == [] and "pm_btn_reg" in {b.key for b in at.button}


def test_un_modelo_que_no_deserializa_acaba_en_mensaje(pantalla):
    """La cabecera puede cuadrar y el pickle del modelo no cargar: se dice en vez de lanzar."""
    ruta = pm._ruta_artefacto("reg")
    _guardar("reg", _ingenieria(240))
    _montar(ruta, pickle.dumps(mm.leer_manifiesto(ruta)) + b"no es un pickle")
    at = _abrir()
    assert any("no se pudo deserializar" in e.value for e in at.error)


def _rotulos_nombrados(texto):
    """Los botones que un mensaje manda pulsar: van en negrita y empiezan por el icono del botón."""
    # el espacio duro tras el icono solo impide el salto de línea: el rótulo nombrado es el del botón
    return [r.replace("\u00a0", " ") for r in re.findall(r"\*\*([▶↻][^*]*)\*\*", texto)]


def _estropear(motivo, monkeypatch):
    ruta = pm._ruta_artefacto("reg")
    if motivo == "esquema":
        monkeypatch.setattr(pm, "DATE_CUTOFF", "2026-01-01")
    elif motivo == "version":
        _retocar(ruta, lambda m: m["procedencia"]["versiones"].update({"scikit-learn": "0.1"}))
    elif motivo == "incompleto":
        ruta.write_bytes(ruta.read_bytes()[:-100])
    elif motivo == "contenido":
        ruta.write_bytes(ruta.read_bytes()[:-100] + bytes(100))
    elif motivo == "ilegible":
        _montar(ruta, pickle.dumps(mm.leer_manifiesto(ruta)) + b"no es un pickle")
    elif motivo == "sin-manifiesto":
        ruta.write_bytes(b"cualquier cosa")
    else:
        _guardar_objeto("reg", {"model": None})


MOTIVOS = ["esquema", "version", "contenido", "incompleto", "ilegible", "sin-manifiesto", "estructura"]


@pytest.mark.parametrize("motivo", MOTIVOS)
def test_un_rechazo_dice_que_boton_pulsar_y_ese_boton_existe(pantalla, monkeypatch, motivo):
    """El rechazo explicaba el porqué y se quedaba ahí. Ahora dice la acción y su consecuencia, y el rótulo que nombra
    tiene que ser el de un botón que esté en pantalla: es lo primero que se desincroniza al retocar uno."""
    _guardar("reg", _ingenieria(240))
    _estropear(motivo, monkeypatch)
    at = _abrir()
    (error,) = [e.value for e in at.error if "no se usa" in e.value]
    nombrados = _rotulos_nombrados(error)
    assert nombrados and set(nombrados) <= {b.label for b in at.button}, (nombrados, [b.label for b in at.button])
    assert "**sustituye** el artefacto guardado" in error
    assert "▶\u00a0Entrenar" in error  # regresión visual: a 1920 px el icono quedaba solo al final de la línea


def test_un_rechazo_con_la_seccion_ya_pedida_no_manda_pulsar_nada(pantalla):
    """Tras «Entrenar los cuatro» no queda botón de entrenar: se entrena solo, y el mensaje tiene que decir eso."""
    _, ajustes = pantalla
    _guardar("reg", _ingenieria(240))
    ruta = pm._ruta_artefacto("reg")
    ruta.write_bytes(ruta.read_bytes()[:-100])
    ajustes.clear()
    at = _abrir()
    at.button(key="pm_btn_all").click().run()
    (error,) = [e.value for e in at.error if "no se usa" in e.value]
    assert set(_rotulos_nombrados(error)) <= {b.label for b in at.button}
    assert "se entrena de nuevo ahora" in error and "_fit_regression" in ajustes
    assert mm.verificar_artefacto(ruta, pm._esquema("reg")) == []


def test_sin_la_copia_legible_el_modelo_se_usa_y_se_anota(pantalla):
    """La copia de al lado es para personas: borrarla no cuesta reentrenar."""
    _, ajustes = pantalla
    _guardar("reg", _ingenieria(240))
    mm.ruta_manifiesto(pm._ruta_artefacto("reg")).unlink()
    ajustes.clear()
    at = _abrir()
    assert not at.error and ajustes == [] and "cargado de disco" in _infos(at)
    assert any("falta la copia legible" in c.value for c in at.caption)


def _guardar_objeto(clave, objeto):
    mm.guardar_artefacto(pm._ruta_artefacto(clave), objeto, mm.resumen_datos(_datos()), esquema=pm._esquema(clave))


@pytest.mark.parametrize(
    "cambio, motivo",
    [
        (lambda a: {"model": None}, "falta"),
        (lambda a: a | {"model": a["logit"]}, "`model` es LogisticRegression"),
        (lambda a: a | {"model": RandomForestClassifier()}, "sin ajustar"),
        (lambda a: a | {"importances": []}, "`importances` es list"),
        (lambda a: None, "se esperaba un diccionario"),
    ],
    ids=["sin-claves", "otro-estimador", "sin-ajustar", "otro-tipo", "no-dict"],
)
def test_un_artefacto_sin_la_forma_esperada_se_rechaza_con_mensaje(pantalla, cambio, motivo):
    """Regresión de QA: mismas claves y variables con otro estimador pasaban la verificación y reventaban en
    `estimators_[0]`, fuera de toda guarda (`AttributeError`)."""
    _guardar_objeto("clf", cambio(pm._fit_classification(_ingenieria(240))["artefacto"]))
    at = _abrir()
    assert any("estructura esperada" in e.value and motivo in e.value for e in at.error)
    assert {"pm_btn_clf", "pm_btn_cluster"} <= {b.key for b in at.button}


def _otros_estimadores(cambio):
    original = pm._estimadores
    return lambda clave: cambio(original(clave))


@pytest.mark.parametrize(
    "atributo, valor",
    [
        ("DATE_CUTOFF", "2026-01-01"),
        ("_engineer_features", lambda df: df),
        ("_complete_cases", lambda d: d),
        ("_design_matrix", lambda d: d),
        ("MODEL_FEATURE_COLS", ["distance_km"]),
        ("HIGH_DELAY_THRESHOLD_MIN", 25),
        ("_objetivo", lambda clave, d: d),
        ("_estimadores", _otros_estimadores(lambda e: e | {"model": e["model"].set_params(random_state=1)})),
        ("_estimadores", _otros_estimadores(lambda e: e | {"model": e["scaler"]})),
    ],
    ids=[
        "corte",
        "preparacion",
        "casos-completos",
        "matriz",
        "columnas",
        "umbral",
        "objetivo",
        "hiperparametro",
        "clase",
    ],
)
@pytest.mark.parametrize("clave", ["clf", "reg"])
def test_la_huella_cambia_con_todo_lo_que_invalida_un_modelo(clave, atributo, valor, monkeypatch):
    """Regresión de QA: la huella solo miraba las variables, así que un código con otro estimador, objetivo o
    preparación daba por bueno el modelo del volumen."""
    antes = pm._esquema(clave)
    monkeypatch.setattr(pm, atributo, valor)
    assert pm._esquema(clave) != antes


def test_el_umbral_de_alta_demora_tiene_una_sola_definicion():
    """La huella vigila la constante de `src.config`; una segunda copia podría cambiar sin que ningún modelo se entere."""
    fuentes = [*(ROOT / "src").rglob("*.py"), *(ROOT / "tools").rglob("*.py"), *(ROOT / "streamlit_app").rglob("*.py")]
    definiciones = [
        f.relative_to(ROOT).as_posix()
        for f in fuentes
        if re.search(r"^HIGH_DELAY_THRESHOLD_MIN\s*=", f.read_text(encoding="utf-8"), re.M)
    ]
    assert definiciones == ["src/config.py"]


def test_si_no_se_puede_guardar_se_avisa_y_el_resultado_se_ve(pantalla, monkeypatch, tmp_path):
    """Una carpeta no escribible no puede costar el modelo recién entrenado."""
    bloqueo = tmp_path / "archivo"
    bloqueo.write_text("x")
    monkeypatch.setattr(pm, "DIR_ARTEFACTOS", bloqueo)  # es un archivo: mkdir falla
    at = _abrir()
    at.button(key="pm_btn_reg").click().run()
    assert not at.exception
    assert any("no se pudo guardar" in w.value for w in at.warning)
    assert any("RMSE: `" in m.value for m in at.markdown)


# ---------------------------------------------------------------------------
# Analyst: los modelos guardados por ruta
# ---------------------------------------------------------------------------


def _analyst(tmp_path, monkeypatch):
    db = RouteDatabase(tmp_path / "t.csv", _base(tmp_path))
    st.cache_data.clear()
    monkeypatch.setattr(ad, "get_database", lambda: db)
    monkeypatch.setattr(ad, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(ad.predictive_modeling_dashboard, "render", lambda: None)
    at = AppTest.from_string(
        f"import sys\nsys.path.insert(0, r'{ROOT}')\n"
        "from streamlit_app.dashboards import analyst_dashboard as ad\nad.render_model_performance()\n",
        default_timeout=120,
    )
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _estado(at):
    tabla = [d.value for d in at.dataframe if "Model Status" in d.value.columns][0]
    return tabla.set_index("Route").loc["Msida → Gzira", "Model Status"]


def test_analyst_muestra_la_procedencia_del_modelo_verificado(tmp_path, monkeypatch):
    """Un modelo íntegro se cuenta como entrenado y dice de cuándo es, con qué datos y cuántas filas por fuente."""
    (tmp_path / "models").mkdir()
    ruta = tmp_path / "models" / "Msida_Gzira_ensemble.pkl"
    _escribir(ruta)
    at = _analyst(tmp_path, monkeypatch)
    texto = " ".join(m.value for m in at.markdown)
    assert "on 30 rows from 2026-09-01 to 2026-09-02 (ors: 20, tomtom: 10)" in texto
    assert _estado(at) == "✅ Trained" and not at.error


@pytest.mark.parametrize("huerfano", [False, True], ids=["sin-manifiesto", "sin-pkl"])
def test_analyst_dice_por_que_no_usa_un_modelo(tmp_path, monkeypatch, huerfano):
    """Un `.pkl` sin manifiesto (o una copia sin su `.pkl`) se nombra como fallo, no como «no hay modelos»."""
    (tmp_path / "models").mkdir()
    ruta = tmp_path / "models" / "Msida_Gzira_ensemble.pkl"
    if huerfano:
        _escribir(ruta)
        ruta.unlink()
    else:
        ruta.write_bytes(b"x")
    at = _analyst(tmp_path, monkeypatch)
    assert any("failed verification" in e.value and ruta.name in e.value for e in at.error)
    assert not any("No saved ensemble models" in i.value for i in at.info)
    assert _estado(at) == "⚠️ Failed verification"


# ---------------------------------------------------------------------------
# Esquema de variables, escritura atómica y commit
# ---------------------------------------------------------------------------


def test_un_artefacto_de_otro_esquema_se_rechaza(tmp_path):
    """Regresión de revisión: el sha256 y la versión de scikit-learn cuadran aunque el código ya use otras variables.
    Sin esquema en el manifiesto (los escritos antes) tampoco vale, y quien no pide esquema (el ensemble) no cambia."""
    ruta = tmp_path / "m.pkl"
    uno, otro = mm.huella_esquema({"numericas": ["a"]}), mm.huella_esquema({"numericas": ["a", "b"]})
    assert uno != otro
    _escribir(ruta, esquema=uno)
    assert mm.verificar_artefacto(ruta, uno) == [] == mm.verificar_artefacto(ruta)
    assert "esquema" in mm.verificar_artefacto(ruta, otro)[0]
    _escribir(ruta)
    assert "esquema" in mm.verificar_artefacto(ruta, uno)[0]


def test_con_otras_variables_la_pantalla_lo_dice_y_no_revienta(pantalla, monkeypatch):
    """Regresión de revisión: los `.pkl` sobreviven en el volumen al reconstruir la imagen. Con otras variables, el
    `scaler.transform` lanzaba una excepción que se llevaba las pestañas de detrás."""
    _, ajustes = pantalla
    _guardar("reg", _ingenieria(240))
    ajustes.clear()
    monkeypatch.setattr(pm, "NUM_COLS", pm.NUM_COLS[:-1])
    at = _abrir()
    assert any("no se usa" in e.value and "esquema" in e.value for e in at.error)
    assert ajustes == [] and {"pm_btn_reg", "pm_btn_cluster"} <= {b.key for b in at.button}


def test_un_fallo_al_preparar_la_entrada_degrada_a_un_mensaje(pantalla, monkeypatch):
    """La huella del esquema no lo prevé todo: si preparar o predecir falla, se dice en la sección, se puede reentrenar
    y las pestañas posteriores siguen."""
    _guardar("reg", _ingenieria(240))

    def falla(*_):
        raise ValueError("columnas que no casan")

    monkeypatch.setattr(pm, "_matriz_del_modelo", falla)
    at = _abrir()
    (error,) = [e.value for e in at.error if "no se pudo evaluar" in e.value]
    assert "columnas que no casan" in error and "sustituye" in error and "↻\u00a0Reentrenar" in error
    assert _rotulos_nombrados(error) and set(_rotulos_nombrados(error)) <= {b.label for b in at.button}
    assert {"pm_retrain_reg", "pm_btn_temporal", "pm_btn_cluster"} <= {b.key for b in at.button}


@pytest.mark.parametrize("donde", ["al serializar", "al renombrar"])
def test_una_interrupcion_al_guardar_no_destruye_el_modelo_vivo(monkeypatch, donde):
    """Regresión de revisión: se escribían cientos de MB encima del artefacto, así que un disco lleno o un
    `docker compose stop` dejaban uno truncado en lugar del válido. Tampoco quedan temporales."""
    _guardar("reg", _ingenieria(240))
    res = pm._fit_regression(_ingenieria(400))  # otro modelo: con el mismo, un reemplazo a destiempo no se notaría
    ruta = pm._ruta_artefacto("reg")
    antes = ruta.read_bytes(), mm.ruta_manifiesto(ruta).read_bytes()

    def a_medias(objeto, archivo, *_):
        archivo.write(b"trozo")
        raise OSError("disco lleno")

    def bloqueado(origen, destino):
        raise PermissionError("otro proceso tiene el archivo abierto")

    with monkeypatch.context() as m:
        if donde == "al serializar":
            m.setattr(mm.pickle, "dump", a_medias)
        else:
            m.setattr(mm.os, "replace", bloqueado)
        assert pm._guardar_modelo("reg", res) is None

    assert (ruta.read_bytes(), mm.ruta_manifiesto(ruta).read_bytes()) == antes
    assert mm.verificar_artefacto(ruta, pm._esquema("reg")) == []
    assert sorted(p.name for p in ruta.parent.iterdir()) == [ruta.name, mm.ruta_manifiesto(ruta).name]


def test_si_falla_la_copia_legible_el_modelo_cuenta_como_guardado(monkeypatch):
    """El artefacto ya está en su sitio y vale por sí solo: decir «no se pudo guardar» sería falso."""
    res = pm._fit_regression(_ingenieria(240))

    def falla(*_, **__):
        raise OSError("disco lleno")

    monkeypatch.setattr(Path, "write_text", falla)
    assert pm._guardar_modelo("reg", res)
    assert mm.verificar_artefacto(pm._ruta_artefacto("reg"), pm._esquema("reg")) == []


@pytest.mark.parametrize("sucio, esperado", [(None, "abc1234?"), ("", "abc1234"), (" M x", "abc1234+")])
def test_el_commit_sobrevive_a_un_status_que_no_termina(tmp_path, monkeypatch, sucio, esperado):
    """Regresión de revisión: `rev-parse` y `status` compartían `try`, y el `status` (que recorre data/) al agotar el
    tiempo convertía en «desconocido» un commit ya leído."""
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(mm, "_RAIZ", tmp_path)

    def run(orden, **_):
        if orden[1] == "status" and sucio is None:
            raise subprocess.TimeoutExpired(orden, 10)
        return subprocess.CompletedProcess(orden, 0, stdout="abc1234" if orden[1] == "rev-parse" else sucio)

    monkeypatch.setattr(mm.subprocess, "run", run)
    assert mm._commit() == esperado


@pytest.mark.parametrize(
    "horneado, esperado",
    [("abc1234\n", "abc1234"), ("", mm.COMMIT_SIN_ARGUMENTO), (None, mm.COMMIT_SIN_GIT)],
    ids=["con-argumento", "sin-argumento", "sin-archivo"],
)
def test_sin_git_el_commit_sale_de_la_imagen_o_se_dice_por_que(tmp_path, monkeypatch, horneado, esperado):
    """Dentro de Docker no hay `.git`: el manifiesto usa el commit horneado y, si no lo hay, dice qué faltó."""
    monkeypatch.setattr(mm, "_RAIZ", tmp_path)
    if horneado is not None:
        (tmp_path / mm.ARCHIVO_COMMIT).write_text(horneado, encoding="utf-8")
    assert mm._commit() == esperado


def test_la_imagen_hornea_el_commit_que_le_pasa_compose():
    """El nombre del archivo y del argumento tienen que casar entre Dockerfile, compose y el módulo; si no, el
    manifiesto vuelve a no saber el commit sin que nada falle."""
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "ARG GIT_COMMIT=" in dockerfile and f'"$GIT_COMMIT" > {mm.ARCHIVO_COMMIT}' in dockerfile
    assert dockerfile.index("COPY . .") < dockerfile.index(f"> {mm.ARCHIVO_COMMIT}")
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "GIT_COMMIT: ${GIT_COMMIT:-}" in compose
    assert compose.count("build: *build") + compose.count("build: &build") == compose.count("\n    build:")


# ---------------------------------------------------------------------------
# Coste de cada rerun y textos de la pantalla
# ---------------------------------------------------------------------------


def _contar(monkeypatch, objeto, nombre):
    llamadas = []
    original = getattr(objeto, nombre)
    monkeypatch.setattr(objeto, nombre, lambda *a, **k: llamadas.append(a) or original(*a, **k))
    return llamadas


def test_un_rerun_no_vuelve_a_evaluar_ni_a_dibujar_el_arbol_y_un_modelo_nuevo_si(pantalla, monkeypatch):
    """Regresión de revisión visual: con un modelo guardado cada clic volvía a predecir con el bosque toda la ventana
    y a rasterizar el árbol. Guardar otro modelo invalida las dos cachés."""
    datos, _ = pantalla
    pm._guardar_modelo("clf", pm._fit_classification(_ingenieria(240)))
    datos["n"] = 600
    evaluaciones = _contar(monkeypatch, pm, "_evaluar_guardado")
    dibujos = _contar(monkeypatch, pm, "_plot_tree_figure")
    at = _abrir()
    at.run()
    at.run()
    assert (len(evaluaciones), len(dibujos)) == (1, 1)
    pm._guardar_modelo("clf", pm._fit_classification(_ingenieria(400)))
    at.run()
    assert not at.exception and (len(evaluaciones), len(dibujos)) == (2, 2)


def test_lo_entrenado_en_la_sesion_lo_sigue_diciendo(pantalla):
    """Regresión de revisión visual: al pulsar el botón de regresión, el aviso de clasificación pasaba a «cargado de
    disco, no se ha reentrenado». Una sesión nueva sí lo carga de disco."""
    at = _abrir()
    at.button(key="pm_btn_clf").click().run()
    at.button(key="pm_btn_reg").click().run()
    at.run()
    assert _infos(at).count("Entrenado en esta sesión y guardado") == 2
    assert "cargado de disco" not in _infos(at)
    assert _infos(_abrir()).count("cargado de disco") == 2


def test_sin_modelo_guardado_la_pantalla_lo_dice(pantalla):
    """Antes solo se veían el coste y el botón: no quedaba claro que no hubiera modelo. Con uno guardado, no sale."""
    assert _infos(_abrir()).count("No hay ningún modelo guardado") == 2
    _guardar("reg", _ingenieria(240))
    assert _infos(_abrir()).count("No hay ningún modelo guardado") == 1


def test_regresion_dice_con_cuantas_filas_evalua_y_de_cuando_como_clasificacion(pantalla):
    """Regresión de revisión visual: regresión daba RMSE sin decir sobre cuántas filas ni de qué fechas, ni recién
    entrenada ni cargada de disco."""
    at = _abrir()
    at.button(key="pm_btn_reg").click().run()
    at.button(key="pm_btn_clf").click().run()
    d = _ingenieria(240).sort_values("timestamp")
    prueba = d.iloc[192:]
    rango = f"de {pm._fecha(prueba['timestamp'].iloc[0].isoformat())} a {pm._fecha(d['timestamp'].max().isoformat())}"
    particiones = [i.value for i in at.info if "Partición cronológica" in i.value]
    assert len(particiones) == 2
    assert all("192 train" in p and "48 test" in p and rango in p for p in particiones), particiones
    de_disco = [i.value for i in _abrir().info if "Partición cronológica" in i.value]
    assert len(de_disco) == 2 and all("48 test (las posteriores" in p and rango in p for p in de_disco)


def test_los_rotulos_no_se_recortan_a_1024_px(pantalla):
    """Recortes vistos en el navegador a 1024 px: la etiqueta de la tarjeta de AUC y los títulos de importancia, que
    van en media columna. Se acortan o parten en líneas; agrandar la figura no ayudaría (el navegador la reescala)."""
    at = _abrir()
    at.button(key="pm_btn_reg").click().run()
    at.button(key="pm_btn_clf").click().run()
    etiquetas = [m.label for m in at.metric if m.label.startswith("AUC")]
    assert len(etiquetas) == 1 and len(etiquetas[0]) <= len("Balanced Accuracy — RF")
    titulos = [json.loads(g.proto.spec)["layout"]["title"]["text"] for g in at.get("plotly_chart")]
    importancias = [t for t in titulos if t.startswith("Importancia de variables")]
    assert len(importancias) == 2 and all(max(map(len, t.split("<br>"))) <= 26 for t in importancias)
    roc = [json.loads(g.proto.spec)["layout"] for g in at.get("plotly_chart")]
    roc = [f for f in roc if f["title"]["text"] == "Curva ROC (test)"]
    assert roc[0]["xaxis"]["ticklabeloverflow"] == "allow"  # sin esto la marca «1» desaparecía


# ---------------------------------------------------------------------------
# Analyst: coste e idioma
# ---------------------------------------------------------------------------


def _ensemble(tmp_path, huerfano=False):
    (tmp_path / "models").mkdir()
    ruta = tmp_path / "models" / "Msida_Gzira_ensemble.pkl"
    _escribir(ruta)
    if huerfano:
        ruta.unlink()
    return ruta


def test_analyst_no_rehashea_los_modelos_en_cada_rerun(tmp_path, monkeypatch):
    """Regresión de revisión: se recalculaba el sha256 de cientos de MB en cada clic de cualquier pestaña. Si el
    archivo cambia se vuelve a verificar."""
    ruta = _ensemble(tmp_path)
    hashes = _contar(monkeypatch, mm, "_sha_contenido")
    at = _analyst(tmp_path, monkeypatch)
    at.run()
    at.run()
    assert len(hashes) == 1 and _estado(at) == "✅ Trained"
    ruta.write_bytes(ruta.read_bytes()[:-1])
    os.utime(ruta, ns=(1, 1))
    at.run()
    assert _estado(at) == "⚠️ Failed verification"
    _escribir(ruta)
    at.run()
    at.run()
    assert len(hashes) == 3 and _estado(at) == "✅ Trained"  # 2 de los dos guardados y 1 de cada verificación


@pytest.mark.parametrize(
    "estropear, esperado",
    [
        (lambda r: r.write_bytes(b"y"), "it has no embedded manifest"),
        (lambda r: r.unlink(), "the model file itself is missing"),
        (lambda r: r.write_bytes(r.read_bytes()[:-1]), "truncated"),
        (lambda r: _alterar(r, b"del modelo", b"del MODELO"), "does not match the sha256"),
        (lambda r: _retocar(r, lambda m: m["procedencia"]["versiones"].update({"numpy": "0.0.1"})), "numpy 0.0.1"),
    ],
    ids=["sin-manifiesto", "sin-pkl", "truncado", "alterado", "otro-numpy"],
)
def test_analyst_dice_el_fallo_en_un_solo_idioma_y_nombra_el_archivo_una_vez(
    tmp_path, monkeypatch, estropear, esperado
):
    """Regresión de revisión visual: la frase mezclaba inglés y español, repetía el nombre del archivo y la del
    manifiesto huérfano se leía al revés."""
    ruta = _ensemble(tmp_path)
    estropear(ruta)
    errores = [e.value for e in _analyst(tmp_path, monkeypatch).error]
    assert len(errores) == 1 and esperado in errores[0], errores
    assert errores[0].count(ruta.name) == 1
    assert not any(palabra in errores[0] for palabra in ("manifiesto", "archivo", "contenido"))


def test_analyst_usa_un_modelo_sin_copia_legible_y_lo_anota(tmp_path, monkeypatch):
    """La misma regla que en Modelado Predictivo: la copia es informativa."""
    mm.ruta_manifiesto(_ensemble(tmp_path)).unlink()
    at = _analyst(tmp_path, monkeypatch)
    assert not at.error and _estado(at) == "✅ Trained"
    assert any("human-readable manifest next to it is missing" in c.value for c in at.caption)


def test_cada_problema_y_cada_commit_desconocido_tienen_frase_en_ingles():
    """Un código nuevo sin traducir rompería la pestaña justo cuando algo va mal."""
    assert set(ad._PROBLEMS) == set(mm.PROBLEMAS) and set(ad._NOTES) == set(mm.NOTAS)
    for codigo, frase in mm.PROBLEMAS.items():
        valores = dict.fromkeys(("error", "formato", "esperado", "libreria", "escrita", "actual"), "v")
        assert ad._PROBLEMS[codigo].format(**valores) and frase.format(**valores)
    assert set(ad._UNKNOWN_COMMITS) == {mm.COMMIT_SIN_ARGUMENTO, mm.COMMIT_SIN_GIT, mm.COMMIT_GIT_FALLO}
    linea = ad._provenance_line(
        {
            "procedencia": {"commit": mm.COMMIT_SIN_ARGUMENTO, "ejecutado_utc": "2026-09-01T00:00:00+00:00"},
            "datos": {"filas": 1, "timestamp_min": "2026-09-01", "timestamp_max": "2026-09-02", "filas_por_fuente": {}},
        }
    )
    assert "without the GIT_COMMIT argument" in linea and "desconocido" not in linea
