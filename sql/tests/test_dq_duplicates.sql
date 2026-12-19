-- Tests for the uniqueness check.
-- check_duplicates.py counts the duplicates in Python. These tests count them again in SQL.
-- If both counts match, you can trust the results in dq_duplicate_result.
-- Every row is one test. All rows should say ok = true.

WITH event_key AS (
    -- One row per raw event, with two fingerprints.
    -- event_key says which event it is. content_hash says what's in it, without the load columns.
    -- Same key and same content is an exact duplicate. Same key and other content is a conflicting one.
    SELECT
        -- The '|' keeps 'ab' + 'c' apart from 'a' + 'bc'. coalesce makes sure an empty value still counts.
        md5(concat_ws('|',
            coalesce(tealium_visitor_id,         '<null>'),
            coalesce(tealium_session_id,         '<null>'),
            coalesce(event_name,                 '<null>'),
            coalesce(tealium_event_id::text,     '<null>')
        ))                                                          AS event_key,
        md5((to_jsonb(t) - '_ingested_at' - 'source_file')::text)  AS content_hash
    FROM tealium_ingestion_raw t
),
duplicate_event AS (
    -- One row per event that shows up more than once
    SELECT event_key,
           count(*) - 1                 AS extra_copies,
           count(DISTINCT content_hash) AS versions
    FROM event_key
    GROUP BY event_key
    HAVING count(*) > 1
)

SELECT 'key: event_key is nooit leeg (NULL-veilig)' AS test,
       NOT EXISTS (SELECT 1 FROM event_key WHERE event_key IS NULL) AS ok

UNION ALL
SELECT 'key: scheidingsteken voorkomt botsing ab|c vs a|bc',
       md5(concat_ws('|', 'ab', 'c')) <> md5(concat_ws('|', 'a', 'bc'))

UNION ALL
SELECT 'resultaat: duplicate_rows = rijen - unieke sleutels (Python = SQL)',
       (SELECT sum(duplicate_rows) FROM dq_duplicate_result)
     = (SELECT count(*) - count(DISTINCT event_key) FROM event_key)

UNION ALL
SELECT 'resultaat: exact + conflicting = duplicate_rows',
       NOT EXISTS (
           SELECT 1 FROM dq_duplicate_result
           WHERE exact_duplicate_rows + conflicting_duplicate_rows <> duplicate_rows)

UNION ALL
SELECT 'resultaat: exact_duplicate_rows = kopieën met één versie (Python = SQL)',
       (SELECT sum(exact_duplicate_rows) FROM dq_duplicate_result)
     = (SELECT coalesce(sum(extra_copies), 0) FROM duplicate_event WHERE versions = 1)

UNION ALL
SELECT 'resultaat: conflicting_duplicate_rows = kopieën met meer versies (Python = SQL)',
       (SELECT sum(conflicting_duplicate_rows) FROM dq_duplicate_result)
     = (SELECT coalesce(sum(extra_copies), 0) FROM duplicate_event WHERE versions > 1);
