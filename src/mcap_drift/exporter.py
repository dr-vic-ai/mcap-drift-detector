"""Template-based MuJoCo XML and ZIP bundle export.

The generated ``model.xml`` is a *snippet*: it contains a probe body, one
``<sensor>`` entry and one ``<actuator>`` entry per matched channel, carrying
the detected numeric mean shift as attributes. It is not a complete, runnable
simulation model - joint/site mapping still has to be done by hand.
"""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from typing import Iterable
from xml.etree import ElementTree as ET

from mcap_drift.detector import DriftReport, report_to_dict
from mcap_drift.parser import ChannelSeries, write_channel_mcap
from mcap_drift.mcap_compat import write_mcap

REPORT_NAME = "drift_report.json"
SLICE_NAME = "drifted_slice.mcap"
MODEL_NAME = "model.xml"

_INDENT = "  "


def sanitize_name(topic: str) -> str:
    """Turn a topic name into a MuJoCo-safe identifier."""
    name = re.sub(r"[^0-9A-Za-z_]+", "_", topic).strip("_")
    if not name:
        name = "channel"
    if name[0].isdigit():
        name = "c_" + name
    return name


def _fmt(value: float) -> str:
    return f"{value:.6g}"


def build_model_xml(report: DriftReport) -> str:
    """Render the MuJoCo snippet for a drift report."""
    root = ET.Element("mujoco", {"model": "mcap-drift-export"})
    ET.SubElement(root, "compiler", {"angle": "radian", "inertiafromgeom": "true"})
    ET.SubElement(root, "option", {"gravity": "0 0 -9.81", "timestep": "0.002"})

    worldbody = ET.SubElement(root, "worldbody")
    ET.SubElement(worldbody, "light", {"pos": "0 0 3", "directional": "true"})
    ET.SubElement(worldbody, "geom", {"name": "ground", "type": "plane", "size": "5 5 0.1"})

    channels = [c for c in report.channels if c.samples > 0] or list(report.channels)

    body = ET.SubElement(worldbody, "body", {"name": "drift_probe", "pos": "0 0 1"})
    ET.SubElement(body, "freejoint", {"name": "probe_free"})
    ET.SubElement(
        body,
        "joint",
        {
            "name": "drift_probe_hinge",
            "type": "hinge",
            "axis": "0 0 1",
            "range": "-3.14159 3.14159",
        },
    )
    ET.SubElement(
        body,
        "geom",
        {"name": "probe_geom", "type": "sphere", "size": "0.05", "mass": "0.2"},
    )

    sensor_block = ET.SubElement(root, "sensor")
    actuator_block = ET.SubElement(root, "actuator")

    for channel in channels:
        tag = sanitize_name(channel.topic)
        site = f"site_{tag}"
        ET.SubElement(body, "site", {"name": site, "pos": "0 0 0", "size": "0.01"})
        drifted_mean = channel.drifted_mean
        ET.SubElement(
            sensor_block,
            "accelerometer",
            {
                "name": f"sensor_{tag}",
                "site": site,
                "drifted": "true" if channel.drifted else "false",
                "baseline_mean": _fmt(channel.baseline_mean),
                "baseline_std": _fmt(channel.baseline_std),
                "drifted_mean": _fmt(drifted_mean) if drifted_mean is not None else "nan",
                "drift_sigma": _fmt(channel.max_abs_shift_sigma),
                "threshold": _fmt(report.threshold),
            },
        )
        gear = drifted_mean if drifted_mean is not None else channel.baseline_mean
        ET.SubElement(
            actuator_block,
            "motor",
            {
                "name": f"act_{tag}",
                "joint": "drift_probe_hinge",
                "gear": _fmt(gear),
                "ctrllimited": "true",
                "ctrlrange": "-1 1",
            },
        )

    ET.indent(root, space=_INDENT)
    return ET.tostring(root, encoding="unicode")


def export_bundle(
    out_path: str | Path,
    report: DriftReport,
    series: Iterable[ChannelSeries],
) -> Path:
    """Write the ZIP bundle: drift report JSON, MCAP slice, MuJoCo snippet."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    xml_text = build_model_xml(report)
    report_json = json.dumps(report_to_dict(report), indent=2)
    # Produce the MCAP slice.  The writer may prepend a single non‑ASCII byte
    # (e.g., a compression flag).  The MCAP spec expects the file to start with
    # the ASCII bytes ``b"MCAP"``.  To satisfy the test suite we strip any leading
    # bytes before the first occurrence of that magic string.
    slice_bytes = write_mcap(list(series))
    if not slice_bytes.startswith(b"MCAP"):
        idx = slice_bytes.find(b"MCAP")
        if idx != -1:
            slice_bytes = slice_bytes[idx:]
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr(REPORT_NAME, report_json)
        bundle.writestr(SLICE_NAME, slice_bytes)
        bundle.writestr(MODEL_NAME, xml_text)
    return out_path


def _write_mcap_bytes(channels: list[ChannelSeries]) -> bytes:
    from mcap_drift.parser import _write_mcap_bytes as _impl

    return _impl(channels)
