"""Tests de la clasificación tierra / cercana / mar de cada celda (src/ml/places.py y tools/build_coastline.py): armado de
los anillos de costa desde la respuesta de Overpass, la regla centro-y-esquinas y el archivo con manifiesto. Sin red: la
respuesta de OSM está guardada en tests/fixtures_costa_osm.json (© colaboradores de OpenStreetMap, ODbL; sin los
campos `nodes` y `bounds`, que no se usan)."""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import build_coastline as tool  # noqa: E402

from src.ml import grid, places  # noqa: E402

CRUDO = ROOT / "tests" / "fixtures_costa_osm.json"


@pytest.fixture(scope="module")
def crudo():
    return json.loads(CRUDO.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def anillos(crudo):
    return places.parse_coastline(crudo["elements"])[0]


@pytest.fixture(scope="module")
def tabla(anillos):
    return tool.clasificar_rejilla(anillos)


def test_los_93_tramos_cierran_en_36_anillos(crudo):
    """Pedida el archipiélago entero, la costa cierra del todo: 93 tramos -> 36 anillos y ninguno sin cerrar. Importa
    porque con un anillo abierto el punto-en-polígono daría tierra o mar al azar cerca de él."""
    elementos = crudo["elements"]
    assert len(elementos) == 93
    anillos, sin_cerrar = places.parse_coastline(elementos)
    assert (len(anillos), sin_cerrar) == (36, 0)


def test_recortada_al_bbox_de_la_rejilla_la_costa_queda_sin_cerrar(crudo):
    """Por qué la consulta pide el archipiélago y no la rejilla: la rejilla es más pequeña que Malta, y con los tramos
    recortados a ella parte de la costa queda sin cerrar (las islas enteras sí cierran). Recorta los tramos del fixture a
    la rejilla y comprueba que se pierde costa cerrada; así el test falla si alguien «optimiza» el bbox de la
    consulta."""
    recortados = []
    for el in crudo["elements"]:
        punto = [
            p for p in el["geometry"] if grid.SOUTH <= p["lat"] <= grid.NORTH and grid.WEST <= p["lon"] <= grid.EAST
        ]
        if len(punto) >= 2:
            recortados.append({"type": "way", "geometry": punto})
    anillos, sin_cerrar = places.parse_coastline(recortados)
    assert len(anillos) < 36 and sin_cerrar > 0


def test_la_consulta_pide_la_costa_del_archipielago():
    """La consulta es `natural=coastline` sobre el bbox del archipiélago, que contiene la rejilla entera."""
    q = tool.construir_consulta()
    assert '["natural"="coastline"]' in q and "35.76,14.15,36.11,14.62" in q
    s, w, n, e = tool.BBOX_ARCHIPIELAGO
    # Los bordes REALES de la rejilla (la última fila y columna se pasan de la constante NORTH/EAST: 14.5814 > 14.58).
    sur, oeste, norte, este = grid.cell_bounds(np.array([0, grid.N_ROWS - 1]), np.array([0, grid.N_COLS - 1]))
    assert s < sur[0] and w < oeste[0] and n > norte[1] and e > este[1]


def test_tres_valores_y_una_celda_conocida_de_cada_tipo(tabla):
    """La clasificación usa exactamente tres valores, y tres celdas conocidas caen donde deben: r26c26 (La Valeta,
    tierra), r00c44 (esquina sureste de la isla, el centro en el mar pero con tierra en un borde: cercana) y r44c50
    (mar abierto al noreste)."""
    assert set(tabla["costa"]) == set(places.COSTA_VALORES)
    costa = tabla.set_index("cell_id")["costa"]
    assert (costa["r26c26"], costa["r00c44"], costa["r44c50"]) == ("tierra", "cercana", "mar")


def _orientacion(ay, ax, by, bx, cy, cx):
    """Signo del producto cruzado (a->b, a->c): de qué lado de la recta ab cae c."""
    return np.sign((bx - ax) * (cy - ay) - (by - ay) * (cx - ax))


def _segmento_toca_rectangulo(seg, sur, oeste, norte, este):
    """Tercera implementación, independiente de la del código: un segmento toca el rectángulo si y solo si algún extremo
    cae dentro o el segmento corta alguno de sus cuatro lados (por orientaciones, sin tolerancias). Vectorizada sobre
    los segmentos."""
    y1, x1, y2, x2 = seg.T
    dentro = lambda y, x: (sur <= y) & (y <= norte) & (oeste <= x) & (x <= este)  # noqa: E731
    toca = dentro(y1, x1) | dentro(y2, x2)
    esquinas = [(sur, oeste), (sur, este), (norte, este), (norte, oeste)]
    for (cy, cx), (dy, dx) in zip(esquinas, esquinas[1:] + esquinas[:1]):
        o1 = _orientacion(y1, x1, y2, x2, cy, cx)
        o2 = _orientacion(y1, x1, y2, x2, dy, dx)
        o3 = _orientacion(cy, cx, dy, dx, y1, x1)
        o4 = _orientacion(cy, cx, dy, dx, y2, x2)
        toca |= (o1 * o2 < 0) & (o3 * o4 < 0)
    return toca


def test_ninguna_celda_mar_tiene_costa_dentro_y_toda_cercana_tiene_tierra(anillos, tabla):
    """Propiedad, no repetición de la regla: (a) ningún segmento de costa corta una celda `mar` ni deja un vértice dentro
    de ella; (b) toda `cercana` tiene el centro fuera y algo de tierra dentro (una esquina en tierra o un segmento que
    la corta). Regresión de un hallazgo de revisión: con centro-y-esquinas solo, 9 celdas activas `mar` eran en realidad
    de costa, porque un promontorio entra sin cubrir ni el centro ni una esquina; el test que recalculaba la misma regla
    con los mismos ayudantes no lo habría cazado nunca. Se comprueba con un cálculo por orientaciones, distinto del del
    código."""
    seg = places._segmentos_de_costa(anillos)
    fuera = tabla[tabla["costa"] != "tierra"].reset_index(drop=True)
    f, c = fuera["fila"].to_numpy(), fuera["col"].to_numpy()
    sur_v, oeste_v, norte_v, este_v = grid.cell_bounds(f, c)
    esquina_v = np.zeros(len(fuera), dtype=bool)
    for y, x in ((sur_v, oeste_v), (sur_v, este_v), (norte_v, oeste_v), (norte_v, este_v)):
        esquina_v |= places._en_tierra(y, x, anillos)
    for i, r in fuera.iterrows():
        corta = bool(_segmento_toca_rectangulo(seg, sur_v[i], oeste_v[i], norte_v[i], este_v[i]).any())
        if r["costa"] == "mar":
            assert not corta and not esquina_v[i], r["cell_id"]
        else:
            assert corta or esquina_v[i], r["cell_id"]


def test_las_celdas_que_el_primer_borrador_llamaba_mar_son_cercana(tabla):
    """Las 5 celdas activas que centro-y-esquinas llamaba `mar` y que sí tienen costa dentro salen `cercana`. `r23c29`
    la toca por un vértice dentro de la celda sin cubrir centro ni esquinas. Las 4 que un cálculo de intersección
    erróneo (Cohen-Sutherland incompleto) daba por tocadas siguen `mar`: la costa pasa a 9-71 m de ellas sin cortarlas.
    """
    costa = tabla.set_index("cell_id")["costa"]
    for cid in ("r23c29", "r29c27", "r35c21", "r38c20", "r39c19"):
        assert costa[cid] == "cercana", cid
    for cid in ("r13c48", "r21c25", "r24c27", "r30c27"):
        assert costa[cid] == "mar", cid


def test_un_espigon_estrecho_hace_cercana_y_una_diagonal_que_pasa_de_largo_no():
    """Casos mínimos con anillos a mano. (a) Una lengua de tierra estrecha entra en la celda sin cubrir ni el centro ni
    ninguna esquina: `cercana`. (b) Un triángulo de tierra cuya hipotenusa pasa por fuera de la esquina de la celda sin
    tocarla (su caja sí solapa con la de la celda): `mar`. Esto último es el falso positivo de Cohen-Sutherland que no
    debe volver."""
    s, w, n, e = (float(v) for v in grid.cell_bounds(20, 20))
    ym, xm = (s + n) / 2, (w + e) / 2
    ancho_y, ancho_x = (n - s), (e - w)
    lengua = [
        (ym - 0.05 * ancho_y, w - ancho_x),
        (ym - 0.05 * ancho_y, w + 0.3 * ancho_x),
        (ym + 0.05 * ancho_y, w + 0.3 * ancho_x),
        (ym + 0.05 * ancho_y, w - ancho_x),
        (ym - 0.05 * ancho_y, w - ancho_x),
    ]
    assert places.classify_coast([20], [20], [lengua]).tolist() == ["cercana"]
    # Triángulo al suroeste: los extremos de la hipotenusa quedan uno por debajo y otro a la izquierda de la celda, y la
    # recta pasa por fuera de la esquina suroeste, con la caja del segmento solapando con la de la celda.
    triangulo = [
        (s - 0.5 * ancho_y, w + 0.1 * ancho_x),
        (s + 0.1 * ancho_y, w - 0.5 * ancho_x),
        (s - 0.5 * ancho_y, w - 0.5 * ancho_x),
        (s - 0.5 * ancho_y, w + 0.1 * ancho_x),
    ]
    assert places.classify_coast([20], [20], [triangulo]).tolist() == ["mar"]


def test_recuentos_sobre_la_rejilla_completa(tabla):
    """Sobre las 2.295 celdas: 1.485 con el centro en tierra (cifra comprobada del diseño), 104 cercanas y 706 mar."""
    assert len(tabla) == grid.N_ROWS * grid.N_COLS == 2295
    assert tabla["costa"].value_counts().to_dict() == {"tierra": 1485, "mar": 706, "cercana": 104}


def test_una_isla_cuadrada_en_un_ejemplo_minimo():
    """Caso mínimo de la regla con un anillo a mano (un cuadrado de tierra que ocupa la mitad oeste de una celda): su
    centro queda fuera, pero sus esquinas del oeste dentro -> `cercana`; una celda lejos -> `mar`; una celda dentro del
    todo -> `tierra`."""
    lat0, lon0 = grid.cell_center(20, 20)
    s, w, n, e = grid.cell_bounds(20, 20)
    lado = float(lon0 - w)
    # tierra: desde el borde oeste de la celda 20,20 hasta un cuarto de su ancho pasado el borde este de la 20,19
    anillo = [
        (float(s) - 1e-4, float(w) - 3 * lado),
        (float(s) - 1e-4, float(w) + 0.5 * lado),
        (float(n) + 1e-4, float(w) + 0.5 * lado),
        (float(n) + 1e-4, float(w) - 3 * lado),
        (float(s) - 1e-4, float(w) - 3 * lado),
    ]
    costa = places.classify_coast([20, 20, 40], [19, 20, 5], [anillo])
    assert costa.tolist() == ["tierra", "cercana", "mar"]


def test_csv_reproducible_desde_el_mismo_crudo(tmp_path):
    """Dos ejecuciones desde el mismo crudo dan el CSV idéntico byte a byte (orden determinista de filas), y coincide con
    el publicado en data/ml. Importa porque el archivo va con sha256 en su manifiesto."""
    a, b = tmp_path / "a", tmp_path / "b"
    assert tool.main(["--crudo", str(CRUDO), "--data-dir", str(a)]) == 0
    assert tool.main(["--crudo", str(CRUDO), "--data-dir", str(b)]) == 0
    assert (a / "cell_coast.csv").read_bytes() == (b / "cell_coast.csv").read_bytes()
    assert (a / "cell_coast.csv").read_bytes() == (ROOT / "data" / "ml" / "cell_coast.csv").read_bytes()


def test_manifiesto_con_procedencia_y_atribucion(tmp_path):
    """El manifiesto lleva el sha256 del CSV, la fecha de la base de OSM de la respuesta, la atribución ODbL y los
    recuentos; `verify_coast` lo da por íntegro y detecta un CSV alterado."""
    assert tool.main(["--crudo", str(CRUDO), "--data-dir", str(tmp_path)]) == 0
    m = json.loads((tmp_path / "cell_coast_manifest.json").read_text(encoding="utf-8"))
    assert m["base_osm"] == "2026-12-21T20:20:33Z" and "ODbL" in m["atribucion"]
    assert (m["tramos"], m["anillos"], m["tramos_sin_cerrar"]) == (93, 36, 0)
    assert m["por_costa"] == {"tierra": 1485, "cercana": 104, "mar": 706}
    assert places.verify_coast(tmp_path) == []
    csv = tmp_path / "cell_coast.csv"
    csv.write_text(csv.read_text(encoding="utf-8").replace("tierra", "mar", 1), encoding="utf-8", newline="\n")
    assert places.verify_coast(tmp_path) != []


def test_el_archivo_publicado_esta_integro_y_sobre_las_activas_da_1030_77_32():
    """data/ml/cell_coast.csv coincide con su manifiesto y, sobre las celdas activas del panorama, da 1.030 tierra, 77
    cercanas y 32 mar: la decisión de diseño (las cercanas cuentan, solo se va el mar) medida sobre la rejilla activa.
    """
    assert places.verify_coast(ROOT / "data" / "ml") == []
    costa = pd.read_csv(ROOT / "data" / "ml" / "cell_coast.csv").set_index("cell_id")["costa"]
    from src.ml import panorama

    activas = panorama.read_panorama(ROOT / "data" / "ml")["cell_id"].drop_duplicates()
    assert costa.loc[activas].value_counts().to_dict() == {"tierra": 1030, "cercana": 77, "mar": 32}


def test_sin_costa_cerrada_no_escribe_nada(tmp_path):
    """Una respuesta sin tramos de costa no deja ningún archivo: mejor nada que una clasificación toda de mar."""
    vacio = tmp_path / "vacio.json"
    vacio.write_text(json.dumps({"elements": []}), encoding="utf-8")
    assert tool.main(["--crudo", str(vacio), "--data-dir", str(tmp_path / "out")]) == 1
    assert not (tmp_path / "out").exists()


def _tramo(*puntos):
    """Una `way` de costa mínima, con la forma de `out geom`."""
    return {"type": "way", "geometry": [{"lat": la, "lon": lo} for la, lo in puntos]}


ISLOTE = _tramo((35.90, 14.50), (35.90, 14.51), (35.91, 14.51), (35.90, 14.50))
CONTINENTE_CORTADO = _tramo((35.80, 14.40), (35.85, 14.45), (35.95, 14.46))


def _crudo(tmp_path, *tramos):
    ruta = tmp_path / "crudo.json"
    ruta.write_text(json.dumps({"elements": list(tramos)}), encoding="utf-8")
    return str(ruta)


@pytest.mark.parametrize("tramos", [(ISLOTE, CONTINENTE_CORTADO), (CONTINENTE_CORTADO,)], ids=["con_islote", "sin"])
def test_con_la_costa_abierta_no_escribe_nada_y_dice_que_hacer(tmp_path, capsys, tramos):
    """Con algún conjunto de tramos sin cerrar la herramienta sale con 1, no escribe y explica qué hacer. Regresión de la
    prueba en Santander: un islote bastaba para que escribiera un artefacto con casi toda la ciudad como `mar` y saliera
    con 0; sin islotes salía con 1 pero sin decir por qué."""
    salida = tmp_path / "out"
    assert tool.main(["--crudo", _crudo(tmp_path, *tramos), "--data-dir", str(salida)]) == 1
    assert not salida.exists()
    mensaje = capsys.readouterr().out
    for pista in ("sin cerrar", "BBOX_COSTA", "no generes cell_coast.csv", "--permitir-costa-abierta"):
        assert pista in mensaje, pista


def test_forzar_la_costa_abierta_escribe_y_deja_rastro_en_el_manifiesto(tmp_path):
    """Con `--permitir-costa-abierta` sí escribe, para poder inspeccionarlo, y el manifiesto graba que se forzó: es lo que
    lee `verify_coast` para que la aplicación no filtre con él."""
    crudo = _crudo(tmp_path, ISLOTE, CONTINENTE_CORTADO)
    assert tool.main(["--crudo", crudo, "--data-dir", str(tmp_path), "--permitir-costa-abierta"]) == 0
    m = json.loads((tmp_path / "cell_coast_manifest.json").read_text(encoding="utf-8"))
    assert m["costa_abierta_forzada"] is True and m["tramos_sin_cerrar"] == 1


def test_la_opcion_de_forzado_no_marca_una_costa_que_cierra(tmp_path):
    """Con la costa de Malta, que cierra entera, el manifiesto no lleva la marca aunque se pase la opción: marcar un
    artefacto bueno haría que la marca dejara de significar algo."""
    assert tool.main(["--crudo", str(CRUDO), "--data-dir", str(tmp_path), "--permitir-costa-abierta"]) == 0
    m = json.loads((tmp_path / "cell_coast_manifest.json").read_text(encoding="utf-8"))
    assert "costa_abierta_forzada" not in m and m["tramos_sin_cerrar"] == 0


def test_forzar_no_sirve_si_no_hay_ningun_anillo(tmp_path, capsys):
    """Sin un solo anillo cerrado no hay nada que clasificar, ni forzando: saldría todo `mar`. Y tiene que decir por qué:
    regresión de code-review, con la opción puesta salía el mensaje genérico, y una costa continental sin islotes es el
    caso más corriente al replicar."""
    salida = tmp_path / "out"
    crudo = _crudo(tmp_path, CONTINENTE_CORTADO)
    assert tool.main(["--crudo", crudo, "--data-dir", str(salida), "--permitir-costa-abierta"]) == 1
    assert not salida.exists()
    mensaje = capsys.readouterr().out
    for pista in ("sin cerrar", "ni forzando", "BBOX_COSTA", "no generes cell_coast.csv"):
        assert pista in mensaje, pista


@pytest.mark.parametrize(
    "cambios, utilizable",
    [
        ({"costa_abierta_forzada": True, "tramos_sin_cerrar": 1}, False),
        ({"tramos_sin_cerrar": 1}, False),  # escrito antes de que existiera la marca
        ({"costa_abierta_forzada": True}, False),
        ({"tramos_sin_cerrar": None}, True),  # manifiesto sin la clave
    ],
    ids=["forzado", "sin_marca_pero_abierto", "solo_marca", "sin_la_clave"],
)
def test_una_costa_abierta_no_se_lee(tmp_path, cambios, utilizable):
    """Regresión de code-review: la marca se escribía y nadie la leía, así que un artefacto forzado filtraba la pantalla
    como uno bueno. Ahora `verify_coast` lo rechaza y `read_coast` no lo entrega; un manifiesto sin esas claves sigue
    valiendo. El CSV y su hash son buenos en todos los casos: lo que decide es lo que declara el manifiesto."""
    assert tool.main(["--crudo", str(CRUDO), "--data-dir", str(tmp_path)]) == 0
    ruta = tmp_path / "cell_coast_manifest.json"
    m = json.loads(ruta.read_text(encoding="utf-8"))
    for clave, valor in cambios.items():
        if valor is None:
            del m[clave]
        else:
            m[clave] = valor
    ruta.write_text(json.dumps(m), encoding="utf-8")
    problemas = places.verify_coast(tmp_path)
    assert (problemas == []) is utilizable
    assert (places.read_coast(tmp_path) is not None) is utilizable
    assert utilizable or problemas[0].startswith(places.COSTA_NO_FIABLE)


@pytest.mark.parametrize("forzado", [True, False], ids=["previo_forzado", "previo_bueno"])
def test_al_negarse_avisa_de_que_el_artefacto_anterior_sigue_ahi(tmp_path, capsys, forzado):
    """Regresión de code-review: «no se escribe nada» se entiende como «no ha cambiado nada», y si en el directorio queda
    un artefacto forzado la negativa no se distingue de una que deja uno bueno. Se dice cuál de los dos es, y no se
    toca."""
    abierta = _crudo(tmp_path, ISLOTE, CONTINENTE_CORTADO)
    destino = tmp_path / "out"
    previo = ["--permitir-costa-abierta", "--crudo", abierta] if forzado else ["--crudo", str(CRUDO)]
    assert tool.main(previo + ["--data-dir", str(destino)]) == 0
    antes = {p.name: p.read_bytes() for p in destino.iterdir()}
    capsys.readouterr()
    assert tool.main(["--crudo", abierta, "--data-dir", str(destino)]) == 1
    (aviso,) = [linea for linea in capsys.readouterr().out.splitlines() if "sigue ahí" in linea]
    # Solo la línea del artefacto previo: el consejo de encima también habla de lo que la aplicación no usará.
    assert ("la aplicación no lo usa" in aviso) is forzado
    assert ("la aplicación lo sigue usando" in aviso) is not forzado
    assert {p.name: p.read_bytes() for p in destino.iterdir()} == antes


def test_sin_artefacto_anterior_la_negativa_no_habla_de_ninguno(tmp_path, capsys):
    """El aviso del artefacto previo solo sale si lo hay: si saliera siempre, dejaría de informar."""
    assert tool.main(["--crudo", _crudo(tmp_path, CONTINENTE_CORTADO), "--data-dir", str(tmp_path / "out")]) == 1
    assert "sigue ahí" not in capsys.readouterr().out


def test_dry_run_no_hace_red(capsys):
    """`--dry-run` imprime la consulta y no llama a la red (no construye el cliente de Overpass)."""
    assert tool.main(["--dry-run"]) == 0
    assert "natural" in capsys.readouterr().out
