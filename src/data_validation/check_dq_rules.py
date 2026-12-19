"""
Completeness check: how often is a required value empty?

The rules in dq_event_parameter_rules say which parameters must be filled. This check counts
how often they're empty. It does so per hour, per event and per parameter. Only new data is
checked, and the results go to dq_check_result.

Usage:
    python src/data_validation/check_dq_rules.py          # Only what's new since the last run
    python src/data_validation/check_dq_rules.py --full   # Every hour, from the start
"""
import logging
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import Connection, text

# When you run this file directly, Python needs src/ to find the other modules
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.incremental import OVERLAP, hour_label, run_incremental, select_columns  # noqa: E402
from common.log import setup_logging  # noqa: E402
from common.run_log import RunStats, run_tracked  # noqa: E402

logger = logging.getLogger(__name__)

# The name of this job and the table it writes to. The watermark is saved under the job name.
JOB = "dq_check"
RESULT_TABLE = "dq_check_result"


def raw_columns(conn: Connection) -> set[str]:
    """
    Find out which columns the raw table has.

    A rule can mention a parameter that isn't a column yet. Only existing columns are read.
    The rest count as empty.

    Args:
        conn: An open database connection.

    Returns:
        The column names of the raw table.
    """
    return set(pd.read_sql(text("""
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'tealium_ingestion_raw'
    """), conn)["column_name"])


def load_rules(conn: Connection) -> pd.DataFrame:
    """
    Load the rules, with what's required and how serious a miss is.

    A missing value weighs more for a KPI event. That's why the severity depends on the type
    of event.

    Args:
        conn: An open database connection.

    Returns:
        One row per rule, with the event, the parameter, the requirement and the severity.
    """
    query = """
        SELECT p.event_name, p.kpi_event, p.parameter, r.code AS requirement,
               CASE WHEN p.kpi_event THEN r.severity_kpi_event
                    ELSE r.severity_other_event END AS severity
        FROM dq_event_parameter_rules p
        JOIN dq_requirement r ON r.requirement_id = p.requirement_id
    """
    return pd.read_sql(query, conn)


def check_events(raw: pd.DataFrame, rules: pd.DataFrame) -> pd.DataFrame:
    """
    Count the empty values per hour, per event and per parameter.

    Empty means no value or an empty text. A parameter without a column in the raw table is
    empty for every event.

    Args:
        raw: The raw events. They need at least the timestamp and the event name.
        rules: The rules from load_rules().

    Returns:
        One row per hour, event and parameter. Each row has the counts, the share that's
        missing and whether the check passed.
    """
    events = raw.replace("", None)  # Empty text counts as missing. The original stays as it is.
    events["event_hour"] = pd.to_datetime(events["tealium_timestamp_utc"], utc=True).dt.floor("h")

    results = []
    for (event_hour, event_name), hour_events in events.groupby(["event_hour", "event_name"], dropna=False):
        event_rules = rules[rules["event_name"] == event_name]

        for rule in event_rules.itertuples():
            if rule.parameter in hour_events.columns:
                missing = int(hour_events[rule.parameter].isna().sum())
            else:
                missing = len(hour_events)  # The parameter has no column in the raw table

            results.append({
                "event_hour": None if pd.isna(event_hour) else event_hour,
                "event_name": event_name,
                "parameter": rule.parameter,
                "requirement": rule.requirement,
                "kpi_event": rule.kpi_event,
                "severity": rule.severity,
                "total_events": len(hour_events),
                "missing": missing,
                "missing_pct": round(100 * missing / len(hour_events), 2),
                "status": "fail" if missing > 0 else "pass",
            })

    return pd.DataFrame(results)


def unknown_events(raw: pd.DataFrame, rules: pd.DataFrame) -> pd.Series:
    """
    Find events in the data that have no rules at all.

    Those events aren't checked. Putting them in the log makes sure you notice a new event.

    Args:
        raw: The raw events, with their event name.
        rules: The rules from load_rules().

    Returns:
        The number of rows per unknown event. An empty event name shows up as "<leeg>".
    """
    has_no_rule = ~raw["event_name"].isin(rules["event_name"])
    return raw.loc[has_no_rule, "event_name"].fillna("<leeg>").value_counts()


def run_checks(conn: Connection, full: bool = False, overlap: timedelta = OVERLAP,
               run: RunStats | None = None) -> pd.DataFrame:
    """
    Run the completeness check on everything that's new.

    You get a summary per hour in the log. Events without rules show up as a warning.

    Args:
        conn: An open database connection.
        full: Check every hour, not just the new ones.
        overlap: How far before the watermark to start reading.
        run: The run record for pipeline_run_log, if you keep one.

    Returns:
        The results saved in dq_check_result. It's empty when there was nothing new.
    """
    rules = load_rules(conn)
    parameters = sorted(set(rules["parameter"]) & raw_columns(conn))
    logger.info("[%s] %s rule(s) loaded; %s parameter column(s) present in the raw table.",
                JOB, len(rules), len(parameters))
    raw, result = run_incremental(conn, JOB, RESULT_TABLE, lambda raw_events: check_events(raw_events, rules),
                                  full=full, overlap=overlap,
                                  select=select_columns(["event_name", *parameters]), run=run)
    if result.empty:
        return result

    for hour, hour_result in result.groupby("event_hour", dropna=False):
        event_count = hour_result.drop_duplicates("event_name")["total_events"].sum()
        failed_checks = (hour_result["status"] == "fail").sum()
        logger.info("[%s] %s: %s events, %s of %s checks failed",
                    JOB, hour_label(hour), event_count, failed_checks, len(hour_result))
    failed_total = int((result["status"] == "fail").sum())
    unknown = unknown_events(raw, rules)
    if not unknown.empty:
        logger.warning("[%s] event_names without rules (not checked): %s", JOB, unknown.to_dict())
    if run:
        run.details = f"{failed_total} of {len(result)} checks failed"
        if not unknown.empty:
            run.details += f"; {len(unknown)} event_name(s) without rules"
    return result


def main() -> None:
    """
    Run the check from the command line.

    Add --full to check every hour from the start.
    """
    setup_logging()
    run_tracked(JOB, lambda conn, run: run_checks(conn, full="--full" in sys.argv, run=run))


if __name__ == "__main__":
    main()
