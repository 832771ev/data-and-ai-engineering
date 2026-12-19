"""
Shared building blocks for the incremental checks.

Every job remembers how far it got. That bookmark is called the watermark. On the next run, the job only looks at what's new since then.

New data tells you which event hours to check again. The check then looks at all events of those hours, not just the new ones. The old results of those hours are replaced. So you never count anything twice, and late data still gets picked up.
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

if TYPE_CHECKING:   # Only needed for the type hint. A normal import would go in circles.
    from common.run_log import RunStats

logger = logging.getLogger(__name__)

# Each run starts a little before the watermark. That way, rows that showed up late aren't missed.
# You set it in config/pipeline_config.yaml with incremental.overlap_minutes.
OVERLAP = load_config().incremental.overlap


def get_engine() -> Engine:
    """
    Connect to the Postgres database.

    The login details come from the .env file, or from Docker when running in Airflow.

    Returns:
        A database engine. Use it to open connections and transactions.

    Raises:
        KeyError: If a database setting is missing.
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
    Look up how far a job got last time.

    Args:
        conn: An open database connection.
        job: The name of the job.

    Returns:
        The watermark, or None if the job has never run.
    """
    row = conn.execute(text("SELECT last_ingested_at FROM dq_watermark WHERE job = :job"), {"job": job}).first()
    return None if row is None else row[0]


def set_watermark(conn: Connection, job: str, watermark: datetime) -> None:
    """
    Save how far a job got.

    This happens together with saving the results. So the watermark and the results can never get out of step.

    Args:
        conn: An open database connection.
        job: The name of the job.
        watermark: The newest moment of ingestion this run has processed.
    """
    conn.execute(text("""
        INSERT INTO dq_watermark (job, last_ingested_at) VALUES (:job, :watermark)
        ON CONFLICT (job) DO UPDATE SET last_ingested_at = EXCLUDED.last_ingested_at, updated_at = now()
    """), {"job": job, "watermark": watermark})


def max_ingested_at(conn: Connection) -> datetime | None:
    """
    Find the newest moment of ingestion in the raw table.

    This is where the current run stops. Anything that arrives during the run waits for the next one.

    Args:
        conn: An open database connection.

    Returns:
        The newest moment of ingestion, or None if the table is empty.
    """
    return conn.execute(text("SELECT max(_ingested_at) FROM tealium_ingestion_raw")).scalar()


# ---------- event hours ----------

def hours_to_check(conn: Connection, since: datetime | None, until: datetime) -> list[datetime | None]:
    """
    Find the event hours that new data touches.

    The moment of ingestion tells you which rows are new. The event time tells you which hour they belong to. A new file can hold events from yesterday. Then that hour of yesterday is checked again as well.

    Args:
        conn: An open database connection.
        since: Read rows ingested after this moment. None means all rows.
        until: Read rows ingested up to and including this moment.

    Returns:
        The event hours in UTC. None stands for events without a timestamp.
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
    Turn event hours into parameters for a SQL query.

    SQL can't compare an empty timestamp like a normal one. So events without a timestamp get their own flag.

    Args:
        hours: The event hours. None stands for events without a timestamp.

    Returns:
        The hours, and a flag that says whether to include events without a timestamp.
    """
    return {"hours": [hour for hour in hours if hour is not None], "include_null": None in hours}


def select_columns(columns: list[str]) -> str:
    """
    Pick the columns a check needs from the raw table.

    The event timestamp is always included. Every check needs it to group events by hour.

    Args:
        columns: The columns the check needs.

    Returns:
        The columns, ready to drop into a SELECT.
    """
    wanted_columns = dict.fromkeys(["tealium_timestamp_utc", *columns])  # Each column once, in order
    return ", ".join(f't."{column}"' for column in wanted_columns)


def load_raw_for_hours(conn: Connection, hours: list[datetime | None], select: str = "t.*") -> pd.DataFrame:
    """
    Load every raw event of the given hours.

    You get the whole hour, not just the new rows. That's what lets you recount an hour from scratch without counting anything twice.

    Args:
        conn: An open database connection.
        hours: The event hours to load. None adds the events without a timestamp.
        select: The columns to read. By default you get all of them.

    Returns:
        The raw events of those hours.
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
    Run one check on everything that's new.

    It goes like this. Find the hours with new data. Load those hours. Run the check. Replace the old results. Move the watermark.

    It's all or nothing. If one step fails, nothing is saved and the next run simply tries again.

    Args:
        conn: An open database connection.
        job: The name of the job. The watermark is saved under this name.
        result_table: The table for the results.
        check: The function that checks the raw events.
        full: Check every hour, not just the new ones.
        overlap: How far before the watermark to start reading.
        select: The columns to read from the raw table.
        run: The run record for pipeline_run_log, if you keep one.

    Returns:
        The raw events that were read, and the results of the check.
    """
    watermark = None if full else get_watermark(conn, job)
    until = max_ingested_at(conn)  # The run stops here. Newer rows wait for the next run.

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

    # Read all events of those hours, not just the new ones. Only read the columns the check needs.
    since = None if watermark is None else watermark - overlap
    logger.info("[%s] Reading rows ingested %s up to %s (watermark %s, overlap %s, full=%s).",
                job, "from the start" if since is None else f"after {since:%Y-%m-%d %H:%M:%S}",
                f"{until:%Y-%m-%d %H:%M:%S}", watermark, overlap, full)
    hours = hours_to_check(conn, since, until)
    raw = load_raw_for_hours(conn, hours, select)
    logger.info("[%s] %s event hour(s) to recalculate, %s raw row(s) read.", job, len(hours), len(raw))
    result = check(raw)

    # Swap the old results of those hours for the new ones, then move the watermark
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
    Write an event hour in a way that reads well in the log.

    Args:
        hour: The event hour. It's empty for events without a timestamp.

    Returns:
        The hour in UTC, or "<geen timestamp>".
    """
    return "<geen timestamp>" if pd.isna(hour) else f"{hour:%Y-%m-%d %H:00} UTC"
