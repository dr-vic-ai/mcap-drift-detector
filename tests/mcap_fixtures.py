"""Helpers that build the .mcap fixtures described by the spec at runtime.

The spec lists ``tests/fixtures/baseline.mcap`` and ``tests/fixtures/drifted.mcap``
as binary inputs. Binary fixtures are generated here instead of being committed,
so every test can create its own copy inside ``tmp_path``.

The MCAP writing itself is delegated to :func:`mcap_drift.parser.write_channel_mcap`
(so the fixtures and the tool always agree on the container format).

Fixture parameters
------------------
baseline.mcap
    ``imu/acc_x``: 1000 samples, mean 0.01, std 0.005 (stationary).
drifted.mcap
    ``imu/acc_x``: 1000 samples. The first 100 samples sit at mean 0.01 /
    std 0.005 and the remaining 900 at mean 0.50 / std 0.005, i.e. a sustained
    step drift. The overall mean is 0.495 (~0.50) and the per-segment std is
    0.005, matching the spec's fixture description. A globally constant channel
    would have no internal shift to detect, so the "mean 0.50" of the spec is
    realised as the drifted segment mean.
    ``imu/acc_y``: 1000 samples, mean 0.01, std 0.005 (no drift).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from mcap_drift.parser import ChannelSeries, write_channel_mcap

STEP_INDEX = 100
BASE_MEAN = 0.01
DRIFT_MEAN = 0.50
NOISE_STD = 0.005
TOTAL_SAMPLES = 1000


def _series(mean: float, std: float, count: int, seed: int) -> list[float]:
    """Deterministic Gaussian samples from a local, seeded numpy generator."""
    rng = np.random.default_rng(seed)
    return (mean + std * rng.standard_normal(count)).tolist()


def _write(path: Path, channels: dict[str, list[float]]) -> Path:
    series = [ChannelSeries(topic=topic, values=values) for topic, values in channels.items()]
    return write_channel_mcap(path, series)


def write_baseline_mcap(path: str | Path) -> Path:
    """baseline.mcap: stationary ``imu/acc_x`` (mean 0.01, std 0.005)."""
    values = _series(BASE_MEAN, NOISE_STD, TOTAL_SAMPLES, seed=7)
    return _write(Path(path), {"imu/acc_x": values})


def write_drifted_mcap(path: str | Path) -> Path:
    """drifted.mcap: ``imu/acc_x`` steps 0.01 -> 0.50, ``imu/acc_y`` stationary."""
    head = _series(BASE_MEAN, NOISE_STD, STEP_INDEX, seed=11)
    tail = _series(DRIFT_MEAN, NOISE_STD, TOTAL_SAMPLES - STEP_INDEX, seed=23)
    acc_y = _series(BASE_MEAN, NOISE_STD, TOTAL_SAMPLES, seed=31)
    return _write(Path(path), {"imu/acc_x": head + tail, "imu/acc_y": acc_y})
