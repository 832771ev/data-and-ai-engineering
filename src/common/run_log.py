"""
Keep a history of every run in pipeline_run_log.

Each run gets one row. It says when the job ran, what it did and whether it worked.
The Airflow logs tell you that too. The difference is that you can query this table,
for example in Power BI.

The row is saved after the job is done, and on its own. So a failed run shows up as well.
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
    What one run did. The job fills this in as it goes.

    Attributes:
        job: The name of the job, for example dq_check.
        run_id: The Airflow run id. It's 'manual' when you start the job yourself.
        status: success, skipped or failed. Skipped means there was nothing new.
        started_at: When the run started, in UTC.
        watermark_from: The run read rows ingested after this moment.
        watermark_to: The run read rows ingested up to this moment. This is the new watermark.
        hours_checked: How many event hours were checked.
        rows_read: How many raw rows were read.
        rows_written: How many rows were saved. For the ingestion, that's the rows loaded.
        details: A short summary, for example the number of anomalies or the failed files.
        error_message: What went wrong, if the run failed.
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
    Save a finished run in pipeline_run_log.

    If saving fails, you see it in the log. The job itself is not affected. A problem with
    the history must not hide what the job did or why it failed.

    Args:
        engine: The database engine.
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
    Log the start and end of a run, and save it in pipeline_run_log.

    Usage:
        with track_run("dq_check") as run:
            ...  # Fill in run.rows_written and the like

    If something goes wrong inside the block, the run is marked as failed. The error goes to
    the log and is passed on. That way Airflow still sees the task fail.

    Args:
        job: The name of the job.
        engine: The database engine. Leave it out to use get_engine().

    Yields:
        The RunStats of this run, for the job to fill in.
    """
    engine = engine or get_engine()
    run = RunStats(job)
    logger.info("[%s] Run started (run_id=%s)", job, run.run_id)
    try:
        yield run
    except Exception as error:
        run.status = "failed"
        # Keep only the first line. A database error can quote the failing row, and that's event data.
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
    Run a job, and save the run in pipeline_run_log.

    The job finishes first, whether it worked or not. Only then is the run saved.

    Args:
        job: The name of the job.
        work: The function that does the work. It gets a connection and the RunStats to fill in.
        engine: The database engine. Leave it out to use get_engine().

    Returns:
        The finished RunStats.
    """
    engine = engine or get_engine()
    with track_run(job, engine) as run, engine.begin() as conn:
        work(conn, run)
    return run
