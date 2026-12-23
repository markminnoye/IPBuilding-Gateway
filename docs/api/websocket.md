# IPBuilding Gateway -- WebSocket API

**Endpoint:** `ws://{{gateway_host}}:{{gateway_port}}/ws`
**Heartbeat:** 30 seconds (gateway sends ping / client sends pong)

The WebSocket connection is the primary channel for real-time device state pushed from the gateway to clients. It is also used to send commands bidirectionally.

> **Note:** WebSocket requests cannot be imported via Postman Collection or RapidAPI for Mac import (Postman export limitation -- [GitHub #11252](https://github.com/postmanlabs/postman-app-support/issues/11252)). Create the `/ws` request manually in PAW as described below.

---

## Connection

1. In RapidAPI for Mac, create a new **WebSocket** request
2. URL: `ws://{{gateway_host}}:{{gateway_port}}/ws`
3. Enable **heartbeat** (ping/pong every 30 s) -- some clients auto-enable this
4. Connect

On connect, the gateway immediately sends a `snapshot` message containing modules, devices, and `gateway_status`.

---

## Gateway -> Client messages

### `snapshot` -- full snapshot (sent on connect)

Contains physical modules (with firmware, network config, MAC) and logical devices (channels with current state). Replaces the old `device_list` message.

```json
{
  "type": "snapshot",
  "modules": [
    {
      "id": "00:24:77:52:ac:be",
      "ip": "10.10.1.30",
      "name": "IP0200PoE",
      "model": "IP0200PoE",
      "type": "relay",
      "firmware": "5.1",
      "mac": "00:24:77:52:ac:be",
      "network": {
        "dhcp": "0",
        "ip": "10.10.1.30",
        "subnet": "255.255.255.0",
        "gateway": "10.10.1.1"
      },
      "button": "0",
      "allow": "",
      "fetched_at": "2026-06-03T18:00:00Z"
    },
    {
      "id": "00:24:77:52:9e:a8",
      "ip": "10.10.1.40",
      "name": "IP0300PoE",
      "model": "IP0300PoE",
      "type": "dimmer",
      "firmware": "5.4",
      "mac": "00:24:77:52:9e:a8",
      "network": {},
      "button": "",
      "allow": ""
    },
    {
      "id": "00:24:77:52:ad:aa",
      "ip": "10.10.1.50",
      "name": "IP1100PoE",
      "model": "IP1100PoE",
      "type": "input",
      "firmware": "5.2.4",
      "mac": "00:24:77:52:ad:aa",
      "network": {},
      "button": "",
      "allow": "",
      "buttons": [
        {
          "index": 0,
          "id": "2D2F8185190000DF",
          "descr": "Badkamer knop",
          "gr": "1e verdieping",
          "func1": {"ip": "30", "ch": 0, "outType": "relay", "action": "on"},
          "func2": null
        }
      ]
    }
  ],
  "devices": [
    {
      "id": "10.10.1.30-0",
      "module_id": "00:24:77:52:ac:be",
      "module_ip": "10.10.1.30",
      "channel": 0,
      "name": "Keuken LED",
      "room": "Keuken",
      "semantic_type": "light",
      "device_type": "relay",
      "active": true,
      "max_watt": 60,
      "state": "off",
      "current_watt": 0
    },
    {
      "id": "10.10.1.40-0",
      "module_id": "00:24:77:52:9e:a8",
      "module_ip": "10.10.1.40",
      "channel": 0,
      "name": "Living",
      "room": "Gelijkvloers",
      "semantic_type": "light",
      "device_type": "dimmer",
      "active": true,
      "max_watt": 200,
      "state": "on",
      "level": 75,
      "current_watt": 150
    }
  ],
  "gateway_status": {
    "status": "ok",
    "version": "0.4.0",
    "uptime_seconds": 120,
    "updated_at": "2026-06-15T11:42:00Z",
    "subsystems": {
      "installation": "ok",
      "module_metadata": "ok",
      "discovery": "ok"
    },
    "issues": [],
    "remote_debugging": false,
    "capabilities": ["log_stream", "udp_frame", "raw_send", "log_history"]
  }
}
```

`remote_debugging` and `capabilities` match `GET /api/v1/status`. `capabilities` lists only features this build implements (`log_stream`, `udp_frame`, `raw_send`, and `log_history`). `log_history` is the in-memory log ring. `remote_debugging` is the add-on option **Remote control (for debugging)**. While that option is on, anyone on the network can read field-bus traffic and send raw packets through this gateway. Both fields are present when the option is off, so a client can check before subscribing. Each module in `snapshot.modules` includes a `reachability` object; see [rest.md](rest.md).

### `gateway_status` -- aggregate health update

Pushed when aggregate `status` or the set of open `issues[].id` changes. Same fields as `GET /api/v1/status` (without `actions`).

```json
{
  "type": "gateway_status",
  "status": "degraded",
  "version": "0.4.0",
  "uptime_seconds": 8642,
  "updated_at": "2026-06-15T11:42:00Z",
  "subsystems": {
    "installation": "ok",
    "module_metadata": "degraded",
    "discovery": "ok"
  },
  "issues": [
    {
      "id": "module_metadata.getSysSet.10.10.1.30",
      "level": "warning",
      "code": "module_metadata.http_failed",
      "technical": "HTTP getSysSet 10.10.1.30 failed: timeout",
      "message": "Module 10.10.1.30 is not responding to getSysSet configuration requests",
      "context": { "ip": "10.10.1.30", "method": "getSysSet" },
      "since": "2026-06-15T11:40:00Z"
    }
  ],
  "remote_debugging": false,
  "capabilities": ["log_stream", "udp_frame", "raw_send", "log_history"]
}
```

Inactive relay/dimmer channels (`active: false`) are omitted from snapshots
unless add-on `expose_inactive_channels` is enabled. When included, their
`state` is `"inactive"` and `current_watt` is `0`. `state_changed` is **not**
emitted for inactive channels. A `state` of `"unknown"` means the channel is
active in config but no recent fieldbus response was received.

### `state_changed` -- relay update

```json
{
  "type": "state_changed",
  "id": "10.10.1.30-0",
  "state": "on",
  "max_watt": 60,
  "current_watt": 60
}
```

### `state_changed` -- dimmer update

```json
{
  "type": "state_changed",
  "id": "10.10.1.40-0",
  "state": "on",
  "level": 75,
  "max_watt": 200,
  "current_watt": 150
}
```

### `button_event` -- input press/release

```json
{
  "type": "button_event",
  "id": "2f8185df",
  "action": "single_press"
}
```

Multi-press frames (opt-in per button) include a `count` field:

```json
{
  "type": "button_event",
  "id": "2f8185df",
  "action": "double_press",
  "count": 2
}
```

The `id` field carries the canonical hardware hex ID (8 lowercase hex
characters). `getButtons` returns the same id with a type prefix plus the
14-hex wire form (e.g. `2D2F8185190000DF`); the gateway canonicalises
on the northbound WS so a `button_event.id` always matches a pushbutton `id`
on an input module. The `id` is stable per physical button; do
not key on `module_ip` because DHCP can change the input module's
address. `devices.json` stores this 8-hex form; older 10-hex or
14-hex files must be converted with `scripts/migrate_button_ids.py`
before load (those ids are skipped, not rewritten).

Possible `action` values:

- `press` — raw press edge (button down). Sent on every press, including
  the start of a long press; consumers that want a clean short/long
  distinction should subscribe to `single_press` / `long_press` instead.
- `release` — raw release edge (button up); always sent.
- `long_press` — sent once the per-button hold threshold is crossed while
  still held (gateway-derived; default 1.5 s, per-button override from
  `getButtons.func2.holdSeconds`).
- `single_press` — short-tap gesture. With default config
  (global `multi_press: false`) this fires on release before the `release`
  frame. With global `multi_press: true` it fires after the inter-click
  window expires with no further clicks, and carries `"count": 1`.
- `double_press` / `triple_press` — multi-click gestures when the global
  add-on option `multi_press` is enabled (optional `multi_press_window_ms`,
  default 350; see `GET /api/v1/status` and snapshot `gateway_status`).
  Emitted when the inter-click window expires; frames include `"count": 2`
  or `"count": 3` (counts above 3 still use action `triple_press` but
  report the true `count`).

Typical sequences:

- Short tap (`multi_press: false`): `press` → `single_press` → `release`
- Short tap (`multi_press: true`): `press` → `release` → (window) → `single_press` (+ `count`)
- Double tap (`multi_press: true`): `press` → `release` → `press` → `release` → (window) → `double_press` (+ `count`)
- Long press: `press` → `long_press` → `release` (no `single_press` / multi-press)

### `device_added` -- new module or pushbutton detected

**Module** (passive ARP / discovery sweep). The module has been written to
`devices.json` with `active: false` and `room: "Unconfigured"`.

```json
{
  "type": "device_added",
  "id": "00:24:77:52:ac:be",
  "ip": "10.10.1.55",
  "type": "unknown",
  "model": "",
  "firmware": "",
  "mac": "00:24:77:52:ac:be",
  "first_seen": "2026-06-04T20:15:00Z",
  "last_seen": "2026-06-04T20:15:00Z",
  "source": "arp"
}
```

**Pushbutton** (learn-on-press). Emitted when a physical press carries a
hardware id not yet in `devices.json`. The gateway appends an
`active: true` stub (empty `name`/`room`) under the parent input module,
then emits this frame **before** the matching `button_event`. Clients
should create the button entity immediately so the first press is not
lost. Distinguish from module discovery via `semantic_type: "button"`.

```json
{
  "type": "device_added",
  "semantic_type": "button",
  "id": "2f8185df",
  "module_id": "00:24:77:52:ad:aa",
  "module_ip": "10.10.1.50",
  "device_type": "input",
  "name": "",
  "room": "",
  "active": true,
  "channel": null,
  "type_hex": "2d",
  "dialect_id": "input.kessel-lo.button_event"
}
```

`id` is the canonical 8-hex hardware id (same form as `button_event.id`).
`type_hex` is the wire type byte; `dialect_id` is `input.kessel-lo.button_event`,
`input.torhout.button_event`, or `input.unknown.button_event`.

### `device_removed` -- module not seen for N polls

Emitted after `removed_after_n_polls` (default 3) consecutive ARP polls without seeing this MAC. The module remains in `devices.json`; it is marked `unreachable` in the runtime registry.

```json
{
  "type": "device_removed",
  "id": "00:24:77:52:ac:be",
  "last_seen": "2026-06-04T19:58:00Z"
}
```

### `device_ip_changed` -- DHCP IP change detected

Emitted when a known MAC is seen on a different IP. The runtime registry is updated; `devices.json` is NOT modified.

```json
{
  "type": "device_ip_changed",
  "id": "00:24:77:52:ac:be",
  "old_ip": "10.10.1.30",
  "new_ip": "10.10.1.42"
}
```

### `device_firmware_changed` -- firmware version changed

Emitted after HTTP identify detects a different firmware version than stored in `devices.json`. The `devices.json` is updated atomically.

```json
{
  "type": "device_firmware_changed",
  "id": "00:24:77:52:ac:be",
  "old_firmware": "5.1",
  "new_firmware": "5.2"
}
```

### `discovery_completed` -- init or forced sweep finished

Emitted after a forced sweep (`POST /api/v1/discover` or WS `discover` message) or an init sweep completes.

```json
{
  "type": "discovery_completed",
  "trigger": "forced",
  "added": ["00:24:77:52:ac:be"],
  "changed": ["00:24:77:52:9e:a8"],
  "removed": [],
  "duration_ms": 2341
}
```

`trigger`: `"init" | "passive" | "forced"`.

---

## Client -> Gateway messages

### Remote debugging gate

`subscribe_logs`, `unsubscribe_logs`, `set_log_level`, `subscribe_udp_frames`, `unsubscribe_udp_frames`, and `raw_send` are remote-debugging features. When `remote_debugging` is false they do nothing and the gateway replies:

```json
{
  "type": "error",
  "error": "remote_debugging_disabled",
  "message": "Remote debugging is off. Turn on \"Remote control (for debugging)\" (Nederlands: \"Bediening op afstand (voor debuggen)\") under Settings > Add-ons > IPBuilding Gateway > Configuration."
}
```

`error` is the stable code. `message` is English and names the add-on option in English (**Remote control (for debugging)**) and Dutch (**Bediening op afstand (voor debuggen)**), plus where to turn it on. REST `POST /api/v1/debug/log-level` and `POST /api/v1/debug/raw-send` use the same code and sentence with HTTP 403. `GET /api/v1/status` and this snapshot stay available either way.

Other unknown message types are still ignored. The Home Assistant companion does not send these messages, so it does not receive `log` events.

### `subscribe_logs` -- live gateway log

```json
{"type": "subscribe_logs", "min_level": "warning", "since": "2026-10-08T12:00:00.000Z"}
```

`min_level` is optional (`debug`, `info`, `warning`, `error`; default `info`). `since` is an optional ISO 8601 timestamp, the same shape as `log.ts`. The replay includes lines at that time and later. Omit `since` to replay everything the ring still holds.

The ring keeps at most 500 lines and the last 15 minutes, and only while **Remote control (for debugging)** is on. It is not written to disk. A restart, or turning the option off, leaves it empty. The same query is `GET /api/v1/debug/logs` (capability `log_history`). For the last 60 seconds, set `since` to the current UTC time minus 60 seconds.

The gateway first replays the matching lines, then sends:

```json
{"type": "logs_subscribed", "min_level": "warning", "since": "2026-10-08T12:00:00.000Z", "buffered": 12}
```

`since` is `null` when the request omitted it. `buffered` is the number of replayed lines. Live lines after this frame still follow `min_level` only; `since` does not hide new lines.

Live lines follow, only to this subscriber:

```json
{
  "type": "log",
  "ts": "2026-06-15T11:42:00.123Z",
  "level": "debug",
  "logger": "gateway.udp_bus",
  "message": "TX keepalive"
}
```

A client that did not subscribe, including the companion, gets none of these. WebSocket-library loggers (`aiohttp`, `websockets`) are not forwarded.

If the client falls behind, lines are dropped and the gateway sends `log_dropped` instead of waiting:

```json
{"type": "log_dropped", "count": 15}
```

That drop never blocks commands or `state_changed` for this or any other client.

### `unsubscribe_logs`

```json
{"type": "unsubscribe_logs"}
```

Reply: `{"type": "logs_unsubscribed"}`. A temporary level requested by this client is dropped. If that was the most verbose active request, the next one applies, or the configured level returns.

### `set_log_level` -- temporary level

```json
{"type": "set_log_level", "level": "debug", "ttl": 900}
```

`ttl` is required (integer seconds, 1–3600). The level applies to the whole gateway, so debug also fills the add-on log, and raw UDP TX/RX lines show up within seconds without a restart. It is not saved in add-on options.

Reply:

```json
{"type": "log_level", "ok": true, "level": "debug", "ttl": 900, "effective_level": "debug"}
```

Several clients can request different levels at once. The most verbose request wins. Each has its own `ttl`. When one expires, or that client unsubscribes or disconnects, the next active request applies. The applied level stays at least as verbose as the configured baseline. REST level changes use the same rule and last until their own `ttl` even if no WebSocket client is subscribed.

More than 10 level changes in 60 seconds from one client are refused:

```json
{"type": "error", "error": "log_level_rate_limited", "message": "Too many log level changes. Wait and try again."}
```

`invalid_log_level` and `invalid_ttl` use the same `type: error` shape.

Token- and password-like values in `message` are replaced with `[redacted]`. While the option is on, anyone on the LAN who can open this WebSocket can read logs and change the level.

### `subscribe_udp_frames` -- live field-bus frames

```json
{"type": "subscribe_udp_frames"}
```

Reply: `{"type": "udp_frames_subscribed"}`. After that, each payload this gateway sends or receives on the field bus is one event, only for subscribers:

```json
{
  "type": "udp_frame",
  "ts": "2026-06-15T11:42:00.123Z",
  "direction": "tx",
  "src": "gateway",
  "src_port": 1001,
  "dst": "module",
  "dst_port": 1001,
  "hex": "533030303031303030",
  "decoded": {
    "dialect_id": "relay.torhout.command_reply",
    "family": "relay_command_reply"
  },
  "dialect_id": "relay.torhout.command_reply"
}
```

`direction` is `tx` or `rx`. `src` and `dst` are the host addresses on that hop. `hex` is the payload. `decoded` and `dialect_id` are present when a known payload decoder matches, otherwise `null`. Relay commands such as `S0500` use `relay.kessel-lo.command`. Status `0100`/`0000` uses `relay.kessel-lo.status_reply`. Status `0115`/`0015` uses `relay.torhout.status_reply`. The gateway only sees its own traffic, not frames between other devices.

A client that falls behind gets:

```json
{"type": "udp_frame_dropped", "dropped": 15}
```

`dropped` is how many frames were discarded for that client. The bus and other WebSocket clients keep going. There is no replay buffer: subscription starts at the next frame.

### `unsubscribe_udp_frames`

```json
{"type": "unsubscribe_udp_frames"}
```

Reply: `{"type": "udp_frames_unsubscribed"}`.

### `raw_send` -- one payload and its reply window

Same body as `POST /api/v1/debug/raw-send`. See [rest.md](rest.md).

```json
{"type": "raw_send", "module_ip": "192.0.2.10", "payload_hex": "5030303030", "window_ms": 2000}
```

Reply: `{"type": "raw_send_result", "ok": true, "schema_version": 2, "sent_hex": "5030303030", "module_ip": "192.0.2.10", "port": 1001, "window_ms": 2000, "replies": [], "truncated": false}`.

Errors use `{"type": "error", "error": "<code>", "message": "..."}`. While remote debugging is off, `error` is `remote_debugging_disabled`.

### `discover` -- force discovery sweep

Trigger the same ARP-first + HTTP discovery as `POST /api/v1/discover`. Ignores toggles.

```json
{"type": "discover"}
```

The gateway responds with a `discovery_completed` event (see below).

### `command` -- relay

```json
{"type": "command", "id": "10.10.1.30-0", "action": "ON"}
{"type": "command", "id": "10.10.1.30-0", "action": "OFF"}
{"type": "command", "id": "10.10.1.30-0", "action": "PULSE"}
```

### `command` -- dimmer

```json
{"type": "command", "id": "10.10.1.40-0", "action": "DIM", "value": 75}
{"type": "command", "id": "10.10.1.40-0", "action": "DIM", "value": 75, "fade": 30}
{"type": "command", "id": "10.10.1.40-0", "action": "ON"}
{"type": "command", "id": "10.10.1.40-0", "action": "OFF"}
{"type": "command", "id": "10.10.1.40-0", "action": "TOGGLE"}
{"type": "command", "id": "10.10.1.40-0", "action": "DIM_START"}
{"type": "command", "id": "10.10.1.40-0", "action": "DIM_STOP"}
```

`DIM` takes `value` 0–100. `0` and `OFF` send `C<ch>001<fade>`. `ON` is 100 % (`S<ch>991<fade>`). `TOGGLE` is `T<ch>991001` (last stored level). `DIM_START` is `D<ch>001003` and does not wait for a reply. `DIM_STOP` is `D<ch>001000`.

`fade` is optional on `DIM`, `ON`, and `OFF`. Omit it or send `0` for an instant change. `1`–`255` lengthens the ramp. A value below 0, above 255, or not an integer is rejected and not sent. `command_result` is then `ok: false` with `error` `fade must be an integer from 0 to 255`. The REST call for the same body is `400` `invalid_fade` with that message. About 0.2 s per unit is an estimate (16 Oct 2026); the exact scale, mid levels, and the meaning of the leading `1` are unmeasured. The module reports the end level immediately, so state runs ahead of the lamp. After a dimmer command the gateway reads the real level back once the ramp should be over (about 1 s after an instant change, about 5 s after `TOGGLE`, about 10 s at fade 30) and sends `state_changed` when it differs from what the module answered. Dimmers of reply family `15` and `31` do not act on fade `000`; the gateway sends `001` there instead of `0`. `fade` is ignored on `TOGGLE`, `DIM_START`, and `DIM_STOP`.

---

## Gateway -> Client ack

### `command_result`

`ok` means the gateway sent the command. `module_confirmed` is whether a field-bus reply arrived inside the reply window. No reply is still `ok: true` with `module_confirmed: false`. `confirm_ms` is the milliseconds until that reply, or `null`. `reported` is the decoded `state` and/or `level_percent`, or `null`. `DIM_START` does not wait, so `module_confirmed` is false and `confirm_ms` is null.

```json
{"type": "command_result", "id": "192.0.2.10-0", "ok": true, "error": null, "module_confirmed": true, "confirm_ms": 42, "reported": {"state": "on"}}
{"type": "command_result", "id": "192.0.2.10-0", "ok": true, "error": null, "module_confirmed": false, "confirm_ms": null, "reported": null}
{"type": "command_result", "id": "192.0.2.99-0", "ok": false, "error": "unknown or invalid entity_id: 192.0.2.99-0", "module_confirmed": false, "confirm_ms": null, "reported": null}
```

---

## Saved example messages in PAW

Save these as **example messages** on the `/ws` WebSocket request for quick reuse:

**Relay ON:**
```json
{"type": "command", "id": "10.10.1.30-0", "action": "ON"}
```

**Relay OFF:**
```json
{"type": "command", "id": "10.10.1.30-0", "action": "OFF"}
```

**Dimmer DIM 75 (instant):**
```json
{"type": "command", "id": "10.10.1.40-0", "action": "DIM", "value": 75}
```

**Dimmer DIM 75 with fade 30:**
```json
{"type": "command", "id": "10.10.1.40-0", "action": "DIM", "value": 75, "fade": 30}
```

---

## Device ID format

All `id` values use `{module_ip}-{channel}` (e.g. `10.10.1.30-0`) or a custom slug (e.g. `keuken-led`). The device type is resolved server-side from `devices.json` and is never part of the client-supplied ID. This prevents clients from spoofing device type (e.g. sending a DIM command to a relay module).

The `module_id` field on each device contains the stable MAC of the parent module. Use `module_id` to group devices by module or join with the `modules[]` list. Use `module_ip` for display; it can change if the module receives a new DHCP address.

---

## Routing button events to HA entities

`button_event.id` is the canonical hardware hex ID from the IP1100PoE (8 lowercase hex characters, e.g. `2f8185df`). The companion routes these to Home Assistant `event.<hardware_id>` entities via the `ipbuilding-gateway-ha` integration, then exposes `single_pressed` / `double_pressed` / `triple_pressed` / `long_pressed` device triggers in the automation editor for each physical button. The HA / Matter standard event types are also forwarded in `event_data` (`press_start`, `press_end`, `long_press_start`, `multi_press_end`).

See [ARCHITECTURE.md -- section 6](../../ARCHITECTURE.md#6-northbound-protocol-websocket) for the full sequence diagram and [`coordinator.py`](https://github.com/markminnoye/ha-ipbuilding-gateway/blob/main/custom_components/ha_ipbuilding_gateway/coordinator.py) in the companion repo for how button events are dispatched in HA.
