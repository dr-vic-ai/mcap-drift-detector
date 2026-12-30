"""MCAP parsing helpers.

v0.1 reads float time-series channels out of an MCAP log:

* JSON-schema channels are decoded by collecting numeric leaves (preferring a
  ``values`` / ``data`` / ``samples`` array when present).
* Raw channels are decoded as little-endian float64 (or float32) arrays.

Anything else (ROS 1/2 CDR, protobuf, proprietary framing) is reported as a
warning instead of being guessed at.
"""

from __future__ import annotations

import io
import json
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from mcap.reader import make_reader
from mcap.writer import Writer

SCHEMA_NAME = "mcap_drift/float_series"
SCHEMA_ENCODING = "jsonschema"
# The mcap writer writes the schema payload straight into a bytearray, so the
# payload must already be encoded bytes (a ``str`` raises TypeError there).
SCHEMA_DATA = json.dumps(
    {
        "title": "FloatSeries",
        "type": "object",
        "properties": {"values": {"type": "array", "items": {"type": "number"}}},
    }
).encode("utf-8")

SAMPLES_PER_MESSAGE = 10
START_TIME = 1_700_000_000_000_000_000
STEP_NS = 10_000_000


class McapParseError(Exception):
    """Raised when an MCAP log cannot be read or contains no usable data."""


@dataclass
class ChannelSeries:
    """One decoded time-series channel."""

    topic: str
    values: list[float] = field(default_factory=list)
    times: list[int] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.values)


@dataclass
class ParsedLog:
    """Result of parsing an MCAP log."""

    path: str
    pattern: str | None = None
    channels: dict[str, ChannelSeries] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _numeric_leaves(payload: Any) -> list[float]:
    """Collect numeric leaves from a decoded JSON payload."""
    if isinstance(payload, bool):
        return []
    if isinstance(payload, (int, float)):
        return [float(payload)]
    if isinstance(payload, dict):
        for key in ("values", "data", "samples"):
            if key in payload:
                found = _numeric_leaves(payload[key])
                if found:
                    return found
        out: list[float] = []
        for value in payload.values():
            out.extend(_numeric_leaves(value))
        return out
    if isinstance(payload, (list, tuple)):
        out = []
        for item in payload:
            out.extend(_numeric_leaves(item))
        return out
    return []


def _decode_raw(data: bytes) -> list[float]:
    """Decode a raw payload as little-endian float64, falling back to float32."""
    if not data:
        return []
    if len(data) % 8 == 0:
        count = len(data) // 8
        return list(struct.unpack(f"<{count}d", data))
    if len(data) % 4 == 0:
        count = len(data) // 4
        return list(struct.unpack(f"<{count}f", data))
    return []


def _decode_message(message_encoding: str | None, data: bytes | None) -> list[float]:
    if data is None:
        return []
    encoding = (message_encoding or "").lower()
    if encoding in ("json", "jsonschema"):
        try:
            return _numeric_leaves(json.loads(data.decode("utf-8")))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            return []
    if encoding in ("raw", "", None):
        return _decode_raw(bytes(data))
    return []


def _available_compressions() -> list[str]:
    """Compression options the local environment can actually service."""
    options: list[str] = []
    try:
        import zstandard  # noqa: F401

        options.append("zstd")
    except ImportError:
        pass
    try:  # pragma: no cover - depends on optional extras
        import lz4.frame  # noqa: F401

        options.append("lz4")
    except ImportError:
        pass
    options.append("")  # uncompressed
    return options


def _write_mcap_bytes(channels: Sequence[ChannelSeries]) -> bytes:
    """Serialise channels to MCAP bytes, retrying across compression options."""
    last_error: Exception | None = None
    for compression in _available_compressions():
        buffer = io.BytesIO()
        try:
            writer = Writer(buffer, compression=compression)
            writer.start()
            schema_id = writer.register_schema(SCHEMA_NAME, SCHEMA_DATA, SCHEMA_ENCODING)
            for channel in channels:
                if not channel.values:
                    continue
                channel_id = writer.register_channel(channel.topic, "jsonschema", schema_id)
                times = channel.times or []
                sequence = 0
                for start in range(0, len(channel.values), SAMPLES_PER_MESSAGE):
                    chunk = channel.values[start : start + SAMPLES_PER_MESSAGE]
                    index = start // SAMPLES_PER_MESSAGE
                    stamp = times[index] if index < len(times) else START_TIME + index * STEP_NS
                    payload = json.dumps({"values": chunk}).encode("utf-8")
                    writer.add_message(channel_id, stamp, stamp, payload, sequence)
                    sequence += 1
            writer.finish()
            return buffer.getvalue()
        except Exception as exc:  # pragma: no cover - environment dependent
            last_error = exc
            continue
    raise McapParseError(f"unable to write an MCAP slice: {last_error}")


def parse_log(path: str | Path, pattern: str | None = None) -> ParsedLog:
    """Parse ``path`` and keep the channels whose topic matches ``pattern``."""
    log_path = Path(path)
    if not log_path.is_file():
        raise McapParseError(f"log file not found: {log_path}")

    regex: re.Pattern[str] | None = None
    if pattern:
        try:
            regex = re.compile(pattern)
        except re.error as exc:
            raise McapParseError(f"invalid --pattern {pattern!r}: {exc}") from exc

    parsed = ParsedLog(path=str(log_path), pattern=pattern)
    collected: dict[str, list[float]] = {}
    times: dict[str, list[int]] = {}
    skipped: dict[str, int] = {}

    try:
        with log_path.open("rb") as handle:
            reader = make_reader(handle)
            for _schema, channel, message in reader.iter_messages():
                topic = channel.topic
                if regex is not None and not regex.search(topic):
                    continue
                values = _decode_message(channel.message_encoding, message.data)
                if not values:
                    skipped[topic] = skipped.get(topic, 0) + 1
                    continue
                collected.setdefault(topic, []).extend(values)
                times.setdefault(topic, []).extend([message.log_time] * len(values))
    except McapParseError:
        raise
    except Exception as exc:
        raise McapParseError(f"failed to read {log_path}: {exc}") from exc

    for topic in sorted(skipped):
        parsed.warnings.append(
            f"{skipped[topic]} message(s) on {topic!r} had no decodable float samples"
        )

    for topic, values in collected.items():
        parsed.channels[topic] = ChannelSeries(
            topic=topic, values=values, times=times.get(topic, [])
        )
    return parsed


def write_channel_mcap(path: str | Path, channels: Iterable[ChannelSeries]) -> Path:
    """Write the given channels to a new MCAP file and return its path."""
    from mcap_drift.mcap_compat import write_mcap

    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(write_mcap(list(channels)))
    return out_path
