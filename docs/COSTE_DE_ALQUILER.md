# El coste del local: qué fuente hay y cuál se puede usar

> Bloque 7 del plan de la reunión, pasos 1 y 2: *«Primero los términos, después el código»* y *«Buscar antes una fuente abierta»*.
> Este documento es el resultado de esa investigación y de lo que se construyó después (pasos 3 a 5, §6): el criterio existe como **proxy declarado** y **ningún dato de la NSO está en el repositorio**.
> Fecha de la investigación: **26-dic-2026**.

> **Por qué este documento no trae cifras de las fuentes que describe.** La primera versión sí las traía —índices del NSO, medianas de alquiler, rentas de oficina por localidad— y se retiraron al comprobar que no se habían documentado sus condiciones de reutilización. La revisión del 29-dic-2026 encontró los términos públicos de reutilización del NSO: permiten reutilizar sus datos con atribución y declaración de modificaciones. Este documento conserva el análisis de la forma de las fuentes —si son comerciales o residenciales, de alquiler o de venta, por localidad o nacionales—; la ficha y las condiciones actuales del NSO están en [`DATOS_Y_LICENCIAS.md`](DATOS_Y_LICENCIAS.md).

## 1. Por qué el dato vale, y qué dato exactamente hace falta

Cuando se planteó este bloque, el recomendador no sabía nada del **coste** del local: recomendaba ubicaciones por densidad de POIs, competencia, población y accesibilidad, y callaba sobre lo único que el cliente va a mirar primero. Lo que cerraría esa falta es un séptimo criterio de alquiler, **invertido** (menos es mejor). Lo que al final se construyó es un proxy que no es un alquiler (§6).

Pero conviene decir con precisión qué hace falta, porque de ello depende todo lo demás:

| | Lo que el recomendador necesita | Por qué |
|---|---|---|
| **Uso** | **Comercial** (local, tienda, oficina) | El usuario abre un negocio, no alquila una vivienda |
| **Operación** | **Alquiler**, no precio de venta | El criterio es un coste recurrente |
| **Geografía** | Por **localidad** | Coincide exactamente con las siete zonas del proyecto |
| **Unidad** | **€/m² al año**, o una cifra comparable entre zonas | Un alquiler absoluto no se puede comparar entre locales de distinto tamaño |

**Buena noticia sobre la geografía:** las siete zonas (`src/locations.py:22`) —Msida, Gzira, Sliema, Valletta, St Julian's, Birkirkara y Marsaskala— **son localidades maltesas**, y la estadística oficial de Malta se publica por localidad. No haría falta ningún cruce espacial ni ninguna asignación aproximada para un criterio a nivel de zona. Para la rejilla de 250 m sí haría falta, y eso es otro problema (§5).

## 2. Lo que hay, por fuente

### 2.1 Oficina Nacional de Estadística (NSO Malta)

- **Commercial Property Price Index (CPPI), 2024.** Existe y es lo más cercano al uso correcto: índice de precios de propiedad **comercial** desglosado *por uso principal* (oficinas, comercio…), construido según recomendaciones de la ESRB y Eurostat. Pero es un **índice nacional**, no un desglose por localidad, y es un índice de **precio**, no de alquiler. Sirve para decir cómo evoluciona el mercado, no para distinguir Sliema de Marsaskala.
- **Relative Apartment Price Levels by Locality.** Esta sí es **por localidad** y en **€/m²**, expresada como índice con la media nacional = 100. Es la forma de dato que el proyecto querría… pero es **residencial** y es **precio de venta**, no alquiler. Y la propia NSO la marca como **experimental**: «compiled on an ad-hoc basis», «not part of the official RPPI and should be interpreted with caution». Además **suprime localidades** cuando el recuento es bajo o el orden es inestable entre años.
- **IRIS**, su base de datos en línea (`iris.nso.gov.mt`), es la vía para automatizar. No he podido comprobar si expone una API.

**Condiciones de reutilización verificadas el 29-dic-2026.** La página oficial [Access and Re-use of Data](https://nso.gov.mt/access-and-re-use-of-data/) permite reutilizar gratuitamente los datos publicados por la NSO para fines comerciales y no comerciales. Exige indicar NSO, fecha de publicación y nombre completo de la publicación; si se modifica, adapta o traduce el contenido, hay que declararlo claramente. Excluye logos, marcas y material identificado como perteneciente a terceros. La *Dissemination Policy*, §6.1.6, también permite usar, copiar y citar la información publicada si se reconoce a la NSO como fuente. **Estas condiciones no dan un nombre de licencia** (no identifican, por ejemplo, una licencia Creative Commons).

La página separada de [Terms of Use](https://nso.gov.mt/terms-of-use/) reserva los derechos y prohíbe la extracción automatizada de contenido sin consentimiento escrito previo. Las peticiones automatizadas probadas por el proyecto recibieron HTTP 403; esto se documenta como una restricción de acceso automatizado, no como una determinación sobre la reutilización de datos. La descarga manual sigue siendo el flujo del proyecto. La publicación concreta [Relative Apartment Price Levels by Locality](https://nso.gov.mt/statistical_insights/apartment-prices-per-square-metre-a-locality-perspective/) está sujeta a la atribución y declaración de modificaciones anteriores.

### 2.2 Autoridad de Vivienda (Housing Authority) y registro de arrendamientos

Malta tiene **registro obligatorio** de arrendamientos residenciales privados desde la Private Residential Leases Act, y la Housing Authority publica informes sobre él (*The Private Rental Market in Malta*, *The Annual Malta Residential Rental Study*). El registro contiene decenas de miles de contratos activos.

Es la mejor fuente de **alquiler real** del país —no precios pedidos, sino contratos firmados—, y está publicada por un organismo público. Pero es **residencial**, y los informes dan medianas **por número de dormitorios**, no por localidad. Habría que verificar si el desglose por localidad existe en el detalle de los informes.

### 2.3 Informes privados del sector

El **MDA Construction Industry and Property Market Report 2025**, de KPMG, es el único sitio donde he encontrado **exactamente** el dato que el proyecto querría: una tabla titulada *«Office size and rental rates in selected localities»*, con mediana de €/m² por localidad y comparación entre dos años. También `maltaoffices.com` publica una mediana de renta pedida de oficinas por m² y año.

Son cifras **de uso comercial, de alquiler y por localidad**: las tres condiciones. Pero salen de bases de datos **privadas** (la «KPMG Malta real estate database») en informes con copyright, así que citarlas en la memoria es una cosa y **versionarlas como dato del producto es otra muy distinta**. Y cubren **pocas localidades**: de las siete del proyecto, solo Sliema y Valletta.

### 2.4 Los portales de alquiler, que es lo que el asesor sugirió

El paso 1 del plan obliga a leer el `robots.txt` antes que nada. Hecho, el 26-dic-2026:

| Portal | Qué dice su `robots.txt` |
|---|---|
| **MaltaPark** | Solo el preámbulo de «content signals», **sin ningún valor declarado** y sin una sola directiva `User-agent` o `Disallow`. Por su propia cláusula (c), no concede ni restringe nada por esa vía. Pero afirma que cualquier restricción así expresada es **«an express reservation of rights under Article 4 of the European Union Directive 2019/790»** |
| **Frank Salt** | **HTTP 403** a una petición normal: rechaza clientes que no sean navegadores |
| **Dhalia** | No tiene `robots.txt`: la ruta devuelve la propia aplicación web |
| **Quicklets** | Permite rastrear, salvo rutas administrativas y de contacto. Publica `sitemap-listings.xml` |
| **RE/MAX Malta** | `Disallow:` vacío, es decir, todo permitido |
| **propertymarket.com.mt** | Todo permitido salvo dos rutas |

**Tres lecturas, y la tercera es la que importa:**

1. Uno de los seis, Frank Salt, **rechaza** a los clientes que no son navegadores. Otro, MaltaPark, no declara ninguna restricción en su `robots.txt`, pero advierte que las que se expresan de ese modo son reserva de derechos del artículo 4 de la directiva europea, que es la cláusula para minería de textos y datos. Eso no es un detalle técnico: es la figura jurídica pensada exactamente para esto.
2. Tres de los seis lo permiten en su `robots.txt`.
3. **Y da igual, porque un `robots.txt` no es una licencia.** Dice si puedes *pedir* una página, no si puedes *guardar*, *derivar* o *republicar* lo que hay dentro. Lo que gobierna eso son los términos de uso, y de ninguno de los seis los he leído todavía. **Este proyecto ya tiene una cicatriz exacta de confundir esas dos cosas**: hubo que reescribir el historial de git por los datos de TomTom, cuyo portal permite consultar y prohíbe almacenar.

Además, los portales publican **precios pedidos**, no contratados, y en su mayoría **residenciales**. Para un criterio de coste de local serían la peor de las fuentes y la de mayor riesgo legal.

## 3. Lo que esta investigación concluye

**El dato que el recomendador necesita —alquiler comercial por localidad— no existe en ninguna fuente abierta y redistribuible.** Existe en tres formas, y ninguna es la buena:

- **comercial + alquiler + por localidad**, pero en informes privados con copyright y solo para dos de las siete zonas;
- **por localidad + publicado y reutilizable bajo condiciones**, pero residencial, de venta y declarado experimental por quien lo publica;
- **alquiler real + público**, pero residencial y sin desglose por localidad.

De modo que el bloque 7 no se resuelve eligiendo fuente: se resuelve **eligiendo qué se está dispuesto a afirmar**. Hay tres caminos honestos y uno deshonesto.

1. **No añadir el criterio.** Dejar escrito en la memoria que el coste es la dimensión que falta, por qué falta, y qué haría falta para tenerla. Cuesta nada y no miente.
2. **Añadirlo como proxy declarado.** Usar el nivel de precio residencial por localidad del NSO como **indicador del coste relativo de la zona**, cumpliendo la atribución y declarando cualquier modificación. La pantalla debe decir que es residencial, que es de venta, que es experimental y que **no es el alquiler de un local**. Es defendible si lo que se afirma es «esta zona es cara», no «aquí el local cuesta X».
3. **Citar los informes privados en la memoria sin versionar sus cifras**, como contexto para interpretar el proxy.
4. ~~Raspar los portales y publicar medianas por zona.~~ Es el camino que el asesor sugirió y el que menos recomiendo: mezcla precios pedidos con contratados, es residencial, y además uno de los seis portales rechaza a los clientes que no son navegadores y otro advierte sobre la reserva de derechos del artículo 4 (§2.4).

**Mi recomendación es la 2 combinada con la 3.** La reutilización está permitida bajo las condiciones de atribución y declaración indicadas arriba; que el indicador sea un precio residencial experimental de venta sigue siendo la limitación metodológica principal.

## 4. Si algún día se raspa, las reglas no cambian

Quedan escritas por si el camino 4 se reabre, no porque se vaya a tomar:

- Respetar `robots.txt` y los *content signals*, identificarse y limitar la frecuencia.
- Versionar **solo agregados** (mediana por zona), nunca anuncios en bruto. Un agregado estadístico está en una posición legal muy distinta a una copia de una base ajena.
- Leer **los términos de uso**, no solo el `robots.txt`, y declararlos en [`DATOS_Y_LICENCIAS.md`](DATOS_Y_LICENCIAS.md) como todo lo demás.
- Ningún portal que haya reservado derechos bajo el artículo 4 de la directiva 2019/790.

## 5. Lo que arrastra

- **El criterio nuevo rebalancea los pesos, pero no por donde el plan suponía.** Antes de este cambio eran **seis** criterios y sus `peso_defecto` sumaban exactamente **1,0**; con el séptimo son **siete y suman 1,15** (comprobado ejecutándolo en los dos estados). El plan avisaba de que un séptimo «cambia los pesos de fábrica, que suman 1,00», y conviene precisarlo: `pesos_por_defecto` **ya divide entre el total**, así que la suma se mantiene sola y nada se rompe. Lo que hay que decidir no es aritmético sino de producto: **cuánto peso quitarle a los otros seis para dárselo al coste**, y justificarlo. Eso sí toca el bloque 1 entero.
- **La granularidad no cuadra con la rejilla.** El dato es por localidad; el recomendador trabaja además con celdas de `CELL_SIZE_M = 250.0` (`src/ml/extension.py`). Un valor por localidad asignado a todas sus celdas introduce una **discontinuidad artificial en los bordes**, y conviene decirlo en pantalla antes que descubrirlo en la defensa.
- **El dato tiene fecha y el mercado se mueve.** Cualquier cifra que se guarde necesita manifiesto con su fecha, como el resto del proyecto.
- **Riesgo legal real.** El precedente de TomTom en este mismo repositorio demuestra que no es teórico.

## 6. Lo que se construyó (pasos 3 a 5)

Se tomó el camino 2 de §3. La descarga se mantiene manual porque los términos del sitio prohíben el scraping automatizado sin consentimiento escrito. El artefacto generado permanece local por la configuración actual del proyecto, no porque los términos de reutilización prohíban redistribuir los datos. Sin él, el recomendador se comporta exactamente igual que antes.

**Cómo activarlo**, en cada máquina:

1. Descargar **a mano** desde `nso.gov.mt` el XLSX de *Relative Apartment Price Levels by Locality*. No se automatiza: el sitio rechaza las peticiones de programas.
2. `pip install -r requirements-dev.txt` (trae `openpyxl`) y `python tools/build_coste_zona.py ruta/al/archivo.xlsx`.
3. **Comprobar las siete cifras que imprime** contra el archivo: la forma de la tabla no se conocía al escribir la herramienta y se deduce.

Escribe `data/ml/coste_zona.csv` y `data/ml/coste_zona_manifest.json` (año, fuente, hoja y columna leídas, sha256 del XLSX y del CSV), ignorados por git y fuera de la imagen Docker **por nombre, en cualquier carpeta** (`--out` admite otras, aunque la pantalla solo lee `data/ml/`); el contenedor los ve por el volumen `./data`.

**La pantalla y la API no son del todo equivalentes, y conviene decir hasta dónde llega eso.** `recommend_for_category`, con las mismas `medianas` y los mismos pesos que produce la pantalla, da **los mismos puntajes y el mismo orden** —verificado comparando en `float.hex`, con artefacto y sin él—. Pero `recommend_locations` **no admite `medianas`**, así que si se le pasan los pesos de la pantalla descarta mercado, proveedores y diversidad, los renormaliza y puede devolver **otra ganadora**. Eso **no lo introduce este cambio** —`recommend_locations` nunca aceptó `medianas`— y el coste ya no es uno de los criterios que se pierden; lo que este documento no puede afirmar es que las dos entradas sean intercambiables. Lo que lo cerraría de verdad es añadir `medianas` a su firma, y es un cambio de una entrada pública que queda fuera de este bloque.

| Decisión | Por qué |
|---|---|
| Criterio `coste`, invertido, peso de fábrica **0,15** | Por debajo de población (0,30) y competencia (0,25) porque es un proxy de venta residencial. Con los demás de fábrica se renormaliza: con los siete, pesa 0,15 / 1,15 |
| Si a **una** de las siete zonas le falta valor, el criterio **no se ofrece** | Puntuarla como neutral equivale a suponer que tiene un precio medio, y eso reordena el ranking. La pantalla la nombra |
| No se rellena una localidad suprimida con un año anterior | Compararía mercados de años distintos |
| Los nombres se casan con una lista explícita (`GRAFIAS`, `src/coste_zona.py`) | Las grafías reales de la NSO **no se han podido comprobar**. Una grafía que falte no detiene la herramienta: **escribe igualmente el artefacto y sale con código 3**, dejando esa zona sin valor, con lo que el criterio no se ofrece y la pantalla la nombra. Entonces se añade la grafía a la lista y se vuelve a ejecutar |
| Se rechaza un valor de zona fuera de 10-500 | Distingue un índice de un precio en €/m². **No distingue un recuento** que caiga en ese rango: por eso hay que mirar las cifras impresas |
| El artefacto se da por **no fiable** si el sha256 no cuadra **o si su declaración no es la que el código espera** | Lo segundo evita que una declaración editada a mano se contradiga sola: el texto de pantalla es mitad manifiesto (año, fuente) y mitad fijo, así que si el manifiesto dijera «comercial» la frase llegaría a decir «es comercial, no comercial». El precio es que cambiar la declaración, en el manifiesto o en el código, **obliga a regenerar el artefacto** |
| El sha256 cubre el CSV, no el manifiesto | Quien pueda reescribir los dos a la vez no queda detectado, y de lo que el manifiesto pone en pantalla solo el año (`anio`) va sin contrastar: la fuente, la publicación, el uso, la operación, el estatus y la base tienen que coincidir con lo que el código espera. Es un límite del diseño, no un descuido: el artefacto es local y quien lo edita es su dueño |

Límites que siguen en pie: es un valor de **toda la localidad** para un punto con radio de 1.500 m, no entra en las celdas de 250 m, y sirve para decir «esta zona es cara», no «aquí el local cuesta tanto». Citar en la memoria los informes privados (camino 3) queda pendiente.
