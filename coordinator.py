"""Coordinator for the Neomow integration."""
from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import logging
from typing import Any

import paho.mqtt.client as mqtt

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    BETA_MQTT_BROKER,
    BETA_MQTT_PASSWORD,
    BETA_MQTT_USERNAME,
    CONF_USE_BETA,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    FRESHNESS_MULTIPLIER,
    MAX_RECONNECT_ATTEMPTS,
    MIN_MESSAGE_FRESHNESS_SECONDS,
    MQTT_BROKER,
    MQTT_DETAILS_TOPIC,
    MQTT_HEARTBEAT_TOPIC,
    MQTT_PASSWORD,
    MQTT_PORT,
    MQTT_USERNAME,
    RECONNECT_DELAY,
    STORAGE_VERSION,
)
from .parser import parse_mqtt_message

_LOGGER = logging.getLogger(__name__)

PERSISTED_KEYS = {
    "token",
    "timestamp",
    "last_message_at",
    "last_message_type",
    "last_status_at",
    "last_heartbeat_at",
    "last_alarm_at",
    "electricity",
    "voltage",
    "batteryTemp",
    "robotX",
    "robotY",
    "wifiSignal",
    "deviceRegionTask",
    "workingMode",
    "workStatus",
    "rainSensorStatus",
    "onlineStatus",
    "latitude",
    "longitude",
    "leftDriveMotorTemp",
    "rightDriveMotorTemp",
    "knifeDiscMotorTemp",
    "knifeDiscMotorSpeed",
    "liftMotorTemp",
    "chargeCurrent",
    "alarm",
    "mapData",
    "pathList",
    "payload_samples",
    "message_counts",
}


def _default_state() -> dict[str, Any]:
    return {
        "token": None,
        "timestamp": None,
        "last_message_at": None,
        "last_message_type": None,
        "last_status_at": None,
        "last_heartbeat_at": None,
        "last_alarm_at": None,
        "electricity": None,
        "voltage": None,
        "batteryTemp": None,
        "robotX": None,
        "robotY": None,
        "wifiSignal": None,
        "workingMode": None,
        "workStatus": None,
        "onlineStatus": None,
        "rainSensorStatus": None,
        "latitude": None,
        "longitude": None,
        "leftDriveMotorTemp": None,
        "rightDriveMotorTemp": None,
        "knifeDiscMotorTemp": None,
        "knifeDiscMotorSpeed": None,
        "liftMotorTemp": None,
        "chargeCurrent": None,
        "deviceRegionTask": {"regionName": "None"},
        "alarm": {"active": False, "details": []},
        "mapData": None,
        "pathList": None,
        "payload_samples": {},
        "message_counts": {},
        "connection_state": "disconnected",
        "last_disconnect_reason": None,
        "last_error": None,
    }


class NeomowCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Neomow coordinator."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        scan_interval = entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=scan_interval),
        )

        self._entry = entry
        self._device_id = entry.data["device_id"]
        self._store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{self._device_id}")
        self._mqtt_client: mqtt.Client | None = None
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._reconnect_task: asyncio.Task[None] | None = None
        self._stopped = False
        self._reconnect_attempts = 0
        self.data = _default_state()

    async def async_initialize(self) -> None:
        """Load persisted data and start the MQTT transport."""
        await self.async_load_data()
        self.async_set_updated_data(deepcopy(self.data))
        await self._async_start_mqtt()

    async def async_load_data(self) -> None:
        """Load persisted data."""
        stored = await self._store.async_load()
        if not stored:
            return

        for key in PERSISTED_KEYS:
            if key in stored:
                self.data[key] = stored[key]

        _LOGGER.debug("Loaded persisted data for %s", self._device_id)

    async def _async_start_mqtt(self) -> None:
        """Create and connect the MQTT client."""
        if self._stopped:
            return

        self._set_runtime_state(connection_state="connecting", last_error=None)

        try:
            await self.hass.async_add_executor_job(self._setup_mqtt)
        except Exception as err:
            _LOGGER.error("Failed to setup MQTT client for %s: %s", self._device_id, err)
            self._set_runtime_state(
                connection_state="connect_failed",
                last_error=str(err),
            )
            self._schedule_reconnect()

    def _setup_mqtt(self) -> None:
        """Set up and connect the MQTT client from the executor."""
        use_beta = self._entry.data.get(CONF_USE_BETA, False)
        broker = BETA_MQTT_BROKER if use_beta else MQTT_BROKER
        username = BETA_MQTT_USERNAME if use_beta else MQTT_USERNAME
        password = BETA_MQTT_PASSWORD if use_beta else MQTT_PASSWORD

        callback_api = getattr(mqtt, "CallbackAPIVersion", None)
        if callback_api is None:
            client = mqtt.Client()
        else:
            client = mqtt.Client(callback_api_version=callback_api.VERSION1)

        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.username_pw_set(username, password)

        try:
            self._mqtt_client = client
            _LOGGER.info("Connecting Neomow %s to MQTT broker %s:%d", self._device_id, broker, MQTT_PORT)
            client.connect(broker, MQTT_PORT)
            client.loop_start()
        except Exception:
            self._mqtt_client = None
            raise

    @callback
    def _async_create_task(self, coro) -> None:
        """Schedule a coroutine on the Home Assistant event loop."""
        self.hass.async_create_task(coro)

    def _on_connect(self, client, userdata, flags, rc) -> None:
        """Handle MQTT connection in the paho thread."""
        self.hass.loop.call_soon_threadsafe(
            self._async_create_task,
            self._async_handle_connect(rc),
        )

    async def _async_handle_connect(self, rc: int) -> None:
        """Handle a completed MQTT connection on the HA loop."""
        if self._stopped:
            return

        if rc != 0:
            error_msg = {
                1: "incorrect protocol version",
                2: "invalid client identifier",
                3: "server unavailable",
                4: "bad username or password",
                5: "not authorized",
            }.get(rc, f"connection failed with code {rc}")
            _LOGGER.error("Failed to connect to Neomow MQTT broker: %s", error_msg)
            self._set_runtime_state(connection_state="connect_failed", last_error=error_msg)
            self._schedule_reconnect()
            return

        self._reconnect_attempts = 0
        if self._reconnect_task is not None:
            self._reconnect_task.cancel()
            self._reconnect_task = None

        await self.hass.async_add_executor_job(self._subscribe_topics)
        self._set_runtime_state(
            connection_state="connected",
            last_disconnect_reason=None,
            last_error=None,
        )
        self._start_heartbeat()
        _LOGGER.info("Connected to Neomow MQTT broker for %s", self._device_id)

    def _subscribe_topics(self) -> None:
        """Subscribe to the Neomow MQTT topics."""
        if self._mqtt_client is None:
            return

        self._mqtt_client.subscribe(MQTT_HEARTBEAT_TOPIC.format(device_id=self._device_id))
        self._mqtt_client.subscribe(MQTT_DETAILS_TOPIC.format(device_id=self._device_id))

    def _on_message(self, client, userdata, msg) -> None:
        """Handle raw MQTT messages in the paho thread."""
        self.hass.loop.call_soon_threadsafe(
            self._async_create_task,
            self._async_handle_message(msg.payload),
        )

    async def _async_handle_message(self, raw_payload: bytes) -> None:
        """Decode and persist a single MQTT message."""
        try:
            parsed = parse_mqtt_message(raw_payload)
        except ValueError as err:
            _LOGGER.error("Invalid MQTT payload for %s: %s", self._device_id, err)
            return
        except Exception as err:
            _LOGGER.error("Failed to decode MQTT payload for %s: %s", self._device_id, err)
            return

        msg_type = parsed["msg_type"]
        state_patch = parsed["state_patch"]
        sample = parsed["sample"]

        payload_samples = deepcopy(self.data.get("payload_samples", {}))
        payload_samples[msg_type] = sample

        message_counts = deepcopy(self.data.get("message_counts", {}))
        message_counts[msg_type] = int(message_counts.get(msg_type, 0)) + 1

        state_patch["payload_samples"] = payload_samples
        state_patch["message_counts"] = message_counts
        state_patch["last_error"] = None

        self._apply_state_patch(state_patch)

    def _on_disconnect(self, client, userdata, rc) -> None:
        """Handle MQTT disconnection in the paho thread."""
        self.hass.loop.call_soon_threadsafe(
            self._async_create_task,
            self._async_handle_disconnect(rc),
        )

    async def _async_handle_disconnect(self, rc: int) -> None:
        """Handle a disconnect on the HA loop."""
        if self._stopped:
            return

        self._cancel_heartbeat()

        if rc == 0:
            _LOGGER.info("Disconnected from Neomow MQTT broker for %s", self._device_id)
            self._set_runtime_state(connection_state="disconnected")
            return

        reason = f"unexpected disconnect (code: {rc})"
        _LOGGER.warning("Neomow MQTT disconnected for %s: %s", self._device_id, reason)
        self._set_runtime_state(
            connection_state="disconnected",
            last_disconnect_reason=reason,
        )
        self._schedule_reconnect()

    def _schedule_reconnect(self) -> None:
        """Schedule a reconnect attempt on the HA loop."""
        if self._stopped:
            return

        if self._reconnect_attempts >= MAX_RECONNECT_ATTEMPTS:
            self._set_runtime_state(last_error="maximum reconnection attempts reached")
            _LOGGER.error("Maximum reconnection attempts reached for %s", self._device_id)
            return

        if self._reconnect_task is not None:
            self._reconnect_task.cancel()

        self._reconnect_attempts += 1
        delay = RECONNECT_DELAY * self._reconnect_attempts

        async def _reconnect() -> None:
            _LOGGER.info(
                "Reconnecting Neomow %s in %d seconds (%d/%d)",
                self._device_id,
                delay,
                self._reconnect_attempts,
                MAX_RECONNECT_ATTEMPTS,
            )
            try:
                await asyncio.sleep(delay)
            except asyncio.CancelledError:
                return
            await self._async_restart_mqtt()

        self._reconnect_task = self.hass.async_create_task(_reconnect())

    async def _async_restart_mqtt(self) -> None:
        """Restart the MQTT transport."""
        await self.hass.async_add_executor_job(self._disconnect_client)
        await self._async_start_mqtt()

    def _start_heartbeat(self) -> None:
        """Start or restart the periodic heartbeat."""
        self._cancel_heartbeat()

        async def _send_heartbeat() -> None:
            while not self._stopped:
                token = self.data.get("token")
                if token and self._mqtt_client is not None:
                    payload = {
                        "ts": int(datetime.now(timezone.utc).timestamp() * 1000),
                        "msgType": "HEARTBEAT",
                        "data": {
                            "push": 523,
                            "token": token,
                        },
                    }
                    await self.hass.async_add_executor_job(self._publish_heartbeat, payload)
                await asyncio.sleep(self.update_interval.total_seconds())

        self._heartbeat_task = self.hass.async_create_task(_send_heartbeat())

    def _publish_heartbeat(self, payload: dict[str, Any]) -> None:
        """Publish a heartbeat using the MQTT client."""
        if self._mqtt_client is None:
            return

        self._mqtt_client.publish(
            MQTT_HEARTBEAT_TOPIC.format(device_id=self._device_id),
            payload=json.dumps(payload),
        )

    def _cancel_heartbeat(self) -> None:
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            self._heartbeat_task = None

    def _disconnect_client(self) -> None:
        """Disconnect and stop the current MQTT client."""
        if self._mqtt_client is None:
            return

        try:
            self._mqtt_client.loop_stop()
            self._mqtt_client.disconnect()
        finally:
            self._mqtt_client = None

    def _schedule_save(self) -> None:
        """Debounce persisted state writes."""
        self._store.async_delay_save(self._get_storage_data, 1)

    def _get_storage_data(self) -> dict[str, Any]:
        """Return the persisted subset of coordinator data."""
        return {
            key: deepcopy(value)
            for key, value in self.data.items()
            if key in PERSISTED_KEYS
        }

    def _set_runtime_state(self, **kwargs: Any) -> None:
        """Apply transient runtime state updates and notify listeners."""
        self._apply_state_patch(kwargs, persist=False)

    def _apply_state_patch(self, patch: dict[str, Any], persist: bool = True) -> None:
        """Apply a state patch and notify coordinator listeners."""
        self.data.update(patch)
        self.async_set_updated_data(deepcopy(self.data))
        if persist:
            self._schedule_save()

    @property
    def has_fresh_message(self) -> bool:
        """Return True when the integration is connected and still receiving messages."""
        if self.data.get("connection_state") != "connected":
            return False
        return self._is_recent_timestamp(self.data.get("last_message_at"))

    @property
    def has_fresh_status(self) -> bool:
        """Return True when the integration has a recent STATUS payload."""
        if self.data.get("connection_state") != "connected":
            return False
        return self._is_recent_timestamp(self.data.get("last_status_at"))

    def _is_recent_timestamp(self, value: Any) -> bool:
        if not isinstance(value, str):
            return False
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return False

        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)

        freshness_window = max(
            MIN_MESSAGE_FRESHNESS_SECONDS,
            int(self.update_interval.total_seconds() * FRESHNESS_MULTIPLIER),
        )
        return datetime.now(timezone.utc) - parsed <= timedelta(seconds=freshness_window)

    async def _async_update_data(self) -> dict[str, Any]:
        """Return the cached data for coordinator consumers."""
        return self.data

    def get_diagnostics(self) -> dict[str, Any]:
        """Return a diagnostics-friendly snapshot of the coordinator state."""
        return deepcopy(self.data)

    @property
    def device_id(self) -> str:
        """Return the configured Neomow device identifier."""
        return self._device_id

    async def async_shutdown(self) -> None:
        """Shutdown the coordinator."""
        self._stopped = True
        self._cancel_heartbeat()

        if self._reconnect_task is not None:
            self._reconnect_task.cancel()
            self._reconnect_task = None

        await self.hass.async_add_executor_job(self._disconnect_client)
        self._set_runtime_state(connection_state="disconnected")
