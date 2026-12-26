"""Tests de los dos mapas de velocidad de Maps: rutas coloreadas por velocidad media y calor día × hora (UTC).

Todas las velocidades son sintéticas: el repositorio es público y no versiona nada medido por TomTom.
"""

import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402
from plotly.colors import sample_colorscale  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from src.database import RouteDatabase  # noqa: E402
from streamlit_app.dashboards import maps_dashboard as mp  # noqa: E402

APP_MAPS = (
    f"import sys\nsys.path.insert(0, r'{ROOT}')\nfrom streamlit_app.dashboards import maps_dashboard as m\nm.main()\n"
)
GZIRA = ("Msida", "Gzira")
SLIEMA = ("Msida", "Sliema")
VALLETTA = ("Msida", "Valletta")
LENTO, MEDIO, RAPIDO = (sample_colorscale("RdYlGn", [t])[0] for t in (0.0, 0.5, 1.0))


@pytest.fixture
def db(tmp_path, monkeypatch):
    """Base temporal vacía que la pantalla usa en vez de data/mobility.db."""
    base = RouteDatabase(tmp_path / "t.csv", tmp_path / "m.db")
    base.init_sqlite()
    st.cache_data.clear()
    monkeypatch.setattr(mp, "get_database", lambda: base)
    yield base
    st.cache_data.clear()


def _medicion(ruta, momento, velocidad, fuente="tomtom"):
    momento = momento if isinstance(momento, str) else momento.isoformat()
    return {
        "timestamp": momento,
        "origin": ruta[0],
        "destination": ruta[1],
        "data_source": fuente,
        "travel_time_min": 10.0,
        "traffic_delay_min": 0.0,
        "average_speed_kmh": velocidad,
    }


def _hace(**kw):
    return datetime.now(timezone.utc) - timedelta(**kw)


def _colores(db, rutas=(GZIRA, SLIEMA, VALLETTA)):
    fig = mp.render_route_map(db, list(rutas), "velocidad")
    return {t.name: t.line.color for t in _lineas(fig)}


def _lineas(fig):
    """Las líneas de color, sin los rebordes."""
    return [t for t in fig.data if getattr(t, "mode", None) == "lines" and t.name != mp.NOMBRE_TRAZA_REBORDE]


def test_la_escala_de_velocidad_sale_de_los_datos_y_lo_rapido_es_verde(db):
    """Sin cortes escritos: la más lenta toma el extremo rojo y la más rápida el verde, sean cuales sean las cifras. Si
    la escala se invirtiera (`RdYlGn_r`, la de tiempo de viaje) los corredores rápidos saldrían en rojo."""
    db.save_records_to_sqlite(
        [_medicion(GZIRA, _hace(hours=2), 100.0), _medicion(SLIEMA, _hace(hours=2), 200.0)]
        + [_medicion(VALLETTA, _hace(hours=2), 150.0)]
    )
    colores = _colores(db)
    assert colores == {"Msida → Gzira": LENTO, "Msida → Sliema": RAPIDO, "Msida → Valletta": MEDIO}
    rojo, verde = ([int(float(v)) for v in c[4:-1].split(",")] for c in (LENTO, RAPIDO))
    assert rojo[0] > rojo[1] and verde[1] > verde[0]


@pytest.mark.parametrize("velocidades", [[30.0], [30.0, 30.0]], ids=["una-sola-ruta", "todas-iguales"])
def test_sin_dos_valores_distintos_no_hay_lenta_ni_rapida_y_no_se_divide_por_cero(db, velocidades):
    """Casos degenerados: color intermedio para las que tienen dato, gris para las que no, y la leyenda lo dice."""
    db.save_records_to_sqlite([_medicion(r, _hace(hours=2), v) for r, v in zip((GZIRA, SLIEMA), velocidades)])
    colores = _colores(db)
    assert colores["Msida → Gzira"] == MEDIO
    assert colores["Msida → Valletta"] == mp.COLOR_SIN_DATO
    assert "color intermedio" in mp._leyenda(db, "velocidad")


def test_sin_ningun_dato_todas_las_rutas_van_en_gris_y_la_leyenda_lo_dice(db):
    """Sin mediciones no hay escala que calcular: ni excepción ni una ruta pintada como lenta."""
    assert set(_colores(db).values()) == {mp.COLOR_SIN_DATO}
    assert "ninguna ruta tiene datos" in mp._leyenda(db, "velocidad")


def test_una_ruta_con_mediciones_pero_sin_velocidad_va_en_gris(db):
    """AVG de solo nulos es NULL: esa ruta es «sin dato», no la más lenta."""
    db.save_records_to_sqlite([_medicion(GZIRA, _hace(hours=2), None), _medicion(SLIEMA, _hace(hours=2), 40.0)])
    assert _colores(db)["Msida → Gzira"] == mp.COLOR_SIN_DATO


def test_quitar_una_ruta_del_selector_no_cambia_el_color_de_las_demas(db):
    """La escala es sobre las rutas monitorizadas, no sobre las marcadas."""
    db.save_records_to_sqlite(
        [_medicion(r, _hace(hours=2), v) for r, v in ((GZIRA, 10.0), (SLIEMA, 20.0), (VALLETTA, 30.0))]
    )
    assert _colores(db, (GZIRA, SLIEMA))["Msida → Sliema"] == _colores(db)["Msida → Sliema"] == MEDIO


def test_la_velocidad_media_usa_siete_dias_de_tomtom_y_no_la_ultima_hora(db):
    """Una medición de hace tres días cuenta, una de hace diez no, y ORS no entra. Con la ventana de una hora del
    retraso, o sin filtro de fuente, el texto del hover sería otro."""
    db.save_records_to_sqlite(
        [
            _medicion(GZIRA, _hace(days=3), 20.0),
            _medicion(GZIRA, _hace(hours=2), 40.0),
            _medicion(GZIRA, _hace(days=10), 900.0),
            _medicion(GZIRA, _hace(hours=3), 900.0, fuente="ors"),
        ]
    )
    hover = _lineas(mp.render_route_map(db, [GZIRA], "velocidad"))[0].hovertemplate
    assert "Velocidad media (7 días): 30.0 km/h" in hover
    assert "Tiempo de viaje (7 días)" in hover
    assert "Retraso" not in hover and "(1h)" not in hover


def test_la_pantalla_arranca_en_retraso_y_al_elegir_velocidad_cambian_todos_los_rotulos(db, monkeypatch):
    """El retraso es el valor por defecto. Al cambiar, el aviso de fuente, la leyenda, el subtítulo y la tabla dicen la
    métrica que se pinta: ninguno puede seguir hablando de retraso de la última hora."""
    db.save_records_to_sqlite([_medicion(GZIRA, _hace(minutes=5), 25.0), _medicion(SLIEMA, _hace(days=2), 35.0)])
    figuras = []
    monkeypatch.setattr(mp.st, "plotly_chart", lambda fig, **_kw: figuras.append(fig))
    at = AppTest.from_string(APP_MAPS, default_timeout=120)
    at.run()
    selector = next(s for s in at.selectbox if s.label == "Colorear por")
    assert selector.value == "retraso"
    assert "Retraso (1h)" in at.dataframe[0].value.columns

    selector.set_value("velocidad").run()
    assert not at.exception, [e.value for e in at.exception]
    pies = [c.value for c in at.caption]
    assert any("Velocidad media" in p and "solo mediciones de TomTom de los últimos 7 días" in p for p in pies)
    assert any("la más lenta (25.0 km/h)" in p and "la más rápida (35.0 km/h)" in p for p in pies)
    assert not any("min de retraso" in p or "Retraso" in p for p in pies)
    assert "📊 Velocidad media por ruta" in [s.value for s in at.subheader]
    tabla = at.dataframe[0].value.set_index("Ruta")
    assert list(tabla.columns) == ["Velocidad media (7 días)", "Tiempo de viaje (7 días)"]
    assert tabla.loc["Msida → Sliema", "Velocidad media (7 días)"] == "35.0 km/h"
    assert tabla.loc["Msida → Valletta", "Velocidad media (7 días)"] == "Sin dato"
    lineas = _lineas(figuras[-2])
    assert all("Velocidad media (7 días)" in t.hovertemplate for t in lineas) and lineas


def test_apagar_las_rutas_tambien_las_quita_en_modo_velocidad(db, monkeypatch):
    """El interruptor de rutas filtra trazas por nombre: el modo nuevo no puede colarle líneas."""
    figuras = []
    monkeypatch.setattr(mp.st, "plotly_chart", lambda fig, **_kw: figuras.append(fig))
    mp.render_map_section(db, [GZIRA], [], None, mostrar_rutas=False, metrica="velocidad")
    assert [t.name for t in figuras[0].data] == [mp.NOMBRE_TRAZA_UBICACIONES]


@pytest.mark.parametrize("metrica", ["retraso", "velocidad"])
def test_cada_ruta_lleva_un_reborde_oscuro_por_debajo_en_las_dos_metricas(db, metrica):
    """Sin contorno, el amarillo y el verde claros no se distinguen de las teselas del mapa base. El reborde va más
    ancho, oscuro, antes que TODAS las líneas de color (intercalado taparía a la ruta que cruza), sin hover ni leyenda,
    y también bajo las rutas sin dato."""
    db.save_records_to_sqlite([_medicion(GZIRA, _hace(minutes=5), 25.0)])
    rutas = [GZIRA, SLIEMA]  # la segunda, sin dato
    fig = mp.render_route_map(db, rutas, metrica)
    trazas = [t for t in fig.data if t.mode == "lines"]
    rebordes, lineas = trazas[:2], trazas[2:]
    assert [t.name for t in rebordes] == [mp.NOMBRE_TRAZA_REBORDE] * 2
    assert lineas == _lineas(fig) and lineas[1].line.color == mp.COLOR_SIN_DATO
    for reborde, linea in zip(rebordes, lineas):
        assert (list(reborde.lon), list(reborde.lat)) == (list(linea.lon), list(linea.lat))
        assert reborde.line.width > linea.line.width and reborde.line.color == mp.TEXTO_SOBRE_MAPA
        assert reborde.hoverinfo == "skip" and reborde.hovertemplate is None
        assert reborde.showlegend is False


@pytest.mark.parametrize("metrica", ["retraso", "velocidad"])
def test_con_la_capa_de_rutas_apagada_no_quedan_rebordes_ni_pie_de_colores(db, monkeypatch, metrica):
    """Apagar «Rutas» no puede dejar líneas negras en el mapa ni un pie explicando colores que no están en pantalla."""
    db.save_records_to_sqlite([_medicion(GZIRA, _hace(minutes=5), 25.0)])
    figuras, pies = [], []
    monkeypatch.setattr(mp.st, "plotly_chart", lambda fig, **_kw: figuras.append(fig))
    monkeypatch.setattr(mp.st, "caption", lambda texto, *a, **k: pies.append(texto))

    mp.render_map_section(db, [GZIRA], [], None, mostrar_rutas=True, metrica=metrica)
    assert pies == [mp._leyenda(db, metrica)]
    pies.clear()
    mp.render_map_section(db, [GZIRA], [], None, mostrar_rutas=False, metrica=metrica)
    assert [t.name for t in figuras[-1].data] == [mp.NOMBRE_TRAZA_UBICACIONES]
    assert pies == []


def test_el_aviso_de_que_el_rojo_no_es_atasco_sale_junto_al_selector_solo_en_velocidad(db):
    """El cambio de color se produce en el selector: el aviso va en su misma columna, como texto normal (no `caption`,
    que en tema claro no llega al contraste mínimo) y no aparece en modo retraso, donde el rojo sí es atasco."""
    at = AppTest.from_string(APP_MAPS, default_timeout=120)
    at.run()
    aviso = mp.METRICAS["velocidad"]["aviso"]
    assert aviso not in [m.value for m in at.markdown]
    next(s for s in at.selectbox if s.label == "Colorear por").set_value("velocidad").run()
    assert not at.exception, [e.value for e in at.exception]
    columna = next(c for c in at.columns if any(s.label == "Colorear por" for s in c.selectbox))
    assert aviso in [m.value for m in columna.markdown]
    assert not any("atasco" in c.value for c in at.caption)

    # Regresión de revisión visual: con la capa «Rutas» apagada el aviso seguía en pantalla sin una sola ruta pintada,
    # mandando a buscar un rojo que no estaba. Mismo criterio que el pie de leyenda, que sí se retiraba.
    next(c for c in at.checkbox if c.label == "Rutas").set_value(False).run()
    assert not at.exception, [e.value for e in at.exception]
    assert aviso not in [m.value for m in at.markdown]


def test_el_aviso_no_afirma_que_haya_un_rojo_en_pantalla(db):
    """Regresión de QA: sin ninguna ruta con dato, o con todas iguales, no hay rojo. El aviso se condiciona en el
    texto y no en su presencia porque decidirlo exigiría consultar la base en la zona de controles, que no se aísla."""
    assert "si aparece" in mp.METRICAS["velocidad"]["aviso"]


def test_si_la_tabla_falla_el_aviso_nombra_la_seccion_que_esta_en_pantalla(db, monkeypatch):
    """Regresión de QA: el subtítulo cambiaba con la métrica pero el nombre del aislamiento estaba escrito fijo, así
    que en velocidad un fallo de la tabla nombraba «Estado actual por ruta», que solo existe en el otro modo."""

    def falla(*_a, **_kw):
        raise RuntimeError("tabla inexistente")

    monkeypatch.setattr(mp, "render_route_status_table", falla)
    at = AppTest.from_string(APP_MAPS, default_timeout=120)
    at.run()
    assert [e.value for e in at.error] == [
        "No se pudo mostrar «Estado actual por ruta»: RuntimeError: tabla inexistente"
    ]

    next(s for s in at.selectbox if s.label == "Colorear por").set_value("velocidad").run()
    assert not at.exception, [e.value for e in at.exception]
    esperado = "No se pudo mostrar «Velocidad media por ruta»: RuntimeError: tabla inexistente"
    assert [e.value for e in at.error] == [esperado]
    assert mp.METRICAS["velocidad"]["seccion"] in mp.METRICAS["velocidad"]["tabla"]


def test_una_diferencia_menor_que_un_decimal_no_se_anuncia_como_mas_lenta_y_mas_rapida(db):
    """Regresión de QA: con 30,01 y 30,04 el pie decía «la más lenta (30.0) → la más rápida (30.0)», que se contradice
    consigo mismo. El color sí las separa (la escala es relativa), y eso es lo que hay que decir."""
    pie = mp._leyenda_velocidad("de los últimos 7 días", (30.01, 30.04))
    assert "la más lenta" not in pie and "la más rápida" not in pie
    assert "30.0 km/h" in pie and "no distingue tráfico" in pie
    # Con extremos que sí se distinguen al mostrarlos, el pie vuelve a nombrarlos.
    assert "la más lenta (20.0 km/h)" in mp._leyenda_velocidad("de los últimos 7 días", (20.0, 42.0))


@pytest.mark.parametrize("base", ["retraso", "velocidad"])
def test_una_metrica_nueva_pinta_lineas_pie_y_tabla_segun_lo_que_declara(db, monkeypatch, base):
    """Regresión de revisión: el pie decidía con `== "retraso"` y el mapa y la tabla con `== "velocidad"`, así que una
    tercera entrada en METRICAS pintaba líneas de una métrica bajo el pie de la otra. Lo que manda es la entrada."""
    db.save_records_to_sqlite(
        [_medicion(GZIRA, _hace(minutes=5), 25.0), _medicion(SLIEMA, _hace(minutes=5), 35.0)],
    )
    monkeypatch.setitem(mp.METRICAS, "otra", dict(mp.METRICAS[base]))
    assert mp._leyenda(db, "otra") == mp._leyenda(db, base)
    nueva, original = (_lineas(mp.render_route_map(db, [GZIRA, SLIEMA], m)) for m in ("otra", base))
    assert [(t.line.color, t.hovertemplate) for t in nueva] == [(t.line.color, t.hovertemplate) for t in original]
    tablas = []
    monkeypatch.setattr(mp.st, "dataframe", lambda df, **_kw: tablas.append(df))
    mp.render_route_status_table(db, [GZIRA], "otra")
    mp.render_route_status_table(db, [GZIRA], base)
    assert tablas[0].equals(tablas[1])


def test_la_pantalla_arranca_en_la_metrica_por_defecto_aunque_cambie_el_orden(db, monkeypatch):
    """Regresión de revisión: el selector abría en la primera clave del diccionario, no en METRICA_POR_DEFECTO."""
    monkeypatch.setattr(mp, "METRICAS", dict(reversed(list(mp.METRICAS.items()))))
    at = AppTest.from_string(APP_MAPS, default_timeout=120)
    at.run()
    assert next(s for s in at.selectbox if s.label == "Colorear por").value == mp.METRICA_POR_DEFECTO


def test_el_pie_de_velocidad_no_promete_que_la_escala_se_calculo_al_abrir(db):
    """Regresión de revisión: la escala se recalcula en cada rerun con datos cacheados, no una vez al abrir."""
    db.save_records_to_sqlite([_medicion(GZIRA, _hace(hours=2), 25.0), _medicion(SLIEMA, _hace(hours=2), 35.0)])
    pie = mp._leyenda(db, "velocidad")
    assert "al abrir" not in pie and "se recalcula" in pie


def test_un_fallo_de_la_consulta_por_dia_y_hora_no_se_presenta_como_falta_de_datos(db):
    """Regresión de revisión: la consulta tragaba el error y devolvía vacío, y la pantalla decía «No hay mediciones».
    Contra un esquema sin `average_speed_kmh` tiene que verse un fallo."""
    conn = sqlite3.connect(db.db_path)
    conn.execute("DROP INDEX idx_ruta_par_tiempo_fuente")
    conn.execute("ALTER TABLE route_measurements DROP COLUMN average_speed_kmh")
    conn.commit()
    conn.close()
    at = AppTest.from_string(APP_MAPS, default_timeout=120)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("No se pudo mostrar «Velocidad por día y hora»" in e.value for e in at.error)
    assert not any("No hay mediciones de velocidad" in i.value for i in at.info)


# ---------------------------------------------------------------------------
# Mapa de calor día × hora
# ---------------------------------------------------------------------------

# 2026-12-07 fue lunes y 2026-12-13, domingo.
LUNES_06 = "2026-12-07T06:10:00+00:00"
DOMINGO_23 = "2026-12-13T23:50:00+00:00"


def _calor(db, monkeypatch, ruta=GZIRA):
    """(traza, figura, pies) del mapa de calor de `ruta`."""
    figuras, pies = [], []
    monkeypatch.setattr(mp.st, "plotly_chart", lambda fig, **_kw: figuras.append(fig))
    monkeypatch.setattr(mp.st, "caption", lambda texto, *a, **k: pies.append(texto))
    mp.render_speed_heatmap(db, ruta)
    return figuras[0].data[0], figuras[0], pies


def test_la_agregacion_agrupa_por_dia_y_hora_utc_con_su_recuento_y_solo_la_fuente_pedida(db):
    """El recuento es el de las mediciones con velocidad (las que hacen la media) y ORS no entra."""
    db.save_records_to_sqlite(
        [
            _medicion(GZIRA, LUNES_06, 20.0),
            _medicion(GZIRA, "2026-12-14T06:40:00+00:00", 30.0),
            _medicion(GZIRA, "2026-12-07T06:20:00+00:00", None),
            _medicion(GZIRA, LUNES_06, 900.0, fuente="ors"),
            _medicion(GZIRA, DOMINGO_23, 50.0),
        ]
    )
    df = db.get_route_weekday_hour_speed(fuente="tomtom")
    celdas = {(f.weekday, f.hour): (f.avg_speed, f.measurements) for f in df.itertuples()}
    assert celdas == {(1, 6): (25.0, 2), (0, 23): (50.0, 1)}


def test_las_celdas_sin_mediciones_quedan_vacias_y_no_como_cero(db, monkeypatch):
    """Un 0 diría «parado». Lunes es la primera fila y domingo la última; el resto de la rejilla es NaN."""
    db.save_records_to_sqlite(
        [_medicion(GZIRA, LUNES_06, 20.0), _medicion(GZIRA, DOMINGO_23, 50.0), _medicion(SLIEMA, LUNES_06, 77.0)]
    )
    traza, _, _ = _calor(db, monkeypatch)
    assert traza.z.shape == (7, 24)
    assert list(traza.y) == ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
    assert traza.z[0][6] == 20.0 and traza.z[6][23] == 50.0
    assert int((traza.z == traza.z).sum()) == 2  # solo dos celdas con número: ni ceros ni la otra ruta
    assert traza.hoverongaps is False


def test_el_mapa_de_calor_dice_utc_cuenta_las_mediciones_y_no_invierte_la_escala(db, monkeypatch):
    """El eje dice UTC, el pie da la diferencia con Malta, el hover enseña cuántas mediciones hay detrás y la escala es
    `RdYlGn` sin invertir (más velocidad es mejor), calculada por plotly con los datos."""
    db.save_records_to_sqlite([_medicion(GZIRA, LUNES_06, 20.0), _medicion(GZIRA, LUNES_06[:14] + "30:00+00:00", 30.0)])
    traza, fig, pies = _calor(db, monkeypatch)
    assert fig.layout.xaxis.title.text == "Hora UTC"
    assert any("UTC+1" in p and "UTC+2" in p and "TomTom" in p for p in pies)
    assert traza.customdata[0][6] == 2 and "Mediciones: %{customdata" in traza.hovertemplate
    assert traza.zmin is None and traza.zmax is None
    verde_arriba, roja_abajo = traza.colorscale[-1][1], traza.colorscale[0][1]
    assert verde_arriba == "rgb(0,104,55)" and roja_abajo == "rgb(165,0,38)"


def test_un_corredor_sin_mediciones_lo_dice_en_vez_de_dibujar_una_rejilla_vacia(db, monkeypatch):
    """La vuelta de un corredor es otro corredor: tener datos de ida no dibuja nada para quien no los tiene."""
    db.save_records_to_sqlite([_medicion(GZIRA, LUNES_06, 20.0)])
    avisos, figuras = [], []
    monkeypatch.setattr(mp.st, "info", lambda texto, *a, **k: avisos.append(texto))
    monkeypatch.setattr(mp.st, "plotly_chart", lambda fig, **_kw: figuras.append(fig))
    mp.render_speed_heatmap(db, ("Gzira", "Msida"))
    assert not figuras and "No hay mediciones de velocidad" in avisos[0]


def test_el_selector_de_corredor_cambia_el_mapa_de_calor(db):
    """La pantalla ofrece las rutas marcadas y dibuja la elegida."""
    db.save_records_to_sqlite([_medicion(GZIRA, LUNES_06, 20.0)])
    at = AppTest.from_string(APP_MAPS, default_timeout=120)
    at.run()
    assert "🕒 Velocidad media por día y hora" in [s.value for s in at.subheader]
    assert not any("No hay mediciones de velocidad" in i.value for i in at.info)  # arranca en Msida → Gzira
    next(s for s in at.selectbox if s.label == "Corredor").set_value(SLIEMA).run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Msida → Sliema" in i.value for i in at.info)


@pytest.mark.parametrize("fuente", [None, "ors", "tomtom"])
def test_la_agregacion_por_dia_y_hora_sale_solo_del_indice(db, fuente):
    """Se exige el plan de la consulta real. Con `data_source = ...` sin el `+`, SQLite elige `idx_data_source` y vuelve
    a la tabla; y una columna fuera del índice haría lo mismo. El `TEMP B-TREE` del GROUP BY no se exige fuera: día y
    hora son expresiones y ningún índice de columnas las trae ordenadas."""
    ejecutadas = []
    conectar = db._connect

    def espiar():
        c = conectar()
        c.set_trace_callback(ejecutadas.append)
        return c

    db._connect = espiar
    db.get_route_weekday_hour_speed(fuente=fuente)
    consulta = next(s for s in ejecutadas if "strftime('%w'" in s)

    conn = sqlite3.connect(db.db_path)
    plan = " | ".join(fila[3] for fila in conn.execute("EXPLAIN QUERY PLAN " + consulta))
    conn.close()
    assert "USING COVERING INDEX idx_ruta_par_tiempo_fuente" in plan, plan
