from __future__ import annotations

import json

from neomow.parser import parse_mqtt_message, redact_data


def test_parse_status_message_normalizes_scalars() -> None:
    payload = {
        "msgType": "STATUS",
        "data": {
            "STATUS": {
                "workStatus": "2",
                "rainSensorStatus": "1",
                "deviceRegionTask": {
                    "taskProgress": "54.5",
                    "regionName": "Front lawn",
                },
            }
        },
    }

    parsed = parse_mqtt_message(json.dumps(payload).encode())

    assert parsed["msg_type"] == "STATUS"
    assert parsed["state_patch"]["workStatus"] == 2
    assert parsed["state_patch"]["rainSensorStatus"] == 1
    assert parsed["state_patch"]["deviceRegionTask"]["taskProgress"] == 54.5
    assert parsed["state_patch"]["deviceRegionTask"]["regionName"] == "Front lawn"
    assert parsed["state_patch"]["last_status_at"] == parsed["received_at"]


def test_parse_heartbeat_keeps_token_out_of_sample() -> None:
    payload = {
        "msgType": "HEARTBEAT",
        "data": {
            "token": "super-secret",
        },
    }

    parsed = parse_mqtt_message(json.dumps(payload).encode())

    assert parsed["state_patch"]["token"] == "super-secret"
    assert "***REDACTED***" in parsed["sample"]["payload_preview"]
    assert "super-secret" not in parsed["sample"]["payload_preview"]


def test_parse_map_message_builds_payload_metadata() -> None:
    payload = {
        "msgType": "DEVICE_MAP_V2",
        "data": {
            "points": [
                {"x": 0, "y": 1},
                {"x": 10, "y": 5},
            ]
        },
    }

    parsed = parse_mqtt_message(json.dumps(payload).encode())
    map_data = parsed["state_patch"]["mapData"]

    assert map_data["msg_type"] == "DEVICE_MAP_V2"
    assert map_data["xy_bounds"] == {
        "point_count": 2,
        "x": {"min": 0.0, "max": 10.0},
        "y": {"min": 1.0, "max": 5.0},
    }


def test_redact_data_redacts_nested_tokens() -> None:
    value = {
        "token": "root-token",
        "data": {"token": "nested-token"},
    }

    assert redact_data(value) == {
        "token": "***REDACTED***",
        "data": {"token": "***REDACTED***"},
    }
