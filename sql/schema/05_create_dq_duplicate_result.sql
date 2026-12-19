-- The results of check_duplicates.py. There's one row per hour, with the number of duplicates.
-- An hour without duplicates gets a row too, with 0. A new check of an hour replaces its row.
CREATE TABLE IF NOT EXISTS public.dq_duplicate_result (
    event_hour                  TIMESTAMPTZ,              -- Empty for events without a timestamp
    total_rows                  INTEGER       NOT NULL,   -- How many raw rows this hour has
    unique_events               INTEGER       NOT NULL,   -- How many different events
    duplicate_rows              INTEGER       NOT NULL,   -- total_rows - unique_events
    exact_duplicate_rows        INTEGER       NOT NULL,   -- Copies with the same content
    conflicting_duplicate_rows  INTEGER       NOT NULL,   -- Copies with different content
    duplicate_pct               NUMERIC(5,2)  NOT NULL,
    checked_at                  TIMESTAMPTZ   NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (event_hour)
);
