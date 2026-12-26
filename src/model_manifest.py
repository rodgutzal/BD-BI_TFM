"""Manifiesto de los artefactos de modelo que se guardan en disco (`*.pkl`), escrito junto a cada uno.

Un `.pkl` suelto no dice con qué datos, cuándo ni con qué versiones se hizo, y se cargaba a ciegas. El manifiesto
guarda **procedencia, no resultados**: ni AUC ni RMSE ni MAE, porque un modelo entrenado sobre `route_measurements`
es un derivado de datos cuya licencia no deja publicarlo ni publicar lo que se despeje de él (docs/DATOS_Y_LICENCIAS.md).
Por eso el artefacto y su manifiesto van a rutas ignoradas por git.

La verificación detecta archivos cambiados, a medias o escritos con otra versión de scikit-learn. **No es una firma**:
quien pueda escribir el `.pkl` puede escribir también el manifiesto, así que solo sirve para artefactos propios.
"""

import hashlib
import json
import os
import platform
import subprocess
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict

import numpy as np
import pandas as pd
import sklearn

from src.ml.inputs_bundle import file_hash

FORMATO = 1
SUFIJO = ".manifest.json"
FUENTE_DESCONOCIDA = "desconocida"
_RAIZ = Path(__file__).resolve().parent.parent
# La imagen Docker no lleva `.git`: el Dockerfile deja el commit en este archivo (argumento de construcción GIT_COMMIT).
ARCHIVO_COMMIT = "COMMIT_IMAGEN"
# Cuando no se sabe el commit se guarda el porqué: «desconocido» a secas no dice qué hay que arreglar.
COMMIT_SIN_ARGUMENTO = "desconocido: imagen construida sin el argumento GIT_COMMIT"
COMMIT_SIN_GIT = "desconocido: sin repositorio git ni commit en la imagen"
COMMIT_GIT_FALLO = "desconocido: git no respondió"
# Qué puede estar mal, por código: cada pantalla lo cuenta en su idioma. Ninguna frase repite el nombre del archivo,
# que ya lo pone quien la muestra.
PROBLEMAS = {
    "sin_artefacto": "no hay artefacto en disco",
    "sin_manifiesto": "no tiene manifiesto: no se sabe con qué datos ni con qué versiones se hizo",
    "manifiesto_ilegible": "no se pudo leer el manifiesto ({error})",
    "formato": "formato de manifiesto {formato} desconocido (se esperaba {esperado})",
    "sin_modelo": "está su manifiesto, pero falta el archivo del modelo que describe",
    "ilegible": "no se pudo leer el archivo del modelo ({error})",
    "contenido": "el contenido no coincide con el sha256 del manifiesto",
    "version": "se escribió con scikit-learn {escrita} y aquí hay {actual}",
    "esquema": "lo escribió una versión del código con otras variables de entrada (el esquema no coincide)",
}


def ruta_manifiesto(ruta) -> Path:
    """`x.pkl` -> `x.pkl.manifest.json`: conserva el nombre entero para que no haya duda de a qué archivo describe."""
    ruta = Path(ruta)
    return ruta.with_name(ruta.name + SUFIJO)


def existe_artefacto(ruta) -> bool:
    """¿Hay algo en disco? Separa «no hay artefacto» de «hay artefacto y está mal»: un manifiesto huérfano es lo
    segundo (alguien entrenó y el archivo se perdió)."""
    return Path(ruta).exists() or ruta_manifiesto(ruta).exists()


def huella_archivos(ruta) -> tuple:
    """(fecha, tamaño) del artefacto y de su manifiesto, o None donde falte. Sirve de clave de caché: cambia cuando
    cambia alguno de los dos archivos, sin recalcular el sha256 de cientos de MB en cada rerun de una pantalla."""
    estados = (p.stat() if p.exists() else None for p in (Path(ruta), ruta_manifiesto(ruta)))
    return tuple((e.st_mtime_ns, e.st_size) if e else None for e in estados)


def huella_esquema(definicion: Dict) -> str:
    """Hash de la definición de variables con que se escribió un artefacto. El sha256 solo dice que el archivo no ha
    cambiado; los `.pkl` sobreviven en el volumen cuando se reconstruye la imagen con otro código."""
    return hashlib.sha256(json.dumps(definicion, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _commit() -> str:
    """Commit corto, con «+» si hay cambios sin confirmar y «?» si no se pudo saber. Sin `.git` (la imagen Docker) se
    lee el horneado al construirla."""
    if not (_RAIZ / ".git").exists():
        try:
            return (_RAIZ / ARCHIVO_COMMIT).read_text(encoding="utf-8").strip() or COMMIT_SIN_ARGUMENTO
        except OSError:
            return COMMIT_SIN_GIT
    opciones = dict(cwd=_RAIZ, capture_output=True, text=True, check=True, timeout=10)
    try:
        corto = subprocess.run(["git", "rev-parse", "--short", "HEAD"], **opciones).stdout.strip()
    except Exception:
        return COMMIT_GIT_FALLO
    # En un `try` aparte: `status` recorre todo el árbol (incluidos cientos de MB en data/) y puede agotar el tiempo,
    # y eso no debe costar el commit que ya se ha leído.
    try:
        sucio = subprocess.run(["git", "status", "--porcelain"], **opciones).stdout.strip()
    except Exception:
        return corto + "?"
    return corto + ("+" if sucio else "")


def resumen_datos(df: pd.DataFrame) -> Dict:
    """Bloque `datos` del manifiesto a partir de las filas con las que se AJUSTÓ el modelo (no las de evaluación):
    `timestamp_max` es la frontera a partir de la cual se puede evaluar sin fuga."""
    fechas = pd.to_datetime(df["timestamp"], utc=True)
    if "data_source" in df.columns:
        fuentes = df["data_source"].fillna(FUENTE_DESCONOCIDA)
    else:
        fuentes = pd.Series(FUENTE_DESCONOCIDA, index=df.index)
    return {
        "filas": int(len(df)),
        "timestamp_min": fechas.min().isoformat(),
        "timestamp_max": fechas.max().isoformat(),
        "filas_por_fuente": {str(k): int(v) for k, v in fuentes.value_counts().sort_index().items()},
    }


@contextmanager
def archivo_temporal(destino):
    """Ruta temporal en la carpeta de `destino` (mismo sistema de archivos, para que `os.replace` sea atómico). Lo que
    no se haya renombrado al salir se borra: un fallo a medio escribir no toca el archivo vivo ni deja restos."""
    destino = Path(destino)
    temporal = destino.with_name(f"{destino.name}.{uuid.uuid4().hex}.tmp")
    try:
        yield temporal
    finally:
        temporal.unlink(missing_ok=True)


def escribir_manifiesto(
    ruta, datos: Dict, usa_xgboost: bool = False, esquema: str | None = None, contenido=None
) -> Dict:
    """Escribe el manifiesto del artefacto `ruta` y lo devuelve. `datos` es la salida de `resumen_datos`.

    `contenido` es el archivo del que salen tamaño y sha256 cuando el modelo aún está en un temporal: así el manifiesto
    se escribe antes de tocar el modelo vivo y, si falla, el anterior sigue valiendo.
    """
    ruta = Path(ruta)
    contenido = Path(contenido or ruta)
    versiones = {"numpy": np.__version__, "pandas": pd.__version__, "scikit-learn": sklearn.__version__}
    if usa_xgboost:
        import xgboost

        versiones["xgboost"] = xgboost.__version__
    manifiesto = {
        "formato": FORMATO,
        "archivo": {"nombre": ruta.name, "bytes": contenido.stat().st_size, "sha256": file_hash(contenido)},
        "procedencia": {
            "commit": _commit(),
            "ejecutado_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "python": platform.python_version(),
            "versiones": versiones,
        },
        "datos": datos,
    }
    if esquema:
        manifiesto["esquema"] = esquema
    destino = ruta_manifiesto(ruta)
    with archivo_temporal(destino) as temporal:
        temporal.write_text(json.dumps(manifiesto, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        os.replace(temporal, destino)
    return manifiesto


def leer_manifiesto(ruta) -> Dict:
    return json.loads(ruta_manifiesto(ruta).read_text(encoding="utf-8"))


def diagnosticar(ruta, esquema: str | None = None) -> list:
    """Problemas del artefacto `ruta` como (código de `PROBLEMAS`, datos); lista vacía = se puede cargar. Se comprueba
    ANTES de deserializar. Con `esquema` se exige además que el manifiesto lleve ese mismo."""
    ruta = Path(ruta)
    if not existe_artefacto(ruta):
        return [("sin_artefacto", {})]
    if not ruta_manifiesto(ruta).exists():
        return [("sin_manifiesto", {})]
    try:
        m = leer_manifiesto(ruta)
        if m["formato"] != FORMATO:
            return [("formato", {"formato": repr(m["formato"]), "esperado": FORMATO})]
        archivo, versiones, datos = m["archivo"], m["procedencia"]["versiones"], m["datos"]
        sha, tamano, escrita = archivo["sha256"], archivo["bytes"], versiones["scikit-learn"]
        # las claves que las pantallas van a mostrar: que falten se dice aquí y no con un KeyError al pintarlas
        m["procedencia"]["commit"], m["procedencia"]["ejecutado_utc"]
        datos["filas"], datos["timestamp_min"], datos["timestamp_max"], datos["filas_por_fuente"].items()
        guardado = m.get("esquema")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return [("manifiesto_ilegible", {"error": f"{type(e).__name__}: {e}"})]

    problemas = []
    try:
        if not ruta.exists():
            problemas.append(("sin_modelo", {}))
        elif ruta.stat().st_size != tamano or file_hash(ruta) != sha:
            problemas.append(("contenido", {}))
    except OSError as e:
        problemas.append(("ilegible", {"error": f"{type(e).__name__}: {e}"}))
    if escrita != sklearn.__version__:
        problemas.append(("version", {"escrita": escrita, "actual": sklearn.__version__}))
    if esquema and guardado != esquema:
        problemas.append(("esquema", {}))
    return problemas


def verificar_artefacto(ruta, esquema: str | None = None) -> list:
    """`diagnosticar` en frases, en español."""
    return [PROBLEMAS[codigo].format(**valores) for codigo, valores in diagnosticar(ruta, esquema)]
