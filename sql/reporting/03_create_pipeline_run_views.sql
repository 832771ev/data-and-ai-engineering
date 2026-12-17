-- Run history for Power BI and Streamlit: one row per job run, in Dutch local time.
DROP VIEW IF EXISTS reporting.fact_pipeline_runs;

CREATE VIEW reporting.fact_pipeline_runs AS
SELECT
    run_log_id,
    job,
    run_id,
    status,
    (started_at  AT TIME ZONE 'Europe/Amsterdam')                AS started_at_local,
    (finished_at AT TIME ZONE 'Europe/Amsterdam')                AS finished_at_local,
    round(extract(epoch FROM finished_at - started_at)::numeric, 1) AS duration_seconds,
    (watermark_from AT TIME ZONE 'Europe/Amsterdam')             AS watermark_from_local,
    (watermark_to   AT TIME ZONE 'Europe/Amsterdam')             AS watermark_to_local,
    hours_checked,
    rows_read,
    rows_written,
    details,
    error_message
FROM public.pipeline_run_log;
