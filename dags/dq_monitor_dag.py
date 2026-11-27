"""Hourly Tealium DQ monitor: load new files, run the DQ checks and the KPI volume in parallel,
then detect KPI anomalies. Every step is incremental (watermark), so a rerun is harmless.

    ingest >> [completeness, duplicates, kpi_volume] >> kpi_anomalies
"""
from datetime import datetime, timedelta, timezone

from airflow.sdk import dag, task

# Retry a failed task once after 5 minutes (e.g. a short database hiccup).
DEFAULT_ARGS = {"retries": 1, "retry_delay": timedelta(minutes=5)}


# Hourly DAG; max_active_runs=1 so two runs never move the same watermark at the same time.
# Imports are inside the tasks: the scheduler parses this file often, the tasks run rarely.
@dag(
    dag_id="dq_monitor",
    schedule="@hourly",
    start_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["tealium", "data-quality"],
    doc_md=__doc__,
)
def dq_monitor():

    # Load new Parquet files from data/raw into tealium_ingestion_raw (no duplicates on reload).
    @task
    def ingest() -> int:
        from data_ingestion.load_tealium_files import run_ingestion
        return run_ingestion()

    # Completeness: empty required parameters per hour x event (dq_check_result).
    @task
    def completeness() -> int:
        from common.incremental import get_engine
        from data_validation.check_dq_rules import run_checks
        with get_engine().begin() as conn:
            return len(run_checks(conn))

    # Uniqueness: exact and conflicting duplicates per hour (dq_duplicate_result).
    @task
    def duplicates() -> int:
        from common.incremental import get_engine
        from data_validation.check_duplicates import run_duplicate_check
        with get_engine().begin() as conn:
            return len(run_duplicate_check(conn))

    # KPI volume: unique KPI events per hour x combination x page (kpi_event_volume).
    @task
    def kpi_volume() -> int:
        from anomaly_detection.kpi_volume import run_kpi_volume
        from common.incremental import get_engine
        with get_engine().begin() as conn:
            return len(run_kpi_volume(conn))

    # KPI anomalies: compare with the same hour on previous days (kpi_anomaly); needs kpi_volume.
    @task
    def kpi_anomalies() -> int:
        from anomaly_detection.kpi_anomalies import run_kpi_anomalies
        from common.incremental import get_engine
        with get_engine().begin() as conn:
            return len(run_kpi_anomalies(conn))

    # Order: ingest first, the three independent checks in parallel, anomalies last.
    checks = [completeness(), duplicates(), kpi_volume()]
    ingest() >> checks
    checks >> kpi_anomalies()


dq_monitor()
