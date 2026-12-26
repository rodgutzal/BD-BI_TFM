"""Tests de los artefactos de modelo con manifiesto (src/model_manifest.py): procedencia y verificación, los dos
entrenadores que escriben `.pkl`, que ningún modelo llegue a git, y la pantalla que carga de disco sin fuga.

Todos los datos son sintéticos.
"""

import json
import os
import pickle
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("streamlit")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

import train_ensemble_models  # noqa: E402
import train_models  # noqa: E402
from src import model_manifest as mm  # noqa: E402
from src.database import RouteDatabase  # noqa: E402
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
    """Un artefacto cualquiera con su manifiesto recién escrito."""
    ruta = tmp_path / "m.pkl"
    ruta.write_bytes(b"contenido del modelo")
    mm.escribir_manifiesto(ruta, mm.resumen_datos(_datos(n=30, filas_sin_clima=())))
    return ruta


def _retocar(ruta, cambio):
    destino = mm.ruta_manifiesto(ruta)
    m = json.loads(destino.read_text(encoding="utf-8"))
    cambio(m)
    destino.write_text(json.dumps(m), encoding="utf-8")


def test_el_manifiesto_lleva_procedencia_y_datos_y_ninguna_metrica(artefacto):
    """Los campos son exactamente los acordados: una métrica de más (un RMSE en minutos) sería una cifra derivada de
    los datos en un archivo que acompaña al modelo."""
    m = mm.leer_manifiesto(artefacto)
    assert mm.ruta_manifiesto(artefacto).name == "m.pkl.manifest.json"
    assert set(m) == {"formato", "archivo", "procedencia", "datos"}
    assert set(m["archivo"]) == {"nombre", "bytes", "sha256"} and m["archivo"]["bytes"] == artefacto.stat().st_size
    assert set(m["procedencia"]) == {"commit", "ejecutado_utc", "python", "versiones"}
    assert set(m["procedencia"]["versiones"]) == {"numpy", "pandas", "scikit-learn"}  # xgboost solo si se usó
    assert set(m["datos"]) == {"filas", "timestamp_min", "timestamp_max", "filas_por_fuente"}
    assert m["datos"]["filas"] == 30 and m["datos"]["filas_por_fuente"] == {"ors": 20, "tomtom": 10}
    assert pd.Timestamp(m["datos"]["timestamp_max"]) == _datos(n=30)["timestamp"].max()
    assert mm.verificar_artefacto(artefacto) == []


def test_sin_artefacto_no_es_lo_mismo_que_artefacto_roto(tmp_path, artefacto):
    """«Nunca se entrenó» y «hay algo y está mal» se distinguen: un manifiesto huérfano cuenta como artefacto roto."""
    assert not mm.existe_artefacto(tmp_path / "nada.pkl")
    assert "no hay artefacto" in mm.verificar_artefacto(tmp_path / "nada.pkl")[0]
    artefacto.unlink()
    assert mm.existe_artefacto(artefacto)
    assert any("falta el archivo" in p for p in mm.verificar_artefacto(artefacto))


@pytest.mark.parametrize(
    "estropear, esperado",
    [
        (lambda r: r.write_bytes(b"contenido del MODELO"), "sha256"),  # mismo tamaño: solo lo ve el hash
        (lambda r: _retocar(r, lambda m: m.update(formato=99)), "formato"),
        (lambda r: _retocar(r, lambda m: m["procedencia"]["versiones"].update({"scikit-learn": "0.1"})), "0.1"),
        (lambda r: _retocar(r, lambda m: m.pop("datos")), "no se pudo leer"),
        (lambda r: mm.ruta_manifiesto(r).write_text("{", encoding="utf-8"), "no se pudo leer"),
        (lambda r: mm.ruta_manifiesto(r).unlink(), "no tiene manifiesto"),
    ],
    ids=["contenido", "formato", "version-sklearn", "sin-datos", "json-roto", "sin-manifiesto"],
)
def test_cada_defecto_del_artefacto_se_nombra(artefacto, estropear, esperado):
    """Cada forma de estar mal devuelve un problema que dice cuál es, para que la pantalla pueda contarlo."""
    estropear(artefacto)
    problemas = mm.verificar_artefacto(artefacto)
    assert problemas and any(esperado in p for p in problemas), problemas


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
    assert mm.verificar_artefacto(ruta_pkl) == []
    datos = mm.leer_manifiesto(ruta_pkl)["datos"]
    assert datos["filas"] == 120 and datos["filas_por_fuente"] == {"ors": 80, "tomtom": 40}


def test_train_ensemble_models_escribe_el_manifiesto(tmp_path, monkeypatch):
    """El entrenador del ensemble deja junto a cada `.pkl` un manifiesto que lo verifica y describe sus filas."""
    _base(tmp_path)
    monkeypatch.setattr(train_ensemble_models, "ROOT_DIR", tmp_path)
    train_ensemble_models.train_all_routes()
    _comprobar(tmp_path / "models" / "Msida_Gzira_ensemble.pkl")


def test_train_models_escribe_el_manifiesto(tmp_path, monkeypatch):
    """El entrenador del modelo simple por ruta, igual."""
    monkeypatch.setattr(train_models, "DB_PATH", _base(tmp_path))
    monkeypatch.setattr(train_models, "MODELS_DIR", tmp_path / "trained")
    assert train_models.main() == 0
    _comprobar(tmp_path / "trained" / "Msida_Gzira_model.pkl")


# ---------------------------------------------------------------------------
# Nada de esto llega a git ni a la imagen
# ---------------------------------------------------------------------------


def _git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="sin repositorio git")
def test_ningun_modelo_ni_su_manifiesto_esta_versionado():
    """El repositorio es público y un modelo entrenado sobre las mediciones es un derivado que no se puede publicar."""
    versionados = _git("ls-files").stdout.splitlines()
    assert versionados
    prohibidos = [f for f in versionados if f.endswith((".pkl", ".pkl" + mm.SUFIJO))]
    assert prohibidos == []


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


def test_si_no_hay_filas_posteriores_suficientes_la_pantalla_lo_dice_y_ofrece_reentrenar(pantalla):
    """Sin evaluación posible no aparecen métricas; sí el motivo y el botón."""
    pm._guardar_modelo("reg", pm._fit_regression(_ingenieria(600)))  # entrenado «más allá» de lo que hay hoy
    at = _abrir()
    assert any("No se muestran métricas" in w.value for w in at.warning)
    assert not any("RMSE: `" in m.value for m in at.markdown)
    assert "pm_retrain_reg" in {b.key for b in at.button}


def test_un_artefacto_alterado_no_se_usa_y_se_dice(pantalla):
    """Un archivo que no cuadra con su manifiesto no se deserializa, y el fallo no pasa por «no hay modelo»."""
    _, ajustes = pantalla
    _guardar("reg", _ingenieria(240))
    pm._ruta_artefacto("reg").write_bytes(b"otra cosa")
    ajustes.clear()
    at = _abrir()
    assert any("no se usa" in e.value and "sha256" in e.value for e in at.error)
    assert ajustes == [] and "pm_btn_reg" in {b.key for b in at.button}


def test_un_artefacto_integro_sin_la_estructura_esperada_no_tumba_la_pantalla(pantalla):
    """El sha256 puede cuadrar y el contenido ser de otra versión del código: se dice en vez de reventar."""
    ruta = pm._ruta_artefacto("reg")
    ruta.write_bytes(pickle.dumps({"model": None}))
    mm.escribir_manifiesto(ruta, mm.resumen_datos(_datos()), esquema=pm._esquema("reg"))
    at = _abrir()
    assert any("estructura esperada" in e.value for e in at.error)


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
    ruta.write_bytes(b"x")
    mm.escribir_manifiesto(ruta, mm.resumen_datos(_datos(n=30, filas_sin_clima=())))
    at = _analyst(tmp_path, monkeypatch)
    texto = " ".join(m.value for m in at.markdown)
    assert "on 30 rows from 2026-09-01 to 2026-09-02 (ors: 20, tomtom: 10)" in texto
    assert _estado(at) == "✅ Trained" and not at.error


@pytest.mark.parametrize("huerfano", [False, True], ids=["sin-manifiesto", "sin-pkl"])
def test_analyst_dice_por_que_no_usa_un_modelo(tmp_path, monkeypatch, huerfano):
    """Un `.pkl` sin manifiesto (o un manifiesto sin su `.pkl`) se nombra como fallo, no como «no hay modelos»."""
    (tmp_path / "models").mkdir()
    ruta = tmp_path / "models" / "Msida_Gzira_ensemble.pkl"
    ruta.write_bytes(b"x")
    if huerfano:
        mm.escribir_manifiesto(ruta, mm.resumen_datos(_datos(n=30, filas_sin_clima=())))
        ruta.unlink()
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
    ruta.write_bytes(b"x")
    datos = mm.resumen_datos(_datos(n=30, filas_sin_clima=()))
    uno, otro = mm.huella_esquema({"numericas": ["a"]}), mm.huella_esquema({"numericas": ["a", "b"]})
    assert uno != otro
    mm.escribir_manifiesto(ruta, datos, esquema=uno)
    assert mm.verificar_artefacto(ruta, uno) == [] == mm.verificar_artefacto(ruta)
    assert "esquema" in mm.verificar_artefacto(ruta, otro)[0]
    mm.escribir_manifiesto(ruta, datos)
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
    assert any("no se pudo evaluar" in e.value and "columnas que no casan" in e.value for e in at.error)
    assert {"pm_retrain_reg", "pm_btn_temporal", "pm_btn_cluster"} <= {b.key for b in at.button}


@pytest.mark.parametrize("donde", ["al serializar", "al escribir el manifiesto"])
def test_una_interrupcion_al_guardar_no_destruye_el_modelo_vivo(monkeypatch, donde):
    """Regresión de revisión: se escribían cientos de MB encima del artefacto, así que un disco lleno o un
    `docker compose stop` dejaban uno truncado en lugar del válido. Tampoco quedan temporales."""
    _guardar("reg", _ingenieria(240))
    res = pm._fit_regression(_ingenieria(400))  # otro modelo: con el mismo, un reemplazo a destiempo no se notaría
    ruta = pm._ruta_artefacto("reg")
    antes = ruta.read_bytes(), mm.ruta_manifiesto(ruta).read_bytes()

    def a_medias(objeto, archivo):
        archivo.write(b"trozo")
        raise OSError("disco lleno")

    def manifiesto_a_medias(self, texto, **_):
        self.write_bytes(texto.encode("utf-8")[:20])
        raise OSError("disco lleno")

    with monkeypatch.context() as m:
        if donde == "al serializar":
            m.setattr(pm.pickle, "dump", a_medias)
        else:
            m.setattr(Path, "write_text", manifiesto_a_medias)
        assert pm._guardar_modelo("reg", res) is None

    assert (ruta.read_bytes(), mm.ruta_manifiesto(ruta).read_bytes()) == antes
    assert mm.verificar_artefacto(ruta, pm._esquema("reg")) == []
    assert sorted(p.name for p in ruta.parent.iterdir()) == [ruta.name, mm.ruta_manifiesto(ruta).name]


def test_escribir_manifiesto_interrumpido_conserva_el_anterior(artefacto, monkeypatch):
    """El mismo fallo en el manifiesto: truncado, el modelo que acompaña dejaba de poder cargarse."""
    antes = mm.ruta_manifiesto(artefacto).read_bytes()

    def falla(origen, destino):
        raise OSError("interrumpido")

    monkeypatch.setattr(mm.os, "replace", falla)
    with pytest.raises(OSError):
        mm.escribir_manifiesto(artefacto, mm.resumen_datos(_datos()))
    assert mm.ruta_manifiesto(artefacto).read_bytes() == antes
    assert len(list(artefacto.parent.glob("*.tmp"))) == 0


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
    ruta.write_bytes(b"x")
    mm.escribir_manifiesto(ruta, mm.resumen_datos(_datos(n=30, filas_sin_clima=())))
    if huerfano:
        ruta.unlink()
    return ruta


def test_analyst_no_rehashea_los_modelos_en_cada_rerun(tmp_path, monkeypatch):
    """Regresión de revisión: se recalculaba el sha256 de cientos de MB en cada clic de cualquier pestaña. Si el
    archivo cambia se vuelve a verificar."""
    ruta = _ensemble(tmp_path)
    hashes = _contar(monkeypatch, mm, "file_hash")
    at = _analyst(tmp_path, monkeypatch)
    at.run()
    at.run()
    assert len(hashes) == 1 and _estado(at) == "✅ Trained"
    ruta.write_bytes(b"y")
    os.utime(ruta, ns=(1, 1))
    at.run()
    assert len(hashes) == 2 and _estado(at) == "⚠️ Failed verification"


@pytest.mark.parametrize(
    "estropear, esperado",
    [
        (lambda r: mm.ruta_manifiesto(r).unlink(), "it has no manifest"),
        (lambda r: r.unlink(), "the model file itself is missing"),
        (lambda r: r.write_bytes(b"y"), "does not match the sha256"),
    ],
    ids=["sin-manifiesto", "sin-pkl", "contenido"],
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


def test_cada_problema_y_cada_commit_desconocido_tienen_frase_en_ingles():
    """Un código nuevo sin traducir rompería la pestaña justo cuando algo va mal."""
    assert set(ad._PROBLEMS) == set(mm.PROBLEMAS)
    for codigo, frase in mm.PROBLEMAS.items():
        valores = dict.fromkeys(("error", "formato", "esperado", "escrita", "actual"), "v")
        assert ad._PROBLEMS[codigo].format(**valores) and frase.format(**valores)
    assert set(ad._UNKNOWN_COMMITS) == {mm.COMMIT_SIN_ARGUMENTO, mm.COMMIT_SIN_GIT, mm.COMMIT_GIT_FALLO}
    linea = ad._provenance_line(
        {
            "procedencia": {"commit": mm.COMMIT_SIN_ARGUMENTO, "ejecutado_utc": "2026-09-01T00:00:00+00:00"},
            "datos": {"filas": 1, "timestamp_min": "2026-09-01", "timestamp_max": "2026-09-02", "filas_por_fuente": {}},
        }
    )
    assert "without the GIT_COMMIT argument" in linea and "desconocido" not in linea
