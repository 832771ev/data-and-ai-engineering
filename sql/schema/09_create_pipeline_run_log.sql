-- Run history: one row per job run (src/common/run_log.py), also for failed runs.
-- Written in its own transaction after the job, so a rolled-back run is still recorded.
CREATE TABLE IF NOT EXISTS public.pipeline_run_log (
    run_log_id      BIGINT        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job             VARCHAR(50)   NOT NULL,   -- ingest | dq_check | dq_duplicates | kpi_volume | kpi_anomalies
    run_id          TEXT          NOT NULL,   -- Airflow dag run id, or 'manual' from the command line
    status          VARCHAR(10)   NOT NULL CHECK (status IN ('success', 'skipped', 'failed')),
    started_at      TIMESTAMPTZ   NOT NULL,
    finished_at     TIMESTAMPTZ   NOT NULL,
    watermark_from  TIMESTAMPTZ,              -- rows ingested after this moment were read (incl. overlap)
    watermark_to    TIMESTAMPTZ,              -- ... up to this moment (the new watermark)
    hours_checked   INTEGER,                  -- event hours (re)calculated
    rows_read       INTEGER,                  -- raw rows read
    rows_written    INTEGER,                  -- result rows written (ingest: rows loaded)
    details         TEXT,                     -- short summary, e.g. anomaly counts or failed files
    error_message   TEXT                      -- error type and message when status = 'failed'
);

CREATE INDEX IF NOT EXISTS pipeline_run_log_started_at_idx ON public.pipeline_run_log (started_at DESC);
