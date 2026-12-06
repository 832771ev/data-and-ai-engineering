"""Uniqueness check: count exact and conflicting duplicates per event hour.

Duplicates are counted, not removed. The raw table stays a faithful copy of what Tealium
sent; this check just tells you how much of it is doubled. It runs incrementally on
`_ingested_at`, writes to dq_duplicate_result, and you can drill down to the individual
events in the view v_dq_duplicate_events.

Usage:
    python src/data_validation/check_duplicates.py          # only what is new since the last run
    python src/data_validation/check_duplicates.py --full   # ignore the watermark: check all hours
"""
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import Connection

# Run as a script: make src/ importable
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.incremental import OVERLAP, get_engine, hour_label, run_incremental, select_columns  # noqa: E402
from common.tealium import KEY_COLUMNS, LOAD_METADATA  # noqa: E402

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

    Two rows with the same event key are copies of the same event. If their content is also
    identical, it's an *exact* duplicate: annoying, but harmless (typically a file that was
    loaded twice). If the content differs, it's a *conflicting* duplicate, and that's the
    interesting one, because now you have to wonder which version is true.

    Checking per hour is safe, because copies of an event share its timestamp and so always
    land in the same hour.

    Args:
        raw: Raw events with the key columns and the timestamp. Ideally a `content_hash`
            column from the database too; without it, the hash is computed here.

    Returns:
        One row per event hour with total rows, unique events, (exact/conflicting)
        duplicate rows and the duplicate percentage.
    """
    if raw.empty:
        return pd.DataFrame(columns=RESULT_COLUMNS)

    # Content hash from the database if present; otherwise hash all columns here (str first:
    # list/dict columns cannot be hashed directly)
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


def run_duplicate_check(conn: Connection, full: bool = False, overlap: timedelta = OVERLAP) -> pd.DataFrame:
    """
    Do one incremental uniqueness run in the given transaction, and print a summary per hour.

    Args:
        conn: An open database connection (inside a transaction).
        full: Ignore the watermark and check every hour.
        overlap: How far before the watermark to start reading again.

    Returns:
        The result rows written to dq_duplicate_result (empty if there was nothing new).
    """
    _, result = run_incremental(conn, JOB, RESULT_TABLE, check_duplicates, full=full, overlap=overlap,
                                select=SELECT)
    for hour_result in result.itertuples():
        print(f"  {hour_label(hour_result.event_hour)}: {hour_result.total_rows} rows, "
              f"{hour_result.duplicate_rows} duplicates ({hour_result.exact_duplicate_rows} exact, "
              f"{hour_result.conflicting_duplicate_rows} conflicting)")
    return result


def main() -> None:
    """
    Script entry point: results and watermark in one transaction.

    Pass --full on the command line to ignore the watermark and check all hours.
    """
    engine = get_engine()
    with engine.begin() as conn:
        run_duplicate_check(conn, full="--full" in sys.argv)


if __name__ == "__main__":
    main()
