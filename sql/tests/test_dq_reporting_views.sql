-- Tests for the DQ reporting views in sql/reporting/01_create_dq_reporting_views.sql.
-- Every row is one test. All rows should say ok = true.

SELECT 'dim_hour: hour_utc is uniek (sleutel)' AS test,
       NOT EXISTS (SELECT 1 FROM reporting.dim_hour GROUP BY hour_utc HAVING count(*) > 1) AS ok

UNION ALL
SELECT 'dim_hour: geen gaten (elk uur tussen eerste en laatste)',
       (SELECT count(*) FROM reporting.dim_hour)
     = (SELECT extract(epoch FROM max(hour_utc) - min(hour_utc)) / 3600 + 1 FROM reporting.dim_hour)

UNION ALL
SELECT 'dim_hour: elk uur uit fact_completeness bestaat in dim_hour',
       NOT EXISTS (SELECT 1 FROM reporting.fact_completeness f
                   WHERE f.event_hour_utc IS NOT NULL
                     AND NOT EXISTS (SELECT 1 FROM reporting.dim_hour d WHERE d.hour_utc = f.event_hour_utc))

UNION ALL
SELECT 'dim_hour: elk uur uit fact_duplicates bestaat in dim_hour',
       NOT EXISTS (SELECT 1 FROM reporting.fact_duplicates f
                   WHERE f.event_hour_utc IS NOT NULL
                     AND NOT EXISTS (SELECT 1 FROM reporting.dim_hour d WHERE d.hour_utc = f.event_hour_utc))

UNION ALL
SELECT 'dim_event: event_name is uniek (sleutel)',
       NOT EXISTS (SELECT 1 FROM reporting.dim_event GROUP BY event_name HAVING count(*) > 1)

UNION ALL
SELECT 'dim_event: elk event uit fact_completeness bestaat in dim_event',
       NOT EXISTS (SELECT 1 FROM reporting.fact_completeness f
                   WHERE NOT EXISTS (SELECT 1 FROM reporting.dim_event d WHERE d.event_name = f.event_name))

UNION ALL
SELECT 'fact_completeness: som missing gelijk aan dq_check_result',
       (SELECT sum(missing) FROM reporting.fact_completeness) = (SELECT sum(missing) FROM dq_check_result)

UNION ALL
SELECT 'fact_completeness: filled + missing = expected_values',
       NOT EXISTS (SELECT 1 FROM reporting.fact_completeness WHERE filled + missing <> expected_values)

UNION ALL
SELECT 'fact_duplicates: som duplicate_rows gelijk aan dq_duplicate_result',
       (SELECT sum(duplicate_rows) FROM reporting.fact_duplicates) = (SELECT sum(duplicate_rows) FROM dq_duplicate_result)

UNION ALL
SELECT 'fact_duplicates: total_rows gelijk aan raw-tabel (gecheckte uren)',
       (SELECT sum(total_rows) FROM reporting.fact_duplicates)
     = (SELECT count(*) FROM tealium_ingestion_raw
        WHERE _ingested_at <= (SELECT last_ingested_at FROM dq_watermark WHERE job = 'dq_duplicates'))

UNION ALL
-- A check covers the whole hour. So expected_values per hour and event equals the raw events of that event.
SELECT 'fact_completeness: expected_values gelijk aan raw events per uur x event',
       NOT EXISTS (
           WITH f AS (SELECT DISTINCT event_hour_utc, event_name, expected_values::bigint AS n
                      FROM reporting.fact_completeness),
           raw AS (SELECT date_trunc('hour', tealium_timestamp_utc, 'UTC') AT TIME ZONE 'UTC' AS event_hour_utc,
                          event_name, count(*) AS n
                   FROM tealium_ingestion_raw
                   WHERE event_name IN (SELECT event_name FROM reporting.dim_event)
                     AND _ingested_at <= (SELECT last_ingested_at FROM dq_watermark WHERE job = 'dq_check')
                   GROUP BY 1, 2)
           (SELECT * FROM f EXCEPT SELECT * FROM raw)
           UNION ALL
           (SELECT * FROM raw EXCEPT SELECT * FROM f))

UNION ALL
SELECT 'tijd: wintertijd UTC+1, zomertijd UTC+2',
       ('2026-01-15 00:00+00'::timestamptz AT TIME ZONE 'Europe/Amsterdam') = '2026-01-15 01:00'
   AND ('2026-07-15 00:00+00'::timestamptz AT TIME ZONE 'Europe/Amsterdam') = '2026-07-15 02:00'

UNION ALL
SELECT 'tijd: lokale tijd is UTC + 1 of 2 uur',
       NOT EXISTS (SELECT 1 FROM reporting.dim_hour
                   WHERE hour_local - hour_utc NOT IN (interval '1 hour', interval '2 hours'))

UNION ALL
SELECT 'tijd: timestamps zonder tijdzone (Power BI leest ze als Date/Time)',
       NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_schema = 'reporting'
                     AND data_type = 'timestamp with time zone');
