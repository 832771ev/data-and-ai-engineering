"""Unit tests for src/common/config.py (reading config/pipeline_config.yaml).

Run from the project root:  python -m unittest tests.test_config -v
"""
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from common.config import (DEFAULT_CONFIG_FILE, AnomalySettings, PipelineConfig,  # noqa: E402
                           load_config, parse_config)


class TestParseConfig(unittest.TestCase):

    def test_empty_config_gives_defaults(self):
        self.assertEqual(parse_config(None), PipelineConfig())
        self.assertEqual(parse_config({}), PipelineConfig())

    def test_values_are_read(self):
        config = parse_config({"incremental": {"overlap_minutes": 5},
                               "kpi_anomalies": {"lookback_days": 14, "drop_ratio": 0.3}})

        self.assertEqual(config.incremental.overlap, timedelta(minutes=5))
        self.assertEqual(config.kpi_anomalies.lookback_days, 14)
        self.assertEqual(config.kpi_anomalies.drop_ratio, 0.3)

    def test_missing_key_falls_back_to_default(self):
        config = parse_config({"kpi_anomalies": {"lookback_days": 14}})

        self.assertEqual(config.kpi_anomalies.min_days_seen, AnomalySettings().min_days_seen)
        self.assertEqual(config.incremental.overlap_minutes, 10)

    def test_typo_in_key_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "drop_ration"):
            parse_config({"kpi_anomalies": {"drop_ration": 0.5}})

    def test_unknown_section_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "kpi_anomalie"):
            parse_config({"kpi_anomalie": {}})

    def test_drop_ratio_must_be_between_0_and_1(self):
        for value in (0, 1, 5, -0.5, "half", True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_config({"kpi_anomalies": {"drop_ratio": value}})

    def test_whole_numbers_are_required(self):
        for key, value in [("lookback_days", 0), ("lookback_days", 7.5), ("recheck_hours", "48"),
                           ("min_baseline", -1)]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                parse_config({"kpi_anomalies": {key: value}})

    def test_min_days_seen_cannot_exceed_lookback(self):
        with self.assertRaisesRegex(ValueError, "min_days_seen"):
            parse_config({"kpi_anomalies": {"lookback_days": 3, "min_days_seen": 4}})


class TestLoadConfig(unittest.TestCase):

    def setUp(self):
        load_config.cache_clear()

    def tearDown(self):
        load_config.cache_clear()

    def test_project_config_file_is_valid(self):
        # The real config/pipeline_config.yaml must load without errors
        self.assertTrue(DEFAULT_CONFIG_FILE.exists())
        self.assertIsInstance(load_config(str(DEFAULT_CONFIG_FILE)), PipelineConfig)

    def test_missing_file_gives_defaults(self):
        self.assertEqual(load_config("does/not/exist.yaml"), PipelineConfig())

    def test_reads_a_yaml_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.yaml"
            path.write_text(yaml.safe_dump({"kpi_anomalies": {"recheck_hours": 24}}), encoding="utf-8")

            self.assertEqual(load_config(str(path)).kpi_anomalies.recheck_hours, 24)


if __name__ == "__main__":
    unittest.main()
