-- Result of kpi_anomalies.py: one row per hour x combination with an anomaly (missing | drop | new),
-- compared with the same hour on the previous days. Hours without anomalies have no rows.
CREATE TABLE IF NOT EXISTS public.kpi_anomaly (
    event_hour                      TIMESTAMPTZ   NOT NULL,
    event_name                      VARCHAR(100)  NOT NULL,
    business_line                   VARCHAR(100),
    product_name                    VARCHAR(100),
    group_by_business_line_product  BOOLEAN       NOT NULL DEFAULT true,  -- see kpi_event_setting
    anomaly_type                    VARCHAR(10)   NOT NULL,   -- missing | drop | new
    actual_events                   INTEGER       NOT NULL,   -- unique events in this hour
    baseline_events                 NUMERIC(10,1) NOT NULL,   -- median of the same hour on the previous days
    days_seen                       INTEGER       NOT NULL,   -- on how many of those days the combination occurred
    detected_at                     TIMESTAMPTZ   NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (event_hour, event_name, business_line, product_name)
);

-- Add the setting column to databases created before it existed.
ALTER TABLE public.kpi_anomaly
    ADD COLUMN IF NOT EXISTS group_by_business_line_product BOOLEAN NOT NULL DEFAULT true;
