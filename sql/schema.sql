-- =============================================================================
-- hm-retail-rec · Esquema PostgreSQL para el dataset H&M Personalized Fashion
-- Destino: RDS hm-retail-db (db.t4g.micro, 1 GB RAM, 20 GB gp3) · BD hm_retail
--
-- Decisiones de diseño:
--   * Los IDs naturales se guardan como texto con CHECK de formato, para no perder
--     los ceros a la izquierda: article_id = 10 dígitos ('0108775015'),
--     product_code = 7 dígitos ('0108775'), customer_id = hash hex de 64 caracteres.
--   * articles y customers tienen además una clave sustituta INTEGER
--     (article_idx / customer_idx). transactions guarda solo esas claves enteras:
--     unos 48 B por fila en vez de unos 120 B con los IDs en texto. Con 31,8 M de filas
--     son unos 1,6 GB de tabla en lugar de unos 4 GB, y los índices quedan en proporción.
--     Esas mismas claves sirven de índices de fila y columna en una matriz
--     usuario-artículo (ALS, LightFM…).
--   * Los índices secundarios y las FK de transactions se crean DESPUÉS de la carga
--     masiva (sql/indexes_post_load.sql), porque así la carga es mucho más rápida.
--   * La vista v_transactions devuelve las transacciones con los IDs naturales.
--
-- Idempotente: se puede ejecutar varias veces (IF NOT EXISTS / OR REPLACE).
-- =============================================================================

BEGIN;

-- -----------------------------------------------------------------------------
-- articles  (~105 K filas)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS articles (
    article_id                    VARCHAR(10) PRIMARY KEY
                                  CONSTRAINT ck_articles_article_id CHECK (article_id ~ '^[0-9]{10}$'),
    article_idx                   INTEGER GENERATED ALWAYS AS IDENTITY
                                  CONSTRAINT uq_articles_article_idx UNIQUE,
    product_code                  VARCHAR(7)  NOT NULL
                                  CONSTRAINT ck_articles_product_code CHECK (product_code ~ '^[0-9]{7}$'),
    prod_name                     TEXT,
    product_type_no               INTEGER,
    product_type_name             TEXT,
    product_group_name            TEXT,
    graphical_appearance_no       INTEGER,
    graphical_appearance_name     TEXT,
    colour_group_code             VARCHAR(3),                     -- el CSV trae '09': texto para conservar el cero (D-011)
    colour_group_name             TEXT,
    perceived_colour_value_id     SMALLINT,
    perceived_colour_value_name   TEXT,
    perceived_colour_master_id    SMALLINT,
    perceived_colour_master_name  TEXT,
    department_no                 INTEGER,
    department_name               TEXT,
    index_code                    VARCHAR(2),
    index_name                    TEXT,
    index_group_no                SMALLINT,
    index_group_name              TEXT,
    section_no                    SMALLINT,
    section_name                  TEXT,
    garment_group_no              SMALLINT,
    garment_group_name            TEXT,
    detail_desc                   TEXT
);

COMMENT ON TABLE  articles             IS 'Catálogo de artículos H&M (articles.csv)';
COMMENT ON COLUMN articles.article_id  IS 'ID natural de 10 dígitos con ceros a la izquierda (product_code + variante de 3 dígitos)';
COMMENT ON COLUMN articles.article_idx IS 'Clave sustituta entera, referenciada por transactions';

-- Índices para filtrado por contenido y para consultas del tipo "más artículos como este".
CREATE INDEX IF NOT EXISTS ix_articles_product_code   ON articles (product_code);
CREATE INDEX IF NOT EXISTS ix_articles_product_type   ON articles (product_type_no);
CREATE INDEX IF NOT EXISTS ix_articles_department     ON articles (department_no);
CREATE INDEX IF NOT EXISTS ix_articles_garment_group  ON articles (garment_group_no);
CREATE INDEX IF NOT EXISTS ix_articles_index_group    ON articles (index_group_no);

-- -----------------------------------------------------------------------------
-- customers  (~1,37 M filas)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS customers (
    customer_id             VARCHAR(64) PRIMARY KEY
                            CONSTRAINT ck_customers_customer_id CHECK (customer_id ~ '^[0-9a-f]{64}$'),
    customer_idx            INTEGER GENERATED ALWAYS AS IDENTITY
                            CONSTRAINT uq_customers_customer_idx UNIQUE,
    fn                      BOOLEAN  NOT NULL DEFAULT FALSE,   -- CSV: 1.0 / vacío
    active                  BOOLEAN  NOT NULL DEFAULT FALSE,   -- CSV: 1.0 / vacío
    club_member_status      TEXT,                              -- ACTIVE | PRE-CREATE | LEFT CLUB
    fashion_news_frequency  TEXT,                              -- NONE | REGULARLY | MONTHLY (normalizado a mayúsculas)
    age                     SMALLINT CONSTRAINT ck_customers_age CHECK (age BETWEEN 0 AND 120),
    postal_code             VARCHAR(64)                        -- hash, no es un código postal real
);

COMMENT ON TABLE  customers              IS 'Clientes H&M (customers.csv)';
COMMENT ON COLUMN customers.customer_idx IS 'Clave sustituta entera, referenciada por transactions';

CREATE INDEX IF NOT EXISTS ix_customers_age         ON customers (age);
CREATE INDEX IF NOT EXISTS ix_customers_postal_code ON customers (postal_code);

-- -----------------------------------------------------------------------------
-- transactions  (~31,8 M filas en total; 2018-09-20 → 2020-09-22)
-- Columnas ordenadas para un alineamiento compacto (4+4+4+2 → padding → 8).
-- Sin PK: el dataset contiene filas duplicadas legítimas (varias unidades de un
-- mismo artículo compradas el mismo día).
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transactions (
    t_dat             DATE             NOT NULL,
    customer_idx      INTEGER          NOT NULL,
    article_idx       INTEGER          NOT NULL,
    sales_channel_id  SMALLINT         NOT NULL CONSTRAINT ck_transactions_channel CHECK (sales_channel_id IN (1, 2)),
    price             DOUBLE PRECISION NOT NULL CONSTRAINT ck_transactions_price CHECK (price >= 0)
);

COMMENT ON TABLE transactions IS 'Transacciones H&M (transactions_train.csv). Índices y FK en sql/indexes_post_load.sql';

-- -----------------------------------------------------------------------------
-- Vista con los IDs naturales (para depuración o para servir recomendaciones)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_transactions AS
SELECT t.t_dat,
       c.customer_id,
       a.article_id,
       t.price,
       t.sales_channel_id,
       t.customer_idx,
       t.article_idx
FROM transactions t
JOIN customers c ON c.customer_idx = t.customer_idx
JOIN articles  a ON a.article_idx  = t.article_idx;

COMMIT;
