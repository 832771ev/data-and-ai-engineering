"""
Pipeline settings from config/pipeline_config.yaml, with defaults in code.

All thresholds are managed in one YAML file, so they can be changed without
editing the Python code. Missing files or settings use the defaults.
Unknown settings raise a ValueError to catch configuration mistakes.

Set PIPELINE_CONFIG to use a different file, for example in tests.
"""
import os
from dataclasses import dataclass, field, fields
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

# Project root/config locally, /opt/airflow/config in Docker.
DEFAULT_CONFIG_FILE = Path(__file__).resolve().parents[2] / "config" / "pipeline_config.yaml"


def _check(condition: bool, message: str) -> None:
    """
    Raise a ValueError when a configuration value is invalid.

    Each error includes the config file name and explains what needs to be fixed.

    Args:
        condition: Whether the value is valid.
        message: Explanation of the problem.

    Raises:
        ValueError: When the condition is false.
    """
    if not condition:
        raise ValueError(f"pipeline_config.yaml: {message}")


def _is_int(value: Any) -> bool:
    """
    Check whether a value is an integer, excluding booleans.

    In Python, True and False also count as integers. This check prevents
    boolean values from being accepted as numeric settings.

    Args:
        value: Value read from the YAML file.

    Returns:
        True if the value is an integer and not a boolean.
    """
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class IncrementalSettings:
    """
    Settings for incremental pipeline runs.

    Attributes:
        overlap_minutes: How far back each run reads before the last processed
            point, to catch data that arrived late.
    """

    overlap_minutes: int = 10

    def __post_init__(self) -> None:
        """
        Check that overlap_minutes is a whole number >= 0.

        Raises:
            ValueError: If the value is invalid.
        """
        _check(_is_int(self.overlap_minutes) and self.overlap_minutes >= 0,
               f"incremental.overlap_minutes must be a whole number >= 0, got {self.overlap_minutes!r}")

    @property
    def overlap(self) -> timedelta:
        """
        Return the overlap as a timedelta.

        Returns:
            The configured overlap in minutes.
        """
        return timedelta(minutes=self.overlap_minutes)


@dataclass(frozen=True)
class AnomalySettings:
    """
    Thresholds for KPI anomaly detection.

    Attributes:
        lookback_days: Number of previous days used as a baseline.
        min_days_seen: Number of days an event must have appeared before its
            absence can be flagged.
        drop_ratio: Minimum share of the baseline median an event must reach.
            Lower values indicate a drop.
        min_baseline: Minimum baseline volume required to flag a drop.
        recheck_hours: Number of recent hours checked again on every run,
            allowing late data to update previous results.
    """

    lookback_days: int = 7
    min_days_seen: int = 4
    drop_ratio: float = 0.5
    min_baseline: int = 10
    recheck_hours: int = 48

    def __post_init__(self) -> None:
        """
        Check that all anomaly settings have valid values.

        Raises:
            ValueError: If a value is invalid or min_days_seen exceeds lookback_days.
        """
        for setting_name in ("lookback_days", "min_days_seen", "recheck_hours"):
            value = getattr(self, setting_name)
            _check(_is_int(value) and value >= 1,
                   f"kpi_anomalies.{setting_name} must be a whole number >= 1, got {value!r}")
        _check(self.min_days_seen <= self.lookback_days,
               f"kpi_anomalies.min_days_seen ({self.min_days_seen}) cannot be more than lookback_days "
               f"({self.lookback_days})")
        _check(isinstance(self.drop_ratio, (int, float)) and not isinstance(self.drop_ratio, bool)
               and 0 < self.drop_ratio < 1,
               f"kpi_anomalies.drop_ratio must be between 0 and 1 (e.g. 0.5), got {self.drop_ratio!r}")
        _check(_is_int(self.min_baseline) and self.min_baseline >= 0,
               f"kpi_anomalies.min_baseline must be a whole number >= 0, got {self.min_baseline!r}")


@dataclass(frozen=True)
class PipelineConfig:
    """
    All pipeline settings grouped together.

    Attributes:
        incremental: Settings for incremental runs.
        kpi_anomalies: Thresholds for KPI anomaly detection.
    """

    incremental: IncrementalSettings = field(default_factory=IncrementalSettings)
    kpi_anomalies: AnomalySettings = field(default_factory=AnomalySettings)


def parse_config(data: dict | None) -> PipelineConfig:
    """
    Convert YAML data into validated pipeline settings.

    Unknown sections or keys raise an error instead of being silently ignored.
    Missing settings use their default values.

    Args:
        data: Parsed YAML data, or None when the file is empty.

    Returns:
        A PipelineConfig containing all settings.

    Raises:
        ValueError: If a section, key or value is invalid.
    """
    data = data or {}
    _check(isinstance(data, dict), "the file must contain sections (key: value), not a list or a single value")
    sections = {section_field.name: section_field.default_factory for section_field in fields(PipelineConfig)}
    unknown_sections = set(data) - set(sections)
    _check(not unknown_sections, f"unknown section(s) {sorted(unknown_sections)}; known: {sorted(sections)}")

    section_values = {}
    for section_name, settings_class in sections.items():
        section = data.get(section_name) or {}
        _check(isinstance(section, dict), f"section '{section_name}' must contain key: value pairs")
        known_keys = {setting_field.name for setting_field in fields(settings_class)}
        unknown_keys = set(section) - known_keys
        _check(not unknown_keys,
               f"unknown key(s) {sorted(unknown_keys)} in '{section_name}'; known: {sorted(known_keys)}")
        section_values[section_name] = settings_class(**section)
    return PipelineConfig(**section_values)


@lru_cache
def load_config(path: str | None = None) -> PipelineConfig:
    """
    Load the pipeline configuration once per process.

    Repeated calls reuse the loaded configuration instead of reading the file
    again. Changes to the file are only picked up after clearing the cache.

    Args:
        path: Optional YAML file path. Defaults to PIPELINE_CONFIG or
            config/pipeline_config.yaml.

    Returns:
        The validated configuration, or default settings if the file is missing.
    """
    config_file = Path(path or os.environ.get("PIPELINE_CONFIG") or DEFAULT_CONFIG_FILE)
    if not config_file.exists():
        return PipelineConfig()
    with config_file.open(encoding="utf-8") as config_stream:
        return parse_config(yaml.safe_load(config_stream))
