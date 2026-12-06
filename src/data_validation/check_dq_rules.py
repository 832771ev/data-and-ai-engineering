"""Completeness check: how often is a required value empty?

For every event hour x event_name x parameter, this counts the rows where a required value is
missing, based on the rules in dq_event_parameter_rules. It runs incrementally on
`_ingested_at` and writes its results to dq_check_result.

Usage:
    python src/data_validation/check_dq_rules.py          # only what is new since the last run
    python src/data_validation/check_dq_rules.py --full   # ignore the watermark: check all hours
"""
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import Connection

# Run as a script: make src/ importable
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.incremental import (OVERLAP, get_engine, hour_label, raw_columns,  # noqa: E402
                                run_incremental, select_columns)

# Job name (watermark) and result table of this check.
JOB = "dq_check"
RESULT_TABLE = "dq_check_result"

# Only these requirements demand a filled value; the others may be empty.
CHECKED_REQUIREMENTS = ("non_nullable", "required")


def load_rules(conn: Connection) -> pd.DataFrame:
    """
    Load the current rules, with their requirement code and severity.

    The severity depends on the event: the same empty parameter can be a "warning" on an
    ordinary event and "critical" on a KPI event. That decision is made here, in SQL, so the
    check itself doesn't have to care.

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

    "Empty" means NULL *or* an empty string. Tealium sends both, and from a data-quality
    point of view there's no difference. A parameter that doesn't exist as a column at all
    counts as empty for every event, because, well, it's not there.

    Args:
        raw: Raw events with at least tealium_timestamp_utc and event_name.
        rules: Rules as returned by load_rules().

    Returns:
        One row per event hour x event_name x checked parameter, with the counts, the
        percentage missing and a pass/fail status. The input DataFrame is left unchanged.
    """
    events = raw.replace("", None)  # empty text counts as missing; replace() returns a copy
    events["event_hour"] = pd.to_datetime(events["tealium_timestamp_utc"], utc=True).dt.floor("h")
    checked_rules = rules[rules["requirement"].isin(CHECKED_REQUIREMENTS)]

    results = []
    for (event_hour, event_name), hour_events in events.groupby(["event_hour", "event_name"], dropna=False):
        # "Join" on event_name: the rules that belong to this event
        event_rules = checked_rules[checked_rules["event_name"] == event_name]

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

    These events aren't checked, and that's easy to miss. A brand-new event shows up, no one
    adds rules for it, and the dashboard stays green. This function makes them visible.

    Args:
        raw: Raw events with an event_name column.
        rules: Rules as returned by load_rules().

    Returns:
        Number of rows per unknown event_name; an empty event_name is shown as "<leeg>".
    """
    has_no_rule = ~raw["event_name"].isin(rules["event_name"])
    return raw.loc[has_no_rule, "event_name"].fillna("<leeg>").value_counts()


def run_checks(conn: Connection, full: bool = False, overlap: timedelta = OVERLAP) -> pd.DataFrame:
    """
    Do one incremental completeness run in the given transaction.

    Only event_name and the rule parameters that actually exist as raw columns are read.
    After the run, a short summary per hour is printed, plus a list of event_names that had
    no rules (and so weren't checked).

    Args:
        conn: An open database connection (inside a transaction).
        full: Ignore the watermark and check every hour.
        overlap: How far before the watermark to start reading again.

    Returns:
        The result rows written to dq_check_result (empty if there was nothing new).
    """
    rules = load_rules(conn)
    parameters = sorted(set(rules["parameter"]) & raw_columns(conn))
    raw, result = run_incremental(conn, JOB, RESULT_TABLE, lambda raw_events: check_events(raw_events, rules),
                                  full=full, overlap=overlap,
                                  select=select_columns(["event_name", *parameters]))
    if result.empty:
        return result

    for hour, hour_result in result.groupby("event_hour", dropna=False):
        event_count = hour_result.drop_duplicates("event_name")["total_events"].sum()
        failed_checks = (hour_result["status"] == "fail").sum()
        print(f"  {hour_label(hour)}: {event_count} events, {failed_checks} of {len(hour_result)} checks failed")
    unknown = unknown_events(raw, rules)
    if not unknown.empty:
        print(f"  event_names without rules (not checked): {unknown.to_dict()}")
    return result


def main() -> None:
    """
    Script entry point: results and watermark in one transaction.

    Pass --full on the command line to ignore the watermark and check all hours.
    """
    engine = get_engine()
    with engine.begin() as conn:
        run_checks(conn, full="--full" in sys.argv)


if __name__ == "__main__":
    main()
