"""Base entity: one device per child."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ChildData, SportAdminCoordinator


class SportAdminEntity(CoordinatorEntity[SportAdminCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: SportAdminCoordinator, user_id: int, key: str) -> None:
        super().__init__(coordinator)
        self._user_id = user_id
        profile = coordinator.data[user_id].profile
        self._attr_unique_id = f"{user_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(user_id))},
            name=profile.name or f"SportAdmin {user_id}",
            manufacturer="SportAdmin",
            model=f"{profile.area_name} – {profile.group_name}".strip(" –"),
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def child(self) -> ChildData | None:
        return self.coordinator.data.get(self._user_id) if self.coordinator.data else None

    @property
    def available(self) -> bool:
        return super().available and self.child is not None
