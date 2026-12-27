# Replicabilidad en otra ciudad

> Sección para la memoria del TFM. Responde a tres preguntas del asesor:
> *«contemplar la posibilidad de replicarse en cualquier ciudad»*, *«posibilidad de escalabilidad»*,
> *«ver si se puede mover a otras ciudades»*.
>
> Todo lo que aquí se afirma sobre el código está verificado contra el repositorio, y se cita por nombre (de archivo,
> función, constante o apartado), no por número de línea, que se desplaza.
> Lo que no se pudo verificar se dice explícitamente al final.

---

## La respuesta corta

**El código es la parte barata. Los datos son la cara, y la validación no existe.**

| Qué haría falta | Coste | ¿Se acelera con dinero o con más código? |
|---|---|---|
| Cambiar las constantes atadas a Malta | Días | Sí |
| Regenerar la rejilla y las lentes de OSM | Horas de cómputo | Parcialmente |
| Reunir el histórico de tráfico | **Meses de reloj** | **No** |
| Recalibrar las correcciones medidas localmente | Requiere una medición nueva | No |
| Demostrar que el sistema funciona en la ciudad nueva | **No se ha hecho nunca, en ninguna ciudad salvo Malta** | No |

La conclusión que esta sección defiende es que **replicar no es portar: es volver a hacer la fase 0**. El
sistema no es una aplicación con un parámetro de ciudad; es un conjunto de decisiones calibradas sobre
unos datos concretos, y varias de esas calibraciones solo existen porque alguien las midió en Malta.

---

## 1. Inventario de ataduras a Malta

Cada fila está comprobada en el código.

| Dónde | Qué está atado |
|---|---|
| `src/city_config.py`: `LOCALIDADES`, `RUTAS` | **7 localidades** con latitud/longitud fijas y **12 rutas** entre ellas. Configuración: se cambia ahí |
| `src/city_config.py`: `SOUTH`, `NORTH`, `WEST`, `EAST` | Extensión de la rejilla escrita a mano: **35,840–35,940 N** y **14,440–14,580 E**. Configuración: al cambiarla, los artefactos por celda quedan rancios (§4.3) |
| `src/city_config.py`: `NIVEL_LOCALIDAD`, `IDIOMA_NOMBRES_OSM` | `8`, el nivel administrativo de los consejos locales malteses en OpenStreetMap, y el idioma preferido de los nombres. Configuración |
| `src/location_scoring.py`: `FOOD_DRINK_OSM_COVERAGE` | `0.611`, **medido en una sola zona de Malta** (ver §5). No es configuración: va marcado como «MEDICIÓN LOCAL» |
| `src/city_config.py`: `PAIS_DATA_COMMONS` | `country/MLT`, el valor por defecto de `--country`. **No es solo una etiqueta**: con ese DCID se pide la serie nacional y de ella sale la tasa de crecimiento que lleva la población de cada zona a un año común. Esa población es el criterio «demanda», así que un país equivocado **escalaría las zonas de la ciudad nueva con el crecimiento de Malta** |
| `src/foursquare_client.py`: `_CATEGORY_RULES` | Reglas de categorías «ajustado tras revisar nombres reales devueltos por Foursquare **para Malta**». Marcadas como «MEDICIÓN LOCAL» |
| `src/forecasting.py`: `ORDER`, `SEASONAL_ORDER`, `VALIDATION_NOTE` | Órdenes del pronóstico elegidos, y nota de validación escrita, sobre el tráfico de Malta. Marcados como «MEDICIÓN LOCAL» |
| `src/foursquare_client.py`: `build_search_points` | Distancias calculadas con aproximación **plana**, justificada «a la escala de Malta, donde ningún corredor supera ~10km» |
| `src/poi_client.py`: `fetch_pois` | El rectángulo de consulta a Overpass se deriva de las localidades, con un margen de 0,015° |
| `src/city_config.py`: `CANARIO_BBOX`, `CANARIO_MIN_ELEMENTOS`, `BBOX_COSTA` | La caja de prueba de los espejos de Overpass y la de la línea de costa, independientes de la rejilla. Configuración |
| `src/business_type_classifier.py`, `src/sectores.py` | Palabras clave y catálogo de sectores **en español** |
| `data/text/*.psv`, `data/ml/text_classifier.json` | Frases de entrenamiento del clasificador de texto, **en español** |
| `src/route_extraction.py`: `DEFAULT_ORS_INTERVAL_MIN`, `DEFAULT_TOMTOM_INTERVAL_MIN` | Los intervalos de muestreo (**15 min** ORS, **27 min** TomTom) están «calculados para 12 rutas dentro de las cuotas gratuitas» |
| Dashboards | Zoom fijo: `panorama_section.py` (`ZOOM_ISLA = 10.5`, `ZOOM_CELDA = 15.5`), `recommendation_dashboard.py` (`ZOOM_ISLA = 11.5`, `ZOOM_ZONA = 13.5`) y `maps_dashboard.py` (`zoom=11.5` en `render_route_map`); y textos que nombran Malta |

Además, hay **supuestos de Malta escritos dentro de la lógica del ML**, que no son constantes de
configuración sino afirmaciones sobre el territorio: en `src/ml/business_profiles.py`, «78 % de los
edificios de Malta son `building=yes`» y el recuento de mayoristas cartografiados en toda Malta (en sus
comentarios y en `PROVEEDORES_POI`); en `src/poi_client.py`, `CATEGORY_TAGS` («En la rejilla de Malta solo
tienen POIs cinco de los ocho»); y en el encabezado de `src/sectores.py`, ~141 km² del este urbano frente a
316 km² de la isla.

> Nota de cautela al citar: la cifra de mayoristas depende de las etiquetas que se cuenten (`wholesale` y
> `trade`), como explica el comentario de `PROVEEDORES_POI`. Al citarla en la memoria, decir con cuáles.

**La configuración de ciudad está en `src/city_config.py`** (un módulo de Python). Reúne las filas de la
tabla marcadas como configuración; el resto sigue atado. No reúne el idioma del texto libre (palabras clave,
catálogo de sectores y frases de entrenamiento), que no es un parámetro, ni el tamaño de celda, que es una
decisión de método, ni las mediciones locales, enumeradas en `MEDICIONES_LOCALES`. `src/config.py` sigue
conteniendo claves de API, la conexión a la base y la elección de proveedor de tráfico.

**Entre la configuración y la medición local hay una tercera categoría: valores elegidos y calibrados a Malta.**
No son números medidos, así que no llevan la marca de «MEDICIÓN LOCAL», pero tampoco son universales y no se
pueden copiar a otra ciudad sin volver a elegirlos:

- `HIGH_DELAY_THRESHOLD_MIN` (`src/config.py`): a partir de cuánta duración un viaje se etiqueta «Alta demora».
  Define el objetivo de la clasificación y se calibró al tráfico de Malta.
- `DEFAULT_CORRIDOR_SPACING_KM` (`src/foursquare_client.py`): separación de los puntos de búsqueda, ajustada a la
  cuota gratuita con las localidades y rutas actuales. Con más localidades o rutas más largas hay más llamadas y
  nada las frena: el recolector (`src/poi_extraction_foursquare.py`) las cuenta y avisa en el log al pasar de 500 en
  el mes (`FREE_TIER_MONTHLY_LIMIT`), después de haberlas hecho.
- `DEFAULT_ORS_INTERVAL_MIN` y `DEFAULT_TOMTOM_INTERVAL_MIN` (`src/route_extraction.py`): los intervalos de
  muestreo, calculados para el número de rutas actual (§4.2).

### Cuánto acoplamiento hay, medido

**Estas cifras son anteriores a la extracción** de `src/city_config.py` y no describen lo que queda por
cambiar: para las filas marcadas como configuración basta hoy con editar ese módulo. Se conservan porque
dimensionaron el refactor. El borrador de trabajo estimaba que una configuración de ciudad «toca 14 módulos y unas 15
pruebas». Medido entonces con el AST de Python sobre los archivos que importaban `src.locations` o `src.ml.grid`, o
que usaban `NIVEL_LOCALIDAD` o `FOOD_DRINK_OSM_COVERAGE`:

- **27 archivos de producción** (16 en `src/`, 4 en `streamlit_app/`, 7 en `tools/`).
- **20 archivos de prueba.**

Era una cota inferior: no contaba las pruebas que fijan literales de Malta sin importar esos módulos. Frente
a la estimación de partida, los módulos resultaban ser casi el doble (27 frente a 14) y las pruebas algo
más (20 frente a 15).

---

## 2. Lo que sí es portable

Un inventario honesto tiene que decir también qué no está atado, o la sección se vuelve una lista de
defectos en vez de un análisis.

- **La rejilla no está escrita a mano, se deriva.** `src/ml/grid.py` fija el tamaño de celda en
  **250 m** (`CELL_SIZE_M`) y el número de filas y columnas sale de la extensión: `N_ROWS = 45`, `N_COLS = 51`,
  **2.295 celdas** (comprobado ejecutando el módulo). Cambiar el rectángulo recalcula todo solo. Lo atado
  es el rectángulo, no la maquinaria.
- **La resolución de zonas demográficas es por nombre**, no por identificador maltés
  (encabezado de `src/demographics_client.py`): basta con dar los nombres de las zonas de la ciudad nueva.
- **La capa demográfica se diseñó explícitamente para moverse.** El encabezado de `src/demographics_client.py`
  declara que está «diseñada para transicionar a otras ciudades SIN cambiar código», y
  el de `src/demographics_extraction.py` repite la intención. Es una **intención de diseño declarada**, no una
  transferencia comprobada, y conviene no confundirlas (ver §7).
- **El aparato metodológico es independiente de la ciudad**: el protocolo preregistrado, la separación
  entre dato observado y dato corregido, el bootstrap de días completos y la validación fuera de muestra.
  Son decisiones de método, no de territorio.

Ese último punto es el que más conviene defender en la memoria: **lo que se replica bien no es el
software, es el método.** Con una matización honesta: que el *método* sea portable no significa que el
*código que lo implementa* lo sea. Varios módulos de validación (`src/ml/validation.py`,
`closure_labels.py`, `closure_features.py`) importan la rejilla o las localidades, así que están atados a
Malta aunque el procedimiento que ejecutan no lo esté.

---

## 3. El coste de código

Cambiar las constantes del inventario es trabajo mecánico, con la batería de pruebas como red. El orden
de magnitud es de **días, no de semanas**, y el propio repositorio lo facilita: hay una suite que cubre
los módulos afectados y que rompería al tocar la rejilla
(en `tests/test_ml_grid.py`, `test_la_rejilla_es_fija_y_cubre_el_area` entre otros, y en `tests/test_ml_lenses.py`,
`test_solo_salen_las_celdas_activas_y_el_indice_es_cell_id`, fijan las 2.295 celdas).

Esta cifra es una estimación de esfuerzo y **no está medida**. Es la única afirmación de coste de esta
sección que no se apoya en una comprobación.

---

## 4. El coste de datos: tres cosas que no se compran

### 4.1 El histórico de tráfico no se puede retroactivar

El recomendador usa seis criterios y uno de ellos, la accesibilidad, sale del histórico de mediciones de
ruta. Ese histórico se construye **muestreando el presente**: ORS cada 15 minutos y TomTom cada 27
(`DEFAULT_ORS_INTERVAL_MIN` y `DEFAULT_TOMTOM_INTERVAL_MIN`, en `src/route_extraction.py`). No existe forma de pedir el pasado.

Para otra ciudad hay que empezar de cero y **esperar meses**. No se acelera con dinero ni con código: es
tiempo de reloj.

Conviene además no idealizar el histórico que sí existe. En Malta, medido el 6 de noviembre de 2026 sobre
82 días, la recolección corrió el **55 % de los ciclos esperados** (6.765 de unos 12.300) y hubo 22 huecos
de más de dos horas que suman el **47,5 % de la ventana** (`README.md`, «Huecos de recolección»). **No es un
fallo**: el equipo anfitrión se apaga a propósito porque el volumen acumulado se considera suficiente (mismo
apartado). Pero
sí significa que «meses de histórico» es, en la práctica, bastante menos cobertura de la que la frase
sugiere, y que una ciudad nueva heredaría el mismo problema operativo.

### 4.2 Las cuotas gratuitas atan el diseño del muestreo

Los intervalos de 15 y 27 minutos no son una decisión metodológica: están «calculados para 12 rutas dentro
de las cuotas gratuitas» (comentario de `src/route_extraction.py` sobre esos intervalos). Una ciudad con más rutas obliga a **recalcular
los intervalos**, lo que cambia la resolución temporal de todos los análisis de tráfico. Más rutas no es
solo más tiempo: es otro muestreo.

### 4.3 Hay que regenerar `data/ml/` entero

Los conteos por celda, las lentes de OSM y el panorama (`data/ml/cell_counts.csv`, `cell_places.csv`,
`panorama.csv` y sus manifiestos) son artefactos derivados de los datos malteses. Regenerarlos exige
volver a consultar Overpass, y el proyecto se autoimpone una pausa de **12 segundos entre peticiones** por
cortesía con un servicio público gratuito: `PAUSA_S = 12` en `tools/download_osm_context.py`,
`tools/download_osm_history.py` y `tools/build_cell_places.py`, esta última con el comentario «para
no cargar el servicio público».

La pausa es configurable con `--pausa` en las dos primeras herramientas (su función `main`),
pero **no en `build_cell_places.py`**,
donde está fija. Y reducirla traslada el coste al servicio ajeno.

> Corrección respecto a versiones anteriores de este análisis, que decían «Overpass obliga a pausas de
> 12 s»: la pausa la decide el proyecto. **El repositorio no documenta en ningún sitio que Overpass la
> exija**, y sus comentarios solo apelan a la cortesía. Dicho esto, el cliente de POIs sí reintenta ante
> respuestas 429 (`OverpassClient._create_session`, en `src/poi_client.py`), es decir, el código da por hecho que el servicio limita el
> ritmo de alguna forma; cuál es ese límite exacto no se comprobó.

El clasificador de texto es un caso aparte: se entrena con `data/text/*.psv`, **en español**, y no consulta
Overpass. Una ciudad de otro idioma no necesita regenerarlo: necesita **reescribir las frases de
entrenamiento**.

La rejilla, en cambio, no es un artefacto de `data/ml/`: es configuración, y por eso aparece en el
inventario del §1 y no aquí. Lo que sí hace cada artefacto por celda es **grabar en su manifiesto la rejilla
con que se generó**: al leerlo se compara y, si no coincide, se declara rancio y no se usa. Los artefactos
versionados son anteriores a esa clave y se les atribuye la rejilla de Malta, así que dejan de valer en cuanto
se cambia.

La descarga histórica de OpenStreetMap (`data/osm_history/`, del estudio de riesgo de cierre) no lleva celdas
sino coordenadas, y se protege de otra forma: su manifiesto y su huella graban la **caja** pedida, que tiene que
ser la configurada (`download_osm_history.problema_de_area`). Si no lo es, ni se analiza ni se descarga encima: la
caja nueva va en otra carpeta. Si la huella es de otra caja que la carpeta y la configuración, al descargar no se
aplica, y lo ya verificado solo se reescribe con `--sobrescribir`.

---

## 5. Caso de estudio: la constante 0,611

Este es el ejemplo que mejor explica por qué replicar no es portar, y merece ir en la memoria con detalle.

Overpass ve menos restaurantes que Foursquare. Para la categoría de restauración, el conteo de competencia
se corrige dividiendo por `FOOD_DRINK_OSM_COVERAGE = 0.611` (`src/location_scoring.py`).

Conviene decir con precisión qué significa ese 61,1 %, porque es fácil contarlo mal —y esta misma sección
lo contó mal en un borrador—. El código dice que Overpass ve «~61 % de los restaurantes reales **que ve
Foursquare**» (encabezado de `src/location_scoring.py`). **La referencia es Foursquare, no la realidad.** Que
Foursquare vea todos los locales que existen no está establecido en ninguna parte del proyecto, así que la
corrección no convierte el conteo en el número verdadero de restaurantes: lo lleva a la escala de otro
censo, también parcial.

Qué sabemos de ese número. Los puntos 1 y 2 están comprobados **como lo que el código declara**, no como
medición reproducida, porque reproducirla hoy es imposible (punto 5):

1. **De dónde salió.** De comparar Overpass con Foursquare en los únicos círculos donde Foursquare no
   estaba topado en 50 resultados (`tools/compare_overpass_foursquare.py`, función `report`, sección A1).
2. **Dónde se midió.** No «en Malta» en general: el propio código dice que es «una observación puntual de
   Malta y puede no generalizar igual a zonas mucho más densas que donde se midió (**cerca de Marsaskala,
   la menos densa de las 7**)» (comentario sobre `FOOD_DRINK_OSM_COVERAGE` en `src/location_scoring.py`).
3. **El sesgo está declarado como hipótesis.** El script avisa de que en zonas saturadas Foursquare es una
   muestra «**posiblemente** sesgada» hacia locales populares, lo que **sobreestimaría** la cobertura de
   OSM (encabezado de `tools/compare_overpass_foursquare.py`). El propio autor del código lo plantea como riesgo,
   no como hecho medido.
4. **Entró como literal.** Un único commit (`adb31b1`, 5 de noviembre de 2026) la introdujo ya escrita.
   Nunca se ha recalculado.
5. **No es reproducible desde el repositorio.** La medición necesita `logs/foursquare_collector.log`.
   Ese archivo está en `.gitignore` (regla `logs/*` de `.gitignore`; de `logs/` solo se versiona `.gitkeep`) y
   **en el disco mide 0 bytes**. Sin él, el propio script omite la sección A1 con un aviso. No existe
   ningún test que calcule el valor: `test_competencia_food_drink_se_corrige_por_cobertura_de_osm` solo lo usa
   como dato.

La consecuencia para la replicabilidad es directa y no es cómoda: **en otra ciudad ese número sería otro,
desconocido, y hoy no hay manera de volver a medirlo ni siquiera en Malta sin rehacer la recolección de
Foursquare.** Es una constante calibrada, no un parámetro de configuración, y la diferencia entre ambas
cosas es justo lo que hace que «cambiar la ciudad» no sea un refactor.

**Lo que se hizo al respecto:** las constantes de este tipo están marcadas en el código como
*MEDICIÓN LOCAL* y enumeradas en `city_config.MEDICIONES_LOCALES`, fuera de la configuración, para que nadie
las copie a otra ciudad suponiéndolas universales.

---

## 6. Qué se podría replicar hoy, y qué no

Honestamente, por fases, con lo que cada una permite prometer:

| Fase | Qué se obtiene | Qué hace falta | ¿Se puede prometer? |
|---|---|---|---|
| **A. Panorama urbano** (rejilla, lentes de OSM, densidad y mezcla de usos) | El mapa de celdas y el análisis de la ciudad | Solo OSM y tiempo de cómputo. **No necesita histórico de tráfico** | **Sí** |
| **B. Demografía por zona** | Población y referencias por zona | Data Commons con los nombres de la ciudad nueva | Sí, si la ciudad está cubierta |
| **C. Recomendador con 5 de 6 criterios** | Puntaje sin accesibilidad | Lo anterior, más recalibrar la corrección de cobertura | Con reservas: el criterio que falta es uno de los seis |
| **D. Recomendador completo** | Los 6 criterios | **Meses de histórico de tráfico** | No a corto plazo |
| **E. Sistema validado** | Evidencia de que las recomendaciones son buenas | Datos de resultados de negocio, que **no existen ni para Malta** (ver la nota de abajo sobre el riesgo de cierre) | **No** |

> **Sobre la fase E, para no dar una impresión falsa de vacío.** El proyecto sí intentó una validación
> indirecta: construyó etiquetas de «riesgo de cierre» a partir del histórico de OpenStreetMap
> (`src/ml/closure_labels.py`, resultado en `docs/RESULTADO_RIESGO_CIERRE.json`). No se usa como
> validación del recomendador por dos razones: el propio diseño la califica de «una señal de entorno, no
> una probabilidad de cierre» (`docs/DISENO_ML_RECOMENDACION.md`, sección 3.M), y el resultado no fue utilizable.
> En otra ciudad ese camino exigiría además un histórico de OSM propio.

Si se quisiera una demostración de escalabilidad para la memoria, la fase A es la que la da: elegir una
ciudad con buena cobertura de OSM, generar la rejilla y las lentes, y enseñar que el panorama se
construye. Es una prueba real y barata. **Lo que no se debe prometer es el recomendador completo**: sin
histórico de tráfico no hay accesibilidad, y sin accesibilidad falta uno de los seis criterios.

---

## 7. La afirmación más importante de esta sección

**El sistema no se ha validado nunca fuera de Malta.** Se buscó cualquier rastro de otra ciudad o país en
`src/`, `streamlit_app/`, `tools/`, `tests/` y `docs/`: no hay ninguno.

Y conviene añadir el matiz que el código mismo aporta: la capa demográfica **declara** estar diseñada para
moverse sin cambiar código (encabezado de `src/demographics_client.py`), pero bajo su propio epígrafe «estado de
validación» reconoce estar probada solo con «las 7 zonas de Malta». Intención de diseño y
evidencia de transferencia no son lo mismo, y la memoria no debería confundirlas.

Que no haya evidencia de transferencia **no es un defecto del trabajo**: validar en una segunda ciudad
exigiría repetir la fase 0 completa, que es un TFM entero. Es una limitación declarada, y declararla vale
más que insinuar una portabilidad que nadie ha comprobado.

---

## 8. Lo que esta sección no afirma

- **No afirma que replicar sea inviable.** Afirma que el coste está en los datos y en la validación, no
  en el código.
- **No estima plazos con precisión.** «Días» para el código y «meses» para el histórico son órdenes de
  magnitud; solo la segunda se apoya en una medición (los intervalos de muestreo y los 82 días de Malta).
- **No afirma que el 0,611 sea incorrecto.** Afirma que es una observación local, con sesgo declarado, no
  reproducible hoy desde el repositorio, y que por tanto no puede viajar a otra ciudad.
- **No comprueba que `NIVEL_LOCALIDAD = 8` sea el nivel de los consejos locales malteses en
  OpenStreetMap.** Eso lo sostiene únicamente el comentario del código; no se verificó contra OSM.
- **No ha medido** el esfuerzo del refactor de configuración. Los 27 módulos y 20 archivos de prueba midieron,
  antes de hacerlo, el **acoplamiento por importación**: no el trabajo, ni lo que queda atado hoy.
- **No comprueba qué límites impone Overpass.** Solo que el repositorio no documenta que la pausa de 12 s
  sea obligatoria. El cliente de POIs reintenta ante respuestas 429, así que algún límite hay.
- **No comprueba que ORS y TomTom no ofrezcan histórico.** Que el pasado no se pueda pedir es una
  propiedad de esas API, no del código de este proyecto.
- «Una ciudad nueva heredaría el mismo problema operativo» (§4.1) es una **inferencia**, no una medición:
  los huecos de Malta se explican por cómo se operó este equipo concreto.
- **La ausencia de validación externa no se puede demostrar**, solo no refutar. Se buscó rastro de otras
  ciudades y países en código, pruebas, documentación y configuración, y no apareció ninguno.
