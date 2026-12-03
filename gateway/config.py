"""Gateway configuration from environment or defaults."""

from __future__ import annotations

import ipaddress
import logging
import os
from dataclasses import dataclass, field

from gateway.installation import InstallationConfig, InstallationError

log = logging.getLogger(__name__)

_LEGACY_HUB_ROLES = frozenset({"slave", "master"})


def _buttons_via_ha_from_env() -> bool:
    """Resolve GATEWAY_BUTTONS_VIA_HA, with legacy GATEWAY_HUB_ROLE fallback."""
    raw = os.getenv("GATEWAY_BUTTONS_VIA_HA")
    if raw is not None and raw.strip() != "":
        return raw.lower().strip() in ("1", "true", "yes")

    legacy = os.getenv("GATEWAY_HUB_ROLE")
    if legacy is None or legacy.strip() == "":
        return True
    role = legacy.lower().strip()
    if role not in _LEGACY_HUB_ROLES:
        log.warning("Unknown GATEWAY_HUB_ROLE=%r — using buttons_via_ha=true", legacy)
        return True
    return role == "slave"


def _env_truthy(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).lower() in ("1", "true", "yes")


def _default_env_module_ips() -> dict[str, str]:
    """Lab/RE fallback targets when env-default polling is explicitly enabled."""
    return {
        "relay": os.getenv("GATEWAY_RELAY_IP", "10.10.1.30"),
        "dimmer": os.getenv("GATEWAY_DIMMER_IP", "10.10.1.40"),
        "input": os.getenv("GATEWAY_INPUT_IP", "10.10.1.50"),
    }


# ---------------------------------------------------------------------------
# Discovery config
# ---------------------------------------------------------------------------


@dataclass
class DiscoveryConfig:
    """Runtime auto-discovery behaviour (optional, loaded from env)."""

    subnet: str = "10.10.1"
    range_start: int = 0
    range_end: int = 254
    arp_poll_interval_s: float = 30.0
    passive_arp_monitor: bool = True
    auto_discover_on_start: bool = False
    force_discover_on_start: bool = False
    http_timeout_s: float = 2.0
    lock_timeout_s: float = 15.0
    removed_after_n_polls: int = 3

    @classmethod
    def from_env(cls) -> "DiscoveryConfig":
        return cls(
            subnet=os.getenv("GATEWAY_DISCOVERY_SUBNET", "10.10.1"),
            range_start=int(os.getenv("GATEWAY_DISCOVERY_RANGE_START", "0")),
            range_end=int(os.getenv("GATEWAY_DISCOVERY_RANGE_END", "254")),
            arp_poll_interval_s=float(os.getenv("GATEWAY_ARP_POLL_INTERVAL_S", "30.0")),
            passive_arp_monitor=os.getenv("GATEWAY_PASSIVE_ARP_MONITOR", "1").lower()
                in ("1", "true", "yes"),
            auto_discover_on_start=os.getenv("GATEWAY_AUTO_DISCOVER_ON_START", "0").lower()
                in ("1", "true", "yes"),
            force_discover_on_start=os.getenv("GATEWAY_FORCE_DISCOVER_ON_START", "0").lower()
                in ("1", "true", "yes"),
            http_timeout_s=float(os.getenv("GATEWAY_HTTP_TIMEOUT_S", "2.0")),
        )

    def hub_ip_in_subnet(self, hub_ip: str) -> bool:
        """Return True if hub_ip is in the discovery subnet."""
        try:
            hub = ipaddress.ip_address(hub_ip)
            net = ipaddress.ip_network(self.subnet + ".0/24", strict=False)
            return hub in net
        except ValueError:
            return False


# ---------------------------------------------------------------------------
# Gateway config
# ---------------------------------------------------------------------------


@dataclass
class GatewayConfig:
    hub_port: int = 1001
    rest_host: str = "0.0.0.0"
    rest_port: int = 30200
    rest_shim_enabled: bool = False
    api_host: str = "0.0.0.0"
    api_port: int = 8080
    bind_ip: str = "0.0.0.0"
    reply_timeout_ms: int = 500
    # Input (IP1100) poll cadence — IPBox steady-state ~2 s (I0000).
    poll_interval_s: float = 2.0
    # Relay + dimmer poll cadence — IPBox steady-state ~20 s (P0000 / I9900).
    actuator_poll_interval_s: float = 20.0
    # Relay (I<CH>00) and dimmer (I{ch}000000) status read cadence after
    # startup; 0 disables. Name kept for compatibility.
    # Needed because input modules switch relays peer-to-peer and the relay
    # answers the input module, so the gateway never sees that change.
    relay_refresh_interval_s: float = 300.0
    # Delay before reading the outputs a wall button drives (getButtons
    # func1/func2) after its event; 0 = at once, <0 disables.
    relay_refresh_after_button_s: float = 0.0
    simulated_mode: bool = False
    log_level: str = "INFO"
    # When True, poll the env-derived relay/dimmer/input IPs when devices.json
    # is missing or failed to load. Off by default in production; enabled
    # automatically in simulated_mode or via GATEWAY_USE_ENV_DEFAULTS=1.
    use_env_defaults: bool = False
    # Human-readable reason devices.json did not load (None when load succeeded).
    installation_load_error: str | None = None
    field_modules: dict[str, str] = field(default_factory=dict)
    # Installation configuration; if set, field_modules is derived from it
    installation: InstallationConfig | None = None
    # Path to the devices.json file on disk. Single source of truth: both the
    # installation loader and the discovery orchestrator consume this.
    devices_file: str = "./devices.json"
    # Discovery configuration (optional; loaded from env)
    discovery: DiscoveryConfig = field(default_factory=DiscoveryConfig)
    # Per-request timeout (seconds) for HTTP calls to field modules
    # (getSysSet / getButtons). 5 s is a comfortable default for
    # IPBuilding controllers on a quiet VLAN; reduce for tighter SLA,
    # raise for slow / loaded networks.
    metadata_timeout_s: float = 5.0
    # When False (default), inactive relay/dimmer channels are omitted from
    # REST/WS device lists unless include_inactive=true is requested.
    expose_inactive_channels: bool = False
    # Global multi-click classification for all wall buttons. When False the
    # gateway emits single_press immediately on short release.
    multi_press: bool = False
    multi_press_window_ms: int = 350
    # True: poll inputs + button events to HA. False: module-local buttons.
    buttons_via_ha: bool = True
    # Add-on option debug.remote_debugging_and_control. Stays as set until
    # the user changes it. Gates later debug-toolkit features (udp_frame, raw send).
    remote_debugging: bool = False

    @property
    def claims_input_modules(self) -> bool:
        """True when this gateway polls inputs and receives B-…E events."""
        return self.buttons_via_ha

    @property
    def hub_role(self) -> str:
        """Derived IP1100 manual term: slave when buttons via HA, else master."""
        return "slave" if self.buttons_via_ha else "master"

    @property
    def input_mode_label(self) -> str:
        """Operator-facing label matching IP1100 manual terminology."""
        return "Slave" if self.buttons_via_ha else "Master"

    def __post_init__(self) -> None:
        if (
            not self.field_modules
            and self.installation is None
            and (self.simulated_mode or self.use_env_defaults)
        ):
            object.__setattr__(self, "field_modules", _default_env_module_ips())

    @classmethod
    def from_env(cls) -> GatewayConfig:
        installation: InstallationConfig | None = None
        devices_file = os.getenv("GATEWAY_DEVICES_FILE", "./devices.json")
        load_error: InstallationError | None = None
        try:
            installation = InstallationConfig.load(devices_file)
        except InstallationError as exc:
            load_error = exc

        simulated_mode = _env_truthy("GATEWAY_SIMULATED")
        use_env_defaults = _env_truthy("GATEWAY_USE_ENV_DEFAULTS")
        devices_file_exists = os.path.isfile(devices_file)

        if installation is not None:
            modules = installation.field_modules()
        elif simulated_mode or use_env_defaults:
            modules = _default_env_module_ips()
            reason = "simulated_mode" if simulated_mode else "GATEWAY_USE_ENV_DEFAULTS"
            log.info(
                "Using env default UDP poll targets (%s): %s",
                reason,
                ", ".join(f"{dtype}@{ip}" for dtype, ip in modules.items()),
            )
        else:
            modules = {}
            if not devices_file_exists:
                log.info(
                    "No devices.json at %s — UDP polling disabled until init-sweep "
                    "populates the installation",
                    devices_file,
                )
            elif load_error is not None:
                log.warning(
                    "Failed to load devices.json (%s) — UDP polling disabled until "
                    "discovery succeeds (set GATEWAY_USE_ENV_DEFAULTS=1 for lab IPs): %s",
                    devices_file,
                    load_error,
                )
            else:
                log.info(
                    "devices.json at %s loaded with no modules — UDP polling disabled "
                    "until discovery runs",
                    devices_file,
                )

        discovery = DiscoveryConfig.from_env()
        metadata_timeout_s = float(os.getenv("GATEWAY_METADATA_TIMEOUT_S", "5.0"))
        expose_inactive_channels = _env_truthy("GATEWAY_EXPOSE_INACTIVE_CHANNELS")
        multi_press = _env_truthy("GATEWAY_MULTI_PRESS")
        multi_press_window_ms = max(
            1, int(os.getenv("GATEWAY_MULTI_PRESS_WINDOW_MS", "350"))
        )
        remote_debugging = _env_truthy("GATEWAY_REMOTE_DEBUGGING")

        return cls(
            hub_port=int(os.getenv("GATEWAY_HUB_PORT", "1001")),
            rest_host=os.getenv("GATEWAY_REST_HOST", "0.0.0.0"),
            rest_port=int(os.getenv("GATEWAY_REST_PORT", "30200")),
            rest_shim_enabled=os.getenv("GATEWAY_REST_SHIM_ENABLED", "0").lower() in ("1", "true", "yes"),
            api_host=os.getenv("GATEWAY_API_HOST", "0.0.0.0"),
            api_port=int(os.getenv("GATEWAY_API_PORT", "8080")),
            bind_ip=os.getenv("GATEWAY_BIND_IP", "0.0.0.0"),
            reply_timeout_ms=int(os.getenv("GATEWAY_REPLY_TIMEOUT_MS", "500")),
            poll_interval_s=float(os.getenv("GATEWAY_POLL_INTERVAL", "2.0")),
            actuator_poll_interval_s=float(
                os.getenv("GATEWAY_ACTUATOR_POLL_INTERVAL", "20.0")
            ),
            relay_refresh_interval_s=float(
                os.getenv("GATEWAY_RELAY_REFRESH_INTERVAL", "300.0")
            ),
            relay_refresh_after_button_s=float(
                os.getenv("GATEWAY_RELAY_REFRESH_AFTER_BUTTON", "0.0")
            ),
            simulated_mode=simulated_mode,
            log_level=os.getenv("GATEWAY_LOG_LEVEL", "INFO").upper(),
            use_env_defaults=use_env_defaults,
            installation_load_error=(
                str(load_error)
                if load_error is not None and devices_file_exists
                else None
            ),
            field_modules=modules,
            installation=installation,
            devices_file=devices_file,
            discovery=discovery,
            metadata_timeout_s=metadata_timeout_s,
            expose_inactive_channels=expose_inactive_channels,
            multi_press=multi_press,
            multi_press_window_ms=multi_press_window_ms,
            buttons_via_ha=_buttons_via_ha_from_env(),
            remote_debugging=remote_debugging,
        )
