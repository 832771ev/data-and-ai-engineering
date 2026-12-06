"""Unit test for the KPI anomaly detection in src/anomaly_detection/kpi_anomalies.py.

No database needed: the test builds a synthetic volume history with a known outcome.
Run from the project root:  uv run python -m unittest tests.test_kpi_anomalies -v
"""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from anomaly_detection.kpi_anomalies import detect_anomalies  # noqa: E402
from common.config import AnomalySettings  # noqa: E402


class TestDetectAnomalies(unittest.TestCase):
    """Tests for detect_anomalies(): comparing an hour with the same hour on previous days."""

    def test_usual_combination_absent_is_missing(self):
        """
        A KPI that shows up every day, but not today, is flagged as "missing".

        This is the most important alarm of the module. When purchases for a product
        suddenly stop arriving, it's rarely because nobody buys anything; far more often
        the tagging on the website broke. That's exactly what you want to hear about.
        """
        # Arrange: on each of the 7 previous days, 20 purchases at 10:00; today at 10:00 none
        today = pd.Timestamp("2026-11-20 10:00", tz="UTC")
        previous_days = [today - pd.Timedelta(days=days_ago) for days_ago in range(1, 8)]
        volume = pd.DataFrame({
            "event_hour": previous_days,
            "event_name": "purchase",
            "business_line": "leven",
            "product_name": "uitvaart",
            "group_by_business_line_product": True,
            "events": 20,
        })
        # The defaults from code (7 days lookback), so the test doesn't depend on the YAML file
        settings = AnomalySettings()

        # Act: evaluate only today's 10:00 hour
        result = detect_anomalies(volume, hours=[today], first_data_hour=previous_days[-1], settings=settings)

        # Assert: exactly one anomaly, of type missing, with 0 events against a baseline of 20
        self.assertEqual(len(result), 1)
        anomaly = result.iloc[0]
        self.assertEqual(anomaly["anomaly_type"], "missing")
        self.assertEqual(anomaly["actual_events"], 0)
        self.assertEqual(anomaly["baseline_events"], 20.0)
        self.assertEqual(anomaly["days_seen"], 7)


if __name__ == "__main__":
    unittest.main()
