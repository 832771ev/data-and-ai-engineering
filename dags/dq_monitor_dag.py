"""
Tealium DQ monitor. It runs every 4 hours on workdays.

First it loads the new files. Then three checks run side by side: completeness, duplicates
and the KPI volume. Last, it looks for anomalies in the KPI volumes.

Every step only handles what's new. So running it twice does no harm. And on Monday morning,
the first run picks up the whole weekend.

    ingest >> [completeness, duplicates, kpi_volume] >> kpi_anomalies
"""
from datetime import timedelta

import pendulum
from airflow.sdk import dag, task

# Every task saves its run in pipeline_run_log. See src/common/run_log.py.

# Retry a failed task once after 5 minutes.
DEFAULT_ARGS = {"retries": 1, "retry_delay": timedelta(minutes=5)}


@dag(
    dag_id="dq_monitor",
    # 08:00, 12:00 and 16:00, Monday to Friday. The time zone of start_date makes it Dutch time.
    schedule="0 8-18/4 * * 1-5",
    start_date=pendulum.datetime(2026, 11, 1, tz="Europe/Amsterdam"),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["tealium", "data-quality"],
    doc_md=__doc__,
)
def dq_monitor() -> None:
    """
    The DQ monitor DAG.

    Only one run at a time is allowed. Two runs could otherwise move the same watermark.

    The imports sit inside the tasks. Airflow reads this file often, and loading pandas
    each time would slow it down. You'll find the task docstrings back in the Airflow UI.
    """

    @task
    def ingest() -> int:
        """
        Load the new Parquet files from data/raw into tealium_ingestion_raw.

        Returns:
            The number of rows loaded.
        """
        from data_ingestion.load_tealium_files import run_ingestion
        return run_ingestion()

    @task
    def completeness() -> int:
        """
        Count the empty required parameters per hour and event. The results go to dq_check_result.

        Returns:
            The number of results saved.
        """
        from common.run_log import run_tracked
        from data_validation.check_dq_rules import JOB, run_checks
        return run_tracked(JOB, lambda conn, run: run_checks(conn, run=run)).rows_written or 0

    @task
    def duplicates() -> int:
        """
        Count the exact and conflicting duplicates per hour. The results go to dq_duplicate_result.

        Returns:
            The number of results saved.
        """
        from common.run_log import run_tracked
        from data_validation.check_duplicates import JOB, run_duplicate_check
        return run_tracked(JOB, lambda conn, run: run_duplicate_check(conn, run=run)).rows_written or 0

    @task
    def kpi_volume() -> int:
        """
        Count the unique KPI events per hour, combination and page. The results go to kpi_event_volume.

        Returns:
            The number of results saved.
        """
        from anomaly_detection.kpi_volume import JOB, run_kpi_volume
        from common.run_log import run_tracked
        return run_tracked(JOB, lambda conn, run: run_kpi_volume(conn, run=run)).rows_written or 0

    @task
    def kpi_anomalies() -> int:
        """
        Compare each combination with the same hour on previous days. The results go to kpi_anomaly.

        This task needs the numbers from kpi_volume. That's why it runs last.

        Returns:
            The number of anomalies saved.
        """
        from anomaly_detection.kpi_anomalies import JOB, run_kpi_anomalies
        from common.run_log import run_tracked
        return run_tracked(JOB, lambda conn, run: run_kpi_anomalies(conn, run=run)).rows_written or 0

    # Load first, then the three checks side by side, and the anomalies last.
    checks = [completeness(), duplicates(), kpi_volume()]
    ingest() >> checks
    checks >> kpi_anomalies()


# Airflow only finds a DAG that's created when it reads the file. So no `if __name__` here.
dq_monitor()
