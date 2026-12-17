"""
Apply all SQL files in order: sql/schema/*.sql first, followed by
sql/reporting/*.sql.

Files are executed in name order within a single transaction.
The script runs on every `docker compose up` (via airflow-init),
so all SQL statements must be safe to run repeatedly.
The DQ rules are loaded afterwards by src/data_validation/build_dq_rules.py.

Usage:
    python src/database/setup_database.py
"""
import logging
import sys
from pathlib import Path

# Run as a script: make src/ importable
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.incremental import get_engine  # noqa: E402
from common.log import setup_logging  # noqa: E402

logger = logging.getLogger(__name__)

# Project root/sql (or /opt/airflow/sql in Docker); reporting reads the schema tables, so schema first.
SQL_DIR = Path(__file__).resolve().parents[2] / "sql"
FOLDERS = ["schema", "reporting"]


def sql_files() -> list[Path]:
    """
    List all SQL files to apply, in execution order.

    Returns:
        The files of each folder in FOLDERS, sorted by name within a folder.
    """
    return [sql_file for folder in FOLDERS for sql_file in sorted((SQL_DIR / folder).glob("*.sql"))]


def main() -> None:
    """
    Apply all SQL files in one go.

    Either every file is applied successfully, or nothing changes.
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
    logger.info("Database up to date (%s files).", len(files))


if __name__ == "__main__":
    main()
