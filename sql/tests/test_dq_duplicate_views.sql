-- Tests for the uniqueness check: the drill-down views (05_create_dq_duplicate_views.sql)
-- against the results of check_duplicates.py (dq_duplicate_result, 06_...).
-- Python and SQL compute duplicates independently, so these tests cross-check both.
-- Every row is one test; all rows should have ok = true.

SELECT 'key: event_key is nooit leeg (NULL-veilig)' AS test,
       NOT EXISTS (SELECT 1 FROM v_tealium_event_key WHERE event_key IS NULL) AS ok

UNION ALL
SELECT 'key: scheidingsteken voorkomt botsing ab|c vs a|bc',
       md5(concat_ws('|', 'ab', 'c')) <> md5(concat_ws('|', 'a', 'bc'))

UNION ALL
SELECT 'key: view bevat elke raw-rij precies één keer',
       (SELECT count(*) FROM v_tealium_event_key) = (SELECT count(*) FROM tealium_ingestion_raw)

UNION ALL
SELECT 'resultaat: duplicate_rows = rijen - unieke sleutels (Python = SQL)',
       (SELECT sum(duplicate_rows) FROM dq_duplicate_result)
     = (SELECT count(*) - count(DISTINCT event_key) FROM v_tealium_event_key)

UNION ALL
SELECT 'resultaat: exact + conflicting = duplicate_rows',
       NOT EXISTS (
           SELECT 1 FROM dq_duplicate_result
           WHERE exact_duplicate_rows + conflicting_duplicate_rows <> duplicate_rows)

UNION ALL
SELECT 'events: som (copies - 1) = som duplicate_rows in resultaat',
       (SELECT coalesce(sum(copies - 1), 0) FROM v_dq_duplicate_events)
     = (SELECT sum(duplicate_rows) FROM dq_duplicate_result)

UNION ALL
SELECT 'events: alleen sleutels die vaker dan één keer voorkomen',
       NOT EXISTS (SELECT 1 FROM v_dq_duplicate_events WHERE copies < 2)

UNION ALL
SELECT 'events: exact precies als er één versie van de inhoud is',
       NOT EXISTS (
           SELECT 1 FROM v_dq_duplicate_events
           WHERE (duplicate_type = 'exact') <> (versions = 1));
