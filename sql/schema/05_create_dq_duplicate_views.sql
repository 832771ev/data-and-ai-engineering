-- Recreate the drill-down views of the uniqueness check (counting per hour: check_duplicates.py).
DROP VIEW IF EXISTS public.v_dq_duplicate_events;
DROP VIEW IF EXISTS public.v_tealium_event_key;

-- One row per raw event: event_key (identity) and content_hash (content without load metadata).
-- Same key + same content = exact duplicate; same key + other content = conflicting duplicate.
CREATE VIEW public.v_tealium_event_key AS
SELECT
    -- Separator '|' prevents 'ab'+'c' = 'a'+'bc'; coalesce keeps NULLs from vanishing
    md5(concat_ws('|',
        coalesce(tealium_visitor_id,         '<null>'),
        coalesce(tealium_session_id,         '<null>'),
        coalesce(event_name,                 '<null>'),
        coalesce(tealium_event_id::text,     '<null>')
    ))                                                      AS event_key,
    md5((to_jsonb(t) - '_ingested_at' - 'source_file')::text)  AS content_hash,
    date_trunc('hour', tealium_timestamp_utc, 'UTC')        AS event_hour,
    tealium_visitor_id,
    tealium_session_id,
    event_name,
    tealium_event_id,
    source_file,
    _ingested_at                                            -- same value for all rows of one load
FROM public.tealium_ingestion_raw t;

-- One row per event that occurs more than once, with type and likely cause (file, load moment).
CREATE VIEW public.v_dq_duplicate_events AS
SELECT
    event_key,
    min(event_hour)                                         AS event_hour,
    event_name,
    tealium_event_id,
    tealium_visitor_id,
    tealium_session_id,
    count(*)                                                AS copies,
    count(DISTINCT content_hash)                            AS versions,
    CASE WHEN count(DISTINCT content_hash) = 1
         THEN 'exact' ELSE 'conflicting' END                AS duplicate_type,
    CASE WHEN count(DISTINCT source_file) > 1 THEN 'event in meerdere bestanden'
         WHEN count(DISTINCT _ingested_at) > 1 THEN 'bestand meerdere keren geladen'
         ELSE 'dubbel aangeleverd in één bestand' END       AS likely_cause,
    count(DISTINCT source_file)                             AS files,
    string_agg(DISTINCT source_file, ', ')                  AS source_files,
    count(DISTINCT _ingested_at)                            AS loads,
    min(_ingested_at)                                       AS first_ingested_at,
    max(_ingested_at)                                       AS last_ingested_at
FROM public.v_tealium_event_key
GROUP BY event_key, event_name, tealium_event_id, tealium_visitor_id, tealium_session_id
HAVING count(*) > 1;
