from homeassistant.helpers.entity import EntityCategory

from .NeomowBaseSensor import NeomowBaseSensor
from ..coordinator import NeomowCoordinator


class NeomowConnectionStateSensor(NeomowBaseSensor):
    """Diagnostic sensor for MQTT connection state."""

    def __init__(self, coordinator: NeomowCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._attr_name = f"Neomow {coordinator.device_id} Connection State"
        self._attr_unique_id = f"neomow_{coordinator.device_id}_connection_state"
        self._attr_object_id = f"neomow_{coordinator.device_id}_connection_state"
        self._attr_icon = "mdi:connection"
        self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> str | None:
        """Return the coordinator connection state."""
        return self.coordinator.data.get("connection_state")

    @property
    def available(self) -> bool:
        """Always expose the connection state sensor."""
        return True

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        """Expose a few troubleshooting details alongside connection state."""
        return {
            "last_error": self.coordinator.data.get("last_error"),
            "last_disconnect_reason": self.coordinator.data.get("last_disconnect_reason"),
            "last_message_type": self.coordinator.data.get("last_message_type"),
        }
