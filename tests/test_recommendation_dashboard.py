"""Pruebas de la tabla de resultados del dashboard de Recomendación.

El README promete que el desglose muestra cada dimensión CRUDA y NORMALIZADA
("nunca solo el número final"). Esto lo verifica sin abrir Streamlit.
"""

import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.database import RouteDatabase
from src.location_scoring import (
    POR_CLAVE,
    criterios_disponibles,
    filter_zones,
    pesos_por_defecto,
    recommend_locations,
    score_zones,
)
from src.locations import LOCATIONS
from streamlit_app.dashboards.recommendation_dashboard import (
    ESTILO_NEUTRAL,
    build_comparison,
    build_comparison_chart,
    build_contributions_table,
    build_neutral_mask,
    build_results_table,
    build_summary,
    cabecera_aporte,
    frase_comparacion,
    normalize_weights,
    style_contributions,
)


def _medicion(ts, origin, destination, minutos):
    return {
        "timestamp": ts.isoformat(),
        "origin": origin,
        "destination": destination,
        "data_source": "tomtom",
        "travel_time_min": minutos,
        "distance_km": 3.0,
    }


@pytest.fixture
def out(tmp_path):
    db = RouteDatabase(tmp_path / "t.csv", tmp_path / "t.db")
    ahora = datetime.now(timezone.utc)
    db.save_records_to_sqlite(
        [
            _medicion(ahora, "Msida", "Gzira", 10.0),
            _medicion(ahora, "Msida", "Sliema", 20.0),
            _medicion(ahora, "Valletta", "Birkirkara", 15.0),
        ]
    )
    # Una zona (Marsaskala) sin demografía, para ver cómo queda un dato faltante.
    db.save_demographics(
        [{"zone_name": z, "population": 1000 * (i + 1)} for i, z in enumerate(LOCATIONS) if z != "Marsaskala"]
    )
    loc = LOCATIONS["Sliema"]
    db.save_pois(
        [
            {
                "osm_type": "node",
                "osm_id": i,
                "category": "business",
                "subcategory": "x",
                "name": f"p{i}",
                "latitude": loc.latitude + 0.0001 * i,
                "longitude": loc.longitude,
            }
            for i in range(1, 6)
        ]
    )
    return recommend_locations(db, "una tienda de ropa")


@pytest.fixture
def criterios(out):
    """Los criterios que esta tabla puntuó: los tres de la base (sin las lentes del panorama, que no se le pasaron)."""
    return criterios_disponibles(out)


def test_la_tabla_muestra_cada_factor_crudo_y_normalizado(out, criterios):
    """La tabla de resultados trae, por cada factor medido directamente, el crudo y el normalizado, una fila por zona."""
    tabla = build_results_table(out, criterios)
    for columna in (
        "Zona",
        "Puntaje",
        "Población",
        "Población (0-1)",
        "Competencia (conteo real)",
        "Competencia (ajustada)",
        "Baja competencia (0-1)",
        "Tiempo de viaje prom. (min)",
        "Accesibilidad (0-1)",
        "Datos completos (de 3)",
    ):
        assert columna in tabla.columns, f"Falta la columna {columna!r}"
    assert len(tabla) == len(LOCATIONS)


def test_las_columnas_normalizadas_estan_entre_0_y_1(out, criterios):
    """Las columnas normalizadas quedan entre 0 y 1."""
    tabla = build_results_table(out, criterios)
    for columna in [c for c in tabla.columns if c.endswith("(0-1)")]:
        valores = tabla[columna].dropna()
        assert valores.between(0, 1).all(), columna


def test_mas_alto_siempre_es_mejor_en_las_columnas_normalizadas(out, criterios):
    """La zona con más competencia tiene el menor 'Baja competencia'."""
    tabla = build_results_table(out, criterios).set_index("Zona")
    mas_competida = tabla["Competencia (conteo real)"].idxmax()
    assert tabla.loc[mas_competida, "Baja competencia (0-1)"] == tabla["Baja competencia (0-1)"].min()
    # y la más poblada, el mayor 'Población (0-1)'
    mas_poblada = tabla["Población"].idxmax()
    assert tabla.loc[mas_poblada, "Población (0-1)"] == 1.0


def test_el_puntaje_es_la_suma_ponderada_de_las_columnas_mostradas(out, criterios):
    """Lo que dice el pie de la tabla: Puntaje = suma ponderada de las columnas (0-1), con 0,5 donde falta el dato."""
    pesos = pesos_por_defecto(criterios)
    tabla = build_results_table(out, criterios).set_index("Zona")
    for zona, fila in tabla.iterrows():
        esperado = sum(
            peso
            * (0.5 if math.isnan(fila[f"{POR_CLAVE[clave].corta} (0-1)"]) else fila[f"{POR_CLAVE[clave].corta} (0-1)"])
            for clave, peso in pesos.items()
        )
        assert fila["Puntaje"] == pytest.approx(esperado), zona


def test_una_zona_sin_dato_queda_en_blanco_y_se_nota(out, criterios):
    """Una zona sin dato queda en blanco (NaN) en vez de en 0 y su recuento de datos completos baja."""
    tabla = build_results_table(out, criterios).set_index("Zona")
    assert math.isnan(tabla.loc["Marsaskala", "Población"])
    assert math.isnan(tabla.loc["Marsaskala", "Población (0-1)"])  # blanco -> "sin dato" en pantalla
    assert tabla.loc["Marsaskala", "Datos completos (de 3)"] < 3


def test_normalize_weights_conserva_proporciones_y_suma_uno(criterios):
    """Los pesos normalizados conservan las proporciones y suman 1; con todo en cero se vuelve a los de fábrica sin
    dividir entre cero."""
    w = normalize_weights({"demanda": 40, "competencia": 35, "accesibilidad": 25}, criterios)
    assert sum(w.values()) == pytest.approx(1.0)
    assert w["demanda"] == pytest.approx(0.40)
    assert w["competencia"] == pytest.approx(0.35)
    cero = normalize_weights({c.clave: 0 for c in criterios}, criterios)
    assert sum(cero.values()) == pytest.approx(1.0)
    assert cero == pesos_por_defecto(criterios)


def test_la_tabla_solo_trae_los_factores_que_se_puntuaron(out, criterios):
    """Sin las lentes del panorama, sus columnas no aparecen: enseñarlas vacías haría creer que se tuvieron en cuenta."""
    tabla = build_results_table(out, criterios)
    assert not [c for c in tabla.columns if "Mercado" in c or "Proveedores" in c or "Diversidad" in c]
    assert "Datos completos (de 3)" in tabla.columns


# ---- desglose de aportación -------------------------------------------------------------------------------------
def test_el_desglose_dice_cuanto_puso_cada_factor_y_suma_el_puntaje(out, criterios):
    """Con varios pesos el número final solo es creíble si se puede abrir: cada columna es peso × normalizado."""
    tabla = build_contributions_table(out, criterios).set_index("Zona")
    cabeceras = [f"{c.etiqueta} (peso {out[f'peso_{c.clave}'].iloc[0]:.2f})" for c in criterios]
    assert list(tabla.columns) == ["Puntaje"] + cabeceras  # cambiado: la cabecera lleva ahora el peso
    aportes = tabla[cabeceras]
    assert aportes.sum(axis=1).round(9).equals(tabla["Puntaje"].round(9))
    assert (aportes >= 0).all().all()


# ---- filtro de zonas ---------------------------------------------------------------------------------------------
def test_filtrar_zonas_quita_filas_pero_no_cambia_los_puntajes(out):
    """La decisión del autor: el filtro no toca el puntaje, que sigue midiendo la posición entre las 7."""
    elegidas = ["Sliema", "Gzira"]
    filtrado = filter_zones(out, elegidas)
    assert set(filtrado.index) == set(elegidas)
    for zona in elegidas:
        assert filtrado.loc[zona, "score"] == out.loc[zona, "score"]
    assert filtrado["score"].is_monotonic_decreasing


def test_filtrar_sin_zonas_o_con_desconocidas_no_rompe(out):
    """Sin filtro se devuelve todo; una zona que no existe simplemente no aparece."""
    assert filter_zones(out, None).equals(out)
    assert filter_zones(out, []).equals(out)
    assert list(filter_zones(out, ["Atlantis"]).index) == []
    assert list(filter_zones(out, ["Sliema", "Atlantis"]).index) == ["Sliema"]


def test_si_el_filtro_deja_la_tabla_vacia_no_se_lee_la_primera_fila(out):
    """QA de Codex: `out.index[0]` sobre una tabla vacía reventaría la pantalla. Hoy no se alcanza desde la interfaz,
    pero la función que filtra sí puede devolver vacío y quien la use debe poder comprobarlo."""
    vacio = filter_zones(out, ["Atlantis"])
    assert vacio.empty and list(vacio.index) == []


# ---- resumen final -----------------------------------------------------------------------------------------------
def test_el_resumen_dice_la_zona_su_puntaje_y_que_la_hizo_ganar(out, criterios):
    """El cierre de la pantalla: qué zona ganó y QUÉ la hizo ganar, ordenado por lo que aportó cada factor."""
    zona = out.index[0]
    r = build_summary(out, criterios, zona=zona)
    assert r["zona"] == zona and r["posicion"] == 1 and r["zonas"] == len(LOCATIONS)
    assert r["puntaje"] == pytest.approx(out.loc[zona, "score"])
    aportes = [f["aporte"] for f in r["factores"]]
    assert aportes == sorted(aportes, reverse=True)
    assert sum(aportes) == pytest.approx(r["puntaje"])  # el resumen no se deja nada fuera
    assert r["puntaje"] > 0
    for f in r["factores"]:
        assert f["parte"] == pytest.approx(f["aporte"] / r["puntaje"])


def test_el_resumen_marca_los_factores_sin_dato_de_esa_zona(out, criterios):
    """Un factor sin dato entra como neutral (0,5 × su peso): aporta sin ser mérito, y el resumen debe poder decirlo."""
    r = build_summary(out, criterios, zona="Marsaskala")  # la zona que el fixture dejó sin demografía
    poblacion = next(f for f in r["factores"] if f["etiqueta"] == "Población")
    assert poblacion["sin_dato"] is True
    assert not any(f["sin_dato"] for f in r["factores"] if f["etiqueta"] == "Baja competencia")


def test_el_resumen_sin_zona_o_con_una_desconocida_no_falla(out, criterios):
    for zona in (None, "Atlantis"):
        r = build_summary(out, criterios, zona=zona)
        assert r["zona"] is None and r["factores"] == [] and r["celdas"] is None


def test_el_resumen_sin_panorama_no_nombra_celdas(out, criterios):
    """Sin data/ml no hay celdas que concretar, pero la parte de zona sigue entera."""
    r = build_summary(out, criterios, panorama=None, zona=out.index[0])
    assert r["celdas"] is None and r["factores"]


def test_el_resumen_distingue_sin_panorama_de_zona_sin_celdas_con_confianza(out, criterios):
    """Code-review: `celdas is None` mezclaba dos cosas distintas. None = no hay datos por celda que mirar;
    vacío = esta zona no tiene ninguna celda con confianza media o alta. Afirmar lo segundo cuando pasa lo primero
    sería inventarse algo sobre los datos."""
    import pandas as pd

    from src.ml import business_profiles as bp
    from src.ml import panorama_view as pv
    from streamlit_app.dashboards import panorama_section as ps

    zona = out.index[0]
    assert build_summary(out, criterios, panorama=None, zona=zona)["celdas"] is None

    ROOT = Path(__file__).resolve().parents[1]
    guardado, counts, _ = ps.load_data(ROOT / "data" / "ml")
    vista = pv.compute_view(counts, bp.get_default_profile("food_drink"), guardado, "food_drink")
    pano = ps.Panorama(vista=vista, perfil=bp.get_default_profile("food_drink"), marcadas=[])
    con_celdas = build_summary(out, criterios, panorama=pano, zona=zona)["celdas"]
    assert con_celdas is not None and not con_celdas.empty

    # una zona cuyas celdas son todas de confianza baja: tabla vacía, no None
    sin_confianza = vista.copy()
    sin_confianza["confianza_nivel"] = "baja"
    flojo = ps.Panorama(vista=sin_confianza, perfil=bp.get_default_profile("food_drink"), marcadas=[])
    vacias = build_summary(out, criterios, panorama=flojo, zona=zona)["celdas"]
    assert vacias is not None and vacias.empty and isinstance(vacias, pd.DataFrame)


def test_con_puntaje_cero_no_se_afirma_una_parte_del_total(out, criterios):
    """QA de Codex: una zona que queda la última en TODOS los criterios saca exactamente 0, y entonces dividir entre el
    puntaje para sacar el «% del total» no tiene sentido. `parte` queda en None y la pantalla lo dice con palabras."""
    import pandas as pd
    from streamlit.testing.v1 import AppTest

    uno = [POR_CLAVE["demanda"]]
    cero = score_zones(
        pd.DataFrame({"demanda": [10.0, 5.0]}, index=pd.Index(["Sliema", "Gzira"], name="zone_name")),
        {"demanda": 1.0},
    )
    assert cero.loc["Gzira", "score"] == 0.0  # la peor en el único criterio
    r = build_summary(cero, uno, zona="Gzira")
    assert r["puntaje"] == 0.0
    assert all(f["parte"] is None for f in r["factores"])
    assert all(f["aporte"] == 0.0 for f in r["factores"])

    codigo = """
import sys
sys.path.insert(0, {raiz!r})
import pandas as pd
from src import location_scoring as ls
from streamlit_app.dashboards import recommendation_dashboard as rd

out = ls.score_zones(
    pd.DataFrame({{"demanda": [10.0, 5.0]}}, index=pd.Index(["Sliema", "Gzira"], name="zone_name")),
    {{"demanda": 1.0}},
)
rd.render_summary(out, [ls.POR_CLAVE["demanda"]], None, "Gzira")
"""
    at = AppTest.from_string(codigo.format(raiz=str(Path(__file__).resolve().parents[1])), default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    md = " ".join(m.value for m in at.markdown)
    assert "Ningún factor suma a ese puntaje" in md
    assert "0%" not in md and "0 %" not in md  # no se inventa un porcentaje


# ---- aportes neutrales -------------------------------------------------------------------------------------------
def test_la_mascara_de_neutrales_marca_solo_los_aportes_sin_dato(out, criterios):
    """Marsaskala no tiene demografía: su aporte de población es 0,5 × peso y parece mérito. La máscara lo marca, y solo
    ese: tiene la misma forma que la tabla de aportes y deja en False Zona, Puntaje y lo que sí se midió."""
    tabla = build_contributions_table(out, criterios)
    mascara = build_neutral_mask(out, criterios)
    assert mascara.shape == tabla.shape and list(mascara.columns) == list(tabla.columns)
    fila = int(tabla.index[tabla["Zona"] == "Marsaskala"][0])
    assert mascara.loc[fila, cabecera_aporte(out, POR_CLAVE["demanda"])]  # cambiado: la cabecera lleva el peso
    # exactamente los huecos de los datos crudos: las zonas sin rutas guardadas también quedan neutrales en accesibilidad
    huecos = sum(int(out[c.columna].isna().sum()) for c in criterios)
    assert mascara.to_numpy().sum() == huecos > 1
    assert not mascara[["Zona", "Puntaje"]].to_numpy().any()
    assert not mascara[
        cabecera_aporte(out, POR_CLAVE["competencia"])
    ].any()  # competencia sin POIs es un 0 medido, no un hueco


def test_la_tabla_de_aportes_enseña_el_neutral_con_texto_y_color(out, criterios):
    """Solo el color no basta (no lo ve todo el mundo): la celda neutral lleva además «(neutral)», y las medidas no."""
    tabla = build_contributions_table(out, criterios)
    html = style_contributions(tabla, build_neutral_mask(out, criterios)).to_html()
    assert html.count("(neutral)") == int(build_neutral_mask(out, criterios).to_numpy().sum()) > 1
    assert "background-color: rgba(128, 128, 128, 0.18)" in html and "opacity: 0.6" in html


def test_el_estilo_neutral_no_lleva_ningun_color_fijo_que_presuponga_un_tema(out, criterios):
    """Regresión de la revisión en el navegador: el neutral llevaba `#f0f0f0` de fondo, que sobre el tema oscuro
    (`rgb(14, 17, 23)`) sale como un recuadro blanco brillante. No hay config.toml, así que el tema lo decide el sistema
    de quien abre la app: el estilo no puede llevar ningún color absoluto (hex, rgb sin transparencia ni nombre), solo un
    velo semitransparente y `opacity`. Los tests de AppTest no ven el color, por eso se vigila aquí."""
    import re

    tabla = build_contributions_table(out, criterios)
    css = style_contributions(tabla, build_neutral_mask(out, criterios)).to_html()
    estilo = ESTILO_NEUTRAL
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", estilo)  # ningún hex
    assert not re.search(r"\brgb\(", estilo)  # ni rgb opaco
    assert not re.search(r"(?<![-\w])color\s*:", estilo)  # ni color de texto fijo
    for rgba in re.findall(r"rgba\([^)]*\)", estilo):
        assert float(rgba.strip("rgba()").split(",")[-1]) < 1  # todo color debe ser translúcido
    assert not re.search(r"#[0-9a-fA-F]{6}\b", css)  # y el HTML de la tabla tampoco los trae


def test_la_cabecera_del_aporte_lleva_el_peso_que_trae_la_columna_y_no_uno_recalculado(out, criterios):
    """Hallazgo 2 del code-review: `peso_<clave>` no lo leía nadie. La cabecera «Etiqueta (peso 0.30)» deja ver
    «peso × normalizado = aporte» sin columna extra, y el peso sale de `peso_<clave>`: si esa columna dice otra cosa, la
    cabecera la sigue (un recálculo desde los pesos por defecto no lo haría)."""
    manipulado = out.copy()
    manipulado["peso_demanda"] = 0.77  # un valor que ningún recálculo produciría
    tabla = build_contributions_table(manipulado, criterios)
    assert f"{POR_CLAVE['demanda'].etiqueta} (peso 0.77)" in tabla.columns
    for c in criterios:
        assert cabecera_aporte(out, c) == f"{c.etiqueta} (peso {out[f'peso_{c.clave}'].iloc[0]:.2f})"
    assert "," not in "".join(cabecera_aporte(out, c).split("(peso")[1] for c in criterios)  # punto decimal


def test_la_mascara_se_alinea_con_la_tabla_por_zona_aunque_cambie_el_orden(out, criterios):
    """Hallazgo 3 del code-review: la máscara reconstruía la tabla y la alineación fila a fila era una coincidencia.
    Ahora recibe la tabla y alinea por nombre de zona: con la tabla reordenada, cada celda marcada sigue siendo la de la
    zona que su fila nombra. Con la alineación posicional antigua este test falla."""
    tabla = build_contributions_table(out, criterios)
    invertida = tabla.iloc[::-1].reset_index(drop=True)
    mascara = build_neutral_mask(out, criterios, invertida)
    assert list(mascara.columns) == list(invertida.columns) and len(mascara) == len(invertida)
    for c in criterios:
        cab = cabecera_aporte(out, c)
        esperado = [bool(out.loc[z, c.columna] != out.loc[z, c.columna]) for z in invertida["Zona"]]  # NaN != NaN
        assert list(mascara[cab]) == esperado
    assert build_neutral_mask(out, criterios).equals(build_neutral_mask(out, criterios, tabla))
    # y el estilo, con las cabeceras nuevas, sigue marcando las celdas neutrales (si la máscara indexara por la etiqueta
    # pelada, las columnas no casarían y no saldría ninguna marca)
    html = style_contributions(tabla, build_neutral_mask(out, criterios, tabla)).to_html()
    assert html.count("(neutral)") == int(build_neutral_mask(out, criterios, tabla).to_numpy().sum()) > 1


def test_la_pantalla_del_desglose_pinta_la_cabecera_con_peso_y_marca_la_celda_neutral():
    """De punta a punta: la tabla que llega a la pantalla trae el peso en la cabecera y la celda neutral sigue marcada
    (la máscara indexa por la misma cabecera, no por la etiqueta pelada)."""
    from streamlit.testing.v1 import AppTest

    codigo = """
import sys
sys.path.insert(0, {raiz!r})
import pandas as pd
from src import location_scoring as ls
from streamlit_app.dashboards import recommendation_dashboard as rd

out = ls.score_zones(
    pd.DataFrame({{"demanda": [10.0, None, 5.0]}}, index=pd.Index(["A", "B", "C"], name="zone_name")),
    {{"demanda": 1.0}},
)
rd.render_contributions(out, [ls.POR_CLAVE["demanda"]])
"""
    at = AppTest.from_string(codigo.format(raiz=str(Path(__file__).resolve().parents[1])), default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    df = at.dataframe[0].value
    assert any("(peso 1.00)" in c for c in df.columns)


def test_el_desglose_se_pinta_abierto_y_explica_la_marca():
    """Regresión de la petición del asesor: el desglose salía plegado y había que saber que existía. Ahora sale
    abierto, y el pie dice qué significa el gris."""
    from streamlit.testing.v1 import AppTest

    codigo = """
import sys
sys.path.insert(0, {raiz!r})
import pandas as pd
from src import location_scoring as ls
from streamlit_app.dashboards import recommendation_dashboard as rd

out = ls.score_zones(
    pd.DataFrame({{"demanda": [10.0, None, 5.0]}}, index=pd.Index(["A", "B", "C"], name="zone_name")),
    {{"demanda": 1.0}},
)
rd.render_contributions(out, [ls.POR_CLAVE["demanda"]])
"""
    at = AppTest.from_string(codigo.format(raiz=str(Path(__file__).resolve().parents[1])), default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.expander[0].proto.expanded is True
    assert "(neutral)" in " ".join(c.value for c in at.caption)


# ---- comparación contra la zona rival ----------------------------------------------------------------------------
def test_la_comparacion_de_la_ganadora_elige_a_la_segunda_como_rival(out, criterios):
    """Si la zona elegida gana, su rival es la segunda del ranking; la diferencia total es positiva y es la resta de los
    puntajes, y por criterio las diferencias suman esa misma diferencia."""
    c = build_comparison(out, criterios, out.index[0])
    assert c["zona"] == out.index[0] and c["rival"] == out.index[1]
    assert c["diferencia"] == pytest.approx(out["score"].iloc[0] - out["score"].iloc[1])
    assert c["diferencia"] >= 0
    assert sum(f["diferencia"] for f in c["criterios"]) == pytest.approx(c["diferencia"])
    difs = [f["diferencia"] for f in c["criterios"]]
    assert difs == sorted(difs, reverse=True)


def test_la_comparacion_de_una_zona_que_no_gano_toma_a_la_ganadora_como_rival(out, criterios):
    """Caso que la pantalla permite (render_summary contempla posicion != 1): si la elegida NO es la primera, el rival es
    la ganadora, no la segunda, y la diferencia sale negativa. Con rival = «la siguiente» se compararía contra quien va
    detrás y se diría que gana a quien en realidad pierde."""
    zona = out.index[3]
    c = build_comparison(out, criterios, zona)
    assert c["rival"] == out.index[0]
    assert c["diferencia"] < 0
    assert c["diferencia"] == pytest.approx(out.loc[zona, "score"] - out.iloc[0]["score"])
    assert sum(f["diferencia"] for f in c["criterios"]) == pytest.approx(c["diferencia"])


def test_la_comparacion_de_la_segunda_toma_a_la_ganadora(out, criterios):
    """El rival es «la mejor que no sea la elegida»: para la segunda, la primera (no ella misma, ni la tercera)."""
    assert build_comparison(out, criterios, out.index[1])["rival"] == out.index[0]


def test_la_comparacion_sin_rival_devuelve_none_y_no_falla(out, criterios):
    """Con una sola zona (filtro) no hay con quién comparar: None, y la pantalla no pinta nada. Una zona desconocida o
    ninguna tampoco revientan."""
    sola = out.iloc[:1]
    assert build_comparison(sola, criterios, sola.index[0]) is None
    assert build_comparison(out, criterios, "Atlantis") is None
    assert build_comparison(out, criterios, None) is None


def test_la_pantalla_con_una_sola_zona_no_pinta_comparacion():
    """Con una sola zona `render_summary` sigue funcionando y no enseña ninguna frase ni gráfico de comparación."""
    from streamlit.testing.v1 import AppTest

    codigo = """
import sys
sys.path.insert(0, {raiz!r})
import pandas as pd
from src import location_scoring as ls
from streamlit_app.dashboards import recommendation_dashboard as rd

out = ls.score_zones(pd.DataFrame({{"demanda": [10.0]}}, index=pd.Index(["Sliema"], name="zone_name")), {{"demanda": 1.0}})
rd.render_summary(out, [ls.POR_CLAVE["demanda"]], None, "Sliema")
"""
    at = AppTest.from_string(codigo.format(raiz=str(Path(__file__).resolve().parents[1])), default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    md = " ".join(m.value for m in at.markdown)
    assert "la única zona que comparas" in md
    assert "gana a" not in md and "va por detrás" not in md
    assert len(at.get("plotly_chart")) == 0


def test_la_frase_de_la_ganadora_dice_que_gana_y_en_que(out, criterios):
    """La ganadora «gana a» su rival por la diferencia, nombra donde le saca ventaja y, si pierde en algo, lo dice."""
    c = build_comparison(out, criterios, out.index[0])
    frase = frase_comparacion(c)
    assert f"**{out.index[0]}** gana a **{out.index[1]}** por {c['diferencia']:.3f}" in frase
    mejor = c["criterios"][0]
    assert "le saca ventaja sobre todo en" in frase and f"**{mejor['etiqueta']}**" in frase
    assert "va por detrás" not in frase


def test_la_frase_no_corona_a_una_zona_que_va_por_detras(out, criterios):
    """La cautela de render_summary (:346) llevada a la comparación: si la elegida va por detrás del rival, la frase lo
    dice en ese sentido («va por detrás de»), con la diferencia en positivo, y no afirma que gane."""
    zona = out.index[3]
    c = build_comparison(out, criterios, zona)
    frase = frase_comparacion(c)
    assert f"**{zona}** va por detrás de **{out.index[0]}** por {-c['diferencia']:.3f}" in frase
    assert "gana a" not in frase
    assert "pierde sobre todo en" in frase


def test_la_frase_distingue_ventajas_de_perdidas_con_su_signo():
    """Con diferencias a favor y en contra, la frase nombra cada una con su signo (+/−) y en su sitio."""
    import pandas as pd

    from src import location_scoring as ls

    out = ls.score_zones(
        pd.DataFrame(
            {"demanda": [10.0, 5.0, 0.0], "competencia": [9.0, 1.0, 5.0], "tiempo_viaje_prom": [10.0, 10.0, 10.0]},
            index=pd.Index(["Alfa", "Beta", "Gamma"], name="zone_name"),
        ),
        {"demanda": 0.7, "competencia": 0.3},
    )
    criterios = [ls.POR_CLAVE["demanda"], ls.POR_CLAVE["competencia"]]
    assert out.index[0] == "Alfa"  # 0,35 de ventaja en demanda contra 0,3 en contra en competencia
    frase = frase_comparacion(build_comparison(out, criterios, "Alfa"))
    assert "gana a **Beta**" in frase
    assert "**Población** (+" in frase and "**Baja competencia** (−" in frase
    assert "pierde en" in frase


def test_la_frase_avisa_cuando_la_diferencia_sale_de_un_aporte_neutral(out, criterios):
    """Marsaskala no tiene población: si una diferencia nombrada sale de ese aporte neutral, la frase no la vende como
    mérito medido."""
    c = build_comparison(out, criterios, "Marsaskala")
    poblacion = next(f for f in c["criterios"] if f["clave"] == "demanda")
    assert poblacion["neutral_zona"] and not poblacion["neutral_rival"]
    for f in c["criterios"]:
        f["diferencia"] = 0.0 if f["clave"] != "demanda" else -0.05
    c["diferencia"] = -0.05
    assert "con aporte neutral" in frase_comparacion(c)


def _pie_de_comparacion(valores_tiempo, valores_demanda=(10.0, 5.0, 0.0)):
    from streamlit.testing.v1 import AppTest

    codigo = """
import sys
sys.path.insert(0, {raiz!r})
import pandas as pd
from src import location_scoring as ls
from streamlit_app.dashboards import recommendation_dashboard as rd

nan = float("nan")
out = ls.score_zones(
    pd.DataFrame(
        {{"demanda": {demanda!r}, "tiempo_viaje_prom": {tiempos!r}}},
        index=pd.Index(["Alfa", "Beta", "Gamma"], name="zone_name"),
    ),
    {{"demanda": 0.5, "accesibilidad": 0.5}},
)
rd.render_comparison(out, [ls.POR_CLAVE["demanda"], ls.POR_CLAVE["accesibilidad"]], "Alfa")
"""
    raiz = str(Path(__file__).resolve().parents[1])
    at = AppTest.from_string(
        codigo.format(raiz=raiz, tiempos=valores_tiempo, demanda=list(valores_demanda)), default_timeout=60
    )
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return " ".join(c.value for c in at.caption)


def test_el_pie_distingue_que_falte_el_dato_en_una_zona_o_en_las_dos():
    """Hallazgo 1 del code-review: el pie decía «una de las dos zonas no tiene dato» también cuando faltaba en las DOS
    (dos zonas con tiempo de viaje NaN). Ese caso es más fuerte: la diferencia de ese factor es cero y no distingue
    nada. Con el texto antiguo la afirmación «una de las dos» salía igual en ambos casos."""
    una = _pie_de_comparacion([10.0, float("nan"), 20.0])
    assert "una de las dos zonas no tiene dato" in una and "ninguna de las dos" not in una

    ninguna = _pie_de_comparacion([float("nan"), float("nan"), 10.0])
    assert "ninguna de las dos zonas tiene dato" in ninguna
    assert "no distingue nada" in ninguna
    assert "una de las dos zonas no tiene dato" not in ninguna


def test_el_pie_con_los_dos_casos_a_la_vez_lleva_el_prefijo_una_sola_vez():
    """Regresión de la revisión: con un factor sin dato en UNA zona (demanda de Beta, el rival) y otro sin dato en LAS DOS
    (accesibilidad de Alfa y Beta), el pie repetía «⚠️ Rayado = aporte neutral:». Ahora es un solo aviso con el prefijo
    una vez y las dos cláusulas, sin perder que en el segundo caso la diferencia es cero y no distingue nada."""
    nan = float("nan")
    pie = _pie_de_comparacion([nan, nan, 10.0], [10.0, nan, 0.0])
    assert pie.count("Rayado = aporte neutral") == 1 and pie.count("⚠️") == 1
    assert "una de las dos zonas no tiene dato" in pie
    assert "ninguna de las dos zonas tiene dato" in pie
    assert "no distingue nada entre ellas" in pie


def test_el_grafico_son_dos_barras_apiladas_con_un_tramo_por_criterio(out, criterios):
    """Una barra por zona (elegida y rival), un trazo por criterio, apiladas: cada barra suma el puntaje de su zona, que
    es lo que permite ver los dos totales y de dónde sale la diferencia a la vez."""
    c = build_comparison(out, criterios, out.index[3])
    fig = build_comparison_chart(c, criterios)
    assert fig.layout.barmode == "stack"
    assert len(fig.data) == len(criterios)
    assert all(list(t.x) == [c["zona"], c["rival"]] for t in fig.data)
    assert sum(t.y[0] for t in fig.data) == pytest.approx(c["puntaje_zona"])
    assert sum(t.y[1] for t in fig.data) == pytest.approx(c["puntaje_rival"])


def test_el_grafico_raya_el_aporte_neutral(out, criterios):
    """Un aporte sin dato aporta al total sin ser mérito: va rayado en la barra de su zona y liso en las demás."""
    c = build_comparison(out, criterios, "Marsaskala")
    fig = build_comparison_chart(c, criterios)
    poblacion = next(t for t in fig.data if t.name == "Población")
    assert list(poblacion.marker.pattern.shape) == ["/", ""]
    competencia = next(t for t in fig.data if t.name == "Baja competencia")
    assert list(competencia.marker.pattern.shape) == ["", ""]


# ---- sensibilidad de los pesos -----------------------------------------------------------------------------------
def _sensibilidad(pesos, datos=None):
    import pandas as pd

    from src import location_scoring as ls

    f = pd.DataFrame(
        datos or {"demanda": [100.0, 0.0], "competencia": [9.0, 1.0]}, index=pd.Index(["P", "Q"], name="zone_name")
    )
    out = ls.score_zones(f, pesos)
    return out, ls.criterios_disponibles(f)


def _criterio(clave, etiqueta, peso, desde=None, hasta=None, antes=None, despues=None, margen=None, sentido=None):
    """Un criterio ya calculado, a mano, con el mismo esquema que devuelve `sensibilidad_de_pesos`."""
    decide = antes is not None or despues is not None
    return {
        "clave": clave,
        "etiqueta": etiqueta,
        "peso": peso,
        "estado": "calculada",
        "desde": 0.0 if desde is None else desde,
        "hasta": 1.0 if hasta is None else hasta,
        "decide": decide,
        "gana_antes": antes,
        "gana_despues": despues,
        "margen": margen,
        "sentido": sentido,
    }


def _sens(criterios, mas_fragil):
    return {"zona": "Birkirkara", "estado": "ok", "criterios": criterios, "mas_fragil": mas_fragil}


def test_la_frase_con_dos_fronteras_da_rango_peso_de_hoy_rivales_y_margen():
    """Con frontera a los dos lados la frase da el rango, el peso de hoy, quién gana por debajo y por encima y el margen
    como número, sin adjetivo: sin umbral calibrado, el adjetivo afirmaría más de lo que se sabe."""
    from streamlit_app.dashboards import recommendation_dashboard as rd

    competencia = _criterio("competencia", "Competencia", 0.30, 0.14, 0.77, "Sliema", "Marsaskala", 0.16, "bajar")
    otro = _criterio("demanda", "Demanda", 0.4, 0.0, 0.9, None, "Gzira", 0.5, "subir")
    tercero = _criterio("transporte", "Transporte", 0.3, 0.0, 0.95, None, "Gzira", 0.65, "subir")
    frase = rd.frase_sensibilidad(_sens([competencia, otro, tercero], "competencia"))
    assert frase == (
        "**Birkirkara** gana mientras el peso de **competencia** esté entre 0.14 y 0.77 (hoy 0.30): por debajo gana "
        "**Sliema**, por encima gana **Marsaskala**. Es el factor más decisivo — el cambio más pequeño que da la "
        "vuelta a la recomendación es bajar ese peso 0.16."
    )
    assert "ajustada" not in frase.lower() and "aguanta" not in frase.lower()


def test_la_frase_con_frontera_solo_por_abajo_no_inventa_un_tope_superior():
    """Si `gana_despues` es None el rango llega a 1 por ese lado: decir «entre 0.14 y 1.00» sería presentar el borde del
    rango como si fuera una frontera. Se dice «no baje de» y solo el rival de abajo."""
    from streamlit_app.dashboards import recommendation_dashboard as rd

    c = _criterio("competencia", "Competencia", 0.30, desde=0.14, antes="Sliema", margen=0.16, sentido="bajar")
    d = _criterio("demanda", "Demanda", 0.4)
    frase = rd.frase_sensibilidad(_sens([c, d], "competencia"))
    assert "no baje de 0.14 (hoy 0.30): por debajo gana **Sliema**." in frase
    assert "entre" not in frase and "1.00" not in frase and "por encima" not in frase
    assert "bajar ese peso 0.16" in frase


def test_la_frase_con_frontera_solo_por_arriba_no_inventa_un_suelo():
    """Simétrico del anterior: si `gana_antes` es None se dice «no pase de» y el margen es de subir."""
    from streamlit_app.dashboards import recommendation_dashboard as rd

    c = _criterio("k", "K", 0.20, hasta=0.51, despues="Gzira", margen=0.31, sentido="subir")
    d = _criterio("demanda", "Demanda", 0.4)
    frase = rd.frase_sensibilidad(_sens([c, d], "k"))
    assert "no pase de 0.51 (hoy 0.20): por encima gana **Gzira**." in frase
    assert "entre" not in frase and "0.00" not in frase and "por debajo" not in frase
    assert "subir ese peso 0.31" in frase


def test_la_frase_dice_el_factor_mas_decisivo_solo_si_hay_mas_de_dos_criterios_calculados():
    """Con dos criterios hay un solo grado de libertad: los rangos son espejo y los dos márgenes son el mismo número, así
    que coronar a uno lo decidiría el ruido de coma flotante (regresión de code-review). Con uno tampoco hay con quién
    comparar. Sin la coletilla la frase sigue siendo cierta y conserva el margen."""
    from streamlit_app.dashboards import recommendation_dashboard as rd

    c = _criterio("k", "K", 0.20, hasta=0.51, despues="Gzira", margen=0.31, sentido="subir")
    solo = {"clave": "otro", "etiqueta": "Otro", "peso": 0.8, "estado": "peso_total"}
    frase = rd.frase_sensibilidad(_sens([c, solo], "k"))
    assert "más decisivo" not in frase
    assert "El cambio más pequeño que da la vuelta a la recomendación es subir ese peso 0.31." in frase
    dos = rd.frase_sensibilidad(_sens([c, _criterio("demanda", "Demanda", 0.8, 0.49, antes="Gzira", margen=0.31)], "k"))
    assert "más decisivo" not in dos


def test_extremo_y_peso_de_hoy_que_colapsan_a_dos_decimales_se_distinguen_con_tres():
    """Regresión del caso de Salud en pantalla: peso 0,355 y frontera 0,345 se imprimían los dos «0.35», y la frase decía
    «no baje de 0.35 (hoy 0.35)… bajar ese peso 0.01», que se desmiente sola. Ahora salen con 3 decimales, y también en
    la forma de dos fronteras y en la de solo por arriba."""
    from streamlit_app.dashboards import recommendation_dashboard as rd

    # Valores escogidos lejos del medio céntimo para que el redondeo a dos decimales sea inequívoco: todos dan «0.35».
    baja = _criterio("p", "Población", 0.352, desde=0.348, antes="Sliema", margen=0.004, sentido="bajar")
    otros = [_criterio("a", "A", 0.2), _criterio("b", "B", 0.2)]
    frase = rd.frase_sensibilidad(_sens([baja, *otros], "p"))
    assert "no baje de 0.348 (hoy 0.352)" in frase and "bajar ese peso menos de 0.01" in frase

    dos = _criterio("p", "Población", 0.352, 0.348, 0.354, "Sliema", "Gzira", 0.002, "subir")
    frase = rd.frase_sensibilidad(_sens([dos, *otros], "p"))
    assert "entre 0.348 y 0.354 (hoy 0.352)" in frase

    sube = _criterio("p", "Población", 0.352, hasta=0.354, despues="Gzira", margen=0.002, sentido="subir")
    frase = rd.frase_sensibilidad(_sens([sube, *otros], "p"))
    assert "no pase de 0.354 (hoy 0.352)" in frase


def test_el_caso_normal_sigue_con_dos_decimales():
    """La precisión extra es solo para cuando dos números colapsan: con extremo y peso distintos a dos decimales, la
    frase no se va a tres decimales sin necesidad."""
    from streamlit_app.dashboards import recommendation_dashboard as rd

    c = _criterio("p", "Población", 0.30, 0.14, 0.77, "Sliema", "Gzira", 0.16, "bajar")
    frase = rd.frase_sensibilidad(_sens([c, _criterio("a", "A", 0.2), _criterio("b", "B", 0.2)], "p"))
    assert "entre 0.14 y 0.77 (hoy 0.30)" in frase


def test_un_margen_que_se_redondea_a_cero_se_dice_menos_de_una_centesima():
    """Regresión de code-review: con un margen real de ~0,003 la frase decía «subir ese peso 0.00», que se lee como «no
    hay nada que mover», justo lo contrario del caso más frágil. Se prueba con datos reales (tres zonas casi empatadas).
    """
    import pandas as pd

    from src import location_scoring as ls
    from streamlit_app.dashboards import recommendation_dashboard as rd

    f = pd.DataFrame(
        {"demanda": [100.0, 99.0, 0.0], "competencia": [9.0, 8.8785, 1.0]},
        index=pd.Index(["A", "B", "C"], name="zone_name"),
    )
    out = ls.score_zones(f, {"demanda": 0.6, "competencia": 0.4})
    sens = ls.sensibilidad_de_pesos(out, ls.criterios_disponibles(f), out.index[0])
    assert min(r["margen"] for r in sens["criterios"] if r["decide"]) < 0.005
    frase = rd.frase_sensibilidad(sens)
    assert "menos de 0.01" in frase and "ese peso 0.00" not in frase


def test_la_tabla_no_afirma_un_resultado_para_un_factor_no_calculable():
    """Regresión de code-review: el `fillna` de «la ganadora no cambia» alcanzaba a las filas de peso 1, que decían «no
    calculable» y, al lado, un resultado que nunca se calculó. Ahí va «—»; solo el factor calculado que no decide dice
    que la ganadora no cambia."""
    from streamlit_app.dashboards import recommendation_dashboard as rd

    sens = _sens(
        [
            _criterio("a", "A", 0.5, desde=0.2, antes="X", margen=0.3, sentido="bajar"),
            _criterio("b", "B", 0.3),
            {"clave": "c", "etiqueta": "C", "peso": 1.0, "estado": "peso_total"},
        ],
        "a",
    )
    tabla = rd.build_sensitivity_table(sens).set_index("Factor")["Fuera del rango"]
    assert tabla["B"] == "la ganadora no cambia" and tabla["C"] == "—" and tabla["A"].startswith("por debajo de 0.20")


def test_la_frase_dice_aparte_los_factores_que_no_deciden_nada():
    """Que ningún peso de un factor cambie la ganadora es un hallazgo, no una ausencia: va en una oración propia al final,
    en singular y en plural, y no sustituye a la frase principal del factor frágil."""
    from streamlit_app.dashboards import recommendation_dashboard as rd

    c = _criterio("competencia", "Competencia", 0.30, desde=0.14, antes="Sliema", margen=0.16, sentido="bajar")
    uno = _criterio("shopping", "Shopping", 0.2)
    dos = _criterio("diversidad", "Diversidad", 0.1)
    singular = rd.frase_sensibilidad(_sens([c, uno], "competencia"))
    assert singular.startswith("**Birkirkara** gana mientras el peso de **competencia**")
    assert singular.endswith(
        "Ningún peso de **shopping** cambia la ganadora: muévelo de 0 a 1 y **Birkirkara** sigue arriba."
    )
    plural = rd.frase_sensibilidad(_sens([c, uno, dos], "competencia"))
    assert plural.endswith(
        "Ningún peso de **shopping** ni de **diversidad** cambia la ganadora: muévelos de 0 a 1 y **Birkirkara** sigue "
        "arriba."
    )


def test_la_frase_con_una_zona_real_es_la_del_factor_frágil_y_lleva_el_numero():
    """De punta a punta con `sensibilidad_de_pesos` real (P = t, Q = 1 − t): el margen es 0,10 y sale como número. Es el
    caso que antes se llamaba «ajustada»; ahora la frase no lo califica."""
    from streamlit_app.dashboards import recommendation_dashboard as rd

    out, cs = _sensibilidad({"demanda": 0.6, "competencia": 0.4})
    frase = rd.frase_sensibilidad(rd.sensibilidad_de_pesos(out, cs, "P"))
    assert "**Q**" in frase and "0.50" in frase and "0.10" in frase


def test_la_frase_de_ninguna_frontera_no_la_presenta_como_un_rango_cualquiera():
    """Si la ganadora no cambia con ningún peso, la frase lo dice con esas palabras («ningún factor, él solo») sin
    adjetivo y no «entre 0.00 y 1.00»: es lo más valioso que puede decir la pantalla y no debe confundirse con un rango.
    Tampoco repite la oración de «ningún peso de…», que diría lo mismo dos veces."""
    from streamlit_app.dashboards import recommendation_dashboard as rd

    out, cs = _sensibilidad(
        {"demanda": 0.5, "competencia": 0.5}, {"demanda": [300.0, 100.0], "competencia": [1.0, 9.0]}
    )
    frase = rd.frase_sensibilidad(rd.sensibilidad_de_pesos(out, cs, out.index[0]))
    assert frase.startswith("Ningún factor, él solo, cambia la ganadora: **")
    assert "cualquiera de los 2 factores, de 0 a 1, moviendo uno cada vez." in frase
    assert "entre" not in frase and "aguanta" not in frase and "Ningún peso" not in frase


def test_la_frase_con_un_solo_criterio_dice_que_no_hay_sensibilidad():
    """Un solo factor puntuado: se dice que no hay nada que medir en vez de inventar un rango."""
    from streamlit_app.dashboards import recommendation_dashboard as rd

    out, cs = _sensibilidad({"demanda": 1.0})
    frase = rd.frase_sensibilidad(rd.sensibilidad_de_pesos(out, cs, out.index[0]))
    assert "no hay sensibilidad" in frase


def test_la_tabla_de_sensibilidad_dice_quien_gana_fuera_del_rango():
    """Una fila por factor con el rango y quién gana por debajo/encima; es el entregable «quién gana fuera de ese rango»."""
    from streamlit_app.dashboards import recommendation_dashboard as rd

    out, cs = _sensibilidad({"demanda": 0.6, "competencia": 0.4})
    tabla = rd.build_sensitivity_table(rd.sensibilidad_de_pesos(out, cs, "P"))
    fila = tabla[tabla["Factor"] == "Población"].iloc[0]
    assert "0.50" in fila["Gana en el rango"] and "por debajo de 0.50: Q" in fila["Fuera del rango"]


def test_la_pantalla_pinta_el_veredicto_fuera_del_expander_y_no_promete_validacion():
    """De punta a punta con AppTest: la frase de veredicto es un markdown de la pantalla (no vive dentro del expander
    plegado) y el pie dice que mide el orden, no que la recomendación sea correcta. Con una sola zona no se pinta nada.
    """
    from streamlit.testing.v1 import AppTest

    codigo = """
import sys
sys.path.insert(0, {raiz!r})
import pandas as pd
from src import location_scoring as ls
from streamlit_app.dashboards import recommendation_dashboard as rd

f = pd.DataFrame({{"demanda": [100.0, 0.0], "competencia": [9.0, 1.0]}}, index=pd.Index(["P", "Q"], name="zone_name"))
out = ls.score_zones(f, {{"demanda": 0.6, "competencia": 0.4}})
cs = ls.criterios_disponibles(f)
rd.render_sensitivity(out, cs, "P")
rd.render_sensitivity(out.iloc[:1], cs, "P")
"""
    at = AppTest.from_string(codigo.format(raiz=str(Path(__file__).resolve().parents[1])), default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    fuera = [m.value for m in at.markdown]
    assert sum("gana mientras el peso de" in m for m in fuera) == 1  # solo la llamada con dos zonas pinta
    pie = " ".join(c.value for c in at.caption)
    assert "No dice si la recomendación es correcta" in pie and "no hay datos de resultados" in pie
    assert "no hay un umbral calibrado" in pie.replace("*", "") and "Ajustada" not in pie
    assert len(at.expander) == 1 and at.expander[0].proto.expanded is False
    assert at.expander[0].label == "Ver el rango de peso de cada factor"
