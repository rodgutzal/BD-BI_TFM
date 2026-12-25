"""Maps dashboard: visualización geográfica de las rutas monitorizadas."""

import logging
import math
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT_DIR))

from src.database import RouteDatabase
from src.fuentes import FUENTE_TRAFICO
from src.locations import LOCATIONS, ROUTES
from streamlit_app.dashboards.aislado import render_aislado

logger = logging.getLogger(__name__)

_CACHE_TTL = 60

# Gris casi negro para lo que se dibuja SOBRE las teselas del mapa (leyenda, rótulos). Se prefiere al negro puro
# porque sobre un mapa de calles se lee con menos dureza; el contraste con las teselas claras sigue siendo alto.
TEXTO_SOBRE_MAPA = "#1a1a1a"


@st.cache_resource
def get_database():
    DB_PATH = ROOT_DIR / "data" / "mobility.db"
    CSV_PATH = ROOT_DIR / "data" / "raw" / "route_weather_data.csv"
    return RouteDatabase(CSV_PATH, DB_PATH)


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _fetch_all_routes_statistics(_db, hours: int = 1):
    """Ver nota equivalente en operations_dashboard.py — mismo fix, mismo
    método reusado. render_route_map y render_route_status_table hacían,
    cada una por su cuenta, `for origin, destination in selected_routes:
    db.get_route_statistics(...)` (una consulta por ruta, x2 funciones).

    Solo TomTom: es la única fuente que mide tráfico. El retraso ya salía de ella (ORS lo deja vacío y AVG ignora los
    nulos), pero el tiempo de viaje que se enseña al lado mezclaba las dos."""
    return _db.get_all_routes_statistics(hours=hours, fuente=FUENTE_TRAFICO)


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _fetch_pois(_db, categories: tuple):
    """`categories` como tupla (no lista) para que sea hasheable y sirva de
    clave de caché. FIX: render_poi_layer() y main() llamaban a
    db.get_pois(categories=...) por separado con los mismos argumentos —
    con esto, la segunda llamada reusa el resultado cacheado de la primera."""
    return _db.get_pois(categories=list(categories))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _fetch_pois_foursquare(_db, categories: tuple):
    """Equivalente a _fetch_pois pero contra pois_foursquare (tabla
    separada — ver nota en database.py). Solo tiene datos si se corrió
    `docker compose --profile foursquare up -d poi-collector-foursquare`
    con FOURSQUARE_API_KEY configurada."""
    return _db.get_pois_foursquare(categories=list(categories))


# Categorías de infraestructura vía Overpass API (OpenStreetMap) — sin API
# key, siempre disponibles si se corrió poi-collector.
POI_CATEGORY_STYLE = {
    "school": {"color": "#3498db", "label": "🎓 Escuelas"},
    "hospital": {"color": "#e74c3c", "label": "🏥 Salud"},
    "mall": {"color": "#9b59b6", "label": "🛍️ Centros comerciales"},
    "business": {"color": "#f39c12", "label": "🏢 Comercios y oficinas"},
    "food_drink": {"color": "#d35400", "label": "🍽️ Restauración y bares"},
    "leisure": {"color": "#c2185b", "label": "🎭 Ocio y cultura"},
    "sport": {"color": "#27ae60", "label": "🏋️ Deporte"},
    # Fase 3: salieron del cajón `business`. Sin entrada aquí, el multiselect del mapa se construye con estas claves
    # y esos 219 POIs dejaban de poder mostrarse; además `recommendation_dashboard.etiqueta_categoria` caía al
    # nombre crudo y la pantalla decía «belleza» y «taller» en vez de un nombre legible. Lo señaló un code-review.
    "belleza": {"color": "#8e44ad", "label": "💅 Peluquería y estética"},
    "taller": {"color": "#7f8c8d", "label": "🔧 Talleres mecánicos"},
    # Fase 2. Hasta ahora el alojamiento solo existía como contexto y no se podía pintar en el mapa de POIs.
    "alojamiento": {"color": "#16a085", "label": "🏨 Alojamiento turístico"},
}

# Categorías de Overpass marcadas por defecto. Las tres más nuevas
# (food_drink/leisure/sport) suman miles de puntos: se ofrecen en el
# selector pero arrancan apagadas, para no cambiar en silencio lo que se ve
# ni recargar el mapa sin que el usuario lo pida.
OVERPASS_DEFAULT_CATEGORIES = ["school", "hospital", "mall", "business"]

# Categorías de negocio vía Foursquare Places API — COMPLEMENTARIAS a las de
# arriba (misma idea: refinan "business"), opcionales, requieren
# FOURSQUARE_API_KEY. Se muestran TODAS las que devuelva Foursquare, sin
# excluir nada — incluye baldes que se solapan a propósito con los de
# Overpass (school/health/mall), para poder comparar cobertura entre
# fuentes si se quiere.
POI_CATEGORY_STYLE_FOURSQUARE = {
    "restaurant": {"color": "#d35400", "label": "🍽️ Restaurantes"},
    "retail": {"color": "#16a085", "label": "🛒 Retail"},
    "services": {"color": "#2c3e50", "label": "💼 Servicios"},
    "entertainment": {"color": "#c2185b", "label": "🎭 Entretenimiento"},
    "school": {"color": "#3498db", "label": "🎓 Escuelas"},
    "health": {"color": "#e74c3c", "label": "🏥 Salud"},
    "mall": {"color": "#9b59b6", "label": "🛍️ Centros comerciales"},
    "other": {"color": "#7f8c8d", "label": "📌 Otros"},
}


# Mapa de calor. Radio y opacidad MEDIDOS en pantalla (no son un punto de partida):
# - `radius` va en píxeles y depende del zoom. El rango útil es 8-12 px a zoom de isla y 10-25 a zoom de zona; 10 es el
#   único valor que sirve en los dos, y el último radio en que los focos se leen como manchas separadas con valle.
# - `opacity` 0,5. A 0,7 el calor dejaba ilegibles los rótulos de la tesela: «Valletta» a 1,6:1 de contraste e
#   «Il-Furjana» a 2,8:1 (sin calor, 7,2:1 y 11,5:1); a 0,5 pasan a 2,6:1 y 2,8:1. Sigue siendo poco bajo calor denso:
#   ESTA CAPA COMPITE CON LOS RÓTULOS DEL MAPA JUSTO DONDE MÁS DENSA ES. Lo que más lava es el color saturado, y
#   por eso la escala se fija abajo.
HEAT_RADIUS_PX = 10
HEAT_OPACITY = 0.5
HEAT_COLORSCALE = "YlOrRd"

# Escala del calor: FIJA en vez de autoescalada. Con autoescala, el pico de cada foco vale el color máximo sea cual sea
# el radio, y un foco de 54 POIs y uno de 18 salían idénticos (con r15, el 43 % de lo coloreado estaba en el tope): la
# capa decía «aquí hay POIs», que ya dicen los pines, y no cuántos, que es lo único que puede añadir.
# Cómo se lee la cifra (comprobado en el código de plotly.js/MapLibre incluido en plotly 6.7.0): sin `z`, cada POI
# pesa 1/(zmax-zmin) y el núcleo de MapLibre aporta, en el centro de un POI, 1/√(2π) ≈ 0,399 de ese peso; las
# aportaciones se suman. Por tanto el color tope se alcanza con zmax·√(2π) POIs COINCIDENTES en el mismo punto. Se
# expresa como recuento: el color satura a partir de HEAT_POIS_PARA_SATURAR POIs en el mismo punto; repartidos dentro
# del radio hacen falta más, porque el núcleo es gaussiano y decae hacia el borde. El valor equivale a zmax≈10, con
# el que se midió que lo saturado baja del 60 % al 12,5 % y aparece jerarquía (Valletta, Msida-Gzira y Sliema).
# Dos hallazgos MEDIDOS en pantalla que no se deducen leyendo el código:
# 1. El calor pierde señal al acercarse, porque `radius` va en píxeles: a zoom 12,3 solo Valletta y Birkirkara quedan
#    naranja; a 13 es un halo difuso; a 15 es casi invisible. Es inherente a un radio en píxeles, no un defecto.
# 2. El color sigue la densidad ESPACIAL, no el recuento bruto: 48 POIs compactos saturan (t=1,36) y 55 repartidos no
#    (t=0,72). Es lo correcto para un mapa de calor, pero NO se lee como «número de POIs» y no hay que documentarlo así.
HEAT_POIS_PARA_SATURAR = 25
HEAT_ZMIN = 0
HEAT_ZMAX = HEAT_POIS_PARA_SATURAR / math.sqrt(2 * math.pi)

# Nombre de la traza de las 7 zonas: el interruptor de rutas lo usa para distinguirla de las líneas de ruta.
NOMBRE_TRAZA_UBICACIONES = "Ubicaciones"


def _delay_color(delay) -> str:
    """Colorea la ruta según el retraso medio (última hora)."""
    if delay is None or pd.isna(delay):
        return "#95a5a6"  # gris: sin dato reciente
    if delay <= 1:
        return "#2ecc71"  # verde: flujo libre
    if delay <= 4:
        return "#f1c40f"  # amarillo: moderado
    return "#e74c3c"  # rojo: denso


def render_route_map(db, selected_routes):
    """Construye la figura con las ubicaciones y las rutas coloreadas por su
    estado actual. No dibuja el gráfico — devuelve el `Figure` para que el
    caller pueda añadir capas adicionales (ej. POIs) antes de renderizarlo."""
    fig = go.Figure()

    stats_df = _fetch_all_routes_statistics(db, hours=1)
    stats_by_route = {(row["origin"], row["destination"]): row for _, row in stats_df.iterrows()}

    for origin, destination in selected_routes:
        if origin not in LOCATIONS or destination not in LOCATIONS:
            continue
        o = LOCATIONS[origin]
        d = LOCATIONS[destination]

        row = stats_by_route.get((origin, destination))
        delay = row["avg_delay"] if row is not None else None
        travel_time = row["avg_travel_time"] if row is not None else None
        color = _delay_color(delay)
        delay_txt = f"{delay:.1f} min" if delay is not None and not pd.isna(delay) else "sin dato"
        time_txt = f"{travel_time:.1f} min" if travel_time is not None and not pd.isna(travel_time) else "sin dato"

        fig.add_trace(
            go.Scattermap(
                mode="lines",
                lon=[o.longitude, d.longitude],
                lat=[o.latitude, d.latitude],
                line=dict(width=4, color=color),
                name=f"{origin} → {destination}",
                showlegend=False,
                hovertemplate=(
                    f"<b>{origin} → {destination}</b><br>"
                    f"Tiempo de viaje (1h): {time_txt}<br>"
                    f"Retraso (1h): {delay_txt}<extra></extra>"
                ),
            )
        )

    location_names = list(LOCATIONS.keys())
    fig.add_trace(
        go.Scattermap(
            mode="markers+text",
            lon=[LOCATIONS[n].longitude for n in location_names],
            lat=[LOCATIONS[n].latitude for n in location_names],
            marker=dict(size=13, color="#2c3e50"),
            text=location_names,
            textposition="top right",
            # Color ABSOLUTO a propósito: el texto se dibuja sobre las teselas de open-street-map, que son claras
            # con el tema oscuro y con el claro. Heredar el de la plantilla (casi blanco) lo hace desaparecer; no
            # "arreglarlo" quitándolo. Peso alto para que se recorte contra las calles.
            textfont=dict(size=13, color=TEXTO_SOBRE_MAPA, weight=700),
            name=NOMBRE_TRAZA_UBICACIONES,
            showlegend=False,
            hoverinfo="text",
        )
    )

    center_lat = sum(loc.latitude for loc in LOCATIONS.values()) / len(LOCATIONS)
    center_lon = sum(loc.longitude for loc in LOCATIONS.values()) / len(LOCATIONS)

    fig.update_layout(
        map=dict(
            style="open-street-map",
            center=dict(lat=center_lat, lon=center_lon),
            zoom=11.5,
        ),
        height=600,
        margin=dict(l=0, r=0, t=0, b=0),
        # Par completo y absoluto. Con solo el fondo fijado, el texto heredaba el casi blanco del tema oscuro: era
        # blanco sobre blanco. Lo que hace válido fijar los dos a mano es que el recuadro APORTA SU PROPIO FONDO
        # claro, así que no depende del tema que haya detrás (medido: 13:1 en tema oscuro). El borde solo se aprecia
        # en tema claro; en el oscuro se funde con el fondo de la página, y se deja porque ahí no estorba.
        legend=dict(
            bgcolor="rgba(255,255,255,0.85)",
            bordercolor=TEXTO_SOBRE_MAPA,
            borderwidth=1,
            font=dict(color=TEXTO_SOBRE_MAPA),
        ),
    )

    return fig


def _pois_de_la_fuente(db, selected_categories, source):
    """(POIs, estilos) de la fuente y categorías elegidas, o (None, None) si no hay nada que leer.

    Es el ÚNICO sitio que lee los POIs del mapa: los pines y el mapa de calor pasan por aquí, y por eso no pueden
    divergir en fuente ni en categorías (el usuario las elige una vez y decide cómo verlas)."""
    if not selected_categories or source not in ("overpass", "foursquare"):
        return None, None
    categories = tuple(sorted(selected_categories))
    if source == "overpass":
        return _fetch_pois(db, categories), POI_CATEGORY_STYLE
    return _fetch_pois_foursquare(db, categories), POI_CATEGORY_STYLE_FOURSQUARE


def render_heat_layer(fig, db, selected_categories, source):
    """Añade el mapa de calor: una sola traza de densidad con los MISMOS POIs que los pines.

    Por qué existe y no es decorativa: `business` tiene 2.039 POIs y `food_drink` 1.153, de 4.032 en total. A zoom de
    isla eso no son pines, es una mancha, y una revisión anterior ya constató que los puntos tapan los rótulos del
    mapa. Una capa de densidad es la respuesta estándar al solapamiento.

    Sin `z`: cada POI cuenta uno; no hay magnitud que ponderar, solo cuántos hay cerca."""
    pois_df, _ = _pois_de_la_fuente(db, selected_categories, source)
    if pois_df is None or pois_df.empty:
        return
    fig.add_trace(
        go.Densitymap(
            lon=pois_df["longitude"],
            lat=pois_df["latitude"],
            radius=HEAT_RADIUS_PX,
            colorscale=HEAT_COLORSCALE,
            opacity=HEAT_OPACITY,
            zmin=HEAT_ZMIN,
            zmax=HEAT_ZMAX,
            showscale=False,
            name="Densidad de POIs",
            hoverinfo="skip",
        )
    )


def render_poi_layer(fig, db, selected_categories, source):
    """Añade una capa de marcadores de infraestructura (una traza por
    categoría, para que cada una aparezca como entrada independiente en la
    leyenda y se pueda ocultar/mostrar con un clic).

    `source` ("overpass" o "foursquare") decide de qué tabla se lee, de forma
    EXPLÍCITA. Antes la fuente se deducía del nombre de la categoría, pero
    `school` y `mall` existen en los dos catálogos: al elegir una fuente
    también se dibujaban esas dos categorías de la otra, y el selector "una
    fuente u otra" no aislaba del todo."""
    pois_df, styles = _pois_de_la_fuente(db, selected_categories, source)
    if pois_df is None or pois_df.empty:
        return

    for category, group in pois_df.groupby("category"):
        style = styles.get(category, {"color": "#7f8c8d", "label": category})
        fig.add_trace(
            go.Scattermap(
                mode="markers",
                lon=group["longitude"],
                lat=group["latitude"],
                marker=dict(size=8, color=style["color"], opacity=0.85),
                name=style["label"],
                text=group["name"],
                hovertemplate=f"<b>%{{text}}</b><br>{style['label']}<extra></extra>",
            )
        )


def render_route_status_table(db, selected_routes):
    """Tabla con el estado actual (última hora) de las rutas seleccionadas."""
    stats_df = _fetch_all_routes_statistics(db, hours=1)
    stats_by_route = {(row["origin"], row["destination"]): row for _, row in stats_df.iterrows()}

    rows = []
    for origin, destination in selected_routes:
        row_stats = stats_by_route.get((origin, destination))
        delay = row_stats["avg_delay"] if row_stats is not None else None
        travel_time = row_stats["avg_travel_time"] if row_stats is not None else None

        if delay is None or pd.isna(delay):
            status = "⚪ Sin dato"
        elif delay <= 1:
            status = "🟢 Flujo libre"
        elif delay <= 4:
            status = "🟡 Moderado"
        else:
            status = "🔴 Denso"

        rows.append(
            {
                "Ruta": f"{origin} → {destination}",
                "Estado": status,
                "Tiempo de viaje (1h)": (
                    f"{travel_time:.1f} min" if travel_time is not None and not pd.isna(travel_time) else "Sin dato"
                ),
                "Retraso (1h)": f"{delay:.1f} min" if delay is not None and not pd.isna(delay) else "Sin dato",
            }
        )

    if rows:
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    else:
        st.info("Selecciona al menos una ruta para ver su estado.")


def _aplicar_capa(fig, nombre, aplicar):
    """Aplica una capa opcional a una COPIA de la figura. Devuelve (figura, error): si la capa falla, la figura sigue
    siendo la de antes (sin restos de una capa a medias) y el error se devuelve para avisar."""
    capa = go.Figure(fig)
    try:
        aplicar(capa)
        return capa, None
    except Exception as e:
        logger.exception(f"Falló {nombre} del mapa de Maps")
        return fig, e


def render_map_section(
    db, selected_routes, poi_labels, poi_source_key, mostrar_rutas=True, mostrar_pines=True, mostrar_calor=False
):
    """El mapa con tres capas independientes (rutas, pines de POIs, mapa de calor) y la leyenda de colores de las rutas.

    Por defecto se ve lo de siempre (rutas y pines) y el calor, apagado: nadie debe encontrar la pantalla distinta sin
    tocarla. Los POIs de pines y calor salen de la misma fuente y categorías.

    NO hay capa coroplética de celdas, y no es un olvido: las celdas llevan valores de lentes calculadas para un
    perfil de negocio, y Maps no tiene contexto de perfil. Traerla obligaría a duplicar aquí el selector de categoría
    de la pantalla de Recomendación, donde el coroplético ya existe.

    Las capas de POIs son opcionales: si una falla, el resto del mapa se dibuja igualmente y se avisa. Cada una se
    aplica a una copia de la figura para que una capa a medias no quede mezclada con el mapa."""
    fig = render_route_map(db, selected_routes)
    if not mostrar_rutas:
        # Solo se retiran las líneas de ruta. Las ubicaciones se quedan siempre, como el mapa base: son las 7 zonas,
        # el marco de referencia y la unidad de análisis del proyecto; sin ellas el mapa no tendría ningún rótulo.
        fig.data = tuple(t for t in fig.data if t.name == NOMBRE_TRAZA_UBICACIONES)

    avisos = []
    if mostrar_calor:
        nombre = "la capa del mapa de calor"
        fig, error = _aplicar_capa(fig, nombre, lambda f: render_heat_layer(f, db, poi_labels, poi_source_key))
        if error is not None:
            avisos.append((nombre, error))
    if mostrar_pines:
        nombre = "la capa de infraestructura"
        fig, error = _aplicar_capa(fig, nombre, lambda f: render_poi_layer(f, db, poi_labels, poi_source_key))
        if error is not None:
            avisos.append((nombre, error))

    st.plotly_chart(fig, width="stretch")
    # Se basa en los interruptores, no en las trazas: las ubicaciones siempre están, así que la figura nunca queda vacía.
    if not (mostrar_rutas or mostrar_pines or mostrar_calor):
        st.info("No hay ninguna capa que mostrar: enciende rutas, pines o mapa de calor.")
    elif mostrar_calor and poi_source_key not in ("overpass", "foursquare"):
        # Una pantalla que no muestra algo tiene que decir por qué; y faltar la fuente y faltar una categoría son
        # acciones distintas, así que son avisos distintos.
        st.info("El mapa de calor necesita una fuente de infraestructura: elige Overpass o Foursquare arriba.")
    elif mostrar_calor and not poi_labels:
        st.info("El mapa de calor necesita al menos una categoría: marca alguna en «Categorías a mostrar».")
    elif mostrar_pines and poi_source_key in ("overpass", "foursquare") and not poi_labels:
        # Solo se avisa cuando hay fuente y se quedó sin categorías. Con «Ninguna» los pines siguen sin avisar: antes era
        # el estado por defecto y avisar habría cambiado la pantalla; ahora hay que elegirlo a mano y quizá convenga
        # avisar también ahí (queda fuera de este cambio).
        st.info("Has elegido una fuente pero ninguna categoría: marca alguna para ver los pines.")
    if mostrar_pines and mostrar_calor:
        # Los pines van encima del calor a propósito (son la información precisa; el calor encima los lavaría), así que
        # a zoom de isla el calor queda tapado y el mapa parece igual con y sin él. Hay que decir que no es un fallo.
        # La cifra es el recuento REAL de lo que se dibuja (el mismo conjunto de los pines), nunca una escrita a mano:
        # depende de la fuente y de las categorías elegidas. Sin POIs que contar, la frase va sin número.
        pois_df, _ = _pois_de_la_fuente(db, poi_labels, poi_source_key)
        n_pois = 0 if pois_df is None else len(pois_df)
        pois_txt = f"los {n_pois:,} POIs".replace(",", ".") if n_pois else "los POIs"
        st.caption(
            f"Pines y calor sirven a zooms distintos, no se tapan por error. A zoom de isla {pois_txt} de las "
            "categorías elegidas pueden solaparse hasta formar una mancha y tapar los rótulos de las zonas: apaga los "
            "pines para leer la densidad. Al acercarte, el calor se diluye (su radio es fijo en píxeles) y los pines "
            "vuelven a ser legibles."
        )
    for nombre, error in avisos:
        st.warning(
            f"No se pudo dibujar {nombre}; el resto del mapa se muestra sin esa capa. "
            f"({type(error).__name__}: {error})"
        )

    st.caption(
        "🟢 Flujo libre (≤1 min de retraso) · 🟡 Moderado (1-4 min) · "
        "🔴 Denso (>4 min) · ⚪ Sin datos en la última hora"
    )


def render_poi_summary(db, poi_source, poi_labels):
    """Cuántos elementos de la fuente elegida hay y cuándo se actualizaron (o cómo cargarlos si no hay)."""
    if poi_source == "Overpass (OSM)" and poi_labels:
        pois_df = _fetch_pois(db, tuple(sorted(poi_labels)))
        if pois_df.empty:
            st.info(
                "No hay datos de infraestructura (Overpass) todavía. Ejecuta "
                "`python -m src.poi_extraction` para cargarlos (no requiere API key)."
            )
        else:
            last_update = pd.to_datetime(pois_df["updated_at"]).max()
            st.caption(
                f"📍 {len(pois_df)} elementos de Overpass · "
                f"Última actualización: {last_update.strftime('%Y-%m-%d %H:%M UTC')} "
                "(se refresca automáticamente cada semana vía `src/poi_extraction.py`)"
            )

    elif poi_source == "Foursquare" and poi_labels:
        pois_fsq_df = _fetch_pois_foursquare(db, tuple(sorted(poi_labels)))
        if pois_fsq_df.empty:
            st.info(
                "No hay datos de Foursquare todavía. Requiere `FOURSQUARE_API_KEY` en `.env` "
                "y correr el servicio opcional: "
                "`docker compose --profile foursquare up -d poi-collector-foursquare` "
                "(o `python -m src.poi_extraction_foursquare` fuera de Docker)."
            )
        else:
            last_update_fsq = pd.to_datetime(pois_fsq_df["updated_at"]).max()
            st.caption(
                f"🍽️ {len(pois_fsq_df)} POIs de Foursquare (todas las categorías, sin filtrar) · "
                f"Última actualización: {last_update_fsq.strftime('%Y-%m-%d %H:%M UTC')}"
            )


def _aislar(nombre: str, render) -> None:
    """Ejecuta una sección de Maps; si falla, el error queda en su sitio y las demás secciones siguen."""
    render_aislado(nombre, render, logger, ambito="Maps")


def main():
    """Maps dashboard main function."""
    st.set_page_config(page_title="Maps Dashboard", layout="wide")

    st.markdown("# 🗺️ Mapa de Rutas")
    st.markdown("Visualización geográfica de las rutas monitorizadas y su estado de tráfico actual")
    st.caption(
        "Retraso y tiempo de viaje de las rutas: solo mediciones de TomTom de la última hora. "
        "OpenRouteService no mide tráfico y no entra en estas cifras."
    )

    db = get_database()

    # wrap=True: desde Streamlit 1.63, un multiselect o una casilla puestos directamente en una columna no saltan de línea
    # (se veían 3 de las 12 rutas y «Pines de infraestr...»). El `st.radio` de la segunda columna no lleva el parámetro
    # porque en la 1.69 no lo tiene.
    col1, col2 = st.columns(2)
    with col1:
        route_labels = [f"{origin} → {destination}" for origin, destination in ROUTES]
        selected_labels = st.multiselect(
            "Rutas a mostrar",
            route_labels,
            default=route_labels,
            wrap=True,
        )
        selected_routes = [ROUTES[route_labels.index(label)] for label in selected_labels]

    with col2:
        poi_source = st.radio(
            "Fuente de infraestructura",
            ["Ninguna", "Overpass (OSM)", "Foursquare"],
            # Arranca en Overpass: con «Ninguna» las casillas de pines y de calor no dibujaban nada y el mapa de calor
            # era invisible por defecto. Overpass no pide clave, así que es la fuente que siempre se puede ofrecer.
            index=1,
            horizontal=True,
        )

        if poi_source == "Overpass (OSM)":
            poi_labels = st.multiselect(
                "Categorías a mostrar",
                list(POI_CATEGORY_STYLE.keys()),
                default=OVERPASS_DEFAULT_CATEGORIES,
                format_func=lambda c: POI_CATEGORY_STYLE[c]["label"],
                wrap=True,
            )
        elif poi_source == "Foursquare":
            poi_labels = st.multiselect(
                "Categorías a mostrar",
                list(POI_CATEGORY_STYLE_FOURSQUARE.keys()),
                default=list(POI_CATEGORY_STYLE_FOURSQUARE.keys()),
                format_func=lambda c: POI_CATEGORY_STYLE_FOURSQUARE[c]["label"],
                wrap=True,
            )
        else:
            poi_labels = []

    poi_source_key = {"Overpass (OSM)": "overpass", "Foursquare": "foursquare"}.get(poi_source)

    # Interruptores de capa: casillas independientes (no un radio) para poder combinarlas. El calor nace apagado.
    capa1, capa2, capa3 = st.columns(3)
    mostrar_rutas = capa1.checkbox("Rutas por retraso", value=True, wrap=True)
    mostrar_pines = capa2.checkbox("Pines de infraestructura", value=True, wrap=True)
    mostrar_calor = capa3.checkbox(
        "Mapa de calor de infraestructura",
        value=False,
        wrap=True,
        help="Densidad de los mismos POIs que los pines (misma fuente y categorías). Útil donde los pines se solapan.",
    )

    # Cada sección va aislada: si una falla (una consulta, el mapa), las demás se siguen viendo.
    _aislar(
        "Mapa de rutas",
        lambda: render_map_section(
            db, selected_routes, poi_labels, poi_source_key, mostrar_rutas, mostrar_pines, mostrar_calor
        ),
    )
    _aislar("Resumen de infraestructura", lambda: render_poi_summary(db, poi_source, poi_labels))

    st.divider()

    st.subheader("📊 Estado actual por ruta")
    _aislar("Estado actual por ruta", lambda: render_route_status_table(db, selected_routes))


if __name__ == "__main__":
    main()
