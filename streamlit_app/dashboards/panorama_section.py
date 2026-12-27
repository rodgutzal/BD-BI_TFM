"""Panorama por celda de 250 m (fase 2b de docs/DISENO_ML_RECOMENDACION.md), dentro de la pantalla de Recomendación.

Muestra las tres lentes —competencia, mercado consumidor y proveedores— por separado, sobre un mapa, con la ficha de
cada celda y los controles para ajustar el perfil del negocio. NO hay puntaje combinado, y lo que ve el usuario son
conteos explícitos, no una predicción. La brecha de oferta aprendida se ofrece como una capa aparte, etiquetada como
exploratoria porque la validación espacial no la respaldó (§3.G y §3.H del diseño).

Los datos vienen de data/ml/ (tabla precalculada por tools/build_panorama.py en la máquina de entrenamiento); aquí no se
entrena nada ni se importa scikit-learn. Al ajustar el perfil, las lentes se recalculan desde los conteos precalculados.
"""

import hashlib
import re
import sys
from pathlib import Path
from typing import List, NamedTuple, Optional

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT_DIR))

from src.locations import LOCATIONS
from src.ml import grid, panorama
from src.ml import panorama_view as pv
from src.ml import places
from src.ml.business_profiles import DEFAULT_PROFILES, BusinessProfile

DATA_ML = ROOT_DIR / "data" / "ml"


@st.cache_data(show_spinner=False)
def _cargar_guardado(ruta: str, firma: str):
    """panorama.csv verificado. `firma` (el hash del manifiesto) invalida la caché si se regenera la tabla."""
    return panorama.read_panorama(ruta)


@st.cache_resource(show_spinner=False)
def _cargar_conteos(ruta: str, firma: str):
    return panorama.read_counts(ruta)


@st.cache_data(show_spinner=False)
def _cargar_lugares(ruta: str, firma: str):
    return places.read_places(ruta)


def load_places(ruta: Path):
    """Serie cell_id → localidad de data/ml/cell_places.csv, o None si falta o no coincide con su manifiesto (entonces las
    celdas se rotulan con la zona de referencia, como antes)."""
    manifiesto = ruta / places.ARCHIVOS["manifest"]
    if not manifiesto.exists():
        return None
    return _cargar_lugares(str(ruta), manifiesto.read_text(encoding="utf-8"))


@st.cache_data(show_spinner=False)
def _cargar_costa(ruta: str, firma: str):
    return places.read_coast(ruta)


def load_coast(ruta: Path):
    """Serie cell_id → `tierra` / `cercana` / `mar` de data/ml/cell_coast.csv, o None si falta, no coincide con su
    manifiesto o se generó sin que la costa cerrara (entonces no se filtra nada y la app se comporta como antes del
    filtro de costa)."""
    manifiesto, csv = (ruta / places.ARCHIVOS_COSTA[clave] for clave in ("manifest", "coast"))
    if not manifiesto.exists() or not csv.exists():
        return None
    # La firma lleva también el hash del CSV: con solo el manifiesto, un CSV ausente o alterado dejaba cacheado el None
    # aunque después se restaurara, y el pie daba entonces una causa falsa.
    return _cargar_costa(str(ruta), manifiesto.read_text(encoding="utf-8") + places.file_hash(csv))


# Dos párrafos, con la consecuencia delante: en un bloque corrido la acción empezaba a media caja y lo previsible era
# que se leyeran dos frases y se saltara el resto.
AVISO_COSTA_ABIERTA = (
    "**El mar no se está filtrando:** el archivo de costa es erróneo —su línea de costa no cierra y marcaría tierra "
    "firme como mar—, así que no se usa. Se muestran todas las celdas, también las del mar, y eso cambia el puntaje de "
    "arriba."
    "\n\n"
    "Si la costa de la ciudad cierra (isla o archipiélago), regenéralo con `tools/build_coastline.py`. Si es costa "
    "continental, no cierra en ninguna caja local: borra `data/ml/cell_coast.csv` y su manifiesto."
)


def motivo_sin_filtro_costa(ruta: Path) -> str:
    """Por qué no se filtra la costa, una sola causa. El pie la dice porque a veces es la única señal: sin el CSV no hay
    aviso."""
    csv, manifiesto = (ruta / places.ARCHIVOS_COSTA[clave] for clave in ("coast", "manifest"))
    for archivo in (csv, manifiesto):
        if not archivo.exists():
            return f"no hay data/ml/{csv.name}" if archivo == csv else f"falta data/ml/{manifiesto.name}"
    problema = " ".join(places.verify_coast(ruta))
    if problema.startswith(places.COSTA_NO_FIABLE):
        return "la línea de costa con que se generó no cierra"
    if problema.startswith("artefacto rancio"):
        return "se generó con otra rejilla"
    if "hash del manifiesto" in problema:
        return f"data/ml/{csv.name} no coincide con su manifiesto"
    return "su manifiesto no se puede leer o es de otro formato"


def avisos_de_rejilla(ruta: Path) -> List[str]:
    """Por qué la costa o las calles presentes en `ruta` no se usan (son de otra rejilla, o la costa se escribió con
    tramos sin cerrar), o por qué las calles que sí se usan pueden fallar en el borde (no consta que se pidieran con la
    caja de hoy). Sin este aviso la pantalla degradaría en silencio («cerca de …») y no se sabría qué regenerar. El
    panorama no entra: si está rancio, la sección entera ya lo dice."""
    avisos = []
    for nombre, verificar in (
        (places.ARCHIVOS_COSTA["manifest"], places.verify_coast),
        (places.ARCHIVOS["manifest"], places.verify_places),
    ):
        if (ruta / nombre).exists():
            for p in verificar(ruta):
                if p.startswith(places.COSTA_NO_FIABLE):
                    # No el texto de `verify_coast`: en pantalla hay que decir además qué cambia y qué se puede hacer.
                    avisos.append(AVISO_COSTA_ABIERTA)
                elif p.startswith(("artefacto rancio", places.CAJA_SIN_CONFIRMAR)):
                    avisos.append(f"`{nombre}`: {p}")
    return avisos


def load_data(ruta: Path):
    """(panorama guardado, conteos, manifiesto) o (None, None, motivo) si la tabla falta o no coincide con su manifiesto.

    Aquí, y solo aquí, se aplica el filtro de costa: se quitan las celdas `mar` del panorama y de los conteos que lo
    recalculan. Las dos pantallas que usan celdas pasan por esta función, así que ven el mismo conjunto sin repetir el
    filtro en cada una. Sin archivo de costa válido no se quita nada. Si se aplicó, el manifiesto devuelto trae
    `filtro_costa` con las cifras (activas antes, mar quitadas, cercanas conservadas) para decirlas en pantalla."""
    import json

    problemas = panorama.verify_outputs(ruta)
    if problemas:
        return None, None, "; ".join(problemas)
    firma = (ruta / panorama.ARCHIVOS["manifest"]).read_text(encoding="utf-8")
    manifiesto = json.loads(firma)
    guardado, counts = _cargar_guardado(str(ruta), firma), _cargar_conteos(str(ruta), firma)
    costa = load_coast(ruta)
    if costa is None:
        return guardado, counts, manifiesto
    activas = counts.active_mask()
    filas, cols = np.nonzero(activas)
    ids = pd.Index([grid.cell_id(f, c) for f, c in zip(filas, cols)])
    mar = np.zeros(grid.SHAPE, dtype=bool)
    es_mar = (costa.reindex(ids) == places.COSTA_MAR).to_numpy()
    mar[filas[es_mar], cols[es_mar]] = True
    manifiesto["filtro_costa"] = {
        "activas_antes": int(len(ids)),
        "mar": int(es_mar.sum()),
        "cercana": int((costa.reindex(ids) == places.COSTA_CERCANA).sum()),
    }
    return guardado[~guardado["cell_id"].isin(ids[es_mar])], counts.excluding(mar), manifiesto


def render_profile_controls(categoria: str, base, counts, con_brecha: bool = False):
    """Controles del perfil. Devuelve (perfil, avisos). `con_brecha`: la tabla trae brecha para esta categoría (solo entonces
    se habla del modelo de brecha)."""
    opciones, def_directa, def_indirecta = pv.competition_options(base, counts)
    with st.expander("⚙️ Ajustar a quién vendes, qué es competencia y qué proveedores", expanded=False):
        st.caption(
            "Partes de un perfil por defecto (borrador del autor, a revisar). Lo que cambies aquí recalcula las "
            "lentes del mapa."
            + (
                "  **No** reentrena el modelo de brecha, que sigue usando las categorías estándar."
                if con_brecha
                else ""
            )
        )
        segmentos = st.multiselect(
            "Le vendes a…", pv.segment_names(), default=list(base.segmentos), key=f"pano_seg_{categoria}"
        )
        c1, c2 = st.columns(2)
        directa = c1.multiselect(
            "Competencia directa", list(opciones), default=def_directa, key=f"pano_dir_{categoria}", wrap=True
        )
        indirecta = c2.multiselect(
            "Competencia indirecta (sustitutos)",
            list(opciones),
            default=def_indirecta,
            key=f"pano_ind_{categoria}",
            wrap=True,
        )
        proveedores = st.multiselect(
            "Proveedores que te importan",
            pv.supplier_names(),
            default=list(base.proveedores),
            key=f"pano_prov_{categoria}",
        )
    return pv.custom_profile(base, opciones, directa, indirecta, segmentos, proveedores)


def render_profile_status(perfil, base, avisos):
    """Indica siempre qué perfil se está usando, y avisa cuando se aparta del por defecto."""
    if perfil.personalizado:
        st.info(f"**Perfil personalizado** a partir de «{base.nombre}». Las lentes del mapa usan tus ajustes.")
    else:
        st.caption(f"Perfil usado: **{base.nombre}** (por defecto).")
    for aviso in avisos:
        st.warning(aviso)


_MARCADO = re.compile(r"([\\`*_\[\]()~|$])")


def escapar_markdown(texto) -> str:
    """Los nombres vienen de OpenStreetMap, que cualquiera puede editar: uno con sintaxis Markdown (`*`, `_`, `$`…) no
    debe alterar el texto de la pantalla. Streamlit ya escapa el HTML, pero no el marcado."""
    return _MARCADO.sub(r"\\\1", str(texto))


def porcentaje(parte: int, total: int) -> str:
    """Porcentaje con un decimal. Con cero decimales 5 de 1139 (0,4 %) se veía como «0%», que parece «ninguna»."""
    return f"{parte / total:.1%}" if total else "—"


ZOOM_ISLA = 10.5  # toda la rejilla: para comparar celdas entre sí
ZOOM_CELDA = 15.5  # una celda de 250 m con sus calles alrededor


def cuadrado_celda(cell_id: str):
    """(latitudes, longitudes) del contorno cerrado de la celda, para dibujarla como el cuadrado de 250 m que es."""
    sur, oeste, norte, este = grid.cell_bounds(*grid.parse_cell_id(cell_id))
    return [sur, sur, norte, norte, sur], [oeste, este, este, oeste, oeste]


GRIS_SIN_DATOS = "#bbbbbb"  # «sin dato» no es «valor bajo»: no entra en la escala, va en un gris fijo

# Opacidad del relleno de las celdas. Es la palanca del contraste de los rótulos de zona (PR #97): con el relleno más
# transparente asoma la tesela clara del mapa base y el contraste sube. Valor MEDIDO en pantalla (WCAG sobre capturas),
# contraste del rótulo bajo la celda / en el peor caso, el tope oscuro de la escala:
#   0,90 -> 2,13:1 / 1,83:1    0,65 -> 3,29:1 / 3,08:1    0,50 -> 4,70:1 / 4,54:1
# 0,50 es el único que pasa de 4,5:1 en los dos casos y aún separa los tonos (52 dE entre extremos, 7,7 dE entre
# vecinos). No subirlo sin repetir la medición.
#
# COSTE ACEPTADO, también medido: el relleno lava los rótulos QUE TRAE LA PROPIA TESELA (nombres de calle y de
# localidad), que pasan de 11,7:1 sin celdas a ~2,9:1 con el relleno al 0,50. Son dos rótulos distintos y conviene no
# confundirlos: el de zona que dibujamos nosotros va ENCIMA del relleno (4,70:1, el de arriba), y el de la tesela va
# DEBAJO. No se arregla con el atributo `below` de la traza: `open-street-map` sirve teselas RÁSTER con los rótulos
# pintados dentro de la imagen, así que no hay capa de etiquetas bajo la que colarse. Se aceptó porque el nombre de la
# calle no depende del mapa: está en el hover de la celda y en su ficha, con enlace a OpenStreetMap.
OPACIDAD_CELDAS = 0.50
# Barra de color más baja que el mapa y pegada abajo: su título chocaba con la barra de herramientas de Plotly (arriba
# a la derecha).
BARRA_COLOR = dict(len=0.85, y=0, yanchor="bottom")
BORDE_CERCANA = dict(width=2, color="#1a1a1a")  # las celdas que solo tocan la costa se distinguen por el contorno

# Línea de las celdas que NO son de borde. Sin ella, MapLibre dibuja entre celdas vecinas una arista de 1 px que es el
# contorno antialias del relleno, a intensidad plena (no recibe la opacidad): oscura, contrasta ~3 veces más que el dato
# (ΔE 22,7 frente a 7,7 entre dos tonos vecinos), sugiere una estructura que no existe y cruza los rótulos de zona,
# bajándoles el contraste local a 3,08:1. Una línea clara y medio transparente la compensa. Valores MEDIDOS (ΔE de Lab de
# la arista contra el interior de la celda; suelo de ruido 4,65): sin línea a 0,50 -> 22,74; 0,5 px sólida -> 8,92;
# 1 px sólida -> 16,40; 2 px -> 23,24; 1 px con el extremo oscuro de la escala -> 46,55; 1 px rgba(224,220,220,0,5) -> 7,85
# (la mejor). La causa real sería `fill-antialias=false` (arista a 6,6), pero no se alcanza desde la API de Plotly en
# Python. Coste aceptado: las celdas se leen algo más como manchas continuas; la separación sigue en los escalones de
# color. No cambiar sin repetir la medición. Las `cercana` conservan su borde (`BORDE_CERCANA`).
ANCHO_LINEA_CELDAS = 1
COLOR_LINEA_CELDAS = "rgba(224,220,220,0.5)"
LINEA_TIERRA = dict(width=ANCHO_LINEA_CELDAS, color=COLOR_LINEA_CELDAS)


MODO_VALOR = "Valor"
MODO_PERCENTIL = "Percentil"
MODOS_COLOR = [MODO_VALOR, MODO_PERCENTIL]


def texto_percentil(n_celdas: int, n_dibujadas: Optional[int] = None) -> str:
    """Pie que acompaña al mapa SOLO cuando se pinta por percentil. El riesgo de este modo es leer el color como una
    cantidad, así que dice qué es (una posición entre celdas) y qué no, y de entre cuántas celdas sale: las que se ven,
    porque la vista recalcula el percentil sin las del mar y con el perfil elegido (el mismo que usa la ★).

    `n_dibujadas` es cuántas celdas dibuja ESTE mapa cuando son menos que las del panorama (el mapa de la zona): sin esa
    precisión, junto a 107 celdas «1.107 celdas» se lee como un percentil entre esas 107, y no lo es."""
    if n_dibujadas is None or n_dibujadas == n_celdas:
        universo = f"entre las **{miles(n_celdas)} celdas de este panorama** (las que se ven, sin las del mar)"
    else:
        universo = (
            f"entre las **{miles(n_celdas)} celdas del panorama completo** (sin las del mar), **no solo entre las "
            f"{miles(n_dibujadas)} que dibuja este mapa**"
        )
    return (
        f"Color por **percentil**: la posición de la celda {universo}, de 0 a 1. Dice «está por encima del 80 % de las demás», **no** «aquí hay 80 "
        "locales»: el valor real sigue en el cursor. Así los extremos dejan de comprimir la escala y se ven **otras zonas "
        "potenciales**, con una escala comparable entre lentes y entre categorías. Dos avisos: un percentil reparte las "
        "celdas por igual, así que **siempre hay un 25 % en la parte alta aunque su valor absoluto sea bajo**; y en la "
        "capa de competencia, más oscuro es **más competencia**, no mejor sitio."
    )


def _rango_comun(valores: pd.Series, simetrico: bool):
    """(zmin, zmax) calculado sobre TODAS las celdas con valor. Las dos trazas de celdas (tierra y borde) lo comparten:
    sin rango fijo cada traza normalizaría el suyo y el mismo valor saldría de distinto color según la traza, un error
    de lectura silencioso. `simetrico` (brecha) centra la escala en 0: `zmid` no hace nada con el rango fijo, así que
    el centrado se consigue con ±máximo absoluto, que es lo que `zmid` calcularía."""
    v = valores.dropna()
    if v.empty:
        return 0.0, 1.0
    if simetrico:
        m = float(v.abs().max()) or 1.0
        return -m, m
    return float(v.min()), float(v.max())


def trazas_celdas(
    con, valores, titulo: str, capa: str, textos, sin=None, textos_sin=None, por_percentil: bool = False
) -> list:
    """Trazas de coroplético de las celdas, cada una dibujada como su cuadrado de 250 m: las «sin datos» en gris fijo, las
    de tierra sin borde y las `cercana` (solo tocan la costa) con borde. Las dos últimas comparten escala y rango (ver
    `_rango_comun`) y solo una enseña la barra de color. `textos` va alineado con `con`, y `textos_sin` con `sin`.

    `valores` y `titulo` son los del COLOR (ver `pv.layer_color`); el valor bruto va en `textos`. Con `por_percentil` el
    rango se fija en 0-1 en vez de al mínimo y máximo de los datos: un percentil tiene ese rango por definición, y fijarlo
    hace la escala comparable entre lentes y categorías. Sigue siendo un rango común a las dos trazas."""
    escala = "RdBu_r" if capa == pv.CAPA_BRECHA else "YlOrRd"
    if por_percentil and capa != pv.CAPA_BRECHA:
        zmin, zmax = 0.0, 1.0
    else:
        zmin, zmax = _rango_comun(valores[con.index], capa == pv.CAPA_BRECHA)
    comun = dict(
        featureidkey="properties.cell_id",
        colorscale=escala,
        zmin=zmin,
        zmax=zmax,
        marker_opacity=OPACIDAD_CELDAS,
        hoverinfo="text",
    )
    if capa == pv.CAPA_BRECHA:
        comun["zmid"] = 0
    trazas = []
    if sin is not None and len(sin):
        # También las «sin datos» se parten en tierra y borde: una celda `cercana` lleva su contorno aunque no tenga valor.
        sin_cercana = (sin["costa"] == "cercana").to_numpy() if "costa" in sin else np.zeros(len(sin), dtype=bool)
        textos_sin = np.asarray(textos_sin, dtype=object)
        for mascara, borde in ((~sin_cercana, LINEA_TIERRA), (sin_cercana, BORDE_CERCANA)):
            if not mascara.any():
                continue
            ids = list(sin.index[mascara])
            trazas.append(
                go.Choroplethmap(
                    geojson=grid.cells_geojson(ids),
                    locations=ids,
                    z=[0] * len(ids),
                    colorscale=[[0, GRIS_SIN_DATOS], [1, GRIS_SIN_DATOS]],
                    showscale=False,
                    featureidkey="properties.cell_id",
                    marker_opacity=OPACIDAD_CELDAS,
                    marker_line_width=borde["width"],
                    marker_line_color=borde.get("color"),
                    hovertext=list(textos_sin[mascara]),
                    hoverinfo="text",
                    name="sin datos",
                )
            )
    cercana = (con["costa"] == "cercana").to_numpy() if "costa" in con else np.zeros(len(con), dtype=bool)
    textos = np.asarray(textos, dtype=object)
    hay_tierra = bool((~cercana).any()) or not cercana.any()
    for mascara, borde, nombre, barra in (
        (~cercana, LINEA_TIERRA, titulo, hay_tierra),
        (cercana, BORDE_CERCANA, f"{titulo} (borde en tierra)", not hay_tierra),
    ):
        ids = list(con.index[mascara])
        trazas.append(
            go.Choroplethmap(
                geojson=grid.cells_geojson(ids),
                locations=ids,
                z=list(valores[ids]),
                showscale=barra,
                colorbar=dict(title=titulo, **BARRA_COLOR),
                marker_line_width=borde["width"],
                marker_line_color=borde.get("color"),
                hovertext=list(textos[mascara]),
                name=nombre,
                **comun,
            )
        )
    return trazas


def escapar_plotly(texto) -> str:
    """Escapa solo `<` y `>` de un nombre que va a un texto de Plotly. Los nombres vienen de OpenStreetMap y Plotly
    interpreta etiquetas, así que no pueden abrir ninguna; `html.escape` además convertía las comillas, y «Saint
    Julian's» se veía como «Saint Julian&#x27;s» en el rótulo del mapa, que no descodifica entidades (por lo mismo, un
    `<` en ese rótulo se lee «&lt;»; en los emergentes, que sí las descodifican, se lee «<»)."""
    return str(texto).replace("<", "&lt;").replace(">", "&gt;")


def build_map(vista, capa: str, seleccionada: Optional[str], acercar: bool = False, por_percentil: bool = False):
    """Mapa de la capa elegida, con cada celda dibujada como el cuadrado de 250 m que es. Si hay celda elegida se dibuja
    además su contorno; con `acercar`, el mapa se centra en ella y se acerca hasta que se ven las calles (que es lo que
    permite reconocer el sitio). Con `por_percentil` el COLOR es el percentil, pero el hover sigue diciendo el valor."""
    valores, titulo = pv.layer_values(vista, capa)
    colores, titulo_barra = pv.layer_color(vista, capa, por_percentil)
    con, sin = vista[valores.notna()], vista[valores.isna()]
    textos = [
        f"{i} · {escapar_plotly(pv.place_label(r))}<br>{titulo}: {v:.2f}<br>Confianza: {r['confianza_nivel']}"
        f"{pv.coast_hover(r)}"
        for i, (_, r), v in zip(con.index, con.iterrows(), valores[con.index])
    ]
    textos_sin = [f"{i}<br>sin datos{pv.coast_hover(r)}" for i, (_, r) in zip(sin.index, sin.iterrows())]
    fig = go.Figure()
    for traza in trazas_celdas(con, colores, titulo_barra, capa, textos, sin, textos_sin, por_percentil):
        fig.add_trace(traza)
    elegida = seleccionada if seleccionada is not None and seleccionada in vista.index else None
    centro = dict(lat=float(vista["lat"].mean()), lon=float(vista["lon"].mean()))
    zoom = ZOOM_ISLA
    if elegida is not None:
        f = vista.loc[elegida]
        lat_sq, lon_sq = cuadrado_celda(elegida)
        fig.add_trace(
            go.Scattermap(
                lat=lat_sq,
                lon=lon_sq,
                mode="lines",
                fill="toself",
                fillcolor="rgba(31,119,180,0.25)",
                line=dict(width=3, color="#1f77b4"),
                name="celda elegida",
                hoverinfo="skip",
            )
        )
        fig.add_trace(
            go.Scattermap(
                lat=[f["lat"]],
                lon=[f["lon"]],
                mode="markers+text",
                name="celda elegida",
                marker=dict(size=16, color="#1f77b4"),
                hoverinfo="skip",
                text=[escapar_plotly(f"{elegida} · {pv.place_label(f)}")],
                textposition="top right",
                textfont=dict(size=14, color="#0b3d6b"),
            )
        )
        if acercar:
            centro, zoom = dict(lat=float(f["lat"]), lon=float(f["lon"])), ZOOM_CELDA
    fig.update_layout(
        map=dict(style="open-street-map", center=centro, zoom=zoom),
        height=520,
        margin=dict(l=0, r=0, t=0, b=0),
        showlegend=False,
    )
    return fig


def miles(n: int) -> str:
    """Entero con punto de millar («1.107»), como se escriben las cifras en el resto de la interfaz y la documentación."""
    return f"{n:,}".replace(",", ".")


def texto_filtro_costa(filtro: Optional[dict], n_celdas: int, motivo: str = "no hay un archivo de costa válido") -> str:
    """Pie del mapa que dice qué se hizo con la costa. Sin `filtro` dice que NO se filtró y por qué (`motivo`, ver
    `motivo_sin_filtro_costa`), para que nadie lea «1.139 celdas» como «1.139 celdas de tierra». Las de borde van «de
    ellas»: están DENTRO de las que quedan, no se suman a ellas."""
    if not filtro:
        return (
            f"Filtro de costa no aplicado ({motivo}): "
            f"se muestran las {miles(n_celdas)} celdas activas, también las que quedan en el mar."
        )
    return (
        f"Filtro de costa: de las {miles(filtro['activas_antes'])} celdas activas se quitaron {filtro['mar']} que no tocan "
        f"tierra (están en el mar) y quedan {miles(n_celdas)}. De ellas, {filtro['cercana']} tocan tierra solo por el "
        "borde: se conservan y, al pasar el cursor por ellas, el mapa lo dice («borde en tierra»). Costa © colaboradores de "
        "OpenStreetMap (ODbL)."
    )


def _valor(x, formato="{:.2f}"):
    return "sin datos" if x != x else formato.format(x)


def render_cell_card(fila, perfil, brecha_disponible: bool, perfil_personalizado: bool):
    st.markdown(f"##### Ficha de la celda {fila.name} · {escapar_markdown(pv.place_label(fila))}")
    st.caption(
        f"Zona de referencia: {fila['zona_cercana']} ({fila['dist_zona_m']:.0f} m del centro de la zona) · "
        f"[ver la celda en OpenStreetMap]({pv.map_link(fila['lat'], fila['lon'])})"
    )
    c1, c2, c3 = st.columns(3)
    c1.markdown("**Competencia**")
    c1.write(f"Directa: {_valor(fila['competencia_directa'])} · indirecta: {_valor(fila['competencia_indirecta'])}")
    c1.caption(
        f"Percentil entre las celdas: {_valor(fila['pct_competencia_directa'], '{:.0%}')} (más alto = más competencia)"
    )
    c2.markdown("**Mercado consumidor**")
    c2.write(f"Índice 0-1: {_valor(fila['mercado_total'])}")
    for col in [c for c in fila.index if c.startswith("mercado_") and c != "mercado_total"]:
        c2.caption(f"{col.removeprefix('mercado_').replace('_', ' ')}: {_valor(fila[col], '{:.1f}')}")
    c3.markdown("**Proveedores**")
    c3.write(
        f"Total: {_valor(fila['proveedores_total'], '{:.1f}')} · diversidad: {_valor(fila['proveedores_diversidad'])}"
    )
    for col in [
        c
        for c in fila.index
        if c.startswith("proveedores_") and c not in ("proveedores_total", "proveedores_diversidad")
    ]:
        if fila[col] == fila[col]:
            c3.caption(f"{col.removeprefix('proveedores_').replace('_', ' ')}: {fila[col]:.1f}")
    st.caption(
        f"**Confianza de datos: {fila['confianza_nivel']}** ({fila['confianza']:.2f} de 1). Resume cuántas lentes tienen datos "
        f"y cuántos POIs sustentan cada una (hay {int(fila['pois_vecindad'])} POIs en la celda y sus 8 vecinas); "
        "no es una probabilidad."
    )
    if brecha_disponible and fila["brecha_relativa"] == fila["brecha_relativa"]:
        st.warning(
            f"**Brecha de oferta EXPLORATORIA (no validada):** {fila['brecha_relativa']:+.2f} desviaciones típicas "
            f"(esperado {fila['esperado']:.1f} locales; entre {fila['brecha_p10']:+.2f} y {fila['brecha_p90']:+.2f} según "
            "cómo se reparta la validación). Positiva = menos locales de los que el modelo esperaría. La validación espacial "
            "no mostró que supere a la simple densidad de comercios, y el intervalo no es de confianza."
            + (" Usa las categorías estándar, no tu perfil." if perfil_personalizado else "")
        )


COLUMNAS_TABLA = {
    "Competencia directa": st.column_config.NumberColumn(format="%.2f"),
    "Mercado (0-1)": st.column_config.NumberColumn(format="%.2f"),
    "Proveedores": st.column_config.NumberColumn(format="%.1f"),
    "Mapa": st.column_config.LinkColumn("Mapa", display_text="Abrir"),
}


def firma_tabla(tabla) -> str:
    """Huella corta de las celdas (y su orden) de la tabla, para la clave de un widget que dependa de ellas."""
    return hashlib.md5("|".join(map(str, tabla.index)).encode("utf-8")).hexdigest()[:10]


def aviso_sin_estrella(motivo: str) -> str:
    """Aviso de que la ★ no se usa en esta categoría (`motivo`, ver `pv.motivo_estrella_no_discrimina`). La consecuencia
    va delante, como en `AVISO_COSTA_ABIERTA`."""
    return f"**En esta categoría la ★ no señala nada, así que no se marca ninguna celda:** {motivo}."


def texto_sin_brecha(guardado, categoria: str) -> str:
    """Frase del pie cuando `categoria` no trae brecha, o vacía si la trae. Se decide por categoría, como la capa: con
    brecha solo en algunas, mirar la tabla entera dejaba a las demás sin capa y sin explicación. La causa (condiciones de
    datos de terceros) solo se afirma cuando la tabla entera va sin ella."""
    if guardado.loc[guardado["perfil"] == categoria, "brecha_relativa"].notna().any():
        return ""
    if guardado["brecha_relativa"].isna().all():
        return " Esta tabla va sin la brecha de oferta (condiciones de datos de terceros, y no estaba validada)."
    return " Esta categoría va sin la brecha de oferta."


def render_candidate_cells(vista, perfil, categoria: str, zona: Optional[str], destino=None) -> List[str]:
    """Tabla de celdas de la zona recomendada (o de todas, sin zona) con las tres lentes, enlace al mapa y exportación a
    CSV en dos pasos: el usuario marca filas, pulsa «Confirmar selección» y solo entonces aparece la descarga.

    Devuelve las celdas marcadas en la tabla, para que el mapa de recomendación las resalte."""
    zona = zona if zona in LOCATIONS else None  # una zona que el panorama no conoce no debe romper la sección
    with destino if destino is not None else st.container():
        ambito = f"la zona {zona}" if zona else "todas las zonas"
        st.markdown(f"#### 📍 Celdas de {ambito}: dónde mirar primero")
        candidatas = pv.candidate_cells(vista, zona)
        if candidatas.empty:
            st.info(
                f"No hay celdas con confianza de datos media o alta en {ambito}. Mira el panorama completo más abajo."
            )
            return []
        todas = st.toggle(
            f"Ver las {len(candidatas)} celdas (no solo las {pv.MAX_FILAS_TABLA} primeras)",
            value=False,
            key=f"pano_todas_{categoria}",
            disabled=len(candidatas) <= pv.MAX_FILAS_TABLA,
        )
        mostradas = candidatas if todas else candidatas.head(pv.MAX_FILAS_TABLA)
        tabla = pv.candidates_table(mostradas)
        n_estrella = int(candidatas["oportunidad"].sum())
        motivo = pv.motivo_estrella_no_discrimina(vista)
        if motivo:
            st.warning(aviso_sin_estrella(motivo))
            orden = "Las celdas van ordenadas por mercado, de mayor a menor. "
        else:
            orden = (
                f"★ = mercado alto y competencia baja: **{n_estrella}** en {ambito}. "
                "El resto va ordenado por mercado, de mayor a menor. "
            )
        st.caption(
            f"Radio de la zona: {pv.RADIO_ZONA_M:.0f} m desde su centro (el mismo con el que se cuenta su competencia); "
            f"solo celdas con confianza media o alta. {orden}**No es un puntaje**: pulsa el título de una columna para "
            "ordenar por otra lente."
        )
        # La clave lleva las celdas (y su orden) que muestra la tabla: la selección es por POSICIÓN de fila, así que si la
        # tabla cambia (zona, perfil, «ver todas») se empieza sin filas marcadas en vez de marcar otras celdas.
        clave = f"pano_top_{categoria}_{firma_tabla(tabla)}"
        evento = st.dataframe(
            tabla,
            column_config=COLUMNAS_TABLA,
            on_select="rerun",
            selection_mode="multi-row",
            key=clave,
            width="stretch",
        )
        posiciones = [p for p in (evento.selection.rows if evento is not None else []) if 0 <= p < len(tabla)]
        marcadas = list(tabla.index[posiciones])
        confirmada_clave = f"pano_conf_{categoria}"
        firma_confirmacion = f"{zona}|{perfil!r}"
        if st.button(
            f"Confirmar selección ({len(marcadas)}) y preparar CSV",
            disabled=not marcadas,
            key=f"pano_confirmar_{categoria}",
            help="Marca una o más filas de la tabla; el CSV se prepara solo al confirmar.",
        ):
            st.session_state[confirmada_clave] = {"ids": marcadas, "firma": firma_confirmacion}
        if not marcadas:
            st.caption("Marca filas de la tabla para exportarlas.")
        guardada = st.session_state.get(confirmada_clave)
        if guardada and guardada["firma"] != firma_confirmacion:
            # Cambió la zona o el perfil: el CSV mezclaría la selección vieja con lentes de otro perfil.
            del st.session_state[confirmada_clave]
            st.caption(
                "Se descartó la selección confirmada porque cambiaron la zona o el perfil: vuelve a elegir y confirmar."
            )
            guardada = None
        confirmadas = [c for c in (guardada["ids"] if guardada else []) if c in vista.index]
        if confirmadas:
            if set(marcadas) != set(confirmadas):
                st.caption(
                    "La selección de la tabla cambió desde la última confirmación: vuelve a confirmar para actualizarla."
                )
            datos = pv.export_csv(pv.export_frame(vista, confirmadas, perfil))
            st.download_button(
                f"⬇️ Descargar CSV de {len(confirmadas)} celda(s) confirmada(s)",
                data=datos,
                file_name=f"celdas_{categoria}.csv",
                mime="text/csv",
                key=f"pano_descarga_{categoria}",
            )
            st.caption(
                "El CSV usa el perfil elegido (con tus ajustes, si los hay), e incluye lentes, percentiles, confianza y "
                "enlace al mapa. Datos © colaboradores de OpenStreetMap (ODbL)."
            )
        return marcadas


def render_zone_lenses(vista, destino=None):
    """Las lentes resumidas por zona, para leerlas junto al desglose del puntaje por zona."""
    with destino if destino is not None else st.container():
        st.markdown("#### Lentes del panorama por zona")
        resumen = pv.zone_summary(vista)
        st.dataframe(
            resumen,
            column_config={
                "Competencia directa (mediana)": st.column_config.NumberColumn(format="%.2f"),
                "Mercado (índice mediano)": st.column_config.NumberColumn(format="%.2f"),
                "Proveedores (mediana)": st.column_config.NumberColumn(format="%.1f"),
                "Confianza (media, 0-1)": st.column_config.NumberColumn(format="%.2f"),
            },
            width="stretch",
        )
        st.caption(
            f"Celdas activas a {pv.RADIO_ZONA_M:.0f} m o menos del centro de cada zona (una celda puede estar en varias). "
            "Medianas, no sumas, porque las zonas tienen distinto número de celdas. Responde a tu perfil y es "
            "información aparte del puntaje de arriba: no se combinan."
        )


class Panorama(NamedTuple):
    """Lo que la sección calculó, para que el mapa de recomendación (que está ARRIBA, pero se dibuja al final en un
    contenedor reservado) pueda pintar las mismas celdas con el mismo perfil."""

    vista: pd.DataFrame
    perfil: BusinessProfile
    marcadas: List[str]


def render_panorama_section(
    categoria: str,
    data_dir: Optional[Path] = None,
    zona: Optional[str] = None,
    destino_celdas=None,
    destino_zonas=None,
) -> Optional[Panorama]:
    """Sección completa para una categoría de Overpass (food_drink, business, hospital, school, sport, leisure o mall).

    `zona`: la zona recomendada por el puntaje; con ella la tabla de celdas se limita a esa zona. `destino_celdas` y
    `destino_zonas`: contenedores de Streamlit creados antes (p. ej. justo bajo la zona recomendada) donde dibujar la
    tabla de celdas y el resumen por zona; sin ellos se dibujan dentro de la sección.

    Devuelve el `Panorama` con el que se dibujó, o None si no hay datos de celda para esta categoría."""
    ruta = Path(data_dir) if data_dir is not None else DATA_ML
    st.divider()
    st.subheader("🗺️ Panorama por celda de 250 m")
    base = DEFAULT_PROFILES.get(categoria)
    if base is None:
        st.info("Esta categoría no tiene panorama por celda.")
        return None
    guardado, counts, manifiesto = load_data(ruta)
    if guardado is None:
        st.info(f"El panorama por celda no está disponible: {manifiesto}. Se genera con `tools/build_panorama.py`.")
        return None
    st.caption(
        "Tres lentes por separado —**competencia**, **mercado consumidor** y **proveedores**— sobre celdas de 250 m, con "
        "indicadores explícitos (conteos de POIs de OpenStreetMap ponderados por vecindad). **No hay un puntaje combinado**: "
        "las tres lentes están muy correlacionadas porque miden sobre todo cuán urbana es la celda, y los datos no permiten "
        "aprender cuánto vale cada una."
    )

    for aviso in avisos_de_rejilla(ruta):
        st.warning(aviso)

    con_brecha = bool(guardado.loc[guardado["perfil"] == categoria, "brecha_relativa"].notna().any())
    perfil, avisos = render_profile_controls(categoria, base, counts, con_brecha)
    render_profile_status(perfil, base, avisos)
    vista = pv.attach_places(pv.compute_view(counts, perfil, guardado, categoria), load_places(ruta))
    vista = pv.attach_coast(vista, load_coast(ruta))
    marcadas = render_candidate_cells(vista, perfil, categoria, zona, destino_celdas)
    render_zone_lenses(vista, destino_zonas)

    capas = pv.available_layers(vista)
    c_capa, c_modo = st.columns([3, 1])
    capa = c_capa.radio("Qué mostrar en el mapa", capas, horizontal=True, key=f"pano_capa_{categoria}")
    # La brecha no tiene percentil: sin selector, para no ofrecer un modo que no cambiaría nada. Por defecto, el valor.
    por_percentil = False
    if capa != pv.CAPA_BRECHA:
        por_percentil = (
            c_modo.radio("Color por", MODOS_COLOR, horizontal=True, key=f"pano_modo_{categoria}") == MODO_PERCENTIL
        )
    if capa == pv.CAPA_BRECHA:
        st.warning(
            "Capa **exploratoria**: no está validada. En la validación espacial ningún modelo superó con claridad a la densidad de "
            "comercios, así que esta brecha puede reflejar solo cuán saturada o vacía está una zona. "
            + ("No cambia con tu perfil: usa las categorías estándar." if perfil.personalizado else "")
        )

    motivo_estrella = pv.motivo_estrella_no_discrimina(vista)
    oportunidad = pv.star_mask(vista)
    candidatas = vista[oportunidad].sort_values("mercado_total", ascending=False)
    # Deuda conocida: el resto va en orden de rejilla, así que sin ★ la celda elegida por defecto es la primera de la
    # rejilla (en Mqabba, casi vacía). Ordenarlo por mercado cambiaría el valor por defecto de todas las categorías y
    # pide su propia medición.
    opciones_celdas = list(candidatas.index) + [i for i in vista.index if i not in set(candidatas.index)]
    etiquetas = {i: pv.cell_label(i, vista.loc[i]) for i in opciones_celdas}
    # La clave lleva la firma de las celdas ★: Streamlit no repinta el valor elegido si solo cambia `format_func`, y al
    # ajustar el perfil el desplegable cerrado seguía mostrando una ★ que ya no existía (visto en pantalla junto al aviso
    # de que no se marca ninguna). Cuando cambian las ★ cambian también el orden de las opciones, así que empezar de nuevo
    # por la primera no quita nada.
    elegida = st.selectbox(
        # Según haya ★ y no según haya aviso: en `food_drink` no salta el aviso y tampoco hay ninguna que vaya primero.
        "Celda para ver su ficha" + ("" if candidatas.empty else " (primero, las de mercado alto y competencia baja)"),
        opciones_celdas,
        format_func=lambda i: ("★ " if i in candidatas.index else "") + etiquetas[i],
        key=f"pano_celda_{categoria}_{firma_tabla(candidatas)}",
    )

    acercar = st.toggle(
        "🔍 Acercar a la celda elegida (para ver sus calles)",
        value=True,
        key=f"pano_acercar_{categoria}",
        help="Apágalo para volver a ver toda la rejilla y comparar unas celdas con otras.",
    )
    st.plotly_chart(build_map(vista, capa, elegida, acercar, por_percentil), width="stretch")
    st.caption(
        "La celda elegida se dibuja como el cuadrado de 250 m que es."
        + ("" if acercar else " Acércate con el control de arriba para ver sus calles.")
    )
    if por_percentil:
        st.caption(texto_percentil(len(vista)))
    filtro = manifiesto.get("filtro_costa")
    st.caption(texto_filtro_costa(filtro, len(vista), "" if filtro else motivo_sin_filtro_costa(ruta)))

    if motivo_estrella:
        st.caption(f"Sin ★ en esta categoría: {motivo_estrella}.")
    else:
        marcadas_filtro, de_mercado_alto = pv.star_counts(vista)
        st.caption(
            "★ = mercado en el 25 % superior y competencia directa baja (ningún competidor, o en el 25 % inferior), con "
            f"confianza no baja: **{len(candidatas)} de {miles(len(vista))} celdas** "
            f"({porcentaje(len(candidatas), len(vista))}). Es un filtro, no un puntaje: la competencia deja pasar "
            f"{miles(marcadas_filtro)} de las {miles(de_mercado_alto)} celdas de mercado alto."
        )
    render_cell_card(vista.loc[elegida], perfil, bool(vista["brecha_relativa"].notna().any()), perfil.personalizado)
    st.caption(
        f"Datos: tabla precalculada el {manifiesto.get('procedencia', {}).get('ejecutado', 'fecha desconocida')} "
        f"(commit {manifiesto.get('procedencia', {}).get('commit', '?')}), {miles(len(vista))} celdas activas. Los residentes se "
        "aproximan con edificios no claramente no residenciales (en Malta, ~78 % de los edificios son `building=yes`): es un "
        "proxy de superficie construida, no población."
        # Se mira la tabla y no la sección `derivado` del manifiesto: un panorama regenerado entero no la tiene, y
        # aun así tiene que decir que va sin brecha.
        + texto_sin_brecha(guardado, categoria)
    )
    return Panorama(vista=vista, perfil=perfil, marcadas=marcadas)
