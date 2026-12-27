"""Ubicaciones y rutas de la ciudad, como objetos.

Los valores (nombres, coordenadas y rutas) se eligen en `src/city_config.py`; aquí se les da forma. Las rutas son la
UNIÓN de las de BD_BI_TFM (hub Msida + Valletta, vía OpenRouteService) y urban-mobility-analytics1 (hub Msida, vía
TomTom), para no perder histórico ni cobertura de ninguno de los dos.
"""

from dataclasses import dataclass

from src import city_config


@dataclass
class Location:
    """Representa una ubicación geográfica."""

    name: str
    latitude: float
    longitude: float


LOCATIONS = {nombre: Location(nombre, lat, lon) for nombre, (lat, lon) in city_config.LOCALIDADES.items()}
ROUTES = list(city_config.RUTAS)


def get_location(name: str) -> Location:
    """Obtiene una ubicación por nombre."""
    if name not in LOCATIONS:
        raise ValueError(f"Unknown location: {name}")
    return LOCATIONS[name]


def get_all_unique_locations() -> dict[str, Location]:
    """Retorna todas las ubicaciones únicas usadas en las rutas."""
    unique = {}
    for origin_name, destination_name in ROUTES:
        if origin_name not in unique:
            unique[origin_name] = get_location(origin_name)
        if destination_name not in unique:
            unique[destination_name] = get_location(destination_name)
    return unique
