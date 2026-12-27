"""Tests del criterio de coste de la zona (src/coste_zona.py, tools/build_coste_zona.py y su paso por la pantalla).

TODO es sintético: los índices son inventados, las localidades que no son una zona del proyecto son ficticias y los años
no existen todavía. Ninguna cifra de la NSO puede entrar en el repositorio (docs/COSTE_DE_ALQUILER.md)."""

import json
import logging
import shutil
import subprocess
import sys
from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from openpyxl import Workbook
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import build_coste_zona as herramienta  # noqa: E402

from src import coste_zona as cz  # noqa: E402
from src import location_scoring as ls  # noqa: E402
from src.database import RouteDatabase  # noqa: E402
from src.locations import LOCATIONS  # noqa: E402
from src.ml.inputs_bundle import file_hash  # noqa: E402
from streamlit_app.dashboards import recommendation_dashboard as rd  # noqa: E402

# Como podría escribirlas la NSO: en maltés donde el proyecto las tiene en inglés.
EN_MALTES = {
    "Msida": "L-Imsida",
    "Gzira": "Il-Gżira",
    "Sliema": "Tas-Sliema",
    "Valletta": "Il-Belt Valletta",
    "St Julian's": "San Ġiljan",
    "Birkirkara": "Birkirkara",
    "Marsaskala": "Wied il-Għajn",
}
INDICES = dict(zip(LOCATIONS, [111.0, 122.0, 188.0, 133.0, 177.0, 99.0, 44.0]))
ANIO = 2041  # un año que solo puede haber salido del manifiesto

APP = """
import sys
sys.path.insert(0, {raiz!r})
from streamlit_app.dashboards import recommendation_dashboard as rd
rd.main()
"""


@pytest.fixture(autouse=True)
def limpiar():
    st.cache_data.clear()
    st.cache_resource.clear()
    yield
    st.cache_data.clear()
    st.cache_resource.clear()


def libro(ruta, filas, encabezado=("Locality", "2040", str(ANIO)), hoja="Index", combinar=()):
    wb = Workbook()
    ws = wb.active
    ws.title = hoja
    ws.append(["Relative price levels (datos inventados)"])
    ws.append(list(encabezado))
    for fila in filas:
        ws.append(list(fila))
    for rango in combinar:
        ws.merge_cells(rango)
    wb.save(ruta)
    return ruta


def filas_completas(**cambios):
    """Una localidad ficticia primero (para que la primera fila de datos no sea de una zona) y las siete zonas; la columna
    del año anterior lleva otros valores."""
    filas = [["Raħal Fittizju", 50.0, 60.0]]
    for zona, nombre in EN_MALTES.items():
        filas.append([nombre, INDICES[zona] + 1, cambios.get(zona, INDICES[zona])])
    return filas


def artefacto(directorio, sin=()):
    filas = {z: (EN_MALTES[z], v) for z, v in INDICES.items() if z not in sin}
    cz.write_coste(directorio, filas, {"anio": ANIO, "sin_valor": {z: "prueba" for z in sin}})
    return directorio


# ---- mapeo de nombres ----------------------------------------------------------------------------------------------
def test_cada_zona_se_reconoce_en_ingles_y_en_maltes():
    """Las siete zonas tienen grafías, incluida la suya y la maltesa. Si una falta, esa zona se queda sin valor."""
    assert set(cz.GRAFIAS) == set(LOCATIONS)
    for zona, nombre in EN_MALTES.items():
        assert cz.zona_de(zona) == zona and cz.zona_de(nombre) == zona
    assert cz.zona_de("Marsaskala") == cz.zona_de("Wied il-Għajn") == "Marsaskala"


def test_cada_grafia_con_letra_maltesa_tiene_tambien_la_de_letra_simple():
    """QA: «Marsaskala (Wied il-Ghajn)» no casaba aunque la forma con «ħ» sí. La «ħ» es precompuesta y ninguna
    normalización la reduce a «h», así que cada variante hay que escribirla; esto vigila que no falte ninguna."""
    simples = str.maketrans("ħĦġĠżŻċĊ", "hHgGzZcC")
    for zona, grafias in cz.GRAFIAS.items():
        for grafia in grafias:
            assert grafia.translate(simples) in grafias, f"{zona}: falta la forma simple de {grafia}"
            assert cz.zona_de(grafia.translate(simples)) == zona


def test_el_mapeo_solo_iguala_tipografia_no_adivina_nombres():
    """Mayúsculas, apóstrofo curvo, guion largo y asterisco de nota son la misma grafía; un nombre parecido o con un
    acento que nadie declaró NO casa: casar la localidad equivocada cambiaría el ranking sin que se notara."""
    assert cz.zona_de("  ST JULIAN’S * ") == "St Julian's"
    assert cz.zona_de("Tas–Sliema") == "Sliema"
    for ajeno in ("Gzíra", "Sliema Creek", "San Ġwann", "Santa Venera", "", None, 7):
        assert cz.zona_de(ajeno) is None, ajeno


# ---- lectura del XLSX ----------------------------------------------------------------------------------------------
def test_la_herramienta_toma_el_ultimo_anio_y_escribe_un_artefacto_integro(tmp_path):
    """Con dos años elige el último, casa los nombres malteses y lo escrito se lee de vuelta con su año."""
    xlsx = libro(tmp_path / "a.xlsx", filas_completas())
    assert herramienta.main([str(xlsx), "--out", str(tmp_path / "out")]) == 0
    leido = cz.read_coste(tmp_path / "out")
    assert leido.valores[cz.COLUMNA].to_dict() == INDICES
    assert leido.manifiesto["anio"] == ANIO and leido.manifiesto["origen"]["columna"] == "C"
    assert len(leido.manifiesto["origen"]["sha256"]) == 64


@pytest.mark.parametrize("celda", [None, ":", "c"])
def test_una_zona_suprimida_se_dice_y_no_se_rellena_con_el_anio_anterior(tmp_path, capsys, celda):
    """La NSO suprime localidades. La herramienta sale con error, la nombra y NO toma el valor del año anterior, que sí
    está en el archivo: mezclar años compararía mercados distintos."""
    xlsx = libro(tmp_path / "a.xlsx", filas_completas(Marsaskala=celda))
    assert herramienta.main([str(xlsx), "--out", str(tmp_path / "out")]) == 3
    assert "Marsaskala: sin cifra" in capsys.readouterr().out
    leido = cz.read_coste(tmp_path / "out")
    assert leido.sin_valor == ("Marsaskala",) and leido.valores is None


def test_una_zona_con_una_grafia_desconocida_se_dice_y_ensenia_los_nombres_que_habia(tmp_path, capsys):
    """El fallo de mapeo: la zona no se da por buena y la salida trae el nombre no reconocido para poder añadirlo."""
    filas = [f for f in filas_completas() if f[0] != "Tas-Sliema"] + [["Sliema (North)", 1.0, 150.0]]
    assert herramienta.main([str(libro(tmp_path / "a.xlsx", filas)), "--out", str(tmp_path / "out")]) == 3
    salida = capsys.readouterr().out
    assert "Sliema: no aparece" in salida and "Sliema (North)" in salida
    assert cz.read_coste(tmp_path / "out").valores is None


def test_un_anio_combinado_sobre_dos_columnas_no_se_resuelve_a_ciegas(tmp_path):
    """Índice y recuento bajo el mismo año en celdas combinadas: el recuento pasaría por índice. Hay que preguntar, y
    con --columna se lee la elegida."""
    filas = [[EN_MALTES[z], v, 300.0] for z, v in INDICES.items()]
    xlsx = libro(tmp_path / "a.xlsx", filas, encabezado=("Locality", str(ANIO), None), combinar=("B2:C2",))
    with pytest.raises(herramienta.ArchivoInesperado, match="2 columnas.*--columna"):
        herramienta.extraer(xlsx)
    assert herramienta.extraer(xlsx, columna="b")["filas"]["Sliema"] == ("Tas-Sliema", INDICES["Sliema"])


def test_sin_anio_en_el_encabezado_se_pide(tmp_path):
    """El año va a la pantalla: no se inventa. Con --columna y --anio se puede seguir."""
    xlsx = libro(tmp_path / "a.xlsx", filas_completas(), encabezado=("Locality", "Index", "Other"))
    with pytest.raises(herramienta.ArchivoInesperado, match="--columna y --anio"):
        herramienta.extraer(xlsx)
    with pytest.raises(herramienta.ArchivoInesperado, match="--anio"):
        herramienta.extraer(xlsx, columna="C")
    assert herramienta.extraer(xlsx, columna="C", anio=ANIO)["anio"] == ANIO


def test_precios_en_euros_no_pasan_por_indice(tmp_path, capsys):
    """Una columna de €/m² tiene año y cifras, pero no es «media nacional = 100»: no se escribe nada."""
    filas = [[n, 2000.0, 2500.0] for n in EN_MALTES.values()]
    assert herramienta.main([str(libro(tmp_path / "a.xlsx", filas)), "--out", str(tmp_path / "out")]) == 1
    assert "no parece un índice" in capsys.readouterr().out
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    "filas, mensaje",
    [
        ([["Raħal Fittizju", 1.0, 2.0]], "no se reconoce ninguna localidad"),
        ([["Tas-Sliema", 1.0, 120.0], ["Tas-Sliema", 1.0, 130.0]], "más de una fila"),
        ([["Tas-Sliema", "Il-Gżira", 120.0]], "varias columnas"),
        ([["Tas-Sliema", ":", ":"]], "ninguna columna con cifras"),
    ],
)
def test_un_archivo_con_otra_forma_se_explica(tmp_path, filas, mensaje):
    """La forma real no se conoce: cada desviación da un mensaje concreto, no un KeyError."""
    with pytest.raises(herramienta.ArchivoInesperado, match=mensaje):
        herramienta.extraer(libro(tmp_path / "a.xlsx", filas))


def test_lo_que_no_es_un_xlsx_y_las_hojas_dudosas_tambien_se_explican(tmp_path):
    """Un archivo que no es XLSX, una hoja inexistente y localidades en dos hojas."""
    roto = tmp_path / "roto.xlsx"
    roto.write_text("esto no es un zip")
    with pytest.raises(herramienta.ArchivoInesperado, match="como XLSX"):
        herramienta.extraer(roto)
    xlsx = libro(tmp_path / "a.xlsx", filas_completas())
    with pytest.raises(herramienta.ArchivoInesperado, match="las hay: Index"):
        herramienta.extraer(xlsx, hoja="Otra")
    from openpyxl import load_workbook

    wb = load_workbook(xlsx)
    wb.copy_worksheet(wb["Index"]).title = "Copia"
    wb.save(xlsx)
    with pytest.raises(herramienta.ArchivoInesperado, match="--hoja"):
        herramienta.extraer(xlsx)
    assert herramienta.extraer(xlsx, hoja="Index")["anio"] == ANIO


@pytest.mark.parametrize("celda", ["1,050", "1.050", "1 050", "1.050,5", "1,050*"])
def test_un_separador_de_millares_se_dice_como_formato_y_no_como_columna_equivocada(tmp_path, capsys, celda):
    """Code-review: «1,050» se leía como 1,05, saltaba el rango del índice y el mensaje mandaba a cambiar de columna."""
    xlsx = libro(tmp_path / "a.xlsx", filas_completas(Sliema=celda))
    assert herramienta.main([str(xlsx), "--out", str(tmp_path / "out")]) == 1
    salida = capsys.readouterr().out
    assert "no entendí el formato del número" in salida and f"«{celda}»" in salida
    assert "no parece un índice" not in salida
    assert not (tmp_path / "out").exists()


def test_una_columna_entera_con_millares_tambien_se_explica_como_formato(tmp_path):
    """Si TODAS las cifras vienen así, no vale decir que no hay columnas con cifras."""
    filas = [[n, "2,000", "2,500"] for n in EN_MALTES.values()]
    with pytest.raises(herramienta.ArchivoInesperado, match="no entendí el formato del número"):
        herramienta.extraer(libro(tmp_path / "a.xlsx", filas))


def test_los_millares_en_una_columna_que_no_se_elige_no_estorban(tmp_path):
    """Un recuento con separador de millares al lado del índice no puede impedir leer el índice."""
    filas = [[n, "1,200", INDICES[z]] for z, n in EN_MALTES.items()]
    xlsx = libro(tmp_path / "a.xlsx", filas, encabezado=("Locality", "Count", str(ANIO)))
    assert herramienta.extraer(xlsx)["filas"]["Sliema"] == ("Tas-Sliema", INDICES["Sliema"])


@pytest.mark.parametrize("celda", [-7.0, 0.0, 1.6])
def test_una_cifra_demasiado_baja_no_se_achaca_a_euros_ni_a_un_recuento(tmp_path, capsys, celda):
    """QA: un negativo, un cero o una fracción sugerían «¿€/m² o un recuento?», que no es ninguna de las dos cosas."""
    xlsx = libro(tmp_path / "a.xlsx", filas_completas(Sliema=celda))
    assert herramienta.main([str(xlsx), "--out", str(tmp_path / "out")]) == 1
    salida = capsys.readouterr().out
    assert f"Sliema vale {celda:g}" in salida and "Comprueba esa celda" in salida
    assert "€/m²" not in salida and "recuento" not in salida
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("celda, se_acepta", [(10.0, True), (500.0, True), (9.99, False), (500.01, False)])
def test_los_bordes_del_rango_del_indice_son_10_y_500_incluidos(tmp_path, celda, se_acepta):
    """QA: mover el mínimo o el máximo no hacía fallar nada, y ese rango es la garantía de que un precio en €/m² no pasa
    por índice (docs/COSTE_DE_ALQUILER.md)."""
    xlsx = libro(tmp_path / "a.xlsx", filas_completas(Sliema=celda))
    if se_acepta:
        assert herramienta.extraer(xlsx)["filas"]["Sliema"] == ("Tas-Sliema", celda)
    else:
        with pytest.raises(herramienta.ArchivoInesperado, match="Sliema"):
            herramienta.extraer(xlsx)


@pytest.mark.parametrize(
    "celda, dicho",
    [
        ("n/a", "no entendí la celda, que contiene el texto «n/a»"),
        (True, "no entendí la celda, que contiene un valor lógico"),
        (datetime(2031, 1, 1), "no entendí la celda, que contiene una fecha u hora"),
        (None, "(celda vacía)"),
        (":", "la celda dice «:»: la NSO suprime localidades"),
        ("c*", "la celda dice «c*»: la NSO suprime localidades"),
    ],
)
def test_solo_una_marca_de_supresion_se_atribuye_a_la_nso(tmp_path, capsys, celda, dicho):
    """QA: un texto, un booleano o una fecha se anotaban como supresión de la NSO, con su `repr` de Python incluido. Lo
    que no se entiende se dice como tal, en la consola y en el manifiesto."""
    xlsx = libro(tmp_path / "a.xlsx", filas_completas(Sliema=celda))
    assert herramienta.main([str(xlsx), "--out", str(tmp_path / "out")]) == 3
    salida = capsys.readouterr().out
    motivo = cz.read_coste(tmp_path / "out").manifiesto["sin_valor"]["Sliema"]
    assert dicho in motivo and f"Sliema: {motivo}" in salida
    assert ("suprime" in motivo) == ("suprime" in dicho)
    assert "datetime" not in salida + motivo and f"celda {celda!r}" not in salida + motivo


# ---- integridad del artefacto --------------------------------------------------------------------------------------
def test_sin_artefacto_no_hay_nada_que_decir(tmp_path):
    """Quien no tiene el archivo: ni valores, ni problema, ni zonas que nombrar."""
    assert cz.read_coste(tmp_path) == cz.CosteZona()


@pytest.mark.parametrize("estropicio", ["csv", "sin_manifiesto", "sin_anio", "manifiesto_raro"])
def test_un_artefacto_estropeado_se_rechaza_sin_reventar(tmp_path, estropicio):
    """Un CSV tocado a mano no cuadra con su sha256; sin manifiesto o sin año no se puede declarar el dato."""
    artefacto(tmp_path)
    csv, manifiesto = tmp_path / cz.ARCHIVOS["datos"], tmp_path / cz.ARCHIVOS["manifest"]
    if estropicio == "csv":
        csv.write_text(csv.read_text(encoding="utf-8").replace("188", "18"), encoding="utf-8")
    elif estropicio == "sin_manifiesto":
        manifiesto.unlink()
    elif estropicio == "sin_anio":
        datos = json.loads(manifiesto.read_text(encoding="utf-8"))
        del datos["anio"]
        manifiesto.write_text(json.dumps(datos), encoding="utf-8")
    else:
        manifiesto.write_text("[1, 2]", encoding="utf-8")
    leido = cz.read_coste(tmp_path)
    assert leido.presente and leido.problema and leido.valores is None


@pytest.mark.parametrize(
    "zona, indice",
    [("Sliema", "inf"), ("Sliema", ""), ("Sliema", "0"), ("Sliema", "-5"), (None, "150")],
    ids=["infinito", "vacio", "cero", "negativo", "zona_repetida"],
)
def test_un_csv_con_indices_imposibles_o_zonas_repetidas_se_rechaza_aunque_cuadre_el_hash(tmp_path, zona, indice):
    """QA: se podían quitar estas dos validaciones sin que fallara nada. El sha256 del manifiesto se rehace aquí para que
    la integridad no rechace antes: lo que se prueba es que el contenido se mira. `zona` None duplica una fila."""
    artefacto(tmp_path)
    csv, ruta = tmp_path / cz.ARCHIVOS["datos"], tmp_path / cz.ARCHIVOS["manifest"]
    tabla = pd.read_csv(csv, dtype=str)
    if zona is None:
        tabla = pd.concat([tabla, tabla[tabla["zona"] == "Sliema"].assign(indice=indice)])
    else:
        tabla.loc[tabla["zona"] == zona, "indice"] = indice
    tabla.to_csv(csv, index=False, lineterminator="\n", encoding="utf-8")
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["archivos"][csv.name] = {"filas": len(tabla), "sha256": file_hash(csv)}
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    leido = cz.read_coste(tmp_path)
    assert leido.presente and leido.valores is None
    assert "zonas repetidas o índices que no son números positivos" in leido.problema


@pytest.mark.parametrize("campo", list(cz.DECLARACION))
def test_un_manifiesto_que_declara_otra_cosa_no_se_interpreta(tmp_path, campo):
    """QA: con «uso: comercial» editado a mano, la pantalla decía «es comercial, no comercial». El texto fijo solo vale
    para lo que escribe la herramienta, así que cualquier otra declaración deja el criterio sin usar."""
    artefacto(tmp_path)
    ruta = tmp_path / cz.ARCHIVOS["manifest"]
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos[campo] = "comercial"
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    leido = cz.read_coste(tmp_path)
    assert leido.valores is None and campo in leido.problema


def test_si_la_comprobacion_no_se_puede_importar_se_dice_y_no_se_lanza(tmp_path, monkeypatch):
    """Code-review: el import estaba fuera del `try`, así que en un entorno donde `src.ml` no importa, solo quien tenía
    el artefacto recibía una excepción. Se bloquean el panorama (donde vivía la comprobación) y el módulo donde vive."""
    artefacto(tmp_path)
    for modulo in ("src.ml.panorama", "src.ml.inputs_bundle"):
        monkeypatch.setitem(sys.modules, modulo, None)
    leido = cz.read_coste(tmp_path)
    assert isinstance(leido, cz.CosteZona) and leido.presente and leido.valores is None
    assert "no se pudo importar" in leido.problema


def test_leer_un_artefacto_presente_no_arrastra_scipy(tmp_path):
    """Code-review: la comprobación de integridad vivía en el panorama, así que con el artefacto puesto entraban grid y
    scipy aunque el módulo dijera evitarlos. En un proceso aparte, porque en este ya está todo importado."""
    codigo = (
        "import sys; from src import coste_zona as cz; leido = cz.read_coste(sys.argv[1]); "
        "print(leido.valores is not None, "
        "[m for m in ('scipy', 'src.ml.panorama', 'src.ml.grid') if m in sys.modules])"
    )
    orden = [sys.executable, "-c", codigo, str(artefacto(tmp_path))]
    salida = subprocess.run(orden, cwd=ROOT, capture_output=True, text=True, check=True)
    assert salida.stdout.strip() == "True []"


# ---- el criterio ---------------------------------------------------------------------------------------------------
def test_con_siete_criterios_los_pesos_suman_uno_y_el_coste_pesa_menos_que_los_dos_grandes():
    """0,15: por debajo de población y competencia porque es un proxy; renormalizado, todo suma 1."""
    pesos = ls.pesos_por_defecto(ls.CRITERIOS)
    assert len(pesos) == 7 and sum(pesos.values()) == pytest.approx(1.0)
    assert pesos["coste"] == pytest.approx(0.15 / 1.15)
    assert pesos["coste"] < pesos["competencia"] < pesos["demanda"]
    assert ls.POR_CLAVE["coste"].invertir


def test_el_readme_da_los_pesos_que_de_verdad_hay():
    """QA: el README seguía publicando los pesos de cuando había tres criterios. La tabla se compara con `CRITERIOS`."""
    lineas = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
    i = next(i for i, linea in enumerate(lineas) if linea.startswith("| demanda | competencia |"))
    claves, _, valores = ([c.strip() for c in linea.strip("|").split("|")] for linea in lineas[i : i + 3])
    # La tabla da los pesos «antes de renormalizar»: los de `CRITERIOS`, no `DEFAULT_WEIGHTS`, que ya suma 1.
    assert dict(zip(claves, map(float, valores))) == {c.clave: c.peso_defecto for c in ls.CRITERIOS}


def _tabla_de_referencia():
    return pd.DataFrame(
        {
            "demanda": [13.0, 29.0, 41.0, 7.0, 23.0, 37.0, 11.0],
            "competencia": [5.0, 17.0, 31.0, 29.0, 19.0, 3.0, 2.0],
            "tiempo_viaje_prom": [9.5, 11.25, 13.1, 17.7, 12.3, 8.9, 21.4],
            "mercado_mediana": [0.11, 0.37, 0.53, 0.71, 0.43, 0.29, 0.13],
            "proveedores_mediana": [1.0, 2.5, 3.5, 4.0, 3.0, 2.0, 0.5],
            "diversidad_mediana": [0.2, 0.3, 0.7, 0.9, 0.6, 0.4, 0.1],
        },
        index=pd.Index(list(LOCATIONS), name="zone_name"),
    )


# Puntajes (float.hex) que daba `develop`, antes de que existiera el coste, sobre `_tabla_de_referencia`.
PUNTAJES_DE_DEVELOP = {
    6: {
        "Birkirkara": "0x1.986b213af4d71p-1",
        "Sliema": "0x1.4084f1c7f17d0p-1",
        "Gzira": "0x1.2e2c87dfa289bp-1",
        "St Julian's": "0x1.17ac5491aa7e8p-1",
        "Msida": "0x1.f3ba284e3800ep-2",
        "Valletta": "0x1.4e46a620cbd6fp-2",
        "Marsaskala": "0x1.278df45ac1279p-2",
    },
    3: {
        "Birkirkara": "0x1.e20554c789beap-1",
        "Gzira": "0x1.45c6054bfcf6ap-1",
        "Msida": "0x1.3f21e53b75cafp-1",
        "Sliema": "0x1.27754839e3dfcp-1",
        "St Julian's": "0x1.0a64b7a04022cp-1",
        "Marsaskala": "0x1.8585858585858p-2",
        "Valletta": "0x1.a178cb59947a4p-4",
    },
}


@pytest.mark.parametrize("cuantos", [3, 6])
@pytest.mark.parametrize("estado", ["ausente", "incompleto", "estropeado"])
def test_sin_artefacto_utilizable_el_puntaje_es_bit_a_bit_el_de_develop(tmp_path, monkeypatch, cuantos, estado):
    """Lo que puntúa la pantalla sin artefacto, con uno al que le falta una zona o con uno roto es EXACTAMENTE lo que
    daba `develop`: mismos bits y mismo orden. Si la zona sin valor entrara como 0,5, esto fallaría."""
    if estado != "ausente":
        artefacto(tmp_path, sin=("Marsaskala",) if estado == "incompleto" else ())
    if estado == "estropeado":
        (tmp_path / cz.ARCHIVOS["datos"]).write_text("zona,indice\n", encoding="utf-8")
    tabla = _tabla_de_referencia().iloc[:, :cuantos]
    monkeypatch.setattr(rd, "_features_por_zona", lambda db, categoria: tabla.copy())

    features, criterios = rd._puntuables(None, "food_drink", cz.read_coste(tmp_path))
    pesos = rd.normalize_weights({c.clave: int(c.peso_defecto * 100) for c in criterios}, criterios)
    de_pantalla = ls.score_zones(features, dict(sorted(pesos.items())))
    de_fabrica = ls.score_zones(features)

    esperado = PUNTAJES_DE_DEVELOP[cuantos]
    assert "coste" not in [c.clave for c in criterios] and cz.COLUMNA not in features
    assert [(z, float(v).hex()) for z, v in de_fabrica["score"].items()] == list(esperado.items())
    assert list(de_pantalla.index) == list(esperado)
    assert de_pantalla["score"].to_numpy() == pytest.approx([float.fromhex(v) for v in esperado.values()], abs=1e-15)


def test_con_el_artefacto_el_coste_puntua_invertido(tmp_path, monkeypatch):
    """La zona más barata se lleva el 1 y la más cara el 0: menos coste es mejor."""
    monkeypatch.setattr(rd, "_features_por_zona", lambda db, categoria: _tabla_de_referencia())
    features, criterios = rd._puntuables(None, "food_drink", cz.read_coste(artefacto(tmp_path)))
    out = ls.score_zones(features)
    assert [c.clave for c in criterios][-1] == "coste" and len(criterios) == 7
    assert out.loc["Marsaskala", "coste_norm"] == 1.0 and out.loc["Sliema", "coste_norm"] == 0.0
    assert out["peso_coste"].iloc[0] == pytest.approx(0.15 / 1.15)
    etiqueta = criterios[-1].etiqueta
    assert "residencial" in etiqueta and "venta" in etiqueta and "experimental" in etiqueta and str(ANIO) in etiqueta
    ayuda = criterios[-1].ayuda
    for dicho in (
        "residencial",
        "precio de venta",
        "no alquiler",
        "experimental",
        "nivel relativo",
        "= 100",
        str(ANIO),
    ):
        assert dicho in ayuda, dicho
    assert "National Statistics Office" in ayuda and "not part of the official RPPI" in ayuda


# ---- la API ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("estado", ["incompleto", "estropeado"])
def test_la_api_dice_por_que_puntua_sin_coste_si_el_artefacto_no_sirve(tmp_path, monkeypatch, caplog, estado):
    """La pantalla lo avisa; quien llama a la API también tiene que poder saberlo, también sin pasar pesos."""
    artefacto(tmp_path, sin=("Gzira",) if estado == "incompleto" else ())
    if estado == "estropeado":
        (tmp_path / cz.ARCHIVOS["datos"]).write_text("zona,indice\n", encoding="utf-8")
    monkeypatch.setattr(cz, "DIRECTORIO", tmp_path)
    db = RouteDatabase(tmp_path / "t.csv", tmp_path / "t.db")
    with caplog.at_level(logging.WARNING, logger=ls.logger.name):
        out = ls.recommend_for_category(db, "food_drink")
    assert "coste_norm" not in out
    assert "artefacto local de coste" in caplog.text
    assert ("Gzira" if estado == "incompleto" else "hash") in caplog.text


def test_importar_la_puntuacion_no_arrastra_el_panorama():
    """Code-review: por una constante de texto, el módulo de puntuación cargaba panorama -> grid (scipy) en todos sus
    usuarios. Por lo mismo, el radio de zona no se lee del cliente de Overpass, que traería `requests`. En un proceso
    aparte, porque en este ya está todo importado."""
    codigo = (
        "import sys, src.location_scoring; "
        "print([m for m in ('requests', 'scipy', 'src.ml.panorama', 'src.ml.grid') if m in sys.modules])"
    )
    salida = subprocess.run([sys.executable, "-c", codigo], cwd=ROOT, capture_output=True, text=True, check=True)
    assert salida.stdout.strip() == "[]"


# ---- la pantalla ---------------------------------------------------------------------------------------------------
def pagina(tmp_path, monkeypatch, directorio):
    db = RouteDatabase(tmp_path / "t.csv", tmp_path / "t.db")
    db.save_demographics([{"zone_name": z, "population": 1000 * (i + 1)} for i, z in enumerate(LOCATIONS)])
    monkeypatch.setattr(rd, "get_database", lambda: db)
    monkeypatch.setattr(cz, "DIRECTORIO", directorio)
    at = AppTest.from_string(APP.format(raiz=str(ROOT)), default_timeout=120)
    at.run()
    at.text_input[0].set_value("un restaurante")
    next(b for b in at.button if "Buscar" in b.label).click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _todo_el_texto(at):
    elementos = [*at.caption, *at.markdown, *at.warning, *at.info, *at.success]
    tablas = [str(c) for d in at.dataframe for c in d.value.columns]
    return " ".join([e.value for e in elementos] + [s.label for s in at.slider] + tablas)


def test_la_pantalla_sin_artefacto_no_menciona_el_coste(tmp_path, monkeypatch):
    """Quien no tiene el archivo no ve deslizador, columna, aviso ni «no se ofrece Coste»."""
    at = pagina(tmp_path, monkeypatch, tmp_path / "vacio")
    texto = _todo_el_texto(at)
    assert not any(s.key == "reco_peso_coste" for s in at.slider)
    assert "Venta residencial" not in texto and "Coste es un proxy" not in texto
    assert "Coste bajo" not in texto and "NSO" not in texto and "criterio de **coste**" not in texto
    assert "Precio de venta residencial" not in texto


def test_la_pantalla_declara_las_cuatro_cosas_con_el_anio_del_manifiesto(tmp_path, monkeypatch):
    """A la vista (no solo en la ayuda plegada): residencial, de venta, experimental, nivel relativo con su año, y la
    fuente. El deslizador y la columna de la tabla también salen."""
    at = pagina(tmp_path, monkeypatch, artefacto(tmp_path / "coste"))
    # Texto normal y no `caption`: en tema claro el `caption` se quedaba en 3,89:1.
    assert not any("Coste es un proxy" in c.value for c in at.caption)
    aviso = next(c.value for c in at.markdown if "Coste es un proxy" in c.value)
    for dicho in (
        "no el alquiler de un local",
        "residencial",
        "precio de venta",
        "experimental",
        "nivel relativo",
        "media nacional = 100",
        str(ANIO),
        "National Statistics Office (NSO) Malta",
    ):
        assert dicho in aviso, dicho
    deslizador = next(s for s in at.slider if s.key == "reco_peso_coste")
    assert str(ANIO) in deslizador.label and deslizador.value == 15
    assert any("Precio de venta residencial (nacional = 100)" in d.value.columns for d in at.dataframe)


def test_la_pantalla_nombra_la_zona_sin_valor_y_no_ofrece_el_coste(tmp_path, monkeypatch):
    """Con una zona sin valor no se puntúa a medias: se nombra la zona y el criterio no aparece."""
    at = pagina(tmp_path, monkeypatch, artefacto(tmp_path / "coste", sin=("Marsaskala", "Gzira")))
    aviso = next(w.value for w in at.warning if "coste" in w.value)
    assert "Gzira, Marsaskala" in aviso
    assert not any(s.key == "reco_peso_coste" for s in at.slider)
    assert not any("Coste es un proxy" in c.value for c in at.markdown)


def test_lo_que_se_lee_antes_del_aviso_no_puede_tomarse_por_alquiler(tmp_path, monkeypatch):
    """Revisión visual: el resumen y el gráfico decían «Coste bajo (proxy)» a unas cuatro pantallas del aviso. El nombre
    que se ve en el resumen, el gráfico y las tablas tiene que decir ya que es venta y residencial."""
    corta = ls.POR_CLAVE["coste"].corta
    assert "residencial" in corta.lower() and "venta" in corta.lower() and "coste" not in corta.lower()
    at = pagina(tmp_path, monkeypatch, artefacto(tmp_path / "coste"))
    graficos = " ".join(g.proto.spec for g in at.get("plotly_chart"))
    assert corta in graficos and "Coste bajo (proxy)" not in graficos
    assert any(f"{corta} (0-1)" in d.value.columns for d in at.dataframe)
    assert any(str(c).startswith(f"{corta} (peso ") for d in at.dataframe for c in d.value.columns)


def test_la_pantalla_avisa_de_un_artefacto_estropeado(tmp_path, monkeypatch):
    """Quien puso el archivo y no lo ve puntuar tiene que saber por qué."""
    directorio = artefacto(tmp_path / "coste")
    (directorio / cz.ARCHIVOS["datos"]).write_text("zona,indice\n", encoding="utf-8")
    at = pagina(tmp_path, monkeypatch, directorio)
    assert any("no es de fiar" in w.value and "hash" in w.value for w in at.warning)


# openpyxl abre xlsx, xlsm, xltx y xltm; los demás son formatos en que también podría llegar el original.
HOJAS_DE_CALCULO = tuple(f"nso.{e}" for e in ("xls", "xlsx", "xlsm", "xlsb", "xltx", "xltm", "ods", "XLSX", "Xltm"))

# El artefacto, tal cual, en mayúsculas, capitalizado, con solo la extensión en mayúsculas y como copia renombrada.
# Derivadas de `cz.ARCHIVOS` para que un cambio de nombre no deje la prueba vigilando el nombre viejo.
VARIANTES_DEL_ARTEFACTO = tuple(
    variante
    for nombre in cz.ARCHIVOS.values()
    for base, extension in [(Path(nombre).stem, Path(nombre).suffix)]
    for variante in (
        nombre,
        nombre.upper(),
        base.title() + extension,
        base + extension.upper(),
        f"{base}_v2{extension}",
    )
)


@pytest.mark.skipif(shutil.which("git") is None, reason="hace falta git para preguntarle qué ignora")
def test_git_ignora_el_artefacto_en_cualquier_carpeta(tmp_path):
    """Code-review: los patrones estaban anclados a `data/ml/`, pero `--out` admite cualquier carpeta; con `--out data/` un
    `git add -A` subía cifras del NSO a un repositorio público. Y en QA, los del artefacto solo cazaban minúsculas, así
    que en Linux `COSTE_ZONA.CSV` era versionable. El código `src/coste_zona.py` tiene que seguir versionándose. Se le
    pregunta a git, en un repositorio de usar y tirar con este `.gitignore`, para que valga también en una copia
    exportada sin `.git`."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    shutil.copy(ROOT / ".gitignore", tmp_path / ".gitignore")

    def ignorado(ruta):
        # `ignorecase=false`: en Windows git no distingue mayúsculas y taparía un patrón que en Linux sí falla.
        orden = ["git", "-C", str(tmp_path), "-c", "core.excludesFile=", "-c", "core.ignorecase=false"]
        orden += ["check-ignore", "-q", ruta]
        return subprocess.run(orden).returncode == 0

    for nombre in VARIANTES_DEL_ARTEFACTO:
        for carpeta in ("", "data/", "data/ml/", "data/otra/mas/", "salida/"):
            assert ignorado(carpeta + nombre), carpeta + nombre
    for nombre in HOJAS_DE_CALCULO:
        for carpeta in ("", "data/ml/", "salida/"):
            assert ignorado(carpeta + nombre), carpeta + nombre
    # se ignoran esos archivos, no `data/ml/`, que sí se versiona
    assert not ignorado("data/ml/panorama.csv") and not ignorado("data/ml/panorama_manifest.json")
    assert not ignorado("src/coste_zona.py") and not ignorado("tests/test_coste_zona.py")


def test_docker_ignora_el_artefacto_en_cualquier_carpeta():
    """En `.dockerignore` un patrón sin `**/` solo vale para la raíz del contexto, así que solo cuentan los que lo llevan.
    Han de cazar el artefacto en cualquier combinación de mayúsculas sin llevarse `src/coste_zona.py`, que la imagen
    necesita para arrancar."""
    lineas = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    patrones = [linea[3:] for linea in lineas if linea.startswith("**/")]
    for nombre in (*VARIANTES_DEL_ARTEFACTO, *HOJAS_DE_CALCULO):
        assert any(fnmatchcase(nombre, p) for p in patrones), nombre
    for nombre in ("coste_zona.py", "panorama.csv", "panorama_manifest.json"):
        assert not any(fnmatchcase(nombre, p) for p in patrones), nombre
    assert "data/ml/" not in lineas and "data/ml" not in lineas
