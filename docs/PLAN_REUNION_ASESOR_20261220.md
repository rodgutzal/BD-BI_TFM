# Plan de trabajo a partir de la reunión con el asesor (20-dic-2026)

Este documento convierte los puntos de la reunión en un plan ejecutable. Para cada bloque dice **qué pidió el asesor**, **qué hay hoy de verdad en el código** (verificado, con rutas y líneas), **los pasos**, **lo que cada cambio arrastra** y una **estimación** de esfuerzo.

Las estimaciones son eso, estimaciones; no están probadas. El estado del código sí está verificado contra el repositorio: el diagnóstico original, en `a7a83f2`; las actualizaciones del 21-dic, en `b9c0930`.

---

## Estado al 26-dic-2026 — por dónde seguir

**Hecho y fusionado en `develop`:**

| # | Qué | PR |
|---|---|---|
| 1 | Aclarado el malentendido de la red neuronal (§0.1): no hay ninguna en el recomendador | — (conversación) |
| 2 | **Bloque 1 completo.** Desglose abierto por defecto, comparación contra la zona rival con barras apiladas, marca de aportes neutrales y sensibilidad de pesos | #90, #91, #92 |
| 3 | **Bloque 6 paso 1.** Sección de replicabilidad: [`REPLICABILIDAD.md`](REPLICABILIDAD.md) | #93 |
| — | Cifras que no cuadraban, encontradas al verificar lo anterior: el README decía «tres factores» (son seis) y el recuento de mayoristas aparecía como 1, como 3 y como 4 (son **4**: el selector captura `shop=wholesale` **y** `shop=trade`) | #94 |
| 4 | **Bloque 3, paso 1.** Migración `*mapbox` → `*map` (MapLibre): 12 trazas, 3 layouts, 11 usos en tests. Los avisos de la suite bajan de 2091 a 449 | #96 |
| — | Colores de lo que se dibuja **encima** del mapa: la leyenda era blanco sobre blanco y los nombres de las 7 zonas no se leían | #97 |
| 5 | **Bloque 3, pasos 2-4.** Filtro de costa: clasificación `tierra` / `cercana` / `mar` de las 2.295 celdas contra `natural=coastline`, con su herramienta y su artefacto. Medido antes de aplicar: de las 1.139 activas, **32** están del todo en el agua y **ninguna** aparece en ningún top 10 | #98 |
| 6 | **Filtro de costa aplicado.** Quedan **1.107** celdas activas; las **77** de borde se conservan y lo dicen en el *hover*, en los dos mapas. Único efecto medido sobre lo que ya se mostraba: 2 celdas de 11.070 pierden su ★, porque la ★ es un percentil y la población de referencia encogió | #99 |
| 7 | **Bloque 3, paso 5.** Las celdas se dibujan como **el cuadrado de 250 m que son** (`go.Choroplethmap`). Cierra el contraste pendiente del #97: el rótulo de zona pasa de 1,8:1 a **4,70:1** con la opacidad medida en 0,50 | #100 |
| 8 | **Bloque 3, paso 6.** Tres capas con interruptor en Maps: rutas, pines y un **mapa de calor** nuevo. Estuvo a punto de retirarse porque la escala saturaba y la capa no decía *cuántos* POIs hay, solo dónde; se arregló fijando la escala a un recuento legible (**satura a 25 POIs coincidentes**), derivado del shader de MapLibre | #102 |
| 9 | **Bloque 3, paso 7 — último punto del asesor.** Color por **percentil** además de por valor: las celdas con color apreciable pasan de 221 a **831**, y aparecen zonas enteras que el valor bruto dejaba en blanco. Con él **se cierra el bloque 3 entero** | #103 |
| 10 | **Visibilidad**, tras recorrer la app con la lista del asesor: la justificación pasa del píxel 6.007 al ~1.205, Maps arranca con fuente de POIs (sin ella, dos capas no hacían nada) y la portada se recorta de cuatro frases a dos | #104 |
| 11 | **Bloque 5, puntos 1-3.** PC1 y PC2 definidos con su varianza y sus cargas, silueta junto al codo y perfil por cluster. La suposición de este plan sobre PC1 resultó **falsa** (§5) | #105 |
| 12 | **El árbol del Random Forest no era ilegible: no existía.** `/media/*.png` devolvía HTTP 500 por una dependencia sin tope superior. Se ancla `starlette==1.6.0`, el árbol se dimensiona midiendo, la ROC se hace cuadrada y ninguna caja finge ser pura | #106 |
| 13 | **La dependencia, al día y parcheada.** El QA del #106 encontró que la versión anclada arrastra el **CVE-2026-155725** (CVSS 7.5) y que **con Streamlit 1.57 no había ninguna combinación parcheada y funcionando**. Se sube Streamlit a **1.69.0** y el anclaje pasa a ser un **suelo de seguridad**, `starlette>=1.11.0` | #107 |
| 14 | **Bloque 2, protocolo.** Árbol de decisión como tercer candidato y §3.N preregistrada **antes de escribir código y de ejecutar nada**. El propio proceso de preregistro encontró tres defectos: un criterio de empate que habría adoptado un árbol sin superar a nada trivial, un paquete con **cero** filas de ORS que se declaraba `ors`, y que `--repeats 2` podía escribir el resultado «oficial» | #108 |
| 15 | **Bloque 2, resultado. Ejecución única, el 24-dic-2026.** Ningún candidato se distingue de `solo_densidad` al 98,33 %: **el árbol no se adopta** y la pantalla no cambia. Lo medible y publicable: la legibilidad cuesta **+0,43 / +0,41** de desviación por celda frente al boosting; el árbol gana al MLP **en la métrica que decide** y en estabilidad (~6-11× menos **sd** de la desviación entre repeticiones), **pero le pierde en Spearman y en acierto@50** | #109 |
| 16 | **Bloque 4: pasos 1 y 3 hechos, el 2 descartado y el 4 aplazado por la medición; 5 y 6 siguen pendientes.** Medido antes de optimizar, y la medición **cambió el orden de los pasos**: de los **dos** pasos de optimización que el plan proponía cayeron **los dos** (22 ms y 135 ms), y el arreglo que valía la pena —los pesos dentro de la clave de la caché, 515 ms por deslizador— **el plan no lo mencionaba**. Dos arreglos: la caché de puntajes deja de invalidar por pesos (cambio de peso **515 → 12 ms** de cálculo, **932 → 430 ms** de pantalla entera) y un índice **cubriente** de seis columnas (**30,0×** dentro del contenedor). Quedan escritos dos errores propios: el índice de cuatro columnas que propuse era **26 % más lento que ninguno**, y el riesgo de bloqueo que el README documentaba era real (**8,75 s** de candado de escritura; el *porqué* se corrigió después, en el bloque 5: el `busy_timeout` acota lo que se espera por el candado **de otro**, no la duración de la sentencia propia) | #110 |
| 17 | **Bloque 5 punto 4 — resultó ser otro bloque del que este plan anunciaba: la decisión de fuente.** El puente entre las dos mitades del TFM **queda cortado por licencia** (cláusula 20.2.3 de TomTom contra el ODbL de las celdas de OpenStreetMap), y lo que ocupa su lugar es una medición: **ORS no aporta ninguna señal de tráfico** —entre la mejor y la peor hora del día su velocidad varía **0,00–0,42 km/h**, toma **1-6 valores distintos** por par y `traffic_delay_min` llega vacío en sus **60.393** filas—, así que filtrar a `ors`, que es lo que este plan daba por supuesto, habría publicado **una constante llamándola tráfico**. La analítica de congestión pasa a declarar **solo `tomtom`**; el MCDA, al revés, filtra a **`ors`** porque la accesibilidad es estructural (mueve el valor hasta un **17,5 %** sin cambiar ninguna zona ganadora). Deja [`ANALITICA_MOVILIDAD.md`](ANALITICA_MOVILIDAD.md), `src/fuentes.py` con sus pruebas y el índice cubriente de **siete** columnas | #111 |
| 18 | **Bloque 5 punto 5: la pantalla de modelado explica lo que enseña.** Catorce puntos de texto, todos con la misma fórmula —**qué mide, cómo se lee y qué sería un mal resultado**—, con las cifras sacadas del propio modelo en tiempo de ejecución, nunca escritas a mano. Lo que le da valor no es el texto sino lo que obligó a comprobar: **siete afirmaciones que la pantalla ya hacía y eran falsas**, entre ellas un aviso que podía presentar `origin_temperature` como «identidad del corredor», un eje rotulado «%» sobre valores de 0 a 1, un pie que juraba no rellenar huecos mientras las horas interpoladas contaban como horas con dato, y un pronóstico que ocupaba el **0,7 %** del área de dibujo bajo un texto que mandaba compararlo con su referencia. Destapó además una contradicción del proyecto consigo mismo, que **queda declarada y pendiente de medir**: `fit_sarima` interpola antes de ajustar mientras el README prohíbe rellenar horas | #112 |
| 19 | **Bloque 5 punto 4, cerrado: los dos mapas que faltaban.** Rutas coloreadas por **velocidad media** (ventana de 24 × 7 h, `RdYlGn` **sin invertir**, porque aquí más es mejor) y **mapa de calor hora × día** por corredor (`go.Heatmap`, 12 corredores × 168 horas, eje en **UTC** como el resto de la app). Los dos declaran `tomtom` en pantalla. Lo que le da valor no son los mapas sino lo que la revisión visual obligó a resolver: con una escala divergente **las líneas finas resultaban ilegibles sobre el mapa claro** —su punto medio es casi blanco, **1,12:1** de contraste— y **ninguna escala secuencial lo arregla**, porque lo que ordena la escala *es* la luminosidad. La solución es cartográfica, no de paleta: un **reborde oscuro** más ancho dibujado debajo, que sube las doce rutas a **10,85-13,92:1** y de paso arregla el modo de retraso, que sufría lo mismo (amarillo a 1,43:1). Añade `get_route_weekday_hour_speed`, que a diferencia de sus vecinas **no captura** el error de consulta, para que un fallo no se presente como ausencia de dato | #113 |
| 20 | **Bloque 4 pasos 5-6, y con ellos el bloque 4 cerrado: artefacto con manifiesto, y por qué lo que se publica no es un pickle.** Los modelos caros de Modelado Predictivo sobreviven al reinicio del contenedor. El artefacto es **un solo archivo**: cabecera con marcador, longitud y sha256 de lo que va detrás, y dos pickles consecutivos (manifiesto y modelo), de modo que **las versiones y el esquema se comprueban sin deserializar**. Publicar el modelo es un único `os.replace` con `flush`+`fsync` delante. Lo que le da valor no es el guardado sino lo que las dos rondas de QA obligaron a corregir: el guardado **no era atómico como pareja** (se reemplazaba el manifiesto antes que el `.pkl`, y una interrupción perdía los dos), la huella **no cubría la clase del estimador** —`AttributeError` fuera del `try`— y en Linux la longitud se comparaba con `ruta.stat()` en vez del descriptor abierto, así que un reemplazo concurrente **rechazaba un modelo bueno**. Destapó además **cinco frases falsas mías** en el § O del documento de diseño, dos de ellas presentando como hecho lo que es una **pregunta abierta con el asesor**. La revisión visual encontró de su lado una regresión que el propio PR introducía: con el modelo ya en disco, una nube de ~20.000 puntos SVG se pintaba en **cada apertura** —también con la pestaña oculta, porque Streamlit las ejecuta todas— y congelaba el navegador **~3,5 s**; ahora va tras un interruptor y los nodos al abrir son **0** | #114 |
| 21 | **Bloque 7 entero: el coste de la zona como séptimo criterio, desde un artefacto local.** El recomendador ya puntúa el coste, invertido, con peso de fábrica 0,15 y **~0,13 efectivo** con los siete criterios. Lo que le da valor no es el criterio sino **el hallazgo que lo gobierna**: el dato que hacía falta —alquiler comercial por localidad— **no existe en ninguna fuente abierta y redistribuible**, así que lo que se entrega es un **proxy declarado como tal** (precio de venta residencial del NSO, experimental según su propio editor, base nacional = 100). La fuente oficial devuelve **HTTP 403** a toda petición automatizada, el bloqueo **no se esquivó**, y por eso **ninguna cifra suya entra en el repositorio**: el artefacto se genera en local, queda ignorado por nombre en cualquier carpeta y el criterio solo aparece si el archivo está; si falta **una sola** de las siete zonas, el criterio entero se retira, porque puntuarla como neutral sería suponerle un precio medio. Las tres rondas de arreglo posteriores a la batería **no fueron por código roto sino por texto**: el `/code-review` encontró un `ImportError` que escapaba de una función documentada como que nunca lanza y `DEFAULT_WEIGHTS` sumando 1,15 contra un validador que exige 1,0, y el QA probó falsas **nueve afirmaciones**, tres de ellas en documentos versionados —incluida una **sobredeclaración de cobertura** en el documento de licencias—. El hueco más serio lo destapó forzar `core.ignorecase=false`: **55 rutas del artefacto salían versionables** en Linux mientras Windows las tapaba | #115 |
| 22 | **Bloque 6 paso 2 y 3, y con ellos la lista del asesor cerrada entera: configuración de ciudad y rejilla sellada en los artefactos.** Las localidades, las rutas, la extensión de la rejilla, el nivel administrativo, el idioma de los nombres de OSM, el país de Data Commons y tres cajas de Malta viven ahora en `src/city_config.py`. «Refactor amplio» era la etiqueta equivocada: cambia 21 archivos y deja intactos **46 de los 56** que importan los módulos afectados, porque `locations` y `grid` conservaron sus nombres públicos. Lo caro fue otra cosa: `grid.py` prometía que la rejilla es **fija** «para que los identificadores de celda sean estables», y sacarla a configuración rompe esa promesa, así que **cada artefacto graba la rejilla con que se generó y al leerlo se compara**. La huella lleva `sur`, `oeste`, `dlat`, `dlon`, `filas` y `columnas`, con el criterio de que dos configuraciones que den los mismos `cell_id` no den huellas distintas. **Y ese sellado destapó una cadena de tres arreglos, cada uno encontrado por una puerta distinta**: el `/code-review` probó que la garantía **era falsa** —`data/osm_history/` guardaba su área y no la comparaba nunca—; cerrarlo rompió **la salida que el propio mensaje de error recomienda**, porque descargar en otra carpeta ya no se podía reintentar; y cerrar aquello hizo desaparecer una protección sobre **datos que no se vuelven a obtener**, dejando que una descarga pisara el histórico sin pedir `--sobrescribir`. Los dos últimos requisitos tiran en contra y aun así no hubo que elegir: la distinción no estaba en la huella sino en el **manifiesto de la carpeta**. El paso 3 necesitó además **tres** categorías y no dos, separando la medición irreproducible del valor elegido y calibrado | #116 |

**Las veintidós están fusionadas en `develop`.** Tres el **25-dic-2026** (#111, #112 y #113; la fusión del #113 es `cf79e29`) y tres el **26-dic-2026**: el #114 (once commits, fusión `beaa320`), el #115 (cuatro commits, fusión `1c256a2`) y el #116 (cinco commits, fusión `89b631f`), cada una con el CI entero en verde y tras un QA independiente con veredicto favorable. Los cuatro *checks*: en el #114, `lint` 10 s, `docker-compose-lint` 5 s, `test (3.11)` 20 m 29 s y `test (3.12)` 17 m 49 s; en el #115, 9 s, 5 s, 21 m 45 s y 18 m 1 s; en el #116, 10 s, 5 s, 23 m 1 s y 24 m 9 s.

🏁 **Con el #116 se cierra la lista del asesor entera.** Los bloques **1, 2, 3, 4, 5, 6 y 7** quedan cerrados. Lo único que sigue vivo del plan, y fuera de la lista, es el **paso 4 del bloque 6** —una prueba de humo en otra ciudad—, que este documento marcaba como *opcional, si queda tiempo* desde el principio. Todo lo demás que queda son los avisos de «lo que arrastra» y las deudas declaradas en cada PR.

**Del #115 conviene saber que su QA dijo primero que NO**, y por el texto del PR, no por el código: hicieron falta tres rondas de corrección de afirmaciones falsas —seis mías en el cuerpo, más nueve nuevas introducidas al corregir las primeras— antes de que el veredicto pasara a favorable. El detalle está en el apartado del bloque 7 y en las lecciones 19 a 22.

**El Bloque 4 queda cerrado entero**: sus pasos 1 y 3 se hicieron en el #110, el 2 y el 4 los descartó la medición, y los **5 y 6** entraron en el #114. Lo único que el bloque deja vivo son sus tres avisos de «lo que arrastra», abajo.

**El Bloque 5 está cerrado entero** y la pantalla de Analyst se atacó completa; lo que queda por delante no toca ninguna pantalla que el asesor ya haya visto.

**El Bloque 3 está cerrado entero** (pasos 1 a 7). Los tres puntos que el asesor pidió sobre mapas —resolver los puntos en el mar, mapas con capas, y colorear por porcentaje de ajuste— están los tres entregados **y medidos**.

**La pantalla de Analyst se atacó entera** (#105 y #106), que es lo que el recorrido había señalado como barato y de mayor retorno. Quedó hecho todo lo que estaba en esa lista salvo dos cosas, anotadas abajo: la duplicación entre Executive y Operations, y el título que se corta (no reverificado).

~~**Lo siguiente, por orden del plan:** **Bloque 2** (árbol contra red, preregistrado)…~~ **El Bloque 2 está cerrado entero** (24-dic-2026): protocolo en el #108 y resultado medido una sola vez. ~~**Lo siguiente:** el **Bloque 4** (precálculo, midiendo antes de optimizar)…~~ **El Bloque 4 está hecho en lo que importaba** (#110): pasos 1 y 3 hechos, **paso 2 descartado y paso 4 aplazado por la medición**. Dicho sin suavizar: de los **dos** pasos de optimización que este plan proponía, la medición tumbó **los dos** —22 ms y 135 ms—, y lo que de verdad costaba (515 ms por cada deslizador, porque los pesos estaban en la clave de la caché) **no estaba en el plan**. Le quedan los **pasos 5 y 6**, que no son optimización sino el **artefacto del modelado predictivo con manifiesto** y el **argumento contra pickle** para el asesor; pueden ir con otro bloque.

~~**Lo siguiente:**~~ **El Bloque 5 punto 4** (velocidad / tiempo / geografía) **está hecho en lo que el bloque resultó ser, y conviene decir que no es lo que este plan anunciaba.** Este plan lo llamaba **«el puente entre las dos mitades del TFM»**, y conviene dejar escrito que **ese puente acabó cortado**: la cláusula 20.2.3 de TomTom impide cruzar su contenido con las celdas de OpenStreetMap, que son ODbL (ver [`ANALITICA_MOVILIDAD.md`](ANALITICA_MOVILIDAD.md) §2.2). Lo que el bloque sí entrega es la **decisión de fuente**, que resultó ser más consecuente que el puente. Llega además con dos cosas heredadas que convergen en la misma función:

- ~~Del **bloque 2**: `src/location_scoring.py` sigue mezclando TomTom con ORS en el MCDA que el usuario ve, vía `get_all_routes_statistics`.~~ ✅ **Resuelto (24-dic-2026):** `src/location_scoring.py:204` filtra a `ors`, porque la accesibilidad es estructural. Mueve el valor un 10,5 % de media y hasta un 17,5 %, y cambia cuatro puestos medios sin cambiar ninguna zona ganadora: medido en [`ANALITICA_MOVILIDAD.md`](ANALITICA_MOVILIDAD.md) §3.
- Del **bloque 4**: el índice cubriente estaba puesto **sobre esa misma consulta** (`zone_accessibility`, `src/location_scoring.py:204`), así que el bloque 5 tenía que tocarla sabiendo que cambiar sus columnas **cambia si el índice sigue cubriendo**. ✅ **Y pasó exactamente eso.** El aviso era: si el test del plan de ejecución (`tests/test_database.py:173-205`) empieza a fallar, el arreglo es **añadir la columna al índice**, no relajar la aserción. Al filtrar por fuente falló, se añadió `data_source` y se descubrieron dos cosas que el aviso no preveía: ponerla **primero** arregla la consulta filtrada pero destroza la no filtrada (46 → 403 ms), y añadirla **sin** escribir el filtro como `+data_source` deja que SQLite prefiera `idx_data_source` y caiga a un `TEMP B-TREE` —medido, 159,6 ms frente a 40,5—, o sea que **parecería arreglado sin estarlo**. El índice se llama ahora `idx_ruta_par_tiempo_fuente` (nombre nuevo a propósito: se crea antes de borrar el viejo, para que un contenedor con código anterior no pueda destruirlo, y para que **en una migración** no haya ningún instante sin índice utilizable. Matiz exacto, porque la primera redacción lo decía de más: eso vale cuando **ya había** un índice; en una base que no tuviera ninguno y cuyo `CREATE` fallara, se queda sin él — igual que antes de llamar, que es la degradación declarada, no una regresión).

**Lo que el punto 4 no entregó en su primer PR, y se cerró en el segundo.** Sus dos primeras viñetas —el **mapa de rutas por velocidad media** y el **mapa de calor hora × día**— se quedaron fuera del #111. No fue un olvido: el bloque se consumió entero en la decisión de fuente y en sus consecuencias (el índice, el filtro del MCDA, la declaración y su documento). Y el orden tiene sentido en este caso concreto, porque hasta saber de qué proveedor salía cada cifra **cualquier mapa de velocidad habría pintado dos fuentes mezcladas** sin decirlo, que es exactamente el defecto que este bloque fue a corregir. ✅ **Los dos mapas entraron en el #113** (25-dic-2026), ya con la fuente declarada, **y con ellos el bloque 5 queda cerrado entero**.

✅ **Hecho antes de fusionar el #111** (25-dic-2026), y se deja escrito porque es el procedimiento para cualquier instalación que adopte este código sobre una base ya poblada, **en este orden** (el porqué está en el bloque 4, «lo que deja atado», punto 2): parar el *stack*, **respaldar `data/mobility.db`**, crear `idx_ruta_par_tiempo_fuente` **desde el host** —0,34 s, frente a los ~8,75 s que cuesta dentro del contenedor **reteniendo el candado de escritura**— y reconstruir **todos** los servicios juntos (`docker compose build`), no solo el *dashboard*: un contenedor con código anterior vuelve a crear el índice de seis columnas. No borra el de siete, pero deja los dos, y entonces se pagan dos índices sobre la misma tabla.

~~**Lo siguiente: el Bloque 5 punto 5**~~ ✅ hecho (#112), ~~y detrás los **dos mapas** del punto 4~~ ✅ hechos (#113). **Con eso el bloque 5 queda cerrado entero.** ~~**Lo siguiente, por este orden:** los **pasos 5-6 del bloque 4**…~~ ✅ hechos (#114), **y con ellos el bloque 4 también queda cerrado entero**. Están cerrados, pues, los bloques **1, 2, 3, 4 y 5**. ~~**Lo siguiente, por este orden:** el **bloque 7** (alquiler, empezando por los términos de uso)…~~ **El bloque 7 está cerrado entero** (#115, fusión `1c256a2`), y conviene decir que **no es lo que este plan anunciaba**: el plan daba por hecho que habría que elegir entre scrapear y no scrapear, y la investigación encontró que esa no era la disyuntiva. **Lo siguiente, entonces:** el **paso 2 del bloque 6** (configuración de ciudad), que es el último punto abierto de toda la lista. Es un refactor amplio y no toca ninguna pantalla que el asesor ya haya visto.

**Lo que el #114 deja declarado y sin resolver**, para que no se pierda: la API, `src/predictor.py`, `EnsemblePredictor.load` y `TravelTimePredictor.load` **siguen deserializando sin verificar** —solo las dos pantallas verifican—; la huella **no ve** siete funciones (`_fit_classification`, `_fit_regression`, `_matriz_del_modelo`, `_categorias`, `_filas_de_evaluacion`, `_particion_cronologica`, `load_modeling_data`) y los *ensembles* y los modelos simples no llevan esquema en absoluto; al revés, un **reformateo o un cambio de docstring** en `_engineer_features`, `_objetivo`, `_complete_cases` o `_design_matrix` fuerza un reentrenamiento innecesario; el `fsync` es del archivo y no de la carpeta, y que el sistema de archivos cumpla la garantía **no se ha comprobado** cortando la corriente; y la pantalla sigue anunciando «~25 s con 16 CPUs» cuando en el contenedor se midieron **~145 s** (con 1 CPU y carga en paralelo), igual que sigue diciendo «20 min» a mano aunque el umbral ya salga de `src/config.py`.

### La cadena del árbol roto, cerrada entera (23-dic-2026)

Lo que empezó como «el árbol se ve mal» acabó en dos PR y un CVE. Conviene dejar la cadena escrita, porque **ningún eslabón se ve desde el anterior**:

1. El árbol **no cargaba**: `/media/*.png` devolvía 500 porque `streamlit==1.57.0` declara `starlette>=0.40.0` **sin tope** y starlette 1.8.0 cambió el contrato de `GZipMiddleware` (#106).
2. El anclaje `starlette==1.6.0` lo arregló, pero el **QA independiente** encontró que esa versión arrastra el **CVE-2026-155725** (CVSS 7.5, denegación de servicio por el `charset` de un multipart) y que **no hay backport**: el arreglo entra en 1.11.0.
3. Con Streamlit 1.57 **no existía salida**: por debajo de 1.8 el CVE vivo, de 1.11 para arriba el 500.
4. Se sube Streamlit a **1.69.0**, que reescribió ese middleware, y el anclaje pasa a **`starlette>=1.11.0`** — un suelo, no un anclaje, porque Streamlit solo exige `>=0.46.0` y sin esa línea `pip install -r` **daría por buena una versión vulnerable ya instalada** (#107).

**Estado hoy, verificado:** Python local y contenedor del 8501, los dos con **streamlit 1.69.0 y starlette 1.11.2**. Suite en **1875 pasados y 0 fallos** en contenedores limpios con Python 3.11 y 3.12.

**Aviso para la próxima vez que se toque una dependencia:** el código nuevo **exige** Streamlit 1.69 (usa `wrap=`), así que en una máquina con la 1.57 la rama da **101 fallos**. Tras un cambio de versiones hacen falta **`docker compose build`** y **`pip install -r requirements.txt`**, y no basta con uno de los dos.

**Lo que el #107 dejó anotado y no arregló**, por no mezclar:

- ⬜ **Contraste del tema nuevo, pendiente de decisión.** La 1.67 cambió los colores por defecto y tres bajan del mínimo AA (4,5:1), medidos: pestaña activa en oscuro **3,92:1**, *captions* en claro **3,89:1**, números de `st.json` en claro **3,2:1**. Hoy no hay `.streamlit/config.toml` y se hereda el tema tal cual; se corregiría fijando uno propio.
- ⬜ **Defectos preexistentes** que el barrido encontró de paso, ajenos a la subida: el bloque KPSS muestra `"is_stationary": "np.True_"` (un booleano de numpy escapándose al JSON), «Missing Values 14,8 %» sale **en verde y con flecha hacia arriba** como si fuera un buen resultado, y a 800 px dos tarjetas de métrica de Analyst se cortan.
- ⬜ **Más defectos de la misma familia, vistos al revisar la pantalla de modelado el 25-dic-2026** y ajenos al #112: en el PCA se **pisan** los rótulos de los pares de ida y vuelta («Birkirkara → Valletta» sobre «Valletta → Birkirkara», y los dos de St Julian's); el **título del eje Y de la silueta mide 245 px en un área de dibujo de 160**, así que sobresale por arriba y por abajo; a **1024 px** se truncan etiquetas de métrica y títulos de gráfica; el árbol es una imagen de fondo oscuro fijo, que en tema claro sale como un bloque negro; y el globo de las gráficas corta el nombre de la serie.
- ⬜ **Umbrales del árbol en unidades reales.** Hoy el pie avisa de que están en z porque el bosque comparte el escalado con la regresión logística; convertirlos es del **Bloque 2**.
- ⬜ A profundidad 2, el borde inferior de la caja raíz **pisa** la parte de arriba de los rótulos «True» y «False»; se siguen leyendo, y de 3 a 5 no ocurre.

## El recorrido con la lista del asesor (22-dic-2026)

Se hizo lo que este plan pedía desde el principio: **recorrer la app haciendo de asesor**, con sus 16 peticiones en la mano, **sin mirar el código**, y clasificar cada una en *se encuentra* / *está pero no se encuentra* / *no está*. El resultado justificó el ejercicio.

| Categoría | Puntos de la lista |
|---|---|
| **Se encuentra** | puntos en el mar (8), capas de mapa (9, parcial), más plots (16) |
| **Está pero no se encuentra** | **desglose (1), justificación (2), cómo decide (3)**, compensa (6), entradas/salidas (7), % de ajuste (10), correlaciones (12), explicar modelos (13), clusters (14) |
| **No está** | red neuronal (4), red contra árbol (5), precálculo (11), definir PC1/PC2 (15) |

**El hallazgo principal: la justificación estaba en el píxel 6.007 de una página de 7.458** — unas seis pantallas hacia abajo. Lo que se veía al buscar era «Birkirkara, puntaje 0.735» **y ningún porqué**. Se dedicaron tres PR (#90, #91, #92) a construir esa justificación y el asesor no la habría visto.

Corregido en el **PR #104**: pasa al píxel ~1.205, a unos 130 px del nombre de la zona, y el orden de la pantalla queda **qué → por qué → explorar**.

**Lo que el recorrido dejó pendiente, por orden de coste:**

1. ~~**Una línea de texto:** el PCA solo rotula «PC1» y «PC2» sin definirlos (punto 15).~~ ✅ **Hecho en el #105**, y salió más que una línea: hacían falta la varianza y las cargas, que el código calculaba y tiraba.
2. ~~**Reubicar, no construir:** «Modelado Predictivo» vive dentro de «Model Performance», cuya primera mitad dice *«No trained models yet»*.~~ ✅ **Resuelto en el #106, pero no como aquí se decía.** No era cuestión de reubicar: los dos bloques hablan de **cosas distintas** —los `*_ensemble.pkl` del disco frente a los modelos en vivo de `st.cache_resource`, que no se guardan— y por eso el aviso seguía diciendo «no hay modelos» después de entrenarlos. Se separó con dos encabezados. De paso: el aviso mandaba ejecutar **`train_models.py`**, que entrena otra cosa.
3. **Defectos visuales.** ✅ El árbol y la ROC, en el #106; las etiquetas del PCA, en el #105 (de 4 pares solapados a 1906 px y 6 a 1366 px, resueltas por geometría). ⬜ Queda «un título se corta», **no reverificado desde el recorrido**.
   - ⚠️ **Lo que este plan decía del árbol era falso.** No era «una imagen de fondo blanco con texto ilegible»: **no cargaba en absoluto** (`naturalWidth = 0`, HTTP 500 en `/media/*.png`). La causa no era el tema oscuro sino `starlette>=0.40.0` sin tope superior. Lección: **un defecto descrito de oído se describe mal**; hizo falta mirar la app para verlo.
   - ⚠️ Y «la ROC sale aplastada en pantalla estrecha» también era falso **en la dirección**: salía aplastada en la **ancha** (440×240 y diagonal a 26,1° a 1906 px) y estrecha y alta en la angosta (175×240, 51,0° a 1366 px). Nunca cuadrada.
4. ~~**Una incoherencia de cifras sin explicar:** la tarjeta dice AUC 0.999 y la curva ROC 0.994.~~ ✅ **Hecho en el #106.** La cifra de este plan ya había caducado: hoy la ROC da **0.993** en el contenedor y 0.994 en local, porque los datos siguen creciendo. Por eso el texto nuevo **no lleva ningún AUC escrito a mano** y hay un test que lo comprueba.
5. ⬜ **Duplicación:** Executive y Operations repiten bloques casi idénticos. **Sigue pendiente.**

**Y una lección que el recorrido confirmó por segunda vez:** lo caro no es construir, es que se encuentre. De los 16 puntos, **nueve estaban construidos y escondidos**.

**Lecciones de método de esta tanda, que conviene no perder:**

1. **Antes de que una cifra de este plan pase a la memoria, hay que verificarla contra el código.** El plan original afirmaba cosas que el código desmentía, por fiarse de informes sin abrir los archivos. Las cuatro afirmaciones falsas del Bloque 6 (§6) y la corrección del Bloque 1 (§1) salieron de comprobarlas una a una.
2. **Un test que reimplementa la regla que vigila no vigila nada.** El primer test de la clasificación de costa usaba los mismos ayudantes que la función, así que no podía cazar el defecto de los promontorios (§3, paso 3). Se comprueba la **propiedad**, no el procedimiento.
3. **Y un test que fija constantes puede no morder.** Antes de dar por bueno uno, hay que **mutar el valor** y ver que falla. En el #100 se mutaron los cinco y los cinco rompieron.
4. **Parametrizar con el caso que ejercita, no con el cómodo.** El test del aviso de borde en el mapa de zona se escribió con Valletta y Sliema: con Birkirkara —la única zona sin celdas de borde, y justo la que sale recomendada por defecto— habría dado verde sin comprobar nada.
5. **No se verifica un árbol que se está editando.** En el #99 se lanzó la batería a la vez que los arreglos y midió una instantánea intermedia; desde entonces el verificador comprueba los MD5 antes y después.
6. **Al encargar una medición, decir QUÉ se mide.** Dos revisiones midieron «el rótulo de Birkirkara» y dieron 4,7:1 y 2,9:1, y ninguna se equivocó: había dos rótulos con el mismo texto, uno encima del relleno y otro debajo.
7. **Lo que se ve solo se comprueba mirando.** Los defectos de color del #97, el artefacto de antialias del #100 y la incoherencia del *hover* del #99 no los podía cazar ni `AppTest` (devuelve el objeto sin estilo) ni `/code-review` (comprueba que el CSS es válido, no de qué color es).
8. **Una suite verde no dice que la app funcione, y el #106 es la prueba.** El árbol del Random Forest llevaba quién sabe cuánto sin cargar —HTTP 500— con **1.795 tests en verde**: `AppTest` no levanta el servidor HTTP, así que ninguna prueba podía verlo. Y en local hay starlette 1.6.0, de modo que la app **solo estaba rota en Docker**, que es justo la que se mira. Donde la suite no puede llegar, hay que escribir la prueba que sí llega: la de regresión habla **ASGI directamente** con el middleware, sin navegador.
9. **Una dependencia sin tope superior es una bomba de relojería.** `streamlit==1.57.0` declara `starlette>=0.40.0`; starlette llegó a 1.8.0, cambió el contrato de `GZipMiddleware` y rompió una función que Streamlit sobrescribe. Nada de esto aparece en el repositorio: la versión que rompe entró **al reconstruir la imagen**, sin que ningún archivo cambiara. **Y el anclaje tampoco es la respuesta**: fijar la versión congeló una con un CVE sin parchear (ver la cadena arriba). Lo que resolvió las dos cosas fue **subir la biblioteca que la arrastra** y dejar un **suelo** en vez de un anclaje.
10. **Un defecto descrito de oído se describe mal.** Este plan afirmaba que el árbol era «una imagen de fondo blanco con texto ilegible» (no cargaba) y que la ROC salía «aplastada en pantalla estrecha» (lo estaba en la ancha). Las dos descripciones venían de informes, no de mirar.
11. **Comprobar el caso límite, no solo el caso real.** La frase que interpreta PC1 se derivaba de los signos de las cargas y parecía correcta; con las cargas invertidas —que en PCA es un resultado igual de válido— decía «crece con las cuatro» mientras imprimía las cuatro en negativo. Salió de probar la inversión a propósito, no de leer el código.
12. **Medir antes de prometer, y aceptar el resultado.** El reescalado del navegador impone `letra_px = fontsize/72 × contenedor / ancho_imagen`: **agrandar la figura no mejora nada**. Eso cerró la solución obvia y obligó a acortar el texto de las cajas y a decir en pantalla a partir de qué ancho se lee cada profundidad, en vez de prometer legibilidad.
13. **Un test que vigila una constante no vigila la pantalla.** El fondo del árbol estaba fijado en `FONDO_ARBOL` y su test comprobaba que el PNG llevara **ese** color. Cuando Streamlit 1.67 cambió el tema oscuro de `rgb(14,17,23)` a `rgb(23,22,20)`, el test siguió en verde y el PNG habría quedado como un rectángulo de otro gris dentro de la página. Lo cazó **comparar las dos versiones en el navegador**. Y como el tema **no se puede leer desde Python**, no hay forma de automatizarlo: queda anotado en el código que en cada subida de Streamlit hay que volver a medirlo.
14. **Una prueba que no puede fallar es peor que ninguna, porque da confianza.** Dos salieron en el #107: las peticiones con `Range` pedían **100 bytes** cuando el middleware no comprime por debajo de **500**, así que no podían detectar compresión; y el fixture del 206 fabricaba una respuesta que ningún servidor enviaría —cuerpo entero, `content-length` original, sin `Content-Range`— mientras su docstring afirmaba comprobar justo eso. Las dos *pasaban*. La pregunta que las destapa no es «¿pasa?» sino **«¿bajo qué condición fallaría?»**.
15. **Los hallazgos de las herramientas también hay que medirlos.** En esta tanda, dos de ellos se cayeron al comprobarlos: el code-review predijo un recorte de etiqueta que **no ocurre a ningún ancho** entre 1400 y 641 px, y el QA independiente leyó un comentario al revés y lo denunció como falso siendo cierto. Aceptar el primero habría dejado un test afirmando que evita algo que no pasa —verde para siempre, vigilando nada—. Y sin embargo los dos dejaron algo útil: un parámetro de uniformidad y un comentario reescrito. **Ni se aceptan sin verificar ni se descartan sin mirar qué señalan**; y en el mismo QA que acertó con el CVE, el identificador GHSA que citó **no existía**.
16. **Una paleta correcta puede ser ilegible: lo que decide no es el color, es la geometría que lo lleva.** `RdYlGn` lleva meses funcionando en los coroplético del proyecto y en el #113 dejó las rutas a **1,12:1**, porque una escala divergente tiene el punto medio casi blanco y una **línea fina** no tiene superficie con la que defenderse. Y la salida tampoco era cambiar de paleta: en una escala secuencial lo que ordena los valores **es** la luminosidad, así que su extremo claro siempre será el invisible. La respuesta fue **cartográfica** —un reborde oscuro debajo—, no cromática. Antes de reutilizar una escala que ya funciona, hay que preguntar **sobre qué forma** se va a pintar.
17. **Guardar un resultado cambia *cuándo* se dibuja, y eso es un cambio de comportamiento por sí solo.** En el #114 la nube «real vs. predicho» no se tocó: llevaba meses dibujando un punto por fila del test y nadie se había quejado. Lo que cambió es que, al recuperar el modelo de disco, **dejó de hacer falta pulsar un botón** para que apareciera — y pasó a pintarse en cada apertura, también con la pestaña oculta, porque Streamlit ejecuta todas. Resultado: **~3,5 s** de navegador congelado que no existían el día antes, en un gráfico que no se había modificado. Ninguna de las pruebas lo vio, ni el *code-review*, ni el QA: lo encontró **mirar la app**. La pregunta que lo destapa no es «¿qué código he cambiado?» sino **«¿qué se ejecuta ahora que antes esperaba a que alguien lo pidiera?»**. Y el arreglo tenía dos formas —muestrear o no dibujar— con una asimetría que conviene recordar: muestrear obliga a **declarar en pantalla** que lo que se ve no son todos los datos, así que la opción barata era también la más honesta.
18. **Una afirmación cierta de una pieza puede ser falsa del conjunto.** «Guardar es un solo renombrado» era cierto del modelo y falso de lo que se guarda: `guardar_artefacto` hace **dos** `os.replace` y el segundo, el de la copia legible, no lleva `fsync`. Nadie lo había escrito mal a propósito; el sujeto de la frase se había ido ensanchando solo. Lo mismo con el coste del `fsync`: «entre 0,03 y 0,2 s» es verdad **a través del montaje de Docker** y un orden de magnitud de más sobre NTFS local, así que la cifra describía el montaje y la frase la atribuía al `fsync`. Las dos las cazó el QA pidiendo lo mismo: **de qué, exactamente, se está afirmando esto**.
19. **Un `robots.txt` no es una licencia, y confundirlos ya costó caro una vez.** Dice si puedes **pedir** una página; no dice si puedes **guardarla**, **derivarla** ni **republicarla**. El paso 1 de este mismo plan los ponía al mismo nivel («los términos de uso y el `robots.txt`»), que es exactamente la confusión que obligó a reescribir el historial de git por TomTom. Y el matiz que lo vuelve traicionero: un portal puede **permitirlo** en su `robots.txt` y aun así prohibir el almacenamiento en sus términos, mientras otro **no declara restricción alguna** y a la vez advierte que esa clase de declaraciones vale como reserva de derechos del **artículo 4 de la Directiva 2019/790**. Permiso para pedir y permiso para publicar son dos preguntas distintas y se contestan en documentos distintos.
20. **Un comentario que explica una razón que la línea de al lado no cumple es un defecto, no un adorno.** Tres en la misma rama, y los tres en código que ya había pasado revisión: `.gitignore` explicaba que las clases `[xX]` están ahí «porque en Linux y en Docker el patrón distingue mayúsculas» y dos líneas más arriba escribía los nombres del artefacto **en minúsculas puras**; `read_coste` decía «Nunca lanza» con el import **fuera** de su `try`; y la cabecera del módulo decía que el import se difiere «para no arrastrar scipy» cuando la función importada vivía en un módulo que **sí lo arrastra**. En los tres casos el comentario era el enunciado correcto de una regla que el código no aplicaba, así que **el comentario era la prueba del defecto** y nadie lo leyó como tal. Al revisar, conviene leer cada comentario como una aserción y preguntarse si el código de al lado la cumple.
21. **La plataforma donde se trabaja puede esconder el defecto, y hay que forzar la otra.** Los patrones de ignorado del artefacto salieron verdes en Windows durante tres revisiones porque este repositorio tiene `core.ignorecase=true`. Con `false` —el valor efectivo en Linux, Docker y CI— **55 rutas salían versionables**, y eran precisamente las de un dato cuya licencia no se ha podido leer, en un repositorio público. El test que debía cogerlo **ya forzaba la opción**, pero recorría solo los nombres en minúsculas: forzar el entorno no basta si el caso que se le pasa es el cómodo. Corolario del arreglo: ensanchar un patrón tiene su propia trampa, porque `coste_zona*` a secas habría dejado `src/coste_zona.py` fuera de la imagen de Docker. Toda ampliación de un patrón de exclusión necesita **su aserción negativa**.
22. **Corregir frases falsas produce frases falsas nuevas, y en un documento de licencias la dirección del error importa.** En esta rama hubo **tres rondas** de arreglo después de que la batería saliera verde, y ninguna fue por código roto: todas por texto. Al corregir las primeras seis afirmaciones falsas se introdujeron nueve más, que el QA volvió a cazar. La asimetría que conviene recordar: **sobredeclarar la cobertura es peor que infradeclararla**. «Cualquier hoja de cálculo» en `DATOS_Y_LICENCIAS.md` hacía creer que exportar a `.numbers` era seguro, y no lo era; en cambio decir que un campo «va sin contrastar» cuando sí se contrasta solo hace perder una garantía real. La primera engaña a quien confía en el documento; la segunda, no.
23. **Un refactor es mecánico solo hasta que una constante deja de serlo.** Sacar la extensión de la rejilla a un archivo de configuración parecía mover siete números de sitio, y era otra cosa: `grid.py` prometía en su docstring que la rejilla es fija «para que los identificadores de celda sean estables entre ejecuciones y entre máquinas», y esa promesa estaba **cobrada por todo lo indexado por celda**. En cuanto la constante pasa a ser un parámetro, cada artefacto derivado necesita saber **de qué valor vino**, o se puede mezclar en silencio lo que se calculó con dos rejillas distintas. La pregunta que hay que hacerse antes de mover una constante no es «¿quién la lee?» sino **«¿quién ha guardado algo calculado con ella?»**.
24. **Arreglar una garantía puede romper la salida que su propio mensaje recomienda, y en cadena.** Pasó tres veces seguidas en el mismo PR, y cada eslabón lo encontró una puerta distinta. El `/code-review` destapó que la garantía era falsa: un conjunto de datos guardaba su área y no la comparaba nunca. Cerrar eso rompió el reintento en la carpeta nueva — la carpeta que **el propio mensaje de error** te dice que uses. Cerrar aquello hizo desaparecer una protección sobre datos que **no se pueden volver a obtener**. Ninguno de los tres lo vio quien escribió el arreglo anterior, porque cada arreglo se verificó contra el defecto que cerraba y no contra lo que el defecto sostenía. Y la salida, cuando los dos últimos requisitos resultaron tirar en direcciones opuestas: **cuando dos garantías parecen incompatibles, suele faltar la pieza que las distingue, no sobrar una de las dos** — aquí la distinción no estaba en la huella sino en el manifiesto de la propia carpeta.
25. **Contar importadores mide el acoplamiento, no el trabajo.** Este plan estimó primero «14 módulos y unas 15 pruebas», se corrigió a «27 de producción y 20 de prueba» midiendo con AST quién importa los módulos atados, y al hacerlo resultó que importan **56** archivos y que el PR **no toca 46**, porque la extracción conservó los nombres públicos. Las dos estimaciones fallaron, y la segunda por el lado contrario a la primera pese a estar *medida*. El número era correcto; lo que medía no era lo que se quería saber. **Conservar la interfaz pública desacopla el acoplamiento del trabajo**, y entonces la cota deja de ser una cota.
26. **Dos caminos que deberían decidir igual y deciden distinto son un defecto, aunque los dos funcionen.** Apareció dos veces en el mismo PR: dos claves del mismo bloque de configuración con **tiempos de enlace distintos** —una al importar y otra al llamar—, de modo que un `monkeypatch` respetaba una e ignoraba la otra en silencio y el test habría pasado afirmando lo que no era; y la descarga y la verificación aplicando reglas distintas sobre la misma huella, con el resultado de que la herramienta marcaba como **modificados** siete archivos que estaban intactos. En los dos casos el arreglo fue el mismo: **una sola función que decide, llamada desde los dos sitios**. Mientras la decisión esté escrita dos veces, volverán a divergir.

---

## 0. Tres hallazgos que cambian cómo hay que leer la lista del asesor

Antes del plan, porque condicionan tres de sus puntos.

### 0.1 No hay ninguna red neuronal en el recomendador

El asesor pide «revisar la red neuronal», «ver si se puede cambiar por un árbol de decisión» y «analizar qué tanto compensa la red neuronal contra los árboles». **El recomendador de ubicación no usa ninguna red neuronal, ni ningún árbol, ni ningún modelo entrenado.**

Decide con una **suma ponderada de seis criterios** sobre las siete zonas (`src/location_scoring.py:283-284`):

```python
df[f"aporte_{clave}"] = peso * norm.fillna(0.5)
df["score"] = df["score"] + df[f"aporte_{clave}"]
```

Pesos de fábrica (`location_scoring.py:69-125`), ajustables por el usuario con deslizadores: demanda 0,30 · competencia 0,25 · accesibilidad 0,20 · mercado 0,10 · proveedores 0,10 · diversidad 0,05. Cada criterio se normaliza min-max entre las siete zonas, y lo que es «menos es mejor» se invierte con `1 - norm`.

Es un **MCDA** (análisis multicriterio) clásico, no aprendizaje automático. La propia pantalla lo dice, en el pie del gráfico comparativo: «cada tramo, lo que aportó un factor (peso × valor normalizado)» (`recommendation_dashboard.py`, `render_comparison`, hoy `:564-567`).

Dónde sí hay redes neuronales, y por qué no cuentan:

| Dónde | Qué es | Estado |
|---|---|---|
| `src/ml/models.py:111` | `MLPRegressor(32,16)`, 3 semillas promediadas | **Candidato de validación**, no está en la app. Solo lo usan `src/ml/validation.py` y `tools/validate_location_model.py` |
| `src/ml/text_training.py:76` | `MLPClassifier(64,)` | Solo se evalúa. El modelo que se guardó es TF-IDF + regresión logística, y el manifiesto dice `adoptado: false` |

**Implicación, y es la más importante de todo el documento:** hay que aclarar esto con el asesor antes de trabajar. Caben dos lecturas y llevan a planes distintos:

- **(a) Malentendido.** Cree que el recomendador usa una red neuronal porque el TFM es de analítica. Entonces la respuesta no es cambiar nada: es **explicar mejor** cómo decide, que es justo su primer punto.
- **(b) Propuesta de fondo.** Quiere que el recomendador *deje de ser* una fórmula escrita a mano y pase a ser un modelo aprendido. Eso es un cambio de método con un problema serio detrás: **no hay variable objetivo**. No existe un conjunto de «ubicaciones buenas y malas» etiquetado con el que entrenar. Es exactamente el muro contra el que ya chocó la fase 4 del riesgo de cierre (AUC 0,52, no utilizable, `docs/DISENO_ML_RECOMENDACION.md` §3.M).

Mi recomendación: llevarle el bloque 1 (el desglose) y el bloque 2 (el árbol medido) a la vez. El primero responde al «cómo decide» sin inventar nada; el segundo responde al «red contra árbol» con una medición real.

### 0.2 El problema de los puntos en el mar ya está medio resuelto

El asesor pasó un enlace de *point-in-polygon* con GeoJSON y Shapely. La técnica es la correcta, y **ya la tenemos implementada**: `src/ml/places.py` hace ray casting propio (`_dentro_de_anillo`, `contained_mask`) contra los polígonos de las localidades de OSM (`admin_level=8`), y ya clasifica cada celda como *dentro*, *cercana* (centro en el mar pero borde a ≤250 m) o vacía.

Lo que falta no es la geometría: es que **ese resultado solo rotula la celda, no la filtra**. Detalle en el bloque 3.

### 0.3 Plotly 6.7 ha dejado obsoletos los trazos que usamos

Comprobado en el entorno del proyecto:

```
plotly 6.7.0
DeprecationWarning: *scattermapbox* is deprecated! Use *scattermap* instead.
```

Los mapas del proyecto usaban `go.Scattermapbox`. `go.Scattermap` y `go.Choroplethmap` ya existen (MapLibre). Esto atraviesa todos los puntos de mapas del asesor: convenía migrar **una vez**, al principio del bloque 3, y no arrastrar la deuda en cada cambio.

✅ **HECHO (PR #96).** 12 trazas, 3 layouts y 11 usos en tests, renombrados y nada más. La prueba de que quedó completa: **los avisos de la suite bajan de 2091 a 449**, y no queda ninguna línea con «scattermap» en la salida de pytest. El estilo `open-street-map` sigue siendo válido en MapLibre, así que no hubo que tocar ningún estilo, centro ni zoom: las propiedades anidadas son idénticas.

---

## Bloque 1 — Desglose y justificación de la recomendación

> *«buscar dar el desglose más amplio para que el cliente lo pueda tomar, mejorar la justificación del porqué se seleccionó el lugar»* · *«cómo toma la decisión»*

### Lo que hay

**Corrección (20-dic-2026).** La primera versión de este bloque decía que el desglose «se calcula y se tira» y que «hoy no se muestra». **Es falso**, y se comprobó contra el código: el commit `8bb10f0` («Ajustes: registro de criterios, filtro de zonas y desglose de aportacion»), ya en `develop`, construyó buena parte de lo que este bloque proponía. Lo que sigue es el estado verificado.

Ya está hecho:

| Qué | Dónde |
|---|---|
| **Tabla de resultados con desglose:** valor crudo (población, locales, minutos) + normalizado 0-1 ya orientado + «Datos completos (de N)»; una zona sin dato queda en blanco (`na_rep="sin dato"`) | `recommendation_dashboard.py`, `build_results_table` y `render_results_table` (hoy `:324-362`) |
| **Tabla de aportes** en el desplegable «🔍 De dónde sale cada puntaje»: peso × normalizado por criterio, y la fila suma el puntaje | `:205-227` |
| **Frase de justificación generada** de los `aporte_*`: «Lo que más pesa en ese puntaje: **demanda** 0,300 (41 %) · …», ordenada por aporte y con la parte del total | `build_summary:290-331`, `render_summary:356-360` |
| **El `fillna(0.5)` hecho explícito:** aviso por zona nombrando los factores sin dato y diciendo que «suma al puntaje sin ser mérito», más un aviso global | `:361-366`, `:638-639` |
| **Las columnas `<clave>_norm`** se exponen junto a los aportes, así que el normalizado es visible, no solo el aporte | `location_scoring.py:281` |
| **Trazabilidad de la celda, explicada:** la pantalla dice que el puntaje es de la zona y que las celdas salen de las lentes (conteos de OSM), no de una predicción | `:384-388` |

### Lo que faltaba — ✅ HECHO, todo (PR #90, #91 y #92)

Los seis puntos están cerrados y fusionados en `develop`. Se dejan escritos porque explican **por qué** se hizo cada cosa:

| Punto | Cómo quedó |
|---|---|
| 0. Estaba escondido | `expanded=True` en el desplegable: era el cambio de mayor retorno de todo el bloque, y era un parámetro |
| 1. Comparación contra la segunda zona | Frase generada («gana a Sliema por 0,081: le saca ventaja en demanda y accesibilidad, pierde en competencia») |
| 2. Ningún gráfico | Barras apiladas de los aportes, ganadora contra rival |
| 3. Sensibilidad de los pesos | `sensibilidad_de_pesos`: el puntaje es **lineal** en el peso movido, así que los cruces se despejan exactos, sin barrido ni rejilla. **La frase no lleva adjetivo**: los márgenes reales de Malta caen entre 0,006 y 0,25, y un corte en 0,10 habría decidido «aguanta» o «es ajustada» por milésimas sobre una convención inventada. Da siempre el número |
| 4. Los neutrales sin marcar | Celda sombreada, con marca que **no presupone el tema** (la primera versión usaba un gris claro fijo sobre tema oscuro: lo cazó mirar la app, no los tests) |
| 5. El peso no viajaba en el resultado | `peso_<clave>` en `score_zones`, con el peso **efectivo** tras renormalizar |

Dos defectos que solo aparecieron **mirando la app de verdad**, y que conviene recordar antes del bloque 3, que es todo pantalla: el gris fijo del punto 4, y una frase que se contradecía en la categoría de farmacias («no baje de 0.35 (hoy 0.35)… bajar ese peso 0.01», por redondeo a dos decimales). Ni `AppTest` ni `/code-review` pueden cazarlos: el primero devuelve el DataFrame **sin estilo** y el segundo comprueba que el CSS es válido, no de qué color es.

<details>
<summary>El enunciado original de los seis puntos</summary>

0. **Está escondido.** La tabla de aportes vive en `st.expander("🔍 De dónde sale cada puntaje")` **sin `expanded=True`** (`:218`), así que la pantalla lo muestra **plegado**: hay que saber que está ahí y hacer clic. Es la hipótesis más probable de por qué el asesor pidió «dar el desglose más amplio» sobre algo que ya existe. Abrirlo por defecto es un parámetro, y es el cambio de mayor retorno de todo el bloque.
1. **Comparación contra la segunda zona.** El resumen describe a la ganadora en aislamiento. Nada dice «gana sobre Birkirkara por demanda y accesibilidad, y pierde en competencia». La pregunta del cliente no es «¿por qué esta?» sino **«¿por qué esta y no aquella?»**, y hoy tiene que deducirla comparando filas de una tabla.
2. **Ningún gráfico.** Todo el desglose es tabular. No hay `go.Waterfall` ni barras apiladas en el proyecto (los `go.Bar` existentes son de una sola serie). Unas barras apiladas de los aportes, ganadora contra segunda, se leen de un vistazo.
3. **Análisis de sensibilidad de los pesos.** No existe nada. ¿Cuánto hay que mover un peso para que cambie la ganadora? Un barrido que diga «la recomendación se mantiene mientras el peso de demanda esté entre 0,18 y 0,52». **Es lo que convierte una recomendación en una recomendación defendible**, y es ahora el grueso del bloque. Decisión de diseño: al mover un peso, los demás se **reescalan proporcionalmente** para que sigan sumando 1,00; dejarlos fijos rompería la suma y los puntajes dejarían de ser comparables.
4. **La tabla de aportes no marca los neutrales.** La de resultados deja la celda en blanco cuando falta el dato; la de aportes enseña `0,5 × peso`, un número que parece mérito. El aviso está en el resumen, pero no en la celda donde se mira el número.
5. **El peso usado no viaja en el resultado** (`score_zones` no guarda una columna por peso), así que la tabla no puede enseñar «peso» y «aporte» lado a lado, que es lo que haría evidente la aritmética.

</details>

### Lo que arrastra

- Solo UI y presentación: **no cambia ninguna decisión ya medida**, así que no toca el protocolo de preregistro.
- El punto 3 (sensibilidad) es un cálculo nuevo; conviene precalcularlo (ver bloque 4) si resulta lento.
- Queda fuera, como bloque aparte: **darle a la celda un puntaje propio**. Hoy las celdas se ordenan por conteos de POIs, no por un puntaje (`panorama_section.py:422-425`), y la pantalla lo admite. Pasar de explicarlo a arreglarlo tiene fondo metodológico (¿con qué criterio se puntúa una celda, y cómo se defiende?) y no cabe en un PR de presentación.

**Estimación:** era de media sesión para los puntos 1, 2, 4 y 5, y una sesión para el 3. **Coste real: tres PR** (#90, #91 y #92), con dos vueltas atrás que no estaban previstas — el arreglo del tema oscuro se quedó fuera del #90 porque se fusionó antes de subirlo, y la sensibilidad necesitó una segunda ronda de correcciones tras mirar la app. Lo que se infraestimó no fue el cálculo, fue la presentación.

---

## Bloque 2 — Red neuronal contra árbol de decisión, medido

> *«revisar red neuronal y cómo se prepara»* · *«buscar si se puede cambiar la red neuronal con un árbol de decisión»* · *«analizar qué tanto compensa»* · *«qué hace el modelo, entradas vs salidas»*

### Lo que hay

El único sitio donde la comparación tiene sentido es el **modelo de oferta esperada** de `src/ml/models.py`, que ya enfrenta dos candidatos contra líneas base:

| | Qué es | Dónde |
|---|---|---|
| Candidato 1 | `HistGradientBoostingRegressor`, pérdida de Poisson | `models.py:88` |
| Candidato 2 | `MLPRegressor(32,16)`, 3 semillas | `models.py:111` |
| Líneas base | media · solo distancia · solo población · solo densidad | `models.py:37` |
| Opcionales (solo con contexto 1b) | `solo_edificios` · `boosting_poi` (el boosting sin contexto, para medir si el contexto aporta) | `models.py:43` |

- **Entradas:** conteos de POIs por categoría en la celda y en los anillos 1 y 2, más distancia al centro, población suavizada y accesibilidad. Los anillos entran como **tres columnas separadas y sin ponderar** (`features.py:89-90`, `grid.ring_sum`). Los pesos 1,0 / 0,5 / 0,25 **no son de aquí**: son de las lentes del panorama (`grid.RING_WEIGHTS`, `lenses.py:30`).
- **Salida:** el **conteo esperado** de locales de la categoría en la celda, recortado a ≥ 1e-3 (`models.py:151`). El boosting lo ajusta **en crudo**, con pérdida de Poisson (`models.py:89, 98`); el `log(1 + conteo)` es un paso **interno solo del MLP**, que lo deshace con `expm1` antes de devolver (`models.py:106, 122`). No es la salida del bloque.
- **Decisión:** `src/ml/validation.py:183-211`, `decide()`, con bootstrap por bloques contra la mejor línea base.

**Y aquí está la buena noticia: la infraestructura de comparación ya existe y está probada** (`tests/test_ml_validation.py`). Añadir un árbol es añadir un candidato más con la misma interfaz `fit_predict` (`models.py:126-151`). Matiz medido: `decide()` tiene **una sola llamada literal** (`tools/validate_location_model.py:95`) y la aplican **dos** herramientas, porque `tools/build_panorama.py:60-64` carga esa y usa su `ganador`. No son cuatro. Lo que sí hay es **otras reglas de decisión distintas** en otras fases (`closure_validation.decidir()`, `text_training.decidir()`, `tools/validate_forecast.py:165-169`), que no son esta.

### Pasos

1. ✅ **HECHO: ficha de modelos escrita**, en §B de `docs/DISENO_ML_RECOMENDACION.md` («Ficha de modelos: lo que está implementado»). **Su titular responde al asesor y es incómodo: hoy ninguna pantalla consume el modelo de oferta esperada.** El artefacto se publicó con `"con_brecha": false` (`data/ml/panorama_manifest.json:61`), la pantalla solo muestra brecha si la columna trae datos (`panorama_section.py:615`), y **ningún archivo de `streamlit_app/` ni `src/api.py` importa `src.ml.models` ni `src.ml.validation`**. El boosting y el MLP existen, están validados y tienen tests, pero viven solo en herramientas fuera de línea.
   - *El encargo original decía:* Una ficha por modelo: entradas, salida, algoritmo, dónde vive el artefacto, qué pantalla lo consume. El asesor pide literalmente «qué hace el modelo, entradas vs salidas». La ficha **existía a medias**: §A y §B de `docs/DISENO_ML_RECOMENDACION.md:80-94` ya describen rejilla, variables, objetivo y modelos, pero describen el **diseño**, no lo implementado (por ejemplo, dan `log(1+conteo)` como salida de los dos modelos). Hay que **extenderla y corregirla**, no crearla de cero, y añadir lo que no está: hiperparámetros reales, artefacto, y qué pantalla consume cada modelo. Esto va al documento de diseño y a la memoria.
2. ✅ **HECHO: protocolo preregistrado**, en **§3.N** de `docs/DISENO_ML_RECOMENDACION.md`, commiteado **antes de escribir una línea de código y antes de ejecutar nada**. Lo que fija: tres candidatos (`boosting`, `mlp`, `arbol`) con **Bonferroni al 98,33 %**; **cinco** líneas base (las cuatro de siempre más `solo_edificios`, porque se ejecuta con contexto); `boosting_poi` como descriptivo que no puede ganar nada; la **CV de profundidad concedida solo al árbol** y declarada como ventaja asimétrica; el **criterio de empate preregistrado**; el filtro a `data_source = 'ors'` con sus deltas medidos; y los **nueve** cambios de código que hay que hacer antes de ejecutar.
   - **Corregido el 24-dic-2026:** esta línea describía el criterio de empate en su **primera** redacción («si el árbol no pierde contra el ganador, se adopta por legibilidad»), que se **endureció** en el commit `3f86d76`, antes de ejecutar nada. La regla que se ejecutó exige **las dos** condiciones: (a) el árbol es `mejora` contra la mejor línea base **y** (b) no pierde la pareada contra el ganador. Con solo (b) se habría podido adoptar un árbol que no superase a nada trivial.
   - **Lo que la comprobación cambió del borrador, y por qué importa:** el borrador decía «cuatro líneas base, sin cambios» y «cuatro cambios de código». Las dos eran falsas. Con contexto, la herramienta añade variables, **una quinta línea base** y un descriptivo (`validate_location_model.py:88-90`); y los cambios necesarios son **nueve**, incluidos el filtro ORS, guardar el JSON (hoy la herramienta solo imprime) y el texto fijo «IC 95 %» que mentiría con el nivel corregido. También: el MLP **no** usa la semilla `0 + r` que el borrador le atribuía, sino `r*100 + k`.
3. ✅ **HECHO (PR #108): `DecisionTreeRegressor` añadido como tercer candidato**, con `criterion="poisson"`, hoja ≥ 20 y profundidad elegida por **CV de bloques dentro del entrenamiento**. Comprobado por `code-review` y por el QA de Codex: la CV interna **solo recibe filas y bloques de entrenamiento** y **ningún bloque queda partido** entre entrenamiento y prueba. En la ejecución funcionó en los **100 pliegues** (10 repeticiones × 5 pliegues × 2 objetivos): el respaldo de profundidad 3 no se usó nunca.
4. ✅ **HECHO: comparación ejecutada una sola vez** (24-dic-2026), con el paquete congelado `3f8ff1df…` anclado en `docs/HUELLA_PAQUETE_ML.json`. Resultado completo en §3.N de `docs/DISENO_ML_RECOMENDACION.md` y agregados en `docs/RESULTADO_ARBOL_CONTRA_RED.json`. **Titular: ningún candidato se distingue de la línea base `solo_densidad` al 98,33 %**, así que no hay ganador y **el árbol no se adopta** (falla la condición (a); la pareada ni se calculó, `arbol_contra_ganador: null`). La pantalla no cambia: sigue el MCDA.
   - **Las dos cifras que el asesor pidió.** *Cuánto cuesta la legibilidad:* **+0,428** de desviación por celda en `food_drink` (+27,4 %) y **+0,407** en `business` (+18,1 %) frente al boosting, como diferencia de medias descriptiva —el bootstrap pareado contra el boosting no estaba preregistrado y **no** se calcula a posteriori—. *Si el árbol puede sustituir a la red:* **sí en la métrica que decide, no en todo.** Tiene menos desviación de Poisson que el `mlp` en los dos objetivos (1,991 vs 2,217 y 2,657 vs 4,075) y **~11× y ~6× menos sd** de esa desviación entre repeticiones (en varianza serían ~117× y ~39×, pero lo que se publica es la sd); pero el `mlp` le gana en los **dos descriptivos preregistrados** en `business` (Spearman 0,609 vs 0,525; acierto@50 0,532 vs 0,456) y en `food_drink` tiene el **mejor acierto@50 de los nueve modelos** (0,570). Hay que contarlo así de largo: decir «sin perder nada» sería falso y el asesor lo vería abriendo el JSON. Y ninguno de los dos merece publicarse todavía.
5. ❌ **NO se hace, y es una decisión, no un olvido: no se dibuja el árbol.** El paso estaba escrito para el caso de que el árbol se adoptara. Dibujar las reglas de un modelo que la medición **no** respalda sería presentar como explicación algo no demostrado, que es el error que este mismo bloque acaba de evitar. Lo que sí sostiene el argumento de interpretabilidad del bloque 1 es la **medición**: la legibilidad cuesta +0,43 / +0,41, y el árbol varió de profundidad **entre 2 y 6** según el corte espacial, así que «legible» tampoco es «estable» (límite (iv), declarado de antemano y confirmado).
6. ✅ **HECHO: conclusión escrita**, y salió el sentido «pierde»: §3.N dice por qué y cuánto. La conclusión que el TFM defiende es la conjunción, no la mitad cómoda: **el árbol gana a la red en la métrica que decide y en estabilidad, le pierde en los dos descriptivos, y ninguno de los tres supera todavía a la densidad urbana.**

### Lo que arrastra

- **Este es un experimento con regla preregistrada**, como la fase 4. Eso significa: protocolo commiteado antes, datos congelados antes, ejecución única, y el resultado se acepta sea el que sea. El proyecto ya tiene dos resultados negativos publicados con este método, y es una de sus mayores fortalezas: no se puede empezar a probar árboles hasta ver cuál sale bien.
- No toca la pantalla de recomendación, porque allí no hay ningún modelo que sustituir. Hay que decírselo al asesor con claridad.
- ~~Si el árbol se adopta, cambia `data/ml/` y su manifiesto con sha256.~~ **Resuelto: no se adopta, así que `data/ml/` no se toca** y el punto 3 de la regla de decisión no llega a activarse.
- **Dos consecuencias de datos que quedan vivas**, declaradas en §3.N y que hay que repetir en la memoria: (i) el ML usa ya **solo rutas de ORS**, así que las cifras de la fase 1 **no son comparables** celda a celda con estas y **no se recalculan**; (ii) el contexto de OSM se **volvió a descargar el 24-dic-2026** porque los JSON de la fase 1b ya no existían en la máquina, de modo que tampoco las cifras de contexto de §3.H son comparables. Ninguna de las dos favorece a ningún candidato: entran igual en los tres.
- ~~**Sigue pendiente para el bloque 5 punto 4:** `src/location_scoring.py` llega a `route_measurements` por otra vía (`get_all_routes_statistics`) y **no filtra por fuente**, así que el MCDA que el usuario ve sí mezcla TomTom con ORS.~~ ✅ **Hecho en el bloque 5** (24-dic-2026). Ya filtra a `ors`.

**Estimación:** 2-3 sesiones, de las cuales una es solo escribir el protocolo y la ficha de modelos. **Realidad: cerrado en una sesión larga, con tres PR fusionados (#106 árbol del RF, #107 Streamlit 1.69, #108 protocolo) más el de este resultado.**

---

## Bloque 3 — Geometría: mar, polígonos y mapas por capas

> *«analizar el link del geo-json, puede resolver el problema de los puntos en el mar, comparar las lentes con los polígonos para quitar los que están en el mar»* · *«buscar mapas con capas: mapa de calor, pines, coroplético para polígonos»* · *«mapa de color por porcentaje de ajuste del área seleccionada, poner las celdas en cuadros con colores»*

### Lo que hay

- **Las celdas se dibujan como puntos en su centro**, no como cuadros. La geometría de las cuatro esquinas **ya existe** (`src/ml/grid.py:68-72`, `cell_bounds`) pero solo se usa para contornear la celda elegida (`panorama_section.py:133-136`).
- **El filtro actual de mar es indirecto:** `grid.active_mask` (`grid.py:116-124`) da por activa la celda que tenga al menos un POI en ella o en sus ocho vecinas. Su docstring dice que sirve «para dejar fuera el mar», y funciona a medias: 1.139 celdas activas de 2.295.
- **El filtro bueno ya está escrito pero no se usa para filtrar:** `src/ml/places.py` hace ray casting contra los polígonos `admin_level=8` de OSM y clasifica cada celda en *dentro* / *cercana* / vacía. Hoy eso **solo rotula**.
- **No hay ninguna dependencia geoespacial** (`shapely`, `geopandas`, `fiona`, `pyproj`) en ningún `requirements*.txt`.
- Los colores son escalas continuas con rango automático: `YlOrRd` para lentes, `RdBu_r` con `cmid=0` para la brecha, `RdYlGn` para el puntaje de zonas.

### Pasos

1. ✅ **HECHO (PR #96): migrada de `*mapbox` a `*map`** (hallazgo 0.3), antes de tocar nada más. Lo que se cambió, medido antes de empezar:

   | Qué | Cuántos |
   |---|---|
   | `go.Scattermapbox(` → `go.Scattermap(` | **12 trazas**, en los 3 dashboards de mapa |
   | `mapbox=dict(...)` → `map=dict(...)` en el layout | **3** |
   | Usos en tests | **11 en 2 archivos**: 9 aserciones `layout.mapbox` → `layout.map` y 2 `add_scattermapbox` → `add_scattermap` |

   El diff fueron 26 líneas, todas renombres, sin tocar argumentos, orden ni estilo. `open-street-map` sigue siendo un estilo válido en MapLibre y las propiedades anidadas son idénticas, así que no hubo que decidir nada.

   `plotly==6.7.0` está fijado en `requirements.txt:8`, así que la migración no dependió de actualizar nada.
2. ✅ **HECHO (PR #98): elegida la OPCIÓN B**, la costa de verdad (`natural=coastline` de OSM). Decisión del usuario el 21-dic-2026, después de ver las dos opciones.
   - **Salió mucho más barata de lo que este plan suponía**, por algo que no estaba anotado: `src/ml/places.py` **ya tenía** `_cerrar_anillos` (cose los tramos de OSM en anillos cerrados) y `_dentro_de_anillo` (point-in-polygon). Es exactamente lo que necesita una costa. **No hizo falta Shapely** ni ninguna dependencia geoespacial, y **no hubo que versionar ningún GeoJSON**: se sigue el patrón de `build_cell_places.py` —descargar, derivar en local, versionar solo el derivado con su manifiesto y atribución ODbL—.
   - **Trampa que costó un intento:** la rejilla (35,84-35,94 N; 14,44-14,58 E) es **más pequeña que Malta**, así que pedir la costa recortada al bbox de la rejilla devuelve tramos cortados y **ningún anillo cierra**. Hay que pedir el archipiélago entero: `35.78,14.17,36.09,14.58`. Con ese bbox salen **93 tramos → 36 anillos cerrados, 0 sin cerrar**.
   - El enlace que pasó el asesor era un tutorial de *point-in-polygon* con GeoJSON y Shapely, es decir, **la técnica**, no un conjunto de datos (ver §0 de este plan).
3. ✅ **HECHO (PR #98): las celdas *cercanas* se marcan pero cuentan.** Decisión del usuario, tomada con los números delante. Regla final, en tres valores:

   | Valor | Condición | Qué se hace |
   |---|---|---|
   | `tierra` | el centro de la celda cae dentro de algún anillo de costa | se queda |
   | `cercana` | el centro cae fuera **pero la celda toca tierra**: alguna esquina dentro **o** algún segmento de costa corta su rectángulo | **se queda, marcada** |
   | `mar` | ni lo uno ni lo otro | se va |

   **La segunda condición no es un detalle.** La primera versión miraba solo el centro y las cuatro esquinas, y así llamaba `mar` a celdas que sí tienen tierra dentro: promontorios del puerto de Valletta que entran en la celda sin cubrir ni el centro ni una esquina. Son **5 celdas** (`r23c29`, `r29c27`, `r35c21`, `r38c20`, `r39c19`). Lo cazó el code-review; el test que decía comprobar «la regla celda a celda» no podía, porque reimplementaba la misma regla con los mismos ayudantes.

   **La prueba de intersección tiene que ser exacta, y hay un atajo que no vale.** Al medirlo por primera vez se usó el criterio de «no descartable» de Cohen-Sutherland (`(código_a & código_b) == 0`), que es condición **necesaria pero no suficiente**: un segmento con un extremo a la izquierda y otro por debajo puede pasar de largo por fuera de la esquina. Eso dio **4 falsos positivos** (`r13c48`, `r21c25`, `r24c27`, `r30c27`) y una cifra equivocada de celdas afectadas. La implementación definitiva prueba la intersección por orientaciones (producto cruzado) contra los cuatro lados, sin tolerancias, y se arbitró con tres cálculos independientes.

4. ✅ **HECHO (PR #98): impacto medido ANTES de aplicarlo**, que era la condición que este plan ponía. Sobre las **1.139 celdas activas** publicadas:

   | | Celdas activas | Rejilla completa |
   |---|---|---|
   | `tierra` | **1.030** | 1.485 |
   | `cercana` | **77** | 104 |
   | `mar` | **32** | 706 |

   Es decir, el **9,6 %** de las activas tiene el centro en el mar, concentradas en la bahía de Marsaskala: el asesor tenía razón y ahora está cuantificado. De ese 9,6 %, la mayor parte toca tierra por el borde y se conserva marcada; solo **32 celdas** están del todo en el agua.

   **Y casi no mueve nada de lo que ya se muestra.** Se comprobó celda a celda: **ninguna** de las que se van aparece entre las 10 mejores de ninguna métrica en ninguno de los 10 perfiles (60 combinaciones revisadas).

   **Matiz medido al aplicarlo (PR #99), que la frase anterior no cubría:** la marca ★ es un **percentil**, no un valor absoluto, así que depende de la población de referencia. Al encoger el conjunto activo en 32 celdas, **2 celdas de 11.070 (celda × perfil) pierden su ★**: `r12c33` en *Escuelas* y `r16c34` en *Deporte*. Sus valores absolutos **no cambian nada** (`mercado_total` idéntico, `competencia_directa` = 0 en las dos); lo que cambia es su percentil, que pasa de 0,752 y 0,755 a 0,7498, justo por debajo del umbral de 0,75. Es defendible que así esté mejor: el percentil pasa a medirse contra celdas donde podría haber un negocio, no contra un conjunto que incluía mar. Las *cercanas* sí aparecen en 2 de esas 60, y por eso la decisión de conservarlas importa. La única cifra que se moverá al aplicar el filtro es el recuento: **1.139 → 1.107 celdas activas**.
5. ✅ **HECHO (PR #100): las celdas se dibujan como el cuadrado de 250 m que son**, con `go.Choroplethmap` y un GeoJSON construido en memoria desde `cell_bounds` (no se versiona ningún archivo). Es lo que el asesor pidió con «poner las celdas en cuadros con colores». En los **dos** mapas: el del panorama y el de la zona en Recomendación.
   - **La trampa de este cambio, y está fijada con un test:** las dos trazas de coroplético (celdas de tierra y celdas de borde) **tienen que compartir `zmin` y `zmax`**. Si no, cada una normaliza su propio rango y **el mismo valor sale de distinto color en cada traza** — un error de lectura grave y silencioso, porque el mapa seguiría pareciendo correcto.
   - **La opacidad del relleno (0,50) está MEDIDA, no elegida a ojo**, y es la palanca del contraste que quedó pendiente del PR #97. Contraste del rótulo de zona: 0,90 → 2,13:1; 0,65 → 3,29:1; **0,50 → 4,70:1**. Es el único valor que pasa de 4,5:1 y aún separa los tonos (52 dE entre extremos).
   - **Dos costes aceptados, los dos medidos y anotados en el código:**
     1. MapLibre dibuja un contorno de antialias de 1 px **a intensidad plena**, que con el relleno claro contrastaba al triple que el dato (22,7 dE frente a 7,7 entre tonos vecinos) y además cruzaba el rótulo. Se mitiga con una línea de 1 px en `rgba(224,220,220,0.5)`, que la baja a 7,9 dE. La causa real (`fill-antialias=false`) **no es alcanzable desde la API de Plotly en Python**. El precio es que las celdas se leen algo menos como cuadrados sueltos en las zonas de tono uniforme.
     2. El relleno **lava los rótulos que trae la propia tesela** (calles y localidades): de 11,7:1 sin celdas a ~2,9:1. No se arregla con el atributo `below`, porque `open-street-map` sirve teselas **ráster** con los rótulos pintados dentro de la imagen. Se aceptó porque el nombre de la calle está también en el *hover* y en la ficha de la celda.
   - Lección de método: dos revisiones midieron «el rótulo de Birkirkara» y dieron 4,7:1 y 2,9:1. **Ninguna se equivocó**: había dos rótulos con el mismo texto, uno encima del relleno y otro debajo. El encargo era ambiguo.
   - ~~Aquí hay que resolver un contraste que quedó pendiente del PR #97.~~ **Resuelto bajando la opacidad del relleno a 0,50**, que es la vía que el coroplético abrió: el rótulo pasa de 1,8:1 con marcadores al 0,9 a **4,70:1**. Las otras vías seguían sin existir —ningún color sirve a la vez sobre tesela clara y sobre rojo oscuro, y `textfont` de `Scattermap` no admite halo—, así que la opacidad era la única palanca real.
6. ✅ **HECHO (PR #102): tres capas con interruptor independiente en Maps** — rutas por retraso, pines de POIs y un **mapa de calor** nuevo (`go.Densitymap`). Por defecto se ve lo de siempre y el calor apagado: nadie encuentra la pantalla distinta sin tocarla.
   - **El coroplético de celdas NO se trajo aquí, y es deliberado:** las celdas llevan valores de lentes calculadas *para un perfil de negocio*, y Maps no tiene contexto de perfil. Traerlo obligaría a duplicar el selector de categoría de Recomendación, donde el coroplético ya existe (paso 5).
   - **El mapa de calor estuvo a punto de retirarse.** Con los parámetros de la primera versión **la escala saturaba**: el pico de cada foco valía el color tope con cualquier radio, así que un foco de 120 POIs y uno de 28 salían idénticos. Es decir, decía «aquí hay POIs» —lo mismo que los pines— y no decía **cuántos**, que era lo único que podía añadir. La revisión visual lo dijo sin rodeos: «tal como está, no la fusionaría esperando una capa informativa».
   - **Se arregló fijando la escala**, y la constante se expresa como un recuento legible: **el color satura a partir de 25 POIs coincidentes**. La relación se derivó leyendo el shader de MapLibre (cada punto pesa `1/(zmax−zmin)` y aporta `peso·0,3989` en su centro, con `0,3989 = 1/√(2π)`), no ajustando el número a ojo. Tras el arreglo, los focos salen de colores distintos y el saturado baja del 43 % a menos del 4 %.
   - **Radio y opacidad, medidos:** `radius = 10` px (el rango útil es 8-12 a zoom de isla y 10-25 a zoom de zona; es el único valor que sirve en los dos) y `opacity = 0,5` (a 0,7 el rótulo «Valletta» de la tesela quedaba a 1,6:1, ilegible).
   - **Dos límites inherentes, anotados en el código para que nadie los «arregle»:** el calor **pierde señal al acercarse**, porque el radio va en píxeles (a zoom 13 ya es un halo); y el color mide **densidad espacial, no recuento bruto** (48 POIs compactos saturan y 55 repartidos no), así que no debe documentarse como «número de POIs».
   - **Pines y calor se tapan si se encienden a la vez**, porque los pines son opacos y van encima —que es el orden correcto: los puntos sobre la densidad—. No se cambió el orden; se añadió un pie que aparece solo con las dos encendidas y explica que sirven a zooms distintos, con el recuento **real** de POIs dibujados.
7. **Mapa de ajuste por porcentaje**, que es lo que el asesor pide al final: colorear cada celda por su **percentil de ajuste** al negocio buscado, no por el valor bruto. Ojo: hoy los mapas pintan el valor bruto y los percentiles solo se usan en el filtro de oportunidad (`panorama_view.py:194-196`). Pintar por percentil es más legible porque los valores extremos dejan de comprimir la escala, y permite ver de un vistazo **otras zonas potenciales**, que es exactamente lo que pidió.

### Lo que arrastra

- ~~**El punto 4 es delicado.**~~ **Medido y resuelto (PR #98).** El riesgo era que el filtro cambiara números ya publicados. No lo hace: ninguna de las 32 celdas que se van aparece en ningún top 10, así que **no se republica `panorama.csv` ni `cell_counts.csv`**, y sus manifiestos con sha256 quedan intactos. La clasificación vive en un artefacto nuevo y aparte (`data/ml/cell_coast.csv`). Lo único que cambiará al aplicarla en la interfaz es el recuento de celdas activas, 1.139 → 1.107, y eso hay que declararlo donde la cifra esté escrita (`README.md`, `docs/DISENO_ML_RECOMENDACION.md:81`).
- Un GeoJSON nuevo versionado es un dato de terceros: va a `docs/DATOS_Y_LICENCIAS.md` con su licencia y atribución. El repositorio es público.
- ~~La migración a `*map` toca los tests de UI que afirman sobre `layout.mapbox`~~ — hecho en el PR #96; esas 9 aserciones ya leen `layout.map`.
- **Este bloque es todo pantalla, así que hay que mirarlo en el navegador, no solo en `AppTest`.** El bloque 1 dejó dos defectos que ninguna otra capa cazó (un gris fijo sobre tema oscuro y una frase contradictoria por redondeo). Un mapa que cambia de motor de render es justo donde eso vuelve a pasar: lo que se rompe es el aspecto, no la aserción.

**Estimación:** 3-4 sesiones. La migración y el coroplético son mecánicos; el filtro de costa es el que requiere criterio.

---

## Bloque 4 — Guardar las predicciones para que la visualización vaya rápida

> *«guardar los predicts de la red para que sea más rápida la visualización (archivo pickle)»*

**Estado: pasos 1 y 3 hechos (#110, 24-dic-2026); el 2 descartado y el 4 aplazado por la medición; quedan los pasos 5 y 6.** Y conviene decir desde el principio en qué acabó esta petición del asesor, porque **no acabó donde apuntaba**: lo que la pantalla recalculaba de más no eran los *predicts* de ningún modelo, sino las features por zona, y no por falta de caché sino porque **la caché tenía los pesos en la clave**. Guardar predicciones en disco no habría arreglado nada de eso. Lo que sí hay que llevar a la reunión es el porqué del pickle, que es el paso 6.

### Lo que hay

**Esta tabla describe el estado ANTES de este bloque.** Lo que el bloque cambia está más abajo, en «Resultado de los dos arreglos»; las dos primeras filas ya no describen el código de hoy y se dejan en pasado a propósito, porque son el punto de partida que justifica la medición.

| Qué se recalculaba | Dónde (antes del bloque) | Caché |
|---|---|---|
| Puntaje de las 7 zonas | `recommendation_dashboard.py`, `_cached_recommend` | `@st.cache_data(ttl=60)` — **y con los pesos en la clave**. **Ya no:** este bloque lo sustituye por `_features_por_zona`, cacheada solo por categoría |
| Competencia por zona | `location_scoring.py:167-189` (sigue ahí) | Sin decorador propio, pero **sus llamadores sí lo tenían** (ttl 60), con **dos claves distintas**, así que al expirar se calculaba **dos veces**. **Ya no:** las dos vías comparten ahora una sola caché |
| Vista de celdas | `panorama_section.py:618` → `pv.compute_view` | **Ninguna**, y sigue sin tenerla: recalcula las lentes en cada rerun. Medido: 22 ms, por eso se aplaza |
| Modelado predictivo | `predictive_modeling_dashboard.py`, `_solicitado` | Se entrena al pulsar un botón. Sin tocar en este bloque |

**Corregido el 24-dic-2026 al verificar contra el código.** Esta tabla se escribió el 21-dic y tenía mal la línea de `compute_view`: apuntaba a `:431`, que es un `c3.write(...)` dentro de `render_cell_card`, cuando la llamada real está en `:618`. También daba la competencia por zona como «sin caché» sin más, cuando lo relevante es que corría dentro de **dos** cachés con claves distintas.

**Y una corrección a mi propia corrección.** En una primera versión «corregí» el coste del modelado a «~1 min, no minutos». Eso citaba **solo la mitad favorable** de lo que dice el código: el `st.info` de `predictive_modeling_dashboard.py` que precede al botón de entrenar dice «del orden de 1 minuto» con varios núcleos **y «varios minutos con 1 CPU (p. ej. dentro de Docker)»**. Como la app que el usuario ejecuta **es** el contenedor de Docker, el «tarda minutos» original era la cifra correcta para ese despliegue. La fila se deja sin cifra: no se ha medido aquí.

#### Paso 1 hecho: medido sobre la base real, en solo lectura (24-dic-2026)

Mediana de 5 pasadas, en local, con `data/mobility.db` viva (97.065 mediciones de rutas, 4.092 POIs):

| Qué | Coste |
|---|---|
| `recommend_for_category(db, "food_drink")` entero | **553 ms** |
| └ `build_zone_features` | **546 ms** |
| &nbsp;&nbsp;&nbsp;└ `zone_accessibility` → `get_all_routes_statistics` (10 años) | **399 ms** |
| &nbsp;&nbsp;&nbsp;└ `zone_competition` (`pois.apply` haversine) | 135 ms |
| &nbsp;&nbsp;&nbsp;└ `zone_demand` | 10 ms |
| └ `score_zones(features, pesos)` — **lo único que depende de los pesos** | **5,8 ms** |
| `pv.compute_view` — *lo que el paso 2 proponía cachear primero* | **22 ms** |
| `pv.attach_places` | 0,9 ms |
| `panorama.verify_outputs` (hashea `panorama.csv` y `cell_counts.csv`) | 3,3 ms |
| `panorama.read_panorama` / `read_counts` (cacheadas sin ttl, pasan una vez) | 46 / 61 ms |

**Lo que la medición refuta, y por eso el paso 1 existe.** El paso 2 de este plan proponía cachear `compute_view` como «la ganancia más probable y la más barata». Vale **22 ms**: es la más barata, pero no la más probable ni de lejos. El coste real está en otro sitio.

**Hallazgo 1: la caché de puntajes invalidaba por pesos cuando no debía.** `_cached_recommend(_db, categoria, pesos)` llevaba los pesos en la clave y se llamaba con `tuple(sorted(weights.items()))`. Cada movimiento de deslizador era un fallo de caché que **rehacía las features enteras (546 ms) para gastar después 5,8 ms en lo único que cambió**: el 99 % del trabajo no dependía de los pesos. *(Se cita por nombre de función y no por número de línea a propósito: este mismo bloque elimina `_cached_recommend` y desplaza el archivo entero.)* Conviene decirlo con todas las letras porque este plan avisaba justo de lo contrario —de que precalcular *rompería* los deslizadores del bloque 1—: la medición dice que **los deslizadores ya están rotos de rendimiento**, y la caché bien puesta es lo que los arregla.

**Hallazgo 2: falta un índice cubriente, medido antes de proponerlo.** La consulta de rutas escanea las 97.065 filas por `idx_origin` y lee la fila entera, que es ancha (`polyline` y diez columnas de clima). Síntoma medible: **filtrar 1 hora cuesta lo mismo que filtrar 10 años** (258 ms vs 334 ms), porque el `WHERE timestamp` no poda nada útil pese a existir `idx_timestamp`. `EXPLAIN QUERY PLAN` da `SCAN route_measurements USING INDEX idx_origin` + `USE TEMP B-TREE FOR GROUP BY`. Probado **sobre copias de una instantánea, sin tocar la base real**. El índice que funciona necesita **las seis columnas que la consulta lee**:

```sql
CREATE INDEX idx_ruta_par_tiempo ON route_measurements(
    origin, destination, timestamp, travel_time_min, traffic_delay_min, average_speed_kmh)
```

| Índice, sobre la consulta **real** | Tiempo | Plan de ejecución |
|---|---|---|
| Los cuatro de hoy | 342,9 ms | `SCAN ... USING INDEX idx_origin` + `USE TEMP B-TREE FOR GROUP BY` |
| Con **cuatro** columnas (`…, travel_time_min`) | **431,4 ms** | `SCAN ... USING INDEX idx_prueba4` — lo usa **sin cubrir** |
| Con las **seis** | **41,8 ms** | `SCAN ... USING COVERING INDEX idx_ruta_par_tiempo` |

Coste: 0,3 s de creación una vez en disco local y **+7,4 MB** de archivo, medido sobre la base real (516,2 MB el respaldo previo, 523,6 MB hoy, con la tabla creciendo entretanto).

**Nota posterior (bloque 5, 24-dic-2026): este índice ya no se llama así.** Al filtrar por fuente hubo que añadirle `data_source` y pasó a llamarse **`idx_ruta_par_tiempo_fuente`**, con nombre nuevo a propósito: se crea antes de borrar el viejo, de modo que **en una migración** no hay ningún instante sin índice utilizable, y un contenedor con código anterior no puede destruir el nuevo. La condición importa: eso vale cuando **ya había** un índice; en una base sin ninguno cuyo `CREATE` fallara, se queda sin él, igual que antes de llamar. Las cifras de este apartado siguen siendo las del índice de **seis** columnas y se dejan como se midieron.

**La primera versión de este apartado decía «306 ms → 21,3 ms, 14,4×» con un índice de cuatro columnas, y estaba mal.** Esa cifra salía de medir una **versión simplificada** de la consulta, no la real: `get_all_routes_statistics` agrega también `traffic_delay_min` y `average_speed_kmh` (`src/database.py:835-836`; eran las 807-808 hasta que el bloque 5 añadió líneas encima — **esta misma cita se ha roto dos veces por eso**, lo que dice que citar por número de línea en un documento vivo es frágil y conviene citar también por nombre de función). Con solo cuatro columnas el planificador **usa el índice igualmente pero sin cubrir**, vuelve a la tabla fila a fila y el resultado es **un 26 % más lento que no tener índice**. Lo encontró `coder` al comprobar el plan de ejecución de la consulta real en vez de fiarse de la propuesta, y está verificado por separado con las tres variantes. Queda escrito porque es la lección del bloque: **medir la consulta de verdad, no una parecida**; un índice mal elegido no es neutro, es una regresión que además parece una optimización.

Ese índice **también sirvió al bloque 5 punto 4**, que tuvo que tocar esa misma consulta para dejar de mezclar TomTom con ORS: las dos cosas convergen en `get_all_routes_statistics`. **Ya está hecho** (24-dic-2026): por eso el índice pasó a tener siete columnas.

**Ese límite ya no está abierto: comprobado en Docker el 24-dic-2026.** El apartado decía que estas cifras estaban medidas **en local, no en Docker**, que es donde el usuario sufre la app, que el precedente del proyecto (Analyst: 82 s en local contra ~9 min en Docker) hacía esperar una diferencia grande, y que por tanto eran **un suelo, no la experiencia real**. Se reconstruyó la imagen (`docker compose build dashboard`), se reinició el stack y se midió dentro de `movilidad-streamlit`, sobre `data/mobility.db` en el *bind mount*:

| `get_all_routes_statistics`, 10 años, en el contenedor | Antes | Después | |
|---|---|---|---|
| Mismo archivo, misma caché (`INDEXED BY idx_origin` fuerza el plan viejo) | 10.114 ms | 337 ms | **30,0×** |
| Dos archivos (respaldo sin índice contra la base indexada) | 10.118 ms | 344 ms | 29,4× |

Las dos mediciones coinciden, así que la mejora no es un artefacto de caché. **El suelo era muy conservador: en el bind mount la ganancia es 30× y no 8,2×.** El motivo es el mecanismo, no la suerte: el plan viejo recorre la tabla entera (523 MB a través del bind mount, 10,1 s; en disco local los mismos datos son 0,34 s), y el cubriente lee solo el índice (7,4 MB). El `EXPLAIN QUERY PLAN` lo confirma en los dos lados: `SCAN … USING INDEX idx_origin` + `USE TEMP B-TREE FOR GROUP BY` antes, `SCAN … USING COVERING INDEX idx_ruta_par_tiempo` después.

En la ruta real de la Recomendación, ya dentro del contenedor y con el índice puesto: `zone_accessibility` 379 ms, `build_zone_features` 555 ms, `recommend_for_category` **549 ms** (mejor de 3). Sin el índice, esa búsqueda arrastraba los ~10 s de la consulta de rutas. **Lo que queda por medir en Docker es la pantalla entera**, no las funciones: las cifras de `AppTest` de la tabla siguiente son de local.

#### Resultado de los dos arreglos, medido antes y después

Medición independiente de la anterior, con el código ya cambiado (copia de la base, 97.077 filas, local). **Por eso las cifras de las dos tablas no cuadran al dígito y no deben promediarse**: son dos corridas distintas, en momentos distintos, sobre una tabla que crece. `build_zone_features` sale 546 ms arriba y 494 ms aquí; `zone_competition`, 135 ms arriba y 130 ms abajo. La magnitud es la que importa y es la misma; cuando este documento cita una de ellas, dice de qué tabla sale.

| | Antes | Después |
|---|---|---|
| Consulta de rutas, 10 años | 348 ms | 46 ms |
| Consulta de rutas, 24 h | 238 ms | 17 ms |
| `zone_accessibility` | 355 ms | 52 ms |
| `build_zone_features` | 494 ms | 194 ms |
| Primera búsqueda: criterios y puntaje | 1.126 ms | 303 ms |
| Primera búsqueda: pantalla entera (`AppTest`) | 1.562 ms | 717 ms |
| **Cambio de peso: criterios y puntaje** | **515 ms** | **12 ms** |
| **Cambio de peso: pantalla entera (`AppTest`)** | **932 ms** | **430 ms** |

**Lo que el usuario nota, dicho sin inflar.** El cálculo del cambio de peso cae **43×** (515 → 12 ms), pero la pantalla entera solo va **2,2× más rápida** (932 → 430 ms), porque quedan ~420 ms del resto de la página que este bloque **no toca y no se han desglosado**. La cifra honesta para la memoria es la de la pantalla, no la del cálculo: el usuario no percibe funciones, percibe la página. También se confirma, ahora con número, que antes las features **se calculaban dos veces** en la primera búsqueda.

**De una primera carga, `zone_competition` (130 ms en esta corrida, 135 ms en la anterior) pasa a ser la parte mayor de `build_zone_features`.** No se ha tocado: ese es el paso 4, aplazado.

**Riesgo operativo: estaba declarado sin medir, se midió, y era real.** Este apartado decía que el índice se crea la primera vez que la app o un recolector abre la base, que en Docker sobre Windows el *bind mount* es mucho más lento que el disco local, que **no se había medido cuánto tarda ahí**, y que si pasara de los 10 s de `busy_timeout` una escritura simultánea de un recolector podría fallar.

Se midió **dentro del contenedor, sobre el bind mount, en una copia**: el `CREATE INDEX` tarda **8,75 s**, con la tabla creciendo. **Corregido el mecanismo (24-dic-2026):** este apartado decía que esos 8,75 s iban «contra un `busy_timeout` de 10 s» y que «el margen era de 1,25 s», como si la sentencia fuera a abortarse sola. **No es así**, y está comprobado: un `CREATE INDEX` con el `busy_timeout` en 50 ms tarda siete veces eso y se completa. El `busy_timeout` acota lo que **se espera por el candado de otro**, no lo que tarda la sentencia propia. El riesgo real es el inverso: el `CREATE` **retiene el candado** 8,75 s y quien falla es **el recolector** que escriba en ese rato, si la espera supera **su** timeout. La conclusión práctica es la misma —no crearlo con los recolectores en marcha—, pero el porqué estaba mal. `README.md:834` ya documentaba esta preocupación como la razón explícita para **no** haber añadido el índice en su día; la medición le da la razón.

**Resuelto creándolo fuera de la app, no dejándolo al vuelo** (decisión del usuario con esta medición delante): `docker compose stop`, respaldo de `data/mobility.db` (516,2 MB) a `C:\temp\`, `CREATE INDEX` desde el host en **0,34 s**, `PRAGMA index_info` verificando las seis columnas exactas, `PRAGMA quick_check` → `ok`, 97.161 filas antes y después, y `docker compose up -d` con los seis contenedores sanos. Desde entonces el `CREATE INDEX IF NOT EXISTS` del código **dejó de hacer nada sobre esta base, pero solo mientras el índice se llamó igual**. El bloque 5 lo renombró a `idx_ruta_par_tiempo_fuente`, así que **esta base vuelve al caso caro**: el `CREATE` se ejecutará otra vez en el próximo arranque. La forma de volver a dejar el riesgo resuelto en vez de latente es la misma de la primera vez —crearlo desde el host con el *stack* parado—, y está escrita arriba, en el estado del 24-dic.

**Dónde sigue vivo el riesgo, dicho con precisión, porque la primera versión de este párrafo lo decía mal.** Decía «una base reconstruida desde cero», y eso es justo el caso **inofensivo**: en una base nueva `init_sqlite` crea la tabla (`src/database.py:108-136`) y la indexa cuando todavía está **vacía** (`:141`), así que el índice es instantáneo y luego se mantiene por inserción. Los 8,75 s son de otra cosa: una base **ya poblada que todavía no tiene el índice**. Es decir, un respaldo restaurado, o **cualquier instalación existente la primera vez que adopta este código** — que es exactamente el caso que acabamos de vivir con `data/mobility.db`. Ahí el primer `init_sqlite` paga la creación del índice. **Los 8,75 s son de esta base y de esta máquina**, no una constante: se midieron sobre 97.000 filas y 516 MB en el bind mount de Docker Desktop sobre Windows. Otra base, otro tamaño u otro sistema de archivos darán otro número; lo que se traslada es el orden de magnitud y la conclusión, que ese coste puede acercarse o superar el `busy_timeout` de 10 s, y el `try/except sqlite3.OperationalError` de `_asegurar_indice_rutas` protege **al lector** (la pantalla no se cae, degrada a «sin índice») **pero no al recolector** que escriba a la vez. Conclusión práctica: quien adopte este código sobre una base ya poblada debe hacer ese primer arranque **con los recolectores parados**, o crear el índice aparte como se hizo aquí. Una base vacía no necesita ninguna precaución.

### Pasos

1. ✅ **HECHO: medido antes de optimizar.** Cifras arriba. Mereció la pena exactamente por lo que el paso prometía: **cambió el orden de los pasos siguientes**. Lo que este plan ponía primero vale 22 ms, y lo que no mencionaba vale 546 ms (515 ms en la segunda corrida) por cada movimiento de deslizador. Matiz, para no inflarlo: de esos 546 ms, 135 son `zone_competition`, que el plan **sí** mencionaba; lo que no mencionaba es que se pagaran **enteros en cada deslizador**, y eso es el hallazgo.
2. ~~**Cachear `compute_view`** con clave en el hash del perfil de negocio. Es la ganancia más probable y la más barata.~~ **Degradado por la medición: son 22 ms.** Sigue siendo barato de hacer y no es incorrecto, pero no es prioritario y no entra en este bloque. Si alguna vez se hace, que sea porque una medición en Docker lo justifique, no por esta frase.
3. ✅ **HECHO: lo que la medición puso primero, en este orden.** Las dos partes están implementadas y medidas antes y después; el resultado está arriba.
   - **(a) Que la caché de puntajes deje de invalidar por pesos.** Cachear las features **por categoría** y que `_criterios` y el camino de recomendación **reutilicen esa misma caché**, con `score_zones` encima. Arregla de paso el doble cálculo al expirar. Esperado: un cambio de peso pasa de ~546 ms a ~6 ms, y la carga en frío deja de hacer el trabajo dos veces. **Medido: 515 → 12 ms**, el doble de lo esperado pero del mismo orden; y el doble cálculo en frío se confirmó y desapareció.
   - **(b) El índice cubriente** `idx_ruta_par_tiempo`, junto a los otros cuatro de `src/database.py:138-141`, con el mismo `CREATE INDEX IF NOT EXISTS` idempotente y creado **solo si la tabla tiene las seis columnas** (una base de esquema reducido tiene que poder seguir abriéndose: es una optimización, no un requisito). Medido: **8,2×** sobre la consulta real en local y **30,0×** dentro del contenedor, que es donde se nota. Beneficia también a Maps y Operations, que llaman a la misma consulta, y al bloque 5 punto 4. Efecto medido en otras lecturas: `get_available_routes` 296 → 18 ms, `get_database_summary` 274 → 41 ms, `get_time_series` 99 → 21 ms, y ninguna empeora más allá del ruido.
4. ~~**Precalcular la competencia por zona**, que es el `apply` de haversine sobre todos los POIs. Sale a una tabla.~~ **Aplazado a la vista de las cifras.** Son 135 ms, el segundo coste del camino, pero con (a) deja de pagarse en cada deslizador y con ello baja de prioridad. Precalcularlo a una tabla implica un artefacto nuevo con manifiesto y congelación de datos; no sale a cuenta hasta volver a medir con (a) y (b) puestos.
5. ✅ **HECHO (#114). Artefacto en disco con manifiesto para el modelado predictivo.** El patrón que este plan proponía —«archivo + sha256 + procedencia + fecha»— resultó **mal citado en un detalle**: el manifiesto del clasificador de texto **no lleva fecha**, así que los tres precedentes no comparten ese campo y el QA lo marcó como sobreclaim. Y la forma cambió dos veces por el camino: el side-car de al lado no servía —quien pueda escribir el `.pkl` puede reescribir el hash que tiene al lado—, así que el artefacto acabó siendo **un solo archivo** con el manifiesto y el sha256 del contenido **en la cabecera**, comprobables sin deserializar. Lo entregado va más allá del enunciado: huella del código que produjo el modelo (preparación de variables, objetivo, umbral, clase del estimador e hiperparámetros), versiones de numpy, pandas, scikit-learn y xgboost, commit **horneado en la imagen** vía `ARG GIT_COMMIT` porque dentro del contenedor no hay `.git`, y un rechazo que **dice qué hacer** nombrando el botón con la etiqueta que toma de la misma función que lo pinta.
6. ✅ **HECHO (#114): está escrito en el § O de [`DISENO_ML_RECOMENDACION.md`](DISENO_ML_RECOMENDACION.md), «Por qué lo que se publica no es un pickle»**, con cuatro argumentos y la tabla de los tres precedentes del proyecto. Lo que este plan daba por redactado hubo que **rebajarlo en dos sitios**: la cláusula 11.6.1 se presentaba como un hecho cuando **cómo debe interpretarse es una de las preguntas abiertas con el asesor**, así que el texto afirma ahora algo más modesto —es la interpretación que este proyecto *ya aplicó una vez a su costa*—; y el precedente del 14-nov-2026 tiene en su mensaje un **segundo motivo** además de la licencia (el modelo de brecha no estaba validado), así que no se sostiene solo en la 11.6.1. Lo que sigue vigente del párrafo de abajo es el argumento, no su tono de certeza: funciona, pero el proyecto deliberadamente **no** lo usa para los artefactos publicados. `text_classifier.json` es JSON con inferencia en numpy puro justamente para no depender de scikit-learn en el dashboard y para que el artefacto sea legible y verificable. Un pickle es opaco, frágil entre versiones de biblioteca y **ejecuta código al cargarse**, lo que en un repositorio público es un riesgo real. Recomiendo **CSV/JSON con manifiesto** para lo publicado, y reservar pickle para caché local descartable (`models/*.pkl`, que ya está en `.gitignore`). Merece la pena explicárselo al asesor: es un argumento de reproducibilidad, que es la columna vertebral del TFM.

### Lo que arrastra

- Precalcular congela: hay que decir **con qué datos y en qué fecha** se calculó, o la pantalla miente sin avisar. De ahí el manifiesto. **Sigue vigente**, porque es lo que gobierna los pasos 5 y 6, que son los que quedan.
- Si se precalcula el puntaje, los deslizadores de pesos dejan de poder mover cualquier cosa en vivo. Hay que precalcular los **componentes** (los `aporte_*` normalizados), no el puntaje final, para que el usuario siga pudiendo ajustar pesos. Detalle fácil de pasar por alto y que rompería el bloque 1. **Este aviso resultó ser el eje del bloque**: el defecto que la medición encontró era exactamente su versión en caché —los pesos estaban en la clave, así que cada deslizador recalculaba las features enteras— y el arreglo es el mismo principio, cachear por debajo de los pesos y poner `score_zones` encima.

~~**Estimación:** 1-2 sesiones, dependiendo de lo que diga la medición del paso 1.~~ **Costó una sesión** para los pasos 1 y 3, y la medición del paso 1 fue lo que la abarató: de los **dos** pasos de optimización que este plan proponía, uno se descartó (el 2, 22 ms) y el otro se aplazó (el 4, 135 ms), ninguno por valer lo que el plan suponía.

**Lo que este bloque deja atado para quien siga.** Tres cosas, por orden de probabilidad de morder:

1. **`get_all_routes_statistics` ahora tiene un índice que depende de sus columnas exactas.** Añadir una al `SELECT` sin añadirla al índice no da error: da una consulta **26 % más lenta que sin índice ninguno**, con pinta de optimizada. Afecta directamente al **bloque 5 punto 4**, que tiene que tocar esa consulta.
2. **El `try/except sqlite3.OperationalError` protege al lector, no al escritor.** ~~Sobre la base actual el índice ya existe y el `CREATE INDEX IF NOT EXISTS` es un no-op, así que aquí no hay riesgo.~~ **Esto dejó de ser cierto en el bloque 5 y es el aviso operativo más importante de este plan.** Al renombrarse el índice a `idx_ruta_par_tiempo_fuente`, `data/mobility.db` **ya no lo tiene** (comprobado: conserva `idx_ruta_par_tiempo`, el de seis columnas), así que el `CREATE` **vuelve a ejecutarse** en el próximo arranque y la base actual pasa a estar en el caso caro, no en el inofensivo. Donde sí lo hay es en una base **ya poblada que todavía no tenga el índice** (un respaldo restaurado, u otra instalación al adoptar este código): ahí el primer `init_sqlite()` paga los ~9 s del bind mount contra un `busy_timeout` de 10 s. Ese arranque, **con los recolectores parados**. Una base vacía no lo necesita: se indexa antes de tener filas.
3. **La caché de features mantiene su TTL de 60 s.** Tras una pausa larga, el primer cambio de peso reconstruye las features. No se tocó porque bajarlo o subirlo son decisiones de producto, no de rendimiento.

---

## Bloque 5 — Analítica: velocidad, tiempo, geografía, PCA y clusters

> *«buscar correlacionar velocidad, tiempo, geo»* · *«entender y explicar modelos mostrados»* · *«pensar en plots por cluster aparte del PCA»* · *«para el PCA definir qué es PC1 y PC2»* · *«más plots de analítica»*

### Lo que hay

**Esto describe el estado de antes del bloque, escrito el 21-dic.** La primera viñeta **ya no describe la app**: desde el #113 hay dos pantallas que cruzan velocidad con el mapa y con la hora. Y la segunda se quedó corta: al medirlo resultó que ese color de retraso **ya era de una sola fuente sin declararlo**, y eso es lo que arregla el PR de este bloque (ver [`ANALITICA_MOVILIDAD.md`](ANALITICA_MOVILIDAD.md) §2.4).

- **No existe ninguna pantalla que cruce velocidad o tiempo con el mapa.** Velocidad y tiempo solo entran en el clustering por corredor (`predictive_modeling_dashboard.py:546-548`), que **no tiene mapa**. Lo único geo-temporal es el color de las rutas por retraso de la última hora, que es estado actual, no correlación.
- **El PCA no se explica.** `PCA(n_components=2)` sobre cuatro variables estandarizadas (distancia media, duración media, velocidad media, % alta demora). Los ejes se rotulan «PC1» y «PC2» y nada más: **no se muestra varianza explicada ni las cargas**. Lo confirmé con una búsqueda de «varianza|explicad|explained»: sin resultados.
- **Solo hay el plano PC1-PC2.** No hay ninguna gráfica por cluster.
- **k se elige a dedo**, con un deslizador de 2 a 6 (por defecto 3). Hay método del codo, pero no silueta ni criterio automático.

### Pasos

1. ~~**Nombrar PC1 y PC2.**~~ ✅ **Hecho (#105), y la suposición de este plan era falsa.** Aquí se aventuraba que PC1 sería «corredor largo y lento contra corto y rápido» con el aviso de que **había que mirarlo, no suponerlo**. Se miró, y es lo contrario: **las cuatro cargas de PC1 son positivas y de magnitud parecida** (distancia +0,53, duración +0,52, velocidad **+0,45**, % alta demora +0,50), o sea que la velocidad sube *junto* con la distancia. PC1 no opone nada: es el **tamaño del trayecto** (88,6 % de la varianza). PC2 sí es la fluidez (velocidad +0,85 contra demora −0,49, 10,2 %). Entre las dos, **98,7 %**.
   - **Hallazgo de fondo**: que `% de alta demora` cargue +0,50 en el mismo eje que la distancia convierte esa etiqueta en **un proxy de la longitud del viaje** (86 % en los corredores de 12,5 km, **0 %** en los de 2,5 km). Es una confirmación independiente del aviso que ya había sobre el AUC casi perfecto en la pestaña de Clasificación.
2. ~~**Gráficas por cluster.**~~ ✅ **Hecho (#105):** perfil de medias estandarizadas por grupo, tamaño de cada uno, y las medias también en **unidades reales**. Con k=3 salen 3 / 5 / 4: los tres corredores de Marsaskala, cinco intermedios y cuatro cortos.
3. ~~**Silueta junto al codo.**~~ ✅ **Hecho (#105), y discrepa del k que trae la app:** la silueta es máxima en **k=2** (0,663) y el k por defecto es 3 (0,586). La pantalla **no finge que coincidan**, y hay un test con un caso donde discrepan para que nadie «arregle» el texto haciéndolos coincidir siempre. Nótese que la silueta **no es monótona**: k=5 (0,555) supera a k=4 (0,519).
4. **Velocidad / tiempo / geografía, que es un bloque nuevo.** ✅ **Cerrado en dos PR:** el **#111** entregó la decisión de fuente y lo que colgaba de ella, y el **#113** los dos mapas. La tercera viñeta **no se hace, y no por falta de tiempo: está cortada por licencia**.
   - ✅ **HECHO (#113).** Mapa de las rutas coloreadas por **velocidad media**. No sustituye al de retraso: **conviven con un selector** (decisión del usuario), y el selector es la única fuente de la ventana, el rótulo y el comportamiento de cada métrica —`retraso` mira **1 h**, `velocidad` mira **24 × 7 h**—, de modo que ninguna parte del código pregunta por el nombre de la métrica. La escala **se calcula en tiempo de ejecución** con el mínimo y el máximo de lo que se carga: fijar un umbral elegido mirando la distribución de TomTom habría versionado uno de sus cuantiles, que es justo lo que §2.3 excluye.
     - **Lo que costó de verdad, y es una lección de cartografía, no de código:** `RdYlGn` es una escala **divergente** y su punto medio (`#ffffbf`) es casi blanco. Sobre relleno de celda funciona; en una **línea fina** sobre teselas claras da **1,12:1** y la ruta desaparece. **Ninguna escala secuencial lo arregla**, porque en una escala secuencial lo que ordena los valores *es* la luminosidad: el extremo claro siempre será el invisible. La salida es un **reborde** (*casing*): una traza más ancha y oscura dibujada **debajo** de la coloreada, que es como los mapas de carreteras han resuelto esto siempre. Medido en el navegador antes y después: de **1,11-1,34:1** a **10,85-13,92:1** en las doce rutas. El mismo reborde arregla el modo de **retraso**, que sufría lo mismo sin que nadie lo hubiera medido (amarillo a 1,43:1, verde a 1,81:1).
   - ✅ **HECHO (#113).** Mapa de calor **hora × día** de velocidad, por corredor: `go.Heatmap` de **12 corredores × 168 horas** (24 h × 7 días), con el eje en **UTC** como el resto de la app y una nota de que Malta es UTC+1 en invierno y UTC+2 en verano, el lunes arriba y los huecos sin *hover*. El aviso de fuente que este plan daba se cumplió: declara `tomtom`. Y el otro aviso sigue valiendo como argumento de por qué la fuente importa —con ORS este mapa saldría **plano**, porque su velocidad apenas varía con la hora—.
     - Lo sostiene una consulta nueva, `get_route_weekday_hour_speed`, que usa el índice cubriente de siete columnas y escribe el filtro como `+data_source` por la razón del bloque 4 (si no, SQLite prefiere `idx_data_source` y vuelve a la tabla fila a fila). **Una premisa de este plan cayó aquí, y conviene anotarla:** encargué un recuento de mediciones en el *hover* «porque con pocas semanas habrá celdas con una sola medición». Al medirlo, la rejilla sale **completa**: ninguna celda vacía y ninguna con una sola medición. El recuento se quedó igualmente, pero el motivo que lo pedía era falso.
     - **Una corrección al encargo, y la hizo el subagente con razón:** pedí que el plan de ejecución **no** tuviera `TEMP B-TREE FOR GROUP BY`. Es imposible: se agrupa por expresiones `strftime`, y ningún índice de columnas las lleva ordenadas. El test fija lo que sí se puede fijar —que el índice **cubre**— y no la ausencia del árbol temporal.
   - ⬜ **Lo que el #113 deja anotado y no arregla**, por no mezclar causas en un PR de presentación. Los tres primeros son de la **geometría de las rutas**, que sigue siendo la recta entre dos puntos de `LOCATIONS` —premisa de licencia: no se guarda ninguna polilínea de TomTom—, así que no se arreglan con color:
     1. **El globo de la ruta es inalcanzable.** `Scattermap` solo responde cerca de los vértices de la traza, y en esos dos vértices está encima la capa de ubicaciones, que se lleva el *hover*. La información está en la tabla de debajo, pero el mapa promete un globo que no da.
     2. **Los pines tapan las rutas cortas del centro.** Medido en pantalla: con la capa de pines encendida, Msida-Sliema queda **17 %** visible y Msida-Gzira **39 %**; apagada, las dos van del **87 al 100 %**. Afecta justo a las rutas más cortas, que son las que menos píxeles tienen que perder.
     3. **Dos parejas de ida y vuelta comparten el trazo exacto**, así que una esconde a la otra y el color que se ve es el de la que se dibuja encima.
     4. **`get_all_routes_statistics` sigue capturando sus errores de consulta** y devolviendo vacío, que es lo contrario del criterio que la consulta nueva estrena. Cambiarlo toca a Operations, Executive y al MCDA, y por eso no entró aquí.
     5. **Dos casos de valor cero que hoy nadie distingue de un dato:** se podría pintar un 0 km/h si `average_speed_kmh` llegara con cadena vacía, y `src/tomtom_client.py` guarda **0 en vez de nulo** cuando el tiempo de viaje es 0. Ninguno de los dos se ha observado en la base; quedan escritos porque son silenciosos.
     - **Y tres defectos preexistentes que la revisión volvió a medir y este PR deliberadamente no toca**, porque no comparten causa con lo suyo: el contraste de los `caption` en tema claro (**3,89:1**), los recortes a **1024 px** y la tabla que enseña **10 de 12** filas. El reborde nuevo **no empeora** ninguno de los tres: se comprobó.
   - ~~**Correlación entre la congestión de un corredor y las características de las celdas que atraviesa.** Esto es lo más interesante del bloque y lo que conecta las dos mitades del TFM (la de movilidad y la de ubicación): ¿las zonas con más POIs son las más congestionadas? Sería el primer puente real entre ambas.~~ ❌ **CORTADO POR LICENCIA, no por método (24-dic-2026).** La congestión solo la mide TomTom, y su cláusula **20.2.3** prohíbe combinar su contenido con datos bajo licencia *copyleft* — y las celdas son **ODbL** de OpenStreetMap. El precedente es del propio proyecto: el 14-nov-2026 se retiraron las columnas de brecha de `panorama.csv` por lo mismo, en un caso **más débil** que este (allí TomTom era una variable de entrada; aquí sería la métrica). Queda tachado y no borrado para que la memoria pueda explicar por qué falta el puente. **Si se quiere reconstruir**, la vía que no choca es hacerlo con **ORS**: accesibilidad estructural × celda, que es lo que el recomendador ya hace; cambia la pregunta de «¿dónde hay atascos?» a «¿dónde se tarda más en llegar?». Detalle en [`ANALITICA_MOVILIDAD.md`](ANALITICA_MOVILIDAD.md) §2.
   - Aviso: hay que mirar la correlación con cuidado y no venderla como causa. El proyecto ya se dio ese golpe con la temperatura (el efecto de −1,00 min resultó ser confusión por la ruta; `tools/analyze_weather_effect.py`).
   - ✅ **RESUELTO (24-dic-2026): la fuente está decidida y declarada en [`ANALITICA_MOVILIDAD.md`](ANALITICA_MOVILIDAD.md) §1 — solo `tomtom`.** Al medirlo, la pregunta resultó ser otra que la que este plan preveía: **ORS no aporta señal de tráfico en absoluto**. En los 12 pares, su velocidad varía entre la mejor y la peor hora del día **0,00–0,42 km/h** y tiene **1–6 valores distintos** por par (Msida→Gzira: **un solo valor en 5.023 mediciones**), un rango que **no llega ni a solaparse** con el de TomTom, que además toma **centenares** de valores distintos (las cifras exactas de TomTom no se versionan, y tampoco razones que las reconstruyan: ver `ANALITICA_MOVILIDAD.md` §1.2 nota ² y §2.3); y `traffic_delay_min` llega vacío en sus **60.393** filas. No es un artefacto de derivar la velocidad: está en la columna cruda. Filtrar a `ors`, que es lo que este plan daba por supuesto, habría publicado **una constante llamándola tráfico**. El hecho cualitativo **ya estaba escrito** en `DATOS_Y_LICENCIAS.md:37`; lo que faltaba era la medida y la consecuencia. Lo que sigue abajo era el planteamiento previo y se deja como estaba:
   - ⚠️ ~~**Antes de analizar nada de esto hay que decidir la fuente, y es un pendiente abierto.**~~ Medido el 23-dic-2026: `route_measurements` tiene 96.561 filas, **59.985 de `data_source = 'ors'` y 36.576 de `'tomtom'`**, y las consultas no filtraban por fuente. El Bloque 2 lo resolvió **solo para el ML** (fija `'ors'`, ver §3.N del documento de diseño), y `src/location_scoring.py` llegaba a la misma tabla por `get_all_routes_statistics` **sin filtrar**. El filtro no cuesta cobertura (los 12 pares y las 7 zonas conservan dato) pero mueve los valores hasta un 17,5 %.
5. ✅ **HECHO (#112), y el texto fue el medio, no el fin. Explicar los modelos que ya se muestran.**
   - **Lo que de verdad entregó:** escribir qué significa cada gráfica obligó a comprobar lo que la pantalla afirmaba, y **siete de esas afirmaciones eran falsas**. Entran arregladas con el texto. La lección, que merece repetirse en la memoria: *explicar es un método de verificación*, no un adorno que se añade al final.
   - **Lo que destapó y no resuelve:** la contradicción de la interpolación, abajo en esta misma lista.
   - El enunciado original del paso, que se mantiene cumplido: La pantalla de Modelado Predictivo enseña ROC, importancia de variables, real contra predicho, SARIMA y el codo, sin decir qué significan. Añadir texto corto por gráfica: qué mide, cómo se lee y qué sería un mal resultado.
   - Las dos cosas que el punto 4 dejó servidas, y que el 5 usó: el **aviso del AUC casi perfecto** en Clasificación tenía ya explicación medida (el `% de alta demora` es un proxy de la longitud del viaje, paso 1), y esa pantalla **sigue mezclando fuentes** —`load_modeling_data` carga sin filtrar (`predictive_modeling_dashboard.py:84`), aunque desde el #112 **lo declara en pantalla**, derivándolo de las filas que de verdad se cargan—, aunque la matriz de diseño sí mete `data_source` como variable categórica (`:153`), así que los modelos de clasificación y regresión **saben** de qué proveedor viene cada fila; el *clustering* por corredor (`_fit_clustering`, cuya agregación no la menciona) no. **Se cita por nombre de función a propósito:** en este bloque esa referencia se rompió **tres veces** por líneas desplazadas por el propio cambio, y el número no aporta nada que el nombre no diga. Explicar un modelo incluye decir con qué datos se entrenó.

### Lo que arrastra

- Son añadidos de análisis y presentación: no tocan ninguna decisión medida.
- ~~El punto 4 tercera viñeta es **análisis nuevo**: si va a la memoria como hallazgo, necesita su protocolo y sus límites declarados, igual que los anteriores.~~ **No llegó a hacer falta: esa viñeta está cortada por licencia.** Lo que sí quedó como análisis nuevo con sus límites declarados es la caracterización de las dos fuentes, en [`ANALITICA_MOVILIDAD.md`](ANALITICA_MOVILIDAD.md) §1 y §4.
- ⬜ **Pendiente que destapó el punto 5, y es de medición, no de redacción.** Al escribir qué hace el modelo temporal apareció que `fit_sarima` **interpola hasta tres horas de cada hueco antes de ajustar** (`src/forecasting.py:81`), mientras `README.md` dice que las horas sin datos no deben rellenarse nunca — regla que el proyecto escribió tras comprobar que el `ffill` de un notebook fabricaba un tercio de la serie. La contradicción queda **declarada** en el README y el *docstring* corregido, pero la decisión de quitar la interpolación **no se toma opinando**: el ARIMA de espacio de estados admite NaN, así que es posible, y lo que falta es medir qué le pasa al pronóstico y a su validación sin ella. Hoy esas cifras publicadas (35 de 35 convergencias) dependen de la serie interpolada.
- **Lo que el punto 4 publicó es menos de lo que midió, a propósito.** Las cifras de TomTom —y cualquier expresión que permita despejarlas, que incluye razones contra una cifra de ORS publicada y medias ponderadas con sus pesos— **no se versionan**, por las cláusulas 11.4, 11.6.1 y 20.2.3 de su portal. La tabla de qué se publica y por qué está en `ANALITICA_MOVILIDAD.md` §2.3. El resto está en una nota local sin versionar, a la espera de la consulta con el asesor (aviso 3, más abajo).

**Estimación:** 2-3 sesiones. Los puntos 1-3 son una sesión corta; el 4 es el grueso. **Realidad:** los puntos 1-3 cayeron en una sesión (#105) y el punto 4 se llevó **una sesión larga entera** sin entregar sus dos mapas, porque lo que parecía un paso previo —decidir la fuente— resultó ser el bloque. Los mapas necesitaron **un PR aparte** (#113) y, dentro de él, lo que costó no fue dibujarlos: fue **mirarlos**. Pasaron la suite y el *code-review* siendo ilegibles, y lo único que podía cazarlo era medir el contraste en el navegador.

---

## Bloque 6 — Replicabilidad en otra ciudad

> *«contemplar la posibilidad de replicarse en cualquier ciudad»* · *«posibilidad de escalabilidad»* · *«ver si se puede mover a otras ciudades»*

### Lo que hay: inventario honesto de ataduras a Malta

| Dónde | Qué está atado |
|---|---|
| `src/locations.py:22-55` | 7 localidades (`:23-29`) y 12 rutas (`:35-40`, `:46-51`) con lat/lon fijas |
| `src/ml/grid.py:21-22` | Extensión de la rejilla escrita a mano (35,840-35,940 N; 14,440-14,580 E) → 45×51 = 2.295 celdas |
| ~~`src/ml/places.py:37`~~ → `src/city_config.py` | `NIVEL_LOCALIDAD = 8`, que es el nivel de los consejos locales malteses. ✅ Movido en el #116, y ahora se lee **al llamar**: antes se enlazaba al importar, de modo que un `monkeypatch` lo ignoraba en silencio mientras respetaba el idioma |
| `src/location_scoring.py:44` | `FOOD_DRINK_OSM_COVERAGE = 0.611`, **medido en una sola zona de Malta** (cerca de Marsaskala, la menos densa) y hoy **no reproducible**: el log que hace falta está en `.gitignore` y mide 0 bytes |
| `src/demographics_extraction.py:340` | `country/MLT` por defecto |
| `src/foursquare_client.py:119-216` | Categorías «ajustadas para Malta» (el comentario en `:119-121`, las reglas hasta `:216`) |
| `src/business_type_classifier.py`, `src/sectores.py` | Palabras clave y catálogo en español |
| Dashboards | Zoom fijo y textos con «Malta» |

~~**No hay ningún archivo de configuración de ciudad.**~~ ✅ **Ya lo hay: `src/city_config.py` (#116).** La frase era cierta hasta el 26-dic-2026 y se comprobó buscando `city`, `ciudad`, `CITY_`, YAML, TOML, INI, `.env` y variables de entorno. `src/config.py` sigue teniendo lo suyo: claves de API, la conexión a la base y la elección de proveedor de tráfico (`get_data_source`).

> **La versión verificada de este inventario está en [`REPLICABILIDAD.md`](REPLICABILIDAD.md)** (paso 1, ya escrito). Allí cada fila lleva archivo y línea comprobados, se añaden once ataduras que esta tabla omitía —entre ellas el clasificador de texto en español, el `CANARIO_BBOX` y los supuestos de Malta dentro de `business_profiles.py`— y se dice también **qué sí es portable**.

### El coste real, dicho sin adornos

**El código es la parte barata.** Cambiar esas constantes es del orden de un día. Lo que pesa es otra cosa:

1. **El histórico de tráfico no se puede retroactivar.** Son meses de recolección cada 15/27 minutos. Para otra ciudad hay que empezar de cero y esperar. Esto no se acelera con dinero ni con código.
2. **Hay que regenerar todo `data/ml/`**, con una pausa de 12 s entre peticiones a Overpass. Corregido: **esa pausa no la obliga Overpass**, se la autoimpone el proyecto por cortesía con un servicio público gratuito (`PAUSA_S` en `tools/download_osm_context.py:31`, `tools/download_osm_history.py:61` y `tools/build_cell_places.py:36`), y es configurable con `--pausa`.
3. **No hay ninguna evidencia de transferencia.** El sistema no se ha validado nunca fuera de Malta. `FOOD_DRINK_OSM_COVERAGE = 0.611` es el ejemplo perfecto: es una corrección medida en Malta, y en otra ciudad sería otro número desconocido.

### Pasos

1. ✅ **HECHO (PR #93): [`REPLICABILIDAD.md`](REPLICABILIDAD.md).** La sección de la memoria, con la tabla de arriba corregida, la distinción entre coste de código y coste de datos, **lo que sí es portable** y un apartado de lo que no se pudo verificar. Era el entregable que el asesor realmente necesitaba: un análisis honesto de escalabilidad vale más en un TFM que una implementación a medias.
   - El hallazgo que le da valor: `FOOD_DRINK_OSM_COVERAGE = 0.611` **no es reproducible desde el repositorio**, porque el log que necesita su medición está en `.gitignore` y mide 0 bytes. Es el ejemplo de por qué replicar no es portar: es la diferencia entre un parámetro de configuración y una constante calibrada.
2. **Extraer una configuración de ciudad** (`src/city_config.py` o un YAML): localidades, rutas, extensión de la rejilla, nivel administrativo, país de Data Commons, idioma. ~~Refactor mecánico con la suite como red.~~ — ✅ **HECHO (#116), módulo de Python**, y de mecánico tuvo poco: ver «Lo que el paso 2 resultó ser», abajo. **El idioma no se pudo configurar**: las palabras clave, los sectores y las frases de entrenamiento están en español, así que una clave `IDIOMA` que nadie lee haría creer que se puede cambiar. Solo entra el idioma de los nombres de OSM.
3. **Marcar las constantes calibradas** que *no* son configuración sino medición local, `FOOD_DRINK_OSM_COVERAGE` la primera, para que nadie las copie a otra ciudad pensando que son universales. — ✅ **HECHO (#116)**, con una distinción que el paso no preveía: hay **tres** categorías, no dos. `MEDICIÓN LOCAL` para lo que sale de mirar datos de Malta y en otra ciudad es desconocido o falso; **valores elegidos y calibrados** que tampoco son universales pero sí son parámetros (el umbral de «Alta demora», el espaciado de corredores de Foursquare, los intervalos de muestreo); y configuración de verdad. Mezclar las dos primeras habría vaciado la marca de sentido.
4. **Opcional, si queda tiempo: una prueba de humo en otra ciudad.** Elegir una con buena cobertura de OSM, generar solo la rejilla y las lentes (que no necesitan histórico de tráfico) y enseñar que el panorama se construye. **No** prometería el recomendador completo: sin histórico de tráfico no hay accesibilidad, y sin accesibilidad falta uno de los seis criterios.

### Lo que arrastra

- ~~El paso 2 toca **27 archivos de producción y 20 de prueba**~~ (medido con el AST sobre quien importa `src.locations` o `src.ml.grid`, o usa `NIVEL_LOCALIDAD` o `FOOD_DRINK_OSM_COVERAGE`; es una cota inferior). ⚠️ **Las dos estimaciones de este plan erraban, y la segunda por el lado contrario.** Lo medido al hacerlo: importan esos módulos **56** archivos, y el PR **no toca 46 de ellos**, porque `locations` y `grid` conservaron sus nombres públicos. El PR cambia **21** archivos, 10 de ellos importadores y por otros motivos que los nombres. La lección no es el número sino el criterio: contar importadores mide el **acoplamiento**, no el trabajo, y conservar la interfaz pública desacopla las dos cosas. Mereció su propio PR igualmente, pero no por amplio.
- El paso 4 es el único que consume datos externos y tiempo real.

**Estimación:** paso 1, media sesión — **se cumplió**, y fue el de mayor retorno, aunque la mitad del tiempo se fue en verificar el inventario y no en escribir. ~~Paso 2, 2 sesiones (y ahora se sabe que toca 27 archivos de producción y 20 de prueba, no 14 y 15).~~ **El paso 2 se hizo en una sesión** (#116, cinco commits, 21 archivos), y lo que costó no fue la extracción sino **sellar la rejilla y lo que ese sellado rompió**. Paso 4, incierto; depende de la ciudad.

### Lo que el paso 2 resultó ser (#116, 26-dic-2026)

**Este plan lo llamaba «refactor mecánico con la suite como red», y la parte mecánica fue la barata.** Lo que lo convirtió en otra cosa es una tensión que el plan no veía: `src/ml/grid.py` dice en su docstring que **la rejilla es FIJA a propósito**, «para que los identificadores de celda sean estables entre ejecuciones y entre máquinas». Sacar su extensión a un archivo de configuración rompe esa promesa, porque los `cell_id` pasan a depender de ese archivo y cambiarlo invalida en silencio todo lo indexado por celda.

La salida elegida fue la cara: **cada artefacto graba en su manifiesto la rejilla con que se generó, y al leerlo se compara**. Lo que esto enseña es dónde está el límite de un refactor «mecánico»: en cuanto una constante deja de serlo, todo lo que se derivó de ella necesita saber de cuál venía.

**Y el arreglo de esa garantía rompió dos cosas en cadena, cada una encontrada por una puerta distinta.** El `/code-review` destapó que la garantía **era falsa tal como estaba escrita**: `data/osm_history/` guardaba su área y no la comparaba nunca, así que con la extensión cambiada las herramientas de cierre pasaban la verificación y luego asignaban celdas de una rejilla sobre datos descargados para otra. Cerrado eso, el QA destapó que el cierre **había roto la salida que el propio mensaje de error recomienda**: descargar en otra carpeta ya no se podía reintentar si fallaba un trozo. Y cerrado eso, resultó que había desaparecido una protección sobre **datos irrecuperables**: una descarga podía pisar el histórico de Malta sin pedir `--sobrescribir`.

Los dos últimos requisitos tiran en contra —el reintento necesita **ignorar** la huella, proteger el histórico necesita **honrarla**— y aun así no hubo que elegir, porque la distinción no estaba en la huella sino en el **manifiesto de la carpeta**. Esa es la forma de la lección: cuando dos garantías parecen incompatibles, suele faltar la pieza que las distingue, no sobrar una de las dos.

---

## Bloque 7 — Web scraping de páginas de alquiler

> *«explorar la posibilidad de web scraping de páginas de alquiler»*

**El dato era valioso:** hasta el #115 el recomendador no sabía nada del **coste** del local. Una recomendación de ubicación que ignora el precio del alquiler es una recomendación incompleta, y el cliente lo va a notar. Añadir precio por m² por zona sería el séptimo criterio, y probablemente uno de los más pesados.

> ✅ **Hecho en el #115** (26-dic-2026), pasos 1 a 5, pero **no como aquí se decía**. Ver «Lo que el bloque 7 resultó ser», al final de este apartado.

**Pero hay que mirarlo con los ojos abiertos**, y este proyecto ya tiene cicatrices de esto: hubo que reescribir el historial de git por los datos de TomTom, cuyos términos prohíben almacenar y redistribuir resultados.

### Pasos

1. **Primero los términos, después el código.** Leer los términos de uso y el `robots.txt` de cada portal candidato. Si prohíben el scraping o la redistribución, se acabó: **el repositorio es público**, así que no se puede versionar lo que no se puede republicar. — ✅ **Hecho**, seis portales, y **cambió el diseño entero**. Pero el paso estaba mal planteado: ponía el `robots.txt` al mismo nivel que los términos, y no lo está.
2. **Buscar antes una fuente abierta.** Datos oficiales de vivienda de Malta, el NSO, Eurostat, o un portal con API y términos claros. Mucho más barato y sin riesgo legal. — ✅ **Hecho**, y resultó **ni barato ni sin riesgo**: la fuente oficial devuelve HTTP 403 a toda petición automatizada, así que su licencia sigue sin leerse.
3. **Si se hace scraping:** respetar `robots.txt`, limitar la frecuencia, identificarse, y versionar **solo agregados** (mediana de precio por zona), nunca los anuncios en bruto. Un agregado estadístico está en una posición legal muy distinta a una copia de la base de datos ajena. — ✅ **No se hizo scraping**, así que este paso no llegó a aplicarse. Las reglas quedan escritas en [`COSTE_DE_ALQUILER.md`](COSTE_DE_ALQUILER.md) por si algún día se hace.
4. **Declararlo en `docs/DATOS_Y_LICENCIAS.md`** con su origen y condiciones, como todo lo demás. — ✅ **Hecho**, y con un matiz que hubo que corregir: la primera redacción decía «cualquier hoja de cálculo», que **sobredeclaraba la cobertura**. Son ocho extensiones, y `.numbers`, `.fods`, `.ots` y `.xlam` **quedan fuera**.
5. **Integrarlo como séptimo criterio** del MCDA, con su peso, invertido (menos alquiler es mejor). — ✅ **Hecho**, con una salvedad que el nombre del criterio ahora dice en voz alta: no es alquiler, es **precio de venta residencial**.

### Lo que arrastra

- **Riesgo legal real**, y el precedente de TomTom en este mismo proyecto demuestra que no es teórico. ✅ **Confirmado, y por partida doble:** el riesgo no vino de los portales sino de la fuente oficial, cuya licencia **no se ha podido leer**.
- ~~Un séptimo criterio cambia los pesos de fábrica, que suman 1,00. Hay que rebalancear y decir por qué.~~ ✅ **Resuelto, aunque no rebalanceando.** Los siete `peso_defecto` suman **1,15** y es `pesos_por_defecto` quien divide por el total, de modo que el peso de fábrica de cada criterio se lee tal cual en el código y la renormalización ocurre en un solo sitio. `coste` pesa 0,15 de fábrica y **~0,13 efectivo** con los siete criterios; con menos disponibles pesa más (0,15 sin proveedores, 0,17 sin `data/ml/`).

**Estimación:** paso 1-2, media sesión de investigación, **antes de escribir una línea de código**. El resto depende por completo de lo que se encuentre.

### Lo que el bloque 7 resultó ser (#115, 26-dic-2026)

**La disyuntiva que este plan planteaba —scrapear o no scrapear— no era la disyuntiva.** El paso 1 encontró algo que el plan no contemplaba: **el dato que el recomendador necesita, alquiler comercial por localidad, no existe en ninguna fuente abierta y redistribuible.** Existe en tres formas y ninguna sirve: comercial, de alquiler y por localidad pero en informes privados con copyright y solo para dos de las siete zonas; por localidad y abierto pero **residencial, de venta y declarado experimental por quien lo publica**; alquiler real y público pero sin desglose por localidad. Así que no hubo que decidir si scrapear: hubo que decidir **con qué proxy vivir, y cómo declararlo**.

**El `robots.txt` no era la pregunta.** El paso 1 de este plan los ponía al mismo nivel que los términos de uso, y eso es un error que conviene dejar escrito: **un `robots.txt` no es una licencia**. Dice si puedes *pedir* una página, no si puedes *guardarla*, *derivarla* ni *republicarla*. Es exactamente la confusión que ya costó reescribir el historial de git por TomTom. De los seis portales examinados, uno rechaza a los clientes que no son navegadores y otro, sin declarar restricción alguna, advierte que las expresiones de ese tipo valen como **reserva de derechos del artículo 4 de la Directiva 2019/790**.

**Lo que de verdad bloqueó el bloque fue un HTTP 403.** `nso.gov.mt` lo devuelve a toda petición automatizada, así que **la licencia de la fuente elegida no se ha leído**, y el bloqueo **no se esquivó** —ni por Internet Archive ni por ninguna otra vía—. La consecuencia de diseño es todo el PR: ninguna cifra del NSO entra en el repositorio, el artefacto se genera en local y queda ignorado por nombre, y el criterio solo aparece si el archivo está.

**Queda pendiente y es tuyo:** abrir en un navegador el aviso legal del NSO (enlace «Legal» del pie de `nso.gov.mt`) y decir si exige atribución, si permite redistribuir y qué licencia nombra. Sin eso el artefacto no se puede versionar y la instalación seguirá necesitando un paso manual.

**Deudas que el #115 declara y no resuelve**, diez en total; las tres que importan: **nadie ha visto el archivo real del NSO** (los más de treinta tests son sintéticos, y la primera ejecución real hay que cotejarla a ojo); `recommend_locations` **no admite `medianas`**, así que con los pesos de la pantalla puede devolver otra ganadora —reproducido en cinco categorías sobre `develop`, de modo que **ya pasaba antes** de este cambio—; y el dato es de **toda la localidad**, no entra en las celdas de 250 m.

---

## Orden propuesto

No es el orden de la lista del asesor: es el orden que maximiza lo que se puede enseñar en la próxima reunión.

| # | Bloque | Por qué aquí |
|---|---|---|
| ~~1~~ | ~~**Aclarar el malentendido de la red neuronal** (§0.1)~~ | ✅ **Hecho.** No hay ninguna red en el recomendador; es un MCDA |
| ~~2~~ | ~~**Bloque 1: lo que falta del desglose**~~ | ✅ **Hecho** (PR #90, #91, #92) |
| ~~3~~ | ~~**Bloque 6 paso 1: sección de replicabilidad**~~ | ✅ **Hecho** (PR #93) |
| ~~4~~ | ~~**Bloque 3 entero**, pasos 1-7~~ | ✅ **Hecho** (#96, #97, #98, #99, #100, #102, #103) |
| ~~5~~ | ~~**Bloque 5 puntos 1-3: PCA y clusters explicados**~~ | ✅ **Hecho** (#105). Y con él la pantalla de Analyst entera (#106) |
| ~~6~~ | ~~**Bloque 2: árbol contra red, preregistrado**~~ | ✅ **Hecho** (#108 protocolo, #109 resultado). El árbol **no se adopta**: ningún candidato se distingue de `solo_densidad` |
| ~~7~~ | ~~**Bloque 4: precálculo**~~ | ✅ **Hecho lo que importaba** (#110, ya fusionado): pasos 1 y 3. «Después de medir» era la clave: medir tumbó **los dos** pasos de optimización que este plan proponía. Quedan los pasos 5-6, que no son optimización |
| ~~8~~ | ~~**Bloque 5 punto 4: velocidad/tiempo/geo**~~ | ✅ **Hecho lo que el bloque resultó ser** (#111, fusionado): la **decisión de fuente**, el MCDA filtrado a `ors`, el índice de siete columnas y [`ANALITICA_MOVILIDAD.md`](ANALITICA_MOVILIDAD.md). El puente entre las dos mitades **está cortado por licencia**, no por método. Sus **dos mapas** entraron después, en el #113 |
| ~~9~~ | ~~**Bloque 5 punto 5: explicar los modelos mostrados**~~ | ✅ **Hecho** (#112). Y entregó más de lo que prometía: escribir las explicaciones destapó **siete afirmaciones falsas** que la pantalla ya hacía. **Con él el bloque 5 queda cerrado salvo los dos mapas** |
| ~~10~~ | ~~**Bloque 5 punto 4: los dos mapas**~~ | ✅ **Hecho** (#113). Mapa por velocidad media y mapa de calor hora × día, los dos declarando la fuente. Lo caro no fue dibujarlos sino hacerlos legibles: la escala divergente dejaba las líneas a **1,12:1** y hizo falta un **reborde oscuro**, que de paso arregló el mapa de retraso. **Con él el bloque 5 queda cerrado entero** |
| ~~11~~ | ~~**Bloque 4 pasos 5-6: artefacto con manifiesto y el argumento contra pickle**~~ | ✅ **Hecho** (#114). **Con él el bloque 4 queda cerrado entero.** El enunciado se cumplió, pero no como aquí se decía: el patrón citado («archivo + sha256 + procedencia + fecha») **no lo comparten los tres precedentes** —el del clasificador de texto no lleva fecha—, el *side-car* de al lado no protegía nada y el artefacto acabó siendo **un solo archivo** con el hash en la cabecera, y el argumento contra *pickle* hubo que **rebajarlo**: la interpretación de la 11.6.1 es una pregunta abierta con el asesor, no un hecho |
| ~~12~~ | ~~**Bloque 7: alquiler**~~ | ✅ **Hecho** (#115, fusionado). «Empezar por los términos de uso» era el consejo correcto y por una razón que el plan no anticipaba: **el dato que hacía falta no existe en ninguna fuente abierta**. No hubo que decidir si scrapear, sino **con qué proxy vivir y cómo declararlo**. Lo que bloqueó el bloque fue un **HTTP 403** de la fuente oficial, que deja su licencia sin leer |
| ~~13~~ | ~~**Bloque 6 paso 2: configuración de ciudad**~~ | ✅ **Hecho** (#116, fusionado). «Refactor amplio» era la etiqueta equivocada: cambia 21 archivos y deja intactos 46 de los 56 que importan los módulos afectados. Lo caro fue **sellar la rejilla** y la cadena de tres arreglos que ese sellado destapó, cada uno encontrado por una puerta distinta |
| — | **Con el #116 se cierra la lista del asesor entera** | Solo queda, fuera de la lista, el **paso 4 del bloque 6**, que este plan ya marcaba como *opcional, si queda tiempo*: una prueba de humo en otra ciudad |

Un PR por bloque, como hasta ahora: rama `b#NN_Nombre` desde `develop`, `/code-review` antes de abrir, tests documentados y `docs/TESTS.md` regenerado.

---

## Tres avisos que no salen de la reunión pero bloquean el trabajo

1. **OneDrive y el repositorio. Resuelto lo urgente, queda lo de fondo** (remedido el 21-dic-2026).
   - **Resuelto:** los cuatro archivos que el PR #89 borró y OneDrive había resucitado —`src/api_extraction.py`, `src/cleaning.py`, `src/scheduler.py` y `data/raw/traffic_weather_data.csv`— **ya no están en el disco**, y con ellos se fue el riesgo de que un `git add -A` descuidado reintrodujera la clave de ORS en claro. Se borraron 51 archivos sin rastrear solo después de comprobar que el contenido de cada uno existía ya en la base de objetos de git.
   - **Quedan 17 copias de conflicto `-D3ceiver00`**, y lo preocupante es dónde: 11 son `.pyc` de `tests/__pycache__/` (basura inocua), pero **las otras 6 están dentro de `.git/`** (`config`, `index`, `FETCH_HEAD`, `ORIG_HEAD` y dos `logs/`). Git no las lee, así que no corrompen nada hoy, pero son la prueba de que **OneDrive está sincronizando el directorio `.git`**. Eso sí puede corromper el repositorio si sincroniza a medias durante una operación de git.
   - **Lo que habría que hacer, ya resuelto en el cómo (22-dic-2026).** Se midió, y **mover el repositorio entero fuera de OneDrive sería un error**: `data/` ocupa **951,9 MB** y `data/mobility.db` está en `.gitignore:27`, o sea que **no está en git**. Sacarlo de OneDrive dejaría los 95.924 registros recogidos durante meses **sin ningún respaldo**.
   - La vía correcta es sacar **solo `.git`** (35,9 MB, lo que git reescribe sin parar y OneDrive corrompe) y dejar el árbol de trabajo donde está, con `git init --separate-git-dir` —mecanismo nativo, confirmado en git 2.39.2—, que convierte `.git` en un **archivo de texto de una línea**. Destino acordado: `C:\Users\rodgu\Documents\Proyects\BD-BI_TFM.git`, comprobado que **no está redirigido a la nube** (el registro apunta al `Documents` local). Hay un guion con siete comprobaciones previas, que no toca nada sin `-Confirmar`.
   - **Lo que NO funciona, y una es destructiva:** «Elegir carpetas» de OneDrive va en dirección contraria y, según el propio soporte de Microsoft, *«de-selected folders are removed from your computer»* — aplicado a `.git`, **borra el repositorio local**. «Administrar copia de seguridad» solo lista carpetas de primer nivel. Y se reporta que OneDrive **atraviesa los enlaces simbólicos** y sincroniza el destino.
   - Asimetría que decide el reparto: `.git` se recupera clonando de GitHub; `data/mobility.db` no se recupera de ningún sitio.
   - **Nunca usar `git add -A` ni `git add .`** en este repositorio, siempre rutas explícitas.
   - **Un síntoma nuevo de la misma familia, visto el 25-dic-2026:** en el **primer** arranque tras recrear el contenedor, cuatro pantallas fallaron con `OperationalError: disk I/O error` en `src/database.py:60`, en el `PRAGMA journal_mode=WAL`. Al recargar funcionó y no volvió a ocurrir. La hipótesis, **sin verificar**, es SQLite en modo WAL sobre la carpeta de Windows montada que el *dashboard* comparte con el recolector. Queda anotado porque es intermitente y el usuario lo verá antes o después, no porque esté diagnosticado.
2. **Claves de ORS en el historial: revisado el 24-dic-2026, y este aviso estaba mal en lo esencial.** Decía que
   «la clave sigue sin rotar» y que era «lo único que no puede hacer nadie más que el usuario». Al medirlo:

   - **Eran dos claves distintas, no una.** La segunda estaba en una versión antigua de
     `notebooks/Asignatura7_Modelado_Predictivo.ipynb` y no figuraba en ningún inventario anterior. La versión que
     hay hoy en `develop` está limpia.
   - **La que correspondía a este proyecto ya está invalidada.** Comprobado contra el proveedor. Por esa parte no
     queda nada que hacer, que es justo lo contrario de lo que decía este aviso.
   - **La otra no pertenece a la cuenta de este proyecto**, sino a un tercero cuyo código se integró en mayo de 2026.
     Las claves llevan dentro un identificador de cuenta y no coinciden. **No se puede rotar desde aquí**, así que la
     vía es avisar a su titular y/o reportarla al proveedor en <https://account.heigit.org/info/contact>, que es lo
     que el equipo de openrouteservice respondió el 17-nov-2026 a una petición equivalente.
   - **Hecho el 24-dic-2026:** borradas de GitHub las cuatro ramas que quedaban además de `develop` (una de ellas
     tenía el archivo afectado en su propia punta; las otras tres ya estaban fusionadas). La punta de la primera se
     conservó en la etiqueta local `archivo/juancamilo-dashboard-clean`, por tener dos commits sin fusionar. Esto
     reduce la visibilidad pero **no saca nada del historial de GitHub**, que es lo que la solicitud a Support
     pretende purgar.

   **El detalle de la medición no se versiona, a propósito.** Qué clave sigue activa, dónde encontrarla y cuántas
   referencias la exponen está en `notas_locales/CLAVES_ORS.md`, fuera del control de versiones. Este repositorio es
   **público**: publicar aquí el mapa de una credencial ajena todavía operativa sería facilitar su uso, no
   documentarlo. Mismo criterio que con las cifras de TomTom (ver [`ANALITICA_MOVILIDAD.md`](ANALITICA_MOVILIDAD.md)
   §2.3). Las cifras de exposición que este plan daba antes —«95 referencias»— quedan retiradas por lo mismo.

   **Lo que queda, y no lo puede hacer el repositorio.** Dos cosas, las dos fuera del código y pendientes de
   decisión del usuario: **avisar al titular de la clave que sigue activa** —o reportarla al proveedor, con el
   borrador ya escrito en `notas_locales/`—, que es lo único que de verdad cierra la fuga; y **rehacer la solicitud
   a GitHub Support** nombrando **las dos** claves y sus dos archivos, porque la anterior solo hablaba de una.
   Mientras eso no ocurra, la clave ajena sigue siendo utilizable desde el historial de GitHub por mucho que aquí no
   quede ninguna rama que la muestre.
3. **TomTom: hay una consulta pendiente con el asesor, y hasta que se resuelva el bloque 5 punto 4 no tiene ningún
   hallazgo publicable** (24-dic-2026). Las cláusulas **11.4** (no almacenar ni cachear resultados), **11.6.1** (no
   crear bases derivadas) y **20.2.3** (no combinar con datos *copyleft*) del portal de TomTom afectan a tres cosas
   a la vez: cortan el puente con las celdas de OpenStreetMap, impiden versionar las cifras de variabilidad que el
   bloque midió, y ponen en duda si el propio histórico recogido puede seguir en `data/mobility.db`.

   - Las **cuatro preguntas concretas** para el asesor están escritas en `notas_locales/HALLAZGOS_TOMTOM.md` §7,
     junto con los hallazgos retirados, de modo que si la respuesta los habilita no hay que volver a medirlos.
   - **Regla que este bloque aprendió a su costa, y que conviene no olvidar:** lo que publica una cifra no es solo la
     cifra, sino **cualquier expresión de la que pueda despejarse** — una razón contra un número ya publicado, o una
     media ponderada de la que se conocen los pesos y un sumando. Las tres veces que se intentó, la redacción
     «segura» todavía la dejaba despejable. Lo que sí es seguro: desigualdades, clases de magnitud sin denominador y
     porcentajes, que son adimensionales.
   - El precedente del proyecto está en el propio historial: el **14-nov-2026** se vaciaron los valores de las
     columnas de brecha de `panorama.csv` por este mismo motivo, en un caso **más débil** que este.
