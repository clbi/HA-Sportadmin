"""Fetches profiles and activities from SportAdmin."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import Activity, Profile, SportAdminAuthError, SportAdminClient, SportAdminError
from .const import DAYS_AHEAD, DAYS_BACK, DOMAIN, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)


@dataclass
class ChildData:
    """Everything shown for one child."""

    profile: Profile
    activities: list[Activity] = field(default_factory=list)

    @property
    def upcoming(self) -> list[Activity]:
        now = dt_util.utcnow()
        return sorted(
            (a for a in self.activities if a.end and a.end > now and not a.is_cancelled),
            key=lambda a: a.start,
        )

    @property
    def unanswered(self) -> list[Activity]:
        return [a for a in self.upcoming if a.unanswered]


type SportAdminConfigEntry = ConfigEntry["SportAdminCoordinator"]


class SportAdminCoordinator(DataUpdateCoordinator[dict[int, ChildData]]):
    """One coordinator per SportAdmin account, keyed by the child's user id."""

    config_entry: SportAdminConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: SportAdminConfigEntry, client: SportAdminClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client

    async def _async_update_data(self) -> dict[int, ChildData]:
        now = dt_util.utcnow()
        try:
            profiles = await self.client.get_profiles()
            schedule = await self.client.get_activities(
                now - timedelta(days=DAYS_BACK), now + timedelta(days=DAYS_AHEAD)
            )
            # The home view carries the calling identifiers for upcoming activities.
            _, home = await self.client.get_home()
        except SportAdminAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SportAdminError as err:
            raise UpdateFailed(str(err)) from err

        merged: dict[tuple[int, int | None], Activity] = {}
        for activity in [*schedule, *home]:
            merged[(activity.activity_id, activity.user_id)] = activity

        children = {p.user_id: ChildData(profile=p) for p in profiles}
        for activity in merged.values():
            for child in children.values():
                if activity.user_id == child.profile.user_id or (
                    activity.user_id is None and activity.group_id == child.profile.group_id
                ):
                    child.activities.append(activity)
        for child in children.values():
            child.activities.sort(key=lambda a: a.start or now)
        return children
