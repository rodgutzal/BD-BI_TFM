"""Tests de la localidad de cada celda (src/ml/places.py y tools/build_cell_places.py): armado de límites desde la respuesta
de Overpass, punto en polígono con huecos, asignación por cercanía en la costa y archivos con manifiesto. Sin red."""

import json
import math
import re
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import build_cell_places as tool  # noqa: E402

from src import city_config  # noqa: E402
from src.ml import grid, panorama, places  # noqa: E402

DATA_ML = ROOT / "data" / "ml"


def pt(lat, lon):
    return {"lat": lat, "lon": lon}


def via(*puntos):
    return {"type": "way", "role": "outer", "geometry": [pt(*p) for p in puntos]}


def hueco(*puntos):
    return {"type": "way", "role": "inner", "geometry": [pt(*p) for p in puntos]}


def calle(nombre, *puntos, osm_id=1, **etiquetas):
    """Una `way` de Overpass con `highway` y nombre, como la devuelve `out geom`."""
    return {
        "type": "way",
        "id": osm_id,
        "tags": {"highway": "residential", "name": nombre, **etiquetas},
        "geometry": [pt(*p) for p in puntos],
    }


def relacion(osm_id, nombre, miembros, nivel="8", **etiquetas):
    return {
        "type": "relation",
        "id": osm_id,
        "tags": {"boundary": "administrative", "admin_level": nivel, "name": nombre, **etiquetas},
        "members": miembros,
    }


# Cuadrado de 0,01° de lado con el vértice sur-oeste en (35.90, 14.50), partido en dos tramos que llegan en distinto sentido.
SUR, OESTE, N, E = 35.90, 14.50, 35.91, 14.51
TRAMO_A = via((SUR, OESTE), (SUR, E), (N, E))
TRAMO_B = via((SUR, OESTE), (N, OESTE), (N, E))  # empieza en el mismo vértice: hay que darle la vuelta


@pytest.fixture
def cuadrado():
    (loc,) = places.parse_boundaries([relacion(1, "Cuadrado", [TRAMO_A, TRAMO_B])])
    return loc


# ---- límites -----------------------------------------------------------------------------------------------------
def test_los_tramos_se_unen_en_un_anillo_cerrado_aunque_lleguen_desordenados_y_al_reves(cuadrado):
    assert len(cuadrado.exteriores) == 1
    anillo = cuadrado.exteriores[0]
    assert anillo[0] == anillo[-1] and {(SUR, OESTE), (SUR, E), (N, E), (N, OESTE)} <= set(anillo)


def test_una_relacion_sin_ningun_anillo_cerrado_se_conserva_vacia_y_marcada():
    """QA de Codex (menor): antes se descartaba en silencio y la herramienta no podía avisar de ella."""
    (abierto,) = places.parse_boundaries([relacion(1, "Abierto", [via((SUR, OESTE), (SUR, E), (N, E))])])
    assert abierto.exteriores == [] and abierto.tramos_descartados == 1
    assert not places.contained_mask(np.array([35.905]), np.array([14.505]), abierto).any()  # no contiene nada
    assert places.assign_places([35.905], [14.505], [abierto])["localidad"].iloc[0] == ""  # ni asigna por cercanía


def test_solo_se_toman_las_relaciones_del_nivel_pedido_con_nombre():
    elementos = [
        relacion(1, "Región", [TRAMO_A, TRAMO_B], nivel="7"),
        relacion(2, "", [TRAMO_A, TRAMO_B]),
        relacion(3, "Buena", [TRAMO_A, TRAMO_B]),
        {"type": "node", "id": 9, "tags": {"admin_level": "8", "name": "Nodo"}},
    ]
    assert [l.nombre for l in places.parse_boundaries(elementos)] == ["Buena"]


def test_el_nombre_en_ingles_gana_al_local():
    (loc,) = places.parse_boundaries([relacion(1, "Wied il-Għajn", [TRAMO_A, TRAMO_B], **{"name:en": "Marsaskala"})])
    assert loc.nombre == "Marsaskala"


# ---- asignación --------------------------------------------------------------------------------------------------
def test_un_punto_dentro_se_asigna_y_uno_lejos_queda_vacio(cuadrado):
    r = places.assign_places([35.905, 36.5], [14.505, 14.505], [cuadrado])
    assert list(r["localidad"]) == ["Cuadrado", ""] and list(r["criterio"]) == ["dentro", ""]
    assert r["osm_relacion"].iloc[0] == "1"


def test_un_hueco_deja_fuera_el_punto_y_se_asigna_a_la_localidad_que_lo_ocupa():
    exterior = relacion(
        1,
        "Grande",
        [
            TRAMO_A,
            TRAMO_B,
            hueco((35.903, 14.503), (35.903, 14.507), (35.907, 14.507), (35.907, 14.503), (35.903, 14.503)),
        ],
    )
    interior = relacion(
        2,
        "Enclave",
        [
            via((35.903, 14.503), (35.903, 14.507), (35.907, 14.507)),
            via((35.903, 14.503), (35.907, 14.503), (35.907, 14.507)),
        ],
    )
    r = places.assign_places([35.905, 35.9015], [14.505, 14.5015], places.parse_boundaries([exterior, interior]))
    assert list(r["localidad"]) == ["Enclave", "Grande"]


def test_el_centro_en_el_mar_se_asigna_por_cercania_solo_dentro_de_la_tolerancia(cuadrado):
    # 0,001° de latitud al sur = ~111 m (dentro de 250 m); 0,005° = ~557 m (fuera)
    r = places.assign_places([SUR - 0.001, SUR - 0.005], [14.505, 14.505], [cuadrado], tolerancia_m=250)
    assert list(r["localidad"]) == ["Cuadrado", ""] and list(r["criterio"]) == ["cercana", ""]


def test_la_distancia_al_borde_es_la_correcta(cuadrado):
    d = places.distance_to_boundary_m(np.array([SUR - 0.001]), np.array([14.505]), cuadrado)
    assert d[0] == pytest.approx(0.001 * 111_320, rel=0.01)


def test_en_un_solape_gana_la_localidad_de_menor_id():
    a, b = relacion(7, "Siete", [TRAMO_A, TRAMO_B]), relacion(3, "Tres", [TRAMO_A, TRAMO_B])
    for orden in ([a, b], [b, a]):
        r = places.assign_places([35.905], [14.505], places.parse_boundaries(orden))
        assert r["localidad"].iloc[0] == "Tres"


# ---- archivos ----------------------------------------------------------------------------------------------------
def tabla_ejemplo():
    return pd.DataFrame(
        {
            "cell_id": ["r02c03", "r01c01"],
            "localidad": ["Qormi", ""],
            "osm_relacion": ["7510556", ""],
            "criterio": ["dentro", ""],
            "calle": ["Triq il-Kbira", ""],
            "calle_m": [12.3, np.nan],
        }
    )


def test_escribir_y_leer_devuelve_la_calle_y_la_localidad_por_celda(tmp_path):
    manifiesto = places.write_places(tmp_path, tabla_ejemplo(), {"ejecutado": "x"})
    assert manifiesto["filas"] == 2 and manifiesto["sin_localidad"] == 1 and manifiesto["sin_calle"] == 1
    assert "OpenStreetMap" in manifiesto["atribucion"] and manifiesto["calle_max_m"] == places.CALLE_MAX_M
    lugares = places.read_places(tmp_path)
    assert list(lugares.columns) == ["localidad", "calle"]
    assert lugares.loc["r02c03", "calle"] == "Triq il-Kbira" and lugares.loc["r02c03", "localidad"] == "Qormi"
    # lo que no se conoce es cadena vacía, no NaN: la pantalla lo trata como «sin dato» sin casos especiales
    assert lugares.loc["r01c01", "calle"] == "" and lugares.loc["r01c01", "localidad"] == ""


def test_un_csv_alterado_o_ausente_no_se_lee(tmp_path):
    assert places.read_places(tmp_path) is None  # ni manifiesto
    places.write_places(tmp_path, tabla_ejemplo(), {})
    ruta = tmp_path / places.ARCHIVOS["places"]
    ruta.write_text(ruta.read_text(encoding="utf-8").replace("Qormi", "Luqa"), encoding="utf-8")  # noqa: E501
    assert places.read_places(tmp_path) is None and "hash" in places.verify_places(tmp_path)[0]
    ruta.unlink()
    assert "falta" in places.verify_places(tmp_path)[0]


def procedencia_al_dia() -> dict:
    """Las dos consultas tal como las graba la herramienta."""
    return {"consulta": tool.construir_consulta(), "consulta_calles": tool.construir_consulta_calles()}


CAJA_CONFIGURADA = f"({places.bbox_consulta()})"
CAJA_ANTERIOR = "(35.840000,14.440000,35.940000,14.580000)"  # la de Malta cuando se pedía hasta NORTH y EAST


@pytest.mark.parametrize(
    "cambios",
    [
        {clave: CAJA_ANTERIOR for clave in places.CLAVES_CONSULTA},
        {"consulta": CAJA_ANTERIOR},
        {"consulta_calles": CAJA_ANTERIOR},
        {"consulta_calles": None},
    ],
    ids=["las-dos", "limites", "calles", "calles-ausente"],
)
def test_una_consulta_de_otra_caja_se_detecta_y_se_avisa_sin_perder_los_rotulos(tmp_path, cambios):
    """La huella de rejilla no ve la caja consultada, así que cambiarla dejaba el CSV rancio sin que nada lo notase. El
    lector compara la de CADA consulta guardada (o su falta) y dice con qué regenerar; no descarta, porque los cell_id
    siguen señalando su sitio y solo puede fallar el borde."""
    places.write_places(tmp_path, tabla_ejemplo(), procedencia_al_dia())
    assert places.verify_places(tmp_path) == []

    ruta = tmp_path / places.ARCHIVOS["manifest"]
    manifiesto = json.loads(ruta.read_text(encoding="utf-8"))
    for clave, caja in cambios.items():
        if caja is None:
            del manifiesto[clave]
        else:
            manifiesto[clave] = manifiesto[clave].replace(CAJA_CONFIGURADA, caja)
    ruta.write_text(json.dumps(manifiesto), encoding="utf-8")

    (problema,) = places.verify_places(tmp_path)
    assert problema.startswith(places.CAJA_SIN_CONFIRMAR) and "tools/build_cell_places.py" in problema
    # Nombra la consulta que falla y solo esa: con una buena y otra rancia se presentaban las dos
    # cajas como registradas.
    assert {clave for clave in places.CLAVES_CONSULTA if f"`{clave}`" in problema} == set(cambios)
    assert places.read_places(tmp_path).loc["r02c03", "calle"] == "Triq il-Kbira"


@pytest.mark.parametrize("valor", [None, 7, ["x"], {"a": 1}, True])
def test_una_consulta_que_no_es_texto_avisa_en_vez_de_reventar(tmp_path, valor):
    """Regresión de code-review: con `"consulta": null` el lector lanzaba `TypeError` y tumbaba la sección del
    panorama."""
    places.write_places(tmp_path, tabla_ejemplo(), {"consulta": valor, "consulta_calles": valor})
    (problema,) = places.verify_places(tmp_path)
    assert problema.startswith(places.CAJA_SIN_CONFIRMAR)
    assert places.read_places(tmp_path) is not None


@pytest.mark.parametrize(
    "volcadas",
    [("consulta",), ("consulta_calles",), ("consulta", "consulta_calles")],
    ids=["limites", "calles", "las-dos"],
)
def test_lo_hecho_desde_un_volcado_no_se_presenta_como_consultado_hoy(tmp_path, monkeypatch, capsys, volcadas):
    """Regresión de code-review: la herramienta anotaba la consulta construida al ejecutar, así que rehacer el CSV con
    respuestas viejas declaraba la caja nueva y borraba el aviso sin haber descargado nada. Lo leído de un volcado queda
    dicho como tal; lo que sí se pidió conserva su consulta."""
    destino = _destino_sin_lugares(tmp_path)
    celda = panorama.read_panorama(destino).iloc[0]
    lat, lon = celda["lat"], celda["lon"]
    cuadro = via(
        (lat - 0.01, lon - 0.01),
        (lat - 0.01, lon + 0.01),
        (lat + 0.01, lon + 0.01),
        (lat + 0.01, lon - 0.01),
        (lat - 0.01, lon - 0.01),
    )
    respuestas = {
        "consulta": {"elements": [relacion(5, "Prueba", [cuadro])]},
        "consulta_calles": {"elements": [calle("Triq tal-Prova", (lat, lon), (lat, lon + 0.001))]},
    }
    argv = ["--data-dir", str(destino)]
    for clave, opcion in (("consulta", "--crudo"), ("consulta_calles", "--crudo-calles")):
        if clave in volcadas:
            volcado = tmp_path / f"{clave}.json"
            volcado.write_text(json.dumps(respuestas[clave]), encoding="utf-8")
            argv += [opcion, str(volcado)]
    monkeypatch.setattr(tool, "PAUSA_S", 0)
    monkeypatch.setattr(
        tool,
        "pedir",
        lambda _, q: (respuestas["consulta_calles" if "highway" in q else "consulta"], "https://espejo"),
    )

    assert tool.main(argv) == 0

    manifiesto = json.loads((destino / places.ARCHIVOS["manifest"]).read_text(encoding="utf-8"))
    enviada = procedencia_al_dia()
    for clave in places.CLAVES_CONSULTA:
        assert manifiesto[clave] == (places.SIN_CONSULTA if clave in volcadas else enviada[clave]), clave
    (problema,) = places.verify_places(destino)
    assert {clave for clave in places.CLAVES_CONSULTA if f"`{clave}`" in problema} == set(volcadas)
    assert (
        "volcado" in problema and "--crudo" in problema and "AVISO: hecho desde un volcado" in capsys.readouterr().out
    )


def test_lo_consultado_de_verdad_nace_sin_aviso(tmp_path, monkeypatch, capsys):
    """El otro lado del anterior: si las dos consultas se envían, el manifiesto anota cada una en su clave, tal como
    salió, y no se avisa de nada. El aviso de caja no distinguiría una consulta grabada en el sitio de la otra, porque
    las dos llevan la misma caja: aquí se comprueba qué se preguntó por los límites y qué por las calles."""
    destino = _destino_sin_lugares(tmp_path)
    celda = panorama.read_panorama(destino).iloc[0]
    lat, lon = celda["lat"], celda["lon"]
    cuadro = via((lat - 0.01, lon - 0.01), (lat - 0.01, lon + 0.01), (lat + 0.01, lon), (lat - 0.01, lon - 0.01))
    elementos = [relacion(5, "Prueba", [cuadro]), calle("Triq tal-Prova", (lat, lon), (lat, lon + 0.001))]
    monkeypatch.setattr(tool, "PAUSA_S", 0)
    enviadas = []
    monkeypatch.setattr(tool, "pedir", lambda _, q: enviadas.append(q) or ({"elements": elementos}, "https://espejo"))

    assert tool.main(["--data-dir", str(destino)]) == 0

    manifiesto = json.loads((destino / places.ARCHIVOS["manifest"]).read_text(encoding="utf-8"))
    assert [manifiesto["consulta"], manifiesto["consulta_calles"]] == enviadas
    assert "relation[" in manifiesto["consulta"] and 'way["highway"]["name"]' in manifiesto["consulta_calles"]
    assert places.verify_places(destino) == []
    assert "volcado" not in capsys.readouterr().out


@pytest.mark.parametrize("en_el_repositorio", [False, True], ids=["otra-carpeta", "data-ml"])
def test_el_comando_del_aviso_regenera_la_carpeta_leida_y_no_otra(tmp_path, en_el_repositorio):
    """Regresión de QA: el aviso proponía la herramienta sin `--data-dir`, que por defecto escribe en `data/ml`, así que
    copiarlo al replicar otra ciudad pisaba los datos de Malta.

    La carpeta publicada ya está regenerada y no da aviso, así que el caso de dentro del repositorio —el único que
    comprueba que la ruta sale RELATIVA a la raíz— se arma su manifiesto rancio aparte, sin escribir en `data/ml`.
    Depender de que lo publicado estuviera rancio dejaba esa comprobación sin ejercitar en cuanto se regenerara."""
    rancio = {clave: f'way["highway"]["name"]{CAJA_ANTERIOR};' for clave in places.CLAVES_CONSULTA}
    if en_el_repositorio:
        problema, esperado = places._problema_de_caja(rancio, DATA_ML), "data/ml"
    else:
        places.write_places(tmp_path, tabla_ejemplo(), rancio)
        (problema,) = places.verify_places(tmp_path)
        esperado = tmp_path.resolve().as_posix()

    assert problema is not None
    assert f'`python tools/build_cell_places.py --data-dir "{esperado}"`' in problema


class _Respuesta:
    def __init__(self, datos):
        self.datos = datos

    def raise_for_status(self):
        if self.datos is None:
            raise RuntimeError("HTTP 504")

    def json(self):
        return self.datos


class _Cliente:
    """Un espejo por argumento, que contesta lo que se le diga (None: error HTTP)."""

    def __init__(self, **respuestas):
        self.endpoints = list(respuestas)
        self.session = self
        self.respuestas = respuestas

    def post(self, url, data=None, timeout=None):
        return _Respuesta(self.respuestas[url])


A_MEDIAS = {"remark": 'runtime error: Query timed out in "query"', "elements": [{"type": "way"}]}


def test_una_respuesta_a_medias_no_se_da_por_buena():
    """Overpass sin tiempo responde 200 con `remark` y datos parciales: se prueba otro espejo, y si ninguno termina se
    falla diciendo qué hacer. Aceptarla escribía un manifiesto con la caja de hoy y sin aviso."""
    entera = {"elements": []}
    assert tool.pedir(_Cliente(uno=A_MEDIAS, dos=entera), "q") == (entera, "dos")
    for segundo in (A_MEDIAS, None):  # también si el último espejo falla por otra cosa
        with pytest.raises(RuntimeError) as error:
            tool.pedir(_Cliente(uno=A_MEDIAS, dos=segundo), "q")
        assert "Reintenta más tarde" in str(error.value) and "TIMEOUT_SERVIDOR_S" in str(error.value)
        assert "Query timed out" in str(error.value)  # qué dijo Overpass
    with pytest.raises(RuntimeError) as error:
        tool.pedir(_Cliente(uno=None), "q")
    assert "Reintenta" not in str(error.value)  # sin respuesta a medias no se aconseja sobre el tamaño


MOTIVOS = {
    "memoria": ("runtime error: Query run out of memory using about 2048 MB of RAM.", {"[maxsize:"}),
    "tiempo": ('runtime error: Query timed out in "query" at line 3 after 151 seconds.', {"TIMEOUT_SERVIDOR_S"}),
    "otro": ("runtime error: otra cosa", set()),
}


@pytest.mark.parametrize("motivo", MOTIVOS)
def test_el_consejo_corresponde_a_lo_que_dijo_overpass(motivo):
    """Regresión de QA: se aconsejaba subir el tiempo también ante un fallo de memoria, que se ajusta con `maxsize`."""
    remark, esperados = MOTIVOS[motivo]
    with pytest.raises(RuntimeError) as error:
        tool.pedir(_Cliente(uno={"remark": remark, "elements": []}), "q")
    mensaje = str(error.value)
    assert remark in mensaje and "Reintenta más tarde" in mensaje
    assert {pieza for pieza in ("[maxsize:", "TIMEOUT_SERVIDOR_S") if pieza in mensaje} == esperados
    assert "franjas" not in mensaje  # esta herramienta no tiene


@pytest.mark.parametrize("orden", [("memoria", "tiempo"), ("tiempo", "memoria")], ids="-".join)
def test_el_consejo_reune_los_motivos_de_todos_los_espejos(orden):
    """Regresión de QA: aconsejar solo por el último espejo no tumbaba ningún test. Si uno se quedó sin memoria y otro
    sin tiempo, hacen falta los dos ajustes, falle el que falle al final."""
    primero, segundo = ({"remark": MOTIVOS[m][0], "elements": []} for m in orden)
    with pytest.raises(RuntimeError) as error:
        tool.pedir(_Cliente(uno=primero, dos=segundo), "q")
    for pieza in ("[maxsize:", "TIMEOUT_SERVIDOR_S", "que el servidor la rechace"):
        assert pieza in str(error.value), pieza


@pytest.mark.parametrize("a_medias", ["--crudo", "--crudo-calles"])
def test_cada_volcado_a_medias_se_rechaza_por_su_cuenta(tmp_path, a_medias):
    """Regresión de QA: con el mismo archivo a medias en las dos opciones, saltaba la comprobación de los límites y la
    de las calles no se ejercía nunca. Aquí solo uno está a medias y el otro serviría
    para escribir. El error dice cuál.
    """
    destino = _destino_sin_lugares(tmp_path)
    celda = panorama.read_panorama(destino).iloc[0]
    lat, lon = celda["lat"], celda["lon"]
    cuadro = via((lat - 0.01, lon - 0.01), (lat - 0.01, lon + 0.01), (lat + 0.01, lon), (lat - 0.01, lon - 0.01))
    elementos = {
        "--crudo": [relacion(5, "Prueba", [cuadro])],
        "--crudo-calles": [calle("Triq tal-Prova", (lat, lon), (lat, lon + 0.001))],
    }
    argv, volcados = ["--data-dir", str(destino)], {}
    for opcion, lista in elementos.items():
        volcados[opcion] = tmp_path / f"volcado{opcion}.json"
        datos = {"elements": lista, **({"remark": A_MEDIAS["remark"]} if opcion == a_medias else {})}
        volcados[opcion].write_text(json.dumps(datos), encoding="utf-8")
        argv += [opcion, str(volcados[opcion])]

    with pytest.raises(ValueError) as error:
        tool.main(argv)

    assert str(volcados[a_medias]) in str(error.value) and "Descárgalo de nuevo" in str(error.value)
    assert "Query timed out" in str(error.value)  # qué dijo Overpass, no solo que está a medias
    assert not any((destino / nombre).exists() for nombre in places.ARCHIVOS.values())


def test_el_aviso_de_caja_no_tapa_un_archivo_que_si_hay_que_descartar(tmp_path):
    """Que la caja solo se avise no puede abrir la puerta a un CSV alterado que además la tenga vieja."""
    places.write_places(tmp_path, tabla_ejemplo(), {})
    ruta = tmp_path / places.ARCHIVOS["places"]
    ruta.write_text(ruta.read_text(encoding="utf-8").replace("Qormi", "Luqa"), encoding="utf-8")
    assert places.read_places(tmp_path) is None and "hash" in places.verify_places(tmp_path)[0]


def test_las_dos_consultas_llegan_al_borde_real_de_la_rejilla_y_no_mas_alla():
    """Regresión: límites y calles se pedían hasta la caja configurada, que la rejilla sobrepasa. Los cuatro lados se
    acotan por arriba y por abajo, y el borde se recalcula desde la configuración, no con lo que usa el código."""
    dlat = 250 / 111_320
    dlon = 250 / (111_320 * math.cos(math.radians((city_config.SOUTH + city_config.NORTH) / 2)))
    esperada = (
        city_config.SOUTH,
        city_config.WEST,
        city_config.SOUTH + math.ceil((city_config.NORTH - city_config.SOUTH) / dlat) * dlat,
        city_config.WEST + math.ceil((city_config.EAST - city_config.WEST) / dlon) * dlon,
    )
    for consulta in (tool.construir_consulta(), tool.construir_consulta_calles()):
        (caja,) = re.findall(r"\((-?[\d.]+(?:,-?[\d.]+){3})\)", consulta)
        assert tuple(float(v) for v in caja.split(",")) == pytest.approx(esperada, abs=1e-6)


def test_la_tabla_publicada_se_consulto_con_la_caja_de_hoy():
    """La tabla publicada se pidió con la caja que hoy cubre la rejilla, así que `verify_places` no tiene nada que
    avisar. Nació como xfail estricto mientras el CSV era el de la caja anterior; al regenerarlo pasó a exigirlo. Si
    alguien ensancha la rejilla sin rehacer la descarga, esto vuelve a fallar."""
    assert places.verify_places(DATA_ML) == []


def test_la_tabla_publicada_esta_integra_y_cubre_todas_las_celdas_del_panorama():
    lugares = places.read_places(DATA_ML)
    celdas = set(panorama.read_panorama(DATA_ML)["cell_id"])
    assert set(lugares.index) == celdas
    manifiesto = json.loads((DATA_ML / places.ARCHIVOS["manifest"]).read_text(encoding="utf-8"))
    assert "OpenStreetMap" in manifiesto["atribucion"] and manifiesto["nivel_admin"] == city_config.NIVEL_LOCALIDAD
    assert (lugares["localidad"] != "").mean() > 0.95  # casi todas tienen localidad; las del mar quedan vacías
    assert (lugares["calle"] != "").mean() > 0.85  # y casi todas, una calle con nombre a menos de CALLE_MAX_M


# ---- herramienta -------------------------------------------------------------------------------------------------
def test_la_consulta_es_una_sola_y_cubre_la_rejilla():
    q = tool.construir_consulta()
    assert q.count("relation[") == 1 and '"admin_level"="8"' in q and f"{grid.SOUTH:.6f}" in q and "out geom;" in q


def test_el_dry_run_no_llama_a_la_red(monkeypatch, capsys):
    monkeypatch.setattr(tool, "pedir", lambda *a, **k: pytest.fail("no debe pedir nada"))
    assert tool.main(["--dry-run"]) == 0 and "dry-run" in capsys.readouterr().out


def test_la_herramienta_asigna_desde_una_respuesta_guardada(tmp_path, monkeypatch, capsys):
    """Con una respuesta local (sin red) escribe el CSV y el manifiesto en el directorio indicado, sin tocar el panorama."""
    destino = tmp_path / "ml"
    shutil.copytree(DATA_ML, destino)
    (destino / places.ARCHIVOS["places"]).unlink()
    antes = (destino / "panorama.csv").read_bytes()
    celda = panorama.read_panorama(destino).iloc[0]
    lat, lon = celda["lat"], celda["lon"]
    cuadro = via(
        (lat - 0.01, lon - 0.01),
        (lat - 0.01, lon + 0.01),
        (lat + 0.01, lon + 0.01),
        (lat + 0.01, lon - 0.01),
        (lat - 0.01, lon - 0.01),
    )
    crudo = tmp_path / "crudo.json"
    crudo.write_text(
        json.dumps(
            {"osm3s": {"timestamp_osm_base": "2026-11-15T00:00:00Z"}, "elements": [relacion(5, "Prueba", [cuadro])]}
        ),
        encoding="utf-8",
    )
    crudo_calles = tmp_path / "calles.json"
    crudo_calles.write_text(
        json.dumps({"elements": [calle("Triq tal-Prova", (lat, lon), (lat, lon + 0.001))]}), "utf-8"
    )
    monkeypatch.setattr(tool, "pedir", lambda *a, **k: pytest.fail("no debe pedir nada"))
    # Un nivel distinto del de Malta: con el 8 de siempre, un manifiesto que lo llevara escrito a mano pasaría igual.
    monkeypatch.setattr(city_config, "NIVEL_LOCALIDAD", 9)
    cuadro_crudo = json.loads(crudo.read_text(encoding="utf-8"))
    cuadro_crudo["elements"][0]["tags"]["admin_level"] = "9"
    crudo.write_text(json.dumps(cuadro_crudo), encoding="utf-8")
    argv = ["--data-dir", str(destino), "--crudo", str(crudo), "--crudo-calles", str(crudo_calles)]
    assert tool.main(argv) == 0
    lugares = places.read_places(destino)
    assert lugares.loc[celda["cell_id"], "localidad"] == "Prueba"
    assert lugares.loc[celda["cell_id"], "calle"] == "Triq tal-Prova"
    assert len(lugares) == panorama.read_panorama(destino)["cell_id"].nunique()
    manifiesto = json.loads((destino / places.ARCHIVOS["manifest"]).read_text(encoding="utf-8"))
    assert manifiesto["base_osm"] == "2026-11-15T00:00:00Z" and manifiesto["localidades"] == 1
    assert manifiesto["calles"] == 1
    assert manifiesto["nivel_admin"] == 9
    # Las dos respuestas venían de archivo: no consta ninguna consulta y se avisa.
    assert manifiesto["consulta"] == manifiesto["consulta_calles"] == places.SIN_CONSULTA
    assert places.verify_places(destino)[0].startswith(places.CAJA_SIN_CONFIRMAR)
    assert (destino / "panorama.csv").read_bytes() == antes  # el panorama no cambia


def _destino_sin_lugares(tmp_path):
    destino = tmp_path / "ml"
    shutil.copytree(DATA_ML, destino)
    (destino / places.ARCHIVOS["places"]).unlink()
    (destino / places.ARCHIVOS["manifest"]).unlink()
    return destino


def test_sin_localidades_en_la_respuesta_no_se_escribe_nada(tmp_path):
    destino = _destino_sin_lugares(tmp_path)
    vacio = tmp_path / "vacio.json"
    vacio.write_text(json.dumps({"elements": []}), encoding="utf-8")
    assert tool.main(["--data-dir", str(destino), "--crudo", str(vacio), "--crudo-calles", str(vacio)]) == 1
    assert not (destino / places.ARCHIVOS["places"]).exists()


def test_sin_calles_en_la_respuesta_tampoco_se_escribe_nada(tmp_path):
    """Con localidades pero sin ninguna calle con nombre el rótulo volvería a repetir el pueblo: mejor no escribir."""
    destino = _destino_sin_lugares(tmp_path)
    celda = panorama.read_panorama(destino).iloc[0]
    lat, lon = celda["lat"], celda["lon"]
    cuadro = via(
        (lat - 0.01, lon - 0.01),
        (lat - 0.01, lon + 0.01),
        (lat + 0.01, lon + 0.01),
        (lat + 0.01, lon - 0.01),
        (lat - 0.01, lon - 0.01),
    )
    con_loc, sin_calles = tmp_path / "loc.json", tmp_path / "sin.json"
    con_loc.write_text(json.dumps({"elements": [relacion(5, "Prueba", [cuadro])]}), encoding="utf-8")
    sin_calles.write_text(json.dumps({"elements": []}), encoding="utf-8")
    argv = ["--data-dir", str(destino), "--crudo", str(con_loc), "--crudo-calles", str(sin_calles)]
    assert tool.main(argv) == 1
    assert not (destino / places.ARCHIVOS["places"]).exists()


def test_una_isla_dentro_de_un_hueco_de_la_misma_relacion_cuenta_como_dentro():
    """Regresión del code-review: los huecos se restaban de la unión de todos los anillos exteriores y borraban la isla."""
    hueco_ = hueco((35.903, 14.503), (35.903, 14.507), (35.907, 14.507), (35.907, 14.503), (35.903, 14.503))
    isla = via((35.9045, 14.5045), (35.9045, 14.5055), (35.9055, 14.5055), (35.9055, 14.5045), (35.9045, 14.5045))
    (loc,) = places.parse_boundaries([relacion(1, "Con isla", [TRAMO_A, TRAMO_B, hueco_, isla])])
    # en el cuerpo, en el hueco vacío, en la isla (dentro del hueco)
    r = places.contained_mask(np.array([35.9015, 35.9035, 35.905]), np.array([14.5015, 14.5035, 14.505]), loc)
    assert list(r) == [True, False, True]


def test_los_tramos_que_no_cierran_se_cuentan_para_avisar():
    completa = relacion(1, "Completa", [TRAMO_A, TRAMO_B])
    rota = relacion(2, "Rota", [TRAMO_A, TRAMO_B, via((35.95, 14.55), (35.96, 14.56))])  # un tramo suelto
    por_nombre = {l.nombre: l.tramos_descartados for l in places.parse_boundaries([completa, rota])}
    assert por_nombre == {"Completa": 0, "Rota": 1}


def test_la_publicada_no_tiene_limites_incompletos():
    manifiesto = json.loads((DATA_ML / places.ARCHIVOS["manifest"]).read_text(encoding="utf-8"))
    assert manifiesto["localidades_incompletas"] == []


# ---- calles ------------------------------------------------------------------------------------------------------
# Una calle recta de este a oeste a la latitud 35.90; 0,001 grados de latitud son ~111 m.
CALLE_LAT = 35.90


def recta(nombre, lat=CALLE_LAT, **kw):
    return calle(nombre, (lat, 14.500), (lat, 14.510), **kw)


def test_parse_streets_une_los_tramos_del_mismo_nombre_y_proyecta_a_metros():
    """Una calle viene partida en varias `way`: todas comparten un único nombre, y cada `way` aporta sus segmentos."""
    calles = places.parse_streets(
        [recta("Triq il-Kbira", osm_id=1), calle("Triq il-Kbira", (CALLE_LAT, 14.510), (CALLE_LAT, 14.520), osm_id=2)]
    )
    assert calles.nombres == ["Triq il-Kbira"] and len(calles.segmentos) == 2
    assert set(calles.de_nombre) == {0}


def test_parse_streets_descarta_lo_que_no_es_una_via_con_nombre_util():
    """Sin nombre, sin geometría, con un solo punto o con un nombre que no dice un lugar («4», «A-A»): fuera."""
    elementos = [
        recta("Triq Buena"),
        calle("", (CALLE_LAT, 14.5), (CALLE_LAT, 14.51)),
        calle("4", (CALLE_LAT, 14.5), (CALLE_LAT, 14.51)),
        calle("A-A", (CALLE_LAT, 14.5), (CALLE_LAT, 14.51)),
        {"type": "way", "id": 9, "tags": {"highway": "residential", "name": "Sin geometria"}},
        calle("Un solo punto", (CALLE_LAT, 14.5)),
        {"type": "node", "id": 8, "tags": {"highway": "bus_stop", "name": "Parada"}},
    ]
    assert places.parse_streets(elementos).nombres == ["Triq Buena"]


def test_nombre_util_acepta_nombres_reales_y_rechaza_marcas_de_eje():
    assert places.nombre_util("Triq il-Kbira") and places.nombre_util("Valley Road") and places.nombre_util("Ħal Luqa")
    assert not places.nombre_util("4") and not places.nombre_util("A-A") and not places.nombre_util("B-B")


def test_nearest_street_da_la_calle_mas_cercana_y_su_distancia():
    """Dos calles paralelas: cada punto recibe la suya, con la distancia medida al segmento (no a su extremo)."""
    calles = places.parse_streets([recta("Norte", lat=35.902, osm_id=1), recta("Sur", lat=35.900, osm_id=2)])
    r = places.nearest_street([35.9019, 35.9001], [14.505, 14.505], calles)
    assert list(r["calle"]) == ["Norte", "Sur"]
    assert r["calle_m"].iloc[0] == pytest.approx(0.0001 * 111_320, rel=0.02)


def test_nearest_street_deja_vacia_la_celda_sin_calle_cerca():
    """Más allá de max_m no se rotula: una calle a 500 m no dice dónde está la celda."""
    calles = places.parse_streets([recta("Lejana")])
    r = places.nearest_street([CALLE_LAT + 0.005], [14.505], calles, max_m=places.CALLE_MAX_M)
    assert r["calle"].iloc[0] == "" and pd.isna(r["calle_m"].iloc[0])
    cerca = places.nearest_street([CALLE_LAT + 0.005], [14.505], calles, max_m=1000)
    assert cerca["calle"].iloc[0] == "Lejana"


def test_nearest_street_mide_al_segmento_no_al_vertice():
    """Un punto frente al medio de la calle está a su distancia perpendicular, no a la del extremo más cercano."""
    calles = places.parse_streets([recta("Recta")])
    r = places.nearest_street([CALLE_LAT + 0.0005], [14.505], calles)
    assert r["calle_m"].iloc[0] == pytest.approx(0.0005 * 111_320, rel=0.02)


def test_nearest_street_por_trozos_da_lo_mismo_que_de_una_vez():
    """El cálculo va por trozos para no hacer una matriz enorme: el resultado no puede depender del tamaño del trozo."""
    calles = places.parse_streets([recta("Norte", lat=35.902, osm_id=1), recta("Sur", lat=35.900, osm_id=2)])
    lats = [35.9019, 35.9001, 35.9015, 35.9005, 35.9018]
    lons = [14.505] * 5
    entero = places.nearest_street(lats, lons, calles, trozo=99)
    partido = places.nearest_street(lats, lons, calles, trozo=2)
    assert list(entero["calle"]) == list(partido["calle"])
    assert np.allclose(entero["calle_m"], partido["calle_m"])


def test_sin_calles_o_sin_puntos_no_falla():
    vacias = places.parse_streets([])
    assert len(vacias) == 0
    r = places.nearest_street([35.9], [14.5], vacias)
    assert r["calle"].iloc[0] == "" and pd.isna(r["calle_m"].iloc[0])
    assert places.nearest_street([], [], places.parse_streets([recta("X")])).empty


def test_la_consulta_de_calles_pide_solo_vias_con_nombre():
    q = tool.construir_consulta_calles()
    assert 'way["highway"]["name"]' in q and "out geom;" in q and f"{grid.SOUTH:.6f}" in q


def test_una_via_sin_rol_delimita_por_fuera():
    """Code-review: en OSM el rol vacío de una `way` de un límite es el caso corriente y significa «outer»; tratarlo
    como desconocido hacía desaparecer la localidad entera y sin avisar."""
    sin_rol = [dict(TRAMO_A, role=""), {k: v for k, v in TRAMO_B.items() if k != "role"}]
    (loc,) = places.parse_boundaries([relacion(1, "Sin rol", sin_rol)])
    assert len(loc.exteriores) == 1 and loc.tramos_descartados == 0
    assert places.contained_mask(np.array([35.905]), np.array([14.505]), loc)[0]


def test_una_via_con_un_rol_que_no_delimita_se_cuenta_para_avisar():
    """Un miembro con otro rol (p. ej. `label`) no cierra nada: la relación se conserva marcada, para que se avise."""
    etiqueta = dict(TRAMO_A, role="label")
    (loc,) = places.parse_boundaries([relacion(1, "Solo etiqueta", [etiqueta])])
    assert loc.exteriores == [] and loc.tramos_descartados == 1
    completa = places.parse_boundaries([relacion(2, "Completa", [TRAMO_A, TRAMO_B, etiqueta])])[0]
    assert len(completa.exteriores) == 1 and completa.tramos_descartados == 1
