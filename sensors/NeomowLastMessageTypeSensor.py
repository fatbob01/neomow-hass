from homeassistant.helpers.entity import EntityCategory

from .NeomowBaseSensor import NeomowBaseSensor
from ..coordinator import NeomowCoordinator


class NeomowLastMessageTypeSensor(NeomowBaseSensor):
    """Diagnostic sensor for the latest MQTT message type."""

    def __init__(self, coordinator: NeomowCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._attr_name = f"Neomow {coordinator.device_id} Last Message Type"
        self._attr_unique_id = f"neomow_{coordinator.device_id}_last_message_type"
        self._attr_object_id = f"neomow_{coordinator.device_id}_last_message_type"
        self._attr_icon = "mdi:message-text-clock"
        self._attr_entity_category = EntityCategory.DIAGNOSTIC
        self._attr_entity_registry_enabled_default = False

    @property
    def native_value(self) -> str | None:
        """Return the last seen MQTT message type."""
        return self.coordinator.data.get("last_message_type")

    @property
    def available(self) -> bool:
        """Always expose the sensor state when the entity exists."""
        return True
