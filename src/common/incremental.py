"""Shared building blocks for incremental runs on tealium_ingestion_raw (watermark on _ingested_at).
A run checks the event hours of newly ingested rows completely and overwrites their results."""
import os
from datetime import timedelta
from urllib.parse import quote_plus

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

from common.config import load_config

# Re-read this long before the watermark, so rows that became visible late are not missed.
# Set in config/pipeline_config.yaml (incremental.overlap_minutes).
OVERLAP = load_config().incremental.overlap


# Database connection from .env (local) or the docker-compose environment (Docker).
def get_engine():
    load_dotenv()
    database_url = (
        f"postgresql+psycopg2://{os.environ['POSTGRES_USER']}"
        f":{quote_plus(os.environ['POSTGRES_PASSWORD'])}"
        f"@{os.environ.get('POSTGRES_HOST', 'localhost')}"
        f":{os.environ.get('POSTGRES_PORT', '5432')}"
        f"/{os.environ['POSTGRES_DB']}"
    )
    return create_engine(database_url)


# ---------- watermark ----------

# Last processed _ingested_at of a job, or None if the job never ran.
def get_watermark(conn, job: str):
    row = conn.execute(text("SELECT last_ingested_at FROM dq_watermark WHERE job = :j"), {"j": job}).first()
    return None if row is None else row[0]


# Store the new watermark of a job (insert or update).
def set_watermark(conn, job: str, value) -> None:
    conn.execute(text("""
        INSERT INTO dq_watermark (job, last_ingested_at) VALUES (:j, :wm)
        ON CONFLICT (job) DO UPDATE SET last_ingested_at = EXCLUDED.last_ingested_at, updated_at = now()
    """), {"j": job, "wm": value})


# Most recent _ingested_at in the raw table: the upper bound of a run (uses ix_raw_ingested_at).
def max_ingested_at(conn):
    return conn.execute(text("SELECT max(_ingested_at) FROM tealium_ingestion_raw")).scalar()


# ---------- event hours ----------

# Event hours of the rows ingested after `since` (None = from the start) up to `until`.
def hours_to_check(conn, since, until) -> list:
    query = text("""
        SELECT DISTINCT date_trunc('hour', tealium_timestamp_utc, 'UTC') AS event_hour
        FROM tealium_ingestion_raw
        WHERE _ingested_at >  coalesce(CAST(:since AS timestamptz), '-infinity')
          AND _ingested_at <= :until
    """)
    return [row[0] for row in conn.execute(query, {"since": since, "until": until})]


# Query parameters for a list of hours; None in the list = rows without timestamp.
def hour_params(hours: list) -> dict:
    return {"hours": [h for h in hours if h is not None], "include_null": None in hours}


# Names of the raw table columns, to select only the columns a check needs.
def raw_columns(conn) -> set[str]:
    return set(pd.read_sql(text("""
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'tealium_ingestion_raw'
    """), conn)["column_name"])


# Quoted column list for a SELECT on the raw table (alias t); always includes the timestamp.
def select_columns(columns: list[str]) -> str:
    wanted = dict.fromkeys(["tealium_timestamp_utc", *columns])  # unique, order kept
    return ", ".join(f't."{c}"' for c in wanted)


# ALL raw events of these hours, not only the newly ingested ones. Per hour a range on the
# timestamp, so ix_raw_timestamp is used; `select` limits the columns (default: all).
def load_raw_for_hours(conn, hours: list, select: str = "t.*") -> pd.DataFrame:
    query = text(f"""
        SELECT {select}
        FROM unnest(CAST(:hours AS timestamptz[])) AS h(hour)
        JOIN tealium_ingestion_raw t
          ON t.tealium_timestamp_utc >= h.hour AND t.tealium_timestamp_utc < h.hour + interval '1 hour'
        UNION ALL
        SELECT {select} FROM tealium_ingestion_raw t
        WHERE :include_null AND t.tealium_timestamp_utc IS NULL
    """)
    return pd.read_sql(query, conn, params=hour_params(hours))


# ---------- run ----------

# One incremental run: hours to check -> check(raw) -> overwrite results -> move watermark.
# Runs in the caller's transaction (all or nothing); returns (raw, result), empty if nothing new.
def run_incremental(conn, job: str, result_table: str, check, full: bool = False,
                    overlap: timedelta = OVERLAP, select: str = "t.*"):
    watermark = None if full else get_watermark(conn, job)
    until = max_ingested_at(conn)  # fixed upper bound: rows arriving during the run go to the next run

    if until is None:
        print(f"[{job}] Raw table is empty.")
        return pd.DataFrame(), pd.DataFrame()
    if watermark is not None and until <= watermark:
        print(f"[{job}] Nothing new since {watermark:%Y-%m-%d %H:%M:%S}.")
        return pd.DataFrame(), pd.DataFrame()

    # Check the affected hours completely, reading only the columns the check needs
    since = None if watermark is None else watermark - overlap
    hours = hours_to_check(conn, since, until)
    raw = load_raw_for_hours(conn, hours, select)
    result = check(raw)

    # Replace the results of those hours (event_hour is indexed) and move the watermark
    conn.execute(text(f"""
        DELETE FROM {result_table}
        WHERE event_hour = ANY(CAST(:hours AS timestamptz[])) OR (:include_null AND event_hour IS NULL)
    """), hour_params(hours))
    if not result.empty:
        result.to_sql(result_table, conn, schema="public", if_exists="append", index=False,
                      method="multi", chunksize=1000)
    set_watermark(conn, job, until)

    print(f"[{job}] Ingested {'from the start' if since is None else f'after {since:%Y-%m-%d %H:%M:%S}'}"
          f" up to {until:%Y-%m-%d %H:%M:%S}: {len(hours)} event hour(s) checked")
    return raw, result


# Readable hour for log output.
def hour_label(hour) -> str:
    return "<geen timestamp>" if pd.isna(hour) else f"{hour:%Y-%m-%d %H:00} UTC"
