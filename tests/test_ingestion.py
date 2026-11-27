"""Tests for src/data_ingestion/load_tealium_files.py.

Unit tests need no database; the integration test loads a temporary Parquet file twice inside
a transaction that is rolled back. Run from the project root:  python -m unittest tests.test_ingestion -v
"""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from common.incremental import get_engine  # noqa: E402
from data_ingestion.load_tealium_files import load_file, to_json_text, to_list  # noqa: E402


class TestConversions(unittest.TestCase):

    def test_to_list_from_json_text_and_array(self):
        self.assertEqual(to_list('["a", "b"]'), ["a", "b"])
        self.assertEqual(to_list(np.array(["a", "b"])), ["a", "b"])
        self.assertIsNone(to_list(None))
        self.assertIsNone(to_list(float("nan")))

    def test_to_json_text(self):
        self.assertEqual(to_json_text('{"id": 1}'), '{"id": 1}')
        self.assertEqual(to_json_text(np.array([{"id": 1}])), '[{"id": 1}]')
        self.assertIsNone(to_json_text(None))


class TestLoadFile(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        try:
            cls.engine = get_engine()
            with cls.engine.connect() as conn:
                conn.execute(text("SELECT 1 FROM tealium_ingestion_raw LIMIT 1"))
        except Exception as exc:
            raise unittest.SkipTest(f"database not available: {exc}")

    def setUp(self):
        self.conn = self.engine.connect()
        self.trans = self.conn.begin()
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "tealium_ingestion_test_file.parquet"
        pd.DataFrame({
            "tealium_visitor_id": ["v1", "v2"], "tealium_session_id": ["s1", "s2"],
            "event_name": ["page_view", "page_view"], "tealium_event_id": [-11, -12],
            "tealium_timestamp_utc": pd.to_datetime(["2030-01-01 10:00", "2030-01-01 10:05"], utc=True),
            "product_loaded": [np.array(["a"]), None],
        }).to_parquet(self.path)

    def tearDown(self):
        self.trans.rollback()
        self.conn.close()
        self.tmp.cleanup()

    def rows_of_file(self):
        return self.conn.execute(text("SELECT count(*) FROM tealium_ingestion_raw WHERE source_file = :f"),
                                 {"f": self.path.name}).scalar()

    def test_loading_twice_does_not_duplicate(self):
        load_file(self.conn, self.path)
        load_file(self.conn, self.path)   # e.g. after load_log was reset

        self.assertEqual(self.rows_of_file(), 2)
        log = self.conn.execute(text("SELECT row_count FROM tealium_load_log WHERE source_file = :f"),
                                {"f": self.path.name}).scalar()
        self.assertEqual(log, 2)

    def test_array_column_is_stored_as_text_array(self):
        load_file(self.conn, self.path)

        value = self.conn.execute(text("""
            SELECT product_loaded FROM tealium_ingestion_raw
            WHERE source_file = :f AND tealium_event_id = -11
        """), {"f": self.path.name}).scalar()
        self.assertEqual(value, ["a"])


if __name__ == "__main__":
    unittest.main()
