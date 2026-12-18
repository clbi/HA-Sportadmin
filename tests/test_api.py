"""Tests for the gRPC-web framing and message parsing."""

from datetime import datetime, timezone

from custom_components.sportadmin import api, schema


def test_frame_roundtrip() -> None:
    msg = schema.message("SendOtacRequest")(email="a@b.se", purpose=0)
    framed = api.encode_frame(msg.SerializeToString())
    trailer = b"grpc-status:0\r\ngrpc-message:\r\n"
    raw = framed + b"\x80" + len(trailer).to_bytes(4, "big") + trailer
    payload, trailers = api.decode_frames(raw)
    assert schema.message("SendOtacRequest").FromString(payload).email == "a@b.se"
    assert trailers["grpc-status"] == "0"


def test_activity_parsing() -> None:
    msg = schema.message("Activity")(activityId=15171634, areaId=172, groupId=1540156, hasCalling=True)
    msg.activityType = 1
    msg.callingStatus = 10
    msg.name.value = "Träning"
    msg.userId.value = 5932283
    msg.callingId.value = 138493262
    msg.attending.value = 14
    getattr(msg, "from").FromDatetime(datetime(2026, 12, 18, 17, tzinfo=timezone.utc))
    msg.to.FromDatetime(datetime(2026, 12, 18, 18, 30, tzinfo=timezone.utc))

    activity = api._activity(schema.message("Activity").FromString(msg.SerializeToString()))
    assert activity.activity_type == "Training"
    assert activity.calling_status == "New"
    assert activity.unanswered
    assert activity.name == "Träning"
    assert activity.start == datetime(2026, 12, 18, 17, tzinfo=timezone.utc)
    assert activity.location == ""  # unset wrapper
    assert activity.legacy_activity_id is None


def test_perm_str(profile) -> None:
    assert profile.perm_str == "172_5932283_1540156_13960_True"
