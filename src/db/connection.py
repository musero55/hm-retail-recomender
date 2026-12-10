"""
Conexión a PostgreSQL (RDS) para notebooks y scripts de análisis.

Lee las credenciales del .env de la raíz del proyecto, así que la contraseña no
aparece nunca en un notebook.

Dos roles (D-018):
  * "analyst" (por defecto): usuario hm_analyst. Solo lectura y SIN acceso a la semana
    de test: lee articles, customers y transactions_dev. Es el de notebooks y desarrollo.
  * "admin": usuario DB_USER (postgres). Solo para la carga de datos y la evaluación
    final en el test, desde scripts explícitos.

Uso:
    from src.db.connection import read_sql
    df = read_sql("SELECT * FROM articles LIMIT 5")
    df = read_sql("SELECT ... FROM transactions_dev WHERE t_dat < %(corte)s", {"corte": VAL_START})
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import pandas as pd
import psycopg
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]

Role = Literal["analyst", "admin"]
_CREDENTIALS: dict[str, tuple[str, str]] = {
    "analyst": ("DB_ANALYST_USER", "DB_ANALYST_PASSWORD"),
    "admin": ("DB_USER", "DB_PASSWORD"),
}


def get_connection(role: Role = "analyst") -> psycopg.Connection:
    """Abre una conexión nueva a RDS con los datos del .env."""
    load_dotenv(PROJECT_ROOT / ".env")
    user_var, pwd_var = _CREDENTIALS[role]
    missing = [k for k in ("DB_HOST", "DB_NAME", user_var, pwd_var) if not os.getenv(k)]
    if missing:
        raise RuntimeError(f"Faltan variables en .env: {', '.join(missing)} (ver .env.example)")
    return psycopg.connect(
        host=os.environ["DB_HOST"],
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.environ["DB_NAME"],
        user=os.environ[user_var],
        password=os.environ[pwd_var],
        sslmode=os.getenv("DB_SSLMODE", "require"),
        connect_timeout=15,
        # Keepalives TCP: en una consulta larga la conexión pasa minutos sin tráfico y el router
        # la corta; el servidor termina pero el resultado no llega y el cliente se queda esperando.
        keepalives=1,
        keepalives_idle=60,
        keepalives_interval=15,
        keepalives_count=4,
        application_name=f"hm-retail-rec-{role}",
    )


def read_sql(sql: str, params: dict[str, Any] | None = None, role: Role = "analyst") -> pd.DataFrame:
    """Ejecuta una consulta de solo lectura y devuelve un DataFrame.

    Pensado para resultados ya agregados en la BD (D-016): no para bajar las 31 M filas.
    Los parámetros van como %(nombre)s, nunca pegados en el texto del SQL.
    """
    with get_connection(role) as conn:
        conn.read_only = True  # protección extra: desde aquí no se puede escribir en la BD
        with conn.cursor() as cur:
            cur.execute(sql, params)  # type: ignore[arg-type]
            cols = [d.name for d in cur.description] if cur.description else []
            return pd.DataFrame(cur.fetchall(), columns=cols)
