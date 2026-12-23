"""Dimmer UDP/1001 payload encoder/decoder.

Operator choice (aan/uit vs dim %): see
``resources_and_docs/2026-05-17_ipbuilding_fieldbus_capability_matrix.md``
§ "Dimmer: welk commando wanneer?".

## Hub→dimmer dialect (gateway sends this)

Command frames: ``<S|C><channel><value_code>1<fade>``

- ``S`` = set/dim to level, ``C`` = cut/off
- ``<channel>`` = single digit 0–7
- ``<value_code>`` = ``10``..``98`` for 10–98 %, ``99`` = 100 %, ``00`` = off
- ``1`` = fixed marker. What it means is unknown.
- ``<fade>`` = three digits. Valid range on the module is ``000``–``255``.
  ``000`` is instant. A larger value lengthens the ramp linearly at ~0.1 s per
  unit across the full 0–255 range (calibrated 2026-11-15 via 25 fps luma
  capture on IP0300PoE: fade 30 ≈ 3 s, 60 ≈ 6 s, 120 ≈ 12 s, 180 ≈ 17 s,
  255 ≈ 25 s; below ~1.4 s the LED driver minimum response dominates, and
  module dimMin/dimMax adds a proportional deadband at the start). The module
  answers at once with the end level, so a client can show the target while
  the lamp is still moving. A value above 255 wraps on the module (300 behaved
  as 44, 999 as 231). This encoder rejects a fade outside 0–255 so a wrapped
  value never reaches the wire. The gateway default is ``000`` (``S0991000`` /
  ``C0001000``). Older captures used fade ``030`` (``S0991030``), which ramps.

Reply frames are 8 ASCII bytes ``I0154<C><VV>`` where:

- ``<C>``   single channel digit (0-7), matching the commanded channel.
- ``<VV>``  2-digit value code: ``00`` = OFF, ``10``..``98`` = that percent,
           ``99`` = 100% (full).

The all-nines code ``999`` is an idle/poll heartbeat — it carries no channel
and no setpoint, so it must not be interpreted as a level.

On-demand per-channel status query (IPBox / IPBuilding 03.07 controle):
``I{ch}000000`` (8 ASCII bytes, channel digit 0–7) → reply ``I0154{ch}{vv}``.
Distinct from the 5-byte idle keepalive ``I9900`` (always ``I0154999``) and
from relay-style ``I<CH>00`` (no channel select on dimmer). Evidence:
``resources_and_docs/evidence/2026-08-05_dimmer_I_ch_000000_status_poll.md``.

Confirmed against the REST↔UDP correlation for the Bureau dimmer (ch1, comp
572): ``OFF→I0154100``, ``DIM 30→I0154130``, ``DIM 70→I0154170``,
``DIM 100→I0154199``, idle ``→I0154999``.  See
``resources_and_docs/evidence/2026-05-14_dimmer_rest_udp_timeline_writeup.md``.

### OFF encoding

Hub OFF is ``C<ch>001<fade>`` (cut with value ``00``) for every IP0300PoE
dimmer. The default fade is ``000`` (instant). Recent modules accept
``C<ch>991<fade>`` and ``C<ch>001<fade>`` the same way for the level; older
modules need ``00`` because ``C<ch>991…`` can land as full brightness. The
value field and the fade field are separate.

## Input-module→dimmer dialect (peer-to-peer)

The IP1100PoE input module sends commands **directly** to the IP0300PoE dimmer,
bypassing the hub entirely — the regular IPBox switch path. When the gateway
replaces the hub it becomes the source of these frames, so this dialect is both
**decoded** here (observability / passthrough logging) and **encoded** for
downstream button control (see ``encode_dim_toggle`` / ``encode_dim_start`` /
``encode_dim_stop`` and the ``TOGGLE`` / ``DIM_START`` / ``DIM_STOP`` API actions).

Command frames (the trailing digits of ``D`` are not a fade):

- ``T<channel><value>1<fade>`` — toggle (short press; module uses last-level
  memory). The input module sends ``000``. The gateway sends ``001``: family 31
  answers ``T…1000`` with the new level but does not switch the lamp (SR-198),
  while ``T…1001`` works there and on family 54. On family 54 ``030`` visibly
  delays the lamp, so these digits are a speed as well.
- ``D<channel><value>1003`` — dim hold start (auto-direction; no ack from dimmer)
- ``D<channel><value>1000`` — dim hold stop (dimmer replies ``I0154<ch><vv>``)

Hold = start/stop protocol: the dimmer ramps autonomously between the two
packets. Direction alternates internally on each successive hold — the same wire
payload serves dim-up and dim-down, and the value field is a fixed placeholder.
Evidence: ``resources_and_docs/evidence/2026-06-22_dimmer_p2p_hold_dim_capture.md``.
"""

from __future__ import annotations

import re
from typing import Any, Callable

from gateway.models import DimmerCommand, DimmerStatus
from gateway.payloads.dialects import KESSEL_LO, LISSABON, TORHOUT

# ``1`` + three fade digits. Any 000–999 is accepted so an echo still decodes.
# The encoder rejects a fade outside 000–255 and does not send it.
_DIMMER_CMD_RE = re.compile(
    r"^(?P<prefix>[SC])(?P<channel>\d)(?P<value>\d{2})1(?P<fade>\d{3})$"
)
_DIMMER_IDLE_RE = re.compile(r"^I9900$")
_DIMMER_STATUS_POLL_RE = re.compile(r"^I(?P<channel>[0-7])000000$")
_DIMMER_REPLY_RE = re.compile(r"^I01(?P<family>54|15|31)(?P<value_code>\d{3})$")

# Idle/poll heartbeat is family-scoped: 999 for reference family 54 and for
# family 31, 000 only for older-generation family 15. Do not treat 000 as a
# global sentinel — I0154000 is a valid reference-generation ch0-off.
# Family 31 comes from issue #58 (I0131199 on, I0131100 off, I0131999 on
# I9900); not yet confirmed with a capture of our own.
_DIMMER_IDLE_CODE_BY_FAMILY = {"54": "999", "15": "000", "31": "999"}
_DIMMER_STATUS_DIALECT_BY_FAMILY = {
    "54": KESSEL_LO.message_type("dimmer", "status_reply"),
    "15": TORHOUT.message_type("dimmer", "status_reply"),
    "31": LISSABON.message_type("dimmer", "status_reply"),
}
_DIMMER_IDLE_DIALECT_BY_FAMILY = {
    "54": KESSEL_LO.message_type("dimmer", "idle_keepalive"),
    "15": TORHOUT.message_type("dimmer", "idle_keepalive"),
    "31": LISSABON.message_type("dimmer", "idle_keepalive"),
}

# Hub OFF wire: C<ch>001<fade>, value 00 (reference generation, 2026-08-27).
# Default fade is 000. Older frames used 030.

# Input-module peer-to-peer dialect (IP1100PoE → IP0300PoE, observed only).
_INPUT_TOGGLE_RE = re.compile(
    r"^T(?P<channel>\d)(?P<dimmax>\d{2})1(?P<fade>\d{3})$"
)
_INPUT_DIM_START_RE = re.compile(r"^D(?P<channel>\d)(?P<dimmax>\d{2})1003$")
_INPUT_DIM_STOP_RE = re.compile(r"^D(?P<channel>\d)(?P<dimmax>\d{2})1000$")


def _percent_to_value_code(level: int) -> str:
    if level <= 0:
        return "00"
    if level >= 100:
        return "99"
    return f"{level:02d}"


def _value_code_to_percent(code: str) -> int | None:
    """Map a 2-digit value code to a percent.

    ``00`` = off (0%), ``99`` = full (100%), anything in between is the
    literal percent.
    """
    try:
        n = int(code)
    except ValueError:
        return None
    if n <= 0:
        return 0
    if n >= 99:
        return 100
    return n


def decode_dimmer_payload(data: bytes) -> dict[str, Any] | None:
    try:
        text = data.decode("ascii").strip()
    except UnicodeDecodeError:
        return None

    m = _DIMMER_REPLY_RE.match(text)
    if m:
        family = m.group("family")
        code = m.group("value_code")  # 3 digits: <channel><value_code>
        if code == _DIMMER_IDLE_CODE_BY_FAMILY.get(family):
            result = {
                "family": "dimmer_poll",
                "action": "idle",
                "family_constant": family,
                "internal_value_code": code,
                "raw": text,
            }
            dialect_id = _DIMMER_IDLE_DIALECT_BY_FAMILY.get(family)
            if dialect_id:
                result["dialect_id"] = dialect_id
            return result
        channel = int(code[0])
        if channel > 7:
            # Dimmers have channels 0-7 (as the status poll). The family's
            # idle code is matched above, so 8 or 9 here is not a channel.
            return None
        value_code = code[1:]
        return {
            "dialect_id": _DIMMER_STATUS_DIALECT_BY_FAMILY[family],
            "family": "dimmer_status_reply",
            "device_type": "01",
            "family_constant": family,
            "channel": channel,
            "internal_value_code": code,
            "value_code": value_code,
            "level_percent": _value_code_to_percent(value_code),
            "raw": text,
        }

    m = _DIMMER_CMD_RE.match(text)
    if m:
        prefix = m.group("prefix")
        value_code = m.group("value")
        # Prefix C means off regardless of the value field on the wire.
        level_percent = (
            0 if prefix == "C" else _value_code_to_percent(value_code)
        )
        return {
            "family": "dimmer_command",
            "action": "set" if prefix == "S" else "off",
            "channel": int(m.group("channel")),
            "value_code": value_code,
            "level_percent": level_percent,
            "fade": int(m.group("fade")),
            "raw": text,
        }

    if _DIMMER_IDLE_RE.match(text):
        return {"family": "dimmer_poll", "action": "idle", "raw": text}

    m = _DIMMER_STATUS_POLL_RE.match(text)
    if m:
        return {
            "family": "dimmer_status_poll",
            "action": "status_query",
            "channel": int(m.group("channel")),
            "direction": "hub_to_dimmer",
            "raw": text,
        }

    # Input-module peer-to-peer dialect — decoded for observability only.
    m = _INPUT_TOGGLE_RE.match(text)
    if m:
        return {
            "family": "input_p2p_toggle",
            "channel": int(m.group("channel")),
            "dimmax": int(m.group("dimmax")),
            "fade": int(m.group("fade")),
            "raw": text,
        }

    m = _INPUT_DIM_START_RE.match(text)
    if m:
        return {
            "family": "input_p2p_dim_start",
            "channel": int(m.group("channel")),
            "dimmax": int(m.group("dimmax")),
            "raw": text,
        }

    m = _INPUT_DIM_STOP_RE.match(text)
    if m:
        return {
            "family": "input_p2p_dim_stop",
            "channel": int(m.group("channel")),
            "dimmax": int(m.group("dimmax")),
            "raw": text,
        }

    return None


def decode_dimmer_status(data: bytes) -> DimmerStatus | None:
    parsed = decode_dimmer_payload(data)
    if not parsed or parsed.get("family") != "dimmer_status_reply":
        return None
    return DimmerStatus(
        channel=parsed.get("channel"),
        internal_value_code=parsed["internal_value_code"],
        level_percent=parsed.get("level_percent"),
        device_type=parsed.get("device_type", "01"),
        family_constant=parsed.get("family_constant", "54"),
    )


def dimmer_reply_for_channel(channel: int) -> Callable[[bytes], bool]:
    """Return a predicate for the reply to a command on ``channel``.

    Rejects a status reply or echo that names another channel, such as the
    answer to a level read that is under way. Anything else is accepted, so
    a reply format the gateway does not know still counts as an answer.
    """

    def _match(data: bytes) -> bool:
        parsed = decode_dimmer_payload(data)
        return not parsed or parsed.get("channel") in (None, channel)

    return _match


def encode_dimmer_status_poll(channel: int) -> bytes:
    """Encode hub→dimmer on-demand status read: ``I{ch}000000``.

    Reply is ``I0154{ch}{vv}`` with the live level for that channel.
    Channel must be 0–7. See RE evidence 2026-08-05.
    """
    if not 0 <= channel <= 7:
        raise ValueError(f"dimmer channel must be 0–7, got {channel}")
    return f"I{channel}000000".encode("ascii")


_FADE_ERROR = "fade must be an integer from 0 to 255"


def _fade_digits(fade: int) -> str:
    """Format a fade of 0–255 as three digits.

    A non-integer raises ``TypeError``. A value outside 0–255 raises
    ``ValueError``. The module wraps above 255, so an out-of-range fade is
    refused here and never put on the wire. ``bool`` is not an integer.
    """
    if isinstance(fade, bool) or not isinstance(fade, int):
        raise TypeError(_FADE_ERROR)
    if fade < 0 or fade > 255:
        raise ValueError(_FADE_ERROR)
    return f"{fade:03d}"


# Speed of the gateway's toggle, see the module docstring.
DIM_TOGGLE_FADE = 1

# These families acknowledge a frame with fade 000 but do not execute it.
_FADE_ZERO_IGNORED_FAMILIES = frozenset({"15", "31"})


def fade_for_family(fade: int, family: str | None) -> int:
    """Return ``fade``, raised from 0 to 1 for modules that ignore ``000``.

    ``family`` is the reply family the module was last seen with, ``None``
    when unknown. Anything but the integer 0 is returned unchanged, so an
    invalid fade is still rejected by the encoder.
    """
    if type(fade) is int and fade == 0 and family in _FADE_ZERO_IGNORED_FAMILIES:
        return 1
    return fade


def encode_dim_command(cmd: DimmerCommand, fade: int = 0) -> bytes:
    """Encode hub→dimmer DIM: ``S<ch><value_code>1<fade>``.

    ``fade`` defaults to 0 (instant, ``000``). Outside 0–255 raises ``ValueError``.
    """
    code = _percent_to_value_code(cmd.level)
    wire = f"S{cmd.channel}{code}1{_fade_digits(fade)}".encode("ascii")
    return wire


def encode_dim_off(channel: int, fade: int = 0) -> bytes:
    """Encode hub→dimmer OFF: ``C<ch>001<fade>``.

    ``fade`` defaults to 0 (instant, ``000``). Outside 0–255 raises ``ValueError``.
    Value ``00`` is the cut. It is not a fade.
    """
    return f"C{channel}001{_fade_digits(fade)}".encode("ascii")


def encode_dim_toggle(channel: int) -> bytes:
    """Encode hub→dimmer button toggle: T<ch>991001.

    Short-press semantics: the module flips between off and the last
    non-zero level stored in its local memory. The ``99`` value field is a
    fixed placeholder — the dimmer ignores it for this dialect and replies
    with ``I01<family><ch><VV>`` reporting the new level. That reply is the
    target, not proof that the lamp moved.
    """
    return f"T{channel}991{_fade_digits(DIM_TOGGLE_FADE)}".encode("ascii")


def encode_dim_start(channel: int) -> bytes:
    """Encode hub→dimmer hold-to-dim **start**: D<ch>001003.

    No reply is produced; the module begins ramping and reverses direction
    on each successive hold (it owns the direction state). The ``00`` value
    field is a fixed placeholder.
    """
    return f"D{channel}001003".encode("ascii")


def encode_dim_stop(channel: int) -> bytes:
    """Encode hub→dimmer hold-to-dim **stop**: D<ch>001000.

    Pauses the ramp started by :func:`encode_dim_start`; the dimmer replies
    with ``I0154<ch><VV>`` reporting the level reached when the stop landed.
    """
    return f"D{channel}001000".encode("ascii")


def apply_dim_gamma(ui_pct: int, gamma: float) -> int:
    """Map a UI percentage (0–100) to a bus percentage (0–100) via ``gamma``.

    ``0`` always maps to ``0`` and ``100`` to ``100``. Any positive ``ui_pct``
    clamps to at least ``1`` on the bus so low UI levels never turn the light off.
    """
    if ui_pct <= 0:
        return 0
    if ui_pct >= 100:
        return 100
    if gamma == 1.0:
        return int(ui_pct)
    mapped = round(100.0 * ((ui_pct / 100.0) ** gamma))
    return max(1, min(100, mapped))


def invert_dim_gamma(bus_pct: int, gamma: float) -> int:
    """Invert :func:`apply_dim_gamma`: map a bus percentage (0–100) back to UI %.

    Used on status updates (``I0154`` / snapshots) so UI sliders match the
    user-facing perceptual scale instead of jumping back to raw bus values.
    """
    if bus_pct <= 0:
        return 0
    if bus_pct >= 100:
        return 100
    if gamma == 1.0:
        return int(bus_pct)
    mapped = round(100.0 * ((bus_pct / 100.0) ** (1.0 / gamma)))
    return max(1, min(100, mapped))
