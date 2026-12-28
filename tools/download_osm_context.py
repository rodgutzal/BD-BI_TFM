"""
Descarga de Overpass (OpenStreetMap) el CONTEXTO que falta para medir mercado y proveedores por celda (fase 1b de
docs/DISENO_ML_RECOMENDACION.md): edificios, alojamiento turístico, transporte público y suelo industrial/mayoristas.

Qué hace y qué NO hace:
  - Descarga a ARCHIVOS JSON en un directorio que se indica (--out). NO toca la base de datos.
  - Usa el cliente y el User-Agent del proyecto (OverpassClient), con una pausa entre peticiones, un tiempo máximo de
    servidor y el edificado partido en franjas para no cargar el servicio público.
  - Si un espejo falla prueba el siguiente; si todos fallan para ese trozo, lo anota y sigue con el resto.
  - `--dry-run` muestra las consultas sin hacer NINGUNA llamada de red.

Uso (desde la raíz del proyecto):
    python tools/download_osm_context.py --out C:\\temp\\osm_context --dry-run
    python tools/download_osm_context.py --out C:\\temp\\osm_context
    python tools/download_osm_context.py --out C:\\temp\\osm_context --themes alojamiento transporte
"""

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ml import extension  # noqa: E402
from src.poi_client import CATEGORY_TAGS, OverpassClient, _parse_spec  # noqa: E402

PAUSA_S = 12
TIMEOUT_SERVIDOR_S = 150
TIMEOUT_HTTP_S = 190
FRANJAS_EDIFICIOS = 3


class RespuestaIncompleta(ValueError):
    """Overpass contestó, pero avisa de que no terminó la consulta."""


# Los mismos valores que `CATEGORY_TAGS["alojamiento"]`, leídos de allí y no copiados: desde la fase 2 el alojamiento
# también lo recolecta el cliente de POIs, y si las dos listas se desalinearan la subcategoría dejaría de ser la misma
# según de qué fuente viniera, que es justo lo que `osm_context.combinar_sin_duplicar` da por hecho. Un test lo fija.
ALOJAMIENTO = "|".join(_parse_spec(CATEGORY_TAGS["alojamiento"][0])[1])

# Cada tema: lista de cláusulas Overpass con {bbox}. `franjas`: en cuántas franjas de latitud se parte el área.
TEMAS: Dict[str, dict] = {
    "edificios": {"franjas": FRANJAS_EDIFICIOS, "clausulas": ['way["building"]({bbox});']},
    "alojamiento": {
        "franjas": 1,
        "clausulas": [
            f'node["tourism"~"^({ALOJAMIENTO})$"]({{bbox}});',
            f'way["tourism"~"^({ALOJAMIENTO})$"]({{bbox}});',
        ],
    },
    "transporte": {
        "franjas": 1,
        "clausulas": [
            'node["highway"="bus_stop"]({bbox});',
            'node["public_transport"~"^(platform|stop_position|station)$"]({bbox});',
            'nwr["amenity"="ferry_terminal"]({bbox});',
            'node["railway"~"^(station|halt|tram_stop)$"]({bbox});',
        ],
    },
    "industria": {
        "franjas": 1,
        "clausulas": [
            'way["landuse"="industrial"]({bbox});',
            'nwr["shop"="wholesale"]({bbox});',
            'nwr["industrial"]({bbox});',
        ],
    },
    "suelo_residencial": {"franjas": 1, "clausulas": ['way["landuse"="residential"]({bbox});']},
}


def que_hacer_a_medias(motivos: str) -> str:
    """Qué hacer según lo que dijo Overpass. Tiempo y memoria son ajustes distintos (`timeout` y `maxsize`); partir en
    franjas sirve para los dos, pero `osm_context.load_context` junta los archivos sin mirar el id, así que lo que cruce
    un corte sale en las dos franjas. Ante otro aviso solo se propone reintentar."""
    franjas = "o sube las `franjas` del tema en TEMAS (lo que cruce un corte se cuenta dos veces)"
    pasos = []
    if "out of memory" in motivos:
        pasos.append(
            "se quedó sin memoria, y más tiempo no la da: añade [maxsize:1073741824] (bytes; por defecto son 512 MB) a "
            "la cabecera en `construir_consulta` (cuanto más se pida, más fácil es que el servidor la rechace), "
            f"{franjas}"
        )
    if "timed out" in motivos:
        pasos.append(f"agotó el tiempo: sube TIMEOUT_SERVIDOR_S (y TIMEOUT_HTTP_S por encima), {franjas}")
    if not pasos:
        return "Reintenta más tarde."
    return f"Reintenta más tarde. Si se repite, en tools/download_osm_context.py: {'; '.join(pasos)}."


def bbox_franjas(n: int) -> List[Tuple[float, float, float, float]]:
    """Parte la rejilla en `n` franjas de latitud contiguas (sur, oeste, norte, este) que cubren TODA el área sin
    huecos ni solapes.

    El área acaba en el borde REAL de la rejilla (`extension.BORDE_NORTE` y `BORDE_ESTE`) y no en `NORTH` ni `EAST`:
    filas y columnas se redondean hacia arriba, y con la caja configurada la última fila y la última columna de Malta se
    pedían solo a medias, así que su falta de contexto parecía una medición."""
    if n < 1:
        raise ValueError("n debe ser >= 1")
    sur, oeste, norte, este = extension.SOUTH, extension.WEST, extension.BORDE_NORTE, extension.BORDE_ESTE
    alto = (norte - sur) / n
    return [(sur + i * alto, oeste, sur + (i + 1) * alto if i < n - 1 else norte, este) for i in range(n)]


def construir_consulta(clausulas: List[str], bbox: Tuple[float, float, float, float]) -> str:
    """Consulta Overpass QL para un trozo: salida JSON con centro y etiquetas."""
    texto_bbox = ",".join(f"{v:.6f}" for v in bbox)
    cuerpo = "\n  ".join(c.format(bbox=texto_bbox) for c in clausulas)
    return f"[out:json][timeout:{TIMEOUT_SERVIDOR_S}];\n(\n  {cuerpo}\n);\nout center tags;"


def consultas(temas: List[str]) -> List[Tuple[str, int, str]]:
    """(tema, número de trozo, consulta) de todo lo que habría que pedir."""
    plan = []
    for tema in temas:
        for i, bbox in enumerate(bbox_franjas(TEMAS[tema]["franjas"])):
            plan.append((tema, i, construir_consulta(TEMAS[tema]["clausulas"], bbox)))
    return plan


def pedir(cliente, consulta: str) -> dict:
    """Envía la consulta probando cada espejo en orden; devuelve el JSON o lanza RuntimeError si todos fallan.

    Un `remark` cuenta como fallo: Overpass responde 200 con los elementos a medias cuando se queda sin tiempo o sin
    memoria, y guardarlos haría pasar por vacía la parte que no llegó a recorrer."""
    ultimo, a_medias = None, []
    for endpoint in cliente.endpoints:
        try:
            r = cliente.session.post(endpoint, data={"data": consulta}, timeout=TIMEOUT_HTTP_S)
            r.raise_for_status()
            datos = r.json()
            if datos.get("remark"):
                raise RespuestaIncompleta(f"respuesta incompleta de Overpass: {str(datos['remark'])[:140]}")
            return datos
        except Exception as e:  # red, HTTP o JSON inválido: se prueba el siguiente espejo
            ultimo = e
            if isinstance(e, RespuestaIncompleta):
                a_medias.append(str(e))
    detalle = f"Último error: {ultimo}."
    if a_medias:
        if a_medias[-1] != str(ultimo):
            detalle += f" Antes, {a_medias[-1]}."
        detalle += f" {que_hacer_a_medias(' '.join(a_medias))}"
    raise RuntimeError(f"Todos los espejos de Overpass fallaron. {detalle}")


def descargar(cliente, out_dir: Path, temas: List[str], pausa_s: float = PAUSA_S, log=print) -> Dict[str, dict]:
    """Descarga cada trozo a `out_dir/<tema>_<n>.json` y devuelve un resumen por tema:
    {tema: {"elementos": n, "trozos_ok": k, "trozos_fallidos": f}}. NO escribe nada fuera de `out_dir`."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    resumen: Dict[str, dict] = {t: {"elementos": 0, "trozos_ok": 0, "trozos_fallidos": 0} for t in temas}
    plan = consultas(temas)
    for k, (tema, i, consulta) in enumerate(plan):
        t0 = time.perf_counter()
        try:
            datos = pedir(cliente, consulta)
            elementos = datos.get("elements", [])
            (out_dir / f"{tema}_{i}.json").write_text(
                json.dumps({"tema": tema, "trozo": i, "elements": elementos}), encoding="utf-8"
            )
            resumen[tema]["elementos"] += len(elementos)
            resumen[tema]["trozos_ok"] += 1
            log(f"   {tema} [{i}]: {len(elementos):6} elementos ({time.perf_counter() - t0:.0f} s)")
        except RuntimeError as e:
            resumen[tema]["trozos_fallidos"] += 1
            log(f"   {tema} [{i}]: FALLÓ ({e})")
        if k < len(plan) - 1:
            time.sleep(pausa_s)
    return resumen


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", required=True, help="directorio donde guardar los JSON (NO la base de datos)")
    ap.add_argument("--themes", nargs="+", choices=list(TEMAS), default=list(TEMAS))
    ap.add_argument("--dry-run", action="store_true", help="muestra las consultas sin hacer ninguna llamada de red")
    ap.add_argument("--pausa", type=float, default=PAUSA_S, help="segundos de pausa entre peticiones")
    args = ap.parse_args(argv)

    plan = consultas(args.themes)
    print(
        f"Área: lat {extension.SOUTH}-{extension.BORDE_NORTE:.6f}, lon {extension.WEST}-{extension.BORDE_ESTE:.6f} "
        f"| trozos a pedir: {len(plan)} | salida: {args.out}"
    )
    if args.dry_run:
        for tema, i, consulta in plan:
            print(f"\n--- {tema} [{i}] ---\n{consulta}")
        print("\n(dry-run: no se hizo ninguna llamada de red)")
        return 0

    resumen = descargar(OverpassClient(timeout=TIMEOUT_HTTP_S, max_retries=1), Path(args.out), args.themes, args.pausa)
    print("\nResumen:")
    for tema, r in resumen.items():
        print(
            f"   {tema:18} {r['elementos']:7} elementos | trozos ok {r['trozos_ok']} | fallidos {r['trozos_fallidos']}"
        )
    return 0 if all(r["trozos_fallidos"] == 0 for r in resumen.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
