"""
Dice qué celdas de la rejilla son tierra, cuáles tocan la costa y cuáles son mar, con la línea de costa de
OpenStreetMap.

Qué hace y qué NO hace:
  - Hace UNA consulta a Overpass (`way["natural"="coastline"]`) con el cliente y el User-Agent del proyecto, probando sus
    espejos en orden. Después clasifica cada celda en LOCAL, con punto-en-polígono (centro y 4 esquinas).
  - La consulta cubre el ARCHIPIÉLAGO entero, no el bbox de la rejilla: la rejilla es más pequeña que Malta y, recortada
    a ella, los tramos de la costa grande salen cortados y no cierran (las islas que quedan enteras dentro, sí).
  - Se NIEGA a escribir si queda algún tramo sin cerrar: basta un islote para que haya anillos, y entonces todo lo que
    está en la costa abierta saldría `mar` sin ningún error. `--permitir-costa-abierta` escribe de todos modos, para
    inspeccionar el resultado: queda grabado en el manifiesto y `places.verify_coast` lo rechaza, así que la aplicación
    no filtra con él. Una costa continental no cierra en ninguna caja local: en esas ciudades no hay que generarlo.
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

from src import city_config  # noqa: E402
from src.ml import grid, panorama, places  # noqa: E402
from src.poi_client import OverpassClient  # noqa: E402

TIMEOUT_SERVIDOR_S = 150
TIMEOUT_HTTP_S = 240
BBOX_ARCHIPIELAGO = city_config.BBOX_COSTA  # NO usar el bbox de la rejilla (ver arriba)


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


QUE_HACER_CON_LA_COSTA_ABIERTA = (
    "  Lo que queda al otro lado de una costa abierta saldría como `mar`, aunque sea ciudad.\n"
    "  - En un archipiélago o una isla: la caja no los contiene enteros. Agranda BBOX_COSTA (src/city_config.py).\n"
    "  - En una costa continental no cierra en ninguna caja local y agrandar BBOX_COSTA no lo arregla: por ahora\n"
    "    no generes cell_coast.csv. Sin él no se filtra ninguna celda."
)


def estado_del_artefacto_previo(data_dir: Path) -> Optional[str]:
    """Qué hay ya en `data_dir`, o None si nada. Negarse no lo borra ni lo cambia, y «no se escribe nada» no puede
    leerse como «no hay nada malo ahí»."""
    if not any((data_dir / nombre).exists() for nombre in places.ARCHIVOS_COSTA.values()):
        return None
    problemas = places.verify_coast(data_dir)
    estado = f"la aplicación no lo usa ({problemas[0]})" if problemas else "la aplicación lo sigue usando"
    return f"OJO: en {data_dir} hay un artefacto de costa anterior que sigue ahí, sin cambios, y {estado}"


def negarse(data_dir: Path, mensaje: str) -> int:
    """Imprime por qué no se escribe, y lo que queda de antes. Devuelve el código de salida."""
    print(mensaje)
    previo = estado_del_artefacto_previo(data_dir)
    if previo:
        print(previo)
    return 1


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data-dir", default=str(ROOT / "data" / "ml"), help="directorio de destino (y de panorama.csv)")
    ap.add_argument("--dry-run", action="store_true", help="muestra la consulta sin hacer ninguna llamada de red")
    ap.add_argument(
        "--crudo", help="JSON de una respuesta de Overpass ya descargada con esta misma consulta (no se llama a la red)"
    )
    ap.add_argument(
        "--permitir-costa-abierta",
        action="store_true",
        help="escribe aunque queden tramos sin cerrar, para inspeccionarlo: queda grabado y la aplicación no lo usa",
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
    # Antes que la falta de anillos: una costa continental sin islotes tampoco cierra ninguno, y necesita la explicación.
    if sin_cerrar and not args.permitir_costa_abierta:
        return negarse(
            data_dir,
            f"{sin_cerrar} conjuntos de tramos de costa sin cerrar: no se escribe nada.\n"
            f"{QUE_HACER_CON_LA_COSTA_ABIERTA}\n"
            "  Para escribir de todos modos, solo para inspeccionarlo (la aplicación no lo usará): "
            "--permitir-costa-abierta.",
        )
    if not anillos and sin_cerrar:
        return negarse(
            data_dir,
            f"Ningún anillo cerrado y {sin_cerrar} conjuntos de tramos sin cerrar: no hay nada que clasificar, "
            f"ni forzando. No se escribe nada.\n{QUE_HACER_CON_LA_COSTA_ABIERTA}",
        )
    if not anillos:
        return negarse(data_dir, "Overpass no devolvió ninguna costa cerrada: no se escribe nada.")
    if sin_cerrar:
        print(
            f"AVISO: escrito con {sin_cerrar} conjuntos de tramos sin cerrar: la clasificación puede ser falsa y la "
            "aplicación no la usará."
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
            # Solo cuando se forzó de verdad: un artefacto de costa cerrada queda igual que antes.
            **({"costa_abierta_forzada": True} if sin_cerrar else {}),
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
