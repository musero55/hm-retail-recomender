-- =============================================================================
-- hm-retail-rec · Índices y FK de transactions (se ejecuta DESPUÉS de la carga)
-- Lo lanza src/db/load_from_s3.py al terminar de cargar transactions.
-- Idempotente. Tamaño estimado con los 31,8 M de filas: unos 2 GB de índices.
-- =============================================================================

SET maintenance_work_mem = '128MB';   -- la instancia tiene 1 GB de RAM: valor moderado

-- Historial de un cliente ordenado por fecha (último artículo comprado, recompra…).
-- INCLUDE permite responder la consulta solo con el índice (index-only scan).
CREATE INDEX IF NOT EXISTS ix_transactions_customer_date
    ON transactions (customer_idx, t_dat DESC) INCLUDE (article_idx);

-- Popularidad de un artículo y co-compras (item-to-item).
CREATE INDEX IF NOT EXISTS ix_transactions_article_date
    ON transactions (article_idx, t_dat);

-- Ventanas temporales (últimas N semanas). El CSV viene ordenado por fecha,
-- así que un BRIN ocupa unos pocos KB y filtra igual de bien que un B-tree.
CREATE INDEX IF NOT EXISTS brin_transactions_t_dat
    ON transactions USING BRIN (t_dat);

-- FK: se crean NOT VALID (inmediato) y luego se validan con un solo recorrido.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_transactions_customer') THEN
        ALTER TABLE transactions
            ADD CONSTRAINT fk_transactions_customer
            FOREIGN KEY (customer_idx) REFERENCES customers (customer_idx) NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_transactions_article') THEN
        ALTER TABLE transactions
            ADD CONSTRAINT fk_transactions_article
            FOREIGN KEY (article_idx) REFERENCES articles (article_idx) NOT VALID;
    END IF;
END $$;

ALTER TABLE transactions VALIDATE CONSTRAINT fk_transactions_customer;
ALTER TABLE transactions VALIDATE CONSTRAINT fk_transactions_article;

ANALYZE articles;
ANALYZE customers;
ANALYZE transactions;
