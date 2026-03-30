from .NeomowBaseBinarySensor import NeomowBaseBinarySensor
from ..coordinator import NeomowCoordinator

class NeomowMowingSensor(NeomowBaseBinarySensor):
    """Mowing status sensor for Neomow."""

    def __init__(self, coordinator: NeomowCoordinator) -> None:
        """Initialize the mowing sensor."""
        super().__init__(coordinator)
        self._attr_name = f"Neomow {coordinator.device_id} Mowing"
        self._attr_unique_id = f"neomow_{coordinator.device_id}_mowing"
        self._attr_device_class = "moving"

    @property
    def is_on(self) -> bool:
        """Return true if the mower is mowing."""
        if not self.coordinator.data:
            return False
        work_status = self.coordinator.data.get("workStatus")
        return work_status == 2
