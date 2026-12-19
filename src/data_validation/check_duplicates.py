"""
Uniqueness check: how many events came in more than once?

The check counts duplicates per hour. It doesn't remove them. The raw table stays an exact
copy of what Tealium sent. Only new data is checked, and the results go to dq_duplicate_result.

Usage:
    python src/data_validation/check_duplicates.py          # Only what's new since the last run
    python src/data_validation/check_duplicates.py --full   # Every hour, from the start
"""
import logging
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import Connection

# When you run this file directly, Python needs src/ to find the other modules
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.incremental import OVERLAP, hour_label, run_incremental, select_columns  # noqa: E402
from common.log import setup_logging  # noqa: E402
from common.run_log import RunStats, run_tracked  # noqa: E402
from common.tealium import KEY_COLUMNS, LOAD_METADATA  # noqa: E402

logger = logging.getLogger(__name__)

# The name of this job and the table it writes to. The watermark is saved under the job name.
JOB = "dq_duplicates"
RESULT_TABLE = "dq_duplicate_result"

# Read just the event key and a fingerprint of the content. That's much faster than reading all 130 columns.
# The database makes the fingerprint. sql/tests/test_dq_duplicates.sql uses the same formula.
SELECT = (select_columns(KEY_COLUMNS)
          + ", md5((to_jsonb(t)" + "".join(f" - '{column}'" for column in LOAD_METADATA) + ")::text) AS content_hash")

# The columns of the result table, in order.
RESULT_COLUMNS = ["event_hour", "total_rows", "unique_events", "duplicate_rows",
                  "exact_duplicate_rows", "conflicting_duplicate_rows", "duplicate_pct"]


def check_duplicates(raw: pd.DataFrame) -> pd.DataFrame:
    """
    Count the duplicates per hour, and tell exact ones from conflicting ones.

    Rows with the same event key are copies of one event. If the content is the same too,
    it's an exact duplicate. A file that was loaded twice gives you those. If the content
    differs, it's a conflicting duplicate. Those are the ones to look into.

    Args:
        raw: The raw events, with the key columns, the timestamp and the content fingerprint.

    Returns:
        One row per hour, with the number of rows, unique events and duplicates.
    """
    if raw.empty:
        return pd.DataFrame(columns=RESULT_COLUMNS)

    # Per row: the hour, the event key and the fingerprint. Empty key values still match.
    rows = pd.DataFrame({
        "event_hour": pd.to_datetime(raw["tealium_timestamp_utc"], utc=True).dt.floor("h"),
        "event_key": raw.groupby(KEY_COLUMNS, dropna=False).ngroup(),
        "content_hash": raw["content_hash"],
    })

    # Per event: how many copies, and how many different versions of the content
    per_event = rows.groupby("event_key").agg(
        event_hour=("event_hour", "first"),
        copies=("event_key", "size"),
        versions=("content_hash", "nunique"),
    )
    per_event["extra_copies"] = per_event["copies"] - 1
    per_event["exact_extra_copies"] = per_event["extra_copies"].where(per_event["versions"] == 1, 0)
    per_event["conflicting_extra_copies"] = per_event["extra_copies"].where(per_event["versions"] > 1, 0)

    # Per hour: the totals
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
    Run the uniqueness check on everything that's new.

    You get a summary per hour in the log. Hours with conflicting duplicates show up as
    a warning.

    Args:
        conn: An open database connection.
        full: Check every hour, not just the new ones.
        overlap: How far before the watermark to start reading.
        run: The run record for pipeline_run_log, if you keep one.

    Returns:
        The results saved in dq_duplicate_result. It's empty when there was nothing new.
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
    Run the check from the command line.

    Add --full to check every hour from the start.
    """
    setup_logging()
    run_tracked(JOB, lambda conn, run: run_duplicate_check(conn, full="--full" in sys.argv, run=run))


if __name__ == "__main__":
    main()
