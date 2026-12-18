# SportAdmins API (som appen använder)

Utläst ur SportAdmin-appen v5.0.5 (`com.leaderappbeta.com`). Det här ersätter
antagandet i den tidigare specen att API:t är REST: **appen pratar gRPC-web
(protobuf) via ConnectRPC**. Sökvägarna som `/activities` och `/calling/send`
var appens egna skärmar, inte API-anrop.

Status: utläst ur koden, inte verifierat mot servern förrän `tools/sportadmin_probe.py`
har körts mot ett riktigt konto.

## Inloggning utan webbläsare

Appen har ett eget inloggningsflöde med engångskod (`loginWithOtac`) som inte
kräver webbläsare eller redirect-URI. Det gör en vanlig inställningsguide i Home
Assistant möjlig: e-post, sedan kod.

1. Begär kod (ingen token behövs):
   `POST https://appweb.sportadmin.se/app.web.GrpcUserProfileService/SendOtac`
   med `identity.services.SendOtacRequest { email, purpose: OPU_Login }`.
   Svaret har `identityId` (Int32Value).
2. Byt kod mot token:
   `POST https://identity.sportadmin.se/connect/token`, urlencoded:
   ```
   grant_type=password
   client_id=Sa.App.Maui
   resource=Sa.App.API
   scope=profile offline_access email Sa.App.API
   username=<identityId, annars e-post>
   password=<koden från mejlet>
   otac=1
   ```
3. Förnya med `grant_type=refresh_token` och samma `client_id`. Spara alltid den nya refresh-token.

Utan `Sa.App.API` i scope saknar access-token audience och API:t svarar 401 (verifierat).

Appen har tre OIDC-konstanter: `OIDC_CLIENT_ID = Sa.App.Maui` (egen inloggning),
`OIDC_RESOURCE = Sa.App.API` och `OIDC_BROWSER_CLIENT_ID = Sa.App.Mobile`
(webbläsarflödet med PKCE). `Sa.App.Mobile` nekas `grant_type=password`
(`unauthorized_client`), verifierat 2026-12-18.

## Transport

- `POST {värd}/{paket.Tjänst}/{Metod}`
- `Content-Type: application/grpc-web+proto`, `X-Grpc-Web: 1`
- Kropp: 1 byte flagga (0) + 4 byte längd (big endian) + protobuf-meddelandet
- `Authorization: Bearer <access_token>`
- Medlems-API:t kräver `sa_msp` med de valda profilerna, annars svarar det
  grpc-status 7 "Permissions incorrect" (verifierat för aktiviteter och startsidan).
  Format enligt appens `memberPermStr`: `{areaId}_{userId}_{groupId}_{teamId}_{True|False}`
  per profil, joinade med `-`. Profilerna kommer från `GetUserProfiles`, som fungerar utan `sa_msp`.
- `sa_rid`, `sa_gid` och `sa_uid` används bara av ledarappen.

| paket | värd |
|---|---|
| `app.web` (ledarappen, inloggning) | `https://appweb.sportadmin.se` |
| `memberapp.web` (förälder/medlem) | `https://memberappweb.sportadmin.se` |

## Anrop som integrationen troligen behöver (`memberapp.web`)

| Behov | RPC |
|---|---|
| Barnen (profiler) | `GrpcMemberUserProfileService/GetUserProfiles` |
| Startsidan | `GrpcMemberHomeService/GetHomeInit` |
| Aktiviteter i ett datumintervall | `GrpcMemberActivitiesService/GetMemberAppScheduleActivities` (`startDate`, `endDate`) |
| Kommande aktiviteter med kallelser | `GrpcMemberActivitiesService/GetMemberAppHomeActivities` (`getFutureActivities`, `loadCalling`) |
| Detaljer om en aktivitet | `GrpcMemberActivitiesService/GetMemberAppActivityInformation` |
| En kallelse | `GrpcMemberCallingsService/GetActivityCalling` (`legacyActivityId`, `areaId`, `groupId`) |
| Svara på kallelse | `GrpcMemberActivitiesService/UpdateMemberUserCalling` (`userId`, `callingId`, `callingStatus`, `activityId`, `areaId`, `comment`) |
| Kalenderprenumeration (iCal?) | `GrpcMemberCalendarService/CreateMemberCalendarSubscription`, `ListMyCalendarSubscriptions` |

Alla 101 metoder listas med `python tools/sportadmin_probe.py methods memberapp.web`.

## Schemana

Protobuf-schemana ligger inbäddade i appen som serialiserade `FileDescriptorProto`
(protobuf-es). Verktyget läser dem ur din lokala `sportadmin-apk/decompiled.js`,
så de checkas inte in här än.
