-- Per KPI event: split by business_line + product_name (default) or count as one whole.
-- Session/page level events are not split: a page view does not belong to a product.
CREATE TABLE IF NOT EXISTS public.kpi_event_setting (
    event_name                      VARCHAR(100) PRIMARY KEY,
    group_by_business_line_product  BOOLEAN      NOT NULL DEFAULT true
);

-- Events that are not split (this file is the source of truth: re-running resets them).
INSERT INTO public.kpi_event_setting (event_name, group_by_business_line_product) VALUES
    ('page_view',       false),
    ('engaged_session', false),
    ('session_start',   false),
    ('first_visit',     false)
ON CONFLICT (event_name) DO UPDATE
    SET group_by_business_line_product = EXCLUDED.group_by_business_line_product;

-- Result of kpi_volume.py: unique KPI events per hour x combination x domain + page_path.
-- Empty business_line/product = '(leeg)' when grouped, '(n.v.t.)' when not grouped.
CREATE TABLE IF NOT EXISTS public.kpi_event_volume (
    event_hour                      TIMESTAMPTZ,            -- tealium_timestamp_utc truncated to the hour
    event_name                      VARCHAR(100) NOT NULL,
    business_line                   VARCHAR(100),
    product_name                    VARCHAR(100),
    group_by_business_line_product  BOOLEAN      NOT NULL DEFAULT true,  -- setting at count time
    domain                          VARCHAR(100),
    page_path                       TEXT,
    unique_events                   INTEGER      NOT NULL,  -- duplicates (same event key) counted once
    checked_at                      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (event_hour, event_name, business_line, product_name, domain, page_path)
);

-- Add the setting column to databases created before it existed.
ALTER TABLE public.kpi_event_volume
    ADD COLUMN IF NOT EXISTS group_by_business_line_product BOOLEAN NOT NULL DEFAULT true;
