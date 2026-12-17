"""
Convert the data-quality matrix into a rules file and a KPI settings file.

The spreadsheet stores requirements in a wide format: one row per event
and one column per parameter. This script converts it into a row per
event and parameter, making it easier to use in the data-quality checks.

The first three columns of the matrix are not parameters:
event name, KPI event (yes/no) and KPI group by (how a KPI event is split
when counting, see KPI_GROUP_BY in common/tealium.py).

Usage:
    python src/data_validation/build_dq_rules.py
"""
import csv
import logging
import sys
from pathlib import Path

# Run as a script: make src/ importable
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.log import setup_logging  # noqa: E402
from common.tealium import KPI_GROUP_BY  # noqa: E402

logger = logging.getLogger(__name__)

# Source matrix and target files (project root = data-and-ai-engineering).
PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "config"
SOURCE = CONFIG_DIR / "preprocess_dataquality.csv"
RULES_TARGET = CONFIG_DIR / "dq_event_parameter_rules.csv"
KPI_SETTINGS_TARGET = CONFIG_DIR / "kpi_event_setting.csv"

# The columns before the parameters, in this order.
LEADING_COLUMNS = ["event name", "KPI event", "KPI group by"]

# Values in the source matrix -> requirement codes.
REQUIREMENT_MAP = {
    "NON NULLABLE": "non_nullable",
    "REQUIRED": "required",
    "IF AVAILABLE": "if_available",
    "NOT APPLICABLE": "not_applicable",
}

# A rule: (event_name, parameter) -> (kpi_event, requirement).
Rules = dict[tuple[str, str], tuple[bool, str]]
# KPI settings: event_name -> KPI group by (only KPI events).
KpiSettings = dict[str, str]


def read_matrix(source: Path = SOURCE) -> tuple[list[str], list[list[str]]]:
    """
    Read the semicolon-separated matrix exported from the spreadsheet.

    The file uses utf-8-sig to handle the invisible character Excel can add
    at the start of a CSV file. Without it, the first column name may be
    read incorrectly.

    Args:
        source: Path to the CSV matrix.

    Returns:
        A tuple (header, data_rows). The header starts with LEADING_COLUMNS,
        followed by the parameter names.
    """
    with source.open(encoding="utf-8-sig", newline="") as source_file:
        rows = list(csv.reader(source_file, delimiter=";"))
    return rows[0], rows[1:]


def translate_matrix(header: list[str], data_rows: list[list[str]]) -> tuple[Rules, KpiSettings]:
    """
    Convert each cell in the matrix into a requirement code, and read the KPI settings.

    Mistakes stop the script instead of being silently ignored, so incorrect
    rules never end up in the files. All mistakes are reported at once:
    an unexpected header, a duplicate event, an unknown requirement, an
    unknown KPI group by, or a KPI event split by a field that is
    NOT APPLICABLE for that event. KPI group by is ignored for non-KPI events.

    Args:
        header: The header row of the matrix.
        data_rows: The remaining rows, one per event.

    Returns:
        A tuple (rules, kpi_settings).
    """
    if [column.strip() for column in header[:len(LEADING_COLUMNS)]] != LEADING_COLUMNS:
        sys.exit(f"The matrix must start with the columns {LEADING_COLUMNS}, found {header[:len(LEADING_COLUMNS)]}")

    parameters = [parameter.strip() for parameter in header[len(LEADING_COLUMNS):]]
    rules: Rules = {}
    kpi_settings: KpiSettings = {}
    errors: list[str] = []
    seen_events: set[str] = set()

    for row in data_rows:
        event_name, kpi_flag, group_by = (cell.strip() for cell in row[:len(LEADING_COLUMNS)])
        is_kpi_event = kpi_flag.lower() == "yes"
        if event_name in seen_events:
            errors.append(f"Duplicate event {event_name!r}")
            continue
        seen_events.add(event_name)

        for parameter, cell_value in zip(parameters, row[len(LEADING_COLUMNS):]):
            requirement = REQUIREMENT_MAP.get(cell_value.strip())
            if requirement is None:
                errors.append(f"Unknown requirement {cell_value!r} for {event_name}.{parameter}")
            rules[(event_name, parameter)] = (is_kpi_event, requirement)

        if not is_kpi_event:
            continue
        if group_by not in KPI_GROUP_BY:
            errors.append(f"Unknown KPI group by {group_by!r} for {event_name} "
                          f"(expected one of {list(KPI_GROUP_BY)})")
            continue
        for field in KPI_GROUP_BY[group_by]:
            if rules.get((event_name, field), (None, None))[1] == "not_applicable":
                errors.append(f"{event_name}: KPI group by {group_by!r} splits by {field}, "
                              f"but {field} is NOT APPLICABLE for this event")
        kpi_settings[event_name] = group_by

    if errors:
        sys.exit("The DQ matrix has errors, nothing was written:\n  " + "\n  ".join(errors))
    return rules, kpi_settings


def write_rules(rules: Rules, target: Path = RULES_TARGET) -> None:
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


def write_kpi_settings(kpi_settings: KpiSettings, target: Path = KPI_SETTINGS_TARGET) -> None:
    """
    Write the KPI group by per KPI event as a CSV, creating the folder if needed.

    Args:
        kpi_settings: event_name -> KPI group by.
        target: Path of the CSV to write.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as target_file:
        writer = csv.writer(target_file)
        writer.writerow(["event_name", "kpi_group_by"])
        writer.writerows(kpi_settings.items())


def main() -> None:
    """
    Script entry point: read the matrix, translate it and write both files.

    Load them into the database with src/database/setup_database.py.
    """
    setup_logging()
    header, data_rows = read_matrix()
    rules, kpi_settings = translate_matrix(header, data_rows)
    write_rules(rules)
    write_kpi_settings(kpi_settings)
    logger.info("Wrote %s rules to %s", len(rules), RULES_TARGET)
    logger.info("Wrote %s KPI events to %s", len(kpi_settings), KPI_SETTINGS_TARGET)


if __name__ == "__main__":
    main()
