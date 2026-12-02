# Registro de decisiones — hm-retail-rec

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
- **Resto de códigos revisados** (`product_type_no`, `department_no`, `section_no`…): vienen sin ceros a la izquierda, así que siguen siendo numéricos.
