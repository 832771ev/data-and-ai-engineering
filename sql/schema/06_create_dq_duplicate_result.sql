-- Result of check_duplicates.py: one row per event hour with the number of duplicate rows.
-- Hours without duplicates are stored too (0); a re-check overwrites the hour.
CREATE TABLE IF NOT EXISTS public.dq_duplicate_result (
    event_hour                  TIMESTAMPTZ,              -- NULL = events without timestamp
    total_rows                  INTEGER       NOT NULL,   -- rows in the raw table for this hour
    unique_events               INTEGER       NOT NULL,   -- distinct event keys
    duplicate_rows              INTEGER       NOT NULL,   -- total_rows - unique_events
    exact_duplicate_rows        INTEGER       NOT NULL,   -- copies with the same content
    conflicting_duplicate_rows  INTEGER       NOT NULL,   -- copies with different content
    duplicate_pct               NUMERIC(5,2)  NOT NULL,
    checked_at                  TIMESTAMPTZ   NOT NULL DEFAULT now(),
    UNIQUE NULLS NOT DISTINCT (event_hour)
);
