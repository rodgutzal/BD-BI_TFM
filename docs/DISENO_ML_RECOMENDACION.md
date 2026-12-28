# Diseño: machine learning y redes neuronales para el asistente de recomendación de ubicación

**Estado:** borrador para discusión (6-nov-2026). Nada de esto está implementado todavía.
**Decisiones ya tomadas:**
- El asistente pasa a recomendar por **celdas de ~250 m** (no solo las 7 zonas).
- La ampliación de datos con Overpass se hace **primero con una prueba pequeña** (hecha, resultados en la sección 2).
- El producto es un **panorama de tres lentes por celda** (competencia, mercado consumidor y proveedores), y "lo más positivo para el usuario" significa **lo más útil y accionable**, no un puntaje inflado (confirmado el 6-nov-2026).
- Los **perfiles de negocio son ajustables por el usuario** sobre valores por defecto revisados (sección E, 7-nov-2026).
- Fase 1b autorizada con descarga a **archivos temporales** (sin tocar la base de datos): hecha y evaluada (sección 3.H, 8-nov-2026).
- En la fase 2 la **brecha de oferta se mostrará como indicador exploratorio**, claramente etiquetado como no validado y fuera del puntaje combinado (8-nov-2026).

## 1. Qué problema se quiere resolver, y qué NO se puede afirmar

Hoy (`src/location_scoring.py`) el asistente puntúa las 7 zonas con una suma ponderada (MCDA) de demanda, competencia y accesibilidad. Es explicable, pero los pesos (0,40 / 0,35 / 0,25) son una opinión, no se aprenden de nada.

**Límite de fondo:** no existe ningún dato de *resultado de negocio* (ventas, rentabilidad, cierres confirmados). Por tanto **ningún modelo de este diseño puede afirmar que una ubicación será rentable.** Lo que sí se puede aprender con los datos que hay:

| Se puede aprender | No se puede afirmar |
|---|---|
| Dónde hay **menos negocios de una categoría de los que el contexto sugeriría** (brecha de oferta) | Que abrir ahí sea rentable |
| Qué contexto (otras categorías, accesibilidad, densidad) acompaña a cada categoría | Causalidad (ver `causal_analysis`: es asociación) |
| Una señal **débil y ruidosa** de supervivencia (fase 4, exploratoria) | Una tasa de cierre real |

La redacción del TFM debe decir "brecha de oferta" y "señal exploratoria", no "mejor ubicación".

### Qué entrega el asistente: un panorama por celda, no un veredicto

Requisito añadido (6-nov-2026): el modelo no debe mirar solo la competencia directa, sino también el **mercado consumidor** y los **posibles proveedores** de cada celda, para pintar el panorama más útil al usuario final. Como no se puede dar una tasa de certeza, el producto es un **panorama de tres lentes por celda** (competencia, mercado, proveedores), con una **confianza de datos** visible.

**"Lo más positivo para el usuario" se interpreta como "lo más útil y accionable", no como "lo más optimista":**
- Se **empieza por lo favorable** (qué tiene a favor la celda) y se acompaña cada riesgo de una forma de mitigarlo (por ejemplo, "competencia alta pero mercado fuerte: conviene diferenciarse").
- **Nunca se altera un puntaje ni se oculta un riesgo para que la imagen sea mejor.** Un panorama inflado deja al usuario peor informado, y con datos de cobertura desigual sería fácil engañar sin querer. Los riesgos y la confianza de los datos se muestran siempre.

## 2. Auditoría de datos (medida el 6-nov-2026, base real en solo lectura)

| Dato | Hay | Consecuencia |
|---|---|---|
| Etiquetas de éxito | **Ninguna.** Ni ventas ni cierres; `pois_foursquare` solo tiene categoría, nombre y coordenadas (sin calificación, precio ni popularidad) | Ningún modelo supervisado de "éxito" |
| Zonas | 7, con población **estimada** (crecimiento nacional sobre bases de 2014/2019/2021) | Con 7 filas no se entrena nada a nivel de zona |
| POIs Overpass | 3.816 con coordenadas, en **560 celdas** de ~250 m (mediana 3 por celda, máx. 120) | Suficiente para modelos de conteo por celda |
| Celdas con ≥1 POI, por categoría | `business` 461, `food_drink` 246, `school` 104, `hospital` 103, `sport` 52, `leisure` 51, `mall` 19 | **Solo `business` y `food_drink` tienen datos para aprender.** Con ≥3 POIs: `school` 3 celdas, `hospital` 6, `sport` 5, `leisure` 9, `mall` 0 |
| Cercanía a las zonas | 73 % de los POIs a ≤1,5 km de un centro de zona; 12 % a >3 km de todos | La mayor parte del área ya está cubierta por las zonas actuales |
| Demanda fina | **No existe** (población solo por zona) | Señal débil; la población del modelo sería casi una constante por zona |
| Generadores de consumidores ya en `pois` | 266 oficinas (empresas, gobierno, profesionales), 127 colegios, 130 centros de salud (95 farmacias), 83 de ocio, 65 deportivos, 23 centros comerciales | Buena señal de **flujo de gente** para el lente de mercado |
| Lo que **falta** para el mercado | Hoteles y alojamiento turístico, edificios residenciales, paradas de transporte | Sin turismo ni residentes por celda el lente de mercado queda incompleto (Sliema y St Julian's son zonas turísticas) |
| Proveedores ya en `pois` (subcategorías `business`) | 82 supermercados, 41 carnicerías, 31 panaderías, 25 verdulerías, 9 pescaderías, 39 ferreterías, 33 papelerías, 5 droguerías | Sirven como **proveedores minoristas** |
| Proveedores que **faltan** | **1 solo mayorista**; sin charcutería, granjas ni distribuidores; sin zonas industriales o logísticas | El proveedor real de un restaurante o café casi no está cartografiado: el lente de proveedores medirá cercanía a comercio minorista, **no** contratos ni costes logísticos |
| Tráfico | 12 rutas entre centros de zona | Accesibilidad solo a nivel de zona, no de celda |

### Prueba de etiquetas de supervivencia (Overpass, histórico del mapa)

Una zona (Msida–Gzira–Sliema, ~4×3 km), solo `food_drink`, 4 consultas, nada guardado en la base:

| Snapshot | Locales | Siguen hoy (mismo id) | Ya no están | Cierres plausibles* | Marcados `disused:`/`was:` hoy |
|---|---|---|---|---|---|
| 1-ene-2022 | 477 | 80 % | 96 (20 %) | **76 (16 %)** | 13 |
| 1-ene-2024 | 533 | 83 % | 92 (17 %) | 74 (14 %) | 15 |
| Hoy | 724 | — | — | — | 16 |

\* Con nombre y sin otro elemento del mismo nombre a ≤60 m hoy (descarta re-mapeos y reetiquetados: 18 casos).

**Lo que dice la prueba:**
- El histórico **sí es consultable** y da candidatos a cierre reconocibles (por ejemplo, locales de cadena que ya no figuran).
- **Es ruidoso:** de los 76 cierres plausibles, **20 (26 %) aparecen hoy en Foursquare** con el mismo nombre a ≤150 m, es decir, probablemente siguen abiertos (aunque Foursquare también arrastra fichas obsoletas, y solo cubre el 15 % de los locales de OSM, así que el contraste es parcial). Quedan **56 probables** y **12 con marca explícita de cierre**.
- **El mapa creció un 52 % desde 2022** (477 → 724): casi todo es mejor cartografía, no negocios nuevos. Por eso **no se pueden interpretar los "nuevos" como aperturas**, y los negocios de 2022 son los más visibles (sesgo de supervivencia en la propia muestra).
- Extrapolando a toda el área: del orden de **100-200 eventos de cierre** (de los cuales muy pocos con marca explícita). Es poco y ruidoso: sirve para una señal **exploratoria**, no para el núcleo del asistente.

## 3. Arquitectura propuesta

```
texto libre ──► [C] clasificador de texto ──► categoría ─┐
                                                          ▼
 POIs, zonas, tráfico ──► [A] rejilla 250 m + features ──► [B] modelo de oferta esperada ──► brecha por celda ─┐
                                                                                                              ├─► puntaje explicable ──► mapa de calor
                                              [D] riesgo de cierre (exploratorio, opcional) ───────────────────┘
```

Todo el entrenamiento se hace **fuera del dashboard** (scripts en `tools/`) y, preferentemente, **en otra máquina** (sección 3.I), y el dashboard solo lee una **tabla precalculada de puntajes por celda**. Así el contenedor del dashboard (límite de 1 GiB) no carga modelos pesados ni nuevas dependencias.

### A. Rejilla y variables (`src/ml/` — nuevo)
- Rejilla fija de ~250 m (`src/ml/grid.py`; tamaño de celda, filas y columnas en `src/ml/extension.py`): **45 × 51 = 2.295 celdas, de las que 1.139 están activas** (con algún POI en la celda o en su vecindad inmediata) y **560 contienen POIs**. Todo medido en la fase 0.
  - **Actualización (21-dic-2026):** el filtro de costa (PR #98 lo calcula, PR #99 lo aplica) quita las 32 celdas activas que están del todo en el mar y deja **1.107 activas** (se conservan y se marcan las 77 que tocan tierra solo por el borde). La cifra de la fase 0 (1.139) y todo lo medido sobre ella más abajo se queda como se midió; lo que cambia es el conjunto que muestra la pantalla.
  - **Actualización (27-dic-2026):** `data/ml/` se regeneró entero con los POIs recolectados de nuevo, sobre la rejilla completa. Ahora son **1.257 activas** antes del filtro de costa y **1.224** después (33 de mar, 77 de borde), y `cell_counts.csv` tiene 1.448 filas. Las cifras de las fases (1.139 activas, 1.447 filas) siguen siendo las de cuando se midió.
- Variables por celda: conteos por categoría en la celda y en la vecindad (anillos de 1 y 2 celdas), distancia al centro de zona más cercano, población de zona suavizada con un núcleo (kernel), accesibilidad de la zona más cercana.
- **Las tres lentes** (ver la tabla de perfiles de negocio, sección E): cada celda recibe indicadores de **competencia** (directa e indirecta), de **mercado consumidor** (residentes, trabajadores, estudiantes, visitantes y turistas, medidos por los generadores de consumidores cercanos) y de **proveedores** (cercanía y diversidad de los proveedores típicos del tipo de negocio).
- **Control de fuga:** al modelar la categoría X, **X no entra en las variables** (ni en la celda ni en la vecindad). Si no, el modelo solo copiaría la etiqueta.
- *Fase 1b (requiere autorización aparte, la actual cubre solo la sonda):* edificios residenciales y paradas de transporte de OSM como señal de demanda fina. Sin esto, las "brechas" pueden caer en celdas sin gente (mar, industria).

### B. Modelo de oferta esperada (núcleo)
- **Objetivo:** número de locales de la categoría en la celda (solo `food_drink` y `business`).
- **Modelos:** (1) `HistGradientBoostingRegressor(loss="poisson")`, que ajusta el **conteo crudo**; (2) **red neuronal MLP** (`MLPRegressor`), que internamente trabaja sobre `log(1+conteo)` y **lo deshace antes de devolver**. Los dos devuelven un conteo esperado: el `log1p` **no es la salida del bloque**, es un detalle interno del MLP (ver la ficha de abajo).
- **Salida:** `brecha = esperado − observado` por celda, con incertidumbre (conjunto de modelos con semillas/bootstrap). Las otras cinco categorías **siguen con el MCDA actual**: no hay datos para aprender.
- **Puntaje final** (se mantiene explicable): suma ponderada de `brecha`, demanda y accesibilidad, con el desglose siempre visible, como ahora. Los pesos pasan a ser ajustables y a mostrarse con sensibilidad (cuánto cambia el ranking al moverlos).
- **Honestidad sobre la red neuronal:** con ~560 celdas, lo esperable es que el boosting iguale o supere al MLP. El valor para el TFM es la **comparación medida**, no una promesa de que la red gane. Regla fijada de antemano: **se publica el modelo que gane en validación; si el MLP no gana, se usa el boosting** y se documenta.
- **Dependencia:** `scikit-learn` ya está en `requirements.txt` (versión 1.9 local; incluye MLP). **No hay `torch` ni `tensorflow`** instalados; no se añaden salvo que se demuestre que la pérdida de Poisson en una red propia mejora de forma clara (decisión pendiente).

#### Ficha de modelos: lo que está implementado (23-dic-2026; el árbol añadido el 24-dic-2026)

Lo de arriba es el **diseño**. Esto es lo que hay en el código, que es lo que el asesor pidió al decir *«qué hace el modelo, entradas vs salidas»*. Todo verificado contra el repositorio en esta fecha.

**Lo primero y lo más importante: hoy ninguna pantalla consume el modelo de oferta esperada.** El artefacto publicado `data/ml/panorama.csv` se generó **sin brecha** (`data/ml/panorama_manifest.json:17`, `"con_brecha": false`), y la pantalla solo muestra la brecha si la columna `brecha_relativa` trae datos (`panorama_view.available_layers`). O sea: el boosting y el MLP existen, están validados y tienen tests, pero **viven solo en herramientas fuera de línea** (`tools/validate_location_model.py` y `tools/build_panorama.py`); **ninguna pantalla los importa** —ningún archivo de `streamlit_app/` ni `src/api.py` importa `src.ml.models` ni `src.ml.validation`—, y la única vía por la que podrían llegar sería la tabla precalculada, que está publicada sin brecha. Lo que el usuario ve en Recomendación **como puntaje por zona** es el MCDA de `src/location_scoring.py`, una fórmula escrita a mano; la pantalla enseña además el panorama por celda con las tres lentes (`recommendation_dashboard.py:1035`), que no sale de estos modelos. Esto hay que decírselo al asesor sin rodeos.

| | `boosting` | `mlp` | `arbol` |
|---|---|---|---|
| **Algoritmo** | `HistGradientBoostingRegressor` | `MLPRegressor`, 3 semillas promediadas | `DecisionTreeRegressor` |
| **Dónde** | `src/ml/models.py:98-110` (`_boosting`) | `src/ml/models.py:113-134` (`_mlp`) | `src/ml/models.py:137-171` (`_arbol` y sus dos auxiliares) |
| **Pérdida / objetivo que ajusta** | Poisson sobre el **conteo crudo** | Error cuadrático sobre **`log(1+conteo)`** | Poisson sobre el **conteo crudo** |
| **Qué devuelve `fit_predict`** | Conteo esperado | Conteo esperado (`expm1` deshace el `log1p`, `:133`) | Conteo esperado |
| **Preprocesado** | Ninguno (no lo necesita) | Imputación por mediana + estandarización (`:114-116`) | Ninguno: acepta NaN de forma nativa (§3.N v1.1, punto 1) |
| **Arquitectura / forma** | 200 iteraciones, profundidad 3, hoja ≥ 20 | Capas ocultas (32, 16), parada temprana con 15 % de validación | Hoja ≥ 20 y **profundidad elegida por CV de bloques dentro del entrenamiento** (2–6 en la medición; §3.N) |

**El árbol es un candidato de validación, no un modelo publicado.** Se añadió en el PR #108 con su protocolo preregistrado y se midió **una sola vez** (§3.N, resultado del 24-dic-2026): **no se adopta**, porque en los dos objetivos ningún candidato se distinguió de la línea base `solo_densidad`. Está en `models.CANDIDATOS`, así que `tools/build_panorama.py` lo evaluaría si alguna vez se regenerara el panorama, pero **hoy no alimenta ninguna pantalla**, igual que los otros dos.

- **Entradas (las mismas para los tres, `src/ml/features.py`):** por celda de 250 m, conteos de POIs **de cada categoría** en la celda, en el anillo 1 y en el anillo 2 —**tres columnas disjuntas y sin ponderar** (`features.py:88-90`, `grid.ring_sum`)—, más distancia al centro de zona, población suavizada y accesibilidad de la zona. Si el paquete trae el contexto de la fase 1b, se añaden `edificio`, `alojamiento`, `transporte` e `industria` con las mismas tres columnas (`validate_location_model.py:122-124`). **Los pesos 1,0 / 0,5 / 0,25 no se usan aquí**: son de las lentes del panorama (`grid.RING_WEIGHTS`, `lenses.py:30`). **Control de fuga:** al modelar la categoría X, X no entra en ninguna de las tres columnas.
- **Salida del bloque:** `brecha = esperado − observado`, y en la pantalla la **brecha relativa** `(esperado − observado) / √(esperado + 1)` (`validation.py:226`), porque la absoluta crece con la saturación de la celda.
- **Recorte:** toda predicción se recorta a **≥ 1e-3** (`models.py:215`, `MIN_ESPERADO` en `:40`), que es lo que impide un `log(0)` en la desviación de Poisson.
- **Variables todo-NaN:** si una variable no tiene ningún dato en el entrenamiento (por ejemplo la accesibilidad con una base sin rutas) **se descarta**, porque el boosting falla al discretizarla (`models.py:194-196`).
- **Líneas base contra las que se mide** (`models.py:41`): media constante, solo distancia, solo población, solo densidad. Y dos opcionales con el contexto de la fase 1b (`models.py:47`): `solo_edificios` y `boosting_poi`, este último el mismo boosting **sin** las variables de contexto, para medir si el contexto aporta algo.
- **Quién aplica la regla de decisión:** `decide()` (`validation.py:194-223`) tiene **una sola llamada literal**, `tools/validate_location_model.py:129`, pero son **dos las herramientas que aplican la regla**: esa y `tools/build_panorama.py:57-64`, que carga la anterior, ejecuta `run_target` y usa `decision["ganador"]` (`:84-87,132-133,159`). Otras partes del proyecto tienen **su propia** regla de decisión, distinta de esta: `closure_validation.decidir()` (§3.M), `text_training.decidir()` (§3.L) y `tools/validate_forecast.py:165-169`.
- **Artefacto:** no hay modelo serializado. Lo que se publica es la **tabla por celda** `data/ml/panorama.csv` con su manifiesto (sha256, procedencia, fecha). El modelo se reentrena **solo** cuando la tabla se regenera con `tools/build_panorama.py` sin `--sin-brecha` (`:126`); hay otras vías que regeneran o derivan el panorama **sin entrenar nada** (`tools/rebuild_panorama_from_counts.py`, `tools/strip_panorama_gap.py`). No serializar es deliberado: el dashboard no carga scikit-learn ni pickles (§3.I).

#### Cómo entran el mercado y los proveedores en el modelo (aprendido frente a regla)

- **Aprendido:** el modelo de oferta esperada recibe como variables los generadores de consumidores y los proveedores cercanos. Su **importancia aprendida** dice cuánto acompañan al negocio existente (por ejemplo, cuánto se agrupan los restaurantes cerca de oficinas): es un peso estimado de los datos, no una opinión.
- **Explícito:** además, los tres lentes se muestran **por separado** en el panorama, con sus indicadores crudos. Sin etiquetas de éxito, el modelo **no puede aprender cuánto vale** un buen mercado o un proveedor cercano para el negocio; por eso el puntaje combinado usa pesos visibles y ajustables, con la sensibilidad del ranking a cada peso.
- **Advertencia sobre proveedores (medida en la fase 0, ver la sección 3.F):** la hipótesis era que la cercanía a proveedores casi no variaría entre celdas por el tamaño de Malta. **Resultó falsa**: varía mucho. El problema real es otro: las tres lentes están muy correlacionadas entre sí porque miden sobre todo cuán urbana es la celda.

### C. Clasificador de texto (tipo de negocio)
- **Hoy:** 140 palabras clave con límites de palabra; si no hay coincidencia, lanza error (no adivina). Es correcto, pero rígido ante sinónimos, errores de ortografía y frases largas.
- **Candidatos:** (1) TF-IDF de n-gramas de caracteres + regresión logística (robusto a erratas, sin dependencias nuevas); (2) un MLP sobre esas mismas variables.
- **Conserva la abstención:** por debajo de un umbral de confianza no elige categoría y lo dice (comportamiento actual, que se quiere mantener).
- **Evaluación:** conjunto reservado de ~200 frases escritas a mano (sinónimos, erratas, frases largas, casos fuera de vocabulario), contra el método de palabras clave. No se entrena con las propias palabras clave para evaluar.
- **Realismo:** con 7 categorías y pocas frases, un método de n-gramas probablemente iguale a una red. Se mide y se decide con la misma regla.

### D. Riesgo de cierre (exploratorio, fase 4)
- Etiquetas por niveles de confianza: **fuerte** (marca `disused:`/`was:`), **probable** (desaparece, con nombre, sin reemplazo y sin rastro en Foursquare), **dudosa** (el resto, no se usa). *(Definición original; la sección 3.M la sustituye: la etiqueta principal ya no usa Foursquare, «fuerte» incluye más marcas de cierre y se fijan las definiciones.)*
- Clasificador (boosting) con validación espacial. Se informa con **sensibilidad al ruido**: solo fuertes vs fuertes+probables.
- **Solo entra en el asistente si su AUC en validación espacial excluye 0,5 con intervalo de confianza**; si no, queda como hallazgo del TFM. *(Regla original; la sección 3.M añade la condición de mejorar a las líneas base triviales y fija dos candidatos con IC del 97,5 %.)*

### E. Perfiles de negocio: qué cuenta como competencia, mercado y proveedor

Una tabla de conocimiento (`src/ml/business_profiles.py`) que, para cada tipo de negocio, dice qué etiquetas de OSM son cada cosa. Sin ella no se puede calcular ninguna lente. Esta información **no se deduce de los datos** (ningún dato dice si un supermercado compite con una panadería): es conocimiento de negocio. Por eso la tabla es un **perfil por defecto** que el usuario puede ajustar (ver más abajo), y no una verdad fija. Ejemplo de los valores por defecto (borrador, **a revisar**):

| Tipo | Competencia directa | Competencia indirecta (sustitutos) | Generadores de mercado | Proveedores típicos |
|---|---|---|---|---|
| Restaurante / café (`food_drink`) | otros `food_drink` | supermercados con comida preparada, panaderías | oficinas, colegios, hoteles, ocio, residentes | mayoristas, carnicerías, pescaderías, verdulerías, panaderías, bebidas |
| Panadería / pastelería | panaderías, pastelerías | supermercados | residentes, oficinas, colegios | mayoristas, alimentación |
| Farmacia (`hospital`) | farmacias | droguerías, supermercados | centros de salud, residentes, oficinas | distribuidores sanitarios (casi sin datos) |
| Gimnasio (`sport`) | gimnasios y centros deportivos | — | oficinas, residentes, colegios | proveedores de equipamiento (casi sin datos) |
| Comercio (`business`, por subcategoría) | misma subcategoría | subcategorías afines | residentes, oficinas, ocio, turismo | mayoristas del sector |
| Peluquería / estética (`belleza`, fase 3) | otros `belleza` (156 POIs) | masajes, tatuajes (28) | residentes, oficinas, turismo | cosmética y perfumería (29), mayoristas (4) |
| Taller mecánico (`taller`, fase 3) | otros `taller` (63 POIs) | concesionarios, tiendas de motos (56) | residentes, oficinas | recambios (8), mayoristas (4) |
| Alojamiento (`alojamiento`, fase 2) | otros `alojamiento` (198 POIs) | — (nada cartografiado que lo sustituya) | turistas (61 atractivos), oficinas | lavandería (13), mayoristas (4) |

Lo que ya hay **no basta** para todos los tipos: donde los proveedores casi no están cartografiados (mayoristas, distribuidores sanitarios) el lente se marca como "sin datos suficientes" y no se inventa.

**Los dos perfiles de la fase 3, y lo que hay que leer con cuidado en ellos.** Las peluquerías y los talleres ya se recolectaban dentro de `business`, el cajón de `shop`/`office`, así que hasta ahora su competencia era «cualquier comercio»: 1.944 POIs en vez de 156 y 63. Tener categoría propia es lo que hace que la lente de competencia signifique algo para ellos. Tres avisos:

- **La lente de proveedores de los dos descansa en muy pocos POIs:** 33 para belleza (cosmética 29 + mayoristas 4) y **12 para taller** (recambios 8 + mayoristas 4), en toda la rejilla. La columna `datos_proveedores` dice que la lente *se puede calcular*, no que sea informativa, y para estos dos perfiles conviene leerla como orientativa. Se creó `recambios` precisamente para no reusar `mayoristas`, que con 4 POIs no decía nada.

> **Sobre la cifra de mayoristas, que este documento daba de tres formas distintas.** El selector
> `mayoristas` captura **dos** subtipos de OSM, `shop=wholesale` y `shop=trade`, y hoy hay **4 POIs en
> total, los 4 dentro de la rejilla**: 1 `wholesale` (Frozone Limited) y 3 `trade`. Las cifras menores que
> aparecen más arriba no son erratas, son recuentos **parciales**: la fase 0 (§1) y la fase 1b (§3.H)
> contaron solo `wholesale`, y de ahí «un único mayorista»; la fase 3 contó solo `trade`, y de ahí el 3.
> Medido sobre la tabla `pois` con el mismo selector que usa la lente.
- **El reparto respeta «un POI, una lente»:** la tienda de recambios y la de cosmética son **proveedor**, no competencia; el concesionario y la tienda de motos sí compiten, porque casi siempre hacen mantenimiento. Por eso «autopartes» y «pinturas» se quedaron como palabras de `business` y no de `taller`.
- **`business` cambia, y a propósito:** esos 219 POIs dejan de ser su competencia **directa** (1.944 → 1.725) y pasan a **indirecta** (23 → 242). Siguen siendo comercio que compite por el mismo escaparate y el mismo alquiler, pero no por el mismo oficio. Es el único perfil anterior cuyas lentes se mueven; los otros seis salen idénticos y `tools/resplit_panorama_categories.py` aborta si no lo hacen.

**El perfil de la fase 2, y las dos cosas raras que tiene.** El alojamiento turístico (198 POIs cuando se definió; 201 desde la regeneración del 27-dic-2026: 131 hoteles, 30 casas de huéspedes, 21 apartamentos, 18 hostales y 1 camping) ya estaba en los datos desde la fase 1b, pero solo como **contexto**: servía para alimentar el segmento de mercado «turistas» de los demás perfiles y no se podía pedir como negocio. Ahora es categoría de pleno derecho. Dos cosas que hay que saber:

- **Es la única categoría que está a la vez en `CATEGORY_TAGS` y en `CONTEXTO`,** y no es un descuido. En `CATEGORY_TAGS` porque solo así el recolector la guarda en la tabla `pois`, que es de donde `location_scoring.zone_competition` saca la competencia por zona. En `CONTEXTO` porque esa tupla decide además **qué categorías no definen una celda activa** y cuáles no cuentan para la confianza: sacarla de ahí movería las 1.139 celdas activas y la confianza de todos los perfiles —el panorama entero— por añadir una categoría. El riesgo que esa dualidad crea es contar el mismo hotel dos veces, porque el panorama suma POIs y contexto; lo resuelve `osm_context.combinar_sin_duplicar`, que descarta del contexto las categorías que los POIs **ya traen**. Decide por lo que hay realmente en `pois`, no por lo que declare `CATEGORY_TAGS`, para que entre la declaración y la primera pasada del recolector los 198 alojamientos no desaparezcan en silencio.
- **Sus propios hoteles no se cuentan dos veces dentro del perfil.** `turistas` incluye el alojamiento para los demás perfiles, pero `compute_lenses` calcula mercado y proveedores con `exclude=competidores`, así que para este perfil el segmento se queda solo con los 61 atractivos (museos, galerías, teatros, casinos, zoo y parques), que es justo la señal que interesa. Contraste medido: `turistas` vale 61 POIs en el perfil de alojamiento y 259 en el de restauración.

**Recolección del 19-nov-2026: 188 alojamientos en la tabla `pois`, y por qué no son 198.** La categoría quedó declarada el 18-nov, pero la competencia **por zona** (`location_scoring.zone_competition`) lee de la tabla `pois`, no de los conteos por celda, así que devolvía 0 en las siete zonas hasta que el recolector hiciera una pasada. Se intentó ese mismo día y los tres espejos de Overpass fallaron (502 por capacidad en overpass-api.de, timeout de lectura en kumi, timeout de conexión en openstreetmap.ru); se repitió el 19-nov y entró.

| Fuente | Fecha | Alojamientos | Desglose |
|---|---|---|---|
| Contexto de OSM (fase 1b) → `cell_counts.csv` | 09-nov-2026 | **198** | 129 hotel, 29 guest_house, 21 apartment, 18 hostel, 1 camp_site |
| Recolector de POIs → tabla `pois` | 19-nov-2026 | **188** | 127 hotel, 22 guest_house, 21 apartment, 17 hostel, 1 camp_site |

Las dos cifras son correctas y describen cosas distintas: **198 es lo que hay en el panorama publicado** (sus lentes se calculan sobre `cell_counts.csv`, que se congeló con el contexto del 09-nov) y **188 es lo que OpenStreetMap tiene hoy**. La diferencia de 10 es deriva real del mapa en diez días, no un error de ninguna de las dos: con la misma consulta de ocho valores de `tourism`, lo que cambió fue el mapa. Las lentes del panorama siguen siendo las de 198 y no se regeneran por esto; la competencia por zona usa las 188 de hoy, y ahora da `[29, 80, 70, 50, 90, 4, 4]` en las siete zonas.

**Actualización (27-dic-2026):** lo anterior describe el panorama que había hasta esa fecha. `data/ml/` se regeneró entero y sus conteos traen ahora **201** alojamientos (131 hotel, 30 guest_house, 21 apartment, 18 hostel, 1 camp_site).

Esa diferencia es también el recordatorio de que **una cifra de OSM lleva fecha**: cualquier número de este diseño vale para el día en que se midió, y por eso los artefactos publicados llevan manifiesto con fecha y hash.

De paso, esa misma pasada **reetiquetó 218 POIs** que el contenedor del recolector —cuya imagen es anterior a las categorías nuevas— había devuelto a `business`: es el mecanismo de `RouteDatabase._reclasificar_pois`. Mientras la imagen no se reconstruya, el contenedor seguirá deshaciéndolo en cada ciclo.

**La «logística» de la fase 2 no existe como categoría, y eso es un resultado.** Se planteó junto al alojamiento y al medir lo que hay en OpenStreetMap no se sostiene: en toda la rejilla hay **8 POIs** que podrían ser logística (1 `logistics`, 1 `storage_rental`, 1 `wholesale`, 3 `trade`, 2 `truck`; datos del 27-dic-2026, eran 7 cuando se planteó). Una lente de competencia sobre ocho elementos no informa de nada, y declararla sería exactamente el tipo de afirmación que este diseño evita.

Lo que sí hay en cantidad son **edificios**: 466 industriales y 13 naves (27-dic-2026). Eso no es competencia, ni mercado, ni proveedores, así que **no se convierte en una cuarta lente**: se expone como un dato de la celda —`naves_vecindad`, con su percentil—, igual que `pois_vecindad`, y responde a otra pregunta, «¿hay nave por aquí?», no a «¿cuánta competencia tengo?». Se calcula en la capa de vista (`panorama_view.attach_naves`) a propósito, para no cambiar el esquema de `panorama.csv` ni relajar el guardia de fidelidad de la herramienta que lo reconstruye. Cubría 308 de las 1.139 celdas activas cuando se midió (338 de las 1.224 desde la regeneración del 27-dic-2026), con un máximo de 152 alrededor de Msida.

Para analizar la logística de verdad harían falta los almacenes y centros de distribución como actividad (no como edificio), el acceso a puerto y a carretera principal, y el coste del suelo industrial. Nada de eso está en estos datos.

**Por qué el panorama se DERIVA y no se regenera.** El `cell_counts.csv` publicado lleva dentro el contexto de OSM (`edificio|*`, `alojamiento|*`, `transporte|*`, `industria|*`), que es lo que alimenta la lente de mercado «residentes», y ese contexto **no está versionado**: lo descarga `tools/download_osm_context.py`. Regenerar el panorama desde la base de datos lo perdería y movería las lentes de mercado de las siete categorías anteriores sin que nadie lo pidiera. Partiendo del CSV publicado y verificado por hash, los conteos por celda son exactamente los mismos y solo cambia la etiqueta con la que están agrupados: `business|hairdresser` pasa a `belleza|hairdresser`, y así con las cinco columnas. Es la misma disciplina que `tools/strip_panorama_gap.py` (ver §3.K).

#### Perfiles ajustables por el usuario

Los valores por defecto no se imponen: el usuario conoce su negocio mejor que el sistema (una pizzería artesanal no compite igual que un local de comida rápida; sabe si vende a turistas, a oficinistas o al barrio; sabe qué proveedores usaría). Pero **tampoco se deja la definición en blanco**: la mayoría de usuarios no sabe qué es una etiqueta de OSM, y sin valores por defecto razonables un perfil mal definido produciría un panorama engañoso que se atribuiría al modelo.

**Controles, en lenguaje de negocio (no en etiquetas técnicas):**

| Pregunta al usuario | Control | Por defecto |
|---|---|---|
| ¿A quién le vendes? | casillas: residentes, oficinistas, estudiantes, turistas, vida nocturna | las del perfil del tipo de negocio |
| ¿Qué consideras competencia? | lista de tipos de negocio con opción de quitar o añadir | competencia directa e indirecta del perfil |
| ¿Qué proveedores te importan? | casillas con los tipos de proveedor | los habituales del perfil |
| (opcional) modo avanzado | edición de las etiquetas de OSM de cada grupo | — |

**Reglas que se mantienen:**
1. El panorama **indica qué perfil se usó** (por defecto o modificado y cómo), porque los resultados dependen de esas elecciones.
2. Un perfil **no puede dejar una lente sin ningún elemento**: se avisa y se vuelve al valor por defecto de esa lente.
3. **Lo que el usuario cambia solo afecta a las lentes explícitas.** Son conteos sobre una tabla precalculada de celda × subcategoría de OSM, y recalcularlos al momento es barato. En cambio **el modelo de brecha de oferta aprendido (sección B) no se reentrena** con cada cambio: sigue usando las categorías estándar, y la pantalla lo dice. Mezclar ambas cosas sin avisar haría creer que el modelo aprendido entiende la definición personal de competencia.
4. Los **valores por defecto se revisan** una vez (los revisa quien decida el autor: él mismo, su tutor o alguien con experiencia en el sector) y quedan documentados como criterio del autor si no hay revisión externa.
5. La comparabilidad entre recomendaciones se conserva porque siempre existe el perfil por defecto como punto de referencia.

### F. Resultados de la fase 0 (medidos con `tools/measure_lens_variance.py`, base real en solo lectura)

Sobre las 1.139 celdas activas y los perfiles por defecto:

| Perfil | Competencia: CV | Mercado: CV | Proveedores: CV | Spearman competencia~mercado | Celdas con mercado alto y competencia baja* |
|---|---|---|---|---|---|
| Restaurante, café o bar | 1,91 | 1,26 | 1,23 | **+0,71** | **9 %** |
| Comercio u oficina | 1,14 | 1,28 | sin datos | +0,74 | 9 % |
| Farmacia, clínica | 1,11 | 1,26 | sin datos | +0,69 | 11 % |
| Gimnasio | 1,37 | 1,26 | 2,15 | +0,56 | 9 % |
| Ocio y cultura | 2,33 | turistas sin datos | sin datos | +0,30 | 0 % |
| Centro comercial | 1,94 | 1,63 | 4,37 | +0,43 | 0 % |

\* Si las lentes fueran independientes saldría ~25 %. CV = coeficiente de variación (desviación / media); por encima de 1 la lente varía mucho entre celdas.

**Lo que dicen los números:**
1. **Las lentes sí varían** (CV > 1 casi siempre): la hipótesis de que los proveedores no discriminarían era falsa.
2. **Pero están muy correlacionadas** (competencia~mercado entre +0,56 y +0,74 en los perfiles con datos). Las tres miden sobre todo *densidad urbana*: donde hay más de todo, hay más competencia, más mercado y más proveedores. Por eso solo un ~9 % de las celdas combina mercado alto con competencia baja, en vez del 25 % esperable.
3. **Consecuencia de diseño:** una suma ponderada de las lentes en bruto (como el MCDA actual) quedaría dominada por la densidad y premiaría o castigaría a las mismas celdas por casi cualquier combinación de pesos. El puntaje debe usar indicadores **relativos a la densidad** (la brecha de oferta de la sección B, que es justamente el residuo tras controlar por contexto, y razones como mercado/competencia), y la sensibilidad a los pesos debe mostrar si el ranking cambia de verdad.
4. **Lo que no se puede medir hoy** (queda marcado como "sin datos" en cada lente, no como cero): residentes (necesita la fase 1b), turistas (hoteles, fase 1b), distribuidores sanitarios y mayoristas (1 solo en la base).

**Dos defectos del propio diseño que la medición destapó y que ya están corregidos:**
- **Doble conteo:** un mismo POI contaba como competencia y a la vez como mercado o proveedor (un museo, competencia directa de un negocio de ocio, contaba también como "generador de turistas"). Con esa definición el cuadrante favorable salía al 0 % en ocio. Regla fijada: **un POI cuenta en una sola lente, con prioridad competencia > mercado > proveedores** (`src/ml/lenses.py`).
- **Perfiles mal definidos:** la competencia directa del comercio genérico era *todo* `business`, lo que incluía las oficinas (que son mercado) y las tiendas proveedoras; y el gimnasio tenía sustitutos con etiquetas que no existen en los datos (100 % ceros). Corregidos en los valores por defecto, que siguen siendo criterio del autor a revisar.

### G. Resultados de la fase 1 (medidos con `tools/validate_location_model.py`, base real en solo lectura)

Validación cruzada espacial: 10 repeticiones, bloques de 4×4 celdas (~1 km), 1.139 celdas activas. Desviación de Poisson media por celda (menos es mejor):

| Modelo | food_drink | business |
|---|---|---|
| **boosting** (Poisson) | **1,513** ± 0,061 | **2,586** ± 0,097 |
| solo densidad urbana (mejor línea base) | 1,695 ± 0,046 | 2,804 ± 0,043 |
| red MLP | 2,441 ± 0,507 | 6,424 ± 2,846 |
| solo distancia al centro | 3,442 | 4,987 |
| solo población | 4,497 | 5,640 |
| media constante | 4,625 | 5,594 |

| Candidato frente a la mejor línea base (densidad) | Diferencia por celda (IC 95 %, bootstrap de bloques) | Veredicto |
|---|---|---|
| boosting, food_drink | −0,182 [−0,566, +0,178] | **indistinguible** |
| boosting, business | −0,218 [−0,514, +0,121] | **indistinguible** |
| MLP, food_drink | +0,747 [+0,119, +1,652] | peor |
| MLP, business | +3,619 [+0,278, +10,137] | peor |

**Decisión según la regla de la sección 4: ningún candidato mejora a la mejor línea base con claridad, así que NO se publica puntaje de ML; se queda el MCDA.** Es un resultado válido y consistente con lo anunciado: las tres lentes y las variables miden sobre todo densidad urbana (sección F), y con ~1.100 celdas (unos 80 bloques independientes) el contexto adicional no se distingue del ruido.

**Matices que hay que contar en el TFM:**
- El boosting es **mejor en estimación puntual** (~11 % menos de desviación que la densidad en `food_drink`, ~8 % en `business`; mejor Spearman y precisión@50: 0,58 frente a 0,50 en `food_drink`) pero el intervalo toca el 0. No se puede descartar una mejora pequeña; tampoco afirmarla. Con las variables de la fase 1b (edificios, hoteles, paradas) podría cambiar: es la siguiente palanca.
- **La red MLP rinde peor y es muy inestable** (desviación estándar entre repeticiones de 0,5 y 2,8). Parte es una limitación conocida: scikit-learn no ofrece pérdida de Poisson en la red y se entrena sobre log(1 + conteo), lo que infraestima los conteos grandes. En Spearman y precisión@50 se acerca al boosting (0,50 y 0,56 frente a 0,55 y 0,58), o sea, ordena razonablemente pero está mal calibrada en escala de conteo. Una red con pérdida de Poisson (requiere `torch`, decisión 2) es la prueba justa que falta.
- **Contraste independiente con Foursquare** (AUC de la oferta esperada fuera de muestra para las celdas con locales en Foursquare): `food_drink` boosting 0,883, MLP 0,860, densidad 0,851, distancia 0,838, población 0,575; `business` 0,809, 0,793, 0,772, 0,768, 0,403. Mismo orden que la desviación, con ventajas pequeñas. Entre las 50 celdas de mayor brecha, el 12 % (`food_drink`) y el 0 % (`business`) tiene más locales en Foursquare que en OSM, frente a un 10 % y un 1 % de referencia: **no hay señal de que la brecha sea un artefacto de falta de mapeo**.
- **La brecha absoluta favorece a los centros saturados.** La mayor de `food_drink` es la celda `r36c17` (St Julian's): 18 locales observados frente a ~62 esperados, +44, en la zona más densa de restauración. Por eso se calcula también la **brecha relativa** (en desviaciones típicas), y en la fase 2 el panorama debe usar la relativa. Las celdas de mayor brecha están más cerca de los centros (mediana 559 m frente a 1.974 m en el conjunto), como era de esperar.
- Sin edificios ni población por celda no se puede comprobar que las celdas de mayor brecha tengan gente (fase 1b).

**Corrección de mi propio procedimiento durante la fase 1:** la primera versión de `decide()` promediaba las predicciones de todas las repeticiones y después calculaba la desviación. Con eso el boosting de `business` salía como «mejora» ([−0,655, −0,098]), pero el veredicto cambiaba con el número de repeticiones: promediar convierte a cada candidato en un conjunto de modelos y favorece a los de alta varianza frente a las líneas base. Ahora la desviación se calcula **en cada repetición por separado** y luego se promedia (un modelo honesto cada vez); el veredicto es el mismo con 4, 10 y 20 repeticiones. Hay un test de regresión.

**Dos errores de robustez que los datos reales o los tests destaparon:** una variable toda en NaN (por ejemplo, la accesibilidad si la base no tiene datos de rutas) rompía el boosting al discretizarla; ahora se descartan esas columnas.

### H. Resultados de la fase 1b (contexto de OpenStreetMap, 8-nov-2026)

**Qué se descargó** (7 consultas a Overpass con pausas de 12 s, ~3 MB, a archivos fuera de la base; la base no cambió):

| Tema | Elementos | Observaciones |
|---|---|---|
| Edificios | 15.608 | **78 % son `building=yes`** (genéricos); solo el 11 % está marcado como residencial; el 16 % tiene número de plantas. Hay edificios en 1.419 celdas (los POIs activaban 1.139) |
| Alojamiento | 198 | 129 hoteles, 29 casas de huéspedes, 21 apartamentos, 18 hostales; solo 7 con habitaciones o camas, así que solo se pueden **contar**. Esta es la foto del **09-nov-2026**, la que llevan dentro los conteos del panorama publicado; el recolector de POIs trajo **188** el 19-nov (ver §E) y las dos son correctas: la diferencia es deriva del mapa. Desde la regeneración del 27-dic-2026 el panorama publicado lleva **201** |
| Transporte | 1.156 | 1.134 paradas de autobús, 18 de ferry, 3 estaciones y 1 andén (las 427 `stop_position` se descartan: duplican las paradas) |
| Industria / mayoristas | 149 | 145 áreas industriales y **un único mayorista** (el mismo de antes) |

**Límites que hay que declarar:** al ser casi todo `building=yes`, no se distingue vivienda de comercio; «residentes» se aproxima con los edificios que no son claramente no residenciales (excluye industriales, escuelas, iglesias, garajes, cobertizos...), y el número de edificios mide superficie construida, no población. **La lente de proveedores no mejora**: sigue sin mayoristas.

**Efecto en las lentes.** «Residentes» y «turistas» (alojamiento) pasan de «sin datos» a tener valores en todas las celdas activas. Correlación de Spearman entre la competencia directa de `food_drink` y cada segmento de mercado: residentes **+0,52**, oficinistas +0,59, estudiantes +0,51, turistas +0,69, vida nocturna +0,20. El cuadrante «residentes altos y competencia baja» contiene el **17 %** de las celdas (frente a ~25 % si fueran independientes), así que los residentes se parecen menos a la competencia que el resto de segmentos, pero **el hallazgo de la fase 0 se mantiene**: el índice de mercado combinado sigue correlacionado con la competencia (+0,73) y solo ~10 % de las celdas combinan mercado alto y competencia baja.

**Corrección durante la fase:** `mercado_total` sumaba conteos en bruto y, con ~90 edificios por celda frente a ~1 colegio, era casi solo «cuántos edificios hay» (aparentaba un cuadrante favorable del 16 %, que era un artefacto de escala). Ahora es un **índice 0-1**: la media de los segmentos con datos, cada uno escalado por su máximo en la rejilla.

**Efecto en los modelos** (misma validación espacial, mismas 1.139 celdas; desviación de Poisson por celda, menos es mejor):

| Modelo | food_drink | business |
|---|---|---|
| boosting **con** contexto | **1,486** | **2,458** |
| boosting solo con POIs (fase 1) | 1,513 | 2,586 |
| solo densidad de POIs (mejor línea base) | 1,695 | 2,804 |
| red MLP con contexto | 2,027 (±0,31) | 5,141 (±2,06) |
| solo edificios (línea base nueva) | 3,816 | 4,535 |

| Comparación | food_drink | business |
|---|---|---|
| boosting con contexto − mejor línea base | −0,209 [−0,568, +0,104] **indistinguible** | −0,346 [−0,664, +0,015] **indistinguible** |
| **¿aporta el contexto?** (boosting con − sin contexto) | −0,027 [−0,188, +0,112] **indistinguible** | −0,128 [−0,269, +0,027] **indistinguible** |
| MLP con contexto − mejor línea base | +0,332 [−0,171, +0,985] indistinguible | +2,337 [−0,261, +7,323] indistinguible |

**Decisión según la regla de la sección 4: sigue sin publicarse puntaje de ML** (en ninguno de los dos objetivos). El contexto mejora la estimación puntual (~2 % en `food_drink`, ~5 % en `business`) pero ningún intervalo queda por debajo de 0; en `business`, la comparación con la línea base queda en el límite (+0,015). Contraste con Foursquare (AUC): `food_drink` boosting con contexto 0,890 (sin contexto 0,883; densidad 0,851); `business` 0,816 (0,809; 0,772). Entre las 50 celdas de mayor brecha no hay señal de falta de mapeo (10 % frente a 10 % de referencia en `food_drink`; 0 % frente a 1 % en `business`).

**Lectura para el TFM:** con ~1.100 celdas (unos 80 bloques independientes) y estas variables, la información del contexto urbano más allá de la densidad de POIs **no se puede separar del ruido**. La densidad de comercios ya recoge casi todo lo que los edificios, el alojamiento y el transporte aportan. Es un resultado negativo bien medido, no una limitación del código.

### I. Entrenar en otra máquina (fase 1c, 9-nov-2026)

El entrenamiento no corre donde está el stack. Hasta la fase 1b las herramientas abrían `data/mobility.db` (~412 MB, casi todo mediciones de rutas con su polilínea) y leían el contexto de OSM de un directorio temporal. Ninguna de las dos cosas viaja bien, así que la fase 1c define las entradas y salidas del entrenamiento:

- **Paquete de entrada** (`tools/export_ml_inputs.py` → `data/ml_inputs.sqlite`, `src/ml/inputs_bundle.py`). Un archivo SQLite sin dependencias nuevas, con las **mismas tablas y columnas que ya lee `data_access`**, así que `--db paquete.sqlite` funciona en `validate_location_model.py` y `measure_lens_variance.py` sin más cambios. Lleva los POIs de Overpass y de Foursquare, la población por zona, el tiempo de viaje medio por par de zonas (ya agregado) y el contexto de OSM normalizado. Medido con la base real: **0,3 MB sin contexto y 1,0 MB con él, frente a 412 MB**.
- **Manifiesto y verificación.** Cada paquete guarda fecha, commit, versiones de Python, pandas, numpy, scikit-learn y scipy, y filas y sha256 por tabla. `python tools/export_ml_inputs.py --verify paquete.sqlite` lo comprueba en la máquina de entrenamiento, sin la base; `validate_location_model.py` lo comprueba solo antes de entrenar y se detiene si no coincide.
- **Mismos resultados.** Con la base real, `measure_lens_variance.py` da una salida idéntica desde la base y desde el paquete, y `validate_location_model.py` también (mismas métricas con el contexto desde el directorio y desde el paquete). La base no se modifica.
- **Entorno** (`requirements-ml.txt`). Versiones exactas de pandas, numpy, scikit-learn y scipy. `requirements.txt` fija scikit-learn en la misma versión (1.9.0) y scipy en 1.17.1 (la última con wheels para Python 3.11 de Docker y CI; la máquina de entrenamiento usa 1.18.0 con Python 3.13).
- **Salida: tablas, no modelos serializados.** Lo que vuelve de la máquina de entrenamiento es una tabla precalculada (la de panoramas, en la fase 2) con su procedencia (`inputs_bundle.provenance`: hash del paquete, commit y versiones). No se mueven `.pkl`, que dependerían de la versión de scikit-learn del dashboard.

**Flujo:** `export_ml_inputs.py` (aquí) → copiar el archivo → `--verify` y entrenar (allí) → traer la tabla de resultados → versionarla (aquí).

**Fuera de alcance de esta fase:** `--jobs` en la validación (hoy tarda 1-2 minutos y es secuencial); y dónde lee el dashboard el contexto de OSM, que se decide con la tabla de panoramas en la fase 2.

### J. Panorama por celda (fase 2a, 9-nov-2026)

`tools/build_panorama.py` (en la máquina de entrenamiento, con el paquete de la sección I) calcula el panorama de las 1.139 celdas activas para los siete perfiles por defecto y escribe en `data/ml/`:

| Archivo | Contenido |
|---|---|
| `panorama.csv` | 7.973 filas (perfil × celda): ubicación, zona más cercana, las tres lentes con sus indicadores, percentiles, confianza y, solo para `food_drink` y `business`, la brecha exploratoria (**retirada del archivo publicado el 14-nov-2026**: dependía de la población de Data Commons y de un tiempo de viaje con mediciones de TomTom, y no estaba validada; ver `docs/DATOS_Y_LICENCIAS.md`) |
| `cell_counts.csv` | 1.447 celdas × (categoría\|subcategoría): la base para recalcular las lentes con el perfil que ajuste el usuario, sin la base de datos |
| `panorama_manifest.json` | procedencia (hash de la entrada, commit, versiones), parámetros, decisión de la validación y sha256 de los dos CSV |

**Criterios del puntaje por zona (ampliados).** `src/location_scoring.py` ya no tiene tres dimensiones fijas sino un registro de criterios (`CRITERIOS`): población del censo, evitar competencia y accesibilidad, de la base; y mercado por segmento, proveedores y diversidad de proveedores, que son las lentes del panorama por celda agregadas por zona con la **mediana** (no la suma: las zonas tienen muy distinto número de celdas). Las tres últimas usan el **perfil por defecto** de la categoría, porque el puntaje se calcula antes de que el usuario toque los controles del panorama; atarlos crearía un círculo (el perfil cambiaría el puntaje, el puntaje elige la zona, la zona filtra el panorama). La pantalla lo dice. Un criterio sin datos se deja fuera y el resto se reparte su peso, en vez de puntuarlo con 0,5 para todas, que sería inventarse un dato. «Población (censo)» y «mercado por segmento (proxy OSM)» se mantienen **separados** a propósito: miden cosas distintas desde fuentes distintas y no son dos pruebas independientes de lo mismo. La preferencia de ciudad es un **filtro**, no un peso: se puntúan siempre las 7 zonas y después se quitan filas, así el puntaje de cada una sigue midiendo su posición entre todas.

Aparte, `tools/build_cell_places.py` escribe `cell_places.csv` (+ su manifiesto) con **dónde está cada celda en palabras**: la calle con nombre más cercana (≤ 150 m) y la localidad (consejo local, `admin_level=8`), de dos consultas a Overpass. La zona de referencia no bastaba —es una de las 7 zonas, a veces a casi 6 km— y la localidad sola tampoco: dentro del radio de 1.500 m de una zona casi todas las celdas caen en el mismo pueblo, así que la columna repetía «Birkirkara» fila tras fila. La calle es lo que distingue una celda de su vecina. Si el archivo falta o no coincide con su manifiesto, la pantalla vuelve a rotular con la zona de referencia.

`src/ml/panorama.py` solo usa numpy, pandas y scipy (la rejilla ya lo usaba): **no importa scikit-learn**, así que el dashboard puede importarlo. Con `--sin-brecha` solo se calculan las lentes, en segundos; con la brecha, ~1 minuto por objetivo.

**Qué dice cada columna y qué no:**
- **Lentes y percentiles.** Indicadores explícitos (conteos); el percentil ordena las celdas de 0 a 1 y deja `NaN` donde no hay datos (sin datos no es una posición baja). No hay puntaje combinado.
- **Confianza** (`confianza` 0-1 y `confianza_nivel` alta/media/baja): media de las tres lentes de min(apoyo / 5, 1), con 0 para una lente sin datos. Medido sobre el panorama regenerado el 27-dic-2026 (1.224 celdas visibles): en nueve de las diez categorías entre el 73,4 % y el 74,8 % de las celdas salen con confianza alta, el resto media y **ninguna baja**. `alojamiento` es la excepción y por mucho: 19,9 % alta, 54,9 % media y **25,2 % baja**. La diferencia está en la lente de mercado: en las otras nueve categorías `apoyo_mercado` tiene mediana 53-56 y ninguna celda a cero, mientras que en `alojamiento` la mediana es 1 y 515 de las 1.224 celdas se quedan sin ningún apoyo de mercado. Como `opportunity_mask` excluye la confianza baja, esa cuarta parte de las celdas no puede llevar ★ en ningún caso. **No es una probabilidad.** La competencia se apoya en los POIs de cualquier categoría de la vecindad (`pois_vecindad`) y no en el número de competidores: «cero competidores» es una observación creíble donde hay mucho mapeado, y con el número de competidores las celdas sin competencia saldrían siempre con confianza baja, justo las que interesan.
- **Brecha exploratoria** (`esperado`, `brecha_relativa`, `brecha_p10`, `brecha_p90`, `modelo_brecha`, `brecha_validada`). Es la brecha relativa de la sección G, fuera de muestra y con el boosting. **`brecha_validada` es False** porque ningún candidato superó con claridad a la densidad de POIs (diferencias −0,209 y −0,346, ambas indistinguibles de 0, idénticas a las de la fase 1b). El manifiesto lo declara. Viaja en columnas propias y no entra en ninguna otra. Con el boosting, ~3 % de las celdas de `food_drink` y ~7 % de las de `business` tienen brecha relativa mayor que 1. **Los percentiles 10-90 no son un intervalo de confianza:** miden solo cuánto cambia la brecha según cómo se reparten los bloques entre entrenamiento y prueba (anchura mediana 0,08 y 0,22), y subestiman la incertidumbre real del modelo.

**Error encontrado y corregido durante la fase:** `cell_counts.csv` incluía solo las celdas activas, pero estas se definen con POIs de Overpass y el contexto de OSM (edificios, alojamiento) de celdas inactivas vecinas también suma en las lentes de las activas. Recalcular desde esa tabla daba otros números (2,4 % de las celdas con distinto `mercado_residentes`). Ahora incluye toda celda con algún conteo (1.447 en lugar de 1.139) y un test comprueba que las lentes recalculadas son idénticas a las del panorama.

**Reproducibilidad:** con la misma entrada y semilla, `panorama.csv` salía con el mismo hash (comprobado dos veces, incluida la brecha). El archivo publicado se regeneró entero el 27-dic-2026 con `tools/build_panorama.py --sin-brecha`; su manifiesto declara el hash de la entrada y el de cada CSV. Entre el 14-nov y esa fecha fue una derivación del original, sin las columnas de brecha (`tools/strip_panorama_gap.py`; ver `docs/DATOS_Y_LICENCIAS.md`). La comprobación del mismo hash es de la fase 2a y no se ha repetido sobre esta generación.

### K. Interfaz del panorama (fase 2b, 9-nov-2026)

El panorama aparece en **Recomendación**, debajo del resultado por zona (`streamlit_app/dashboards/panorama_section.py`; la lógica sin Streamlit está en `src/ml/panorama_view.py` y no importa scikit-learn). Lee `data/ml/` y se niega a mostrarlo si algún CSV no coincide con el hash del manifiesto.

- **Tres lentes por separado, sin puntaje combinado.** El mapa colorea una capa a la vez (competencia directa, mercado, proveedores, diversidad de proveedores); la ficha de la celda elegida muestra las tres con sus indicadores, la confianza y su significado.
- **Controles de perfil** (sección E): a quién vendes, competencia directa, competencia indirecta y proveedores, partiendo del perfil por defecto. Cada cambio recalcula las lentes desde `cell_counts.csv`, sin la base. La pantalla **siempre indica el perfil usado** y avisa cuando se aparta del por defecto: lente que no puede quedar vacía, más de la mitad de la competencia por defecto quitada («el panorama será más optimista de lo que los datos respaldan») y elementos elegidos como directa e indirecta a la vez (cuentan solo como directa). Se puede **añadir** competencia con cualquier categoría y subcategoría de OSM, salvo las del contexto (edificios, transporte...).
- **La brecha es una capa aparte, etiquetada «EXPLORATORIA, no validada».** Aparece solo en `food_drink` y `business`, con la advertencia de que la validación no mostró que supere a la densidad de comercios y de que su intervalo no es de confianza. **No se recalcula con el perfil** (decisión de la sección E): la pantalla lo dice cuando el perfil es personalizado.
- **Lista de celdas ★:** mercado en el 25 % superior, confianza no baja y competencia directa baja: ningún competidor o percentil en el 25 % inferior. Es un **filtro**, no un puntaje; se muestra cuántas celdas lo cumplen.
  - **«Sin competidor» cuenta aparte (27-dic-2026):** los empates reciben el percentil medio, así que con más de la mitad de las celdas a cero ninguna podía cumplir «≤ 0,25». Pasaba en `leisure`, `mall` y `taller` desde antes, y en `alojamiento` al regenerar los datos.
  - **Donde no discrimina no se marca:** si el filtro señalaría más de un tercio de las celdas de mercado alto y confianza no baja (`UMBRAL_NO_DISCRIMINA`), la pantalla lo avisa y no pone ★. Con el perfil por defecto son `mall` (150 de 307) y `taller` (201 de 307); `leisure` (53) y `alojamiento` (70 de 304) sí la llevan. El umbral es una decisión del autor, no sale de ninguna validación.
- **Los resultados sobreviven a tocar un control.** Antes, cualquier cambio volvía a ejecutar la página con el botón «Buscar» en falso y los resultados desaparecían (también pasaba con los pesos). Ahora se recuerda el texto buscado hasta que se pulsa el botón otra vez; el texto vacío borra la búsqueda anterior. Los controles del panorama tienen una clave por categoría, para que los ajustes de un negocio no pasen al siguiente.

**Límites que la pantalla no resuelve:** el perfil por defecto es un borrador del autor y los pesos de «qué es competencia» siguen siendo conocimiento de negocio, no un resultado de los datos; los residentes se aproximan con edificios no claramente no residenciales (~78 % de los edificios de Malta son `building=yes`); y la brecha, aun etiquetada, puede leerse como una recomendación. Las otras cinco categorías no tienen brecha y siguen con el panorama explícito.

### L. Clasificador de texto (fase 3, 9-nov-2026)

**Resultado de la primera evaluación: el clasificador entrenado NO se adopta; se queda el método de palabras clave** (la repetición con otro conjunto, en la sección 3.L2, sí lo adoptó; pero **§3.L3 lo revirtió y el estado final es que NO se adopta**: la aplicación usa hoy solo palabras clave). Es un resultado negativo según la regla fijada antes de ver los datos, y con una causa concreta que se explica abajo.

**Qué se construyó** (`src/ml/text_classifier.py`, `src/ml/text_training.py`, `tools/evaluate_text_classifier.py`, datos en `data/text/`):
- TF-IDF de n-gramas de caracteres (2 a 5, por palabra) + regresión logística, con una clase `ninguna` (frases que no describen un negocio) y un umbral de confianza: si gana `ninguna` o no se llega al umbral, no se elige categoría, como hace el método actual.
- **Inferencia de solo numpy**, sin scikit-learn: el modelo se exporta a JSON (vocabulario, idf, coeficientes) en lugar de un `.pkl`, para no depender de la versión de scikit-learn del dashboard. Un test comprueba que las probabilidades coinciden con las de scikit-learn (error < 1e-9) en todas las frases del proyecto.
- Segundo candidato: una red MLP de scikit-learn sobre los mismos TF-IDF (3 semillas).
- **Datos escritos a mano por el autor:** 347 frases de entrenamiento y un conjunto de evaluación reservado de **200** (39 directas, 53 sinónimos, 34 erratas, 34 frases largas y 40 fuera de alcance). Ninguna frase de evaluación se usa para entrenar ni para elegir el umbral (sale de una validación cruzada sobre el entrenamiento; un test lo comprueba barajando las etiquetas de evaluación).

**Regla de decisión (fijada de antemano):** el híbrido —palabras clave primero y, solo si se abstienen, el clasificador— se adopta si (a) su exactitud supera a la de las palabras clave con el intervalo por bootstrap pareado por encima de 0 y (b) su tasa de respuestas equivocadas no pasa de la de las palabras clave más 2 puntos.

| Sistema | Exactitud | Respuestas equivocadas | Sin respuesta |
|---|---|---|---|
| palabras clave | 45,0 % | **3,0 %** | 52,0 % |
| logística | 69,0 % | 11,5 % | 19,5 % |
| red MLP | 72,5 % | 14,0 % | 13,5 % |
| **híbrido (palabras + logística)** | **73,0 %** | 10,0 % | 17,0 % |

| Tipo (n) | palabras clave | logística | híbrido |
|---|---|---|---|
| directa (39) | 92 % / 8 % | 85 % / 13 % | 92 % / 8 % |
| errata (34) | 21 % / 0 % | 79 % / 6 % | 82 % / 3 % |
| larga (34) | 24 % / 6 % | 26 % / 21 % | 41 % / 18 % |
| sinónimo (53) | 0 % / 0 % | 57 % / 15 % | 57 % / 15 % |
| fuera de alcance (40) | 98 % / 2 % | 98 % / 2 % | 95 % / 5 % |

(exactitud / respuestas equivocadas.) La exactitud del híbrido mejora en **+28,0 puntos** [IC 95 %: +22,0, +34,5] → cumple (a). Pero sus respuestas equivocadas son el 10,0 % frente al 3,0 % de las palabras clave (tolerancia +2 puntos) → **no cumple (b)**. La red no se distingue de la logística (−3,5 [−8,0, +1,0]), y es peor en respuestas equivocadas.

**Lectura honesta:**
- El clasificador gana donde las palabras clave no llegan —erratas (21 % → 82 %) y sinónimos (0 % → 57 %)—, pero **contesta mal más a menudo cuando contesta**: confunde cines con museos, carnicerías con restaurantes, o responde a «reservar una mesa para el sábado». Las palabras clave, cuando responden, casi siempre aciertan, y por eso cuestan menos en respuestas equivocadas.
- **La causa del fallo de (b) es un defecto de mi protocolo, no solo de los datos:** el umbral se eligió maximizando la exactitud fuera de muestra, lo que trata igual una respuesta equivocada que una pregunta sin respuesta. Salió el mínimo de la rejilla (0,30), el más atrevido. La regla (b), en cambio, penaliza justo las respuestas equivocadas. Los dos criterios no son coherentes.
- **Sensibilidad al umbral (solo descriptiva):** con un umbral de 0,50 o más, el mismo híbrido sí cumpliría la regla (4,0 % de respuestas equivocadas con 0,50). Pero elegir ahora el umbral mirando esa tabla sería ajustar a la evaluación. **No cambia la decisión:** cualquier cambio de protocolo exige una evaluación nueva.

**Límites que condicionan todo el resultado:**
1. **Las frases las escribió el mismo autor** (entrenamiento y evaluación), no son consultas reales de usuarios. La exactitud es optimista.
2. **La composición del conjunto la fijó el autor:** 121 de 200 frases son sinónimos, erratas o frases largas, pensadas para que las palabras clave fallen. Por eso la exactitud global de las palabras clave (45 %) no dice cómo irá con consultas reales; lo comparable es el desglose por tipo.
3. **Etiquetas discutibles:** una carnicería o un «mall con cine» admiten más de una lectura. No hay una verdad única.
4. 200 frases dan intervalos anchos, y las erratas y sinónimos de entrenamiento y evaluación comparten estilo.

**Qué haría falta para adoptarlo:** (i) un criterio de umbral coherente con la regla, fijado antes —p. ej. el umbral más bajo cuyas respuestas equivocadas fuera de muestra no superen las de las palabras clave más la tolerancia—; (ii) un conjunto de evaluación nuevo, idealmente con consultas reales o escritas por otras personas. Con eso, la herramienta ya está lista: `python tools/evaluate_text_classifier.py` (`--exportar data/ml` guarda el modelo y su manifiesto; `--sin-mlp` omite la red).

### L2. Repetición de la fase 3: protocolo fijado antes de generar los datos (12-nov-2026)

Este apartado se escribe y se sube al repositorio **antes** de generar el segundo conjunto de evaluación; el historial de git lo prueba. Corrige los dos defectos que dejó la sección L.

**Qué cambia respecto a la primera evaluación**
1. **El umbral de confianza se elige con un criterio coherente con la regla (b):** el más bajo cuyo híbrido no comete, fuera de muestra sobre el entrenamiento, más respuestas equivocadas que las palabras clave más 2 puntos (`elegir_umbral`). Antes se elegía el de mayor exactitud, que trata igual una respuesta equivocada que una pregunta sin respuesta.
2. **Conjunto de evaluación nuevo, escrito por otro autor.** Las frases de evaluación de la sección L (200) quedan **consumidas** y no vuelven a usarse para decidir. El conjunto nuevo lo escribe **Codex** (un modelo de OpenAI), sin ver las 347 frases de entrenamiento ni las 200 de la primera evaluación: solo recibe las siete categorías con su definición, los cinco tipos de frase y las cuotas de abajo. No se le envía ningún dato del proyecto.

**Lo que NO cambia:** las 347 frases de entrenamiento, el vectorizador, la regresión logística, la red MLP, las palabras clave, la rejilla de umbrales y la regla de decisión: (a) la exactitud del híbrido supera a la de las palabras clave con el IC por bootstrap pareado por encima de 0 y (b) sus respuestas equivocadas no pasan de las de las palabras clave más 2 puntos. **Después de ver los resultados no se cambia nada de lo anterior**; si se encuentra un error, se documenta y se repite la evaluación completa declarando que hubo una repetición.

**Composición fijada de antemano (200 frases):**

| Tipo | Frases | Qué es |
|---|---|---|
| directa | 40 | nombra el negocio, sin rodeos |
| sinónimo | 40 | lo describe con otras palabras o con un término poco habitual |
| errata | 30 | con faltas de ortografía o letras cambiadas |
| larga | 50 | una frase con contexto, como la escribiría una persona al explicar su idea |
| fuera de alcance | 40 | no describe un negocio (otro tema, ruido, algo vago o sin sentido) |

Las 160 frases que sí describen un negocio se reparten así por categoría: `food_drink` 30, `business` 30, `hospital` 20, `school` 20, `sport` 20, `leisure` 20, `mall` 20 (las 40 fuera de alcance son la clase `ninguna`). Se pide además variedad de redacción (varios registros, español de distintos países, localidades de Malta cuando encaje) y que las frases parezcan consultas reales, no ejemplos escolares.

**Etiquetado doble y ciego.** Una segunda sesión de Codex recibe solo las frases, **barajadas y sin etiqueta ni tipo**, más las definiciones de categoría (las mismas que el generador, salvo una cláusula añadida a `ninguna`: «o que solo menciona un negocio sin pedir abrirlo»; ver el límite 7), y las etiqueta. Las frases en las que su etiqueta **no coincide** con la del autor se consideran ambiguas: se **excluyen de la evaluación principal** y se evalúan aparte, informando cuántas son y cómo salen los sistemas en ellas. Esto ataca el límite 3 de la sección L (etiquetas discutibles) a costa de favorecer las frases claras, y se declara así. La regla de decisión se aplica al conjunto principal; el resultado sobre las 200 completas se informa también.

**Control de calidad de los datos (mecánico, definido ya):** se descartan las frases vacías, las repetidas y las que coinciden (sin distinguir mayúsculas) con una de entrenamiento; se informa cuántas se descartaron. Si tras descartar quedan menos de las cuotas, se piden las que faltan a Codex con las mismas instrucciones, sin ver los resultados de ningún sistema.

**Límites que siguen valiendo:** las frases las escribe un modelo de lenguaje, no usuarios reales (otro tipo de sesgo: puede ser más correcto y más variado que un usuario real, y su estilo no es el del entrenamiento escrito a mano); la composición la fijamos nosotros; 200 frases dan intervalos anchos; y el etiquetador ciego es también un modelo, así que su acuerdo con el autor mide consistencia, no verdad.

**Resultado (12-nov-2026): con la regla fijada de antemano, el híbrido SE ADOPTA.** Se ejecutó una sola vez por configuración preregistrada (principal y completa), sin cambiar nada después de verlas. El etiquetado ciego coincidió con el del autor en **192 de 200 frases (96 %)**; esas 192 son el conjunto principal y las otras 8 se evalúan aparte.

| Sistema (192 frases) | Exactitud | Respuestas equivocadas | Sin respuesta |
|---|---|---|---|
| palabras clave | 66,7 % | 5,7 % | 27,6 % |
| logística | 58,3 % | 2,6 % | 39,1 % |
| red MLP | 61,5 % | 1,0 % | 37,5 % |
| **híbrido (palabras + logística)** | **76,0 %** | 6,2 % | 17,7 % |

- **(a) Exactitud:** el híbrido mejora a las palabras clave en **+9,4 puntos [IC 95 %: +5,2, +13,5]**: el intervalo queda por encima de 0 → cumple.
- **(b) Respuestas equivocadas:** 6,2 % frente a 5,7 % (+0,5 puntos; tolerancia +2) → cumple.
- **Umbral elegido solo con el entrenamiento:** 0,50 para la logística (0,75 para la red). Con el criterio antiguo habría salido 0,30; ya no.
- **Conjunto completo (200 frases):** +9,0 [+5,0, +13,0] y 7,0 % frente a 6,5 %; misma decisión.
- La red no se distingue de la logística (−3,1 [−8,3, +2,1]); se queda la logística, que es la exportable a JSON.

| Tipo (n) | palabras clave | logística | híbrido |
|---|---|---|---|
| directa (36) | 81 % / 3 % | 72 % / 0 % | 92 % / 3 % |
| errata (29) | 69 % / 0 % | 55 % / 0 % | 79 % / 0 % |
| larga (48) | 69 % / 2 % | 42 % / 4 % | 81 % / 4 % |
| sinónimo (39) | 36 % / 3 % | 33 % / 0 % | 49 % / 3 % |
| fuera de alcance (40) | 80 % / 20 % | 92 % / 8 % | 80 % / 20 % |

(exactitud / respuestas equivocadas.)

**Lectura honesta**
- **Dónde ayuda:** gana entre 10 y 13 puntos en los cuatro tipos que sí describen un negocio. Sin embargo, **los sinónimos siguen en solo el 49 %**: la mitad de las frases con otras palabras se queda sin respuesta o se responde mal.
- **Dónde no ayuda:** en las frases fuera de alcance el híbrido se equivoca el **20 %**, igual que las palabras clave, porque hereda su fallo: de las 8 que contesta mal, 5 solo *mencionan* un negocio («mi tía trabaja en una farmacia», «El gimnasio de mi barrio cierra demasiado temprano», «mi primo va a una escuela de inglés», «ayer cené en un restaurante», «Mi hermano tiene una cita en el dentista mañana») y 3 contienen una palabra suelta de negocio sin pedir abrir nada («¿Qué barrios de Malta son más seguros para vivir?» → `business`, «¿Cómo preparo un buen café con leche en casa?» → `food_drink`, «la dirección de la oficina de correos» → `business`). La logística sola solo se equivoca el 8 % ahí. Es un defecto real del híbrido tal como está definido (las palabras clave van primero) y **no se ha corregido**, porque cambiarlo exigiría una evaluación nueva.
- **Las 8 ambiguas:** varias parecen errores del etiquetador más que ambigüedad real (y una causa plausible de al menos cuatro es una asimetría del protocolo, ver el límite 7) («Cine en St Julian's», «Farmacia de guardia en Sliema», «Veterinaria en Marsaskala» y «Busco una panadería artesanal» etiquetadas como `ninguna`). La regla las excluye igualmente, y excluirlas apenas cambia el resultado (completo: +9,0 frente a +9,4). En esas 8 las palabras clave y el híbrido dan la misma respuesta (siete responden y una se abstiene): coincide con la etiqueta del autor en 5 y con la del etiquetador en 2.
- **Sensibilidad al umbral (solo descriptiva):** el híbrido cumple la regla en todos los umbrales mostrados de 0,40 a 0,80 (la tabla avanza de 0,10 en 0,10); falla a 0,30 (13 % de respuestas equivocadas) y a 0,90 (ya no mejora a las palabras clave con claridad). El 0,50 elegido no está en el borde.
- **Las cifras absolutas no son comparables con la sección L:** otro conjunto, otra composición y otras frases. Las palabras clave suben del 45 % al 66,7 % sobre todo porque aciertan mucho más dentro de cada tipo (sinónimos 0 % → 36 %, erratas 21 % → 69 %, frases largas 24 % → 69 %): las frases de este conjunto usan más a menudo palabras que el método ya conoce. No se debe leer como una mejora de las palabras clave.

**Remedición del 16-nov-2026: el vocabulario de palabras clave pasó de 140 a 394 términos únicos.**

Las cifras de arriba son las del 12-nov-2026 y **se conservan tal cual**: documentan la evaluación preregistrada, que se ejecutó una sola vez y no se puede repetir sin dejar de ser preregistrada. Lo que sigue es una **medición nueva** sobre el mismo conjunto y el mismo protocolo (192 frases, `--solo-coincidentes`), después de ampliar el vocabulario y de arreglar un fallo: el límite de palabra cortaba antes de la `-s`, así que **ningún plural se reconocía** («varias farmacias» no se entendía).

| Sistema (192 frases) | Exactitud | Respuestas equivocadas | Sin respuesta |
|---|---|---|---|
| palabras clave | 66,7 % → **81,2 %** | 5,7 % → **8,9 %** | 27,6 % → **9,9 %** |
| **híbrido** | 76,0 % → **84,9 %** | 6,2 % → **9,4 %** | 17,7 % → **5,7 %** |

- **La decisión no cambia:** el híbrido sigue mejorando a las palabras clave, ahora **+3,6 puntos [IC 95 %: +1,0, +6,8]** (antes +9,4), y sus respuestas equivocadas siguen dentro de la tolerancia (9,4 % frente a 8,9 %). Se adopta igual.
- **El margen del híbrido se estrecha,** y era de esperar: las palabras clave suben 14,5 puntos, así que queda menos hueco donde el modelo aporte. El híbrido no es ahora «mejor», es **menos necesario**.
- **Lo que se gana:** las abstenciones caen de 17,7 % a 5,7 %. El sistema responde a casi todo lo que se le pregunta.
- **Lo que se paga:** las respuestas equivocadas suben de 6,2 % a 9,4 %. **Responder más implica equivocarse más**, y en las frases fuera de alcance el híbrido empeora (20 % → 22 %), porque más vocabulario significa más maneras de que una palabra suelta dispare una categoría.
- **Umbral:** la validación cruzada del entrenamiento ahora elige **0,45** (antes 0,50). El umbral depende del híbrido, y el híbrido incluye las palabras clave: cambiarlas lo mueve. El modelo se reexportó para que la aplicación siga siendo exactamente el sistema evaluado.
- **Por tipo de frase** (exactitud / equivocadas del híbrido): directa 97 %/3 %, errata 83 %/7 %, larga 88 %/6 %, sinónimo 79 %/8 %, fuera de alcance 78 %/22 %. **Los sinónimos pasan del 49 % al 79 %**, que es justo lo que el vocabulario corto penalizaba.
- **Qué decide la categoría cuando la frase nombra varios negocios, y qué decide la posición.** La categoría la elige el **orden del registro** de `BUSINESS_TYPE_RULES`, con `business` al final como categoría residual; la **posición** que se devuelve aparte es la del acierto más temprano de cualquier categoría, y solo sirve para desempatar con el catálogo de actividades no analizables. Se probó decidir también la categoría por posición y se descartó con datos: «una oficina de farmacia» dejaba de ser `hospital` y, sobre las mismas 192 frases, la exactitud bajaba al 84,9 % con las equivocadas subiendo al 9,9 %. Lo señalaron el QA de Codex (la posición) y un code-review (la categoría), en ese orden.
- **Una palabra que se retiró por ser más de obra que de salud:** «rehabilitación». El sentido médico ya lo cubren «fisioterapia», «fisioterapeuta» y «terapia», mientras «rehabilitación de fachadas» o «empresa de rehabilitación de edificios» quedaban clasificadas como sanidad. Retirarla **cuesta una respuesta correcta de las 192** (pasa a abstención: 5,2 % → 5,7 %) y por eso la exactitud baja del 85,4 % al 84,9 %. Se acepta el coste porque el conjunto de evaluación no contiene ninguna frase de construcción, así que **no puede medir el error que esa palabra provocaba**: lo que se ve en la tabla es solo el lado malo del cambio.
**Fase 3 (18-nov-2026): dos categorías nuevas, `belleza` y `taller`, y lo que le cuesta a esta tabla.**

Las peluquerías/estética (`shop=hairdresser|beauty`) y los talleres (`shop=car_repair|truck_repair|tyres`) ya se recolectaban dentro de `business`, el cajón de `shop`/`office`, así que su competencia era «cualquier comercio». Ahora tienen categoría y perfil propios. Vocabulario: 394 → **407 términos únicos**.

| Sistema (192 frases) | Exactitud | Respuestas equivocadas | Sin respuesta |
|---|---|---|---|
| palabras clave | 81,2 % → **79,7 %** | 8,9 % → **10,4 %** | 9,9 % → **9,9 %** |
| **híbrido** | 84,9 % → **83,3 %** | 9,4 % → **10,9 %** | 5,7 % → **5,7 %** |

- **La decisión no cambia:** +3,6 puntos [IC 95 %: +1,0, +6,8], exactamente el mismo margen. El híbrido se adopta igual. **(Estado final, leer §3.L3: con un tercer conjunto y las nueve clases el híbrido NO se adoptó, y la aplicación se quedó con las palabras clave. Esta línea es el resultado de §3.L2, no el estado de hoy.)**
- **La bajada de 1,6 puntos son TRES frases, y dos de ellas no son un error.** El conjunto de evaluación está **congelado** con las ocho clases anteriores (las siete de entonces más `ninguna`), así que no puede expresar `belleza`. En «¿En qué barrio tendría sentido una barbería de toda la vida?» y «¿Hay demanda para una peluquería en Msida?» el sistema responde `belleza`, que es la respuesta **correcta**, y se le cuenta como fallo porque la etiqueta solo podía decir `business`. No se reetiqueta: los datos preregistrados no se tocan, y la penalización se acepta tal cual porque el sesgo va **en contra** del cambio, no a favor.
- **La tercera sí es un error real y conocido:** «Peluquería canina en Mosta» pasa a `belleza`, y un peluquero de perros (`shop=pet_grooming`) no compite con una barbería. Con palabras clave no se puede arreglar: añadir «peluquería canina» a `business` rompe la regla de que ninguna palabra de una categoría esté contenida en la frase de otra, y `belleza` va antes en el registro. Queda fijado en un test para que se vea que es sabido.
- **Esta tabla ya no mide bien el sistema.** Con nueve clases y un conjunto etiquetado para ocho, el techo medible está por debajo del real. Un número honesto exige un conjunto nuevo etiquetado a ciegas con las nueve: es la fase 4, junto con reentrenar el modelo.
- **El modelo entrenado NO conoce las dos categorías nuevas.** Solo las reconocen las palabras clave. Para una frase sin ninguna palabra conocida («busco local para cortar el pelo») el híbrido caerá en la más parecida de las siete viejas. Es la asimetría que la fase 4 cierra.
- **Qué se movió del vocabulario y qué no:** se fueron a las categorías nuevas «peluquería», «barbería», «salón de belleza», «estética», «manicura», «pedicura», «depilación», «taller mecánico», «chapa y pintura», «neumáticos» y «llantas». Se quedaron en `business` a propósito «spa», «masajes», «tatuajes» y «solárium» (son la competencia *indirecta* de `belleza`, y un POI solo cuenta en una lente), y «autopartes», «repuestos», «pinturas», «lavado de coches» y «alquiler de coches» (la tienda de recambios es el **proveedor** del taller; la de pinturas vende pintura; lavar o alquilar no es reparar).
- **«Taller» a secas no es palabra clave, y es deliberado:** un taller puede ser de bicis, de motos o de costura, y a ninguno le sirve la competencia de un taller de coches. El propio conjunto de evaluación lo demostró en el acto. «Quiero poner un taller» se queda **sin categoría**: no se sabe de qué, y no hay que adivinar.

- **Un riesgo del plural, encontrado en revisión:** el sufijo opcional `-s`/`-es` puede convertir una palabra corta en otra distinta. «ingles» habría atrapado «una cervecería para **ingleses**» y «box», «un local con **boxes** de aparcamiento». Las dos se retiraron del vocabulario y hay un test con esos casos; antes de añadir un término corto hay que pensar qué significa seguido de -s y de -es.

**Límites que condicionan la conclusión**
1. **Las frases las escribió un modelo de lenguaje, no usuarios reales.** Su español es más correcto y variado que el de un usuario, y sus erratas son plausibles pero artificiales.
2. **El etiquetador ciego es el mismo modelo en otra sesión:** comparte puntos ciegos con el generador. El 96 % de acuerdo mide consistencia, no verdad.
3. **El entrenamiento sigue siendo del autor** (347 frases escritas a mano), con un estilo distinto al de las de evaluación, lo que es sano, pero no equivale a consultas reales.
4. **La composición la fijamos nosotros** (cuotas por tipo y categoría) y el desglose por tipo es lo comparable; 200 frases dan intervalos anchos.
5. **No se registró el nombre del modelo de Codex** (`codex-cli 0.167.2`, modelo por defecto, sin configuración propia): la procedencia exacta de las frases no es reproducible, aunque los prompts y las etiquetas están en `data/text/evaluacion_v2/`.
6. **Este segundo conjunto también queda consumido:** una mejora futura del clasificador exigiría un tercero.
7. **Asimetría de las definiciones:** el etiquetador ciego recibió, para `ninguna`, una cláusula que los prompts de generación de los tipos directa, sinónimo, errata y larga no llevaban («o que solo menciona un negocio sin pedir abrirlo»). Es plausible que explique cuatro de los ocho desacuerdos («Busco una panadería artesanal», «Cine en St Julian's», «Farmacia de guardia» y «Veterinaria en Marsaskala», etiquetadas `ninguna`). No cambia la decisión (con las 200 frases se cumple igual) pero se declara: el 96 % de acuerdo está algo deprimido por esa diferencia.
8. **Integración en la app (PR #72):** `src/ml/text_hibrido.py` aplica el híbrido evaluado (un test comprueba que da la misma respuesta que la evaluación para cada frase del conjunto principal), carga `data/ml/text_classifier.json` verificado con su manifiesto (adoptado y hash) y, si falta o no cuadra, la pantalla vuelve a las palabras clave. Cuando decide el modelo, la pantalla lo indica, muestra su confianza y abre el selector para **corregir la categoría**; cuando responden las palabras clave se presenta como antes (con el selector plegado). **El motivo no es que se sepa que el modelo falle más:** en las 192 frases las palabras clave responden 107 y se equivocan 11 (10,3 %; 8 de ellas son frases fuera de alcance que solo mencionan un negocio), mientras el modelo responde solo 19 y se equivoca 1 (5,3 %), una muestra demasiado pequeña para comparar. Se señala porque es una lectura que el usuario no puede anticipar por una palabra visible y casi no está medida. No hay medición con usuarios reales: las cifras de este apartado son las del conjunto escrito por Codex.

### L3. Tercer conjunto de evaluación y reentrenamiento a once clases — protocolo fijado antes de generar los datos (19-nov-2026)

**Este apartado se escribe y se sube al repositorio ANTES de generar el tercer conjunto y ANTES de reentrenar nada; el historial de git lo prueba.** Es la misma disciplina de §L2: lo que sigue no se cambia después de ver los resultados.

**Por qué hace falta un tercero.** Las fases 1, 2 y 3 del plan de búsqueda llevaron el sistema de 7 a 10 categorías (`belleza` y `taller` el 18-nov, `alojamiento` el 19-nov). El modelo entrenado sigue conociendo **ocho clases** (las siete de entonces más `ninguna`), así que esas tres solo las reconocen las palabras clave: el modelo nunca va a proponerlas. Y el conjunto v2 está **congelado con las ocho clases viejas y consumido** (límite 6 de §L2), así que no puede medir once. Medir el sistema de hoy exige datos nuevos.

**Qué se mide.** Exactamente lo mismo que en §L2, para que las cifras sean comparables en forma aunque no en valor absoluto: exactitud, respuestas equivocadas y abstenciones de las palabras clave, de la logística sola y del híbrido, sobre un conjunto reservado.

**Regla de decisión, idéntica a la de §L2 y fijada aquí de nuevo.** El híbrido reentrenado se adopta **solo si** (a) su exactitud supera la de las palabras clave con el intervalo de confianza bootstrap pareado **por encima de 0**, y (b) sus respuestas equivocadas **no pasan de las de las palabras clave más 2 puntos** (`text_training.TOLERANCIA_ERRORES = 0.02`). Si no cumple, **no se adopta** y la aplicación se queda con el modelo de ocho clases o solo con palabras clave; eso sería un resultado, no un fracaso que haya que maquillar.

**Cómo se generan los datos, y en qué orden.**

1. **Entrenamiento.** Las frases de las tres clases nuevas las escribe **el autor**, como las 347 anteriores. No hay problema de independencia aquí: el entrenamiento siempre ha sido del autor y lo que debe ser independiente es el examen. Se añaden **40 por clase** (120 nuevas, total 467), en línea con las existentes (entre 28 y 52 por clase) y muy por encima del mínimo que impone la elección de umbral, que usa `StratifiedKFold(5)` y necesita al menos 5 por clase.
2. **Examen.** Lo escribe un **autor independiente que no ve el entrenamiento ni el vocabulario de palabras clave**: solo recibe las diez categorías con su definición, los cinco tipos de frase y las cuotas de abajo.
3. **Etiquetado ciego.** Una **segunda sesión independiente**, distinta de la que generó, recibe las frases barajadas y sin etiqueta y las clasifica. Las frases en las que no coincide con el autor del examen son **ambiguas** y se excluyen de la evaluación principal (`--solo-coincidentes`), como en §L2.
4. **Congelar.** El conjunto se commitea **antes** de evaluar.
5. **Evaluar una sola vez** y registrar el resultado, cumpla o no la regla.

**Cuotas del tercer conjunto (260 frases).** Se mantiene la proporción de §L2 y se añaden las tres categorías nuevas con el mismo peso que las medianas anteriores:

| Tipo | Frases | Reparto por categoría |
|---|---|---|
| directa | 50 | 7 food_drink, 7 business, 5 hospital, 5 school, 5 sport, 5 leisure, 6 mall, 4 belleza, 3 taller, 3 alojamiento |
| sinónimo | 50 | igual que directa |
| errata | 40 | 6 food_drink, 6 business, 3 hospital, 3 school, 3 sport, 3 leisure, 6 mall, 4 belleza, 3 taller, 3 alojamiento |
| larga | 60 | 10 food_drink, 10 business, 7 hospital, 7 school, 7 sport, 7 leisure, 2 mall, 4 belleza, 3 taller, 3 alojamiento |
| fuera de alcance | 60 | todas `ninguna` |

Las 200 que describen un negocio se reparten así por categoría: `food_drink` 30, `business` 30, `hospital` 20, `school` 20, `sport` 20, `leisure` 20, `mall` 20, `belleza` 16, `taller` 12, `alojamiento` 12.

**Control de calidad, antes de evaluar.** Se descartan frases vacías, repetidas y las que coincidan con el entrenamiento o con los conjuntos v1 y v2; las que falten se piden al mismo autor **sin enseñarle ningún resultado**. Se comprueba además que **ninguna frase dispare el catálogo de actividades fuera de alcance** (`src/sectores.py`), porque si lo hiciera la aplicación dejaría de ser el sistema que se evaluó.

**Dos correcciones a los prompts respecto de §L2, decididas antes de generar.**

1. **Se arregla la asimetría del límite 7 de §L2.** Allí el etiquetador ciego recibió, para `ninguna`, una cláusula que los prompts de generación no llevaban, y eso explica probablemente la mitad de los ocho desacuerdos y deprimió el 96 % de acuerdo. Esta vez **el bloque de definiciones de las diez categorías y de `ninguna` es literalmente el mismo texto** en los cinco prompts de generación y en el de etiquetado ciego: se escribió una vez y se insertó en los seis, y está comprobado que los seis bloques son idénticos. Precisión que un `code-review` pidió hacer: **el script que los generó no se versionó**, así que lo que el repositorio garantiza es el resultado —los seis prompts con el mismo bloque— y no el mecanismo; si alguien edita un prompt a mano, nada impide que divergan. Para un cuarto conjunto convendría versionar el generador o añadir un test que compare los bloques.
2. **La definición de `business` cambia, y es imprescindible.** En §L2 decía «comercio y servicios generales que no son ninguna de las seis anteriores: tiendas, **peluquerías**, **talleres**, oficinas, ferreterías, agencias, lavanderías…». Las peluquerías y los talleres **ya no son `business`**: son `belleza` y `taller`. Si el prompt mantuviera esa frase, el autor del examen etiquetaría peluquerías como `business` y la evaluación mediría mal el cambio que se quiere medir.

**Límites de este protocolo, declarados ANTES de ejecutarlo**

1. **El autor del examen es un subagente Claude en sesión limpia, no Codex, y eso es MÁS DÉBIL que en §L2.** La fase 3 usó Codex, un modelo de **otra familia** (OpenAI), y esa distancia entre familias es lo que daba valor a la independencia. Aquí el examen lo escribe un modelo de la **misma familia** que el autor del sistema, así que es razonable esperar **sesgos correlacionados** con el vocabulario de palabras clave: el examen puede usar precisamente las palabras que el sistema conoce, y la exactitud saldría **optimista**. El motivo del cambio es operativo y se declara: la cuenta de Codex agotó su límite de uso el 17-nov-2026 y no admite reintentos hasta el 11-dic. **Esta cifra no es comparable con la de §L2 como si fuera la misma medición.**
2. **Sigue sin haber usuarios reales.** Todo lo de §L2 vale aquí: frases de un modelo, español más correcto y erratas artificiales.
3. **El etiquetador ciego comparte familia con el generador**, igual que en §L2, y ahora también con el autor del sistema. El acuerdo mide consistencia, no verdad.
4. **Las tres clases nuevas tendrán pocas frases** (12 a 16 cada una), así que sus cifras por categoría serán muy imprecisas. Lo comparable es el desglose por **tipo**, como en §L2.
5. **Este tercer conjunto también quedará consumido.** Una cuarta medición exigiría un cuarto conjunto.
6. **El vocabulario de palabras clave no se congela.** Se mide el sistema tal y como está el 19-nov-2026 (419 términos); si alguien lo amplía después, las cifras dejan de describir la aplicación.

#### Corrección del etiquetado ciego: la primera pasada fue defectuosa (declarado ANTES de repetirla)

Un `code-review` encontró un fallo de procedimiento en el etiquetado ciego de la primera pasada, y se declara aquí **antes** de repetirlo y antes de ver el resultado nuevo.

**El defecto.** Los identificadores que recibió el etiquetador (`f001`…`f260`) se asignaron **antes** de barajar, sobre el archivo generado, que está ordenado por tipo y por categoría. El id, por tanto, **delataba la agrupación**: ordenando por id aparecen solo **41 tramos contiguos** de categoría cuando al azar habría unos 235, y **todo id ≥ `f201` era `ninguna`**. El etiquetador veía líneas `id|frase`, así que tenía delante una pista de la respuesta. En §L2 esto se hizo bien: el mapa era `id,indice` con los ids asignados **después** de barajar (el id 1 correspondía a la fila 185), y no filtraba nada.

**Qué invalida.** No la generación de las frases, que no vio nada, ni las cuotas, ni el control de calidad. Invalida **la interpretación del 100 % de acuerdo**: con la fuga presente es imposible distinguir si ese acuerdo viene del sesgo de familia que el límite 1 anunció o simplemente de que los ids daban la agrupación. La atribución al sesgo que se escribió primero no se sostiene.

**Qué se hace.** Se reasignan los ids **después** de barajar, como en §L2, un etiquetador independiente nuevo vuelve a clasificar las mismas 260 frases —que no cambian— y se vuelve a evaluar.

**Compromiso, fijado aquí antes de ejecutar nada:** la **segunda** pasada es la de referencia, diga lo que diga. Si al corregir el etiquetado aparecen frases ambiguas, el conjunto principal se reduce, las cifras cambian y **la decisión que salga es la que vale, incluso si se invierte**. No se elige entre las dos pasadas: la primera queda registrada como lo que es, una medición con un instrumento roto, y se conserva en este documento para que se pueda comparar.

**Resultado de la corrección: la fuga NO era la causa, y ahora hay evidencia de cuál es.** Con los ids reasignados después de barajar (228 tramos contiguos de categoría frente a los 41 de antes; al azar serían unos 235) y un etiquetador independiente **nuevo**, el acuerdo vuelve a ser de **260 de 260 (100 %), cero ambiguas**. Las dos pasadas coinciden, así que:

- El conjunto `frases_evaluacion_v3.psv` **no cambia ni un byte**: los dos etiquetadores coincidieron con el autor en todas las frases, luego la columna `ciego` es la misma.
- La evaluación **reproduce exactamente** las mismas cifras y la misma decisión (ver abajo), así que el compromiso se cumple sin ambigüedad.
- Y lo importante: lo que antes era una **atribución sin respaldo** pasa a ser un resultado. El 100 % de acuerdo **no venía de la fuga en los ids**; viene del sesgo correlacionado que el límite 1 anunció. Dos sesiones del mismo modelo, sin ninguna pista, clasifican igual las 260 frases, incluidas las difíciles del bloque fuera de alcance. **El etiquetado ciego pierde su función como comprobación independiente cuando el etiquetador comparte familia con el generador**, y eso ya no es una sospecha.

#### Resultado (19-nov-2026): el híbrido NO se adopta

Las cifras de abajo son las de las **dos pasadas**, que son idénticas: la primera con el etiquetado defectuoso y la segunda, la de referencia, con los ids corregidos. Al coincidir los dos etiquetadores con el autor en las 260 frases, el conjunto evaluado es el mismo y el resultado se reprodujo exactamente.

| Sistema (260 frases) | Exactitud | Respuestas equivocadas | Sin respuesta |
|---|---|---|---|
| **palabras clave** | **62,7 %** | **10,8 %** | 26,5 % |
| logística sola | 52,3 % | 8,1 % | 39,6 % |
| híbrido | 71,2 % | 13,1 % | 15,8 % |

**La regla de decisión se aplica tal y como estaba escrita, y falla por la segunda condición:**

- (a) **Exactitud: la cumple.** El híbrido mejora en **+8,5 puntos [IC 95 %: +5,0, +11,9]**, con el intervalo claramente por encima de 0.
- (b) **Respuestas equivocadas: NO la cumple.** 13,1 % frente al 10,8 % de las palabras clave. La tolerancia fijada era de 2 puntos, o sea 12,8 %. **Se pasa por 0,3 puntos.**

**Decisión: no se adopta.** La aplicación se queda con el método de palabras clave. El artefacto reentrenado se conserva en `data/ml/text_classifier.json` con su manifiesto en `adoptado: false`, como evidencia auditable de lo que se midió: `src/ml/text_hibrido.cargar_modelo_adoptado` lo lee, ve que no está adoptado, lo registra en el log y devuelve `None`.

**Qué cuesta no adoptarlo, dicho sin rebajarlo.** Sobre este conjunto, renunciar al modelo cuesta **8,5 puntos de exactitud** (71,2 % → 62,7 %) y sube las abstenciones del 15,8 % al 26,5 %. En la práctica, una errata como «una pizeria» vuelve a no entenderse. Se acepta porque la regla —fijada antes de ver un solo dato— dice que responder mal pesa más que no responder, y porque cambiarla ahora sería ajustar el criterio al resultado.

**Por qué falla: las tres clases nuevas convirtieron `belleza` en un imán.** Cinco de los errores del híbrido son frases sin relación mandadas a `belleza`: «servir menú del día» (era `food_drink`), «enseñar a pelear con guantes y tatami» (`sport`), «pantalla grande donde proyectar películas» (`leisure`), «literas para mochileros» (`alojamiento`), «un local pequeño donde la gente se siente a tomar algo» (`food_drink`). Es el síntoma de una clase con pocos ejemplos (40) y `class_weight="balanced"`: se sobrepondera y atrae lo que el modelo no tiene claro. **Eso es lo que empuja las equivocadas por encima de la tolerancia**, y es la pista de por dónde habría que ir en un cuarto intento: más frases de las clases nuevas antes de volver a medir, no otro umbral.

**La tentación que se rechaza, y conviene que conste.** La tabla de sensibilidad muestra que con umbral 0,50, 0,60 o 0,70 el híbrido **sí** cumpliría la regla. No se usa: el umbral salió de validación cruzada **solo sobre el entrenamiento** (0,40) y elegirlo ahora mirando el resultado de la evaluación sería ajustar a la evaluación. El propio protocolo lo prohíbe y la herramienta lo imprime como advertencia. Cambiar el umbral exigiría un cuarto conjunto.

**Dos cosas que no salieron como se había declarado**

1. **El acuerdo del etiquetado ciego fue del 100 % (260 de 260, cero ambiguas), y se comprobó dos veces.** En §L2, con Codex generando y Codex etiquetando, fue del 96 % con 8 ambiguas. Aquí, con dos etiquetadores distintos y en la segunda pasada sin ninguna pista en los ids, el acuerdo es total: coinciden en todo, incluidas las frases difíciles del bloque fuera de alcance, y los recuentos por categoría salen idénticos a las cuotas. **El etiquetado ciego aquí no filtró nada: fue un eco, no una comprobación independiente.** Es el sesgo correlacionado que el límite 1 anunció, y la corrección del defecto de los ids permite afirmarlo con evidencia en vez de por sospecha: **con un etiquetador de la misma familia que el generador, este paso del protocolo deja de cumplir su función.** Para un cuarto conjunto habría que etiquetar con un modelo de otra familia o con una persona.
2. **La predicción de que el conjunto saldría «optimista» era equivocada en una dimensión importante.** El límite 1 avisaba de que un autor de la misma familia escribiría frases que el vocabulario ya conoce. En los **sinónimos** pasó lo contrario: las palabras clave sacan **10 %** aquí frente al 69 % de §L2, porque el autor se tomó en serio el rodeo («un sitio donde cortarse el pelo») mientras el conjunto anterior usaba términos que el método ya reconocía. El conjunto es **más difícil**, no más fácil, y por eso las cifras absolutas de §L3 no son comparables con las de §L2 en ninguna dirección.

**Lo que queda abierto.** Este tercer conjunto también queda **consumido**. Un cuarto intento necesitaría un conjunto nuevo y, a la vista del diagnóstico, bastantes más frases de entrenamiento de `belleza`, `taller` y `alojamiento` que las 40 por clase de ahora.

### M. Fase 4: riesgo de cierre exploratorio — protocolo fijado antes de descargar el estado completo del área (12-nov-2026, revisado v2)

**Historia de este protocolo (transparencia).** La v1 (commit `31f7d68`) se subió antes de descargar nada. Una revisión independiente encontró fallos de diseño y huecos que habrían permitido decidir después de ver los datos. **Aún no se ha descargado ningún dato del área** (el primer intento falló por indisponibilidad de Overpass), así que esta v2 corrige el protocolo **antes** de ver ninguna etiqueta o resultado del área completa; la v1 queda en el historial de git. Cambios respecto a la v1: el AUC se promedia por repetición (no las predicciones); el método de validación es el real de la fase 1 (no `GroupKFold`); **Foursquare sale de la etiqueta principal**; el contexto estático actual sale de las variables principales; se definen identificador, superviviente, fuerte, normalización de nombres y distancia; se fijan modelos e hiperparámetros; la regla de decisión se rehace (dos candidatos, líneas base triviales, nivel corregido); y la puerta se aclara. **Lo que sí se vio antes:** la sonda de la sección 2 etiquetó ya una parte de esta población (`food_drink` de Msida–Gzira–Sliema, foto de 2022); de ella salen el umbral de 60 m y la idea de contrastar con Foursquare. Esos valores **no se ajustan** con los datos nuevos y esa zona no se presenta como evidencia independiente.

Autorizada por el autor la descarga del estado histórico de toda el área para **las siete categorías** (12-nov-2026).

**Pregunta.** Con datos solo de OpenStreetMap, ¿el entorno de un local en 2022 (competencia y densidad de locales) predice si ya no figura hoy? **Es una señal de entorno, no una probabilidad de cierre ni de rentabilidad** (no hay datos de resultados de negocio).

**Datos (a archivos fuera del repositorio y de la base).** Overpass con consultas de fecha (`[date:...]`), el área de la rejilla (35,84–35,94 N, 14,44–14,58 E, ~11 × 13 km), las siete categorías de `CATEGORY_TAGS` (nodos y ways), en **1-ene-2022**, **1-ene-2024** y **hoy**, más los elementos con marca de ciclo de vida de hoy. (Actualización del 28-dic-2026, posterior al estudio: la herramienta pide «hoy» y el ciclo de vida con `[date:"2026-11-13T21:53:44Z"]`, el estado con el que se ejecutó, y no el del día de la descarga; y pide hasta el borde real de la rejilla, unos 118 m al norte y 124 m al este de la caja citada. Ver `docs/REPLICABILIDAD.md` §9.4.) `tools/download_osm_history.py`: pausa, reintentos por rondas, rechazo de espejos que devuelvan un error de Overpass con HTTP 200 y **rechazo de espejos que ignoren la fecha o vayan atrasados, comprobado con un canario por espejo y por fecha** (una consulta pequeña de una zona muy editada con `out meta`: ningún elemento puede tener una versión posterior a la fecha y debe haber alguna de los 2 años anteriores). No se usa `osm3s.timestamp_osm_base`: **medido en `overpass-api.de`, trae la hora actual del servidor aunque los datos sean de 2022** (179 locales en 2022 frente a 283 hoy en la misma zona), de modo que rechazaría respuestas históricas válidas. El canario se validó contra el servidor real en las dos direcciones (acepta 2022 y 2024, y rechaza la misma consulta sin fecha), y los datos ya descargados coinciden exactamente con esas mediciones en la zona del canario (179, 202 y 283 elementos en 2022, 2024 y hoy). **Integridad:** `--verificar` repite cada consulta como un recuento (`out count;`, que calcula el propio servidor) y lo compara con lo guardado (cuando se ejecutó el estudio: exacto para los instantes pasados y 1 % para el estado actual; desde el 28-dic-2026 «hoy» está anclado al 13-nov-2026, todo lo que se pide es pasado y la única regla es la igualdad exacta), tras comprobar que el archivo es el descrito por el manifiesto (sha256, instante, franja, fecha y número de elementos: si no, queda «MODIFICADO»); anota el resultado en el manifiesto y **el análisis empieza llamando a `exigir_datos_verificados(out_dir, huella)`**, que solo devuelve las rutas si los 7 trozos están `completo`, el archivo en disco es el verificado y coincide con la huella. Es la barrera contra una respuesta parcial pero JSON válido y sin `remark`. **Ancla externa:** `docs/HUELLA_OSM_HISTORY.json` (solo hashes sha256, recuentos y fechas, **sin datos**) está versionada en git; `--verificar` exige que el manifiesto coincida con ella, de modo que alterar un archivo y su manifiesto a la vez no pasa sin reescribir la historia del repositorio. **Modelo de amenazas:** las comprobaciones protegen contra corrupción, truncamiento y confusiones accidentales; sin la huella versionada, un manifiesto que vive junto a los datos no puede detectar una alteración conjunta (y quien tuviera acceso de escritura también podría editar el código del análisis). Solo se guardan tipo, id, posición y etiquetas de cada elemento (sin nombres de usuario ni `uid` de colaboradores).

**Identificador y representante.** Un local es el par **(tipo, id)** de OpenStreetMap (nodo 123 y way 123 son elementos distintos). Su posición es el nodo, o el centro (`out center`) si es un way; un local que pasa de nodo a way **no** se empareja por identificador (ver «dudoso»). Las distancias son en metros entre esos puntos representativos; con polígonos grandes el centro puede quedar lejos del borde (límite declarado).

**Población de estudio.** Elementos de la foto de 2022 con nombre, en las siete categorías, dentro de la rejilla **y a más de 500 m de su borde** (la descarga se limita a la rejilla: sus vecinos de fuera no cuentan y los recuentos de los locales del borde quedarían truncados), y que **no** sean `shop=vacant` ni lleven `disused=yes`, `abandoned=yes` o `vacant=yes` (no son un negocio abierto). Unidad: el local. **Nombre normalizado:** minúsculas, sin tildes ni signos de puntuación, espacios colapsados; dos nombres son «el mismo» si son **iguales** tras normalizar (sin coincidencia aproximada).

**Etiquetas de cierre (definidas ya; todas se miran contra la foto de «hoy»).** «Categoría» significa **cualquiera de las siete** salvo que se diga «la misma categoría». Se evalúan **en este orden y decide la primera que se cumple** (así no hay solapes):
1. **fuerte:** el (tipo, id) figura hoy con una marca de ciclo de vida (`disused:`, `was:`, `abandoned:`, `demolished:`, `razed:` sobre la clave de categoría) **y no figura hoy con su etiqueta de categoría activa**; **o** figura hoy con `shop=vacant`, `disused=yes`, `abandoned=yes` o `vacant=yes`, **aunque haya cambiado de nombre o de categoría** (un local vacío es un cierre explícito; por eso «fuerte» prevalece sobre «dudoso»). (Amplía la sección D, que solo citaba `disused:`/`was:`.)
2. **superviviente:** el (tipo, id) figura hoy con **la misma categoría** que en 2022, **el mismo nombre normalizado** y ninguna marca de cierre.
3. **dudoso (no entra ni como positivo ni como negativo):** el (tipo, id) sigue pero cambió de nombre o de categoría (negocio distinto en el mismo punto); el (tipo, id) no figura pero hay hoy un elemento de las siete categorías con el mismo nombre normalizado a ≤ 60 m (re-mapeo, paso de nodo a way); o figura hoy con una categoría activa **y** una marca de ciclo de vida de las prefijadas (sin `shop=vacant` ni `disused=yes`, que ya serían «fuerte»).
4. **probable:** todo el resto, es decir, el (tipo, id) **no figura hoy** ni con categoría ni con marca de ciclo de vida **y** no hay hoy un elemento de las siete categorías con el mismo nombre normalizado a ≤ 60 m. **No se usa Foursquare.**

«No figura hoy» significa «no aparece hoy en ninguna de las siete categorías ni con marca de cierre»: **incluye** los borrados y los **reetiquetados fuera de las siete categorías**, que no se pueden distinguir con lo que se descarga (límite declarado).

**Por qué Foursquare no está en la etiqueta principal.** Foursquare solo se consultó alrededor de los siete centros de zona y de puntos de sus corredores (`build_search_points`, radio 1.500 m, máximo 50 resultados por punto): su cobertura depende de la distancia a esos puntos, que se correlaciona con la densidad de locales, y el filtro habría metido en la etiqueta justo lo que el modelo debe predecir. **Sensibilidad B (solo descriptiva):** repetir con «probable» exigiendo además que no haya en Foursquare un local del mismo nombre normalizado a ≤ 150 m, y **solo para locales dentro de 1.500 m de algún punto de búsqueda de Foursquare**; se excluyen las fichas «(sin nombre)».

**Cierre principal** = fuerte ∪ probable contra superviviente. **Sensibilidad A (descriptiva):** solo fuertes contra superviviente.

**Variables principales (todas de la foto de 2022; ninguna del estado actual).** Categoría (7, una columna por categoría); número de locales de la **misma categoría** y **totales** de la foto de 2022 a **250 m y 500 m** (sin contar el propio local) sobre **todos los elementos de las siete categorías de la foto de 2022**, con o sin nombre, **excluidos** los `shop=vacant` y los marcados `disused=yes`, `abandoned=yes` o `vacant=yes`; distancia al más cercano de la misma categoría (m, máximo 1.000); y si el nombre normalizado se repite **≥ 3 veces** en la foto de 2022 (cadena). **No se usan** el contexto estático del estado actual (edificios, alojamiento, paradas, industria: es posterior al resultado, y un local dibujado como edificio, o un edificio derribado, entra o sale del recuento según sobreviva), ni el tiempo de viaje (TomTom), ni la población por zona (Data Commons). **Sensibilidad C (descriptiva):** añadir edificios, alojamiento y paradas a 250/500 m **solo si** se descarga ese contexto con `[date:"2022-01-01"]` (exigiría ampliar la herramienta).

**Modelos y líneas base (fijados, sin ajuste de hiperparámetros).**
- Candidato 1, **regresión logística**: variables numéricas estandarizadas, categoría codificada una-columna-por-categoría, regularización L2 (la de por defecto: **no** se pasa `penalty`, deprecado desde scikit-learn 1.8 y eliminado en 1.10), `C=1,0`, `max_iter=2000`. Versión fijada en `requirements.txt` (scikit-learn 1.9.0).
- Candidato 2, **boosting** (`sklearn.ensemble.GradientBoostingClassifier`): `n_estimators=150`, `max_depth=2`, `learning_rate=0,05`, `subsample=0,8`, `min_samples_leaf=10`, `random_state` = la semilla de la repetición. Sin ajuste interno ni parada temprana.
- Líneas base **triviales**: **constante** (AUC 0,5); **solo categoría** (tasa de cierre por categoría calculada con los datos de entrenamiento de cada pliegue); **solo densidad** (logística con solo los cuatro recuentos a 250/500 m, con `log(1 + n)`).

**Validación (la de la fase 1, `src/ml/validation.py`).** En cada una de **10 repeticiones**, la cuadrícula de bloques de 1 km (`BLOCK_CELLS = 4` celdas de 250 m) se **desplaza al azar** y los bloques se reparten al azar en **5 pliegues** (`block_labels`, `assign_folds`; no `GroupKFold`). Cada local obtiene así una probabilidad fuera de muestra **por repetición**. **El AUC se calcula en cada repetición** (todas las probabilidades fuera de muestra de esa repetición, juntas) **y después se promedia** entre repeticiones: **no se promedian las predicciones** entre repeticiones (convertiría a cada candidato en un conjunto de modelos y favorecería al de más varianza; `decide()` ya lo prohíbe y tiene un test). **Intervalo:** remuestreo de **bloques** (cuadrícula **sin desplazar**), 2 000 réplicas; en cada réplica se **recalcula el AUC** de cada repetición con los locales de los bloques remuestreados y se promedia. Hace falta código nuevo (`block_bootstrap_mean` solo sirve para medias por elemento). La **mejor línea base trivial** (la de mayor AUC medio entre «solo categoría» y «solo densidad») se **elige una sola vez**, con todos los datos y antes del remuestreo, y no se reelige en cada réplica; la diferencia con ella se mide con el mismo remuestreo, pareado. **Semillas:** base 0; la repetición `r` usa la semilla `0 + r` (como la fase 1), también para el `random_state` del boosting.

**Puerta de tamaño muestral (fijada ya, solo para el análisis principal).** Se entrena y se evalúa **solo si** hay **al menos 60 cierres principales** y **al menos 30 bloques de 1 km (cuadrícula sin desplazar) con algún cierre**. Si no, el resultado es **«no concluyente: no se entrena»**, se publica el recuento y no se hace nada más. Las sensibilidades A, B y C y el control de 2024 son **descriptivos**: se ejecutan solo si tienen al menos 30 positivos (si no, se informa del recuento) y **no influyen en la decisión**.

**Detalles de implementación fijados antes de mirar la puerta (v2.2, `src/ml/closure_labels.py`).** Al escribir el código aparecieron cuatro ambigüedades; se resolvieron **antes de ejecutar nada sobre los datos reales** (el código se commiteó antes de la primera ejecución) y no se cambian después de ver el recuento: (1) **«marca de ciclo de vida»** es cualquier clave `prefijo:clave` con prefijo `disused`, `was`, `abandoned`, `demolished` o `razed` y clave `amenity`, `shop`, `office`, `leisure` o `tourism` (las que descarga la herramienta); `was:name` sola no lo es. (2) Los tags de «hoy» de un elemento son la **unión** de los de los archivos de «hoy» y de ciclo de vida (si chocan, mandan los de «hoy»). (3) **«Categoría activa»** = el elemento encaja hoy en alguna de las siete categorías, aunque no sea la suya de 2022 (coherente con que «activa + marca» sea dudoso y «marca sin activa», fuerte). (4) En el **emparejamiento por nombre a ≤ 60 m** solo cuentan elementos de «hoy» con categoría activa y nombre que **no sean locales vacíos** (`shop=vacant`, `disused=yes`…): un negocio re-mapeado tiene que estar abierto, igual que en la población de estudio. **Nombre normalizado:** minúsculas, sin tildes (NFKD), **eliminando** (no sustituyendo por espacio) todo carácter de puntuación Unicode (`McDonald's` → `mcdonalds`; `Café-Bar` → `cafebar`) y espacios colapsados; la `ħ` maltesa se conserva (no se descompone). Un elemento repetido en las dos franjas de la descarga cuenta una vez, y si las dos copias discrepasen se niega (no se elige una en silencio; en la descarga real son idénticas). `tools/build_closure_labels.py` **no entrena ni valida**: su función `etiquetas_verificadas` es **la única vía del repositorio para leer la descarga** (exige la huella, llama a `exigir_datos_verificados` antes de leer y lee cada archivo **una sola vez** comprobando que sus bytes tienen el sha256 anclado en la huella, de modo que no hay ventana entre verificar y leer; el módulo `closure_labels` es puro y no lee archivos, y un test lo fija), y la validación posterior debe partir de ella; calcula las etiquetas y solo informa de la puerta (recuentos por nivel, cierres principales y bloques de 1 km con algún cierre; con `--guardar`, `docs/PUERTA_RIESGO_CIERRE.json`, solo agregados y los sha256 de las entradas).

**Resultado de la puerta (ejecutada UNA vez, con el código del commit `3636c82`, fijado antes; 13-nov-2026).** Población de estudio: **1.772** locales (de 2.111 elementos de 2022: 240 sin nombre y 99 a 500 m del borde o menos). Niveles: **fuerte 38, superviviente 1.228, dudoso 341, probable 165**. **Cierres principales: 203** (mínimo 60) en **45 bloques de 1 km** con algún cierre (mínimo 30): **la puerta se cumple**. Es lo único que se miró: no se ha entrenado ni validado nada, ni se ha mirado ningún cierre ni etiqueta por local, ni su relación con ninguna variable. **Lectura con cautela, sin cambiar nada:** el 81 % de los cierres principales son «probables» (el local ya no figura en ninguna de las siete categorías) y solo el 19 % son marcas explícitas (fuertes), así que la etiqueta mide sobre todo «ya no figura», con los sesgos declarados abajo (mejor cartografía, reetiquetado fuera de las siete categorías). Que haya muestra suficiente **no** significa que haya señal. Se guarda el agregado en `docs/PUERTA_RIESGO_CIERRE.json` (con los sha256 de las entradas, sin ningún dato por local). Siguiente paso: la validación (variables de 2022, validación espacial y regla de decisión ya fijadas) irá en un **PR aparte** con sus propias revisiones.

**Detalles de implementación de la validación fijados antes de ejecutarla (v2.3, `src/ml/closure_features.py`, `src/ml/closure_validation.py`, `tools/validate_closure_risk.py`).** Al escribir el código aparecieron más ambigüedades; se resolvieron **antes de ejecutar el estudio** (el código se commiteó antes de la primera ejecución) y no se cambian después de ver los resultados: (1) **Universo de las variables:** todos los elementos únicos de la foto de partida en las siete categorías, con coordenadas, **con o sin nombre** y que no sean locales vacíos; los vecinos pueden estar a menos de 500 m del borde (no son población de estudio, pero sí competencia); el propio local no se cuenta. Los radios son **inclusivos** (≤ 250 m, ≤ 500 m). **Distancia a la misma categoría:** al elemento más cercano distinto del propio, con máximo 1.000 (si no hay ninguno a ≤ 1.000 m, vale 1.000). **Cadena:** el nombre normalizado aparece en **≥ 3 elementos del universo** (incluido el propio; los sin nombre no cuentan). (2) **Estandarización:** en la logística se estandarizan las **cinco variables numéricas** (cuatro recuentos y la distancia, con la media y desviación del entrenamiento de cada pliegue); la variable de cadena (0/1) y las de categoría no. El boosting usa las variables sin transformar. (3) **Línea base de densidad:** logística con **los mismos hiperparámetros** (`C=1,0`, `max_iter=2000`) sobre `log(1+n)` estandarizado de los cuatro recuentos. **Línea base de categoría:** tasa de cierre de cada categoría en el entrenamiento del pliegue; una categoría sin locales en ese entrenamiento recibe la tasa global del entrenamiento. (4) **Semillas:** exactamente el patrón de la fase 1: en la repetición `r`, `default_rng(0 + r)`, dos desplazamientos `integers(0, 4)` y el mismo `rng` para repartir los bloques en 5 pliegues; el boosting usa `random_state = 0 + r`. (5) **Intervalos:** 2.000 réplicas con semilla 0 de bloques de la cuadrícula **sin desplazar** (se remuestrean bloques enteros con reemplazo); intervalo percentil de **1,25 y 98,75** (97,5 %); una réplica con una sola clase se descarta y se cuenta (con los datos de este estudio no se espera ninguna). La **mejor línea base trivial** es la de mayor AUC medio entre «solo categoría» y «solo densidad» con todos los datos (empate → categoría), elegida una vez. (6) **Descriptivos** (no influyen en la decisión; cada uno se ejecuta solo con ≥ 30 positivos, si no se informa del recuento): **A** (solo fuertes contra superviviente); **control de 2024** (la foto de 2024 como instante de partida y las etiquetas, variables y población calculadas con ella, contra «hoy» y las marcas de ciclo de vida); **B** (con Foursquare: puntos de búsqueda = `build_search_points(LOCATIONS, ROUTES)` completos, locales a ≤ 1.500 m de alguno, un «probable» con homónimo de Foursquare a ≤ 150 m pasa a «dudoso», se excluyen las fichas sin nombre, que el recolector guarda como «<Categoría> (sin nombre)»: todo nombre normalizado que sea o termine en «sin nombre»; el resultado registra el recuento y el sha256 de las filas de Foursquare usadas, porque esa base está viva); **C no se ejecuta** (el contexto estático de 2022 no se ha descargado con fecha); más el **«desglose por categoría»**, que se implementa como la tabla de locales, cierres y tasa de cierre por categoría del análisis principal (no se desglosan los AUC de los modelos por categoría). (7) **Una sola ejecución:** `python tools/validate_closure_risk.py --guardar`, que lee solo por la vía verificada y guarda `docs/RESULTADO_RIESGO_CIERRE.json` (agregados, sin datos por local). Si se encontrase un error, se documenta y se repite entera declarando que hubo una repetición.

**Regla de decisión (fijada ya).** Hay dos candidatos, así que cada intervalo es del **97,5 %** (corrección de Bonferroni). Una señal de riesgo de cierre se considera **utilizable** si **al menos un candidato** cumple, en el cierre principal, **(a)** límite inferior del IC del AUC **> 0,5** y **(b)** límite inferior de la diferencia con la **mejor línea base trivial** (categoría o densidad) **> 0**. (El diseño original (D) exigía solo (a); se añade (b) para que «mejor que el azar» no baste si algo trivial ya lo explica, como pasó en la fase 1. La logística es candidato, no línea base, para que una señal captada por un modelo simple no se descarte por no ganar a un boosting.) Si se cumple, **no entra directamente a la pantalla**: pasaría a un PR aparte con su propia revisión y con el aviso de que es una señal de entorno. Si no, **queda como hallazgo del TFM** y no se expone nada al usuario.

**Controles descriptivos.** Repetir con la foto de 2024 como instante de partida (cierres entre 2024 y hoy); desglose por categoría; tasa de cierre por categoría.

**No se cambia nada después de ver los resultados.** Si se encuentra un error, se documenta y se repite entera declarando que hubo una repetición.

**Sesgos y límites declarados de antemano:** el mapa creció un 52 % de 2022 a hoy por mejor cartografía, no por negocios nuevos (los locales de 2022 son los más visibles: sesgo de supervivencia); «ya no figura» no es «cerró» (un reetiquetado fuera de las siete categorías o un borrado de mapeo cuentan igual); el reuso de un nodo por otro negocio solo se detecta si cambia el nombre o la categoría; un way de 2022 re-mapeado hoy como **relación** (multipolígono) no se descarga (solo se piden nodos y ways), así que sale «probable» salvo que lleve una marca de ciclo de vida; el centro de un polígono grande puede quedar a más de 60 m; la mezcla de nodos y ways; el 26 % de los «plausibles» de la sonda parecía seguir abierto en Foursquare (por eso hay una sensibilidad con ese filtro); y con pocos cierres los intervalos serán anchos.

**Resultado del estudio (ejecutado UNA vez, 13-nov-2026, con el código del commit `d23759e`, revisado antes por `code-review` y por el QA de Codex; `docs/RESULTADO_RIESGO_CIERRE.json`).** Análisis principal: **1.431 locales** (203 cierres, 1.228 supervivientes; los 341 dudosos quedan fuera) en 74 bloques de 1 km. AUC medio [IC 97,5 %]: **logística 0,526 [0,481, 0,590]**, **boosting 0,522 [0,480, 0,566]**, solo categoría 0,528 [0,479, 0,580], solo densidad 0,467 [0,424, 0,517]. La mejor línea base trivial es «solo categoría». Diferencia de cada candidato con ella: logística −0,001 [−0,049, 0,046], boosting −0,005 [−0,050, 0,040]. **Ningún candidato cumple (a)** (el límite inferior del AUC es 0,481 y 0,480, no > 0,5) **ni (b)** (el límite inferior de la diferencia es negativo). **Conclusión según la regla fijada: no utilizable; queda como hallazgo del TFM y no se expone nada al usuario** (la pantalla de Recomendación no cambia). Descriptivos (no influyen en la decisión): **A** (solo los 38 cierres fuertes; 1.266 locales) AUC logística 0,515, boosting 0,516; **control de 2024** (185 cierres entre 2024 y hoy; 1.627 locales) 0,523 y 0,525; **B** con Foursquare (158 cierres; 1.179 locales) 0,519 y 0,516; en ninguno de los tres cumple la regla ningún candidato. La **C** no se ejecutó. **Tasa de cierre por categoría** (análisis principal): restauración 18,4 % (97 de 528), ocio 19,4 % (6 de 31), centros comerciales 21,4 % (3 de 14), escuelas 17,3 % (14 de 81), salud 10,4 % (5 de 48), negocios 11,0 % (78 de 710), deporte 0 de 19. **Lectura con cautela, sin cambiar nada:** (i) con estas variables **no se detecta una señal de entorno utilizable**: el AUC está en torno a 0,52, todos los intervalos de AUC incluyen 0,5 y los de las diferencias con la línea base incluyen el 0; el control de 2024 y las sensibilidades dicen lo mismo; (ii) **eso no demuestra que no exista ninguna señal**: el intervalo llega a 0,59 y no descarta un efecto pequeño, y la etiqueta mide sobre todo «ya no figura» (81 % «probables»), que mezcla cierres con cambios de cartografía; (iii) las tasas por categoría sí difieren a simple vista (restauración 18 % frente a negocios 11 %), pero usadas como predictor fuera de muestra no se distinguen del azar (AUC de «solo categoría» 0,528 [0,479, 0,580]); (iv) la línea base «solo densidad» queda por debajo de 0,5 (0,467 [0,424, 0,517]) sin que el intervalo lo separe del azar: no se interpreta. **No se cambia nada después de ver estos resultados y no se repite el estudio.** (Ese era el compromiso al ejecutarlo, y se deja como se escribió. El estudio **sí** se repitió después, el 28-dic-2026, por un error en la caja de la descarga; la nota de debajo lo declara con sus causas y sus cifras, como exige el propio protocolo.)

**Repetición del estudio (nota del 28-dic-2026).** El estudio se repitió, y se declara como exige el protocolo. Tiene dos causas: (1) la descarga pedía hasta `NORTH` y `EAST`, la caja configurada, y no hasta el borde real de la rejilla; (2) el orden de las filas de la población no estaba fijado, ni por el protocolo ni por el código, y dependía de cómo estuviera partida la descarga en archivos. Al corregir (1) subió la línea que separa las dos franjas de latitud y las filas cambiaron de posición. Los datos deduplicados por (tipo, id) resultaron idénticos a los de la ejecución original, igual que la población, las etiquetas, las variables y la puerta. En la repetición hecha antes de fijar el orden solo se movió el boosting, porque `subsample=0,8` sortea filas por posición: AUC del análisis principal 0,522 → 0,526, sensibilidad A 0,516 → 0,512, control de 2024 0,525 → 0,522 y sensibilidad B 0,516 → 0,518; la logística y las líneas base reprodujeron hasta la tercera cifra, y la conclusión (**no utilizable**) y todas las decisiones fueron las mismas. Desde esta nota la población se ordena por (tipo, id), y el estudio se repitió con ese orden; esas son las cifras que quedan publicadas. **Lo único que cambia respecto a la ejecución original son las entradas del boosting**, en los cuatro análisis, y los `entradas_sha256` de los dos archivos de resultado: la logística, las dos líneas base triviales que se calculan (la tercera del protocolo es la constante, AUC 0,5 por definición, que ni se calcula ni tiene intervalo), los tamaños muestrales (1.431, 1.266, 1.627 y 1.179), los positivos, los bloques, las tasas por categoría, las decisiones y la conclusión salen **idénticos**, no solo parecidos. Boosting del análisis principal **0,522 → 0,529 [0,484, 0,573]**, sensibilidad A 0,516 → 0,513, control de 2024 0,525 → 0,522 y sensibilidad B 0,516 → 0,519. La diferencia del boosting con la mejor línea base pasa de −0,005 a **+0,002 [−0,041, 0,045]**: la media cambia de signo, de modo que el boosting queda nominalmente por encima de «solo categoría», pero **no cumple (b)**, que exige que el límite inferior del intervalo de la diferencia supere 0 y vale −0,041, ni **(a)**, que exige que el del AUC supere 0,5 y vale 0,484. **La conclusión no cambia: no utilizable.** La magnitud de la dependencia del orden que esta nota deja cerrada se puede acotar con las tres ejecuciones del análisis principal (0,522 original, 0,526 con la caja corregida y el orden aún libre, 0,529 con el orden fijado): el AUC del boosting se mueve 0,007, un 8 % de la anchura de su propio intervalo (0,089). Ni los modelos, ni las variables, ni la regla de decisión cambian.

**Qué se publica y qué no.** Se versionan solo agregados (recuentos por instante, categoría y nivel de etiqueta; la tabla de resultados; el manifiesto con hashes y fecha de descarga). **No** se versionan etiquetas por local. Datos de OpenStreetMap bajo ODbL, con atribución.

### N. Árbol de decisión contra red neuronal y boosting — protocolo fijado antes de ejecutar nada (23-dic-2026)

**Por qué existe esta sección.** El asesor pidió literalmente *«buscar si se puede cambiar la red neuronal con un árbol de decisión»* y *«analizar qué tanto compensa»*. El sitio donde esa pregunta tiene sentido es el **modelo de oferta esperada** (§B), que ya enfrenta `boosting` contra `mlp` con líneas base y una regla de decisión implementada (`src/ml/validation.py:183-211`). Añadir un árbol es añadir un candidato con la misma interfaz. Como en §3.M y §3.L3, **el protocolo se commitea antes de ejecutar la comparación**, y el resultado se acepta sea el que sea.

**Lo que ya se ha visto, declarado por honestidad.** El `boosting` y el `mlp` **ya se han validado antes** sobre estos mismos datos durante la fase 1: sus cifras no son ciegas. El árbol es el único candidato que llega sin haber sido medido. Esa asimetría va **a favor** de los modelos ya conocidos (sus hiperparámetros se fijaron con estos datos a la vista) y se declara aquí porque no se puede deshacer: no se reajusta nada de los dos antiguos, y si el árbol gana lo hace contra rivales que partían con ventaja. En el repositorio **no hay ningún `DecisionTreeRegressor`** (el único `DecisionTreeClassifier` está en `tests/test_predictive_arbol_roc_auc.py:91`, como dato de prueba de una gráfica), así que no hay ninguna ejecución previa que ocultar. Lo que no se puede *demostrar* es la ausencia de ejecuciones fuera del repositorio: se afirma como compromiso del autor, no como evidencia.

**Pregunta.** ¿Un árbol de decisión único, legible, predice la oferta esperada por celda tan bien como el boosting o la red neuronal? Y si pierde, ¿por cuánto? **No se pregunta si el árbol es «mejor»**: se pregunta cuánto cuesta la legibilidad.

**Datos y congelación.** El paquete de entrada de la fase 1c (`src/ml/inputs_bundle.py`, construido con `tools/export_ml_inputs.py`), que ya lleva manifiesto con **sha256 por tabla**, número de filas, fecha, commit y versiones de las librerías. Antes de ejecutar nada: se construye el paquete, se comprueba con `verify_bundle`, y su manifiesto se ancla en un archivo versionado en `docs/` (**solo hashes y recuentos, sin datos**), igual que `docs/HUELLA_OSM_HISTORY.json` en §3.M. La comparación lee **solo** de ese paquete verificado.

**El tiempo de viaje entra filtrado a ORS, y esto es un cambio.** La variable de accesibilidad sale de `route_measurements`, y esa tabla está **mezclada**: medido el **23-dic-2026 a las 16:42 (hora local)**, de sus 96.573 filas **59.985 son de `data_source = 'ors'` y 36.588 de `'tomtom'`** (≈ 62 % / 38 %). La tabla **sigue creciendo mientras se escribe esto** —las últimas filas de cada fuente eran de 13 y 4 minutos antes de la medición—, así que los recuentos exactos caducan en horas y lo que hace reproducible el estudio no es esta cifra sino la **congelación del paquete** y su sha256. Hasta este bloque, las dos consultas que alimentan el ML promediaban `travel_time_min` **sin filtrar la fuente**, de modo que la variable venía contaminada con datos de TomTom, cuya licencia el proyecto ya decidió no exponer. **Este bloque lo cambia**, y por eso el verbo está en pasado: el filtro se implementa aquí (`src/ml/data_access.py`, `filtro_ors`, aplicado en la consulta de rutas; `src/ml/inputs_bundle.py`, en la lectura de `route_measurements`). Se citan por función y no por número de línea a propósito: las líneas se mueven con el propio cambio. (Esa licencia fue **una de las tres razones** por las que se retiró la brecha del panorama, junto con la población de Data Commons y que la brecha no estaba validada; ver `tools/strip_panorama_gap.py:46`.)

**Se fija: el ML usa solo `data_source = 'ors'`.** Medido antes de decidirlo, el filtro **no cuesta cobertura** —los 12 pares origen-destino y las 7 zonas conservan dato— pero **cambia el valor** un 10,5 % de media en valor absoluto y hasta un 17,5 % (Gzira −17,5 %, St Julian's −14,7 %, Birkirkara −13,8 %, Sliema −11,6 %, Msida −8,1 %, Valletta −5,1 %, Marsaskala +2,8 %).

**Dónde se aplica el filtro, que no es trivial.** La tabla `route_measurements` **del paquete ya viene agregada por par origen-destino y sin columna `data_source`**, y `data_access.load_zone_table` lee indistintamente la base completa y el paquete. Un `WHERE data_source = 'ors'` incondicional **fallaría contra el paquete**. Por eso se fija: el filtro se aplica **al construir el paquete** (que sí tiene la columna delante) y, al leer, **solo si la columna existe**, comprobándolo con `PRAGMA table_info` como ya hace `src/database.py:245`. Así el paquete nace limpio y leerlo sigue funcionando.

**Y declarar la fuente no basta: hay que exigir que quede alguna fila.** Encontrado por `code-review` en esta misma rama, antes de ejecutar nada: declarar `ors` por el mero hecho de que la columna exista permite un paquete con **cero filas** —una base cuyas rutas fueran todas `tomtom` o `unknown`, que es el valor por defecto de `database.py:113` y el que `migration.py:85` puso en las filas heredadas— que pasaría por íntegro, afirmaría «rutas solo de ORS» y dejaría `tiempo_viaje_prom = NaN` en las siete zonas; `fit_predict` descartaría entonces la accesibilidad por ser toda NaN y **el resultado oficial se escribiría con un modelo que nunca vio un tiempo de viaje**, sin un solo aviso. Se fija: **el paquete declara `ors` solo si el filtro se aplicó y la tabla resultante no queda vacía**, y la ejecución oficial se detiene antes de entrenar en cualquier otro caso. Detenerse es lo correcto y no es excesivo: el protocolo fija la accesibilidad como variable, así que correr sin ella no sería la comparación preregistrada.

Consecuencias declaradas: (i) las cifras de la fase 1 se calcularon con la tabla mezclada y **no se recalculan**, así que no son comparables celda a celda con las de aquí; (ii) el cambio afecta por igual a los tres candidatos y a todas las líneas base, luego **no favorece a ninguno**; (iii) ✅ **Resuelto el 24-dic-2026 en el bloque 5** (`src/location_scoring.py:204`, ahora filtra a `ors`; ver [`ANALITICA_MOVILIDAD.md`](ANALITICA_MOVILIDAD.md) §3.1, que midió el mismo desplazamiento por ese otro camino y coincide **salvo en dos zonas, que difieren en una décima**, porque la tabla creció entre las dos mediciones). Lo que sigue era el estado de entonces: `src/location_scoring.py` llegaba a esta tabla por otra vía (`zone_accessibility` → `get_all_routes_statistics`, que filtraba solo por fecha) y **no filtraba por fuente**: eso era del bloque 5 punto 4, no de aquí, y quedó anotado como pendiente. Las referencias por línea de la redacción original (`location_scoring.py:193-198` → `database.py:771-785`) ya no valen y se sustituyen por los nombres de función, que no caducan.

**Objetivo y población.** El conteo de locales de la categoría en la celda, para las **dos categorías con datos suficientes** (`food_drink` y `business`), sobre las celdas activas de la rejilla de 250 m. Una ejecución por categoría. Son los mismos objetivo y población que la fase 1: **no se redefinen aquí**.

**Se ejecuta CON el contexto de la fase 1b, y esto hay que declararlo porque cambia la lista de líneas base.** `tools/validate_location_model.py:88-90` no se comporta igual según el paquete traiga o no la tabla `osm_context`: con contexto **añade** a las variables `edificio`, `alojamiento`, `transporte` e `industria` (en celda, anillo 1 y anillo 2), **suma una quinta línea base** (`solo_edificios`) y **evalúa además `boosting_poi`**, el mismo boosting sin las variables de contexto. Se fija: **con contexto**, porque es como se generó el panorama publicado (`"con_contexto": true`) y porque `solo_edificios` es una línea base **más exigente**, no más blanda: la densidad de edificios es un buen proxy de superficie construida y pone el listón más alto a los tres candidatos.

**Variables.** Las que el código construye con contexto (`src/ml/features.py:87-90`): conteos **por categoría y por categoría de contexto** en la celda, el anillo 1 y el anillo 2 —tres columnas **disjuntas y sin ponderar**—, más distancia al centro de zona, población suavizada y accesibilidad. **Control de fuga, sin cambios:** al modelar la categoría X, X no entra en ninguna de las tres columnas (`features.py:87`, `exclude=target`). **No se añade ni se quita ninguna variable a mano**, salvo el filtro de fuente de arriba: si se tocaran las variables, la comparación mediría dos cosas a la vez.

**Candidatos (tres, con los hiperparámetros fijados aquí).**
- **`boosting`** — `HistGradientBoostingRegressor(loss="poisson", learning_rate=0,05, max_iter=200, max_depth=3, min_samples_leaf=20, l2_regularization=1,0, early_stopping=False)`. **Tal cual está hoy** (`models.py:88-99`): no se reajusta nada.
- **`mlp`** — `MLPRegressor(hidden_layer_sizes=(32,16), alpha=1e-2, learning_rate_init=1e-3, max_iter=600, early_stopping=True, validation_fraction=0,15, n_iter_no_change=20)`, 3 semillas promediadas, sobre `log(1+y)` estandarizado y deshecho con `expm1`. **Tal cual está hoy** (`models.py:102-123`).
- **`arbol`** (nuevo) — `DecisionTreeRegressor(criterion="poisson", min_samples_leaf=20, random_state=` la semilla de la repetición `)`. `criterion="poisson"` está disponible en la versión fijada (scikit-learn 1.9.0, comprobado) y es **la misma familia de pérdida** que el boosting y que la métrica, de modo que la comparación no mezcla objetivos. `min_samples_leaf=20` se iguala al del boosting a propósito.

**La ventaja que se le concede al árbol, declarada.** El árbol —y **solo** el árbol— elige su `max_depth` por **validación cruzada dentro del entrenamiento**, sobre la rejilla `{2, 3, 4, 5, 6, 8}`, con el criterio de **menor desviación de Poisson**. Los otros dos candidatos van con hiperparámetros fijos. Esto es deliberado y asimétrico: si aun con esa ventaja el árbol pierde, el resultado es más fuerte; si gana, hay que decir que ganó con una ventaja que los otros no tuvieron. **La CV interna es por bloques** (bloques de ~1 km, restringidos a las filas de entrenamiento, 5 pliegues): una CV al azar elegiría un árbol más profundo de lo que el espacio permite y desperdiciaría la ventaja. **Precisión añadida el 23-dic-2026, antes de escribir el código y sin haber ejecutado nada** (el commit `ebe2194` ya fijaba el resto): los bloques de la CV interna son los **desplazados de esa repetición**, los mismos que definen el pliegue exterior, **no** los de la cuadrícula sin desplazar. Con los desplazados, cada grupo de la CV interna es un subconjunto de un bloque de entrenamiento y ningún bloque queda partido entre entrenamiento y prueba; con los otros, los grupos se fragmentarían contra una cuadrícula distinta de la que hizo el corte. La cuadrícula **sin desplazar** se sigue usando para el **bootstrap**, como en §3.M. La CV interna **nunca ve el pliegue de prueba**; esto exige pasar las etiquetas de bloque a `fit_predict`, que hoy no las recibe (ver «cambios de código» abajo).

**Líneas base: cinco, no cuatro.** Las cuatro de `models.BASELINES` (media constante, solo distancia al centro, solo población, solo densidad) **más `solo_edificios`**, que la herramienta añade al correr con contexto y que **entra en `decide()`** (`validate_location_model.py:90,95`). La «mejor línea base» se elige entre las cinco. **`boosting_poi` NO es un candidato**: es un **descriptivo** que responde a «¿aporta algo el contexto?» comparándolo con `boosting` (`validate_location_model.py:96`), no entra en la corrección por multiplicidad y no puede ganar nada.

**Validación.** La que ya está implementada y probada (`src/ml/validation.py:87-126`, `tests/test_ml_validation.py`), sin tocar: **10 repeticiones**, en cada una la cuadrícula de bloques de ~1 km (`BLOCK_CELLS = 4` celdas de 250 m) se **desplaza al azar** y los bloques se reparten al azar en **5 pliegues**; semilla base **0**, y la repetición `r` usa `0 + r`, que es el `random_state` del boosting (`models.py:96`) y será el del árbol. **El MLP no usa esa semilla**: sus tres redes van con `random_state = r*100 + k`, con `k = 0, 1, 2` (`models.py:119`). Se deja **exactamente como está** —no se unifica— porque cambiarlo alteraría al MLP justo en la comparación en la que se le mide.

**Métrica.** **Desviación de Poisson media por celda**, calculada **en cada repetición por separado** y promediada después (`deviance_per_cell`). **No se promedian las predicciones** entre repeticiones: convertiría a cada candidato en un conjunto de modelos y favorecería al de más varianza. Spearman y acierto en las 50 mejores celdas se publican como **descriptivos**, y no deciden nada.

**Intervalos y multiplicidad.** Bootstrap de **bloques enteros** con reemplazo (cuadrícula **sin desplazar**), **2.000 réplicas, semilla 0**. Hay **tres candidatos**, así que cada intervalo es del **98,33 %** (Bonferroni, 1 − 0,05/3). Hoy `decide()` llama a `block_bootstrap_mean` **sin pasar `nivel`** y queda clavado al 95 %: hace falta el parámetro (ver abajo). La **mejor línea base** es la de menor desviación media, elegida **una sola vez** con todos los datos y **antes** del remuestreo, y no se reelige en cada réplica.

**Regla de decisión (fijada ya, en este orden).**
1. **Primaria, la que ya existe** (`decide()`): para cada candidato, la diferencia de desviación por celda contra la mejor línea base. Veredicto **`mejora`** si el límite superior del IC < 0, **`peor`** si el inferior > 0, **`indistinguible`** si el intervalo contiene el 0. **Ganador = el de menor desviación media entre los que `mejoran`**; si ninguno mejora, **no se publica ML** y la pantalla no cambia, como en la fase 1.
2. **Criterio de empate, preregistrado y este es el punto del bloque.** El árbol se adopta si cumple **las dos** condiciones: **(a)** el propio árbol es **`mejora`** contra la mejor línea base, el mismo listón que cualquier candidato; **y (b)** la comparación **pareada** árbol-contra-ganador (`compare_models`, mismo bootstrap y mismo nivel) da `indistinguible` o `mejora`, es decir, **no pierde** contra él.
   - **Corrección del 23-dic-2026, antes de ejecutar nada y endureciendo la regla, no aflojándola.** La primera redacción (commit `ebe2194`) pedía **solo** (b), y así implementada adoptaba el árbol por ser indistinguible del ganador **aunque el árbol no hubiera superado a ninguna línea base trivial**. Eso habría publicado un modelo no demostrado mejor que algo trivial, que es exactamente el error que la fase 1 y la fase 4 ya pagaron («mejor que el azar no basta si algo trivial ya lo explica», §3.M). Se añade (a). Se corrige ahora porque **no se ha ejecutado ninguna comparación**: hacerlo después de ver un resultado sería elegir la regla que conviene. El argumento se declara **antes** de ver nada: el producto del TFM es una recomendación que hay que justificar ante un cliente, y un modelo que se puede leer vale más que una ganancia que no se distingue del ruido. Si el árbol da `peor` contra el ganador, **no se adopta**, y el TFM publica **cuánto** cuesta la legibilidad, que es la respuesta a *«analizar qué tanto compensa»*.
3. **Si el árbol se adopta**, el cambio de artefacto (`data/ml/` y su manifiesto con sha256) va en un **PR aparte** con su propia revisión.

**Una sola ejecución.** `python tools/validate_location_model.py --db <paquete>` **con el paquete verificado pasado explícitamente**: sin `--db` la herramienta lee `data/mobility.db`, la base completa y viva (`validate_location_model.py:46,206-210`), que es justo lo que el protocolo quiere evitar. Por defecto recorre las dos categorías, así que no hace falta `--target` salvo para repetir una sola. El resultado se guarda en `docs/RESULTADO_ARBOL_CONTRA_RED.json` (agregados: desviación media y sd por modelo, las comparaciones con sus IC, la profundidad elegida por el árbol en cada repetición y pliegue, el descriptivo del contexto, los sha256 de las entradas). **Si se encuentra un error, se documenta y se repite entera declarando que hubo una repetición.**

**Cambios de código que esto exige, y que se commitean ANTES de ejecutar.** La primera versión de este protocolo decía «cuatro»; al comprobarla contra el repositorio salieron **nueve**, y se listan enteros porque un protocolo que subestima lo que hay que tocar invita a improvisar a mitad:
1. `models.py` — el candidato `arbol` con `criterion="poisson"` y su CV interna de profundidad por bloques.
2. `models.CANDIDATOS` pasa a `("boosting", "mlp", "arbol")`.
3. `fit_predict` acepta las etiquetas de bloque del entrenamiento como argumento **opcional**, que solo usa el árbol (aditivo: ningún llamador existente se rompe, `models.py:126`).
4. `decide()` y `compare_models` aceptan `nivel` y lo pasan a `block_bootstrap_mean`, que ya lo soporta (`validation.py:149,178,206`).
5. La llamada nueva a `compare_models` para la comparación **pareada árbol contra ganador**, con ese mismo `nivel`.
6. El filtro ORS en `inputs_bundle.py:38` y, condicionado a que la columna exista, en `data_access.py:60`.
7. Guardar `docs/RESULTADO_ARBOL_CONTRA_RED.json`: hoy la herramienta **solo imprime**, no escribe nada.
8. Registrar la **profundidad elegida** por el árbol en cada repetición y pliegue: hoy `fit_predict` devuelve solo el array de predicciones, así que hace falta una vía para sacarla.
9. El texto fijo «IC 95 %» de `validate_location_model.py:149`, que mentiría con el nivel corregido.

Igual que en §3.M v2.2, **las ambigüedades que aparezcan al escribir el código se resuelven y se commitean antes de la primera ejecución**, y no se cambian después de ver ningún resultado.

**Detalles de implementación fijados antes de ejecutar nada (v1.1, 23-dic-2026).** Al escribir el código aparecieron ocho ambigüedades que el protocolo no cubría. Se resuelven aquí, **antes de la primera ejecución** y sin haber mirado ningún resultado sobre los datos reales (los tests son sintéticos):
1. **NaN: el árbol no imputa.** Comprobado empíricamente con la versión fijada (scikit-learn 1.9.0): `DecisionTreeRegressor(criterion="poisson")` **acepta NaN de forma nativa**, también cuando aparecen solo en prueba o en una columna entera. Por tanto **no se envuelve en `SimpleImputer`**, a diferencia del MLP y de las líneas base lineales. Es coherente con el boosting, que tampoco imputa.
2. **Hojas de suma cero: no hay problema y `min_samples_leaf` no se toca.** Con la pérdida de Poisson, scikit-learn **descarta** la partición que dejaría una hoja de suma 0 en vez de fallar (medido: ante un escalón 0/3 mueve el umbral para meter un positivo en esa hoja). Solo lanza `ValueError` si **todo** el `y` de entrenamiento es 0 o hay negativos, que no puede pasar con conteos.
3. **La desviación de la CV interna se promedia por celda** sobre todas las predicciones fuera de pliegue, **no** como media de las medias por pliegue (los pliegues no tienen el mismo tamaño y la media de medias les daría peso igual).
4. **Empate de profundidades: gana la menor.** Si dos profundidades dan la misma desviación —por ejemplo porque la más profunda produce el mismo árbol—, se registra y se usa la **menor**, que es la más legible, que es lo que este bloque defiende.
5. **Los pliegues internos** se reparten con `assign_folds` y `default_rng(` semilla de la repetición `)`, el mismo mecanismo que los exteriores.
6. **Sin bloques utilizables** (ninguno o uno solo) **no hay CV interna**: el árbol usa **profundidad 3**, la misma del boosting, y el resultado queda marcado con `cv_interna: false`. No se improvisa un valor al ejecutar.
7. **Alcance real de la rejilla de profundidades.** Medido en sintético con `min_samples_leaf=20`: la profundidad máxima alcanzable fue 6 con 400 filas, 7 con 900 y 8 con 1.100; como la CV interna entrena con menos filas, **8 puede no alcanzarse nunca**. **La rejilla no se cambia** (está preregistrada); el resultado guarda tanto la profundidad **pedida** como la **real**, para que se vea si el tope fue inalcanzable.
8. **El descriptivo del contexto se queda al 95 %**, porque no entra en la corrección por multiplicidad, y se imprime y se guarda declarando ese nivel.

**El paquete debe declarar que está filtrado, o la limpieza no es verificable.** Un paquete construido **antes** de este cambio lleva las rutas mezcladas con TomTom y `verify_bundle` lo daría por íntegro, porque nada en el manifiesto dice si se filtró. Se fija: el manifiesto del paquete **registra la fuente de rutas usada**, y la ejecución oficial **exige** que diga `ors`. Sin esa clave, un paquete viejo y uno limpio son indistinguibles, y la afirmación de licencia del TFM no se podría comprobar. Es el mismo razonamiento que el ancla externa de §3.M.

**La puerta del resultado oficial exige el protocolo entero, no solo los datos.** Un preregistro que el código no hace cumplir es una declaración de intenciones. Por eso el archivo oficial `docs/RESULTADO_ARBOL_CONTRA_RED.json` **solo se escribe** si se cumple todo a la vez: paquete de entrada verificado, con su propio contexto, los **dos** objetivos, el manifiesto declarando `ors`, **tiempos de viaje presentes en las siete zonas**, **población por zona presente** (misma razón que los tiempos de viaje), y los parámetros preregistrados **en sus valores exactos** (10 repeticiones, 5 pliegues, 2.000 réplicas, semilla 0, k = 50). Si falta cualquiera, la herramienta **sale antes de entrenar**, dice qué falta y **no pisa** el archivo existente. Sin esta puerta, una pasada con `--repeats 2` podría escribir el resultado «oficial», que es exactamente el agujero que el protocolo pretende cerrar.

**Por qué se exigen las SIETE zonas y no «algún dato».** Las dos variables de zona se suavizan con el mismo núcleo gaussiano (`features._kernel_zonas`), y ese núcleo **omite las zonas sin valor y renormaliza los pesos** (`features.py:53-54,64-66`). La consecuencia es peor que un hueco: con una zona ausente, `pob_suavizada` y `tiempo_viaje_suavizado` **no quedan NaN**, sino que pasan a ser la media ponderada de **las zonas restantes** —valores distintos, en todas las celdas, sin un solo aviso—. Solo si faltan **todas** las zonas sale NaN, y es entonces cuando `fit_predict` descarta la columna entera, también en silencio (`models.py:132-134`). Es decir: exigir «alguna población» cubriría únicamente el caso extremo y dejaría pasar el frecuente. Por eso la puerta exige **las siete**, y por eso se exige para las dos variables. Una entrada incompleta aquí no produce un error: produce **una comparación distinta de la preregistrada que se parece a la buena**. Ante eso, parar.

Comprobado en solo lectura sobre `data/mobility.db` y sin entrenar nada: **las siete zonas tienen población** (fuente fechada en 2026), así que esta condición no bloquea la ejecución oficial con los datos de hoy.

**Una segunda ejecución no sobrescribe en silencio.** Hay que pedirlo de forma explícita (`--repetir`), y el resultado nuevo **anota el sha256 y la fecha del que sustituye**: con la bandera a secas, el archivo nuevo no declararía que hubo una repetición, que es justo lo que §3.N obliga a declarar y lo que la sobrescritura silenciosa borraría.

**Efecto lateral declarado en `tools/build_panorama.py`.** Esa herramienta reutiliza `run_target`, así que **desde este cambio también evalúa el árbol y decide al nivel corregido**. En este bloque **no se ejecuta** ni se regenera el panorama; si alguna vez se regenera, hereda el candidato nuevo, que es el comportamiento correcto (debe usar el mejor modelo), pero su manifiesto **no anota el nivel** y eso queda como deuda anotada, no resuelta aquí.

**Límites y sesgos declarados de antemano.** (i) Con ~560 celdas con POIs, lo esperable es que el boosting iguale o supere a los otros dos: el valor es la **comparación medida**, no que gane el árbol. (ii) El boosting y el MLP llegan con sus hiperparámetros ya ajustados sobre estos datos y el árbol no: ventaja para ellos. (iii) El árbol recibe a cambio la CV de profundidad: ventaja para él. Las dos asimetrías van en direcciones contrarias y **ninguna se corrige**, porque corregirlas exigiría reajustar los modelos antiguos con los datos a la vista. (iv) Un árbol único es inestable: árboles de repeticiones distintas pueden partir por variables distintas aunque predigan parecido, así que «legible» no es «estable», y por eso se publica la profundidad elegida en cada repetición. (v) La desviación de Poisson premia acertar en las celdas con muchos locales; el acierto en las 50 mejores dice otra cosa y por eso se publica, aunque no decida. (vi) El objetivo sigue siendo **oferta observada**, no éxito comercial: nada de esto mide si un negocio iría bien, y la conclusión tiene que decirlo.

**Qué se publica y qué no.** Se versionan solo agregados (la tabla de resultados con IC, las profundidades elegidas, el manifiesto con hashes). **No** se versionan predicciones por celda. La conclusión se escribe **en los dos sentidos** —si el árbol pierde, por qué y cuánto; si empata o gana, se adopta— y se redacta **antes** de mirar el resultado en lo que se pueda.

#### Resultado de la ejecución única (24-dic-2026)

**Antes de nada, sobre el texto de arriba.** Todo el protocolo anterior se deja **tal como se commiteó antes de ejecutar** (commits `ebe2194`…`db8ae87`, PR #108), incluidos sus números de línea, varios de los cuales **se movieron con ese mismo PR** y hoy no apuntan donde decían. No se corrigen: retocar el preregistro después de ver el resultado es lo que el método prohíbe, aunque el retoque fuera cosmético, y `git diff` tiene que poder mostrar que no se tocó. Las referencias **vigentes** están en la ficha de modelos de §B, que sí se actualiza.

**Procedencia.** `docs/RESULTADO_ARBOL_CONTRA_RED.json`, escrito por la única ejecución (`repeticiones_anteriores: []`). Entrada: paquete `sha256 3f8ff1df04b1e33b6031fa834e4464ad514fd7088206e1c2be6f3cfa33563e91`, creado el 2026-12-24T03:49:41Z sobre el commit `e611141` (el de este protocolo, ya fusionado), con `rutas.fuente = ors` y contexto propio; anclado en `docs/HUELLA_PAQUETE_ML.json`. Ejecutado el 2026-12-24T03:52:40Z con los parámetros preregistrados exactos (10 repeticiones, 5 pliegues, 2.000 réplicas, semilla 0, k = 50) sobre 1.143 celdas activas. scikit-learn 1.9.0, pandas 3.0.3, numpy 2.4.6.

**Desviación de Poisson media por celda** (menor es mejor); diferencia contra la mejor línea base, que en los dos objetivos fue `solo_densidad`, con IC del **98,33 %**:

| | `food_drink` | | | `business` | | |
|---|---|---|---|---|---|---|
| **modelo** | **desv.** | **± sd** | **vs. base (IC 98,33 %)** | **desv.** | **± sd** | **vs. base (IC 98,33 %)** |
| `boosting` | 1,564 | 0,131 | −0,104 [−0,504, +0,288] indist. | 2,250 | 0,076 | −0,276 [−0,560, +0,024] indist. |
| `solo_densidad` (base) | 1,667 | 0,049 | — | 2,527 | 0,060 | — |
| **`arbol`** | **1,991** | **0,058** | **+0,324 [−0,106, +0,875] indist.** | **2,657** | **0,116** | **+0,131 [−0,179, +0,395] indist.** |
| `mlp` | 2,217 | 0,623 | +0,550 [−0,290, +1,934] indist. | 4,075 | 0,719 | +1,548 [−0,076, +5,122] indist. |
| `solo_edificios` | 3,845 | 0,103 | — | 4,429 | 0,094 | — |
| `solo_distancia` | 3,454 | 0,073 | — | 4,600 | 0,046 | — |
| `solo_poblacion` | 4,527 | 0,053 | — | 5,328 | 0,049 | — |
| `media` | 4,659 | 0,056 | — | 5,292 | 0,036 | — |
| `boosting_poi` (descr.) | 1,623 | 0,103 | — | 2,371 | 0,095 | — |

**Decisión por la regla preregistrada: el árbol NO se adopta, y conviene decir por qué exactamente.** En los dos objetivos **ningún** candidato resultó `mejora` contra la mejor línea base, así que **no hay ganador** (`ganador: null`) y la condición (a) falla. La comparación **pareada árbol-contra-ganador ni siquiera se calculó** (`arbol_contra_ganador: null`): no es que el árbol perdiera un duelo, es que no había contra quién celebrarlo. Como fija la regla primaria, **no se publica puntaje de ML y la pantalla no cambia**: sigue el MCDA.

**El resultado duro no es sobre el árbol.** Es que **ninguno de los tres modelos —ni el boosting, ni la red neuronal, ni el árbol— se distingue de la densidad urbana** al nivel corregido. El mejor de los tres, el boosting, se queda en −0,104 [−0,504, +0,288] y −0,276 [−0,560, +0,024]: en `business` roza el 0 por arriba, pero lo roza. Esto **confirma** la fase 1 con datos nuevos (rutas solo de ORS y contexto redescargado) y explica por qué ninguna pantalla consume hoy el modelo de oferta esperada (§B): no porque falte integrarlo, sino porque **no está demostrado que aporte sobre algo trivial**.

**Cuánto cuesta la legibilidad, que era la pregunta.** Contra el mejor modelo, el árbol cuesta **+0,428** de desviación por celda en `food_drink` (+27,4 % relativo) y **+0,407** en `business` (+18,1 %). Son **diferencias de medias, descriptivas y sin intervalo**: el bootstrap pareado contra el boosting no está preregistrado y no se calcula a posteriori para no elegir la prueba después de ver los números.

**Los descriptivos preregistrados, que no deciden pero sí matizan.** El protocolo los fija como publicables y el límite (v) avisa de antemano de que el acierto en las 50 mejores celdas «dice otra cosa»: dicho eso, hay que enseñarlos aunque incomoden.

| | `food_drink` | | `business` | |
|---|---|---|---|---|
| **modelo** | **Spearman** | **acierto@50** | **Spearman** | **acierto@50** |
| `boosting` | 0,573 | 0,550 | 0,618 | 0,530 |
| `solo_densidad` (base) | 0,539 | 0,520 | 0,549 | 0,512 |
| **`arbol`** | **0,529** | **0,474** | **0,525** | **0,456** |
| `mlp` | 0,527 | **0,570** | 0,609 | 0,532 |
| `boosting_poi` (descr.) | 0,542 | 0,534 | 0,567 | 0,558 |
| `solo_edificios` | 0,345 | 0,222 | 0,399 | 0,140 |
| `solo_distancia` | 0,331 | 0,298 | 0,249 | 0,232 |
| `solo_poblacion` | 0,104 | 0,036 | 0,020 | 0,036 |
| `media` | −0,070 | 0,002 | −0,082 | 0,002 |

**El árbol puede sustituir a la red, pero no «sin perder nada»: depende de qué se mida, y hay que decirlo entero.** En la métrica **que decide** —desviación de Poisson— el árbol gana al `mlp` en los dos objetivos (1,991 vs 2,217 y 2,657 vs 4,075), y en **estabilidad** gana de calle: **desviación típica** de la desviación entre repeticiones 0,058 vs 0,623 y 0,116 vs 0,719, es decir **~11× y ~6× menos dispersión medida en sd** (en varianza serían ~117× y ~39×, pero la cifra que se publica es la sd, que es lo que trae el JSON). Pero en los **dos descriptivos** el `mlp` queda por delante del árbol en `business` (Spearman 0,609 vs 0,525; acierto@50 0,532 vs 0,456), y en `food_drink` el `mlp` tiene **el mejor acierto@50 de los nueve modelos** (0,570, por encima incluso del boosting). O sea: el `mlp` es el peor de los tres **en desviación de Poisson**, no en todo. Así que la frase defendible es más larga y menos vistosa: **el árbol sustituye a la red en la métrica con la que este TFM decide y la mejora mucho en estabilidad, pero no en ordenar las celdas ni en acertar las 50 mejores; y como no se adopta ninguno, la sustitución no llega a ocurrir.** Ninguna de estas comparaciones entre candidatos tiene intervalo pareado: no estaban preregistradas y no se calculan a posteriori.

**Profundidades elegidas (la ventaja que se le concedió).** La CV interna funcionó en **los 100 pliegues** de los dos objetivos (`cv_interna: true` en todos): el respaldo de profundidad 3 **nunca** se usó. Elegidas: en `food_drink` media **3,92**, moda 4 (28 de 50 pliegues), rango 2–6; en `business` media **4,56**, modas 4 (20) y 5 (19), rango 2–6. **La profundidad 8 no se eligió nunca**, y `profundidad_real == profundidad` en los 100 pliegues, así que el tope de la rejilla **no se quedó corto por inalcanzable** (la duda del punto 7 de la v1.1): simplemente nunca fue la mejor. El rango 2–6 entre pliegues del mismo objetivo **confirma el límite (iv) declarado de antemano**: legible no es estable, y un árbol que cambia de profundidad de 2 a 6 según el corte espacial no se puede presentar al cliente como «la regla».

**El contexto de la fase 1b sigue sin aportar de forma distinguible**, coherente con §3.H: `boosting` con contexto menos `boosting_poi` da −0,060 [−0,254, +0,125] y −0,121 [−0,261, +0,019] (IC 95 %, descriptivo, no entra en la corrección por multiplicidad). Va en la dirección buena en los dos y en ninguno se separa del 0.

**El límite (i) declarado de antemano acertó.** Se escribió «con ~560 celdas con POIs, lo esperable es que el boosting iguale o supere a los otros dos»: lo superó en los dos objetivos. Que la predicción previa se cumpla no valida el método —el método vale por haberse fijado antes—, pero conviene anotarlo porque la alternativa, haber acertado por casualidad tras elegir la regla a posteriori, es justo lo que el preregistro impide.

**Tres desviaciones del protocolo, declaradas.** Ninguna afecta a qué candidato gana —las tres actúan igual sobre los tres—, pero el protocolo obliga a decirlas:
1. **El ancla de datos se escribió con la ejecución ya en marcha**, no antes como dice «Datos y congelación». El `sha256` del paquete se calculó, se verificó con `verify_bundle` y se imprimió **antes** de lanzar nada, y `docs/HUELLA_PAQUETE_ML.json` solo lo transcribe; pero el orden no fue el que el protocolo pide.
2. **`procedencia.commit` quedó `e611141+`**, con el `+` que marca cambios sin confirmar. Los únicos eran los dos archivos nuevos de `docs/` (el ancla y el propio resultado). La comprobación reproducible es **`git diff develop -- src tools`**, que está **vacío**: el código que corrió es exactamente el preregistrado y fusionado. Se acota a esos dos directorios a propósito, porque la rama **sí** toca `tests/` después de la ejecución —el commit `a61d954` añade el guardián que impide que un test pise este resultado— y un `git diff` que incluyera `tests/` saldría no vacío y haría ilegible la comprobación.
3. **El contexto de OSM se volvió a descargar el 24-dic-2026**, porque los JSON de la fase 1b (13-nov-2026) **ya no existen en la máquina**: se buscaron por todo el disco antes de decidirlo. Son 15.630 edificios, 199 alojamientos, 1.586 paradas (1.162 tras descartar las `stop_position`), 150 de industria y 2.375 polígonos de suelo residencial, de hoy y no de noviembre. Se ejecutó «con contexto», que es lo que el protocolo fija, pero **no con el mismo contexto**: las cifras de contexto de §3.H no son comparables celda a celda con estas, igual que ya se declaró para el filtro ORS. Como el contexto entra en las variables de los tres candidatos y en la línea base `solo_edificios` por igual, **no favorece a ninguno**.

**Qué queda y qué no.** No se adopta ningún modelo, así que **no hay cambio de artefacto** (`data/ml/` no se toca) ni PR de adopción: el punto 3 de la regla de decisión no se activa. Tampoco se dibuja el árbol en ninguna pantalla —dibujar las reglas de un modelo que no se publica sería presentar como explicación algo que la medición no respalda—. Lo que el TFM publica de este bloque es **la medición**: cuánto cuesta la legibilidad (+0,43 y +0,41 de desviación por celda), que el árbol gana a la red en la métrica que decide y en estabilidad **pero no en los dos descriptivos**, y que **ninguno de los tres supera todavía a la densidad urbana**.

### O. Por qué lo que se publica no es un pickle (bloque 4, paso 6 — 26-dic-2026)

El asesor lo pidió con estas palabras: «guardar los *predicts* de la red para que sea más rápida la
visualización (archivo pickle)». La respuesta tiene dos mitades y conviene no mezclarlas: **guardar para no
reentrenar, sí** —es el paso 5, y está construido—; **publicar el artefacto, no**. Y el motivo principal no es
una preferencia técnica.

**1. Un artefacto publicado de estos modelos sería una base de datos derivada.** Los modelos de la pantalla de
Modelado Predictivo se entrenan con `route_measurements` **sin filtrar fuente** (`load_modeling_data` llama a
`query_measurements`, que no tiene siquiera parámetro para ello), y `data_source` entra como variable *dummy* en
la matriz de diseño: el modelo no solo ve filas de TomTom, las usa. La cláusula **11.6.1** del portal de TomTom
prohíbe crear bases derivadas con su contenido. Esto no se decide aquí: el proyecto ya trazó esta línea una vez,
en el commit `7a841f7` (14-nov-2026), que **vació los valores** de `esperado`, `brecha_relativa`, `brecha_p10`,
`brecha_p90` y `modelo_brecha` en `data/ml/panorama.csv`. Y aquel era un caso **más débil** que este: allí se
publicaban *valores* de un modelo; aquí se publicaría *el modelo*. Ver
[`ANALITICA_MOVILIDAD.md`](ANALITICA_MOVILIDAD.md) §2.3 y [`DATOS_Y_LICENCIAS.md`](DATOS_Y_LICENCIAS.md).

   Dos precisiones para no afirmar de más. **Primera:** el mensaje de aquel commit da un segundo motivo además
   de la licencia —el modelo de brecha **no estaba validado**—, así que el precedente no se sostiene solo en la
   11.6.1. **Segunda:** cómo debe interpretarse esa cláusula es una de las **preguntas abiertas con el asesor**
   —están recogidas en el tercero de los avisos de [`PLAN_REUNION_ASESOR_20261220.md`](PLAN_REUNION_ASESOR_20261220.md),
   y las cuatro preguntas concretas en una nota local **fuera del control de versiones**, de modo que quien lea
   solo el repositorio no las encontrará—, así que lo que aquí se afirma no es «la 11.6.1 prohíbe esto», sino
   algo más modesto y más defendible: es la interpretación que este proyecto **ya aplicó una vez a su costa**, y
   mientras la consulta siga abierta se mantiene la lectura conservadora. Si la respuesta la relaja, lo que
   cambia es qué se puede publicar; nada de lo construido en el paso 5 depende de ello, porque no versiona nada.

**2. Un pickle ejecuta código al cargarse.** `pickle.load` no lee datos: instancia lo que el archivo le diga.
Versionar uno en un repositorio **público** es publicar un ejecutable en un sitio donde cualquiera puede
proponer su sustitución por un PR o servir una copia desde un *fork*. Para este proyecto el riesgo no es
hipotético: ya tuvo que **reescribir su historia de git** por datos de terceros (12-13 de noviembre de 2026), y
todavía hoy arrastra una credencial ajena accesible desde el historial de GitHub.

**3. Un pickle de scikit-learn depende de la versión exacta que lo escribió.** Está dicho ya en dos sitios del
proyecto —la cabecera de `src/ml/text_classifier.py` y §I de este mismo documento («no se mueven `.pkl`, que
dependerían de la versión de scikit-learn del dashboard»)—, y hay una cicatriz que lo respalda: la cadena
`starlette` de los PR #106 y #107 demuestra lo que cuesta una dependencia que cambia debajo sin que ningún
archivo del repositorio cambie. Un pickle convierte esa clase de fallo en **silencioso**: carga, y lo que sale
puede no ser lo que se guardó.

**4. Un pickle es opaco: no se revisa ni se *diferencia*.** La columna vertebral de este TFM es la
reproducibilidad. Un artefacto que nadie puede leer es un artefacto que nadie puede comprobar, y eso vale tanto
para un tribunal como para quien herede el repositorio.

**Lo que el proyecto hace en su lugar, y está demostrado, no afirmado.** Tres precedentes, por orden de cercanía:

| Artefacto | Formato | Qué lo hace comprobable |
|---|---|---|
| `data/ml/text_classifier.json` | JSON (vocabulario, `idf`, coeficientes, intercepto) | Inferencia en **numpy puro** (`src/ml/text_classifier.py`), y **dos tests que lo convierten en demostración**: `test_las_probabilidades_coinciden_con_scikit_learn_en_todas_las_frases` (error < 1e-9) y `test_el_modulo_de_inferencia_no_importa_scikit_learn`, que **ejecuta la inferencia en un subproceso y falla si scikit-learn aparece después entre los módulos cargados**. El nombre dice «módulo» por herencia: hasta el 26-dic-2026 solo comprobaba la importación, y con eso la afirmación de este párrafo era un sobreclaim que el QA independiente destapó. Se reforzó el test en vez de rebajar la frase |
| `data/ml/panorama.csv` y `cell_counts.csv` | CSV + manifiesto con sha256 | `verify_outputs` (`src/ml/panorama.py`) comprueba formato, existencia y hash, y `read_panorama` **se niega a leer** si algo no cuadra |
| Paquete de entrada del ML (§I) | SQLite + manifiesto | `tools/export_ml_inputs.py --verify` lo comprueba en la máquina de entrenamiento, sin la base; el entrenamiento se detiene si no coincide |

Los tres comparten la forma: **archivo + sha256 + procedencia**, y un lector que prefiere negarse a leer antes
que leer algo que no es lo que dice ser. La **fecha** no está en los tres —el manifiesto del clasificador de
texto no la lleva—, y conviene no redondear la frase a costa de un detalle comprobable.

**Dónde sí vale un pickle, y es lo que el paso 5 construyó:** como **caché local descartable**, fuera del
control de versiones —lo que `.gitignore` y `.dockerignore` ignoran son **patrones** dentro de `models/` y
`src/models/trained/` (los `.pkl`, sus manifiestos y sus temporales), no las carpetas—, y con **la procedencia
dentro del propio archivo**: el artefacto es un solo fichero con una cabecera que lleva el manifiesto y el
sha256 de todo lo que va detrás, de modo que **publicar el modelo** es un único `os.replace`, precedido de `flush` y
`fsync`, y un corte no deja el modelo anterior destruido: o queda el nuevo o queda el viejo entero, nunca uno a
medias. Hay un segundo renombrado, el de la copia legible, y ese no lleva `fsync`: un corte ahí deja la copia
rancia, que es una nota y no invalida el modelo. Tres matices que conviene no callar, porque el primero se midió,
el segundo depende de dónde se mida y el tercero no se ha comprobado: el `fsync` cuesta entre
0,03 y 0,2 s **medido a través del montaje de Docker que usa la app**, que es aceptable para algo que solo ocurre
al entrenar; sobre NTFS local, en cambio, cuesta un orden de magnitud menos, así que la cifra no es una propiedad
del `fsync` sino de ese montaje; y la garantía depende de que el sistema de archivos lo cumpla, cosa que **no se
ha comprobado** cortando la corriente. La carpeta en sí no se sincroniza, así que un corte justo después de guardar
puede devolver el modelo anterior en vez del nuevo. La copia legible que queda al lado es informativa: si falta o está
rancia, se anota y el modelo se sigue usando, porque quien manda es la cabecera. Conviene decir con precisión
qué arregla eso y qué no: **no hace portable el pickle** —sigue atado a su versión de scikit-learn— sino
**auditable**. El desajuste de versión, o un artefacto escrito por otra versión del código,
dejan de ser una excepción a mitad de pantalla y pasan a ser una negativa que dice por qué —y conviene acotar
hasta dónde llega eso, porque el QA independiente lo midió sustituyendo funciones una a una: la huella ve la
preparación de variables, el objetivo, el umbral, el estimador y sus hiperparámetros, pero **no** ve
`_fit_classification`, `_fit_regression`, `_matriz_del_modelo`, `_categorias`, `_filas_de_evaluacion`,
`_particion_cronologica` ni `load_modeling_data`, y los *ensembles* y los modelos simples **no llevan esquema en
absoluto**—; y la antigüedad del
modelo deja de ser invisible, que era el riesgo de verdad de guardar predicciones: una pantalla que enseña un
modelo de hace semanas junto a datos de hoy **sin avisar**.

**El límite honesto, para no vender el manifiesto como lo que no es:** ese pickle local sigue ejecutando código
al cargarse, y la comprobación **no es una firma**. El sha256 de la cabecera detecta que el modelo se ha
alterado, incluso sin cambiar de longitud; lo que no detecta es a quien reescriba **el archivo entero**,
cabecera incluida. Lo que lo hace aceptable no es el manifiesto, es que lo produce la propia máquina con las
herramientas del repositorio y nunca se descarga de ningún sitio. Si alguna vez hubiera que mover uno entre
máquinas, la respuesta correcta no es firmarlo: es exportarlo a JSON como el clasificador de texto, que es
precisamente el caso para el que se construyó ese precedente.

**En una frase para la reunión:** sí a guardar para no reentrenar, no a publicarlo; y lo que lo impide no es un
gusto técnico, es la misma cláusula por la que este proyecto ya retiró una vez las columnas de brecha.

### Confianza de datos por celda
Cada panorama lleva una **confianza** visible: cuántas de las tres lentes tienen datos reales, qué categoría de OSM es poco fiable en esa zona (por ejemplo, `food_drink` se ve en torno al 61 % frente a Foursquare) y cuántos POIs sustentan cada indicador. Una celda con poca información no se presenta con la misma seguridad que una bien cubierta.

## 4. Protocolo de validación (fijado antes de entrenar)

1. **Validación cruzada espacial por bloques** (bloques de ~1 km con la cuadrícula desplazada al azar en cada repetición y bloques repartidos al azar en pliegues, repetida): evita que celdas vecinas, que se parecen, inflen la métrica. La validación al azar daría números falsamente buenos.
2. **Métricas:** desviación de Poisson, correlación de Spearman entre conteo predicho y observado en bloques reservados, y acierto en las k celdas mejor clasificadas.
3. **Líneas base** que el ML debe superar: media constante; solo distancia al centro; solo población; y el MCDA actual convertido en predictor de la misma etiqueta.
4. **Criterio de éxito:** el ML mejora a la mejor línea base en la desviación de Poisson, con el intervalo de las repeticiones separado del de la línea base. **Si no, no se publica el puntaje de ML y se queda el MCDA** (resultado válido para el TFM).
5. **Contraste independiente:** el modelo se entrena **solo con OSM** y se evalúa contra los locales de **Foursquare** (411 restaurantes): ¿caen en celdas con más oferta esperada que otras? Foursquare cubre solo el 15 % de lo que ve OSM, así que es un contraste parcial.
6. **Revisión de cordura:** las mayores brechas no deben caer en celdas sin edificios ni población (mar, zonas industriales). Es el motivo de la fase 1b.

## 5. Fases (un PR por fase, como hasta ahora)

| Fase | Entregable | Depende de |
|---|---|---|
| 0 | **Hecha (PR #38).** Rejilla y variables (`src/ml/`), con tests y control de fuga; **perfiles de negocio por defecto** (sección E) y los indicadores de las tres lentes con los datos que ya hay; **tabla precalculada celda × subcategoría de OSM** (base del recálculo al ajustar el perfil); medición de cuánto varía cada lente entre celdas | — |
| 1 | **Hecha (PR #39).** Modelos de oferta (boosting y MLP) + `tools/validate_location_model.py` (validación espacial reproducible, como `validate_forecast.py`); resultado en la sección 3.G: **ningún candidato supera a la densidad con claridad, no se publica puntaje de ML** | 0 |
| 1b | **Hecha (PR #40).** Edificios, alojamiento turístico, paradas de transporte e industria/mayoristas descargados de Overpass (`tools/download_osm_context.py`, a archivos fuera de la base) y cargados desde `src/ml/osm_context.py`. Resultado en la sección 3.H: residentes y turistas ya tienen datos; **el contexto no cambia la decisión de la fase 1**; los mayoristas siguen sin datos (solo hay uno) | descarga autorizada |
| 1c | **Hecha (PR #41).** Entrenamiento en otra máquina (sección 3.I): paquete de entrada de ~1 MB con manifiesto y verificación (`tools/export_ml_inputs.py`), `--db` acepta el paquete, `requirements-ml.txt` con versiones exactas y convención de salida (tablas con procedencia, sin `.pkl`) | 1b |
| 2a | **Hecha (PR #42).** Tabla precalculada de panoramas por celda (tres lentes, percentiles, confianza y brecha exploratoria etiquetada), conteos para recalcular con otro perfil y manifiesto: `src/ml/panorama.py` y `tools/build_panorama.py` (sección 3.J). Sin interfaz | 1c |
| 2b | **Hecha (PR #43).** Interfaz (sección 3.K): mapa de calor y ficha por celda en Recomendación, **con los controles de perfil ajustable** (a quién vendes, qué es competencia, qué proveedores) y la indicación del perfil usado; el MCDA se conserva como respaldo y para las otras 5 categorías. Tests de pantalla del recálculo al cambiar el perfil y del aviso de que el modelo aprendido no cambia | 2a |
| 3 | **Hecha (PR #44) y repetida (PR #71).** Clasificador de texto comparado con las palabras clave: la primera evaluación (sección 3.L) **no lo adopta**; la repetición con un conjunto escrito por Codex y etiquetado a ciegas (3.L2) **sí adopta el híbrido** (+9,4 puntos de exactitud, 6,2 % frente a 5,7 % de respuestas equivocadas), **conectado a Recomendación en el PR #72** (palabras clave primero, el modelo solo si se abstienen, lectura del modelo indicada con su confianza y categoría corregible por el usuario). La primera evaluación no lo adoptó por tener más respuestas equivocadas que las palabras clave. | — |
| 4 | **Hecha (PR #73, PR #74, PR #75 y el de la validación):** riesgo de cierre exploratorio (sección 3.M). Descarga real hecha y verificada (PR #74); etiquetas y puerta cumplida (203 cierres principales en 45 bloques; PR #75); estudio ejecutado una vez con el protocolo fijado: **no se detecta señal de entorno utilizable** (AUC ≈ 0,52 con intervalos que incluyen 0,5; ningún candidato mejora la línea base). Queda como **hallazgo del TFM** y no se expone nada al usuario. | 0, descarga autorizada |
| 5 | **Hecha (PR #108, protocolo; y el de este resultado).** Árbol de decisión contra red neuronal y boosting (sección 3.N), preregistrado y ejecutado **una sola vez** sobre un paquete congelado con rutas solo de ORS. Resultado: **el árbol no se adopta**, porque **ningún** candidato —tampoco el boosting ni el MLP— se distingue de `solo_densidad` al 98,33 %. Lo medido y publicable: la legibilidad cuesta **+0,43 y +0,41** de desviación por celda frente al boosting; el árbol gana al MLP **en la métrica que decide** (desviación de Poisson, en los dos objetivos) y en estabilidad (~6-11× menos **sd** de la desviación entre repeticiones), **pero no en los dos descriptivos** (Spearman y acierto@50). No cambia ninguna pantalla. | 1c, 1b |

## 6. Riesgos y sesgos que hay que declarar en el TFM

- **Presencia ≠ éxito:** el modelo aprende dónde *hay* negocios, no dónde *prosperan*. La "brecha" supone un equilibrio de mercado que no se ha comprobado.
- **Cobertura de OSM desigual:** `food_drink` está medido en ~61 % frente a Foursquare, y el mapa creció un 52 % desde 2022. Zonas peor cartografiadas parecerán "con brecha".
- **Demanda débil:** población estimada y solo por zona hasta que haya señal de edificios (fase 1b).
- **Muestra pequeña:** 560 celdas y dos categorías con datos suficientes. Los intervalos serán anchos; hay que mostrarlos.
- **Etiquetas de cierre ruidosas:** 26 % de los "cierres plausibles" parece seguir abierto en la prueba.
- **Perfiles personalizados:** si el usuario redefine la competencia o los proveedores, el panorama cambia pero el modelo aprendido no; y un perfil muy sesgado (por ejemplo, quitar casi toda la competencia) produce un panorama más optimista sin que los datos lo respalden. Por eso el perfil usado se muestra siempre en el panorama y se avisa cuando se aparta mucho del valor por defecto.

## 7. Decisiones pendientes

1. **Resuelta para la fase 1b** (edificios, alojamiento, transporte e industria, a archivos temporales). **Resuelta también para la fase 4:** el autor autorizó el 12-nov-2026 el **estado histórico de toda el área** para las siete categorías (riesgo de cierre; la sonda inicial cubrió solo una zona). La descarga se hizo y se verificó el 13-nov-2026 (PR #74).
2. ¿Se añade **`torch`** (solo para entrenar, no en el dashboard)? El MLP de scikit-learn rindió peor y de forma inestable, en parte por no tener pérdida de Poisson (sección 3.G); una red con esa pérdida es la comparación justa que falta, pero es una dependencia pesada para un resultado que probablemente siga sin superar a la densidad.
3. **Aplicado:** el criterio de éxito de la sección 4 se aplicó tal como estaba fijado y dio un resultado negativo (no se publica puntaje de ML). Queda por decidir qué hacer con la brecha de oferta en la fase 2: (a) no mostrarla, (b) mostrarla etiquetada como **exploratoria** junto a las lentes explícitas, o (c) esperar a la fase 1b.
4. **Resuelta (sección 3.L2):** las 200 frases de evaluación las escribió Codex con etiquetado ciego. Antes: ¿quién escribe las **~200 frases de evaluación** del clasificador de texto? Idealmente alguien que conozca el lenguaje real de los usuarios; yo puedo proponer un borrador.
5. ¿Quién **revisa los valores por defecto de los perfiles de negocio** (sección E)? Ya no es crítico, porque el usuario puede corregirlos; basta con que alguien con criterio de negocio los repase una vez: el propio autor, su tutor o una persona con experiencia en el sector. Yo preparo el borrador completo. Si no hay revisión externa, el TFM debe decir que son criterio del autor.
6. ¿Qué **umbral** de desviación del perfil por defecto activa el aviso al usuario (por ejemplo, quitar más de la mitad de los elementos de competencia)? Propongo empezar en la mitad y ajustarlo con las primeras pruebas.
