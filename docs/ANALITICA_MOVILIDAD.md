# Analítica de movilidad: velocidad, tiempo y geografía

Documento hermano de [`DISENO_ML_RECOMENDACION.md`](DISENO_ML_RECOMENDACION.md). Aquel cubre la mitad de
**ubicación** del TFM (el recomendador); este cubre la mitad de **movilidad** (qué se puede decir del
tráfico con los datos recogidos). La misma regla vale en los dos: **el protocolo se fija antes de medir el
resultado**, y lo que salga se acepta.

---

## 1. La fuente de los datos de tráfico — decidido antes de analizar nada (24-dic-2026)

> Bloque 5 punto 4 del plan del asesor: *«buscar correlacionar velocidad, tiempo, geo»*.

### 1.1 El problema

`route_measurements` mezcla dos proveedores y, **antes de este bloque, ninguna consulta de los dashboards filtraba
por fuente** (las de Maps y Recomendación ya lo hacen; el resto sigue sin filtrar, ver §6).
Medido el 24-dic-2026 sobre `data/mobility.db` en solo lectura: **97.209 filas, 60.393 de
`data_source = 'ors'` (62,1 %) y 36.816 de `'tomtom'` (37,9 %)**. La tabla sigue creciendo mientras se
escribe esto —dos consultas separadas por minutos dieron 60.393 y 60.417 filas de ORS—, así que **estos
recuentos caducan en horas**; lo que fija el estudio no es la cifra sino la decisión y el filtro.

El plan preveía que la decisión sería «filtrar o no, y declararlo», porque el filtro **no cuesta
cobertura** (las dos fuentes tienen los 12 pares y ninguna medición nula) pero **mueve los valores**: el
tiempo medio por par cambia hasta un **18,5 %** entre «solo ORS» y la mezcla.

**Al medir, la pregunta resultó ser otra.**

### 1.2 Lo que se midió: ORS no aporta señal de tráfico

Los 12 pares, las 97.245 mediciones de velocidad, comparando la variación **por hora del día** (solo horas
con n ≥ 5 en ese par):

| | ORS | TomTom |
|---|---|---|
| Pares con dato | 12 de 12 | 12 de 12 |
| Mediciones de velocidad | 60.417¹ | 36.828 |
| **Rango entre la mejor y la peor hora** | **0,00 – 0,42 km/h** | **sin solape: su mínimo supera al máximo de ORS**² |
| **Valores distintos de velocidad, por par** | **1 – 6** | **centenares**² |
| `traffic_delay_min` relleno | **0 de 60.393**¹ | 36.816 de 36.816 |

² **Las cifras exactas del lado de TomTom están en la nota local, no aquí** (ver el aviso de §1.3). Y no basta con quitar el número: **una razón junto a una cifra de ORS publicada la reconstruye**. «k veces el mejor caso de ORS, que es 0,42» no es una descripción cualitativa, es la cifra de TomTom escrita como producto. Por eso lo que queda del lado de TomTom son **desigualdades** (no hay solape, su mínimo supera al máximo de ORS) y **clases de magnitud sin denominador** (centenares), de las que no se despeja ningún valor. Y no hacen falta: **la decisión la sostiene la columna de ORS**, que es la fuente que se descalifica, y ORS es **CC BY-SA**, sin la restricción de almacenamiento de TomTom. Que la velocidad de ORS varíe **0,00–0,42 km/h entre la mejor y la peor hora del día**, con **1 a 6 valores distintos** por par en más de 5.000 mediciones, y que `traffic_delay_min` llegue **vacío en sus 60.393 filas**, basta para concluir que no lleva señal de tráfico. Lo único que hace falta de TomTom es que **sí varíe**, y eso es cualitativo.

¹ Los dos recuentos de ORS (60.417 y 60.393) **no son un error**: la tabla creció entre las dos consultas, como avisa §1.1. Se dejan como se midieron en vez de armonizarlos, porque armonizarlos sería inventar una cifra que nadie midió.

**No hay solape, y esa es la frase clave**: el corredor de TomTom que **menos** varía varía aún **más** que el de
ORS que **más** varía. Los dos conjuntos no se tocan, así que ninguna elección de corredor hace comparables a las
dos fuentes. En el par Msida→Gzira, ORS devuelve **un único valor de velocidad en 5.023 mediciones**.

**Y no es un artefacto de cómo derivamos la velocidad.** `src/ors_client.py:103` la calcula como
`distance_km / (travel_time_min / 60)`, así que podría sospecharse que la constancia viene de una distancia
fija. Se comprobó sobre la columna **cruda**:

| Msida→Valletta, `travel_time_min` | ORS | TomTom |
|---|---|---|
| Mediciones | 5.048 | 3.291 |
| **Valores distintos** | **4** | **centenares**² |
| sd | 0,135 | — (en la nota local)² |

El mismo trayecto en el que TomTom distingue centenares de duraciones, ORS lo resuelve siempre con uno de
**cuatro** números. La constancia está en el dato del proveedor, no en nuestra aritmética.

**Interpretación, y es la esperable:** ORS en su plan gratuito devuelve un tiempo de ruta **sin tráfico en
vivo** —de ahí también que `traffic_delay_min` llegue vacío en sus 60.393 filas—. No es un fallo del
proveedor ni de la recogida: es lo que ese servicio ofrece.

**Y esto no es un descubrimiento: el proyecto ya lo decía.** `DATOS_Y_LICENCIAS.md:37` afirma desde
noviembre de 2026 que «ORS no reporta tráfico en tiempo real, así que sus tiempos de viaje no tienen la
componente de tráfico». Lo que faltaba no era el hecho, era **la medida de cuánto** (que la variación
horaria es de 0,00–0,42 km/h, no «poca») y **la consecuencia para los dashboards**, que siguen promediando
las dos fuentes sin declararlo. Decirlo de otro modo sería atribuirme un hallazgo que estaba escrito.

### 1.3 Consecuencia: la serie mezclada tiene una tendencia que no es tráfico

> **Los niveles de velocidad no se publican aquí.** La cláusula **11.4** de TomTom prohíbe almacenar sus
> resultados salvo en cachés de cliente de corta vida y la **11.6.1** crear bases derivadas (ver
> [`DATOS_Y_LICENCIAS.md:31`](DATOS_Y_LICENCIAS.md)), y este repositorio es **público**. Hasta consultarlo con
> el asesor, este documento conserva solo la **caracterización** —medidas de **variabilidad**, que son las que
> hacen verificable la decisión de fuente— y los **niveles** (medias por hora, mes y corredor) viven en una nota
> local sin versionar, `notas_locales/HALLAZGOS_TOMTOM.md`. La distinción no es cosmética: la variabilidad dice
> *si una fuente sirve*, que es lo que aquí se decide; el nivel es *el hallazgo*, que es lo que está en duda.

La proporción de cada fuente **no es constante en el tiempo**, y eso basta para invalidar cualquier serie larga
construida sobre la mezcla: mayo de 2026 es **100 % ORS** —TomTom no empieza hasta el **16-ago-2026**— y de agosto en
adelante la proporción de ORS se mueve entre el **55,6 %** y el **64,1 %** según el mes.

Eso solo ya basta para el aviso, y es un **recuento propio**: cuántas filas aportó cada proveedor cada mes, que no
dice nada de lo que TomTom midió. Cualquier serie larga sobre la mezcla está midiendo, en parte, **cómo cambió la
composición de la muestra**; publicar «la velocidad media mejoró» sobre ella sería publicar un artefacto del muestreo
presentándolo como un hecho del tráfico.

**Qué le pasa de hecho a la serie mezclada está en la nota local, apartado 2** (decisión del autor, 24-dic-2026).
Antes este apartado lo adelantaba «sin los números de nivel», diciendo en qué dirección se movía cada serie. Se retira
por el mismo criterio con el que se retiró el patrón hora × día: **una dirección es un resultado derivado aunque no
lleve cifras**, y el aviso se sostiene sin ella.

### 1.4 Lo que se fija

> **La analítica de velocidad y congestión usa solo `data_source = 'tomtom'`.**

**Alcance de esa frase, para que no se lea de más:** rige para lo que este bloque toca —la pantalla de Maps y lo que
se construya a partir de aquí— y es el criterio al que debe ajustarse el resto. **No describe la app entera hoy:**
siguen mezclando fuentes la pantalla de Operations (`streamlit_app/dashboards/operations_dashboard.py:59`), la capa de
analítica (`src/analytics/__init__.py:25,115`), los indicadores de Executive y **Modelado Predictivo entero**, que
carga con `query_measurements` sin filtro (`streamlit_app/dashboards/predictive_modeling_dashboard.py:84`). Está
aplazado a propósito y enumerado en §6, no dado por hecho.

Razón, en una línea: es la **única** de las dos fuentes que varía por hora del día, y sin variación
horaria no hay congestión que medir. Filtrar a ORS —que es lo que el plan daba por supuesto, por
analogía con el ML— habría publicado una constante llamándola tráfico.

**Esto NO cambia la decisión del ML, y conviene decir por qué.** [§3.N](DISENO_ML_RECOMENDACION.md) fijó
`ors` para el modelo de ubicación, y sigue siendo la elección correcta **para ese propósito**: la
accesibilidad de una zona es una propiedad **estructural** (cómo de lejos está de las demás), no el atasco
de esta tarde, y un tiempo de ruta sin tráfico es para eso más estable y más reproducible. Lo que aquí se
añade es que esa elección es **más defendible de lo que §3.N sabía al tomarla**: allí se justificó por
cobertura y por desplazamiento del valor, sin citar todavía que ORS no lleva señal de tráfico. Son **dos
propósitos que necesitan fuentes distintas**, no una contradicción.

---

## 2. El alcance se recorta por licencia, no por falta de datos (24-dic-2026)

Esta es la parte incómoda y va antes que cualquier resultado, porque **cambia el entregable del bloque**.

### 2.1 La cláusula que muerde

[`DATOS_Y_LICENCIAS.md:31`](DATOS_Y_LICENCIAS.md) recoge tres condiciones del portal de TomTom: la **11.4**
prohíbe almacenar resultados salvo en cachés de cliente de corta vida, la **11.6.1** prohíbe crear **bases
de datos derivadas** con su contenido, y la **20.2.3** prohíbe **combinarlo con datos bajo licencia
*copyleft*** — y los conteos y las celdas de la rejilla son **ODbL** de OpenStreetMap.

El tercer punto del bloque 5 punto 4 del plan —*«correlación entre la congestión de un corredor y las
características de las celdas que atraviesa»*, que el propio plan llamaba **«lo más interesante del bloque»**
y **«el primer puente real»** entre la mitad de movilidad y la de ubicación— **es exactamente esa
combinación**.

**El precedente no es una interpretación: es una decisión ya tomada en este proyecto.** El 14-nov-2026 se
retiraron las columnas de brecha de `data/ml/panorama.csv` por este mismo motivo (ver «Resuelto» en
`DATOS_Y_LICENCIAS.md`): no se publicaba ninguna fila de TomTom, pero el modelo que las producía usaba
tiempos de viaje «incluidas las de TomTom», y la 11.6.1 habla de bases derivadas. **Aquel caso era más
débil que este**: allí TomTom entraba como una variable de entrada de un modelo; aquí TomTom **sería la
métrica**.

### 2.2 Lo que se corta

> ❌ **Queda fuera del bloque: cruzar la congestión de TomTom con las características de las celdas.**

No se recorta por ser difícil ni por falta de datos —los datos están— sino porque publicarlo chocaría con
la 20.2.3. Queda escrito aquí, y no borrado del plan, para que la memoria pueda explicar **por qué** falta
el puente que el plan prometía. Un entregable que desaparece sin explicación parece un olvido; este es una
renuncia con motivo.

### 2.3 Lo que sobrevive, y por qué es legítimo

| Entregable | Estado | Por qué |
|---|---|---|
| Mapa de rutas coloreado por **velocidad media** | ✅ Construido (pantalla de Maps, selector «Colorear por») | La geometría son **líneas rectas entre las siete coordenadas de `src/locations.py:22-30`**, escritas a mano y heredadas de los repos originales: dato factual, no un extracto de OpenStreetMap. No hay combinación con ODbL |
| **Mapa de calor hora × día** de velocidad, por corredor | ✅ Construido (pantalla de Maps, horas y días en UTC) | Solo TomTom consigo mismo. Ningún dato de terceros entra en el cruce |
| Correlación congestión × características de celda | ❌ Sale | Cláusula 20.2.3 (ver 2.1) |
| Explicar los modelos que ya se muestran (punto 5) | ✅ Entra | No toca datos de tráfico |

**Sobre el mapa base:** los teselados son de OpenStreetMap vía MapLibre. Eso es **representación, no
combinación de datos**, y además no es exposición nueva: la pantalla de Maps ya dibuja hoy el color de
retraso —que es TomTom de facto, ver 2.4— sobre ese mismo mapa base.

**Sobre los pines de infraestructura, por el mismo motivo:** esa pantalla dibuja además, con la capa encendida por
defecto, los POIs de Overpass (ODbL) sobre las mismas líneas. Es **superposición visual en una pantalla, no un cruce
de datos**: ningún POI entra en el cálculo del color ni de la velocidad, ninguna cifra de TomTom se agrega por celda,
zona ni categoría de OSM, y nada de lo que resulta se almacena. Lo que la 20.2.3 excluye es *combinar*, y lo que este
proyecto descartó por esa cláusula —la correlación congestión × características de celda— es justo eso: un cruce que
produce un dato nuevo. Dibujar dos capas en el mismo lienzo no lo es.

**Sobre la 11.4 y la 11.6.1, que este recorte NO resuelve.** Cortar la combinación con OpenStreetMap
responde a la 20.2.3. Las otras dos siguen ahí, y la línea que este proyecto ya trazó una vez es la que se
mantiene: **no se versiona ningún archivo de datos derivado de TomTom** (`data/mobility.db` y
`data/raw/route_weather_data.csv` no se versionan, y `.gitignore` impide reintroducir los CSV heredados).
**Dónde queda exactamente la línea**, por orden de lo más conservador a lo menos:

| Qué | ¿Se publica? | Por qué |
|---|---|---|
| Archivos de datos derivados de TomTom | ❌ Nunca | 11.4 y 11.6.1. `data/mobility.db` y `data/raw/route_weather_data.csv` no se versionan, y `.gitignore` impide reintroducir los CSV heredados |
| Niveles de velocidad de TomTom (medias por hora, mes, corredor) | ❌ Fuera, en `notas_locales/` | Son el hallazgo, y es justo lo que está en duda. Precedente directo: el `7a841f7` (14-nov-2026) **vació los valores** de `esperado`, `brecha_relativa`, `brecha_p10`, `brecha_p90` y `modelo_brecha` en `data/ml/panorama.csv` —dejando los nombres de columna— dando como motivo «un tiempo de viaje medio calculado con mediciones de TomTom, cuyas condiciones prohíben las bases de datos derivadas». Y aquello era un caso **más débil**: valores de un modelo, no mediciones |
| Rangos y valores distintos **de TomTom** | ❌ Retirados, solo cualitativo | Siguen siendo resultados derivados, y resulta que **no hacen falta**: la decisión la sostiene el lado de ORS |
| Las mismas medidas, pero **de ORS** | ✅ Sí | ORS es **CC BY-SA**, no está bajo las cláusulas de TomTom. Y es la fuente que aquí se descalifica, así que es la que hay que documentar |
| Recuentos de filas por fuente | ✅ Sí | Precedente del propio repositorio: `README.md:25` publica «48.513 vía ORS + 30.012 vía TomTom» desde el 5-nov-2026, y sobrevivió a la revisión de licencias que redactó `DATOS_Y_LICENCIAS.md` y a la reescritura de historia que sí eliminó los **archivos** de TomTom |

O sea: la línea no se inventa aquí. Este proyecto ya decidió dónde estaba —los recuentos en prosa se publican, los datos no— y lo que se hace en este bloque es aplicarla. Si el asesor o TomTom consideran que algo de lo que queda también sobra, se retira: es texto, no un artefacto.

### 2.4 Un hallazgo del recorte: el mapa ya estaba filtrado sin saberlo

**Esto es lo que se encontró al hacer el recorte, y ya está resuelto.** El color de retraso de la pantalla de Maps
(`_delay_color`, en `streamlit_app/dashboards/maps_dashboard.py`, sobre el `avg_delay` que
`_fetch_all_routes_statistics` pide con ventana de 1 hora, y que sale de `AVG(traffic_delay_min)` en
`src/database.py:835`) **ya era TomTom de facto** antes de que nadie lo decidiera: `AVG` de SQL
ignora los nulos, y `traffic_delay_min` está vacío en las 60.393 filas de ORS. Es decir, la única métrica
de tráfico que la app mostraba salía de una sola fuente — **y no lo declaraba en ninguna parte**, así que el
usuario no podía saberlo. **Ya lo declara:** la pantalla lleva el aviso de fuente bajo el título, y desde que el
retraso convive con la velocidad media, el aviso nombra la métrica y la ventana que se están pintando.

---

## 3. Qué cambia al aplicar la decisión, medido (24-dic-2026)

### 3.1 La accesibilidad se mueve, y la medición se valida de forma cruzada

`zone_accessibility` (`src/location_scoring.py`) alimentaba el criterio de accesibilidad del MCDA **con las dos
fuentes mezcladas**. Al pasarlo a ORS, el tiempo medio por zona:

| Zona | Cambio al pasar a ORS |
|---|---|
| Gzira | **−17,5 %** |
| St Julian's | −14,6 % |
| Birkirkara | −13,7 % |
| Sliema | −11,6 % |
| Msida | −8,1 % |
| Valletta | −5,1 % |
| Marsaskala | **+2,8 %** |

> **Por qué aquí hay porcentajes y no minutos.** La versión anterior de esta tabla daba el tiempo medio **en minutos**
> de la mezcla y de ORS por zona. Con la proporción de cada fuente publicada en §1.1, eso es un **sistema lineal**: de
> una media ponderada, sus pesos y una de las componentes se despeja la otra, así que la tabla permitía reconstruir el
> nivel de TomTom zona por zona con un error de pocas unidades porcentuales. Es el mismo fallo que la razón de §1.2
> nota ², en otra forma: **lo que publica una cifra no es solo la cifra, es cualquier expresión de la que se despeje.**
> Los porcentajes no tienen ese problema porque son adimensionales: sin un ancla absoluta no fijan ningún nivel.

Media 10,5 % en valor absoluto. **Marsaskala es la única que sube**, y tiene sentido: es el corredor largo, donde
el tiempo sin tráfico de ORS no es menor que la media mezclada.

**Validación cruzada:** [§3.N](DISENO_ML_RECOMENDACION.md) midió este mismo desplazamiento el 23-dic-2026 **por otro
camino de código** (el del paquete de ML, no el del MCDA) y obtuvo −17,5 / −14,7 / −13,8 / −11,6 / −8,1 / −5,1 /
+2,8. **Coinciden salvo en dos zonas, que difieren en una décima** (St Julian's −14,6 frente a −14,7; Birkirkara −13,7 frente a −13,8), y eso es lo esperable: la tabla creció entre las dos mediciones. Dos rutas independientes dando el mismo número es la mejor prueba de que el filtro hace
lo que dice.

### 3.2 El orden de las recomendaciones cambia, y eso se declara

**Medición del 24-dic-2026, no el estado actual.** Compara el antes y el después de aplicar la decisión con los datos
de ese día. `data/ml/` se regeneró el 27-dic-2026 y las lentes forman parte del puntaje, así que los puestos y puntajes
de abajo no tienen por qué coincidir con los que muestra hoy la pantalla; esta comparación no se ha repetido.

> **La zona ganadora no cambia en ninguna de las 10 categorías**, y el puntaje se mueve como mucho **0,016**.

Pero hay **cuatro intercambios en puestos medios**, con los pesos por defecto y las siete zonas:

| Categoría | Qué cambia | Puntajes |
|---|---|---|
| `sport` | St Julian's y Marsaskala intercambian 4º y 5º | 0,406 / 0,404 |
| `belleza` | Valletta y Gzira intercambian 6º y 7º | 0,358 / 0,351 |
| `school` (sin las lentes del panorama) | Valletta adelanta a St Julian's, 5º y 6º | — |
| `leisure` (sin las lentes del panorama) | St Julian's adelanta a Marsaskala, 5º y 6º | — |

Se declara porque **es un cambio visible en la pantalla**, aunque sea pequeño: alguien que apuntara un puesto de la
lista la semana pasada puede encontrarlo distinto. Los márgenes son de milésimas, lo que dice algo por sí solo
—esas zonas estaban prácticamente empatadas— y refuerza el aviso que la pantalla ya da sobre no leer el orden como
si fuera un ranking fino.

### 3.3 Un efecto secundario que se ve: más «Sin dato» en el mapa

El tiempo de viaje que la pantalla de Maps enseña junto al color **mezclaba las dos fuentes**. Al filtrarlo a
TomTom, una ruta sin medición de TomTom en la última hora pasa a mostrar **«Sin dato»** donde antes mostraba un
número. Parece un empeoramiento y es lo contrario: antes rellenaba el hueco con un valor de otra fuente, sin
decirlo.

---

## 4. Medido antes de construir: el mapa de calor tiene señal (24-dic-2026)

Antes de dibujar nada se comprobó que hay algo que enseñar, que es la regla de este proyecto.

> **Los niveles de velocidad no se publican aquí.** La cláusula **11.4** de TomTom prohíbe almacenar sus
> resultados salvo en cachés de cliente de corta vida y la **11.6.1** crear bases derivadas (ver
> [`DATOS_Y_LICENCIAS.md:31`](DATOS_Y_LICENCIAS.md)), y este repositorio es **público**. Hasta consultarlo con
> el asesor, este documento conserva solo la **caracterización** —medidas de **variabilidad**, que son las que
> hacen verificable la decisión de fuente— y los **niveles** (medias por hora, mes y corredor) viven en una nota
> local sin versionar, `notas_locales/HALLAZGOS_TOMTOM.md`. La distinción no es cosmética: la variabilidad dice
> *si una fuente sirve*, que es lo que aquí se decide; el nivel es *el hallazgo*, que es lo que está en duda.

**Lo que sí se puede declarar aquí, porque es cobertura y dispersión, no nivel.** Sobre las **36.840** mediciones de
velocidad de TomTom (en §1.2 son 36.828: la tabla creció entre las dos consultas, igual que pasa con los dos
recuentos de ORS; ver la nota ¹ de allí):

- **Cobertura completa**: los 12 corredores tienen las **168 celdas** (24 h × 7 días) con n ≥ 5, mínimo 8 mediciones
  por celda. El mapa no tendrá huecos.
- **Hay dispersión que enseñar**, y la magnitud está en la nota local (apartado 5). El contraste que sí se puede
  publicar es el del lado de ORS: con ORS ese mismo rango sería de **0,00–0,42 km/h** (§1.2), es decir, un mapa de
  **un solo color**. Esa es la razón por la que la pantalla se construye con TomTom y no con ORS.
- **Muestreo parejo**: las 24 horas cubiertas, desequilibrio máximo/mínimo de **1,87×**, así que ninguna hora va
  escasa de datos.
- **El patrón, sea cual sea, es robusto**: aparece en **los cinco meses por separado**, comparando franjas **dentro
  de cada mes**, lo que descarta el artefacto de calendario que la recogida tardía (desde agosto) hacía temer. Cuál
  es el patrón está en la nota local: eso es el hallazgo, no la comprobación de robustez.

**El patrón está en la nota local, apartados 3 a 5 — y allí está también *cuál* es, no solo sus números.** Antes
lo adelantaba aquí «solo en cualitativo», y eso era publicarlo igual: nombrar el patrón **es** el hallazgo, que es
justo lo que espera a la consulta con el asesor. Decirlo con palabras en vez de con cifras no lo convierte en otra
cosa.

Lo que justifica construir la pantalla **no es el patrón**, sino las dos viñetas de arriba: que hay **cobertura sin
huecos** y que hay **dispersión que enseñar**. Las dos se verifican sin decir qué dice TomTom —la primera cuenta
mediciones propias, la segunda se apoya en el contraste con ORS—, así que la decisión de construirla no depende de
la consulta. Si el asesor confirma que el hallazgo se puede publicar, entra aquí; si no, el bloque se queda sin
hallazgo publicable y hay que reorientarlo (§5, límite 2).

**Límite de este apartado:** son ~18 mediciones por celda de media (mínimo 8). Suficiente para el patrón agregado,
**escaso para leer una celda suelta**. El mapa debe decirlo, y ninguna celda individual se cita como hallazgo.

---

## 5. Límites declarados

1. **Se renuncia al 62 % de las filas** para esta mitad del análisis. No es pérdida de cobertura (TomTom
   tiene los 12 pares) pero sí de volumen y de historia: la serie de congestión **empieza el 16-ago-2026**,
   no el 25-may-2026.
2. **Falta el puente entre las dos mitades del TFM**, por licencia y no por método (§2.2). **Y ya falta más, no «puede faltar»:**
   tras la revisión del 24-dic-2026 el bloque está **sin hallazgo publicable a día de hoy** —el patrón hora × día
   está entero en la nota local, incluido *cuál* es— a la espera de la consulta. Lo que se publica es la
   **decisión de fuente**, que se sostiene sola, y la **cobertura** que habilita la pantalla. Si la consulta sale
   que no, hay que reorientar el bloque entero a la vía ORS. Si alguna vez se
   quiere reconstruir, la vía que **no** choca con la 20.2.3 es hacerlo con **ORS**: accesibilidad
   estructural × características de celda, que es combinar CC BY-SA con ODbL y es lo que el recomendador ya
   hace. Cambiaría la pregunta —de «¿dónde hay atascos?» a «¿dónde se tarda más en llegar?»— y eso hay que
   decirlo, no disimularlo.
3. **Doce pares, siete zonas, una isla.** Nada de lo que salga aquí se generaliza a Malta entera, y menos a
   otra ciudad.
4. **Correlación no es causa, y este proyecto ya se dio ese golpe**: el efecto de −1,00 min de la
   temperatura resultó ser confusión por la ruta (`tools/analyze_weather_effect.py`). Cualquier correlación
   que este bloque publique va **con esa advertencia delante**.
5. **La velocidad de TomTom tampoco es una medición física**: es la que el proveedor estima para el
   trayecto. Se describe como «velocidad según TomTom», no como «la velocidad del tráfico».
6. **Los recuentos de este documento caducan.** La tabla crece cada ciclo del recolector. Lo reproducible
   es el filtro, no las cifras.

## 6. Qué queda por decidir

- **Si las pantallas que todavía mezclan deben filtrarse también**, o solo las nuevas. Son estas cuatro, listadas
  para que nadie tenga que buscarlas: **Operations** (`operations_dashboard.py:59`), la **capa de analítica**
  (`src/analytics/__init__.py:25,115`), los indicadores de **Executive** y **Modelado Predictivo**, que carga sin
  filtro en `predictive_modeling_dashboard.py:84`. Dentro de esa última hay un matiz que conviene no perder: su
  matriz de diseño **sí** mete `data_source` como variable categórica (`:153`), así que los modelos de
  clasificación y regresión al menos *saben* de qué proveedor viene cada fila; el **clustering de corredores**
  (`:1074-1085`) promedia `average_speed_kmh` sin distinguir, y ese es el que de verdad mezcla a ciegas. Se decide
  midiendo qué cambia en cada una, no por adelantado — que es justamente lo que este bloque hizo con Maps y Recomendación y lo que evitó publicar una
  constante llamándola tráfico. **Modelado Predictivo ya lo declara** en pantalla (qué fuentes
  hay en las filas cargadas y qué modelos reciben el proveedor); **Operations, la capa de analítica y Executive
  siguen sin avisar** al usuario de que lo que muestran mezcla proveedores, que es lo que más incomoda de dejarlo así.
- ~~`README.md:20` describe hoy «**dos fuentes de tráfico intercambiables**»…~~ ✅ **Hecho en este mismo bloque:**
  esa frase era falsa por partida doble (una de las dos no es de tráfico, y no son intercambiables) y está
  reescrita.
- ⬜ **Consultar al asesor el uso de TomTom. Es ahora lo que bloquea el hallazgo del bloque**, no un trámite.
  El recorte de §2.2 resuelve la 20.2.3, pero la **11.4** y la **11.6.1** dependen de cómo se interprete
  «almacenar resultados» y «base de datos derivada», y de eso depende si las cifras de velocidad pueden
  publicarse. Mientras tanto viven en `notas_locales/HALLAZGOS_TOMTOM.md`, fuera del control de versiones, cuyo
  apartado 7 lleva las cuatro preguntas concretas que hay que hacerle.
