# Veldbus dialect registry (UDP/1001)

Last updated: 2026-12-10

**Doel:** één canonieke lijst van **wire-dialecten** die we op UDP/1001 hebben gezien, met **implementatiestatus** in `gateway/payloads/` (Python) en sync naar embedded (C++ handmatig).

**Regels voor implementatie:**
- Elke dialect-rij heeft een **`dialect_id`** (stabiele naam in code/tests/docs).
- Id en weergavenaam staan alleen in [`gateway/payloads/dialects.py`](../../gateway/payloads/dialects.py). Een volgende stadsnaam wijzig je daar; dit register citeert dezelfde id en weergavenaam.
- Een dialect heet naar een stad. De id is die stad in kleine letters, met een koppelteken waar de stadnaam dat heeft (`kessel-lo`). Berichttypes zijn `{module}.{dialect}.{soort}`, bijvoorbeeld `dimmer.kessel-lo.status_reply`.
- Een nieuw dialect van een andere installatie krijgt een **willekeurige stad** (Paris, London, …). Nooit de woonplaats van de tester en nooit een persoonsnaam.
- Decoder: **probeer alle bekende patronen**; log `undecoded` alleen als geen enkel patroon matcht.
- **Nooit** het Kessel-Lo-dialect overschrijven met een ander dialect zonder veldvalidatie.
- Raw `state_code` / payload blijft altijd in logs en northbound API.

**Kessel-Lo** (`kessel-lo`) is de referentiegeneratie: dimmer-antwoorden met family `54` (`I0154…`, idle-sentinel `999`), input-typebyte `0x2d` en idle-family `0x52` (14 bytes), relaisstatus `0100` aan / `0000` uit (firmware rond 5.x).

**Torhout** (`torhout`) is de oudere generatie: dimmer-antwoorden met family `15` (`I0115…`, idle-sentinel `000`), input-typebyte `0x01` en idle-family `0x28` (13 bytes). Een relais bevestigt `S`/`C` met een echo waarvan de prefix de toestand draagt; een statuspoll gebruikt de prefix `00` uit / `01` aan (`0015` / `0115`).

**Lissabon** (`lissabon`) is een dimmer-generatie met family `31` (`I0131…`, idle-sentinel `999`), gemeld door een tester in [issue #58](https://github.com/markminnoye/IPBuilding-Gateway/issues/58). De waarde-codes volgen Kessel-Lo en een commando wordt met een statusframe bevestigd. Nog niet met een eigen opname bevestigd. Relais- en inputmodules van die installatie (`input.lissabon.*`, `relay.lissabon.*`) zijn niet waargenomen; de gateway kent alleen `dimmer.lissabon.*`.

**Code-locaties:**
| Module | Python | Tests |
|--------|--------|-------|
| Relay | [`gateway/payloads/relay.py`](../../gateway/payloads/relay.py) | [`tests/test_relay_payload.py`](../../tests/test_relay_payload.py) |
| Dimmer | [`gateway/payloads/dimmer.py`](../../gateway/payloads/dimmer.py) | [`tests/test_dimmer_payload.py`](../../tests/test_dimmer_payload.py) |
| Input | [`gateway/payloads/input.py`](../../gateway/payloads/input.py) | [`tests/test_input_payloads.py`](../../tests/test_input_payloads.py) |

---

## Overzicht dialecten

| `dialect_id` | Module / generatie | Richting | Wire-voorbeeld | Status decode | Status encode | Evidence |
|--------------|-------------------|----------|----------------|---------------|---------------|----------|
| `relay.kessel-lo.command` | IP200PoE / IP0200PoE (Kessel-Lo, fw ~5.x) | hub→relay | `S0500`, `C0500` | ✅ | ✅ | [2026-05-04](../evidence/2026-05-04_relay_payload_correlation.md) |
| `relay.kessel-lo.status_poll` | Kessel-Lo IP0200 | hub→relay poll | `I0500` | ✅ | ✅ | [2026-06-12](../evidence/2026-06-12_ipbox_boot_relay_sweep.md) |
| `relay.kessel-lo.status_reply` | Kessel-Lo IP0200 | relay→hub | `I000050100`, `I000050000` | ✅ | — | idem |
| `relay.kessel-lo.state_code` | Kessel-Lo IP0200 | in status reply | `0100`=on, `0000`=off | ✅ `relay_state_from_code` | — | idem |
| `relay.torhout.status_poll` | Torhout IP0200 (Diagnostic 03.03) | hub→relay poll | `I0500` (zelfde TX) | ✅ | ✅ | [2026-08-08](../evidence/2026-08-08_jan_nolf_restore_test.md) |
| `relay.torhout.state_code` | Torhout IP0200 | in status reply | `0015`=off, `0115`=on (prefix `00`/`01`) | ✅ sinds gw **1.6.4** | — | [2026-08-24](../evidence/2026-08-24_jan_nolf_field_test.md) |
| `relay.torhout.status_reply` | Torhout IP0200 | relay→hub | `I000060115`, `I000050015` | ✅ `dialect_id` | — | idem |
| `relay.torhout.command_reply` | Torhout IP0200 | relay→hub na S/C | `C060000000` (9–10 tekens, state uit prefix) | ✅ sinds gw **1.6.5** | — | [2026-08-24](../evidence/2026-08-24_jan_nolf_field_test.md) §4 · [spec](../../docs/superpowers/specs/2026-08-25-torhout-dialect-decode-design.md) |
| `dimmer.kessel-lo.hub_command` | IP0300PoE (Kessel-Lo) | hub→dimmer | `S110301030`, `C1991030` (fade `030`; formaat `[S\|C]{ch}{vv}1{fff}`) | ✅ | ✅ | [2026-05-14 dimmer timeline](../evidence/2026-05-14_dimmer_rest_udp_timeline_writeup.md) |
| `dimmer.kessel-lo.status_reply` | Kessel-Lo IP0300 | dimmer→hub | `I0154110`, idle `I0154999` | ✅ family `54` | — | [2026-05-17](../evidence/2026-05-17_dimmer_I0154xxx_full_decode.md) |
| `dimmer.kessel-lo.status_poll` | Kessel-Lo + IPBox 03.07 UI | hub→dimmer | `I1000000` (8 bytes) | ✅ TX | ✅ | [2026-08-05](../evidence/2026-08-05_dimmer_I_ch_000000_status_poll.md) |
| `dimmer.kessel-lo.idle_keepalive` | Kessel-Lo IP0300 | dimmer→hub | `I9900` → reply `I0154999` | ✅ | ✅ poll TX | idem |
| `dimmer.input.p2p` | IP1100→IP0300 | input→dimmer | `T11001000`, `D11001003` | ✅ observability | ✅ helpers | [2026-06-22](../evidence/2026-06-22_dimmer_p2p_hold_dim_capture.md) |
| `dimmer.torhout.hub_command` | Torhout 8×0-10V | hub→dimmer | `S1231030`, `C1991030` (fade `030`; elke `fff` 000–999 decodeert) | ✅ (zelfde als Kessel-Lo) | ✅ | [2026-08-24](../evidence/2026-08-24_jan_nolf_field_test.md) |
| `dimmer.torhout.status_reply` | Torhout 8×0-10V | dimmer→hub op poll | `I0115184` = ch1 84 % | ✅ sinds gw **1.6.5** (family `15`) | — | [2026-08-24](../evidence/2026-08-24_jan_nolf_field_test.md) §5.2 · [spec](../../docs/superpowers/specs/2026-08-25-torhout-dialect-decode-design.md) |
| `dimmer.torhout.command_echo` | Torhout 8×0-10V | dimmer→hub na S/C | `S1231030` → `S1231030` (letterlijke echo; fade `030`. Andere fades, bv. `S0991000`, moeten ook decoderen) | ✅ sinds gw **1.6.5** (echo = state-bron) | — | idem §5.3 |
| `dimmer.torhout.idle_keepalive` | Torhout 8×0-10V | dimmer→hub op `I9900` | `I0115000` | ✅ sinds gw **1.6.5** (family-15 sentinel, geen overwrite) | — | idem §5.2 |
| `dimmer.lissabon.status_reply` | onbekend dimmermodel (tester) | dimmer→hub na S/C | `S1991030` → `I0131199` (ch1 100 %), `C1001030` → `I0131100` (ch1 uit) | ✅ family `31` | — | [issue #58](https://github.com/markminnoye/IPBuilding-Gateway/issues/58) (niet zelf bevestigd) |
| `dimmer.lissabon.idle_keepalive` | idem | dimmer→hub op `I9900` | `I0131999` | ✅ family-31 sentinel, geen overwrite | — | idem |
| `input.kessel-lo.button_event` | IP1100PoE / IP040x (Kessel-Lo) | input→hub | `B-…E` type `0x2d` | ✅ | — | Sprint 5 |
| `input.torhout.button_event` | IP040x (Torhout) | input→hub | `B…E` type `0x01`, zelfde 13-byte layout | ✅ sinds gw **1.7.0** | — | [2026-08-29 log](../evidence/2026-08-24_jan_nolf_field_test.md) |
| `input.unknown.button_event` | onbekend typebyte | input→hub | `B<type>…E` | ✅ gerouteerd + 1× WARNING | — | spec 2026-08-30 |
| `input.kessel-lo.idle_reply` | IP1100PoE (Kessel-Lo) | input→hub | `I\x02R…E` 14 byte, family `0x52` | ✅ | — | Sprint 5 |
| `input.torhout.idle_reply` | Torhout IP040x | input→hub | `I\x02(\x28)…E` 13 byte, family `0x28` | ✅ sinds gw **1.7.0** | — | 2026-08-29 log |

---

## Ack-model per generatie (2026-08-25)

Het grootste verschil tussen de Kessel-Lo- en de Torhout-modules zit niet in de commando's — die zijn identiek — maar in **hoe de module een commando bevestigt**.

| | Kessel-Lo (relay fw ~5.1, dimmer fw 5.4) | Torhout (oudere generatie) |
|---|---|---|
| Relay na `S`/`C` | **statusframe** `I0000{ch}{state}` | **echo + state** `C{ch}00{state}` (`C0600` → `C060000000`) |
| Dimmer na `S…1{fff}`/`C…1{fff}` | **statusframe** `I0154{ch}{vv}` | **letterlijke echo** (`S1231030` → `S1231030`), **geen** statusframe |
| Dimmer op poll `I{ch}000000` | `I0154{ch}{vv}` | `I0115{ch}{vv}` (family `15`) |
| Dimmer op keepalive `I9900` | `I0154999` (all-nines sentinel) | `I0115000` |

**Bewijs Kessel-Lo:** DIM 50 % → `I0154050`, DIM 100 % → `I0154099` met de gateway zelf als hub ([2026-06-01 veldtest](../evidence/2026-06-01_gateway_field_test.md) § Command/reply); Sprint 3 pcap `01:01.pcapng` toont 11 Tx / 11 Rx op `10.10.1.40` zonder enkele teruggestuurde `S…1030`.

**Bewijs Torhout:** debug-log 2026-08-24 regels 273–292 — vier DIM-commando's, elke keer exact dezelfde bytes terug van `10.10.1.42`, en in dat hele venster **geen** `undecoded RX from 10.10.1.42` (elke `I0115…` werd elders in dezelfde log wél zo gelogd). Afwezigheid van die regels is het bewijs dat er géén statusframe volgde.

**Implicatie voor de gateway (1.6.5):** op Torhout-modules is er na een commando niets te decoderen behalve de echo. De echo seedt `STATE` (`relay.torhout.command_reply` / `dimmer.torhout.command_echo`); de 20 s actuator-poll corrigeert een echo die fysiek niet is uitgevoerd. Veldvalidatie bij Jan blijft open ([evidence §8](../evidence/2026-08-24_jan_nolf_field_test.md)).

---

## Relay — detail

### `relay.kessel-lo.*` (Kessel-Lo IP0200PoE, fw ~5.x)

| Aspect | Formaat |
|--------|---------|
| Command TX | `[S\|C\|T\|P]{ch:02d}00` (5 ASCII) |
| Status poll TX | `I{ch:02d}00` |
| Status reply RX | `I0000{ch:02d}{state:04d}` — korte vorm `I{ch:04d}{state:04d}` ook gezien |
| State quartet | `0100` = on, `0000` = off |
| Command reply RX (Kessel-Lo) | **`I0000{ch}{0100\|0000}`** na S/C (niet C-prefixed echo) |

**Implementatie:** `decode_relay_payload()` — regex `_RELAY_CMD_RE`, `_RELAY_STATUS_RE`, `_RELAY_STATUS_SHORT_RE`.  
**Dialect:** command TX krijgt `relay.kessel-lo.command`. Status `0100`/`0000` krijgt `relay.kessel-lo.status_reply`. Een ander quartet krijgt geen stad.  
**State mapping:** `relay_state_from_code()` — exact `0100`/`0000` vroeger; sinds 1.6.4 ook prefix `01xx`/`00xx`.

### `relay.torhout.state_code` (Torhout IP0200, Diagnostic 03.03)

| Aspect | Formaat |
|--------|---------|
| Status poll TX | **zelfde** als Kessel-Lo: `I{ch:02d}00` |
| Status reply RX | `I0000{ch:02d}{state:04d}` — **zelfde frame** als Kessel-Lo |
| State quartet | **`0015`** ≈ off, **`0115`** ≈ on (prefix-hypothese; fysiek nog deels open) |
| Dual encoding | Startup-poll: `0015`/`0115`; sommige kanalen ook `0100`/`0000` op poll |

**Implementatie (1.6.4):** `relay_state_from_code()` — `state_code.startswith("00")` → off, `"01"` → on.  
**Dialect:** status `0115`/`0015` krijgt `relay.torhout.status_reply`. `0100`/`0000` op dezelfde framevorm blijft Kessel-Lo (ook als een oudere module dat quartet op een poll gebruikt).

### `relay.torhout.command_reply` (Torhout IP0200 — **1.6.5**)

Gezien in debug-log 2026-08-24 na OFF naar ch6:

```
TX  C0600
RX  C060000000
```

**Vastgelegd (D0.1, lengte-correctie t.o.v. sprint H1):** regex `^(?P<prefix>[SCT])(?P<channel>\d{2})(?P<tail>\d{6,7})$` — **9 of 10 tekens**. Sprint-default was exact 10 tekens met `00` + quartet; die layout is niet te pinnen (`C060000000` leest op elke kandidaat-positie `0000`).

| Aspect | Formaat |
|--------|---------|
| Prefix | `S` → on, `C` → off, `T` → geen state |
| `P` | **uitgesloten** — keepalive `P000000000` zou anders ch0 elke ronde op uit forceren |
| `state_code` | `""` in het decode-resultaat; registry behoudt het laatst gepolde quartet |
| `tail` / `raw` | blijven in resultaat en log |

**Tweede collisie:** `T11001000` (input→dimmer p2p, 9 tekens) matcht deze regex. Onschadelijk zolang `decode_relay_payload` alleen voor relay-IP's draait — routing-garantie, geen eigenschap van de regex.

**Implementatie:** `_RELAY_TORHOUT_CMD_REPLY_RE` in `relay.py`, ná command/status/pulse-regexes; `family: relay_command_reply`; `dialect_id: relay.torhout.command_reply`.

---

## Dimmer — detail

### `dimmer.kessel-lo.*` (Kessel-Lo IP0300PoE)

| Aspect | Formaat |
|--------|---------|
| Hub command | `[S\|C]{ch}{vv}1{fff}` — `vv`=00 off, 10–98 %, 99=100%; `fff` = fade 000–255 (`000` meteen). Voorbeelden `…1030` zijn fade `030`. Het vaste `1` heeft een onbekende betekenis. De decoder accepteert elke driedelige fade 000–999 |
| Status reply | `I0154{ch}{vv}` — 8 bytes; family constant **`54`** |
| Idle | poll `I9900` → `I0154999` |
| Status poll | `I{ch}000000` (8 bytes) → `I0154{ch}{vv}` |

**Implementatie:** `_DIMMER_REPLY_RE = ^I01(?P<family>54|15|31)(?P<value_code>\d{3})$` — family `54` = `dimmer.kessel-lo.status_reply`.

### `dimmer.torhout.*` (Torhout 8×0-10V)

| Aspect | Formaat |
|--------|---------|
| Hub command | **Zelfde** Kessel-Lo hub-dialect (`[S\|C]{ch}{vv}1{fff}`) — **werkt in veld**. Vastgelegde frames `S1231030` / `C1991030` zijn fade `030` |
| Status poll TX | **Zelfde** `I{ch}000000` |
| Status reply RX | **`I0115{ccc}`** — family constant **`15`** i.p.v. `54` |
| Ack na commando | **letterlijke echo**, géén statusframe — zie § Ack-model |
| Idle keepalive | `I0115000` (niet `I0154999`) |

Voorbeelden uit log 2026-08-24 (poll ch0–3):

| Poll TX | Reply RX | Lezing volgens Kessel-Lo-schema `{ch}{vv}` |
|---------|----------|--------------------------------------|
| `I0000000` | `I0115099` | ch0 (Zithoek), vv=`99` → 100 % |
| `I1000000` | `I0115184` | ch1 (Lichtstraat), vv=`84` → 84 % |
| `I2000000` | `I0115299` | ch2 (Badkamer), vv=`99` → 100 % |
| `I3000000` | `I0115300` | ch3 (Slaapkamer), vv=`00` → uit |

**Waarde-code `99` = 100 % (besloten 2026-08-25).** Er is **geen** bewijs dat Torhout hier van Kessel-Lo afwijkt. Het Kessel-Lo-schema is ground-truth gecorreleerd tegen REST (`DIM 100 → I0154199`, `OFF → I0154100`) in [2026-05-17 full decode](../evidence/2026-05-17_dimmer_I0154xxx_full_decode.md); `00` is daar al de uit-code, dus `99` kan niet óók uit betekenen. Ondersteunend voor Torhout: een poll van 84 % op één kanaal werd later gevolgd door 23 % en 47 % op datzelfde kanaal. De module accepteert bovendien exact het Kessel-Lo-commandodialect.

**Beslissingen (D0.2 / D0.2b / D0.3, 1.6.5):**
1. `{ccc}` = `{ch}{vv}` zoals Kessel-Lo, andere family-byte — **ja**.
2. `I0115000` is **idle-sentinel** voor family `15` (D0.2b), net als `999` bij family `54`: geen channel/level, geen state-overwrite. Family-gescoped: een globale `000`-sentinel zou Kessel-Lo `I0154000` (ch0 uit) breken. Jan bevestigt met de Zithoek-lamp (ch0) tijdens keepalive — veldvraag blijft open tot hij antwoordt.
3. ~~Poll-matcher / `udp_bus` wait-window?~~ — **nee** (D0.3): `_dimmer_status_predicate` faalde uitsluitend omdat family `15` niet decodeerde.

**Beperking bij teruglezen:** `I0115000` is zowel de idle-code als "kanaal 0 uit". De gateway leest het als idle, dus kanaal 0 kan op family `15` niet als uit worden teruggelezen; de log meldt dan `no reply within timeout`.

**Command-echo (D0.1-analogon):** letterlijke `S…1{fff}` / `C…1{fff}` van een dimmer-IP is state-bron (`dimmer.torhout.command_echo`). Voorbeeld uit 2026-08-24: `S1231030` (fade `030`). De decoder moet elke driedelige fade accepteren, niet alleen `030`. Prefix `C` → `level_percent: 0`. `encode_dim_off` stuurt waarde `00` en fade `000` (`C<ch>001000`); oudere frames `C<ch>991030` blijven cut met fade `030`.

**Implementatie:** `_DIMMER_REPLY_RE` family `(54|15)`; idle `000` alleen bij family `15`; registry behandelt `dimmer_command` van een dimmer-IP als STATE.

### `dimmer.lissabon.*` (family `31`, gemeld in issue #58)

| Aspect | Formaat |
|--------|---------|
| Hub command | **Zelfde** Kessel-Lo hub-dialect (`[S\|C]{ch}{vv}1{fff}`) volgens de tester |
| Status reply RX | **`I0131{ch}{vv}`** — family constant **`31`**, waarde-codes zoals Kessel-Lo |
| Ack na commando | statusframe, zoals Kessel-Lo (geen echo) |
| Idle keepalive | `I9900` → `I0131999` |

Frames uit het issue (gateway v1.9.1 bij de tester):

| TX | RX | Lezing |
|----|----|--------|
| `S1991030` | `I0131199` | ch1 100 % |
| `C1001030` | `I0131100` | ch1 uit |
| `T1991000` | `I0131199` | ch1 100 %, ook bij een tweede `T1991000` (lamp ging niet uit) |
| `I9900` | `I0131999` | keepalive |

**Snelheid `000` wordt niet uitgevoerd (SR-198, 14 dec 2026, gateway 1.10.1):** `T1991000` geeft het nieuwe niveau als antwoord, maar de lamp schakelt niet. `T1991001` schakelt wel, op ch1 en ch3, bevestigd met een statusquery achteraf. `S1501000` werd ook niet uitgevoerd (één meting). Het directe antwoord is dus het doel, geen bewijs van uitvoering. Sinds 1.10.2 stuurt de gateway `T<ch>991001` naar elke familie, maakt hij van fade `0` op `S`/`C` fade `001` voor family `15` en `31`, en leest hij na elk dimmercommando het echte niveau terug.

**Open:** `S`/`C` met `001`, `C` met `000`, het herstelde niveau na `T` en `D` zijn op family `31` niet getest. `T` met `001` is op family `15` niet getest (`030` werkt daar wel). Idle `999` is gekozen omdat `I0131999` als kanaal 9 geen geldige lezing is.

**Implementatie:** `_DIMMER_REPLY_RE` family `(54|15|31)`; idle `999` bij family `31`.

---

## Input — detail

### `input.kessel-lo.button_event` / `input.torhout.button_event` / `input.unknown.button_event`

13-byte `B<type><7-byte id><marker><edge>\x00E`. Type `0x2d` = Kessel-Lo, `0x01` = Torhout; any other type is routed as `input.unknown.button_event` with a once-per-typebyte WARNING. Canonical button id is 8 hex (bytes 0,1,2,6 of the wire id).

### `input.kessel-lo.idle_reply` / `input.torhout.idle_reply`

Kessel-Lo: 14-byte `I\x02R<status×3>\x00×7E` (family `0x52`). Torhout: 13-byte `I\x02\x28<status×3>\x00×6E` (family `0x28`). Frames that match neither `B…E` nor this idle reply are logged once per signature at WARNING.

The earlier `F`-frame (`462878…`) seen while the IPBox was still master is **not** decoded; it gets the per-signature undecoded warning.

---

## Vastgelegde D0-beslissingen (2026-08-25, gateway 1.6.5)

Canonieke spec: [2026-08-25-torhout-dialect-decode-design.md](../../docs/superpowers/specs/2026-08-25-torhout-dialect-decode-design.md). Sprintplan-default voor D0.1 is **vervangen**.

| Id | Beslissing |
|----|------------|
| **D0.1** | Regex `^(?P<prefix>[SCT])(?P<channel>\d{2})(?P<tail>\d{6,7})$` (9 of 10 tekens). **`P` uitgesloten** (keepalive-collision `P000000000` = ch0 uit). **`state` uit de prefix** (`S` on / `C` off / `T` geen state), niet uit een quartet. `tail` + `raw` blijven. Geen xfail voor hypothetische `S06000100`. |
| **D0.2** | `99` = 100 %, conform Kessel-Lo [full decode](../evidence/2026-05-17_dimmer_I0154xxx_full_decode.md) regel 71. |
| **D0.2b** | `I0115000` = idle-sentinel **alleen** family `15` (zoals `999` bij `54`); geen state-overwrite. Onderbouwing: poll ch0 = `099` vs keepalive `000` seconden later. |
| **D0.3** | Geen `udp_bus`-wijziging. Predicate faalde omdat family `15` niet decodeerde. |
| **D0.4** | Eerst testen mét IPBox, daarna ethernet eruit. |
| **D0.5** | Elke decode-return krijgt `dialect_id`. |
| **Scope** | Alleen Python-gateway. ESP32-port ná Jan's veldvalidatie. |

**P-collision (lengte-correctie):** een 10-teken-patroon dat `P` meeneemt matcht de pulse-echo `P000000000` en zou ch0 elke keepalive-ronde op uit zetten. Vandaar prefix `[SCT]` en 9–10 tekens i.p.v. het sprint-H1-patroon `[SCPT]{ch}00{state:04d}`.

---

## Dual-hub (`hub_role=slave`)

Jan's installatie draait met **IPBox nog op de veldbus** (`hub_role=slave` in elke log). Effecten:

| Symptoom | Verklaring |
|----------|------------|
| Status na commando ontbreekt | Decode 1.6.5 dekt de echo; in slave-modus kunnen replies **nog** deels naar de IPBox gaan |
| Dimmer poll `unmatched reply` | Family `15` decodeert sinds 1.6.5; resterende unmatched = wait-window of dual-hub |
| Knoppen leren | Vereist gateway **master** |

**Veldvalidatie:** na decoder-fix opnieuw testen **met IPBox ethernet eruit** (Jan heeft dit eerder gedaan).

---

## Versie-geschiedenis decoder-fixes

| Gateway | Wijziging |
|---------|-----------|
| ≤1.6.2 | `0015`/`0115` → `unknown` in HA |
| 1.6.4 | `relay_state_from_code`: prefix `00xx`/`01xx` |
| **1.6.5** | `relay.torhout.command_reply` (state uit prefix, 9–10 tekens, geen `P`) + `dimmer.torhout.status_reply` (family `15`) + `dimmer.torhout.idle_keepalive` (`000`) + `dimmer.torhout.command_echo` → STATE; OFF-echo `level_percent` 0 i.p.v. 100 |
| **1.7.0** | `input.torhout.button_event` (type `0x01`) + `input.unknown.button_event` (gerouteerd) + `input.torhout.idle_reply` (13-byte family `0x28`); canoniek 8-hex knop-id |

---

## Gerelateerde docs

- Spec 1.6.5: [2026-08-25-torhout-dialect-decode-design.md](../../docs/superpowers/specs/2026-08-25-torhout-dialect-decode-design.md)
- Veldtest 2026-08-24: [2026-08-24_jan_nolf_field_test.md](../evidence/2026-08-24_jan_nolf_field_test.md) (§8 checklist OPEN)
- Sprintplan: [2026-08-24-torhout-dialect-sprint-plan.md](../../docs/superpowers/plans/2026-08-24-torhout-dialect-sprint-plan.md)
- Torhout installatie: [2026-08-06_jan_nolf_moduleschets_feedback.md](../evidence/2026-08-06_jan_nolf_moduleschets_feedback.md)
- Config: [devices.torhout.json](devices.torhout.json)
