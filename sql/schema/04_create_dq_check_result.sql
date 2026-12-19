-- The results of check_dq_rules.py. There's one row per hour, event and parameter, also when it passed.
-- The requirement and severity are saved as they were at the time of the check. So old results stay correct.
CREATE TABLE IF NOT EXISTS public.dq_check_result (
    event_hour    TIMESTAMPTZ,              -- The hour of the event. Empty if the event has no timestamp.
    event_name    VARCHAR(100)  NOT NULL,
    parameter     VARCHAR(100)  NOT NULL,
    requirement   VARCHAR(20)   NOT NULL,   -- dq_requirement.code
    kpi_event     BOOLEAN       NOT NULL,
    severity      VARCHAR(10)   NOT NULL,   -- critical | warning, as it was at the time of the check
    total_events  INTEGER       NOT NULL,   -- How many of these events happened in this hour
    missing       INTEGER       NOT NULL,   -- How many of them have this parameter empty
    missing_pct   NUMERIC(5,2)  NOT NULL,
    status        VARCHAR(10)   NOT NULL,   -- pass | fail
    checked_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (event_hour, event_name, parameter)   -- Events without a timestamp also get one row
);

-- The watermark of each job. It says how far the job got in the raw table.
-- It's saved together with the results. See src/common/incremental.py.
CREATE TABLE IF NOT EXISTS public.dq_watermark (
    job               VARCHAR(50)  PRIMARY KEY,   -- dq_check | dq_duplicates | kpi_volume
    last_ingested_at  TIMESTAMPTZ  NOT NULL,      -- The newest moment of ingestion the last run processed
    updated_at        TIMESTAMPTZ  NOT NULL DEFAULT now()
);
