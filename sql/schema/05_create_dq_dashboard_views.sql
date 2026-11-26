-- Dashboard views on top of dq_check_result.
-- Counts are summed per event hour across files (late events in a later file are
-- added to the right hour); percentages are recalculated from the sums.
-- event_hour is UTC; event_hour_local and event_date are Dutch time (Europe/Amsterdam,
-- including summer time), so a day runs from 00:00 to 24:00 Dutch time.
-- Run while connected to the tealium_dq database (see 00_create_database.sql).

-- Drop first: CREATE OR REPLACE VIEW cannot add columns in the middle.
DROP VIEW IF EXISTS v_dq_summary_per_hour;
DROP VIEW IF EXISTS v_dq_check_detail;

-- One row per event hour x event_name x parameter: for filtering and drilling down.
CREATE VIEW v_dq_check_detail AS
SELECT
    event_hour,
    event_hour AT TIME ZONE 'Europe/Amsterdam'               AS event_hour_local,
    (event_hour AT TIME ZONE 'Europe/Amsterdam')::date       AS event_date,
    event_name,
    parameter,
    requirement,
    kpi_event,
    severity,
    sum(total_events)                                        AS total_events,
    sum(missing)                                             AS missing,
    round(100.0 * sum(missing) / nullif(sum(total_events), 0), 2) AS missing_pct,
    CASE WHEN sum(missing) > 0 THEN 'fail' ELSE 'pass' END   AS status
FROM dq_check_result
GROUP BY event_hour, event_name, parameter, requirement, kpi_event, severity;

-- One row per event hour: for KPI tiles and trend lines.
CREATE VIEW v_dq_summary_per_hour AS
WITH events AS (
    -- total_events is repeated per parameter; take it once per event_name
    SELECT event_hour, sum(total_events) AS total_events
    FROM (
        SELECT DISTINCT source_file, event_hour, event_name, total_events
        FROM dq_check_result
    ) e
    GROUP BY event_hour
)
SELECT
    d.event_hour,
    d.event_hour_local,
    d.event_date,
    e.total_events,
    count(*)                                                    AS checks,
    count(*) FILTER (WHERE d.status = 'fail')                   AS failed_checks,
    count(*) FILTER (WHERE d.status = 'fail' AND d.severity = 'critical') AS critical_failures,
    count(*) FILTER (WHERE d.status = 'fail' AND d.severity = 'warning')  AS warning_failures,
    round(100.0 * count(*) FILTER (WHERE d.status = 'pass') / count(*), 2) AS pass_rate_pct
FROM v_dq_check_detail d
JOIN events e ON e.event_hour IS NOT DISTINCT FROM d.event_hour
GROUP BY d.event_hour, d.event_hour_local, d.event_date, e.total_events;
