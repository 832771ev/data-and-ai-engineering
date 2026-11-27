"""Integration test for the KPI module: synthetic history in kpi_event_volume ->
run_kpi_anomalies() -> kpi_anomaly -> reporting.fact_kpi_timeline.

Needs the local database (skipped if not reachable). Runs in a transaction that is
rolled back, so the database is left unchanged.
Run from the project root:  python -m unittest tests.test_kpi_integration -v
"""
import sys
import unittest
from pathlib import Path

import pandas as pd
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from anomaly_detection.kpi_anomalies import run_kpi_anomalies  # noqa: E402
from common.config import AnomalySettings  # noqa: E402
from common.incremental import get_engine  # noqa: E402

HOUR = pd.Timestamp("2030-01-10 10:00", tz="UTC")   # far after the real data
DAY = pd.Timedelta(days=1)
KEY = "test_event_test_line_test_product"


class TestKpiAnomalyPipeline(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        try:
            cls.engine = get_engine()
            with cls.engine.connect() as conn:
                conn.execute(text("SELECT 1 FROM kpi_event_volume LIMIT 1"))
        except Exception as exc:
            raise unittest.SkipTest(f"database not available: {exc}")

    def setUp(self):
        self.conn = self.engine.connect()
        self.trans = self.conn.begin()

    def tearDown(self):
        self.trans.rollback()
        self.conn.close()

    def insert_volume(self, hour, events, product="test_product"):
        self.conn.execute(text("""
            INSERT INTO kpi_event_volume (event_hour, event_name, business_line, product_name,
                                          domain, page_path, unique_events)
            VALUES (:h, 'test_event', 'test_line', :p, 'www.test.nl', '/test', :n)
        """), {"h": hour, "p": product, "n": events})

    def test_missing_combination_is_detected_and_shown_in_timeline(self):
        for k in range(1, 8):                      # 7 previous days: 20 events at 10:00
            self.insert_volume(HOUR - k * DAY, 20)
        # HOUR itself: nothing. One later row so HOUR counts as a complete hour.
        self.insert_volume(HOUR + pd.Timedelta(hours=1), 20)

        run_kpi_anomalies(self.conn, AnomalySettings())

        anomaly = pd.read_sql(text("SELECT * FROM kpi_anomaly WHERE event_hour = :h AND event_name = 'test_event'"),
                              self.conn, params={"h": HOUR})
        self.assertEqual(anomaly["anomaly_type"].tolist(), ["missing"])
        self.assertEqual(anomaly["days_seen"].iloc[0], 7)

        timeline = pd.read_sql(text("""
            SELECT unique_events, anomaly_type FROM reporting.fact_kpi_timeline
            WHERE event_hour_utc = :h AND combination_key = :k
        """), self.conn, params={"h": HOUR.tz_localize(None), "k": KEY}).iloc[0]
        self.assertEqual(timeline["unique_events"], 0)         # explicit 0 in the timeline
        self.assertEqual(timeline["anomaly_type"], "missing")  # with the anomaly marker

    def test_rerun_overwrites_instead_of_duplicating(self):
        for k in range(1, 8):
            self.insert_volume(HOUR - k * DAY, 20)
        self.insert_volume(HOUR + pd.Timedelta(hours=1), 20)

        run_kpi_anomalies(self.conn, AnomalySettings())
        run_kpi_anomalies(self.conn, AnomalySettings())

        count = self.conn.execute(text(
            "SELECT count(*) FROM kpi_anomaly WHERE event_hour = :h AND event_name = 'test_event'"),
            {"h": HOUR}).scalar()
        self.assertEqual(count, 1)

    def test_late_data_resolves_the_anomaly(self):
        for k in range(1, 8):
            self.insert_volume(HOUR - k * DAY, 20)
        self.insert_volume(HOUR + pd.Timedelta(hours=1), 20)
        run_kpi_anomalies(self.conn, AnomalySettings())

        self.insert_volume(HOUR, 19)               # the events arrive late
        run_kpi_anomalies(self.conn, AnomalySettings())

        count = self.conn.execute(text(
            "SELECT count(*) FROM kpi_anomaly WHERE event_hour = :h AND event_name = 'test_event'"),
            {"h": HOUR}).scalar()
        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
