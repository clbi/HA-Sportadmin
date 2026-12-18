"""Protobuf messages used by the integration.

SportAdmin's app talks gRPC-web. Only the messages the integration needs are
declared here, with the field numbers from the app (see docs/API.md). Fields we
don't declare are kept as unknown fields and ignored. Wire format does not use
message names, so everything lives in one local package.
"""

from __future__ import annotations

from google.protobuf import (
    descriptor_pb2,
    descriptor_pool,
    message_factory,
    timestamp_pb2,
    wrappers_pb2,
)

_PACKAGE = "ha_sportadmin"

_T = descriptor_pb2.FieldDescriptorProto
_SCALARS = {
    "bool": _T.TYPE_BOOL,
    "int32": _T.TYPE_INT32,
    "int64": _T.TYPE_INT64,
    "string": _T.TYPE_STRING,
    "bytes": _T.TYPE_BYTES,
}
_WKT = {
    "Timestamp": ".google.protobuf.Timestamp",
    "StringValue": ".google.protobuf.StringValue",
    "Int32Value": ".google.protobuf.Int32Value",
    "BoolValue": ".google.protobuf.BoolValue",
}

ENUMS: dict[str, dict[str, int]] = {
    "OtacPurpose": {"OPU_Login": 0, "OPU_CreateAccount": 1, "OPU_TwoFactor": 2},
    "ActivityTypeCategory": {
        "ActivityTypeCategory_None": 0,
        "ActivityTypeCategory_Training": 1,
        "ActivityTypeCategory_Competition": 2,
        "ActivityTypeCategory_Other": 3,
        "ActivityTypeCategory_Meeting": 4,
        "ActivityTypeCategory_Multiday": 5,
    },
    "CallingStatusEnum": {"Unknown": 0, "Accepted": 1, "Declined": 2, "New": 10},
}

# name -> [(field name, number, type, repeated)]
MESSAGES: dict[str, list[tuple[str, int, str, bool]]] = {
    # identity.services
    "SendOtacRequest": [("email", 1, "string", False), ("purpose", 2, "OtacPurpose", False)],
    "SendOtacResponse": [
        ("success", 1, "bool", False),
        ("identityId", 2, "Int32Value", False),
        ("toManyAttempts", 3, "bool", False),
    ],
    # profiles
    "UserProfile": [
        ("Id", 1, "int32", False),
        ("identityId", 2, "int32", False),
        ("isPrimaryUser", 3, "bool", False),
        ("legacyUserId", 4, "int32", False),
        ("firstName", 5, "string", False),
        ("lastName", 6, "string", False),
        ("areaId", 7, "int32", False),
        ("areaName", 8, "string", False),
        ("isSelected", 13, "bool", False),
        ("groupId", 14, "int32", False),
        ("groupName", 15, "string", False),
        ("sportId", 17, "int32", False),
        ("teamId", 18, "Int32Value", False),
        ("periodName", 19, "string", False),
        ("isLeader", 26, "bool", False),
        ("groupDisplayName", 28, "string", False),
    ],
    "GetUserProfilesRequest": [
        ("deviceId", 1, "string", False),
        ("firebaseToken", 2, "string", False),
        ("deviceModel", 3, "string", False),
        ("clearCache", 4, "bool", False),
    ],
    "GetUserProfilesResponse": [
        ("success", 1, "bool", False),
        ("message", 2, "string", False),
        ("profiles", 3, "UserProfile", True),
        ("hasLeaderProfiles", 4, "bool", False),
    ],
    # kansli.activities
    "Activity": [
        ("areaId", 1, "int32", False),
        ("name", 2, "StringValue", False),
        ("activityId", 3, "int32", False),
        ("activityType", 4, "ActivityTypeCategory", False),
        ("from", 5, "Timestamp", False),
        ("to", 6, "Timestamp", False),
        ("locationName", 7, "StringValue", False),
        ("activityTypeId", 8, "int32", False),
        ("legacyActivityId", 9, "Int32Value", False),
        ("opponentTeam", 12, "StringValue", False),
        ("isCancelled", 13, "bool", False),
        ("groupId", 14, "int32", False),
        ("callingStatus", 15, "CallingStatusEnum", False),
        ("userId", 16, "Int32Value", False),
        ("hasCalling", 17, "bool", False),
        ("callingId", 18, "Int32Value", False),
        ("callingComment", 19, "StringValue", False),
        ("legacyUserCallingId", 20, "Int32Value", False),
        ("gatherAt", 22, "Timestamp", False),
        ("description", 23, "StringValue", False),
        ("lastConfirmationDate", 24, "Timestamp", False),
        ("maxAttedanceCount", 25, "Int32Value", False),
        ("attending", 26, "Int32Value", False),
        ("isLeader", 27, "bool", False),
        ("isHomeGame", 28, "bool", False),
    ],
    "ScheduleActivitiesRequest": [
        ("startDate", 1, "Timestamp", False),
        ("endDate", 2, "Timestamp", False),
    ],
    "ScheduleActivitiesResponse": [("activities", 1, "Activity", True)],
    # memberapp.web
    "MemberHome": [
        ("unansweredCallings", 2, "int32", False),
        ("activities", 5, "Activity", True),
    ],
    "HomeInitResponse": [("success", 1, "bool", False), ("memberHomeModel", 2, "MemberHome", False)],
    "UpdateCallingRequest": [
        ("userId", 1, "int32", False),
        ("comment", 2, "string", False),
        ("legacyUserCallingId", 3, "int32", False),
        ("callingId", 4, "int32", False),
        ("callingStatus", 5, "int32", False),
        ("legacyActivityId", 7, "int32", False),
        ("activityId", 8, "int32", False),
        ("areaId", 9, "int32", False),
        ("isLeader", 10, "bool", False),
        ("isCommentUpdate", 11, "bool", False),
    ],
    "GrpcResponse": [("success", 1, "bool", False), ("message", 2, "string", False)],
    "UpdateCallingResponse": [("response", 1, "GrpcResponse", False)],
    "Empty": [],
}


def _build_pool() -> descriptor_pool.DescriptorPool:
    pool = descriptor_pool.DescriptorPool()
    for mod in (timestamp_pb2, wrappers_pb2):
        wkt = descriptor_pb2.FileDescriptorProto()
        mod.DESCRIPTOR.CopyToProto(wkt)
        pool.Add(wkt)

    fd = descriptor_pb2.FileDescriptorProto(
        name="ha_sportadmin.proto",
        package=_PACKAGE,
        syntax="proto3",
        dependency=["google/protobuf/timestamp.proto", "google/protobuf/wrappers.proto"],
    )
    for enum_name, values in ENUMS.items():
        enum = fd.enum_type.add(name=enum_name)
        for value_name, number in values.items():
            enum.value.add(name=value_name, number=number)

    for msg_name, fields in MESSAGES.items():
        msg = fd.message_type.add(name=msg_name)
        for field_name, number, ftype, repeated in fields:
            field = msg.field.add(
                name=field_name,
                json_name=field_name,
                number=number,
                label=_T.LABEL_REPEATED if repeated else _T.LABEL_OPTIONAL,
            )
            if ftype in _SCALARS:
                field.type = _SCALARS[ftype]
            elif ftype in ENUMS:
                field.type = _T.TYPE_ENUM
                field.type_name = f".{_PACKAGE}.{ftype}"
            else:
                field.type = _T.TYPE_MESSAGE
                field.type_name = _WKT.get(ftype, f".{_PACKAGE}.{ftype}")
    pool.Add(fd)
    return pool


_POOL = _build_pool()


def message(name: str):
    """Return the generated message class for one of MESSAGES."""
    return message_factory.GetMessageClass(_POOL.FindMessageTypeByName(f"{_PACKAGE}.{name}"))
