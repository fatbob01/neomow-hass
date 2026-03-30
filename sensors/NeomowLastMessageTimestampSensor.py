from datetime import datetime

from homeassistant.helpers.entity import EntityCategory

from .NeomowBaseSensor import NeomowBaseSensor
from ..coordinator import NeomowCoordinator


class NeomowLastMessageTimestampSensor(NeomowBaseSensor):
    """Diagnostic sensor for the latest MQTT message timestamp."""

    def __init__(self, coordinator: NeomowCoordinator) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._attr_name = f"Neomow {coordinator.device_id} Last Message"
        self._attr_unique_id = f"neomow_{coordinator.device_id}_last_message"
        self._attr_object_id = f"neomow_{coordinator.device_id}_last_message"
        self._attr_device_class = "timestamp"
        self._attr_entity_category = EntityCategory.DIAGNOSTIC
        self._attr_entity_registry_enabled_default = False

    @property
    def native_value(self) -> datetime | None:
        """Return the last seen MQTT message timestamp."""
        value = self.coordinator.data.get("last_message_at")
        if not value:
            return None
        try:
            return datetime.fromisoformat(value)
        except (TypeError, ValueError):
            return None

    @property
    def available(self) -> bool:
        """Always expose the sensor state when the entity exists."""
        return True
