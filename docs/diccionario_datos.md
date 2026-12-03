# Diccionario de datos — hm-retail-rec

Descripción de las columnas de la base de datos
El origen (dataset público de Kaggle *H&M Personalized Fashion Recommendations*) y las transformaciones de carga están en [ADR.md](ADR.md) (D-001 a D-012) y `src/db/load_from_s3.py`.

**Leyenda de la columna Dudas:** ✅ = comprobado con los datos (y dónde) · TBD = pendiente (y dónde se resolverá) · *supuesto* = interpretación no confirmada.

---

## customers

1.371.980 filas (✅ NB 00). Es una foto estática del final del periodo, no del momento de cada compra.

| Nombre | Tipo | Descripción | Ejemplo | Dudas |
|---|---|---|---|---|
| `customer_id` | `VARCHAR(64)` (PK) | Identificador natural del cliente (hash hexadecimal de 64 caracteres). | `'00000dbacae5...fdfc657'` | — |
| `customer_idx` | `INTEGER` (UNIQUE) | Clave sustituta entera generada en la BD (D-002). Índice de fila en matrices usuario × artículo. | `1` | — |
| `fn` | `BOOLEAN` (`NOT NULL`) | Indica si el cliente está suscrito a *Fashion News* (`true` / `false`). | `false` | ✅ ~35 % `true`; 0 nulos (*supuesto* de carga: vacío en el CSV = `false`, porque el CSV solo trae `1.0` o vacío). TBD (NB 00): solapamiento con `fashion_news_frequency` y relación con `active`. |
| `active` | `BOOLEAN` (`NOT NULL`) | Indica si el cliente está activo para comunicaciones comerciales (`true` / `false`). | `false` | ✅ 0 nulos (mismo *supuesto* de carga que `fn`). TBD (NB 00): % de `true` y relación con `fn`. |
| `club_member_status` | `TEXT` | Estado de membresía en el club H&M (`ACTIVE`, `PRE-CREATE`, `LEFT CLUB`). | `'ACTIVE'` | ✅ 6.062 nulos (0,44 %) = desconocido, se deja `NULL` (una categoría no tiene un "no" evidente); `ACTIVE` ≈ 93 % → apenas distingue clientes, poca utilidad para recomendar. |
| `fashion_news_frequency` | `TEXT` | Frecuencia de envío de *Fashion News* (`NONE`, `REGULARLY`, `MONTHLY`). | `'NONE'` | ✅ 16.009 nulos (1,17 %). TBD (NB 00): distribución y redundancia con `fn`. |
| `age` | `SMALLINT` | Edad del cliente en años (`0` a `120`). | `49` | ✅ 15.861 nulos (1,16 %); rango observado 16–99. TBD (NB 00): media, mediana y valores sospechosos · TBD (modelado): quitar, imputar o categoría "desconocida". |
| `postal_code` | `VARCHAR(64)` | Código postal anonimizado (hash de 64 caracteres; no es un código postal real ni tiene jerarquía geográfica). | `'52043ee2162c...3401483'` | TBD (NB 00): cardinalidad y si existe un hash dominante tipo "desconocido" (conocido en este dataset). ✅ 0 nulos. |

---

## articles

105.542 filas (✅ NB 00). Catálogo de artículos; combina códigos numéricos y sus nombres descriptivos (muchos pares código–nombre son redundantes 1:1).

| Nombre | Tipo | Descripción | Ejemplo | Dudas |
|---|---|---|---|---|
| `article_id` | `VARCHAR(10)` (PK) | Identificador natural de 10 dígitos con ceros a la izquierda (`product_code` de 7 dígitos + variante/color de 3 dígitos). | `'0108775015'` | ✅ 10 dígitos con `0` inicial conservado. |
| `article_idx` | `INTEGER` (UNIQUE) | Clave sustituta entera generada en la BD (D-002). Índice de columna en matrices usuario × artículo. | `1` | — |
| `product_code` | `VARCHAR(7)` (`NOT NULL`) | Código del producto base (los 7 primeros dígitos de `article_id`); agrupa variantes del mismo modelo (p. ej. distinto color). | `'0108775'` | TBD (EDA pregunta E): peso de la recompra del mismo `product_code` en otro color frente al mismo `article_id`. |
| `prod_name` | `TEXT` | Nombre comercial corto del producto. | `'Strap top'` | TBD (NB 00): cardinalidad y si añade algo sobre `product_code` + `detail_desc`. |
| `product_type_no` | `INTEGER` | Código numérico del tipo específico de prenda/artículo. | `253` | TBD (NB 00): confirmar relación 1:1 con `product_type_name` y si hay valores especiales (`-1`). |
| `product_type_name` | `TEXT` | Nombre del tipo específico de artículo. | `'Vest top'` | TBD (NB 00): cardinalidad y valores más frecuentes. |
| `product_group_name` | `TEXT` | Agrupación general del producto (parte superior, inferior, calzado, accesorios…). | `'Garment Upper body'` | TBD (NB 00): cuántos grupos distintos existen y su distribución. |
| `graphical_appearance_no` | `INTEGER` | Código numérico del patrón o estampado visual (liso, rayas, cuadros, denim…). | `1010016` | TBD (NB 00): relación 1:1 con `graphical_appearance_name` y valores desconocidos (`-1`). |
| `graphical_appearance_name` | `TEXT` | Nombre del patrón o estampado visual. | `'Solid'` | TBD (NB 00): cardinalidad y distribución. |
| `colour_group_code` | `VARCHAR(3)` | Código del grupo de color, guardado como texto para preservar ceros a la izquierda (D-011). | `'09'` | ✅ ceros a la izquierda conservados. TBD (NB 00): relación 1:1 con `colour_group_name` y posibles valores especiales (`-1`). |
| `colour_group_name` | `TEXT` | Nombre del grupo de color. | `'Black'` | TBD (NB 00): cardinalidad y concentración (p. ej. peso de `Black`). |
| `perceived_colour_value_id` | `SMALLINT` | Código del tono/luminosidad percibida (oscuro, claro, medio, polvo…). | `4` | TBD (NB 00): relación 1:1 con `perceived_colour_value_name` y valores `-1`. |
| `perceived_colour_value_name` | `TEXT` | Nombre del tono/luminosidad percibida. | `'Dark'` | TBD (NB 00): cardinalidad. |
| `perceived_colour_master_id` | `SMALLINT` | Código del color principal percibido (familia más agregada que `colour_group_code`). | `5` | TBD (NB 00): comparar cardinalidad frente a `colour_group_code` y ver si uno domina al otro. |
| `perceived_colour_master_name` | `TEXT` | Nombre del color principal percibido. | `'Black'` | TBD (NB 00): cardinalidad. |
| `department_no` | `INTEGER` | Código numérico del departamento interno de H&M. | `1676` | TBD (NB 00): verificar si `department_name` tiene duplicados para distintos `department_no`. |
| `department_name` | `TEXT` | Nombre del departamento interno. | `'Jersey Basic'` | TBD (NB 00): comprobar si es 1:1 con `department_no`. |
| `index_code` | `VARCHAR(2)` | Código de la línea comercial principal (mujer, hombre, niños, deporte, lencería…). | `'A'` | TBD (NB 00): relación 1:1 con `index_name` y cuántos clientes compran en más de un índice. |
| `index_name` | `TEXT` | Nombre de la línea comercial principal. | `'Ladieswear'` | TBD (NB 00): cardinalidad y distribución. |
| `index_group_no` | `SMALLINT` | Código de la gran división comercial (agrupa `index_code` en 5 grandes bloques: Ladieswear, Menswear, Baby/Children, Divided, Sport). | `1` | TBD (NB 00): relación 1:1 con `index_group_name`. |
| `index_group_name` | `TEXT` | Nombre de la gran división comercial. | `'Ladieswear'` | TBD (NB 00): distribución de artículos y ventas por división. |
| `section_no` | `SMALLINT` | Código de la sección comercial dentro de la tienda/catálogo. | `16` | TBD (NB 00): relación 1:1 con `section_name` y cardinalidad. |
| `section_name` | `TEXT` | Nombre de la sección comercial. | `'Womens Everyday Basics'` | TBD (NB 00): cardinalidad. |
| `garment_group_no` | `SMALLINT` | Código del grupo de prenda (básicos de punto, punto fino, vestidos, denim…). | `1002` | TBD (NB 00): relación 1:1 con `garment_group_name` y solapamiento con `product_group_name`. |
| `garment_group_name` | `TEXT` | Nombre del grupo de prenda. | `'Jersey Basic'` | TBD (NB 00): cardinalidad. |
| `detail_desc` | `TEXT` | Descripción textual detallada del artículo (tejido, corte, detalles). | `'Jersey top with narrow shoulder straps.'` | ✅ 416 nulos (0,39 %); es la única columna de `articles` con nulos. TBD: longitud media; decidir en fase de modelado si aporta sobre los metadatos categóricos. |

---

## transactions_dev

31.548.013 filas (✅ NB 00; `transactions` completa: 31.788.324) (vista sobre `transactions` con `t_dat < 2020-09-16`, excluyendo la semana de test por D-018). Sin clave primaria: puede haber filas idénticas legítimas cuando un cliente compra varias unidades del mismo artículo el mismo día (D-003).

✅ 0 nulos en todas las columnas (NB 00). Los `NOT NULL` y las FK son de la tabla base: `information_schema` muestra `is_nullable = YES` en la vista porque las vistas no heredan restricciones.

| Nombre | Tipo | Descripción | Ejemplo | Dudas |
|---|---|---|---|---|
| `t_dat` | `DATE` (`NOT NULL`) | Fecha de la transacción (`2018-09-20` → `2020-09-15` en `transactions_dev`). | `'2020-09-01'` | ✅ empieza el 2018-09-20 (jueves). TBD (NB 01): cuánta ventana histórica usar, estacionalidad y efecto COVID (pregunta A). |
| `customer_idx` | `INTEGER` (`NOT NULL`, FK) | Clave sustituta del cliente que realiza la compra (`customers.customer_idx`). | `1` | TBD (EDA preguntas B y C): % de clientes de compra única y tamaño del *cold start* en validación. |
| `article_idx` | `INTEGER` (`NOT NULL`, FK) | Clave sustituta del artículo comprado (`articles.article_idx`). | `1` | TBD (EDA preguntas D, E, F, G): *cold start* de artículos, concentración (top 1 %) y duración de tendencias. |
| `sales_channel_id` | `SMALLINT` (`NOT NULL`) | Canal de venta: `1` = tienda física, `2` = online. | `2` | ✅ en `transactions`: `1` → 9,4 M filas, `2` → 22,4 M. *Supuesto*: `2` = online. TBD (NB 01): confirmar correspondencia `1`/`2` con los datos (salto de canal `2` durante confinamientos COVID en 2020). |
| `price` | `DOUBLE PRECISION` (`NOT NULL`) | Precio pagado por la unidad en la transacción, anonimizado/normalizado (sin euros ni precio de catálogo; R-03). | `0.05083` | TBD (NB 00): distribución, media vs. mediana, valores extremos (`0` o muy altos) y variación temporal por artículo. |
