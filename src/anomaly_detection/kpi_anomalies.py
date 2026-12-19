"""
KPI anomalies: does this hour look like the same hour on the days before?

Traffic at 3 at night looks nothing like traffic at 3 in the afternoon. So each hour is
compared with the same hour on previous days. If something is off, it's flagged as missing,
drop or new.

You set the thresholds in config/pipeline_config.yaml. The results go to kpi_anomaly.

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

# When you run this file directly, Python needs src/ to find the other modules
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.config import AnomalySettings, load_config  # noqa: E402
from common.incremental import hour_label  # noqa: E402
from common.log import setup_logging  # noqa: E402
from common.run_log import RunStats, run_tracked  # noqa: E402

logger = logging.getLogger(__name__)

# The name of this job in pipeline_run_log.
JOB = "kpi_anomalies"

# What's counted as one combination. An empty business line or product can mean two things.
# Either the value wasn't filled, or the event isn't split by it. kpi_group_by shows which one it is.
COMBINATION = ["event_name", "business_line", "product_name", "kpi_group_by"]
RESULT_COLUMNS = ["event_hour", *COMBINATION, "anomaly_type", "actual_events", "baseline_events", "days_seen"]
HOURS_PER_DAY = 24
# pandas drops a combination with an empty part when it builds the matrix. So empty parts get this placeholder for a moment. In the result they're empty again.
NULL_STAND_IN = "\x00<null>"


def build_hourly_matrix(volume: pd.DataFrame, first_hour: pd.Timestamp, last_hour: pd.Timestamp) -> pd.DataFrame:
    """
    Put the volumes in a table with one row per hour and one column per combination.

    Args:
        volume: The unique events per hour and combination.
        first_hour: The first hour in the table.
        last_hour: The last hour in the table.

    Returns:
        The events per hour and combination. An hour without events gets a 0. So no hour
        goes missing.
    """
    volume = volume.assign(event_hour=pd.to_datetime(volume["event_hour"], utc=True))
    volume[COMBINATION] = volume[COMBINATION].astype(object).where(volume[COMBINATION].notna(), NULL_STAND_IN)
    every_hour = pd.date_range(first_hour, last_hour, freq="h")
    return (volume.pivot_table(index="event_hour", columns=COMBINATION, values="events", aggfunc="sum")
                  .reindex(every_hour)
                  .fillna(0))


def detect_anomalies(volume: pd.DataFrame, hours: list[datetime], first_data_hour: datetime,
                     settings: AnomalySettings | None = None) -> pd.DataFrame:
    """
    Spot the combinations that behave oddly in the given hours.

    There are three kinds of anomaly:

    - missing: the combination is usually there at this hour, but now it's zero.
    - drop: it's far below the usual volume for this hour.
    - new: it hasn't been seen at all in the days before. This only counts once there's enough history. On day one, everything is new.

    Args:
        volume: The unique events per hour and combination.
        hours: The hours to check. Earlier hours only serve as history.
        first_data_hour: The first hour with data. It tells you how much history there is.
        settings: The thresholds. Leave it out to use the YAML file.

    Returns:
        One row per anomaly. Each row has the actual count, the usual count and on how many days the combination showed up.
    """
    settings = settings or load_config().kpi_anomalies
    volume = volume.dropna(subset=["event_hour"])
    if volume.empty or not hours:
        return pd.DataFrame(columns=RESULT_COLUMNS)

    # The table runs from the history before the first hour up to the last hour to check
    hours_to_evaluate = pd.DatetimeIndex(pd.to_datetime(hours, utc=True))
    lookback = pd.Timedelta(days=settings.lookback_days)
    events = build_hourly_matrix(volume, hours_to_evaluate.min() - lookback, hours_to_evaluate.max())
    actual = events.to_numpy()

    # The same hour on each previous day. Shifting by 24 rows takes you one day back.
    same_hour_previous_days = np.stack([events.shift(days_ago * HOURS_PER_DAY).to_numpy()
                                        for days_ago in range(1, settings.lookback_days + 1)])
    days_seen = (same_hour_previous_days > 0).sum(axis=0)
    baseline = np.median(same_hour_previous_days, axis=0)
    usually_present = days_seen >= settings.min_days_seen

    # For "new": were there any events in the days before, at any hour?
    # And is there enough history to say so?
    window = settings.lookback_days * HOURS_PER_DAY
    seen_in_lookback = (events.shift(1).rolling(window, min_periods=1).max() > 0).to_numpy()
    has_full_history = np.asarray(events.index - lookback >= pd.Timestamp(first_data_hour))[:, None]

    # Label each hour and combination. If more than one type fits, the first one wins.
    is_missing = usually_present & (actual == 0)
    is_drop = (usually_present & (actual > 0) & (baseline >= settings.min_baseline)
               & (actual < settings.drop_ratio * baseline))
    is_new = (actual > 0) & ~seen_in_lookback & has_full_history
    anomaly_type = np.select([is_missing, is_drop, is_new], ["missing", "drop", "new"], default="")
    anomaly_type[~events.index.isin(hours_to_evaluate)] = ""   # History hours aren't reported

    # One row per anomaly
    hour_pos, combination_pos = np.nonzero(anomaly_type != "")
    result = events.columns[combination_pos].to_frame(index=False).replace(NULL_STAND_IN, None)
    result.insert(0, "event_hour", events.index[hour_pos])
    result["anomaly_type"] = anomaly_type[hour_pos, combination_pos]
    result["actual_events"] = actual[hour_pos, combination_pos].astype(int)
    result["baseline_events"] = baseline[hour_pos, combination_pos]
    result["days_seen"] = days_seen[hour_pos, combination_pos]
    return result[RESULT_COLUMNS]


def run_kpi_anomalies(conn: Connection, settings: AnomalySettings | None = None,
                      run: RunStats | None = None) -> pd.DataFrame:
    """
    Check the most recent complete hours again, and replace their anomalies.

    The last hour is skipped. It may still be incomplete. Every run looks back over the last
    recheck_hours hours. So late data can still change an earlier result.

    Args:
        conn: An open database connection.
        settings: The thresholds. Leave it out to use the YAML file.
        run: The run record for pipeline_run_log, if you keep one.

    Returns:
        The anomalies that were saved. It's empty when there was nothing to check.
    """
    settings = settings or load_config().kpi_anomalies
    # Log the thresholds. Then you can always trace an anomaly back to its settings.
    logger.info("[%s] Settings: %s", JOB, settings)
    first_data_hour, last_data_hour = conn.execute(text(
        "SELECT min(event_hour), max(event_hour) FROM kpi_event_volume")).one()
    if last_data_hour is None:
        logger.warning("[%s] kpi_event_volume is empty, nothing to evaluate.", JOB)
        if run:
            run.status = "skipped"
        return pd.DataFrame(columns=RESULT_COLUMNS)

    # The hours to check
    last_complete_hour = last_data_hour - timedelta(hours=1)  # The last hour may still be incomplete
    first_eval_hour = max(last_complete_hour - timedelta(hours=settings.recheck_hours - 1), first_data_hour)
    if last_complete_hour < first_eval_hour:
        logger.info("[%s] Not enough complete hours yet.", JOB)
        if run:
            run.status = "skipped"
        return pd.DataFrame(columns=RESULT_COLUMNS)
    hours = list(pd.date_range(first_eval_hour, last_complete_hour, freq="h"))

    # The volumes of those hours, plus the history before them
    volume = pd.read_sql(text("""
        SELECT event_hour, event_name, business_line, product_name, kpi_group_by,
               sum(unique_events) AS events
        FROM kpi_event_volume
        WHERE event_hour BETWEEN :since AND :until
        GROUP BY event_hour, event_name, business_line, product_name, kpi_group_by
    """), conn, params={"since": first_eval_hour - timedelta(days=settings.lookback_days),
                        "until": last_complete_hour})
    result = detect_anomalies(volume, hours, first_data_hour, settings)

    # Replace the old anomalies of these hours
    replaced_rows = conn.execute(
        text("DELETE FROM kpi_anomaly WHERE event_hour BETWEEN :first_eval_hour AND :last_complete_hour"),
        {"first_eval_hour": first_eval_hour, "last_complete_hour": last_complete_hour}).rowcount
    if not result.empty:
        result.to_sql("kpi_anomaly", conn, schema="public", if_exists="append", index=False,
                      method="multi", chunksize=1000)

    anomaly_counts = result["anomaly_type"].value_counts().to_dict() if len(result) else {}
    logger.info("[%s] Evaluated %s hour(s): %s .. %s -> %s anomalies %s (%s old row(s) replaced)",
                JOB, len(hours), hour_label(first_eval_hour), hour_label(last_complete_hour),
                len(result), anomaly_counts, replaced_rows)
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
    Run the anomaly detection from the command line. Either all anomalies are saved, or none.
    """
    setup_logging()
    run_tracked(JOB, lambda conn, run: run_kpi_anomalies(conn, run=run))


if __name__ == "__main__":
    main()
