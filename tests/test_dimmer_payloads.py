"""Tests for gateway.payloads.dimmer."""

import pytest

from gateway.models import DimmerCommand
from gateway.payloads.dialects import KESSEL_LO, LISSABON, TORHOUT
from gateway.payloads.dimmer import (
    decode_dimmer_payload,
    decode_dimmer_status,
    encode_dim_command,
    encode_dim_off,
    encode_dim_start,
    encode_dim_stop,
    encode_dim_toggle,
    dimmer_reply_for_channel,
    fade_for_family,
    encode_dimmer_status_poll,
)


def test_decode_dimmer_status_reply_30():
    payload = b"I0154030"
    result = decode_dimmer_status(payload)
    assert result is not None
    assert result.internal_value_code == "030"
    assert result.channel == 0
    assert result.level_percent == 30
    assert result.family_constant == "54"


def test_decode_dimmer_status_reply_99():
    result = decode_dimmer_status(b"I0154099")
    assert result.channel == 0
    assert result.level_percent == 100


def test_decode_dimmer_status_off():
    result = decode_dimmer_status(b"I0154000")
    assert result.channel == 0
    assert result.level_percent == 0


def test_decode_dimmer_status_channel_in_code():
    """The leading digit of the 3-digit code is the channel (not a percent).

    Regression: I0154130 must decode to channel 1 / level 30, NOT level 130.
    Ground truth: 2026-05-14 REST↔UDP correlation for Bureau dimmer (ch1).
    """
    r30 = decode_dimmer_status(b"I0154130")
    assert r30.channel == 1
    assert r30.level_percent == 30
    assert r30.internal_value_code == "130"
    assert r30.family_constant == "54"
    assert decode_dimmer_payload(b"I0154130")["dialect_id"] == KESSEL_LO.message_type("dimmer", "status_reply")

    r70 = decode_dimmer_status(b"I0154170")
    assert r70.channel == 1
    assert r70.level_percent == 70

    r100 = decode_dimmer_status(b"I0154199")
    assert r100.channel == 1
    assert r100.level_percent == 100


def test_decode_dimmer_idle_heartbeat():
    """I0154999 is an idle/poll heartbeat, not a channel setpoint."""
    parsed = decode_dimmer_payload(b"I0154999")
    assert parsed is not None
    assert parsed["family"] == "dimmer_poll"
    assert parsed["action"] == "idle"
    # decode_dimmer_status only returns set-point replies
    assert decode_dimmer_status(b"I0154999") is None


def test_encode_dim_command():
    """Default fade is 000 (instant)."""
    wire = encode_dim_command(DimmerCommand(channel=0, level=30))
    assert wire == b"S0301000"
    parsed = decode_dimmer_payload(wire)
    assert parsed["action"] == "set"
    assert parsed["channel"] == 0
    assert parsed["fade"] == 0


def test_encode_dim_command_explicit_fade():
    """Fade 30 is the three digits in ``S0301030``."""
    wire = encode_dim_command(DimmerCommand(channel=0, level=30), fade=30)
    assert wire == b"S0301030"
    assert decode_dimmer_payload(wire)["fade"] == 30
    full = encode_dim_command(DimmerCommand(channel=0, level=100), fade=30)
    assert full == b"S0991030"


def test_encode_dim_command_accepts_fade_bounds():
    """0 and 255 are valid. Outside that range is refused, not wrapped."""
    cmd = DimmerCommand(channel=0, level=99)
    assert encode_dim_command(cmd, fade=0) == b"S0991000"
    assert encode_dim_command(cmd, fade=255) == b"S0991255"
    for bad in (256, 300, -1):
        with pytest.raises(ValueError, match="0 to 255"):
            encode_dim_command(cmd, fade=bad)
    with pytest.raises(TypeError, match="0 to 255"):
        encode_dim_command(cmd, fade=True)


def test_encode_dim_off():
    """Default off is instant: ``C<ch>001000``."""
    assert encode_dim_off(1) == b"C1001000"
    assert encode_dim_off(0) == b"C0001000"
    assert encode_dim_off(0, fade=0) == b"C0001000"
    assert encode_dim_off(0, fade=30) == b"C0001030"
    assert encode_dim_off(0, fade=255) == b"C0001255"
    for bad in (256, 300, -1):
        with pytest.raises(ValueError, match="0 to 255"):
            encode_dim_off(0, fade=bad)
    with pytest.raises(TypeError, match="0 to 255"):
        encode_dim_off(0, fade="slow")


def test_torhout_dim_off_echo_decodes_as_zero_percent():
    """C<ch>001000 echo must land as 0% (cut + value 00, fade 000)."""
    parsed = decode_dimmer_payload(b"C1001000")
    assert parsed is not None
    assert parsed["family"] == "dimmer_command"
    assert parsed["channel"] == 1
    assert parsed["action"] == "off"
    assert parsed["level_percent"] == 0
    assert parsed["fade"] == 0


def test_decode_dimmer_command_off_placeholder_is_zero():
    """C{ch}991030 is OFF; 99 is a placeholder, not 100%. Fade 030 still decodes."""
    parsed = decode_dimmer_payload(b"C1991030")
    assert parsed is not None
    assert parsed["family"] == "dimmer_command"
    assert parsed["action"] == "off"
    assert parsed["channel"] == 1
    assert parsed["value_code"] == "99"
    assert parsed["level_percent"] == 0
    assert parsed["fade"] == 30


def test_decode_dimmer_command_accepts_any_three_digit_fade():
    """The decoder keeps the wire digits, including values the encoder will not send."""
    instant = decode_dimmer_payload(b"S0991000")
    assert instant is not None
    assert instant["fade"] == 0
    assert instant["level_percent"] == 100
    slow = decode_dimmer_payload(b"S0501010")
    assert slow is not None
    assert slow["channel"] == 0
    assert slow["level_percent"] == 50
    assert slow["fade"] == 10
    wrapped = decode_dimmer_payload(b"S0991999")
    assert wrapped is not None
    assert wrapped["fade"] == 999
    assert wrapped["level_percent"] == 100


def test_decode_torhout_dimmer_status_ch1_84():
    parsed = decode_dimmer_payload(b"I0115184")
    assert parsed is not None
    assert parsed["dialect_id"] == TORHOUT.message_type("dimmer", "status_reply")
    assert parsed["family"] == "dimmer_status_reply"
    assert parsed["family_constant"] == "15"
    assert parsed["channel"] == 1
    assert parsed["level_percent"] == 84


def test_decode_torhout_dimmer_status_ch0_100():
    result = decode_dimmer_status(b"I0115099")
    assert result is not None
    assert result.family_constant == "15"
    assert result.channel == 0
    assert result.level_percent == 100


def test_decode_torhout_dimmer_status_ch3_off():
    result = decode_dimmer_status(b"I0115300")
    assert result is not None
    assert result.channel == 3
    assert result.level_percent == 0


def test_decode_torhout_dimmer_idle_keepalive():
    """I0115000 is family-15 idle sentinel, not ch0 off."""
    parsed = decode_dimmer_payload(b"I0115000")
    assert parsed is not None
    assert parsed["family"] == "dimmer_poll"
    assert parsed["action"] == "idle"
    assert parsed["dialect_id"] == TORHOUT.message_type("dimmer", "idle_keepalive")
    assert "channel" not in parsed
    assert "level_percent" not in parsed
    assert decode_dimmer_status(b"I0115000") is None


def test_decode_family_31_status_ch1_full():
    """Issue #58: S1991030 → I0131199 (ch1 aan)."""
    parsed = decode_dimmer_payload(b"I0131199")
    assert parsed is not None
    assert parsed["dialect_id"] == LISSABON.message_type("dimmer", "status_reply")
    assert parsed["family"] == "dimmer_status_reply"
    assert parsed["family_constant"] == "31"
    assert parsed["channel"] == 1
    assert parsed["level_percent"] == 100


def test_decode_family_31_status_ch1_off():
    """Issue #58: C1001030 → I0131100 (ch1 uit)."""
    result = decode_dimmer_status(b"I0131100")
    assert result is not None
    assert result.family_constant == "31"
    assert result.channel == 1
    assert result.level_percent == 0


def test_decode_family_31_idle_keepalive():
    """Issue #58: I9900 → I0131999 is a keepalive, not channel 9."""
    parsed = decode_dimmer_payload(b"I0131999")
    assert parsed is not None
    assert parsed["family"] == "dimmer_poll"
    assert parsed["action"] == "idle"
    assert parsed["dialect_id"] == LISSABON.message_type("dimmer", "idle_keepalive")
    assert "channel" not in parsed
    assert decode_dimmer_status(b"I0131999") is None


def test_family_31_ch0_off_is_not_idle_sentinel():
    """Family 31 follows family 54: 000 is ch0 off, only 999 is idle."""
    result = decode_dimmer_status(b"I0131000")
    assert result is not None
    assert result.channel == 0
    assert result.level_percent == 0


@pytest.mark.parametrize("frame", [b"I0154950", b"I0131850", b"I0115999"])
def test_reply_for_channel_8_or_9_is_not_a_status(frame):
    """Dimmers have channels 0-7; a reply naming 8 or 9 must not create state."""
    assert decode_dimmer_payload(frame) is None
    assert decode_dimmer_status(frame) is None


def test_lab_dimmer_ch0_off_is_not_idle_sentinel():
    """I0154000 remains a valid lab ch0-off; 000 is not a global sentinel."""
    result = decode_dimmer_status(b"I0154000")
    assert result is not None
    assert result.channel == 0
    assert result.level_percent == 0
    assert result.family_constant == "54"


def test_encode_dimmer_status_poll_channel_zero():
    assert encode_dimmer_status_poll(0) == b"I0000000"


def test_encode_dimmer_status_poll_channel_two():
    assert encode_dimmer_status_poll(2) == b"I2000000"


def test_encode_dimmer_status_poll_invalid_channel():
    with pytest.raises(ValueError, match="0–7"):
        encode_dimmer_status_poll(8)
    with pytest.raises(ValueError, match="0–7"):
        encode_dimmer_status_poll(-1)


def test_decode_dimmer_status_poll_query():
    parsed = decode_dimmer_payload(b"I1000000")
    assert parsed is not None
    assert parsed["family"] == "dimmer_status_poll"
    assert parsed["channel"] == 1
    assert parsed["action"] == "status_query"


# --- Button / ramp dialect (downstream control) -----------------------------
# Wire-bytes match the 2026-06-22 p2p capture of IP1100PoE → IP0300PoE
# (`resources_and_docs/evidence/2026-06-22_dimmer_p2p_hold_dim_capture.md`).

def test_encode_dim_toggle():
    """``T<ch>991001`` — speed 001: family 31 does not act on 000 (SR-198)."""
    assert encode_dim_toggle(0) == b"T0991001"
    assert encode_dim_toggle(1) == b"T1991001"
    assert encode_dim_toggle(7) == b"T7991001"


@pytest.mark.parametrize(
    ("wire", "fade"), [(b"T1991000", 0), (b"T1991001", 1), (b"T1991030", 30)]
)
def test_decode_toggle_accepts_any_speed(wire: bytes, fade: int):
    parsed = decode_dimmer_payload(wire)
    assert parsed is not None
    assert parsed["family"] == "input_p2p_toggle"
    assert parsed["channel"] == 1
    assert parsed["fade"] == fade


@pytest.mark.parametrize(
    ("fade", "family", "expected"),
    [
        (0, "31", 1),
        (0, "15", 1),
        (0, "54", 0),
        (0, None, 0),
        (30, "31", 30),
        (255, "15", 255),
    ],
)
def test_fade_for_family(fade: int, family: str | None, expected: int):
    """Families 31 and 15 do not act on fade 000; 001 is the fastest they take."""
    assert fade_for_family(fade, family) == expected


@pytest.mark.parametrize(
    ("data", "accepted"),
    [
        (b"I0154280", True),
        (b"I0131299", True),
        (b"S2801030", True),  # family 15 echoes the command
        (b"I0154120", False),
        (b"C1001030", False),
        (b"something new", True),
    ],
)
def test_reply_for_another_channel_is_not_the_answer(data: bytes, accepted: bool):
    assert dimmer_reply_for_channel(2)(data) is accepted


@pytest.mark.parametrize("bad", [False, 0.0, "0", -1, 256])
def test_fade_for_family_leaves_invalid_values_for_the_encoder(bad):
    with pytest.raises((TypeError, ValueError)):
        encode_dim_off(1, fade_for_family(bad, "31"))


def test_encode_dim_start():
    """``D<ch>001003`` — hold start; module ramps and auto-reverses."""
    assert encode_dim_start(0) == b"D0001003"
    assert encode_dim_start(1) == b"D1001003"
    assert encode_dim_start(7) == b"D7001003"


def test_encode_dim_stop():
    """``D<ch>001000`` — hold stop; dimmer replies with ``I0154<ch><VV>``."""
    assert encode_dim_stop(0) == b"D0001000"
    assert encode_dim_stop(1) == b"D1001000"
    assert encode_dim_stop(7) == b"D7001000"
