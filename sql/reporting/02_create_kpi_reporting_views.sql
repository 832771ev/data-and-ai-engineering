-- Power BI views for the KPI module: dim_kpi_combination, fact_kpi_timeline/events/anomalies.
-- Labels per field: '(n.v.t.)' = the event is not split by this field (kpi_group_by),
-- '(leeg)' = split by this field but the value is not filled.

-- Recreate the views (CREATE OR REPLACE cannot change columns).
DROP VIEW IF EXISTS reporting.fact_kpi_timeline;
DROP VIEW IF EXISTS reporting.fact_kpi_events;
DROP VIEW IF EXISTS reporting.fact_kpi_anomalies;
DROP VIEW IF EXISTS reporting.dim_kpi_combination;

-- Is the event split by business_line / product_name? (see kpi_event_setting)
CREATE OR REPLACE FUNCTION reporting.kpi_splits_business_line(kpi_group_by text)
RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
    SELECT kpi_group_by IN ('business_line', 'business_line_product')
$$;

CREATE OR REPLACE FUNCTION reporting.kpi_splits_product(kpi_group_by text)
RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
    SELECT kpi_group_by = 'business_line_product'
$$;

-- Technical key, e.g. purchase_schade_personenauto, mail_newsletter_schade_nvt or
-- page_view_nvt_nvt (hide it in Power BI).
-- Spaces become '-', empty becomes 'leeg', not split by that field becomes 'nvt'.
CREATE OR REPLACE FUNCTION reporting.kpi_combination_key(
    event_name text, business_line text, product_name text, kpi_group_by text)
RETURNS text LANGUAGE sql IMMUTABLE AS $$
    SELECT concat_ws('_',
        replace(event_name, ' ', '-'),
        CASE WHEN reporting.kpi_splits_business_line(kpi_group_by)
             THEN replace(coalesce(nullif(business_line, ''), 'leeg'), ' ', '-') ELSE 'nvt' END,
        CASE WHEN reporting.kpi_splits_product(kpi_group_by)
             THEN replace(coalesce(nullif(product_name,  ''), 'leeg'), ' ', '-') ELSE 'nvt' END)
$$;

-- Readable label for business_line / product_name; split = the event is split by this field.
CREATE OR REPLACE FUNCTION reporting.kpi_label(value text, split boolean)
RETURNS text LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN NOT split THEN '(n.v.t.)' ELSE coalesce(nullif(value, ''), '(leeg)') END
$$;

-- One row per combination ever seen.
CREATE VIEW reporting.dim_kpi_combination AS
SELECT DISTINCT
    reporting.kpi_combination_key(event_name, business_line, product_name, kpi_group_by) AS combination_key,
    event_name,
    reporting.kpi_label(business_line, reporting.kpi_splits_business_line(kpi_group_by)) AS business_line,
    reporting.kpi_label(product_name, reporting.kpi_splits_product(kpi_group_by))        AS product_name,
    kpi_group_by
FROM public.kpi_event_volume;

-- Drill-down: where did the events of a combination happen?
CREATE VIEW reporting.fact_kpi_events AS
SELECT
    (event_hour AT TIME ZONE 'UTC')                 AS event_hour_utc,
    (event_hour AT TIME ZONE 'Europe/Amsterdam')    AS event_hour_local,
    reporting.kpi_combination_key(event_name, business_line, product_name, kpi_group_by) AS combination_key,
    event_name,
    reporting.kpi_label(business_line, reporting.kpi_splits_business_line(kpi_group_by)) AS business_line,
    reporting.kpi_label(product_name, reporting.kpi_splits_product(kpi_group_by))        AS product_name,
    coalesce(domain, '(leeg)')                      AS domain,
    coalesce(page_path, '(leeg)')                   AS page_path,
    coalesce(domain, '') || coalesce(page_path, '') AS page,
    unique_events
FROM public.kpi_event_volume
WHERE event_hour IS NOT NULL;

-- Timeline: every hour x every combination, 0 when absent (a line drops to 0 instead of
-- skipping the gap); anomaly_type as marker.
CREATE VIEW reporting.fact_kpi_timeline AS
WITH hours AS (
    SELECT generate_series(min(event_hour), max(event_hour), interval '1 hour') AS event_hour
    FROM public.kpi_event_volume
),
volume AS (
    SELECT event_hour,
           reporting.kpi_combination_key(event_name, business_line, product_name, kpi_group_by) AS combination_key,
           sum(unique_events) AS unique_events
    FROM public.kpi_event_volume
    WHERE event_hour IS NOT NULL
    GROUP BY 1, 2
),
anomaly AS (
    SELECT event_hour,
           reporting.kpi_combination_key(event_name, business_line, product_name, kpi_group_by) AS combination_key,
           anomaly_type
    FROM public.kpi_anomaly
)
SELECT
    (h.event_hour AT TIME ZONE 'UTC')               AS event_hour_utc,
    (h.event_hour AT TIME ZONE 'Europe/Amsterdam')  AS event_hour_local,
    c.combination_key,
    c.event_name,
    c.business_line,
    c.product_name,
    coalesce(v.unique_events, 0)                    AS unique_events,
    a.anomaly_type                                  -- NULL = no anomaly
FROM hours h
CROSS JOIN reporting.dim_kpi_combination c
LEFT JOIN volume  v ON v.event_hour = h.event_hour AND v.combination_key = c.combination_key
LEFT JOIN anomaly a ON a.event_hour = h.event_hour AND a.combination_key = c.combination_key;

-- Anomalies only: for a list next to the timeline.
CREATE VIEW reporting.fact_kpi_anomalies AS
SELECT
    (event_hour AT TIME ZONE 'UTC')                 AS event_hour_utc,
    (event_hour AT TIME ZONE 'Europe/Amsterdam')    AS event_hour_local,
    reporting.kpi_combination_key(event_name, business_line, product_name, kpi_group_by) AS combination_key,
    event_name,
    reporting.kpi_label(business_line, reporting.kpi_splits_business_line(kpi_group_by)) AS business_line,
    reporting.kpi_label(product_name, reporting.kpi_splits_product(kpi_group_by))        AS product_name,
    anomaly_type,
    actual_events,
    baseline_events,
    days_seen,
    (detected_at AT TIME ZONE 'Europe/Amsterdam')   AS detected_at_local
FROM public.kpi_anomaly;
