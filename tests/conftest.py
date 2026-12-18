"""Fixtures for SportAdmin tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from custom_components.sportadmin.api import Activity, Profile


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def profile() -> Profile:
    return Profile(
        profile_id=1,
        user_id=5932283,
        first_name="Kim",
        last_name="Test",
        area_id=172,
        area_name="Klubben",
        group_id=1540156,
        group_name="P14",
        team_id=13960,
        is_selected=True,
    )


def make_activity(days: int, calling_status: str = "Accepted", **kw) -> Activity:
    start = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=days)
    data = dict(
        activity_id=1000 + days,
        legacy_activity_id=2000 + days,
        area_id=172,
        group_id=1540156,
        user_id=5932283,
        name="",
        activity_type="Training",
        start=start,
        end=start + timedelta(hours=1, minutes=30),
        gather_at=start - timedelta(minutes=30),
        location="Hallen",
        description="",
        is_cancelled=False,
        opponent="",
        has_calling=True,
        calling_id=3000 + days,
        legacy_user_calling_id=0,
        calling_status=calling_status,
        calling_comment="",
        last_confirmation=start - timedelta(hours=1),
        attending=10,
    )
    data.update(kw)
    return Activity(**data)
