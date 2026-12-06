"""Hourly Tealium DQ monitor: load new files, run the DQ checks and the KPI volume in parallel,
then detect KPI anomalies. Every step is incremental (watermark), so a rerun is harmless.

    ingest >> [completeness, duplicates, kpi_volume] >> kpi_anomalies
"""
from datetime import datetime, timedelta, timezone

from airflow.sdk import dag, task

# Retry a failed task once after 5 minutes (e.g. a short database hiccup).
DEFAULT_ARGS = {"retries": 1, "retry_delay": timedelta(minutes=5)}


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
def dq_monitor() -> None:
    """
    Define the hourly DQ monitor DAG.

    max_active_runs=1 makes sure two runs never move the same watermark at the same time.
    You'll also notice the imports live *inside* the tasks. That's not sloppiness: the
    scheduler parses this file every few seconds, while the tasks only run once an hour.
    Keeping pandas and friends out of the top-level imports keeps parsing fast.

    Each task docstring below doubles as its documentation in the Airflow UI.
    """

    @task
    def ingest() -> int:
        """
        Load new Parquet files from data/raw into tealium_ingestion_raw (no duplicates on reload).

        Returns:
            The number of rows loaded.
        """
        from data_ingestion.load_tealium_files import run_ingestion
        return run_ingestion()

    @task
    def completeness() -> int:
        """
        Count empty required parameters per hour x event (dq_check_result).

        Returns:
            The number of result rows written.
        """
        from common.incremental import get_engine
        from data_validation.check_dq_rules import run_checks
        with get_engine().begin() as conn:
            return len(run_checks(conn))

    @task
    def duplicates() -> int:
        """
        Count exact and conflicting duplicates per hour (dq_duplicate_result).

        Returns:
            The number of result rows written.
        """
        from common.incremental import get_engine
        from data_validation.check_duplicates import run_duplicate_check
        with get_engine().begin() as conn:
            return len(run_duplicate_check(conn))

    @task
    def kpi_volume() -> int:
        """
        Count unique KPI events per hour x combination x page (kpi_event_volume).

        Returns:
            The number of result rows written.
        """
        from anomaly_detection.kpi_volume import run_kpi_volume
        from common.incremental import get_engine
        with get_engine().begin() as conn:
            return len(run_kpi_volume(conn))

    @task
    def kpi_anomalies() -> int:
        """
        Compare each combination with the same hour on previous days (kpi_anomaly).

        This one needs fresh numbers from kpi_volume, which is why it runs last.

        Returns:
            The number of anomalies written.
        """
        from anomaly_detection.kpi_anomalies import run_kpi_anomalies
        from common.incremental import get_engine
        with get_engine().begin() as conn:
            return len(run_kpi_anomalies(conn))

    # Order: ingest first, the three independent checks in parallel, anomalies last.
    checks = [completeness(), duplicates(), kpi_volume()]
    ingest() >> checks
    checks >> kpi_anomalies()


# Deliberately NOT behind `if __name__ == "__main__":`. Airflow imports this file and only
# picks up DAGs that exist at module level, so this call has to run on import.
dq_monitor()
