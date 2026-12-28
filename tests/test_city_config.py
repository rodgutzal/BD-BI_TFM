"""Configuración de ciudad (src/city_config.py) y huella de rejilla de los artefactos por celda de data/ml/."""

import importlib
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import city_config  # noqa: E402
from src.ml import grid, panorama, places  # noqa: E402

DATA_ML = ROOT / "data" / "ml"
MANIFIESTOS = (
    panorama.ARCHIVOS["manifest"],
    places.ARCHIVOS["manifest"],
    places.ARCHIVOS_COSTA["manifest"],
)


def con_otra_configuracion(cambios: str, expresion: str) -> str:
    """Ejecuta `expresion` en un intérprete nuevo con la configuración cambiada ANTES de importar nada que la use, que es
    como la vería quien edita city_config.py. En este proceso no se puede: los módulos ya la leyeron."""
    codigo = f"from src import city_config\n{cambios}\n{expresion}"
    r = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", codigo], cwd=ROOT, capture_output=True, text=True, encoding="utf-8"
    )
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture
def copia_ml(tmp_path):
    """Copia de los artefactos versionados, para alterar sus manifiestos sin tocar data/."""
    destino = tmp_path / "ml"
    destino.mkdir()
    for archivo in DATA_ML.iterdir():
        if archivo.name.startswith(("panorama", "cell_")):
            shutil.copy(archivo, destino / archivo.name)
    return destino


def poner_rejilla(directorio: Path, nombres=MANIFIESTOS, valor="otra") -> None:
    for nombre in nombres:
        ruta = directorio / nombre
        manifiesto = json.loads(ruta.read_text(encoding="utf-8"))
        manifiesto[grid.CLAVE_REJILLA] = valor
        ruta.write_text(json.dumps(manifiesto), encoding="utf-8")


def test_la_configuracion_llega_a_quien_la_usa():
    """Cambiar city_config cambia localidades, rutas, rejilla, nivel administrativo, idioma de los nombres, costa y
    canario. Importa porque una clave que nadie lee haría creer que se replicó la ciudad mientras todo sigue en Malta.
    """
    salida = con_otra_configuracion(
        "city_config.LOCALIDADES = {'A': (1.0, 2.0), 'B': (1.1, 2.1)}\n"
        "city_config.RUTAS = [('A', 'B')]\n"
        "city_config.SOUTH, city_config.NORTH, city_config.WEST, city_config.EAST = 0.9, 1.2, 1.9, 2.2\n"
        "city_config.NIVEL_LOCALIDAD = 9\n"
        "city_config.IDIOMA_NOMBRES_OSM = 'fr'\n"
        "city_config.BBOX_COSTA = (0.0, 1.0, 2.0, 3.0)\n"
        "city_config.CANARIO_BBOX = (1.0, 2.0, 1.05, 2.05)\n"
        "city_config.CANARIO_MIN_ELEMENTOS = 3",
        "import json\n"
        "from src.locations import LOCATIONS, ROUTES\n"
        "from src.ml import grid, places\n"
        "from tools import build_cell_places, build_coastline, download_osm_history as h\n"
        "print(json.dumps([list(LOCATIONS), ROUTES, grid.SOUTH, grid.EAST,\n"
        '                  \'admin_level"="9"\' in build_cell_places.construir_consulta(),\n'
        "                  places.nombre_de({'name:fr': 'fr', 'name:en': 'en'}), build_coastline.BBOX_ARCHIPIELAGO,\n"
        "                  h.CANARIO_BBOX, h.CANARIO_MIN_ELEMENTOS]))",
    )
    assert json.loads(salida) == [
        ["A", "B"],
        [["A", "B"]],
        0.9,
        2.2,
        True,
        "fr",
        [0.0, 1.0, 2.0, 3.0],
        [1.0, 2.0, 1.05, 2.05],
        3,
    ]


def test_la_consulta_de_pois_cubre_la_rejilla_de_otra_ciudad_sin_tocar_margenes():
    """Santander (docs/REPLICABILIDAD.md §9.1): otra latitud, así que otro coseno, y 46 × 50 celdas. Con la caja sacada
    de las localidades la rejilla se salía unos 213 m al este; aquí no se pasa ningún margen."""
    salida = con_otra_configuracion(
        "city_config.LOCALIDADES = {'Santander': (43.4619, -3.8100), 'El Sardinero': (43.4745, -3.7820),\n"
        "    'Santa Cruz de Bezana': (43.4429, -3.9049), 'Camargo': (43.4301, -3.8616),\n"
        "    'El Astillero': (43.4002, -3.8186)}\n"
        "city_config.RUTAS = [('Santander', 'El Sardinero')]\n"
        "city_config.SOUTH, city_config.NORTH = 43.386, 43.489\n"
        "city_config.WEST, city_config.EAST = -3.919, -3.767",
        "import json\n"
        "from src.locations import LOCATIONS\n"
        "from src.poi_client import OverpassClient\n"
        "class R:\n"
        "    def raise_for_status(self): pass\n"
        "    def json(self): return {'elements': []}\n"
        "consultas = []\n"
        "c = OverpassClient()\n"
        "c.session.post = lambda url, data, timeout: consultas.append(data['data']) or R()\n"
        "c.fetch_pois(LOCATIONS)\n"
        "print(json.dumps([len(consultas), consultas[0].split('(')[-1].split(')')[0]]))",
    )
    peticiones, caja = json.loads(salida)
    sur, oeste, norte, este = (float(v) for v in caja.split(","))

    dlat = 250 / 111_320
    dlon = 250 / (111_320 * math.cos(math.radians((43.386 + 43.489) / 2)))
    assert peticiones == 1
    assert sur <= 43.386 and oeste <= -3.919
    assert norte >= 43.386 + 46 * dlat - 1e-9
    assert este >= -3.919 + 50 * dlon - 1e-9
    # Y sin pasarse: al sur y al norte manda la rejilla; al oeste y al este, el radio de Santa Cruz y de El Sardinero.
    r_lon = 1500 / 111_194.9
    assert sur == pytest.approx(43.386, abs=1e-5) and norte == pytest.approx(43.386 + 46 * dlat, abs=1e-5)
    assert oeste == pytest.approx(-3.9049 - r_lon / math.cos(math.radians(43.4429)), abs=1e-5)
    assert este == pytest.approx(-3.7820 + r_lon / math.cos(math.radians(43.4745)), abs=1e-5)


def test_el_contexto_y_las_calles_llegan_al_borde_real_de_la_rejilla_de_otra_ciudad():
    """Gemelo con Santander de los de Malta: la propiedad es de la fórmula. Se compara por los dos lados el contexto y
    las dos consultas de calles y localidades con el borde de sus 46 × 50 celdas."""
    salida = con_otra_configuracion(
        "city_config.SOUTH, city_config.NORTH = 43.386, 43.489\n" "city_config.WEST, city_config.EAST = -3.919, -3.767",
        "import json\n"
        "from tools import build_cell_places as b, download_osm_context as d\n"
        "f = d.bbox_franjas(3)\n"
        "consultas = [b.construir_consulta(), b.construir_consulta_calles()]\n"
        "print(json.dumps([[f[0][0], f[0][1], f[-1][2], f[-1][3]], *consultas]))",
    )
    contexto, *consultas = json.loads(salida)

    dlat = 250 / 111_320
    dlon = 250 / (111_320 * math.cos(math.radians((43.386 + 43.489) / 2)))
    esperada = [43.386, -3.919, 43.386 + 46 * dlat, -3.919 + 50 * dlon]
    assert contexto == pytest.approx(esperada, abs=1e-6)
    for consulta in consultas:
        caja = consulta.split("](")[-1].split(")")[0]
        assert [float(v) for v in caja.split(",")] == pytest.approx(esperada, abs=1e-6)


@pytest.mark.parametrize("norte", [35.94001, 35.93999])
def test_mover_el_norte_un_metro_sigue_invalidando_el_historico_anclado(norte):
    """Ni el número de filas ni el borde norte cambian: solo el este, 0,8 mm, a través del coseno. Es el caso más fino
    que se vigila, y el redondeo con el que se comparan las cajas no puede tragárselo."""
    salida = con_otra_configuracion(
        f"city_config.NORTH = {norte}",
        "import json\n"
        "from tools import download_osm_history as dh\n"
        "huella = json.loads(dh.HUELLA_POR_DEFECTO.read_text(encoding='utf-8'))\n"
        "print(dh.problema_de_area(huella['area'], 'la huella'))",
    )
    assert "registra otra área" in salida


def test_la_pantalla_avisa_si_las_calles_se_pidieron_con_otra_caja(copia_ml):
    """Una marca que nadie lee no es una garantía: quien mira la pantalla tiene que ver el aviso, y con la consulta al
    día no debe verlo."""
    ruta = copia_ml / places.ARCHIVOS["manifest"]
    manifiesto = json.loads(ruta.read_text(encoding="utf-8"))
    for clave in places.CLAVES_CONSULTA:
        manifiesto[clave] = f'way["highway"]({places.bbox_consulta()});'
    ruta.write_text(json.dumps(manifiesto), encoding="utf-8")
    assert not [w for w in _pantalla(copia_ml).warning if places.CAJA_SIN_CONFIRMAR in w.value]

    manifiesto["consulta_calles"] = 'way["highway"](35.840000,14.440000,35.940000,14.580000);'
    ruta.write_text(json.dumps(manifiesto), encoding="utf-8")
    at = _pantalla(copia_ml)

    assert not at.exception
    (aviso,) = [w.value for w in at.warning if places.CAJA_SIN_CONFIRMAR in w.value]
    assert places.ARCHIVOS["manifest"] in aviso and "tools/build_cell_places.py" in aviso


def test_nivel_e_idioma_de_la_localidad_se_leen_al_mismo_tiempo(monkeypatch):
    """Regresión de la revisión: el nivel administrativo se enlazaba al importar y el idioma al llamar, así que cambiar
    los dos en caliente aplicaba el idioma e ignoraba el nivel en silencio. Ambos se leen al llamar, también en la consulta.
    """
    from tools import build_cell_places

    anillo = [{"lat": la, "lon": lo} for la, lo in ((0, 0), (0, 1), (1, 1), (0, 0))]
    elemento = {
        "type": "relation",
        "id": 1,
        "tags": {"admin_level": "9", "name:fr": "Ville", "name:en": "Town"},
        "members": [{"type": "way", "role": "outer", "geometry": anillo}],
    }
    monkeypatch.setattr(city_config, "NIVEL_LOCALIDAD", 9)
    monkeypatch.setattr(city_config, "IDIOMA_NOMBRES_OSM", "fr")
    assert [loc.nombre for loc in places.parse_boundaries([elemento])] == ["Ville"]
    assert '["admin_level"="9"]' in build_cell_places.construir_consulta()


def test_el_pais_de_data_commons_sale_de_la_configuracion():
    """El país decide la tasa de crecimiento de la población: un `--country` fijado a Malta escalaría otra ciudad con el
    crecimiento maltés (docs/REPLICABILIDAD.md)."""
    salida = con_otra_configuracion(
        "city_config.PAIS_DATA_COMMONS = 'country/XXX'",
        "import sys\n"
        "from src import demographics_extraction as d\n"
        "d.RouteDatabase = lambda *a: None\n"
        "d.DemographicsClient = lambda **k: None\n"
        "d.os.environ['DATACOMMONS_API_KEY'] = 'x'\n"
        "d.run_diagnose = lambda db, client, pais: print(pais)\n"
        "sys.argv = ['x', '--diagnose']\n"
        "d.main()",
    )
    assert salida.splitlines()[-1] == "country/XXX"


def test_la_rejilla_configurada_es_la_de_los_artefactos_versionados():
    """Los artefactos de data/ml/ son de la rejilla histórica, la graben (los escritos desde que existe la clave) o no
    (a los anteriores se les atribuye): con la configuración de Malta deben seguir valiendo. Si alguien mueve la rejilla,
    este test dice que hay que regenerarlos."""
    for nombre in MANIFIESTOS:
        manifiesto = json.loads((DATA_ML / nombre).read_text(encoding="utf-8"))
        assert manifiesto.get(grid.CLAVE_REJILLA, grid.REJILLA_SIN_CLAVE) == grid.REJILLA_SIN_CLAVE, nombre
    assert grid.huella_rejilla() == grid.REJILLA_SIN_CLAVE
    assert panorama.verify_outputs(DATA_ML) == []
    assert places.read_places(DATA_ML) is not None  # la caja de la consulta se avisa aparte (tests/test_ml_places.py)
    assert places.verify_coast(DATA_ML) == []


@pytest.mark.parametrize(
    "cambio,cambia",
    [
        ("city_config.EAST = 14.5801", False),  # sigue dentro de la columna 51
        ("city_config.EAST = 14.59", True),  # más columnas
        ("city_config.NORTH = 35.9401", True),  # misma cuenta de filas, pero cambia el paso en longitud
        ("city_config.SOUTH = 35.839", True),
        ("city_config.WEST = 14.439", True),
        ("import src.ml.grid as g", False),
    ],
)
def test_la_huella_cambia_solo_si_cambian_las_celdas(cambio, cambia):
    """Dos configuraciones con los mismos `cell_id` en los mismos lugares no pueden dar por rancio nada; cualquier otra
    diferencia sí, aunque el número de filas y columnas no se mueva."""
    salida = con_otra_configuracion(cambio, "from src.ml import grid\nprint(grid.huella_rejilla())")
    assert (salida != grid.REJILLA_SIN_CLAVE) is cambia


def test_un_artefacto_sin_clave_queda_rancio_si_la_configuracion_cambia():
    """El caso que de verdad ocurrirá al replicar: se edita city_config y data/ml/ sigue siendo el de Malta, sin clave.
    Darlo por bueno mezclaría celdas de dos rejillas sin ningún aviso."""
    salida = con_otra_configuracion(
        "city_config.SOUTH = 35.830",
        "from src.ml import panorama, places\n"
        "print(panorama.verify_outputs('data/ml'))\n"
        "print(places.read_coast('data/ml') is None, places.read_places('data/ml') is None)",
    )
    assert "otra rejilla" in salida and "tools/build_panorama.py" in salida
    assert salida.endswith("True True")


def test_lo_que_se_escribe_graba_la_rejilla_actual(tmp_path, copia_ml):
    """Los tres escritores graban la huella, y pisan la que venga heredada de otro manifiesto (la herramienta que deriva
    un panorama de otro copia claves del anterior)."""
    tabla = panorama.read_panorama(copia_ml).set_index("cell_id")
    conteos = panorama.read_counts(copia_ml)
    destino = tmp_path / "nuevo"
    heredada = {grid.CLAVE_REJILLA: "heredada"}
    escritos = [
        panorama.write_outputs(destino, tabla, conteos, heredada),
        places.write_places(
            destino,
            pd.DataFrame([["r00c00", "", "", "", "", None]], columns=list(places.COLUMNAS)),
            heredada,
        ),
        places.write_coast(
            destino, pd.DataFrame([["r00c00", 0, 0, "mar"]], columns=list(places.COLUMNAS_COSTA)), heredada
        ),
    ]
    assert [m[grid.CLAVE_REJILLA] for m in escritos] == [grid.huella_rejilla()] * 3


@pytest.mark.parametrize("parte", ["SOUTH", "WEST", "DLAT", "DLON", "N_ROWS", "N_COLS"])
def test_cada_parte_de_la_huella_cuenta_por_si_sola(monkeypatch, parte):
    """Moviendo la configuración, el paso y el número de filas cambian acompañados, y una huella que olvidara uno seguiría
    pasando: aquí se altera cada parte sola."""
    monkeypatch.setattr(grid, parte, getattr(grid, parte) + 1)
    assert grid.huella_rejilla() != grid.REJILLA_SIN_CLAVE


def test_lo_generado_con_otra_rejilla_no_se_lee(tmp_path, copia_ml, monkeypatch):
    """Se genera un artefacto, se cambia la rejilla y se lee: cada lector lo rechaza y dice qué pasa. Incluye
    `verificar=False`, que salta los hashes pero no puede saltarse esto."""
    tabla = panorama.read_panorama(copia_ml).set_index("cell_id")
    conteos = panorama.read_counts(copia_ml)
    destino = tmp_path / "generado"
    panorama.write_outputs(destino, tabla, conteos, {})
    assert panorama.verify_outputs(destino) == []  # con la misma configuración sigue valiendo
    assert len(panorama.read_panorama(destino)) == len(tabla)

    monkeypatch.setattr(grid, "SOUTH", grid.SOUTH - 0.01)
    (problema,) = panorama.verify_outputs(destino)
    assert "otra rejilla" in problema and "tools/build_panorama.py" in problema
    for lector in (panorama.read_panorama, panorama.read_counts):
        for verificar in (True, False):
            with pytest.raises(ValueError, match="otra rejilla"):
                lector(destino, verificar=verificar)


@pytest.mark.parametrize("lector", [panorama.read_panorama, panorama.read_counts])
def test_sin_manifiesto_no_se_leen_celdas_ni_sin_verificar(tmp_path, lector):
    """Sin manifiesto no hay forma de saber de qué rejilla son los `cell_id`."""
    with pytest.raises(ValueError, match="manifiesto"):
        lector(tmp_path, verificar=False)


def _pantalla(directorio: Path) -> AppTest:
    def script(ruta):
        from streamlit_app.dashboards.panorama_section import render_panorama_section

        render_panorama_section("food_drink", data_dir=ruta)

    at = AppTest.from_function(script, args=(str(directorio),), default_timeout=60)
    return at.run()


def test_la_pantalla_dice_que_el_panorama_es_de_otra_rejilla(copia_ml):
    """Quien cambia la configuración tiene que saber por qué desapareció el panorama y con qué se regenera."""
    poner_rejilla(copia_ml)
    at = _pantalla(copia_ml)
    assert not at.exception
    assert any("otra rejilla" in i.value and "tools/build_panorama.py" in i.value for i in at.info)


def test_la_pantalla_avisa_si_costa_o_calles_son_de_otra_rejilla(copia_ml):
    """Con el panorama regenerado pero no la costa ni las calles, la pantalla degradaría en silencio («cerca de …»). Con
    todo al día no debe avisar."""
    assert not [w for w in _pantalla(copia_ml).warning if "rancio" in w.value]
    poner_rejilla(copia_ml, MANIFIESTOS[1:])
    at = _pantalla(copia_ml)
    assert not at.exception
    avisos = [w.value for w in at.warning if "rancio" in w.value]
    assert len(avisos) == 2
    assert any("tools/build_coastline.py" in a for a in avisos)
    assert any("tools/build_cell_places.py" in a for a in avisos)


def test_la_lista_de_mediciones_locales_coincide_con_las_marcas_del_codigo():
    """El test de abajo se parametriza desde la lista, así que borrar una entrada solo le quitaba un caso. Aquí la otra
    fuente son las marcas del código: toda constante marcada está en la lista y viceversa."""
    marcadas = set()
    for carpeta in ("src", "tools", "streamlit_app"):
        for ruta in (ROOT / carpeta).rglob("*.py"):
            pendiente = False
            for linea in ruta.read_text(encoding="utf-8").splitlines():
                if linea.startswith("# MEDICIÓN LOCAL"):
                    pendiente = True
                elif pendiente and not linea.startswith("#"):
                    modulo = ".".join(ruta.relative_to(ROOT).with_suffix("").parts)
                    marcadas.add(f"{modulo}.{linea.split('=')[0].split(':')[0].strip()}")
                    pendiente = False
    assert marcadas == set(city_config.MEDICIONES_LOCALES)


@pytest.mark.parametrize("nombre", city_config.MEDICIONES_LOCALES)
def test_cada_medicion_local_esta_marcada_y_no_es_configuracion(nombre):
    """Un número medido en Malta que pareciera un parámetro se copiaría a otra ciudad como si valiera. Cada uno lleva la
    marca justo encima de su definición y no existe en city_config."""
    modulo, constante = nombre.rsplit(".", 1)
    assert hasattr(importlib.import_module(modulo), constante)
    assert not hasattr(city_config, constante)
    lineas = (ROOT / f"{modulo.replace('.', '/')}.py").read_text(encoding="utf-8").splitlines()
    (indice,) = [i for i, linea in enumerate(lineas) if linea.startswith((f"{constante} =", f"{constante}:"))]
    comentarios = []
    while indice and lineas[indice - 1].startswith("#"):
        indice -= 1
        comentarios.append(lineas[indice])
    assert any("MEDICIÓN LOCAL" in c for c in comentarios), nombre
