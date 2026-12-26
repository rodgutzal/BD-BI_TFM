"""Artefactos de modelo que se guardan en disco (`*.pkl`), con su manifiesto de procedencia DENTRO del propio archivo.

Un `.pkl` suelto no dice con qué datos, cuándo ni con qué versiones se hizo, y se cargaba a ciegas. El manifiesto
guarda **procedencia, no resultados**: ni AUC ni RMSE ni MAE, porque un modelo entrenado sobre `route_measurements`
es un derivado de datos cuya licencia no deja publicarlo ni publicar lo que se despeje de él (docs/DATOS_Y_LICENCIAS.md).
Por eso el artefacto y su copia del manifiesto van a rutas ignoradas por git.

Disposición del archivo: `MAGIA`, 8 bytes con la longitud total, 32 con el sha256 de todo lo que sigue, un pickle con
el manifiesto y otro con el modelo. Van en un solo archivo para que guardar sea **un** `os.replace`: con dos (modelo y
manifiesto) un corte entre ambos renombrados dejaba una pareja que no casaba y se perdían el modelo anterior y el
nuevo. Son dos pickles seguidos y no uno para poder comprobar versiones y esquema ANTES de deserializar el modelo. El
sha256 no es el del archivo (no puede contener el suyo) sino el de lo que va detrás de él, así que cualquier byte
alterado se ve antes de deserializar nada.

Al lado se escribe `x.pkl.manifest.json`, una **copia legible para personas**. Es informativa: si falta o está rancia
el artefacto se usa igual, con una nota. **Nada de esto es una firma**: quien pueda escribir el `.pkl` puede recalcular
el sha256 que lleva dentro, así que solo sirve para artefactos propios.
"""

import hashlib
import json
import logging
import os
import pickle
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

logger = logging.getLogger(__name__)

# 3: manifiesto dentro del artefacto y sha256 de su contenido en la cabecera (el 1 lo llevaba solo al lado). El
# número va también en la marca para que un archivo de otra disposición no se lea como uno de esta «alterado».
FORMATO = 3
MAGIA = b"TFM-MODELO-3\n"
_BYTES_LONGITUD = 8
_BYTES_SHA = 32
_PREFIJO = len(MAGIA) + _BYTES_LONGITUD + _BYTES_SHA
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
# que ya lo pone quien la muestra. Con cualquiera de estos el modelo no se usa.
PROBLEMAS = {
    "sin_artefacto": "no hay artefacto en disco",
    "sin_manifiesto": "no lleva el manifiesto dentro (lo guardó una versión anterior del código o el archivo está "
    "dañado): no se sabe con qué datos ni con qué versiones se hizo",
    "incompleto": "el archivo está incompleto o tiene bytes de más",
    "manifiesto_ilegible": "no se pudo leer el manifiesto que lleva dentro ({error})",
    "formato": "formato de manifiesto {formato} desconocido (se esperaba {esperado})",
    "sin_modelo": "está la copia de su manifiesto, pero falta el archivo del modelo",
    "ilegible": "no se pudo leer el archivo del modelo ({error})",
    "contenido": "el contenido no coincide con el sha256 de su cabecera (se alteró o se dañó después de guardarlo)",
    "version": "se escribió con {libreria} {escrita} y aquí hay {actual}",
    "falta_libreria": "se escribió con {libreria} {escrita} y aquí no se puede importar",
    "esquema": "lo escribió otra versión del código o de las librerías (el esquema no coincide: variables, "
    "estimadores, objetivo o preparación)",
}
# Lo que se avisa sin dejar de usar el modelo: solo afecta a la copia legible de al lado.
NOTAS = {
    "copia_ausente": "falta la copia legible del manifiesto que va al lado",
    "copia_rancia": "la copia legible del manifiesto no corresponde a este archivo (está rancia, o el archivo cambió "
    "después de guardarlo)",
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


def _version_xgboost() -> str | None:
    """La versión de xgboost que hay aquí, o None si no se puede importar. Es opcional (solo en requirements-dev.txt: la
    imagen Docker no lo lleva), así que se importa solo cuando un artefacto lo usa."""
    try:
        import xgboost
    except Exception:  # sin el paquete, o con él pero sin su librería nativa
        return None
    return xgboost.__version__


def _manifiesto(datos: Dict, usa_xgboost: bool, esquema: str | None) -> Dict:
    versiones = {"numpy": np.__version__, "pandas": pd.__version__, "scikit-learn": sklearn.__version__}
    if usa_xgboost:
        versiones["xgboost"] = _version_xgboost()
    manifiesto = {
        "formato": FORMATO,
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
    return manifiesto


def _sha_contenido(f) -> bytes:
    """sha256 de lo que sigue al prefijo del archivo abierto, a trozos: son cientos de MB."""
    f.seek(_PREFIJO)
    h = hashlib.sha256()
    for trozo in iter(lambda: f.read(1 << 20), b""):
        h.update(trozo)
    return h.digest()


def guardar_artefacto(
    ruta, objeto, datos: Dict | None = None, usa_xgboost: bool = False, esquema: str | None = None
) -> Dict | None:
    """Guarda `objeto` en `ruta` de una vez (temporal y un solo `os.replace`) y devuelve el manifiesto que lleva dentro.

    `datos` es la salida de `resumen_datos`. Sin él se escribe un pickle corriente, también de forma atómica, que las
    pantallas darán por «sin manifiesto»: lo usan quienes llaman a `save()` sin decir con qué entrenaron. Si algo falla
    antes del renombrado, el archivo anterior queda intacto.
    """
    ruta = Path(ruta)
    manifiesto = None if datos is None else _manifiesto(datos, usa_xgboost, esquema)
    with archivo_temporal(ruta) as temporal:
        with open(temporal, "w+b") as f:
            if manifiesto is None:
                pickle.dump(objeto, f)
            else:
                f.write(MAGIA + bytes(_BYTES_LONGITUD + _BYTES_SHA))
                pickle.dump(manifiesto, f)
                pickle.dump(objeto, f)
                total = f.tell()
                sha = _sha_contenido(f)  # releyendo lo escrito: así no hay que tener el modelo serializado en memoria
                f.seek(len(MAGIA))
                f.write(total.to_bytes(_BYTES_LONGITUD, "big") + sha)
            # A disco ANTES de renombrar: sin esto, un corte de corriente puede dejar el nombre nuevo apuntando a un
            # archivo vacío o a medias, con el modelo anterior ya perdido. No se sincroniza la carpeta: tras el corte
            # puede quedar el anterior en vez del nuevo, que sigue siendo un modelo entero.
            f.flush()
            os.fsync(f.fileno())
        if manifiesto is not None:
            archivo = {"nombre": ruta.name, "bytes": total, "sha256_contenido": sha.hex()}
        os.replace(temporal, ruta)
    if manifiesto is not None:
        # El modelo ya está guardado y es válido por sí solo: que falle la copia no puede contarse como que no se guardó.
        try:
            _escribir_copia(ruta, {**manifiesto, "archivo": archivo})
        except OSError as e:
            logger.warning("No se pudo escribir la copia del manifiesto de %s: %s", ruta.name, e)
    return manifiesto


def _escribir_copia(ruta: Path, contenido: Dict) -> None:
    destino = ruta_manifiesto(ruta)
    with archivo_temporal(destino) as temporal:
        temporal.write_text(json.dumps(contenido, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        os.replace(temporal, destino)


def leer_manifiesto(ruta) -> Dict:
    """El manifiesto que va dentro del artefacto (el que manda), sin deserializar el modelo."""
    with open(ruta, "rb") as f:
        if f.read(len(MAGIA)) != MAGIA:
            raise ValueError("el archivo no lleva manifiesto dentro")
        f.seek(_PREFIJO)
        return pickle.load(f)


def cargar_artefacto(ruta):
    """El objeto guardado. Admite también un pickle corriente (los escritos antes del manifiesto embebido), porque la
    API y `src/predictor.py` cargan sin verificar y no deben dejar de leerlos. Verificar es cosa de `diagnosticar`."""
    with open(ruta, "rb") as f:
        if f.read(len(MAGIA)) == MAGIA:
            f.seek(_PREFIJO)
            pickle.load(f)  # el manifiesto
        else:
            f.seek(0)
        return pickle.load(f)


def diagnosticar(ruta, esquema: str | None = None) -> list:
    """Problemas del artefacto `ruta` como (código de `PROBLEMAS`, datos); lista vacía = se puede cargar. Se comprueba
    ANTES de deserializar el modelo y solo con lo que va dentro del archivo. Con `esquema` se exige además ese mismo."""
    ruta = Path(ruta)
    if not ruta.exists():
        return [("sin_modelo" if existe_artefacto(ruta) else "sin_artefacto", {})]
    try:
        with open(ruta, "rb") as f:
            if f.read(len(MAGIA)) != MAGIA:
                return [("sin_manifiesto", {})]
            longitud, sha = int.from_bytes(f.read(_BYTES_LONGITUD), "big"), f.read(_BYTES_SHA)
            # Del descriptor abierto y no de la ruta: en Linux (el contenedor) otro guardado puede renombrar encima
            # mientras se lee, y el tamaño del archivo nuevo haría rechazar como incompleto uno que está entero.
            if longitud != os.fstat(f.fileno()).st_size:
                return [("incompleto", {})]
            if _sha_contenido(f) != sha:
                return [("contenido", {})]
            f.seek(_PREFIJO)
            m = pickle.load(f)
        if m["formato"] != FORMATO:
            return [("formato", {"formato": repr(m["formato"]), "esperado": FORMATO})]
        datos, versiones = m["datos"], m["procedencia"]["versiones"]
        actuales = {"numpy": np.__version__, "pandas": pd.__version__, "scikit-learn": sklearn.__version__}
        if "xgboost" in versiones:  # solo la declaran los ensembles que lo llevan dentro
            actuales["xgboost"] = _version_xgboost()
        escritas = {libreria: versiones[libreria] for libreria in actuales}
        # las claves que las pantallas van a mostrar: que falten se dice aquí y no con un KeyError al pintarlas
        m["procedencia"]["commit"], m["procedencia"]["ejecutado_utc"]
        datos["filas"], datos["timestamp_min"], datos["timestamp_max"], datos["filas_por_fuente"].items()
        guardado = m.get("esquema")
    except OSError as e:
        return [("ilegible", {"error": f"{type(e).__name__}: {e}"})]
    except Exception as e:  # deserializar un manifiesto dañado puede lanzar casi cualquier cosa
        return [("manifiesto_ilegible", {"error": f"{type(e).__name__}: {e}"})]

    # Las librerías cuyos objetos van dentro del pickle: deserializarlos con otra versión no está garantizado, y sin la
    # librería no se puede.
    problemas = [
        (
            "falta_libreria" if actual is None else "version",
            {"libreria": libreria, "escrita": escritas[libreria], "actual": actual},
        )
        for libreria, actual in actuales.items()
        if escritas[libreria] != actual
    ]
    if esquema and guardado != esquema:
        problemas.append(("esquema", {}))
    return problemas


def anotar(ruta) -> list:
    """Notas sobre la copia legible como (código de `NOTAS`, datos). No impiden usar el artefacto."""
    ruta = Path(ruta)
    if not ruta_manifiesto(ruta).exists():
        return [("copia_ausente", {})]
    try:
        archivo = json.loads(ruta_manifiesto(ruta).read_text(encoding="utf-8"))["archivo"]
        with open(ruta, "rb") as f:  # solo la cabecera: que el contenido cuadra con ella lo comprueba `diagnosticar`
            cabecera, tamano = f.read(_PREFIJO), os.fstat(f.fileno()).st_size  # el mismo archivo los dos
        coincide = archivo["bytes"] == tamano and archivo["sha256_contenido"] == cabecera[-_BYTES_SHA:].hex()
    except (OSError, ValueError, KeyError, TypeError):
        coincide = False
    return [] if coincide else [("copia_rancia", {})]


def verificar_artefacto(ruta, esquema: str | None = None) -> list:
    """`diagnosticar` en frases, en español."""
    return [PROBLEMAS[codigo].format(**valores) for codigo, valores in diagnosticar(ruta, esquema)]
