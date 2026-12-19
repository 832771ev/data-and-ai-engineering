"""
What a Tealium event is, in one place.

The checks and the anomaly detection all use these definitions. So the question "what is
one event?" has one answer. Change the event key here and the Python code follows.
The SQL tests repeat the key. They'll fail until you update them too.
"""

# This is how you recognize an event. Two rows with the same values are the same event.
KEY_COLUMNS = ["tealium_visitor_id", "tealium_session_id", "event_name", "tealium_event_id"]

# The ingestion adds these columns. Tealium doesn't. That's why they differ between copies.
LOAD_METADATA = ["source_file", "_ingested_at"]

# How a KPI event is split when it's counted. The value comes from "KPI group by" in the
# KPI matrix. Each value lists the raw columns to split by. A product always belongs to a
# business line, so there's no option for product alone.
KPI_GROUP_BY = {
    "none": [],
    "business_line": ["site_business_line"],
    "business_line_product": ["site_business_line", "site_product_name"],
}
