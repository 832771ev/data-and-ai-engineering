"""
Turn the KPI matrix into the rules the data quality checks use.

The KPI matrix is a spreadsheet from the business. It says which parameters each event must
have filled. You'll find it in config/tealium_kpi_matrix_YYYYMMDD.csv. This script reads the
newest version, checks it for mistakes and loads it into two tables:

- dq_event_parameter_rules: what is expected of each parameter of each event.
- kpi_event_setting: how each KPI event is split when it's counted.

If the matrix has a mistake, nothing is loaded. You'll get a list of everything to fix.

Run it after setup_database.py, and again whenever the matrix changes. If you changed
"KPI group by", recount the KPI volumes with `kpi_volume.py --full`.

Usage:
    python src/data_validation/build_dq_rules.py
"""
import csv
import logging
import sys
from collections import Counter
from pathlib import Path

from sqlalchemy import Connection, text

# When you run this file directly, Python needs src/ to find the other modules
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.incremental import get_engine  # noqa: E402
from common.log import setup_logging  # noqa: E402
from common.tealium import KPI_GROUP_BY  # noqa: E402

logger = logging.getLogger(__name__)

# The config folder: in the project locally, /opt/airflow/config in Docker.
CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"
# Every version has a date (YYYYMMDD) in its name, so the newest one sorts last.
KPI_MATRIX_PATTERN = "tealium_kpi_matrix_*.csv"

# The first three columns describe the event. Every column after them is a parameter.
LEADING_COLUMNS = ["event name", "KPI event", "KPI group by"]

# What the business writes in the matrix, and the code the database uses for it.
REQUIREMENT_MAP = {
    "NON NULLABLE": "non_nullable",
    "REQUIRED": "required",
    "IF AVAILABLE": "if_available",
    "NOT APPLICABLE": "not_applicable",
}

# One rule per event and parameter: is it a KPI event, and what's required.
# For example {("purchase", "site_product_name"): (True, "required")}.
Rules = dict[tuple[str, str], tuple[bool, str]]
# How each KPI event is split, for example {"purchase": "business_line_product"}.
KpiSettings = dict[str, str]


def latest_kpi_matrix(config_dir: Path = CONFIG_DIR) -> Path:
    """
    Find the newest KPI matrix, so you never have to change the code for a new version.

    Args:
        config_dir: The folder with the KPI matrix files.

    Returns:
        The file with the latest date in its name.
    """
    kpi_matrix_files = sorted(config_dir.glob(KPI_MATRIX_PATTERN))
    if not kpi_matrix_files:
        sys.exit(f"No Tealium DQ matrix found: expected {config_dir / 'tealium_kpi_matrix_YYYYMMDD.csv'}")
    return kpi_matrix_files[-1]


def read_kpi_matrix(source: Path) -> tuple[list[str], list[list[str]]]:
    """
    Read the KPI matrix, as exported from Excel (separated by semicolons).

    Args:
        source: The KPI matrix file.

    Returns:
        The header row and the rows below it, one row per event.
    """
    with source.open(encoding="utf-8-sig", newline="") as source_file:
        rows = list(csv.reader(source_file, delimiter=";"))
    return rows[0], rows[1:]


def translate_kpi_matrix(header: list[str], data_rows: list[list[str]]) -> tuple[Rules, KpiSettings]:
    """
    Turn every cell of the KPI matrix into a rule, and check the matrix while doing so.

    Any mistake stops the script. Think of a typo, an event that appears twice, or a KPI split
    by a parameter the event doesn't have. You get a list of all mistakes at once, and the
    database stays as it was.

    Args:
        header: The header row of the KPI matrix.
        data_rows: The rows below it, one per event.

    Returns:
        The rules, and how each KPI event is split.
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
        sys.exit("The Tealium DQ matrix has errors, nothing was loaded:\n  " + "\n  ".join(errors))
    return rules, kpi_settings


def load_tables(conn: Connection, rules: Rules, kpi_settings: KpiSettings) -> None:
    """
    Replace the rules in the database with the new ones.

    Only rules the checks actually test are stored: "NON NULLABLE" and "REQUIRED".
    "IF AVAILABLE" and "NOT APPLICABLE" aren't checked, so they're left out.

    Args:
        conn: An open database connection.
        rules: The rules from the KPI matrix.
        kpi_settings: How each KPI event is split.
    """
    requirement_ids = dict(conn.execute(text("SELECT code, requirement_id FROM dq_requirement")).all())
    rule_rows = [{"event_name": event_name, "kpi_event": is_kpi_event, "parameter": parameter,
                  "requirement_id": requirement_ids[requirement]}
                 for (event_name, parameter), (is_kpi_event, requirement) in rules.items()
                 if requirement in requirement_ids]
    setting_rows = [{"event_name": event_name, "kpi_group_by": group_by}
                    for event_name, group_by in kpi_settings.items()]

    conn.execute(text("DELETE FROM dq_event_parameter_rules"))
    conn.execute(text("""
        INSERT INTO dq_event_parameter_rules (event_name, kpi_event, parameter, requirement_id)
        VALUES (:event_name, :kpi_event, :parameter, :requirement_id)
    """), rule_rows)
    conn.execute(text("DELETE FROM kpi_event_setting"))
    conn.execute(text("INSERT INTO kpi_event_setting (event_name, kpi_group_by) VALUES (:event_name, :kpi_group_by)"),
                 setting_rows)

    checked = Counter(requirement for _, requirement in rules.values() if requirement in requirement_ids)
    logger.info("Loaded %s rule(s) into dq_event_parameter_rules: %s", len(rule_rows), dict(checked))
    logger.info("Loaded %s KPI event(s) into kpi_event_setting: %s",
                len(setting_rows), dict(Counter(kpi_settings.values())))


def main() -> None:
    """
    Read the newest KPI matrix, check it, and load it. Both tables are replaced together:
    either everything is loaded, or nothing is.
    """
    setup_logging()
    source = latest_kpi_matrix()
    logger.info("Reading Tealium DQ matrix %s", source.name)
    header, data_rows = read_kpi_matrix(source)
    rules, kpi_settings = translate_kpi_matrix(header, data_rows)
    with get_engine().begin() as conn:
        load_tables(conn, rules, kpi_settings)


if __name__ == "__main__":
    main()
