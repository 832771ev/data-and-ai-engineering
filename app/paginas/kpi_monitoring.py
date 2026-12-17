"""KPI monitoring: volume per combination over time, anomalies and a drill-down to pages."""
import pandas as pd
import streamlit as st

import charts
from data import load_view


def add_label(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add a readable name per combination, showing only the fields the event is split by.

    For example 'calculation_start · inkomen / wia', 'mail_newsletter · schade' or 'page_view'.

    Args:
        df: Rows with event_name, business_line and product_name ('(n.v.t.)' = not split).

    Returns:
        The same rows with a 'label' column.
    """
    def label(event_name: str, business_line: str, product_name: str) -> str:
        split = [value for value in (business_line, product_name) if value != "(n.v.t.)"]
        return f"{event_name} · {' / '.join(split)}" if split else event_name

    df = df.copy()
    df["label"] = [label(*row) for row in zip(df["event_name"], df["business_line"], df["product_name"])]
    return df


timeline = add_label(load_view("fact_kpi_timeline"))
anomalies = add_label(load_view("fact_kpi_anomalies"))
events = add_label(load_view("fact_kpi_events"))

st.title("KPI-monitoring")

if timeline.empty:
    st.info("Geen KPI-gegevens in deze periode.")
    st.stop()

# ---------- timeline ----------
st.header("Verloop per combinatie")
st.caption("Elke combinatie van event, business line en product heeft een eigen grafiek en schaal. "
           "Markers tonen afwijkingen ten opzichte van dezelfde uren op eerdere dagen.")

volume = timeline.groupby("label")["unique_events"].sum().sort_values(ascending=False)
with_anomaly = list(anomalies["label"].unique())
default = with_anomaly + [label for label in volume.index if label not in with_anomaly]
chosen = st.multiselect("Combinaties", list(volume.index), default=default[:6],
                        help="Standaard: combinaties met afwijkingen, aangevuld met de grootste.")

if chosen:
    shown = timeline[timeline["label"].isin(chosen)].copy()
    shown["anomaly"] = shown["anomaly_type"].map(charts.ANOMALY_LABELS)
    charts.show(charts.kpi_small_multiples(shown, order=chosen))
else:
    st.info("Kies een of meer combinaties.")

# ---------- anomalies ----------
st.header("Afwijkingen")
if anomalies.empty:
    st.success("Geen afwijkingen in deze periode.", icon=":material/check_circle:")
else:
    table = anomalies.assign(anomaly=anomalies["anomaly_type"].map(charts.ANOMALY_LABELS))
    st.dataframe(
        table[["event_hour_local", "label", "anomaly", "actual_events", "baseline_events", "days_seen",
               "detected_at_local"]].sort_values("event_hour_local", ascending=False),
        hide_index=True, width="stretch",
        column_config={
            "event_hour_local": st.column_config.DatetimeColumn("Uur", format="DD-MM-YYYY HH:mm"),
            "label": "Combinatie",
            "anomaly": "Afwijking",
            "actual_events": st.column_config.NumberColumn("Werkelijk", format="localized"),
            "baseline_events": st.column_config.NumberColumn("Verwacht (mediaan)", format="localized"),
            "days_seen": st.column_config.NumberColumn("Dagen gezien"),
            "detected_at_local": st.column_config.DatetimeColumn("Gedetecteerd", format="DD-MM-YYYY HH:mm"),
        })

# ---------- drill-down ----------
st.header("Waar gebeurde het?")
combination = st.selectbox("Combinatie", list(volume.index))
detail = events[events["label"] == combination]
if detail.empty:
    st.info("Geen events voor deze combinatie in deze periode.")
else:
    pages = detail.groupby("page", as_index=False)["unique_events"].sum()
    st.caption(f"Top {min(15, len(pages))} van {len(pages)} pagina's")
    charts.show(charts.top_pages(pages))
    with st.expander("Per domein"):
        per_domain = (detail.groupby("domain", as_index=False)["unique_events"].sum()
                      .sort_values("unique_events", ascending=False))
        st.dataframe(per_domain, hide_index=True, width="stretch",
                     column_config={"domain": "Domein",
                                    "unique_events": st.column_config.NumberColumn("Events", format="localized")})
