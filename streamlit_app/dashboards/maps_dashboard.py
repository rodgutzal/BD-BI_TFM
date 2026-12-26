"""Maps dashboard: visualización geográfica de las rutas monitorizadas."""

import logging
import math
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.colors import sample_colorscale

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
def _fetch_weekday_hour_speed(_db):
    """Velocidad por ruta, día y hora. Solo TomTom, por lo mismo que las estadísticas de ruta."""
    return _db.get_route_weekday_hour_speed(fuente=FUENTE_TRAFICO)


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

# Reborde oscuro bajo cada línea de ruta, en las dos métricas. El color de la línea no basta para verla sobre las
# teselas: el punto medio de `RdYlGn` es casi blanco (1,12:1 de contraste) y el amarillo y el verde del retraso tampoco
# llegan a 2:1. Cambiar de escala no lo arregla (toda escala secuencial es clara en un extremo); el contorno sí, y no
# toca lo que el color significa. El nombre permite distinguirlo de la línea de color.
NOMBRE_TRAZA_REBORDE = "Reborde de ruta"
ANCHO_RUTA = 4
ANCHO_REBORDE = ANCHO_RUTA + 4  # 2 px visibles a cada lado


COLOR_SIN_DATO = "#95a5a6"  # gris: sin dato en la ventana; no debe confundirse con «lenta»

# RdYlGn SIN invertir: aquí la métrica es velocidad, donde más es MEJOR (verde). El heatmap de Operations usa
# `RdYlGn_r` porque pinta tiempo de viaje, donde más es peor: no copiarlo aquí.
ESCALA_VELOCIDAD = "RdYlGn"

# Orden de las filas del mapa de calor: (código de `strftime('%w')`, rótulo), de lunes a domingo.
DIAS_SEMANA = [(1, "Lun"), (2, "Mar"), (3, "Mié"), (4, "Jue"), (5, "Vie"), (6, "Sáb"), (0, "Dom")]


def _hay_dato(valor) -> bool:
    return valor is not None and not pd.isna(valor)


def _escala_velocidad(velocidades):
    """(mínimo, máximo) de las velocidades con dato, o None si no hay ninguna.

    Se calcula al vuelo sobre lo cargado y no con umbrales escritos: un corte fijo elegido mirando la distribución de
    TomTom sería versionar un cuantil suyo (docs/ANALITICA_MOVILIDAD.md §2.3)."""
    validas = [v for v in velocidades if _hay_dato(v)]
    return (min(validas), max(validas)) if validas else None


def _color_velocidad(velocidad, escala) -> str:
    """Color relativo dentro de `escala`. Con un solo valor distinto (una ruta, o todas iguales) no hay «lenta» ni
    «rápida», así que va el color intermedio."""
    if escala is None or not _hay_dato(velocidad):
        return COLOR_SIN_DATO
    minimo, maximo = escala
    posicion = 0.5 if maximo == minimo else (velocidad - minimo) / (maximo - minimo)
    return sample_colorscale(ESCALA_VELOCIDAD, [min(max(posicion, 0.0), 1.0)])[0]


def _estado_retraso(delay) -> str:
    """Estado de la tabla, con los mismos cortes que `_delay_color`."""
    if not _hay_dato(delay):
        return "⚪ Sin dato"
    if delay <= 1:
        return "🟢 Flujo libre"
    if delay <= 4:
        return "🟡 Moderado"
    return "🔴 Denso"


def _delay_color(delay) -> str:
    """Colorea la ruta según el retraso medio (última hora)."""
    if delay is None or pd.isna(delay):
        return COLOR_SIN_DATO
    if delay <= 1:
        return "#2ecc71"  # verde: flujo libre
    if delay <= 4:
        return "#f1c40f"  # amarillo: moderado
    return "#e74c3c"  # rojo: denso


def _escala_de_las_rutas(stats_by_route: dict):
    """La escala se toma sobre TODAS las rutas monitorizadas, no sobre las marcadas: así quitar una ruta del selector
    no cambia el color de las demás."""
    return _escala_velocidad(stats_by_route[r]["avg_speed"] for r in ROUTES if r in stats_by_route)


def _leyenda_retraso(periodo: str, escala) -> str:
    return (
        "🟢 Flujo libre (≤1 min de retraso) · 🟡 Moderado (1-4 min) · "
        "🔴 Denso (>4 min) · ⚪ Sin datos en la última hora"
    )


def _leyenda_velocidad(periodo: str, escala) -> str:
    if escala is None:
        return f"Velocidad media {periodo}: ⚪ ninguna ruta tiene datos en ese periodo."
    minimo, maximo = escala
    sin_dato = "⚪ Sin datos en ese periodo"
    if minimo == maximo:
        return (
            f"Velocidad media {periodo}: todas las rutas con dato coinciden en {minimo:.1f} km/h, "
            f"color intermedio · {sin_dato}"
        )
    if f"{minimo:.1f}" == f"{maximo:.1f}":
        # Los extremos difieren, pero menos de lo que enseña un decimal. El color sí los separa —rojo y verde plenos,
        # porque la escala es relativa—, así que un pie de «la más lenta (30.0) → la más rápida (30.0)» se
        # contradiría consigo mismo. Se dice lo que de verdad está pasando.
        return (
            f"Velocidad media {periodo}: todas las rutas con dato están en {minimo:.1f} km/h. El color separa "
            f"diferencias menores de 0,1 km/h, así que aquí no distingue tráfico · {sin_dato}"
        )
    return (
        f"Velocidad media {periodo}: 🔴 la más lenta ({minimo:.1f} km/h) → 🟢 la más rápida ({maximo:.1f} km/h) · "
        f"{sin_dato}. Escala relativa entre las rutas monitorizadas: se recalcula al actualizarse la pantalla, con "
        "datos que pueden tener hasta un minuto."
    )


# Qué se puede pintar sobre las rutas. Es la ÚNICA fuente de la ventana, los rótulos y el COMPORTAMIENTO de cada
# métrica (columna, color, leyenda, estado, aviso): mapa, hover, tabla y leyenda leen de aquí y ninguno pregunta por el
# nombre de la métrica, para que no puedan repartirse de forma distinta y decir una cosa mientras otro enseña otra.
#
# La velocidad media usa 7 días y no la hora del retraso: una hora de mediciones no es una «media», y dependería de la
# hora a la que se abra la pantalla. Siete días son el ciclo semanal entero más corto: cada hora del día y cada día de
# la semana entran una vez, y sigue siendo reciente.
METRICA_POR_DEFECTO = "retraso"
METRICAS = {
    "retraso": {
        "opcion": "Retraso de la última hora",
        "horas": 1,
        "sufijo": "1h",
        "periodo": "de la última hora",
        "fuente": "Retraso y tiempo de viaje de las rutas: solo mediciones de TomTom de la última hora.",
        "tabla": "📊 Estado actual por ruta",
        # Nombre de la sección para el aislamiento de errores: si la tabla falla, el aviso debe nombrar la que el
        # usuario está viendo, no la del otro modo. Va aquí y no derivado del subtítulo, que lleva emoji.
        "seccion": "Estado actual por ruta",
        "columna": "avg_delay",
        "rotulo": "Retraso",
        "unidad": "min",
        "escala": lambda stats: None,  # cortes fijos: no depende de lo cargado
        "color": lambda valor, escala: _delay_color(valor),
        "leyenda": _leyenda_retraso,
        "estado": _estado_retraso,
        "aviso": None,
    },
    "velocidad": {
        "opcion": "Velocidad media",
        "horas": 24 * 7,
        "sufijo": "7 días",
        "periodo": "de los últimos 7 días",
        "fuente": "Velocidad media y tiempo de viaje de las rutas: solo mediciones de TomTom de los últimos 7 días.",
        "tabla": "📊 Velocidad media por ruta",
        "seccion": "Velocidad media por ruta",
        "columna": "avg_speed",
        "rotulo": "Velocidad media",
        "unidad": "km/h",
        "escala": _escala_de_las_rutas,
        "color": _color_velocidad,
        "leyenda": _leyenda_velocidad,
        # Sin estado: serían cortes fijos de velocidad y no se fija ninguno (ver `_escala_velocidad`).
        "estado": None,
        # Junto al selector y no al pie: es al cambiar de métrica cuando aparecen rojos sobre el mismo mapa y se leen
        # como «ahora hay atasco».
        #
        # «Si aparece» y no «marca»: con ninguna ruta con dato, o con todas iguales, no hay rojo en pantalla. Se
        # condiciona el texto en vez de condicionar el aviso porque decidirlo exigiría consultar la base aquí, en la
        # zona de controles, que NO está aislada: un fallo de consulta tumbaría la pantalla entera en vez de una sección.
        "aviso": "**Aquí el rojo no es atasco:** si aparece, marca la ruta más lenta de las monitorizadas.",
    },
}


def _estadisticas_por_ruta(db, metrica: str) -> dict:
    stats_df = _fetch_all_routes_statistics(db, hours=METRICAS[metrica]["horas"])
    return {(row["origin"], row["destination"]): row for _, row in stats_df.iterrows()}


def _leyenda(db, metrica: str) -> str:
    """Pie que explica los colores de las rutas para la métrica que se está pintando."""
    m = METRICAS[metrica]
    return m["leyenda"](m["periodo"], m["escala"](_estadisticas_por_ruta(db, metrica)))


def render_route_map(db, selected_routes, metrica=METRICA_POR_DEFECTO):
    """Construye la figura con las ubicaciones y las rutas coloreadas por la
    métrica elegida (ver METRICAS). No dibuja el gráfico — devuelve el `Figure`
    para que el caller pueda añadir capas adicionales (ej. POIs) antes de
    renderizarlo."""
    fig = go.Figure()

    m = METRICAS[metrica]
    stats_by_route = _estadisticas_por_ruta(db, metrica)
    sufijo = m["sufijo"]
    escala = m["escala"](stats_by_route)

    rebordes, lineas = [], []
    for origin, destination in selected_routes:
        if origin not in LOCATIONS or destination not in LOCATIONS:
            continue
        o = LOCATIONS[origin]
        d = LOCATIONS[destination]

        row = stats_by_route.get((origin, destination))
        travel_time = row["avg_travel_time"] if row is not None else None
        time_txt = f"{travel_time:.1f} min" if _hay_dato(travel_time) else "sin dato"
        valor = row[m["columna"]] if row is not None else None
        valor_txt = f"{valor:.1f} {m['unidad']}" if _hay_dato(valor) else "sin dato"
        puntos = dict(mode="lines", lon=[o.longitude, d.longitude], lat=[o.latitude, d.latitude], showlegend=False)

        # También las grises (sin dato): sin contorno serían las únicas que flotan. `skip` deja el hover a la de color.
        rebordes.append(
            go.Scattermap(
                **puntos,
                line=dict(width=ANCHO_REBORDE, color=TEXTO_SOBRE_MAPA),
                name=NOMBRE_TRAZA_REBORDE,
                hoverinfo="skip",
            )
        )
        lineas.append(
            go.Scattermap(
                **puntos,
                line=dict(width=ANCHO_RUTA, color=m["color"](valor, escala)),
                name=f"{origin} → {destination}",
                hovertemplate=(
                    f"<b>{origin} → {destination}</b><br>"
                    f"Tiempo de viaje ({sufijo}): {time_txt}<br>"
                    f"{m['rotulo']} ({sufijo}): {valor_txt}<extra></extra>"
                ),
            )
        )

    # Todos los rebordes ANTES que todas las líneas: intercalados, el contorno de una ruta taparía el color de las que
    # cruza o comparte trazado.
    fig.add_traces(rebordes + lineas)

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


def render_route_status_table(db, selected_routes, metrica=METRICA_POR_DEFECTO):
    """Tabla de las rutas seleccionadas con la misma métrica y ventana que el mapa.

    Solo lleva columna «Estado» la métrica que declara uno en METRICAS."""
    m = METRICAS[metrica]
    stats_by_route = _estadisticas_por_ruta(db, metrica)
    sufijo = m["sufijo"]

    rows = []
    for origin, destination in selected_routes:
        row_stats = stats_by_route.get((origin, destination))
        travel_time = row_stats["avg_travel_time"] if row_stats is not None else None
        valor = row_stats[m["columna"]] if row_stats is not None else None
        ruta = {"Ruta": f"{origin} → {destination}"}
        tiempo = {f"Tiempo de viaje ({sufijo})": f"{travel_time:.1f} min" if _hay_dato(travel_time) else "Sin dato"}
        medida = {f"{m['rotulo']} ({sufijo})": f"{valor:.1f} {m['unidad']}" if _hay_dato(valor) else "Sin dato"}

        if m["estado"] is None:
            rows.append({**ruta, **medida, **tiempo})
        else:
            rows.append({**ruta, "Estado": m["estado"](valor), **tiempo, **medida})

    if rows:
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    else:
        st.info("Selecciona al menos una ruta para ver su estado.")


def render_speed_heatmap(db, ruta):
    """Mapa de calor día × hora (UTC) de la velocidad media de un corredor (una ruta, con su sentido).

    Las celdas sin mediciones van vacías (NaN), nunca a 0: 0 km/h diría «parado», que es lo contrario de «no se sabe».
    La escala la calcula plotly con las celdas de este corredor, sin cortes escritos (ver `_escala_velocidad`)."""
    origin, destination = ruta
    df = _fetch_weekday_hour_speed(db)
    if not df.empty:
        df = df[(df["origin"] == origin) & (df["destination"] == destination)]
    if df.empty:
        st.info(f"No hay mediciones de velocidad de TomTom para {origin} → {destination}.")
        return

    codigos = [codigo for codigo, _ in DIAS_SEMANA]

    def rejilla(columna):
        return df.pivot(index="weekday", columns="hour", values=columna).reindex(index=codigos, columns=range(24))

    fig = go.Figure(
        go.Heatmap(
            z=rejilla("avg_speed").to_numpy(),
            x=[f"{h:02d}:00" for h in range(24)],
            y=[rotulo for _, rotulo in DIAS_SEMANA],
            customdata=rejilla("measurements").to_numpy(),
            colorscale=ESCALA_VELOCIDAD,
            colorbar=dict(title="km/h"),
            hoverongaps=False,
            xgap=1,
            ygap=1,
            hovertemplate=(
                "%{y} %{x} UTC<br>Velocidad media: %{z:.1f} km/h<br>Mediciones: %{customdata:.0f}<extra></extra>"
            ),
        )
    )
    fig.update_layout(
        xaxis_title="Hora UTC",
        yaxis=dict(title="Día (UTC)", autorange="reversed"),  # lunes arriba
        height=350,
        margin=dict(l=0, r=0, t=10, b=0),
    )
    st.plotly_chart(fig, width="stretch")

    desde = df["first_measurement"].min()[:10]
    hasta = df["last_measurement"].max()[:10]
    st.caption(
        f"Solo mediciones de TomTom, todo el histórico disponible de este corredor ({desde} a {hasta}). "
        "Día y hora son UTC: Malta va una hora por delante en invierno (UTC+1) y dos en verano (UTC+2), así que la "
        "casilla de las 06:00 son las 07:00 u 08:00 de allí. Verde es más rápido; la escala es relativa a este "
        "corredor y no sirve para comparar colores entre corredores. Una casilla vacía es una hora sin mediciones; "
        "al pasar por encima de las demás se ve cuántas hay detrás: con una o dos, la media es poco firme."
    )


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
    db,
    selected_routes,
    poi_labels,
    poi_source_key,
    mostrar_rutas=True,
    mostrar_pines=True,
    mostrar_calor=False,
    metrica=METRICA_POR_DEFECTO,
):
    """El mapa con tres capas independientes (rutas, pines de POIs, mapa de calor) y la leyenda de colores de las rutas.

    Por defecto se ve lo de siempre (rutas y pines) y el calor, apagado: nadie debe encontrar la pantalla distinta sin
    tocarla. Los POIs de pines y calor salen de la misma fuente y categorías.

    NO hay capa coroplética de celdas, y no es un olvido: las celdas llevan valores de lentes calculadas para un
    perfil de negocio, y Maps no tiene contexto de perfil. Traerla obligaría a duplicar aquí el selector de categoría
    de la pantalla de Recomendación, donde el coroplético ya existe.

    Las capas de POIs son opcionales: si una falla, el resto del mapa se dibuja igualmente y se avisa. Cada una se
    aplica a una copia de la figura para que una capa a medias no quede mezclada con el mapa."""
    fig = render_route_map(db, selected_routes, metrica)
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

    # Sin líneas en el mapa no hay colores que explicar.
    if mostrar_rutas:
        st.caption(_leyenda(db, metrica))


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
    st.markdown("Visualización geográfica de las rutas monitorizadas: estado del tráfico y velocidad")
    # Hueco: el aviso de fuente depende de la métrica, que se elige más abajo, y debe seguir saliendo bajo el título.
    aviso_fuente = st.empty()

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
        metrica = st.selectbox(
            "Colorear por",
            list(METRICAS),
            index=list(METRICAS).index(METRICA_POR_DEFECTO),
            format_func=lambda m: METRICAS[m]["opcion"],
        )
        # Hueco: el aviso depende además de la casilla «Rutas», que se dibuja más abajo, y debe salir junto al selector.
        aviso_metrica = st.empty()
    aviso_fuente.caption(f"{METRICAS[metrica]['fuente']} OpenRouteService no mide tráfico y no entra en estas cifras.")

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
    mostrar_rutas = capa1.checkbox("Rutas", value=True, wrap=True)
    mostrar_pines = capa2.checkbox("Pines de infraestructura", value=True, wrap=True)
    mostrar_calor = capa3.checkbox(
        "Mapa de calor de infraestructura",
        value=False,
        wrap=True,
        help="Densidad de los mismos POIs que los pines (misma fuente y categorías). Útil donde los pines se solapan.",
    )

    # Solo si hay rutas pintadas, por lo mismo que el pie de leyenda: sin la capa no hay colores que malinterpretar, y
    # avisar sobre un rojo que no está en pantalla manda a buscarlo. `markdown` y no `caption`: el texto atenuado no
    # llega a 4,5:1 en tema claro y este aviso no puede perderse.
    if mostrar_rutas and METRICAS[metrica]["aviso"]:
        aviso_metrica.markdown(METRICAS[metrica]["aviso"])

    # Cada sección va aislada: si una falla (una consulta, el mapa), las demás se siguen viendo.
    _aislar(
        "Mapa de rutas",
        lambda: render_map_section(
            db, selected_routes, poi_labels, poi_source_key, mostrar_rutas, mostrar_pines, mostrar_calor, metrica
        ),
    )
    _aislar("Resumen de infraestructura", lambda: render_poi_summary(db, poi_source, poi_labels))

    st.divider()

    st.subheader(METRICAS[metrica]["tabla"])
    _aislar(METRICAS[metrica]["seccion"], lambda: render_route_status_table(db, selected_routes, metrica))

    st.divider()

    st.subheader("🕒 Velocidad media por día y hora")
    if not selected_routes:
        st.info("Selecciona al menos una ruta para ver su patrón por día y hora.")
        return
    # El selector va fuera del aislamiento, como los demás controles (ver el límite descrito en `render_aislado`).
    corredor = st.selectbox("Corredor", selected_routes, format_func=lambda r: f"{r[0]} → {r[1]}")
    _aislar("Velocidad por día y hora", lambda: render_speed_heatmap(db, corredor))


if __name__ == "__main__":
    main()
