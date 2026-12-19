-- How each KPI event is split when it's counted. build_dq_rules.py fills this table.
-- The values come from the column "KPI group by" in the newest KPI matrix.
CREATE TABLE IF NOT EXISTS public.kpi_event_setting (
    event_name    VARCHAR(100) PRIMARY KEY,
    kpi_group_by  VARCHAR(25)  NOT NULL
                  CHECK (kpi_group_by IN ('none', 'business_line', 'business_line_product'))
);

-- The results of kpi_volume.py: the unique KPI events per hour, combination, domain and page.
-- The business line and product stay empty when the event isn't split by them.
CREATE TABLE IF NOT EXISTS public.kpi_event_volume (
    event_hour       TIMESTAMPTZ,            -- The hour of the event
    event_name       VARCHAR(100) NOT NULL,
    business_line    VARCHAR(100),
    product_name     VARCHAR(100),
    kpi_group_by     VARCHAR(25)  NOT NULL,  -- How the event was split at the time of the count
    domain           VARCHAR(100),
    page_path        TEXT,
    unique_events    INTEGER      NOT NULL,  -- A duplicate counts once
    checked_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (event_hour, event_name, business_line, product_name, domain, page_path)
);
