"""Unit test for the uniqueness check in src/data_validation/check_duplicates.py.

No database needed: the test builds a tiny DataFrame with a known outcome.
Run from the project root:  uv run python -m unittest tests.test_check_duplicates -v
"""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from data_validation.check_duplicates import check_duplicates  # noqa: E402


class TestCheckDuplicates(unittest.TestCase):
    """Tests for check_duplicates(): exact vs conflicting copies of the same event, per hour."""

    def test_reloaded_copy_is_an_exact_duplicate(self):
        """
        The same event loaded more than once counts as an exact duplicate.

        This check identifies events that appear multiple times in the table.
        The copies may have different load metadata (source_file and _ingested_at),
        but the event data itself is identical. These metadata fields should be
        ignored when comparing events. Otherwise, a reloaded event would be
        incorrectly flagged as a conflicting duplicate.
        """

        # Arrange: event 1 loaded twice from two different files, event 2 loaded once. 3 rows in total, representing 2 unique events.
        event_time = pd.Timestamp("2026-11-20 10:15", tz="UTC")
        first_load = pd.Timestamp("2026-11-23 18:41", tz="UTC")
        second_load = pd.Timestamp("2026-11-23 19:01", tz="UTC")
        raw = pd.DataFrame({
            # the event key: same values = same event
            "tealium_visitor_id": ["v1", "v1", "v1"],
            "tealium_session_id": ["s1", "s1", "s1"],
            "event_name": ["page_view", "page_view", "page_view"],
            "tealium_event_id": [1, 1, 2],
            # the event content
            "tealium_timestamp_utc": [event_time, event_time, event_time],
            "dom_page_title": ["Home", "Home", "Home"],
            # load metadata: differs between the two copies of event 1
            "source_file": ["file_1.parquet", "file_2.parquet", "file_1.parquet"],
            "_ingested_at": [first_load, second_load, first_load],
        })

        # Act
        result = check_duplicates(raw)

        # Assert: 1 extra row out of 3, and it counts as exact, not conflicting
        row = result.iloc[0]
        self.assertEqual(row["total_rows"], 3)
        self.assertEqual(row["unique_events"], 2)
        self.assertEqual(row["exact_duplicate_rows"], 1)
        self.assertEqual(row["conflicting_duplicate_rows"], 0)
        self.assertEqual(row["duplicate_pct"], 33.33)


if __name__ == "__main__":
    unittest.main()
