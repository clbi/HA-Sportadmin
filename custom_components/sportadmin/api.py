"""Client for SportAdmin's member API (gRPC-web) and login (OpenID Connect)."""

from __future__ import annotations

import struct
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable
from urllib.parse import unquote

import aiohttp
from google.protobuf import json_format
from google.protobuf.message import Message

from . import schema

AUTHORITY = "https://identity.sportadmin.se"
APP_API = "https://appweb.sportadmin.se"
MEMBER_API = "https://memberappweb.sportadmin.se"

# The app's own login (password / one-time code) uses the native client.
# Sa.App.Mobile is the browser client and may not use grant_type=password.
CLIENT_ID = "Sa.App.Maui"
RESOURCE = "Sa.App.API"
SCOPE = f"profile offline_access email {RESOURCE}"

TIMEOUT = aiohttp.ClientTimeout(total=30)


class SportAdminError(Exception):
    """Any error talking to SportAdmin."""


class SportAdminAuthError(SportAdminError):
    """Login rejected or tokens no longer valid; the user must log in again."""


class SportAdminRpcError(SportAdminError):
    """A gRPC call returned a non-zero grpc-status."""

    def __init__(self, method: str, status: str, message: str) -> None:
        super().__init__(f"{method}: grpc-status {status} {message}")
        self.status = status


@dataclass
class Tokens:
    access_token: str
    refresh_token: str
    expires_at: float

    @classmethod
    def from_response(cls, data: dict[str, Any]) -> "Tokens":
        return cls(
            access_token=data["access_token"],
            refresh_token=data["refresh_token"],
            expires_at=time.time() + int(data.get("expires_in", 3600)),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.expires_at,
        }


@dataclass
class Profile:
    """One member profile (a child) the parent can see."""

    profile_id: int
    user_id: int  # legacyUserId; this is the userId used in activities and headers
    first_name: str
    last_name: str
    area_id: int
    area_name: str
    group_id: int
    group_name: str
    team_id: int | None
    is_selected: bool

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def perm_str(self) -> str:
        """The app's memberPermStr, used in the sa_msp header."""
        selected = "True" if self.is_selected else "False"
        team = "" if self.team_id is None else str(self.team_id)
        return f"{self.area_id}_{self.user_id}_{self.group_id}_{team}_{selected}"


@dataclass
class Activity:
    activity_id: int
    legacy_activity_id: int | None
    area_id: int
    group_id: int
    user_id: int | None
    name: str
    activity_type: str
    start: datetime | None
    end: datetime | None
    gather_at: datetime | None
    location: str
    description: str
    is_cancelled: bool
    opponent: str
    has_calling: bool
    calling_id: int | None
    legacy_user_calling_id: int | None
    calling_status: str
    calling_comment: str
    last_confirmation: datetime | None
    attending: int | None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def unanswered(self) -> bool:
        return self.has_calling and self.calling_status in ("Unknown", "New")


def _wrapped(msg: Message, name: str):
    """Value of a google.protobuf wrapper field, or None when unset."""
    return getattr(msg, name).value if msg.HasField(name) else None


def _ts(msg: Message, name: str) -> datetime | None:
    if not msg.HasField(name):
        return None
    return getattr(msg, name).ToDatetime(tzinfo=timezone.utc)


def _activity(msg: Message) -> Activity:
    type_enum = msg.DESCRIPTOR.fields_by_name["activityType"].enum_type
    status_enum = msg.DESCRIPTOR.fields_by_name["callingStatus"].enum_type
    status = status_enum.values_by_number.get(msg.callingStatus)
    activity_type = type_enum.values_by_number.get(msg.activityType)
    return Activity(
        activity_id=msg.activityId,
        legacy_activity_id=_wrapped(msg, "legacyActivityId"),
        area_id=msg.areaId,
        group_id=msg.groupId,
        user_id=_wrapped(msg, "userId"),
        name=_wrapped(msg, "name") or "",
        activity_type=activity_type.name.removeprefix("ActivityTypeCategory_") if activity_type else "None",
        start=_ts(msg, "from"),
        end=_ts(msg, "to"),
        gather_at=_ts(msg, "gatherAt"),
        location=_wrapped(msg, "locationName") or "",
        description=_wrapped(msg, "description") or "",
        is_cancelled=msg.isCancelled,
        opponent=_wrapped(msg, "opponentTeam") or "",
        has_calling=msg.hasCalling,
        calling_id=_wrapped(msg, "callingId"),
        legacy_user_calling_id=_wrapped(msg, "legacyUserCallingId"),
        calling_status=status.name if status else str(msg.callingStatus),
        calling_comment=_wrapped(msg, "callingComment") or "",
        last_confirmation=_ts(msg, "lastConfirmationDate"),
        attending=_wrapped(msg, "attending"),
        raw=json_format.MessageToDict(msg, preserving_proto_field_name=True),
    )


def encode_frame(payload: bytes) -> bytes:
    """Wrap a protobuf message in a gRPC-web data frame."""
    return b"\x00" + struct.pack(">I", len(payload)) + payload


def decode_frames(raw: bytes) -> tuple[bytes | None, dict[str, str]]:
    """Split a gRPC-web response body into (message bytes, trailers)."""
    message: bytes | None = None
    trailers: dict[str, str] = {}
    pos = 0
    while pos + 5 <= len(raw):
        flag = raw[pos]
        length = struct.unpack(">I", raw[pos + 1 : pos + 5])[0]
        chunk = raw[pos + 5 : pos + 5 + length]
        pos += 5 + length
        if flag & 0x80:
            for line in chunk.decode(errors="replace").split("\r\n"):
                if ":" in line:
                    key, value = line.split(":", 1)
                    trailers[key.strip().lower()] = value.strip()
        elif message is None:
            message = chunk
    return message, trailers


class SportAdminClient:
    """Talks to SportAdmin on behalf of one parent account."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        tokens: Tokens | None = None,
        on_tokens: Callable[[Tokens], Awaitable[None] | None] | None = None,
    ) -> None:
        self._session = session
        self.tokens = tokens
        self._on_tokens = on_tokens
        self._profiles: list[Profile] = []

    # ------------------------------------------------------------------ login

    async def send_code(self, email: str) -> int | None:
        """Ask SportAdmin to email a one-time code. Returns the identity id."""
        req = schema.message("SendOtacRequest")(email=email, purpose=0)
        resp = await self._rpc(
            APP_API,
            "app.web.GrpcUserProfileService/SendOtac",
            req,
            "SendOtacResponse",
            authenticated=False,
        )
        if resp.toManyAttempts:
            raise SportAdminAuthError("too_many_attempts")
        if not resp.success:
            raise SportAdminAuthError("send_code_failed")
        return _wrapped(resp, "identityId")

    async def login(self, username: str, code: str) -> Tokens:
        """Exchange the emailed code for tokens. username is the identity id or email."""
        data = await self._token_request(
            {
                "grant_type": "password",
                "client_id": CLIENT_ID,
                "resource": RESOURCE,
                "scope": SCOPE,
                "username": username,
                "password": code,
                "otac": "1",
            }
        )
        await self._set_tokens(Tokens.from_response(data))
        return self.tokens

    async def _refresh(self) -> None:
        if self.tokens is None:
            raise SportAdminAuthError("not_logged_in")
        data = await self._token_request(
            {
                "grant_type": "refresh_token",
                "client_id": CLIENT_ID,
                "refresh_token": self.tokens.refresh_token,
            }
        )
        if "refresh_token" not in data:
            data["refresh_token"] = self.tokens.refresh_token
        await self._set_tokens(Tokens.from_response(data))

    async def _token_request(self, form: dict[str, str]) -> dict[str, Any]:
        try:
            async with self._session.post(
                f"{AUTHORITY}/connect/token",
                data=form,
                headers={"Accept": "application/json"},
                timeout=TIMEOUT,
            ) as resp:
                data = await resp.json(content_type=None)
                if resp.status in (400, 401):
                    raise SportAdminAuthError(data.get("error", "invalid_grant"))
                resp.raise_for_status()
                return data
        except aiohttp.ClientError as err:
            raise SportAdminError(f"token request failed: {err}") from err

    async def _set_tokens(self, tokens: Tokens) -> None:
        self.tokens = tokens
        if self._on_tokens is not None:
            result = self._on_tokens(tokens)
            if result is not None:
                await result

    async def _access_token(self) -> str:
        if self.tokens is None:
            raise SportAdminAuthError("not_logged_in")
        if time.time() > self.tokens.expires_at - 60:
            await self._refresh()
        return self.tokens.access_token

    # ------------------------------------------------------------------ data

    async def get_profiles(self) -> list[Profile]:
        resp = await self._rpc(
            MEMBER_API,
            "memberapp.web.GrpcMemberUserProfileService/GetUserProfiles",
            schema.message("GetUserProfilesRequest")(),
            "GetUserProfilesResponse",
            with_profiles=False,
        )
        self._profiles = [
            Profile(
                profile_id=p.Id,
                user_id=p.legacyUserId,
                first_name=p.firstName,
                last_name=p.lastName,
                area_id=p.areaId,
                area_name=p.areaName,
                group_id=p.groupId,
                group_name=p.groupDisplayName or p.groupName,
                team_id=_wrapped(p, "teamId"),
                is_selected=p.isSelected,
            )
            for p in resp.profiles
        ]
        return self._profiles

    async def get_activities(self, start: datetime, end: datetime) -> list[Activity]:
        req = schema.message("ScheduleActivitiesRequest")()
        req.startDate.FromDatetime(start)
        req.endDate.FromDatetime(end)
        resp = await self._rpc(
            MEMBER_API,
            "memberapp.web.GrpcMemberActivitiesService/GetMemberAppScheduleActivities",
            req,
            "ScheduleActivitiesResponse",
        )
        return [_activity(a) for a in resp.activities]

    async def get_home(self) -> tuple[int, list[Activity]]:
        """Unanswered callings count and upcoming activities with callings."""
        resp = await self._rpc(
            MEMBER_API,
            "memberapp.web.GrpcMemberHomeService/GetHomeInit",
            schema.message("Empty")(),
            "HomeInitResponse",
        )
        home = resp.memberHomeModel
        return home.unansweredCallings, [_activity(a) for a in home.activities]

    async def answer_calling(self, activity: Activity, accept: bool, comment: str = "") -> None:
        """Accept or decline a calling for one activity."""
        if not activity.has_calling or activity.calling_id is None:
            raise SportAdminError("activity has no calling")
        req = schema.message("UpdateCallingRequest")(
            userId=activity.user_id or 0,
            comment=comment,
            legacyUserCallingId=activity.legacy_user_calling_id or 0,
            callingId=activity.calling_id,
            callingStatus=schema.ENUMS["CallingStatusEnum"]["Accepted" if accept else "Declined"],
            legacyActivityId=activity.legacy_activity_id or 0,
            activityId=activity.activity_id,
            areaId=activity.area_id,
        )
        resp = await self._rpc(
            MEMBER_API,
            "memberapp.web.GrpcMemberActivitiesService/UpdateMemberUserCalling",
            req,
            "UpdateCallingResponse",
        )
        if resp.HasField("response") and not resp.response.success:
            raise SportAdminError(resp.response.message or "calling update rejected")

    # ------------------------------------------------------------------ transport

    async def _rpc(
        self,
        base: str,
        method: str,
        request: Message,
        response_type: str,
        *,
        authenticated: bool = True,
        with_profiles: bool = True,
        _retried: bool = False,
    ) -> Message:
        headers = {
            "Content-Type": "application/grpc-web+proto",
            "Accept": "application/grpc-web+proto",
            "X-Grpc-Web": "1",
            "x-correlationid": str(uuid.uuid4()),
        }
        if authenticated:
            headers["Authorization"] = f"Bearer {await self._access_token()}"
        if with_profiles and authenticated:
            if not self._profiles:
                await self.get_profiles()
            headers["sa_msp"] = "-".join(p.perm_str for p in self._profiles)

        try:
            async with self._session.post(
                f"{base}/{method}",
                data=encode_frame(request.SerializeToString()),
                headers=headers,
                timeout=TIMEOUT,
            ) as resp:
                if resp.status == 401 and authenticated:
                    if _retried:
                        raise SportAdminAuthError("unauthorized")
                    await self._refresh()
                    return await self._rpc(
                        base,
                        method,
                        request,
                        response_type,
                        authenticated=authenticated,
                        with_profiles=with_profiles,
                        _retried=True,
                    )
                resp.raise_for_status()
                raw = await resp.read()
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
        except aiohttp.ClientError as err:
            raise SportAdminError(f"{method} failed: {err}") from err

        payload, trailers = decode_frames(raw)
        status = trailers.get("grpc-status", resp_headers.get("grpc-status", "0"))
        if status != "0":
            text = unquote(trailers.get("grpc-message", resp_headers.get("grpc-message", "")))
            if status == "16":
                raise SportAdminAuthError(text or "unauthenticated")
            raise SportAdminRpcError(method, status, text)
        return schema.message(response_type).FromString(payload or b"")
