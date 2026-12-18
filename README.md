# HA-Sportadmin

Home Assistant-integration för SportAdmin, för föräldrar: kommande aktiviteter och kallelser per barn.

## Installera

Via HACS: lägg till `https://github.com/clbi/HA-Sportadmin` som eget repo
(typ Integration), installera "SportAdmin" och starta om Home Assistant.
Manuellt: kopiera `custom_components/sportadmin` till din `config/custom_components/`.

Lägg sedan till integrationen under Inställningar → Enheter och tjänster.
Ange din e-post, så mejlar SportAdmin en engångskod som du skriver in.

## Vad du får

En enhet per barn med:

- **Aktiviteter** (kalender): lagets träningar, matcher och möten, med samlingstid och kallelsestatus.
- **Nästa aktivitet** (sensor): starttid, plats, samling och om ni svarat på kallelsen.
- **Obesvarade kallelser** (sensor): antal, med lista över aktiviteterna.

Data hämtas var 15:e minut, en vecka bakåt och 60 dagar framåt.

## Svara på kallelser

Avstängt som standard. Slå på "Tillåt att svara på kallelser" under integrationens
Konfigurera. Då kan åtgärden `sportadmin.answer_calling` användas, t.ex. i en automation:

```yaml
action: sportadmin.answer_calling
data:
  activity_id: "{{ state_attr('sensor.BARN_nasta_aktivitet', 'activity_id') }}"
  attending: true
  comment: ""
```

## Utforska API:t (steg 1)

Kräver Python 3.10+, `pip install protobuf` och den dekompilerade appen i
`sportadmin-apk/decompiled.js` (gitignorerad).

```
python tools/sportadmin_probe.py login din@epost.se   # mejlar en kod, fråga efter den
python tools/sportadmin_probe.py probe                # sparar svaren i probe-output/
```

`tokens.json` och `probe-output/` är gitignorerade, eftersom de innehåller din inloggning och dina barns data.
Se [docs/API.md](docs/API.md) för vad som hittats.
