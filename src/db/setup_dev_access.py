"""
Crea la barrera de acceso a la semana de test (D-018): vista transactions_dev y usuario hm_analyst.

Se ejecuta UNA vez, con el usuario administrador (DB_USER del .env):
    python -m src.db.setup_dev_access

Requisitos en .env: DB_ANALYST_USER=hm_analyst y DB_ANALYST_PASSWORD=<la que elijas>.
Al final comprueba que la barrera funciona (hm_analyst no puede leer transactions).
"""

from __future__ import annotations

import os
import re
import sys

import psycopg
from psycopg import sql

from src.config import TEST_START
from src.db.connection import PROJECT_ROOT, get_connection

SQL_FILE = PROJECT_ROOT / "sql" / "dev_access.sql"


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    ddl = SQL_FILE.read_text(encoding="utf-8")
    fechas = set(re.findall(r"DATE '(\d{4}-\d{2}-\d{2})'", ddl))
    if fechas != {TEST_START.isoformat()}:
        print(f"ERROR: la fecha de {SQL_FILE.name} {fechas} no coincide con TEST_START={TEST_START}")
        return 1

    with get_connection(role="admin") as conn:  # get_connection ya carga el .env
        user = os.getenv("DB_ANALYST_USER", "")
        password = os.getenv("DB_ANALYST_PASSWORD", "")
        if user != "hm_analyst" or not password:
            print("ERROR: define en .env DB_ANALYST_USER=hm_analyst y DB_ANALYST_PASSWORD")
            return 1
        conn.autocommit = True
        conn.execute(ddl)  # type: ignore[arg-type]
        conn.execute(sql.SQL("ALTER ROLE hm_analyst PASSWORD {}").format(sql.Literal(password)))
        print("✔ Vista transactions_dev y usuario hm_analyst creados")

    # Verificación de la barrera, conectando como hm_analyst
    with get_connection(role="analyst") as conn:
        max_dev = conn.execute("SELECT max(t_dat) FROM transactions_dev").fetchone()
        print(f"✔ hm_analyst lee transactions_dev · fecha máxima = {max_dev[0] if max_dev else '?'}")
        conn.rollback()
        for tabla in ("transactions", "v_transactions"):
            try:
                conn.execute(f"SELECT 1 FROM {tabla} LIMIT 1")  # type: ignore[arg-type]
                print(f"✘ PELIGRO: hm_analyst PUEDE leer {tabla}")
                return 1
            except psycopg.errors.InsufficientPrivilege:
                conn.rollback()
                print(f"✔ hm_analyst NO puede leer {tabla} (permission denied)")
        try:
            conn.execute("CREATE TEMP TABLE prueba_escritura (a int)")
            print("✘ PELIGRO: hm_analyst puede escribir")
            return 1
        except psycopg.errors.ReadOnlySqlTransaction:
            conn.rollback()
            print("✔ hm_analyst no puede escribir")
    return 0


if __name__ == "__main__":
    sys.exit(main())
