-- One row per Parquet file loaded by the local ingestion, so each file is loaded once.
-- Not used by the DQ checks (they work on _ingested_at in the raw table).
CREATE TABLE IF NOT EXISTS public.tealium_load_log (
    source_file  TEXT         PRIMARY KEY,           -- e.g. tealium_ingestion_2026-11-23.parquet
    row_count    INTEGER      NOT NULL,               -- rows loaded from the file
    loaded_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);
