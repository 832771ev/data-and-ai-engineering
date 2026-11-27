"""Completeness check: count per event hour x event_name x parameter how often a required value
is empty (rules in dq_event_parameter_rules). Incremental on _ingested_at; results in dq_check_result.

Usage:
    python src/data_validation/check_dq_rules.py          # only what is new since the last run
    python src/data_validation/check_dq_rules.py --full   # ignore the watermark: check all hours
"""
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd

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


# Current rules with requirement code and severity (KPI events can be more severe).
def load_rules(conn) -> pd.DataFrame:
    query = """
        SELECT p.event_name, p.kpi_event, p.parameter, r.code AS requirement,
               CASE WHEN p.kpi_event THEN r.severity_kpi_event
                    ELSE r.severity_other_event END AS severity
        FROM dq_event_parameter_rules p
        JOIN dq_requirement r ON r.requirement_id = p.requirement_id
    """
    return pd.read_sql(query, conn)


# One row per event hour x event_name x parameter with the number of empty values (NULL or '').
def check_events(raw: pd.DataFrame, rules: pd.DataFrame) -> pd.DataFrame:
    raw = raw.replace("", None)  # empty text counts as missing
    raw["event_hour"] = pd.to_datetime(raw["tealium_timestamp_utc"], utc=True).dt.floor("h")
    rules = rules[rules["requirement"].isin(CHECKED_REQUIREMENTS)]

    results = []
    for (event_hour, event_name), events in raw.groupby(["event_hour", "event_name"], dropna=False):
        # "Join" on event_name: the rules that belong to this event
        event_rules = rules[rules["event_name"] == event_name]

        for rule in event_rules.itertuples():
            if rule.parameter in events.columns:
                missing = int(events[rule.parameter].isna().sum())
            else:
                missing = len(events)  # parameter is not a column in the raw table

            results.append({
                "event_hour": None if pd.isna(event_hour) else event_hour,
                "event_name": event_name,
                "parameter": rule.parameter,
                "requirement": rule.requirement,
                "kpi_event": rule.kpi_event,
                "severity": rule.severity,
                "total_events": len(events),
                "missing": missing,
                "missing_pct": round(100 * missing / len(events), 2),
                "status": "fail" if missing > 0 else "pass",
            })

    return pd.DataFrame(results)


# event_names in the data without any rule: these are not checked.
def unknown_events(raw: pd.DataFrame, rules: pd.DataFrame) -> pd.Series:
    unknown = ~raw["event_name"].isin(rules["event_name"])
    return raw.loc[unknown, "event_name"].fillna("<leeg>").value_counts()


# One incremental completeness run in the given transaction; prints a summary per hour.
# Reads only event_name and the rule parameters that exist as raw columns.
def run_checks(conn, full: bool = False, overlap: timedelta = OVERLAP) -> pd.DataFrame:
    rules = load_rules(conn)
    parameters = sorted(set(rules["parameter"]) & raw_columns(conn))
    raw, result = run_incremental(conn, JOB, RESULT_TABLE, lambda raw: check_events(raw, rules),
                                  full=full, overlap=overlap,
                                  select=select_columns(["event_name", *parameters]))
    if result.empty:
        return result

    for hour, part in result.groupby("event_hour", dropna=False):
        events = part.drop_duplicates("event_name")["total_events"].sum()
        print(f"  {hour_label(hour)}: {events} events, {(part['status'] == 'fail').sum()} of {len(part)} checks failed")
    unknown = unknown_events(raw, rules)
    if not unknown.empty:
        print(f"  event_names without rules (not checked): {unknown.to_dict()}")
    return result


# Script entry point: results and watermark in one transaction.
def main() -> None:
    engine = get_engine()
    with engine.begin() as conn:
        run_checks(conn, full="--full" in sys.argv)


if __name__ == "__main__":
    main()
