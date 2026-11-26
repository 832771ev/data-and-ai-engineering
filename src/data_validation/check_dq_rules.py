"""Check Tealium raw events against the rules in dq_event_parameter_rules.

Per event_name: look up the rules for that event, then count per parameter
how many events have an empty value (NULL or empty string).

Which files still need a check is tracked in tealium_load_log.dq_checked_at
(NULL = not checked). Per file, the results are written to dq_check_result and
dq_checked_at is set in one transaction: if anything fails, the file stays
unchecked and is picked up again on the next run.
To re-check a file (e.g. after changing the rules), set its dq_checked_at to NULL.

Usage:
    python src/data_validation/check_dq_rules.py                      # all unchecked files
    python src/data_validation/check_dq_rules.py <source_file.parquet> # (re)check one file
"""
import os
import sys
from urllib.parse import quote_plus

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

# Only these requirements demand a filled value; the others may be empty.
CHECKED_REQUIREMENTS = ("non_nullable", "required")


def get_engine():
    load_dotenv()
    database_url = (
        f"postgresql+psycopg2://{os.environ['POSTGRES_USER']}"
        f":{quote_plus(os.environ['POSTGRES_PASSWORD'])}"
        f"@{os.environ.get('POSTGRES_HOST', 'localhost')}"
        f":{os.environ.get('POSTGRES_PORT', '5432')}"
        f"/{os.environ['POSTGRES_DB']}"
    )
    return create_engine(database_url)


def load_rules(engine) -> pd.DataFrame:
    """Rules with requirement code and severity, as they are right now.
    The severity is stored with each result, so history keeps the severity of its check time."""
    query = """
        SELECT event_name, kpi_event, parameter, requirement, severity
        FROM dq_event_parameter_severity
    """
    return pd.read_sql(query, engine)


def load_raw(engine, source_file: str) -> pd.DataFrame:
    """All events of one loaded file."""
    query = text("SELECT * FROM tealium_ingestion_raw WHERE source_file = :f")
    return pd.read_sql(query, engine, params={"f": source_file})


def unchecked_source_files(engine) -> list[str]:
    query = """
        SELECT source_file FROM tealium_load_log
        WHERE dq_checked_at IS NULL
        ORDER BY loaded_at
    """
    return pd.read_sql(query, engine)["source_file"].tolist()


def save_result(engine, source_file: str, result: pd.DataFrame) -> None:
    """Replace this file's results and mark it as checked, in one transaction."""
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM dq_check_result WHERE source_file = :f"), {"f": source_file})
        result.assign(source_file=source_file).to_sql(
            "dq_check_result", conn, schema="public", if_exists="append", index=False
        )
        conn.execute(
            text("UPDATE tealium_load_log SET dq_checked_at = now() WHERE source_file = :f"),
            {"f": source_file},
        )


def check_events(raw: pd.DataFrame, rules: pd.DataFrame) -> pd.DataFrame:
    """One result row per event hour x event_name x parameter with the number of empty values."""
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


def unknown_events(raw: pd.DataFrame, rules: pd.DataFrame) -> pd.Series:
    """event_names in the data without any rule: these are not checked."""
    unknown = ~raw["event_name"].isin(rules["event_name"])
    return raw.loc[unknown, "event_name"].fillna("<leeg>").value_counts()


def check_file(engine, source_file: str, rules: pd.DataFrame) -> None:
    raw = load_raw(engine, source_file)
    result = check_events(raw, rules)
    save_result(engine, source_file, result)

    failures = result[result["status"] == "fail"]
    print(f"{source_file}: {len(raw)} events, {len(failures)} of {len(result)} checks failed")

    unknown = unknown_events(raw, rules)
    if not unknown.empty:
        print(f"  event_names without rules (not checked): {unknown.to_dict()}")


def main() -> None:
    engine = get_engine()
    files = sys.argv[1:] or unchecked_source_files(engine)
    if not files:
        print("No unchecked files.")
        return

    rules = load_rules(engine)
    for source_file in files:
        check_file(engine, source_file, rules)


if __name__ == "__main__":
    main()
