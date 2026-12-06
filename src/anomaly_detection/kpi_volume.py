"""KPI volume: how many unique KPI events happened, per hour and per combination?

A "combination" is event_name + business_line + product_name, and we also keep the domain
and page_path so you can drill down to where it happened. This is the input for the anomaly
detection in kpi_anomalies.py. It runs incrementally on `_ingested_at` and writes to
kpi_event_volume.

Usage:
    python src/anomaly_detection/kpi_volume.py          # only what is new since the last run
    python src/anomaly_detection/kpi_volume.py --full   # ignore the watermark: count all hours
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
from common.tealium import KEY_COLUMNS  # noqa: E402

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
# Flag column: is this event split by business_line + product_name?
GROUPED = "group_by_business_line_product"
# Columns of the result table, in order.
RESULT_COLUMNS = ["event_hour", "event_name", "business_line", "product_name", GROUPED,
                  "domain", "page_path", "unique_events"]


def load_kpi_settings(conn: Connection) -> dict[str, bool]:
    """
    Find the KPI events, and whether each one is split by business_line + product_name.

    Splitting is the default. Some events, like a page_view, fire on pages of every product,
    and splitting those would turn one healthy signal into dozens of noisy ones. Those are
    switched off in kpi_event_setting.

    Args:
        conn: An open database connection.

    Returns:
        A dict event_name -> True (split) or False (count as one whole).
    """
    query = """
        SELECT r.event_name, coalesce(bool_and(s.group_by_business_line_product), true) AS grouped
        FROM dq_event_parameter_rules r
        LEFT JOIN kpi_event_setting s ON s.event_name = r.event_name
        GROUP BY r.event_name
        HAVING bool_or(r.kpi_event)
    """
    settings = pd.read_sql(query, conn)
    return dict(zip(settings["event_name"], settings["grouped"]))


def count_kpi_events(raw: pd.DataFrame, kpi_settings: dict[str, bool]) -> pd.DataFrame:
    """
    Count unique KPI events per hour x combination x page.

    Duplicates count once. That's on purpose: the duplicate check already reports them, and
    we don't want a file that was loaded twice to look like a sudden spike in purchases.
    Events that are not split get an empty business_line and product_name, so they end up
    as one combination.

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

    # Unique events, empty text as NULL, business_line/product removed for non-grouped events
    kpi_events = kpi_events.drop_duplicates(subset=KEY_COLUMNS)
    groups = kpi_events[list(GROUP_COLUMNS)].replace("", None)
    groups[GROUPED] = groups["event_name"].map(kpi_settings).astype(bool)
    groups.loc[~groups[GROUPED], ["site_business_line", "site_product_name"]] = None
    groups["event_hour"] = pd.to_datetime(kpi_events["tealium_timestamp_utc"], utc=True).dt.floor("h")

    # Count per group; NaN/NaT -> None (NULL in the database)
    result = (groups.groupby(["event_hour", *GROUP_COLUMNS, GROUPED], dropna=False)
                    .size().reset_index(name="unique_events")
                    .rename(columns=GROUP_COLUMNS))
    for column in ["event_hour", *GROUP_COLUMNS.values()]:
        result[column] = result[column].astype(object).where(result[column].notna(), None)
    return result[RESULT_COLUMNS]


def run_kpi_volume(conn: Connection, full: bool = False, overlap: timedelta = OVERLAP) -> pd.DataFrame:
    """
    Do one incremental volume run in the given transaction, and print a summary per hour.

    Only the event key and the group columns are read from the raw table.

    Args:
        conn: An open database connection (inside a transaction).
        full: Ignore the watermark and count every hour.
        overlap: How far before the watermark to start reading again.

    Returns:
        The result rows written to kpi_event_volume (empty if there was nothing new).
    """
    kpi_settings = load_kpi_settings(conn)
    _, result = run_incremental(conn, JOB, RESULT_TABLE,
                                lambda raw_events: count_kpi_events(raw_events, kpi_settings),
                                full=full, overlap=overlap,
                                select=select_columns([*KEY_COLUMNS, *GROUP_COLUMNS]))
    if result.empty:
        return result
    for hour, hour_result in result.groupby("event_hour", dropna=False):
        combinations = hour_result[["event_name", "business_line", "product_name"]].drop_duplicates()
        print(f"  {hour_label(hour)}: {hour_result['unique_events'].sum()} KPI events, "
              f"{len(combinations)} combinations")
    return result


def main() -> None:
    """
    Script entry point: results and watermark in one transaction.

    Pass --full on the command line to ignore the watermark and count all hours.
    """
    engine = get_engine()
    with engine.begin() as conn:
        run_kpi_volume(conn, full="--full" in sys.argv)


if __name__ == "__main__":
    main()
