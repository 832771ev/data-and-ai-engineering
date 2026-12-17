"""
Shared building blocks for incremental data quality runs.

Each job tracks which data it has already processed. New data determines
which event hours need to be checked again. Those hours are processed
completely and their previous results are replaced.

This prevents duplicate results and ensures that late-arriving data is
included in the next check.
"""
from __future__ import annotations

import logging
import os
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from urllib.parse import quote_plus

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import Connection, Engine, create_engine, text

from common.config import load_config

if TYPE_CHECKING:   # only for the type hint; run_log imports this module itself
    from common.run_log import RunStats

logger = logging.getLogger(__name__)

# Re-read this far before the watermark, so rows that became visible late are not missed.
# Set in config/pipeline_config.yaml (incremental.overlap_minutes).
OVERLAP = load_config().incremental.overlap


def get_engine() -> Engine:
    """
    Create a connection to the Postgres database.

    Credentials are loaded from the local .env file or the Docker environment.
    The password is encoded to ensure special characters do not break the connection URL.

    Returns:
        A database engine that can be used to open connections and transactions.

    Raises:
        KeyError: If a required database setting is missing.
    """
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

def get_watermark(conn: Connection, job: str) -> datetime | None:
    """
    Get the last processed ingestion timestamp for a job.

    Args:
        conn: Open database connection.
        job: Name of the job.

    Returns:
        The last processed timestamp, or None if the job has not run before.
    """
    row = conn.execute(text("SELECT last_ingested_at FROM dq_watermark WHERE job = :job"), {"job": job}).first()
    return None if row is None else row[0]


def set_watermark(conn: Connection, job: str, watermark: datetime) -> None:
    """
    Save the latest processed timestamp for a job.

    The watermark is saved in the same transaction as the results.
    This ensures they are always updated together.

    Args:
        conn: Open database connection inside a transaction.
        job: Name of the job.
        watermark: Latest ingestion timestamp processed by this run.
    """
    conn.execute(text("""
        INSERT INTO dq_watermark (job, last_ingested_at) VALUES (:job, :watermark)
        ON CONFLICT (job) DO UPDATE SET last_ingested_at = EXCLUDED.last_ingested_at, updated_at = now()
    """), {"job": job, "watermark": watermark})


def max_ingested_at(conn: Connection) -> datetime | None:
    """
    Get the latest ingestion timestamp in the raw table.

    This timestamp defines the upper limit of the current run.
    New data arriving during processing is left for the next run.

    Args:
        conn: Open database connection.

    Returns:
        The latest ingestion timestamp, or None if the table is empty.
    """
    return conn.execute(text("SELECT max(_ingested_at) FROM tealium_ingestion_raw")).scalar()


# ---------- event hours ----------

def hours_to_check(conn: Connection, since: datetime | None, until: datetime) -> list[datetime | None]:
    """
    Find the event hours affected by newly ingested data.

    Ingestion time determines which rows are new, but event time determines
    which hours need to be checked. A newly arrived file can contain older
    events, so those original event hours must be processed again.

    Args:
        conn: Open database connection.
        since: Start of the ingestion window (exclusive). None means all data.
        until: End of the ingestion window (inclusive).

    Returns:
        Distinct event hours in UTC, including None for missing timestamps.
    """
    query = text("""
        SELECT DISTINCT date_trunc('hour', tealium_timestamp_utc, 'UTC') AS event_hour
        FROM tealium_ingestion_raw
        WHERE _ingested_at >  coalesce(CAST(:since AS timestamptz), '-infinity')
          AND _ingested_at <= :until
    """)
    return [row[0] for row in conn.execute(query, {"since": since, "until": until})]


def hour_params(hours: list[datetime | None]) -> dict:
    """
    Prepare event hours for use in SQL queries.

    Missing timestamps are handled separately because SQL treats NULL values
    differently from regular timestamps.

    Args:
        hours: Event hours, possibly including None.

    Returns:
        Query parameters containing the event hours and a flag for missing timestamps.
    """
    return {"hours": [hour for hour in hours if hour is not None], "include_null": None in hours}


def raw_columns(conn: Connection) -> set[str]:
    """
    Get the available columns from the raw table.

    This allows each check to read only the columns it needs instead of
    loading the entire table.

    Args:
        conn: Open database connection.

    Returns:
        A set of available column names.
    """
    return set(pd.read_sql(text("""
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'tealium_ingestion_raw'
    """), conn)["column_name"])


def select_columns(columns: list[str]) -> str:
    """
    Build a list of columns to read from the raw table.

    The event timestamp is always included because checks use it to group
    events by hour. Duplicate columns are removed while keeping their order.

    Args:
        columns: Additional columns required by the check.

    Returns:
        A comma-separated list of columns for the SQL query.
    """
    wanted_columns = dict.fromkeys(["tealium_timestamp_utc", *columns])  # unique, order kept
    return ", ".join(f't."{column}"' for column in wanted_columns)


def load_raw_for_hours(conn: Connection, hours: list[datetime | None], select: str = "t.*") -> pd.DataFrame:
    """
    Load all raw events for the selected event hours.

    The complete hours are loaded, not just newly arrived events.
    This allows each hour to be recalculated without double-counting data.

    Only the requested columns are loaded when a selection is provided.

    Args:
        conn: Open database connection.
        hours: Event hours to load. None includes rows without a timestamp.
        select: Columns to read from the raw table. Defaults to all columns.

    Returns:
        A DataFrame containing the raw events for the selected hours.
    """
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

def run_incremental(conn: Connection, job: str, result_table: str,
                    check: Callable[[pd.DataFrame], pd.DataFrame], full: bool = False,
                    overlap: timedelta = OVERLAP, select: str = "t.*",
                    run: RunStats | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Run one incremental check.

    Find the event hours that need checking, load the raw data, calculate
    the results and replace the previous results. Finally, save the new watermark.

    All steps happen in one transaction. If something fails, nothing is saved
    and the next run can try again.

    The data range is fixed at the start of the run. New rows arriving during
    processing are picked up in the next run.

    Args:
        conn: Open database connection.
        job: Name used to track the last processed data.
        result_table: Table where the results are stored.
        check: Function that checks the raw events.
        full: Check all hours instead of only new data.
        overlap: How far back to recheck before the last processed point.
        select: Columns to read from the raw data.
        run: Run record to fill for pipeline_run_log (see common/run_log.py), if any.
    """
    watermark = None if full else get_watermark(conn, job)
    until = max_ingested_at(conn)  # fixed upper bound: rows arriving during the run go to the next run

    if until is None:
        logger.warning("[%s] Raw table is empty, nothing to check.", job)
        if run:
            run.status = "skipped"
        return pd.DataFrame(), pd.DataFrame()
    if watermark is not None and until <= watermark:
        logger.info("[%s] Nothing new since watermark %s.", job, f"{watermark:%Y-%m-%d %H:%M:%S}")
        if run:
            run.status, run.watermark_to = "skipped", watermark
        return pd.DataFrame(), pd.DataFrame()

    # Check the affected hours completely, reading only the columns the check needs
    since = None if watermark is None else watermark - overlap
    logger.info("[%s] Reading rows ingested %s up to %s (watermark %s, overlap %s, full=%s).",
                job, "from the start" if since is None else f"after {since:%Y-%m-%d %H:%M:%S}",
                f"{until:%Y-%m-%d %H:%M:%S}", watermark, overlap, full)
    hours = hours_to_check(conn, since, until)
    raw = load_raw_for_hours(conn, hours, select)
    logger.info("[%s] %s event hour(s) to recalculate, %s raw row(s) read.", job, len(hours), len(raw))
    result = check(raw)

    # Replace the results of those hours (event_hour is indexed) and move the watermark
    deleted = conn.execute(text(f"""
        DELETE FROM {result_table}
        WHERE event_hour = ANY(CAST(:hours AS timestamptz[])) OR (:include_null AND event_hour IS NULL)
    """), hour_params(hours)).rowcount
    if not result.empty:
        result.to_sql(result_table, conn, schema="public", if_exists="append", index=False,
                      method="multi", chunksize=1000)
    set_watermark(conn, job, until)
    logger.info("[%s] %s: %s old row(s) replaced by %s new row(s); watermark moved to %s.",
                job, result_table, deleted, len(result), f"{until:%Y-%m-%d %H:%M:%S}")

    if run:
        run.watermark_from, run.watermark_to = since, until
        run.hours_checked, run.rows_read, run.rows_written = len(hours), len(raw), len(result)
    return raw, result


def hour_label(hour: datetime | None) -> str:
    """
    Format an event hour for readable log output.

    Args:
        hour: Event hour, or None/NaT when no timestamp is available.

    Returns:
        A formatted UTC timestamp, or "<geen timestamp>".
    """
    return "<geen timestamp>" if pd.isna(hour) else f"{hour:%Y-%m-%d %H:00} UTC"
