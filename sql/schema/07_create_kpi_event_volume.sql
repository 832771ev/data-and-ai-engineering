-- How each KPI event is split when counting. Filled by setup_database.py from
-- config/kpi_event_setting.csv (column "KPI group by" in the DQ matrix).
CREATE TABLE IF NOT EXISTS public.kpi_event_setting (
    event_name    VARCHAR(100) PRIMARY KEY,
    kpi_group_by  VARCHAR(25)  NOT NULL
                  CHECK (kpi_group_by IN ('none', 'business_line', 'business_line_product'))
);

-- Result of kpi_volume.py: unique KPI events per hour x combination x domain + page_path.
-- business_line and product_name are NULL when the event is not split by them.
CREATE TABLE IF NOT EXISTS public.kpi_event_volume (
    event_hour       TIMESTAMPTZ,            -- tealium_timestamp_utc truncated to the hour
    event_name       VARCHAR(100) NOT NULL,
    business_line    VARCHAR(100),
    product_name     VARCHAR(100),
    kpi_group_by     VARCHAR(25)  NOT NULL,  -- kpi_event_setting at count time
    domain           VARCHAR(100),
    page_path        TEXT,
    unique_events    INTEGER      NOT NULL,  -- duplicates (same event key) counted once
    checked_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (event_hour, event_name, business_line, product_name, domain, page_path)
);
