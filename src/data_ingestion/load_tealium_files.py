"""
Load the Tealium Parquet files from data/raw into tealium_ingestion_raw.

Each file is loaded once. If you load a file again, its old rows go out first. Removing and
loading happen together. So a reload never gives you duplicate rows.

Usage:
    python src/data_ingestion/load_tealium_files.py            # Only the new files
    python src/data_ingestion/load_tealium_files.py --reload   # All files, also the ones loaded before
"""
import json
import logging
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import Connection, Engine, text

# When you run this file directly, Python needs src/ to find the other modules
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.incremental import get_engine  # noqa: E402
from common.log import setup_logging  # noqa: E402
from common.run_log import track_run  # noqa: E402

logger = logging.getLogger(__name__)

# The name of this job in pipeline_run_log.
JOB = "ingest"

# The folder with the raw files: data/raw locally, /opt/airflow/data/raw in Docker.
# There's one file per hour or per day.
RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"
FILE_PATTERN = "tealium_ingestion_*.parquet"

# These columns hold lists or JSON. They need converting before Postgres accepts them.
ARRAY_COLUMNS = ["business_line_loaded", "element_loaded", "product_loaded"]
JSON_COLUMNS = ["ecom_products"]


def _is_empty(value: Any) -> bool:
    """
    Check whether a cell is empty.

    pd.isna() would be the obvious choice. But on a list it answers per item, and here you
    want one answer for the whole cell.

    Args:
        value: One cell from a column.

    Returns:
        True if the cell is empty.
    """
    return value is None or (isinstance(value, float) and np.isnan(value))


def to_list(value: Any) -> list | None:
    """
    Turn a cell into a list, so Postgres can store it as a list of texts.

    A cell can hold a real list or a list written as JSON text. Both become the same kind of list.

    Args:
        value: A list, JSON text or an empty cell.

    Returns:
        The list, or None if the cell is empty.
    """
    if _is_empty(value):
        return None
    if isinstance(value, str):
        return json.loads(value)
    return list(value)


def to_json_text(value: Any) -> str | None:
    """
    Turn a cell into JSON text, so Postgres can store it as JSON.

    Text is taken as it is, because it's already JSON. Lists and dictionaries are written
    out as JSON. A value JSON doesn't know, like a timestamp, becomes plain text.

    Args:
        value: JSON text, a list, a dictionary or an empty cell.

    Returns:
        The JSON text, or None if the cell is empty.
    """
    if _is_empty(value):
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, np.ndarray):
        value = value.tolist()
    return json.dumps(value, default=str)


def prepare_tealium_df(parquet_path: Path) -> pd.DataFrame:
    """
    Read a Parquet file and get it ready for the raw table.

    Args:
        parquet_path: A tealium_ingestion_*.parquet file.

    Returns:
        The events, with the list and JSON columns converted. Each row also gets the name
        of its file. Postgres adds the moment of ingestion.
    """
    events = pd.read_parquet(parquet_path)
    for column in ARRAY_COLUMNS:
        if column in events:
            events[column] = events[column].apply(to_list)
    for column in JSON_COLUMNS:
        if column in events:
            events[column] = events[column].apply(to_json_text)
    events["source_file"] = parquet_path.name
    return events


def load_file(conn: Connection, parquet_path: Path) -> int:
    """
    Load one file.

    The old rows of the file go out first, then the new rows go in. If loading fails, the old
    rows stay. You never get duplicates.

    Args:
        conn: An open database connection.
        parquet_path: The file to load.

    Returns:
        The number of rows loaded.
    """
    events = prepare_tealium_df(parquet_path)
    conn.execute(text("DELETE FROM tealium_ingestion_raw WHERE source_file = :source_file"),
                 {"source_file": parquet_path.name})
    events.to_sql("tealium_ingestion_raw", conn, schema="public", if_exists="append", index=False,
                  method="multi", chunksize=1000)
    conn.execute(text("""
        INSERT INTO tealium_load_log (source_file, row_count) VALUES (:source_file, :row_count)
        ON CONFLICT (source_file) DO UPDATE SET row_count = EXCLUDED.row_count, loaded_at = now()
    """), {"source_file": parquet_path.name, "row_count": len(events)})
    return len(events)


def files_to_load(conn: Connection, raw_dir: Path = RAW_DIR, reload: bool = False) -> list[Path]:
    """
    Decide which files to load.

    Args:
        conn: An open database connection.
        raw_dir: The folder with the Parquet files.
        reload: Load every file, also the ones loaded before.

    Returns:
        The files to load, oldest first. Sorting by name works, because the date is in the name.
    """
    all_files = sorted(raw_dir.glob(FILE_PATTERN))
    if reload:
        return all_files
    loaded_files = set(pd.read_sql(text("SELECT source_file FROM tealium_load_log"), conn)["source_file"])
    return [parquet_path for parquet_path in all_files if parquet_path.name not in loaded_files]


def run_ingestion(engine: Engine | None = None, raw_dir: Path = RAW_DIR, reload: bool = False) -> int:
    """
    Load every file that's waiting, one file at a time.

    A file that fails doesn't stop the other files. It's skipped and logged, and the next run
    tries it again. After the other files are loaded, the run ends with an error. That way
    Airflow shows the task as failed, and you know something needs fixing.

    Args:
        engine: The database engine. Leave it out to use get_engine().
        raw_dir: The folder with the Parquet files.
        reload: Load every file, also the ones loaded before.

    Returns:
        The total number of rows loaded.

    Raises:
        RuntimeError: When one or more files could not be loaded.
    """
    engine = engine or get_engine()
    with track_run(JOB, engine) as run:
        with engine.connect() as conn:
            pending_files = files_to_load(conn, raw_dir, reload)
        logger.info("[%s] %s file(s) to load from %s (reload=%s)", JOB, len(pending_files), raw_dir, reload)

        total_rows = 0
        loaded, failed = [], []
        for parquet_path in pending_files:
            try:
                with engine.begin() as conn:
                    file_rows = load_file(conn, parquet_path)
            except Exception as error:
                # Keep only the first line. A database error can quote the failing row, and that's event data.
                logger.error("[%s] %s could not be loaded, skipped: %s: %s",
                             JOB, parquet_path.name, type(error).__name__, (str(error).splitlines() or [''])[0])
                failed.append(parquet_path.name)
                continue
            logger.info("[%s] %s loaded: %s rows", JOB, parquet_path.name, file_rows)
            loaded.append(parquet_path.name)
            total_rows += file_rows

        logger.info("[%s] %s file(s) loaded (%s rows), %s failed", JOB, len(loaded), total_rows, len(failed))
        run.rows_written = total_rows
        run.details = f"{len(loaded)} file(s) loaded" + (f"; failed: {', '.join(failed)}" if failed else "")
        if not pending_files:
            run.status = "skipped"
        if failed:
            raise RuntimeError(f"{len(failed)} of {len(pending_files)} file(s) could not be loaded: "
                               f"{', '.join(failed)}")
    return total_rows


def main() -> None:
    """
    Load the files from the command line.

    Add --reload to load every file again.
    """
    setup_logging()
    run_ingestion(reload="--reload" in sys.argv)


if __name__ == "__main__":
    main()
