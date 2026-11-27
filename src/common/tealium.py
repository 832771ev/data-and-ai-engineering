"""Tealium event definitions shared by the validation and anomaly modules."""

# Identity of one event: two rows with the same values are the same event.
KEY_COLUMNS = ["tealium_visitor_id", "tealium_session_id", "event_name", "tealium_event_id"]

# Added by the ingestion, not by Tealium: differs between copies of the same event.
LOAD_METADATA = ["source_file", "_ingested_at"]
