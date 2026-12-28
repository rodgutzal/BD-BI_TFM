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
| Demostrar que el sistema funciona en la ciudad nueva | **No se ha hecho nunca, en ninguna ciudad salvo Malta** (la prueba de humo del §9 construye el panorama, no lo valida) | No |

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

- **La rejilla no está escrita a mano, se deriva.** `src/ml/extension.py` fija el tamaño de celda en
  **250 m** (`CELL_SIZE_M`) y calcula de la extensión el número de filas y columnas: `N_ROWS = 45`, `N_COLS = 51`,
  **2.295 celdas** (comprobado ejecutando el módulo); `src/ml/grid.py` los toma de ahí. Cambiar el rectángulo
  recalcula todo solo. Lo atado es el rectángulo, no la maquinaria.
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
ser la que hoy se pediría: la rejilla hasta su borde real, no hasta `NORTH` y `EAST`
(`download_osm_history.problema_de_area`). Si no lo es, ni se analiza ni se descarga encima: la caja nueva va en otra
carpeta. Si la huella es de otra caja que la carpeta y la configuración, al descargar no se aplica, y lo ya
verificado solo se reescribe con `--sobrescribir`.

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
| **A. Panorama urbano** (rejilla, lentes de OSM, densidad y mezcla de usos) | El mapa de celdas y el análisis de la ciudad | Solo OSM y tiempo de cómputo. **No necesita histórico de tráfico** | **Sí, con las salvedades del §9**: en una ciudad costera continental el paso de la costa no se puede usar |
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

La demostración de escalabilidad de la fase A se hizo con Santander (§9): el panorama se construye, y la
prueba destapó dos fallos que impiden darlo por bueno sin revisarlo. **Lo que no se debe prometer es el
recomendador completo**: sin histórico de tráfico no hay accesibilidad, y sin accesibilidad falta uno de
los seis criterios.

---

## 7. La afirmación más importante de esta sección

**El sistema no se ha validado nunca fuera de Malta.** La única ejecución fuera de Malta es la prueba de
humo del §9, que comprueba que una parte de la cadena corre, no que sus resultados sean buenos.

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
  OpenStreetMap.** Eso lo sostiene el comentario del código. La prueba del §9 comprobó el nivel 8 **para
  España** (es el del municipio), y eso no dice nada nuevo sobre Malta.
- **No ha medido** el esfuerzo del refactor de configuración. Los 27 módulos y 20 archivos de prueba midieron,
  antes de hacerlo, el **acoplamiento por importación**: no el trabajo, ni lo que queda atado hoy.
- **No comprueba qué límites impone Overpass.** Solo que el repositorio no documenta que la pausa de 12 s
  sea obligatoria. El cliente de POIs reintenta ante respuestas 429, así que algún límite hay.
- **No comprueba que ORS y TomTom no ofrezcan histórico.** Que el pasado no se pueda pedir es una
  propiedad de esas API, no del código de este proyecto.
- «Una ciudad nueva heredaría el mismo problema operativo» (§4.1) es una **inferencia**, no una medición:
  los huecos de Malta se explican por cómo se operó este equipo concreto.
- **La ausencia de validación externa no se puede demostrar**, solo no refutar. Antes de la prueba del §9 se
  buscó rastro de otras ciudades y países en código, pruebas, documentación y configuración, y no apareció
  ninguno.

---

## 9. Prueba de humo: Santander (26 de diciembre de 2026)

Se corrió la parte de la cadena que no necesita histórico de tráfico (POIs, contexto de OSM, panorama,
calles y costa) apuntando el proyecto a Santander (España), con los datos de salida en un directorio temporal
fuera del repositorio. La excepción fueron el latido y el registro del recolector de POIs, que fueron a `logs/`
(§9.2). **Demuestra que esa parte corre; no valida ningún resultado.** Todo el dato es de
© colaboradores de OpenStreetMap (ODbL), salvo la población de §9.3, y las cifras son las de ese día: el mapa
cambia.

**En una frase: el panorama se construye en menos de dos minutos, pero el paso de la costa lo reducía a 9
celdas de 1283 sin dar ningún error (ya corregido, §9.4), y un punto de localidad mal elegido bastaba para vaciar
el centro de la ciudad sin ningún aviso (corregido después: la consulta de POIs sale ahora de la rejilla, §9.4).**

### 9.1 Cómo se elige la ciudad: no se puede sin editar Python

No hay variable de entorno, opción de línea de órdenes ni importación alternativa: **para apuntar el
proyecto a otro sitio hay que editar `src/city_config.py`**, un módulo versionado. Este bloque, pegado al
final del archivo, redefine las claves y es el que se ejecutó. Se deshace con
`git checkout -- src/city_config.py`.

```python
LOCALIDADES = {
    "Santander": (43.4619, -3.8100),
    "El Sardinero": (43.4745, -3.7820),
    "Santa Cruz de Bezana": (43.4429, -3.9049),
    "Camargo": (43.4301, -3.8616),
    "El Astillero": (43.4002, -3.8186),
}
_RUTAS_HUB = [("Santander", "El Sardinero"), ("Santander", "Santa Cruz de Bezana"),
              ("Santander", "Camargo"), ("Santander", "El Astillero")]
_RUTAS_EXTRA = [("Camargo", "El Astillero"), ("El Sardinero", "Santa Cruz de Bezana")]
RUTAS = _RUTAS_HUB + _RUTAS_EXTRA
SOUTH, NORTH = 43.386, 43.489
WEST, EAST = -3.919, -3.767
NIVEL_LOCALIDAD = 8
IDIOMA_NOMBRES_OSM = "es"
PAIS_DATA_COMMONS = "country/ESP"
BBOX_COSTA = (43.35, -3.95, 43.50, -3.75)
CANARIO_BBOX = (43.458, -3.810, 43.468, -3.795)
CANARIO_MIN_ELEMENTOS = 20
```

**El punto de El Sardinero es el único de los cinco que no sale de un nodo de OSM**: es una decisión, tomada para
que la caja de POIs alcanzara el frente marítimo. Los otros cuatro son los de sus nodos `place=city` (Santander)
y `place=town` (Santa Cruz de Bezana, Camargo y El Astillero), con diferencias de pocos metros.

La rejilla resultante tiene **46 filas × 50 columnas = 2300 celdas** de 250 m, es decir, **11,50 × 12,50 km**
(Malta: 2295 celdas). Como filas y columnas se redondean hacia arriba, el borde real de la rejilla pasa del
configurado: al norte llega a 43,489306 y al este a -3,764359. Por eso, con la caja de POIs de entonces (las
localidades más 0,015°), **no quedaba entera dentro: se pasaba unos 213 m al este**. Hoy la caja se deriva de la
rejilla (§9.4) y con este mismo bloque la cubre sin tocar ningún margen (lo comprueba `tests/test_city_config.py`,
sin red).

**Tampoco cubre todo el municipio de Santander.** Comparando su límite y la línea de costa de OSM con el borde
real de la rejilla, quedan fuera tierra al norte (hasta unos 615 m, entre las longitudes -3,827 y -3,785) y la
punta oriental (unos 80 m). Camargo y Santa Cruz de Bezana también sobresalen en parte.

### 9.2 Comandos

En PowerShell, desde la raíz del proyecto. **Las opciones de destino van siempre explícitas**: sus valores por
defecto son los datos reales de Malta.

```powershell
$s = "$env:TEMP\santander_smoke2"
python -m src.poi_extraction --db "$s\santander.db" --csv "$s\route_weather_data.csv"
python tools/download_osm_context.py --out "$s\osm_context" --dry-run   # comprobar que la caja es la de Santander
python tools/download_osm_context.py --out "$s\osm_context"
python tools/build_panorama.py --db "$s\santander.db" --contexto "$s\osm_context" --out-dir "$s\ml" --sin-brecha
python tools/build_cell_places.py --data-dir "$s\ml"
python tools/build_coastline.py --data-dir "$s\ml"
```

`--db` y `--csv` de `src.poi_extraction` se añadieron para esta prueba: sin ellas el recolector solo sabía
escribir en `data/mobility.db`. Con `--db` distinto del de por defecto **no se escribe el latido**
(`logs/poi_heartbeat`), que comparte con el contenedor recolector; esa protección se añadió después de la
prueba, en la que el latido se restauró a mano. El registro (`logs/poi_collector.log`) **sigue yendo a
`logs/`**.

En los dos últimos pasos las respuestas se descargaron antes, con las consultas y la función de petición de
las propias herramientas, para poder examinarlas, y las herramientas se ejecutaron sobre esos archivos
(`--crudo` y `--crudo-calles`).

### 9.3 Qué funcionó

| Paso | Duración | Peticiones | Resultado |
|---|---|---|---|
| POIs | 2,6 s | 1 | **4458 POIs**: business 2499, food_drink 909, belleza 299, school 160, hospital 153, sport 144, alojamiento 122, taller 85, leisure 80, mall 7 |
| Contexto de OSM | 77 s (72 de pausas) | 7 | Sin trozos fallidos. Elementos: edificios 24 423, transporte 1321, industria 183, alojamiento 126, suelo residencial 87 |
| Panorama sin brecha | 2,9 s | 0 | **1283 celdas activas** de 2300, 12 830 filas (10 perfiles). El alojamiento del contexto se descarta porque ya viene en los POIs |
| Calles y localidades | 15 s de descarga (12 de pausa) y 4 s de cálculo | 2 | 9 localidades, 1432 calles con nombre; 93 celdas por cercanía, 18 sin localidad, 212 sin calle |
| Costa | 1,4 s de descarga y 1,3 s de cálculo | 1 | En la prueba salió con código 0 **con un resultado inservible**; ahora se niega a escribir (§9.4) |

- **El centro entra**: en el rectángulo del canario (el centro de Santander) hay **1041 POIs**, y los **265
  elementos de restauración** que devuelve el canario están todos entre los POIs guardados.
- **`NIVEL_LOCALIDAD = 8` sirve en España**: la consulta devolvió 9 municipios, los cuatro configurados
  (Santander, Santa Cruz de Bezana, Camargo y El Astillero) y cinco vecinos (Marina de Cudeyo, Medio Cudeyo,
  Piélagos, Villaescusa y Ribamontán al Mar).
- **El canario de los espejos pasa** en la caja elegida, con 265 elementos frente a un mínimo de 20. Solo se
  probó con la fecha actual, no con las fechas pasadas en que se usa de verdad.
- **Data Commons tiene `country/ESP`**: una llamada a su API REST devolvió 4 fuentes de población, con
  observaciones entre 1960 y 2026. No se probó a través del cliente del proyecto, porque `datacommons-client`
  no estaba instalado en el equipo, ni la resolución de las localidades por nombre.

### 9.4 Qué se rompió

**La costa, en una ciudad costera continental, daba un resultado falso sin fallar.** Llegaron **67 tramos** de
`natural=coastline`: **29 cerraron en anillo** (uno cada uno, islotes) y los **38 restantes forman un conjunto
que no cierra**, la costa continental, cortada por la caja. La herramienta imprimió

```
AVISO: 1 conjuntos de tramos de costa sin cerrar: la clasificación puede fallar cerca de ellos.
67 tramos -> 29 anillos | 2300 celdas | {'tierra': 3, 'cercana': 26, 'mar': 2271}
sobre las 1283 celdas activas del panorama: {'mar': 1274, 'cercana': 8, 'tierra': 1}
```

y **salió con código 0**. El 98,7 % de la rejilla y el 99,3 % de las celdas activas quedaban como mar. El
manifiesto era coherente (`places.verify_coast` no encontraba problemas), así que la aplicación lo aceptaba:
con esos archivos, `panorama_section.load_data` dejaba **9 celdas de las 1283**. El aviso, además, se quedaba
corto: la clasificación no fallaba «cerca» de los tramos abiertos, sino en toda la ciudad.

Se esperaba otra cosa: que no cerrara ningún anillo y la herramienta saliera con «Overpass no devolvió ninguna
costa cerrada». Eso decían los docstrings de `places.parse_coastline` y `tools/build_coastline.py`, y era falso
en cuanto hay un anillo cerrado, como un islote, dentro de la caja.

**Ya tiene cortafuegos.** `tools/build_coastline.py` se niega a escribir si queda algún conjunto de tramos sin
cerrar, sale con código 1, explica qué hacer y avisa si en el directorio queda un artefacto anterior. Con
`--permitir-costa-abierta` escribe de todos modos, para inspeccionarlo: el manifiesto graba
`costa_abierta_forzada`, `places.verify_coast` lo rechaza y la aplicación no filtra con él y lo avisa en
pantalla. Lo mismo con un manifiesto anterior que declare `tramos_sin_cerrar` mayor que cero. Pasándole la
respuesta guardada de Santander, no escribe nada. Con Malta no cambia nada: en una ejecución a un directorio temporal salieron 93 tramos, 36 anillos, ninguno sin
cerrar, y un `cell_coast.csv` idéntico byte a byte al versionado. Una ciudad de interior, que no tiene
`coastline`, ya salía con código 1 sin escribir.

El cortafuegos evita el daño, pero **no hace que el paso sirva en una costa continental**: agrandar
`BBOX_COSTA` no lo arregla, porque una costa continental no se cierra en ninguna caja local. Allí no hay que
generar `cell_coast.csv`. Se comprobó con `panorama_section.load_data` sobre una copia de la salida sin ese
archivo: no falla y conserva las 1283 celdas (`places.read_coast` devuelve `None`; `places.verify_coast` informa
de que falta el manifiesto). Con el `cell_coast.csv` de Malta en su lugar ocurre lo mismo: se declara rancio por
ser de otra rejilla, no se usa y `avisos_de_rejilla` lo dice. Se probaron esas funciones, no la pantalla en el
navegador.

**El punto de cada localidad decidía qué POIs existían, y nada lo comprobaba (corregido).** El recolector **no
usaba la rejilla**: pedía la envolvente de las localidades más 0,015° (`OverpassClient.fetch_pois`). En un primer
intento, con cuatro localidades, se puso como punto de cada municipio el que devuelve `out center` de Overpass.
**No es un centroide, sino el centro de la caja envolvente** del polígono, y es fácil tomar uno por otro: para
Santander da (43,4646, -3,8261), mientras el centroide de área es (43,4639, -3,833). Ninguno es la ciudad. La
caja de POIs terminaba unos 90 m antes de su centro (-3,8100), de donde **se deduce que el centro entero
quedaba sin POIs**: es una deducción geométrica (el recolector solo pide dentro de su caja), no una medición
conservada, porque la base de ese intento se borró. No saltó ningún error ni aviso: las celdas sin datos se ven
igual que las celdas sin negocios. Con Camargo pasaba algo parecido, con unos 2 km entre ese punto y el núcleo.

La corrección fueron **dos cambios**: mover los puntos al núcleo urbano y **añadir El Sardinero como quinta
localidad**. Solo con mover los puntos de las cuatro primeras no bastaba: la caja habría acabado al este en
-3,795, unos 2,5 km antes que la rejilla.

**El mismo acoplamiento dejaba un hueco en los datos reales de Malta.** No era solo un riesgo de una réplica:
afectaba al propio proyecto. La rejilla de Malta (45 × 51) se pasaba de aquella caja unos 779 m al sur,
886 m al norte y 550 m al oeste. Medido sobre los artefactos de `data/ml/` de ese día, recolectados con ella y antes
de la recolección que se cuenta más abajo:

- **433 de las 2295 celdas** tienen el centro fuera de la caja de POIs.
- **235 de ellas tienen edificios**: 1519 de los 15 590 de la rejilla (**9,7 %**). De esas 235, **232 están
  clasificadas `tierra`** y 3 `cercana`.
- La que más tiene es `r14c00` (35,8726, 14,4414), `tierra`, con 60 edificios.
- **Ninguna de las 235 tiene un solo POI del recolector.** Dentro de la caja, en cambio, les pasa a 642 de las
  1184 celdas con edificios (54 %). «Fuera» se define por el **centro** de la celda, así que hay dos casos:
  - En **221** la celda entera queda fuera de la caja. Ahí el cero es aritmética: no se pidió nada.
  - En **14** la caja cubre parte de la celda (entre el 36 y el 46 % de su superficie). Esa parte **sí se pidió** y
    no apareció ni un POI: es un dato observado. Sus 157 edificios pueden estar en la parte que no se pidió.
- Contando además el contexto de OSM (transporte, alojamiento e industria), que **se pidió hasta los bordes
  `NORTH` y `EAST`**, más allá de la caja de POIs, se quedan sin nada más que edificios 439 de 1184 dentro (**37 %**) y
  167 de 235 fuera (**71 %**). **No prueba causalidad**, pero es la huella que cabría esperar si la causa fuera la
  cobertura.

**Y el hueco se oculta a sí mismo.** Una celda solo es activa si hay algún POI del recolector en ella o en sus
ocho vecinas (`cell_counts.active_mask`; el contexto no cuenta). Por eso **199 de las 235 no aparecen en el
panorama**, `r14c00` entre ellas: la falta de dato se presenta como ausencia de ciudad. Y no están vacías: en 56
de esas 199 el contexto sí encuentra algo (92 elementos de transporte, 13 de industria y 6 alojamientos). Las
otras 36 aparecen, activas por sus vecinas y con cero POIs del recolector propios; 24 de ellas no tienen
tampoco contexto.

No es que se haya comprobado que no hay negocios: en 221 de las 235 celdas **nunca se pidieron**, y en las otras 14
se pidió solo una parte. Cuántos había en lo que no se pidió no se sabía con esos datos.

**Corregido en el código.** La caja sale ahora de `poi_client.caja_de_consulta`: la rejilla hasta su borde real,
unida a los círculos de 1.500 m de cada localidad, que es hasta donde cuenta competidores
`location_scoring.zone_competition` y que pueden salirse de la rejilla. Sigue siendo una sola petición. Al
replicar ya no hay que ajustar ningún margen; `--margin-deg` queda como un extra opcional sobre esa caja (por
defecto, 0). Dos matices:

- **No se pide nada más allá por los anillos de vecindad.** `CellCounts.from_pois` descarta los POIs que caen
  fuera de la rejilla, así que la vecindad de una celda del borde solo suma lo que hay dentro de la rejilla, se
  pida lo que se pida.
- **Corregir el código no basta para que el recolector lo use.** El contenedor `poi-collector` lleva el código
  dentro de la imagen, así que hasta reconstruirla (`docker compose build`) sigue pidiendo la caja antigua.
  En este despliegue se reconstruyó el **27 de diciembre de 2026** (`COMMIT_IMAGEN = e601b77`) y el contenedor
  recreado recolectó al arrancar con la caja derivada: **una sola consulta a Overpass, 4285 POIs en ~2 s**, y
  **109,3 MiB** de pico de memoria frente al límite de 256 del servicio. Tampoco
  cambia lo ya guardado: en otra ciudad, o si se cambia la rejilla, hay que recolectar y regenerar `data/ml/`.

**En los datos versionados de Malta la franja ya está cubierta.** El 27 de diciembre de 2026 los POIs se
recolectaron a mano con `--margin-deg 0.023`, una caja que contiene entera la que hoy se deriva, y `data/ml/`
se regeneró con ellos: 54 de aquellas 235 celdas tienen ya algún POI del recolector, y el cero de las demás es
una observación. Lo que aporta el código es que las recolecciones siguientes no dependan de que alguien pase ese
margen.

**Deuda del mismo tipo, corregida.** Cuatro caminos tomaban como límite la caja configurada (`NORTH` y `EAST`) y
no el borde real de la rejilla, que en Malta la sobrepasa unos 118 m al norte y 124 m al este. Los cuatro usan ya el
borde real:

- `tools/download_osm_context.py` (`bbox_franjas`): el contexto de OSM.
- `tools/build_cell_places.py` (`construir_consulta` y `construir_consulta_calles`, con la caja de
  `places.bbox_consulta`): los límites de localidades y las calles con nombre.
- `tools/download_osm_history.py` (`bbox_franjas` y `area_configurada`): el histórico del estudio de riesgo de
  cierre.
- `src/ml/closure_labels.py` (`distancia_al_borde_m`): la distancia al borde, contra lo mismo que se descarga.

**Corregir el código no rehace lo ya descargado.** El manifiesto de calles y localidades guarda las consultas que
se enviaron, y `places.verify_places` compara su caja con la que hoy cubre la rejilla. Si no coinciden, la
aplicación sigue mostrando los rótulos y avisa en pantalla: con la rejilla ya comprobada, cada `cell_id` señala su
sitio y lo que puede fallar está en el borde. `data/ml/cell_places.csv` ya se rehízo consultando de nuevo, y salió
**idéntico byte a byte** al anterior: las mismas 1257 filas sin una sola etiqueta distinta, y los mismos recuentos
de lo que devolvió Overpass (46 localidades y 3925 calles con nombre, de las que en la tabla aparecen 42 y 760).
Por el norte eso no era de cajón: los centros de la fila 44, la última con celdas, quedan a 7,0 m del borde que se
pedía antes, así que la franja de 118 m cae entera dentro de los 150 m de `CALLE_MAX_M`. Podía haber movido a tres
de esas cuatro celdas: `r44c07` no tiene calle, así que cualquiera con nombre a 150 m o menos se la habría puesto;
`r44c04` tiene la suya a 18,8 m y `r44c06` a 21,4 m, así que una de la franja más cercana las habría sustituido.
Solo `r44c05`, con la suya a 4,7 m, quedaba fuera de alcance. Por el este sí lo era: la última columna con celdas,
la 48, está a 500,9 m del borde anterior, más que `CALLE_MAX_M`. Lo medido es que la franja no cambia la calle de
ninguna celda: no aporta
ninguna más cercana que la que ya tenían, ni ninguna a tiro de `r44c07`. Lo único que cambió fue el manifiesto, que
ahora acredita la caja. **No vale como garantía general**: en otra ciudad la última fila puede tener calles en su
franja. El contexto de OSM no tiene un control así: un directorio descargado antes de este cambio se lee sin ningún
aviso.

Tampoco se puede confirmar la caja de unas calles rehechas desde respuestas ya descargadas (`--crudo` y
`--crudo-calles` de `tools/build_cell_places.py`): no se envía ninguna consulta, el manifiesto lo dice así y el
aviso sale aunque el volcado fuera bueno. Para quitarlo hay que consultar de nuevo.

**El histórico descargado antes de este cambio ya no se acepta.** Su manifiesto declara la caja configurada y
`download_osm_history.problema_de_area` exige la del borde real, así que hay que descargarlo en otra carpeta
(`--out`), verificarlo y volver a anclar `docs/HUELLA_OSM_HISTORY.json`. Así se hizo: hoy `data/osm_history/`
contiene la descarga del 28 de diciembre de 2026, y la del 13 de noviembre se respaldó fuera del repositorio antes de
sustituirla (`data/` no se versiona).

**Los resultados publicados se rehicieron con la descarga nueva.** `docs/PUERTA_RIESGO_CIERRE.json` y
`docs/RESULTADO_RIESGO_CIERRE.json` llevan ahora los `entradas_sha256` de los siete archivos del 28 de diciembre de
2026, de modo que el ancla de integridad vuelve a cuadrar con `docs/HUELLA_OSM_HISTORY.json`. Esa repetición está
declarada, con sus causas y sus cifras, en la §3.M de [`DISENO_ML_RECOMENDACION.md`](DISENO_ML_RECOMENDACION.md),
como exige el propio protocolo. Mover el borde no cambia la población de estudio (1.772 locales, 99 excluidos por el
borde, igual que antes; de esos 99, 61 lo son por el oeste, 36 por el sur, 2 por el norte y ninguno por el este).
Tampoco podría cambiarla un elemento nuevo de la franja: la población excluye lo que está a 500 m o menos del borde,
así que la franja entera —118 m de ancho por el norte y 124 m por el este— cae dentro de esa exclusión, y el
re-mapeo solo mira a 60 m.

Medido sobre los datos de 2022: el local de la población más al norte está a **916,0 m** de donde empieza la franja
y el más al este a **679,5 m**. Como `closure_features.RADIOS_M` llega a 500 m, los elementos de la franja no pueden
entrar en ningún recuento de densidad. Sí llegarían a dos variables: `dist_misma_m`, que se corta a
`DISTANCIA_MAXIMA_M = 1000 m` y alcanza a la franja desde los dos lados, y la marca de cadena, que cuenta nombres
repetidos en `closure_features.universo()` **sin mirar distancia** —`universo()` no aplica el filtro de borde, a
diferencia de `closure_labels.poblacion_2022`— y por eso es alcanzable desde cualquier punto de la franja.

**Pero la franja está vacía, y eso ya está medido.** La descarga con la caja del borde real se hizo el 28 de
diciembre de 2026 y, comparada con la publicada sobre los conjuntos deduplicados por `(tipo, id)`, no hay **ningún**
elemento de más, de menos ni con datos distintos en las cuatro fotos: 2111 en 2022, 2312 en 2024, 4002 en «hoy» y
107 en el ciclo de vida, las mismas en las dos. Los 118 m del norte y los 124 m del este no contienen un solo
elemento de las siete categorías del protocolo. Con los datos nuevos, la población sigue siendo 1.772 con los mismos
99 excluidos, los niveles salen iguales (1228 supervivientes, 341 dudosos, 165 probables y 38 fuertes), la puerta da
los mismos 203 cierres principales en 45 bloques, y las dos variables en riesgo tampoco se mueven: `dist_misma_m`
promedia 110,104 en ambos casos y la marca de cadena señala 114 locales en ambos.

Lo que sí cambia son los recuentos **por archivo**, y no porque haya datos distintos: al subir el borde norte sube
también la línea que parte las dos franjas de latitud, así que elementos que caían en la franja 1 pasan a la 0. En
2022 los archivos van de 743 + 1370 a 764 + 1350, en 2024 de 810 + 1504 a 832 + 1483 y en «hoy» de 1314 + 2693 a
1345 + 2662; la suma cruda se mueve como mucho en 1 porque el solape del corte, que `_unicos` deduplica, no cae
siempre en los mismos elementos. Eso explica que cambie el sha256 de los seis archivos partidos en franjas, pero no
es la causa principal: el séptimo, `ciclo_de_vida_0.json`, no se parte, sus 107 elementos salen idénticos y en el
mismo orden (el sha256 de solo `elements` coincide), y aun así cambió. Lo que cambia en los siete es la **cabecera**:
`fecha_pedida` pasa de `null` a la fecha anclada en los tres que no la llevaban, y `osm_base_servidor` guarda la hora
del servidor en el momento de la descarga. Los siete sha256 habrían cambiado aunque ningún elemento se hubiera movido
de archivo.

Ese cambio de reparto también cambiaba el orden en que se leían los elementos, y con él la posición de las filas de la
población. El boosting del estudio sortea por posición (`subsample=0,8`), así que daba otro AUC con los mismos datos.
`closure_labels.poblacion_2022` ordena ahora por `(tipo, id)`: medido sobre los datos de 2022 y 2024, las tablas, las
variables y las etiquetas de los cuatro análisis salen idénticas con los elementos barajados y con las dos descargas.
La repetición del estudio que esto motiva está declarada en la §3.M de `docs/DISENO_ML_RECOMENDACION.md`.

**La fecha de «hoy» queda fijada.** De los siete archivos del histórico, `hoy_0`, `hoy_1` y `ciclo_de_vida_0` se
pidieron sin `[date:]` y son el estado del 13 de noviembre de 2026, así que volver a bajarlos habría devuelto el
del día en que se hiciera, con el riesgo de cambiar las etiquetas de cierre. Ahora se piden con
`INSTANTE_DEL_ESTUDIO` (`2026-11-13T21:53:44Z`). Medido antes de cambiar la caja: pedidos con esa fecha, los tres
traen los mismos elementos que lo publicado (1314, 2693 y 107; comparados uno a uno por `(tipo, id)`, ninguno de
más, de menos ni con datos distintos). Al ser un instante pasado, `--verificar` los exige exactos, ya sin la
tolerancia del 1 % que tenía el mapa vivo, y cada espejo tiene que pasar el canario de esa fecha.

**El margen en que ningún test se ponía rojo.** La huella de rejilla deja fuera `NORTH` y `EAST` a propósito (ver
su docstring): los mira solo a través de lo que producen, para que mover un borde sin cambiar ninguna celda no dé
nada por rancio. Cuando `area_configurada` grababa la caja configurada quedaba una franja ciega para la suite:
`problema_de_area` rechazaba los datos y ningún test caía. Medido entonces:

| Cambio | Huella | Tests en rojo | `problema_de_area` |
|---|---|---|---|
| `EAST` a 14.5810 (siguen 51 columnas) | igual | 0 | rechaza |
| `EAST` a 14.590 (55 columnas) | cambia | sí | rechaza |
| `NORTH` a 35.94001 (+1,11 m) | igual | 0 | rechaza |
| `NORTH` a 35.93999 (−1,11 m) | cambia | sí | rechaza |
| `NORTH` a 35.94005 (+5,57 m) | cambia | sí | rechaza |

La franja de la huella de rejilla **no es simétrica**: redondea `dlon` a nueve decimales y el valor base cae cerca
del borde bajo de su intervalo, así que subiendo `NORTH` aguanta hasta 5,43 m y bajándolo solo 0,93 m (cruces por
bisección, en `35.9400487435` y `35.9399916165`). Fuera de ella, mover `NORTH` reescala todas las columnas
(`DLON` sale del coseno de `(SOUTH + NORTH) / 2`) y la huella salta aunque el número de filas no cambie.

Ahora `test_la_huella_versionada_es_de_la_caja_que_hoy_se_pediria` exige
`problema_de_area(huella["area"], ...) is None` sobre `docs/HUELLA_OSM_HISTORY.json`, que está versionado y corre en
CI. Con la caja del borde real las dos filas que daban 0 quedan así:

- `NORTH` a 35.94001, o cualquier movimiento de `NORTH` de más de unos 12 cm dentro de la franja: el borde norte no
  cambia, pero el este se desplaza en la novena cifra decimal (vía `DLON`), por encima del redondeo de la
  comparación, y el test se pone rojo.
- `EAST` a 14.5810: con las mismas 51 columnas la caja que se pide es **idéntica**, así que `problema_de_area` ya
  no lo rechaza y el test de la huella sigue en verde: no queda nada rancio en la descarga ni en la distancia al
  borde. Sí cae `test_la_caja_configurada_queda_dentro_del_borde_real`, que fija los 124,1 m que hay en Malta entre
  `EAST` y el borde real.

**El precio de cerrar esa franja.** `problema_de_area` compara las dos cajas redondeadas a nueve decimales de grado
(~0,1 mm), tres órdenes de magnitud más finos que los seis con los que se escribe la consulta. Mover
`city_config.NORTH` 1,11 m desplaza el este grabado 0,0008 m, invalida el histórico entero y obliga a restaurar la
configuración o a rebajar las siete consultas de un servicio público gratuito, aunque el texto de las siete sea byte a
byte idéntico (comprobado). Es una consecuencia aceptada.

**Lo que protege entre máquinas es ese redondeo**, el mismo criterio de `grid.huella_rejilla`: el borde real sale de
un coseno cuya última cifra puede variar entre plataformas, y con la igualdad exacta otra máquina habría rechazado el
histórico anclado, o ignorado su huella, sin que nada cambiara. No afloja nada de lo que se pide, porque un cambio
visible en la consulta (sexto decimal, ~11 cm) es mil veces mayor. Sí deja de rechazar lo que quede por debajo de
~0,1 mm: como el este se mueve unos 8e-9 grados por cada metro de `NORTH`, solo está garantizado el rechazo de
movimientos de `NORTH` de más de unos 12 cm. La igualdad **bit a bit** de esos floats solo está medida en Windows con
CPython 3.13: el CI corre en Linux con 3.11 y 3.12, pero sus comprobaciones pasan por este mismo redondeo, así que un
CI en verde no demuestra que los bits coincidan. Linux, macOS/ARM y musl siguen sin comprobarse a ese nivel.

**Los resultados publicados tienen que salir de los archivos anclados.**
`test_los_resultados_publicados_salen_de_los_archivos_anclados_en_la_huella` compara los `entradas_sha256` de
`docs/PUERTA_RIESGO_CIERRE.json` y `docs/RESULTADO_RIESGO_CIERRE.json` con la huella versionada.

**Deudas que quedan declaradas, sin corregir:**

- **El canario tiene poca fuerza para el instante anclado.** Para 2022, un espejo que ignore `[date:]` devuelve
  elementos editados después y se le caza. Para el 13 de noviembre de 2026 hace falta que la zona del canario se haya
  editado después de ese día, y entre él y la descarga solo hay 45 días: nadie lo ha medido.
  `CANARIO_VENTANA_DIAS` (730) y `CANARIO_MIN_ELEMENTOS` (20) no se han tocado.
- **Anclar «hoy» estrecha los espejos.** Sus tres trozos exigen ahora un espejo que respete `[date:]` y pase el
  canario; antes servía cualquiera de `poi_client.DEFAULT_ENDPOINTS`. No está medido cuáles sirven datos históricos.
  Una descarga completa pide además tres canarios a cada espejo que use, en vez de dos.
- **El instante anclado es el de `hoy_0`** (21:53:44 UTC). `hoy_1` se bajó 46 s después y `ciclo_de_vida_0` 10 minutos
  después, así que a este se le pide ahora un estado 10 minutos anterior al publicado. En los datos comparados no
  cambia ningún elemento.
- **Falta el gemelo en otra ciudad** de `test_la_caja_configurada_queda_dentro_del_borde_real`: los 118,0 y 124,1 m
  son de Malta, y no hay una prueba con Santander de que la propiedad sea de la fórmula.

**Una respuesta a medias de Overpass.** Sin tiempo o sin memoria responde 200 con un `remark` y los elementos
incompletos, y la caja de la consulta no lo delata. `download_osm_history` ya lo rechazaba
(`respuesta_valida`), y ahora también `download_osm_context.pedir` y `build_cell_places.pedir`. Siguen sin
mirarlo `tools/build_coastline.py` (`pedir`) y el recolector de POIs (`OverpassClient.fetch_pois`).

**Partir el contexto en franjas duplica lo que cruza un corte.** `osm_context.load_context` junta los archivos sin
mirar el id de OSM, y el edificado ya se pide en tres franjas. Cuántos elementos de Malta se cuentan dos veces no se
ha medido. Es anterior a este cambio.

**Cuatro avisos proponen regenerar sin decir dónde**, y el destino por defecto es el `data/ml` de Malta. Tres
tienen riesgo al replicar otra ciudad, donde hay que añadir el destino a mano:

- artefacto de otra rejilla (`grid.problema_de_rejilla`), para el panorama (`--out-dir`, y también `--db`), las
  calles y la costa (`--data-dir`);
- costa abierta (`AVISO_COSTA_ABIERTA`, en `panorama_section.py`), que además manda borrar
  `data/ml/cell_coast.csv`;
- panorama no disponible (en `panorama_section.py`), cuya herramienta necesita también `--db`.

El cuarto, el del coste por zona (`src/coste_zona.py`, `--out`), no tiene ese riesgo: su dato es de la NSO de
Malta.

**Un cambio de `NIVEL_LOCALIDAD` no lo detectan ni el lector ni la pantalla.** La huella de rejilla no lo incluye y
`verify_places` compara solo la caja de las consultas, así que siguen dando por buenas las localidades del nivel
anterior. Para el CSV versionado lo avisa la suite (`tests/test_ml_places.py` compara su `nivel_admin` con el
configurado); un CSV generado en otra carpeta no tiene ese control. Hay que regenerarlo a mano.

**Un manifiesto cuya raíz no sea un objeto** (`[]`, `1`, `"x"` o `null`) hace que `places.verify_places` y
`places.verify_coast` lancen `AttributeError`, y con ellas la pantalla. Es anterior a este cambio.

### 9.5 Lo que hubo que investigar a mano

`src/city_config.py` da criterios parciales: la caja de costa «debe contener el territorio ENTERO» (lo que no
basta fuera de un archipiélago, §9.4), la del canario es una «zona pequeña y muy editada» con su mínimo atado, y
la rejilla de Malta abarca los POIs conocidos con margen. Lo que hubo que resolver a mano es lo que falta:

- Qué `admin_level` de OSM es el municipio en el país.
- La caja de la rejilla cuando todavía no hay POIs conocidos, y contrastarla con los límites reales.
- Cuáles son las localidades (§9.6) y el punto de cada una, en su núcleo urbano (§9.4). El de `out center` no
  sirve.
- Las cifras concretas de las cajas de costa y del canario, y su mínimo de elementos.

### 9.6 Qué queda sin cubrir

- **`LOCALIDADES` no se deriva de OSM con una regla: es configuración elegida.** Lo que falta no son nodos,
  sino un criterio. Dentro de la rejilla hay **329 nodos `place=`**: `locality` 152, `neighbourhood` 71,
  `city_block` 35, `hamlet` 34, `village` 16, `quarter` 14, `town` 3, y uno de `city`, `suburb`, `island` y
  `square`. `place=locality` incluye allí accidentes del terreno (Punta Rabiosa, Peña del Uro, Fondeadero de la
  Osa, Cabo Menor) junto a parajes, fincas y urbanizaciones. **Ninguna regla mecánica probada aquí separa los
  núcleos del resto**: elegir las localidades es un juicio.
  - El punto de El Sardinero **se puso a mano** (43,4745, -3,7820) y **no coincide** con su nodo
    `place=neighbourhood` (43,4731, -3,7879), a unos 500 m. Con las coordenadas del nodo, la caja de POIs de
    entonces se habría quedado más corta: al este en -3,773 y al norte en 43,488.
  - Hay además un nodo `place=neighbourhood` llamado «Centro» (43,4617, -3,8092), junto al punto usado para
    Santander.
- **Accesibilidad y recomendador**: sin histórico de tráfico no hay uno de los seis criterios, y no se recogió
  ninguna medición de ruta.
- **Población por zona**: `src/demographics_extraction.py` sigue sin opción para escribir fuera de
  `data/mobility.db`, igual que `src/poi_extraction_foursquare.py`, y no se ejecutaron.
- **Las pantallas**: no se abrieron sobre los datos de prueba. Solo se ejecutó la carga del panorama con su
  filtro de costa. Leen `data/ml/` y `data/mobility.db` por rutas que cuelgan de la raíz del proyecto, así que
  una copia o un worktree con los datos de prueba en su `data/` debería servir sin tocar los reales; no se probó.
- **El texto libre**: el catálogo de sectores y las frases del clasificador están en español, pero se
  escribieron para Malta. No se probaron con usos ni nombres de Santander.
- **Las mediciones locales** (§5) siguen siendo las de Malta.
- **La brecha de oferta**: se corrió con `--sin-brecha`.
