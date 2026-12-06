"""Unit test for the completeness check in src/data_validation/check_dq_rules.py.

No database needed: the test builds a tiny DataFrame with a known outcome.
Run from the project root:  uv run python -m unittest discover tests -v
"""
import sys
import unittest
from pathlib import Path

import pandas as pd

# Import from src/, like Airflow does (PYTHONPATH=/opt/airflow/src)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from data_validation.check_dq_rules import check_events  # noqa: E402


class TestCheckEvents(unittest.TestCase):
    """Tests for check_events(): counting empty required values per hour x event x parameter."""

    def test_null_and_empty_string_count_as_missing(self):
        """
        Both NULL and empty strings count as missing values.

        Tealium may send a field as NULL or as an empty string. In both cases,
        the field has no usable value and should be counted as missing.

        Treating them differently would inflate completeness scores and hide
        missing data.
        """

        # Arrange: 4 page_views in the same hour; 1 NULL and 1 empty string, resulting in 2 out of 4 missing values.
        hour = pd.Timestamp("2026-11-20 10:00", tz="UTC")
        raw = pd.DataFrame({
            "event_name": ["page_view", "page_view", "page_view", "page_view"],
            "tealium_timestamp_utc": [hour, hour, hour, hour],
            "site_language": ["nl", None, "", "en"],
        })
        rules = pd.DataFrame([{
            "event_name": "page_view",
            "parameter": "site_language",
            "requirement": "non_nullable",
            "kpi_event": True,
            "severity": "critical",
        }])

        # Act
        result = check_events(raw, rules)

        # Assert: one result row (1 hour x 1 event x 1 parameter) with 2 missing = 50% = fail
        self.assertEqual(len(result), 1)
        self.assertEqual(result.loc[0, "total_events"], 4)
        self.assertEqual(result.loc[0, "missing"], 2)
        self.assertEqual(result.loc[0, "missing_pct"], 50.0)
        self.assertEqual(result.loc[0, "status"], "fail")


if __name__ == "__main__":
    unittest.main()
