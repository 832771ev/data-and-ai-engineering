"""Convert the wide data-quality matrix (docs/preprocess_dataquality.csv)
into a vertical rules file: one row per event_name x parameter.

Output columns: event_name, kpi_event, parameter, requirement
requirement values: non_nullable | required | if_available | not_applicable

The CSV keeps the readable code. On load, sql/schema/03_create_dq_event_parameter_rules.sql
translates it to dq_requirement.requirement_id (SMALLINT FK); keep the codes in
REQUIREMENT_MAP in sync with the dq_requirement seed there.
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "docs" / "preprocess_dataquality.csv"
TARGET = ROOT / "data-and-ai-engineering" / "config" / "dq_event_parameter_rules.csv"

REQUIREMENT_MAP = {
    "!! NON NULLABLE": "non_nullable",
    "! REQUIRED": "required",
    "? IF AVAILABLE": "if_available",
    "✔ NOT APPLICABLE": "not_applicable",
}
# Lower number = stricter; used to resolve duplicate event rows.
STRICTNESS = {"non_nullable": 1, "required": 2, "not_applicable": 3, "if_available": 4}

# Manual fixes for gaps in the source matrix.
OVERRIDES = {
    # Empty in source; neighbouring site_* fields for consent are not_applicable.
    ("consent", "site_product_name"): "not_applicable",
}


def main() -> None:
    with SOURCE.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f, delimiter=";"))

    header, data = rows[0], rows[1:]
    params = header[2:]
    rules: dict[tuple[str, str], tuple[bool, str]] = {}
    warnings: list[str] = []

    for row in data:
        event, kpi = row[0].strip(), row[1].strip().lower() == "yes"
        for param, raw in zip(params, row[2:]):
            key = (event, param)
            if key in OVERRIDES:
                req = OVERRIDES[key]
                warnings.append(f"override {event}.{param}: {raw!r} -> {req}")
            elif raw.strip() in REQUIREMENT_MAP:
                req = REQUIREMENT_MAP[raw.strip()]
            else:
                sys.exit(f"Unknown value {raw!r} for {event}.{param}")

            if key in rules and rules[key][1] != req:
                keep = min(rules[key][1], req, key=STRICTNESS.get)
                warnings.append(f"duplicate {event}.{param}: {rules[key][1]} vs {req} -> {keep}")
                req = keep
            rules[key] = (kpi, req)

    TARGET.parent.mkdir(parents=True, exist_ok=True)
    with TARGET.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["event_name", "kpi_event", "parameter", "requirement"])
        for (event, param), (kpi, req) in rules.items():
            w.writerow([event, str(kpi).lower(), param, req])

    for msg in warnings:
        print("WARN", msg)
    print(f"Wrote {len(rules)} rules to {TARGET}")


if __name__ == "__main__":
    main()
