"""Pipeline settings from config/pipeline_config.yaml, with defaults in code.
Unknown keys or invalid values raise a ValueError; PIPELINE_CONFIG can point to another file."""
import os
from dataclasses import dataclass, field, fields
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

import yaml

# project root/config, or /opt/airflow/config in Docker
DEFAULT_CONFIG_FILE = Path(__file__).resolve().parents[2] / "config" / "pipeline_config.yaml"


# Raise a clear error that names the config file.
def _check(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(f"pipeline_config.yaml: {message}")


# True for whole numbers; bool is excluded (in Python, True is also an int).
def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


# Settings of the incremental runs (section 'incremental').
@dataclass(frozen=True)
class IncrementalSettings:
    overlap_minutes: int = 10

    # Validate the values when the object is created.
    def __post_init__(self):
        _check(_is_int(self.overlap_minutes) and self.overlap_minutes >= 0,
               f"incremental.overlap_minutes must be a whole number >= 0, got {self.overlap_minutes!r}")

    # Overlap as timedelta, ready to subtract from a watermark.
    @property
    def overlap(self) -> timedelta:
        return timedelta(minutes=self.overlap_minutes)


# Thresholds of the KPI anomaly detection (section 'kpi_anomalies').
@dataclass(frozen=True)
class AnomalySettings:
    lookback_days: int = 7
    min_days_seen: int = 4
    drop_ratio: float = 0.5
    min_baseline: int = 10
    recheck_hours: int = 48

    # Validate the values when the object is created.
    def __post_init__(self):
        for name in ("lookback_days", "min_days_seen", "recheck_hours"):
            value = getattr(self, name)
            _check(_is_int(value) and value >= 1, f"kpi_anomalies.{name} must be a whole number >= 1, got {value!r}")
        _check(self.min_days_seen <= self.lookback_days,
               f"kpi_anomalies.min_days_seen ({self.min_days_seen}) cannot be more than lookback_days "
               f"({self.lookback_days})")
        _check(isinstance(self.drop_ratio, (int, float)) and not isinstance(self.drop_ratio, bool)
               and 0 < self.drop_ratio < 1,
               f"kpi_anomalies.drop_ratio must be between 0 and 1 (e.g. 0.5), got {self.drop_ratio!r}")
        _check(_is_int(self.min_baseline) and self.min_baseline >= 0,
               f"kpi_anomalies.min_baseline must be a whole number >= 0, got {self.min_baseline!r}")


# All settings together, one attribute per section of the YAML file.
@dataclass(frozen=True)
class PipelineConfig:
    incremental: IncrementalSettings = field(default_factory=IncrementalSettings)
    kpi_anomalies: AnomalySettings = field(default_factory=AnomalySettings)


# Build the config from parsed YAML; unknown sections or keys are an error (typo protection).
def parse_config(data: dict | None) -> PipelineConfig:
    data = data or {}
    _check(isinstance(data, dict), "the file must contain sections (key: value), not a list or a single value")
    sections = {f.name: f.default_factory for f in fields(PipelineConfig)}
    unknown = set(data) - set(sections)
    _check(not unknown, f"unknown section(s) {sorted(unknown)}; known: {sorted(sections)}")

    values = {}
    for name, settings_class in sections.items():
        section = data.get(name) or {}
        _check(isinstance(section, dict), f"section '{name}' must contain key: value pairs")
        known = {f.name for f in fields(settings_class)}
        unknown = set(section) - known
        _check(not unknown, f"unknown key(s) {sorted(unknown)} in '{name}'; known: {sorted(known)}")
        values[name] = settings_class(**section)
    return PipelineConfig(**values)


# Read the config file once per process; a missing file gives all defaults.
@lru_cache
def load_config(path: str | None = None) -> PipelineConfig:
    config_file = Path(path or os.environ.get("PIPELINE_CONFIG") or DEFAULT_CONFIG_FILE)
    if not config_file.exists():
        return PipelineConfig()
    with config_file.open(encoding="utf-8") as f:
        return parse_config(yaml.safe_load(f))
