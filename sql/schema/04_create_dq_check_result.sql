-- Result of check_dq_rules.py: one row per loaded file x event hour x event_name x parameter.
-- Passed checks are stored too, so trends and "0 failures" stay visible.
-- requirement, kpi_event and severity are stored as they were at check time, so
-- history stays correct when the rules or the severity logic change later.
-- Run while connected to the tealium_dq database (see 00_create_database.sql).
CREATE TABLE IF NOT EXISTS public.dq_check_result (
    source_file   TEXT          NOT NULL REFERENCES tealium_load_log (source_file),
    event_hour    TIMESTAMPTZ,              -- tealium_timestamp_utc truncated to the hour (NULL if missing)
    event_name    VARCHAR(100)  NOT NULL,
    parameter     VARCHAR(100)  NOT NULL,
    requirement   VARCHAR(20)   NOT NULL,   -- dq_requirement.code
    kpi_event     BOOLEAN       NOT NULL,
    severity      VARCHAR(10),              -- critical | warning | info (from dq_event_parameter_severity)
    total_events  INTEGER       NOT NULL,   -- events of this event_name in this hour and file
    missing       INTEGER       NOT NULL,   -- of which the parameter is NULL or ''
    missing_pct   NUMERIC(5,2)  NOT NULL,
    status        VARCHAR(10)   NOT NULL,   -- pass | fail
    checked_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),
    -- NULLS NOT DISTINCT: events without a timestamp still get one row per key
    UNIQUE NULLS NOT DISTINCT (source_file, event_hour, event_name, parameter)
);
