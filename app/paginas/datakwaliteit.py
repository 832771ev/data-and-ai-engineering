"""Data quality: completeness of required parameters and duplicate rows."""
import streamlit as st

import charts
import measures
from data import load_view

completeness = load_view("fact_completeness")
duplicates = load_view("fact_duplicates")

st.title("Datakwaliteit")

# ---------- completeness ----------
st.header("Volledigheid")
st.caption("Lege verplichte waarden per event en parameter, over de hele periode.")

filters = st.columns([1, 1, 2, 1], vertical_alignment="bottom")
severities = filters[0].multiselect("Severity", sorted(completeness["severity"].unique()),
                                    default=sorted(completeness["severity"].unique()))
requirements = filters[1].multiselect("Regel", sorted(completeness["requirement"].unique()),
                                      default=sorted(completeness["requirement"].unique()))
events = filters[2].multiselect("Events", sorted(completeness["event_name"].unique()),
                                placeholder="Alle events")
only_failing = filters[3].toggle("Alleen met lege waarden", value=True)

selection = completeness[completeness["severity"].isin(severities)
                         & completeness["requirement"].isin(requirements)]
if events:
    selection = selection[selection["event_name"].isin(events)]
matrix = measures.completeness_matrix(selection, only_failing=only_failing)

if matrix.empty:
    st.success("Geen lege verplichte waarden voor deze selectie.", icon=":material/check_circle:")
else:
    charts.show(charts.completeness_heatmap(matrix))
    with st.expander(f"Tabel ({len(matrix)} combinaties)"):
        st.dataframe(
            matrix, hide_index=True, width="stretch",
            column_config={
                "event_name": "Event", "parameter": "Parameter", "severity": "Severity",
                "requirement": "Regel",
                "missing": st.column_config.NumberColumn("Leeg", format="localized"),
                "expected_values": st.column_config.NumberColumn("Verwacht", format="localized"),
                "missing_pct": st.column_config.ProgressColumn("Missing %", format="percent",
                                                               min_value=0, max_value=1),
            })

# ---------- uniqueness ----------
st.header("Dubbele rijen")
st.caption("Exacte kopie: hetzelfde event meer dan eens geladen. "
           "Conflicterende kopie: dezelfde sleutel met andere inhoud.")
if duplicates.empty:
    st.info("Geen resultaten in deze periode.")
else:
    charts.show(charts.duplicates_stacked(measures.duplicates_long(duplicates)))
    with st.expander("Tabel per uur"):
        st.dataframe(
            duplicates.drop(columns=["event_hour_utc", "checked_at_local"]), hide_index=True, width="stretch",
            column_config={
                "event_hour_local": st.column_config.DatetimeColumn("Uur", format="DD-MM-YYYY HH:mm"),
                "total_rows": st.column_config.NumberColumn("Rijen", format="localized"),
                "unique_events": st.column_config.NumberColumn("Unieke events", format="localized"),
                "duplicate_rows": st.column_config.NumberColumn("Kopieën", format="localized"),
                "exact_duplicate_rows": st.column_config.NumberColumn("Exact", format="localized"),
                "conflicting_duplicate_rows": st.column_config.NumberColumn("Conflicterend", format="localized"),
            })
    st.download_button("Download als CSV", duplicates.to_csv(index=False).encode("utf-8"),
                       file_name="dubbele_rijen.csv", mime="text/csv", icon=":material/download:")
