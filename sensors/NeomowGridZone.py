from .NeomowBaseSensor import NeomowBaseSensor
from ..coordinator import NeomowCoordinator

class NeomowGridZone(NeomowBaseSensor):
    """Grid zone sensor for Neomow."""

    def __init__(self, coordinator: NeomowCoordinator) -> None:
        """Initialize the grid zone sensor."""
        super().__init__(coordinator)
        self._attr_name = f"Neomow {coordinator.device_id} Grid Zone"
        self._attr_unique_id = f"neomow_{coordinator.device_id}_grid_zone"
        self._attr_object_id = f"neomow_{coordinator.device_id}_grid_zone"
        self._attr_icon = "mdi:map"

    @property
    def native_value(self) -> str | None:
        """Return the grid zone."""
        if not self.coordinator.data:
            return None
        robot_x = self.coordinator.data.get("robotX")
        robot_y = self.coordinator.data.get("robotY")
        if robot_x is None or robot_y is None:
            return None
        return f"{int(robot_x / 10)},{int(robot_y / 10)}"
