"""Manifiesto de los artefactos de modelo que se guardan en disco (`*.pkl`), escrito junto a cada uno.

Un `.pkl` suelto no dice con qué datos, cuándo ni con qué versiones se hizo, y se cargaba a ciegas. El manifiesto
guarda **procedencia, no resultados**: ni AUC ni RMSE ni MAE, porque un modelo entrenado sobre `route_measurements`
es un derivado de datos cuya licencia no deja publicarlo ni publicar lo que se despeje de él (docs/DATOS_Y_LICENCIAS.md).
Por eso el artefacto y su manifiesto van a rutas ignoradas por git.

La verificación detecta archivos cambiados, a medias o escritos con otra versión de scikit-learn. **No es una firma**:
quien pueda escribir el `.pkl` puede escribir también el manifiesto, así que solo sirve para artefactos propios.
"""

import json
import platform
import subprocess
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


def ruta_manifiesto(ruta) -> Path:
    """`x.pkl` -> `x.pkl.manifest.json`: conserva el nombre entero para que no haya duda de a qué archivo describe."""
    ruta = Path(ruta)
    return ruta.with_name(ruta.name + SUFIJO)


def existe_artefacto(ruta) -> bool:
    """¿Hay algo en disco? Separa «no hay artefacto» de «hay artefacto y está mal»: un manifiesto huérfano es lo
    segundo (alguien entrenó y el archivo se perdió)."""
    return Path(ruta).exists() or ruta_manifiesto(ruta).exists()


def _commit() -> str:
    """Commit corto, con «+» si hay cambios sin confirmar; «desconocido» sin git (p. ej. dentro de la imagen Docker,
    que no lleva `.git`)."""
    try:
        opciones = dict(cwd=_RAIZ, capture_output=True, text=True, check=True, timeout=10)
        corto = subprocess.run(["git", "rev-parse", "--short", "HEAD"], **opciones).stdout.strip()
        sucio = subprocess.run(["git", "status", "--porcelain"], **opciones).stdout.strip()
        return corto + ("+" if sucio else "")
    except Exception:
        return "desconocido"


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


def escribir_manifiesto(ruta, datos: Dict, usa_xgboost: bool = False) -> Dict:
    """Escribe el manifiesto del artefacto `ruta`, que ya debe estar en disco, y lo devuelve. `datos` es la salida de
    `resumen_datos`."""
    ruta = Path(ruta)
    versiones = {"numpy": np.__version__, "pandas": pd.__version__, "scikit-learn": sklearn.__version__}
    if usa_xgboost:
        import xgboost

        versiones["xgboost"] = xgboost.__version__
    manifiesto = {
        "formato": FORMATO,
        "archivo": {"nombre": ruta.name, "bytes": ruta.stat().st_size, "sha256": file_hash(ruta)},
        "procedencia": {
            "commit": _commit(),
            "ejecutado_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "python": platform.python_version(),
            "versiones": versiones,
        },
        "datos": datos,
    }
    ruta_manifiesto(ruta).write_text(
        json.dumps(manifiesto, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    return manifiesto


def leer_manifiesto(ruta) -> Dict:
    return json.loads(ruta_manifiesto(ruta).read_text(encoding="utf-8"))


def verificar_artefacto(ruta) -> list:
    """Problemas del artefacto `ruta` (lista vacía = se puede cargar). Se comprueba ANTES de deserializar."""
    ruta = Path(ruta)
    if not existe_artefacto(ruta):
        return [f"no hay artefacto: no existe {ruta.name}"]
    if not ruta_manifiesto(ruta).exists():
        return [f"{ruta.name} no tiene manifiesto: no se sabe con qué datos ni con qué versiones se hizo"]
    try:
        m = leer_manifiesto(ruta)
        if m["formato"] != FORMATO:
            return [f"formato de manifiesto {m['formato']!r} desconocido (se esperaba {FORMATO})"]
        archivo, versiones, datos = m["archivo"], m["procedencia"]["versiones"], m["datos"]
        sha, tamano, escrita = archivo["sha256"], archivo["bytes"], versiones["scikit-learn"]
        # las claves que las pantallas van a mostrar: que falten se dice aquí y no con un KeyError al pintarlas
        m["procedencia"]["commit"], m["procedencia"]["ejecutado_utc"]
        datos["filas"], datos["timestamp_min"], datos["timestamp_max"], datos["filas_por_fuente"].items()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return [f"no se pudo leer el manifiesto de {ruta.name}: {type(e).__name__}: {e}"]

    problemas = []
    if not ruta.exists():
        problemas.append(f"falta el archivo {ruta.name} que describe el manifiesto")
    elif ruta.stat().st_size != tamano or file_hash(ruta) != sha:
        problemas.append(f"{ruta.name}: el contenido no coincide con el sha256 del manifiesto")
    if escrita != sklearn.__version__:
        problemas.append(f"{ruta.name} se escribió con scikit-learn {escrita} y aquí hay {sklearn.__version__}")
    return problemas
