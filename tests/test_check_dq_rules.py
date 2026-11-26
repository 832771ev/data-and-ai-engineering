"""Unit tests for the check logic in src/data_validation/check_dq_rules.py.

No database needed: each test builds a small DataFrame with a known outcome.
Run from the project root:  python -m unittest discover tests -v
"""
import sys
import unittest
from pathlib import Path

import pandas as pd

# Import from src/, like Airflow does (PYTHONPATH=/opt/airflow/src)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from data_validation.check_dq_rules import check_events, unknown_events  # noqa: E402


def make_rules(*rows):
    """Rules DataFrame like load_rules() returns: (event_name, parameter, requirement[, kpi_event, severity])."""
    columns = ["event_name", "parameter", "requirement", "kpi_event", "severity"]
    defaults = (True, "critical")
    return pd.DataFrame([row + defaults[len(row) - 3:] for row in rows], columns=columns)


def ts(value):
    return pd.Timestamp(value, tz="UTC")


class TestCheckEvents(unittest.TestCase):

    def test_all_values_filled_passes(self):
        raw = pd.DataFrame({
            "event_name": ["page_view", "page_view"],
            "tealium_timestamp_utc": [ts("2026-11-20 10:15"), ts("2026-11-20 10:45")],
            "site_language": ["nl", "en"],
        })
        rules = make_rules(("page_view", "site_language", "required"))

        result = check_events(raw, rules)

        self.assertEqual(len(result), 1)
        self.assertEqual(result.loc[0, "total_events"], 2)
        self.assertEqual(result.loc[0, "missing"], 0)
        self.assertEqual(result.loc[0, "status"], "pass")

    def test_null_and_empty_string_count_as_missing(self):
        raw = pd.DataFrame({
            "event_name": ["page_view"] * 4,
            "tealium_timestamp_utc": [ts("2026-11-20 10:00")] * 4,
            "site_language": ["nl", None, "", "en"],
        })
        rules = make_rules(("page_view", "site_language", "non_nullable"))

        result = check_events(raw, rules)

        self.assertEqual(result.loc[0, "missing"], 2)
        self.assertEqual(result.loc[0, "missing_pct"], 50.0)
        self.assertEqual(result.loc[0, "status"], "fail")

    def test_rules_only_apply_to_their_own_event(self):
        # site_language is required for page_view, but click has no rule for it
        raw = pd.DataFrame({
            "event_name": ["page_view", "click"],
            "tealium_timestamp_utc": [ts("2026-11-20 10:00")] * 2,
            "site_language": ["nl", None],
        })
        rules = make_rules(("page_view", "site_language", "required"),
                           ("click", "dom_url", "required"))
        raw["dom_url"] = ["https://x.nl", "https://x.nl"]

        result = check_events(raw, rules).set_index(["event_name", "parameter"])

        self.assertEqual(len(result), 2)
        self.assertEqual(result.loc[("page_view", "site_language"), "status"], "pass")
        self.assertEqual(result.loc[("click", "dom_url"), "status"], "pass")

    def test_only_non_nullable_and_required_are_checked(self):
        raw = pd.DataFrame({
            "event_name": ["page_view"],
            "tealium_timestamp_utc": [ts("2026-11-20 10:00")],
            "a": [None], "b": [None], "c": [None], "d": [None],
        })
        rules = make_rules(("page_view", "a", "non_nullable"),
                           ("page_view", "b", "required"),
                           ("page_view", "c", "if_available"),
                           ("page_view", "d", "not_applicable"))

        result = check_events(raw, rules)

        self.assertEqual(sorted(result["parameter"]), ["a", "b"])

    def test_parameter_without_column_counts_as_fully_missing(self):
        raw = pd.DataFrame({
            "event_name": ["page_view"] * 3,
            "tealium_timestamp_utc": [ts("2026-11-20 10:00")] * 3,
        })
        rules = make_rules(("page_view", "does_not_exist", "required"))

        result = check_events(raw, rules)

        self.assertEqual(result.loc[0, "missing"], 3)
        self.assertEqual(result.loc[0, "missing_pct"], 100.0)
        self.assertEqual(result.loc[0, "status"], "fail")

    def test_events_are_grouped_per_hour(self):
        raw = pd.DataFrame({
            "event_name": ["page_view"] * 3,
            "tealium_timestamp_utc": [ts("2026-11-20 10:05"), ts("2026-11-20 10:55"), ts("2026-11-20 11:10")],
            "site_language": ["nl", None, None],
        })
        rules = make_rules(("page_view", "site_language", "required"))

        result = check_events(raw, rules).set_index("event_hour")

        self.assertEqual(len(result), 2)
        self.assertEqual(result.loc[ts("2026-11-20 10:00"), "total_events"], 2)
        self.assertEqual(result.loc[ts("2026-11-20 10:00"), "missing"], 1)
        self.assertEqual(result.loc[ts("2026-11-20 11:00"), "total_events"], 1)
        self.assertEqual(result.loc[ts("2026-11-20 11:00"), "missing"], 1)

    def test_event_without_timestamp_gets_no_hour(self):
        raw = pd.DataFrame({
            "event_name": ["page_view"],
            "tealium_timestamp_utc": [pd.NaT],
            "site_language": ["nl"],
        })
        rules = make_rules(("page_view", "site_language", "required"))

        result = check_events(raw, rules)

        self.assertEqual(len(result), 1)
        self.assertIsNone(result.loc[0, "event_hour"])

    def test_requirement_kpi_and_severity_are_copied_from_rule(self):
        raw = pd.DataFrame({
            "event_name": ["click"],
            "tealium_timestamp_utc": [ts("2026-11-20 10:00")],
            "dom_url": [None],
        })
        rules = make_rules(("click", "dom_url", "required", False, "warning"))

        row = check_events(raw, rules).iloc[0]

        self.assertEqual(row["requirement"], "required")
        self.assertEqual(row["kpi_event"], False)
        self.assertEqual(row["severity"], "warning")

    def test_input_dataframe_is_not_changed(self):
        raw = pd.DataFrame({
            "event_name": ["page_view"],
            "tealium_timestamp_utc": [ts("2026-11-20 10:00")],
            "site_language": [""],
        })
        before = raw.copy()

        check_events(raw, make_rules(("page_view", "site_language", "required")))

        pd.testing.assert_frame_equal(raw, before)


class TestUnknownEvents(unittest.TestCase):

    def test_counts_event_names_without_rules(self):
        raw = pd.DataFrame({"event_name": ["page_view", "consent_changed", "consent_changed", None]})
        rules = make_rules(("page_view", "site_language", "required"))

        result = unknown_events(raw, rules)

        self.assertEqual(result.to_dict(), {"consent_changed": 2, "<leeg>": 1})

    def test_no_unknown_events_gives_empty_result(self):
        raw = pd.DataFrame({"event_name": ["page_view"]})
        rules = make_rules(("page_view", "site_language", "required"))

        self.assertTrue(unknown_events(raw, rules).empty)


if __name__ == "__main__":
    unittest.main()
