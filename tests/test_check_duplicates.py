"""Unit tests for check_duplicates() in src/data_validation/check_duplicates.py.

No database needed: each test builds a small DataFrame with a known outcome.
Run from the project root:  python -m unittest tests.test_check_duplicates -v
"""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from data_validation.check_duplicates import check_duplicates  # noqa: E402


def ts(value):
    return pd.Timestamp(value, tz="UTC")


def event(event_id, timestamp="2026-11-20 10:15", visitor="v1", session="s1", name="page_view",
          title="Home", source_file="file_1.parquet", ingested="2026-11-23 18:00"):
    """One raw row with the key columns, one content column and the load metadata."""
    return {
        "tealium_visitor_id": visitor, "tealium_session_id": session, "event_name": name,
        "tealium_event_id": event_id, "tealium_timestamp_utc": ts(timestamp),
        "dom_page_title": title, "source_file": source_file, "_ingested_at": ts(ingested),
    }


class TestCheckDuplicates(unittest.TestCase):

    def test_unique_events_have_no_duplicates(self):
        raw = pd.DataFrame([event(1), event(2), event(3)])

        row = check_duplicates(raw).iloc[0]

        self.assertEqual(row["total_rows"], 3)
        self.assertEqual(row["unique_events"], 3)
        self.assertEqual(row["duplicate_rows"], 0)
        self.assertEqual(row["duplicate_pct"], 0.0)

    def test_reloaded_copy_is_an_exact_duplicate(self):
        # Same event loaded twice: only the load metadata differs
        raw = pd.DataFrame([event(1, ingested="2026-11-23 18:41"),
                            event(1, ingested="2026-11-23 19:01"),
                            event(2)])

        row = check_duplicates(raw).iloc[0]

        self.assertEqual(row["total_rows"], 3)
        self.assertEqual(row["unique_events"], 2)
        self.assertEqual(row["exact_duplicate_rows"], 1)
        self.assertEqual(row["conflicting_duplicate_rows"], 0)
        self.assertEqual(row["duplicate_pct"], 33.33)

    def test_copy_in_another_file_is_still_exact(self):
        raw = pd.DataFrame([event(1, source_file="a.parquet"), event(1, source_file="b.parquet")])

        self.assertEqual(check_duplicates(raw).iloc[0]["exact_duplicate_rows"], 1)

    def test_same_key_different_content_is_conflicting(self):
        raw = pd.DataFrame([event(1, title="Home"), event(1, title="Homepage")])

        row = check_duplicates(raw).iloc[0]

        self.assertEqual(row["exact_duplicate_rows"], 0)
        self.assertEqual(row["conflicting_duplicate_rows"], 1)

    def test_three_copies_count_as_two_duplicates(self):
        raw = pd.DataFrame([event(1), event(1), event(1)])

        row = check_duplicates(raw).iloc[0]

        self.assertEqual(row["unique_events"], 1)
        self.assertEqual(row["duplicate_rows"], 2)

    def test_same_event_id_for_other_visitor_is_not_a_duplicate(self):
        raw = pd.DataFrame([event(1, visitor="v1"), event(1, visitor="v2")])

        self.assertEqual(check_duplicates(raw).iloc[0]["duplicate_rows"], 0)

    def test_null_in_key_still_matches(self):
        raw = pd.DataFrame([event(1, session=None), event(1, session=None)])

        self.assertEqual(check_duplicates(raw).iloc[0]["duplicate_rows"], 1)

    def test_results_per_hour(self):
        raw = pd.DataFrame([event(1, "2026-11-20 10:15"), event(1, "2026-11-20 10:15"),
                            event(2, "2026-11-20 11:05")])

        result = check_duplicates(raw).set_index("event_hour")

        self.assertEqual(result.loc[ts("2026-11-20 10:00"), "duplicate_rows"], 1)
        self.assertEqual(result.loc[ts("2026-11-20 11:00"), "duplicate_rows"], 0)

    def test_list_and_dict_columns_do_not_break_hashing(self):
        # TEXT[] and JSONB columns arrive as lists and dicts
        rows = [event(1), event(1)]
        for row in rows:
            row["product_loaded"] = ["a", "b"]
            row["ecom_products"] = {"id": 1}

        self.assertEqual(check_duplicates(pd.DataFrame(rows)).iloc[0]["exact_duplicate_rows"], 1)

    def test_empty_input_gives_empty_result(self):
        self.assertTrue(check_duplicates(pd.DataFrame()).empty)


if __name__ == "__main__":
    unittest.main()
