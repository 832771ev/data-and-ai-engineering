"""
One log format for every script in the pipeline.

Every module logs with logging.getLogger(__name__). In Airflow, the messages end up in the
task log. When you run a script yourself, main() calls setup_logging() to show them.

What goes in the log is counts, hours and names. Passwords, the database URL and
the content of events never do.
"""
import logging

LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s | %(message)s"


def setup_logging(level: int = logging.INFO) -> None:
    """
    Show log messages in the terminal. You only need this when you run a script yourself.

    Args:
        level: The lowest level to show. INFO by default.
    """
    logging.basicConfig(level=level, format=LOG_FORMAT)
