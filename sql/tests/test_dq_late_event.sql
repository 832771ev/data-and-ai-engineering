-- Scenario test: an event that arrives late, in a later file, must be added to the
-- right hour in the views. Adds fake rows and rolls everything back at the end,
-- so the database is unchanged. Run as a script (DBeaver: Alt+X).

BEGIN;

-- A check that currently passes, and the hour totals before the late file
CREATE TEMP TABLE pick ON COMMIT DROP AS
SELECT d.event_hour, d.event_name, d.parameter, d.total_events, d.missing,
       s.total_events AS hour_total_events, s.failed_checks AS hour_failed_checks
FROM v_dq_check_detail d
JOIN v_dq_summary_per_hour s ON s.event_hour = d.event_hour
WHERE d.status = 'pass'
ORDER BY d.event_hour, d.event_name, d.parameter
LIMIT 1;

-- Late file: 10 events of the same event_name and hour, parameter empty in all 10
INSERT INTO tealium_load_log (source_file, row_count, dq_checked_at)
VALUES ('test_late_event.parquet', 10, now());

INSERT INTO dq_check_result (source_file, event_hour, event_name, parameter, requirement,
                             kpi_event, severity, total_events, missing, missing_pct, status)
SELECT 'test_late_event.parquet', r.event_hour, r.event_name, r.parameter, r.requirement,
       r.kpi_event, r.severity, 10, 10, 100.00, 'fail'
FROM dq_check_result r
JOIN pick p USING (event_hour, event_name, parameter)
LIMIT 1;

SELECT 'late event: detail telt op en wordt fail' AS test,
       d.total_events = p.total_events + 10
   AND d.missing      = p.missing + 10
   AND d.status       = 'fail' AS ok
FROM pick p
JOIN v_dq_check_detail d USING (event_hour, event_name, parameter)

UNION ALL
SELECT 'late event: summary +10 events en +1 failed check',
       s.total_events  = p.hour_total_events + 10
   AND s.failed_checks = p.hour_failed_checks + 1
FROM pick p
JOIN v_dq_summary_per_hour s USING (event_hour);

ROLLBACK;
