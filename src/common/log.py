"""
One log format for all pipeline scripts.

Every module logs via logging.getLogger(__name__). In Airflow the messages go to the task
log; from the command line, main() calls setup_logging() to print them.

Never log passwords, the database URL or the content of events: only counts, hours and names.
"""
import logging

LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s | %(message)s"


def setup_logging(level: int = logging.INFO) -> None:
    """
    Print log messages to the terminal in one format (command-line use only).

    Args:
        level: Lowest level to show, INFO by default.
    """
    logging.basicConfig(level=level, format=LOG_FORMAT)
