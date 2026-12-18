"""Sensors per child: next activity and unanswered callings."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SportAdminConfigEntry
from .entity import SportAdminEntity

# Upcoming activities listed on the next-activity sensor, for dashboards that
# merge them with other calendars. Kept short so the recorder stores them.
UPCOMING_LIMIT = 10


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SportAdminConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = []
    for uid in coordinator.data:
        entities += [NextActivitySensor(coordinator, uid), UnansweredCallingsSensor(coordinator, uid)]
    async_add_entities(entities)


class NextActivitySensor(SportAdminEntity, SensorEntity):
    _attr_translation_key = "next_activity"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator, user_id: int) -> None:
        super().__init__(coordinator, user_id, "next_activity")

    @property
    def _next(self):
        upcoming = self.child.upcoming if self.child else []
        return upcoming[0] if upcoming else None

    @property
    def native_value(self):
        return self._next.start if self._next else None

    @property
    def extra_state_attributes(self):
        a = self._next
        if a is None:
            return None
        return {
            "name": a.name,
            "type": a.activity_type,
            "end": a.end,
            "gather_at": a.gather_at,
            "location": a.location,
            "opponent": a.opponent or None,
            "has_calling": a.has_calling,
            "calling_status": a.calling_status if a.has_calling else None,
            "answer_by": a.last_confirmation,
            "activity_id": a.activity_id,
            "upcoming": [
                {
                    "activity_id": u.activity_id,
                    "name": u.name or u.activity_type,
                    "type": u.activity_type,
                    "start": u.start.isoformat() if u.start else None,
                    "end": u.end.isoformat() if u.end else None,
                    "location": u.location or None,
                    "calling_status": u.calling_status if u.has_calling else None,
                }
                for u in self.child.upcoming[:UPCOMING_LIMIT]
            ],
        }


class UnansweredCallingsSensor(SportAdminEntity, SensorEntity):
    _attr_translation_key = "unanswered_callings"

    def __init__(self, coordinator, user_id: int) -> None:
        super().__init__(coordinator, user_id, "unanswered_callings")

    @property
    def native_value(self) -> int | None:
        return len(self.child.unanswered) if self.child else None

    @property
    def extra_state_attributes(self):
        if not self.child:
            return None
        return {
            "activities": [
                {
                    "activity_id": a.activity_id,
                    "name": a.name or a.activity_type,
                    "start": a.start.isoformat() if a.start else None,
                    "answer_by": a.last_confirmation.isoformat() if a.last_confirmation else None,
                }
                for a in self.child.unanswered
            ]
        }
