-- =============================================================================
-- hm-retail-rec · Barrera de acceso a la semana de test (D-018)
--
-- Crea:
--   * La vista transactions_dev: transactions SIN la semana de test (t_dat < 2020-09-16).
--     Incluye entrenamiento + validación, que el EDA sí puede usar.
--   * El usuario hm_analyst (para notebooks y análisis):
--       - SELECT en articles, customers y transactions_dev
--       - SIN permiso sobre transactions (el test) ni sobre v_transactions
--         (una vista se ejecuta con los permisos de su dueño: concederla abriría
--          el test por la puerta de atrás)
--       - sin permisos de escritura
--   La contraseña la fija src/db/setup_dev_access.py desde el .env (no se guarda aquí).
--
-- La fecha 2020-09-16 debe coincidir con TEST_START de src/config.py
-- (setup_dev_access.py lo comprueba).
-- Idempotente.
-- =============================================================================

BEGIN;

CREATE OR REPLACE VIEW transactions_dev AS
SELECT t_dat, customer_idx, article_idx, sales_channel_id, price
FROM transactions
WHERE t_dat < DATE '2020-09-16';   -- = TEST_START

COMMENT ON VIEW transactions_dev IS
    'Transacciones SIN la semana de test (t_dat < 2020-09-16). Única fuente de transacciones para el EDA y el desarrollo (D-018).';

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hm_analyst') THEN
        CREATE ROLE hm_analyst LOGIN;
    END IF;
END $$;

-- Empezar de cero: quitar cualquier permiso previo en el esquema
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM hm_analyst;

GRANT CONNECT ON DATABASE hm_retail TO hm_analyst;
GRANT USAGE   ON SCHEMA public      TO hm_analyst;
GRANT SELECT  ON articles, customers, transactions_dev TO hm_analyst;
-- (deliberadamente NO: transactions, v_transactions)

ALTER ROLE hm_analyst SET default_transaction_read_only = on;

COMMIT;
