"""Tests for gateway.state_poll — UDP actuator status sweeps at startup."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from gateway.config import GatewayConfig
from gateway.device_registry import DeviceKey, DeviceRegistry
from gateway.installation import InstallationConfig
from gateway.payloads.dimmer import encode_dimmer_status_poll
from gateway.payloads.relay import encode_relay_status_poll
from gateway.state_poll import sweep_dimmer_states, sweep_relay_states
from gateway.types import DeviceType
from gateway.udp_bus import UDPBus


def _make_installation(modules: list[dict[str, Any]]) -> InstallationConfig:
    return InstallationConfig._parse({"modules": modules})


class TestEncodeRelayStatusPoll:
    def test_channel_zero(self) -> None:
        assert encode_relay_status_poll(0) == b"I0000"

    def test_channel_eighteen(self) -> None:
        assert encode_relay_status_poll(18) == b"I1800"

    def test_channel_twenty_three(self) -> None:
        assert encode_relay_status_poll(23) == b"I2300"


class TestSweepRelayStates:
    @pytest.mark.asyncio
    async def test_no_relay_modules_returns_zero(self) -> None:
        registry = DeviceRegistry()
        bus = UDPBus(GatewayConfig(simulated_mode=True))
        await bus.start()
        try:
            inst = _make_installation([
                {
                    "ip": "10.10.1.50",
                    "type": "input",
                    "mac": "00:24:77:52:ad:aa",
                    "channels": [],
                },
            ])
            result = await sweep_relay_states(
                bus, registry, inst, inter_query_delay_s=0,
            )
            assert result == 0
        finally:
            await bus.stop()

    @pytest.mark.asyncio
    async def test_seeds_single_channel_without_callbacks(self) -> None:
        registry = DeviceRegistry()
        cb = MagicMock()
        registry.on_state_changed(cb)
        registry.register_module("10.10.1.30", DeviceType.RELAY)

        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=500))
        bus.register_simulated_reply(b"I1800", b"I000180100")
        await bus.start()
        try:
            inst = _make_installation([
                {
                    "ip": "10.10.1.30",
                    "type": "relay",
                    "mac": "00:24:77:52:ac:be",
                    "channels": [
                        {"ch": 18, "name": "Test", "active": True, "max_watt": 60},
                    ],
                },
            ])
            result = await sweep_relay_states(
                bus, registry, inst, inter_query_delay_s=0,
            )
            assert result == 1
            key = DeviceKey(DeviceType.RELAY, "10.10.1.30", 18)
            rs = registry.get_relay_state(key)
            assert rs is not None
            assert rs.state == "on"
            assert rs.state_code == "0100"
            cb.assert_not_called()
        finally:
            await bus.stop()

    @pytest.mark.asyncio
    async def test_timeout_leaves_channel_unknown(self) -> None:
        registry = DeviceRegistry()
        registry.register_module("10.10.1.30", DeviceType.RELAY)

        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=50))
        await bus.start()
        try:
            inst = _make_installation([
                {
                    "ip": "10.10.1.30",
                    "type": "relay",
                    "mac": "00:24:77:52:ac:be",
                    "channels": [
                        {"ch": 5, "name": "Timeout", "active": True, "max_watt": 60},
                    ],
                },
            ])
            result = await sweep_relay_states(
                bus, registry, inst, inter_query_delay_s=0, reply_timeout_ms=50,
            )
            assert result == 0
            key = DeviceKey(DeviceType.RELAY, "10.10.1.30", 5)
            assert registry.get_relay_state(key) is None
        finally:
            await bus.stop()

    @pytest.mark.asyncio
    async def test_multi_channel_sweep(self) -> None:
        registry = DeviceRegistry()
        registry.register_module("10.10.1.30", DeviceType.RELAY)

        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=500))
        bus.register_simulated_reply(b"I1700", b"I000170000")
        bus.register_simulated_reply(b"I1800", b"I000180100")
        await bus.start()
        try:
            inst = _make_installation([
                {
                    "ip": "10.10.1.30",
                    "type": "relay",
                    "mac": "00:24:77:52:ac:be",
                    "channels": [
                        {"ch": 17, "name": "A", "active": True, "max_watt": 60},
                        {"ch": 18, "name": "B", "active": True, "max_watt": 60},
                    ],
                },
            ])
            result = await sweep_relay_states(
                bus, registry, inst, inter_query_delay_s=0,
            )
            assert result == 2
            rs17 = registry.get_relay_state(
                DeviceKey(DeviceType.RELAY, "10.10.1.30", 17),
            )
            rs18 = registry.get_relay_state(
                DeviceKey(DeviceType.RELAY, "10.10.1.30", 18),
            )
            assert rs17 is not None and rs17.state == "off"
            assert rs18 is not None and rs18.state == "on"
        finally:
            await bus.stop()

    @pytest.mark.asyncio
    async def test_skips_inactive_channels(self) -> None:
        registry = DeviceRegistry()
        registry.register_module("10.10.1.30", DeviceType.RELAY)

        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=500))
        bus.register_simulated_reply(b"I0000", b"I000000100")
        bus.register_simulated_reply(b"I0100", b"I000100100")
        await bus.start()
        try:
            inst = _make_installation([
                {
                    "ip": "10.10.1.30",
                    "type": "relay",
                    "mac": "00:24:77:52:ac:be",
                    "channels": [
                        {"ch": 0, "name": "Active", "active": True, "max_watt": 60},
                        {"ch": 1, "name": "Ch 1", "active": False, "max_watt": 60},
                    ],
                },
            ])
            result = await sweep_relay_states(
                bus, registry, inst, inter_query_delay_s=0,
            )
            assert result == 1
            assert registry.get_relay_state(
                DeviceKey(DeviceType.RELAY, "10.10.1.30", 0),
            ) is not None
            assert registry.get_relay_state(
                DeviceKey(DeviceType.RELAY, "10.10.1.30", 1),
            ) is None
        finally:
            await bus.stop()

    @pytest.mark.asyncio
    async def test_wrong_channel_reply_not_accepted(self) -> None:
        """Reply for a different channel must not seed the queried channel."""
        registry = DeviceRegistry()
        registry.register_module("10.10.1.30", DeviceType.RELAY)

        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=50))
        # Query I1800 but simulated reply is for channel 19 only.
        bus.register_simulated_reply(b"I1800", b"I000190100")
        await bus.start()
        try:
            inst = _make_installation([
                {
                    "ip": "10.10.1.30",
                    "type": "relay",
                    "mac": "00:24:77:52:ac:be",
                    "channels": [
                        {"ch": 18, "name": "Mismatch", "active": True, "max_watt": 60},
                    ],
                },
            ])
            result = await sweep_relay_states(
                bus, registry, inst, inter_query_delay_s=0, reply_timeout_ms=50,
            )
            assert result == 0
            assert registry.get_relay_state(
                DeviceKey(DeviceType.RELAY, "10.10.1.30", 18),
            ) is None
        finally:
            await bus.stop()


class TestEncodeDimmerStatusPoll:
    def test_channel_zero(self) -> None:
        assert encode_dimmer_status_poll(0) == b"I0000000"

    def test_channel_two(self) -> None:
        assert encode_dimmer_status_poll(2) == b"I2000000"


class TestSweepDimmerStates:
    @pytest.mark.asyncio
    async def test_no_dimmer_modules_returns_zero(self) -> None:
        registry = DeviceRegistry()
        bus = UDPBus(GatewayConfig(simulated_mode=True))
        await bus.start()
        try:
            inst = _make_installation([
                {
                    "ip": "10.10.1.30",
                    "type": "relay",
                    "mac": "00:24:77:52:ac:be",
                    "channels": [],
                },
            ])
            result = await sweep_dimmer_states(
                bus, registry, inst, inter_query_delay_s=0,
            )
            assert result == 0
        finally:
            await bus.stop()

    @pytest.mark.asyncio
    async def test_seeds_single_channel_without_callbacks(self) -> None:
        registry = DeviceRegistry()
        cb = MagicMock()
        registry.on_state_changed(cb)
        registry.register_module("10.10.1.40", DeviceType.DIMMER)

        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=500))
        bus.register_simulated_reply(b"I2000000", b"I0154299")
        await bus.start()
        try:
            inst = _make_installation([
                {
                    "ip": "10.10.1.40",
                    "type": "dimmer",
                    "mac": "00:24:77:52:ad:01",
                    "channels": [
                        {"ch": 2, "name": "Test", "active": True, "max_watt": 100},
                    ],
                },
            ])
            result = await sweep_dimmer_states(
                bus, registry, inst, inter_query_delay_s=0,
            )
            assert result == 1
            key = DeviceKey(DeviceType.DIMMER, "10.10.1.40", 2)
            ds = registry.get_dimmer_state(key)
            assert ds is not None
            assert ds.level_percent == 100
            assert ds.internal_value_code == "299"
            cb.assert_not_called()
        finally:
            await bus.stop()

    @pytest.mark.asyncio
    async def test_timeout_leaves_channel_unknown(self) -> None:
        registry = DeviceRegistry()
        registry.register_module("10.10.1.40", DeviceType.DIMMER)

        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=50))
        await bus.start()
        try:
            inst = _make_installation([
                {
                    "ip": "10.10.1.40",
                    "type": "dimmer",
                    "mac": "00:24:77:52:ad:01",
                    "channels": [
                        {"ch": 1, "name": "Timeout", "active": True, "max_watt": 100},
                    ],
                },
            ])
            result = await sweep_dimmer_states(
                bus, registry, inst, inter_query_delay_s=0, reply_timeout_ms=50,
            )
            assert result == 0
            key = DeviceKey(DeviceType.DIMMER, "10.10.1.40", 1)
            assert registry.get_dimmer_state(key) is None
        finally:
            await bus.stop()

    @pytest.mark.asyncio
    async def test_multi_channel_sweep(self) -> None:
        registry = DeviceRegistry()
        registry.register_module("10.10.1.40", DeviceType.DIMMER)

        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=500))
        bus.register_simulated_reply(b"I0000000", b"I0154000")
        bus.register_simulated_reply(b"I2000000", b"I0154299")
        await bus.start()
        try:
            inst = _make_installation([
                {
                    "ip": "10.10.1.40",
                    "type": "dimmer",
                    "mac": "00:24:77:52:ad:01",
                    "channels": [
                        {"ch": 0, "name": "A", "active": True, "max_watt": 100},
                        {"ch": 2, "name": "B", "active": True, "max_watt": 100},
                    ],
                },
            ])
            result = await sweep_dimmer_states(
                bus, registry, inst, inter_query_delay_s=0,
            )
            assert result == 2
            ds0 = registry.get_dimmer_state(
                DeviceKey(DeviceType.DIMMER, "10.10.1.40", 0),
            )
            ds2 = registry.get_dimmer_state(
                DeviceKey(DeviceType.DIMMER, "10.10.1.40", 2),
            )
            assert ds0 is not None and ds0.level_percent == 0
            assert ds2 is not None and ds2.level_percent == 100
        finally:
            await bus.stop()

    @pytest.mark.asyncio
    async def test_skips_inactive_channels(self) -> None:
        registry = DeviceRegistry()
        registry.register_module("10.10.1.40", DeviceType.DIMMER)

        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=500))
        bus.register_simulated_reply(b"I0000000", b"I0154000")
        bus.register_simulated_reply(b"I1000000", b"I0154150")
        await bus.start()
        try:
            inst = _make_installation([
                {
                    "ip": "10.10.1.40",
                    "type": "dimmer",
                    "mac": "00:24:77:52:ad:01",
                    "channels": [
                        {"ch": 0, "name": "Active", "active": True, "max_watt": 100},
                        {"ch": 1, "name": "Ch 1", "active": False, "max_watt": 100},
                    ],
                },
            ])
            result = await sweep_dimmer_states(
                bus, registry, inst, inter_query_delay_s=0,
            )
            assert result == 1
            assert registry.get_dimmer_state(
                DeviceKey(DeviceType.DIMMER, "10.10.1.40", 0),
            ) is not None
            assert registry.get_dimmer_state(
                DeviceKey(DeviceType.DIMMER, "10.10.1.40", 1),
            ) is None
        finally:
            await bus.stop()

    @pytest.mark.asyncio
    async def test_wrong_channel_reply_not_accepted(self) -> None:
        """Reply for a different channel must not seed the queried channel."""
        registry = DeviceRegistry()
        registry.register_module("10.10.1.40", DeviceType.DIMMER)

        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=50))
        # Query I1000000 but simulated reply is for channel 0 only.
        bus.register_simulated_reply(b"I1000000", b"I0154000")
        await bus.start()
        try:
            inst = _make_installation([
                {
                    "ip": "10.10.1.40",
                    "type": "dimmer",
                    "mac": "00:24:77:52:ad:01",
                    "channels": [
                        {"ch": 1, "name": "Mismatch", "active": True, "max_watt": 100},
                    ],
                },
            ])
            result = await sweep_dimmer_states(
                bus, registry, inst, inter_query_delay_s=0, reply_timeout_ms=50,
            )
            assert result == 0
            assert registry.get_dimmer_state(
                DeviceKey(DeviceType.DIMMER, "10.10.1.40", 1),
            ) is None
        finally:
            await bus.stop()

    @pytest.mark.asyncio
    async def test_unknown_state_code_included_in_seed_log(
        self, caplog: pytest.LogCaptureFixture,
    ) -> None:
        registry = DeviceRegistry()
        registry.register_module("10.10.1.30", DeviceType.RELAY)

        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=500))
        bus.register_simulated_reply(b"I0000", b"I00000015")
        await bus.start()
        try:
            caplog.set_level("INFO")
            inst = _make_installation([
                {
                    "ip": "10.10.1.30",
                    "type": "relay",
                    "mac": "00:24:77:52:ac:be",
                    "channels": [
                        {"ch": 0, "name": "Toilet", "active": True, "max_watt": 60},
                    ],
                },
            ])
            result = await sweep_relay_states(
                bus, registry, inst, inter_query_delay_s=0,
            )
            assert result == 1
            key = DeviceKey(DeviceType.RELAY, "10.10.1.30", 0)
            rs = registry.get_relay_state(key)
            assert rs is not None
            assert rs.state == "off"
            assert rs.state_code == "0015"
            messages = " ".join(r.message for r in caplog.records)
            assert "state_code=0015" in messages
            assert "seeded off" in messages
            assert "unrecognized state_code=0015" not in messages
        finally:
            await bus.stop()

    @pytest.mark.asyncio
    async def test_unmatched_dimmer_reply_then_timeout(
        self, caplog: pytest.LogCaptureFixture,
    ) -> None:
        registry = DeviceRegistry()
        registry.register_module("10.10.1.40", DeviceType.DIMMER)

        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=50))
        bus.register_simulated_reply(b"I1000000", b"I0154999")
        await bus.start()
        try:
            caplog.set_level("DEBUG")
            inst = _make_installation([
                {
                    "ip": "10.10.1.40",
                    "type": "dimmer",
                    "mac": "00:24:77:52:ad:01",
                    "channels": [
                        {"ch": 1, "name": "Mismatch", "active": True, "max_watt": 100},
                    ],
                },
            ])
            result = await sweep_dimmer_states(
                bus, registry, inst, inter_query_delay_s=0, reply_timeout_ms=50,
            )
            assert result == 0
            messages = [r.message for r in caplog.records]
            assert any("unmatched reply from 10.10.1.40" in m for m in messages)
            assert any("I0154999" in m for m in messages)
            assert any("no reply within timeout" in m for m in messages)
        finally:
            await bus.stop()

    @pytest.mark.asyncio
    async def test_torhout_family_15_reply_seeds_channel_zero(self) -> None:
        """Golden vector: I0000000 → I0115099 seeds ch0 without timeout."""
        registry = DeviceRegistry()
        cb = MagicMock()
        registry.on_state_changed(cb)
        registry.register_module("10.10.1.42", DeviceType.DIMMER)

        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=500))
        bus.register_simulated_reply(b"I0000000", b"I0115099")
        await bus.start()
        try:
            inst = _make_installation([
                {
                    "ip": "10.10.1.42",
                    "type": "dimmer",
                    "mac": "00:24:77:52:ad:42",
                    "channels": [
                        {"ch": 0, "name": "Zithoek", "active": True, "max_watt": 100},
                    ],
                },
            ])
            result = await sweep_dimmer_states(
                bus, registry, inst, inter_query_delay_s=0,
            )
            assert result == 1
            key = DeviceKey(DeviceType.DIMMER, "10.10.1.42", 0)
            ds = registry.get_dimmer_state(key)
            assert ds is not None
            assert ds.level_percent == 100
            assert ds.internal_value_code == "099"
            cb.assert_not_called()
        finally:
            await bus.stop()


# ── Periodic relay refresh (stale state after peer-to-peer switching) ─────
#
# Live install 2026-12-03 (add-on v1.9.0): /api/v1/devices showed relay
# 10.10.1.30 ch18 and ch23 "on" while direct reads returned I000180000 and
# I000230000 (off). ch8/ch9 read I000080100/I000090100 (on, matching) and
# ch17 read I000170100 after it was switched on.  The gateway only read relay
# state at startup; an input module switching a relay peer-to-peer gets the
# relay's reply itself, so the gateway kept the old "on".

_LIVE_RELAY_IP = "10.10.1.30"
_LIVE_VECTORS = {
    8: (b"I0800", b"I000080100", "on"),
    9: (b"I0900", b"I000090100", "on"),
    17: (b"I1700", b"I000170100", "on"),
    18: (b"I1800", b"I000180000", "off"),
    23: (b"I2300", b"I000230000", "off"),
}


def _live_installation() -> InstallationConfig:
    return _make_installation([
        {
            "ip": _LIVE_RELAY_IP,
            "type": "relay",
            "mac": "00:24:77:52:ac:be",
            "channels": [
                {"ch": ch, "name": f"ch{ch}", "active": True, "max_watt": 60}
                for ch in _LIVE_VECTORS
            ],
        },
    ])


def _live_bus(*, wire_registry: DeviceRegistry | None = None) -> UDPBus:
    bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=200))
    for query, reply, _state in _LIVE_VECTORS.values():
        bus.register_simulated_reply(query, reply)
    if wire_registry is not None:
        bus.add_listener(wire_registry.handle_packet)
    return bus


def _stale_registry() -> DeviceRegistry:
    """Registry as the live gateway held it: ch17 off, ch18/ch23 stale on."""
    registry = DeviceRegistry()
    registry.register_module(_LIVE_RELAY_IP, DeviceType.RELAY)
    stale = {8: "0100", 9: "0100", 17: "0000", 18: "0100", 23: "0100"}
    for ch, code in stale.items():
        registry.seed_relay_state(
            DeviceKey(DeviceType.RELAY, _LIVE_RELAY_IP, ch),
            "on" if code == "0100" else "off",
            code,
        )
    return registry


class TestRelayRefresh:
    @pytest.mark.parametrize(
        ("reply", "channel", "state", "code"),
        [
            (b"I000180000", 18, "off", "0000"),
            (b"I000230000", 23, "off", "0000"),
            (b"I000080100", 8, "on", "0100"),
            (b"I000090100", 9, "on", "0100"),
            (b"I000170100", 17, "on", "0100"),
        ],
    )
    def test_live_reply_vectors_decode(
        self, reply: bytes, channel: int, state: str, code: str
    ) -> None:
        from gateway.payloads.relay import decode_relay_payload

        parsed = decode_relay_payload(reply)
        assert parsed is not None
        assert parsed["family"] == "relay_status"
        assert parsed["channel"] == channel
        assert parsed["state"] == state
        assert parsed["state_code"] == code

    @pytest.mark.asyncio
    async def test_notify_sweep_corrects_stale_channels_and_fires(self) -> None:
        registry = _stale_registry()
        changes: list[tuple[int, str, str]] = []
        registry.on_state_changed(
            lambda key, old, new: changes.append((key.channel, old.state, new.state))
        )
        bus = _live_bus()
        await bus.start()
        try:
            result = await sweep_relay_states(
                bus, registry, _live_installation(),
                inter_query_delay_s=0, notify=True,
            )
        finally:
            await bus.stop()

        assert result == len(_LIVE_VECTORS)
        for ch, (_q, _r, state) in _LIVE_VECTORS.items():
            rs = registry.get_relay_state(DeviceKey(DeviceType.RELAY, _LIVE_RELAY_IP, ch))
            assert rs is not None and rs.state == state, ch
        # Only channels that really changed are broadcast; ch8/ch9 match.
        assert sorted(changes) == [(17, "off", "on"), (18, "on", "off"), (23, "on", "off")]

    @pytest.mark.asyncio
    async def test_notify_sweep_with_registry_listener_fires_once(self) -> None:
        """In the gateway the registry also hears the reply as a bus listener."""
        registry = _stale_registry()
        changes: list[int] = []
        registry.on_state_changed(lambda key, old, new: changes.append(key.channel))
        bus = _live_bus(wire_registry=registry)
        await bus.start()
        try:
            await sweep_relay_states(
                bus, registry, _live_installation(),
                inter_query_delay_s=0, notify=True,
            )
        finally:
            await bus.stop()
        assert sorted(changes) == [17, 18, 23]

    @pytest.mark.asyncio
    async def test_notify_sweep_skips_held_module(self) -> None:
        import time

        registry = _stale_registry()
        cb = MagicMock()
        registry.on_state_changed(cb)
        bus = _live_bus()
        await bus.start()
        try:
            bus.hold_status(_LIVE_RELAY_IP, time.monotonic() + 30)
            result = await sweep_relay_states(
                bus, registry, _live_installation(),
                inter_query_delay_s=0, notify=True,
            )
        finally:
            await bus.stop()
        assert result == 0
        cb.assert_not_called()
        rs = registry.get_relay_state(DeviceKey(DeviceType.RELAY, _LIVE_RELAY_IP, 18))
        assert rs is not None and rs.state == "on"

    @pytest.mark.asyncio
    async def test_request_channels_reads_only_button_targets_at_once(self) -> None:
        import asyncio

        from gateway.state_poll import ActuatorStateRefresher

        registry = _stale_registry()
        changes: list[int] = []
        registry.on_state_changed(lambda key, old, new: changes.append(key.channel))
        bus = _live_bus()
        sent: list[bytes] = []
        orig_send = bus.send_command

        async def _spy(ip, payload, *a, **kw):
            sent.append(payload)
            return await orig_send(ip, payload, *a, **kw)

        bus.send_command = _spy  # type: ignore[method-assign]
        inst = _live_installation()
        refresher = ActuatorStateRefresher(
            bus, registry, lambda: inst, interval_s=0, inter_query_delay_s=0,
        )
        await bus.start()
        await refresher.start()
        try:
            # ch99 is not in devices.json and must not be queried.
            refresher.request_channels({(_LIVE_RELAY_IP, 18), (_LIVE_RELAY_IP, 99)})
            await asyncio.sleep(0.1)
        finally:
            await refresher.stop()
            await bus.stop()
        queries = {q for q, _r, _s in _LIVE_VECTORS.values()}
        assert [p for p in sent if p in queries] == [_LIVE_VECTORS[18][0]]
        assert changes == [18]

    @pytest.mark.asyncio
    async def test_request_channels_disabled_or_empty_is_noop(self) -> None:
        from gateway.state_poll import ActuatorStateRefresher

        bus = MagicMock()
        refresher = ActuatorStateRefresher(
            bus, DeviceRegistry(), lambda: _live_installation(),
            interval_s=0, after_event_delay_s=-1,
        )
        refresher.request_channels({(_LIVE_RELAY_IP, 18)})
        enabled = ActuatorStateRefresher(
            bus, DeviceRegistry(), lambda: _live_installation(), interval_s=0,
        )
        enabled.request_channels(set())
        assert not refresher._targeted_tasks and not enabled._targeted_tasks

    @pytest.mark.asyncio
    async def test_refresher_periodic(self) -> None:
        import asyncio

        from gateway.state_poll import RelayStateRefresher

        registry = _stale_registry()
        changes: list[int] = []
        registry.on_state_changed(lambda key, old, new: changes.append(key.channel))
        bus = _live_bus()
        inst = _live_installation()
        refresher = RelayStateRefresher(
            bus, registry, lambda: inst,
            interval_s=0.05, after_event_delay_s=-1, inter_query_delay_s=0,
        )
        await bus.start()
        await refresher.start()
        try:
            await asyncio.sleep(0.3)
        finally:
            await refresher.stop()
            await bus.stop()
        # Repeated sweeps broadcast each real change only once.
        assert sorted(changes) == [17, 18, 23]

    @pytest.mark.asyncio
    async def test_refresher_without_installation_is_noop(self) -> None:
        from gateway.state_poll import RelayStateRefresher

        refresher = RelayStateRefresher(
            _live_bus(), DeviceRegistry(), lambda: None, interval_s=0,
        )
        assert await refresher.refresh_now() == 0


# ── Dimmer refresh (input → dimmer peer-to-peer, capture 2026-06-22) ──────

_DIMMER_IP = "10.10.1.40"


def _dimmer_installation(channels: list[int]) -> InstallationConfig:
    return _make_installation([
        {
            "ip": _DIMMER_IP,
            "type": "dimmer",
            "mac": "00:24:77:52:ad:40",
            "channels": [
                {"ch": ch, "name": f"d{ch}", "active": True, "max_watt": 60}
                for ch in channels
            ],
        },
    ])


class TestDimmerRefresh:
    @pytest.mark.asyncio
    async def test_notify_sweep_corrects_stale_levels_and_fires(self) -> None:
        registry = DeviceRegistry()
        registry.register_module(_DIMMER_IP, DeviceType.DIMMER)
        # Gateway last saw ch0 at 100 % and ch2 off; a wall button changed both.
        registry.seed_dimmer_state(DeviceKey(DeviceType.DIMMER, _DIMMER_IP, 0), 100)
        registry.seed_dimmer_state(DeviceKey(DeviceType.DIMMER, _DIMMER_IP, 2), 0)
        changes: list[tuple[int, int | None, int | None]] = []
        registry.on_state_changed(
            lambda key, old, new: changes.append(
                (key.channel, old.level_percent, new.level_percent)
            )
        )
        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=200))
        bus.register_simulated_reply(b"I0000000", b"I0154000")
        bus.register_simulated_reply(b"I2000000", b"I0154299")
        await bus.start()
        try:
            result = await sweep_dimmer_states(
                bus, registry, _dimmer_installation([0, 2]),
                inter_query_delay_s=0, notify=True,
            )
        finally:
            await bus.stop()
        assert result == 2
        assert sorted(changes) == [(0, 100, 0), (2, 0, 100)]

    @pytest.mark.asyncio
    async def test_notify_sweep_unchanged_level_is_silent(self) -> None:
        registry = DeviceRegistry()
        registry.register_module(_DIMMER_IP, DeviceType.DIMMER)
        registry.seed_dimmer_state(DeviceKey(DeviceType.DIMMER, _DIMMER_IP, 2), 100)
        cb = MagicMock()
        registry.on_state_changed(cb)
        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=200))
        bus.register_simulated_reply(b"I2000000", b"I0154299")
        bus.add_listener(registry.handle_packet)
        await bus.start()
        try:
            await sweep_dimmer_states(
                bus, registry, _dimmer_installation([2]),
                inter_query_delay_s=0, notify=True,
            )
        finally:
            await bus.stop()
        cb.assert_not_called()

    @pytest.mark.asyncio
    async def test_notify_sweep_skips_held_dimmer(self) -> None:
        import time

        registry = DeviceRegistry()
        registry.register_module(_DIMMER_IP, DeviceType.DIMMER)
        registry.seed_dimmer_state(DeviceKey(DeviceType.DIMMER, _DIMMER_IP, 2), 0)
        cb = MagicMock()
        registry.on_state_changed(cb)
        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=200))
        bus.register_simulated_reply(b"I2000000", b"I0154299")
        await bus.start()
        try:
            bus.hold_status(_DIMMER_IP, time.monotonic() + 30)
            result = await sweep_dimmer_states(
                bus, registry, _dimmer_installation([2]),
                inter_query_delay_s=0, notify=True,
            )
        finally:
            await bus.stop()
        assert result == 0
        cb.assert_not_called()

    @pytest.mark.parametrize(
        ("fade", "seconds"), [(0, 1.0), (30, 9.9), (60, 15.0)]
    )
    def test_settle_time_covers_the_calibrated_ramp(
        self, fade: int, seconds: float
    ) -> None:
        """100→0 % took 9.0 s at fade 30 and 13.9 s at 60 (2026-11-15)."""
        from gateway.state_poll import dimmer_settle_s

        assert dimmer_settle_s(fade) == pytest.approx(seconds)

    @staticmethod
    async def _run_readback(monkeypatch, drive) -> tuple[list[bytes], int | None]:
        """Run ``drive`` on a refresher; settle time is 10 ms per fade unit."""
        import asyncio

        import gateway.state_poll as state_poll

        monkeypatch.setattr(state_poll, "dimmer_settle_s", lambda fade: fade / 100)
        registry = DeviceRegistry()
        registry.register_module(_DIMMER_IP, DeviceType.DIMMER)
        key = DeviceKey(DeviceType.DIMMER, _DIMMER_IP, 1)
        # The module answered a toggle with "off" but the lamp stayed on.
        registry.seed_dimmer_state(key, 0)
        bus = UDPBus(GatewayConfig(simulated_mode=True, reply_timeout_ms=200))
        bus.register_simulated_reply(b"I1000000", b"I0131199")
        sent: list[bytes] = []
        orig_send = bus.send_command

        async def _spy(ip, payload, *a, **kw):
            sent.append(payload)
            return await orig_send(ip, payload, *a, **kw)

        bus.send_command = _spy  # type: ignore[method-assign]
        inst = _dimmer_installation([1, 2])
        refresher = state_poll.ActuatorStateRefresher(
            bus, registry, lambda: inst, interval_s=0, inter_query_delay_s=0,
        )
        await bus.start()
        try:
            await drive(refresher)
            await asyncio.sleep(0.15)
        finally:
            await refresher.stop()
            await bus.stop()
        state = registry.get_dimmer_state(key)
        queries = [p for p in sent if p.endswith(b"000000")]
        return queries, state.level_percent if state else None

    @pytest.mark.asyncio
    async def test_command_readback_corrects_an_unexecuted_command(
        self, monkeypatch
    ) -> None:
        async def drive(refresher) -> None:
            refresher.dimmer_commanded(_DIMMER_IP, 1, 1)

        sent, level = await self._run_readback(monkeypatch, drive)
        assert sent == [b"I1000000"]
        assert level == 100

    @pytest.mark.asyncio
    async def test_readback_without_result_is_tried_once_more(
        self, monkeypatch
    ) -> None:
        import gateway.state_poll as state_poll

        monkeypatch.setattr(state_poll, "_READBACK_RETRY_S", 0.01)
        calls: list[object] = []

        async def drive(refresher) -> None:
            async def _nothing_read(targets=None) -> int:
                calls.append(targets)
                return 0

            monkeypatch.setattr(refresher, "refresh_now", _nothing_read)
            refresher.dimmer_commanded(_DIMMER_IP, 1, 1)

        await self._run_readback(monkeypatch, drive)
        assert calls == [{(_DIMMER_IP, 1)}] * 2

    @pytest.mark.asyncio
    async def test_new_command_replaces_the_pending_readback(
        self, monkeypatch
    ) -> None:
        async def drive(refresher) -> None:
            for _ in range(5):
                refresher.dimmer_commanded(_DIMMER_IP, 1, 3)

        sent, _ = await self._run_readback(monkeypatch, drive)
        assert sent == [b"I1000000"]

    @pytest.mark.asyncio
    async def test_hold_start_cancels_the_pending_readback(self, monkeypatch) -> None:
        async def drive(refresher) -> None:
            refresher.dimmer_commanded(_DIMMER_IP, 1, 3)
            refresher.dimmer_commanded(_DIMMER_IP, 1, None)

        sent, level = await self._run_readback(monkeypatch, drive)
        assert sent == []
        assert level == 0

    @pytest.mark.asyncio
    async def test_stop_cancels_pending_readbacks(self, monkeypatch) -> None:
        async def drive(refresher) -> None:
            refresher.dimmer_commanded(_DIMMER_IP, 1, 5)
            await refresher.stop()

        sent, _ = await self._run_readback(monkeypatch, drive)
        assert sent == []

    @pytest.mark.asyncio
    async def test_refresher_reads_relays_and_dimmers(self) -> None:
        from gateway.state_poll import ActuatorStateRefresher, RelayStateRefresher

        assert RelayStateRefresher is ActuatorStateRefresher
        registry = _stale_registry()
        registry.register_module(_DIMMER_IP, DeviceType.DIMMER)
        registry.seed_dimmer_state(DeviceKey(DeviceType.DIMMER, _DIMMER_IP, 2), 0)
        changes: list[tuple[str, int]] = []
        registry.on_state_changed(
            lambda key, old, new: changes.append((key.device_type.value, key.channel))
        )
        bus = _live_bus()
        bus.register_simulated_reply(b"I2000000", b"I0154299")
        inst = _make_installation([
            {
                "ip": _LIVE_RELAY_IP,
                "type": "relay",
                "mac": "00:24:77:52:ac:be",
                "channels": [
                    {"ch": ch, "name": f"ch{ch}", "active": True, "max_watt": 60}
                    for ch in _LIVE_VECTORS
                ],
            },
            {
                "ip": _DIMMER_IP,
                "type": "dimmer",
                "mac": "00:24:77:52:ad:40",
                "channels": [{"ch": 2, "name": "d2", "active": True, "max_watt": 60}],
            },
        ])
        refresher = ActuatorStateRefresher(
            bus, registry, lambda: inst, interval_s=0, inter_query_delay_s=0,
        )
        await bus.start()
        try:
            count = await refresher.refresh_now()
        finally:
            await bus.stop()
        assert count == len(_LIVE_VECTORS) + 1
        assert sorted(changes) == [
            ("dimmer", 2), ("relay", 17), ("relay", 18), ("relay", 23),
        ]


class TestButtonOutputTargets:
    _BUTTONS = [
        {
            "index": 0, "id": "2D2F8185190000DF", "descr": "Keuken",
            "func1": {"ip": 30, "ch": 18, "outType": 0, "action": 2},
            "func2": {"ip": 40, "ch": 2, "outType": 1, "action": 2},
        },
        {"index": 1, "id": "2D2F8185200000E0", "descr": "Leeg", "func1": None, "func2": None},
    ]

    def test_func1_and_func2_targets_from_wire_id(self) -> None:
        from gateway.state_poll import button_output_targets

        # UDP wire id (14 hex) of the first button.
        targets = button_output_targets(self._BUTTONS, "2f8185190000df", "10.10.1.50")
        assert targets == {("10.10.1.30", 18), ("10.10.1.40", 2)}

    def test_canonical_id_matches_too(self) -> None:
        from gateway.state_poll import button_output_targets

        assert button_output_targets(self._BUTTONS, "2f8185df", "10.10.1.50") == {
            ("10.10.1.30", 18), ("10.10.1.40", 2),
        }

    @pytest.mark.parametrize(
        ("buttons", "button_id"),
        [
            (None, "2f8185df"),
            ([], "2f8185df"),
            (_BUTTONS, "2f8185e0"),  # button without func1/func2
            (_BUTTONS, "deadbeef"),  # unknown button
            (_BUTTONS, ""),
        ],
    )
    def test_no_targets(self, buttons, button_id: str) -> None:
        from gateway.state_poll import button_output_targets

        assert button_output_targets(buttons, button_id, "10.10.1.50") == set()
