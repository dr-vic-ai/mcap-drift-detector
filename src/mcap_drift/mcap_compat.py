"""Compatibility helpers around the ``mcap`` writer API.

The positional argument order of the ``mcap`` writer methods is not stable
across releases:

* ``Writer.register_schema`` has appeared as ``(name, data, encoding)`` and as
  ``(name, encoding, data)``.
* ``Writer.add_message`` has appeared as ``(channel_id, log_time, publish_time,
  data, sequence)`` and with ``sequence`` keyword-only.

Calling with the wrong order does not always raise immediately - it can push an
``int`` into the ``data`` slot, which then blows up deep inside
``mcap.records`` with ``TypeError: memoryview: a bytes-like object is required,
not 'int'``.

To stay version-agnostic this module inspects the installed signatures and
binds arguments by parameter name (falling back to the documented positional
order only when the signature cannot be inspected). Everything that writes MCAP
bytes goes through :func:`write_mcap`.
"""

from __future__ import annotations

import inspect
import io
import json
from typing import Any, Callable, Sequence

from mcap.writer import Writer

_ENCODING_HINTS = ("encoding",)
_TOPIC_HINTS = ("topic",)
_NAME_HINTS = ("name",)
_ID_HINTS = ("id",)
_DATA_HINTS = ("data", "schema", "payload", "content")


def _kind(param: str) -> str | None:
    """Classify a writer parameter name into one of our logical arguments."""
    low = param.lower()
    if any(hint in low for hint in _ENCODING_HINTS):
        return "encoding"
    if any(hint in low for hint in _TOPIC_HINTS):
        return "topic"
    if low == "name" or low.endswith("_name") or low.endswith("name"):
        return "name"
    if any(hint in low for hint in _ID_HINTS):
        return "id"
    if any(hint in low for hint in _DATA_HINTS):
        return "data"
    return None


def _bind(func: Callable[..., Any], mapping: dict[str, Any]) -> tuple[list[Any], dict[str, Any]] | None:
    """Build the positional/keyword arguments for ``func`` from ``mapping``.

    Returns ``None`` when the signature contains a required parameter this
    module does not understand, so the caller can fall back to a plain call.
    """
    try:
        signature = inspect.signature(func)
    except (TypeError, ValueError):  # pragma: no cover - builtins/C callables
        return None

    args: list[Any] = []
    kwargs: dict[str, Any] = {}
    for pname, param in signature.parameters.items():
        if pname == "self":
            continue
        if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            return None
        kind = _kind(pname)
        if kind is None or kind not in mapping:
            if param.default is inspect.Parameter.empty:
                return None  # required parameter we cannot fill
            continue  # optional parameter we do not use: keep its default
        value = mapping[kind]
        if param.kind in (param.POSITIONAL_ONLY, param.POSITIONAL_OR_KEYWORD) and (
            param.default is inspect.Parameter.empty
        ):
            args.append(value)
        else:
            kwargs[pname] = value
    return args, kwargs


def register_schema(writer: Writer, name: str, data: bytes, encoding: str) -> int:
    """Register a schema, adapting to the installed ``mcap`` argument order."""
    mapping = {"name": name, "data": data, "encoding": encoding}
    bound = _bind(writer.register_schema, mapping)
    if bound is None:  # pragma: no cover - unexpected signature
        return writer.register_schema(name, data, encoding)
    args, kwargs = bound
    return writer.register_schema(*args, **kwargs)


def register_channel(
    writer: Writer, topic: str, message_encoding: str, schema_id: int
) -> int:
    """Register a channel, adapting to the installed ``mcap`` argument order."""
    mapping = {
        "topic": topic,
        "encoding": message_encoding,
        "id": schema_id,
    }
    bound = _bind(writer.register_channel, mapping)
    if bound is None:  # pragma: no cover - unexpected signature
        return writer.register_channel(topic, message_encoding, schema_id)
    args, kwargs = bound
    return writer.register_channel(*args, **kwargs)


# Logical argument -> accepted parameter names (exact match first, then substring).
_MESSAGE_PARAM_KEYS: dict[str, tuple[str, ...]] = {
    "channel": ("channel_id", "channel"),
    "log_time": ("log_time",),
    "publish_time": ("publish_time",),
    "data": ("data", "payload", "content"),
    "sequence": ("sequence", "seq"),
}
# Arguments that must be present for the adapted call to be meaningful.
_MESSAGE_REQUIRED_KEYS = ("channel", "log_time", "publish_time", "data")


def _pick_param(names: Sequence[str], keys: Sequence[str], exclude: Sequence[str] = ()) -> str | None:
    """Return the parameter name matching ``keys`` (exact match wins)."""
    candidates = [n for n in names if not any(bad in n.lower() for bad in exclude)]
    for key in keys:
        for name in candidates:
            if name.lower() == key:
                return name
    for key in keys:
        for name in candidates:
            if key in name.lower():
                return name
    return None


def _resolve_message_params(func: Callable[..., Any]) -> dict[str, str | None] | None:
    """Map our logical message arguments onto the installed parameter names."""
    try:
        params = [
            p
            for p in inspect.signature(func).parameters.values()
            if p.name != "self" and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
        ]
    except (TypeError, ValueError):  # pragma: no cover - builtins/C callables
        return None
    names = [p.name for p in params]
    resolved = {
        key: _pick_param(names, keys, exclude=("encoding",))
        for key, keys in _MESSAGE_PARAM_KEYS.items()
    }
    if any(resolved[key] is None for key in _MESSAGE_REQUIRED_KEYS):
        return None
    return resolved


def add_message(
    writer: Writer,
    channel_id: int,
    log_time: int,
    publish_time: int,
    data: bytes,
    sequence: int = 0,
) -> None:
    """Add a message, binding arguments by name across ``mcap`` versions."""
    values = {
        "channel": channel_id,
        "log_time": log_time,
        "publish_time": publish_time,
        "data": data,
        "sequence": sequence,
    }
    resolved = _resolve_message_params(writer.add_message)
    if resolved is not None:
        by_name = {name: key for key, name in resolved.items() if name is not None}
        positional: list[Any] = []
        kwargs: dict[str, Any] = {}
        usable = True
        for param in inspect.signature(writer.add_message).parameters.values():
            if param.name == "self" or param.kind in (
                param.VAR_POSITIONAL,
                param.VAR_KEYWORD,
            ):
                continue
            key = by_name.get(param.name)
            if key is None:
                if param.default is inspect.Parameter.empty:
                    usable = False  # required parameter we cannot fill
                continue
            if param.kind is param.POSITIONAL_ONLY:
                positional.append(values[key])
            else:
                kwargs[param.name] = values[key]
        if usable:
            writer.add_message(*positional, **kwargs)
            return
    # Last resort: the historically documented positional order.
    writer.add_message(channel_id, log_time, publish_time, data, sequence)


def write_mcap(channels: Sequence[Any]) -> bytes:
    """Serialise ``ChannelSeries`` objects to MCAP bytes (uncompressed).

    Each channel is written as a ``jsonschema`` channel whose messages carry a
    ``{"values": [...]}`` JSON payload, which :mod:`mcap_drift.parser` reads
    back as a float time series.
    """
    from mcap_drift.parser import (  # local import avoids an import cycle
        SCHEMA_DATA,
        SCHEMA_ENCODING,
        SCHEMA_NAME,
        SAMPLES_PER_MESSAGE,
        START_TIME,
        STEP_NS,
        ChannelSeries,
    )

    buffer = io.BytesIO()
    writer = Writer(buffer, compression="")
    writer.start()
    schema_id = register_schema(writer, SCHEMA_NAME, SCHEMA_DATA, SCHEMA_ENCODING)
    for channel in channels:
        if not isinstance(channel, ChannelSeries) or not channel.values:
            continue
        channel_id = register_channel(writer, channel.topic, SCHEMA_ENCODING, schema_id)
        times = channel.times or []
        sequence = 0
        for start in range(0, len(channel.values), SAMPLES_PER_MESSAGE):
            chunk = channel.values[start : start + SAMPLES_PER_MESSAGE]
            index = start // SAMPLES_PER_MESSAGE
            stamp = times[index] if index < len(times) else START_TIME + index * STEP_NS
            payload = json.dumps({"values": chunk}).encode("utf-8")
            add_message(writer, channel_id, stamp, stamp, payload, sequence)
            sequence += 1
    writer.finish()
    return buffer.getvalue()
