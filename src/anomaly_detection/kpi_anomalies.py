"""KPI anomalies: compare each combination with the same hour on the previous days and flag
missing / drop / new. Thresholds in config/pipeline_config.yaml; results in kpi_anomaly.

Usage (after kpi_volume.py):
    python src/anomaly_detection/kpi_anomalies.py
"""
import sys
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import text

# Run as a script: make src/ importable
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.config import AnomalySettings, load_config  # noqa: E402
from common.incremental import get_engine, hour_label  # noqa: E402

# A combination; the grouping flag tells whether empty business_line/product means "(leeg)" or "(n.v.t.)".
COMBINATION = ["event_name", "business_line", "product_name", "group_by_business_line_product"]
RESULT_COLUMNS = ["event_hour", *COMBINATION, "anomaly_type", "actual_events", "baseline_events", "days_seen"]
_NULL = "\x00<null>"  # placeholder: pivot tables drop NULL column labels


# Flag anomalies for the given hours: missing (usually there, now 0), drop (far below the median
# of the same hour on previous days) or new (not seen before). Settings default from the YAML.
def detect_anomalies(volume: pd.DataFrame, hours: list, first_data_hour,
                     settings: AnomalySettings | None = None) -> pd.DataFrame:
    s = settings or load_config().kpi_anomalies
    volume = volume.dropna(subset=["event_hour"])
    if volume.empty or not hours:
        return pd.DataFrame(columns=RESULT_COLUMNS)

    # Hour x combination matrix over the lookback window; hours without events = 0
    hours = pd.DatetimeIndex(pd.to_datetime(hours, utc=True))
    lookback = pd.Timedelta(days=s.lookback_days)
    index = pd.date_range(hours.min() - lookback, hours.max(), freq="h")
    v = volume.assign(event_hour=pd.to_datetime(volume["event_hour"], utc=True))
    v[COMBINATION] = v[COMBINATION].astype(object).where(v[COMBINATION].notna(), _NULL)
    wide = (v.pivot_table(index="event_hour", columns=COMBINATION, values="events", aggfunc="sum")
             .reindex(index).fillna(0))

    # Same hour on each previous day (24 rows = 1 day): days seen, median, seen at all before
    history = np.stack([wide.shift(24 * k).to_numpy() for k in range(1, s.lookback_days + 1)])
    days_seen = (history > 0).sum(axis=0)
    baseline = np.median(history, axis=0)
    seen_before = (wide.shift(1).rolling(s.lookback_days * 24, min_periods=1).max() > 0).to_numpy()
    actual = wide.to_numpy()
    history_ok = (index - lookback >= pd.Timestamp(first_data_hour))[:, None]

    # Classify; only the evaluated hours are reported
    missing = (actual == 0) & (days_seen >= s.min_days_seen)
    drop = ((actual > 0) & (days_seen >= s.min_days_seen) & (baseline >= s.min_baseline)
            & (actual < s.drop_ratio * baseline))
    new = (actual > 0) & ~seen_before & history_ok
    anomaly = np.select([missing, drop, new], ["missing", "drop", "new"], default="")
    anomaly[~index.isin(hours)] = ""

    # Back to one row per anomaly
    rows = []
    for i, j in zip(*np.nonzero(anomaly != "")):
        combo = [None if part == _NULL else part for part in wide.columns[j]]
        rows.append([index[i], *combo, anomaly[i, j], int(actual[i, j]), float(baseline[i, j]), int(days_seen[i, j])])
    return pd.DataFrame(rows, columns=RESULT_COLUMNS)


# Re-evaluate the last recheck_hours complete hours and overwrite their rows in kpi_anomaly.
# The most recent hour is skipped: it may still be incomplete.
def run_kpi_anomalies(conn, settings: AnomalySettings | None = None) -> pd.DataFrame:
    s = settings or load_config().kpi_anomalies
    first_hour, last_hour = conn.execute(text(
        "SELECT min(event_hour), max(event_hour) FROM kpi_event_volume")).one()
    if last_hour is None:
        print("[kpi_anomalies] kpi_event_volume is empty.")
        return pd.DataFrame(columns=RESULT_COLUMNS)

    # Window of hours to evaluate
    last_complete = last_hour - timedelta(hours=1)
    first_eval = max(last_complete - timedelta(hours=s.recheck_hours - 1), first_hour)
    if last_complete < first_eval:
        print("[kpi_anomalies] Not enough complete hours yet.")
        return pd.DataFrame(columns=RESULT_COLUMNS)
    hours = list(pd.date_range(first_eval, last_complete, freq="h"))

    # Volumes per combination for the window plus the lookback period
    volume = pd.read_sql(text("""
        SELECT event_hour, event_name, business_line, product_name, group_by_business_line_product,
               sum(unique_events) AS events
        FROM kpi_event_volume
        WHERE event_hour BETWEEN :since AND :until
        GROUP BY event_hour, event_name, business_line, product_name, group_by_business_line_product
    """), conn, params={"since": first_eval - timedelta(days=s.lookback_days), "until": last_complete})
    result = detect_anomalies(volume, hours, first_hour, s)

    # Overwrite the anomalies of the evaluated window
    conn.execute(text("DELETE FROM kpi_anomaly WHERE event_hour BETWEEN :a AND :b"),
                 {"a": first_eval, "b": last_complete})
    if not result.empty:
        result.to_sql("kpi_anomaly", conn, schema="public", if_exists="append", index=False,
                      method="multi", chunksize=1000)

    print(f"[kpi_anomalies] Evaluated {len(hours)} hour(s): {hour_label(first_eval)} .. {hour_label(last_complete)}"
          f" -> {len(result)} anomalies {result['anomaly_type'].value_counts().to_dict() if len(result) else ''}")
    return result


# Script entry point: results in one transaction.
def main() -> None:
    engine = get_engine()
    with engine.begin() as conn:
        run_kpi_anomalies(conn)


if __name__ == "__main__":
    main()
