"""A calendar per child with the team's activities."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import Activity
from .coordinator import SportAdminConfigEntry
from .entity import SportAdminEntity

CALLING_TEXT = {"Accepted": "Kommer", "Declined": "Kommer inte", "New": "Ej svarat", "Unknown": "Ej svarat"}


def to_event(activity: Activity) -> CalendarEvent:
    title = activity.name or activity.activity_type
    if activity.opponent:
        title = f"{title} mot {activity.opponent}"
    if activity.is_cancelled:
        title = f"INSTÄLLT: {title}"
    lines = []
    if activity.gather_at:
        lines.append(f"Samling: {activity.gather_at.astimezone().strftime('%H:%M')}")
    if activity.has_calling:
        lines.append(f"Kallelse: {CALLING_TEXT.get(activity.calling_status, activity.calling_status)}")
    if activity.description:
        lines.append(activity.description)
    return CalendarEvent(
        start=activity.start,
        end=activity.end or activity.start,
        summary=title,
        location=activity.location or None,
        description="\n".join(lines) or None,
        uid=str(activity.activity_id),
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SportAdminConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(SportAdminCalendar(coordinator, uid) for uid in coordinator.data)


class SportAdminCalendar(SportAdminEntity, CalendarEntity):
    _attr_translation_key = "activities"

    def __init__(self, coordinator, user_id: int) -> None:
        super().__init__(coordinator, user_id, "calendar")

    @property
    def event(self) -> CalendarEvent | None:
        upcoming = self.child.upcoming if self.child else []
        return to_event(upcoming[0]) if upcoming else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        if not self.child:
            return []
        return [
            to_event(a)
            for a in self.child.activities
            if a.start and a.start < end_date and (a.end or a.start) > start_date
        ]
