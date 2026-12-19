"""
Build the database from the SQL files.

First come the tables in sql/schema, then the Power BI views in sql/reporting. Within each
folder the files run in name order. It's all or nothing.

The script runs on every `docker compose up`. So every SQL file must be safe to run again
and again. After this, build_dq_rules.py loads the rules.

Usage:
    python src/database/setup_database.py
"""
import logging
import sys
from pathlib import Path

# When you run this file directly, Python needs src/ to find the other modules
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.incremental import get_engine  # noqa: E402
from common.log import setup_logging  # noqa: E402

logger = logging.getLogger(__name__)

# The SQL folder: sql locally, /opt/airflow/sql in Docker.
# The views in reporting read the tables in schema. So schema goes first.
SQL_DIR = Path(__file__).resolve().parents[2] / "sql"
FOLDERS = ["schema", "reporting"]


def sql_files() -> list[Path]:
    """
    List the SQL files in the order they run.

    Returns:
        The files per folder, sorted by name.
    """
    return [sql_file for folder in FOLDERS for sql_file in sorted((SQL_DIR / folder).glob("*.sql"))]


def main() -> None:
    """
    Run every SQL file.

    Either every file works, or nothing changes.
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
