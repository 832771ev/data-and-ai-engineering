-- Tests for the KPI module: kpi_event_volume and sql/reporting/02_create_kpi_reporting_views.sql.
-- Every row is one test; all rows should have ok = true.

SELECT 'volume: unieke KPI-events gelijk aan raw (Python = SQL)' AS test,
       (SELECT sum(unique_events) FROM kpi_event_volume)
     = (SELECT count(DISTINCT event_key) FROM v_tealium_event_key
        WHERE event_name IN (SELECT event_name FROM dq_event_parameter_rules
                             GROUP BY event_name HAVING bool_or(kpi_event))
          AND _ingested_at <= (SELECT last_ingested_at FROM dq_watermark WHERE job = 'kpi_volume')) AS ok

UNION ALL
SELECT 'dim_kpi_combination: combination_key is uniek',
       NOT EXISTS (SELECT 1 FROM reporting.dim_kpi_combination GROUP BY combination_key HAVING count(*) > 1)

UNION ALL
SELECT 'combination_key: opbouw met _ zonder spaties, nvt als niet gegroepeerd',
       reporting.kpi_combination_key('purchase', 'schade', 'auto', true) = 'purchase_schade_auto'
   AND reporting.kpi_combination_key('purchase', NULL, '', true) = 'purchase_leeg_leeg'
   AND reporting.kpi_combination_key('purchase', 'schade', 'inboedel opstal', true) = 'purchase_schade_inboedel-opstal'
   AND reporting.kpi_combination_key('page_view', NULL, NULL, false) = 'page_view_nvt_nvt'
   AND NOT EXISTS (SELECT 1 FROM reporting.dim_kpi_combination WHERE combination_key LIKE '% %')

UNION ALL
SELECT 'labels: (n.v.t.) als niet gegroepeerd, (leeg) als niet gevuld',
       reporting.kpi_label(NULL, false) = '(n.v.t.)'
   AND reporting.kpi_label('schade', false) = '(n.v.t.)'
   AND reporting.kpi_label(NULL, true) = '(leeg)'
   AND reporting.kpi_label('', true) = '(leeg)'
   AND reporting.kpi_label('schade', true) = 'schade'

UNION ALL
SELECT 'instelling: niet-gegroepeerde events hebben één combinatie met nvt',
       NOT EXISTS (SELECT 1 FROM reporting.dim_kpi_combination c
                   JOIN kpi_event_setting s ON s.event_name = c.event_name
                   WHERE NOT s.group_by_business_line_product
                     AND c.combination_key <> c.event_name || '_nvt_nvt')

UNION ALL
SELECT 'dim_kpi_combination: elk event bestaat in dim_event',
       NOT EXISTS (SELECT 1 FROM reporting.dim_kpi_combination c
                   WHERE NOT EXISTS (SELECT 1 FROM reporting.dim_event e WHERE e.event_name = c.event_name))

UNION ALL
SELECT 'fact_kpi_events: elke combinatie bestaat in dim_kpi_combination',
       NOT EXISTS (SELECT 1 FROM reporting.fact_kpi_events f
                   WHERE NOT EXISTS (SELECT 1 FROM reporting.dim_kpi_combination c
                                     WHERE c.combination_key = f.combination_key))

UNION ALL
SELECT 'fact_kpi_events: som gelijk aan kpi_event_volume',
       (SELECT sum(unique_events) FROM reporting.fact_kpi_events)
     = (SELECT sum(unique_events) FROM kpi_event_volume WHERE event_hour IS NOT NULL)

UNION ALL
SELECT 'timeline: elk uur x elke combinatie precies één rij',
       (SELECT count(*) FROM reporting.fact_kpi_timeline)
     = (SELECT count(DISTINCT event_hour_utc) FROM reporting.fact_kpi_timeline)
     * (SELECT count(*) FROM reporting.dim_kpi_combination)
   AND NOT EXISTS (SELECT 1 FROM reporting.fact_kpi_timeline
                   GROUP BY event_hour_utc, combination_key HAVING count(*) > 1)

UNION ALL
SELECT 'timeline: som gelijk aan fact_kpi_events (nullen tellen niet mee)',
       (SELECT sum(unique_events) FROM reporting.fact_kpi_timeline)
     = (SELECT sum(unique_events) FROM reporting.fact_kpi_events)

UNION ALL
SELECT 'timeline: geen gaten in de uren',
       (SELECT count(DISTINCT event_hour_utc) FROM reporting.fact_kpi_timeline)
     = (SELECT extract(epoch FROM max(event_hour_utc) - min(event_hour_utc)) / 3600 + 1
        FROM reporting.fact_kpi_timeline)

UNION ALL
SELECT 'timeline: elk uur bestaat in dim_hour',
       NOT EXISTS (SELECT 1 FROM reporting.fact_kpi_timeline t
                   WHERE NOT EXISTS (SELECT 1 FROM reporting.dim_hour d WHERE d.hour_utc = t.event_hour_utc))

UNION ALL
SELECT 'timeline: nullen aanwezig voor uren zonder events',
       (SELECT count(*) FROM reporting.fact_kpi_timeline WHERE unique_events = 0)
     = (SELECT count(*) FROM reporting.fact_kpi_timeline) - (SELECT count(*) FROM (
            SELECT DISTINCT event_hour_utc, combination_key FROM reporting.fact_kpi_events) x)

UNION ALL
SELECT 'anomalies: elke anomalie staat ook in de timeline',
       (SELECT count(*) FROM reporting.fact_kpi_anomalies)
     = (SELECT count(*) FROM reporting.fact_kpi_timeline WHERE anomaly_type IS NOT NULL)

UNION ALL
SELECT 'anomalies: type is missing, drop of new',
       NOT EXISTS (SELECT 1 FROM kpi_anomaly WHERE anomaly_type NOT IN ('missing', 'drop', 'new'))

UNION ALL
SELECT 'anomalies: missing heeft 0 events, drop en new hebben er meer',
       NOT EXISTS (SELECT 1 FROM kpi_anomaly
                   WHERE (anomaly_type = 'missing') <> (actual_events = 0));
