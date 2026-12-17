"""
Run history: one row per job run in public.pipeline_run_log.

Records when a job ran, what it processed and whether it succeeded; unlike the Airflow logs,
this can be queried (Streamlit, Power BI). The row is written in its own transaction after
the job's transaction, so a failed run is recorded too.
"""
import logging
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Connection, Engine, text

from common.incremental import get_engine

logger = logging.getLogger(__name__)

MAX_ERROR_LENGTH = 2000


@dataclass
class RunStats:
    """
    What a single run did, filled in by the job while it runs.

    Attributes:
        job: Name of the job, e.g. dq_check.
        run_id: Airflow run id, or 'manual' when started from the command line.
        status: success, skipped (nothing new) or failed.
        started_at: Start of the run (UTC).
        watermark_from: Rows ingested after this moment were read (watermark minus overlap).
        watermark_to: Rows ingested up to this moment were read (the new watermark).
        hours_checked: Number of event hours (re)calculated.
        rows_read: Number of raw rows read.
        rows_written: Number of result rows written (or rows loaded, for ingestion).
        details: Short summary, e.g. anomaly counts or failed files.
        error_message: Error type and message when the run failed.
    """

    job: str
    run_id: str = field(default_factory=lambda: os.environ.get("AIRFLOW_CTX_DAG_RUN_ID", "manual"))
    status: str = "success"
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    watermark_from: datetime | None = None
    watermark_to: datetime | None = None
    hours_checked: int | None = None
    rows_read: int | None = None
    rows_written: int | None = None
    details: str | None = None
    error_message: str | None = None


def write_run(engine: Engine, run: RunStats) -> None:
    """
    Store a finished run in pipeline_run_log, in its own transaction.

    A problem with the run log itself is logged but never raised: it must not hide the
    job's own result or error.

    Args:
        engine: Database engine.
        run: The finished run.
    """
    try:
        with engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO pipeline_run_log
                    (job, run_id, status, started_at, finished_at, watermark_from, watermark_to,
                     hours_checked, rows_read, rows_written, details, error_message)
                VALUES (:job, :run_id, :status, :started_at, now(), :watermark_from, :watermark_to,
                        :hours_checked, :rows_read, :rows_written, :details, :error_message)
            """), vars(run))
    except Exception:
        logger.exception("[%s] Could not write the run to pipeline_run_log", run.job)


@contextmanager
def track_run(job: str, engine: Engine | None = None) -> Iterator[RunStats]:
    """
    Log the start and end of a run and store it in pipeline_run_log.

    Usage:
        with track_run("dq_check") as run:
            ...  # fill run.rows_written etc.

    An exception inside the block marks the run as failed, is logged with its traceback
    and is raised again, so Airflow still marks the task as failed.

    Args:
        job: Name of the job.
        engine: Database engine. Defaults to get_engine().

    Yields:
        The RunStats of this run, to be filled in by the job.
    """
    engine = engine or get_engine()
    run = RunStats(job)
    logger.info("[%s] Run started (run_id=%s)", job, run.run_id)
    try:
        yield run
    except Exception as error:
        run.status = "failed"
        # First line only: database errors can quote the failing row (event content).
        first_line = (str(error).splitlines() or [""])[0]
        run.error_message = f"{type(error).__name__}: {first_line}"[:MAX_ERROR_LENGTH]
        logger.exception("[%s] Run failed", job)
        raise
    finally:
        seconds = (datetime.now(timezone.utc) - run.started_at).total_seconds()
        logger.info("[%s] Run finished: status=%s, rows_written=%s, %.1f s",
                    job, run.status, run.rows_written, seconds)
        write_run(engine, run)


def run_tracked(job: str, work: Callable[[Connection, RunStats], Any], engine: Engine | None = None) -> RunStats:
    """
    Run a job in one transaction and record it in pipeline_run_log.

    The job's transaction is committed (or rolled back) first; then the run is recorded.

    Args:
        job: Name of the job.
        work: Function that does the job with an open connection and the RunStats to fill.
        engine: Database engine. Defaults to get_engine().

    Returns:
        The finished RunStats.
    """
    engine = engine or get_engine()
    with track_run(job, engine) as run, engine.begin() as conn:
        work(conn, run)
    return run
