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
| `fn` | `BOOLEAN` (`NOT NULL`) | Indica si el cliente está suscrito a *Fashion News* (`true` / `false`). | `false` | ✅ ~35 % `true`; 0 nulos (*supuesto* de carga: vacío en el CSV = `false`, porque el CSV solo trae `1.0` o vacío). Aplazado (D-017): solapamiento con `fashion_news_frequency` y relación con `active`; pesa poco para recomendar. |
| `active` | `BOOLEAN` (`NOT NULL`) | Indica si el cliente está activo para comunicaciones comerciales (`true` / `false`). | `false` | ✅ 0 nulos (mismo *supuesto* de carga que `fn`). TBD (NB 00): % de `true` y relación con `fn`. |
| `club_member_status` | `TEXT` | Estado de membresía en el club H&M (`ACTIVE`, `PRE-CREATE`, `LEFT CLUB`). | `'ACTIVE'` | ✅ `ACTIVE` 92,75 % · `PRE-CREATE` 6,78 % · nulo 0,44 % (6.062; se deja `NULL` = desconocido) · `LEFT CLUB` 0,03 % (NB 00) → apenas distingue clientes, poca utilidad para recomendar. Foto final (R-01). |
| `fashion_news_frequency` | `TEXT` | Frecuencia de envío de *Fashion News* (`NONE`, `REGULARLY`, `MONTHLY`). | `'NONE'` | ✅ 16.009 nulos (1,17 %). Aplazado (D-017): distribución y redundancia con `fn`. |
| `age` | `SMALLINT` | Edad del cliente en años (`0` a `120`). | `49` | ✅ 15.861 nulos (1,16 %); 16–99; media 36,4 y mediana 32; **bimodal** (picos hacia 21–25 y hacia 50 años: la media y la mediana caen en el valle); 99 = 13 clientes (97: 4, 98: 7), sin pico de relleno; el 21 sobresale (67.530) (NB 00). Nula = desconocida (D-020). Foto final (R-01). |
| `postal_code` | `VARCHAR(64)` | Código postal anonimizado (hash de 64 caracteres; no es un código postal real ni tiene jerarquía geográfica). | `'52043ee2162c...3401483'` | TBD (NB 00): cardinalidad y si existe un hash dominante tipo "desconocido" (conocido en este dataset). ✅ 0 nulos. |

---

## articles

105.542 filas (✅ NB 00). Catálogo de artículos; combina códigos numéricos y sus nombres descriptivos. ✅ Los pares código–nombre son 1:1 salvo `product_code`/`prod_name`, `department`, `product_type` y `section` (nombres reutilizados); los códigos `-1` significan "Unknown" (nulos disfrazados). Foto final del catálogo (R-09).

| Nombre | Tipo | Descripción | Ejemplo | Dudas |
|---|---|---|---|---|
| `article_id` | `VARCHAR(10)` (PK) | Identificador natural de 10 dígitos con ceros a la izquierda (`product_code` de 7 dígitos + variante/color de 3 dígitos). | `'0108775015'` | ✅ 10 dígitos con `0` inicial conservado. |
| `article_idx` | `INTEGER` (UNIQUE) | Clave sustituta entera generada en la BD (D-002). Índice de columna en matrices usuario × artículo. | `1` | — |
| `product_code` | `VARCHAR(7)` (`NOT NULL`) | Código del producto base (los 7 primeros dígitos de `article_id`); agrupa variantes del mismo modelo (p. ej. distinto color). | `'0108775'` | TBD (EDA pregunta E): peso de la recompra del mismo `product_code` en otro color frente al mismo `article_id`. |
| `prod_name` | `TEXT` | Nombre comercial corto del producto. | `'Strap top'` | ✅ 45.875 valores frente a 47.224 `product_code`. Es texto libre: 2.176 `product_code` tienen más de un nombre ("Easy iron L/S shirt" / "TP Easy iron L/S shirt") y un mismo nombre agrupa varios códigos ("Dragonfly dress": 98 artículos, 5 códigos) → no sirve como categoría; la clave es `product_code` (consulta de cierre del NB 00, 2026-12-07). |
| `product_type_no` | `INTEGER` | Código numérico del tipo específico de prenda/artículo. | `253` | ✅ 132 códigos para 131 nombres: un nombre reutilizado ("Umbrella" → 2 códigos); ningún código con dos nombres (NB 00). `-1` = "Unknown" en 121 artículos (nulo disfrazado) (consulta de cierre del NB 00, 2026-12-07). TBD (modelado): tratar "Unknown" como desconocido, igual que la edad nula. |
| `product_type_name` | `TEXT` | Nombre del tipo específico de artículo. | `'Vest top'` | ✅ 131 valores; el más frecuente, "Trousers" (10,6 % del catálogo) (NB 00). |
| `product_group_name` | `TEXT` | Agrupación general del producto (parte superior, inferior, calzado, accesorios…). | `'Garment Upper body'` | ✅ 19 grupos; "Garment Upper body" reúne el 40,5 % del catálogo; no tiene código (NB 00). |
| `graphical_appearance_no` | `INTEGER` | Código numérico del patrón o estampado visual (liso, rayas, cuadros, denim…). | `1010016` | ✅ 1:1 con `graphical_appearance_name` (30 y 30); `-1` = "Unknown" en 52 artículos (consulta de cierre del NB 00, 2026-12-07). |
| `graphical_appearance_name` | `TEXT` | Nombre del patrón o estampado visual. | `'Solid'` | ✅ 30 valores (NB 00). Candidata para la afinidad. |
| `colour_group_code` | `VARCHAR(3)` | Código del grupo de color, guardado como texto para preservar ceros a la izquierda (D-011). | `'09'` | ✅ ceros a la izquierda conservados; 1:1 con `colour_group_name` (50 y 50); `-1` = "Unknown" en 28 artículos (consulta de cierre del NB 00, 2026-12-07). |
| `colour_group_name` | `TEXT` | Nombre del grupo de color. | `'Black'` | ✅ 50 valores; el más frecuente, "Black" (NB 00). |
| `perceived_colour_value_id` | `SMALLINT` | Código del tono/luminosidad percibida (oscuro, claro, medio, polvo…). | `4` | ✅ 1:1 con el nombre (8 y 8); `-1` = "Unknown" en 28 artículos (consulta de cierre del NB 00, 2026-12-07). |
| `perceived_colour_value_name` | `TEXT` | Nombre del tono/luminosidad percibida. | `'Dark'` | ✅ 8 valores; el más frecuente, "Dark" (NB 00). |
| `perceived_colour_master_id` | `SMALLINT` | Código del color principal percibido (familia más agregada que `colour_group_code`). | `5` | ✅ 1:1 con el nombre (20 y 20), más agregada que `colour_group_code` (20 frente a 50); `-1` = "Unknown" en 685 artículos (consulta de cierre del NB 00, 2026-12-07). |
| `perceived_colour_master_name` | `TEXT` | Nombre del color principal percibido. | `'Black'` | ✅ 20 valores; el más frecuente, "Black" (NB 00). |
| `department_no` | `INTEGER` | Código numérico del departamento interno de H&M. | `1676` | ✅ 299 códigos para 250 nombres: nombres reutilizados ("Knitwear" → 11 códigos; 22 nombres con varios códigos); ningún código con dos nombres (NB 00). |
| `department_name` | `TEXT` | Nombre del departamento interno. | `'Jersey Basic'` | ✅ 250 valores; el más frecuente, "Jersey" (NB 00). No es 1:1 con `department_no`. |
| `index_code` | `VARCHAR(2)` | Código de la línea comercial principal (mujer, hombre, niños, deporte, lencería…). | `'A'` | ✅ 1:1 con `index_name` (10 y 10) (consulta de cierre del NB 00, 2026-12-07). TBD (EDA): cuántos clientes compran en más de un índice. |
| `index_name` | `TEXT` | Nombre de la línea comercial principal. | `'Ladieswear'` | ✅ 10 valores; el más frecuente, "Ladieswear" (NB 00). |
| `index_group_no` | `SMALLINT` | Código de la gran división comercial (agrupa `index_code` en 5 grandes bloques: Ladieswear, Menswear, Baby/Children, Divided, Sport). | `1` | ✅ 1:1 con `index_group_name` (5 y 5) (consulta de cierre del NB 00, 2026-12-07). |
| `index_group_name` | `TEXT` | Nombre de la gran división comercial. | `'Ladieswear'` | ✅ 5 valores (NB 00). TBD (EDA): distribución de ventas por división. |
| `section_no` | `SMALLINT` | Código de la sección comercial dentro de la tienda/catálogo. | `16` | ✅ 57 códigos para 56 nombres: un nombre reutilizado ("Ladies Other" → 2 códigos); ningún código con dos nombres (NB 00). |
| `section_name` | `TEXT` | Nombre de la sección comercial. | `'Womens Everyday Basics'` | ✅ 56 valores (NB 00). |
| `garment_group_no` | `SMALLINT` | Código del grupo de prenda (básicos de punto, punto fino, vestidos, denim…). | `1002` | ✅ 1:1 con `garment_group_name` (21 y 21) (consulta de cierre del NB 00, 2026-12-07). TBD: solapamiento con `product_group_name`. |
| `garment_group_name` | `TEXT` | Nombre del grupo de prenda. | `'Jersey Basic'` | ✅ 21 valores (consulta de cierre del NB 00, 2026-12-07). |
| `detail_desc` | `TEXT` | Descripción textual detallada del artículo (tejido, corte, detalles). | `'Jersey top with narrow shoulder straps.'` | ✅ 416 nulos (0,39 %); es la única columna de `articles` con nulos. TBD: longitud media; decidir en fase de modelado si aporta sobre los metadatos categóricos. |

---

## transactions_dev

31.548.013 filas (✅ NB 00; `transactions` completa: 31.788.324) (vista sobre `transactions` con `t_dat < 2020-09-16`, excluyendo la semana de test por D-018). Sin clave primaria: puede haber filas idénticas legítimas cuando un cliente compra varias unidades del mismo artículo el mismo día (D-003).

✅ 0 nulos en todas las columnas (NB 00). ✅ 2.952.510 filas idénticas sobrantes (9,36 %); la distribución de `veces` cae muy deprisa (26,07 M grupos de 1, 2,27 M de 2) con cola hasta 569: unidades legítimas (D-003), no se borran (D-020). Los `NOT NULL` y las FK son de la tabla base: `information_schema` muestra `is_nullable = YES` en la vista porque las vistas no heredan restricciones.

| Nombre | Tipo | Descripción | Ejemplo | Dudas |
|---|---|---|---|---|
| `t_dat` | `DATE` (`NOT NULL`) | Fecha de la transacción (`2018-09-20` → `2020-09-15` en `transactions_dev`). | `'2020-09-01'` | ✅ empieza el 2018-09-20 (jueves). TBD (NB 01): cuánta ventana histórica usar, estacionalidad y efecto COVID (pregunta A). |
| `customer_idx` | `INTEGER` (`NOT NULL`, FK) | Clave sustituta del cliente que realiza la compra (`customers.customer_idx`). | `1` | TBD (EDA preguntas B y C): % de clientes de compra única y tamaño del *cold start* en validación. |
| `article_idx` | `INTEGER` (`NOT NULL`, FK) | Clave sustituta del artículo comprado (`articles.article_idx`). | `1` | TBD (EDA preguntas D, E, F, G): *cold start* de artículos, concentración (top 1 %) y duración de tendencias. |
| `sales_channel_id` | `SMALLINT` (`NOT NULL`) | Canal de venta: `1` = tienda física, `2` = online. | `2` | ✅ en `transactions`: `1` → 9,4 M filas, `2` → 22,4 M. *Supuesto*: `2` = online. TBD (NB 01): confirmar correspondencia `1`/`2` con los datos (salto de canal `2` durante confinamientos COVID en 2020). |
| `price` | `DOUBLE PRECISION` (`NOT NULL`) | Precio pagado por la unidad en la transacción, anonimizado/normalizado (sin euros ni precio de catálogo; R-03). | `0.05083` | ✅ media 0,0278 > mediana 0,0254 (cola a la derecha); mín. 0,000017, máx. 0,5915; aproximadamente **log-normal**; los precios se concentran en valores fijos (0,001678: 36.027 ventas de 4.144 artículos (consulta de cierre del NB 00, 2026-12-07)); 16 ventas por debajo de 0,000169, se mantienen (NB 00). Uso solo relativo y con mediana (R-03, D-020). Aplazado (D-017): variación temporal por artículo. |
