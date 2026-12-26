"""Convierte el XLSX de «Relative Apartment Price Levels by Locality» de la NSO en el artefacto local del coste por zona
(src/coste_zona.py).

El archivo se descarga A MANO desde nso.gov.mt: el sitio rechaza las peticiones automatizadas y esta herramienta no
consulta la red. El resultado no se versiona (.gitignore), porque las condiciones de reutilización de la NSO no se han
podido leer y el repositorio es público.

    pip install -r requirements-dev.txt      (openpyxl)
    python tools/build_coste_zona.py ruta/al/archivo.xlsx

La forma exacta del archivo no se conoce de antemano, así que se deduce (hoja y columna de localidades por los nombres,
columna de datos por el año de su encabezado) y, donde habría que adivinar, se para y se pide: `--hoja`, `--columna`,
`--anio`. Sale con 0 si las siete zonas tienen valor, con 3 si se escribió el artefacto pero a alguna le falta (la
pantalla la nombrará y no ofrecerá el criterio) y con 1 si no se escribió nada.
"""

import argparse
import re
import sys
from datetime import date
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from src import coste_zona as cz  # noqa: E402
from src.locations import LOCATIONS  # noqa: E402
from src.ml.inputs_bundle import file_hash  # noqa: E402

# Un índice con media nacional = 100 no se sale de aquí; un precio en €/m² (miles) o una fracción (1,6) sí.
RANGO_INDICE = (10.0, 500.0)
ANIOS = (2000, 2100)


class ArchivoInesperado(ValueError):
    """El archivo no tiene una forma que se pueda leer sin adivinar."""


def _letra(col: int) -> str:
    from openpyxl.utils import get_column_letter

    return get_column_letter(col + 1)


def _leer_hojas(ruta) -> dict:
    """Hoja -> filas de valores, con cada celda combinada repetida en todo su rango: un año que encabeza dos columnas
    (índice y recuento, por ejemplo) tiene que verse en las dos, o se elegiría una sin avisar."""
    try:
        from openpyxl import load_workbook
    except ImportError as e:
        raise ArchivoInesperado("falta openpyxl: pip install -r requirements-dev.txt") from e
    try:
        libro = load_workbook(ruta, data_only=True)
    except Exception as e:  # openpyxl lanza de todo según en qué esté mal el archivo
        raise ArchivoInesperado(f"no se pudo abrir {ruta} como XLSX ({type(e).__name__}: {e})") from e
    hojas = {}
    for hoja in libro.worksheets:
        filas = [list(f) for f in hoja.iter_rows(min_row=1, min_col=1, values_only=True)]
        for rango in hoja.merged_cells.ranges:
            valor = filas[rango.min_row - 1][rango.min_col - 1]
            for f in range(rango.min_row - 1, rango.max_row):
                for c in range(rango.min_col - 1, rango.max_col):
                    filas[f][c] = valor
        hojas[hoja.title] = filas
    return hojas


def _formato_dudoso(valor) -> bool:
    """Un texto con pinta de llevar separador de millares («1,050», «1 050», «1.050,5»). No se sabe si la coma o el punto
    son decimales, y leerlo como 1,05 acababa en un «no parece un índice», que no es lo que pasa."""
    return isinstance(valor, str) and bool(re.fullmatch(r"\s*\d{1,3}([.,\s]\d{3})+([.,]\d+)?\s*\**\s*", valor))


# Lo que se reconoce como «aquí no hay dato a propósito». Cualquier otro texto no se interpreta.
MARCAS_SUPRESION = (":", "c", "-", "..")


def _sin_cifra(valor, anio) -> str:
    """Por qué una celda no dio número, sin atribuir a la NSO lo que solo es que el lector no la entendió, y sin `repr`
    de Python: el texto acaba en el manifiesto y en la consola."""
    if valor is None:
        return f"sin cifra en {anio} (celda vacía)"
    texto = " ".join(str(valor).split())
    if isinstance(valor, str) and texto.rstrip("* ").casefold() in (*MARCAS_SUPRESION, ""):
        return f"sin cifra en {anio} (la celda dice «{texto}»: la NSO suprime localidades)"
    if isinstance(valor, bool):
        que = "un valor lógico"
    elif isinstance(valor, str):
        que = f"el texto «{texto}»"
    else:
        que = "una fecha u hora"
    return f"sin cifra en {anio}: no entendí la celda, que contiene {que}"


def _numero(valor):
    """El valor de una celda como número, o None (vacía, suprimida: «:», «c», «-»... o de formato dudoso)."""
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    if isinstance(valor, str) and not _formato_dudoso(valor) and re.fullmatch(r"\s*\d+([.,]\d+)?\s*\**\s*", valor):
        return float(valor.strip().rstrip("*").strip().replace(",", "."))
    return None


def _anio_de(valor):
    """El año que dice una celda de encabezado. Un rango («2021-2025») no dice de qué año es la columna."""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    encontrados = re.findall(r"(?<!\d)20\d\d(?!\d)", str(valor)) if valor is not None else []
    return int(encontrados[0]) if len(encontrados) == 1 else None


def _elegir_hoja(hojas: dict, pedida):
    if pedida is not None:
        if pedida not in hojas:
            raise ArchivoInesperado(f"no hay ninguna hoja «{pedida}»; las hay: {', '.join(hojas)}")
        hojas = {pedida: hojas[pedida]}
    con_zonas = [n for n, filas in hojas.items() if any(cz.zona_de(v) for f in filas for v in f)]
    if not con_zonas:
        muestra = [v for filas in hojas.values() for f in filas for v in f if isinstance(v, str)]
        raise ArchivoInesperado(
            f"no se reconoce ninguna localidad del proyecto en las hojas {', '.join(hojas)}. Textos que hay: "
            f"{', '.join(muestra[:30]) or 'ninguno'}. Si la NSO escribe los nombres de otra forma, añádela a "
            "GRAFIAS en src/coste_zona.py"
        )
    if len(con_zonas) > 1:
        raise ArchivoInesperado(f"hay localidades en varias hojas ({', '.join(con_zonas)}): elige una con --hoja")
    return con_zonas[0], hojas[con_zonas[0]]


def extraer(ruta, hoja=None, columna=None, anio=None) -> dict:
    """Lee el XLSX y devuelve `filas` (zona -> (nombre en la NSO, índice)), `sin_valor` (zona -> por qué), `anio`,
    `hoja`, `columna`, `encabezado` y `otras_localidades`. Lanza `ArchivoInesperado` donde habría que adivinar."""
    nombre_hoja, filas = _elegir_hoja(_leer_hojas(ruta), hoja)

    zonas_por_col = {}
    for fila in filas:
        for c, valor in enumerate(fila):
            if cz.zona_de(valor):
                zonas_por_col.setdefault(c, set()).add(cz.zona_de(valor))
    col_loc = max(zonas_por_col, key=lambda c: len(zonas_por_col[c]))
    fuera = set().union(*zonas_por_col.values()) - zonas_por_col[col_loc]
    if fuera:
        raise ArchivoInesperado(
            f"en la hoja «{nombre_hoja}» las localidades están repartidas en varias columnas "
            f"({', '.join(_letra(c) for c in sorted(zonas_por_col))}); se esperaba una sola"
        )
    filas_zona = {}
    for i, fila in enumerate(filas):
        zona = cz.zona_de(fila[col_loc])
        if zona:
            filas_zona.setdefault(zona, []).append(i)
    repetidas = [z for z, f in filas_zona.items() if len(f) > 1]
    if repetidas:
        raise ArchivoInesperado(
            f"{', '.join(repetidas)} aparece en más de una fila de «{nombre_hoja}» (¿una fila por año o por tipo?): "
            "se esperaba una fila por localidad"
        )

    # Encabezado: lo que hay antes de la primera fila con una localidad y alguna cifra que no sea un año.
    inicio = min(f[0] for f in filas_zona.values())
    for i, fila in enumerate(filas[:inicio]):
        otras = [v for c, v in enumerate(fila) if c != col_loc]
        cifras = [_numero(v) for v in otras]
        hay_cifra = any(map(_formato_dudoso, otras)) or any(
            n is not None and not ANIOS[0] <= n <= ANIOS[1] for n in cifras
        )
        if isinstance(fila[col_loc], str) and hay_cifra:
            inicio = i
            break
    datos, encabezado = filas[inicio:], filas[:inicio]
    # Las de formato dudoso cuentan como columnas con cifras: si no, se diría que no tienen ninguna.
    numericas = [
        c
        for c in range(len(filas[0]))
        if c != col_loc and any(_numero(f[c]) is not None or _formato_dudoso(f[c]) for f in datos if f[col_loc])
    ]

    def anio_de_columna(c):
        return next((a for a in (_anio_de(f[c]) for f in reversed(encabezado)) if a), None)

    def describir(c):
        textos = dict.fromkeys(str(f[c]).strip() for f in encabezado if f[c] is not None)
        return f"{_letra(c)} ({' / '.join(textos) or 'sin encabezado'})"

    if columna is not None:
        elegidas = [c for c in numericas if _letra(c) == columna.upper()]
        if not elegidas:
            raise ArchivoInesperado(
                f"la columna {columna} no tiene cifras; las que tienen: {', '.join(map(describir, numericas))}"
            )
        col = elegidas[0]
        leido = anio_de_columna(col)
        if leido and anio and leido != anio:
            raise ArchivoInesperado(f"la columna {describir(col)} es de {leido}, no de {anio}")
        anio_final = leido or anio
        if not anio_final:
            raise ArchivoInesperado(f"la columna {describir(col)} no dice de qué año es: indícalo con --anio")
    else:
        con_anio = {c: anio_de_columna(c) for c in numericas if anio_de_columna(c)}
        if not con_anio:
            raise ArchivoInesperado(
                f"ninguna columna con cifras lleva el año en su encabezado: {', '.join(map(describir, numericas))}. "
                "Indica cuál es con --columna y --anio"
            )
        anio_final = anio or max(con_anio.values())
        elegidas = [c for c, a in con_anio.items() if a == anio_final]
        if len(elegidas) != 1:
            raise ArchivoInesperado(
                f"para {anio_final} hay {len(elegidas)} columnas: {', '.join(map(describir, elegidas)) or 'ninguna'}. "
                f"Elige la del índice con --columna (las que tienen cifras: {', '.join(map(describir, numericas))})"
            )
        col = elegidas[0]

    valores, sin_valor = {}, {}
    for zona in LOCATIONS:
        if zona not in filas_zona:
            sin_valor[zona] = f"no aparece con ninguna de sus grafías ({', '.join(cz.GRAFIAS.get(zona, ()))})"
            continue
        fila = filas[filas_zona[zona][0]]
        numero = _numero(fila[col])
        if _formato_dudoso(fila[col]):
            raise ArchivoInesperado(
                f"no entendí el formato del número en la columna {describir(col)}: {zona} vale «{fila[col]}», y no se "
                "sabe si la coma o el punto separan millares o decimales. Convierte esas celdas a número en la hoja de "
                "cálculo"
            )
        if numero is None:
            # No se busca un año anterior: mezclar años compararía zonas con mercados distintos.
            sin_valor[zona] = _sin_cifra(fila[col], anio_final)
        elif numero > RANGO_INDICE[1]:
            raise ArchivoInesperado(
                f"la columna {describir(col)} no parece un índice con media nacional = 100: {zona} vale {numero:g}. "
                "¿Es la de €/m² o un recuento? Elige otra con --columna"
            )
        elif not numero >= RANGO_INDICE[0]:
            # Un cero, un negativo o una fracción no son ni €/m² ni un recuento: no se sugiere una causa que no consta.
            raise ArchivoInesperado(
                f"{zona} vale {numero:g} en la columna {describir(col)}, por debajo de lo que se acepta como índice con "
                f"media nacional = 100 (de {RANGO_INDICE[0]:g} a {RANGO_INDICE[1]:g}). Comprueba esa celda y que la "
                "columna sea la del índice (--columna)"
            )
        else:
            valores[zona] = (str(fila[col_loc]).strip(), numero)
    if not valores:
        raise ArchivoInesperado(f"ninguna zona tiene cifra en la columna {describir(col)}")
    return {
        "filas": valores,
        "sin_valor": sin_valor,
        "anio": anio_final,
        "hoja": nombre_hoja,
        "columna": _letra(col),
        "encabezado": describir(col),
        "otras_localidades": [
            f[col_loc].strip() for f in datos if isinstance(f[col_loc], str) and not cz.zona_de(f[col_loc])
        ],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("xlsx", help="el archivo descargado a mano de nso.gov.mt")
    parser.add_argument("--hoja", help="hoja a leer, si hay localidades en más de una")
    parser.add_argument("--columna", help="letra de la columna del índice, si no se puede deducir")
    parser.add_argument("--anio", type=int, help="año del dato, si no se puede deducir o no se quiere el último")
    parser.add_argument("--out", default=str(cz.DIRECTORIO), help="carpeta de salida (por defecto data/ml)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):  # los nombres en maltés no caben en la consola cp1252 de Windows
        sys.stdout.reconfigure(errors="replace")

    try:
        leido = extraer(args.xlsx, args.hoja, args.columna, args.anio)
    except ArchivoInesperado as e:
        print(f"No se escribió nada: {e}.")
        return 1
    manifiesto = cz.write_coste(
        args.out,
        leido["filas"],
        {
            "anio": leido["anio"],
            "generado": date.today().isoformat(),
            "origen": {
                "archivo": Path(args.xlsx).name,
                "sha256": file_hash(args.xlsx),
                "hoja": leido["hoja"],
                "columna": leido["columna"],
            },
            "sin_valor": leido["sin_valor"],
        },
    )
    print(
        f"Hoja «{leido['hoja']}», columna {leido['encabezado']}, año {manifiesto['anio']}. COMPRUEBA que es el índice:"
    )
    for zona, (localidad, indice) in leido["filas"].items():
        print(f"  {zona:<12} <- {localidad:<30} {indice:g}")
    print(f"Escrito en {args.out}. No se versiona: la licencia de la NSO está sin verificar.")
    if leido["sin_valor"]:
        print("\nATENCIÓN: faltan zonas, así que la pantalla NO ofrecerá el criterio de coste:")
        for zona, motivo in leido["sin_valor"].items():
            print(f"  {zona}: {motivo}")
        print(f"Otras localidades de la columna: {', '.join(leido['otras_localidades']) or 'ninguna'}")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
