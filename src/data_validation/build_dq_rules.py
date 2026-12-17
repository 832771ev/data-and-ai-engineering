"""
Load the data-quality matrix into the tables dq_event_parameter_rules and kpi_event_setting.

The matrix (config/preprocess_dataquality.csv) has one row per event and one column per
parameter. This script checks it, converts it into one rule per event and parameter, and
replaces the content of both tables in one transaction.

The first three columns of the matrix are not parameters:
event name, KPI event (yes/no) and KPI group by (how a KPI event is split
when counting, see KPI_GROUP_BY in common/tealium.py).

Run after setup_database.py (which creates the tables), and after every change to the matrix.
After a change to KPI group by, recount with `kpi_volume.py --full`.

Usage:
    python src/data_validation/build_dq_rules.py
"""
import csv
import logging
import sys
from collections import Counter
from pathlib import Path

from sqlalchemy import Connection, text

# Run as a script: make src/ importable
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.incremental import get_engine  # noqa: E402
from common.log import setup_logging  # noqa: E402
from common.tealium import KPI_GROUP_BY  # noqa: E402

logger = logging.getLogger(__name__)

# Project root/config, or /opt/airflow/config in Docker.
SOURCE = Path(__file__).resolve().parents[2] / "config" / "preprocess_dataquality.csv"

# The columns before the parameters, in this order.
LEADING_COLUMNS = ["event name", "KPI event", "KPI group by"]

# Values in the source matrix -> requirement codes.
REQUIREMENT_MAP = {
    "NON NULLABLE": "non_nullable",
    "REQUIRED": "required",
    "IF AVAILABLE": "if_available",
    "NOT APPLICABLE": "not_applicable",
}

# All rules from the matrix, one per event and parameter, e.g.
# {("purchase", "site_product_name"): (True, "required")}: is it a KPI event, and the requirement.
Rules = dict[tuple[str, str], tuple[bool, str]]
# KPI group by per KPI event, e.g. {"purchase": "business_line_product"}.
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

    Mistakes stop the script before the database is changed, so incorrect
    rules never end up in the tables. All mistakes are reported at once:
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
        sys.exit("The DQ matrix has errors, nothing was loaded:\n  " + "\n  ".join(errors))
    return rules, kpi_settings


def load_tables(conn: Connection, rules: Rules, kpi_settings: KpiSettings) -> None:
    """
    Replace the content of dq_event_parameter_rules and kpi_event_setting.

    Only rules with a requirement in dq_requirement (the checked ones) are loaded.

    Args:
        conn: An open database connection (inside a transaction).
        rules: The translated rules.
        kpi_settings: KPI group by per KPI event.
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
    Script entry point: read and check the matrix, then load both tables in one transaction.
    """
    setup_logging()
    header, data_rows = read_matrix()
    rules, kpi_settings = translate_matrix(header, data_rows)
    with get_engine().begin() as conn:
        load_tables(conn, rules, kpi_settings)


if __name__ == "__main__":
    main()
