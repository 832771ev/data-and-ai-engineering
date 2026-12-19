-- The history of every run, also the failed ones. See src/common/run_log.py.
-- The row is saved after the job is done, and on its own. So a failed run still shows up.
CREATE TABLE IF NOT EXISTS public.pipeline_run_log (
    run_log_id      BIGINT        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job             VARCHAR(50)   NOT NULL,   -- ingest | dq_check | dq_duplicates | kpi_volume | kpi_anomalies
    run_id          TEXT          NOT NULL,   -- The Airflow run id. It's 'manual' when you start the job yourself.
    status          VARCHAR(10)   NOT NULL CHECK (status IN ('success', 'skipped', 'failed')),
    started_at      TIMESTAMPTZ   NOT NULL,
    finished_at     TIMESTAMPTZ   NOT NULL,
    watermark_from  TIMESTAMPTZ,              -- The run read rows ingested after this moment
    watermark_to    TIMESTAMPTZ,              -- ... and up to this moment. This is the new watermark.
    hours_checked   INTEGER,                  -- How many event hours were checked
    rows_read       INTEGER,                  -- How many raw rows were read
    rows_written    INTEGER,                  -- How many rows were saved. For the ingestion, the rows loaded.
    details         TEXT,                     -- A short summary, for example the anomalies or the failed files
    error_message   TEXT                      -- What went wrong, if the run failed
);

CREATE INDEX IF NOT EXISTS pipeline_run_log_started_at_idx ON public.pipeline_run_log (started_at DESC);
