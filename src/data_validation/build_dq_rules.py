"""Convert the wide data-quality matrix (docs/preprocess_dataquality.csv) into a vertical
rules file: one row per event_name x parameter (event_name, kpi_event, parameter, requirement)."""
import csv
import sys
from pathlib import Path

# Source matrix and target rules file.
ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "docs" / "preprocess_dataquality.csv"
TARGET = ROOT / "data-and-ai-engineering" / "config" / "dq_event_parameter_rules.csv"

# Symbols in the source matrix -> requirement codes.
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


# Read the matrix, translate every cell to a requirement code and write the vertical CSV.
# Duplicate event rows keep the strictest requirement; unknown values stop the script.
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

    # Write the vertical rules file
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
