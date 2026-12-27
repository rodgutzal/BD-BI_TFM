"""Cliente de Overpass API (OpenStreetMap) para infraestructura urbana
(escuelas, hospitales, restauración y bares, ocio, deporte, centros
comerciales y negocios/comercios en general).

A diferencia de ors_client.py/tomtom_client.py, Overpass no requiere API key
ni cuenta: es un servicio público sobre datos de OpenStreetMap. Se consulta
una única vez por refresco (no por ruta) usando un bounding box que cubre
la rejilla entera (src.ml.grid) y el radio de competencia de cada zona
(ver `caja_de_consulta`), con reintento sobre varios espejos públicos por si
alguno está saturado.
"""

import logging
import math
from typing import Dict, List, Optional, Tuple

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

# Categorías de interés y los tags OSM que las identifican.
#
# Sintaxis de cada especificación:
#   "clave"             -> la clave existe, con cualquier valor (ej. "shop"
#                          matchea shop=supermarket, shop=bakery, ...)
#   "clave=valor"       -> ese valor exacto
#   "clave=v1|v2|v3"    -> cualquiera de esos valores (se traduce a una sola
#                          expresión regular en la query, en vez de una
#                          cláusula por valor)
#
# EL ORDEN IMPORTA: es la prioridad de _classify() — gana la primera
# categoría cuyo tag matchee. Las específicas van antes que la genérica
# "business" (["shop", "office"]), para que un elemento con shop=bakery y
# amenity=cafe cuente como food_drink y shop=mall no caiga en "business"
# solo por tener también la clave "shop".
#
# Este diccionario es la ÚNICA fuente de verdad: tanto la query que se envía
# a Overpass como la clasificación de cada elemento salen de aquí (antes la
# clasificación tenía su propia copia de estas listas y podían desalinearse).
#
# Deliberadamente excluidos por ser ruido, no competencia: leisure=pitch,
# playground, park (espacios públicos) y swimming_pool (en OpenStreetMap
# incluye piscinas privadas de edificios residenciales).
CATEGORY_TAGS: Dict[str, List[str]] = {
    "school": ["amenity=school|college|university|kindergarten"],
    "hospital": ["amenity=hospital|clinic|doctors|pharmacy"],
    # Restauración y bares: la competencia más numerosa para casi cualquier
    # negocio de barrio, y que antes no se recolectaba en absoluto.
    "food_drink": ["amenity=restaurant|cafe|bar|pub|fast_food|food_court|ice_cream|biergarten"],
    "leisure": [
        "amenity=cinema|theatre|nightclub|casino|arts_centre",
        "leisure=amusement_arcade|bowling_alley|adult_gaming_centre|escape_game|miniature_golf|dance",
        "tourism=museum|gallery|theme_park|zoo|aquarium",
    ],
    "sport": ["leisure=fitness_centre|sports_centre|sports_hall|stadium|ice_rink"],
    "mall": ["shop=mall|department_store"],
    # Fase 3 (18-nov-2026): dos comercios que ya se recolectaban dentro de
    # "business" y ahora tienen categoría propia, porque son los dos tipos de
    # local que más se preguntan después de la restauración y no se podían
    # analizar como tales: su competencia era «cualquier comercio».
    #
    # Van AQUÍ a propósito: después de las categorías basadas en amenity/leisure
    # /tourism y antes del cajón "business". Así ninguna clasificación anterior
    # cambia (un local con shop=beauty y amenity=pharmacy sigue siendo hospital,
    # que va antes) y solo dejan de caer en "business" los que nadie más reclama.
    # Moverlas por encima de "hospital" sí cambiaría datos ya publicados.
    "belleza": ["shop=hairdresser|beauty"],
    "taller": ["shop=car_repair|truck_repair|tyres"],
    # Fase 2 (18-nov-2026). CUIDADO: `alojamiento` es la única categoría que también está en
    # `osm_context.CONTEXTO`, y ahí se queda. No es un descuido:
    #
    # - En `CATEGORY_TAGS` porque ahora el recolector la guarda en la tabla `pois`, que es lo único que permite
    #   calcular su competencia por zona (`location_scoring.zone_competition` lee de ahí, no de los conteos).
    # - En `CONTEXTO` porque esa tupla decide dos cosas más: qué categorías NO definen una celda activa
    #   (`cell_counts.active_mask`) y cuáles no cuentan para `pois_vecindad` (la confianza del panorama).
    #   Sacarla movería las 1.257 celdas activas y la confianza de TODOS los perfiles, o sea el panorama entero,
    #   por añadir una categoría. No se toca.
    #
    # El riesgo que eso crea es contar el mismo hotel dos veces, porque el panorama suma POIs y contexto. Lo
    # resuelve `osm_context.combinar_sin_duplicar`, que descarta del contexto las categorías que los POIs YA traen.
    #
    # Los valores son los mismos ocho que pide el tema `alojamiento` de tools/download_osm_context.py (de hecho esa
    # herramienta los lee de aquí), para que la subcategoría sea la misma venga de donde venga: en las dos es el
    # valor de `tourism`. En la rejilla de Malta solo tienen POIs cinco de los ocho.
    "alojamiento": ["tourism=hotel|hostel|guest_house|apartment|motel|resort|chalet|camp_site"],
    "business": ["shop", "office"],
}


def _parse_spec(tag_spec: str) -> Tuple[str, Optional[Tuple[str, ...]]]:
    """'amenity=cafe|bar' -> ('amenity', ('cafe', 'bar')); 'shop' -> ('shop', None)."""
    if "=" not in tag_spec:
        return tag_spec, None
    key, value = tag_spec.split("=", 1)
    return key, tuple(value.split("|"))


# Espejos públicos de Overpass, probados en orden hasta que uno responda.
DEFAULT_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.openstreetmap.ru/api/interpreter",
]


# Radio con el que `location_scoring.zone_competition` cuenta competidores alrededor de cada localidad. Vive aquí porque
# también decide hasta dónde hay que pedir: un círculo que se salga de lo consultado cuenta de menos sin avisar.
RADIO_ZONA_M = 1500


def caja_de_consulta(locations: dict, margin_deg: float = 0.0) -> Tuple[float, float, float, float]:
    """(sur, oeste, norte, este) que hay que pedir a Overpass: la rejilla entera unida a los círculos de `RADIO_ZONA_M`
    de cada localidad, más `margin_deg` por cada lado.

    Sale de la rejilla y no de las localidades porque filas y columnas se redondean hacia arriba: su borde real pasa del
    configurado y ningún margen fijo lo garantiza (con 0,015°, Malta se quedaba corta unos 886 m al norte). No se añade
    el alcance de los anillos de vecindad: `CellCounts.from_pois` descarta lo que cae fuera de la rejilla, así que esos
    POIs no llegarían a ninguna suma. Los círculos sí salen de la rejilla y se miden sobre la tabla de POIs sin recortar.
    """
    # Aquí y no arriba: la puntuación importa este módulo por `RADIO_ZONA_M`, y la rejilla arrastraría scipy a todos sus
    # usuarios (lo vigila tests/test_coste_zona.py).
    from src.ml import grid

    sur, oeste, _, _ = grid.cell_bounds(0, 0)
    _, _, norte, este = grid.cell_bounds(grid.N_ROWS - 1, grid.N_COLS - 1)
    cajas = [(sur, oeste, norte, este)]

    # Ángulo del radio sobre la misma esfera (6.371 km) que usa el haversine que luego mide esos círculos.
    angulo = RADIO_ZONA_M / 6_371_000
    for loc in locations.values():
        dlat = math.degrees(angulo)
        dlon = math.degrees(math.asin(math.sin(angulo) / math.cos(math.radians(loc.latitude))))
        cajas.append((loc.latitude - dlat, loc.longitude - dlon, loc.latitude + dlat, loc.longitude + dlon))

    sures, oestes, nortes, estes = zip(*cajas)
    return (
        float(min(sures)) - margin_deg,
        float(min(oestes)) - margin_deg,
        float(max(nortes)) + margin_deg,
        float(max(estes)) + margin_deg,
    )


class OverpassClient:
    """Cliente HTTP para Overpass API con reintentos y fallback entre espejos."""

    # La política de uso de Overpass/OSM pide un User-Agent descriptivo que
    # identifique la app — sin uno, algunos espejos (overpass-api.de
    # incluido) responden 406 Not Acceptable a nivel de Apache antes de
    # que la query siquiera llegue al motor de Overpass.
    USER_AGENT = "BD-BI-TFM-Urban-Mobility-POI-Collector/1.0 (proyecto academico MBDIB)"

    def __init__(
        self,
        endpoints: Optional[List[str]] = None,
        timeout: int = 90,
        max_retries: int = 2,
    ):
        self.endpoints = endpoints or DEFAULT_ENDPOINTS
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = self._create_session()

    def _create_session(self) -> requests.Session:
        session = requests.Session()
        retry_strategy = Retry(
            total=self.max_retries,
            backoff_factor=2,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["POST"],
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        session.headers.update({"User-Agent": self.USER_AGENT})
        return session

    @staticmethod
    def _build_query(bbox: tuple, category_tags: Dict[str, List[str]], server_timeout: int) -> str:
        """Arma una query Overpass QL que trae nodos y ways para todas las
        categorías dentro del bbox (south,west,north,east) en una sola pasada.

        `out center` da lat/lon directos para nodos y el centroide para
        ways/relations, evitando tener que resolver la geometría completa.
        """
        south, west, north, east = bbox
        bbox_str = f"{south},{west},{north},{east}"
        clauses = []
        for tag_specs in category_tags.values():
            for tag_spec in tag_specs:
                key, values = _parse_spec(tag_spec)
                if values is None:
                    selector = f'["{key}"]'
                elif len(values) == 1:
                    selector = f'["{key}"="{values[0]}"]'
                else:
                    selector = f'["{key}"~"^({"|".join(values)})$"]'
                clauses.append(f"node{selector}({bbox_str});")
                clauses.append(f"way{selector}({bbox_str});")

        body = "\n  ".join(clauses)
        return f"[out:json][timeout:{server_timeout}];\n(\n  {body}\n);\nout center tags;"

    @staticmethod
    def _classify(tags: dict, categorias: Optional[Dict[str, List[str]]] = None) -> Optional[Tuple[str, str]]:
        """Devuelve (categoría, subcategoría) del primer tag de CATEGORY_TAGS
        que matchee, o None si el elemento no encaja en ninguna categoría.

        La subcategoría es el VALOR del tag que definió la categoría (ej.
        amenity=cafe -> "cafe"; shop=bakery -> "bakery"). Antes se tomaba
        `amenity or shop or office`, lo que daba subcategorías equivocadas
        para categorías basadas en otras claves (un museo con tag
        `shop=gift` habría quedado como "gift" en vez de "museum").

        `categorias` permite clasificar contra OTRO diccionario que el vigente, y existe por una razón concreta: un
        estudio de ejecución única tiene que poder reproducir la clasificación del día en que se ejecutó. El protocolo
        3.M usa su propia foto congelada (`closure_features.CATEGORY_TAGS_PROTOCOLO`); si clasificara con el
        diccionario vivo, añadir una categoría le cambiaría las variables a posteriori. Lo señaló un code-review.
        """
        for category, tag_specs in (categorias if categorias is not None else CATEGORY_TAGS).items():
            for tag_spec in tag_specs:
                key, values = _parse_spec(tag_spec)
                value = tags.get(key)
                if value is None:
                    continue
                if values is None or value in values:
                    return category, value
        return None

    @classmethod
    def _categorize(cls, tags: dict) -> Optional[str]:
        """Solo la categoría (ver _classify)."""
        result = cls._classify(tags)
        return result[0] if result else None

    def fetch_pois(self, locations: dict, margin_deg: float = 0.0) -> List[dict]:
        """Descarga, en una sola petición, los POIs de `caja_de_consulta`: la rejilla entera y el radio de cada zona de
        `locations` (dict de src.locations.Location). `margin_deg` es un extra opcional sobre esa caja; la cobertura no
        depende de él.
        """
        bbox = caja_de_consulta(locations, margin_deg)
        # El timeout del servidor Overpass debe ser menor que el timeout
        # HTTP del cliente, para que sea Overpass quien corte la query (y
        # devuelva un 504 legible) antes de que requests aborte la
        # conexión sin respuesta.
        server_timeout = max(10, self.timeout - 15)
        query = self._build_query(bbox, CATEGORY_TAGS, server_timeout)

        last_error = None
        for endpoint in self.endpoints:
            try:
                response = self.session.post(
                    endpoint,
                    data={"data": query},
                    timeout=self.timeout,
                )
                response.raise_for_status()
                payload = response.json()
                return self._parse_elements(payload.get("elements", []))
            except (requests.exceptions.RequestException, ValueError) as e:
                logger.warning(f"Overpass endpoint {endpoint} failed: {e}")
                last_error = e
                continue

        raise RuntimeError(f"All Overpass endpoints failed. Last error: {last_error}")

    def _parse_elements(self, elements: List[dict]) -> List[dict]:
        pois = []
        for element in elements:
            tags = element.get("tags", {})
            classified = self._classify(tags)
            if classified is None:
                continue
            category, subcategory = classified

            if element.get("type") == "node":
                lat, lon = element.get("lat"), element.get("lon")
            else:
                center = element.get("center") or {}
                lat, lon = center.get("lat"), center.get("lon")

            if lat is None or lon is None:
                continue

            pois.append(
                {
                    "osm_type": element.get("type"),
                    "osm_id": element.get("id"),
                    "category": category,
                    "subcategory": subcategory,
                    "name": tags.get("name") or f"{category.replace('_', ' ').capitalize()} (sin nombre)",
                    "latitude": lat,
                    "longitude": lon,
                }
            )
        return pois

    def close(self):
        self.session.close()
