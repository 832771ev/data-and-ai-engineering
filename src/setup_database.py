"""Apply all SQL files: sql/schema/*.sql, then sql/reporting/*.sql, in name order and in one transaction.
Runs on every `docker compose up` (airflow-init); locally: python src/setup_database.py"""
import sys
from pathlib import Path

from common.incremental import get_engine

# Project root/sql (or /opt/airflow/sql in Docker); reporting reads the schema tables, so schema first.
SQL_DIR = Path(__file__).resolve().parents[1] / "sql"
FOLDERS = ["schema", "reporting"]


# All SQL files to apply, in execution order.
def sql_files() -> list[Path]:
    return [f for folder in FOLDERS for f in sorted((SQL_DIR / folder).glob("*.sql"))]


# Execute every file in one transaction: if one fails, nothing changes.
# Raw driver cursor without parameters, so a '%' in the SQL stays literal.
def main() -> None:
    files = sql_files()
    if not files:
        sys.exit(f"No SQL files found in {SQL_DIR}")

    engine = get_engine()
    with engine.begin() as conn:
        cursor = conn.connection.cursor()
        for f in files:
            cursor.execute(f.read_text(encoding="utf-8"))
            print(f"applied {f.relative_to(SQL_DIR).as_posix()}")
    print(f"Database up to date ({len(files)} files).")


if __name__ == "__main__":
    main()
