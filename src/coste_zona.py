"""Coste de la zona: el nivel relativo de precios de la vivienda por localidad que publica la NSO, leído de un artefacto
LOCAL que no está en el repositorio (docs/COSTE_DE_ALQUILER.md).

Es un proxy, y por eso todo lo que se enseña de él lo declara: es residencial (no comercial), es precio de venta (no
alquiler), la propia NSO lo publica como experimental y es un nivel relativo con la media nacional = 100, de un año
concreto. Sirve para decir «esta zona es cara», no «aquí el local cuesta tanto».

El artefacto no se versiona porque las condiciones de reutilización de la NSO no se han podido leer y el repositorio es
público: cada usuario lo genera con tools/build_coste_zona.py a partir del archivo que descargue a mano. Sin él, el
criterio no existe (ni en la tabla, ni en los deslizadores, ni en ningún aviso).

Archivos, en `data/ml/` (ignorados por git):
  coste_zona.csv              una fila por zona con valor: zona, localidad_nso, indice
  coste_zona_manifest.json    fuente, año, qué es y qué no es, zonas sin valor y sha256 del CSV
"""

import json
import math
import re
import unicodedata
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict, Mapping, Optional, Tuple

import pandas as pd

from src.locations import LOCATIONS

# `inputs_bundle` se importa dentro de las funciones que lo usan. Este módulo lo carga src.location_scoring: arriba, un
# fallo al importarlo tumbaría la puntuación entera, también a quien no tiene artefacto, y `read_coste` no podría
# convertirlo en un aviso.

DIRECTORIO = Path(__file__).resolve().parents[1] / "data" / "ml"
ARCHIVOS = {"datos": "coste_zona.csv", "manifest": "coste_zona_manifest.json"}
FORMATO = 1
COLUMNA = "coste_zona"

# Lo que el dato ES, tal como se escribe en el manifiesto. La cita en inglés es la advertencia de la propia NSO.
DECLARACION = {
    "fuente": "National Statistics Office (NSO) Malta",
    "publicacion": "Relative Apartment Price Levels by Locality",
    "uso": "residencial",
    "operacion": "precio de venta",
    "estatus": "experimental: «compiled on an ad-hoc basis», «not part of the official RPPI and should be interpreted "
    "with caution»",
    "base": "media nacional = 100",
}

# Cómo puede venir escrita cada zona en el archivo de la NSO. Explícito y a propósito: quitar acentos o artículos «en
# general» casaría nombres que nadie ha mirado, y una zona casada con la localidad equivocada cambia el ranking sin que
# se note. Las grafías con y sin diacríticos van escritas una a una. No se han podido comprobar contra la tabla real: si
# la NSO usa otra para alguna zona, tools/build_coste_zona.py escribe igualmente el artefacto, sin esa zona, enseña los
# nombres que no reconoció y sale con código 3; solo se detiene sin escribir nada si no reconoce ninguna. En ambos casos
# la grafía se añade aquí.
GRAFIAS = {
    "Msida": ("Msida", "L-Imsida", "Imsida", "L-Msida", "Il-Msida"),
    "Gzira": ("Gzira", "Gżira", "Il-Gżira", "Il-Gzira"),
    "Sliema": ("Sliema", "Tas-Sliema", "Tas Sliema"),
    "Valletta": ("Valletta", "Il-Belt Valletta", "Il-Belt", "Belt Valletta"),
    "St Julian's": ("St Julian's", "St. Julian's", "Saint Julian's", "St Julians", "San Ġiljan", "San Giljan"),
    "Birkirkara": ("Birkirkara", "B'Kara"),
    "Marsaskala": (
        "Marsaskala",
        "Marsascala",
        "Wied il-Għajn",
        "Wied il-Ghajn",
        "Marsaskala (Wied il-Għajn)",
        "Marsaskala (Wied il-Ghajn)",
        "Wied il-Għajn (Marsaskala)",
        "Wied il-Ghajn (Marsaskala)",
        "Marsaskala / Wied il-Għajn",
        "Marsaskala / Wied il-Ghajn",
    ),
}


def _clave(nombre: str) -> str:
    """Solo iguala lo que no distingue un nombre de otro: mayúsculas, espacios, el tipo de apóstrofo o de guion que puso
    la hoja de cálculo y el asterisco de nota al pie. Los acentos se respetan (ver `GRAFIAS`)."""
    texto = unicodedata.normalize("NFC", nombre)
    texto = re.sub("[‘’ʼ´`]", "'", texto)
    texto = re.sub("[‐‑‒–]", "-", texto)
    return " ".join(texto.split()).rstrip("*").strip().casefold()


_ZONA_POR_GRAFIA = {_clave(g): zona for zona, grafias in GRAFIAS.items() for g in grafias}


def zona_de(nombre) -> Optional[str]:
    """La zona del proyecto que nombra ese texto, o None."""
    return _ZONA_POR_GRAFIA.get(_clave(nombre)) if isinstance(nombre, str) else None


@dataclass(frozen=True)
class CosteZona:
    """Lo que se pudo leer del artefacto. Los cuatro casos se distinguen porque la pantalla reacciona distinto:

    - no hay artefacto (`presente` False): silencio, el criterio no existe;
    - está pero no es de fiar (`problema`): se avisa;
    - está pero a alguna zona activa le falta valor (`sin_valor`): se nombran y no se ofrece el criterio;
    - está completo (`valores`): el criterio se puntúa."""

    presente: bool = False
    valores: Optional[pd.DataFrame] = None  # índice zone_name, columna COLUMNA; solo con TODAS las zonas
    manifiesto: Dict = field(default_factory=dict)
    sin_valor: Tuple[str, ...] = ()
    problema: str = ""


def write_coste(out_dir, filas: Mapping[str, Tuple[str, float]], manifiesto: Dict) -> Dict:
    """Escribe el CSV (`filas`: zona -> (nombre en la NSO, índice)) y su manifiesto, que se devuelve completo."""
    from src.ml.inputs_bundle import file_hash

    directorio = Path(out_dir)
    directorio.mkdir(parents=True, exist_ok=True)
    ruta = directorio / ARCHIVOS["datos"]
    tabla = pd.DataFrame([(z, *filas[z]) for z in LOCATIONS if z in filas], columns=["zona", "localidad_nso", "indice"])
    tabla.to_csv(ruta, index=False, lineterminator="\n", encoding="utf-8")
    completo = {**DECLARACION, **manifiesto, "formato": FORMATO}
    completo["archivos"] = {ARCHIVOS["datos"]: {"filas": int(len(tabla)), "sha256": file_hash(ruta)}}
    (directorio / ARCHIVOS["manifest"]).write_text(
        json.dumps(completo, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    return completo


def read_coste(directorio=None) -> CosteZona:
    """Lee el artefacto comprobando su integridad. Nunca lanza: un archivo local estropeado no puede tumbar la
    recomendación, que sin este criterio funciona igual."""
    directorio = Path(directorio or DIRECTORIO)
    if not any((directorio / nombre).exists() for nombre in ARCHIVOS.values()):
        return CosteZona()
    try:
        from src.ml.inputs_bundle import verify_manifest

        problemas = verify_manifest(directorio, ARCHIVOS["manifest"], [ARCHIVOS["datos"]], FORMATO)
        if problemas:
            return CosteZona(presente=True, problema="; ".join(problemas))
        manifiesto = json.loads((directorio / ARCHIVOS["manifest"]).read_text(encoding="utf-8"))
        faltan = [k for k in (*DECLARACION, "anio") if not manifiesto.get(k)]
        if faltan:
            return CosteZona(presente=True, problema=f"al manifiesto le falta {', '.join(faltan)}")
        # La etiqueta, la ayuda y el aviso niegan lo contrario en texto fijo («no comercial», «no alquiler»), igual que el
        # nombre corto del criterio. Un manifiesto editado a mano que declare otra cosa produciría frases que se niegan
        # solas, así que no se interpreta: solo se acepta lo que este código sabe describir.
        distintos = [k for k, v in DECLARACION.items() if manifiesto[k] != v]
        if distintos:
            return CosteZona(
                presente=True,
                problema=f"el manifiesto declara otra cosa en {', '.join(distintos)}: vuelve a generarlo con "
                "tools/build_coste_zona.py",
            )
        tabla = pd.read_csv(directorio / ARCHIVOS["datos"]).set_index("zona")
        indice = pd.to_numeric(tabla["indice"])
        if not indice.index.is_unique or not all(math.isfinite(v) and v > 0 for v in indice):
            return CosteZona(presente=True, problema="hay zonas repetidas o índices que no son números positivos")
    except ImportError as e:
        return CosteZona(presente=True, problema=f"no se pudo importar la comprobación de integridad: {e}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return CosteZona(presente=True, problema=f"no se pudo leer: {e}")
    # Se compara con las zonas de HOY, no con lo que dijera el manifiesto: una zona nueva en el proyecto también cuenta.
    sin_valor = tuple(z for z in LOCATIONS if z not in indice.index)
    if sin_valor:
        # No se puntúa a medias: `score_zones` trataría el hueco como 0,5, o sea «precio medio», y esa suposición
        # reordenaría el ranking sin que nadie la hubiera pedido.
        return CosteZona(presente=True, manifiesto=manifiesto, sin_valor=sin_valor)
    valores = pd.DataFrame({COLUMNA: indice.reindex(list(LOCATIONS)).astype(float)})
    valores.index.name = "zone_name"
    return CosteZona(presente=True, valores=valores, manifiesto=manifiesto)


def etiqueta(manifiesto: Mapping) -> str:
    return (
        f"Coste bajo: precio de venta {manifiesto['uso']}, no alquiler "
        f"(proxy experimental {manifiesto['anio']}, {manifiesto['base']})"
    )


def declaracion(manifiesto: Mapping) -> str:
    """Las cuatro cosas que hay que saber del dato, con el año y la fuente tomados del manifiesto."""
    return (
        f"Es **{manifiesto['uso']}**, no comercial; es **{manifiesto['operacion']}**, no alquiler; la NSO lo publica "
        f"como **{manifiesto['estatus']}**; y es un **nivel relativo** ({manifiesto['base']}) del año "
        f"**{manifiesto['anio']}**. Fuente: {manifiesto['fuente']}, «{manifiesto['publicacion']}»."
    )


def con_texto(criterio, manifiesto: Mapping):
    """El criterio de coste con la etiqueta y la ayuda de ESTE artefacto."""
    ayuda = f"Proxy del coste de la zona, no el alquiler de un local. {declaracion(manifiesto)} Menos es mejor: se invierte."
    return replace(criterio, etiqueta=etiqueta(manifiesto), ayuda=ayuda)
