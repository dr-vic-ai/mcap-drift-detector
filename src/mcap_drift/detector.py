"""Rolling-window drift detection.

Method (v0.1, purely statistical):

1. For every matched channel, build the 1-D sample series.
2. Take the baseline window: the first ``baseline`` samples when ``--baseline``
   is given, otherwise the first ``window`` samples.
3. Compute the baseline mean and per-sample standard deviation.
4. Slide a ``window``-sized window over the series and compute its mean.
5. Express each window mean as a shift in baseline standard deviations:
   ``z = (window_mean - baseline_mean) / baseline_std``.
6. Flag the channel when ``max(|z|) > threshold``.

If ``window`` is larger than the series length there are no complete windows,
so nothing can be flagged (the baseline then covers the whole log).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

from mcap_drift.parser import ChannelSeries, ParsedLog

EPSILON = 1e-12


@dataclass
class ChannelReport:
    topic: str
    samples: int
    baseline_samples: int
    baseline_mean: float
    baseline_std: float
    windows_evaluated: int
    max_abs_shift_sigma: float
    max_shift: float
    drifted_mean: float | None
    drifted: bool
    first_drift_sample: int | None = None
    drift_fraction: float = 0.0

    def to_dict(self) -> dict:
        return {
            "topic": self.topic,
            "samples": self.samples,
            "baseline_samples": self.baseline_samples,
            "baseline_mean": self.baseline_mean,
            "baseline_std": self.baseline_std,
            "windows_evaluated": self.windows_evaluated,
            "max_abs_shift_sigma": self.max_abs_shift_sigma,
            "max_shift": self.max_shift,
            "drifted_mean": self.drifted_mean,
            "drifted": self.drifted,
            "first_drift_sample": self.first_drift_sample,
            "drift_fraction": self.drift_fraction,
        }


@dataclass
class DriftReport:
    log: str
    pattern: str | None
    window: int
    threshold: float
    baseline: int | None
    channels: list[ChannelReport] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def drifted_channels(self) -> list[str]:
        return [c.topic for c in self.channels if c.drifted]

    def to_dict(self) -> dict:
        return {
            "log": self.log,
            "pattern": self.pattern,
            "window": self.window,
            "threshold": self.threshold,
            "baseline": self.baseline,
            "drifted_channels": self.drifted_channels,
            "channels": [c.to_dict() for c in self.channels],
            "warnings": list(self.warnings),
        }


def rolling_mean(values: np.ndarray, window: int) -> np.ndarray:
    """Mean of every complete ``window``-sized window. Empty if window > len."""
    if window <= 0 or window > values.size:
        return np.empty(0, dtype=float)
    cumulative = np.concatenate(([0.0], np.cumsum(values)))
    return (cumulative[window:] - cumulative[:-window]) / float(window)


def rolling_std(values: np.ndarray, window: int) -> np.ndarray:
    """Population standard deviation of every complete window."""
    if window <= 0 or window > values.size:
        return np.empty(0, dtype=float)
    cumulative = np.concatenate(([0.0], np.cumsum(values)))
    cumulative_sq = np.concatenate(([0.0], np.cumsum(values * values)))
    mean = (cumulative[window:] - cumulative[:-window]) / float(window)
    mean_sq = (cumulative_sq[window:] - cumulative_sq[:-window]) / float(window)
    variance = np.maximum(mean_sq - mean * mean, 0.0)
    return np.sqrt(variance)


def analyze_channel(
    series: ChannelSeries,
    window: int,
    threshold: float,
    baseline: int | None = None,
) -> ChannelReport:
    values = np.asarray(series.values, dtype=float)
    if values.size == 0:
        raise ValueError(f"channel {series.topic!r} has no samples")
    baseline_size = window if baseline is None else int(baseline)
    baseline_size = max(1, min(baseline_size, values.size))
    baseline_window = values[:baseline_size]
    baseline_mean = float(np.mean(baseline_window))
    baseline_std = float(np.std(baseline_window))
    scale = max(baseline_std, EPSILON)

    means = rolling_mean(values, window)
    if means.size == 0:
        return ChannelReport(
            topic=series.topic,
            samples=int(values.size),
            baseline_samples=baseline_size,
            baseline_mean=baseline_mean,
            baseline_std=baseline_std,
            windows_evaluated=0,
            max_abs_shift_sigma=0.0,
            max_shift=0.0,
            drifted_mean=None,
            drifted=False,
        )

    shifts = means - baseline_mean
    sigma = np.abs(shifts) / scale
    worst = int(np.argmax(sigma))
    max_sigma = float(sigma[worst])
    drifted = bool(max_sigma > threshold)
    first_drift = None
    drift_fraction = 0.0
    if drifted:
        flagged = np.flatnonzero(sigma > threshold)
        first_drift = int(flagged[0])
        drift_fraction = float(flagged.size) / float(sigma.size)
    return ChannelReport(
        topic=series.topic,
        samples=int(values.size),
        baseline_samples=baseline_size,
        baseline_mean=baseline_mean,
        baseline_std=baseline_std,
        windows_evaluated=int(means.size),
        max_abs_shift_sigma=max_sigma,
        max_shift=float(shifts[worst]),
        drifted_mean=float(means[worst]) if drifted else None,
        drifted=drifted,
        first_drift_sample=first_drift,
        drift_fraction=drift_fraction,
    )


def detect_drift(
    parsed: ParsedLog,
    window: int,
    threshold: float,
    baseline: int | None = None,
) -> DriftReport:
    if window <= 0:
        raise ValueError("--window must be a positive integer")
    if threshold <= 0:
        raise ValueError("--threshold must be a positive number")
    report = DriftReport(
        log=parsed.path,
        pattern=parsed.pattern,
        window=int(window),
        threshold=float(threshold),
        baseline=int(baseline) if baseline is not None else None,
        warnings=list(parsed.warnings),
    )
    for topic in sorted(parsed.channels):
        report.channels.append(
            analyze_channel(parsed.channels[topic], window, threshold, baseline)
        )
    return report


def report_to_dict(report: DriftReport) -> dict:
    return report.to_dict()


def _unused(_: Sequence[float]) -> float:  # pragma: no cover
    return math.nan
