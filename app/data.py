"""
Data access for the Streamlit dashboard: reads only the views in schema reporting,
the same layer Power BI uses. Nothing is calculated or stored twice.
"""
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError

# Reuse the connection of the pipeline (.env -> localhost:5433).
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from common.incremental import get_engine  # noqa: E402

CACHE_SECONDS = 300   # query results are cached for 5 minutes


@st.cache_resource
def engine() -> Engine:
    """
    One database connection pool per Streamlit process.

    Returns:
        SQLAlchemy engine for the tealium_dq database.
    """
    return get_engine()


@st.cache_data(ttl=CACHE_SECONDS, show_spinner="Gegevens ophalen...")
def query(sql: str, params: dict | None = None) -> pd.DataFrame:
    """
    Run a query and cache the result.

    Stops the page with a clear message when the database cannot be reached.

    Args:
        sql: SELECT statement with :name parameters.
        params: Values for the parameters.

    Returns:
        The result as a DataFrame.
    """
    try:
        with engine().connect() as conn:
            return pd.read_sql(text(sql), conn, params=params)
    except OperationalError:
        st.error("De database is niet bereikbaar. Start Postgres met `docker compose up -d` in de map "
                 "`deployment/` en controleer `.env` (POSTGRES_HOST=localhost, POSTGRES_PORT=5433).")
        st.stop()


def available_dates() -> tuple[date, date] | None:
    """
    First and last local date with results (from reporting.dim_hour).

    Returns:
        (first, last), or None when there are no results yet.
    """
    bounds = query("SELECT min(date_local) AS first, max(date_local) AS last FROM reporting.dim_hour")
    if bounds.empty or pd.isna(bounds.loc[0, "first"]):
        return None
    return bounds.loc[0, "first"], bounds.loc[0, "last"]


def selected_period() -> tuple[datetime, datetime]:
    """
    The period chosen in the sidebar, as a half-open range of local times.

    Returns:
        (start, end): start of the first day up to (not including) the day after the last day.
    """
    first, last = st.session_state["period"]
    return datetime.combine(first, time.min), datetime.combine(last + timedelta(days=1), time.min)


def load_view(view: str, time_column: str = "event_hour_local") -> pd.DataFrame:
    """
    Read a reporting view, limited to the selected period.

    Args:
        view: Name of the view in schema reporting, e.g. fact_duplicates.
        time_column: Local time column used for the period filter.

    Returns:
        Rows of the view within the period.
    """
    allowed = {"fact_completeness", "fact_duplicates", "fact_kpi_timeline", "fact_kpi_events", "fact_kpi_anomalies"}
    if view not in allowed:   # view names are put into the SQL text, so only known names
        raise ValueError(f"Unknown view: {view}")
    start, end = selected_period()
    return query(f"SELECT * FROM reporting.{view} WHERE {time_column} >= :start AND {time_column} < :end "
                 f"ORDER BY {time_column}",
                 {"start": start, "end": end})


def load_runs(days: int | None) -> pd.DataFrame:
    """
    Read the run history (reporting.fact_pipeline_runs), newest first.

    The runs have their own period: when the pipeline ran, not which event hours it checked,
    so the sidebar period (event dates) does not apply here.

    Args:
        days: Only runs that started in the last N days; None for all runs.

    Returns:
        One row per job run.
    """
    if days is None:
        return query("SELECT * FROM reporting.fact_pipeline_runs ORDER BY started_at_local DESC")
    return query("SELECT * FROM reporting.fact_pipeline_runs "
                 "WHERE started_at_local >= (now() AT TIME ZONE 'Europe/Amsterdam') - make_interval(days => :days) "
                 "ORDER BY started_at_local DESC", {"days": days})
