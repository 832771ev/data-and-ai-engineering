"""Completeness check: how often is a required value empty?

For every event hour x event_name x parameter, this counts the rows where a required value is
missing, based on the rules in dq_event_parameter_rules. It runs incrementally on
`_ingested_at` and writes its results to dq_check_result.

Usage:
    python src/data_validation/check_dq_rules.py          # only what is new since the last run
    python src/data_validation/check_dq_rules.py --full   # ignore the watermark: check all hours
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
from common.incremental import (OVERLAP, hour_label, raw_columns, run_incremental,  # noqa: E402
                                select_columns)
from common.log import setup_logging  # noqa: E402
from common.run_log import RunStats, run_tracked  # noqa: E402

logger = logging.getLogger(__name__)

# Job name (watermark) and result table of this check.
JOB = "dq_check"
RESULT_TABLE = "dq_check_result"



def load_rules(conn: Connection) -> pd.DataFrame:
    """
    Load the rules, with their requirement code and severity.

    The table only holds checked requirements (non_nullable, required). The severity depends
    on whether the event is a KPI event.

    Args:
        conn: An open database connection.

    Returns:
        One row per rule: event_name, kpi_event, parameter, requirement, severity.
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
    Count the empty values per event hour x event_name x parameter.

    "Empty" means NULL or an empty string. A parameter that is not a column in the raw
    table counts as empty for every event.

    Args:
        raw: Raw events with at least tealium_timestamp_utc and event_name.
        rules: Rules as returned by load_rules().

    Returns:
        One row per event hour x event_name x checked parameter, with the counts, the
        percentage missing and a pass/fail status. The input DataFrame is left unchanged.
    """
    events = raw.replace("", None)  # empty text counts as missing; replace() returns a copy
    events["event_hour"] = pd.to_datetime(events["tealium_timestamp_utc"], utc=True).dt.floor("h")

    results = []
    for (event_hour, event_name), hour_events in events.groupby(["event_hour", "event_name"], dropna=False):
        event_rules = rules[rules["event_name"] == event_name]

        for rule in event_rules.itertuples():
            if rule.parameter in hour_events.columns:
                missing = int(hour_events[rule.parameter].isna().sum())
            else:
                missing = len(hour_events)  # parameter is not a column in the raw table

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
    Find event_names in the data that have no rule at all.

    These events are not checked; logging them makes a new event without rules visible.

    Args:
        raw: Raw events with an event_name column.
        rules: Rules as returned by load_rules().

    Returns:
        Number of rows per unknown event_name; an empty event_name is shown as "<leeg>".
    """
    has_no_rule = ~raw["event_name"].isin(rules["event_name"])
    return raw.loc[has_no_rule, "event_name"].fillna("<leeg>").value_counts()


def run_checks(conn: Connection, full: bool = False, overlap: timedelta = OVERLAP,
               run: RunStats | None = None) -> pd.DataFrame:
    """
    Do one incremental completeness run in the given transaction.

    Only event_name and the rule parameters that exist as raw columns are read. Logs a
    summary per hour, and a warning with the event_names without rules.

    Args:
        conn: An open database connection (inside a transaction).
        full: Ignore the watermark and check every hour.
        overlap: How far before the watermark to start reading again.
        run: Run record to fill for pipeline_run_log, if any.

    Returns:
        The result rows written to dq_check_result (empty if there was nothing new).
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
    Script entry point: results and watermark in one transaction.

    Pass --full on the command line to ignore the watermark and check all hours.
    """
    setup_logging()
    run_tracked(JOB, lambda conn, run: run_checks(conn, full="--full" in sys.argv, run=run))


if __name__ == "__main__":
    main()
