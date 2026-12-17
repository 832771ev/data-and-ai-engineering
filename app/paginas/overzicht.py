"""Overview: the headline numbers of the period and the trend per hour."""
import pandas as pd
import streamlit as st

import charts
import measures
from data import load_view


def pct(value: float | None) -> str:
    """Format a share as a Dutch percentage, or a dash without data."""
    return "–" if value is None else f"{value:.1%}".replace(".", ",")


def number(value: int) -> str:
    """Format a whole number with a dot as thousands separator."""
    return f"{value:,}".replace(",", ".")


duplicates = load_view("fact_duplicates")
completeness = load_view("fact_completeness")
timeline = load_view("fact_kpi_timeline")
anomalies = load_view("fact_kpi_anomalies")

st.title("Overzicht")
st.caption("Kerncijfers over de gekozen periode. De definities zijn gelijk aan de measures in Power BI.")

failed = completeness[completeness["failed_check"] == 1]
tiles = st.columns(5)
tiles[0].metric("Events (rijen)", number(measures.events(duplicates)), border=True,
                help="Aantal geladen rijen, inclusief kopieën.")
tiles[1].metric("Duplicate %", pct(measures.duplicate_pct(duplicates)), border=True,
                help="Aandeel rijen dat een kopie is van een andere rij.")
tiles[2].metric("Missing %", pct(measures.missing_pct(completeness)), border=True,
                help="Aandeel verplichte waarden dat leeg was.")
tiles[3].metric("Mislukte checks (critical)", number(int((failed["severity"] == "critical").sum())), border=True,
                help="Checks per uur, event en parameter met minstens één lege waarde en severity critical.")
tiles[4].metric("KPI-afwijkingen", number(len(anomalies)), border=True,
                help="Uren waarin een KPI-combinatie ontbrak, daalde of nieuw was.")

last_check = duplicates["checked_at_local"].max()
if pd.notna(last_check):
    st.caption(f"Laatste check: {last_check:%d-%m-%Y %H:%M}")

left, right = st.columns(2)
with left:
    st.subheader("Events per uur")
    charts.show(charts.hourly_bars(duplicates, "total_rows", "Events (rijen)"))
with right:
    st.subheader("Missing % per uur")
    charts.show(charts.pct_line(measures.missing_pct_per_hour(completeness), "missing_pct", "Missing %"))

st.subheader("KPI-events per uur")
kpi_per_hour = timeline.groupby("event_hour_local", as_index=False)["unique_events"].sum()
charts.show(charts.hourly_bars(kpi_per_hour, "unique_events", "KPI-events"))
