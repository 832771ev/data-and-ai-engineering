"""Pipeline runs: what ran when, what it processed and whether it succeeded (pipeline_run_log)."""
import streamlit as st

from data import load_runs

# Status with icon and label, so it never depends on color alone.
STATUS_LABELS = {"success": "✅ Gelukt", "skipped": "⏭️ Overgeslagen", "failed": "❌ Mislukt"}
JOB_ORDER = ["ingest", "dq_check", "dq_duplicates", "kpi_volume", "kpi_anomalies"]
PERIODS = {"Laatste 24 uur": 1, "Laatste 7 dagen": 7, "Laatste 30 dagen": 30, "Alles": None}

COLUMNS = {
    "started_at_local": st.column_config.DatetimeColumn("Start", format="DD-MM-YYYY HH:mm:ss"),
    "job": "Job",
    "status_label": "Status",
    "duration_seconds": st.column_config.NumberColumn("Duur (s)", format="%.1f"),
    "hours_checked": st.column_config.NumberColumn("Uren"),
    "rows_read": st.column_config.NumberColumn("Gelezen", format="localized"),
    "rows_written": st.column_config.NumberColumn("Geschreven", format="localized"),
    "details": "Details",
    "error_message": "Foutmelding",
    "watermark_to_local": st.column_config.DatetimeColumn("Geladen t/m", format="DD-MM-YYYY HH:mm:ss"),
    "run_id": "Run-id",
}

st.title("Pipeline-runs")
st.caption("Elke run van elke job, ook mislukte en overgeslagen runs (tabel `pipeline_run_log`). "
           "Deze pagina gebruikt een eigen periode: het moment waarop de pipeline draaide.")

filters = st.columns([2, 2, 2], vertical_alignment="bottom")
period = filters[0].segmented_control("Periode", list(PERIODS), default="Laatste 7 dagen")
runs = load_runs(PERIODS[period or "Laatste 7 dagen"])
jobs = filters[1].multiselect("Jobs", [job for job in JOB_ORDER if job in set(runs["job"])] or JOB_ORDER,
                              placeholder="Alle jobs")
statuses = filters[2].multiselect("Status", list(STATUS_LABELS), format_func=STATUS_LABELS.get,
                                  placeholder="Alle statussen")
if jobs:
    runs = runs[runs["job"].isin(jobs)]
if statuses:
    runs = runs[runs["status"].isin(statuses)]

if runs.empty:
    st.info("Geen runs in deze selectie. Laat de Airflow-DAG `dq_monitor` draaien of start een job "
            "met de hand.")
    st.stop()

runs = runs.assign(status_label=runs["status"].map(STATUS_LABELS))

tiles = st.columns(4)
tiles[0].metric("Runs", len(runs), border=True)
tiles[1].metric("Gelukt", int((runs["status"] == "success").sum()), border=True)
tiles[2].metric("Overgeslagen", int((runs["status"] == "skipped").sum()), border=True,
                help="Er was niets nieuws te verwerken.")
tiles[3].metric("Mislukt", int((runs["status"] == "failed").sum()), border=True)

st.subheader("Laatste run per job")
latest = runs.drop_duplicates("job").set_index("job").reindex(JOB_ORDER).dropna(subset=["status"]).reset_index()
st.dataframe(latest[["job", "status_label", "started_at_local", "duration_seconds", "rows_written",
                     "watermark_to_local", "details"]],
             hide_index=True, width="stretch", column_config=COLUMNS)

failed = runs[runs["status"] == "failed"]
if not failed.empty:
    st.subheader("Mislukte runs")
    st.dataframe(failed[["started_at_local", "job", "error_message", "details", "run_id"]],
                 hide_index=True, width="stretch", column_config=COLUMNS)

st.subheader("Alle runs")
st.dataframe(runs[["started_at_local", "job", "status_label", "duration_seconds", "hours_checked", "rows_read",
                   "rows_written", "details", "run_id"]],
             hide_index=True, width="stretch", column_config=COLUMNS)
st.download_button("Download als CSV", runs.drop(columns="status_label").to_csv(index=False).encode("utf-8"),
                   file_name="pipeline_runs.csv", mime="text/csv", icon=":material/download:")
