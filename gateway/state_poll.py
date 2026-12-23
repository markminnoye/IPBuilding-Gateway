"""Field-bus state poll — seed device registry on startup.

Relay modules expose live channel state via on-demand UDP status reads
``I<CH>00`` → ``I000<CH><state>`` (IPBox cold-boot sweep, RE 2026-06-12).
Dimmer modules expose per-channel level via ``I{ch}000000`` →
``I0154{ch}{vv}`` (RE 2026-08-05).

Called once at gateway startup (and after discovery populates devices.json)
so the first REST/WS snapshot reflects real actuator channel state.  No
callbacks are fired: state-changed subscribers are wired in later when the
gateway API is created.

Relay state can change without the gateway seeing a reply: an input module
switches a relay peer-to-peer from its autonomy table (input → relay, hub
absent), and the relay answers the input module, not the gateway.  The relay
keepalive ``P0000`` carries no channel state.  The same holds for dimmers
(input → dimmer ``T``/``D`` frames, capture 2026-06-22).
:class:`ActuatorStateRefresher` therefore repeats both reads periodically,
and right after a wall-button event reads the outputs that button drives
(``func1``/``func2`` in the input module's ``getButtons``), firing
state-changed callbacks for any channel that differs.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import Any, Callable, Collection, Iterable

from gateway.device_registry import DeviceRegistry
from gateway.button_id import canonical_button_id
from gateway.installation import InstallationConfig
from gateway.payloads.dimmer import decode_dimmer_payload, encode_dimmer_status_poll
from gateway.payloads.relay import decode_relay_payload, encode_relay_status_poll
from gateway.types import DeviceKey, DeviceType
from gateway.udp_bus import UDPBus, format_payload

log = logging.getLogger(__name__)

# Wait before the second attempt when a readback got no usable reply.
_READBACK_RETRY_S = 5.0


def _relay_status_predicate(
    expected_channel: int,
) -> Callable[[bytes], bool]:
    """Return a predicate matching relay_status for one channel."""

    def _match(data: bytes) -> bool:
        parsed = decode_relay_payload(data)
        if not parsed or parsed.get("family") != "relay_status":
            return False
        return parsed.get("channel") == expected_channel

    return _match


def _dimmer_status_predicate(
    expected_channel: int,
) -> Callable[[bytes], bool]:
    """Return a predicate matching dimmer_status_reply for one channel."""

    def _match(data: bytes) -> bool:
        parsed = decode_dimmer_payload(data)
        if not parsed or parsed.get("family") != "dimmer_status_reply":
            return False
        return parsed.get("channel") == expected_channel

    return _match


async def sweep_relay_states(
    bus: UDPBus,
    registry: DeviceRegistry,
    installation: InstallationConfig,
    *,
    inter_query_delay_s: float = 0.09,
    reply_timeout_ms: int | None = None,
    notify: bool = False,
    targets: Collection[tuple[str, int]] | None = None,
) -> int:
    """Poll relay channel state over UDP and seed the registry.

    Sends ``I<CH>00`` for each **active** relay channel in
    ``devices.json``.  Inactive slots are skipped.  Failures are logged at WARNING and treated as zero
    for that channel — a stale empty registry is preferable to a startup
    crash.

    With ``notify=False`` (startup) the registry is seeded silently.  With
    ``notify=True`` (periodic refresh) a channel whose state differs fires
    the registry's state-changed callbacks.  Modules whose status is held
    (raw-send debug window) are skipped, and replies received during a hold
    are not applied.

    ``targets`` limits the read to these ``(module_ip, channel)`` pairs
    (used after a wall-button event); ``None`` reads every active channel.

    Returns the total number of channels read.
    """
    updated = 0
    relay_modules = [
        mc for mc in installation.modules if mc.type == DeviceType.RELAY
    ]
    if not relay_modules:
        return 0

    for mc in relay_modules:
        for ch in mc.channels:
            if not ch.active:
                continue
            if targets is not None and (mc.ip, ch.ch) not in targets:
                continue
            if notify and bus.status_held(mc.ip):
                log.debug("Relay status refresh %s: status held — skipped", mc.ip)
                break
            channel = ch.ch
            payload = encode_relay_status_poll(channel)
            after_ts = time.monotonic()
            log.debug("TX %s status-poll %s", mc.ip, format_payload(payload))
            try:
                await bus.send_command(mc.ip, payload)
                pkt = await bus.correlate_reply(
                    module_ip=mc.ip,
                    after_ts=after_ts,
                    timeout_ms=reply_timeout_ms,
                    predicate=_relay_status_predicate(channel),
                )
            except Exception:
                log.warning(
                    "Relay status poll %s ch%d failed",
                    mc.ip,
                    channel,
                    exc_info=True,
                )
                if inter_query_delay_s > 0:
                    await asyncio.sleep(inter_query_delay_s)
                continue

            if pkt is None:
                log.warning(
                    "Relay status poll %s ch%d: no reply within timeout",
                    mc.ip,
                    channel,
                )
                if inter_query_delay_s > 0:
                    await asyncio.sleep(inter_query_delay_s)
                continue

            parsed = decode_relay_payload(pkt.data)
            if not parsed or parsed.get("family") != "relay_status":
                log.warning(
                    "Relay status poll %s ch%d: unexpected reply %r",
                    mc.ip,
                    channel,
                    pkt.data,
                )
                if inter_query_delay_s > 0:
                    await asyncio.sleep(inter_query_delay_s)
                continue

            key = DeviceKey(DeviceType.RELAY, mc.ip, channel)
            state_code = parsed.get("state_code", "")
            log.debug("RX %s status-poll %s", mc.ip, format_payload(pkt.data))
            if notify:
                if getattr(pkt, "ignore_state", False):
                    if inter_query_delay_s > 0:
                        await asyncio.sleep(inter_query_delay_s)
                    continue
                registry.update_relay_state(key, parsed["state"], state_code)
                updated += 1
            else:
                registry.seed_relay_state(key, parsed["state"], state_code)
                updated += 1
                log.info(
                    "Relay status poll %s ch%d: seeded %s (state_code=%s)",
                    mc.ip,
                    channel,
                    parsed["state"],
                    state_code,
                )

            if inter_query_delay_s > 0:
                await asyncio.sleep(inter_query_delay_s)

    if updated and not notify:
        log.info("Registry seeded from relay status poll (%d channel updates)", updated)
    return updated


async def sweep_dimmer_states(
    bus: UDPBus,
    registry: DeviceRegistry,
    installation: InstallationConfig,
    *,
    inter_query_delay_s: float = 0.09,
    reply_timeout_ms: int | None = None,
    notify: bool = False,
    targets: Collection[tuple[str, int]] | None = None,
) -> int:
    """Poll dimmer channel levels over UDP and seed the registry.

    Sends ``I{ch}000000`` for each **active** dimmer channel in
    ``devices.json``.  Inactive slots are skipped.  Failures are logged at
    WARNING — a stale empty registry is preferable to a startup crash.

    ``notify`` works as in :func:`sweep_relay_states`: silent seed at
    startup, state-changed callbacks for changed levels on a refresh, held
    modules skipped.  ``targets`` works as in :func:`sweep_relay_states`.

    Returns the total number of channels read.
    """
    updated = 0
    dimmer_modules = [
        mc for mc in installation.modules if mc.type == DeviceType.DIMMER
    ]
    if not dimmer_modules:
        return 0

    for mc in dimmer_modules:
        for ch in mc.channels:
            if not ch.active:
                continue
            if targets is not None and (mc.ip, ch.ch) not in targets:
                continue
            if notify and bus.status_held(mc.ip):
                log.debug("Dimmer status refresh %s: status held — skipped", mc.ip)
                break
            channel = ch.ch
            try:
                payload = encode_dimmer_status_poll(channel)
            except ValueError:
                log.warning(
                    "Dimmer status poll %s: invalid channel %d — skipped",
                    mc.ip,
                    channel,
                )
                continue
            after_ts = time.monotonic()
            log.debug("TX %s status-poll %s", mc.ip, format_payload(payload))
            try:
                await bus.send_command(mc.ip, payload)
                pkt = await bus.correlate_reply(
                    module_ip=mc.ip,
                    after_ts=after_ts,
                    timeout_ms=reply_timeout_ms,
                    predicate=_dimmer_status_predicate(channel),
                )
            except Exception:
                log.warning(
                    "Dimmer status poll %s ch%d failed",
                    mc.ip,
                    channel,
                    exc_info=True,
                )
                if inter_query_delay_s > 0:
                    await asyncio.sleep(inter_query_delay_s)
                continue

            if pkt is None:
                log.warning(
                    "Dimmer status poll %s ch%d: no reply within timeout",
                    mc.ip,
                    channel,
                )
                if inter_query_delay_s > 0:
                    await asyncio.sleep(inter_query_delay_s)
                continue

            parsed = decode_dimmer_payload(pkt.data)
            if (
                not parsed
                or parsed.get("family") != "dimmer_status_reply"
                or parsed.get("level_percent") is None
            ):
                log.warning(
                    "Dimmer status poll %s ch%d: unexpected reply %r",
                    mc.ip,
                    channel,
                    pkt.data,
                )
                if inter_query_delay_s > 0:
                    await asyncio.sleep(inter_query_delay_s)
                continue

            key = DeviceKey(DeviceType.DIMMER, mc.ip, channel)
            log.debug("RX %s status-poll %s", mc.ip, format_payload(pkt.data))
            if notify:
                if getattr(pkt, "ignore_state", False):
                    if inter_query_delay_s > 0:
                        await asyncio.sleep(inter_query_delay_s)
                    continue
                registry.update_dimmer_state(
                    key,
                    parsed["level_percent"],
                    parsed.get("internal_value_code", ""),
                )
                updated += 1
            else:
                registry.seed_dimmer_state(
                    key,
                    parsed["level_percent"],
                    parsed.get("internal_value_code", ""),
                )
                updated += 1
                log.info(
                    "Dimmer status poll %s ch%d: seeded %s%%",
                    mc.ip,
                    channel,
                    parsed["level_percent"],
                )

            if inter_query_delay_s > 0:
                await asyncio.sleep(inter_query_delay_s)

    if updated and not notify:
        log.info("Registry seeded from dimmer status poll (%d channel updates)", updated)
    return updated


def dimmer_settle_s(fade: int) -> float:
    """Seconds after a dimmer command until its level is read back.

    A ramp takes up to ``3.8 + 0.17 × fade`` seconds for 100→0 % (calibration
    2026-11-15). It is not known whether a status query during a ramp returns
    the target or the level on the way, so the read waits until the ramp is
    over, plus one second.
    """
    ramp = 3.8 + 0.17 * fade if fade > 0 else 0.0
    return ramp + 1.0


def button_output_targets(
    buttons: Iterable[dict[str, Any]] | None,
    button_id: str,
    input_ip: str,
) -> set[tuple[str, int]]:
    """Return the ``(module_ip, channel)`` outputs a wall button drives.

    Reads ``func1`` (press) and ``func2`` (long press) of the matching
    ``getButtons`` entry.  ``func.ip`` is the last octet of the target
    module; the first three octets come from the input module's own IP.
    Buttons without targets, or not found, give an empty set.
    """
    wanted = canonical_button_id(button_id)
    if not wanted or not buttons:
        return set()
    prefix = input_ip.rsplit(".", 1)[0]
    out: set[tuple[str, int]] = set()
    for entry in buttons:
        if canonical_button_id(str(entry.get("id") or "")) != wanted:
            continue
        for fname in ("func1", "func2"):
            func = entry.get(fname)
            if not isinstance(func, dict):
                continue
            ip, ch = func.get("ip"), func.get("ch")
            try:
                octet, channel = int(ip), int(ch)
            except (TypeError, ValueError):
                continue
            out.add((f"{prefix}.{octet}", channel))
    return out


class ActuatorStateRefresher:
    """Keep relay and dimmer state in the registry in step with the modules.

    Repeats :func:`sweep_relay_states` (``I<CH>00``) and
    :func:`sweep_dimmer_states` (``I{ch}000000``) every ``interval_s``
    seconds.  :meth:`request_channels` (called on wall-button events, which
    may have switched an output peer-to-peer) reads only the given
    channels, ``after_event_delay_s`` seconds later (default 0: at once).
    :meth:`request_refresh` schedules a full sweep the same way.
    :meth:`dimmer_commanded` reads one dimmer channel back once a command
    should have finished: a dimmer answers with the target level at once,
    also when it does not execute the command (SR-198).  Reads
    never overlap.  Channel changes reach subscribers through the
    registry's state-changed callbacks.
    """

    def __init__(
        self,
        bus: UDPBus,
        registry: DeviceRegistry,
        get_installation: Callable[[], InstallationConfig | None],
        *,
        interval_s: float,
        after_event_delay_s: float = 0.0,
        reply_timeout_ms: int | None = None,
        inter_query_delay_s: float = 0.09,
    ) -> None:
        self._bus = bus
        self._registry = registry
        self._get_installation = get_installation
        self._interval_s = interval_s
        self._after_event_delay_s = after_event_delay_s
        self._reply_timeout_ms = reply_timeout_ms
        self._inter_query_delay_s = inter_query_delay_s
        self._lock = asyncio.Lock()
        self._periodic_task: asyncio.Task[None] | None = None
        self._pending_task: asyncio.Task[None] | None = None
        self._pending_waiting = False
        self._targeted_tasks: set[asyncio.Task[None]] = set()
        self._readback_tasks: dict[tuple[str, int], asyncio.Task[None]] = {}

    async def start(self) -> None:
        if self._interval_s > 0 and self._periodic_task is None:
            self._periodic_task = asyncio.create_task(self._periodic_loop())
            log.info("Relay/dimmer status refresh every %.0fs", self._interval_s)

    async def stop(self) -> None:
        for task in (
            self._periodic_task,
            self._pending_task,
            *self._targeted_tasks,
            *self._readback_tasks.values(),
        ):
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        self._periodic_task = None
        self._pending_task = None
        self._targeted_tasks.clear()
        self._readback_tasks.clear()

    def request_channels(self, targets: Collection[tuple[str, int]]) -> None:
        """Read only these ``(module_ip, channel)`` outputs, at once."""
        if self._after_event_delay_s < 0 or not targets:
            return
        task = asyncio.create_task(self._targeted_refresh(set(targets)))
        self._targeted_tasks.add(task)
        task.add_done_callback(self._targeted_tasks.discard)

    def dimmer_commanded(
        self, module_ip: str, channel: int, fade: int | None
    ) -> None:
        """Read a dimmer channel back once the command just sent has settled.

        A newer command on the same channel replaces a pending read. ``fade``
        ``None`` means the lamp keeps ramping until a stop command (hold
        start): the pending read is dropped and none is scheduled.
        """
        target = (module_ip, channel)
        pending = self._readback_tasks.pop(target, None)
        if pending is not None:
            pending.cancel()
        if fade is None:
            return
        task = asyncio.create_task(self._dimmer_readback(target, fade))
        self._readback_tasks[target] = task

    async def _dimmer_readback(self, target: tuple[str, int], fade: int) -> None:
        try:
            await asyncio.sleep(dimmer_settle_s(fade))
            if not await self.refresh_now({target}):
                await asyncio.sleep(_READBACK_RETRY_S)
                await self.refresh_now({target})
        except Exception:
            log.warning("Status read after dimmer command failed", exc_info=True)
        finally:
            if self._readback_tasks.get(target) is asyncio.current_task():
                del self._readback_tasks[target]

    def request_refresh(self) -> None:
        """Schedule one sweep after ``after_event_delay_s`` (debounced)."""
        if self._after_event_delay_s < 0:
            return
        if self._pending_task is not None and not self._pending_task.done():
            if not self._pending_waiting:
                # A sweep is already running; the lock queues one more.
                self._pending_waiting = True
                self._pending_task = asyncio.create_task(self._delayed_refresh())
                return
            self._pending_task.cancel()
        self._pending_waiting = True
        self._pending_task = asyncio.create_task(self._delayed_refresh())

    async def refresh_now(
        self, targets: Collection[tuple[str, int]] | None = None
    ) -> int:
        installation = self._get_installation()
        if installation is None:
            return 0
        async with self._lock:
            count = 0
            for sweep in (sweep_relay_states, sweep_dimmer_states):
                count += await sweep(
                    self._bus,
                    self._registry,
                    installation,
                    inter_query_delay_s=self._inter_query_delay_s,
                    reply_timeout_ms=self._reply_timeout_ms,
                    notify=True,
                    targets=targets,
                )
            return count

    async def _targeted_refresh(self, targets: set[tuple[str, int]]) -> None:
        if self._after_event_delay_s > 0:
            await asyncio.sleep(self._after_event_delay_s)
        try:
            await self.refresh_now(targets)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("Status read after button event failed", exc_info=True)

    async def _delayed_refresh(self) -> None:
        try:
            await asyncio.sleep(self._after_event_delay_s)
        finally:
            if asyncio.current_task() is self._pending_task:
                self._pending_waiting = False
        await self._safe_refresh("after button event")

    async def _periodic_loop(self) -> None:
        while True:
            await asyncio.sleep(self._interval_s)
            await self._safe_refresh("periodic")

    async def _safe_refresh(self, reason: str) -> None:
        try:
            await self.refresh_now()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("Relay/dimmer status refresh (%s) failed", reason, exc_info=True)


# Backward-compatible name (v1.9 develop, PR #54).
RelayStateRefresher = ActuatorStateRefresher
