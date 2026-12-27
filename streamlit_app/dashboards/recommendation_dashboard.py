"""Dashboard de recomendación de ubicación: ¿dónde conviene abrir un negocio?

Interfaz para el sistema de apoyo a la decisión de src/location_scoring.py —
ver ahí el porqué del método (MCDA, no machine learning) y el detalle de
cada dimensión.
"""

import logging
import sys
from pathlib import Path
from typing import Optional

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT_DIR))

from src import coste_zona as cz
from src.database import RouteDatabase
from src.location_scoring import (
    CRITERIOS,
    build_zone_features,
    criterios_disponibles,
    filter_zones,
    pesos_por_defecto,
    score_zones,
    sensibilidad_de_pesos,
    unir_coste,
)
from src.locations import LOCATIONS
from src.ml import panorama_view as pv
from src.ml.business_profiles import DEFAULT_PROFILES
from src.ml.text_hibrido import CATEGORIAS, FUENTE_MODELO, Interpretacion, cargar_modelo_adoptado, interpretar
from src.sectores import SECTORES, nombre_sector, sector_de
from streamlit_app.dashboards import panorama_section as ps
from streamlit_app.dashboards.maps_dashboard import POI_CATEGORY_STYLE
from streamlit_app.dashboards.panorama_section import render_panorama_section

logger = logging.getLogger(__name__)

_CACHE_TTL = 60
# Solo para poder enseñar los controles ANTES de que haya un negocio escrito. Qué criterios hay depende de la
# categoría: `business`, `hospital` y `leisure` no tienen ningún proveedor con datos, así que para ellas no se ofrecen
# «proveedores» ni «diversidad». En cuanto se interpreta el texto, los controles se rehacen con los de esa categoría.
CATEGORIA_INICIAL = "food_drink"


@st.cache_resource
def get_database():
    DB_PATH = ROOT_DIR / "data" / "mobility.db"
    CSV_PATH = ROOT_DIR / "data" / "raw" / "route_weather_data.csv"
    return RouteDatabase(CSV_PATH, DB_PATH)


@st.cache_resource
def get_text_model():
    """El clasificador de texto, si su manifiesto lo da por adoptado y el hash cuadra; si no, None y la pantalla usa
    solo las palabras clave.

    Hoy devuelve None a propósito: el reentrenamiento a 11 clases de la fase 4 no pasó la regla preregistrada por 0,3
    puntos de respuestas equivocadas, así que el manifiesto dice `adoptado: false` (ver §3.L3 del diseño)."""
    return cargar_modelo_adoptado()


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _medianas_por_zona(categoria: str):
    """Las lentes del panorama agregadas por zona, con el perfil POR DEFECTO de la categoría.

    El perfil por defecto es a propósito: el puntaje por zona se calcula ARRIBA, antes de que el usuario toque los
    controles del panorama, que están más abajo. Atarlos crearía un círculo —el perfil cambiaría el puntaje, el puntaje
    elige la zona, la zona filtra el panorama—. La pantalla lo dice. Devuelve None sin `data/ml/`."""
    guardado, counts, _ = ps.load_data(ps.DATA_ML)
    if guardado is None or categoria not in DEFAULT_PROFILES:
        return None
    return pv.zone_lens_medians(pv.compute_view(counts, DEFAULT_PROFILES[categoria], guardado, categoria))


@st.cache_data(ttl=_CACHE_TTL, show_spinner="Calculando los datos por zona...")
def _features_por_zona(_db, categoria: str):
    """Los criterios crudos por zona, cacheados SOLO por categoría.

    Los pesos quedan fuera de la clave a propósito: no cambian ni una celda de esta tabla, y es donde está casi todo el
    coste (rutas y POIs; el puntaje encima son milisegundos). Con los pesos en la clave, cada movimiento de un deslizador
    la rehacía entera. `main` la pide UNA vez por ejecución y saca de esa copia los criterios que ofrece y el puntaje:
    pidiéndola para cada cosa, el TTL podía vencer entre medias y puntuar una tabla distinta de la de los controles.
    El aviso de demografía vacía es el de `recommend_for_category`, que la pantalla ya no usa."""
    features = build_zone_features(_db, categoria, medianas=_medianas_por_zona(categoria))
    if features["demanda"].isna().all():
        logger.warning("Ninguna zona tiene demografía cargada — el score de demanda será neutral (0.5) para todas")
    return features


def _puntuables(db, categoria: str, coste: cz.CosteZona):
    """La tabla por zona y los criterios que se pueden puntuar hoy con ella. Sin `data/ml/` son los tres de la base.

    El coste se añade FUERA de la caché a propósito: el artefacto lo coloca el usuario a mano y son siete filas, y así
    los valores y el texto que los declara (año, fuente) salen siempre de la misma lectura."""
    features = unir_coste(_features_por_zona(db, categoria), coste)
    criterios = tuple(
        cz.con_texto(c, coste.manifiesto) if c.columna == cz.COLUMNA else c for c in criterios_disponibles(features)
    )
    return features, criterios


def _criterios(db, categoria: str, coste: cz.CosteZona):
    """Los criterios que se pueden puntuar hoy para esta categoría. `coste` es obligatorio: con un valor por defecto, quien
    llamaba sin él veía una pantalla sin ese criterio que `main` ya no enseña."""
    return _puntuables(db, categoria, coste)[1]


def render_aviso_coste(coste: cz.CosteZona):
    """Quien puso el artefacto tiene que saber por qué no sale el criterio. Sin artefacto no se dice nada."""
    if coste.problema:
        st.warning(f"No se ofrece el criterio de **coste**: el archivo local no es de fiar ({coste.problema}).")
    elif coste.sin_valor:
        st.warning(
            f"No se ofrece el criterio de **coste**: falta el valor de **{', '.join(coste.sin_valor)}**. Puntuar esas "
            "zonas como si tuvieran un precio medio cambiaría el orden del ranking."
        )


def etiqueta_categoria(categoria: str) -> str:
    return POI_CATEGORY_STYLE.get(categoria, {}).get("label", categoria)


def render_fuera_de_alcance(texto: str, actividad):
    """Lo que el sistema reconoce pero no puede analizar. Se explica en vez de mandarlo a la categoría «más parecida»:
    con los criterios de comercio urbano saldría un puntaje que parece sólido y no lo es."""
    st.warning(
        f"**{actividad.nombre}** — {nombre_sector(actividad.sector).lower()}. "
        "Reconozco lo que buscas, pero **no puedo recomendarte dónde ponerlo**."
    )
    st.markdown(f"**Por qué no:** {actividad.motivo}")
    st.markdown(f"**Qué haría falta:** {actividad.haria_falta}")
    st.caption(
        "Este sistema mide competencia entre comercios, mercado consumidor a pie y proveedores minoristas, sobre una "
        f"rejilla de ~141 km² del este urbano de Malta. Sabe analizar {len(CATEGORIAS)} categorías, todas del sector "
        "terciario. Prueba con un comercio o un servicio: restaurante, farmacia, gimnasio, tienda, oficina…"
    )


def render_interpretacion(texto: str, interpretacion: Interpretacion) -> str:
    """Dice cómo se entendió el texto y quién lo decidió, y deja cambiar la categoría. Devuelve la categoría a usar.

    El modelo entrenado entra solo donde las palabras clave no reconocen el negocio. Su lectura se marca como decidida por
    el modelo, con su confianza, y se abre el selector: es una lectura que el usuario no puede anticipar por una palabra
    visible y casi no está medida (19 respuestas en la evaluación, 1 equivocada: ver docs/DISENO_ML_RECOMENDACION.md
    §3.L2). No se sabe que sea peor que las palabras clave, que también se equivocan (10 % de sus respuestas en esa
    evaluación). En ambos casos el usuario puede corregir la categoría."""
    categoria = interpretacion.categoria
    if interpretacion.fuente == FUENTE_MODELO:
        st.warning(
            f"Interpretado como: **{etiqueta_categoria(categoria)}**, por el modelo entrenado "
            f"(confianza {interpretacion.confianza:.0%}). No reconocí una palabra clave en tu texto, así que lo decidió el "
            "modelo: revisa que sea lo que querías."
        )
    else:
        st.success(f"Interpretado como: **{etiqueta_categoria(categoria)}**")
    with st.expander("¿No es lo que querías? Cambiar la categoría", expanded=interpretacion.fuente == FUENTE_MODELO):
        elegida = st.selectbox(
            "Categoría a usar",
            CATEGORIAS,
            index=CATEGORIAS.index(categoria),
            format_func=etiqueta_categoria,
            key=f"reco_cat::{texto}",  # otro texto, otra elección: no arrastra la corrección de una búsqueda anterior
        )
    if elegida != categoria:
        st.info(
            f"Usando la categoría que elegiste: **{etiqueta_categoria(elegida)}** (se había interpretado {etiqueta_categoria(categoria)})."
        )
    sector = sector_de(elegida)
    if sector:
        st.caption(
            f"{nombre_sector(sector)}: {SECTORES[sector]['descripcion']} Las {len(CATEGORIAS)} categorías que sé "
            "analizar son todas de este sector; el primario y el secundario quedan fuera de lo que miden estos datos."
        )
    # Esta advertencia importa DESPUÉS de escribir, no antes: vivía en la portada y empujaba el botón hacia abajo.
    st.caption(
        "Solo el texto que escribes se interpreta con ayuda de un clasificador entrenado, cuando las palabras clave no "
        "reconocen el negocio; siempre puedes corregir la categoría."
    )
    return elegida


def normalize_weights(crudos: dict, criterios) -> dict:
    """Pesos tal como vienen de los deslizadores (no hace falta que sumen 100) -> dict normalizado a 1,0, como exige
    score_zones().

    Un factor en 0 se deja FUERA del resultado, no se pasa con peso cero: es lo que promete la ayuda del control, y así
    no cuenta como «factor puntuado» ni dispara el aviso de datos incompletos por algo que no aporta nada. Si el
    usuario lo baja todo a cero no hay nada que comparar: se vuelve a los de fábrica en vez de dividir entre cero."""
    total = sum(crudos.values())
    if total <= 0:
        return pesos_por_defecto(criterios)
    return {clave: valor / total for clave, valor in crudos.items() if valor > 0}


def render_zone_filter() -> list:
    """Qué zonas entran en el ranking. Es un FILTRO, no un peso: no toca el puntaje, solo quita filas."""
    elegidas = st.multiselect(
        "Zonas a considerar",
        list(LOCATIONS),
        default=list(LOCATIONS),
        help="Si solo te interesan algunas zonas, quédate con ellas. El puntaje de cada una no cambia.",
        key="reco_zonas",
    )
    if not elegidas:
        st.warning("No dejaste ninguna zona: se muestran todas.")
    return elegidas or list(LOCATIONS)


def render_weight_controls(criterios) -> dict:
    """Un deslizador por criterio disponible. Devuelve los pesos ya normalizados a 1."""
    # Plegado a propósito: está encima del botón «Buscar» y abierto lo dejaba 110 px bajo el pliegue en un portátil de
    # 1366x768 (178 px a 700 de alto; el ancho pesa más que el alto porque el texto envuelve más líneas). Como plegado no
    # se descubre, el título dice qué hay dentro: aquí se explica cómo se calcula el puntaje.
    with st.expander("⚙️ Cómo se calcula el puntaje (y cómo cambiar los pesos)"):
        st.caption(
            "Importancia relativa de cada factor — no hace falta que sumen 100, se normalizan solos. Pon uno en 0 para "
            "dejarlo fuera del puntaje."
        )
        crudos = {}
        columnas = st.columns(2)
        for i, criterio in enumerate(criterios):
            crudos[criterio.clave] = columnas[i % 2].slider(
                criterio.etiqueta,
                0,
                100,
                int(criterio.peso_defecto * 100),
                help=criterio.ayuda,
                key=f"reco_peso_{criterio.clave}",
            )
        # El coste no entra en esta lista: sin su artefacto local no existe, y con uno incompleto lo dice su propio aviso.
        ofrecidos = {x.clave for x in criterios}
        faltan = [c.corta for c in CRITERIOS if c.clave not in ofrecidos and c.columna != cz.COLUMNA]
        if faltan:
            st.caption(
                f"No se ofrecen **{', '.join(faltan)}**: no hay datos de eso para este negocio, y un factor que no se "
                "puede medir no debe poder moverse."
            )
        del_panorama = [c.corta for c in criterios if c.columna.endswith("_mediana")]
        if del_panorama:
            st.caption(
                "**Población** es el censo; **mercado por segmento** es un proxy de OpenStreetMap que mide otra cosa, "
                f"así que van por separado. {', '.join(del_panorama)} usan el perfil por defecto de la categoría: los "
                "ajustes del panorama de más abajo no los cambian."
            )
    return normalize_weights(crudos, criterios)


def cabecera_aporte(out, criterio) -> str:
    """Cabecera de la columna de aporte: el nombre corto y el peso con que se puntuó, p. ej. «Población (peso 0.30)». El
    corto y no la etiqueta del deslizador: la del coste, con su matiz completo, se cortaba y se llevaba el peso. Así la
    tabla enseña «0.30 × normalizado = este número» sin una columna extra. El peso se lee de `peso_<clave>`, la columna
    que `score_zones` deja precisamente para esto (peso efectivo, ya renormalizado): recalcularlo aquí podría discrepar
    del que de verdad puntuó. Punto decimal, como el resto de la interfaz."""
    columna = f"peso_{criterio.clave}"
    if columna not in out or out.empty:
        return criterio.corta
    return f"{criterio.corta} (peso {float(out[columna].iloc[0]):.2f})"


def build_contributions_table(out, criterios):
    """Qué aportó cada criterio al puntaje de cada zona. Con tantos pesos, el número final solo es creíble si se puede
    abrir: cada columna es peso × valor normalizado, y la suma de la fila es el puntaje."""
    columnas = {f"aporte_{c.clave}": cabecera_aporte(out, c) for c in criterios if f"aporte_{c.clave}" in out}
    tabla = out[["score"] + list(columnas)].rename(columns={"score": "Puntaje", **columnas})
    tabla.index.name = "Zona"
    return tabla.reset_index()


def sin_dato_de(out, criterio) -> pd.Series:
    """Qué zonas no tienen dato REAL de este criterio (True = sin dato). Es la misma condición que usa `build_summary`
    (`crudo is None or pd.isna(crudo)` sobre la columna cruda), para que la tabla y el resumen nunca discrepen.

    Se mira la columna cruda y no `<clave>_norm`: con un solo valor distinto en toda la tabla la normalización deja 0,5
    para todas, y eso no es «sin dato». La competencia nunca sale de aquí como sin dato: sin POIs cerca es un 0 medido,
    no un hueco (ver `zone_competition`)."""
    if criterio.columna not in out:
        return pd.Series(True, index=out.index)
    return out[criterio.columna].isna()


def build_neutral_mask(out, criterios, tabla: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """Máscara con la forma de la tabla de aportes: True en las celdas de aporte que son neutrales (0,5 × peso) porque la
    zona no tiene dato de ese criterio. Va aparte para no cambiar la forma de la tabla, que otros usan.

    Pasa `tabla` (la que ya construyó `build_contributions_table`) y la máscara se alinea con ella POR NOMBRE DE ZONA:
    cada fila de la máscara es la de la zona que esa fila de la tabla nombra, sea cual sea el orden. Antes se
    reconstruía la tabla aquí dentro y la correspondencia fila a fila dependía de que las dos reconstrucciones
    coincidieran. Sin `tabla` se construye una, para quien solo tenga `out`.

    Mismas filas, mismas columnas e índice que la tabla; «Zona» y «Puntaje» son siempre False: el puntaje es la suma,
    no un aporte."""
    if tabla is None:
        tabla = build_contributions_table(out, criterios)
    mascara = pd.DataFrame(False, index=tabla.index, columns=tabla.columns)
    zonas = tabla["Zona"].to_numpy()
    for criterio in criterios:
        if f"aporte_{criterio.clave}" in out:
            mascara[cabecera_aporte(out, criterio)] = sin_dato_de(out, criterio).loc[zonas].to_numpy()
    return mascara


# Sin ningún color fijo, a propósito: no hay config.toml y el tema (claro u oscuro) lo decide el sistema de quien abre la
# app. Un fondo gris claro fijo salía como un recuadro blanco brillante sobre el tema oscuro, justo lo contrario de
# atenuar. Un velo gris semitransparente se mezcla con lo que haya debajo, y `opacity` atenúa el texto respecto al color
# del tema en vez de imponerle uno que puede quedar ilegible en uno de los dos.
ESTILO_NEUTRAL = "background-color: rgba(128, 128, 128, 0.18); opacity: 0.6"


def style_contributions(tabla: pd.DataFrame, mascara: pd.DataFrame):
    """La tabla de aportes con las celdas neutrales a la vista. Un neutral es `0,5 × peso`: un número que parece mérito
    y no lo es, y la tabla de resultados ya deja esos huecos en blanco. Aquí no se puede dejar en blanco (el aporte suma
    en el puntaje), así que se marca con gris Y con texto: solo el color no lo distinguiría para quien no lo ve."""
    estilo = tabla.style.format({c: "{:.3f}" for c in tabla.columns if c != "Zona"})
    for columna in tabla.columns:
        filas = list(mascara.index[mascara[columna]])
        if filas:
            estilo = estilo.format("{:.3f} (neutral)", subset=pd.IndexSlice[filas, [columna]])
    return estilo.apply(
        lambda _: mascara.map(lambda x: ESTILO_NEUTRAL if x else ""),
        axis=None,
    )


def render_contributions(out, criterios):
    tabla = build_contributions_table(out, criterios)
    mascara = build_neutral_mask(out, criterios, tabla)
    # Abierto por defecto: es la respuesta a «¿de dónde sale este número?», y plegado había que saber que existía.
    with st.expander("🔍 De dónde sale cada puntaje", expanded=True):
        # «Zona» fija: con siete factores la tabla se desplaza, y a 1024 px el aporte se leía sin saber de qué zona era.
        st.dataframe(
            style_contributions(tabla, mascara),
            width="stretch",
            hide_index=True,
            column_config={"Zona": st.column_config.Column(pinned=True)},
        )
        st.caption(
            "Cada columna es **peso × valor normalizado (0-1)** de ese factor; la fila suma el puntaje. Un factor sin "
            "dato en una zona entra como neutral (0,5 × su peso), no como el peor caso: esas celdas van en **gris y "
            "con «(neutral)»**, porque suman al puntaje sin ser mérito de la zona."
        )


# Para los tres criterios de la base y el coste, el valor CRUDO también se enseña: son magnitudes que una persona
# reconoce (habitantes, locales, minutos, precio frente a la media del país). Los tres del panorama son índices medianos
# de celdas, que en bruto no dicen nada: de esos se enseña solo el 0-1 ya orientado.
CRUDAS = {
    "demanda": ("demanda", "Población"),
    "competencia": ("competencia", "Competencia (ajustada)"),
    "accesibilidad": ("tiempo_viaje_prom", "Tiempo de viaje prom. (min)"),
    "coste": (cz.COLUMNA, "Precio de venta residencial (nacional = 100)"),
}


def build_results_table(out, criterios):
    """Tabla de resultados con el desglose: para los factores medidos directamente, el valor CRUDO (lo medido) y el
    NORMALIZADO 0-1 que entra en el puntaje; para los demás, el 0-1. Nunca solo el número final.

    Todas las columnas (0-1) están orientadas igual: «más alto = mejor para el negocio». Por eso la de competencia
    aparece invertida (1 = la zona con menos competencia) y la de accesibilidad también (1 = la de menor tiempo de
    viaje). Una zona sin dato en un factor queda en blanco («sin dato») y el puntaje la trata como neutral (0,5)."""
    columnas = {"zone_name": "Zona", "score": "Puntaje"}
    for criterio in criterios:
        if f"{criterio.clave}_norm" not in out:
            continue  # criterio sin datos: no se puntuó, no se enseña
        if criterio.clave == "competencia" and "competencia_cruda" in out:
            columnas["competencia_cruda"] = "Competencia (conteo real)"
        cruda = CRUDAS.get(criterio.clave)
        if cruda and cruda[0] in out:
            columnas[cruda[0]] = cruda[1]
        columnas[f"{criterio.clave}_norm"] = f"{criterio.corta} (0-1)"
    n = int(out["criterios_puntuados"].iloc[0]) if "criterios_puntuados" in out and len(out) else len(criterios)
    columnas["dimensiones_con_dato"] = f"Datos completos (de {n})"
    return out.reset_index()[list(columnas)].rename(columns=columnas)


def render_results_table(out, criterios):
    tabla = build_results_table(out, criterios)
    formato = {
        "Puntaje": "{:.3f}",
        "Población": "{:,.0f}",
        "Competencia (conteo real)": "{:,.0f}",
        "Competencia (ajustada)": "{:.1f}",
        "Tiempo de viaje prom. (min)": "{:.1f}",
        CRUDAS["coste"][1]: "{:.1f}",
    }
    formato.update({c: "{:.2f}" for c in tabla.columns if c.endswith("(0-1)")})
    st.dataframe(
        tabla.style.format({k: v for k, v in formato.items() if k in tabla.columns}, na_rep="sin dato"),
        width="stretch",
        hide_index=True,
    )
    puntuados = len([c for c in criterios if f"{c.clave}_norm" in out])
    st.caption(
        f"Las columnas (0-1) son los valores normalizados que entran en el puntaje; en las {puntuados}, "
        "**más alto = mejor para el negocio** (por eso la competencia y el tiempo de viaje van invertidos). "
        "Puntaje = suma ponderada de esas columnas con los pesos elegidos arriba; ábrelo en «de dónde sale cada "
        "puntaje» para ver cuánto puso cada factor."
    )


CELDAS_RESUMEN = 3  # cuántas celdas nombra el resumen final: las justas para elegir, no una lista que haya que leer
FACTORES_RESUMEN = 3  # cuántos factores nombra; si hay más, el texto dice que son «3 de N»


def build_summary(out, criterios, panorama=None, zona: Optional[str] = None, maximo: int = CELDAS_RESUMEN) -> dict:
    """Los datos del resumen final: qué zona ganó, QUÉ la hizo ganar y DÓNDE mirar dentro de ella.

    `factores` va ordenado por lo que cada uno aportó al puntaje, con su parte del total y si esa zona tenía dato real:
    un factor sin dato entra como neutral (0,5 × su peso), así que aporta sin ser mérito, y el resumen debe decirlo.
    `celdas` son las primeras de `candidate_cells` en esa zona (★ primero, luego por mercado), o None sin panorama."""
    if zona is None or zona not in out.index:
        return {"zona": None, "puntaje": None, "posicion": None, "zonas": len(out), "factores": [], "celdas": None}
    fila = out.loc[zona]
    puntaje = float(fila["score"])
    factores = []
    for criterio in criterios:
        columna = f"aporte_{criterio.clave}"
        if columna not in out:
            continue  # no se puntuó: ni por falta de datos ni por peso cero
        aporte = float(fila[columna])
        crudo = fila[criterio.columna] if criterio.columna in out else None
        factores.append(
            {
                "etiqueta": criterio.corta,
                "aporte": aporte,
                # None, no 0.0: con puntaje cero no hay un total que repartir, y un «0 %» afirmaría una parte relativa
                # que no se puede calcular. Pasa cuando una zona queda la última en todos los criterios medidos.
                "parte": (aporte / puntaje) if puntaje else None,
                "sin_dato": crudo is None or pd.isna(crudo),
            }
        )
    factores.sort(key=lambda f: -f["aporte"])
    # None y vacío dicen cosas distintas: None es «no hay datos por celda que mirar» (falta data/ml o la zona no es
    # una de las conocidas) y vacío es «esta zona no tiene ninguna celda con confianza media o alta». Afirmar lo
    # segundo cuando pasa lo primero sería inventarse algo sobre los datos.
    celdas = None
    if panorama is not None and zona in LOCATIONS:
        celdas = pv.candidate_cells(panorama.vista, zona).head(maximo)
    return {
        "zona": zona,
        "puntaje": puntaje,
        "posicion": list(out.index).index(zona) + 1,
        "zonas": len(out),
        "factores": factores,
        "celdas": celdas,
    }


DIFERENCIA_MINIMA = (
    0.0005  # por debajo de esto el número se muestra como 0.000 (3 decimales): no se nombra como ventaja
)
CRITERIOS_NOMBRADOS = 2  # cuántos criterios a favor y cuántos en contra nombra la frase; el resto está en la tabla


def build_comparison(out, criterios, zona: Optional[str]) -> Optional[dict]:
    """La zona elegida contra su rival: la mejor clasificada que NO sea ella. Responde «¿por qué esta y no aquella?»,
    que es lo que el cliente pregunta; `build_summary` solo describe a la zona en aislamiento.

    El rival sale de `out`, que ya viene ordenado por puntaje: la primera fila distinta de `zona`. Si `zona` gana, el
    rival es la segunda; si no gana, es la ganadora. En ambos casos `diferencia` es `zona − rival`, así que es negativa
    cuando la elegida va por detrás.

    None y vacío no son lo mismo (como en `build_summary`): None es «no hay con quién comparar» (una sola zona, o una
    zona que no está en la tabla) y la pantalla no pinta nada. Un resultado con `criterios` vacío no ocurre: sin
    ningún criterio puntuado `score_zones` ya habría fallado.

    `criterios` va ordenado por lo que le saca la elegida al rival, de mayor a menor ventaja. Cada uno lleva si alguna
    de las dos zonas tenía el dato en blanco: ese aporte es neutral (0,5 × peso) y una diferencia que sale de ahí no
    es mérito de nadie."""
    if zona is None or zona not in out.index:
        return None
    rivales = [z for z in out.index if z != zona]
    if not rivales:
        return None
    rival = rivales[0]
    filas = []
    for criterio in criterios:
        columna = f"aporte_{criterio.clave}"
        if columna not in out:
            continue  # no se puntuó: ni por falta de datos ni por peso cero
        sin_dato = sin_dato_de(out, criterio)
        a_zona, a_rival = float(out.loc[zona, columna]), float(out.loc[rival, columna])
        filas.append(
            {
                "clave": criterio.clave,
                "etiqueta": criterio.corta,
                "aporte_zona": a_zona,
                "aporte_rival": a_rival,
                "diferencia": a_zona - a_rival,
                "neutral_zona": bool(sin_dato[zona]),
                "neutral_rival": bool(sin_dato[rival]),
            }
        )
    filas.sort(key=lambda f: -f["diferencia"])
    return {
        "zona": zona,
        "rival": rival,
        "puntaje_zona": float(out.loc[zona, "score"]),
        "puntaje_rival": float(out.loc[rival, "score"]),
        "diferencia": float(out.loc[zona, "score"]) - float(out.loc[rival, "score"]),
        "criterios": filas,
    }


def frase_comparacion(comparacion: dict) -> str:
    """La comparación en una frase. El sentido lo manda el signo de la diferencia TOTAL: si la zona elegida va por
    detrás se dice «va por detrás de», no «gana a» (misma cautela que `render_summary` con la posición: no se corona a
    quien no ganó). Nombra hasta dos criterios a favor y dos en contra; el resto queda en la tabla."""
    zona, rival, total = comparacion["zona"], comparacion["rival"], comparacion["diferencia"]
    a_favor = [f for f in comparacion["criterios"] if f["diferencia"] > DIFERENCIA_MINIMA]
    en_contra = sorted(
        (f for f in comparacion["criterios"] if f["diferencia"] < -DIFERENCIA_MINIMA), key=lambda f: f["diferencia"]
    )

    def nombrar(factores):
        # Si alguna de las dos zonas no tenía el dato, esa diferencia sale de un aporte neutral: se dice en la frase.
        return " y ".join(
            f"**{f['etiqueta']}** ({'+' if f['diferencia'] > 0 else '−'}{abs(f['diferencia']):.3f}"
            f"{', con aporte neutral' if f['neutral_zona'] or f['neutral_rival'] else ''})"
            for f in factores
        )

    if abs(total) <= DIFERENCIA_MINIMA:
        frase = f"**{zona}** empata con **{rival}** en puntaje"
        if a_favor or en_contra:
            frase += ", aunque por caminos distintos"
    elif total > 0:
        frase = f"**{zona}** gana a **{rival}** por {total:.3f}"
    else:
        frase = f"**{zona}** va por detrás de **{rival}** por {-total:.3f}"

    # Primero lo que explica el sentido del resultado: lo que le da ventaja si gana, lo que le cuesta si pierde.
    if total >= 0:
        principal, verbo_p, contrario, verbo_c = a_favor, "le saca ventaja sobre todo en", en_contra, "pierde en"
    else:
        principal, verbo_p, contrario, verbo_c = en_contra, "pierde sobre todo en", a_favor, "compensa en"
    partes = []
    if principal:
        partes.append(f"{verbo_p} {nombrar(principal[:CRITERIOS_NOMBRADOS])}")
    if contrario:
        partes.append(f"{verbo_c} {nombrar(contrario[:CRITERIOS_NOMBRADOS])}")
    return frase + (": " + ", y ".join(partes) if partes else "") + "."


def build_comparison_chart(comparacion: dict, criterios) -> go.Figure:
    """Dos barras apiladas, una por zona, con un segmento por criterio. Cada barra mide su puntaje (la suma de sus
    aportes), así que se ven a la vez los dos totales y de dónde sale la diferencia. No es una cascada: una cascada
    ocultaría el puntaje de cada zona y aquí lo que se compara son los dos.

    El orden de los segmentos es el de `criterios` (el de la tabla), no el de la diferencia: si cambiara con cada
    comparación, el mismo criterio saldría en otro sitio cada vez. Un aporte neutral (sin dato) va rayado: aporta al
    total sin ser mérito."""
    zonas = [comparacion["zona"], comparacion["rival"]]
    por_clave = {f["clave"]: f for f in comparacion["criterios"]}
    fig = go.Figure()
    for criterio in criterios:
        fila = por_clave.get(criterio.clave)
        if fila is None:
            continue
        neutrales = [fila["neutral_zona"], fila["neutral_rival"]]
        fig.add_trace(
            go.Bar(
                name=criterio.corta,
                x=zonas,
                y=[fila["aporte_zona"], fila["aporte_rival"]],
                marker=dict(pattern=dict(shape=["/" if n else "" for n in neutrales])),
                customdata=["neutral: sin dato" if n else "dato medido" for n in neutrales],
                hovertemplate="%{x}<br>" + criterio.corta + ": %{y:.3f} (%{customdata})<extra></extra>",
            )
        )
    for zona, puntaje in zip(zonas, (comparacion["puntaje_zona"], comparacion["puntaje_rival"])):
        fig.add_annotation(x=zona, y=puntaje, text=f"<b>{puntaje:.3f}</b>", showarrow=False, yshift=12)
    fig.update_layout(
        barmode="stack",
        yaxis_title="Puntaje (suma de aportes)",
        legend_title_text="Factor",
        height=380,
        margin=dict(t=30, b=10),
    )
    return fig


def render_comparison(out, criterios, zona: Optional[str]):
    """«¿Por qué esta y no aquella?»: la frase, las dos barras y el aviso de neutrales. No pinta nada sin rival."""
    comparacion = build_comparison(out, criterios, zona)
    if comparacion is None:
        return
    st.markdown(frase_comparacion(comparacion))
    st.plotly_chart(build_comparison_chart(comparacion, criterios), width="stretch")
    # Dos casos distintos, y el segundo es más fuerte: con dato en una sola zona la diferencia sale de comparar un valor
    # medido con un 0,5 inventado; sin dato en ninguna, los dos aportes son 0,5 × peso, la diferencia es cero y ese
    # factor no distingue nada entre las dos zonas.
    solo_una = [f["etiqueta"] for f in comparacion["criterios"] if f["neutral_zona"] != f["neutral_rival"]]
    ninguna = [f["etiqueta"] for f in comparacion["criterios"] if f["neutral_zona"] and f["neutral_rival"]]
    texto = (
        "Cada barra mide el puntaje de la zona; cada tramo, lo que aportó un factor (peso × valor normalizado). "
        f"El rival es la mejor zona de las que comparas que no es **{comparacion['zona']}**."
    )
    # Un solo aviso con el prefijo una vez; si se dan los dos casos, van como dos cláusulas del mismo aviso.
    clausulas = []
    if solo_una:
        clausulas.append(
            f"en {', '.join(solo_una)} una de las dos zonas no tiene dato y entra como 0,5 × su peso, así que esa parte "
            "de la diferencia no es mérito medido"
        )
    if ninguna:
        clausulas.append(
            f"en {', '.join(ninguna)} ninguna de las dos zonas tiene dato, así que las dos entran como 0,5 × su peso y "
            "esa parte de la diferencia es cero: no distingue nada entre ellas"
        )
    if clausulas:
        texto += " ⚠️ Rayado = aporte neutral: " + "; ".join(clausulas) + "."
    st.caption(texto)


def _peso(valor: float) -> str:
    return f"{valor:.2f}"  # punto decimal, como el resto de la interfaz


def _pesos_legibles(hoy: float, *extremos: float) -> tuple:
    """Devuelve `(hoy, *extremos)` como cadenas con UNA misma precisión: dos decimales, y 3 o 4 solo si a dos el extremo
    y el peso de hoy se imprimirían iguales. Sin esto, una frontera a 0,345 con el peso en 0,355 se leía «no baje de
    0.35 (hoy 0.35)… bajar ese peso 0.01», una frase que se desmiente a sí misma. Una sola función formatea todo para que
    ningún número pueda salir con otra precisión que su vecino. Con 4 decimales se para: más no distingue nada útil."""
    for decimales in (2, 3, 4):
        cadenas = [f"{v:.{decimales}f}" for v in (hoy, *extremos)]
        if all(c != cadenas[0] for c in cadenas[1:]):
            break
    return tuple(cadenas)


def _sin_efecto(zona: str, sin_decidir: list) -> str:
    """La oración de los factores que no cambian la ganadora con ningún peso: es un hallazgo, no una ausencia."""
    nombres = " ni de ".join(f"**{r['etiqueta'].lower()}**" for r in sin_decidir)
    uno = len(sin_decidir) == 1
    return (
        f"Ningún peso de {nombres} cambia la ganadora: {'muévelo' if uno else 'muévelos'} de 0 a 1 y **{zona}** sigue "
        "arriba."
    )


def frase_sensibilidad(sensibilidad: dict) -> str:
    """El veredicto de la sensibilidad en una frase, para leerse sin abrir nada.

    La frase da SIEMPRE el número (el rango del peso, el peso de hoy, quién gana a cada lado y el margen) y no lleva
    adjetivo («ajustada», «aguanta»): un adjetivo exige un umbral, y no hay datos de resultados de negocio con los que
    calibrar cuánto margen es «poco». Con los datos de Malta los márgenes caen entre 0,106 y 0,132, así que un corte en
    0,10 habría decidido el adjetivo por seis milésimas sobre una convención inventada. El lector juzga con el número.

    Se apoya en el criterio MÁS FRÁGIL (`mas_fragil`): basta que uno solo dé la vuelta con un movimiento pequeño. Si solo
    hay frontera por un lado no se inventa el otro («entre 0.14 y 1.00»): se dice «no baje de» o «no pase de».

    Los criterios con `decide == False` (ningún peso cambia la ganadora) se dicen en una oración aparte: es un hallazgo
    real, no una ausencia. Si NINGUNO decide, la frase de «ningún factor, él solo» ya lo dice todo y no se repite.
    Con un solo criterio no hay nada que mover y se dice."""
    zona = sensibilidad["zona"]
    if sensibilidad["estado"] == "un_criterio":
        return "Con un solo factor puntuado no hay sensibilidad que medir: su peso es 1 por construcción."
    calculadas = [r for r in sensibilidad["criterios"] if r["estado"] == "calculada"]
    if not calculadas:
        return "No se puede medir la sensibilidad: ningún factor tiene otros con peso que reescalar."
    fragil = next((r for r in calculadas if r["clave"] == sensibilidad["mas_fragil"]), None)
    if fragil is None:
        return (
            f"Ningún factor, él solo, cambia la ganadora: **{zona}** sigue arriba con cualquier peso de cualquiera de "
            f"los {len(calculadas)} factores, de 0 a 1, moviendo uno cada vez."
        )
    nombre = fragil["etiqueta"].lower()
    antes, despues = fragil["gana_antes"], fragil["gana_despues"]
    if antes is not None and despues is not None:
        hoy, desde, hasta = _pesos_legibles(fragil["peso"], fragil["desde"], fragil["hasta"])
        frase = (
            f"**{zona}** gana mientras el peso de **{nombre}** esté entre {desde} y {hasta} (hoy {hoy}): por debajo "
            f"gana **{antes}**, por encima gana **{despues}**."
        )
    elif antes is not None:
        hoy, desde = _pesos_legibles(fragil["peso"], fragil["desde"])
        frase = (
            f"**{zona}** gana mientras el peso de **{nombre}** no baje de {desde} (hoy {hoy}): por debajo gana "
            f"**{antes}**."
        )
    else:
        hoy, hasta = _pesos_legibles(fragil["peso"], fragil["hasta"])
        frase = (
            f"**{zona}** gana mientras el peso de **{nombre}** no pase de {hasta} (hoy {hoy}): por encima gana "
            f"**{despues}**."
        )
    # Un margen que a dos decimales sería 0.00 se leería «no hay nada que mover», lo contrario de la verdad: es el caso
    # más frágil, y se dice como cota.
    magnitud = "menos de 0.01" if fragil["margen"] < 0.005 else _peso(fragil["margen"])
    cambio = f"{fragil['sentido']} ese peso {magnitud}"  # `sentido` ya es «bajar» o «subir»
    # Con dos criterios hay un solo grado de libertad: los rangos son espejo y los dos márgenes, el mismo número; cuál
    # «gana» lo decidiría el ruido de coma flotante. La comparación solo significa algo con más de dos.
    inicio = "Es el factor más decisivo — el" if len(calculadas) > 2 else "El"
    frase += f" {inicio} cambio más pequeño que da la vuelta a la recomendación es {cambio}."
    sin_decidir = [r for r in calculadas if not r["decide"]]
    if sin_decidir:
        frase += " " + _sin_efecto(zona, sin_decidir)
    return frase


def build_sensitivity_table(sensibilidad: dict) -> pd.DataFrame:
    """Una fila por criterio: el rango de su peso en que gana la zona y quién gana fuera de él. Un criterio que no cambia
    la ganadora dice «ninguno» y no un rango, y uno sin cálculo posible (peso 1) lo dice."""
    filas = []
    for r in sensibilidad["criterios"]:
        if r["estado"] != "calculada":
            # «—» y no «la ganadora no cambia»: esa fila nunca se calculó y no puede afirmar un resultado.
            filas.append(
                {
                    "Factor": r["etiqueta"],
                    "Peso hoy": r["peso"],
                    "Gana en el rango": "no calculable (peso 1)",
                    "Fuera del rango": "—",
                }
            )
            continue
        fila = {"Factor": r["etiqueta"], "Peso hoy": r["peso"]}
        if not r["decide"]:
            fila["Gana en el rango"] = f"{sensibilidad['zona']}, con cualquier peso (0 a 1)"
            fila["Fuera del rango"] = "la ganadora no cambia"
        else:
            fila["Gana en el rango"] = f"{sensibilidad['zona']}, de {_peso(r['desde'])} a {_peso(r['hasta'])}"
            fuera = []
            if r["gana_antes"]:
                fuera.append(f"por debajo de {_peso(r['desde'])}: {r['gana_antes']}")
            if r["gana_despues"]:
                fuera.append(f"por encima de {_peso(r['hasta'])}: {r['gana_despues']}")
            fila["Fuera del rango"] = "; ".join(fuera)
        filas.append(fila)
    return pd.DataFrame(filas)


def render_sensitivity(out, criterios, zona: Optional[str]):
    """«¿Cuánto aguanta esta respuesta?»: el veredicto a la vista y, plegada, la tabla por factor. No pinta nada sin
    otra zona con que compararse ni si `zona` no es la ganadora (solo se mide a la ganadora)."""
    if zona is None or zona not in out.index or zona != out.index[0]:
        return
    sensibilidad = sensibilidad_de_pesos(out, criterios, zona)
    if sensibilidad is None:
        return
    st.markdown(frase_sensibilidad(sensibilidad))
    if sensibilidad["criterios"]:
        with st.expander("Ver el rango de peso de cada factor"):
            st.dataframe(
                build_sensitivity_table(sensibilidad).style.format({"Peso hoy": "{:.2f}"}),
                width="stretch",
                hide_index=True,
            )
    st.caption(
        "Mide cuánto aguanta el **orden** frente a los pesos que elegiste: se mueve el peso de un factor y los demás se "
        "reescalan para seguir sumando 1, de uno en uno (no dice qué pasa si mueves dos a la vez). **No dice si la "
        "recomendación es correcta**: no hay datos de resultados de negocio con los que validarlo. El margen se expresa "
        "en peso (cuánto hay que mover el peso de un factor para que cambie la ganadora) y **no hay un umbral "
        "calibrado** que diga cuánto es poco: el número se da para que lo juzgue quien lee."
    )


def render_summary(out, criterios, panorama=None, zona: Optional[str] = None):
    """El porqué de la zona ganadora, pegado a ella: de la ciudad al sitio concreto, en un bloque que se lea de un vistazo."""
    resumen = build_summary(out, criterios, panorama, zona)
    if resumen["zona"] is None:
        return
    st.subheader("📋 Por qué esta zona")
    zonas, posicion = resumen["zonas"], resumen["posicion"]
    if zonas == 1:
        cuantas = "la única zona que comparas"
    elif posicion == 1:
        cuantas = f"la mejor de las {zonas} zonas que comparas"
    else:  # la pantalla siempre pasa la ganadora, pero el texto no debe coronar a quien no ganó
        cuantas = f"la zona número {posicion} de las {zonas} que comparas"
    st.markdown(f"**{resumen['zona']}** es {cuantas}, con un puntaje de **{resumen['puntaje']:.3f}**.")
    render_comparison(out, criterios, zona)
    render_sensitivity(out, criterios, zona)

    con_dato = [f for f in resumen["factores"] if not f["sin_dato"]]
    if not resumen["puntaje"]:
        st.markdown(
            "Ningún factor suma a ese puntaje: esta zona queda la última en todos los que se miden, así que no hay "
            "una parte del total que repartir."
        )
    elif con_dato:
        mostrados = con_dato[:FACTORES_RESUMEN]
        cuenta = f" ({len(mostrados)} de {len(con_dato)} factores con dato)" if len(con_dato) > len(mostrados) else ""
        detalle = " · ".join(f"**{f['etiqueta']}** {f['aporte']:.3f} ({f['parte']:.0%})" for f in mostrados)
        st.markdown(f"Lo que más pesa en ese puntaje{cuenta}: {detalle}.")
    sin_dato = [f["etiqueta"] for f in resumen["factores"] if f["sin_dato"]]
    if sin_dato:
        st.caption(
            f"⚠️ En esta zona no hay dato de **{', '.join(sin_dato)}**: entra como neutral (0,5 × su peso), así que "
            "suma al puntaje sin ser mérito."
        )

    celdas = resumen["celdas"]
    if celdas is None:
        st.caption("No hay datos por celda disponibles para concretar más dentro de la zona.")
        return
    if celdas.empty:
        st.caption("Esta zona no tiene ninguna celda con confianza de datos media o alta para concretar más.")
        return
    st.markdown(f"**Dónde mirar dentro de {resumen['zona']}:**")
    for i, (cell_id, celda) in enumerate(celdas.iterrows(), start=1):
        estrella = "★ " if celda["oportunidad"] else ""
        st.markdown(
            f"{i}. {estrella}**{ps.escapar_markdown(pv.place_label(celda))}** · `{cell_id}` — "
            f"mercado {_num(celda['mercado_total'])} · competencia {_num(celda['competencia_directa'])} · "
            f"proveedores {_num(celda['proveedores_total'], '{:.1f}')} · confianza {celda['confianza_nivel']} · "
            f"[ver en el mapa]({pv.map_link(celda['lat'], celda['lon'])})"
        )
    # La leyenda solo si hay un símbolo que explicar: en las categorías donde la ★ no discrimina (o no hay ninguna)
    # quedaba definida sin aparecer. El porqué no se repite aquí: ya está en el aviso sobre la tabla de celdas.
    leyenda = "★ = mercado alto y competencia baja. " if celdas["oportunidad"].any() else ""
    st.caption(
        "El **puntaje es de la zona** (población y tiempo de viaje solo se miden por zona); las **celdas salen de las "
        f"lentes**, que son conteos de OpenStreetMap, no una predicción. {leyenda}"
        "Datos © colaboradores de OpenStreetMap (ODbL)."
    )


def _num(valor, formato: str = "{:.2f}") -> str:
    return "sin dato" if pd.isna(valor) else formato.format(valor)


# Gris casi negro para el texto que se dibuja SOBRE las teselas del mapa (ver `_traza_zonas`): mismo valor que en
# maps_dashboard, que no se importa aquí para no acoplar dos pantallas por un color.
TEXTO_SOBRE_MAPA = "#1a1a1a"
ZOOM_ISLA = 11.5  # las 7 zonas de un vistazo
ZOOM_ZONA = 13.5  # la zona recomendada con sus celdas distinguibles


def _traza_zonas(out, destacada: Optional[str], con_celdas: bool):
    """Las 7 zonas. Sin celdas llevan el color del puntaje (y su barra); con celdas la barra es de la lente, así que
    aquí el color solo distingue la recomendada de las demás: dos barras de color en un mapa no se leen."""
    comun = dict(
        lat=[LOCATIONS[z].latitude for z in out.index],
        lon=[LOCATIONS[z].longitude for z in out.index],
        mode="markers+text",
        text=list(out.index),
        textposition="top center",
        # Color ABSOLUTO a propósito: los nombres se dibujan sobre las teselas de open-street-map, claras con el tema
        # oscuro y con el claro. Heredar el de la plantilla (casi blanco) los hace desaparecer; no "arreglarlo"
        # quitándolo. Peso alto para que el texto se recorte contra las calles.
        # LÍMITE CONOCIDO, medido en pantalla con las celdas como círculos: un rótulo que caiga sobre el extremo oscuro
        # de la escala YlOrRd baja a ~1,8:1 de contraste (celda rgb(137,20,50)). Ahora las celdas son cuadrados con
        # relleno translúcido (`ps.OPACIDAD_CELDAS`), y esa opacidad es la palanca; hay que volver a medirlo. No se
        # arregla con otro color: ninguno sirve a la vez sobre tesela clara y sobre rojo oscuro. Lo que haría falta es
        # un halo, y `textfont` de `Scattermap` solo admite family/size/color/weight/style — no hay contorno de texto.
        textfont=dict(size=13, color=TEXTO_SOBRE_MAPA, weight=700),
        hovertext=[f"{z}<br>Puntaje: {s:.3f}" for z, s in zip(out.index, out["score"])],
        hoverinfo="text",
        name="zonas",
    )
    if not con_celdas:
        return go.Scattermap(
            marker=dict(
                size=22, color=out["score"], colorscale="RdYlGn", showscale=True, colorbar=dict(title="Puntaje")
            ),
            **comun,
        )
    colores = ["#1a7f37" if z == destacada else "#8a8a8a" for z in out.index]
    return go.Scattermap(marker=dict(size=16, color=colores, opacity=0.9), **comun)


def build_score_map(
    out,
    panorama=None,
    zona: Optional[str] = None,
    capa: Optional[str] = None,
    isla: bool = False,
    por_percentil: bool = False,
):
    """Mapa de la recomendación. Con `panorama` y una `zona` conocida dibuja **las celdas de esa zona** coloreadas por
    la lente `capa` (cada una como su cuadrado de 250 m), el contorno de las celdas marcadas en la tabla y las zonas como
    contexto. Sin panorama es el mapa de zonas de siempre. Con `por_percentil` el color es el percentil de la celda entre
    TODAS las del panorama (no solo las de la zona), como en el mapa del panorama; el hover sigue diciendo el valor."""
    con_celdas = panorama is not None and zona in LOCATIONS and capa is not None
    fig = go.Figure()
    centro = dict(
        lat=sum(loc.latitude for loc in LOCATIONS.values()) / len(LOCATIONS),
        lon=sum(loc.longitude for loc in LOCATIONS.values()) / len(LOCATIONS),
    )
    zoom = ZOOM_ISLA
    if con_celdas:
        celdas = panorama.vista[pv.zone_cells(panorama.vista, zona)]
        valores, titulo = pv.layer_values(celdas, capa)
        colores, titulo_barra = pv.layer_color(celdas, capa, por_percentil)
        con, sin = celdas[valores.notna()], celdas[valores.isna()]
        # sin dato no es lo mismo que valor bajo: se dibujan en gris, no se omiten en silencio
        textos_sin = [
            f"{i} · {ps.escapar_plotly(pv.place_label(r))}<br>sin datos{pv.coast_hover(r)}"
            for i, (_, r) in zip(sin.index, sin.iterrows())
        ]
        textos = [
            f"{i} · {ps.escapar_plotly(pv.place_label(r))}<br>{titulo}: {v:.2f}<br>Confianza: {r['confianza_nivel']}"
            f"{pv.coast_hover(r)}"
            for i, (_, r), v in zip(con.index, con.iterrows(), valores[con.index])
        ]
        for traza in ps.trazas_celdas(con, colores, titulo_barra, capa, textos, sin, textos_sin, por_percentil):
            fig.add_trace(traza)
        for cell_id in [c for c in panorama.marcadas if c in celdas.index]:
            lat_sq, lon_sq = ps.cuadrado_celda(cell_id)
            fig.add_trace(
                go.Scattermap(
                    lat=lat_sq,
                    lon=lon_sq,
                    mode="lines",
                    fill="toself",
                    fillcolor="rgba(31,119,180,0.25)",
                    line=dict(width=3, color="#1f77b4"),
                    name="celda marcada",
                    hoverinfo="skip",
                )
            )
        if not isla:
            centro, zoom = dict(lat=LOCATIONS[zona].latitude, lon=LOCATIONS[zona].longitude), ZOOM_ZONA
    fig.add_trace(_traza_zonas(out, zona, con_celdas))
    fig.update_layout(
        map=dict(style="open-street-map", center=centro, zoom=zoom),
        height=520,
        margin=dict(l=0, r=0, t=0, b=0),
        showlegend=False,
    )
    return fig


def capa_por_defecto(capas) -> int:
    """El mercado primero: es lo que se busca al abrir un negocio. Las demás lentes quedan a un clic."""
    for i, capa in enumerate(capas):
        if capa.startswith("Mercado"):
            return i
    return 0


def capas_del_mapa(vista) -> list:
    """Las lentes que puede mostrar este mapa. La brecha de oferta se queda fuera a propósito: no está validada y este
    es el mapa con el que se decide; vive en el panorama de abajo, con su advertencia."""
    return [c for c in pv.available_layers(vista) if c != pv.CAPA_BRECHA]


def render_score_map(out, panorama=None, zona: Optional[str] = None, categoria: str = ""):
    """Dibuja el mapa. Con panorama ofrece además con qué lente colorear las celdas y si alejarse a toda la isla."""
    capas = capas_del_mapa(panorama.vista) if panorama is not None else []
    if panorama is None or zona not in LOCATIONS or not capas:
        st.plotly_chart(build_score_map(out), width="stretch")
        st.caption(f"Las {len(out)} zonas que estás comparando, coloreadas por su puntaje.")
        return
    c1, c_modo, c2 = st.columns([3, 2, 1])
    # Solo el interruptor lleva wrap=True: `st.radio` no tiene ese parámetro en la 1.69.
    # Las claves llevan la categoría, como el resto de controles: buscar otro negocio no debe arrastrar la lente elegida.
    capa = c1.radio(
        "Color de las celdas",
        capas,
        index=capa_por_defecto(capas),
        horizontal=True,
        key=f"reco_capa_celdas_{categoria}",
    )
    por_percentil = (
        c_modo.radio("Color por", ps.MODOS_COLOR, horizontal=True, key=f"reco_modo_celdas_{categoria}")
        == ps.MODO_PERCENTIL
    )
    isla = c2.toggle("Ver toda la isla", value=False, key=f"reco_mapa_isla_{categoria}", wrap=True)
    st.plotly_chart(build_score_map(out, panorama, zona, capa, isla, por_percentil), width="stretch")
    valores, _ = pv.layer_values(panorama.vista[pv.zone_cells(panorama.vista, zona)], capa)
    n, sin_dato = int(valores.notna().sum()), int(valores.isna().sum())
    st.caption(
        f"Los puntos de color son las **{n} celdas de 250 m** de {zona} (a {pv.RADIO_ZONA_M:.0f} m o menos de su centro) "
        f"con dato de **{capa.split(' (')[0].lower()}**; pasa el ratón para ver su calle."
        + (f" Otras {sin_dato} no tienen dato de esta lente y van en gris." if sin_dato else "")
        + f" Los círculos con nombre son las {len(out)} zonas que comparas: el verde es la recomendada. **El color de "
        "las celdas es una lente, "
        "no el puntaje de la zona** — ese puntaje no existe por celda, porque la población y el tiempo de viaje se miden "
        "por zona. Las celdas que marques en la tabla de arriba se dibujan aquí con su cuadrado de 250 m."
    )
    if por_percentil:
        st.caption(ps.texto_percentil(len(panorama.vista), len(valores)))


def main():
    st.title("🎯 ¿Dónde conviene abrir el negocio?")
    st.caption(
        "Sistema de apoyo a la decisión, no una predicción de machine learning: no existen datos "
        "históricos de resultados de negocio (ventas, cierres) con los que entrenar un modelo. "
        "Puntúa cada zona con criterios explícitos y visibles."
    )

    db = get_database()
    texto = st.text_input(
        "Describe el negocio que quieres abrir",
        placeholder="Ej.: una pizzería, un gimnasio, una farmacia, una tienda de ropa...",
    )
    zonas = render_zone_filter()
    # Qué criterios se pueden puntuar depende de la CATEGORÍA, que no se conoce hasta interpretar el texto: se reserva
    # el sitio de los ajustes y se rellenan más abajo, ya con la categoría decidida.
    destino_ajustes = st.container()
    buscar = st.button("🔍 Buscar mejor ubicación", type="primary")

    coste = cz.read_coste()

    def ajustes(criterios_ofrecidos):
        with destino_ajustes:
            pesos = render_weight_controls(criterios_ofrecidos)
            render_aviso_coste(coste)
            return pesos

    # Los resultados persisten al tocar los controles del panorama por celda (cada cambio vuelve a ejecutar la página y
    # `buscar` sería False): se recuerda el texto con que se buscó, y solo cambia al volver a pulsar el botón.
    if buscar:
        if not texto or not texto.strip():
            st.session_state.pop("reco_texto", None)
            st.warning("Escribe una descripción del negocio primero.")
            ajustes(_criterios(db, CATEGORIA_INICIAL, coste))
            return
        st.session_state["reco_texto"] = texto.strip()
    texto = st.session_state.get("reco_texto")
    if not texto:
        ajustes(_criterios(db, CATEGORIA_INICIAL, coste))
        return

    interpretacion = interpretar(texto, get_text_model())
    if interpretacion.fuera is not None:
        render_fuera_de_alcance(texto, interpretacion.fuera)
        ajustes(_criterios(db, CATEGORIA_INICIAL, coste))
        return
    if interpretacion.categoria is None:
        st.error(
            f"No pude identificar el tipo de negocio en: '{texto}'. "
            "Prueba con una descripción más específica (ej. 'restaurante', 'farmacia', 'gimnasio')."
        )
        st.info(
            "Prueba con palabras más concretas: restaurante, farmacia, gimnasio, escuela, centro comercial, tienda de ropa..."
        )
        ajustes(_criterios(db, CATEGORIA_INICIAL, coste))
        return

    categoria = render_interpretacion(texto, interpretacion)
    features, criterios = _puntuables(db, categoria, coste)
    weights = ajustes(criterios)
    # Se puntúan SIEMPRE las 7 zonas y después se filtran: así el puntaje de cada una sigue midiendo su posición entre
    # todas, y elegir zonas solo quita filas en vez de cambiar las notas de las que quedan.
    todas = score_zones(features, dict(sorted(weights.items())))  # ordenados: fijan el orden de las columnas
    out = filter_zones(todas, zonas)
    if out.empty:
        # Hoy no se alcanza (el filtro solo ofrece las zonas conocidas y, si se vacía, vuelve a todas), pero leer la
        # primera fila de una tabla vacía reventaría la pantalla entera en vez de decir qué pasa.
        st.warning("Ninguna de las zonas elegidas tiene puntaje. Elige otras zonas.")
        return

    top_zone = out.index[0]
    st.metric("🏆 Zona recomendada", top_zone, f"puntaje {out['score'].iloc[0]:.3f}")
    if len(out) < len(todas):
        st.caption(
            f"Comparando **{len(out)} de {len(todas)} zonas**, las que elegiste arriba. El puntaje de cada una no "
            "cambia por filtrar: sigue midiendo su posición entre las 7."
        )
    # El porqué va pegado a la ganadora: qué -> por qué -> explorar. Su último párrafo («dónde mirar dentro de la zona»)
    # usa el panorama por celda, que se calcula más abajo; por eso se reserva el sitio aquí y se rellena al final, con el
    # mismo patrón que el resto de destinos. El cálculo no se reordena: solo dónde se dibuja.
    destino_resumen = st.container()
    # Se reservan aquí, bajo la zona recomendada y bajo el desglose, los sitios de lo que calcula el panorama por celda
    # (que depende del perfil, cuyos controles están más abajo): se rellenan al llegar a esa sección.
    destino_celdas = st.container()
    # El mapa muestra las celdas de la zona, que dependen del perfil cuyos controles están más abajo: se reserva el sitio
    # y se dibuja al final, cuando el panorama ya se calculó.
    destino_mapa = st.container()

    st.markdown("#### Desglose por zona")
    render_results_table(out, criterios)
    # A la vista y no solo en la ayuda del deslizador, que está plegado: quien lee «coste» tiene que saber de qué. Texto
    # normal y no `caption`, que en tema claro no llega a 4,5:1 (3,89:1 medido): esto es la declaración del dato.
    if "coste_norm" in out:
        st.markdown(
            f"⚠️ **Coste es un proxy, no el alquiler de un local.** {cz.declaracion(coste.manifiesto)} Es un valor de "
            "toda la localidad, no de una calle."
        )
    render_contributions(out, criterios)
    destino_zonas = st.container()

    if categoria == "food_drink":
        st.caption(
            "⚠️ La competencia de restauración está corregida (Overpass ve ~61% de lo real, "
            "medido contra Foursquare en la zona menos densa) — es una estimación, no un conteo directo."
        )
    puntuados = int(out["criterios_puntuados"].iloc[0])
    if (out["dimensiones_con_dato"] < puntuados).any():
        st.caption(f"⚠️ Alguna zona no tenía dato completo en uno de los {puntuados} factores y se trató como neutral.")
    st.caption(
        "Nota: Msida, Gzira, Sliema y St Julian's están a menos de 1.500 m entre sí — "
        "sus conteos de competencia se solapan de forma natural, no es un error."
    )
    panorama = render_panorama_section(
        categoria, zona=top_zone, destino_celdas=destino_celdas, destino_zonas=destino_zonas
    )
    with destino_mapa:
        render_score_map(out, panorama, top_zone, categoria)
    with destino_resumen:
        render_summary(out, criterios, panorama, top_zone)


if __name__ == "__main__":
    main()
