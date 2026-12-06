"""
Load Tealium Parquet files from data/raw into tealium_ingestion_raw.

Each file is loaded only once. Before loading a file, any existing rows
from that file are removed. Both steps happen in the same transaction,
so reloading a file never creates duplicate data.

Usage:
    python src/data_ingestion/load_tealium_files.py            # load new files only
    python src/data_ingestion/load_tealium_files.py --reload   # reload previously loaded files
"""
import json
import logging
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import Connection, Engine, text

# Run as a script: make src/ importable
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.incremental import get_engine  # noqa: E402

logger = logging.getLogger(__name__)

# Project root/data/raw, or /opt/airflow/data/raw in Docker; one file per hour or day.
RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"
FILE_PATTERN = "tealium_ingestion_*.parquet"

# Columns that need conversion: TEXT[] (Python list) and JSONB (JSON text) in Postgres.
ARRAY_COLUMNS = ["business_line_loaded", "element_loaded", "product_loaded"]
JSON_COLUMNS = ["ecom_products"]


def _is_empty(value: Any) -> bool:
    """
    Check whether a cell contains a missing value (None or NaN).

    learning: pd.isna() also works on lists and arrays, but returns an array of results
    instead of a single boolean. That causes problems in an if statement.
    Lists and arrays are valid values here, so only None and float NaN
    should count as missing.

    Args:
        value: A single value from a DataFrame column.

    Returns:
        True if the value is None or NaN, otherwise False.
    """
    return value is None or (isinstance(value, float) and np.isnan(value))


def to_list(value: Any) -> list | None:
    """
    Convert a cell value to a Python list for storage as Postgres TEXT[].

    The source data can contain JSON text or actual lists from Parquet files.
    Both are converted to the same format so they can be stored consistently.

    Args:
        value: JSON text, a list, an array, another iterable or an empty cell.

    Returns:
        A Python list, or None if the cell is empty.
    """
    if _is_empty(value):
        return None
    if isinstance(value, str):
        return json.loads(value)
    return list(value)


def to_json_text(value: Any) -> str | None:
    """
    Convert a cell value to JSON text for storage as Postgres JSONB.

    Text is assumed to already contain valid JSON and is left unchanged.
    Lists and dictionaries from Parquet files are converted to JSON text.
    Values that JSON cannot handle directly, such as timestamps, are
    converted to strings.

    Args:
        value: JSON text, an array, a list, a dictionary or an empty cell.

    Returns:
        A JSON string, or None if the cell is empty.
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
    Read a Parquet file and prepare its columns for the raw table.

    Args:
        parquet_path: Path to a tealium_ingestion_*.parquet file.

    Returns:
        The events with array and JSON columns converted and a source_file
        column added. The _ingested_at column is left out because Postgres
        fills it automatically.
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
    Load a file within the current transaction.

    Existing rows from the same file are removed before the new data is inserted.
    Both steps happen in the same transaction, so a failed load leaves the
    previous data unchanged and never creates duplicate rows.

    Args:
        conn: Open database connection inside a transaction.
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
        raw_dir: Folder with the Parquet files.
        reload: Load every matching file, including the ones already in the load log.

    Returns:
        The files to load, sorted by name (and so by date, given the file pattern).
    """
    all_files = sorted(raw_dir.glob(FILE_PATTERN))
    if reload:
        return all_files
    loaded_files = set(pd.read_sql(text("SELECT source_file FROM tealium_load_log"), conn)["source_file"])
    return [parquet_path for parquet_path in all_files if parquet_path.name not in loaded_files]


def run_ingestion(engine: Engine | None = None, raw_dir: Path = RAW_DIR, reload: bool = False) -> int:
    """
    Load every pending file, each in its own transaction.

    Why one transaction per file and not one for the lot? Because a single broken file
    shouldn't block the rest. The good files stay loaded, and the broken one is retried on the next run.

    Args:
        engine: Database engine. Defaults to get_engine().
        raw_dir: Folder with the Parquet files.
        reload: Also reload files that were loaded before.

    Returns:
        The total number of rows loaded.
    """
    engine = engine or get_engine()
    with engine.connect() as conn:
        pending_files = files_to_load(conn, raw_dir, reload)
    logger.info("%s file(s) to load from %s", len(pending_files), raw_dir)

    total_rows = 0
    for parquet_path in pending_files:
        with engine.begin() as conn:
            file_rows = load_file(conn, parquet_path)
        logger.info("%s loaded: %s rows", parquet_path.name, file_rows)
        total_rows += file_rows
    return total_rows


def main() -> None:
    """
    Set up logging and start the file loading process.

    Use --reload to load files that have already been processed.
    """
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run_ingestion(reload="--reload" in sys.argv)


if __name__ == "__main__":
    main()
