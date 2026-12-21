"""
Dice qué celdas de la rejilla son tierra, cuáles tocan la costa y cuáles son mar, con la línea de costa de
OpenStreetMap.

Qué hace y qué NO hace:
  - Hace UNA consulta a Overpass (`way["natural"="coastline"]`) con el cliente y el User-Agent del proyecto, probando sus
    espejos en orden. Después clasifica cada celda en LOCAL, con punto-en-polígono (centro y 4 esquinas).
  - La consulta cubre el ARCHIPIÉLAGO entero, no el bbox de la rejilla: la rejilla es más pequeña que Malta y, recortada
    a ella, los tramos de costa salen cortados y ningún anillo cierra.
  - Escribe data/ml/cell_coast.csv y cell_coast_manifest.json (sha256, fecha de la base de OSM, atribución ODbL).
  - NO toca panorama.csv, cell_counts.csv ni la base de datos, y NO cambia ningún dashboard.
  - `--dry-run` muestra la consulta sin hacer ninguna llamada de red; `--crudo` usa una respuesta ya descargada.

Uso (desde la raíz del proyecto):
    python tools/build_coastline.py --dry-run
    python tools/build_coastline.py
    python tools/build_coastline.py --crudo costa_cruda.json
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ml import grid, panorama, places  # noqa: E402
from src.poi_client import OverpassClient  # noqa: E402

TIMEOUT_SERVIDOR_S = 150
TIMEOUT_HTTP_S = 240
# Archipiélago maltés (sur, oeste, norte, este): verificado, con él los 93 tramos cierran en 36 anillos y ninguno queda
# abierto. NO usar el bbox de la rejilla (ver arriba).
BBOX_ARCHIPIELAGO = (35.76, 14.15, 36.11, 14.62)


def construir_consulta() -> str:
    """La línea de costa del archipiélago entero."""
    s, w, n, e = BBOX_ARCHIPIELAGO
    return f'[out:json][timeout:{TIMEOUT_SERVIDOR_S}];\nway["natural"="coastline"]({s},{w},{n},{e});\nout geom;'


def pedir(cliente, consulta: str):
    """Prueba cada espejo en orden; devuelve (JSON, espejo) o lanza RuntimeError si todos fallan."""
    ultimo = None
    for endpoint in cliente.endpoints:
        try:
            r = cliente.session.post(endpoint, data={"data": consulta}, timeout=TIMEOUT_HTTP_S)
            r.raise_for_status()
            return r.json(), endpoint
        except Exception as e:  # red, HTTP o JSON inválido: se prueba el siguiente espejo
            ultimo = e
    raise RuntimeError(f"Todos los espejos de Overpass fallaron. Último error: {ultimo}")


def clasificar_rejilla(anillos) -> pd.DataFrame:
    """cell_id, fila, col y costa de TODAS las celdas de la rejilla, en orden de fila y columna."""
    celdas = grid.cells_frame()[["cell_id", "fila", "col"]]
    celdas["costa"] = places.classify_coast(celdas["fila"], celdas["col"], anillos).values
    return celdas


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data-dir", default=str(ROOT / "data" / "ml"), help="directorio de destino (y de panorama.csv)")
    ap.add_argument("--dry-run", action="store_true", help="muestra la consulta sin hacer ninguna llamada de red")
    ap.add_argument(
        "--crudo", help="JSON de una respuesta de Overpass ya descargada con esta misma consulta (no se llama a la red)"
    )
    args = ap.parse_args(argv)
    consulta = construir_consulta()
    if args.dry_run:
        print(f"{consulta}\n\n(dry-run: no se hizo ninguna llamada de red)")
        return 0

    data_dir = Path(args.data_dir)
    if args.crudo:
        datos, espejo = (
            json.loads(Path(args.crudo).read_text(encoding="utf-8")),
            "respuesta guardada en un archivo local",
        )
    else:
        # Una sola consulta al servicio público: no hace falta pausa entre peticiones.
        datos, espejo = pedir(OverpassClient(timeout=TIMEOUT_HTTP_S, max_retries=1), consulta)

    anillos, sin_cerrar = places.parse_coastline(datos.get("elements", []))
    if not anillos:
        print("Overpass no devolvió ninguna costa cerrada: no se escribe nada.")
        return 1
    if sin_cerrar:
        print(
            f"AVISO: {sin_cerrar} conjuntos de tramos de costa sin cerrar: la clasificación puede fallar cerca de ellos."
        )

    tabla = clasificar_rejilla(anillos)
    manifiesto = places.write_coast(
        data_dir,
        tabla,
        {
            "consulta": consulta,
            "espejo": espejo,
            "base_osm": datos.get("osm3s", {}).get("timestamp_osm_base", ""),
            "ejecutado": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tramos": sum(1 for e in datos.get("elements", []) if e.get("type") == "way"),
            "anillos": len(anillos),
            "tramos_sin_cerrar": sin_cerrar,
        },
    )
    print(
        f"{manifiesto['tramos']} tramos -> {len(anillos)} anillos | {manifiesto['filas']} celdas | {manifiesto['por_costa']}"
    )
    try:
        activas = panorama.read_panorama(data_dir)["cell_id"].drop_duplicates()
        cuenta = tabla[tabla["cell_id"].isin(activas)]["costa"].value_counts()
        print(f"sobre las {len(activas)} celdas activas del panorama: {cuenta.to_dict()}")
    except Exception as e:  # el panorama es solo para informar; sin él la clasificación ya está escrita
        print(f"(no se pudo leer el panorama para el recuento de activas: {e})")
    print(f"escrito en {data_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
