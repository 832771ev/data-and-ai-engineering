-- The results of kpi_anomalies.py. There's one row per hour and combination with an anomaly.
-- Each hour is compared with the same hour on previous days. An hour without anomalies has no rows.
CREATE TABLE IF NOT EXISTS public.kpi_anomaly (
    event_hour       TIMESTAMPTZ   NOT NULL,
    event_name       VARCHAR(100)  NOT NULL,
    business_line    VARCHAR(100),
    product_name     VARCHAR(100),
    kpi_group_by     VARCHAR(25)   NOT NULL,   -- How the event is split. See kpi_event_setting.
    anomaly_type     VARCHAR(10)   NOT NULL,   -- missing | drop | new
    actual_events    INTEGER       NOT NULL,   -- The unique events in this hour
    baseline_events  NUMERIC(10,1) NOT NULL,   -- The usual volume: the median of the same hour on previous days
    days_seen        INTEGER       NOT NULL,   -- On how many of those days the combination showed up
    detected_at      TIMESTAMPTZ   NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (event_hour, event_name, business_line, product_name)
);
