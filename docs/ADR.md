# Architecture Decision Records (ADR) — hm-retail-rec

Cada decisión técnica del proyecto, con su motivo y lo que implica.
Formato: **contexto → decisión → por qué → consecuencias**. Las decisiones no se borran: si una cambia, se marca como *Reemplazada por D-XXX*.

| ID | Decisión | Fecha | Estado |
|---|---|---|---|
| D-001 | IDs naturales como texto con validación de formato | 2026-12-02 | Aceptada |
| D-002 | Claves sustitutas enteras (`customer_idx`, `article_idx`) | 2026-12-02 | Aceptada |
| D-003 | `transactions` sin clave primaria | 2026-12-02 | Aceptada |
| D-004 | Vista `v_transactions` con los IDs originales | 2026-12-02 | Aceptada |
| D-005 | Índices de `transactions` orientados a recomendación, creados tras la carga | 2026-12-02 | Aceptada |
| D-006 | Carga en streaming por lotes desde S3 (sin pasar por disco) | 2026-12-02 | Aceptada |
| D-007 | Filtros de carga parcial y protección contra carga completa accidental | 2026-12-02 | Aceptada |
| D-008 | Carga idempotente en dimensiones; modo explícito en `transactions` | 2026-12-02 | Aceptada |
| D-009 | `synchronous_commit = off` durante la carga | 2026-12-02 | Aceptada |
| D-010 | Esquema basado en la estructura pública del dataset de Kaggle | 2026-12-02 | Aceptada · verificada con S3 |
| D-011 | `colour_group_code` como texto | 2026-12-02 | Aceptada |
| D-012 | Traducción de IDs de `transactions` en el cliente (sin JOIN en RDS) | 2026-12-02 | Aceptada (modifica D-006 para `transactions`) |
| D-013 | Problema: top-12 artículos que el cliente comprará en los próximos 7 días | 2026-12-02 | Aceptada (caso de uso y ROI en discusión) |
| D-014 | Validación temporal: test = última semana, validación = 1 semana (ampliable a backtesting) | 2026-12-02 | Aceptada |
| D-015 | Métricas: MAP@12 principal + Recall@12, HitRate@12, cobertura | 2026-12-02 | Aceptada |
| D-016 | Notebooks como laboratorio → scripts para producción | 2026-12-02 | Aceptada |
| D-017 | Principio de alcance: solo lo que cambia una decisión; lo demás se aplaza | 2026-12-02 | Aceptada |
| D-018 | Barrera técnica del test: vista `transactions_dev` + usuario `hm_analyst` sin acceso al test | 2026-12-02 | Aceptada · verificada |
| D-019 | Diccionario de datos en `docs/` como guía del EDA (hipótesis de utilidad por columna) | 2026-12-02 | Aceptada (formato en construcción) |
| D-020 | Limpieza del EDA: no se borra nada; lo raro se neutraliza al calcular | 2026-12-07 | Aceptada |
| D-021 | Periodo de calentamiento de un año: ninguna fecha de corte ni cohorte antes del 2019-09-18 | 2026-12-09 | Aceptada |

---

## D-001 · IDs naturales como texto con validación de formato
- **Contexto:** `article_id` (`0108775015`) y `product_code` (`0108775`) empiezan por cero. `customer_id` es un hash hexadecimal de 64 caracteres.
- **Decisión:** `article_id VARCHAR(10)`, `product_code VARCHAR(7)`, `customer_id VARCHAR(64)`, cada uno con un `CHECK` que valida el formato exacto. El cargador rellena con `lpad` los ceros que falten.
- **Por qué:** si se guardaran como número, `0108775015` pasaría a ser `108775015`. Se perdería el cero y el ID dejaría de cruzar con otras fuentes (imágenes, submission de Kaggle…).
- **Consecuencias:** cualquier ID mal formado se rechaza al insertar, en lugar de guardarse sin avisar.

## D-002 · Claves sustitutas enteras (`customer_idx`, `article_idx`)
- **Contexto:** `transactions` tiene ~31,8 M filas y el disco de RDS es de 20 GB. Repetir en cada compra el ID de cliente de 64 caracteres ocupa mucho.
- **Decisión:** `customers` y `articles` llevan además una clave `INTEGER GENERATED ALWAYS AS IDENTITY` (número correlativo). `transactions` guarda solo esos enteros.
- **Por qué:**
  - Espacio: ~48 B/fila en vez de ~120 B. Con todo cargado, ~3,6 GB (tabla + índices) en lugar de más de 8 GB.
  - Velocidad: las búsquedas y los JOIN sobre enteros son más rápidos que sobre textos de 64 caracteres.
  - ML: los modelos de factorización (ALS, LightFM) necesitan índices enteros de fila y columna para la matriz usuario × artículo.
- **Consecuencias:** para ver los IDs originales hay que unir con las dimensiones (ver D-004). Los `idx` son internos de esta BD: no hay que exportarlos como identificador de negocio.

## D-003 · `transactions` sin clave primaria
- **Contexto:** una PK debe ser única por fila. En el dataset hay filas idénticas legítimas: el mismo cliente compra el mismo artículo, el mismo día, al mismo precio y por el mismo canal (p. ej. 2 unidades → 2 filas iguales).
- **Decisión:** no definir PK en `transactions`.
- **Alternativas descartadas:**
  - PK natural `(t_dat, customer_idx, article_idx)`: fallaría con los duplicados, o habría que eliminarlos y se perdería la información de cantidad.
  - PK artificial `BIGINT IDENTITY`: +8 B por fila y un índice extra de ~700 MB. Ninguna consulta de recomendación necesita identificar una fila concreta.
- **Consecuencias:** recargar con `--append` sobre datos ya cargados duplicaría filas. Por eso el script obliga a elegir `--replace-transactions` o `--append` (D-008). Si más adelante hace falta identificar filas (p. ej. para borrados puntuales), se puede añadir la columna identity con `ALTER TABLE`.

## D-004 · Vista `v_transactions` con los IDs originales
- **Contexto:** por D-002, `transactions` solo tiene enteros, poco legibles para una persona.
- **Decisión:** crear la vista `v_transactions`, que une `transactions` con `customers` y `articles` y muestra `customer_id` y `article_id` originales.
- **Por qué:** consultas legibles para depurar o servir recomendaciones, sin duplicar datos (una vista no ocupa espacio).
- **Consecuencias:** consultar la vista hace el JOIN en cada consulta. Para procesos pesados (entrenamiento), es mejor leer `transactions` directamente.

## D-005 · Índices de `transactions` orientados a recomendación, creados tras la carga
- **Decisión:** en `sql/indexes_post_load.sql`:
  - `(customer_idx, t_dat DESC) INCLUDE (article_idx)`: historial de un cliente, respondido solo con el índice.
  - `(article_idx, t_dat)`: popularidad y co-compras.
  - `BRIN (t_dat)`: ventanas temporales. El CSV viene ordenado por fecha, así que el BRIN ocupa KB en vez de cientos de MB.
  - Las FK hacia las dimensiones se crean `NOT VALID` y después se validan.
- **Por qué crearlos tras la carga:** mantener índices mientras se insertan millones de filas es mucho más lento que construirlos una sola vez al final.
- **Consecuencias:** con `--replace-transactions` el script borra índices y FK, carga y los recrea.

## D-006 · Carga en streaming por lotes desde S3
- **Contexto:** `transactions_train.csv` ocupa ~3,5 GB. La instancia es una db.t4g.micro (1 GB RAM, 20 GB disco).
- **Decisión:** leer el objeto de S3 como flujo y, por lotes de 200 000 filas: `COPY` a una tabla `TEMP` de staging → `INSERT … SELECT` con las transformaciones → `TRUNCATE` del staging → `COMMIT`.
- **Por qué:** ni el portátil ni RDS guardan más de un lote a la vez. No se escribe el CSV en disco local. `COPY` es la vía más rápida de carga en PostgreSQL.
- **Consecuencias:** si la carga se interrumpe, los lotes ya confirmados se quedan y el script indica desde qué fecha reanudar.
- **Modificada por D-012:** `transactions` ya no usa staging + JOIN; sigue siendo streaming por lotes con `COPY`.

## D-007 · Filtros de carga parcial y protección contra carga completa accidental
- **Decisión:** `--last-weeks`, `--last-months`, `--since`, `--until`, `--limit`. Sin filtro, el script no carga `transactions` salvo con `--all-rows`.
- **Por qué:** permite una carga inicial rápida para desarrollar. Con `--since`, el script busca por bisección (peticiones Range de S3) el byte donde empieza la ventana y no descarga los 3,5 GB.
- **Consecuencias:** la bisección asume el CSV ordenado por fecha (lo está). Si detecta desorden, desactiva el corte anticipado.

## D-008 · Carga idempotente en dimensiones; modo explícito en `transactions`
- **Decisión:** `articles` y `customers` usan `ON CONFLICT DO NOTHING`, así que se pueden recargar sin duplicar. Si `transactions` ya tiene filas, hay que elegir `--replace-transactions` (TRUNCATE + recarga) o `--append`.
- **Por qué:** `transactions` no tiene PK (D-003), así que no se pueden detectar duplicados de forma automática.
- **Limitación conocida:** al recargar, las filas de `articles`/`customers` que ya existen **no se actualizan** aunque hayan cambiado en S3; solo se añaden las nuevas. Es aceptable porque el dataset de H&M es estático. Si algún día S3 se actualiza, se cambiaría a `ON CONFLICT … DO UPDATE` (nueva decisión).

## D-009 · `synchronous_commit = off` durante la carga
- **Decisión:** se activa solo en la sesión del cargador.
- **Por qué:** acelera los COMMIT por lote.
- **Riesgo aceptado:** si RDS se cae, se pueden perder los últimos lotes confirmados (nunca corrupción). Se reanuda con `--since`.

## D-010 · Esquema basado en la estructura pública del dataset de Kaggle
- **Contexto:** el esquema se diseñó sin leer el bucket (aún no había credenciales), a partir de la estructura conocida del dataset público "H&M Personalized Fashion Recommendations".
- **Decisión:** el script valida la cabecera de cada CSV antes de cargar y aborta si no coincide con lo esperado.
- **Verificado (2026-12-02):** `--dry-run` sobre los ficheros reales. Las 3 cabeceras coinciden y no hay filas mal formadas (articles 105.542 filas, customers 1.371.980, transactions 100.000 de muestra). Revisando las primeras filas apareció D-011.

## D-011 · `colour_group_code` como texto
- **Contexto:** al revisar las filas reales de `articles.csv`, `colour_group_code` viene con cero a la izquierda (`09`). En el esquema inicial era `SMALLINT` y se habría guardado como `9`.
- **Decisión:** `colour_group_code VARCHAR(3)` (sin `CHECK` de formato, por si algún valor especial como `-1` no tiene 2 dígitos).
- **Por qué:** mantener el requisito de no perder ceros a la izquierda en los códigos. Se cambió antes de crear las tablas, así que no hubo coste.
- **Resto de códigos revisados (sin cambios)** (`product_type_no`, `department_no`, `section_no`…): vienen sin ceros a la izquierda, así que siguen siendo numéricos.

## D-012 · Traducción de IDs de `transactions` en el cliente (sin JOIN en RDS)
- **Contexto:** la prueba con 100.000 filas (paso 4a) cargó a **~2.100 filas/s**, lo que daría unas 4 h para las 31,8 M filas. Con `EXPLAIN (ANALYZE, BUFFERS)`, el JOIN tardó 22 s, de los que **16 s fueron lectura de disco**: cada `customer_id` se busca en el índice de `customers` (469 MB), las búsquedas son aleatorias y la tabla no cabe en la RAM de la db.t4g.micro (1 GB). Se repetiría en cada lote.
- **Decisión:** el script descarga **una vez** los mapas `customer_id → customer_idx` (1,37 M) y `article_id → article_idx` (105 K) a la memoria del portátil (~300 MB). Traduce cada fila en Python y hace `COPY` directo a `transactions` con los enteros. Sin staging ni JOIN en RDS.
- **Alternativas descartadas:**
  - Índice cubriente `customers (customer_id) INCLUDE (customer_idx)`: reduce lecturas pero sigue siendo acceso aleatorio a disco en cada lote.
  - Lotes más grandes: menos JOINs, pero más memoria temporal en RDS.
- **Consecuencias:**
  - RDS solo escribe; el límite pasa a ser la red y el `COPY`.
  - El portátil necesita ~300 MB de RAM extra durante la carga.
  - La normalización de IDs (`lower`, rellenar ceros con `zfill(10)`) se hace en Python en vez de en SQL. Las filas sin cliente/artículo se descartan igual que antes y se cuentan en el resumen.
  - Las restricciones `CHECK` de la tabla siguen validando canal y precio.
- **Resultado medido (100.000 filas):** de ~2.100 a **~50.000 filas/s**. Coste fijo de ~29 s al inicio para descargar los mapas.
- **Resultado en la carga completa:** 31.788.324 filas en 476 s (~70.000 filas/s), 0 descartadas. Con el método anterior habrían sido unas 4 h.

---
# Fase 1 · Problema, validación y plan de EDA

## D-013 · Problema: top-12 artículos que el cliente comprará en los próximos 7 días
- **Contexto:** 105 K artículos, 1,37 M clientes; el cliente solo ve una pequeña parte del catálogo.
- **Decisión:** para cada cliente, una lista ordenada de **12 artículos** con la mayor probabilidad de compra en los **7 días** siguientes a la fecha de corte. Es un problema de *ranking* con feedback implícito (solo compras).
- **Por qué:** la moda cambia rápido; una campaña semanal es realista; 12 artículos caben en un carrusel o email y es la formulación de Kaggle (permite compararse con una referencia pública).
- **Alternativas descartadas:** "completa el look" (no hay datos de navegación); abandono o valor del cliente (no es recomendación); recomendar sin horizonte temporal (no se puede medir).
- **Acierto:** un artículo de la lista de 12 que el cliente compró de verdad esa semana. Se cuentan artículos distintos (2 unidades del mismo = 1 acierto).
- **Limitaciones:** `price` está normalizado (no hay euros) y no hay test A/B → el impacto se mide como aciertos, no como dinero. ROI: en discusión.
- **Pendiente:** concretar el canal (email semanal / sección "Para ti" de la app) y la aproximación al ROI.

## D-014 · Validación temporal
- **Decisión:**
  - **Test** = 2020-09-16 → 2020-09-22. Se evalúa **una sola vez, al final**.
  - **Validación** = 2020-09-09 → 2020-09-15 (1 semana) para comparar modelos y ajustar.
  - **Entrenamiento** = datos ≤ 2020-09-08 (para validar). Para el test final se reentrena con todo ≤ 2020-09-15.
  - Semanas de **miércoles a martes**, alineadas con la última fecha del dataset (martes 2020-09-22), para que todas sean semanas completas de 7 días.
  - **Alternativa descartada:** semanas de lunes a domingo quitando el 21 y 22 de septiembre. Se descartó para **no perder datos** (los días más recientes) y porque en producción el modelo predice los 7 días siguientes a la fecha en que se ejecuta, empiece el día que empiece.
- **Por qué no un split aleatorio:** el modelo vería el futuro (tendencias, temporada) y las métricas saldrían infladas.
- **Por qué 1 semana de validación:** empezar simple para asentar conceptos. El código se diseña con una función por fecha de corte para poder **ampliar a backtesting** (varias semanas) más adelante.
- **Riesgo conocido:** una sola semana puede ser atípica (promociones). Se mitigará con el backtesting cuando se amplíe.
- **Reglas anti-leakage:** variables calculadas solo con datos anteriores al corte; el EDA no mira la semana de test; `customers.csv` es una foto final (fuga leve, se documenta).

## D-015 · Métricas
- **Decisión:** **MAP@12** como principal (comparable con Kaggle); además Recall@12, HitRate@12 y cobertura del catálogo.
- **Por qué varias:** MAP premia acertar y colocar arriba; HitRate es la más fácil de explicar a negocio; la cobertura detecta el "recomiendo lo mismo a todos" (sesgo de popularidad).
- **A tener en cuenta:** los valores absolutos serán bajos; lo relevante es la mejora sobre el baseline. Solo se evalúa a clientes que compran en la semana.
- **Desglose por grupo:** el MAP@12 se reporta también por separado para cada grupo de clientes según su historial. La media global mezcla los grupos y no dice cuál falla: un mismo valor global puede venir de un buen ranker con un mal fallback o de un ranker que no aprovecha el historial.
  - **Grupos** (semanas con compra antes del corte, contadas desde el inicio de los datos): **sin historial (0)**, que recibe el fallback · **poco historial (1–4)** · **historial amplio (5 o más)**. En la semana de validación pesan 7,5 % · 18,7 % · 73,8 % de los compradores (NB 02, sección 2).
  - **Por qué tres y no dos:** "con historial" mezclaría a quien compró en 1 semana con quien compró en 90; si el ranker falla con el historial corto, la media lo taparía. Con 5 semanas ya hay un historial mínimo para afinar, y los tres grupos tienen compradores suficientes para que su MAP@12 no sea ruido.
  - **Fijados antes de ver ningún resultado del modelo:** elegir los límites después permitiría escoger, aunque sea sin querer, los que hacen quedar bien al modelo. Lo que no se usa para los grupos es la recencia (cuánto hace de la última compra): entra como variable del ranker.
- **Aplazada:** "valor relativo de los aciertos" (suma del precio pagado en los artículos acertados). Es calculable, pero no cambia ninguna decisión ahora (D-017). Si se usa, será solo informativa: optimizarla sesgaría las recomendaciones hacia lo caro.

## D-016 · Notebooks como laboratorio → scripts para producción
- **Decisión:** exploración y experimentos en notebooks de Jupyter (`notebooks/`). Lo que se consolide pasa a funciones y scripts en `src/` reutilizables y ejecutables.
- **Por qué:** los notebooks son ideales para explorar y se ven en GitHub; los scripts son reproducibles, testeables y desplegables. Enseña en el portafolio que sabes pasar de prototipo a código de producción.
- **Regla:** cuando una lógica se repite en dos notebooks (p. ej. el split temporal o una métrica), se mueve a `src/`.
- **Aplicación desde el inicio (Fase 2):**
  - `src/db/connection.py` → `read_sql()`: conexión única con credenciales del `.env` (la contraseña nunca está en un notebook) y en **modo solo lectura** (desde el análisis no se puede escribir en la BD).
  - `src/config.py`: fechas del split (`VAL_START`, `TEST_START`…) en un único sitio, para que ningún notebook mire el test por un error tecleando una fecha.
- **Aplicación al cerrar la Fase 3 (2026-12-14):** la evaluación y los baselines se usan también en la Fase 4 →
  - `src/evaluacion.py`: respuesta de un corte, grupo de historial, AP@k / MAP@k y techo por artículos nuevos.
  - `src/baselines.py`: popularidad y recompra + popularidad (versiones A y B).
  - `tests/test_evaluacion.py` (pytest, sin base de datos): oráculo = 1, sin recomendaciones = 0, repetidos = error, caso a mano.
  - Los notebooks importan desde `src/`; el NB 03 reproduce las mismas cifras (0,0069 y 0,0260).

## D-017 · Principio de alcance: solo lo que cambia una decisión
- **Decisión:** cada análisis, métrica o variable debe responder a una pregunta que cambie algo del diseño o del resultado. Lo que no, se **aplaza** (se anota, no se descarta).
- **Por qué:** evitar complejidad artificial y avanzar con lo que aporta valor. Es como se prioriza en un proyecto real con tiempo limitado.
- **Aplazado por ahora:** valor relativo de los aciertos (D-015), precio estimado por artículo, RFM (entra en EDA/análisis de errores), modelo de propensión a comprar, intervalos de confianza por bootstrap (fase de evaluación).

## D-018 · Barrera técnica del test: `transactions_dev` + usuario `hm_analyst`
- **Contexto:** filtrar `t_dat < TEST_START` en cada consulta depende de no olvidarlo nunca. El sesgo de mirar el test no es consciente: la fuerza de voluntad no basta.
- **Decisión:**
  - Vista `transactions_dev` = `transactions` con `t_dat < 2020-09-16` (entrenamiento + validación).
  - Usuario PostgreSQL `hm_analyst`: `SELECT` solo en `articles`, `customers` y `transactions_dev`; **sin** acceso a `transactions` ni a `v_transactions` (una vista se ejecuta con los permisos de su dueño: concederla abriría el test); solo lectura.
  - `src/db/connection.py` usa `hm_analyst` **por defecto**; el rol `admin` (`postgres`) hay que pedirlo explícitamente y queda para la carga y la evaluación final.
  - `sql/dev_access.sql` + `src/db/setup_dev_access.py` (comprueba que la fecha del SQL coincide con `TEST_START`).
- **Alternativa descartada:** solo la vista, sin usuario restringido. Sería una norma, no una barrera: nada impediría consultar `transactions` por error.
- **Principio:** mínimo privilegio (cada uno accede solo a lo que necesita).
- **Verificado (2026-12-02):** `hm_analyst` lee `transactions_dev` (fecha máxima 2020-09-15); `transactions` y `v_transactions` → *permission denied*; escribir → rechazado.
- **Consecuencia:** la fecha de corte del test está en dos sitios (`config.py` y la vista). El script de setup los compara.

## D-019 · Diccionario de datos como guía del EDA
- **Contexto:** el EDA no debe ser "mirar todo": hay que saber qué se busca (D-017).
- **Decisión:** `docs/diccionario_datos.md`, una tabla por cada tabla de la BD. Campos: nombre, tipo, descripción, ejemplo, **utilidad para recomendar** y dudas (`TBD`, con dónde se resolverán). Se rellena de forma progresiva.
- **Por qué:** cada columna tiene una **hipótesis de utilidad** que el EDA confirma o descarta. El diccionario lo reutilizan todos los notebooks y el README.
- **Sin columna "origen / transformación":** el diccionario describe lo que ve el **analista** en la BD. El origen y las transformaciones son responsabilidad del rol de *data engineer* y ya están documentados (D-001 a D-012 y `load_from_s3.py`): es el "linaje" al que el analista acude si algo no cuadra. Separación de roles deliberada.
- **Pendiente:** cómo distinguir en la utilidad lo que es hipótesis de lo confirmado con el EDA.

## D-020 · Limpieza del EDA: no se borra nada; lo raro se neutraliza al calcular
- **Contexto:** el NB 00 encontró filas idénticas en `transactions_dev` (2.952.510 sobrantes, 9,36 %), compras extremas (hasta 569 unidades de un cliente en un día, en tienda), 15.861 clientes sin edad (1,16 %), una edad máxima de 99 y precios muy bajos (16 ventas por debajo de 0,000169).
- **Decisión:** la base de datos no se modifica (además, `hm_analyst` solo lee, D-018). Lo raro se neutraliza en la construcción del conjunto de datos (`construir(fecha_corte)`, Fase 3):
  - **Duplicados y compras extremas:** la etiqueta cuenta artículos distintos por cliente (D-013) y la popularidad cuenta clientes distintos, así que las unidades repetidas no inflan nada.
  - **Edad nula:** se queda como desconocida. Para "popular en tu franja de edad" esos clientes usan la popularidad general; el ranker (LightGBM) admite nulos sin rellenarlos. La edad de 99 se deja: 13 clientes frente a 4 y 7 a los 97 y 98, sin pico de relleno.
  - **Precios muy bajos:** se mantienen. El precio solo se usa de forma relativa y con mediana (R-03), así que unos pocos valores extremos no lo mueven.
- **Por qué:** cada fila es una venta real. Quitar clientes los deja sin recomendación y borra sus compras de la popularidad; borrar duplicados pierde la cantidad (D-003).
- **Alternativas descartadas:** borrar los duplicados en la fuente; quitar los clientes sin edad o con 99 años; quitar los precios mínimos y los clientes con compras extremas.
- **Consecuencia:** las reglas viven en el código (`src/`), no en los datos, y cualquier cálculo puede volver a usar la cantidad si la necesita.

## D-021 · Periodo de calentamiento (*warm-up*) de un año
- **Contexto:** los datos empiezan el 2018-09-20, así que un cliente antiguo parece nuevo en su primera compra registrada (censura por la izquierda, R-07). En el NB 01 (sección 4), el % de clientes nuevos sobre los activos de cada semana baja del 100 % en la primera semana a ≈ 14 % en mayo de 2019 y se estabiliza a partir de agosto–septiembre de 2019 (mediana del 9,1 % hasta el cierre de tiendas). Tarda un año porque hay clientes que compran una vez al año. En la semana de validación (2020-09-09), el 7,5 % de los compradores no tiene compras anteriores.
- **Decisión:** las primeras 52 semanas (2018-09-19 → 2019-09-17) son un periodo de calentamiento:
  - no se pone en ellas ninguna fecha de corte, ni de entrenamiento ni de validación (tampoco en el backtesting);
  - no se toman cohortes de clientes nuevos que empiecen en ellas (NB 02, retención);
  - sus compras sí se usan como historial para calcular las variables de los cortes posteriores (`WHERE t_dat < fecha_corte` incluye todo el pasado).
- **Por qué:** en un corte dentro del primer año, las variables de historial (compras previas, antigüedad, "cliente nuevo") serían falsas para los clientes antiguos y el modelo aprendería patrones que no existen. Un año completo cubre a quien compra una vez al año.
- **Alternativas descartadas:** un calentamiento más corto (≈ 7 meses, donde termina la caída rápida): en primavera–verano de 2019 el % de nuevos todavía baja del 14 % al 9 %. Sin calentamiento: retención inflada en las primeras cohortes y variables de historial falsas.
- **Consecuencias:** con validación el 2020-09-09, la ventana de entrenamiento tiene como máximo 51 cortes (2019-09-18 → 2020-09-02); en repeticiones anteriores del backtesting, menos. La ventana candidata "mismas semanas del año anterior" queda justo en el límite. La antigüedad de un cliente no se puede medir más allá del 2018-09-20. Límite: la censura se reduce, no desaparece (quien compra menos de una vez al año).
