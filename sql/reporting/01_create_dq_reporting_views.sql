-- The Power BI views for data quality: dim_hour, dim_event, fact_completeness and fact_duplicates.
-- Together they form a star schema. The views only hold numbers you can add up.
-- Percentages are calculated in Power BI. See README.md.
CREATE SCHEMA IF NOT EXISTS reporting;

-- Drop the views first and build them again. That's the only way to change their columns.
DROP VIEW IF EXISTS reporting.fact_completeness;
DROP VIEW IF EXISTS reporting.fact_duplicates;
DROP VIEW IF EXISTS reporting.dim_hour;
DROP VIEW IF EXISTS reporting.dim_event;

-- One row per hour, from the first result to the last. Hours without data get a row too.
-- So a gap stays visible in a chart.
-- The key is in UTC. Dutch time has 02:00 twice when summer time ends, and UTC doesn't.
CREATE VIEW reporting.dim_hour AS
WITH bounds AS (
    SELECT min(event_hour) AS first_hour, max(event_hour) AS last_hour
    FROM (SELECT event_hour FROM public.dq_check_result
          UNION ALL
          SELECT event_hour FROM public.dq_duplicate_result
          UNION ALL
          SELECT event_hour FROM public.kpi_event_volume) h   -- From the KPI module, see 02_create_kpi_reporting_views.sql
)
SELECT
    (g.hour AT TIME ZONE 'UTC')                                  AS hour_utc,         -- The key
    (g.hour AT TIME ZONE 'Europe/Amsterdam')                     AS hour_local,       -- For the time axis of a chart
    (g.hour AT TIME ZONE 'Europe/Amsterdam')::date               AS date_local,
    extract(hour   FROM g.hour AT TIME ZONE 'Europe/Amsterdam')::int AS hour_of_day,   -- 0..23
    extract(isodow FROM g.hour AT TIME ZONE 'Europe/Amsterdam')::int AS weekday_nr,    -- 1 = Monday
    to_char(g.hour AT TIME ZONE 'Europe/Amsterdam', 'TMDay')     AS weekday_name
FROM bounds,
     generate_series(bounds.first_hour, bounds.last_hour, interval '1 hour') AS g(hour);

-- One row per event that has rules.
CREATE VIEW reporting.dim_event AS
SELECT
    event_name,
    bool_or(kpi_event) AS kpi_event
FROM public.dq_event_parameter_rules
GROUP BY event_name;

-- Completeness: one row per hour, event and parameter.
-- expected_values repeats for every parameter. So don't add it up to count events.
-- Use fact_duplicates.total_rows for that.
CREATE VIEW reporting.fact_completeness AS
SELECT
    (event_hour AT TIME ZONE 'UTC')                 AS event_hour_utc,
    (event_hour AT TIME ZONE 'Europe/Amsterdam')    AS event_hour_local,
    event_name,
    parameter,
    requirement,
    severity,
    total_events                                    AS expected_values,
    missing,
    total_events - missing                          AS filled,
    CASE WHEN missing > 0 THEN 1 ELSE 0 END         AS failed_check,
    (checked_at AT TIME ZONE 'Europe/Amsterdam')    AS checked_at_local
FROM public.dq_check_result;

-- Uniqueness: one row per hour.
CREATE VIEW reporting.fact_duplicates AS
SELECT
    (event_hour AT TIME ZONE 'UTC')                 AS event_hour_utc,
    (event_hour AT TIME ZONE 'Europe/Amsterdam')    AS event_hour_local,
    total_rows,
    unique_events,
    duplicate_rows,
    exact_duplicate_rows,
    conflicting_duplicate_rows,
    (checked_at AT TIME ZONE 'Europe/Amsterdam')    AS checked_at_local
FROM public.dq_duplicate_result;
