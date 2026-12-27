# Datos y licencias

El **código** de este repositorio es MIT (ver [`LICENSE`](../LICENSE)). Los **datos** que incluye no son del autor y tienen sus propias condiciones, que este documento resume. No es asesoría legal: son lecturas de los textos oficiales de cada proveedor, hechas en noviembre de 2026; si publicas o reutilizas los datos, comprueba la versión vigente.

## Qué datos hay en el repositorio y bajo qué condiciones

| Archivo | Origen | Condición |
|---|---|---|
| `notebooks/mobility_data_sample_ors_openweather.csv` | Mediciones de rutas de OpenRouteService (HeiGIT) con clima de OpenWeather, sin la geometría de la ruta | Resultados de ORS: **CC BY-SA 4.0**. Datos de OpenWeather guardados y publicados: **ODbL** (base de datos adaptada, con *share-alike*). Ambas exigen atribución |
| `data/raw/legacy_ors_traffic_weather_data.csv` | Histórico heredado de ORS y OpenWeather (mayo de 2026) | Igual que la fila anterior |
| `data/ml/cell_counts.csv` | Conteos de POIs de OpenStreetMap por celda | **ODbL** (OpenStreetMap), con atribución y *share-alike* |
| `data/ml/panorama.csv` | Lentes (competencia, mercado, proveedores), percentiles y confianza calculados con conteos de OpenStreetMap. **Sin brecha de oferta** (retirada el 14-nov-2026; ver «Resuelto» abajo). Regenerado entero el 27-dic-2026 con `tools/build_panorama.py --sin-brecha`, junto con `cell_counts.csv` | **ODbL** (OpenStreetMap), con atribución y *share-alike* |
| `data/ml/cell_places.csv`, `cell_places_manifest.json` | Calle con nombre más cercana y localidad (consejo local de Malta) de cada celda, con las vías y los límites administrativos (`admin_level=8`) de OpenStreetMap (dos consultas a Overpass el 27-dic-2026; `tools/build_cell_places.py`) | **ODbL** (OpenStreetMap), con atribución y *share-alike* |
| `data/ml/cell_coast.csv`, `cell_coast_manifest.json` | Clasificación de cada celda de la rejilla en `tierra` / `cercana` / `mar`, calculada contra la costa de OpenStreetMap (`natural=coastline` del archipiélago, una consulta a Overpass el 21-dic-2026; `tools/build_coastline.py`) | **ODbL** (OpenStreetMap), con atribución y *share-alike* |
| `tests/fixtures_costa_osm.json` | **Respuesta de Overpass tal cual** (93 tramos de `natural=coastline`), sin los campos `nodes` y `bounds` que el proyecto no usa. Es el fixture que hace reproducibles los tests de costa sin tocar la red | **ODbL** (OpenStreetMap), con atribución y *share-alike*. A diferencia de las demás filas, **no es un derivado: es el dato original recortado** |
| `data/text/frases_entrenamiento.psv`, `frases_evaluacion.psv` | Frases de entrenamiento y de la primera evaluación del clasificador, escritas por el autor | MIT |
| `data/text/frases_evaluacion_v2.psv`, `data/text/evaluacion_v2/` | 200 frases de evaluación y los prompts usados, generados por Codex (un modelo de OpenAI) y etiquetados a ciegas por otra sesión | Salida de un modelo de lenguaje a partir de definiciones propias, sin datos de terceros; se publican bajo MIT con el aviso de su origen |
| `data/text/frases_evaluacion_v3.psv`, `data/text/evaluacion_v3/` | 260 frases del tercer conjunto, los seis prompts y el etiquetado ciego (§3.L3 del diseño), generados por un modelo de lenguaje a partir de las definiciones del proyecto y etiquetados a ciegas por otra sesión de la misma familia | Igual que la fila anterior |
| `data/ml/text_classifier.json`, `text_classifier_manifest.json` | Clasificador de texto (regresión logística sobre n-gramas de caracteres) entrenado solo con las frases del autor | MIT |

**Atribución requerida:**

- © colaboradores de OpenStreetMap, datos bajo la [ODbL](https://opendatacommons.org/licenses/odbl/) (<https://www.openstreetmap.org/copyright>).
- © openrouteservice by HeiGIT | Data from OpenStreetMap (<https://account.heigit.org/info/tos>).
- Datos meteorológicos: OpenWeather (<https://openweathermap.org/guide>).

Al ser datos con *share-alike*, quien redistribuya una versión adaptada de ellos debe hacerlo bajo la misma licencia. La licencia MIT del código **no** los relicencia.

## Qué NO está en el repositorio: datos de TomTom

Los términos del portal de TomTom prohíben almacenar y redistribuir los resultados de su API: la cláusula 11.4 prohíbe cachear o almacenar resultados salvo en cachés de cliente de corta vida, la 11.6.1 prohíbe crear bases de datos derivadas con su contenido, y la 20.2.3 prohíbe combinarlo con datos que lo sometan a una licencia *copyleft* (como las ODbL y CC BY-SA de arriba). Por eso **no se publican** ni el histórico heredado (`legacy_tomtom_route_weather_data.csv`) ni las filas TomTom de la muestra de los *notebooks*, ni la salida HTML del `.Rmd` (sus tablas incluían filas de TomTom), y `.gitignore` impide volver a añadirlos por accidente.

**Estado de la historia de git:** el 12-13 de noviembre de 2026 se reescribió la historia de las 24 ramas (`git filter-repo`) para eliminar estos archivos y dos volcados PostgreSQL con datos de TomTom (`backup.sql` y `backup_.sql`, que ya no estaban en la rama principal pero seguían en commits antiguos). Los SHA de los commits cambiaron. **Límite:** GitHub conserva las referencias `refs/pull/*` de los PR antiguos, que siguen apuntando a commits previos a la reescritura, así que esos datos pueden seguir descargables por SHA hasta que GitHub Support los purgue. No hay copias conocidas en forks (0 forks) pero no se puede descartar que alguien clonara el repositorio antes.

Consecuencias que conviene conocer:

- **Los `notebooks` trabajan solo con la muestra de ORS + OpenWeather.** ORS no reporta tráfico en tiempo real, así que sus tiempos de viaje no tienen la componente de tráfico y **las cifras no coinciden con las de la versión anterior** (que mezclaba ORS y TomTom). El `.ipynb` se entrega **sin salidas** (las que traía eran de la ejecución con los datos de TomTom) y hay que ejecutarlo para verlas. El `.Rmd` **no se ha ejecutado con la muestra** (no hay R en el equipo): como `data_source` queda con un único nivel, se añadió una guarda para que `dummyVars` no falle, sin probarla.
- **`tools/merge_legacy_data.py`** (fusión de un solo uso, ya ejecutada) se detiene con un mensaje si no encuentra el CSV de TomTom, sin tocar ninguna base.
- **Dónde queda la línea entre «cifra en prosa» y «dato publicado».** Esta sección dice qué archivos no se publican; lo que no decía es qué pasa con las **cifras** derivadas de TomTom que aparecen en la documentación. Tras la revisión del 24-dic-2026 eso está declarado, con sus precedentes, en [`ANALITICA_MOVILIDAD.md`](ANALITICA_MOVILIDAD.md) §2.3 — **tabla única, no repetida aquí a propósito**: en este PR la misma afirmación duplicada en tres archivos ya provocó tres rondas de correcciones. Resumen de una línea: los recuentos de filas por fuente se publican (precedente: `README.md:25` desde el 5-nov-2026), los niveles y rangos derivados de TomTom no.
- **Tu copia local sigue funcionando.** `data/mobility.db` y `data/raw/route_weather_data.csv` no se versionan. Si el colector guarda resultados de TomTom en tu base local, eso queda bajo tus propias condiciones de uso con TomTom; conviene confirmarlas.

## Qué NO está en el repositorio: coste por zona (NSO Malta)

El criterio de coste de Recomendación usa *Relative Apartment Price Levels by Locality*, de la **National Statistics Office (NSO) Malta**: precio de **venta** de **vivienda** por localidad, como índice con la media nacional = 100, que la propia NSO marca como experimental ([`COSTE_DE_ALQUILER.md`](COSTE_DE_ALQUILER.md)).

**Su licencia está sin verificar:** `nso.gov.mt` devuelve HTTP 403 a las peticiones automatizadas y no se han podido leer sus condiciones de reutilización. **Por eso no se versiona nada**: ni el archivo original ni ninguna cifra derivada. Cada usuario descarga el XLSX a mano y genera `data/ml/coste_zona.csv` y su manifiesto con `tools/build_coste_zona.py`; `.gitignore` y `.dockerignore` excluyen esos dos archivos por nombre, en cualquier carpeta, y, también en todo el repositorio y en mayúsculas o minúsculas, las hojas de cálculo de estas ocho extensiones: `.xls`, `.xlt`, `.xlsx`, `.xlsm`, `.xlsb`, `.xltx`, `.xltm` y `.ods`. **No todas las hojas de cálculo quedan cubiertas:** `.numbers`, `.fods`, `.ots` y `.xlam` quedan fuera y se podrían versionar o copiar a la imagen. Tampoco cubre ningún patrón una copia en otro formato (un CSV exportado a mano con otro nombre, por ejemplo). La pantalla cita la fuente y el año. Antes de redistribuir o publicar cualquiera de esas cifras (también en la memoria), hay que leer el aviso legal de la NSO.

## Otros proveedores

Foursquare y Google Data Commons se usan para contraste y como variables del modelo, y sus datos no se versionan (ya no influyen en ningún archivo publicado: la brecha que dependía de ellos se retiró de `panorama.csv`, ver abajo). Antes de publicar cualquier dato obtenido de ellos, revisa sus condiciones de almacenamiento y redistribución.

## Resuelto: la brecha de oferta se retiró de `data/ml/panorama.csv` (14-nov-2026)

Las columnas de brecha (`esperado`, `brecha_relativa`, `brecha_p10`, `brecha_p90`) eran predicciones de un modelo que, además de los conteos de OpenStreetMap, usaba como variables la **población por zona** (Google Data Commons) y el **tiempo de viaje medio** de las rutas de cada zona, calculado sobre todas las mediciones de la base local, **incluidas las de TomTom**. No se publicaba ninguna fila de TomTom ni de Data Commons, pero el resultado dependía de ellas, y la cláusula 11.6.1 de TomTom habla de «bases de datos derivadas». Además, esa brecha **no estaba validada** (en la validación espacial ningún candidato superó con claridad a la densidad de POIs) y no entraba en ningún puntaje.

**Decisión del autor:** retirar la brecha y conservar las lentes (opción «regenerar sin brecha»). Se hizo con `tools/strip_panorama_gap.py`, que **deriva** el panorama nuevo del anterior (ya verificado) en vez de regenerarlo: vacía solo las columnas de brecha, deja las demás columnas, el orden y las 7.973 filas idénticos (comprobado), no toca `cell_counts.csv` y actualiza el manifiesto (con una sección `derivado` que dice qué se hizo y el hash anterior). No se regeneró con `build_panorama.py --sin-brecha` porque eso recalcularía las lentes desde datos de hoy y, sin el contexto de OpenStreetMap (edificios, alojamiento, paradas) que ya no está disponible, habría cambiado las lentes de mercado, que no tienen relación con la brecha.

**Después (27-dic-2026):** con los POIs recolectados de nuevo y el contexto de OpenStreetMap disponible en el paquete de entrada, `data/ml/` sí se regeneró entero con `build_panorama.py --sin-brecha`. El manifiesto actual ya no lleva la sección `derivado`: el panorama sale de una sola generación, sin brecha.

**Límites que conviene declarar:** (1) los commits anteriores de la historia de git contienen las columnas de brecha de `panorama.csv` (valores de un modelo, no filas de TomTom ni de Data Commons); no se ha reescrito la historia por esto. (2) La pantalla de Recomendación sigue admitiendo una capa opcional de brecha (si la tabla la trae), pero la tabla publicada no la trae y un test (`test_la_tabla_versionada_no_publica_la_brecha`) falla si alguien la vuelve a versionar. (3) Si se regenera el panorama con `tools/build_panorama.py` **sin** `--sin-brecha`, saldrá con brecha: no hay que versionarlo así.
