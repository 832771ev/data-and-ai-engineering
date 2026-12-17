"""KPI anomalies: does this hour look like the same hour on previous days?

Each combination is compared with the same hour on the previous days (traffic differs a lot
per hour of the day) and flagged as missing, drop or new. Thresholds are in
config/pipeline_config.yaml; results go to kpi_anomaly.

Usage (after kpi_volume.py):
    python src/anomaly_detection/kpi_anomalies.py
"""
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import Connection, text

# Run as a script: make src/ importable
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.config import AnomalySettings, load_config  # noqa: E402
from common.incremental import hour_label  # noqa: E402
from common.log import setup_logging  # noqa: E402
from common.run_log import RunStats, run_tracked  # noqa: E402

logger = logging.getLogger(__name__)

# Job name in pipeline_run_log.
JOB = "kpi_anomalies"

# A combination; kpi_group_by tells whether an empty business_line/product means "(leeg)" or "(n.v.t.)".
COMBINATION = ["event_name", "business_line", "product_name", "kpi_group_by"]
RESULT_COLUMNS = ["event_hour", *COMBINATION, "anomaly_type", "actual_events", "baseline_events", "days_seen"]
_NULL = "\x00<null>"  # placeholder: pivot tables drop NULL column labels
HOURS_PER_DAY = 24


def detect_anomalies(volume: pd.DataFrame, hours: list[datetime], first_data_hour: datetime,
                     settings: AnomalySettings | None = None) -> pd.DataFrame:
    """
    Flag anomalous combinations for the given hours.

    - missing: the combination is usually there at this hour, and now it is zero.
    - drop: far below the median of the same hour on previous days.
    - new: not seen before; only flagged once a full lookback window lies after
      `first_data_hour`, because at the start all data is new.

    Builds an hour x combination matrix and shifts it by 24 rows per day, so all
    combinations are compared at once.

    Args:
        volume: Unique events per event_hour x combination (column `events`).
        hours: The hours to evaluate; other hours only serve as history.
        first_data_hour: The very first hour with data, to know how much history exists.
        settings: Thresholds. Defaults to the kpi_anomalies section of the YAML.

    Returns:
        One row per anomaly, with the actual count, the baseline median and on how many
        previous days the combination was seen.
    """
    settings = settings or load_config().kpi_anomalies
    volume = volume.dropna(subset=["event_hour"])
    if volume.empty or not hours:
        return pd.DataFrame(columns=RESULT_COLUMNS)

    # Hour x combination matrix over the lookback window; hours without events = 0
    hours = pd.DatetimeIndex(pd.to_datetime(hours, utc=True))
    lookback = pd.Timedelta(days=settings.lookback_days)
    hour_index = pd.date_range(hours.min() - lookback, hours.max(), freq="h")
    volume_utc = volume.assign(event_hour=pd.to_datetime(volume["event_hour"], utc=True))
    volume_utc[COMBINATION] = volume_utc[COMBINATION].astype(object).where(volume_utc[COMBINATION].notna(), _NULL)
    volume_matrix = (volume_utc.pivot_table(index="event_hour", columns=COMBINATION, values="events", aggfunc="sum")
                               .reindex(hour_index).fillna(0))

    # Same hour on each previous day: days seen, median, seen at all before
    history = np.stack([volume_matrix.shift(HOURS_PER_DAY * day).to_numpy()
                        for day in range(1, settings.lookback_days + 1)])
    days_seen = (history > 0).sum(axis=0)
    baseline = np.median(history, axis=0)
    seen_before = (volume_matrix.shift(1).rolling(settings.lookback_days * HOURS_PER_DAY, min_periods=1).max()
                   > 0).to_numpy()
    actual = volume_matrix.to_numpy()
    has_full_history = (hour_index - lookback >= pd.Timestamp(first_data_hour))[:, None]

    # Classify; only the evaluated hours are reported
    is_missing = (actual == 0) & (days_seen >= settings.min_days_seen)
    is_drop = ((actual > 0) & (days_seen >= settings.min_days_seen) & (baseline >= settings.min_baseline)
               & (actual < settings.drop_ratio * baseline))
    is_new = (actual > 0) & ~seen_before & has_full_history
    anomaly = np.select([is_missing, is_drop, is_new], ["missing", "drop", "new"], default="")
    anomaly[~hour_index.isin(hours)] = ""

    # Back to one row per anomaly
    rows = []
    for hour_pos, combination_pos in zip(*np.nonzero(anomaly != "")):
        combination = [None if part == _NULL else part for part in volume_matrix.columns[combination_pos]]
        rows.append([hour_index[hour_pos], *combination, anomaly[hour_pos, combination_pos],
                     int(actual[hour_pos, combination_pos]), float(baseline[hour_pos, combination_pos]),
                     int(days_seen[hour_pos, combination_pos])])
    return pd.DataFrame(rows, columns=RESULT_COLUMNS)


def run_kpi_anomalies(conn: Connection, settings: AnomalySettings | None = None,
                      run: RunStats | None = None) -> pd.DataFrame:
    """
    Re-evaluate the most recent complete hours and overwrite their rows in kpi_anomaly.

    The last hour is skipped, because it may still be incomplete. The whole recheck_hours
    window is evaluated again, so late data updates earlier results.

    Args:
        conn: An open database connection (inside a transaction).
        settings: Thresholds. Defaults to the kpi_anomalies section of the YAML.
        run: Run record to fill for pipeline_run_log, if any.

    Returns:
        The anomalies written for the evaluated window (empty if there was nothing to evaluate).
    """
    settings = settings or load_config().kpi_anomalies
    # The thresholds used, so every flagged anomaly can be traced back to its settings.
    logger.info("[%s] Settings: %s", JOB, settings)
    first_hour, last_hour = conn.execute(text(
        "SELECT min(event_hour), max(event_hour) FROM kpi_event_volume")).one()
    if last_hour is None:
        logger.warning("[%s] kpi_event_volume is empty, nothing to evaluate.", JOB)
        if run:
            run.status = "skipped"
        return pd.DataFrame(columns=RESULT_COLUMNS)

    # Window of hours to evaluate
    last_complete_hour = last_hour - timedelta(hours=1)
    first_eval_hour = max(last_complete_hour - timedelta(hours=settings.recheck_hours - 1), first_hour)
    if last_complete_hour < first_eval_hour:
        logger.info("[%s] Not enough complete hours yet.", JOB)
        if run:
            run.status = "skipped"
        return pd.DataFrame(columns=RESULT_COLUMNS)
    hours = list(pd.date_range(first_eval_hour, last_complete_hour, freq="h"))

    # Volumes per combination for the window plus the lookback period
    volume = pd.read_sql(text("""
        SELECT event_hour, event_name, business_line, product_name, kpi_group_by,
               sum(unique_events) AS events
        FROM kpi_event_volume
        WHERE event_hour BETWEEN :since AND :until
        GROUP BY event_hour, event_name, business_line, product_name, kpi_group_by
    """), conn, params={"since": first_eval_hour - timedelta(days=settings.lookback_days),
                        "until": last_complete_hour})
    result = detect_anomalies(volume, hours, first_hour, settings)

    # Overwrite the anomalies of the evaluated window
    deleted = conn.execute(text("DELETE FROM kpi_anomaly WHERE event_hour BETWEEN :first_hour AND :last_hour"),
                           {"first_hour": first_eval_hour, "last_hour": last_complete_hour}).rowcount
    if not result.empty:
        result.to_sql("kpi_anomaly", conn, schema="public", if_exists="append", index=False,
                      method="multi", chunksize=1000)

    anomaly_counts = result["anomaly_type"].value_counts().to_dict() if len(result) else {}
    logger.info("[%s] Evaluated %s hour(s): %s .. %s -> %s anomalies %s (%s old row(s) replaced)",
                JOB, len(hours), hour_label(first_eval_hour), hour_label(last_complete_hour),
                len(result), anomaly_counts, deleted)
    for anomaly in result.itertuples():
        logger.warning("[%s] %s at %s: %s / %s / %s, %s events (baseline %s, seen on %s days)",
                       JOB, anomaly.anomaly_type, hour_label(anomaly.event_hour), anomaly.event_name,
                       anomaly.business_line, anomaly.product_name, anomaly.actual_events,
                       anomaly.baseline_events, anomaly.days_seen)
    if run:
        run.hours_checked, run.rows_read, run.rows_written = len(hours), len(volume), len(result)
        run.details = ", ".join(f"{count} {kind}" for kind, count in anomaly_counts.items()) or "no anomalies"
    return result


def main() -> None:
    """
    Script entry point: evaluate and write the anomalies in one transaction.
    """
    setup_logging()
    run_tracked(JOB, lambda conn, run: run_kpi_anomalies(conn, run=run))


if __name__ == "__main__":
    main()
