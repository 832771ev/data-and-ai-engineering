"""Unit tests for count_kpi_events() in src/anomaly_detection/kpi_volume.py.

No database needed. Run from the project root:  python -m unittest tests.test_kpi_volume -v
"""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from anomaly_detection.kpi_volume import count_kpi_events  # noqa: E402

# KPI event -> group by business_line + product_name
KPI = {"purchase": True, "calculation_start": True, "page_view": False}


def event(event_id, name="purchase", bl="leven", product="uitvaart", domain="www.x.nl", path="/a",
          timestamp="2026-11-20 10:15", visitor="v1"):
    return {"tealium_visitor_id": visitor, "tealium_session_id": "s1", "event_name": name,
            "tealium_event_id": event_id, "tealium_timestamp_utc": pd.Timestamp(timestamp, tz="UTC"),
            "site_business_line": bl, "site_product_name": product,
            "dom_domain": domain, "dom_page_path": path}


class TestCountKpiEvents(unittest.TestCase):

    def test_only_kpi_events_are_counted(self):
        raw = pd.DataFrame([event(1), event(2, name="page_scroll")])

        result = count_kpi_events(raw, KPI)

        self.assertEqual(result["event_name"].tolist(), ["purchase"])

    def test_not_grouped_event_is_counted_as_one_whole(self):
        # page_view on pages of different products: one combination, not one per product
        raw = pd.DataFrame([event(1, name="page_view", bl="schade", product="auto"),
                            event(2, name="page_view", bl="leven", product="uitvaart"),
                            event(3, name="page_view", bl=None, product=None)])

        result = count_kpi_events(raw, KPI)

        self.assertEqual(len(result), 1)
        self.assertEqual(result.loc[0, "unique_events"], 3)
        self.assertIsNone(result.loc[0, "business_line"])
        self.assertIsNone(result.loc[0, "product_name"])
        self.assertFalse(result.loc[0, "group_by_business_line_product"])

    def test_not_grouped_event_keeps_page_drill_down(self):
        raw = pd.DataFrame([event(1, name="page_view", path="/a"), event(2, name="page_view", path="/b")])

        self.assertEqual(sorted(count_kpi_events(raw, KPI)["page_path"]), ["/a", "/b"])

    def test_grouped_event_is_marked_as_grouped(self):
        result = count_kpi_events(pd.DataFrame([event(1)]), KPI)

        self.assertTrue(result.loc[0, "group_by_business_line_product"])
        self.assertEqual(result.loc[0, "business_line"], "leven")

    def test_duplicates_are_counted_once(self):
        raw = pd.DataFrame([event(1), event(1), event(2)])

        self.assertEqual(count_kpi_events(raw, KPI)["unique_events"].sum(), 2)

    def test_grouped_per_combination_and_page(self):
        raw = pd.DataFrame([event(1, path="/a"), event(2, path="/a"), event(3, path="/b"),
                            event(4, product="zorg")])

        result = count_kpi_events(raw, KPI).set_index(["product_name", "page_path"])["unique_events"]

        self.assertEqual(result[("uitvaart", "/a")], 2)
        self.assertEqual(result[("uitvaart", "/b")], 1)
        self.assertEqual(result[("zorg", "/a")], 1)

    def test_grouped_per_hour(self):
        raw = pd.DataFrame([event(1, timestamp="2026-11-20 10:15"), event(2, timestamp="2026-11-20 11:15")])

        self.assertEqual(len(count_kpi_events(raw, KPI)), 2)

    def test_empty_and_null_business_line_are_one_group(self):
        raw = pd.DataFrame([event(1, bl=""), event(2, bl=None)])

        result = count_kpi_events(raw, KPI)

        self.assertEqual(len(result), 1)
        self.assertIsNone(result.loc[0, "business_line"])
        self.assertEqual(result.loc[0, "unique_events"], 2)

    def test_result_columns(self):
        result = count_kpi_events(pd.DataFrame([event(1)]), KPI)

        self.assertEqual(list(result.columns), ["event_hour", "event_name", "business_line", "product_name",
                                                "group_by_business_line_product", "domain", "page_path",
                                                "unique_events"])

    def test_no_kpi_events_gives_empty_result(self):
        self.assertTrue(count_kpi_events(pd.DataFrame([event(1, name="page_scroll")]), KPI).empty)
        self.assertTrue(count_kpi_events(pd.DataFrame(), KPI).empty)


if __name__ == "__main__":
    unittest.main()
