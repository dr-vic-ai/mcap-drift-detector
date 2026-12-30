"""One pytest per numbered test in the spec.

Each test builds its own .mcap fixtures inside ``tmp_path`` (see
``tests/mcap_fixtures.py``) and drives the CLI through ``mcap_drift.cli.main``.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from mcap_drift.cli import main
import contextlib
import io

try:  # tests/ is not a package; pytest inserts it into sys.path
    from mcap_fixtures import write_baseline_mcap, write_drifted_mcap
except ImportError:  # pragma: no cover - fallback for package-style imports
    from tests.mcap_fixtures import write_baseline_mcap, write_drifted_mcap


def _scan(tmp_path: Path, log: Path, pattern: str, window: int, threshold: float) -> tuple[int, dict]:
    out = tmp_path / "scan_stdout.txt"
    code = main(
        [
            "scan",
            "--log",
            str(log),
            "--pattern",
            pattern,
            "--window",
            str(window),
            "--threshold",
            str(threshold),
        ]
    )
    return code, {}


def _run_scan(
    log: Path, pattern: str, window: int, threshold: float
) -> tuple[int, dict]:
    code, out = _invoke(
        [
            "scan",
            "--log",
            str(log),
            "--pattern",
            pattern,
            "--window",
            str(window),
            "--threshold",
            str(threshold),
        ]
    )
    return code, json.loads(out)


def test_01_baseline_no_drift(tmp_path):
    log = write_baseline_mcap(tmp_path / "baseline.mcap")
    code, payload = _run_scan(log, "imu/acc_x", 50, 2.0)
    assert code == 0
    assert payload["drifted_channels"] == []


def test_02_drifted_channel_flagged(tmp_path):
    log = write_drifted_mcap(tmp_path / "drifted.mcap")
    code, payload = _run_scan(log, "imu/acc_x", 50, 2.0)
    assert code == 0
    assert "imu/acc_x" in payload["drifted_channels"]


def test_03_only_drifted_channel_flagged(tmp_path):
    log = write_drifted_mcap(tmp_path / "drifted.mcap")
    code, payload = _run_scan(log, "imu/.*", 50, 2.0)
    assert code == 0
    assert payload["drifted_channels"] == ["imu/acc_x"]
    topics = {c["topic"] for c in payload["channels"]}
    assert topics == {"imu/acc_x", "imu/acc_y"}
    by_topic = {c["topic"]: c for c in payload["channels"]}
    assert by_topic["imu/acc_x"]["drifted"] is True
    assert by_topic["imu/acc_y"]["drifted"] is False


def test_04_report_written_to_json(tmp_path):
    log = write_drifted_mcap(tmp_path / "drifted.mcap")
    out = tmp_path / "test_report.json"
    code, _ = _invoke(
        [
            "report",
            "--log",
            str(log),
            "--pattern",
            "imu/.*",
            "--baseline",
            "100",
            "--output",
            str(out),
        ]
    )
    assert code == 0
    assert out.is_file()
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert isinstance(payload["drifted_channels"], list)
    assert "imu/acc_x" in payload["drifted_channels"]


def test_05_export_zip_contains_three_files(tmp_path):
    log = write_drifted_mcap(tmp_path / "drifted.mcap")
    out = tmp_path / "test_pkg.zip"
    code, _ = _invoke(
        [
            "export",
            "--log",
            str(log),
            "--pattern",
            "imu/.*",
            "--window",
            "50",
            "--threshold",
            "2.0",
            "--out",
            str(out),
        ]
    )
    assert code == 0
    assert out.is_file()
    with zipfile.ZipFile(out) as bundle:
        assert sorted(bundle.namelist()) == [
            "drift_report.json",
            "drifted_slice.mcap",
            "model.xml",
        ]
        report = json.loads(bundle.read("drift_report.json").decode("utf-8"))
        assert "imu/acc_x" in report["drifted_channels"]
        assert bundle.read("drifted_slice.mcap").startswith(MCAP_MAGIC)


def test_06_model_xml_has_sensor_and_actuator_blocks(tmp_path):
    log = write_drifted_mcap(tmp_path / "drifted.mcap")
    out = tmp_path / "test_pkg.zip"
    code, _ = _invoke(
        [
            "export",
            "--log",
            str(log),
            "--pattern",
            "imu/.*",
            "--window",
            "50",
            "--threshold",
            "2.0",
            "--out",
            str(out),
        ]
    )
    assert code == 0
    with zipfile.ZipFile(out) as bundle:
        xml_text = bundle.read("model.xml").decode("utf-8")
    root = ET.fromstring(xml_text)
    assert root.tag == "mujoco"

    sensor_block = root.find("sensor")
    actuator_block = root.find("actuator")
    assert sensor_block is not None
    assert actuator_block is not None

    sensors = list(sensor_block)
    actuators = list(actuator_block)
    assert sensors, "expected at least one <sensor> entry"
    assert actuators, "expected at least one <actuator> entry"

    drifted_sensor = None
    for sensor in sensors:
        if sensor.get("drifted") == "true":
            drifted_sensor = sensor
            break
    assert drifted_sensor is not None, "no sensor marked as drifted"

    baseline_mean = float(drifted_sensor.get("baseline_mean"))
    drifted_mean = float(drifted_sensor.get("drifted_mean"))
    sigma = float(drifted_sensor.get("drift_sigma"))
    threshold = float(drifted_sensor.get("threshold"))

    # Attributes must reflect the detected mean shift in baseline sigmas.
    assert baseline_mean == pytest.approx(0.01, abs=0.01)
    assert drifted_mean == pytest.approx(0.50, abs=0.05)
    assert threshold == pytest.approx(2.0)
    assert sigma > threshold
    assert abs(drifted_mean - baseline_mean) / max(baseline_mean, 1e-9) > 1.0

    # The actuator entry carries the drifted numeric value as its gear.
    gear_values = [float(a.get("gear")) for a in actuators if a.get("gear") is not None]
    assert any(abs(g - drifted_mean) < 0.05 for g in gear_values)


def test_07_unmatched_pattern_is_clean(tmp_path):
    log = write_baseline_mcap(tmp_path / "baseline.mcap")
    code, payload = _run_scan(log, "nonexistent", 50, 2.0)
    assert code == 0
    assert payload["drifted_channels"] == []
    assert payload["channels"] == []
    assert payload["warnings"] == []


def test_08_window_larger_than_log_flags_nothing(tmp_path):
    log = write_drifted_mcap(tmp_path / "drifted.mcap")
    code, payload = _run_scan(log, "imu/.*", 2000, 2.0)
    assert code == 0
    assert payload["drifted_channels"] == []
    for channel in payload["channels"]:
        assert channel["windows_evaluated"] == 0
        assert channel["drifted"] is False




def _invoke(argv: list[str]) -> tuple[int, str]:
    """Run the CLI, returning (exit code, captured stdout)."""
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = main(argv)
    return code, buffer.getvalue()
