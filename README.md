# HA-Sportadmin

Home Assistant-integration för SportAdmin.

## Utforska API:t (steg 1)

Kräver Python 3.10+, `pip install protobuf` och den dekompilerade appen i
`sportadmin-apk/decompiled.js` (gitignorerad).

```
python tools/sportadmin_probe.py login din@epost.se   # mejlar en kod, fråga efter den
python tools/sportadmin_probe.py probe                # sparar svaren i probe-output/
```

`tokens.json` och `probe-output/` är gitignorerade, eftersom de innehåller din inloggning och dina barns data.
Se [docs/API.md](docs/API.md) för vad som hittats.
