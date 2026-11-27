"""Unit tests for detect_anomalies() in src/anomaly_detection/kpi_anomalies.py.

No database needed: each test builds a synthetic volume history with a known outcome.
Run from the project root:  python -m unittest tests.test_kpi_anomalies -v
"""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from anomaly_detection.kpi_anomalies import detect_anomalies  # noqa: E402
from common.config import AnomalySettings  # noqa: E402

# Code defaults, so these tests do not depend on config/pipeline_config.yaml
DEFAULTS = AnomalySettings()

DAY = pd.Timedelta(days=1)
HOUR = pd.Timestamp("2026-11-20 10:00", tz="UTC")   # the hour under evaluation
START = HOUR - 10 * DAY                              # 10 days of history


def history(events_per_day, combo=("purchase", "leven", "uitvaart"), hour=HOUR):
    """Volume rows for one combination at the same hour on consecutive days, ending at `hour`.
    events_per_day: oldest first; the last value is the evaluated hour. 0 = no row."""
    rows = []
    for k, n in enumerate(reversed(events_per_day)):
        if n:
            rows.append({"event_hour": hour - k * DAY, "event_name": combo[0],
                         "business_line": combo[1], "product_name": combo[2],
                         "group_by_business_line_product": True, "events": n})
    return pd.DataFrame(rows)


def anomaly_of(volume, combo=("purchase", "leven", "uitvaart")):
    result = detect_anomalies(volume, [HOUR], START, DEFAULTS)
    match = result[(result["event_name"] == combo[0]) & (result["product_name"] == combo[2])]
    return None if match.empty else match.iloc[0]


class TestDetectAnomalies(unittest.TestCase):

    def test_normal_volume_is_no_anomaly(self):
        self.assertIsNone(anomaly_of(history([20, 22, 19, 21, 20, 18, 20, 21])))

    def test_usual_combination_absent_is_missing(self):
        row = anomaly_of(history([20, 22, 19, 21, 20, 18, 20, 0]))

        self.assertEqual(row["anomaly_type"], "missing")
        self.assertEqual(row["actual_events"], 0)
        self.assertEqual(row["days_seen"], 7)

    def test_rare_combination_absent_is_not_missing(self):
        # seen on only 2 of the 7 previous days at this hour
        self.assertIsNone(anomaly_of(history([0, 5, 0, 0, 5, 0, 0, 0])))

    def test_big_drop_is_drop(self):
        row = anomaly_of(history([20, 22, 19, 21, 20, 18, 20, 5]))

        self.assertEqual(row["anomaly_type"], "drop")
        self.assertEqual(row["baseline_events"], 20.0)

    def test_drop_on_small_numbers_is_ignored(self):
        # median 4 is below MIN_BASELINE: 1 instead of 4 is noise, not a drop
        self.assertIsNone(anomaly_of(history([4, 4, 4, 4, 4, 4, 4, 1])))

    def test_combination_not_seen_before_is_new(self):
        old = history([20] * 8, combo=("purchase", "leven", "uitvaart"))
        new = history([0] * 7 + [3], combo=("purchase", "leven", "uitvaatr"))   # typo in product

        row = anomaly_of(pd.concat([old, new]), combo=("purchase", "leven", "uitvaatr"))

        self.assertEqual(row["anomaly_type"], "new")

    def test_new_needs_enough_history(self):
        volume = history([0] * 7 + [3])
        result = detect_anomalies(volume, [HOUR], first_data_hour=HOUR - DAY, settings=DEFAULTS)  # only 1 day of data

        self.assertTrue(result.empty)

    def test_other_hours_of_the_day_do_not_count_as_history(self):
        # every day at 03:00, never at 10:00: absence at 10:00 is normal
        at_night = history([20] * 8, hour=HOUR - pd.Timedelta(hours=7))

        self.assertTrue(detect_anomalies(at_night, [HOUR], START, DEFAULTS).empty)

    def test_null_business_line_is_kept(self):
        row = anomaly_of(history([20, 22, 19, 21, 20, 18, 20, 0], combo=("purchase", None, "uitvaart")),
                         combo=("purchase", None, "uitvaart"))

        self.assertEqual(row["anomaly_type"], "missing")
        self.assertIsNone(row["business_line"])

    def test_only_requested_hours_are_reported(self):
        volume = history([20, 22, 19, 21, 20, 18, 20, 0])

        result = detect_anomalies(volume, [HOUR - pd.Timedelta(hours=1)], START, DEFAULTS)

        self.assertTrue(result.empty)


if __name__ == "__main__":
    unittest.main()
