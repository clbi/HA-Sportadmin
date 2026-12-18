#!/usr/bin/env python3
"""Utforska SportAdmins API från kommandoraden (steg 1 i planen).

SportAdmin-appen pratar gRPC-web (protobuf) mot appweb/memberappweb och loggar
in via OpenID Connect med en engångskod som mejlas. Det här skriptet:

  * läser protobuf-schemana direkt ur din lokala dekompilerade app
    (``sportadmin-apk/decompiled.js``), så att inga scheman behöver checkas in,
  * loggar in med e-post + mejlad kod och sparar tokens i ``tokens.json``
    (gitignorerad),
  * anropar valfri RPC och skriver ut svaret som JSON.

Kräver Python 3.10+ och ``pip install protobuf``.

Exempel::

    python tools/sportadmin_probe.py login din@epost.se          # skickar kod och frågar efter den
    python tools/sportadmin_probe.py send-code din@epost.se      # eller i två steg:
    python tools/sportadmin_probe.py login --code 123456
    python tools/sportadmin_probe.py probe
    python tools/sportadmin_probe.py call memberapp.web.GrpcMemberHomeService/GetHomeInit
    python tools/sportadmin_probe.py call memberapp.web.GrpcMemberActivitiesService/GetMemberAppScheduleActivities \
        '{"startDate": "2026-12-18T00:00:00Z", "endDate": "2027-01-31T00:00:00Z"}'
    python tools/sportadmin_probe.py methods memberapp.web
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from google.protobuf import (
    any_pb2,
    descriptor_pb2,
    descriptor_pool,
    duration_pb2,
    empty_pb2,
    json_format,
    message_factory,
    struct_pb2,
    timestamp_pb2,
    wrappers_pb2,
)

AUTHORITY = "https://identity.sportadmin.se"
HOSTS = {
    "app.web": "https://appweb.sportadmin.se",
    "memberapp.web": "https://memberappweb.sportadmin.se",
}
# Appens egna inloggning (lösenord/engångskod) använder den "native" klienten.
# Sa.App.Mobile är bara webbläsarklienten och får inte använda grant_type=password.
CLIENT_ID = "Sa.App.Maui"
RESOURCE = "Sa.App.API"
SCOPE = f"profile offline_access email {RESOURCE}"  # som appens scopeFor()

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BUNDLE = REPO_ROOT / "sportadmin-apk" / "decompiled.js"
TOKENS_FILE = REPO_ROOT / "tokens.json"

_WKT_MODULES = (timestamp_pb2, duration_pb2, empty_pb2, wrappers_pb2, struct_pb2, any_pb2)


# --------------------------------------------------------------------------
# Scheman ur appen
# --------------------------------------------------------------------------


def _extract_file_descriptors(bundle: Path) -> dict[str, descriptor_pb2.FileDescriptorProto]:
    """Hitta de base64-kodade FileDescriptorProto som protobuf-es bäddar in."""
    text = bundle.read_text(encoding="utf-8", errors="replace")
    files: dict[str, descriptor_pb2.FileDescriptorProto] = {}
    for literal in re.findall(r"'([A-Za-z0-9+/_-]{200,}={0,2})'", text):
        altchars = b"-_" if ("-" in literal or "_" in literal) else None
        try:
            raw = base64.b64decode(literal + "=" * (-len(literal) % 4), altchars=altchars)
        except ValueError:
            continue
        if not raw.startswith(b"\x0a") or b".proto" not in raw[:200]:
            continue
        fd = descriptor_pb2.FileDescriptorProto()
        try:
            fd.ParseFromString(raw)
        except Exception:  # noqa: BLE001 - skräp som råkar se ut som base64
            continue
        if fd.name and not fd.name.startswith("google/"):
            files[fd.name] = fd
    if not files:
        sys.exit(f"Hittade inga protobuf-scheman i {bundle}")
    return files


def _type_refs(fd: descriptor_pb2.FileDescriptorProto) -> set[str]:
    refs: set[str] = set()

    def walk(msgs):
        for m in msgs:
            refs.update(f.type_name for f in m.field if f.type_name)
            walk(m.nested_type)

    walk(fd.message_type)
    for svc in fd.service:
        for m in svc.method:
            refs.update((m.input_type, m.output_type))
    return refs


def build_pool(bundle: Path) -> descriptor_pool.DescriptorPool:
    """Bygg en DescriptorPool. protobuf-es tar bort import-listan, så den återskapas."""
    files = _extract_file_descriptors(bundle)

    owner: dict[str, str] = {}

    def index(prefix, msgs, fname):
        for m in msgs:
            fq = f"{prefix}.{m.name}"
            owner[fq] = fname
            index(fq, m.nested_type, fname)
            for e in m.enum_type:
                owner[f"{fq}.{e.name}"] = fname

    for name, fd in files.items():
        index(f".{fd.package}", fd.message_type, name)
        for e in fd.enum_type:
            owner[f".{fd.package}.{e.name}"] = name

    wkt_owner: dict[str, str] = {}
    for mod in _WKT_MODULES:
        for msg_name in mod.DESCRIPTOR.message_types_by_name:
            wkt_owner[f".google.protobuf.{msg_name}"] = mod.DESCRIPTOR.name
        for enum_name in mod.DESCRIPTOR.enum_types_by_name:
            wkt_owner[f".google.protobuf.{enum_name}"] = mod.DESCRIPTOR.name

    for name, fd in files.items():
        deps: set[str] = set()
        for ref in _type_refs(fd):
            dep = owner.get(ref) or wkt_owner.get(ref)
            if dep is None:
                # Typ som minifieringen tagit bort; lägg en tom stubbe i samma fil.
                pkg, _, short = ref.lstrip(".").rpartition(".")
                if pkg == fd.package:
                    stub = fd.enum_type.add(name=short)
                    stub.value.add(name=f"{short}_UNSPECIFIED", number=0)
                    owner[ref] = name
                continue
            if dep != name:
                deps.add(dep)
        del fd.dependency[:]
        fd.dependency.extend(sorted(deps))

    pool = descriptor_pool.DescriptorPool()
    for mod in _WKT_MODULES:
        wkt = descriptor_pb2.FileDescriptorProto()
        mod.DESCRIPTOR.CopyToProto(wkt)
        pool.Add(wkt)

    added: set[str] = set()

    def add(name: str) -> None:
        if name in added or name not in files:
            return
        added.add(name)
        for dep in files[name].dependency:
            add(dep)
        try:
            pool.Add(files[name])
        except TypeError as err:
            print(f"varning: kunde inte ladda {name}: {err}", file=sys.stderr)

    for name in files:
        add(name)
    return pool


# --------------------------------------------------------------------------
# Inloggning
# --------------------------------------------------------------------------


def _post_form(url: str, data: dict[str, str]) -> dict:
    req = urllib.request.Request(
        url,
        data=urllib.parse.urlencode(data).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as err:
        body = err.read().decode(errors="replace")
        sys.exit(f"{url} svarade {err.code}: {body}")


def _save_tokens(tok: dict) -> dict:
    tok["obtained_at"] = int(time.time())
    TOKENS_FILE.write_text(json.dumps(tok, indent=2))
    return tok


def load_tokens() -> dict:
    if not TOKENS_FILE.exists():
        sys.exit("Ingen tokens.json. Kör först: sportadmin_probe.py login <e-post>")
    tok = json.loads(TOKENS_FILE.read_text())
    if time.time() > tok["obtained_at"] + int(tok.get("expires_in", 0)) - 60:
        tok = _save_tokens(
            _post_form(
                f"{AUTHORITY}/connect/token",
                {
                    "grant_type": "refresh_token",
                    "client_id": CLIENT_ID,
                    "refresh_token": tok["refresh_token"],
                },
            )
        )
        print("(access-token förnyad)", file=sys.stderr)
    return tok


PENDING_FILE = REPO_ROOT / "pending-login.json"


def cmd_send_code(pool, args) -> None:
    """Steg 1: be SportAdmin mejla en engångskod."""
    send = grpc_call(
        pool,
        "app.web.GrpcUserProfileService/SendOtac",
        {"email": args.email, "purpose": "OPU_Login"},
        token=None,
    )
    print("SendOtac:", json.dumps(send, ensure_ascii=False))
    if not send.get("success"):
        sys.exit("SportAdmin skickade ingen kod (se svaret ovan).")
    PENDING_FILE.write_text(json.dumps({"email": args.email, "identityId": send.get("identityId")}))
    print("Koden är skickad. Kör sedan: sportadmin_probe.py login --code <kod>")


def cmd_login(pool, args) -> None:
    """Steg 2 (eller båda i ett): byt koden mot tokens."""
    if args.email:
        cmd_send_code(pool, args)
    if not PENDING_FILE.exists():
        sys.exit("Kör först: sportadmin_probe.py send-code <e-post>")
    pending = json.loads(PENDING_FILE.read_text())
    code = args.code or input("Ange koden från mejlet: ").strip()
    identity_id = pending.get("identityId")  # Int32Value blir ett vanligt tal i JSON
    tok = _post_form(
        f"{AUTHORITY}/connect/token",
        {
            "grant_type": "password",
            "client_id": CLIENT_ID,
            "resource": RESOURCE,
            "scope": SCOPE,
            "username": str(identity_id) if identity_id else pending["email"],
            "password": code,
            "otac": "1",
        },
    )
    _save_tokens(tok)
    PENDING_FILE.unlink()
    print(f"Inloggad. Tokens sparade i {TOKENS_FILE} (scope: {tok.get('scope')})")


# --------------------------------------------------------------------------
# gRPC-web
# --------------------------------------------------------------------------


def _method(pool, full: str):
    service_name, _, method_name = full.partition("/")
    try:
        return pool.FindServiceByName(service_name).methods_by_name[method_name]
    except KeyError:
        sys.exit(f"Okänd metod: {full}")


def grpc_call(pool, full: str, payload: dict | None, token: str | None, headers: dict | None = None):
    method = _method(pool, full)
    package = method.containing_service.file.package
    base = HOSTS.get(package)
    if base is None:
        sys.exit(f"Vet inte vilken värd paketet {package} ligger på")

    req_cls = message_factory.GetMessageClass(method.input_type)
    resp_cls = message_factory.GetMessageClass(method.output_type)
    req = json_format.ParseDict(payload or {}, req_cls(), ignore_unknown_fields=False)
    body = req.SerializeToString()

    hdrs = {
        "Content-Type": "application/grpc-web+proto",
        "Accept": "application/grpc-web+proto",
        "X-Grpc-Web": "1",
        "x-correlationid": str(uuid.uuid4()),
    }
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    hdrs.update(headers or {})

    url = f"{base}/{method.containing_service.full_name}/{method.name}"
    request = urllib.request.Request(
        url, data=b"\x00" + struct.pack(">I", len(body)) + body, headers=hdrs, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            raw = resp.read()
            resp_headers = dict(resp.headers)
    except urllib.error.HTTPError as err:
        sys.exit(f"{url} svarade HTTP {err.code}: {dict(err.headers)}\n{err.read()[:500]!r}")

    message, trailers = None, {}
    pos = 0
    while pos + 5 <= len(raw):
        flag, length = raw[pos], struct.unpack(">I", raw[pos + 1 : pos + 5])[0]
        chunk = raw[pos + 5 : pos + 5 + length]
        pos += 5 + length
        if flag & 0x80:
            for line in chunk.decode(errors="replace").split("\r\n"):
                if ":" in line:
                    k, v = line.split(":", 1)
                    trailers[k.strip().lower()] = v.strip()
        else:
            message = resp_cls.FromString(chunk)

    status = trailers.get("grpc-status") or resp_headers.get("grpc-status") or resp_headers.get("Grpc-Status")
    if status not in (None, "0"):
        msg = trailers.get("grpc-message") or resp_headers.get("grpc-message") or resp_headers.get("Grpc-Message")
        sys.exit(f"{full}: grpc-status {status} {urllib.parse.unquote(msg or '')}")
    if message is None:
        return {}
    return json_format.MessageToDict(message, preserving_proto_field_name=True)


def _headers_from_args(values: list[str]) -> dict[str, str]:
    out = {}
    for item in values or []:
        k, _, v = item.partition("=")
        out[k] = v
    return out


def cmd_call(pool, args) -> None:
    tok = load_tokens()
    payload = json.loads(args.json) if args.json else {}
    result = grpc_call(pool, args.method, payload, tok["access_token"], _headers_from_args(args.header))
    print(json.dumps(result, indent=2, ensure_ascii=False))


def cmd_methods(pool, args) -> None:
    for name in sorted(HOSTS):
        if args.package and name != args.package:
            continue
        for fd_name in _files_in_package(pool, name):
            fd = pool.FindFileByName(fd_name)
            for svc in fd.services_by_name.values():
                for m in svc.methods:
                    print(f"{svc.full_name}/{m.name}  ({m.input_type.full_name} -> {m.output_type.full_name})")


def _files_in_package(pool, package: str):
    # DescriptorPool saknar listning; schemanamnen följer appens filnamn.
    prefix = {"app.web": "App.Web.", "memberapp.web": "MemberApp.Web."}[package]
    for suffix in ("services.proto", "activitylist.proto", "groupwall.proto", "carpool.proto"):
        try:
            pool.FindFileByName(prefix + suffix)
            yield prefix + suffix
        except KeyError:
            pass


def member_profiles_header(profiles: list[dict], user_field: str = "legacyUserId") -> str:
    """Bygg sa_msp som appens memberPermStr: areaId_userId_groupId_teamId_True/False, joinat med '-'."""
    parts = []
    for p in profiles:
        selected = "True" if p.get("isSelected") else "False"
        parts.append(f"{p.get('areaId')}_{p.get(user_field)}_{p.get('groupId')}_{p.get('teamId') or ''}_{selected}")
    return "-".join(parts)


def cmd_probe(pool, args) -> None:
    """Kör de anrop integrationen troligen behöver och spara svaren lokalt."""
    tok = load_tokens()
    extra = _headers_from_args(args.header)
    profiles = grpc_call(
        pool, "memberapp.web.GrpcMemberUserProfileService/GetUserProfiles", {}, tok["access_token"], extra
    ).get("profiles", [])
    if "sa_msp" not in extra and profiles:
        extra["sa_msp"] = member_profiles_header(profiles, args.user_field)
        print(f"sa_msp = {extra['sa_msp']}")
    now = datetime.now(timezone.utc)
    calls = [
        ("memberapp.web.GrpcMemberHomeService/GetHomeInit", {}),
        (
            "memberapp.web.GrpcMemberActivitiesService/GetMemberAppScheduleActivities",
            {
                "startDate": now.strftime("%Y-%m-%dT00:00:00Z"),
                "endDate": (now + timedelta(days=30)).strftime("%Y-%m-%dT00:00:00Z"),
            },
        ),
        (
            "memberapp.web.GrpcMemberActivitiesService/GetMemberAppHomeActivities",
            {"getFutureActivities": True, "futurePageSize": 20, "loadCalling": True},
        ),
        ("memberapp.web.GrpcMemberCalendarService/ListMyCalendarSubscriptions", {}),
    ]
    out_dir = REPO_ROOT / "probe-output"
    out_dir.mkdir(exist_ok=True)
    for method, payload in calls:
        print(f"== {method}")
        try:
            result = grpc_call(pool, method, payload, tok["access_token"], extra)
        except SystemExit as err:
            print(f"   FEL: {err}")
            continue
        path = out_dir / (method.split("/")[-1] + ".json")
        path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"   OK, {len(json.dumps(result))} tecken -> {path.relative_to(REPO_ROOT)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE, help="sökväg till decompiled.js")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("send-code", help="steg 1: få en engångskod mejlad")
    p.add_argument("email")
    p.set_defaults(func=cmd_send_code)

    p = sub.add_parser("login", help="logga in: ange e-post för att skicka kod och fråga efter den, eller bara --code efter send-code")
    p.add_argument("email", nargs="?")
    p.add_argument("--code", help="koden från mejlet")
    p.set_defaults(func=cmd_login)

    p = sub.add_parser("call", help="anropa en RPC, t.ex. memberapp.web.GrpcMemberHomeService/GetHomeInit")
    p.add_argument("method")
    p.add_argument("json", nargs="?", help="request som JSON")
    p.add_argument("--header", action="append", help="extra header, t.ex. sa_uid=123")
    p.set_defaults(func=cmd_call)

    p = sub.add_parser("probe", help="kör de viktigaste anropen och spara svaren i probe-output/")
    p.add_argument("--header", action="append")
    p.add_argument(
        "--user-field",
        default="legacyUserId",
        help="profilfält som används som userId i sa_msp (legacyUserId eller Id)",
    )
    p.set_defaults(func=cmd_probe)

    p = sub.add_parser("methods", help="lista alla RPC:er")
    p.add_argument("package", nargs="?", choices=sorted(HOSTS))
    p.set_defaults(func=cmd_methods)

    args = parser.parse_args()
    if not args.bundle.exists():
        sys.exit(f"Hittar inte {args.bundle}. Ange --bundle.")
    pool = build_pool(args.bundle)
    args.func(pool, args)


if __name__ == "__main__":
    main()
