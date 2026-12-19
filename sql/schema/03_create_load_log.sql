-- Every Parquet file that load_tealium_files.py loaded. This makes sure each file is loaded once.
CREATE TABLE IF NOT EXISTS public.tealium_load_log (
    source_file  TEXT         PRIMARY KEY,           -- For example tealium_ingestion_20261120_00.parquet
    row_count    INTEGER      NOT NULL,               -- How many rows came from the file
    loaded_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);
