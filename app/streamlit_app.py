"""
Streamlit dashboard on the reporting views (the same layer as Power BI).

Start from the project root (Postgres must run, see deployment/):
    uv run --group app streamlit run app/streamlit_app.py
Then open http://localhost:8501.
"""
from datetime import timedelta
from pathlib import Path

import streamlit as st

from data import available_dates, query

st.set_page_config(page_title="Tealium datakwaliteit", page_icon=":material/monitoring:", layout="wide")

PAGES = Path(__file__).parent / "paginas"

with st.sidebar:
    st.title("Tealium DQ")
    dates = available_dates()
    if dates is None:
        st.warning("Nog geen resultaten. Laat de Airflow-DAG `dq_monitor` eerst draaien.")
        st.stop()
    first, last = dates
    # Default: the last 7 days with data (or everything when there is less).
    st.date_input("Periode", value=(max(first, last - timedelta(days=6)), last),
                  min_value=first, max_value=last, format="DD-MM-YYYY", key="period_input")
    chosen = st.session_state["period_input"]
    # While picking a range, the widget briefly holds only the start date.
    st.session_state["period"] = chosen if len(chosen) == 2 else (chosen[0], chosen[0])

    if st.button("Ververs gegevens", icon=":material/refresh:", width="stretch"):
        query.clear()
        st.rerun()
    st.caption("Bron: schema `reporting` in `tealium_dq`. Gegevens worden 5 minuten gebufferd.")

page = st.navigation([
    st.Page(PAGES / "overzicht.py", title="Overzicht", icon=":material/dashboard:", default=True),
    st.Page(PAGES / "datakwaliteit.py", title="Datakwaliteit", icon=":material/fact_check:"),
    st.Page(PAGES / "kpi_monitoring.py", title="KPI-monitoring", icon=":material/show_chart:"),
    st.Page(PAGES / "pipeline_runs.py", title="Pipeline-runs", icon=":material/history:"),
])
page.run()
