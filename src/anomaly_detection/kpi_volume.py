"""KPI volume: unique KPI events per event hour x combination (event_name + business_line +
product_name) x domain + page_path. Incremental on _ingested_at; results in kpi_event_volume.

Usage:
    python src/anomaly_detection/kpi_volume.py          # only what is new since the last run
    python src/anomaly_detection/kpi_volume.py --full   # ignore the watermark: count all hours
"""
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd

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
# Columns of the result table, in order.
GROUPED = "group_by_business_line_product"
RESULT_COLUMNS = ["event_hour", "event_name", "business_line", "product_name", GROUPED,
                  "domain", "page_path", "unique_events"]


# KPI event_name -> split by business_line + product_name? (true when not in kpi_event_setting)
def load_kpi_settings(conn) -> dict[str, bool]:
    query = """
        SELECT r.event_name, coalesce(bool_and(s.group_by_business_line_product), true) AS grouped
        FROM dq_event_parameter_rules r
        LEFT JOIN kpi_event_setting s ON s.event_name = r.event_name
        GROUP BY r.event_name
        HAVING bool_or(r.kpi_event)
    """
    settings = pd.read_sql(query, conn)
    return dict(zip(settings["event_name"], settings["grouped"]))


# Count unique KPI events per hour x combination x page; duplicates count once.
# Events that are not grouped get an empty business_line and product_name.
def count_kpi_events(raw: pd.DataFrame, kpi_settings: dict[str, bool]) -> pd.DataFrame:
    if raw.empty:
        return pd.DataFrame(columns=RESULT_COLUMNS)
    kpi = raw[raw["event_name"].isin(list(kpi_settings))]
    if kpi.empty:
        return pd.DataFrame(columns=RESULT_COLUMNS)

    # Unique events, empty text as NULL, business_line/product removed for non-grouped events
    kpi = kpi.drop_duplicates(subset=KEY_COLUMNS)
    groups = kpi[list(GROUP_COLUMNS)].replace("", None)
    groups[GROUPED] = groups["event_name"].map(kpi_settings).astype(bool)
    groups.loc[~groups[GROUPED], ["site_business_line", "site_product_name"]] = None
    groups["event_hour"] = pd.to_datetime(kpi["tealium_timestamp_utc"], utc=True).dt.floor("h")

    # Count per group; NaN/NaT -> None (NULL in the database)
    result = (groups.groupby(["event_hour", *GROUP_COLUMNS, GROUPED], dropna=False)
                    .size().reset_index(name="unique_events")
                    .rename(columns=GROUP_COLUMNS))
    for column in ["event_hour", *GROUP_COLUMNS.values()]:
        result[column] = result[column].astype(object).where(result[column].notna(), None)
    return result[RESULT_COLUMNS]


# One incremental volume run in the given transaction; prints a summary per hour.
# Reads only the event key and the group columns.
def run_kpi_volume(conn, full: bool = False, overlap: timedelta = OVERLAP) -> pd.DataFrame:
    kpi_settings = load_kpi_settings(conn)
    _, result = run_incremental(conn, JOB, RESULT_TABLE,
                                lambda raw: count_kpi_events(raw, kpi_settings),
                                full=full, overlap=overlap,
                                select=select_columns([*KEY_COLUMNS, *GROUP_COLUMNS]))
    if result.empty:
        return result
    for hour, part in result.groupby("event_hour", dropna=False):
        combos = part[["event_name", "business_line", "product_name"]].drop_duplicates()
        print(f"  {hour_label(hour)}: {part['unique_events'].sum()} KPI events, {len(combos)} combinations")
    return result


# Script entry point: results and watermark in one transaction.
def main() -> None:
    engine = get_engine()
    with engine.begin() as conn:
        run_kpi_volume(conn, full="--full" in sys.argv)


if __name__ == "__main__":
    main()
