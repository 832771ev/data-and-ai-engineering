"""Integration tests for the incremental runs (watermark on _ingested_at):
check_dq_rules.py (completeness) and check_duplicates.py (uniqueness).

Needs the local database (skipped if it is not reachable). Every test runs in its own
transaction that is rolled back at the end, so the database is left unchanged.
Run from the project root:  python -m unittest tests.test_dq_watermark -v
"""
import sys
import unittest
from datetime import timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from data_validation.check_dq_rules import JOB, run_checks  # noqa: E402
from data_validation.check_duplicates import JOB as DUP_JOB, run_duplicate_check  # noqa: E402
from common.incremental import get_engine, get_watermark  # noqa: E402

NO_OVERLAP = timedelta(0)


class DatabaseTestCase(unittest.TestCase):
    """Skips when there is no database; each test in a transaction that is rolled back."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.engine = get_engine()
            with cls.engine.connect() as conn:
                conn.execute(text("SELECT 1 FROM tealium_ingestion_raw LIMIT 1"))
        except Exception as exc:  # no database or no tables: skip, do not fail
            raise unittest.SkipTest(f"database not available: {exc}")

    def setUp(self):
        self.conn = self.engine.connect()
        self.trans = self.conn.begin()

    def tearDown(self):
        self.trans.rollback()
        self.conn.close()


class TestWatermark(DatabaseTestCase):

    def setUp(self):
        super().setUp()
        # Baseline inside the transaction: everything checked, watermark = max(_ingested_at)
        run_checks(self.conn, full=True)
        self.watermark = get_watermark(self.conn, JOB)

    # ---------- helpers ----------

    def add_event(self, event_hour, ingested_at, empty_parameter):
        """Copy an existing event of a rule-covered event_name into `event_hour`, as a new event
        with the given _ingested_at and one required parameter emptied. Returns (event_name, parameter)."""
        event_name, parameter = self.rule
        self.conn.execute(text("""
            CREATE TEMP TABLE new_event ON COMMIT DROP AS
            SELECT * FROM tealium_ingestion_raw WHERE event_name = :e LIMIT 1
        """), {"e": event_name})
        # parameter comes from dq_event_parameter_rules (our own table), quoted as identifier
        self.conn.execute(text(f"""
            UPDATE new_event SET
                tealium_event_id      = -1,
                tealium_timestamp_utc = :hour + interval '30 minutes',
                _ingested_at          = :ingested,
                "{parameter}"         = {"NULL" if empty_parameter else "'test'"}
        """), {"hour": event_hour, "ingested": ingested_at})
        self.conn.execute(text("INSERT INTO tealium_ingestion_raw SELECT * FROM new_event"))
        self.conn.execute(text("DROP TABLE new_event"))
        return event_name, parameter

    @property
    def rule(self):
        """A required rule whose event_name occurs in the data and whose parameter is a raw column."""
        return self.conn.execute(text("""
            SELECT p.event_name, p.parameter
            FROM dq_event_parameter_rules p
            JOIN information_schema.columns c
              ON c.table_name = 'tealium_ingestion_raw' AND c.column_name = p.parameter
            WHERE p.event_name IN (SELECT event_name FROM tealium_ingestion_raw)
              AND c.data_type IN ('character varying', 'text')
            ORDER BY p.event_name, p.parameter
            LIMIT 1
        """)).one()

    def result_row(self, event_hour, event_name, parameter):
        return pd.read_sql(text("""
            SELECT total_events, missing, checked_at FROM dq_check_result
            WHERE event_hour = :h AND event_name = :e AND parameter = :p
        """), self.conn, params={"h": event_hour, "e": event_name, "p": parameter}).iloc[0]

    def existing_hour(self):
        """An already checked hour in which the rule's event_name occurs."""
        event_name, parameter = self.rule
        return self.conn.execute(text("""
            SELECT min(event_hour) FROM dq_check_result WHERE event_name = :e AND parameter = :p
        """), {"e": event_name, "p": parameter}).scalar()

    # ---------- tests ----------

    def test_second_run_finds_nothing_new(self):
        result = run_checks(self.conn)

        self.assertTrue(result.empty)
        self.assertEqual(get_watermark(self.conn, JOB), self.watermark)

    def test_late_event_rechecks_only_its_own_hour(self):
        hour = self.existing_hour()
        event_name, parameter = self.rule
        before = self.result_row(hour, event_name, parameter)
        other_hours_before = pd.read_sql(text(
            "SELECT event_hour, max(checked_at) AS checked_at FROM dq_check_result "
            "WHERE event_hour <> :h GROUP BY 1"), self.conn, params={"h": hour})

        new_ingested = self.watermark + timedelta(hours=1)
        self.add_event(hour, new_ingested, empty_parameter=True)
        result = run_checks(self.conn, overlap=NO_OVERLAP)

        # Only the hour of the late event is checked, and the whole hour is recounted
        self.assertEqual(set(result["event_hour"]), {hour})
        after = self.result_row(hour, event_name, parameter)
        self.assertEqual(after["missing"], before["missing"] + 1)
        # Other hours are untouched
        other_hours_after = pd.read_sql(text(
            "SELECT event_hour, max(checked_at) AS checked_at FROM dq_check_result "
            "WHERE event_hour <> :h GROUP BY 1"), self.conn, params={"h": hour})
        pd.testing.assert_frame_equal(other_hours_before, other_hours_after)
        # Watermark moved to the new event
        self.assertEqual(get_watermark(self.conn, JOB), new_ingested)

    def test_new_hour_is_added(self):
        new_hour = self.conn.execute(text(
            "SELECT max(event_hour) + interval '5 hours' FROM dq_check_result")).scalar()

        event_name, parameter = self.add_event(new_hour, self.watermark + timedelta(hours=1), empty_parameter=False)
        result = run_checks(self.conn, overlap=NO_OVERLAP)

        self.assertEqual(set(result["event_hour"]), {new_hour})
        row = self.result_row(new_hour, event_name, parameter)
        self.assertEqual(row["total_events"], 1)
        self.assertEqual(row["missing"], 0)

    def test_overlap_catches_row_with_slightly_older_ingested_at(self):
        # A row that became visible after the last run, but with an _ingested_at just before
        # the watermark (concurrent write). The next run with new data must still pick it up.
        max_hour = self.conn.execute(text("SELECT max(event_hour) FROM dq_check_result")).scalar()
        late_visible_hour = max_hour + timedelta(hours=7)
        new_data_hour = max_hour + timedelta(hours=8)
        self.add_event(late_visible_hour, self.watermark - timedelta(minutes=5), empty_parameter=False)
        self.add_event(new_data_hour, self.watermark + timedelta(hours=1), empty_parameter=False)

        result = run_checks(self.conn)  # default overlap of 10 minutes

        self.assertIn(late_visible_hour, set(result["event_hour"]))  # caught thanks to the overlap
        self.assertIn(new_data_hour, set(result["event_hour"]))

    def test_without_overlap_the_late_visible_row_is_missed(self):
        # Same situation without overlap: shows why the overlap is needed
        max_hour = self.conn.execute(text("SELECT max(event_hour) FROM dq_check_result")).scalar()
        late_visible_hour = max_hour + timedelta(hours=7)
        self.add_event(late_visible_hour, self.watermark - timedelta(minutes=5), empty_parameter=False)
        self.add_event(max_hour + timedelta(hours=8), self.watermark + timedelta(hours=1), empty_parameter=False)

        result = run_checks(self.conn, overlap=NO_OVERLAP)

        self.assertNotIn(late_visible_hour, set(result["event_hour"]))


class TestDuplicateWatermark(DatabaseTestCase):

    def setUp(self):
        super().setUp()
        run_duplicate_check(self.conn, full=True)
        self.watermark = get_watermark(self.conn, DUP_JOB)
        # An existing event and its hour
        self.event_id, self.hour = self.conn.execute(text("""
            SELECT tealium_event_id, date_trunc('hour', tealium_timestamp_utc, 'UTC')
            FROM tealium_ingestion_raw ORDER BY tealium_event_id LIMIT 1
        """)).one()

    def add_copy(self, change_content: bool):
        """Insert another copy of the event, ingested after the watermark."""
        self.conn.execute(text("""
            CREATE TEMP TABLE copy ON COMMIT DROP AS
            SELECT * FROM tealium_ingestion_raw WHERE tealium_event_id = :id LIMIT 1
        """), {"id": self.event_id})
        self.conn.execute(text(f"""
            UPDATE copy SET _ingested_at = :ingested
            {", dom_page_title = 'changed by test'" if change_content else ""}
        """), {"ingested": self.watermark + timedelta(hours=1)})
        self.conn.execute(text("INSERT INTO tealium_ingestion_raw SELECT * FROM copy"))
        self.conn.execute(text("DROP TABLE copy"))

    def hour_result(self):
        return pd.read_sql(text("SELECT * FROM dq_duplicate_result WHERE event_hour = :h"),
                           self.conn, params={"h": self.hour}).iloc[0]

    def copies_of_event(self):
        return self.conn.execute(text("SELECT count(*) FROM tealium_ingestion_raw WHERE tealium_event_id = :id"),
                                 {"id": self.event_id}).scalar()

    def test_second_run_finds_nothing_new(self):
        self.assertTrue(run_duplicate_check(self.conn).empty)

    def test_exact_copy_adds_one_exact_duplicate_in_its_hour(self):
        before = self.hour_result()

        self.add_copy(change_content=False)
        result = run_duplicate_check(self.conn, overlap=NO_OVERLAP)

        after = self.hour_result()
        self.assertEqual(set(result["event_hour"]), {self.hour})   # only this hour re-checked
        self.assertEqual(after["total_rows"], before["total_rows"] + 1)
        self.assertEqual(after["unique_events"], before["unique_events"])
        self.assertEqual(after["exact_duplicate_rows"], before["exact_duplicate_rows"] + 1)
        self.assertEqual(after["conflicting_duplicate_rows"], before["conflicting_duplicate_rows"])

    def test_changed_copy_makes_the_event_conflicting(self):
        before = self.hour_result()
        existing_extra = self.copies_of_event() - 1  # duplicates this event already had (exact)

        self.add_copy(change_content=True)
        run_duplicate_check(self.conn, overlap=NO_OVERLAP)

        after = self.hour_result()
        # All copies of this event now count as conflicting, including the earlier exact ones
        self.assertEqual(after["exact_duplicate_rows"], before["exact_duplicate_rows"] - existing_extra)
        self.assertEqual(after["conflicting_duplicate_rows"],
                         before["conflicting_duplicate_rows"] + existing_extra + 1)

    def test_python_result_matches_sql_drilldown_view(self):
        sql = pd.read_sql(text("""
            SELECT event_hour, sum(copies - 1) AS duplicate_rows
            FROM v_dq_duplicate_events GROUP BY event_hour
        """), self.conn).set_index("event_hour")["duplicate_rows"]
        py = pd.read_sql(text("SELECT event_hour, duplicate_rows FROM dq_duplicate_result WHERE duplicate_rows > 0"),
                         self.conn).set_index("event_hour")["duplicate_rows"]

        pd.testing.assert_series_equal(py.sort_index(), sql.sort_index(), check_dtype=False, check_names=False)


if __name__ == "__main__":
    unittest.main()
