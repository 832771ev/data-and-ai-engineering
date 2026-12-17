"""Tealium DQ monitor, every 4 hours on workdays: load new files, run the DQ checks and the
KPI volume in parallel, then detect KPI anomalies. Every step is incremental (watermark), so a
rerun is harmless and the first run on Monday also processes the weekend.

    ingest >> [completeness, duplicates, kpi_volume] >> kpi_anomalies
"""
from datetime import timedelta

import pendulum
from airflow.sdk import dag, task

# Every task records its run in public.pipeline_run_log (src/common/run_log.py).

# Retry a failed task once after 5 minutes.
DEFAULT_ARGS = {"retries": 1, "retry_delay": timedelta(minutes=5)}


@dag(
    dag_id="dq_monitor",
    # 00, 04, 08, 12, 16 and 20 o'clock, Monday to Friday, in Dutch local time (timezone of start_date).
    schedule="0 */4 * * 1-5",
    start_date=pendulum.datetime(2026, 11, 1, tz="Europe/Amsterdam"),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["tealium", "data-quality"],
    doc_md=__doc__,
)
def dq_monitor() -> None:
    """
    Define the DQ monitor DAG.

    max_active_runs=1: two runs never move the same watermark at the same time.
    The imports are inside the tasks, because the scheduler parses this file often and
    importing pandas at the top would slow that down. The task docstrings are shown in the
    Airflow UI.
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
        from common.run_log import run_tracked
        from data_validation.check_dq_rules import JOB, run_checks
        return run_tracked(JOB, lambda conn, run: run_checks(conn, run=run)).rows_written or 0

    @task
    def duplicates() -> int:
        """
        Count exact and conflicting duplicates per hour (dq_duplicate_result).

        Returns:
            The number of result rows written.
        """
        from common.run_log import run_tracked
        from data_validation.check_duplicates import JOB, run_duplicate_check
        return run_tracked(JOB, lambda conn, run: run_duplicate_check(conn, run=run)).rows_written or 0

    @task
    def kpi_volume() -> int:
        """
        Count unique KPI events per hour x combination x page (kpi_event_volume).

        Returns:
            The number of result rows written.
        """
        from anomaly_detection.kpi_volume import JOB, run_kpi_volume
        from common.run_log import run_tracked
        return run_tracked(JOB, lambda conn, run: run_kpi_volume(conn, run=run)).rows_written or 0

    @task
    def kpi_anomalies() -> int:
        """
        Compare each combination with the same hour on previous days (kpi_anomaly).
        Runs after kpi_volume, which provides the numbers.

        Returns:
            The number of anomalies written.
        """
        from anomaly_detection.kpi_anomalies import JOB, run_kpi_anomalies
        from common.run_log import run_tracked
        return run_tracked(JOB, lambda conn, run: run_kpi_anomalies(conn, run=run)).rows_written or 0

    # Ingest first, the three checks in parallel, anomalies last.
    checks = [completeness(), duplicates(), kpi_volume()]
    ingest() >> checks
    checks >> kpi_anomalies()


# Not behind `if __name__ == "__main__":`: Airflow only finds DAGs created on import.
dq_monitor()
