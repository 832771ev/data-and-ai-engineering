"""
Altair charts for the Streamlit dashboard.

Colors: one blue for a single series, fixed categorical colors for the duplicate split,
a blue ramp for Missing %, and status colors (with a shape and label) for anomalies.
Light and dark mode each have their own palette.
"""
import altair as alt
import pandas as pd
import streamlit as st

LIGHT = {
    "surface": "#ffffff",
    "series": ["#257de0", "#f47230", "#00b894"],      # categorical slots 1-3 (fixed order)
    "ramp": ["#cce3fd", "#0e3d7e"],                   # sequential blue 100 -> 700
}
DARK = {
    "surface": "#0e1117",                             # Streamlit dark background
    "series": ["#338ced", "#e76624", "#00a888"],
    "ramp": ["#1b3a5c", "#9dc8f7"],                   # dark: near-surface -> light = more
}
STATUS = {"Ontbreekt": "#dc3c3d", "Daling": "#f18a59", "Nieuw": "#fbb315"}   # critical / serious / warning
STATUS_SHAPES = {"Ontbreekt": "cross", "Daling": "triangle-down", "Nieuw": "triangle-up"}
ANOMALY_LABELS = {"missing": "Ontbreekt", "drop": "Daling", "new": "Nieuw"}

HOUR_AXIS = alt.Axis(format="%d-%m %H:%M", labelAngle=0, title=None, labelOverlap=True)
HOUR_TOOLTIP = alt.Tooltip("event_hour_local:T", title="Uur", format="%d-%m-%Y %H:%M")


def theme() -> dict:
    """
    Palette for the active Streamlit theme.

    Returns:
        The LIGHT or DARK palette.
    """
    return DARK if getattr(st.context.theme, "type", None) == "dark" else LIGHT


def show(chart: alt.Chart) -> None:
    """
    Render a chart at full width with the Streamlit theme for axes and fonts.

    Args:
        chart: The Altair chart.
    """
    st.altair_chart(chart, width="stretch")


def hourly_bars(df: pd.DataFrame, value: str, title: str) -> alt.Chart:
    """
    One bar per hour for a single count (e.g. events per hour).

    Args:
        df: Data with event_hour_local and the value column.
        value: Column with the count.
        title: Axis and tooltip title.

    Returns:
        Bar chart.
    """
    return (alt.Chart(df)
            .mark_bar(color=theme()["series"][0], width=alt.RelativeBandSize(0.8),
                      cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
            .encode(x=alt.X("event_hour_local:T", timeUnit="yearmonthdatehours", axis=HOUR_AXIS),
                    y=alt.Y(f"{value}:Q", title=title),
                    tooltip=[HOUR_TOOLTIP, alt.Tooltip(f"{value}:Q", title=title, format=",")])
            .properties(height=260))


def pct_line(df: pd.DataFrame, value: str, title: str) -> alt.Chart:
    """
    Line with points for a percentage per hour (e.g. Missing %).

    Args:
        df: Data with event_hour_local and the value column (0..1).
        value: Column with the share.
        title: Axis and tooltip title.

    Returns:
        Line chart.
    """
    return (alt.Chart(df)
            .mark_line(color=theme()["series"][0], strokeWidth=2,
                       point=alt.OverlayMarkDef(size=64, filled=True, color=theme()["series"][0]))
            .encode(x=alt.X("event_hour_local:T", axis=HOUR_AXIS),
                    y=alt.Y(f"{value}:Q", title=title, axis=alt.Axis(format="%"), scale=alt.Scale(zero=True)),
                    tooltip=[HOUR_TOOLTIP, alt.Tooltip(f"{value}:Q", title=title, format=".1%")])
            .properties(height=260))


def duplicates_stacked(long: pd.DataFrame) -> alt.Chart:
    """
    Rows per hour split into unique, exact copies and conflicting copies.

    Args:
        long: Output of measures.duplicates_long().

    Returns:
        Stacked bar chart; the legend names the parts (identity is never color alone).
    """
    palette = theme()
    kinds = ["Uniek", "Exacte kopie", "Conflicterende kopie"]
    return (alt.Chart(long)
            .mark_bar(width=alt.RelativeBandSize(0.8), stroke=palette["surface"], strokeWidth=2)
            .encode(x=alt.X("event_hour_local:T", timeUnit="yearmonthdatehours", axis=HOUR_AXIS),
                    y=alt.Y("rows:Q", title="Rijen", stack="zero"),
                    color=alt.Color("kind:N", title=None, scale=alt.Scale(domain=kinds, range=palette["series"]),
                                    legend=alt.Legend(orient="top")),
                    order=alt.Order("order:Q"),
                    tooltip=[HOUR_TOOLTIP, alt.Tooltip("kind:N", title="Soort"),
                             alt.Tooltip("rows:Q", title="Rijen", format=",")])
            .properties(height=300))


def completeness_heatmap(matrix: pd.DataFrame) -> alt.Chart:
    """
    Missing % per event (rows) and parameter (columns).

    Args:
        matrix: Output of measures.completeness_matrix().

    Returns:
        Heatmap with a one-hue ramp: darker = more empty values.
    """
    palette = theme()
    n_events = matrix["event_name"].nunique()
    return (alt.Chart(matrix)
            .mark_rect(stroke=palette["surface"], strokeWidth=2, cornerRadius=2)
            .encode(x=alt.X("parameter:N", title="Parameter", sort="ascending",
                            axis=alt.Axis(labelAngle=-45, labelLimit=160)),
                    y=alt.Y("event_name:N", title="Event", sort="ascending"),
                    color=alt.Color("missing_pct:Q", title="Missing %",
                                    scale=alt.Scale(domain=[0, 1], range=palette["ramp"]),
                                    legend=alt.Legend(format="%", orient="top", gradientLength=200)),
                    tooltip=[alt.Tooltip("event_name:N", title="Event"),
                             alt.Tooltip("parameter:N", title="Parameter"),
                             alt.Tooltip("severity:N", title="Severity"),
                             alt.Tooltip("requirement:N", title="Regel"),
                             alt.Tooltip("missing:Q", title="Leeg", format=","),
                             alt.Tooltip("expected_values:Q", title="Verwacht", format=","),
                             alt.Tooltip("missing_pct:Q", title="Missing %", format=".1%")])
            .properties(height=max(120, 28 * n_events)))


def kpi_small_multiples(timeline: pd.DataFrame, order: list[str], columns: int = 3) -> alt.Chart:
    """
    One small chart per KPI combination, each with its own y-axis, anomalies as markers.

    Volumes differ a lot between combinations, so each panel has its own y-axis.

    Args:
        timeline: Rows from reporting.fact_kpi_timeline with an extra 'label' and 'anomaly' column.
        order: Labels in the order the panels should appear.
        columns: Panels per row.

    Returns:
        Faceted chart.
    """
    palette = theme()
    tooltip = [HOUR_TOOLTIP, alt.Tooltip("label:N", title="Combinatie"),
               alt.Tooltip("unique_events:Q", title="Events", format=","),
               alt.Tooltip("anomaly:N", title="Afwijking")]
    line = (alt.Chart()
            .mark_line(color=palette["series"][0], strokeWidth=2,
                       point=alt.OverlayMarkDef(size=36, filled=True, color=palette["series"][0]))
            .encode(x=alt.X("event_hour_local:T", axis=alt.Axis(format="%d-%m %H:%M", title=None, labelAngle=0,
                                                                 labelOverlap=True, tickCount=4)),
                    y=alt.Y("unique_events:Q", title=None, scale=alt.Scale(zero=True)),
                    tooltip=tooltip))
    markers = (alt.Chart()
               .transform_filter(alt.datum.anomaly != None)  # noqa: E711 (Vega expression, not Python)
               .mark_point(size=140, filled=True, opacity=1, stroke=palette["surface"], strokeWidth=1.5)
               .encode(x="event_hour_local:T", y="unique_events:Q",
                       color=alt.Color("anomaly:N", title="Afwijking",
                                       scale=alt.Scale(domain=list(STATUS), range=list(STATUS.values())),
                                       legend=alt.Legend(orient="top")),
                       shape=alt.Shape("anomaly:N", scale=alt.Scale(domain=list(STATUS_SHAPES),
                                                                    range=list(STATUS_SHAPES.values()))),
                       tooltip=tooltip))
    return (alt.layer(line, markers, data=timeline)
            .properties(width=230, height=130)
            .facet(facet=alt.Facet("label:N", title=None, sort=order,
                                   header=alt.Header(labelFontWeight="bold", labelLimit=260)),
                   columns=columns)
            .resolve_scale(y="independent"))


def top_pages(pages: pd.DataFrame, limit: int = 15) -> alt.Chart:
    """
    Pages with the most events for one KPI combination.

    Args:
        pages: Data with page and unique_events, one row per page.
        limit: Maximum number of pages.

    Returns:
        Horizontal bar chart, largest first.
    """
    top = pages.nlargest(limit, "unique_events")
    return (alt.Chart(top)
            .mark_bar(color=theme()["series"][0], height=alt.RelativeBandSize(0.7),
                      cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
            .encode(y=alt.Y("page:N", sort="-x", title=None, axis=alt.Axis(labelLimit=420)),
                    x=alt.X("unique_events:Q", title="Events"),
                    tooltip=[alt.Tooltip("page:N", title="Pagina"),
                             alt.Tooltip("unique_events:Q", title="Events", format=",")])
            .properties(height=max(100, 26 * len(top))))
