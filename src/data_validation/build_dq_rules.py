"""
Convert the data-quality matrix into a rules file.

The spreadsheet stores requirements in a wide format: one row per event
and one column per parameter. This script converts it into a row per
event and parameter, making it easier to use in the data-quality checks.

Usage:
    python src/data_validation/build_dq_rules.py
"""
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

# A rule: (event_name, parameter) -> (kpi_event, requirement).
Rules = dict[tuple[str, str], tuple[bool, str]]


def read_matrix(source: Path = SOURCE) -> tuple[list[str], list[list[str]]]:
    """
    Read the semicolon-separated matrix exported from the spreadsheet.

    The file uses utf-8-sig to handle the invisible character Excel can add
    at the start of a CSV file. Without it, the first column name may be
    read incorrectly.

    Args:
        source: Path to the CSV matrix.

    Returns:
        A tuple (header, data_rows). The header contains the event name,
        KPI flag and parameter names.
    """
    with source.open(encoding="utf-8-sig", newline="") as source_file:
        rows = list(csv.reader(source_file, delimiter=";"))
    return rows[0], rows[1:]


def translate_matrix(header: list[str], data_rows: list[list[str]]) -> tuple[Rules, list[str]]:
    """
    Convert each cell in the matrix into a requirement code.

    Duplicate events keep the strictest requirement, and manual overrides
    are applied where needed. Both cases produce a warning so you can see
    what was changed.

    Unknown symbols stop the script instead of being silently ignored.
    This prevents incorrect requirements from ending up in the rules file.

    Args:
        header: The header row of the matrix.
        data_rows: The remaining rows, one per event.

    Returns:
        A tuple (rules, warnings).
    """
    parameters = header[2:]
    rules: Rules = {}
    warnings: list[str] = []

    for row in data_rows:
        event_name, is_kpi_event = row[0].strip(), row[1].strip().lower() == "yes"
        for parameter, cell_value in zip(parameters, row[2:]):
            rule_key = (event_name, parameter)
            if rule_key in OVERRIDES:
                requirement = OVERRIDES[rule_key]
                warnings.append(f"override {event_name}.{parameter}: {cell_value!r} -> {requirement}")
            elif cell_value.strip() in REQUIREMENT_MAP:
                requirement = REQUIREMENT_MAP[cell_value.strip()]
            else:
                sys.exit(f"Unknown value {cell_value!r} for {event_name}.{parameter}")

            if rule_key in rules and rules[rule_key][1] != requirement:
                strictest = min(rules[rule_key][1], requirement, key=STRICTNESS.get)
                warnings.append(f"duplicate {event_name}.{parameter}: "
                                f"{rules[rule_key][1]} vs {requirement} -> {strictest}")
                requirement = strictest
            rules[rule_key] = (is_kpi_event, requirement)

    return rules, warnings


def write_rules(rules: Rules, target: Path = TARGET) -> None:
    """
    Write the rules as a vertical CSV, creating the folder if needed.

    Args:
        rules: The translated rules.
        target: Path of the CSV to write.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as target_file:
        writer = csv.writer(target_file)
        writer.writerow(["event_name", "kpi_event", "parameter", "requirement"])
        for (event_name, parameter), (is_kpi_event, requirement) in rules.items():
            writer.writerow([event_name, str(is_kpi_event).lower(), parameter, requirement])


def main() -> None:
    """
    Script entry point: read the matrix, translate it, write the rules file, report warnings.
    """
    header, data_rows = read_matrix()
    rules, warnings = translate_matrix(header, data_rows)
    write_rules(rules)

    for warning in warnings:
        print("WARN", warning)
    print(f"Wrote {len(rules)} rules to {TARGET}")


if __name__ == "__main__":
    main()
