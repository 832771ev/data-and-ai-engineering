-- One row per Parquet file loaded into tealium_ingestion_raw.
-- The ingestion skips files that are already listed here, so each file is loaded once.
-- Run while connected to the tealium_dq database (see 00_create_database.sql).
CREATE TABLE IF NOT EXISTS public.tealium_load_log (
    source_file    TEXT         PRIMARY KEY,           -- e.g. tealium_ingestion_2026-11-23.parquet
    row_count      INTEGER      NOT NULL,               -- rows loaded from the file
    loaded_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    dq_checked_at  TIMESTAMPTZ                          -- NULL = not yet checked by check_dq_rules.py
);

-- For databases created before dq_checked_at existed.
ALTER TABLE public.tealium_load_log ADD COLUMN IF NOT EXISTS dq_checked_at TIMESTAMPTZ;
