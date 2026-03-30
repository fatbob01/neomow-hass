from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest


homeassistant = pytest.importorskip("homeassistant")

from neomow.coordinator import NeomowCoordinator


def test_has_fresh_status_uses_recent_timestamp() -> None:
    coordinator = object.__new__(NeomowCoordinator)
    coordinator.update_interval = timedelta(seconds=10)
    coordinator.data = {
        "connection_state": "connected",
        "last_status_at": datetime.now(timezone.utc).isoformat(),
        "last_message_at": None,
    }

    assert coordinator.has_fresh_status is True


def test_has_fresh_status_requires_connected_state() -> None:
    coordinator = object.__new__(NeomowCoordinator)
    coordinator.update_interval = timedelta(seconds=10)
    coordinator.data = {
        "connection_state": "disconnected",
        "last_status_at": datetime.now(timezone.utc).isoformat(),
        "last_message_at": None,
    }

    assert coordinator.has_fresh_status is False


def test_get_storage_data_excludes_runtime_fields() -> None:
    coordinator = object.__new__(NeomowCoordinator)
    coordinator.data = {
        "token": "abc123",
        "connection_state": "connected",
        "last_error": "boom",
        "message_counts": {"STATUS": 2},
    }

    stored = coordinator._get_storage_data()

    assert stored == {
        "token": "abc123",
        "message_counts": {"STATUS": 2},
    }
