"""
Apply all SQL files in order: sql/schema/*.sql first, followed by
sql/reporting/*.sql. Then reload the configuration tables from config/:
dq_event_parameter_rules and kpi_event_setting (made by build_dq_rules.py).

Files are executed in name order, and everything happens in a single
transaction. The script runs on every `docker compose up` (via airflow-init),
so all SQL statements must be safe to run repeatedly.

Usage:
    python src/database/setup_database.py
"""
import logging
import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import Connection, text

# Run as a script: make src/ importable
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.incremental import get_engine  # noqa: E402
from common.log import setup_logging  # noqa: E402

logger = logging.getLogger(__name__)

# Project root/sql (or /opt/airflow/sql in Docker); reporting reads the schema tables, so schema first.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = PROJECT_ROOT / "sql"
FOLDERS = ["schema", "reporting"]

# Output of src/data_validation/build_dq_rules.py.
CONFIG_DIR = PROJECT_ROOT / "config"
RULES_FILE = CONFIG_DIR / "dq_event_parameter_rules.csv"
KPI_SETTINGS_FILE = CONFIG_DIR / "kpi_event_setting.csv"


def sql_files() -> list[Path]:
    """
    List all SQL files to apply, in execution order.

    Returns:
        The files of each folder in FOLDERS, sorted by name within a folder.
    """
    return [sql_file for folder in FOLDERS for sql_file in sorted((SQL_DIR / folder).glob("*.sql"))]


def replace_table(conn: Connection, table: str, rows: pd.DataFrame) -> None:
    """
    Empty a configuration table and fill it with the given rows.

    Args:
        conn: An open database connection (inside a transaction).
        table: Table in the public schema.
        rows: The new content, with the table's column names.
    """
    conn.execute(text(f"DELETE FROM public.{table}"))
    rows.to_sql(table, conn, schema="public", if_exists="append", index=False, method="multi", chunksize=1000)
    logger.info("Loaded %s row(s) into %s", len(rows), table)


def load_config_tables(conn: Connection) -> None:
    """
    Reload the DQ rules and the KPI settings from the CSV files in config/.

    Only the checked requirements (those in dq_requirement) go into dq_event_parameter_rules.
    A missing file stops the setup: run build_dq_rules.py first.

    Args:
        conn: An open database connection (inside a transaction).
    """
    for config_file in (RULES_FILE, KPI_SETTINGS_FILE):
        if not config_file.exists():
            sys.exit(f"{config_file} not found: run src/data_validation/build_dq_rules.py first")

    rules = pd.read_csv(RULES_FILE)
    requirements = pd.read_sql(text("SELECT code AS requirement, requirement_id FROM dq_requirement"), conn)
    checked_rules = rules.merge(requirements, on="requirement")[
        ["event_name", "kpi_event", "parameter", "requirement_id"]]
    replace_table(conn, "dq_event_parameter_rules", checked_rules)
    replace_table(conn, "kpi_event_setting", pd.read_csv(KPI_SETTINGS_FILE))


def main() -> None:
    """
    Apply all SQL files and reload the configuration tables in one go.

    Either everything succeeds, or nothing changes.
    """
    setup_logging()
    files = sql_files()
    if not files:
        sys.exit(f"No SQL files found in {SQL_DIR}")

    engine = get_engine()
    with engine.begin() as conn:
        cursor = conn.connection.cursor()
        for sql_file in files:
            cursor.execute(sql_file.read_text(encoding="utf-8"))
            logger.info("Applied %s", sql_file.relative_to(SQL_DIR).as_posix())
        load_config_tables(conn)
    logger.info("Database up to date (%s SQL files, configuration tables reloaded).", len(files))


if __name__ == "__main__":
    main()
