"""Uniqueness check: count exact and conflicting duplicates per event hour (not removed).
Incremental on _ingested_at; results in dq_duplicate_result, drill-down in v_dq_duplicate_events.

Usage:
    python src/data_validation/check_duplicates.py          # only what is new since the last run
    python src/data_validation/check_duplicates.py --full   # ignore the watermark: check all hours
"""
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd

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


# One row per event hour: same key + same content = exact, same key + other content = conflicting.
# Copies of an event share its timestamp, so checking per hour finds them all.
def check_duplicates(raw: pd.DataFrame) -> pd.DataFrame:
    columns = ["event_hour", "total_rows", "unique_events", "duplicate_rows",
               "exact_duplicate_rows", "conflicting_duplicate_rows", "duplicate_pct"]
    if raw.empty:
        return pd.DataFrame(columns=columns)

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
    per_event["extra"] = per_event["copies"] - 1
    per_event["exact_extra"] = per_event["extra"].where(per_event["versions"] == 1, 0)
    per_event["conflicting_extra"] = per_event["extra"].where(per_event["versions"] > 1, 0)

    # Per hour: totals
    result = per_event.groupby("event_hour", dropna=False).agg(
        total_rows=("copies", "sum"),
        unique_events=("copies", "size"),
        duplicate_rows=("extra", "sum"),
        exact_duplicate_rows=("exact_extra", "sum"),
        conflicting_duplicate_rows=("conflicting_extra", "sum"),
    ).reset_index()
    result["duplicate_pct"] = (100 * result["duplicate_rows"] / result["total_rows"]).round(2)
    result["event_hour"] = result["event_hour"].astype(object).where(result["event_hour"].notna(), None)
    return result[columns]


# One incremental uniqueness run in the given transaction; prints a summary per hour.
def run_duplicate_check(conn, full: bool = False, overlap: timedelta = OVERLAP) -> pd.DataFrame:
    _, result = run_incremental(conn, JOB, RESULT_TABLE, check_duplicates, full=full, overlap=overlap,
                                select=SELECT)
    for row in result.itertuples():
        print(f"  {hour_label(row.event_hour)}: {row.total_rows} rows, {row.duplicate_rows} duplicates "
              f"({row.exact_duplicate_rows} exact, {row.conflicting_duplicate_rows} conflicting)")
    return result


# Script entry point: results and watermark in one transaction.
def main() -> None:
    engine = get_engine()
    with engine.begin() as conn:
        run_duplicate_check(conn, full="--full" in sys.argv)


if __name__ == "__main__":
    main()
