"""
Carga los CSV de H&M desde S3 a PostgreSQL (RDS) en streaming y por lotes.

Cómo funciona:
  * Lee el objeto S3 como un flujo (no lo descarga a disco) y lo parsea con csv.
  * Por cada lote de --batch-size filas hace COPY a una tabla TEMP de staging,
    transforma y hace INSERT…SELECT en la tabla final, vacía el staging y hace COMMIT.
    Ni el cliente ni la instancia tienen en memoria más de un lote a la vez.
  * transactions (D-012) no usa staging: el cliente descarga una vez los mapas
    customer_id → customer_idx y article_id → article_idx (~300 MB de RAM local), traduce
    cada fila en memoria y hace COPY directo de los enteros. RDS solo escribe, no busca.
  * transactions: el CSV está ordenado por fecha. Con --since/--last-weeks/--last-months
    el script busca por bisección (peticiones Range de S3) el byte donde empieza la
    ventana y descarga solo desde ahí. Con --until/--limit corta la descarga al llegar.

Uso (desde la raíz del proyecto):
  python -m src.db.load_from_s3 --check                                   # prueba DB + S3, no escribe
  python -m src.db.load_from_s3 --tables transactions --last-weeks 4 --dry-run   # cuenta filas, no escribe
  python -m src.db.load_from_s3 --apply-schema --tables articles customers
  python -m src.db.load_from_s3 --tables transactions --last-weeks 12
  python -m src.db.load_from_s3 --tables transactions --limit 2000000
  python -m src.db.load_from_s3 --tables transactions --all-rows --replace-transactions
"""

from __future__ import annotations

import argparse
import csv
import io
import logging
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Iterator

import boto3
import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = PROJECT_ROOT / "sql"
DATASET_LAST_DATE = date(2020, 9, 22)  # última fecha de transactions_train.csv
TABLE_ORDER = ("articles", "customers", "transactions")

# Los índices y FK de transactions se borran antes de un --replace-transactions
# (la carga es más rápida sin ellos) y se recrean con sql/indexes_post_load.sql.
TX_POST_LOAD_DROPS = (
    "ALTER TABLE transactions DROP CONSTRAINT IF EXISTS fk_transactions_customer",
    "ALTER TABLE transactions DROP CONSTRAINT IF EXISTS fk_transactions_article",
    "DROP INDEX IF EXISTS ix_transactions_customer_date",
    "DROP INDEX IF EXISTS ix_transactions_article_date",
    "DROP INDEX IF EXISTS brin_transactions_t_dat",
)

log = logging.getLogger("load_from_s3")


# --------------------------------------------------------------------------- #
# Especificación de tablas: columnas del CSV y SQL de transformación
# --------------------------------------------------------------------------- #
TXT = "NULLIF(trim({c}), '')"
INT = "NULLIF(trim({c}), '')::integer"
SMALL = "NULLIF(trim({c}), '')::smallint"
FLAG = "COALESCE(NULLIF(trim({c}), '')::numeric = 1, FALSE)"
UPPER = "NULLIF(upper(trim({c})), '')"


@dataclass(frozen=True)
class TableSpec:
    name: str
    s3_file: str
    csv_columns: tuple[str, ...]  # cabecera esperada (en minúsculas), en orden
    insert_sql: str  # INSERT … SELECT … FROM stg_<name> s
    date_filtered: bool = False  # admite filtros por fecha / bisección (solo transactions)

    @property
    def staging(self) -> str:
        return f"stg_{self.name}"


def _dim_spec(name: str, s3_file: str, cols: list[tuple[str, str]], conflict: str) -> TableSpec:
    names = [c for c, _ in cols]
    exprs = ",\n       ".join(expr.format(c=f"s.{c}") for c, expr in cols)
    sql = (
        f"INSERT INTO {name} ({', '.join(names)})\n"
        f"SELECT {exprs}\n"
        f"FROM stg_{name} s\n"
        f"{conflict}"
    )
    return TableSpec(name, s3_file, tuple(names), sql)


ARTICLES = _dim_spec(
    "articles",
    "articles.csv",
    [
        ("article_id", "lpad(trim({c}), 10, '0')"),
        ("product_code", "lpad(trim({c}), 7, '0')"),
        ("prod_name", TXT),
        ("product_type_no", INT),
        ("product_type_name", TXT),
        ("product_group_name", TXT),
        ("graphical_appearance_no", INT),
        ("graphical_appearance_name", TXT),
        ("colour_group_code", TXT),  # '09': se guarda como texto (D-011)
        ("colour_group_name", TXT),
        ("perceived_colour_value_id", SMALL),
        ("perceived_colour_value_name", TXT),
        ("perceived_colour_master_id", SMALL),
        ("perceived_colour_master_name", TXT),
        ("department_no", INT),
        ("department_name", TXT),
        ("index_code", TXT),
        ("index_name", TXT),
        ("index_group_no", SMALL),
        ("index_group_name", TXT),
        ("section_no", SMALL),
        ("section_name", TXT),
        ("garment_group_no", SMALL),
        ("garment_group_name", TXT),
        ("detail_desc", TXT),
    ],
    "ON CONFLICT (article_id) DO NOTHING",
)

CUSTOMERS = _dim_spec(
    "customers",
    "customers.csv",
    [
        ("customer_id", "lower(trim({c}))"),
        ("fn", FLAG),
        ("active", FLAG),
        ("club_member_status", UPPER),
        ("fashion_news_frequency", UPPER),  # 'None' y 'NONE' → 'NONE'
        ("age", "NULLIF(trim({c}), '')::numeric::smallint"),
        ("postal_code", TXT),
    ],
    "ON CONFLICT (customer_id) DO NOTHING",
)

# transactions no pasa por staging ni hace JOIN en RDS (D-012). El cliente descarga una
# vez los mapas customer_id → customer_idx y article_id → article_idx, traduce cada fila
# en memoria y hace COPY directo de los enteros. Las filas cuyo cliente o artículo no
# existe en las dimensiones se descartan y aparecen como "descartadas" en el resumen.
TRANSACTIONS = TableSpec(
    name="transactions",
    s3_file="transactions_train.csv",
    csv_columns=("t_dat", "customer_id", "article_id", "price", "sales_channel_id"),
    insert_sql="",  # no se usa: COPY directo (ver load_table)
    date_filtered=True,
)
TX_COPY_SQL = "COPY transactions (t_dat, customer_idx, article_idx, sales_channel_id, price) FROM STDIN"

SPECS = {s.name: s for s in (ARTICLES, CUSTOMERS, TRANSACTIONS)}


# --------------------------------------------------------------------------- #
# Configuración
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Config:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    db_sslmode: str
    aws_region: str
    s3_bucket: str
    s3_prefix: str


def load_config(need_db: bool) -> Config:
    load_dotenv(PROJECT_ROOT / ".env")

    # Si las claves AWS están vacías se quitan del entorno, para que boto3 use la
    # cadena por defecto (perfil de ~/.aws, SSO, rol de IAM…).
    for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        if os.environ.get(k, None) == "":
            del os.environ[k]

    required = ["AWS_REGION", "S3_BUCKET"]
    if need_db:
        required += ["DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"]
    missing = [k for k in required if not os.getenv(k)]
    if missing:
        raise SystemExit(f"Faltan variables en .env: {', '.join(missing)} (ver .env.example)")

    prefix = os.getenv("S3_PREFIX", "raw/")
    if prefix and not prefix.endswith("/"):
        prefix += "/"

    return Config(
        db_host=os.getenv("DB_HOST", ""),
        db_port=int(os.getenv("DB_PORT", "5432")),
        db_name=os.getenv("DB_NAME", ""),
        db_user=os.getenv("DB_USER", ""),
        db_password=os.getenv("DB_PASSWORD", ""),
        db_sslmode=os.getenv("DB_SSLMODE", "require"),
        aws_region=os.environ["AWS_REGION"],
        s3_bucket=os.environ["S3_BUCKET"],
        s3_prefix=prefix,
    )


# --------------------------------------------------------------------------- #
# PostgreSQL
# --------------------------------------------------------------------------- #
def connect(cfg: Config) -> psycopg.Connection:
    return psycopg.connect(
        host=cfg.db_host,
        port=cfg.db_port,
        dbname=cfg.db_name,
        user=cfg.db_user,
        password=cfg.db_password,
        sslmode=cfg.db_sslmode,
        connect_timeout=15,
        application_name="hm-retail-rec-loader",
        keepalives=1,
        keepalives_idle=30,
        keepalives_interval=10,
        keepalives_count=5,
    )


def check_db(conn: psycopg.Connection) -> None:
    """Prueba de conexión (solo lectura)."""
    row = conn.execute(
        """
        SELECT split_part(version(), ' on ', 1),
               current_database(), current_user,
               pg_size_pretty(pg_database_size(current_database())),
               COALESCE((SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()), FALSE)
        """
    ).fetchone()
    assert row is not None
    log.info("PostgreSQL OK · %s · db=%s user=%s · tamaño BD=%s · SSL=%s", *row)

    rows = conn.execute(
        """
        SELECT c.relname, GREATEST(c.reltuples, 0)::bigint,
               pg_size_pretty(pg_total_relation_size(c.oid))
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
          AND c.relname IN ('articles', 'customers', 'transactions')
        ORDER BY c.relname
        """
    ).fetchall()
    if rows:
        for name, est, size in rows:
            log.info("  tabla %-13s ~%s filas (estimado) · %s", name, f"{est:,}", size)
    else:
        log.info("  Aún no existen las tablas (usa --apply-schema)")
    conn.commit()


def run_sql_file(conn: psycopg.Connection, path: Path) -> None:
    log.info("Ejecutando %s …", path.relative_to(PROJECT_ROOT))
    conn.commit()
    conn.autocommit = True
    try:
        conn.execute(path.read_text(encoding="utf-8"))  # type: ignore[arg-type]
    finally:
        conn.autocommit = False


def tables_exist(conn: psycopg.Connection) -> bool:
    n = conn.execute(
        "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' "
        "AND tablename IN ('articles', 'customers', 'transactions')"
    ).fetchone()
    conn.commit()
    return bool(n and n[0] == 3)


def prepare_transactions(conn: psycopg.Connection, replace: bool, append: bool) -> None:
    dims = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM articles), EXISTS (SELECT 1 FROM customers)"
    ).fetchone()
    assert dims is not None
    if not all(dims):
        raise SystemExit(
            "articles y customers deben estar cargadas antes que transactions "
            "(usa --tables articles customers transactions)."
        )

    has_rows = conn.execute("SELECT EXISTS (SELECT 1 FROM transactions)").fetchone()
    if has_rows and has_rows[0] and not (replace or append):
        raise SystemExit(
            "transactions ya tiene filas. Usa --replace-transactions (TRUNCATE y recarga) "
            "o --append (añadir; ojo con los duplicados)."
        )
    if replace:
        log.warning("--replace-transactions: TRUNCATE transactions y borrado de sus índices y FK")
        for stmt in TX_POST_LOAD_DROPS:
            conn.execute(stmt)  # type: ignore[arg-type]
        conn.execute("TRUNCATE transactions")
    conn.commit()


def report_sizes(conn: psycopg.Connection) -> None:
    rows = conn.execute(
        """
        SELECT c.relname, GREATEST(c.reltuples, 0)::bigint,
               pg_size_pretty(pg_relation_size(c.oid)),
               pg_size_pretty(pg_indexes_size(c.oid)),
               pg_size_pretty(pg_total_relation_size(c.oid))
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
          AND c.relname IN ('articles', 'customers', 'transactions')
        ORDER BY c.relname
        """
    ).fetchall()
    db = conn.execute("SELECT pg_size_pretty(pg_database_size(current_database()))").fetchone()
    conn.commit()
    log.info("Tamaños (filas estimadas tras ANALYZE):")
    for name, est, heap, idx, total in rows:
        log.info("  %-13s ~%12s filas · tabla %s · índices %s · total %s", name, f"{est:,}", heap, idx, total)
    log.info("  Base de datos completa: %s (disco de la instancia: 20 GB)", db[0] if db else "?")


# --------------------------------------------------------------------------- #
# S3 en streaming
# --------------------------------------------------------------------------- #
class CountingReader(io.RawIOBase):
    """Adapta el StreamingBody de boto3 a io y cuenta los bytes leídos."""

    def __init__(self, body) -> None:  # noqa: ANN001
        self._body = body
        self.bytes_read = 0

    def readable(self) -> bool:
        return True

    def readinto(self, b) -> int:  # noqa: ANN001
        data = self._body.read(len(b))
        n = len(data)
        b[:n] = data
        self.bytes_read += n
        return n

    def close(self) -> None:
        try:
            self._body.close()
        finally:
            super().close()


def s3_key(cfg: Config, spec: TableSpec) -> str:
    return f"{cfg.s3_prefix}{spec.s3_file}"


def check_s3(s3, cfg: Config, tables: list[str]) -> dict[str, int]:  # noqa: ANN001
    sizes: dict[str, int] = {}
    for t in tables:
        key = s3_key(cfg, SPECS[t])
        try:
            head = s3.head_object(Bucket=cfg.s3_bucket, Key=key)
        except (ClientError, BotoCoreError) as exc:
            raise SystemExit(f"No se puede acceder a s3://{cfg.s3_bucket}/{key}: {exc}") from exc
        sizes[t] = head["ContentLength"]
        log.info("S3 OK · s3://%s/%s · %.1f MB", cfg.s3_bucket, key, sizes[t] / 1e6)
    return sizes


def _first_date_after(s3, bucket: str, key: str, offset: int, size: int) -> str | None:  # noqa: ANN001
    """Fecha (YYYY-MM-DD) de la primera línea completa que empieza después de `offset`."""
    end = min(offset + 8191, size - 1)
    data = s3.get_object(Bucket=bucket, Key=key, Range=f"bytes={offset}-{end}")["Body"].read()
    nl = data.find(b"\n")
    if nl == -1 or nl + 11 > len(data):
        return None
    return data[nl + 1 : nl + 11].decode("ascii", errors="replace")


def find_start_offset(s3, bucket: str, key: str, size: int, since: str) -> int:  # noqa: ANN001
    """Bisección sobre el CSV ordenado: devuelve un byte anterior al inicio de `since`.

    Invariante: la primera línea completa tras `lo` tiene fecha < since. Así, si se lee
    desde `lo` y se descarta la línea parcial, no se pierde ninguna fila de la ventana.
    """
    first = _first_date_after(s3, bucket, key, 0, size)  # primera fila de datos
    if first is None or first >= since:
        return 0
    lo, hi, probes = 0, size, 0
    while hi - lo > 256 * 1024:
        mid = (lo + hi) // 2
        d = _first_date_after(s3, bucket, key, mid, size)
        probes += 1
        if d is not None and d < since:
            lo = mid
        else:
            hi = mid
    log.info("Bisección S3: %d peticiones Range · empieza en el byte %s de %s (%.0f%% del fichero omitido)",
             probes, f"{lo:,}", f"{size:,}", 100 * lo / size)
    return lo


# --------------------------------------------------------------------------- #
# Carga por lotes
# --------------------------------------------------------------------------- #
@dataclass
class Stats:
    read: int = 0  # filas parseadas del CSV
    skipped: int = 0  # descartadas por el filtro de fechas
    staged: int = 0  # enviadas a staging (COPY)
    inserted: int = 0  # insertadas en la tabla final
    early_stop: bool = False
    last_committed_date: str | None = None
    _pending_last_date: str | None = field(default=None, repr=False)


def filtered_rows(
    reader: Iterator[list[str]],
    ncols: int,
    stats: Stats,
    since: str | None,
    until: str | None,
    limit: int | None,
    date_col: int | None,
) -> Iterator[list[str]]:
    in_order = True  # el corte anticipado por --until solo se aplica si el fichero va ordenado
    prev = ""
    yielded = 0
    for row in reader:
        stats.read += 1
        if len(row) != ncols:
            raise ValueError(f"Fila mal formada (fila {stats.read}): {len(row)} columnas, se esperaban {ncols}")
        if date_col is not None:
            d = row[date_col]
            if d < prev:
                in_order = False
            prev = d
            if since and d < since:
                stats.skipped += 1
                continue
            if until and d > until:
                if in_order:
                    stats.early_stop = True
                    return
                stats.skipped += 1
                continue
            stats._pending_last_date = d
        yield row
        yielded += 1
        if limit and yielded >= limit:
            stats.early_stop = True
            return


def load_key_maps(conn: psycopg.Connection) -> tuple[dict[str, int], dict[str, int]]:
    """Descarga los mapas ID natural → clave sustituta, con cursores de servidor
    (llegan en tandas, sin un fetchall gigante). customers: ~1,37 M parejas, ~300 MB de RAM local."""
    t0 = time.monotonic()
    maps: list[dict[str, int]] = []
    for sql in ("SELECT customer_id, customer_idx FROM customers",
                "SELECT article_id, article_idx FROM articles"):
        m: dict[str, int] = {}
        with conn.cursor(name="keymap") as cur:
            cur.itersize = 50_000
            cur.execute(sql)  # type: ignore[arg-type]
            for k, v in cur:
                m[k] = v
        conn.commit()
        maps.append(m)
    log.info("Mapas de claves en memoria: %s clientes · %s artículos (%.0f s)",
             f"{len(maps[0]):,}", f"{len(maps[1]):,}", time.monotonic() - t0)
    return maps[0], maps[1]


def map_transactions(
    rows: Iterator[list[str]], cmap: dict[str, int], amap: dict[str, int], stats: Stats
) -> Iterator[tuple[str, int, int, str, str]]:
    """CSV (t_dat, customer_id, article_id, price, channel) → fila final con enteros."""
    for t_dat, customer_id, article_id, price, channel in rows:
        stats.staged += 1
        cidx = cmap.get(customer_id.strip().lower())
        aidx = amap.get(article_id.strip().zfill(10))
        if cidx is None or aidx is None:
            continue  # cliente/artículo inexistente → se cuenta como descartada
        yield t_dat.strip(), cidx, aidx, channel.strip(), price.strip()


def load_table(
    conn: psycopg.Connection | None,
    s3,  # noqa: ANN001
    cfg: Config,
    spec: TableSpec,
    size: int,
    *,
    batch_size: int,
    since: str | None = None,
    until: str | None = None,
    limit: int | None = None,
    seek: bool = True,
) -> Stats:
    """Carga `spec` desde S3. Si conn es None (--dry-run) solo lee y cuenta."""
    key = s3_key(cfg, spec)
    dry = conn is None
    t0 = time.monotonic()
    stats = Stats()

    # 1) Cabecera, que siempre se lee desde el byte 0
    head = s3.get_object(Bucket=cfg.s3_bucket, Key=key, Range="bytes=0-4095")["Body"].read()
    header = [h.strip().lower() for h in next(csv.reader(io.StringIO(head.decode("utf-8-sig").splitlines()[0])))]
    if tuple(header) != spec.csv_columns:
        raise SystemExit(f"Cabecera inesperada en {key}:\n  leída:    {header}\n  esperada: {list(spec.csv_columns)}")

    # 2) Byte de inicio: bisección si hay --since en un fichero ordenado por fecha
    offset = 0
    if spec.date_filtered and since and seek:
        offset = find_start_offset(s3, cfg.s3_bucket, key, size, since)

    kwargs = {"Bucket": cfg.s3_bucket, "Key": key}
    if offset:
        kwargs["Range"] = f"bytes={offset}-"
    raw = CountingReader(s3.get_object(**kwargs)["Body"])
    text = io.TextIOWrapper(io.BufferedReader(raw, buffer_size=1 << 20), encoding="utf-8-sig", newline="")
    text.readline()  # descarta la cabecera, o la línea parcial si se empieza en `offset`
    reader = csv.reader(text)
    to_read = size - offset

    rows = filtered_rows(
        reader,
        len(spec.csv_columns),
        stats,
        since if spec.date_filtered else None,
        until if spec.date_filtered else None,
        limit,
        0 if spec.date_filtered else None,
    )

    rate_t0 = [t0]  # inicio de la medición de velocidad (se reinicia tras cargar los mapas)

    def progress() -> None:
        el = time.monotonic() - rate_t0[0]
        log.info(
            "  %s · leídas %s · cargadas %s · %.0f/%.0f MB (%.0f%%) · %.0f filas/s",
            spec.name, f"{stats.read:,}", f"{(stats.staged if dry else stats.inserted):,}",
            raw.bytes_read / 1e6, to_read / 1e6, 100 * raw.bytes_read / max(to_read, 1),
            stats.read / max(el, 1e-9),
        )

    log.info("Cargando %s desde s3://%s/%s%s", spec.name, cfg.s3_bucket, key, " (DRY-RUN)" if dry else "")
    try:
        if dry:
            for i, _ in enumerate(rows, 1):
                stats.staged += 1
                if i % batch_size == 0:
                    progress()
        elif spec is TRANSACTIONS:
            assert conn is not None
            cmap, amap = load_key_maps(conn)
            rate_t0[0] = time.monotonic()  # la velocidad no incluye la descarga de los mapas
            out = map_transactions(rows, cmap, amap, stats)
            exhausted = False
            while not exhausted:
                n = 0
                with conn.cursor() as cur:
                    with cur.copy(TX_COPY_SQL) as cp:  # type: ignore[arg-type]
                        for rec in out:
                            cp.write_row(rec)
                            n += 1
                            if n >= batch_size:
                                break
                        else:
                            exhausted = True
                conn.commit()
                stats.inserted += n
                stats.last_committed_date = stats._pending_last_date
                if n:
                    progress()
            del cmap, amap
        else:
            assert conn is not None
            cols = ", ".join(f"{c} text" for c in spec.csv_columns)
            conn.execute(f"CREATE TEMP TABLE IF NOT EXISTS {spec.staging} ({cols})")  # type: ignore[arg-type]
            conn.execute(f"TRUNCATE {spec.staging}")  # type: ignore[arg-type]
            conn.commit()

            exhausted = False
            while not exhausted:
                n = 0
                with conn.cursor() as cur:
                    with cur.copy(f"COPY {spec.staging} FROM STDIN") as cp:  # type: ignore[arg-type]
                        for row in rows:
                            cp.write_row(row)
                            n += 1
                            if n >= batch_size:
                                break
                        else:
                            exhausted = True
                    if n:
                        cur.execute(f"ANALYZE {spec.staging}")  # type: ignore[arg-type]
                        cur.execute(spec.insert_sql)  # type: ignore[arg-type]
                        stats.inserted += max(cur.rowcount, 0)
                        cur.execute(f"TRUNCATE {spec.staging}")  # type: ignore[arg-type]
                conn.commit()
                stats.staged += n
                stats.last_committed_date = stats._pending_last_date
                if n:
                    progress()
    except KeyboardInterrupt:
        if conn is not None:
            conn.rollback()
        log.error("Interrumpido. Los lotes ya confirmados se quedan en la BD.")
        if spec.date_filtered and stats.last_committed_date:
            log.error(
                "Para reanudar: DELETE FROM transactions WHERE t_dat >= '%s'; y después "
                "--since %s --append", stats.last_committed_date, stats.last_committed_date,
            )
        raise
    finally:
        raw.close()

    el = time.monotonic() - t0
    log.info(
        "✔ %s: leídas %s · filtradas por fecha %s · enviadas %s · insertadas %s · descartadas %s · "
        "%.0f MB descargados · %.0f s%s",
        spec.name, f"{stats.read:,}", f"{stats.skipped:,}", f"{stats.staged:,}",
        "—" if dry else f"{stats.inserted:,}",
        "—" if dry else f"{stats.staged - stats.inserted:,}",
        raw.bytes_read / 1e6, el, " (corte anticipado)" if stats.early_stop else "",
    )
    if not dry and stats.staged - stats.inserted:
        log.info("  (descartadas = duplicados ya existentes en dimensiones, o transacciones sin cliente/artículo)")
    return stats


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _sub_months(d: date, months: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    m += 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m, day)
        except ValueError:
            continue
    raise ValueError(d)


def resolve_window(args: argparse.Namespace) -> tuple[str | None, str | None]:
    ref = date.fromisoformat(args.ref_date)
    since: date | None = date.fromisoformat(args.since) if args.since else None
    if args.last_weeks:
        since = ref - timedelta(weeks=args.last_weeks) + timedelta(days=1)
    elif args.last_months:
        since = _sub_months(ref, args.last_months) + timedelta(days=1)
    until: date | None = date.fromisoformat(args.until) if args.until else None
    if (args.last_weeks or args.last_months) and not until:
        until = ref
    return (since.isoformat() if since else None, until.isoformat() if until else None)


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Carga articles/customers/transactions de H&M desde S3 a PostgreSQL en streaming.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--check", action="store_true", help="Solo prueba la conexión a PostgreSQL y el acceso a S3 (no escribe)")
    p.add_argument("--dry-run", action="store_true", help="Lee de S3 y cuenta filas sin conectarse a la BD")
    p.add_argument("--apply-schema", action="store_true", help="Ejecuta sql/schema.sql antes de cargar")
    p.add_argument("--tables", nargs="+", choices=TABLE_ORDER, default=list(TABLE_ORDER), help="Tablas a cargar")
    p.add_argument("--batch-size", type=int, default=200_000, help="Filas por lote (COPY + INSERT + COMMIT)")

    g = p.add_argument_group("Filtros de transactions")
    win = g.add_mutually_exclusive_group()
    win.add_argument("--since", help="Fecha inicial incluida (YYYY-MM-DD)")
    win.add_argument("--last-weeks", type=int, help="Últimas N semanas hasta --ref-date")
    win.add_argument("--last-months", type=int, help="Últimos N meses hasta --ref-date")
    g.add_argument("--until", help="Fecha final incluida (YYYY-MM-DD)")
    g.add_argument("--ref-date", default=DATASET_LAST_DATE.isoformat(), help="Fecha de referencia para --last-*")
    g.add_argument("--limit", type=int, help="Máximo de filas a cargar, tras aplicar los filtros de fecha")
    g.add_argument("--all-rows", action="store_true", help="Confirma la carga completa (~31,8 M filas, unos 3,5 GB en BD)")
    g.add_argument("--no-seek", action="store_true", help="No usar la bisección por Range de S3 con --since")

    m = p.add_argument_group("Modo de escritura de transactions")
    mm = m.add_mutually_exclusive_group()
    mm.add_argument("--replace-transactions", action="store_true", help="TRUNCATE transactions antes de cargar")
    mm.add_argument("--append", action="store_true", help="Añade filas aunque la tabla ya tenga datos")
    m.add_argument("--skip-indexes", action="store_true", help="No crear índices ni FK de transactions al final")

    args = p.parse_args(argv)
    args.tables = [t for t in TABLE_ORDER if t in args.tables]  # orden correcto siempre
    if args.batch_size <= 0 or (args.limit is not None and args.limit <= 0):
        p.error("--batch-size y --limit deben ser > 0")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # consola de Windows: evitar '�' en acentos
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")

    since, until = resolve_window(args)
    if "transactions" in args.tables and not args.check:
        if not (since or until or args.limit or args.all_rows):
            log.error(
                "transactions tiene ~31,8 M filas. Indica un filtro (--last-weeks, --last-months, "
                "--since/--until, --limit) o confirma la carga completa con --all-rows."
            )
            return 2
        log.info("Filtro de transactions: since=%s until=%s limit=%s", since, until, args.limit)

    cfg = load_config(need_db=not args.dry_run)
    s3 = boto3.client("s3", region_name=cfg.aws_region)
    sizes = check_s3(s3, cfg, args.tables)

    load_kw = dict(batch_size=args.batch_size, since=since, until=until, limit=args.limit, seek=not args.no_seek)

    if args.dry_run:
        for t in args.tables:
            kw = load_kw if t == "transactions" else {"batch_size": args.batch_size}
            load_table(None, s3, cfg, SPECS[t], sizes[t], **kw)
        return 0

    with connect(cfg) as conn:
        check_db(conn)
        if args.check:
            return 0

        # Ajustes de sesión para la carga masiva. synchronous_commit=off acelera los COMMIT
        # por lote; si la instancia se cae, se pueden perder los últimos lotes, pero los
        # datos nunca quedan corruptos.
        conn.execute("SET synchronous_commit = off")
        conn.execute("SET work_mem = '32MB'")
        conn.commit()

        if args.apply_schema:
            run_sql_file(conn, SQL_DIR / "schema.sql")
        if not tables_exist(conn):
            log.error("Faltan tablas en la BD. Ejecuta con --apply-schema.")
            return 2

        for t in args.tables:
            if t == "transactions":
                prepare_transactions(conn, args.replace_transactions, args.append)
                load_table(conn, s3, cfg, SPECS[t], sizes[t], **load_kw)
                if not args.skip_indexes:
                    run_sql_file(conn, SQL_DIR / "indexes_post_load.sql")
            else:
                load_table(conn, s3, cfg, SPECS[t], sizes[t], batch_size=args.batch_size)
                conn.execute(f"ANALYZE {t}")  # type: ignore[arg-type]
                conn.commit()

        report_sizes(conn)
    return 0


if __name__ == "__main__":
    sys.exit(main())
