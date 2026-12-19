"""
The pipeline settings from config/pipeline_config.yaml.

All thresholds live in one YAML file. So you can tune them without touching the Python code.
Every setting has to be in the file. A missing or unknown key stops the pipeline with an error.
"""
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

import yaml

# The config folder: in the project locally, /opt/airflow/config in Docker.
CONFIG_FILE = Path(__file__).resolve().parents[2] / "config" / "pipeline_config.yaml"


@dataclass(frozen=True)
class IncrementalSettings:
    """
    Settings for the incremental runs.

    Attributes:
        overlap_minutes: How many minutes before the watermark each run starts reading.
            This catches data that arrived late.
    """

    overlap_minutes: int

    @property
    def overlap(self) -> timedelta:
        """The overlap in minutes, ready to use in date calculations."""
        return timedelta(minutes=self.overlap_minutes)


@dataclass(frozen=True)
class AnomalySettings:
    """
    The thresholds for spotting anomalies in KPI volumes.

    Attributes:
        lookback_days: How many previous days to compare with.
        min_days_seen: On how many of those days an event must show up. Only then is a
            missing event worth flagging.
        drop_ratio: The share of the usual volume an event must reach. Below it, it's a drop.
        min_baseline: The usual volume must be at least this high to flag a drop.
        recheck_hours: How many recent hours every run checks again. Late data can still
            change the outcome.
    """

    lookback_days: int
    min_days_seen: int
    drop_ratio: float
    min_baseline: int
    recheck_hours: int


@dataclass(frozen=True)
class PipelineConfig:
    """
    All pipeline settings. Each section of the YAML file has its own attribute.

    Attributes:
        incremental: The settings for the incremental runs.
        kpi_anomalies: The thresholds for spotting anomalies.
    """

    incremental: IncrementalSettings
    kpi_anomalies: AnomalySettings


@lru_cache
def load_config() -> PipelineConfig:
    """
    Read config/pipeline_config.yaml. The file is read once and then remembered.

    Returns:
        The settings from the file.
    """
    with CONFIG_FILE.open(encoding="utf-8") as config_stream:
        data = yaml.safe_load(config_stream)
    return PipelineConfig(
        incremental=IncrementalSettings(**data["incremental"]),
        kpi_anomalies=AnomalySettings(**data["kpi_anomalies"]),
    )
