# Progreso del proyecto — hm-retail-rec

Diario de sesiones: qué se hizo, qué falta, dudas que surgieron y sus respuestas.
Las decisiones técnicas van en [decisiones.md](decisiones.md).

## Estado actual
- **Infraestructura (creada por el usuario):** S3 `hm-fashion-recommender-vp` (`raw/*.csv`), RDS PostgreSQL `hm-retail-db` (eu-north-1, db.t4g.micro, 20 GB gp3), BD `hm_retail`.
- **Capa de datos:** archivos creados y probados en local. **Nada ejecutado todavía contra RDS ni S3.**
- **Siguiente paso:** rellenar `.env` → `--check` → `--dry-run` → cargar dimensiones → cargar transactions (12 semanas).

---

## Sesión 1 · 2026-12-02 · Capa de datos en PostgreSQL

### Hecho
- `sql/schema.sql`: tablas `articles`, `customers`, `transactions` y vista `v_transactions` (D-001 a D-004).
- `sql/indexes_post_load.sql`: índices y FK de `transactions` tras la carga (D-005).
- `src/db/load_from_s3.py`: cargador en streaming por lotes desde S3 (D-006 a D-009). Opciones: `--check`, `--dry-run`, `--apply-schema`, filtros de fecha y `--limit`.
- `.env.example`, `requirements.txt`, `.gitignore` (con `.env` excluido) y entorno `.venv` con las dependencias.
- Pruebas en local con un **S3 simulado** (CSV sintético en memoria): filtros de fecha, bisección, `--limit` y casos límite. Todo correcto. No valida los datos reales.
- Conexión a RDS desde VS Code: extensión *PostgreSQL (Chris Kolkman)*.

- Repositorio git inicializado (rama `main`) con remoto `origin` → https://github.com/musero55/hm-retail-recomender.git. Sin commits: los hace el usuario. `.env` y `.venv` ignorados; `.env.example` recreado (se había renombrado a `.env`).

### Pendiente
- [x] Rellenar `DB_PASSWORD` y las claves AWS en `.env`.
- [x] Acceso de red a RDS desde el portátil (confirmado por `--check`).
- [x] Paso 1 — `--check` (solo lectura). ✅ 2026-12-02: S3 OK (articles 36,1 MB · customers 207,1 MB · transactions 3.488 MB); RDS OK (PostgreSQL 18.3, SSL activo, BD vacía 7,9 MB).
- [x] Paso 2 — `--dry-run --limit 100000` (solo lectura). ✅ 2026-12-02: cabeceras OK, sin filas rotas. articles 105.542 · customers 1.371.980 (207 MB en 23 s, ~9 MB/s desde S3) · transactions 100.000 de muestra. Detectado `colour_group_code = '09'` → corregido a texto (D-011).
- [ ] Paso 3 — `--apply-schema --tables articles customers` (**escribe**, requiere confirmación).
- [ ] Paso 4 — `--tables transactions --last-weeks 12` (**escribe**, requiere confirmación).
- [x] Verificar D-010: que las cabeceras reales coinciden con el esquema.

### Dudas y respuestas
- **¿Se leyeron los datos del bucket?** No. El esquema se basa en la estructura pública del dataset de Kaggle. Las pruebas usaron un S3 simulado. La validación real llega con `--check`/`--dry-run`, y el script comprueba la cabecera de cada CSV antes de cargar.
- **¿Cómo veo las tablas en VS Code?** Panel *PostgreSQL Explorer* → **+** → host, usuario `postgres`, contraseña, puerto 5432, *Secure Connection*, BD `hm_retail`. Las tablas aparecen tras `--apply-schema`. Clic derecho en una tabla → *Select Top 1000*.
- **¿Qué hace `--check`?** Solo lee: comprueba que existen los 3 CSV en S3 y que hay acceso, se conecta a RDS y muestra versión, usuario, tamaño de la BD, si hay SSL y las tablas existentes.
- **¿Qué son las restricciones `CHECK`?** Reglas en la BD que rechazan datos mal formados: ID con ceros perdidos, edad fuera de 0–120, canal distinto de 1/2, precio negativo.
- **¿Por qué números (`customer_idx`) en vez del ID largo?** Ver D-002. Analogía: número de mesa en vez del nombre completo en cada comanda.
- **¿Por qué `transactions` no tiene clave primaria?** Ver D-003. Hay filas idénticas legítimas (2 unidades del mismo artículo, mismo día).
- **¿Qué es `v_transactions`?** Ver D-004. Una vista es una consulta guardada con nombre: se usa como una tabla pero no guarda datos.
- **¿Por qué el script obliga a elegir `--replace-transactions` o `--append`?** Sin clave primaria, PostgreSQL no detecta si una fila ya estaba. Cargar dos veces las mismas semanas duplicaría todas las compras (3 M → 6 M) y falsearía la popularidad. En `customers`/`articles` la PK lo impide sola. Por eso, si `transactions` ya tiene filas, el script se para hasta que elijas.
- **¿Para qué sirve el script si las consultas se hacen en SQL?** `src/db/load_from_s3.py` solo sirve para meter los datos (S3 → PostgreSQL), una vez, como una mudanza. Después todas las consultas se hacen directamente en SQL desde la extensión de VS Code. `--tables` indica qué tablas cargar en esa ejecución (p. ej. primero `articles customers`, luego `transactions`).
- **Si cambian los datos en S3, ¿basta con volver a ejecutar el script?** Casi. `articles`/`customers`: se añaden los nuevos, pero los existentes no se actualizan (`DO NOTHING`, ver D-008). `transactions`: hay que elegir `--replace-transactions` (recarga entera) o `--append --since <fecha>` (solo lo nuevo). En la práctica el dataset de H&M es fijo.
- **¿Los datos van directos de S3 a RDS?** No: el script corre en el portátil y hace de intermediario (S3 → portátil → RDS). En el portátil no se guarda nada, solo pasa un lote en memoria. Alternativa futura: ejecutarlo desde AWS CloudShell para que los datos no salgan de AWS.
- **D-002 · `GENERATED ALWAYS AS IDENTITY`:** contador automático (como el número de turno). PostgreSQL asigna 1, 2, 3… y no deja ponerlo a mano. La clave natural (`customer_id`) se mantiene; el número se añade al lado y solo `transactions` usa el número.
- **D-005 · Índice / B-tree / BRIN:** un índice es como el índice de un libro. B-tree apunta cada fila (preciso, ocupa cientos de MB). BRIN solo guarda la fecha mín./máx. de cada bloque de filas ("estanterías"): ocupa KB y funciona porque el CSV viene ordenado por fecha. Los índices se crean tras la carga para no actualizarlos 31 M veces.
- **D-009 · `synchronous_commit = off`:** el COMMIT responde sin esperar a que el disco confirme (como no esperar al doble check de WhatsApp). Más rápido. Si RDS se cae en ese instante, se pierden los últimos lotes, nunca hay corrupción. Solo durante la carga.
- **Vista = consulta sobre la que se puede hacer otra consulta.** Al escribir `FROM v_transactions`, PostgreSQL sustituye el nombre por la consulta guardada (con sus JOIN) y aplica encima tus `WHERE`/`GROUP BY`.
- **¿`schema.sql` ejecuta la consulta de la vista?** No. `CREATE VIEW` solo guarda la "receta" (la consulta). Se ejecuta cada vez que alguien hace `SELECT … FROM v_transactions`, con los datos que haya en ese momento. `schema.sql` solo crea estructuras vacías.

### Conceptos para repasar
- Clave primaria vs. clave sustituta (surrogate key).
- Vistas en SQL (qué son, cuándo usarlas, coste).
- Índices B-tree vs. BRIN; `INCLUDE` e *index-only scan*.
- `COPY` y tablas de staging `TEMP`.
- Restricciones `CHECK` y FK `NOT VALID` + `VALIDATE`.
- `GENERATED ALWAYS AS IDENTITY` (columnas autoincrementales).
- `COMMIT` y `synchronous_commit` (durabilidad vs. velocidad).
