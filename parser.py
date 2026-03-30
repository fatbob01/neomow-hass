"""Helpers for decoding and normalizing Neomow MQTT payloads."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from datetime import datetime, timezone
import json
from typing import Any

from .const import MAX_SAMPLE_PREVIEW_CHARS, REDACTED_KEYS


def utcnow_iso() -> str:
    """Return the current UTC timestamp as an ISO formatted string."""
    return datetime.now(timezone.utc).isoformat()


def parse_mqtt_message(raw_payload: bytes) -> dict[str, Any]:
    """Decode a raw MQTT payload into normalized state updates."""
    payload_text = raw_payload.decode("utf-8", errors="replace")
    payload = json.loads(payload_text)
    if not isinstance(payload, dict):
        raise ValueError("Expected top-level MQTT payload to be an object")

    received_at = utcnow_iso()
    msg_type = str(payload.get("msgType") or "UNKNOWN")
    data = payload.get("data")

    state_patch: dict[str, Any] = {
        "last_message_at": received_at,
        "last_message_type": msg_type,
    }

    if msg_type == "HEARTBEAT":
        heartbeat = data if isinstance(data, Mapping) else {}
        token = heartbeat.get("token")
        if token is not None:
            state_patch["token"] = token
        state_patch["last_heartbeat_at"] = received_at

    elif msg_type == "STATUS":
        status = {}
        if isinstance(data, Mapping):
            candidate = data.get("STATUS")
            if isinstance(candidate, Mapping):
                status = normalize_mapping(candidate)

        state_patch.update(status)
        state_patch["timestamp"] = received_at
        state_patch["last_status_at"] = received_at
        state_patch.setdefault("deviceRegionTask", {"regionName": "None"})

    elif msg_type == "NOTICE_ALARM":
        alarm_details = data if isinstance(data, Sequence) and not isinstance(data, (str, bytes, bytearray)) else []
        state_patch["alarm"] = {
            "active": bool(alarm_details),
            "details": deepcopy(list(alarm_details)),
        }
        state_patch["last_alarm_at"] = received_at

    elif msg_type == "DEVICE_MAP_V2":
        state_patch["mapData"] = build_large_payload_metadata(msg_type, data, payload_text, received_at)

    elif msg_type == "ALL_PATH_LIST_V2":
        state_patch["pathList"] = build_large_payload_metadata(msg_type, data, payload_text, received_at)

    return {
        "msg_type": msg_type,
        "received_at": received_at,
        "state_patch": state_patch,
        "sample": build_payload_sample(msg_type, payload, payload_text, received_at),
    }


def normalize_mapping(data: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize a nested mapping into Home Assistant friendly scalars."""
    normalized: dict[str, Any] = {}
    for key, value in data.items():
        normalized[key] = normalize_value(value)
    return normalized


def normalize_value(value: Any) -> Any:
    """Normalize known scalar types."""
    if isinstance(value, Mapping):
        return normalize_mapping(value)

    if isinstance(value, list):
        return [normalize_value(item) for item in value]

    if isinstance(value, tuple):
        return [normalize_value(item) for item in value]

    if isinstance(value, str):
        stripped = value.strip()
        if stripped == "":
            return value
        if stripped.lower() == "true":
            return True
        if stripped.lower() == "false":
            return False
        try:
            if "." in stripped:
                return float(stripped)
            return int(stripped)
        except ValueError:
            return value

    return value


def build_payload_sample(
    msg_type: str,
    payload: Mapping[str, Any],
    payload_text: str,
    received_at: str,
) -> dict[str, Any]:
    """Build a bounded, redacted sample for diagnostics export."""
    redacted_payload = redact_data(payload)
    return {
        "msg_type": msg_type,
        "received_at": received_at,
        "payload_size": len(payload_text.encode("utf-8")),
        "payload_preview": truncate_text(
            json.dumps(redacted_payload, ensure_ascii=True, sort_keys=True),
            MAX_SAMPLE_PREVIEW_CHARS,
        ),
        "summary": summarize_payload(payload.get("data")),
    }


def build_large_payload_metadata(
    msg_type: str,
    payload_data: Any,
    payload_text: str,
    received_at: str,
) -> dict[str, Any]:
    """Persist summary information for large map/path payloads."""
    summary = summarize_payload(payload_data)
    xy_bounds = extract_xy_bounds(payload_data)
    metadata = {
        "msg_type": msg_type,
        "updated_at": received_at,
        "payload_size": len(payload_text.encode("utf-8")),
        "summary": summary,
    }
    if xy_bounds is not None:
        metadata["xy_bounds"] = xy_bounds
    return metadata


def summarize_payload(payload_data: Any) -> dict[str, Any]:
    """Create a compact structural summary of a payload."""
    summary: dict[str, Any] = {
        "type": type(payload_data).__name__,
    }

    if isinstance(payload_data, Mapping):
        keys = list(payload_data.keys())
        summary["keys"] = [str(key) for key in keys[:20]]
        summary["key_count"] = len(keys)
    elif isinstance(payload_data, Sequence) and not isinstance(payload_data, (str, bytes, bytearray)):
        summary["item_count"] = len(payload_data)

    summary["shape"] = describe_shape(payload_data)
    return summary


def describe_shape(value: Any, depth: int = 0) -> Any:
    """Describe the nested shape of a payload without storing the whole thing."""
    if depth >= 2:
        return type(value).__name__

    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key in list(value.keys())[:10]:
            result[str(key)] = describe_shape(value[key], depth + 1)
        return result

    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        result = [describe_shape(item, depth + 1) for item in list(value)[:3]]
        if len(value) > 3:
            result.append("...")
        return result

    return type(value).__name__


def extract_xy_bounds(value: Any) -> dict[str, Any] | None:
    """Best-effort extraction of x/y bounds from unknown payloads."""
    points: list[tuple[float, float]] = []
    _collect_xy_points(value, points)
    if not points:
        return None

    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return {
        "point_count": len(points),
        "x": {"min": min(xs), "max": max(xs)},
        "y": {"min": min(ys), "max": max(ys)},
    }


def _collect_xy_points(value: Any, points: list[tuple[float, float]]) -> None:
    if isinstance(value, Mapping):
        x = value.get("x")
        y = value.get("y")
        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            points.append((float(x), float(y)))
        for nested in value.values():
            _collect_xy_points(nested, points)
        return

    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for nested in value:
            _collect_xy_points(nested, points)


def redact_data(value: Any) -> Any:
    """Redact sensitive values from nested payloads."""
    if isinstance(value, Mapping):
        redacted: dict[str, Any] = {}
        for key, nested in value.items():
            if str(key) in REDACTED_KEYS:
                redacted[str(key)] = "***REDACTED***"
            else:
                redacted[str(key)] = redact_data(nested)
        return redacted

    if isinstance(value, list):
        return [redact_data(item) for item in value]

    if isinstance(value, tuple):
        return [redact_data(item) for item in value]

    return value


def truncate_text(value: str, limit: int) -> str:
    """Bound a string to a maximum size."""
    if len(value) <= limit:
        return value
    return f"{value[:limit]}...<truncated>"
