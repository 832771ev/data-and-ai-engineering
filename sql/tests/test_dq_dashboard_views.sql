-- Tests for v_dq_check_detail and v_dq_summary_per_hour (05_create_dq_dashboard_views.sql).
-- Every row is one test; all rows should have ok = true.
-- The views are compared against dq_check_result and tealium_ingestion_raw,
-- so a test does not just repeat the view's own logic.

-- ---------- v_dq_check_detail ----------
SELECT 'detail: som missing gelijk aan dq_check_result' AS test,
       (SELECT sum(missing) FROM v_dq_check_detail)
     = (SELECT sum(missing) FROM dq_check_result) AS ok

UNION ALL
SELECT 'detail: som total_events gelijk aan dq_check_result',
       (SELECT sum(total_events) FROM v_dq_check_detail)
     = (SELECT sum(total_events) FROM dq_check_result)

UNION ALL
SELECT 'detail: één rij per uur x event x parameter',
       NOT EXISTS (
           SELECT 1 FROM v_dq_check_detail
           GROUP BY event_hour, event_name, parameter
           HAVING count(*) > 1)

UNION ALL
SELECT 'detail: status fail precies als missing > 0',
       NOT EXISTS (
           SELECT 1 FROM v_dq_check_detail
           WHERE (status = 'fail') <> (missing > 0))

UNION ALL
SELECT 'detail: missing_pct tussen 0 en 100',
       NOT EXISTS (
           SELECT 1 FROM v_dq_check_detail
           WHERE missing_pct NOT BETWEEN 0 AND 100)

UNION ALL
SELECT 'detail: Nederlandse tijd is UTC + 1 of 2 uur',
       NOT EXISTS (
           SELECT 1 FROM v_dq_check_detail
           WHERE event_hour_local - (event_hour AT TIME ZONE 'UTC')
                 NOT IN (interval '1 hour', interval '2 hours'))

UNION ALL
SELECT 'detail: event_date is de datum van event_hour_local',
       NOT EXISTS (
           SELECT 1 FROM v_dq_check_detail
           WHERE event_date <> event_hour_local::date)

-- ---------- v_dq_summary_per_hour ----------
UNION ALL
SELECT 'summary: één rij per uur',
       NOT EXISTS (
           SELECT 1 FROM v_dq_summary_per_hour
           GROUP BY event_hour
           HAVING count(*) > 1)

UNION ALL
-- (A EXCEPT B) + (B EXCEPT A) empty = both sets are equal (EXCEPT treats NULL hours as equal)
SELECT 'summary: total_events gelijk aan raw events (met regels) per uur',
       NOT EXISTS (
           WITH s AS (SELECT event_hour, total_events::bigint AS n FROM v_dq_summary_per_hour),
           raw AS (
               SELECT date_trunc('hour', t.tealium_timestamp_utc) AS event_hour, count(*) AS n
               FROM tealium_ingestion_raw t
               JOIN tealium_load_log l ON l.source_file = t.source_file
               WHERE l.dq_checked_at IS NOT NULL
                 AND t.event_name IN (
                     SELECT p.event_name
                     FROM dq_event_parameter_rules p
                     JOIN dq_requirement r ON r.requirement_id = p.requirement_id
                     WHERE r.code IN ('non_nullable', 'required'))
               GROUP BY 1)
           (SELECT * FROM s EXCEPT SELECT * FROM raw)
           UNION ALL
           (SELECT * FROM raw EXCEPT SELECT * FROM s))

UNION ALL
SELECT 'summary: failed_checks gelijk aan dq_check_result per uur',
       NOT EXISTS (
           WITH s AS (SELECT event_hour, failed_checks AS n FROM v_dq_summary_per_hour),
           b AS (
               SELECT event_hour, count(*) FILTER (WHERE missing > 0) AS n
               FROM (
                   SELECT event_hour, event_name, parameter, sum(missing) AS missing
                   FROM dq_check_result
                   GROUP BY 1, 2, 3
               ) x
               GROUP BY event_hour)
           (SELECT * FROM s EXCEPT SELECT * FROM b)
           UNION ALL
           (SELECT * FROM b EXCEPT SELECT * FROM s))

UNION ALL
SELECT 'summary: critical + warning <= failed_checks',
       NOT EXISTS (
           SELECT 1 FROM v_dq_summary_per_hour
           WHERE critical_failures + warning_failures > failed_checks)

UNION ALL
SELECT 'summary: pass_rate_pct tussen 0 en 100',
       NOT EXISTS (
           SELECT 1 FROM v_dq_summary_per_hour
           WHERE pass_rate_pct NOT BETWEEN 0 AND 100)

-- ---------- tijdzone ----------
UNION ALL
SELECT 'tijdzone: wintertijd UTC+1, zomertijd UTC+2',
       ('2026-01-15 00:00+00'::timestamptz AT TIME ZONE 'Europe/Amsterdam') = '2026-01-15 01:00'
   AND ('2026-07-15 00:00+00'::timestamptz AT TIME ZONE 'Europe/Amsterdam') = '2026-07-15 02:00';
