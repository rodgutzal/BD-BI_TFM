"""Modelado Predictivo reproducido de forma interactiva.

Reproduce sobre los datos EN VIVO de la base de datos (misma tabla y esquema
que el CSV exportado y usado en notebooks/Asignatura7_Modelado_Predictivo.Rmd)
la misma metodología validada en ese notebook:

    EDA -> preprocesamiento -> clasificación (mobility_level) ->
    regresión (travel_time_min) -> forecasting horario -> clustering de corredores

Las cifras exactas pueden diferir levemente de las del .Rmd (el dataset vivo
sigue creciendo y aquí se usa scikit-learn en vez de caret/randomForest/xgboost),
pero la metodología -features, exclusión de fuga de datos, umbral de 20 min- es
la misma, para que el resultado sea trazable frente al entregable académico.
Una diferencia deliberada: el .Rmd divide train/test al azar y aquí la división
es CRONOLÓGICA (el 80 % más antiguo entrena, el 20 % más reciente evalúa), porque
al azar se evalúa con mediciones vecinas en el tiempo de las que se entrenó y se
sobrestima la calidad con datos futuros.
"""

from __future__ import annotations

import hashlib
import inspect
import io
import sys
import threading
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.ensemble import GradientBoostingRegressor, RandomForestClassifier
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    confusion_matrix,
    mean_absolute_error,
    r2_score,
    roc_auc_score,
    roc_curve,
    silhouette_score,
)
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
from sklearn.preprocessing import StandardScaler
from sklearn.tree import plot_tree
from sklearn.utils.validation import check_is_fitted

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT_DIR))

from src import forecasting, model_manifest  # noqa: E402
from src.config import HIGH_DELAY_THRESHOLD_MIN  # noqa: E402
from src.database import RouteDatabase  # noqa: E402

DATE_CUTOFF = "2026-08-01"  # excluye las pruebas iniciales del pipeline (mayo 2026)
NUM_COLS = [
    "distance_km",
    "origin_temperature",
    "origin_humidity",
    "destination_temperature",
    "destination_humidity",
]
WEATHER_GROUPS = {
    "clear sky": "despejado",
    "few clouds": "parcialmente_nublado",
    "scattered clouds": "parcialmente_nublado",
    "broken clouds": "nublado",
    "overcast clouds": "nublado",
}
RMD_PATH = "notebooks/Asignatura7_Modelado_Predictivo.Rmd"


# --------------------------------------------------------------------------
# Carga y preparación de datos
# --------------------------------------------------------------------------


@st.cache_data(ttl=1800, show_spinner="Cargando datos en vivo desde la base de datos...")
def load_modeling_data() -> pd.DataFrame:
    db_path = ROOT_DIR / "data" / "mobility.db"
    csv_path = ROOT_DIR / "data" / "raw" / "route_weather_data.csv"
    db = RouteDatabase(csv_path, db_path)
    df = db.query_measurements(limit=1_000_000)
    if df.empty:
        return df

    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df = df[df["timestamp"] >= pd.Timestamp(DATE_CUTOFF, tz="utc")].copy()
    df = df.sort_values("timestamp").drop(columns=["polyline"], errors="ignore")
    return df


def _engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d["hora"] = d["timestamp"].dt.hour
    d["dia_semana"] = d["timestamp"].dt.dayofweek + 1  # 1 = lunes ... 7 = domingo
    d["es_finde"] = d["dia_semana"].isin([6, 7]).astype(int)
    d["hora_sin"] = np.sin(2 * np.pi * d["hora"] / 24)
    d["hora_cos"] = np.cos(2 * np.pi * d["hora"] / 24)
    for lado in ("origin", "destination"):
        descripcion = d[f"{lado}_weather"]
        grupo = descripcion.map(WEATHER_GROUPS)
        # Una descripción que existe pero no está en WEATHER_GROUPS (rain, mist,
        # drizzle...) es "lluvia", como en el .Rmd. Pero una descripción AUSENTE
        # (OpenWeather falló en ese ciclo y el clima quedó NULL) NO es lluvia:
        # antes `.fillna("lluvia")` las convertía también, etiquetando mal esas
        # filas. Se dejan en NaN y _complete_cases() las excluye de los modelos
        # que usan el clima.
        grupo = grupo.where(~(descripcion.notna() & grupo.isna()), "lluvia")
        d[f"{lado}_weather_grp"] = grupo
    return d


# Columnas que necesitan los modelos de clasificación y regresión. Si alguna es
# NaN, LogisticRegression/StandardScaler fallan ("Input X contains NaN").
MODEL_FEATURE_COLS = NUM_COLS + ["origin_weather_grp", "destination_weather_grp"]


def _complete_cases(d: pd.DataFrame) -> pd.DataFrame:
    """Filas sin ningún dato faltante en las variables de los modelos.

    Con datos reales, unas pocas filas (OpenWeather falló en ese ciclo) traen el
    clima en NULL; una sola basta para que `LogisticRegression` lance
    `Input X contains NaN`. Esa excepción cortaba toda la vista Analyst: las
    pestañas posteriores a "Model Performance" (Data Quality, SQL Query,
    Exportar Todo) no se renderizaban. Solo clasificación y regresión usan el
    clima: el forecast temporal y el clustering conservan estas filas, porque su
    tiempo de viaje es válido.
    """
    return d.dropna(subset=MODEL_FEATURE_COLS)


FRACCION_ENTRENAMIENTO = 0.8


def _particion_cronologica(d: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    """Ordena por fecha y devuelve (d ordenado, máscara de entrenamiento): el 80 % más antiguo entrena y el 20 %
    más reciente evalúa.

    Una partición aleatoria mezcla en el entrenamiento mediciones de los mismos ciclos y horas que luego se
    evalúan (en una serie temporal, vecinas en el tiempo y casi iguales): sobrestima lo que el modelo acertaría
    con datos futuros. El corte es por fecha, de modo que las mediciones de un mismo ciclo (misma marca de
    tiempo, una por ruta) caen todas en el mismo lado.
    """
    d = d.sort_values("timestamp", kind="stable")
    corte = d["timestamp"].iloc[int(len(d) * FRACCION_ENTRENAMIENTO)]
    return d, (d["timestamp"] < corte).to_numpy()


CAT_COLS = ["origin", "destination", "data_source", "origin_weather_grp", "destination_weather_grp"]
OTHER_COLS = ["hora_sin", "hora_cos", "dia_semana", "es_finde"]


def _design_matrix(d: pd.DataFrame) -> pd.DataFrame:
    """One-hot encoding (fullRank, como dummyVars en R) + variables numéricas/cíclicas."""
    return pd.get_dummies(d[CAT_COLS + NUM_COLS + OTHER_COLS], columns=CAT_COLS, drop_first=True)


def _categorias(d: pd.DataFrame) -> dict:
    """Niveles de cada categórica que el modelo vio al entrenar; se guardan con él (ver _matriz_del_modelo)."""
    return {c: sorted(d[c].dropna().unique().tolist()) for c in CAT_COLS}


# --------------------------------------------------------------------------
# Modelos guardados en disco (clasificación y regresión)
# --------------------------------------------------------------------------

# Cuelga directamente de models/ y no de una subcarpeta: .gitignore y .dockerignore ignoran `models/*.pkl` (un solo
# nivel), y es la carpeta que docker-compose monta como volumen, así que el modelo sobrevive al contenedor.
DIR_ARTEFACTOS = ROOT_DIR / "models"
ARTEFACTOS = {"clf": "modelado_clasificacion.pkl", "reg": "modelado_regresion.pkl"}
CLAVES_ARTEFACTO = {
    "clf": {"model", "logit", "scaler", "feature_names", "categorias", "best_max_features", "cv_auc", "importances"},
    "reg": {"model", "lm", "scaler", "feature_names", "categorias", "importances"},
}
# Un modelo de disco solo se evalúa con filas posteriores a su entrenamiento. Con menos de un ciclo diario de horas
# (la estacionalidad dominante del tráfico) la métrica depende de en qué horas cayeron, así que no se enseña.
MIN_HORAS_EVALUACION = 24
# Las sesiones de Streamlit son hilos del mismo proceso: sin esto, dos guardados a la vez podían dejar el manifiesto de
# uno junto al modelo del otro.
_CANDADO_GUARDADO = threading.Lock()


def _ruta_artefacto(clave: str) -> Path:
    return Path(DIR_ARTEFACTOS) / ARTEFACTOS[clave]


def _estimadores(clave: str) -> dict:
    """Estimadores sin ajustar de cada artefacto. Los usan el entrenamiento, la huella y la comprobación del objeto
    cargado, para que no puedan decir cosas distintas."""
    if clave == "clf":
        return {
            "scaler": StandardScaler(),
            "logit": LogisticRegression(max_iter=2000),
            "model": RandomForestClassifier(n_estimators=300, random_state=42, n_jobs=-1),
        }
    return {
        "scaler": StandardScaler(),
        "lm": LinearRegression(),
        "model": GradientBoostingRegressor(n_estimators=250, max_depth=4, learning_rate=0.08, random_state=42),
    }


def _objetivo(clave: str, d: pd.DataFrame) -> np.ndarray:
    """Qué predice el modelo de `clave`."""
    if clave == "clf":
        return (d["mobility_level"] == "Alta demora").astype(int).to_numpy()
    return d["travel_time_min"].to_numpy()


def _esquema(clave: str) -> str:
    """Huella de todo lo que hace que un modelo guardado siga valiendo para ESTE código: variables, estimadores e
    hiperparámetros, objetivo y su umbral, fecha de corte y preparación de las filas y de la matriz. Las versiones de
    las librerías las compara `model_manifest`, para todos los artefactos y con su propio mensaje.

    La preparación (`_engineer_features`, `_complete_cases`, `_design_matrix`) y el objetivo entran como código fuente
    (`inspect.getsource`). **Cualquier cambio de texto en esas funciones, incluido un comentario, su docstring o un
    reformateo de `black`, invalida los artefactos guardados y obliga a reentrenar.** Se acepta porque falla hacia el
    lado seguro: rechazar un modelo bueno en vez de usar uno que ya no encaja.

    El umbral es el del código actual: las filas ya guardadas conservan la etiqueta con que se recogieron.
    """
    return model_manifest.huella_esquema(
        {
            "numericas": NUM_COLS,
            "categoricas": CAT_COLS,
            "otras": OTHER_COLS,
            "grupos_de_clima": WEATHER_GROUPS,
            "claves": sorted(CLAVES_ARTEFACTO[clave]),
            "estimadores": {
                nombre: [type(e).__name__, {k: repr(v) for k, v in e.get_params(deep=False).items()}]
                for nombre, e in _estimadores(clave).items()
            },
            "busqueda": [REJILLA_RF, N_PLIEGUES_CV] if clave == "clf" else None,
            "objetivo": inspect.getsource(_objetivo),
            "umbral_alta_demora_min": HIGH_DELAY_THRESHOLD_MIN,
            "preparacion": [inspect.getsource(f) for f in (_engineer_features, _complete_cases, _design_matrix)],
            "columnas_obligatorias": MODEL_FEATURE_COLS,
            "corte": DATE_CUTOFF,
        }
    )


def _guardar_modelo(clave: str, res: dict) -> dict | None:
    """Guarda el artefacto; devuelve su manifiesto, o None (avisando) si no se pudo escribir.

    Se escribe en un temporal y se renombra una sola vez: son cientos de MB, y una interrupción a medias (disco lleno,
    `docker compose stop`, el límite de memoria) no puede llevarse por delante el modelo que ya valía.
    """
    ruta = _ruta_artefacto(clave)
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with _CANDADO_GUARDADO:
            return model_manifest.guardar_artefacto(ruta, res["artefacto"], res["datos"], esquema=_esquema(clave))
    except Exception as e:
        st.warning(f"El modelo se entrenó pero no se pudo guardar en disco ({type(e).__name__}: {e}).")
        return None


def _forma_inesperada(artefacto, clave: str) -> str | None:
    """Por qué el objeto cargado no sirve a la pantalla, o None. La huella dice con qué código se guardó, no qué hay
    dentro; sin esto, un estimador distinto llegaba hasta `estimators_` y el `AttributeError` salía de la sección."""
    if not isinstance(artefacto, dict):
        return f"es {type(artefacto).__name__} y se esperaba un diccionario"
    faltan = CLAVES_ARTEFACTO[clave] - set(artefacto)
    if faltan:
        return f"falta {', '.join(sorted(faltan))}"
    for nombre, esperado in _estimadores(clave).items():
        if type(artefacto[nombre]) is not type(esperado):
            return f"`{nombre}` es {type(artefacto[nombre]).__name__} y se esperaba {type(esperado).__name__}"
        try:
            check_is_fitted(artefacto[nombre])
        except Exception:
            return f"`{nombre}` está sin ajustar"
    for nombre, tipo in (("importances", pd.Series), ("categorias", dict), ("feature_names", list)):
        if not isinstance(artefacto[nombre], tipo):
            return f"`{nombre}` es {type(artefacto[nombre]).__name__} y se esperaba {tipo.__name__}"
    return None


@st.cache_resource(show_spinner="Cargando el modelo guardado en disco...", max_entries=len(ARTEFACTOS))
def _leer_artefacto(ruta: str, clave: str, huella: tuple, esquema: str):
    """(artefacto, manifiesto, problemas). Se verifica antes de deserializar el modelo. `huella` (fecha y tamaño de los
    dos archivos) invalida la caché cuando cambian, sin recalcular el sha256 de cientos de MB en cada rerun."""
    problemas = model_manifest.verificar_artefacto(ruta, esquema)
    if problemas:
        return None, None, problemas
    try:
        artefacto = model_manifest.cargar_artefacto(ruta)
        motivo = _forma_inesperada(artefacto, clave)
        if motivo:
            return None, None, [f"el artefacto no tiene la estructura esperada ({motivo})"]
        manifiesto = model_manifest.leer_manifiesto(ruta)
        manifiesto["notas"] = [model_manifest.NOTAS[c].format(**v) for c, v in model_manifest.anotar(ruta)]
    except Exception as e:
        return None, None, [f"no se pudo deserializar: {type(e).__name__}: {e}"]
    return artefacto, manifiesto, []


def _filas_de_evaluacion(d: pd.DataFrame, categorias: dict, timestamp_max: str) -> tuple[pd.DataFrame, int]:
    """Filas con las que se puede evaluar un modelo guardado: SOLO las posteriores a su último dato de entrenamiento.

    Repetir la partición 80/20 sobre los datos de hoy metería en la prueba filas con las que el modelo se ajustó (la
    base crece y el corte avanza), y las métricas saldrían infladas sin que nada lo avisara. Se excluyen además las
    filas con un nivel categórico que el modelo no vio (un corredor o clima nuevo), que se codificarían en silencio como
    el nivel de referencia; se devuelve cuántas son.
    """
    d = _complete_cases(d)
    d = d[d["timestamp"] > pd.Timestamp(timestamp_max)].sort_values("timestamp", kind="stable")
    conocidas = np.ones(len(d), dtype=bool)
    for columna, niveles in categorias.items():
        conocidas &= d[columna].isin(niveles).to_numpy()
    return d[conocidas], int((~conocidas).sum())


def _matriz_del_modelo(d: pd.DataFrame, artefacto: dict) -> pd.DataFrame:
    """Matriz de diseño con las columnas y el escalado del entrenamiento. No sirve `_design_matrix`: su `drop_first`
    quitaría el primer nivel presente en ESTAS filas, que no tiene por qué ser el de referencia del modelo."""
    X = pd.get_dummies(d[CAT_COLS + NUM_COLS + OTHER_COLS], columns=CAT_COLS)
    X = X.reindex(columns=artefacto["feature_names"], fill_value=False)
    X[NUM_COLS] = artefacto["scaler"].transform(X[NUM_COLS])
    return X


def _evaluar_guardado(clave: str, artefacto: dict, manifiesto: dict, d: pd.DataFrame) -> tuple[dict | None, str]:
    """(resultado con la misma forma que `_fit_*`, "") o (None, por qué no se puede evaluar)."""
    hasta = manifiesto["datos"]["timestamp_max"]
    prueba, sin_nivel = _filas_de_evaluacion(d, artefacto["categorias"], hasta)
    horas = prueba["timestamp"].dt.floor("h").nunique()
    if horas < MIN_HORAS_EVALUACION:
        return None, (
            f"Posteriores a su entrenamiento ({_fecha(hasta)}) hay {len(prueba):,} mediciones evaluables en {horas} "
            f"horas distintas y hacen falta al menos {MIN_HORAS_EVALUACION} (un ciclo diario). No se muestran métricas: "
            "evaluarlo con filas anteriores sería medirlo con datos que ya vio. Espera a que haya más o reentrena."
        )
    X = _matriz_del_modelo(prueba, artefacto)
    res = {
        "n_train": manifiesto["datos"]["filas"],
        "n_test": len(prueba),
        "rango_prueba": _rango(prueba),
        "sin_nivel": sin_nivel,
        "importances": artefacto["importances"],
        "model": artefacto["model"],
        "feature_names": artefacto["feature_names"],
    }
    if clave == "clf":
        y = _objetivo(clave, prueba)
        if len(np.unique(y)) < 2:
            return None, (
                f"Las {len(prueba):,} mediciones posteriores a su entrenamiento ({_fecha(hasta)}) son de una sola "
                "clase: no hay con qué calcular el AUC. Espera a que haya más o reentrena."
            )
        res |= {
            "y_test": y,
            "prob_logit": artefacto["logit"].predict_proba(X)[:, 1],
            "prob_rf": artefacto["model"].predict_proba(X)[:, 1],
            "best_max_features": artefacto["best_max_features"],
            "cv_auc": artefacto["cv_auc"],
        }
    else:
        y = _objetivo(clave, prueba)
        pred_lm, pred_gbr = artefacto["lm"].predict(X), artefacto["model"].predict(X)
        res |= {
            "y_test": y,
            "pred_lm": pred_lm,
            "pred_gbr": pred_gbr,
            "metrics_lm": _metricas_regresion(y, pred_lm),
            "metrics_gbr": _metricas_regresion(y, pred_gbr),
        }
    return res, ""


@st.cache_resource(show_spinner="Evaluando el modelo guardado...", max_entries=len(ARTEFACTOS))
def _evaluar_en_cache(clave: str, ruta: str, huella: tuple, d: pd.DataFrame, _artefacto: dict, _manifiesto: dict):
    """`_evaluar_guardado` una sola vez por modelo y datos: sin caché, predecir con el bosque toda la ventana posterior
    al corte se repetía en cada clic de la pantalla. El artefacto no se hashea; lo identifica `huella`, así que un
    modelo nuevo se vuelve a evaluar."""
    return _evaluar_guardado(clave, _artefacto, _manifiesto, d)


def _fecha(iso: str) -> str:
    return f"{pd.Timestamp(iso):%Y-%m-%d %H:%M} UTC"


def _texto_artefacto(clave: str, manifiesto: dict) -> str:
    """Procedencia del modelo guardado, toda leída de su manifiesto."""
    datos, origen = manifiesto["datos"], manifiesto["procedencia"]
    fuentes = ", ".join(f"{NOMBRE_FUENTE.get(f, f)} {n:,}" for f, n in datos["filas_por_fuente"].items())
    return (
        f"`models/{ARTEFACTOS[clave]}`, entrenado el {_fecha(origen['ejecutado_utc'])} (commit {origen['commit']}) con "
        f"{datos['filas']:,} filas de {_fecha(datos['timestamp_min'])} a {_fecha(datos['timestamp_max'])} "
        f"(filas por fuente: {fuentes})."
    )


def _rango(d: pd.DataFrame) -> tuple[str, str]:
    """Primera y última marca de tiempo de las filas de prueba."""
    return d["timestamp"].min().isoformat(), d["timestamp"].max().isoformat()


def _texto_particion(res: dict) -> str:
    """Con cuántas filas se entrenó, con cuántas se evalúa y de cuándo son estas; igual en las dos secciones.

    Una sola redacción para el modelo recién entrenado y el leído de disco. Antes había dos, y en la misma sesión el
    aviso de una sección cambiaba de palabras, con las mismas cifras, al entrenar la otra (el rerun ya la leía de
    disco). «Las más antiguas / las posteriores» es cierto en los dos casos.
    """
    desde, hasta = res["rango_prueba"]
    return (
        f"Partición cronológica: {res['n_train']:,} train (las más antiguas) / {res['n_test']:,} test (las posteriores, "
        f"de {_fecha(desde)} a {_fecha(hasta)})"
    )


def _marca_de_sesion(clave: str) -> str:
    return f"pm_trained_{clave}"


def _rotulo_entrenar(clave: str) -> str:
    return f"▶ Entrenar y mostrar: {SECCIONES[clave][0]}"


def _rotulo_reentrenar(clave: str) -> str:
    return f"↻ Reentrenar: {SECCIONES[clave][0]}"


def _en_prosa(rotulo: str) -> str:
    """Rótulo de un botón citado dentro de un párrafo, sin salto de línea posible entre el icono y la primera palabra: a
    1920 px el «▶» quedaba solo al final de una línea. Solo cambia ese espacio por uno duro; el botón no se toca."""
    return rotulo.replace(" ", "\u00a0", 1)


def _que_hacer_con_el_rechazado(clave: str) -> str:
    """Qué se espera de quien lee un rechazo. El rótulo sale de la misma función que pinta el botón, para que no manden
    pulsar algo que en pantalla se llama de otra manera. Si la sección ya se había pedido en la sesión no hay botón que
    pulsar: se entrena en este mismo momento, y se dice así. El coste no se repite: va junto al botón."""
    if st.session_state.get(_flag(clave)):
        return (
            "Como esta sección ya se pidió en esta sesión, se entrena de nuevo ahora; al guardarse, el modelo nuevo "
            "**sustituye** el artefacto guardado."
        )
    return (
        f"Hay que rehacerlo: pulsa **{_en_prosa(_rotulo_entrenar(clave))}**, aquí debajo. El modelo nuevo **sustituye** el "
        "artefacto guardado."
    )


def _resultado(clave: str, d: pd.DataFrame, ajustar) -> dict | None:
    """Resultado que se enseña en la sección: el modelo guardado si es válido; si no, uno recién entrenado cuando se
    pide. None si no hay nada que enseñar."""
    ruta = _ruta_artefacto(clave)
    reentrenar = _rotulo_reentrenar(clave)
    if model_manifest.existe_artefacto(ruta):
        huella = model_manifest.huella_archivos(ruta)
        artefacto, manifiesto, problemas = _leer_artefacto(str(ruta), clave, huella, _esquema(clave))
        if problemas:
            st.error(
                f"Hay un modelo guardado en `models/{ARTEFACTOS[clave]}`, pero **no se usa**: "
                + "; ".join(problemas)
                + ". "
                + _que_hacer_con_el_rechazado(clave)
            )
        else:
            cabecera = st.empty()  # la procedencia va encima del botón aunque se sepa después si se reentrena
            if not st.button(reentrenar, key=f"pm_retrain_{clave}"):
                return _mostrar_guardado(cabecera, clave, huella, artefacto, manifiesto, d)
            ajustar.clear()  # sin esto, «Reentrenar» con los mismos datos devolvería el objeto cacheado
            return _entrenar_y_guardar(clave, d, ajustar)
    elif not st.session_state.get(_flag(clave)):
        st.info("**No hay ningún modelo guardado** para esta sección. Se entrena al pulsar el botón.")
    if not _solicitado(clave):
        return None
    # Solo se llega con «Reentrenar» pulsado aquí si no se pudo guardar: sin artefacto, el ajuste sigue en caché.
    if st.session_state.get(f"pm_retrain_{clave}"):
        ajustar.clear()
    res = _entrenar_y_guardar(clave, d, ajustar)
    st.button(reentrenar, key=f"pm_retrain_{clave}")
    return res


def _mostrar_guardado(cabecera, clave: str, huella: tuple, artefacto: dict, manifiesto: dict, d: pd.DataFrame):
    """Procedencia y evaluación del modelo de disco. Un fallo al preparar la entrada o predecir se dice en la sección:
    la comprobación del esquema no puede preverlo todo y una excepción se llevaba las pestañas de detrás."""
    try:
        res, motivo = _evaluar_en_cache(clave, str(_ruta_artefacto(clave)), huella, d, artefacto, manifiesto)
        procedencia = _texto_artefacto(clave, manifiesto)
    except Exception as e:
        cabecera.error(
            f"El modelo guardado en `models/{ARTEFACTOS[clave]}` **no se pudo evaluar** ({type(e).__name__}: {e}). "
            f"Hay que rehacerlo: pulsa **{_en_prosa(_rotulo_reentrenar(clave))}**, aquí debajo. El modelo nuevo **sustituye** el "
            "artefacto guardado."
        )
        return None
    if st.session_state.get(_marca_de_sesion(clave)) == huella:
        cabecera.info("💾 **Entrenado en esta sesión y guardado.** " + procedencia)
    else:
        cabecera.info(
            "💾 **Modelo cargado de disco, no se ha reentrenado.** "
            + procedencia
            + " La base ha podido crecer desde entonces: solo se evalúa con mediciones posteriores a su último dato de "
            "entrenamiento."
        )
    if manifiesto["notas"]:
        st.caption(f"Nota: {'; '.join(manifiesto['notas'])}. Manda el manifiesto que va dentro del modelo.")
    if res is None:
        st.warning(motivo)
    elif res["sin_nivel"]:
        st.caption(
            f"{res['sin_nivel']:,} mediciones posteriores quedan fuera de la evaluación: traen un corredor, fuente o "
            "clima que el modelo no vio al entrenar."
        )
    return res


def _entrenar_y_guardar(clave: str, d: pd.DataFrame, ajustar) -> dict:
    res = ajustar(d)
    manifiesto = _guardar_modelo(clave, res)
    if manifiesto:
        ajustar.clear()  # el siguiente rerun lee el de disco: no tener dos copias de un bosque de cientos de MB
        _leer_artefacto.clear()  # ni el modelo sustituido retenido en las cachés de carga y evaluación
        _evaluar_en_cache.clear()
        st.session_state[_marca_de_sesion(clave)] = model_manifest.huella_archivos(_ruta_artefacto(clave))
        st.info("💾 **Entrenado en esta sesión y guardado.** " + _texto_artefacto(clave, manifiesto))
    return res


# --------------------------------------------------------------------------
# Clasificación: mobility_level
# --------------------------------------------------------------------------

# Los modelos ajustados se guardan con cache_resource (el objeto tal cual) y no con
# cache_data (que guarda una copia serializada de lo que devuelve: con un Random Forest de
# 300 árboles eso duplicaba cientos de MB). max_entries=1: si los datos cambian, la entrada
# nueva REEMPLAZA a la anterior en vez de acumularse. Las funciones _fit_* no modifican su
# resultado y las render_* solo lo leen, así que compartir el objeto es seguro.
_CACHE_MODELO = dict(max_entries=1)
# Pliegues de la validación cruzada temporal con que se elige max_features del Random Forest.
N_PLIEGUES_CV = 5
REJILLA_RF = {"max_features": ["sqrt", "log2", 0.3, 0.5]}


@st.cache_resource(show_spinner="Entrenando clasificador (regresión logística + Random Forest)...", **_CACHE_MODELO)
def _fit_classification(d: pd.DataFrame):
    d, es_entrenamiento = _particion_cronologica(_complete_cases(d))
    X = _design_matrix(d)
    y = _objetivo("clf", d)

    X_train, X_test = X[es_entrenamiento], X[~es_entrenamiento]
    y_train, y_test = y[es_entrenamiento], y[~es_entrenamiento]

    estimadores = _estimadores("clf")
    scaler, logit, rf = estimadores["scaler"], estimadores["logit"], estimadores["model"]
    X_train_s, X_test_s = X_train.copy(), X_test.copy()
    X_train_s[NUM_COLS] = scaler.fit_transform(X_train[NUM_COLS])
    X_test_s[NUM_COLS] = scaler.transform(X_test[NUM_COLS])

    logit.fit(X_train_s, y_train)
    prob_logit = logit.predict_proba(X_test_s)[:, 1]

    grid = GridSearchCV(
        rf,
        REJILLA_RF,
        scoring="roc_auc",
        cv=TimeSeriesSplit(
            N_PLIEGUES_CV
        ),  # pliegues en orden de filas: validan con filas posteriores (como mucho un ciclo compartido)
        n_jobs=-1,
    )
    grid.fit(X_train_s, y_train)
    rf_best = grid.best_estimator_
    prob_rf = rf_best.predict_proba(X_test_s)[:, 1]

    importances = pd.Series(rf_best.feature_importances_, index=X.columns).sort_values(ascending=False)

    return {
        "y_test": y_test,
        "prob_logit": prob_logit,
        "prob_rf": prob_rf,
        "best_max_features": grid.best_params_["max_features"],
        "cv_auc": grid.best_score_,
        "importances": importances,
        "n_train": len(X_train),
        "n_test": len(X_test),
        "rango_prueba": _rango(d[~es_entrenamiento]),
        "model": rf_best,
        "feature_names": list(X.columns),
        "datos": model_manifest.resumen_datos(d[es_entrenamiento]),
        "artefacto": {
            "model": rf_best,
            "logit": logit,
            "scaler": scaler,
            "feature_names": list(X.columns),
            "categorias": _categorias(d[es_entrenamiento]),
            "best_max_features": grid.best_params_["max_features"],
            "cv_auc": grid.best_score_,
            "importances": importances,
        },
    }


# --- Dibujo del árbol: tamaño medido, no a ojo --------------------------------------------------------------------
# Antes la figura era fija (20x10 pulgadas, letra de 9 pt, fondo blanco): para un árbol de 3 niveles era mucho
# papel, y el navegador la reducía al ancho del contenedor (0,22 a ventana estrecha, 0,71 a 1906 px) con lo que la
# letra quedaba en 2,8 y 8,9 px, sobre un bloque blanco en un tema oscuro. La letra de un árbol de sklearn solo
# depende de cuánto hay que separar los nodos, no de las pulgadas de la figura (si se agranda la figura se agranda
# la letra para llegar al mismo píxel final), así que lo que de verdad la decide es la anchura que necesitan las
# cajas de la fila más apretada. Esa anchura se MIDE dibujando una vez el árbol real y se usa para dimensionarlo.
# Colores del tema oscuro de Streamlit 1.69, medidos en el navegador (1.67 cambió los de 1.57, rgb(14,17,23) y
# rgb(250,250,250)). El tema no se puede leer desde Python, así que al subir Streamlit hay que volver a medirlos.
FONDO_ARBOL = "#171614"  # el fondo de la página, rgb(23,22,20): sin bloque de otro color
TRAZO_ARBOL = "#edebe8"  # flechas y etiquetas Verdadero/Falso: el negro por defecto desaparece sobre ese fondo
DPI_ARBOL = 100
# Ancho al que se dibuja la figura: el del contenedor con la ventana ancha medida en la app (1402 px con una
# ventana de 1906 px). A ese ancho el navegador casi no reescala; en uno más estrecho reduce imagen y letra juntas.
ANCHO_ARBOL_PX = 1400
TEXTO_MIN_PX = 10  # tamaño de letra final por debajo del cual el árbol deja de leerse cómodamente
MARGEN_ARBOL = 1.15  # holgura entre cajas contiguas, para que no se toquen
ANCHO_NOMBRE_ARBOL = 10  # los nombres de variable se parten por «_» para que una caja no sea tan ancha como el nombre
# «Movilidad normal» (16 caracteres) era la línea más ancha de las hojas; «Normal» la deja en la de «Alta demora»
# (11) y a 3 niveles sube la letra final de ~9 a ~12 px a 1402 px de contenedor (medido). El pie lo aclara.
CLASES_ARBOL = ["Normal", "Alta demora"]
_FUENTE_PRUEBA_ARBOL = 10.0
# Decimales de las proporciones y los umbrales de las cajas. Son 2 para que las cajas sean estrechas; las proporciones
# que a 2 decimales harían parecer puro un nodo que no lo es llevan los que hagan falta (_proporciones_sin_fingir_pureza).
DECIMALES_ARBOL = 2
# _png_arbol guarda con dpi 200 y recorte al contenido (bbox_inches="tight", pad 0,1 pulgadas por lado, el de
# matplotlib por defecto).
_PAD_RECORTE_IN = 0.2
PNG_DPI_ARBOL = 200
try:  # el tope con que st.image reduce las imágenes anchas (2 x 730 px); si Streamlit lo mueve, se usa el valor medido
    from streamlit.elements.lib.image_utils import MAXIMUM_CONTENT_WIDTH as ANCHO_MAX_IMAGEN_STREAMLIT
except ImportError:  # pragma: no cover
    ANCHO_MAX_IMAGEN_STREAMLIT = 1460
# Profundidad con que se abre el deslizador: 2 niveles se leen (>= TEXTO_MIN_PX) desde ~430 px de contenedor, es decir
# en cualquier ventana; con 3 hacen falta ~1200 px y un portátil de 1366 px (contenedor ~860) no llegaba.
PROFUNDIDAD_ARBOL_INICIAL = 2


def _envolver_nombre(nombre: str, ancho: int = ANCHO_NOMBRE_ARBOL) -> str:
    """Parte un nombre de variable por sus «_» en líneas de hasta `ancho` caracteres (sin cortar palabras)."""
    lineas: list[str] = []
    actual = ""
    for parte in nombre.split("_"):
        if actual and len(actual) + 1 + len(parte) > ancho:
            lineas.append(actual + "_")
            actual = parte
        else:
            actual = parte if not actual else actual + "_" + parte
    lineas.append(actual)
    return "\n".join(lineas)


def _proporciones_sin_fingir_pureza(proporciones) -> str | None:
    """Texto `[a, b]` con los decimales necesarios para que un nodo impuro no muestre ningún 0 ni 1, o None si a
    `DECIMALES_ARBOL` ya no lo muestra (se deja el texto de sklearn).

    Subir la `precision` de `plot_tree` no lo garantiza: con 3 decimales el nodo del 8 % del modelo real
    ([0.00033, 0.99967], que se sigue dividiendo) se leía `[0.0, 1.0]`, y en el bosque hay proporciones de 2,5e-5.
    Cualquier precisión fija tiene un caso que la supera; por eso los decimales salen de cada nodo. El margen de 1e-12
    separa un 0 o un 1 de verdad del ruido de coma flotante.
    """
    mixtas = [p for p in proporciones if 1e-12 < p < 1 - 1e-12]
    decimales = DECIMALES_ARBOL
    while any(round(float(p), decimales) in (0.0, 1.0) for p in mixtas):
        decimales += 1
    if decimales == DECIMALES_ARBOL:
        return None
    return "[" + ", ".join(f"{p:.{decimales}f}" for p in proporciones) + "]"


def _dibujar_arbol(arbol, feature_names: list[str], max_depth_view: int, figsize: tuple[float, float], fontsize: float):
    """Dibuja `arbol` en una figura nueva (sin pyplot, para no acumular figuras abiertas) y devuelve (fig, anotaciones).

    `label="none"` e `impurity=False` quitan los «samples =», «value =», «class =» y el gini: cada caja pasa de
    ~25 caracteres de ancho a ~12, que es lo que más devuelve en legibilidad (la leyenda va en el pie). Los
    colores de relleno de los nodos son los de sklearn y no se tocan.
    """
    fig = Figure(figsize=figsize, dpi=DPI_ARBOL, facecolor=FONDO_ARBOL)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    anotaciones = plot_tree(
        arbol,
        max_depth=max_depth_view,
        feature_names=[_envolver_nombre(n) for n in feature_names],
        class_names=CLASES_ARBOL,
        filled=True,
        rounded=True,
        proportion=True,
        impurity=False,
        precision=DECIMALES_ARBOL,
        node_ids=True,  # solo para saber de qué nodo es cada caja; la línea «#n» se quita abajo, antes de medir
        label="none",
        fontsize=10,  # plot_tree exige un entero (y con None ajusta la letra sola); el tamaño real se fija abajo
        ax=ax,
    )
    ax.set_facecolor(FONDO_ARBOL)  # plot_tree hace ax.clear(), que restablece el color del tema claro
    for a in anotaciones:
        a.set_fontsize(fontsize)
        if a.get_text().startswith("#"):  # las cajas «(...)» y las etiquetas True/False no llevan número de nodo
            numero, *lineas = a.get_text().split("\n")
            proporciones = _proporciones_sin_fingir_pureza(arbol.tree_.value[int(numero[1:]), 0])
            if proporciones:
                lineas[-2] = proporciones  # la penúltima línea; la última es la clase
            a.set_text("\n".join(lineas))
        if a.arrow_patch is not None:
            a.arrow_patch.set_edgecolor(TRAZO_ARBOL)
        if a.get_bbox_patch() is None:  # las etiquetas Verdadero/Falso no tienen caja: sin esto salen en negro
            a.set_color(TRAZO_ARBOL)
    fig.canvas.draw()
    return fig, anotaciones


def _escala_necesaria(fig, anotaciones) -> tuple[float, float]:
    """Cuánto hay que agrandar (ancho, alto) la figura para que las cajas de una misma fila no se toquen.

    Las posiciones de sklearn son fracciones del eje y las cajas tienen tamaño fijo en píxeles, así que la
    separación entre dos cajas crece en proporción a la figura mientras que su tamaño no: la razón entre lo que
    ocupan (con holgura) y lo que las separa es el factor que falta. También se exige que las cajas de los
    extremos no se salgan, y que haya alto entre filas.
    """
    renderer = fig.canvas.get_renderer()
    ancho_fig, alto_fig = fig.bbox.width, fig.bbox.height
    filas: dict[float, list] = {}
    for a in anotaciones:
        caja = a.get_bbox_patch()
        if caja is None:
            continue
        e = caja.get_window_extent(renderer)
        filas.setdefault(round(((e.y0 + e.y1) / 2) / alto_fig, 3), []).append(e)

    razon_x = 1e-3
    for fila in filas.values():
        fila = sorted(fila, key=lambda e: e.x0 + e.x1)
        for izq, der in zip(fila, fila[1:]):
            separacion = (der.x0 + der.x1) / 2 - (izq.x0 + izq.x1) / 2
            razon_x = max(razon_x, MARGEN_ARBOL * (izq.width + der.width) / 2 / separacion)
        razon_x = max(razon_x, MARGEN_ARBOL * fila[0].width / 2 / ((fila[0].x0 + fila[0].x1) / 2))
        razon_x = max(razon_x, MARGEN_ARBOL * fila[-1].width / 2 / (ancho_fig - (fila[-1].x0 + fila[-1].x1) / 2))

    alturas = sorted(filas, reverse=True)
    alto_caja = max(e.height for fila in filas.values() for e in fila)
    paso = min((a - b for a, b in zip(alturas, alturas[1:])), default=1.0) * alto_fig
    razon_y = max(1e-3, MARGEN_ARBOL * alto_caja / paso)
    return razon_x, razon_y


def _plot_tree_figure(rf_model, feature_names: list[str], max_depth_view: int):
    """Dibuja el primer árbol del Random Forest, truncado a `max_depth_view` niveles, y devuelve (figura, info).

    El tamaño sale del árbol y de la profundidad pedida: se dibuja una vez en pequeño, se mide cuánto necesitan las
    cajas para no tocarse y se rehace a ese tamaño con una letra proporcional, de modo que el ancho final sea
    `ANCHO_ARBOL_PX`. `info` dice lo que de verdad se verá: píxeles de la imagen que sirve st.image (la de
    `_png_arbol`, reducida si pasa del tope) y de la letra, y desde qué ancho de contenedor la letra llega a
    `TEXTO_MIN_PX`.
    """
    arbol = rf_model.estimators_[0]
    fig, anotaciones = _dibujar_arbol(arbol, feature_names, max_depth_view, (8.0, 4.0), _FUENTE_PRUEBA_ARBOL)
    razon_x, razon_y = _escala_necesaria(fig, anotaciones)
    ancho_in, alto_in = fig.get_figwidth() * razon_x, fig.get_figheight() * razon_y
    k = ANCHO_ARBOL_PX / (ancho_in * DPI_ARBOL)  # figura Y letra crecen juntas: la disposición no cambia
    fontsize = _FUENTE_PRUEBA_ARBOL * k
    fig, _ = _dibujar_arbol(arbol, feature_names, max_depth_view, (ancho_in * k, alto_in * k), fontsize)

    imagen_in = fig.get_tightbbox(fig.canvas.get_renderer()).width + _PAD_RECORTE_IN
    imagen_px = imagen_in * DPI_ARBOL
    texto_nativo_px = fontsize * DPI_ARBOL / 72
    info = {
        "figsize": tuple(fig.get_size_inches()),
        "fontsize": fontsize,
        "imagen_px": imagen_px,  # ancho de la figura a escala 1 (base del cálculo de la letra)
        # Ancho de la imagen que sirve st.image: Streamlit reduce lo que pasa de MAXIMUM_CONTENT_WIDTH.
        "imagen_servida_px": min(imagen_px * PNG_DPI_ARBOL / DPI_ARBOL, ANCHO_MAX_IMAGEN_STREAMLIT),
        "texto_px": texto_nativo_px,  # letra a escala 1
        "png_ancho_px": imagen_px * PNG_DPI_ARBOL / DPI_ARBOL,  # ancho del PNG a tamaño natural (dpi de _png_arbol)
        "texto_en_contenedor": lambda contenedor_px: texto_nativo_px * contenedor_px / imagen_px,
        "contenedor_minimo_px": TEXTO_MIN_PX * imagen_px / texto_nativo_px,
        "profundidad_real": int(arbol.get_depth()),
        "hojas_reales": int(arbol.get_n_leaves()),
    }
    return fig, info


def _figura_roc(y_test, curvas: list[tuple[str, np.ndarray]]) -> go.Figure:
    """Curvas ROC en un área de dibujo CUADRADA y con la leyenda fuera de ella.

    Una ROC solo se lee bien si la diagonal de azar sale a 45°, y eso exige ejes 1:1. Antes el área medía 440x240 a
    1906 px de ventana (diagonal a 26°) y 175x240 a 1366 px (a 51°), porque la leyenda («Regresión logística
    (AUC=0.974)») se comía 265 de los 440 px del gráfico. `scaleanchor` fija la proporción 1:1 y `constrain="domain"`
    encoge el área (no estira los ejes) cuando el ancho no da. Los AUC ya no van en la leyenda: se dicen debajo, con
    la aclaración de qué miden.
    """
    fig = go.Figure()
    for nombre, prob in curvas:
        fpr, tpr, _ = roc_curve(y_test, prob)
        fig.add_trace(go.Scatter(x=fpr, y=tpr, mode="lines", name=nombre))
    fig.add_trace(go.Scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(dash="dash", color="gray"), name="Azar"))
    # «allow»: la marca «1» cae en el borde del área y, a 1024 px, Plotly la ocultaba por sobresalir.
    fig.update_xaxes(title="1 - Especificidad", range=[0, 1], constrain="domain", ticklabeloverflow="allow")
    fig.update_yaxes(title="Sensibilidad", range=[0, 1], scaleanchor="x", scaleratio=1, constrain="domain")
    fig.update_layout(
        title="Curva ROC (test)",
        template="plotly_dark",
        height=480,
        margin=dict(b=120),
        legend=dict(orientation="h", yanchor="top", y=-0.28, xanchor="center", x=0.5),
    )
    return fig


def _formatear_auc(valor: float) -> str:
    """AUC con 3 decimales, pero nunca «1.000» para un valor que no es exactamente 1.

    ≈0,9996 se redondeaba a 1.000, y un AUC presentado como perfecto invita a creer que el modelo lo es, justo lo
    contrario de lo que explica el aviso de esta pantalla. Si el redondeo llegaría a 1, se añaden decimales hasta que
    deje de hacerlo (con un tope: por debajo de 1e-12 de 1 es 1 a efectos prácticos).
    """
    texto = f"{valor:.3f}"
    decimales = 3
    while valor < 1 and float(texto) >= 1 and decimales < 12:
        decimales += 1
        texto = f"{valor:.{decimales}f}"
    return texto


def _texto_dos_auc(n_train: int, n_test: int) -> str:
    """Aclara que los dos AUC de la pantalla son medidas distintas del mismo modelo.

    Sin números dentro: el texto sigue siendo cierto cuando los datos cambian. Lo que sí se deriva del ajuste son
    las filas de cada parte y los pliegues. Tampoco dice «el 20 % más reciente»: con un modelo de disco el test es todo
    lo posterior a su entrenamiento, y la frase es la misma para los dos (ver `_texto_particion`).
    """
    return (
        "**Hay dos AUC y no miden lo mismo.** El de la tarjeta es la media de la validación cruzada temporal "
        f"({N_PLIEGUES_CV} pliegues) *dentro del entrenamiento* ({n_train:,} filas, las más antiguas): sirve para "
        "elegir `max_features` y no toca el test. El AUC de la curva ROC (justo bajo la gráfica) se calcula con el "
        f"modelo ya elegido sobre el *test* ({n_test:,} filas, las posteriores a las de entrenamiento), sin validación "
        "cruzada. Accuracy y Balanced Accuracy también son del test. No tienen por qué coincidir."
    )


def _texto_arbol(n_arboles: int, max_depth_rf, info: dict, max_depth_view: int) -> str:
    """Pie del árbol: qué es (uno de N, el primero), qué no es y cómo leer una caja, todo derivado del modelo."""
    limite = (
        "El Random Forest no tiene límite de profundidad: cada árbol crece hasta separar sus muestras"
        if max_depth_rf is None
        else f"Los árboles del Random Forest tienen como máximo {max_depth_rf} niveles"
    )
    return (
        f"**Qué es este árbol.** Es el primero de los {n_arboles} que forman el bosque (`estimators_[0]`), elegido por "
        "ser el primero, no por ser el mejor ni el más representativo; la predicción del modelo es el voto de todos, no "
        f"este árbol. {limite}: este tiene {info['profundidad_real']} niveles y {info['hojas_reales']:,} hojas, y el "
        f"deslizador solo recorta lo que se **dibuja** a los primeros {max_depth_view}; las cajas grises «(...)» son "
        "el resto del árbol, que no se ve.\n\n"
        "**Cómo leer una caja:** la regla (cumple → izquierda, «True»; no cumple → derecha), el % de las muestras de "
        "entrenamiento de este árbol que llegan a ella, la proporción `[Normal, Alta demora]` de esas muestras (con más "
        "decimales cuando redondear haría parecer pura una caja que no lo es) y la clase "
        "mayoritaria (`Normal` = «Movilidad normal»). El color es la clase y su intensidad, la pureza.\n\n"
        f"**Ojo con los umbrales** de {', '.join(f'`{c}`' for c in NUM_COLS)}: están en unidades estandarizadas (z, "
        "desviaciones típicas respecto a la media del entrenamiento), no en km, grados ni %, porque el bosque se entrena "
        "con las mismas columnas estandarizadas que la regresión logística.\n\n"
        f"**Tamaño de la letra (medido):** la imagen se sirve a {info['imagen_servida_px']:,.0f} px de ancho y el "
        f"navegador la ajusta al contenedor. Con {max_depth_view} niveles la letra mide ≈{info['texto_en_contenedor'](1400):.0f} px a "
        f"1400 px de contenedor. **Con {max_depth_view} niveles el texto se lee (≥{TEXTO_MIN_PX} px) si el contenedor "
        f"mide al menos ≈{info['contenedor_minimo_px']:,.0f} px de ancho.** En uno más estrecho el navegador reduce la "
        "imagen y la letra con ella: ensancha la ventana o descarga el PNG, que va a tamaño completo "
        f"({info['png_ancho_px']:,.0f} px de ancho)."
    )


def _texto_roc(n_test: int, auc_rf: float, auc_logit: float) -> str:
    """Pie de la ROC: los AUC del test y, después, cómo se lee la curva y qué sería un fallo.

    Las cifras solas no decían qué mide la curva, y sin la referencia del azar (0,5) un lector no sabe desde
    dónde un AUC es malo.
    """
    return (
        f"AUC en el test ({n_test:,} filas, sin validación cruzada): "
        f"Random Forest **{_formatear_auc(auc_rf)}** · Regresión logística **{_formatear_auc(auc_logit)}**.\n\n"
        "**Cómo se lee:** la curva enfrenta los verdaderos positivos (demoras detectadas) con los falsos positivos "
        "(falsas alarmas) al mover el umbral de decisión; cuanto más arriba a la izquierda, mejor. La diagonal es el "
        "azar (AUC 0,5): una curva pegada a ella (AUC ≈ 0,5) sería un mal modelo."
    )


def _texto_importancia_rf(importances: pd.Series, n_dibujadas: int) -> str:
    """Pie de las importancias del Random Forest (reducción media de impureza, `feature_importances_`).

    Se avisa del sesgo de la medida porque una barra larga invita a leer causa: este proyecto ya interpretó un
    efecto de la temperatura que era confusión por la ruta (`tools/analyze_weather_effect.py`).
    """
    return (
        "**Qué mide:** cuánto reduce de media cada columna la impureza (Gini) en los cortes del bosque, sobre el "
        f"entrenamiento. Se dibujan {n_dibujadas} de {len(importances)} columnas, que suman 1; la primera, "
        f"`{importances.idxmax()}`, se lleva el {importances.max():.1%}. **No es un efecto causal** (aquí un «efecto» "
        "de la temperatura resultó ser confusión por la ruta). Cada categórica se reparte en una columna por nivel "
        "(`get_dummies`): sumadas, las de muchos niveles atraen importancia por construcción. Mala señal: que mande "
        "algo que no se sabría antes de viajar."
    )


def _texto_confusion(cm: np.ndarray) -> str:
    """Pie de la matriz de confusión (filas = real, columnas = predicho, clase 1 = «Alta demora»).

    Se dice el umbral porque es fijo (0,5) mientras la ROC de arriba los recorre todos: sin decirlo, la matriz
    parece contradecir al AUC.
    """
    (tn, fp), (fn, tp) = cm
    texto = (
        f"La diagonal son los aciertos ({tn:,} normales y {tp:,} demoras detectadas); fuera quedan {fp:,} falsas "
        f"alarmas (arriba a la derecha) y {fn:,} demoras no detectadas (abajo a la izquierda), todo en filas del test. "
        "Usa el **umbral fijo de 0,5** sobre la probabilidad, no los umbrales que recorre la ROC. Sería malo ver mucho "
        "fuera de la diagonal, o una columna entera a cero: el modelo nunca predice esa clase."
    )
    for clase, total in zip(CLASES_ARBOL, (tn + fn, fp + tp)):
        if total == 0:
            texto += f" **Aquí ocurre:** nunca predice «{clase}»."
    return texto


def _corredores_principales(importances: pd.Series, d: pd.DataFrame, n: int = 2) -> list[str]:
    """Las columnas de `origin`/`destination` más importantes, como ejemplos de identidad del corredor.

    Los nombres se derivan de los valores que toman esas dos columnas (como los forma `get_dummies`). Filtrar por el
    prefijo `origin_`/`destination_` colaba la temperatura, la humedad y el grupo de clima de cada extremo, que no
    identifican a ningún corredor. Se exige importancia mayor que cero: una columna que el bosque no usa no puede
    ponerse de ejemplo de algo «informativo».
    """
    dummies = {f"{col}_{valor}" for col in ("origin", "destination") for valor in d[col].dropna().unique()}
    usadas = importances[importances > 0].sort_values(ascending=False)
    return [c for c in usadas.index if c in dummies][:n]


# «Casi perfecto» = menos de 1 de cada 100 pares (demora, no demora) del test mal ordenado.
AUC_CASI_PERFECTO = 0.99


def _texto_aviso_auc(auc_rf: float, rutas: list[str]) -> str:
    """Aviso de por qué el AUC del panel no debe leerse como capacidad de anticipar congestión.

    «Casi perfecto» solo se dice si lo es: se mira el AUC en el test del Random Forest, porque es el modelo del que
    salen las importancias de al lado (y los ejemplos) y porque el test es posterior en el tiempo; el de la validación
    cruzada mide dentro del entrenamiento y el de la logística es la línea base. El fondo del aviso no depende de la
    cifra: el bloque 5 confirmó que la etiqueta, al salir de un umbral de 20 min, es en buena medida un proxy de la
    longitud del trayecto.

    Sin `rutas` devuelve "" y no se muestra nada, en vez de dejar el aviso sin ejemplos: lo que afirma es que la
    identidad del corredor informa por sí sola, y si ninguna columna de corredor aporta al bosque eso no se sostiene.
    """
    if not rutas:
        return ""
    ejemplos = f"(p. ej. {', '.join(rutas)})"
    proxy = "Con ese umbral, «Alta demora» es en buena medida un proxy de la longitud del trayecto, más que una señal de congestión."
    if auc_rf >= AUC_CASI_PERFECTO:
        return (
            f"⚠️ El AUC casi perfecto del Random Forest ({_formatear_auc(auc_rf)} en el test) refleja que varios "
            "corredores caen sistemáticamente en un solo lado del umbral de 20 min (ver EDA del .Rmd): la identidad "
            f"del corredor {ejemplos} ya es muy informativa por sí sola. {proxy}"
        )
    return (
        f"⚠️ No leas el AUC del Random Forest ({_formatear_auc(auc_rf)} en el test) como capacidad de anticipar "
        f"congestión: la etiqueta sale de un umbral de 20 min y la identidad del corredor {ejemplos} ya informa sobre "
        f"ella por sí sola. {proxy}"
    )


def _png_arbol(fig) -> bytes:
    """PNG del árbol (dpi 200, recorte al contenido), a tamaño natural.

    Se genera una sola vez y los mismos bytes van a la pantalla y a la descarga, así que la descarga no cuesta un
    dibujo más: `st.image` los muestra (reduciendo el ancho si pasa de `ANCHO_MAX_IMAGEN_STREAMLIT`) y
    `st.download_button` los entrega sin reescalar.
    """
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=PNG_DPI_ARBOL, bbox_inches="tight", facecolor=fig.get_facecolor())
    return buf.getvalue()


def _huella_arbol(arbol, feature_names: list[str]) -> str:
    """Identifica lo que se dibuja (cortes, proporciones y nombres): vale igual para un modelo de disco que para uno
    recién entrenado, y cuesta milisegundos."""
    t = arbol.tree_
    h = hashlib.sha256("\0".join(feature_names).encode("utf-8"))
    for parte in (t.children_left, t.feature, t.threshold, t.value, t.n_node_samples):
        h.update(np.ascontiguousarray(parte).tobytes())
    return h.hexdigest()


@st.cache_resource(show_spinner="Dibujando el árbol...", max_entries=4)  # una por profundidad del deslizador
def _arbol_en_cache(huella: str, max_depth_view: int, _modelo, _feature_names: list[str]) -> tuple[bytes, dict]:
    """(PNG, medidas) del árbol de ejemplo. Dibujarlo son dos pasadas de matplotlib más el PNG a 200 dpi, y Streamlit
    ejecuta un desplegable aunque esté cerrado: con el modelo cargado de disco se pagaba en cada clic."""
    fig, info = _plot_tree_figure(_modelo, _feature_names, max_depth_view)
    return _png_arbol(fig), info


def render_classification(d: pd.DataFrame) -> None:
    st.subheader("🚦 Clasificación: `mobility_level`")
    st.caption(
        "`travel_time_min` se excluye de los predictores (fuga de datos: el umbral de "
        "20 min sobre esa variable define la etiqueta). Igual metodología que "
        f"`{RMD_PATH}`."
    )

    res = _resultado("clf", d, _fit_classification)
    if res is None:
        return
    y_test = res["y_test"]

    def summarize(prob, thr=0.5):
        pred = (prob >= thr).astype(int)
        return {
            "Accuracy": accuracy_score(y_test, pred),
            "Balanced Accuracy": balanced_accuracy_score(y_test, pred),
            "AUC": roc_auc_score(y_test, prob),
        }

    m_logit = summarize(res["prob_logit"])
    m_rf = summarize(res["prob_rf"])

    c1, c2, c3 = st.columns(3)
    c1.metric("Accuracy — Random Forest", f"{m_rf['Accuracy']:.1%}", f"vs {m_logit['Accuracy']:.1%} logística")
    c2.metric("Balanced Accuracy — RF", f"{m_rf['Balanced Accuracy']:.1%}")
    c3.metric(
        "AUC (CV temporal) — RF",  # corto a propósito: con los pliegues se recortaba a 1024 px
        _formatear_auc(res["cv_auc"]),
        help=(
            f"max_features óptimo: {res['best_max_features']}. Media del AUC en los {N_PLIEGUES_CV} pliegues de "
            "TimeSeriesSplit dentro del entrenamiento; no usa el test (el AUC de la curva ROC sí)."
        ),
    )
    st.caption(_texto_dos_auc(res["n_train"], res["n_test"]))

    n_alta = int(y_test.sum())
    n_total = len(y_test)
    st.info(f"{_texto_particion(res)} · {n_alta}/{n_total} ({n_alta/n_total:.1%}) en 'Alta demora'.", icon="ℹ️")

    col_roc, col_imp = st.columns(2)

    with col_roc:
        fig = _figura_roc(y_test, [("Random Forest", res["prob_rf"]), ("Regresión logística", res["prob_logit"])])
        st.plotly_chart(fig, width="stretch")
        st.caption(_texto_roc(res["n_test"], m_rf["AUC"], m_logit["AUC"]))

    with col_imp:
        top = res["importances"].head(12).sort_values()
        fig = go.Figure(go.Bar(x=top.values, y=top.index, orientation="h", marker_color="#2c7fb8"))
        # en dos líneas: a 1024 px la media columna no da para el título en una
        fig.update_layout(title="Importancia de variables<br>Random Forest", template="plotly_dark", height=420)
        st.plotly_chart(fig, width="stretch")
        st.caption(_texto_importancia_rf(res["importances"], len(top)))

    with st.expander("Matriz de confusión — Random Forest"):
        pred_rf = (res["prob_rf"] >= 0.5).astype(int)
        cm = confusion_matrix(y_test, pred_rf, labels=[0, 1])
        cm_df = pd.DataFrame(
            cm,
            index=["Real: Movilidad normal", "Real: Alta demora"],
            columns=["Pred: Movilidad normal", "Pred: Alta demora"],
        )
        st.dataframe(cm_df, width="stretch")
        st.caption(_texto_confusion(cm))

    aviso = _texto_aviso_auc(m_rf["AUC"], _corredores_principales(res["importances"], d))
    if aviso:
        st.caption(aviso)

    with st.expander("🌳 Expresión gráfica del Random Forest (árbol de ejemplo)"):
        max_depth_view = st.slider(
            "Profundidad a mostrar",
            2,
            5,
            PROFUNDIDAD_ARBOL_INICIAL,
            key="pm_tree_depth",
            help="Solo limita lo que se dibuja; el árbol entrenado internamente es más profundo.",
        )
        huella = _huella_arbol(res["model"].estimators_[0], res["feature_names"])
        png, info_arbol = _arbol_en_cache(huella, max_depth_view, res["model"], res["feature_names"])
        st.image(png, width="stretch")
        st.download_button(
            f"⬇️ Descargar el árbol en PNG a tamaño completo ({info_arbol['png_ancho_px']:,.0f} px de ancho)",
            png,
            file_name=f"arbol_rf_{max_depth_view}_niveles.png",
            mime="image/png",
            key="pm_tree_png",
            on_click="ignore",
            help=(
                f"En pantalla la imagen se ajusta al ancho de la ventana; con {max_depth_view} niveles el texto llega a "
                f"{TEXTO_MIN_PX} px desde ≈{info_arbol['contenedor_minimo_px']:,.0f} px de contenedor. El archivo no se "
                "reescala."
            ),
        )
        st.caption(_texto_arbol(len(res["model"].estimators_), res["model"].max_depth, info_arbol, max_depth_view))


# --------------------------------------------------------------------------
# Regresión: travel_time_min
# --------------------------------------------------------------------------


@st.cache_resource(show_spinner="Entrenando regresores (lineal + Gradient Boosting)...", **_CACHE_MODELO)
def _fit_regression(d: pd.DataFrame):
    d, es_entrenamiento = _particion_cronologica(_complete_cases(d))
    X = _design_matrix(d)
    y = _objetivo("reg", d)

    X_train, X_test = X[es_entrenamiento], X[~es_entrenamiento]
    y_train, y_test = y[es_entrenamiento], y[~es_entrenamiento]

    estimadores = _estimadores("reg")
    scaler, lm, gbr = estimadores["scaler"], estimadores["lm"], estimadores["model"]
    X_train_s, X_test_s = X_train.copy(), X_test.copy()
    X_train_s[NUM_COLS] = scaler.fit_transform(X_train[NUM_COLS])
    X_test_s[NUM_COLS] = scaler.transform(X_test[NUM_COLS])

    lm.fit(X_train_s, y_train)
    pred_lm = lm.predict(X_test_s)

    gbr.fit(X_train_s, y_train)
    pred_gbr = gbr.predict(X_test_s)

    importances = pd.Series(gbr.feature_importances_, index=X.columns).sort_values(ascending=False)

    return {
        "n_train": len(X_train),
        "n_test": len(X_test),
        "rango_prueba": _rango(d[~es_entrenamiento]),
        "y_test": y_test,
        "pred_lm": pred_lm,
        "pred_gbr": pred_gbr,
        "metrics_lm": _metricas_regresion(y_test, pred_lm),
        "metrics_gbr": _metricas_regresion(y_test, pred_gbr),
        "importances": importances,
        "datos": model_manifest.resumen_datos(d[es_entrenamiento]),
        "artefacto": {
            "model": gbr,
            "lm": lm,
            "scaler": scaler,
            "feature_names": list(X.columns),
            "categorias": _categorias(d[es_entrenamiento]),
            "importances": importances,
        },
    }


def _metricas_regresion(y_test, pred) -> dict:
    return {
        "RMSE": float(np.sqrt(np.mean((pred - y_test) ** 2))),
        "MAE": float(mean_absolute_error(y_test, pred)),
        "R2": float(r2_score(y_test, pred)),
    }


def _texto_regresion(lineal: dict, gbr: dict) -> str:
    """Explica RMSE, MAE y R² en sus unidades y compara el Gradient Boosting con la línea base.

    La referencia de 1,25 es el cociente RMSE/MAE de unos errores normales (√(π/2)): se usa en vez de un umbral
    inventado para decir cuándo el RMSE «es mucho mayor» que el MAE.
    """
    cociente = f"{gbr['RMSE'] / gbr['MAE']:.2f} veces" if gbr["MAE"] > 0 else "no definido (MAE 0)"
    antes, despues = f"{lineal['MAE']:.2f}", f"{gbr['MAE']:.2f}"
    if antes == despues:
        cambio = f"deja el MAE igual ({despues} min)"
    else:
        verbo = "baja" if gbr["MAE"] < lineal["MAE"] else "**empeora**: sube"
        cambio = f"{verbo} el MAE de {antes} a {despues} min"
    texto = (
        "**En minutos:** MAE es el error medio; RMSE pesa más los errores grandes (con errores normales rondaría 1,25 "
        f"veces el MAE; en el Gradient Boosting es {cociente}: mucho más delata unos pocos muy malos). R² es la "
        "fracción de la varianza explicada; **negativo = peor que predecir siempre la media** del test.\n\n"
        f"Frente a la línea base lineal, el Gradient Boosting {cambio}, con R² {gbr['R2']:.3f} frente a "
        f"{lineal['R2']:.3f}."
    )
    for nombre, m in (("la regresión lineal", lineal), ("el Gradient Boosting", gbr)):
        if m["R2"] < 0:
            texto += f" **Aquí {nombre} tiene R² negativo.**"
    return texto


def _texto_real_vs_predicho() -> str:
    """Cómo leer la nube: lo que delata un mal ajuste es su forma, no cuánto se dispersa."""
    return (
        "Cada punto es una medición del test; la línea roja discontinua es la predicción perfecta. Más que la "
        "dispersión, mira la **forma**: un abanico que se abre (el error crece con la duración), una curva (falta un "
        "término no lineal) o una nube horizontal (predice la media pase lo que pase) son malos resultados."
    )


def _texto_importancia_gbr(importances: pd.Series, n_dibujadas: int) -> str:
    """Pie de las importancias del Gradient Boosting.

    `feature_importances_` aquí es la reducción del error cuadrático en los cortes, promediada sobre los árboles
    (no la Gini del clasificador, y tampoco una permutación sobre el test).
    """
    return (
        "**Qué mide:** cuánto reduce cada columna el error cuadrático en los cortes, promediado entre los árboles, "
        f"sobre el entrenamiento. Se dibujan {n_dibujadas} de {len(importances)} columnas, que suman 1; la primera, "
        f"`{importances.idxmax()}`, se lleva el {importances.max():.1%}. **No es un efecto causal** ni dice si la "
        "variable alarga o acorta el viaje; las categóricas se reparten por niveles (`get_dummies`) y con muchos "
        "atraen importancia por construcción. Mala señal: que mande algo que no se sabría antes de viajar."
    )


def _nube_bajo_demanda(res: dict) -> None:
    """Nube «real vs. predicho» del Gradient Boosting, solo si se pide.

    Lleva un punto SVG por fila del test, que crece con la base. Con el modelo leído de disco se pintaba en cada
    apertura, sin pedirlo y aun con la pestaña oculta (Streamlit ejecuta todas), y el navegador se quedaba congelado
    unos segundos. Se usa un interruptor porque su cuerpo no corre apagado, al contrario que el de una pestaña o un
    expander plegado. No se dibuja una muestra: quien lo pide ve todas las mediciones.
    """
    # El conteo va en el pie y no en el rótulo: Streamlit recorta el rótulo con puntos suspensivos, sin `title` que lo
    # rescate, y en columnas estrechas (medido a 1100 px y menos) se perdía justo la cifra que avisa del coste.
    if not st.toggle("Dibujar la nube", key="pm_reg_nube"):
        st.caption(
            f"La nube real vs. predicho tiene {len(res['y_test']):,} puntos, uno por cada medición del test, y no se "
            "dibuja al abrir: con muchos, el navegador se queda unos segundos sin responder."
        )
        return
    fig = go.Figure(
        go.Scatter(
            x=res["y_test"],
            y=res["pred_gbr"],
            mode="markers",
            marker=dict(color="#2c7fb8", opacity=0.25, size=5),
            name="Predicciones",
        )
    )
    lims = [float(min(res["y_test"])), float(max(res["y_test"]))]
    fig.add_trace(go.Scatter(x=lims, y=lims, mode="lines", line=dict(color="red", dash="dash"), name="Ideal"))
    fig.update_layout(
        title="Gradient Boosting: real vs. predicho",
        xaxis_title="Real (min)",
        yaxis_title="Predicho (min)",
        template="plotly_dark",
        height=420,
    )
    st.plotly_chart(fig, width="stretch")
    st.caption(_texto_real_vs_predicho())


def render_regression(d: pd.DataFrame) -> None:
    st.subheader("⏱️ Regresión: `travel_time_min`")
    st.caption("`mobility_level` se excluye de los predictores (es función determinista del propio target).")

    res = _resultado("reg", d, _fit_regression)
    if res is None:
        return
    st.info(f"{_texto_particion(res)}.", icon="ℹ️")

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Regresión lineal (línea base)**")
        m = res["metrics_lm"]
        st.write(f"RMSE: `{m['RMSE']:.2f}` · MAE: `{m['MAE']:.2f}` · R²: `{m['R2']:.3f}`")
    with c2:
        st.markdown("**Gradient Boosting**")
        m = res["metrics_gbr"]
        st.write(f"RMSE: `{m['RMSE']:.2f}` · MAE: `{m['MAE']:.2f}` · R²: `{m['R2']:.3f}`")

    st.caption(_texto_regresion(res["metrics_lm"], res["metrics_gbr"]))

    col_scatter, col_imp = st.columns(2)

    with col_scatter:
        _nube_bajo_demanda(res)

    with col_imp:
        top = res["importances"].head(12).sort_values()
        fig = go.Figure(go.Bar(x=top.values, y=top.index, orientation="h", marker_color="#d95f02"))
        fig.update_layout(title="Importancia de variables<br>Gradient Boosting", template="plotly_dark", height=420)
        st.plotly_chart(fig, width="stretch")
        st.caption(_texto_importancia_gbr(res["importances"], len(top)))


# --------------------------------------------------------------------------
# Forecasting horario (extensión temporal)
# --------------------------------------------------------------------------


# Horas seguidas de un hueco que se interpolan (para el ajuste y para la línea dibujada).
MAX_HUECO_HORAS = 3


@st.cache_resource(show_spinner="Ajustando el modelo de series temporales...", **_CACHE_MODELO)
def _fit_temporal(d: pd.DataFrame, max_gap_hours: int = MAX_HUECO_HORAS):
    s = forecasting.hourly_share(
        d.assign(alta=(d["mobility_level"] == "Alta demora").astype(int)).set_index("timestamp")["alta"]
    )

    # A diferencia del fill(down) del .Rmd (que arrastra el valor plano sobre huecos de varios
    # días), las horas sin dato NO se rellenan más allá de `max_gap_hours` consecutivas: quedan
    # como NaN y el modelo de espacio de estados las trata como datos faltantes.
    #
    # La serie se modela ENTERA (con sus huecos como NaN), no "el bloque continuo más reciente":
    # `resample("1h")` crea un índice horario REGULAR, así que la diferencia entre horas consecutivas
    # es siempre 1 h y nunca se parte en bloques. Dividir por los huecos reales dejaría, con un equipo
    # que se apaga cada noche, un bloque de pocas horas, inútil para una estacionalidad de 24 h.
    gap = s.index.to_series().diff().dt.total_seconds() / 3600
    block_id = (gap > max_gap_hours).cumsum()
    last_block = block_id.iloc[-1]
    s_block = s[block_id == last_block]

    # El modelo (SARIMA con diferenciación estacional, serie en escala 0-100) vive en
    # src/forecasting.py, que también usa tools/validate_forecast.py: lo que se valida es lo que se muestra.
    fc = forecasting.forecast_sarima(s_block, steps=forecasting.HORIZON, max_gap_hours=max_gap_hours)

    # La misma interpolación que aplica `forecasting.fit_sarima` antes de ajustar. Las horas observadas se cuentan
    # ANTES: contarlas sobre la serie interpolada daba por medidas horas que no lo están.
    dibujada = s_block.interpolate(limit=max_gap_hours)
    observadas = int(s_block.notna().sum())

    return {
        "series": dibujada,
        "observed_hours": observadas,
        "interpolated_hours": int(dibujada.notna().sum()) - observadas,
        "order": forecasting.ORDER,
        "seasonal_order": forecasting.SEASONAL_ORDER,
        "forecast_mean": fc["mean"],
        "forecast_ci": fc["ci"],
        "converged": fc["converged"],
        "iterations": fc["iterations"],
        # Referencia: la media de cada hora del día. Es lo que el ARIMA tiene que mejorar.
        "baseline": forecasting.profile_forecast(s_block, fc["mean"].index),
        "gap_excluded_hours": int((s.index[-1] - s_block.index[0]).total_seconds() / 3600) - len(s_block) + 1,
    }


def _horas_de_historia(media: pd.Series) -> int:
    """Historia que acompaña al pronóstico en la vista inicial: lo que se pronostica más un ciclo estacional.

    Con la serie entera a la vista las horas pronosticadas quedaban en unos pocos píxeles del borde derecho (medido
    en el navegador) y no se podía comparar el SARIMA con la media horaria ni juzgar la banda.
    """
    return len(media) + forecasting.SEASONAL_PERIOD


def _texto_forecast(media: pd.Series, intervalo: pd.DataFrame, referencia: pd.Series) -> str:
    """Cómo leer la gráfica del pronóstico: el eje, la banda y la línea base.

    Las tres series vienen en fracción (0-1) y el eje las rotula en %; el ancho y la separación se dan en puntos
    porcentuales. El 80% es el
    `alpha=0.2` por defecto de `forecasting.forecast_sarima`, el mismo que rotula la leyenda. No repite los pies ni
    la nota de validación que la pantalla ya muestra.
    """
    ancho = 100 * float((intervalo.iloc[:, 1] - intervalo.iloc[:, 0]).mean())
    separacion = 100 * float((media - referencia).abs().mean())
    return (
        "**Cómo leer la gráfica:** el eje es el porcentaje de mediciones en «Alta demora» de cada hora. La "
        f"banda es el intervalo de predicción al 80% del SARIMA (de media, {ancho:.1f} puntos porcentuales de ancho): "
        "cuanto más ancha, menos dice el pronóstico. La «media por hora del día» es la línea base a batir: si el "
        f"SARIMA va pegado a ella (aquí se separan {separacion:.1f} puntos de media), no ha encontrado estructura que "
        f"la media horaria no tuviera. La vista arranca en el pronóstico y las {_horas_de_historia(media)} h "
        "anteriores; con «Autoscale», en la barra de la gráfica, se ve toda la serie."
    )


def _texto_huecos(n_total: int, n_observadas: int, n_interpoladas: int, max_hueco: int) -> str:
    """Cuántas horas están medidas y qué se hace con las demás.

    `interpolate(limit=n)` rellena hasta n horas de CADA hueco, también las primeras de uno más largo, y lo hacen
    igual la línea dibujada y `forecasting.fit_sarima`: por eso no se dice que solo se rellenan los huecos cortos ni
    que el modelo no recibe ninguna hora rellenada.
    """
    return (
        f"Modelado sobre {n_total:,} horas de calendario, de las cuales {n_observadas:,} tienen mediciones "
        f"({n_observadas / n_total:.0%}). De cada hueco de la recolección se interpolan en línea recta hasta "
        f"{max_hueco} horas seguidas ({n_interpoladas:,} horas en total), tanto en la línea azul como en la serie que "
        "recibe el modelo; el resto queda como datos faltantes."
    )


def render_temporal(d: pd.DataFrame) -> None:
    st.subheader("📈 Forecasting horario de congestión (extensión)")
    st.caption(
        "Serie horaria de % 'Alta demora'. Se ajusta un SARIMA con diferenciación estacional de 24 h sobre toda "
        f"la serie: de cada hueco (equipo apagado) solo se interpolan hasta {MAX_HUECO_HORAS} horas; el resto el "
        "modelo lo trata como datos faltantes."
    )

    res = _fit_temporal(d)

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=res["series"].index,
            y=res["series"].values,
            mode="lines",
            name="Observado (con interpolación)",
            line=dict(color="#2c7fb8"),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=res["forecast_mean"].index,
            y=res["forecast_mean"].values,
            mode="lines",
            name="Forecast 24h (SARIMA)",
            line=dict(color="#1b9e77"),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=res["baseline"].index,
            y=res["baseline"].values,
            mode="lines",
            name="Referencia: media por hora del día",
            line=dict(color="#e6ab02", dash="dash"),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=list(res["forecast_ci"].index) + list(res["forecast_ci"].index[::-1]),
            y=list(res["forecast_ci"].iloc[:, 1]) + list(res["forecast_ci"].iloc[:, 0][::-1]),
            fill="toself",
            fillcolor="rgba(27,158,119,0.2)",
            line=dict(color="rgba(0,0,0,0)"),
            name="IC 80%",
            showlegend=True,
        )
    )
    p, dd, q = res["order"]
    fig.update_layout(
        title=f"SARIMA{(p, dd, q)}x{res['seasonal_order']} — pronóstico a 24 h frente a la referencia",
        xaxis_title=None,
        # Solo el rango inicial: las trazas llevan la serie completa.
        xaxis_range=[
            res["forecast_mean"].index[0] - pd.Timedelta(hours=_horas_de_historia(res["forecast_mean"])),
            res["forecast_mean"].index[-1],
        ],
        yaxis_title="% Alta demora",
        yaxis_tickformat="~%",  # las series van de 0 a 1; `~` evita marcas repetidas si el rango es estrecho
        yaxis_hoverformat=".1%",
        template="plotly_dark",
        height=450,
    )
    st.plotly_chart(fig, width="stretch")
    st.caption(_texto_forecast(res["forecast_mean"], res["forecast_ci"], res["baseline"]))
    iteraciones = res["iterations"]
    estado = "convergió" if res["converged"] else "**NO convergió**"
    detalle = f" en {iteraciones} iteraciones" if iteraciones else ""
    huecos = _texto_huecos(len(res["series"]), res["observed_hours"], res["interpolated_hours"], MAX_HUECO_HORAS)
    st.caption(f"{huecos} El ajuste {estado}{detalle}.")
    if not res["converged"]:
        st.warning("El optimizador no convergió en este ajuste: tómese el pronóstico como orientativo.")
    st.info(forecasting.VALIDATION_NOTE)


# --------------------------------------------------------------------------
# Clustering de corredores
# --------------------------------------------------------------------------


CLUSTER_FEATS = ["distancia_media", "duracion_media", "velocidad_media", "pct_alta_demora"]
# Nombre legible de cada variable, para rotular gráficas y construir las frases de interpretación.
CLUSTER_ETIQUETAS = {
    "distancia_media": "distancia media",
    "duracion_media": "duración media",
    "velocidad_media": "velocidad media",
    "pct_alta_demora": "% de alta demora",
}
# Una carga es «relevante» si pesa al menos esto en el eje. Las cargas de una componente tienen
# norma 1, así que con cuatro variables un reparto igual daría 0,5 a cada una; 0,3 es algo más de la
# mitad de ese reparto: por debajo, la variable apenas mueve el eje y nombrarla confundiría.
CARGA_RELEVANTE = 0.3
# Dos cargas relevantes son de «magnitud parecida» si la mayor no pasa de 1,5 veces la menor.
RAZON_PARECIDA = 1.5
# Rango máximo de k que se evalúa en el codo y la silueta.
MAX_K_EVALUADO = 10
PALETA_CLUSTER = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b", "#e377c2", "#17becf"]


def _silueta_por_k(Xs: np.ndarray, max_k: int) -> dict[int, float]:
    """Silueta media para cada k en [2, max_k], con el mismo k-means (misma semilla y n_init) que
    produce las etiquetas que se muestran, para que la curva y los grupos hablen de la misma partición.

    La silueta no está definida para k=1 ni para k >= n (exige 2 <= etiquetas distintas <= n-1), así
    que el rango válido es 2 <= k <= n-1. Si k-means colapsa a menos de dos grupos distintos (filas
    idénticas) tampoco hay silueta: ese k se omite en lugar de fallar.
    """
    n = len(Xs)
    siluetas: dict[int, float] = {}
    for kk in range(2, min(max_k, n - 1) + 1):
        etiquetas = KMeans(n_clusters=kk, n_init=25, random_state=42).fit(Xs).labels_
        if 2 <= len(np.unique(etiquetas)) <= n - 1:
            siluetas[kk] = float(silhouette_score(Xs, etiquetas))
    return siluetas


def _ajustar_pca(Xs: np.ndarray, feats: list[str]):
    """Ajusta el PCA de dos componentes y devuelve (coords, varianza, cargas), o None si no se puede.

    Se guarda el objeto ajustado (antes se tiraba tras transform) porque la varianza explicada y las
    cargas son lo que permite decir qué significan PC1 y PC2. Hace falta al menos 2 muestras y 2
    variables, y que los datos varíen: con todas las filas idénticas la varianza total es 0 y el
    cociente por componente no existe.
    """
    if Xs.shape[0] < 2 or Xs.shape[1] < 2 or float(Xs.var(axis=0).sum()) <= 1e-12:
        return None
    pca = PCA(n_components=2, random_state=42).fit(Xs)
    cargas = pd.DataFrame(pca.components_.T, index=feats, columns=["PC1", "PC2"])
    return pca.transform(Xs), np.asarray(pca.explained_variance_ratio_), cargas


@st.cache_data(show_spinner="Ejecutando k-means sobre corredores...")
def _fit_clustering(d: pd.DataFrame, k: int):
    agg = (
        d.assign(alta=(d["mobility_level"] == "Alta demora").astype(int))
        .groupby(["origin", "destination"])
        .agg(
            distancia_media=("distance_km", "mean"),
            duracion_media=("travel_time_min", "mean"),
            velocidad_media=("average_speed_kmh", "mean"),
            pct_alta_demora=("alta", "mean"),
            n=("alta", "size"),
        )
        .reset_index()
    )
    agg["ruta"] = agg["origin"] + " → " + agg["destination"]

    feats = list(CLUSTER_FEATS)
    vacio = {
        "agg": agg,
        "feats": feats,
        "wss": [],
        "max_k": 0,
        "siluetas": {},
        "varianza": None,
        "cargas": None,
        "agrupado": False,
        "perfil_z": None,
        "perfil_real": None,
        "tamanos": None,
        "motivo": None,
    }
    if len(agg) < 2:
        return {**vacio, "motivo": f"hay {len(agg)} corredor(es); el clustering necesita al menos 2."}

    Xs = StandardScaler().fit_transform(agg[feats])

    wss = []
    max_k = min(MAX_K_EVALUADO, len(agg) - 1)
    for kk in range(1, max_k + 1):
        wss.append(KMeans(n_clusters=kk, n_init=10, random_state=42).fit(Xs).inertia_)
    res = {**vacio, "wss": wss, "max_k": max_k, "siluetas": _silueta_por_k(Xs, max_k)}

    pca = _ajustar_pca(Xs, feats)
    if pca is not None:
        coords, res["varianza"], res["cargas"] = pca
        agg["pc1"], agg["pc2"] = coords[:, 0], coords[:, 1]

    if k > len(agg):
        res["motivo"] = f"k={k} supera los {len(agg)} corredores disponibles: no se puede agrupar."
        return res

    km = KMeans(n_clusters=k, n_init=25, random_state=42).fit(Xs)
    agg["cluster"] = km.labels_.astype(str)
    z = pd.DataFrame(Xs, columns=feats).assign(cluster=agg["cluster"].to_numpy())
    res["perfil_z"] = z.groupby("cluster")[feats].mean()
    res["perfil_real"] = agg.groupby("cluster")[feats].mean()
    res["tamanos"] = agg.groupby("cluster").size()
    res["agrupado"] = True
    return res


def _interpretar_componente(nombre: str, cargas: pd.Series, varianza: float) -> str:
    """Frase que describe un eje PCA, derivada de los signos y magnitudes de sus cargas.

    No hay texto fijo sobre el significado del eje: con otros datos las cargas cambian y una frase
    escrita a mano mentiría. Reglas, sobre las variables con |carga| >= CARGA_RELEVANTE:
    todas del mismo signo -> el eje crece (o decrece) con todas a la vez; signos mezclados -> el eje
    opone un grupo al otro. El signo global de un eje es arbitrario en PCA, por eso la frase habla de
    qué va junto y qué se opone, nunca de «alto» o «bajo» en sentido absoluto.
    """
    relevantes = cargas[cargas.abs() >= CARGA_RELEVANTE]
    etiqueta = lambda v: f"{CLUSTER_ETIQUETAS.get(v, v)} ({cargas[v]:+.2f})"  # noqa: E731
    cabecera = f"**{nombre}** ({varianza:.1%} de la varianza): "
    if relevantes.empty:
        return cabecera + "ninguna variable pesa lo bastante como para nombrarla; el eje reparte su peso entre todas."
    pos = [etiqueta(v) for v in relevantes.index if cargas[v] > 0]
    neg = [etiqueta(v) for v in relevantes.index if cargas[v] < 0]
    if pos and neg:
        texto = f"opone {', '.join(pos)} a {', '.join(neg)}: cuando unas suben, las otras bajan."
    else:
        grupo = pos or neg
        if len(relevantes) == len(cargas):
            cuales = "las " + ("cuatro" if len(cargas) == 4 else str(len(cargas))) + " variables a la vez"
        else:
            cuales = "estas variables a la vez: " + ", ".join(grupo)
        razon = relevantes.abs().max() / relevantes.abs().min()
        peso = "con pesos parecidos" if razon <= RAZON_PARECIDA else "con pesos desiguales"
        # El verbo sigue al signo real de las cargas: sklearn puede devolver -v en lugar de v y la frase
        # sirve para leer el gráfico, así que «crece» con cargas negativas diría lo contrario de lo que se ve.
        verbo = "crece" if pos else "decrece"
        texto = f"{verbo} con {cuales}, {peso}."
        if len(relevantes) == len(cargas):
            texto += " Cargas: " + ", ".join(etiqueta(v) for v in cargas.index) + "."
    resto = [CLUSTER_ETIQUETAS.get(v, v) for v in cargas.index if v not in relevantes.index]
    if resto:
        texto += f" Apenas interviene: {', '.join(resto)}."
    return cabecera + texto


def _texto_varianza(varianza: np.ndarray) -> str:
    """Cuánto de la dispersión de los corredores conserva el plano PC1-PC2, calculado."""
    total = float(np.sum(varianza))
    perdido = 1 - total
    if total >= 0.9:
        valor = "el plano 2D apenas pierde información"
    elif total >= 0.7:
        valor = "el plano 2D pierde una parte moderada de la información"
    else:
        valor = "el plano 2D pierde buena parte de la información: las distancias del gráfico engañan más"
    return f"PC1 + PC2 explican el **{total:.1%}** de la varianza (se pierde un {perdido:.1%}): {valor}."


def _texto_silueta(siluetas: dict[int, float], k: int) -> str:
    """Compara el k elegido con el que maximiza la silueta, sin fingir que coinciden."""
    if not siluetas:
        return "La silueta no se puede calcular con tan pocos corredores (exige 2 ≤ k ≤ n−1)."
    mejor = max(siluetas, key=siluetas.get)
    base = f"La silueta es máxima en **k={mejor}** ({siluetas[mejor]:.3f})."
    if k not in siluetas:
        return base + f" Para el k elegido ({k}) la silueta no está definida (exige 2 ≤ k ≤ n−1)."
    if k == mejor:
        return base + " Coincide con el k elegido."
    return (
        base + f" El k elegido ({k}) tiene {siluetas[k]:.3f}. No coinciden: el codo y la silueta son dos criterios "
        "distintos (compacidad frente a separación) y pueden discrepar; k se elige con ambos y con el sentido de los grupos."
    )


def _texto_codo(wss: list[float], k: int) -> str:
    """Pie del codo: qué es la inercia, por qué su mínimo no sirve y cuánto baja en el k elegido.

    El codo no se calcula (es un juicio visual), así que no se afirma qué k señala ni si discrepa de la silueta:
    para eso está `_texto_silueta`, que compara el k elegido.
    """
    texto = (
        "WSS (inercia) es la suma de distancias al cuadrado de cada corredor al centro de su grupo, en variables "
        "estandarizadas. **Siempre baja** al añadir grupos: se busca dónde deja de compensar, y es un juicio, no un "
        "criterio; una bajada casi recta, sin codo, sería mala señal (no hay grupos claros)."
    )
    if 2 <= k <= len(wss) and wss[k - 2] > 0:
        texto += f" De k={k - 1} a k={k} baja un {1 - wss[k - 1] / wss[k - 2]:.0%}"
        if k < len(wss) and wss[k - 1] > 0:
            texto += f"; de {k} a {k + 1}, un {1 - wss[k] / wss[k - 1]:.0%}"
        texto += "."
    return texto + " Contrástalo con la silueta (texto bajo las dos gráficas)."


def _texto_cargas() -> str:
    """Pie de la tabla de cargas; el signo de una componente es arbitrario y es lo que más se malinterpreta."""
    return (
        "Una **carga** es el peso de cada variable estandarizada en la componente: cuanto más lejos de 0, más mueve el "
        f"eje (desde ±{CARGA_RELEVANTE} se nombra en las frases de arriba). **El signo de una componente es "
        "arbitrario**: valen los signos relativos dentro de la columna (iguales van juntas, opuestos se contraponen). "
        "El error sería leer «+» como «alto» o «bueno»."
    )


def _texto_medias_reales(tamanos: pd.Series) -> str:
    """Pie de las medias por grupo: arriba el perfil va en z y aquí en unidades, y sin decirlo confunde."""
    texto = (
        "Las mismas cuatro variables del gráfico z, ahora **en unidades reales** (km, min, km/h y % de mediciones en "
        "alta demora). Cada fila promedia los corredores del grupo, contando cada corredor una vez; `corredores` es "
        "cuántos son."
    )
    solos = int((tamanos == 1).sum())
    if solos:
        texto += f" Ojo: {solos} grupo(s) con un solo corredor, cuya «media» es ese corredor, no un patrón."
    return texto


def _texto_tabla_corredores(n_corredores: int) -> str:
    """Pie de la tabla de corredores: los nombres de columna son los internos y no llevan unidades."""
    return (
        f"Los {n_corredores} corredores ordenados por grupo, sin estandarizar: `distancia_media` en km, "
        "`duracion_media` en minutos, `velocidad_media` en km/h, `pct_alta_demora` en % de sus mediciones y `n` es "
        "cuántas mediciones tiene (con pocas, sus medias son frágiles)."
    )


def _color_cluster(c: str) -> str:
    return PALETA_CLUSTER[int(c) % len(PALETA_CLUSTER)]


def render_clustering(d: pd.DataFrame) -> None:
    st.subheader("🧭 Clustering de corredores urbanos")

    k = st.slider(
        "Número de clusters (k)",
        2,
        6,
        3,
        key="pm_cluster_k",
        help=(
            "En cuántos grupos reparte k-means los corredores. Cambian los colores, los perfiles, las tablas de medias "
            "y de corredores y los pies del codo y la silueta; no cambian las cargas del PCA, la posición de los puntos "
            "ni las curvas (en ellas solo se mueve la línea naranja)."
        ),
    )
    res = _fit_clustering(d, k)
    agg = res["agg"]
    if res["motivo"]:
        st.warning(f"No se puede agrupar: {res['motivo']}")
    if res["max_k"] < 1:
        return

    # Fila 1: los dos criterios para elegir k, lado a lado.
    col_elbow, col_sil = st.columns(2)
    with col_elbow:
        fig = go.Figure(go.Scatter(x=list(range(1, res["max_k"] + 1)), y=res["wss"], mode="lines+markers"))
        fig.add_vline(x=k, line_dash="dash", line_color="#d95f02")
        fig.update_layout(
            title="Método del codo", xaxis_title="k", yaxis_title="WSS", template="plotly_dark", height=340
        )
        st.plotly_chart(fig, width="stretch")
        st.caption(_texto_codo(res["wss"], k))
    with col_sil:
        if res["siluetas"]:
            fig = go.Figure(go.Scatter(x=list(res["siluetas"]), y=list(res["siluetas"].values()), mode="lines+markers"))
            fig.add_vline(x=k, line_dash="dash", line_color="#d95f02")
            fig.update_layout(
                title="Silueta media por k",
                xaxis_title="k",
                yaxis_title="Silueta (más alta = grupos más separados)",
                template="plotly_dark",
                height=340,
            )
            st.plotly_chart(fig, width="stretch")
        else:
            st.info("La silueta no se puede calcular con tan pocos corredores (exige 2 ≤ k ≤ n−1).")
    st.caption(_texto_silueta(res["siluetas"], k))

    # Fila 2: el plano PCA a todo el ancho y más alto, para que quepan las etiquetas.
    if res["varianza"] is None:
        st.info("El plano PCA no se puede calcular: hacen falta al menos 2 corredores con valores distintos.")
    else:
        var = res["varianza"]
        fig = go.Figure()
        grupos = sorted(agg["cluster"].unique()) if res["agrupado"] else [None]
        for c in grupos:
            sub = agg if c is None else agg[agg["cluster"] == c]
            fig.add_trace(
                go.Scatter(
                    x=sub["pc1"],
                    y=sub["pc2"],
                    mode="markers+text",
                    text=sub["ruta"],
                    textposition="top center",
                    marker=dict(size=14, color="#9aa0a6" if c is None else _color_cluster(c)),
                    name="Corredores" if c is None else f"Cluster {c}",
                )
            )
        fig.update_layout(
            title="Corredores en espacio PCA (2D)",
            xaxis_title=f"PC1 ({var[0]:.1%} de la varianza)",
            yaxis_title=f"PC2 ({var[1]:.1%} de la varianza)",
            template="plotly_dark",
            height=640,
        )
        st.plotly_chart(fig, width="stretch")
        st.caption(_texto_varianza(var))
        st.markdown(
            "**Qué son PC1 y PC2** (frases derivadas de las cargas de la tabla; el signo de un eje es arbitrario):"
        )
        for nombre, v in zip(["PC1", "PC2"], var):
            st.markdown("- " + _interpretar_componente(nombre, res["cargas"][nombre], float(v)))
        st.dataframe(res["cargas"].rename(index=CLUSTER_ETIQUETAS).style.format("{:+.3f}"), width="stretch")
        st.caption(_texto_cargas())

    if not res["agrupado"]:
        return

    # Fila 3: qué es cada cluster. El perfil estandarizado es lo que explica los grupos.
    st.markdown("#### Perfil de cada cluster")
    col_perfil, col_tam = st.columns([3, 2])
    with col_perfil:
        z = res["perfil_z"]
        fig = go.Figure()
        for c in z.index:
            fig.add_trace(
                go.Bar(
                    x=[CLUSTER_ETIQUETAS[f] for f in res["feats"]],
                    y=z.loc[c, res["feats"]],
                    name=f"Cluster {c}",
                    marker_color=_color_cluster(c),
                )
            )
        fig.add_hline(y=0, line_color="#cccccc", line_width=1)
        fig.update_layout(
            title="Media estandarizada (z) por cluster",
            yaxis_title="z (0 = media de todos los corredores)",
            barmode="group",
            template="plotly_dark",
            height=380,
        )
        st.plotly_chart(fig, width="stretch")
    with col_tam:
        tam = res["tamanos"]
        fig = go.Figure(
            go.Bar(
                x=[f"Cluster {c}" for c in tam.index],
                y=tam.values,
                marker_color=[_color_cluster(c) for c in tam.index],
            )
        )
        fig.update_layout(
            title="Corredores por cluster",
            yaxis_title="Corredores",
            template="plotly_dark",
            height=380,
        )
        st.plotly_chart(fig, width="stretch")
    st.caption(
        "z mide cuántas desviaciones típicas se aleja el cluster de la media de todos los corredores: "
        "positivo = por encima, negativo = por debajo."
    )

    st.markdown("**Medias por cluster, en unidades reales**")
    real = res["perfil_real"].assign(corredores=res["tamanos"]).rename(columns=CLUSTER_ETIQUETAS)
    st.dataframe(
        real.style.format(
            {
                "distancia media": "{:.2f} km",
                "duración media": "{:.1f} min",
                "velocidad media": "{:.1f} km/h",
                "% de alta demora": "{:.1%}",
            }
        ),
        width="stretch",
    )
    st.caption(_texto_medias_reales(res["tamanos"]))

    display_cols = ["ruta", *res["feats"], "n", "cluster"]
    st.dataframe(
        agg[display_cols]
        .sort_values("cluster")
        .style.format(
            {
                "distancia_media": "{:.2f}",
                "duracion_media": "{:.1f}",
                "velocidad_media": "{:.1f}",
                "pct_alta_demora": "{:.1%}",
            }
        ),
        width="stretch",
        height="content",  # todas las filas a la vista: el pie las cuenta (el alto por defecto enseña diez)
        hide_index=True,
    )
    st.caption(_texto_tabla_corredores(len(agg)))


# --------------------------------------------------------------------------
# Entrada principal del tab
# --------------------------------------------------------------------------

# Secciones que se entrenan bajo demanda: clave -> (nombre, qué hace, coste aproximado).
SECCIONES = {
    "clf": (
        "Clasificación",
        "regresión logística + Random Forest (300 árboles, búsqueda en rejilla con validación cruzada)",
        "~25 s con 16 CPUs",
    ),
    "reg": ("Regresión", "regresión lineal + Gradient Boosting", "~20 s con 16 CPUs"),
    "temporal": ("Forecast temporal", "SARIMA con diferenciación estacional de 24 h", "unos segundos"),
    "cluster": ("Clustering", "k-means sobre los corredores", "~3 s"),
}


def _flag(key: str) -> str:
    return f"pm_run_{key}"


def _solicitado(key: str) -> bool:
    """True si el usuario ya pidió esta sección en esta sesión. Si no, muestra el botón que la
    pide y devuelve False, para que NO se entrene nada hasta entonces."""
    if st.session_state.get(_flag(key)):
        return True
    _, detalle, coste = SECCIONES[key]
    st.caption(f"{detalle}. Coste aproximado: {coste}.")
    if st.button(_rotulo_entrenar(key), key=f"pm_btn_{key}", type="primary"):
        st.session_state[_flag(key)] = True
        st.rerun()
    return False


NOMBRE_FUENTE = {"tomtom": "TomTom", "ors": "ORS"}


def _texto_procedencia(fuentes, fuentes_completas) -> str:
    """Con qué datos se entrena: `fuentes` son las de las filas cargadas y `fuentes_completas` las de los casos
    completos.

    `load_modeling_data` filtra solo por fecha, así que los proveedores llegan mezclados, y `_design_matrix` mete
    `data_source` como categórica (el clustering y el forecast no la usan). Las dos cosas se derivan por separado
    porque clasificación y regresión se ajustan sobre `_complete_cases`: si el clima faltara justo en las filas de un
    proveedor, habría mezcla en la carga y ninguna columna de proveedor en esos dos modelos.
    """
    nombres, en_modelo = (
        sorted(NOMBRE_FUENTE.get(f, str(f)) for f in set(grupo)) for grupo in (fuentes, fuentes_completas)
    )
    base = f"**Con qué datos se entrena:** las mediciones desde {DATE_CUTOFF}, filtradas por fecha y no por fuente. "
    if len(nombres) == 1:
        return base + (
            f"Hoy todas son de {nombres[0]}: no hay mezcla, y el proveedor no entra como variable en ningún modelo."
        )
    mezcla = f"**Se mezclan {', '.join(nombres[:-1])} y {nombres[-1]}.** "
    consecuencia = "así que ahí una diferencia entre corredores u horas puede deberse a quién midió."
    if len(en_modelo) > 1:
        return (
            base
            + mezcla
            + (
                "Clasificación y regresión reciben el proveedor como variable; el clustering y el forecast no, "
                + consecuencia
            )
        )
    completas = f"todas de {en_modelo[0]}" if en_modelo else "ninguna"
    return (
        base
        + mezcla
        + (
            f"Las filas con clima completo, con las que se ajustan clasificación y regresión, son {completas}: ahí el "
            "proveedor no entra como variable. El clustering y el forecast usan todas y tampoco lo reciben, "
            + consecuencia
        )
    )


def render() -> None:
    st.markdown("## 🧠 Modelado Predictivo")
    st.caption(
        "Reproduce en vivo, sobre la base de datos actual, la metodología validada en "
        f"`{RMD_PATH}` (clasificación, regresión, forecasting horario y clustering). "
        "Las cifras pueden variar levemente frente al informe .Rmd congelado: aquí se "
        "usa scikit-learn/statsmodels sobre datos que siguen creciendo; la metodología "
        "(features, exclusión de fuga de datos, partición train/test) es la misma."
    )

    df_raw = load_modeling_data()
    if df_raw.empty:
        st.warning("No hay datos disponibles en la base de datos para modelar.")
        return

    d = _engineer_features(df_raw)

    n_days = (d["timestamp"].max() - d["timestamp"].min()).days
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(
        "Registros modelados",
        f"{len(d):,}",
        help=(
            f"Mediciones (una por corredor, ciclo y proveedor) desde {DATE_CUTOFF}. Incluye las que no tienen clima, "
            "que clasificación y regresión descartan."
        ),
    )
    c2.metric(
        "Corredores",
        d[["origin", "destination"]].drop_duplicates().shape[0],
        help="Pares origen → destino distintos; ida y vuelta cuentan como dos.",
    )
    c3.metric(
        "Rango temporal",
        f"{n_days} días",
        help="Días completos entre la primera y la última medición; no son días con datos: puede haber huecos.",
    )
    c4.metric(
        "% Alta demora",
        f"{(d['mobility_level'] == 'Alta demora').mean():.1%}",
        help=(
            "Porcentaje de los registros modelados cuyo viaje pasa de 20 min. Cuenta registros, no corredores, y "
            "junta todas las fuentes."
        ),
    )

    completas = _complete_cases(d)
    n_sin_clima = len(d) - len(completas)
    if n_sin_clima:
        st.caption(
            f"ℹ️ {n_sin_clima:,} registros sin dato de clima (OpenWeather no respondió en ese ciclo) "
            "se excluyen de **Clasificación** y **Regresión**, que usan el clima; "
            "el forecast temporal y el clustering sí los conservan."
        )

    # Streamlit ejecuta el contenido de TODAS las pestañas en cada rerun (no solo la visible).
    # Antes los cuatro modelos se entrenaban de golpe al abrir Analyst: con la base real
    # (78,5 mil filas) ~75 s en un equipo de 16 CPUs y ~9 min dentro del contenedor del
    # dashboard (1 CPU, 1 GiB, donde además rozaba el límite de memoria). Ahora cada modelo
    # se entrena cuando se pide; el resultado queda en caché y, a partir de ahí, es inmediato.
    st.info(
        "Los modelos **no se entrenan al abrir esta pantalla**: pulsa el botón de cada pestaña "
        "(o el de abajo para los cuatro). Con los datos actuales tarda del orden de **1 minuto en un "
        "equipo con varios núcleos y varios minutos con 1 CPU** (p. ej. dentro de Docker); después "
        "queda en caché. Clasificación y regresión además se guardan en disco: si ya hay un modelo guardado "
        "y válido, se muestra sin entrenar."
    )
    st.caption(_texto_procedencia(d["data_source"].unique(), completas["data_source"].unique()))
    if st.button("▶ Entrenar y mostrar los cuatro modelos", key="pm_btn_all"):
        for key in SECCIONES:
            st.session_state[_flag(key)] = True
        st.rerun()

    tab_clf, tab_reg, tab_temporal, tab_cluster = st.tabs(
        [
            "Clasificación",
            "Regresión",
            "Forecast temporal",
            "Clustering",
        ]
    )

    with tab_clf:
        render_classification(d)  # decide ella: un modelo guardado se enseña sin pedirlo
    with tab_reg:
        render_regression(d)
    with tab_temporal:
        if _solicitado("temporal"):
            render_temporal(d)
    with tab_cluster:
        if _solicitado("cluster"):
            render_clustering(d)


if __name__ == "__main__":
    st.set_page_config(page_title="Modelado Predictivo", layout="wide")
    render()
