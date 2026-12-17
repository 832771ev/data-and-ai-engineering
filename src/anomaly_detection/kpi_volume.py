"""KPI volume: how many unique KPI events happened, per hour and per combination?

A combination is event_name + business_line + product_name; domain and page_path are kept
for the drill-down. Which fields an event is split by comes from kpi_event_setting.
Input for kpi_anomalies.py. Runs incrementally on `_ingested_at` and writes to
kpi_event_volume.

Usage:
    python src/anomaly_detection/kpi_volume.py          # only what is new since the last run
    python src/anomaly_detection/kpi_volume.py --full   # ignore the watermark: count all hours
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
from common.tealium import KEY_COLUMNS, KPI_GROUP_BY  # noqa: E402

logger = logging.getLogger(__name__)

# Job name (watermark) and result table of this module.
JOB = "kpi_volume"
RESULT_TABLE = "kpi_event_volume"

# Raw column -> result column to group by.
GROUP_COLUMNS = {
    "event_name": "event_name",
    "site_business_line": "business_line",
    "site_product_name": "product_name",
    "dom_domain": "domain",
    "dom_page_path": "page_path",
}
# Setting column: how is this event split? (none | business_line | business_line_product)
GROUP_BY = "kpi_group_by"
# Columns of the result table, in order.
RESULT_COLUMNS = ["event_hour", "event_name", "business_line", "product_name", GROUP_BY,
                  "domain", "page_path", "unique_events"]


def load_kpi_settings(conn: Connection) -> dict[str, str]:
    """
    Find the KPI events, and how each one is split when counting.

    A KPI event without a setting stops the run.

    Args:
        conn: An open database connection.

    Returns:
        A dict event_name -> kpi_group_by (a key of KPI_GROUP_BY).
    """
    query = """
        SELECT r.event_name, s.kpi_group_by
        FROM dq_event_parameter_rules r
        LEFT JOIN kpi_event_setting s ON s.event_name = r.event_name
        GROUP BY r.event_name, s.kpi_group_by
        HAVING bool_or(r.kpi_event)
    """
    settings = pd.read_sql(query, conn)
    missing = sorted(settings.loc[settings[GROUP_BY].isna(), "event_name"])
    if missing:
        raise ValueError(f"KPI event(s) without a setting in kpi_event_setting: {missing}. "
                         "Run build_dq_rules.py and setup_database.py.")
    return dict(zip(settings["event_name"], settings[GROUP_BY]))


def count_kpi_events(raw: pd.DataFrame, kpi_settings: dict[str, str]) -> pd.DataFrame:
    """
    Count unique KPI events per hour x combination x page.

    Duplicates count once, so a file loaded twice does not look like a spike; the duplicate
    check reports them. Fields an event is not split by (see KPI_GROUP_BY) are emptied.

    Args:
        raw: Raw events with the key columns, the timestamp and the GROUP_COLUMNS.
        kpi_settings: Output of load_kpi_settings().

    Returns:
        One row per hour x combination x page with the number of unique events, in the
        column order of RESULT_COLUMNS. NaN/NaT become None, so they're NULL in the database.
    """
    if raw.empty:
        return pd.DataFrame(columns=RESULT_COLUMNS)
    kpi_events = raw[raw["event_name"].isin(list(kpi_settings))]
    if kpi_events.empty:
        return pd.DataFrame(columns=RESULT_COLUMNS)

    # Unique events, empty text as NULL, fields the event is not split by removed
    kpi_events = kpi_events.drop_duplicates(subset=KEY_COLUMNS)
    groups = kpi_events[list(GROUP_COLUMNS)].replace("", None)
    groups[GROUP_BY] = groups["event_name"].map(kpi_settings)
    for field in KPI_GROUP_BY["business_line_product"]:
        not_split = ~groups[GROUP_BY].map(lambda group_by: field in KPI_GROUP_BY[group_by])
        groups.loc[not_split, field] = None
    groups["event_hour"] = pd.to_datetime(kpi_events["tealium_timestamp_utc"], utc=True).dt.floor("h")

    # Count per group; NaN/NaT -> None (NULL in the database)
    result = (groups.groupby(["event_hour", *GROUP_COLUMNS, GROUP_BY], dropna=False)
                    .size().reset_index(name="unique_events")
                    .rename(columns=GROUP_COLUMNS))
    for column in ["event_hour", *GROUP_COLUMNS.values()]:
        result[column] = result[column].astype(object).where(result[column].notna(), None)
    return result[RESULT_COLUMNS]


def run_kpi_volume(conn: Connection, full: bool = False, overlap: timedelta = OVERLAP,
                   run: RunStats | None = None) -> pd.DataFrame:
    """
    Do one incremental volume run in the given transaction, and log a summary per hour.

    Only the event key and the group columns are read from the raw table.

    Args:
        conn: An open database connection (inside a transaction).
        full: Ignore the watermark and count every hour.
        overlap: How far before the watermark to start reading again.
        run: Run record to fill for pipeline_run_log, if any.

    Returns:
        The result rows written to kpi_event_volume (empty if there was nothing new).
    """
    kpi_settings = load_kpi_settings(conn)
    _, result = run_incremental(conn, JOB, RESULT_TABLE,
                                lambda raw_events: count_kpi_events(raw_events, kpi_settings),
                                full=full, overlap=overlap,
                                select=select_columns([*KEY_COLUMNS, *GROUP_COLUMNS]), run=run)
    if result.empty:
        return result
    for hour, hour_result in result.groupby("event_hour", dropna=False):
        combinations = hour_result[["event_name", "business_line", "product_name"]].drop_duplicates()
        logger.info("[%s] %s: %s KPI events, %s combinations",
                    JOB, hour_label(hour), hour_result["unique_events"].sum(), len(combinations))
    if run:
        run.details = f"{int(result['unique_events'].sum())} KPI event(s)"
    return result


def main() -> None:
    """
    Script entry point: results and watermark in one transaction.

    Pass --full on the command line to ignore the watermark and count all hours.
    """
    setup_logging()
    run_tracked(JOB, lambda conn, run: run_kpi_volume(conn, full="--full" in sys.argv, run=run))


if __name__ == "__main__":
    main()
