"""Uniqueness check: count exact and conflicting duplicates per event hour.

Duplicates are counted, not removed: the raw table stays a copy of what Tealium sent.
Runs incrementally on `_ingested_at` and writes to dq_duplicate_result. The individual
events are in the view v_dq_duplicate_events.

Usage:
    python src/data_validation/check_duplicates.py          # only what is new since the last run
    python src/data_validation/check_duplicates.py --full   # ignore the watermark: check all hours
"""
import logging
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import Connection

# Run as a script: make src/ importable
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.incremental import OVERLAP, hour_label, run_incremental, select_columns  # noqa: E402
from common.log import setup_logging  # noqa: E402
from common.run_log import RunStats, run_tracked  # noqa: E402
from common.tealium import KEY_COLUMNS, LOAD_METADATA  # noqa: E402

logger = logging.getLogger(__name__)

# Job name (watermark) and result table of this check.
JOB = "dq_duplicates"
RESULT_TABLE = "dq_duplicate_result"

# Read only the event key plus a content hash computed by the database (same formula as the
# view v_tealium_event_key), instead of all ~130 columns.
SELECT = (select_columns(KEY_COLUMNS)
          + ", md5((to_jsonb(t) - '_ingested_at' - 'source_file')::text) AS content_hash")

# Columns of the result table, in order.
RESULT_COLUMNS = ["event_hour", "total_rows", "unique_events", "duplicate_rows",
                  "exact_duplicate_rows", "conflicting_duplicate_rows", "duplicate_pct"]


def check_duplicates(raw: pd.DataFrame) -> pd.DataFrame:
    """
    Count duplicates per event hour, split into exact and conflicting ones.

    Rows with the same event key are copies of one event: an exact duplicate when the
    content is identical (e.g. a file loaded twice), a conflicting duplicate when it differs.
    Copies share their timestamp, so they are always in the same hour.

    Args:
        raw: Raw events with the key columns and the timestamp, and optionally a
            `content_hash` column from the database; without it, the hash is computed here.

    Returns:
        One row per event hour with total rows, unique events, (exact/conflicting)
        duplicate rows and the duplicate percentage.
    """
    if raw.empty:
        return pd.DataFrame(columns=RESULT_COLUMNS)

    # Content hash from the database, or computed here without the load metadata
    # (as str: list/dict columns cannot be hashed)
    if "content_hash" in raw:
        content_hash = raw["content_hash"]
    else:
        content_hash = pd.util.hash_pandas_object(
            raw.drop(columns=LOAD_METADATA, errors="ignore").astype(str), index=False)

    # Per row: hour, event key (NULL keys still match) and content hash
    rows = pd.DataFrame({
        "event_hour": pd.to_datetime(raw["tealium_timestamp_utc"], utc=True).dt.floor("h"),
        "event_key": raw.groupby(KEY_COLUMNS, dropna=False).ngroup(),
        "content_hash": content_hash,
    })

    # Per event: number of copies and number of different contents
    per_event = rows.groupby("event_key").agg(
        event_hour=("event_hour", "first"),
        copies=("event_key", "size"),
        versions=("content_hash", "nunique"),
    )
    per_event["extra_copies"] = per_event["copies"] - 1
    per_event["exact_extra_copies"] = per_event["extra_copies"].where(per_event["versions"] == 1, 0)
    per_event["conflicting_extra_copies"] = per_event["extra_copies"].where(per_event["versions"] > 1, 0)

    # Per hour: totals
    result = per_event.groupby("event_hour", dropna=False).agg(
        total_rows=("copies", "sum"),
        unique_events=("copies", "size"),
        duplicate_rows=("extra_copies", "sum"),
        exact_duplicate_rows=("exact_extra_copies", "sum"),
        conflicting_duplicate_rows=("conflicting_extra_copies", "sum"),
    ).reset_index()
    result["duplicate_pct"] = (100 * result["duplicate_rows"] / result["total_rows"]).round(2)
    result["event_hour"] = result["event_hour"].astype(object).where(result["event_hour"].notna(), None)
    return result[RESULT_COLUMNS]


def run_duplicate_check(conn: Connection, full: bool = False, overlap: timedelta = OVERLAP,
                        run: RunStats | None = None) -> pd.DataFrame:
    """
    Do one incremental uniqueness run in the given transaction, and log a summary per hour.

    Hours with conflicting duplicates are logged as a warning.

    Args:
        conn: An open database connection (inside a transaction).
        full: Ignore the watermark and check every hour.
        overlap: How far before the watermark to start reading again.
        run: Run record to fill for pipeline_run_log, if any.

    Returns:
        The result rows written to dq_duplicate_result (empty if there was nothing new).
    """
    _, result = run_incremental(conn, JOB, RESULT_TABLE, check_duplicates, full=full, overlap=overlap,
                                select=SELECT, run=run)
    for hour_result in result.itertuples():
        level = logging.WARNING if hour_result.conflicting_duplicate_rows else logging.INFO
        logger.log(level, "[%s] %s: %s rows, %s duplicates (%s exact, %s conflicting)",
                   JOB, hour_label(hour_result.event_hour), hour_result.total_rows, hour_result.duplicate_rows,
                   hour_result.exact_duplicate_rows, hour_result.conflicting_duplicate_rows)
    if run and not result.empty:
        run.details = (f"{int(result['duplicate_rows'].sum())} duplicate row(s), "
                       f"{int(result['conflicting_duplicate_rows'].sum())} conflicting")
    return result


def main() -> None:
    """
    Script entry point: results and watermark in one transaction.

    Pass --full on the command line to ignore the watermark and check all hours.
    """
    setup_logging()
    run_tracked(JOB, lambda conn, run: run_duplicate_check(conn, full="--full" in sys.argv, run=run))


if __name__ == "__main__":
    main()
