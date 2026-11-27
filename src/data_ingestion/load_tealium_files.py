"""Load Tealium Parquet files from data/raw into tealium_ingestion_raw.
A file is replaced, never appended twice: its old rows are deleted in the same transaction.

Usage:
    python src/data_ingestion/load_tealium_files.py            # load new files only
    python src/data_ingestion/load_tealium_files.py --reload   # also reload files already loaded
"""
import json
import logging
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import text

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


# True for an empty cell (None or NaN); lists and arrays are never empty cells.
def _is_empty(value) -> bool:
    return value is None or (isinstance(value, float) and np.isnan(value))


# TEXT[]: a Python list from JSON text ('["a","b"]') or from a Parquet list (numpy array).
def to_list(value):
    if _is_empty(value):
        return None
    if isinstance(value, str):
        return json.loads(value)
    return list(value)


# JSONB: JSON text; text stays text, lists/structs from Parquet are serialised.
def to_json_text(value):
    if _is_empty(value):
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, np.ndarray):
        value = value.tolist()
    return json.dumps(value, default=str)


# Read one Parquet file and convert the columns to what the raw table expects.
def prepare_tealium_df(parquet_path: Path) -> pd.DataFrame:
    df = pd.read_parquet(parquet_path)
    for col in ARRAY_COLUMNS:
        if col in df:
            df[col] = df[col].apply(to_list)
    for col in JSON_COLUMNS:
        if col in df:
            df[col] = df[col].apply(to_json_text)
    df["source_file"] = parquet_path.name  # _ingested_at is filled by Postgres (now())
    return df


# Load one file in the caller's transaction: delete its old rows, insert, update load_log.
# So a reload or a reset load_log can never create duplicate rows.
def load_file(conn, parquet_path: Path) -> int:
    df = prepare_tealium_df(parquet_path)
    conn.execute(text("DELETE FROM tealium_ingestion_raw WHERE source_file = :f"), {"f": parquet_path.name})
    df.to_sql("tealium_ingestion_raw", conn, schema="public", if_exists="append", index=False,
              method="multi", chunksize=1000)
    conn.execute(text("""
        INSERT INTO tealium_load_log (source_file, row_count) VALUES (:f, :n)
        ON CONFLICT (source_file) DO UPDATE SET row_count = EXCLUDED.row_count, loaded_at = now()
    """), {"f": parquet_path.name, "n": len(df)})
    return len(df)


# Files to load: all matching files, or only those not yet in load_log.
def files_to_load(conn, raw_dir: Path = RAW_DIR, reload: bool = False) -> list[Path]:
    files = sorted(raw_dir.glob(FILE_PATTERN))
    if reload:
        return files
    loaded = set(pd.read_sql(text("SELECT source_file FROM tealium_load_log"), conn)["source_file"])
    return [f for f in files if f.name not in loaded]


# Load every file in its own transaction: a failing file is retried next run, others stay loaded.
def run_ingestion(engine=None, raw_dir: Path = RAW_DIR, reload: bool = False) -> int:
    engine = engine or get_engine()
    with engine.connect() as conn:
        files = files_to_load(conn, raw_dir, reload)
    logger.info("%s file(s) to load from %s", len(files), raw_dir)

    total = 0
    for parquet_path in files:
        with engine.begin() as conn:
            rows = load_file(conn, parquet_path)
        logger.info("%s loaded: %s rows", parquet_path.name, rows)
        total += rows
    return total


# Script entry point.
def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run_ingestion(reload="--reload" in sys.argv)


if __name__ == "__main__":
    main()
