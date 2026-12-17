-- One row per Parquet file loaded by load_tealium_files.py, so each file is loaded once.
CREATE TABLE IF NOT EXISTS public.tealium_load_log (
    source_file  TEXT         PRIMARY KEY,           -- e.g. tealium_ingestion_20261120_00.parquet
    row_count    INTEGER      NOT NULL,               -- rows loaded from the file
    loaded_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);
