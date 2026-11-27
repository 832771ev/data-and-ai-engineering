-- Result of check_dq_rules.py: one row per event hour x event_name x parameter (passes included).
-- requirement, kpi_event and severity are stored as at check time, so history stays correct.
CREATE TABLE IF NOT EXISTS public.dq_check_result (
    event_hour    TIMESTAMPTZ,              -- tealium_timestamp_utc truncated to the hour (NULL if missing)
    event_name    VARCHAR(100)  NOT NULL,
    parameter     VARCHAR(100)  NOT NULL,
    requirement   VARCHAR(20)   NOT NULL,   -- dq_requirement.code
    kpi_event     BOOLEAN       NOT NULL,
    severity      VARCHAR(10)   NOT NULL,   -- critical | warning (from dq_requirement, at check time)
    total_events  INTEGER       NOT NULL,   -- events of this event_name in this hour
    missing       INTEGER       NOT NULL,   -- of which the parameter is NULL or ''
    missing_pct   NUMERIC(5,2)  NOT NULL,
    status        VARCHAR(10)   NOT NULL,   -- pass | fail
    checked_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (event_hour, event_name, parameter)   -- NULL hour still one row per key
);

-- Watermark per job: up to which _ingested_at the raw table has been processed.
-- Moved forward in the same transaction as the results (see src/common/incremental.py).
CREATE TABLE IF NOT EXISTS public.dq_watermark (
    job               VARCHAR(50)  PRIMARY KEY,   -- dq_check | dq_duplicates | kpi_volume
    last_ingested_at  TIMESTAMPTZ  NOT NULL,      -- max(_ingested_at) of the last processed run
    updated_at        TIMESTAMPTZ  NOT NULL DEFAULT now()
);
