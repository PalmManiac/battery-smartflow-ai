"""Native Zendure observation plus one explicit development write test."""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Any

from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .core.full_charge_maintenance import FullChargeMaintenanceInput
from .core.models import (
    BatteryPackIdentity,
    CommandExecutionResult,
    CommandExecutionStatus,
    DeviceCommand,
    DeviceControlState,
    DeviceInventory,
    DeviceOperatingMode,
    MainDevice,
    NativeDeviceIdentity,
    ValueValidity,
    ZendureTransport,
)
from .group_ac_recovery import (
    GroupAcRecoveryState,
    group_ac_recovery_diagnostics,
    group_ac_recovery_needed,
    record_group_ac_retry,
)
from .grid_connection_diagnostic import GridConnectionDiagnostic
from .hardware.zendure.ace1500 import (
    ACE1500_DEFAULT_MODE,
    ACE1500_INPUT_WRITE_INTERVAL_SECONDS,
    ACE1500_MODE_HUB_PAIRED,
    ACE1500_MODE_KEY,
    ACE1500_MODE_METADATA_KEY,
    ACE1500_MODE_STANDALONE,
    ACE1500_PROFILE_KEY,
    ace1500_input_limit_w,
)
from .hardware.zendure.cloud import ZendureCloudClient, ZendureCloudError
from .hardware.zendure.cloud_mqtt import ConnectionState, ZendureCloudMqttTransport
from .hardware.zendure.cloud_mqtt_commands import CloudCommandStatus
from .hardware.zendure.device_matrix import (
    SMART_MODE_ALWAYS_ONE_METADATA_KEY,
    SMART_MODE_STANDBY_CONFIRMED_METADATA_KEY,
    VerificationLevel,
    preferred_local_transport,
    resolve_zendure_device,
)
from .hardware.zendure.first_write import (
    NativeWriteVerification,
    PropertyReadback,
    TransportWriteResult,
    async_verify_reversible_write,
)
from .hardware.zendure.hems import ZendureHemsCommandGate
from .hardware.zendure.initial_sync import (
    async_capture_initial_sync,
    capture_zensdk_initial_sync,
    export_initial_sync_capture,
)
from .hardware.zendure.local_mqtt import (
    LocalMqttCredentials,
    ZendureLocalMqttTransport,
)
from .hardware.zendure.local_mqtt_commands import LocalMqttCommandStatus
from .hardware.zendure.privacy import ZendureDiagnosticSanitizer, public_device_id
from .hardware.zendure.zensdk import (
    ZenSdkReadResult,
    async_read_zensdk_reports,
    async_write_zensdk_property,
    normalize_zensdk_ipv4,
)
from .hardware.zendure.zensdk_commands import (
    ZendureZenSdkCommandAdapter,
    ZenSdkCommandStatus,
)
from .native_capacity import native_capacity
from .native_cloud_refresh import cloud_telemetry_refresh_needed
from .native_command_verification import (
    EffectStatus,
    NativeCommandVerificationManager,
)
from .native_config_ui import native_serial_suffix
from .native_device_command_gate import (
    NativeCommandContext,
    NativeCommandRequest,
    NativeDeviceCommandGate,
)
from .native_device_overview import (
    _public_id,
    build_native_device_overview,
    with_control_state,
)
from .native_offline_bootstrap import cached_local_bootstrap
from .native_pack_display import pack_display_diagnostics
from .native_source_fusion import NativeSourceFusion
from .native_statistics import NativeEnergyAccumulator
from .native_transport_metrics import NativeTransportMetrics
from .native_transport_router import (
    NativeTransportRouter,
    automatic_control_transport,
)
from .soc_plausibility import evaluate_soc_for_accounting

_LOGGER = logging.getLogger(__name__)

STATUS_DISABLED = "disabled"
STATUS_DISCOVERING = "discovering"
STATUS_CONNECTING = "connecting"
STATUS_CAPTURING = "capturing"
STATUS_OBSERVING = "observing"
STATUS_ERROR = "error"
ZENSDK_POLL_INTERVAL = 3.0
ZENSDK_URGENT_POLL_TIMEOUT = 0.5
ZENSDK_OFFLINE_AFTER_FAILURES = 3
ZENSDK_MAX_DATA_AGE = 30.0
NATIVE_CONTROL_MAX_DATA_AGE = 30.0
ZENSDK_MAX_RETRY_INTERVAL = 60.0
ZENSDK_DEBUG_ATTEMPT_LIMIT = 120
SMART_MODE_STANDBY_DELAY_SECONDS = 60.0
SMART_MODE_STANDBY_POLL_INTERVAL_SECONDS = 5.0
SMART_MODE_STANDBY_CONFIRMATION_TIMEOUT_SECONDS = 30.0
SMART_MODE_STANDBY_FORCE_WRITE_METADATA_KEY = (
    "native_smart_mode_standby_force_write"
)
SMART_MODE_STANDBY_GENERATION_METADATA_KEY = (
    "native_smart_mode_standby_generation"
)
NATIVE_MESSAGE_COUNT_SENSOR_UPDATE_INTERVAL = 300.0
LEGACY_GROUPED_CONTROL_MAX_DATA_AGE = 180.0
_LEGACY_GROUPED_CONTROL_MODELS = frozenset(
    {"hyper2000", "hub2000", "solarflowhub2000"}
)


@dataclass(slots=True)
class _JsonPayloadResponse:
    payload: Any
    status: int = 200

    async def json(self) -> Any:
        return self.payload


class NativeZendureRuntime:
    """Observe devices; normal automation retains the Home Assistant backend."""

    def __init__(
        self,
        hass: Any,
        *,
        app_token: str | None,
        selected_device: str | None,
        notify: Callable[[], None],
        remember_local_identities: Callable[[Any, frozenset[str]], None] | None = None,
        migration_bound_device: str | None = None,
        device_setups: Mapping[str, Any] | None = None,
        battery_groups: Mapping[str, Any] | None = None,
        control_enabled: bool = False,
        always_smart_mode_1: bool = True,
        control_transport: str | None = None,
        local_mqtt_server: str | None = None,
        local_mqtt_port: int = 1883,
        local_mqtt_username: str = "",
        local_mqtt_password: str = "",
    ) -> None:
        self._hass = hass
        self._app_token = app_token
        self._selected_device = selected_device
        self._migration_bound_device = migration_bound_device
        raw_setups = (
            device_setups.get("devices", {})
            if isinstance(device_setups, Mapping)
            else {}
        )
        self._device_setups = dict(raw_setups) if isinstance(raw_setups, Mapping) else {}
        self._ace1500_last_input_write: dict[str, tuple[int, float]] = {}
        self._ace1500_applied_modes: dict[str, str] = {}
        groups = battery_groups.get("groups", {}) if isinstance(battery_groups, Mapping) else {}
        self._controlled_group_members = frozenset(
            member
            for group in groups.values()
            if isinstance(group, Mapping)
            and group.get("control_enabled") is True
            and isinstance(group.get("members"), (list, tuple))
            for member in group.get("members", ())
            if isinstance(member, str)
        ) if isinstance(groups, Mapping) else frozenset()
        self._zensdk_address_overrides: dict[str, str] = {}
        for device_id, record in self._device_setups.items():
            if not isinstance(device_id, str) or not isinstance(record, Mapping):
                continue
            configured_ip = record.get("zensdk_ip")
            if configured_ip is None:
                continue
            try:
                self._zensdk_address_overrides[device_id] = (
                    normalize_zensdk_ipv4(configured_ip)
                )
            except (TypeError, ValueError):
                # Ignore invalid persisted options rather than making a LAN
                # request to an unvalidated destination.
                continue
        self._control_enabled = bool(control_enabled)
        self._always_smart_mode_1 = bool(always_smart_mode_1)
        self._configured_transport = _parse_transport(control_transport)
        self._notify_callback = notify
        self._remember_local_identities = remember_local_identities
        self._entity_overview_cache = None
        self._entity_overview_cached_at = 0.0
        self._task: asyncio.Task[None] | None = None
        self._transport: ZendureCloudMqttTransport | None = None
        self._local_transport: ZendureLocalMqttTransport | None = None
        self._local_mqtt_credentials = (
            LocalMqttCredentials(
                str(local_mqtt_server),
                int(local_mqtt_port),
                str(local_mqtt_username or ""),
                str(local_mqtt_password or ""),
            )
            if local_mqtt_server
            else None
        )
        self._status = STATUS_DISABLED if not app_token else STATUS_DISCOVERING
        self._error: str | None = None
        self._capture_path: str | None = None
        self._capture_complete: bool | None = None
        self._capture_reason: str | None = None
        self._inventory = DeviceInventory()
        self._states: dict[str, Any] = {}
        self._normalizer: NativeSourceFusion | None = None
        self._processed_messages = 0
        self._reported_message_count = 0
        self._last_message_count_sensor_update: float | None = None
        self._last_processed_message: Any | None = None
        self._last_processed_local_message: Any | None = None
        self._last_received_at: Any | None = None
        self._bootstrap: Any | None = None
        self._bootstrap_source = "unknown"
        self._zensdk_failures: dict[str, int] = {}
        self._zensdk_last_result: dict[str, str] = {}
        self._zensdk_last_success: dict[str, datetime] = {}
        self._zensdk_last_success_source: dict[str, str] = {}
        self._zensdk_last_attempt_at: dict[str, datetime] = {}
        self._zensdk_next_poll: dict[str, float] = {}
        self._zensdk_poll_delay: dict[str, float] = {}
        self._zensdk_attempt_history: list[dict[str, Any]] = []
        self._zensdk_poll_lock = asyncio.Lock()
        self._hems_gate = ZendureHemsCommandGate()
        self._first_write_result: NativeWriteVerification | None = None
        self._write_lock = asyncio.Lock()
        self._write_sequence = 0
        self._smart_mode_standby_tasks: dict[str, asyncio.Task[None]] = {}
        self._smart_mode_standby_generations: dict[str, int] = {}
        # Retained as a selected-device compatibility view for diagnostics.
        self._smart_mode_standby_task: asyncio.Task[None] | None = None
        self._command_verification = NativeCommandVerificationManager()
        self._group_ac_recovery: dict[str, GroupAcRecoveryState] = {}
        self._grid_connection_diagnostics: dict[str, GridConnectionDiagnostic] = {}
        self._transport_metrics = NativeTransportMetrics()
        self._zensdk_command_adapter: ZendureZenSdkCommandAdapter | None = None
        self._last_command_result: dict[str, Any] | None = None
        self._control_baseline_consumed = False
        self._transport_router = NativeTransportRouter()
        self._energy_accumulators: dict[str, NativeEnergyAccumulator] = {}
        self._switching_counts: dict[str, int] = {}
        self._last_energy_modes: dict[str, str] = {}
        self._available_energy_soc: dict[str, float] = {}
        self._available_energy_soc_at: dict[str, datetime] = {}
        self._available_energy_pending_soc: dict[str, float] = {}
        self._available_energy_pending_count: dict[str, int] = {}
        # A Local MQTT selection starts from the proven Cloud path.  Cloud may
        # temporarily retain read/write authority until the physical Legacy
        # device has supplied fresh local telemetry once.  After that first
        # confirmed handover, Cloud can never silently regain authority.
        self._local_handover_complete = False

    @property
    def configured(self) -> bool:
        return bool(self._app_token)

    @property
    def control_enabled(self) -> bool:
        """Native ownership is explicit and never inferred from setup."""

        return self._control_enabled

    @property
    def capture_path(self) -> str | None:
        return self._capture_path

    @property
    def status(self) -> str:
        return self._status

    def selected_device_state(self):
        """Return the fresh selected native state intended for core input."""

        if self._selected_device is None:
            return None
        state = self._states.get(self._selected_device)
        device = self._inventory.devices.get(self._selected_device)
        if state is None or not _fresh_native_state(state, device=device):
            return None
        return state

    def fresh_device_states(self):
        """Return fresh states for every discovered main system, if complete."""

        states = []
        for system_id, device in sorted(self._inventory.devices.items()):
            state = self._states.get(system_id)
            if state is None or not _fresh_native_state(state, device=device):
                return ()
            states.append(state)
        return tuple(states)

    def fresh_device_state_map(self) -> dict[str, Any]:
        """Return each discovered system's fresh state independently."""

        return {
            system_id: state
            for system_id, device in sorted(self._inventory.devices.items())
            if (state := self._states.get(system_id)) is not None
            and _fresh_native_state(state, device=device)
        }

    def cell_voltage_minimum_by_device(self) -> dict[str, float]:
        """Return fresh per-system minimum cell voltage readings."""

        minimums: dict[str, float] = {}
        for system_id, state in self.fresh_device_state_map().items():
            values = []
            for pack in state.packs:
                measured = pack.cell_min_v
                if measured is None or not measured.valid:
                    continue
                try:
                    value = float(measured.value)
                except (TypeError, ValueError):
                    continue
                if math.isfinite(value):
                    values.append(value)
            if values:
                minimums[system_id] = min(values)
        return minimums

    def group_health_readings(self):
        """Return complete pack inventories with independently fresh health values."""
        from .hardware.zendure.pack_inventory import normalize_pack_count

        expected = {
            item.candidate.candidate_id: item.pack_count
            for item in self._bootstrap.devices
        } if self._bootstrap else {}
        readings = {}
        for system_id, state in self.fresh_device_state_map().items():
            device = self._inventory.devices.get(system_id)
            age = _native_state_maximum_age_seconds(device)
            count = expected.get(system_id)
            reported = state.diagnostics.get("packNum")
            if reported is not None and reported.valid:
                count = normalize_pack_count(reported.value) or count
            packs = {pack.pack_id: pack for pack in state.packs}
            if not packs or count is None or len(packs) != count:
                continue
            readings[system_id] = [
                {
                    key: measured.value if _fresh_measured_value(
                        measured, maximum_age_seconds=age
                    ) else None
                    for key, measured in (
                        ("temperature_c", pack.temperature_c),
                        ("cell_min_v", pack.cell_min_v),
                    )
                }
                for pack in packs.values()
            ]
        return readings

    @property
    def discovered_device_ids(self) -> tuple[str, ...]:
        """Return stable IDs for every discovered main system."""

        return tuple(sorted(self._inventory.devices))

    def debug_state_snapshot(self) -> dict[str, Any]:
        """Return normalized measurements and runtime status for debug samples."""

        system_ids = sorted(set(self._states).union(self._inventory.devices))
        states = {}
        runtime_status = []
        now = datetime.now(timezone.utc)
        for system_id in system_ids:
            state = self._states.get(system_id)
            device = self._inventory.devices.get(system_id)
            states[system_id] = {
                "normalized_state": asdict(state) if state is not None else None,
                "pack_display_diagnostics": (
                    {_public_id("PACK", key): value for key, value in pack_display_diagnostics(
                        state, now, model=device.model, online=device.online
                    ).items()} if state is not None and device is not None else {}
                ),
                "raw_properties_by_transport": (
                    self._normalizer.debug_property_snapshot(system_id)
                    if self._normalizer is not None else {}
                ),
            }
            if device is None:
                continue
            control_state = (
                self._hardware_control_state(system_id)
                if system_id == self._selected_device or system_id in self._controlled_group_members
                else device.control_state
            )
            runtime_status.append(
                {
                    "device": _public_id("DEVICE", system_id),
                    "selected": system_id == self._selected_device,
                    "control_state": control_state.value,
                    "inventory_state": device.control_state.value,
                    "online": device.online,
                    "selected_transport": (
                        self._selected_control_transport(device).transport.value
                        if self._selected_control_transport(device).transport
                        is not None
                        else None
                    ),
                    "hems_status": device.hems_status.value,
                    "hems_active": device.hems_active,
                    "hems_observed_at": device.hems_observed_at,
                    "hems_blocks_control": (
                        control_state is DeviceControlState.HEMS_BLOCKED
                    ),
                    "last_message_at": state.last_message_at if state else None,
                    "zensdk_health": self._zensdk_health(system_id, now),
                }
            )
        devices_without_state = sorted(
            set(self._inventory.devices).difference(self._states)
        )
        return {
            "status": "captured" if states else "no_state_received",
            "selected_device": self._selected_device,
            "systems": states,
            "devices_without_state": devices_without_state,
            "runtime_status": runtime_status,
        }

    @property
    def selected_device_id(self) -> str | None:
        """Return the explicitly selected main-system identity."""

        return self._selected_device

    def regulation_training_context(self, *, device_id: str | None = None) -> dict[str, str | None] | None:
        """Return private identity context for per-device training storage."""

        target = device_id or self._selected_device
        if target is None:
            return None
        device = self._inventory.devices.get(target)
        if device is None:
            return None
        state = self._states.get(target)
        transport = self._effective_control_transport(device).transport or device.selected_transport
        firmware = (
            str(state.firmware.value)
            if state is not None and state.firmware.valid
            else None
        )
        return {
            "device_id": target,
            "transport": transport.value,
            "device_model": device.model or "unknown",
            "firmware_context": firmware,
        }

    def selected_capacity(self):
        """Use only packs of the selected system, never a legacy setting."""
        return self.capacity_for(self._selected_device)

    def capacity_for(self, device_id: str | None):
        """Read capacity for one loop's selected system without changing ownership."""
        from .native_capacity import native_capacity

        expected = next((item.pack_count for item in self._bootstrap.devices
                         if item.candidate.candidate_id == device_id), None) if self._bootstrap else None
        state = self.fresh_device_state_map().get(device_id)
        return native_capacity(
            state,
            expected,
            require_fresh_pack_soc=not (
                state is not None and state.soc_pct.valid
            ),
        )

    def planning_energy_readings(self, member_ids):
        """Return fresh system SoC and verified capacity for requested members."""
        states = self.fresh_device_state_map()
        expected = {
            item.candidate.candidate_id: item.pack_count
            for item in self._bootstrap.devices
        } if self._bootstrap else {}
        readings = {}
        for member in member_ids:
            state = states.get(member)
            if state is None or not state.soc_pct.valid:
                continue
            capacity = native_capacity(state, expected.get(member), require_fresh_pack_soc=False)
            readings[member] = (capacity.capacity_kwh, state.soc_pct.value)
        return readings

    def maximum_charge_power_for(self, device_id: str) -> float:
        """Return the verified model limit for one configured system."""

        device = self._inventory.devices.get(device_id)
        if device is None:
            return 0.0
        transport = self._selected_control_transport(device).transport
        identity = _identity_for_transport(device, transport)
        matrix = resolve_zendure_device(identity) if identity is not None else None
        if matrix is None or not matrix.native_control_approved:
            return 0.0
        return max(0.0, float(matrix.profile.capabilities.max_input_w))

    def ace1500_mode_for(self, device_id: str) -> str:
        """Return the persisted ACE hardware mode, defaulting to Hub-paired."""

        record = self._device_setups.get(device_id)
        mode = record.get(ACE1500_MODE_KEY) if isinstance(record, Mapping) else None
        return mode if mode in {
            ACE1500_MODE_HUB_PAIRED,
            ACE1500_MODE_STANDALONE,
        } else ACE1500_DEFAULT_MODE

    def maximum_discharge_power_for(self, device_id: str) -> float | None:
        """Return one configured device's usable household output ceiling."""

        device = self._inventory.devices.get(device_id)
        if device is None:
            return None
        transport = self._selected_control_transport(device).transport
        identity = _identity_for_transport(device, transport) if transport else None
        matrix = resolve_zendure_device(identity) if identity is not None else None
        if matrix is None or not matrix.native_control_approved:
            return None
        if (
            matrix.profile_key == ACE1500_PROFILE_KEY
            and self.ace1500_mode_for(device_id) == ACE1500_MODE_STANDALONE
        ):
            return 0.0
        return max(0.0, float(matrix.profile.capabilities.max_output_w))

    def full_charge_maintenance_input(
        self,
        *,
        device_id: str | None = None,
        now: datetime,
        enabled: bool,
        pv_window_favorable: bool = False,
        price_window_favorable: bool = False,
        strategic_charge_active: bool = False,
        automation_allowed: bool = True,
    ) -> FullChargeMaintenanceInput | None:
        """Build one native-only maintenance observation for the core planner."""

        target_device_id = device_id or self._selected_device
        if target_device_id is None:
            return None
        state = self._states.get(target_device_id)
        device = self._inventory.devices.get(target_device_id)
        supported = bool(
            device is not None
            and device.control_state is not DeviceControlState.UNSUPPORTED
        )
        configured = bool(
            self._setup_status(target_device_id, supported) == "configured"
            and device is not None
            and self._selected_control_transport(device).transport is not None
        )
        eligible_for_control = bool(
            self._control_enabled and supported and configured
        )
        if state is None:
            return FullChargeMaintenanceInput(
                now=now,
                enabled=enabled,
                soc_pct=None,
                soc_fresh=False,
                device_ready=False,
                transport_available=False,
            )

        soc = state.soc_pct
        charge_power = state.charge_power_w
        online = state.online
        protection = state.protection_active
        hems = state.hems_active
        selected_transport = (
            self._effective_control_transport(device).transport
            if device is not None and eligible_for_control
            else None
        )
        return FullChargeMaintenanceInput(
            now=now,
            enabled=enabled,
            soc_pct=float(soc.value) if _fresh_at(soc, now=now) else None,
            soc_fresh=_fresh_at(soc, now=now),
            charge_power_w=(
                float(charge_power.value)
                if _fresh_at(charge_power, now=now)
                else None
            ),
            device_ready=bool(
                eligible_for_control
                and _fresh_at(online, now=now)
                and online.value
                and _fresh_at(protection, now=now)
                and _fresh_at(hems, now=now)
            ),
            transport_available=bool(
                selected_transport is not None
                and self._control_transport_ready(
                    selected_transport, device_id=target_device_id
                )
            ),
            hems_active=bool(_fresh_at(hems, now=now) and hems.value),
            protection_active=bool(
                _fresh_at(protection, now=now) and protection.value
            ),
            pack_data_conflict=_maintenance_pack_conflict(state, now=now),
            pv_window_favorable=pv_window_favorable,
            price_window_favorable=price_window_favorable,
            strategic_charge_active=strategic_charge_active,
            automation_allowed=automation_allowed,
        )

    def consume_control_baseline(self) -> tuple[str, int, int] | None:
        """Return one fresh device baseline when native control takes ownership."""

        if self._control_baseline_consumed or not self._control_enabled:
            return None
        if self._selected_device is None:
            return None
        state = self._states.get(self._selected_device)
        device = self._inventory.devices.get(self._selected_device)
        if state is None or not _fresh_native_state(state, device=device):
            return None

        mode = state.mode
        input_limit = state.setpoints.input_limit_w
        output_limit = state.setpoints.output_limit_w
        if not all(
            _fresh_measured_value(item)
            for item in (mode, input_limit, output_limit)
        ):
            return None

        input_w = int(round(max(0.0, float(input_limit.value))))
        output_w = int(round(max(0.0, float(output_limit.value))))
        if str(mode.value) in {"charge", "input"}:
            self._control_baseline_consumed = True
            return ("input", input_w, 0)
        if str(mode.value) in {"discharge", "output"}:
            self._control_baseline_consumed = True
            return ("output", 0, output_w)
        if str(mode.value) == "idle":
            self._control_baseline_consumed = True
            return ("idle", 0, 0)
        return None

    def observe_command_effectiveness(
        self,
        *,
        direction: str,
        status: str,
        observed_at: datetime,
        device_id: str | None = None,
    ) -> bool:
        """Correlate neutral physical-effect feedback with a native command."""

        target_device_id = device_id or self._selected_device
        if target_device_id is None:
            return False
        target_key = {
            "input": "inputLimit",
            "output": "outputLimit",
        }.get(str(direction))
        if target_key is None:
            return False
        command = self._command_verification.active_for(
            target_device_id,
            target_key,
        )
        if command is None or command.readback_at is None:
            return False
        if status == "effective":
            effect_status = EffectStatus.CONFIRMED
            reason = "measured_power_active"
        elif status == "exhausted":
            effect_status = EffectStatus.TIMEOUT
            reason = "maximum_retries_reached"
        else:
            return False
        self._command_verification.effect(
            command.command_id,
            status=effect_status,
            at=observed_at,
            reason=reason,
        )
        return True

    def start(self) -> None:
        if not self.configured or self._task is not None:
            return
        self._task = asyncio.create_task(self._async_run())

    async def async_stop(self) -> None:
        self._cancel_smart_mode_standby()
        self._transport_router.update_readiness(
            ready=False,
            reason="runtime_stopped",
        )
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        if self._transport is not None:
            await self._transport.async_stop()
            self._transport = None
        if self._local_transport is not None:
            await self._local_transport.async_stop()
            self._local_transport = None

    def sensor_data(self) -> dict[str, Any]:
        watchdog = self._watchdog_data()
        return {
            "native_zendure_status": self._status,
            "native_zendure_bootstrap_source": self._bootstrap_source,
            "native_zendure_control": (
                self._control_sensor_state()
                if self._control_enabled
                else "disabled_zha_active"
            ),
            "native_zendure_device_count": len(self._inventory.devices),
            "native_zendure_message_count": self._reported_message_count,
            "native_zendure_last_message": (
                self._last_received_at
                or (self._transport.last_message_at if self._transport else None)
            ),
            "native_zendure_last_capture": (
                Path(self._capture_path).name if self._capture_path else None
            ),
            "native_zendure_error": self._error,
            "native_zendure_watchdog": watchdog["status"],
            "native_zendure_watchdog_attributes": watchdog,
            "native_zendure_first_write": (
                self._first_write_result.status.value
                if self._first_write_result is not None else "not_run"
            ),
        }

    def overview_attributes(self) -> dict[str, Any]:
        systems = []
        # Keep the portal status in sync with the runtime-derived control
        # state used by the HA hardware entities. Inventory state alone stays
        # at observation after discovery even when native control is active.
        overview = self.hardware_overview()
        now = datetime.now(timezone.utc)
        for system_id, item in zip(sorted(self._inventory.devices), overview):
            state = self._states.get(system_id)
            device = self._inventory.devices.get(system_id)
            telemetry_timestamps = [
                timestamp
                for timestamp in (
                    item.last_message_at,
                    *(pack.last_message_at for pack in item.packs),
                )
                if timestamp is not None
            ]
            # The portal health card reports the oldest telemetry age. Include
            # pack-only reports when the main-system timestamp is unavailable.
            last_data = min(telemetry_timestamps) if telemetry_timestamps else None
            data_age_seconds = (
                max(0.0, round((now - last_data).total_seconds(), 1))
                if last_data is not None
                else None
            )
            # The recorder-facing topology publishes only coarse age buckets.
            # This keeps the portal's health summary useful without writing a
            # new sensor state for every incoming telemetry message.
            if data_age_seconds is None:
                data_age_bucket = None
            elif data_age_seconds < 60:
                data_age_bucket = "fresh"
            elif data_age_seconds < 300:
                data_age_bucket = "recent"
            elif data_age_seconds < 900:
                data_age_bucket = "delayed"
            else:
                data_age_bucket = "stale"
            configured_transport = self._device_configured_transport(system_id)
            selected_control_transport = (
                self._selected_control_transport(device).transport
                if device is not None
                else None
            )
            active_control_transport = (
                self._active_control_transport()
                if self._control_enabled and system_id == self._selected_device
                else None
            )
            displayed_transport = active_control_transport or selected_control_transport
            zensdk_source, zensdk_ip = self._zensdk_connection_details(system_id)
            systems.append(
                {
                    "id": item.public_id,
                    "name": item.display_name,
                    "model": item.model,
                    "profile": item.profile_key,
                    "selected": system_id == self._selected_device,
                    "setup_status": self._setup_status(
                        system_id,
                        item.control_state is not DeviceControlState.UNSUPPORTED,
                    ),
                    "configured_transport": (
                        configured_transport.value
                        if configured_transport is not None
                        else None
                    ),
                    "available_transports": self._available_device_transports(
                        system_id
                    ),
                    "migration_binding": (
                        "confirmed" if item.migration_bound else "not_bound"
                    ),
                    "online": item.online,
                    "status": item.status_text,
                    "transport": (
                        displayed_transport.value
                        if displayed_transport is not None
                        else None
                    ),
                    "zensdk_success_source": zensdk_source,
                    "zensdk_ip_address": zensdk_ip,
                    "observed_transport": (
                        state.observed_transport.value if state is not None else None
                    ),
                    "last_data_at": last_data,
                    "hems_status": item.hems_status.value,
                    "hems_last_updated": item.hems_observed_at,
                    "hems_blocks_control": item.control_block_reason is not None,
                    "control_block_reason": item.control_block_reason,
                    "data_age_seconds": (
                        data_age_seconds
                    ),
                    "telemetry_age_bucket": data_age_bucket,
                    "grid_connection_warning": (
                        self._grid_connection_diagnostics[system_id].is_active(state, now=now)
                        if state is not None and system_id in self._grid_connection_diagnostics
                        else False
                    ),
                    "packs": [
                        {
                            "id": pack.public_id,
                            "model": pack.pack_model,
                            "serial_suffix": native_serial_suffix(
                                pack.serial_number
                            ),
                        }
                        for pack in item.packs
                    ],
                }
            )
        known_systems = set(self._inventory.devices)
        for system_id, record in sorted(self._device_setups.items()):
            if system_id in known_systems or not isinstance(record, Mapping):
                continue
            systems.append(
                {
                    "id": _public_id("DEVICE", system_id),
                    "name": record.get("model") or "Zendure system",
                    "model": record.get("model"),
                    "profile": None,
                    "selected": system_id == self._selected_device,
                    "setup_status": str(
                        record.get("setup_status", "setup_required")
                    ),
                    "configured_transport": record.get("transport"),
                    "available_transports": self._available_device_transports(
                        system_id
                    ),
                    "migration_binding": "not_bound",
                    "online": False,
                    "status": "offline",
                    "transport": record.get("transport") or "unknown",
                    "zensdk_success_source": "unknown",
                    "zensdk_ip_address": record.get("zensdk_ip"),
                    "observed_transport": None,
                    "packs": [],
                }
            )
        return {
            "read_only": False,
            "native_control": "enabled" if self._control_enabled else "disabled",
            "active_control_path": (
                _control_path_name(self._active_control_transport())
                if self._control_enabled
                else "Z-HA / Home Assistant entities"
            ),
            "capture_complete": self._capture_complete,
            "capture_reason": self._capture_reason,
            "systems": systems,
            "first_write_test": (
                self._first_write_result.diagnostics()
                if self._first_write_result is not None else None
            ),
        }

    def topology_attributes(self) -> dict[str, Any]:
        """Return stable inventory metadata for the dashboard topology.

        The full overview includes per-message timestamps and ages. Publishing
        those on a recorder-facing entity causes unnecessary state writes, so
        expose only the hierarchy, low-frequency status fields, and a coarse
        age bucket that changes only when a recency threshold is crossed.
        """

        overview = self.overview_attributes()
        system_fields = (
            "id",
            "name",
            "model",
            "profile",
            "selected",
            "setup_status",
            "configured_transport",
            "available_transports",
            "migration_binding",
            "online",
            "status",
            "transport",
            "zensdk_success_source",
            "zensdk_ip_address",
            "observed_transport",
            "telemetry_age_bucket",
            "grid_connection_warning",
        )
        return {
            "systems": [
                {
                    **{key: system[key] for key in system_fields if key in system},
                    "packs": [
                        {
                            key: pack[key]
                            for key in ("id", "model", "serial_suffix")
                            if key in pack
                        }
                        for pack in system.get("packs", [])
                        if isinstance(pack, dict)
                    ],
                }
                for system in overview.get("systems", [])
                if isinstance(system, dict)
            ]
        }

    def _setup_status(self, system_id: str, supported: bool) -> str:
        """Return persisted setup status without implying control activation."""

        record = self._device_setups.get(system_id)
        if not supported:
            return "unsupported_read_only"
        if not isinstance(record, Mapping):
            # Preserve visibility for pre-V6 entries while options are migrated.
            return "configured" if system_id == self._selected_device else "setup_required"
        return str(record.get("setup_status", "setup_required"))

    def _available_device_transports(self, system_id: str) -> list[str]:
        """Return model-family paths offered for this system's setup."""

        record = self._device_setups.get(system_id)
        raw = record.get("available_transports") if isinstance(record, Mapping) else None
        if isinstance(raw, (list, tuple, set, frozenset)):
            return sorted(
                value
                for value in raw
                if isinstance(value, str)
                and value in {transport.value for transport in ZendureTransport}
            )
        device = self._inventory.devices.get(system_id)
        if device is None or device.control_state is DeviceControlState.UNSUPPORTED:
            return []
        available = {ZendureTransport.CLOUD_MQTT.value}
        for identity in device.native_identities:
            local = preferred_local_transport(identity)
            if local is not None:
                available.add(local.value)
        return sorted(available)

    def hardware_overview(self):
        """Return the privacy-safe native hierarchy used by HA entities."""

        overview = build_native_device_overview(
            self._inventory,
            self._states,
            statistics=self.statistics_state(),
            migration_bound_device=self._migration_bound_device,
        )
        # Display each device's explicit user selection even while telemetry
        # is being verified. Inventory identities can still carry the Cloud
        # discovery transport, so using them directly makes configured
        # secondary systems appear to have silently fallen back to Cloud.
        devices = tuple(sorted(self._inventory.devices.items()))
        if not devices:
            return overview
        displayed = []
        for (system_id, device), item in zip(devices, overview):
            selected_transport = self._selected_control_transport(device).transport
            if selected_transport is not None:
                item = replace(item, selected_transport=selected_transport)
            connection_source, ip_address = self._zensdk_connection_details(
                system_id
            )
            item = replace(
                item,
                zensdk_success_source=connection_source,
                zensdk_ip_address=ip_address,
            )
            if system_id == self._selected_device or system_id in self._controlled_group_members:
                item = with_control_state(item, self._hardware_control_state(system_id))
            displayed.append(item)
        return tuple(displayed)

    def entity_hardware_overview(self):
        """Share a short-lived native snapshot across HA entity reads."""

        now = time.monotonic()
        if self._entity_overview_cache is None or now - self._entity_overview_cached_at >= 1.0:
            self._entity_overview_cache = self.hardware_overview()
            self._entity_overview_cached_at = now
        return self._entity_overview_cache

    def group_system_overviews(self):
        """Return internal device IDs paired with their system-level overview."""
        return dict(zip(sorted(self._inventory.devices), self.entity_hardware_overview()))

    def _notify(self) -> None:
        """Invalidate entity presentation before notifying HA of fresh data."""

        self._entity_overview_cache = None
        self._notify_callback()

    def setup_id_for_public_id(self, public_id: str) -> str | None:
        """Resolve a known setup record from its privacy-safe HA device ID."""

        for system_id in self._device_setups:
            if _public_id("DEVICE", system_id) == public_id:
                return system_id
        return None

    def remove_device_setup(self, system_id: str) -> None:
        """Forget a system explicitly removed from Home Assistant."""

        self._grid_connection_diagnostics.pop(system_id, None)
        self._device_setups.pop(system_id, None)
        self._zensdk_address_overrides.pop(system_id, None)
        if self._selected_device == system_id:
            self._selected_device = None
        self._notify()

    def _zensdk_connection_details(
        self, system_id: str
    ) -> tuple[str, str | None]:
        """Return the last successful ZenSDK route and any explicitly pinned IP."""

        device = self._inventory.devices.get(system_id)
        selected_transport = (
            self._selected_control_transport(device).transport
            if device is not None
            else None
        )
        if selected_transport is not ZendureTransport.ZENSDK:
            return "not_used", None

        configured_ip = self._zensdk_address_overrides.get(system_id)
        source = self._zensdk_last_success_source.get(system_id)
        route = {
            "configured_ip": "fixed_ip",
            "device_list_ip": "device_list_ip",
            "derived_local_hostname": "mdns",
        }.get(source, "unknown")
        return route, configured_ip

    def shadow_allocation_snapshots(
        self,
        *,
        reserve_soc_pct: float,
        maximum_soc_pct: float,
    ) -> tuple[dict[str, Any], ...]:
        """Return current per-system limits and blockers for Dev5 planning.

        Device IDs are returned only for in-process membership matching. The
        caller must replace them with the privacy-safe public ID before
        exposing the resulting proposal in Home Assistant or the portal.
        """

        overview = self.hardware_overview()
        fresh_states = self.fresh_device_state_map()
        snapshots = []
        for (system_id, device), item in zip(
            sorted(self._inventory.devices.items()), overview
        ):
            transport = self._selected_control_transport(device).transport
            identity = (
                _identity_for_transport(device, transport)
                if transport is not None
                else None
            )
            matrix = resolve_zendure_device(identity) if identity else None
            capabilities = (
                matrix.profile.capabilities
                if matrix is not None and matrix.native_control_approved
                else None
            )
            measurements = item.measurements
            soc = measurements.get("soc_pct")
            capacity = measurements.get("capacity_kwh")
            protected = measurements.get("protection_active")
            hardware_soc_limit = None
            native_state = fresh_states.get(system_id)
            soc_limit = (
                native_state.diagnostics.get("socLimit")
                if native_state is not None
                else None
            )
            if soc_limit is not None and soc_limit.valid:
                try:
                    reported_soc_limit = float(soc_limit.value)
                except (TypeError, ValueError):
                    reported_soc_limit = None
                if (
                    reported_soc_limit is not None
                    and math.isfinite(reported_soc_limit)
                    and reported_soc_limit in (0.0, 1.0, 2.0)
                ):
                    hardware_soc_limit = int(reported_soc_limit)
            setup_status = self._setup_status(
                system_id,
                item.control_state is not DeviceControlState.UNSUPPORTED,
            )
            snapshots.append(
                {
                    "device_id": system_id,
                    "name": item.display_name,
                    "available": bool(item.online),
                    "configured": setup_status == "configured",
                    "supported": bool(capabilities),
                    "supports_native_pv_passthrough": bool(
                        capabilities is not None
                        and capabilities.supports_pv_house_load_passthrough
                    ),
                    "native_pv_at_soc_floor": bool(
                        capabilities is not None
                        and matrix.profile.as_legacy_mapping().get(
                            "PV_HOUSELOAD_PASSTHROUGH_LOW_SOC", False
                        )
                        and matrix.profile.as_legacy_mapping().get(
                            "PV_HOUSELOAD_PASSTHROUGH_USE_NATIVE_PV", False
                        )
                    ),
                    "hems_blocked": item.control_state
                    is DeviceControlState.HEMS_BLOCKED,
                    "protected": bool(
                        protected is not None
                        and protected.valid
                        and protected.value
                    ),
                    "soc_pct": soc.value if soc is not None and soc.valid else None,
                    "hardware_soc_limit": hardware_soc_limit,
                    "reserve_soc_pct": float(reserve_soc_pct),
                    "maximum_soc_pct": float(maximum_soc_pct),
                    "capacity_kwh": (
                        capacity.value
                        if capacity is not None and capacity.valid
                        else None
                    ),
                    "max_charge_w": (
                        float(capabilities.max_input_w)
                        if capabilities is not None
                        and capabilities.supports_charge
                        else 0.0
                    ),
                    "max_discharge_w": (
                        float(self.maximum_discharge_power_for(system_id) or 0.0)
                        if capabilities is not None
                        and capabilities.supports_discharge
                        else 0.0
                    ),
                }
            )
        return tuple(snapshots)

    def restore_statistics(self, data: Any) -> None:
        """Restore locally accumulated, per-device lifetime statistics."""

        if not isinstance(data, dict):
            return
        for system_id, values in data.items():
            if not isinstance(values, dict):
                continue
            self._energy_accumulators[str(system_id)] = (
                NativeEnergyAccumulator.from_dict(values)
            )
            try:
                self._switching_counts[str(system_id)] = max(
                    0, int(values.get("switching_count", 0))
                )
            except (TypeError, ValueError):
                self._switching_counts[str(system_id)] = 0
            mode = values.get("last_mode")
            if mode in {"idle", "charge", "discharge"}:
                self._last_energy_modes[str(system_id)] = str(mode)
            try:
                available_soc = values.get("available_energy_soc_pct")
                if available_soc is not None:
                    self._available_energy_soc[str(system_id)] = float(available_soc)
                observed_at = values.get("available_energy_soc_at")
                if observed_at:
                    self._available_energy_soc_at[str(system_id)] = datetime.fromisoformat(
                        str(observed_at)
                    )
                pending_soc = values.get("available_energy_pending_soc_pct")
                if pending_soc is not None:
                    self._available_energy_pending_soc[str(system_id)] = float(pending_soc)
                self._available_energy_pending_count[str(system_id)] = max(
                    0, int(values.get("available_energy_pending_count", 0) or 0)
                )
            except (TypeError, ValueError):
                continue

    def statistics_state(self) -> dict[str, dict[str, Any]]:
        """Return the persistable native statistics and their quality metadata."""

        system_ids = (
            set(self._energy_accumulators)
            | set(self._switching_counts)
            | set(self._available_energy_soc)
        )
        result: dict[str, dict[str, Any]] = {}
        for system_id in system_ids:
            accumulator = self._energy_accumulators.get(
                system_id, NativeEnergyAccumulator()
            )
            result[system_id] = {
                **accumulator.as_dict(),
                "switching_count": int(self._switching_counts.get(system_id, 0)),
                "last_mode": self._last_energy_modes.get(system_id),
                "available_energy_soc_pct": self._available_energy_soc.get(system_id),
                "available_energy_soc_at": (
                    self._available_energy_soc_at[system_id].isoformat()
                    if system_id in self._available_energy_soc_at
                    else None
                ),
                "available_energy_pending_soc_pct": self._available_energy_pending_soc.get(system_id),
                "available_energy_pending_count": int(
                    self._available_energy_pending_count.get(system_id, 0)
                ),
            }
        return result

    def _update_statistics(self, state: Any) -> None:
        """Integrate valid native power samples without bridging telemetry gaps."""

        timestamp = getattr(state, "last_message_at", None)
        self._update_available_energy_soc(state, timestamp)
        charge = _numeric_value(getattr(state, "charge_power_w", None))
        discharge = _numeric_value(getattr(state, "discharge_power_w", None))
        pv_power = _numeric_value(getattr(state, "pv_power_w", None))
        if timestamp is None:
            return
        system_id = str(state.system_id)
        accumulator = self._energy_accumulators.setdefault(
            system_id, NativeEnergyAccumulator()
        )
        accumulator.add(
            timestamp=timestamp.timestamp(),
            charge_power_w=charge,
            discharge_power_w=discharge,
            pv_power_w=pv_power,
        )

        if charge is None or discharge is None:
            return
        mode = "charge" if charge > 0 else "discharge" if discharge > 0 else "idle"
        previous = self._last_energy_modes.get(system_id)
        # Match Z-HA's orientation counter: one completed active phase is
        # counted when the battery returns to idle. It remains an estimate.
        if previous in {"charge", "discharge"} and mode == "idle":
            self._switching_counts[system_id] = (
                self._switching_counts.get(system_id, 0) + 1
            )
        self._last_energy_modes[system_id] = mode

    def _update_available_energy_soc(self, state: Any, timestamp: datetime | None) -> None:
        """Retain a confirmed SoC only for the derived available-energy display."""

        raw_soc = _numeric_value(getattr(state, "soc_pct", None))
        if raw_soc is None or timestamp is None:
            return
        system_id = str(state.system_id)
        device = self._inventory.devices.get(system_id)
        identity = device.native_identities[0] if device and device.native_identities else None
        profile = resolve_zendure_device(identity) if identity is not None else None
        capabilities = profile.profile.capabilities if profile is not None else None
        decision = evaluate_soc_for_accounting(
            raw_soc=raw_soc,
            previous_soc=self._available_energy_soc.get(system_id),
            previous_at=self._available_energy_soc_at.get(system_id),
            now=timestamp,
            capacity_kwh=native_capacity(state).capacity_kwh or 0.0,
            max_charge_w=(capabilities.max_input_w if capabilities else 0.0),
            max_discharge_w=(capabilities.max_output_w if capabilities else 0.0),
            pending_soc=self._available_energy_pending_soc.get(system_id),
            pending_count=self._available_energy_pending_count.get(system_id, 0),
        )
        self._available_energy_soc[system_id] = decision.accounting_soc
        if decision.accepted:
            self._available_energy_soc_at[system_id] = timestamp
        if decision.pending_soc is None:
            self._available_energy_pending_soc.pop(system_id, None)
        else:
            self._available_energy_pending_soc[system_id] = decision.pending_soc
        self._available_energy_pending_count[system_id] = decision.pending_count

    def _hardware_control_state(self, system_id: str | None = None) -> DeviceControlState:
        """Describe readiness separately from the current strategy decision."""

        if not self._control_enabled or self._selected_device is None:
            return DeviceControlState.OBSERVATION
        system_id = system_id or self._selected_device
        if system_id != self._selected_device and system_id not in self._controlled_group_members:
            return DeviceControlState.OBSERVATION
        device = self._inventory.devices.get(system_id)
        state = self._states.get(system_id)
        if device is None:
            return DeviceControlState.OBSERVATION
        if device.control_state in {
            DeviceControlState.HEMS_BLOCKED,
            DeviceControlState.UNSUPPORTED,
            DeviceControlState.OFFLINE,
        }:
            return device.control_state
        if (
            state is None
            or not _fresh_native_state(state, device=device)
            or not device.online
        ):
            return DeviceControlState.OFFLINE
        if self._selected_control_transport(device).transport is None:
            return DeviceControlState.UNSUPPORTED
        if system_id != self._selected_device and self._setup_status(system_id, True) != "configured":
            return DeviceControlState.OBSERVATION
        if system_id == self._selected_device and not self._transport_router.snapshot.synchronized:
            return DeviceControlState.ELIGIBLE
        if system_id != self._selected_device and not self._control_transport_ready(
            self._selected_control_transport(device).transport, device_id=system_id
        ):
            return DeviceControlState.ELIGIBLE
        return (
            DeviceControlState.ACTIVE
            if _native_power_control_active(state)
            else DeviceControlState.ENABLED
        )

    def diagnostic_data(self) -> dict[str, Any]:
        return ZendureDiagnosticSanitizer().sanitize(
            {
                "status": self._status,
                "read_only": False,
                "native_control": "enabled" if self._control_enabled else "disabled",
                "active_control_path": (
                    _control_path_name(self._active_control_transport())
                    if self._control_enabled
                    else "Z-HA / Home Assistant entities"
                ),
                "selected_control_transport": (
                    self._selected_local_transport().value
                    if self._selected_local_transport() is not None
                    else None
                ),
                "local_handover": {
                    "required": self._selected_local_transport()
                    is ZendureTransport.LOCAL_MQTT,
                    "complete": self._local_handover_complete,
                    "cloud_bootstrap_active": (
                        self._selected_local_transport()
                        is ZendureTransport.LOCAL_MQTT
                        and not self._local_handover_complete
                        and self._active_control_transport()
                        is ZendureTransport.CLOUD_MQTT
                    ),
                },
                "selected_device": self._selected_device,
                "calibration_information": self._calibration_diagnostics(),
                "message_count": self._processed_messages,
                "capture_complete": self._capture_complete,
                "capture_reason": self._capture_reason,
                "error": self._error,
                "zensdk_poll_interval_seconds": ZENSDK_POLL_INTERVAL,
                "zensdk_devices": self._zensdk_diagnostics(),
                "zensdk_attempt_history": list(self._zensdk_attempt_history),
                "zensdk_last_write": (
                    getattr(self._zensdk_command_adapter, "diagnostics", lambda: None)()
                    if self._zensdk_command_adapter is not None else None
                ),
                "zensdk_last_writes_by_device": (
                    getattr(self._zensdk_command_adapter, "diagnostics_by_device", dict)()
                    if self._zensdk_command_adapter is not None else {}
                ),
                "zensdk_read_write_path_comparison": (
                    _zensdk_read_write_path_comparison(
                        self._selected_device,
                        self._zensdk_attempt_history,
                        (
                            getattr(self._zensdk_command_adapter, "diagnostics", lambda: None)()
                            if self._zensdk_command_adapter is not None else None
                        ),
                    )
                ),
                "hems_devices": [
                    {
                        "device_id": system_id,
                        **self._hems_gate.diagnostics(system_id),
                        **self._hems_activity_diagnostics(system_id),
                    }
                    for system_id in sorted(self._inventory.devices)
                ],
                "first_write_test": (
                    self._first_write_result.diagnostics()
                    if self._first_write_result is not None else None
                ),
                "command_verification": self._command_verification.diagnostics(),
                "group_ac_recovery": {
                    public_device_id(device_id): group_ac_recovery_diagnostics(
                        recovery, time.monotonic()
                    )
                    for device_id, recovery in self._group_ac_recovery.items()
                },
                "transport_metrics": self._transport_metrics.export(
                    self._command_verification.measurements()
                ),
                "read_source_selection": (
                    {
                        system_id: self._normalizer.source_diagnostics(system_id)
                        for system_id in sorted(self._inventory.devices)
                    }
                    if self._normalizer is not None
                    else {}
                ),
                "cloud_command_verification": (
                    self._transport.command_diagnostics
                    if self._transport is not None else {"commands": []}
                ),
                "cloud_mqtt": self._cloud_mqtt_diagnostics(),
                "local_mqtt": self._local_mqtt_diagnostics(),
                "last_command_result": self._last_command_result,
                "write_authority": self._transport_router.diagnostics(),
                "overview": self.overview_attributes(),
            }
        )

    def _calibration_diagnostics(self) -> dict[str, Any]:
        """Describe verified capability without exporting physical identity."""

        source = self._inventory.devices.get(self._selected_device or "")
        identity = source.native_identities[0] if (
            source is not None and source.native_identities
        ) else None
        matrix = resolve_zendure_device(identity) if identity is not None else None
        if matrix is None:
            return {
                "native_status_capability": VerificationLevel.UNKNOWN.value,
                "native_next_due_capability": VerificationLevel.UNKNOWN.value,
                "information_source": "bsfai_derived",
                "native_calibration_command": "unsupported",
            }
        calibration = matrix.calibration
        verified_native = bool(
            calibration.raw_status is VerificationLevel.VERIFIED
            or calibration.next_due_from_device is VerificationLevel.VERIFIED
        )
        return {
            "native_status_capability": calibration.raw_status.value,
            "native_next_due_capability": calibration.next_due_from_device.value,
            "information_source": (
                "verified_native" if verified_native else "bsfai_derived"
            ),
            "native_calibration_command": "unsupported",
        }

    async def async_run_first_write_test(self, *, device_id: str | None = None,
                                         recovery_original_w: float | None = None) -> NativeWriteVerification:
        """Run an explicit reversible test without enabling automatic control."""

        async with self._write_lock:
            target_id = device_id or self._selected_device
            source = self._inventory.devices.get(target_id or "")
            if _is_hyper_identity(source):
                if recovery_original_w is not None:
                    return await self._async_verify_hyper_cloud_property(
                        target_id, recovery_original_w=recovery_original_w)
                return await self._async_verify_hyper_cloud_property(target_id)
            if recovery_original_w is not None:
                raise ValueError("unsupported_recovery_device")
            if device_id is not None and device_id != self._selected_device:
                raise ValueError("unsupported_test_device")
            if self._bootstrap is None or self._selected_device is None:
                raise ValueError("native_device_not_ready")
            state = self._states.get(self._selected_device)
            source_device = self._inventory.devices.get(self._selected_device)
            if state is None or source_device is None:
                raise ValueError("native_device_not_ready")
            current = state.setpoints.output_limit_w
            now = datetime.now(timezone.utc)
            if (
                not current.valid or current.observed_at is None
                or (now - current.observed_at).total_seconds() > 15
            ):
                raise ValueError("output_limit_not_fresh")
            source_identity = source_device.native_identities[0]
            local_identity = NativeDeviceIdentity(
                transport=ZendureTransport.ZENSDK,
                device_id=source_identity.device_id,
                serial_number=source_identity.serial_number,
                product_id=source_identity.product_id,
                product_model=source_identity.product_model,
            )
            test_device = MainDevice(
                system_id=self._selected_device,
                display_name=source_device.display_name,
                model=source_device.model,
                profile_key=source_device.profile_key,
                control_state=DeviceControlState.ACTIVE,
                selected_transport=ZendureTransport.ZENSDK,
                available_transports=frozenset({ZendureTransport.ZENSDK}),
                native_identities=(local_identity,),
                online=True,
                hems_status=source_device.hems_status,
                hems_active=source_device.hems_active,
            )
            inventory = DeviceInventory(devices=(test_device,))
            original = float(current.value)
            profile = resolve_zendure_device(local_identity)
            maximum = profile.profile.capabilities.max_output_w if profile else original
            target = original + 1.0 if original < maximum else original - 1.0
            command = DeviceCommand(
                "output", output_limit_w=target, reason="native_first_write_test",
                should_write_mode=False, should_write_input=False,
                should_write_output=True,
            )
            request = NativeCommandRequest(
                self._selected_device, ZendureTransport.ZENSDK, command
            )
            context = NativeCommandContext(
                inventory=inventory, states={self._selected_device: state},
                selected_device_id=self._selected_device,
                native_control_enabled=True,
                available_transports=frozenset({ZendureTransport.ZENSDK}),
            )

            async def send(prop: str, value: float, _correlation: str):
                self._write_sequence += 1
                outcome = await async_write_zensdk_property(
                    self._bootstrap, self._selected_device, prop, int(value),
                    self._write_sequence, self._post_zensdk_write,
                    address_override=self._zensdk_address_overrides.get(
                        self._selected_device
                    ),
                )
                return TransportWriteResult(outcome.accepted, outcome.http_status)

            async def read():
                async with self._zensdk_poll_lock:
                    result = await async_read_zensdk_reports(
                        self._bootstrap,
                        self._get_json,
                        address_overrides=self._zensdk_address_overrides,
                    )
                self._record_zensdk_cycle(result)
                self._apply_messages(result.messages)
                for message in result.messages:
                    if message.device_candidate_id != self._selected_device:
                        continue
                    payload = message.parsed_payload or {}
                    properties = payload.get("properties", payload)
                    value = properties.get("outputLimit")
                    if isinstance(value, (int, float)):
                        return PropertyReadback(float(value), message.received_at)
                return None

            self._first_write_result = await async_verify_reversible_write(
                gate=NativeDeviceCommandGate(self._hems_gate), request=request,
                context=context, property_name="outputLimit",
                original_value=original, requested_value=target,
                send_property=send, read_property=read,
                verification_manager=self._command_verification,
            )
            self._notify()
            return self._first_write_result

    async def _async_verify_hyper_cloud_property(self, device_id: str, *,
                                                recovery_original_w: float | None = None) -> NativeWriteVerification:
        """One-watt Cloud property test, gated, fresh-read and restore required.

        The user-confirmed diagnostic owns this one write while the global
        controller is OFF. It uses the existing Cloud session and write lock,
        never grants authority to a coordinator and never switches AC mode.
        """
        if self._control_enabled:
            raise ValueError("disable_automatic_control_before_test")
        source = self._inventory.devices.get(device_id)
        state = self.fresh_device_state_map().get(device_id)
        if (self._bootstrap is None or self._transport is None or source is None
                or state is None or not _is_hyper_identity(source)
                or self._setup_status(device_id, True) != "configured"):
            raise ValueError("native_device_not_ready")
        if self._effective_control_transport(source).transport is not ZendureTransport.CLOUD_MQTT:
            raise ValueError("cloud_test_transport_not_selected")
        current = state.setpoints.output_limit_w
        now = datetime.now(timezone.utc)
        if (not current.valid or current.value is None or current.observed_at is None
                or not 0 <= (now - current.observed_at).total_seconds() <= 75):
            raise ValueError("output_limit_not_fresh")
        identities = tuple(i for i in source.native_identities
                           if i.transport is ZendureTransport.CLOUD_MQTT)
        if len(identities) != 1:
            raise ValueError("ambiguous_or_missing_device_identity")
        profile = resolve_zendure_device(identities[0])
        original = float(current.value)
        maximum = profile.profile.capabilities.max_output_w if profile else 0
        if not math.isfinite(original) or not 0 <= original <= maximum:
            raise ValueError("invalid_original_output_limit")
        if recovery_original_w is not None:
            recovery = float(recovery_original_w)
            # Recover a known original value after an interrupted one-watt
            # test, never a general setpoint or an automatic startup action.
            if (not math.isfinite(recovery) or not recovery.is_integer()
                    or not 0 <= recovery <= maximum or abs(original - recovery) > 1):
                raise ValueError("recovery_not_within_one_watt")
            original = recovery
        target = original + 1 if original < maximum else original - 1
        test_device = replace(source, control_state=DeviceControlState.ACTIVE,
                              selected_transport=ZendureTransport.CLOUD_MQTT)
        gate = NativeDeviceCommandGate(self._hems_gate)
        context = NativeCommandContext(
            inventory=DeviceInventory(devices=(test_device,)),
            states={device_id: state}, selected_device_id=device_id,
            native_control_enabled=True,
            available_transports=frozenset({ZendureTransport.CLOUD_MQTT}),
            required_state_valid=_fresh_native_state(state, device=source),
        )
        command = DeviceCommand(
            "output", output_limit_w=target, reason="native_first_write_test",
            should_write_mode=False, should_write_input=False,
            should_write_output=True,
        )
        request = NativeCommandRequest(device_id, ZendureTransport.CLOUD_MQTT, command)
        pending_verification_id = None

        async def send(prop: str, value: float, _correlation: str):
            nonlocal pending_verification_id
            if prop != "outputLimit" or value not in {original, target}:
                return TransportWriteResult(False)
            latest = self.fresh_device_state_map().get(device_id)
            if latest is None:
                return TransportWriteResult(False)
            async def send_authorized(authorized):
                return await self._transport.async_execute_authorized(
                    authorized, property_test=True,
                )
            checked, outcome = await gate.execute(
                replace(request, command=replace(command, output_limit_w=value)),
                replace(context, states={device_id: latest},
                        required_state_valid=_fresh_native_state(latest, device=source)),
                send_authorized,
            )
            if not checked.accepted or outcome is None:
                return TransportWriteResult(False)
            pending_verification_id = next(iter(outcome.verification_ids), None)
            return TransportWriteResult(outcome.status is CloudCommandStatus.SENT)

        async def read():
            await self._transport.async_request_state(device_id)
            # Use this exact transport command's genuine report, not a sensor
            # cache which may contain a retained packet after reconnection.
            record = next((c for c in self._transport.command_diagnostics.get("commands", ())
                           if c.get("command_id") == pending_verification_id), None)
            if record and record.get("readback_at") and record.get("readback_value") is not None:
                raw_observed = record["readback_at"]
                observed = raw_observed if isinstance(raw_observed, datetime) else datetime.fromisoformat(raw_observed)
                return PropertyReadback(float(record["readback_value"]), observed)
            return None

        self._first_write_result = await async_verify_reversible_write(
            gate=gate, request=request, context=context,
            property_name="outputLimit", original_value=original,
            requested_value=target, send_property=send, read_property=read,
            timeout=75, poll_interval=1,
            verification_manager=self._command_verification,
        )
        self._notify()
        return self._first_write_result

    async def async_execute_device_command(
        self, command: DeviceCommand, *, device_id: str | None = None
    ) -> CommandExecutionResult:
        """Route one neutral command through the native stack to its target."""

        target_device_id = device_id or self._selected_device
        if target_device_id is None:
            return self._remember_command_result(_command_result(
                CommandExecutionStatus.SKIPPED, "native_transport_not_ready"
            ))
        if (
            target_device_id != self._selected_device
            and target_device_id == self._migration_bound_device
        ):
            return self._remember_command_result(_command_result(
                CommandExecutionStatus.SKIPPED, "native_migration_writer_conflict"
            ))
        if target_device_id != self._selected_device:
            device = self._inventory.devices.get(target_device_id)
            supported = bool(
                device is not None
                and device.control_state is not DeviceControlState.UNSUPPORTED
            )
            if self._setup_status(target_device_id, supported) != "configured":
                return self._remember_command_result(_command_result(
                    CommandExecutionStatus.SKIPPED,
                    "native_device_setup_incomplete",
                ))

        standby_confirmation = (
            command.metadata.get(SMART_MODE_STANDBY_CONFIRMED_METADATA_KEY) is True
        )
        standby_generation = command.metadata.get(
            SMART_MODE_STANDBY_GENERATION_METADATA_KEY
        )
        if not standby_confirmation and _requests_active_direction(command):
            # A new target cancels a pending persistent-standby write before it
            # can wait behind the serialized transport lock.
            self._cancel_smart_mode_standby(target_device_id)

        if not self._control_enabled:
            return self._remember_command_result(_command_result(
                CommandExecutionStatus.SKIPPED, "native_control_disabled"
            ))
        standby_request_generation = self._smart_mode_standby_generations.get(
            target_device_id, 0
        )
        async with self._write_lock:
            if standby_confirmation and (
                standby_generation
                != self._smart_mode_standby_generations.get(target_device_id, 0)
            ):
                return self._remember_command_result(_command_result(
                    CommandExecutionStatus.SKIPPED,
                    "native_smart_mode_standby_superseded",
                ))
            if self._status != STATUS_OBSERVING:
                return self._remember_command_result(_command_result(
                    CommandExecutionStatus.SKIPPED, "native_transport_not_ready"
                ))
            state = self._states.get(target_device_id)
            source_device = self._inventory.devices.get(target_device_id)
            if (
                state is None
                or source_device is None
                or not _fresh_native_state(state, device=source_device)
            ):
                return self._remember_command_result(_command_result(
                    CommandExecutionStatus.SKIPPED, "native_state_not_fresh"
                ))
            selection = self._effective_control_transport(source_device)
            control_transport = selection.transport
            self._transport_router.select(
                target_device_id,
                control_transport,
            )
            if control_transport is None:
                self._transport_router.update_readiness(
                    ready=False,
                    reason=selection.reason,
                )
                return self._remember_command_result(_command_result(
                    CommandExecutionStatus.SKIPPED,
                    f"native_{selection.reason}",
                ))
            transport_ready = self._control_transport_ready(
                control_transport, device_id=target_device_id
            )
            self._transport_router.update_readiness(
                ready=transport_ready,
                reason=(
                    "ready"
                    if transport_ready
                    else f"{control_transport.value}_not_ready"
                ),
            )
            if not transport_ready:
                return self._remember_command_result(_command_result(
                    CommandExecutionStatus.SKIPPED,
                    f"native_{control_transport.value}_not_ready",
                ))
            source_identities = tuple(
                identity for identity in source_device.native_identities
                if identity.transport is ZendureTransport.CLOUD_MQTT
            )
            if len(source_identities) != 1:
                return self._remember_command_result(_command_result(
                    CommandExecutionStatus.SKIPPED, "native_identity_not_unique"
                ))
            source_identity = source_identities[0]
            control_identity = NativeDeviceIdentity(
                transport=control_transport,
                device_id=source_identity.device_id,
                serial_number=source_identity.serial_number,
                product_id=source_identity.product_id,
                product_model=source_identity.product_model,
            )
            active_device = replace(
                source_device,
                control_state=DeviceControlState.ACTIVE,
                selected_transport=control_transport,
                available_transports=frozenset({control_transport}),
                native_identities=(control_identity,),
            )
            ace1500_standalone = bool(
                active_device.profile_key == ACE1500_PROFILE_KEY
                and self.ace1500_mode_for(target_device_id)
                == ACE1500_MODE_STANDALONE
            )
            ace1500_mode = (
                self.ace1500_mode_for(target_device_id)
                if active_device.profile_key == ACE1500_PROFILE_KEY
                else None
            )
            ace1500_directional_command = any((
                command.should_write_mode,
                command.should_write_input,
                command.should_write_output,
            ))
            ace1500_mode_needs_apply = bool(
                ace1500_mode is not None
                and ace1500_directional_command
                and self._ace1500_applied_modes.get(target_device_id)
                != ace1500_mode
            )
            command_for_device = command
            if ace1500_mode is not None:
                command_for_device = replace(
                    command,
                    input_limit_w=(
                        float(ace1500_input_limit_w(command.input_limit_w))
                        if ace1500_standalone
                        and command.ac_mode == "input"
                        else (
                            0.0
                            if ace1500_standalone
                            else command.input_limit_w
                        )
                    ),
                    output_limit_w=(
                        0.0 if ace1500_standalone else command.output_limit_w
                    ),
                    metadata={
                        **command.metadata,
                        ACE1500_MODE_METADATA_KEY: ace1500_mode,
                    },
                )
            # Presentation-only diagnosis. It never changes the command or retry policy.
            grid_diagnostic = self._grid_connection_diagnostics.setdefault(
                target_device_id, GridConnectionDiagnostic()
            )
            was_active = grid_diagnostic.active
            grid_diagnostic.observe(state, command_for_device, now=datetime.now(timezone.utc))
            if grid_diagnostic.active != was_active:
                self._notify()
            final_command = (
                command_for_device
                if ace1500_mode_needs_apply
                else _skip_matching_writes(
                    command_for_device,
                    state,
                    local_hyper=(
                        control_transport is ZendureTransport.LOCAL_MQTT
                        and active_device.profile_key == "Hyper 2000"
                    ),
                )
            )
            group_retry = None
            if command.metadata.get("group_allocation"):
                recovery = self._group_ac_recovery.setdefault(
                    target_device_id, GroupAcRecoveryState()
                )
                group_retry = group_ac_recovery_needed(
                    recovery, command_for_device, state,
                    now=datetime.now(timezone.utc), monotonic_now=time.monotonic(),
                )
                if group_retry is not None:
                    # Matching limits can coexist with zero physical AC flow.
                    # Retry only after confirmation and within the per-device budget.
                    final_command = replace(
                        final_command,
                        should_write_mode=bool(group_retry),
                        should_write_input=bool(group_retry and command.ac_mode == "input"),
                        should_write_output=bool(group_retry and command.ac_mode == "output"),
                        skipped=False if group_retry else final_command.skipped,
                        skip_reason="none" if group_retry else final_command.skip_reason,
                    )
            else:
                self._group_ac_recovery.pop(target_device_id, None)
            final_command = replace(
                final_command,
                metadata={
                    **final_command.metadata,
                    SMART_MODE_ALWAYS_ONE_METADATA_KEY:
                        self._always_smart_mode_1,
                },
            )
            if standby_confirmation:
                final_command = replace(
                    final_command,
                    metadata={
                        **final_command.metadata,
                        SMART_MODE_STANDBY_CONFIRMED_METADATA_KEY: True,
                        SMART_MODE_STANDBY_FORCE_WRITE_METADATA_KEY: True,
                        SMART_MODE_STANDBY_GENERATION_METADATA_KEY:
                            standby_generation,
                    },
                )
            offgrid_power = getattr(state, "offgrid_power_w", None)
            final_command = replace(
                final_command,
                metadata={
                    **final_command.metadata,
                    "native_offgrid_power_w": (
                        float(offgrid_power.value)
                        if offgrid_power is not None and offgrid_power.valid
                        else None
                    ),
                },
            )
            if not _has_writes(final_command):
                return self._remember_command_result(_command_result(
                    CommandExecutionStatus.SKIPPED, "native_setpoints_unchanged"
                ))
            if ace1500_standalone and final_command.should_write_input:
                last_input_write = self._ace1500_last_input_write.get(
                    target_device_id
                )
                requested_input = int(final_command.input_limit_w)
                input_unchanged = bool(
                    last_input_write is not None
                    and last_input_write[0] == requested_input
                )
                input_write_cooling_down = bool(
                    last_input_write is not None
                    and time.monotonic() - last_input_write[1]
                    < ACE1500_INPUT_WRITE_INTERVAL_SECONDS
                )
                if input_unchanged or input_write_cooling_down:
                    final_command = replace(
                        final_command,
                        should_write_input=False,
                    )
            ace1500_direct_input_write = bool(
                ace1500_standalone and final_command.should_write_input
            )
            if not _has_writes(final_command):
                return self._remember_command_result(_command_result(
                    CommandExecutionStatus.SKIPPED,
                    "ace1500_input_flash_write_cooldown",
                ))
            request = NativeCommandRequest(
                target_device_id, control_transport, final_command
            )
            stop_requested_at = datetime.now(timezone.utc)
            context = NativeCommandContext(
                inventory=DeviceInventory(devices=(active_device,)),
                states={target_device_id: state},
                selected_device_id=target_device_id,
                native_control_enabled=True,
                available_transports=frozenset({control_transport}),
                migration_blocked=(
                    target_device_id != self._selected_device
                    and target_device_id == self._migration_bound_device
                ),
            )
            executor = None
            expected_status = None
            if (
                control_transport is ZendureTransport.ZENSDK
                and self._zensdk_command_adapter is not None
            ):
                executor = self._zensdk_command_adapter.execute
                expected_status = ZenSdkCommandStatus.SENT
            elif (
                control_transport is ZendureTransport.LOCAL_MQTT
                and self._local_transport is not None
            ):
                executor = self._local_transport.async_execute_authorized
                expected_status = LocalMqttCommandStatus.SENT
            elif (
                control_transport is ZendureTransport.CLOUD_MQTT
                and self._transport is not None
            ):
                executor = self._transport.async_execute_authorized
                expected_status = CloudCommandStatus.SENT
            if executor is None:
                return self._remember_command_result(_command_result(
                    CommandExecutionStatus.SKIPPED,
                    "native_local_transport_not_implemented",
                ))
            authority_generation = self._transport_router.snapshot.generation

            async def execute_authorized(authorized):
                if group_retry:
                    record_group_ac_retry(recovery, time.monotonic())
                    _LOGGER.debug(
                        "Retrying group AC %s for %s after missing physical flow (attempt %s)",
                        command.ac_mode, target_device_id, recovery.retries,
                    )
                return await self._transport_router.execute(
                    device_id=authorized.device_id,
                    transport=authorized.transport,
                    generation=authority_generation,
                    command=authorized,
                    sender=executor,
                )

            gate, transport = await NativeDeviceCommandGate(self._hems_gate).execute(
                request, context, execute_authorized
            )
            if not gate.accepted or transport is None:
                return self._remember_command_result(_command_result(
                    CommandExecutionStatus.SKIPPED,
                    ",".join(gate.reasons) or "native_gate_blocked",
                ))
            if transport.status is not expected_status:
                return self._remember_command_result(_command_result(
                    CommandExecutionStatus.FAILED, transport.reason
                ))
            if ace1500_direct_input_write:
                self._ace1500_last_input_write[target_device_id] = (
                    int(final_command.input_limit_w),
                    time.monotonic(),
                )
            if ace1500_mode_needs_apply:
                self._ace1500_applied_modes[target_device_id] = ace1500_mode
            if (
                not standby_confirmation
                and self._should_delay_smart_mode_standby(
                    source_device,
                    control_transport,
                    final_command,
                )
                and standby_request_generation
                == self._smart_mode_standby_generations.get(target_device_id, 0)
            ):
                self._schedule_smart_mode_standby(
                    device_id=target_device_id,
                    transport=control_transport,
                    command=final_command,
                    stop_requested_at=stop_requested_at,
                )
            return self._remember_command_result(CommandExecutionResult(
                status=CommandExecutionStatus.APPLIED,
                reason=transport.reason,
                mode_written=final_command.should_write_mode,
                input_written=final_command.should_write_input,
                output_written=final_command.should_write_output,
            ))

    def _should_delay_smart_mode_standby(
        self,
        device: MainDevice,
        transport: ZendureTransport,
        command: DeviceCommand,
    ) -> bool:
        """Limit the delayed persistent-mode policy to verified model paths."""

        identity = _identity_for_transport(device, transport)
        matrix = resolve_zendure_device(identity) if identity is not None else None
        return bool(
            not self._always_smart_mode_1
            and matrix is not None
            and matrix.smart_mode_standby_value == 0
            and matrix.property_write_level(transport, "smartMode")
            is VerificationLevel.VERIFIED
            and float(command.input_limit_w) == 0
            and float(command.output_limit_w) == 0
            and any((
                command.should_write_mode,
                command.should_write_input,
                command.should_write_output,
            ))
        )

    def _cancel_smart_mode_standby(self, device_id: str | None = None) -> None:
        """Invalidate pending persistent-standby writes per device."""

        device_ids = (
            tuple(self._smart_mode_standby_tasks)
            if device_id is None
            else (device_id,)
        )
        for target_id in device_ids:
            self._smart_mode_standby_generations[target_id] = (
                self._smart_mode_standby_generations.get(target_id, 0) + 1
            )
            task = self._smart_mode_standby_tasks.pop(target_id, None)
            if task is not None and task is not asyncio.current_task():
                task.cancel()
        if device_id is None or device_id == self._selected_device:
            self._smart_mode_standby_task = self._smart_mode_standby_tasks.get(
                self._selected_device or ""
            )

    def _schedule_smart_mode_standby(
        self,
        *,
        device_id: str,
        transport: ZendureTransport,
        command: DeviceCommand,
        stop_requested_at: datetime,
    ) -> None:
        """Start tracking one explicit zero-power stop for sustained standby."""

        self._cancel_smart_mode_standby(device_id)
        generation = self._smart_mode_standby_generations[device_id]
        task = asyncio.create_task(
            self._async_apply_smart_mode_standby_after_idle(
                generation=generation,
                device_id=device_id,
                transport=transport,
                command=command,
                stop_requested_at=stop_requested_at,
            )
        )
        self._smart_mode_standby_tasks[device_id] = task
        if device_id == self._selected_device:
            self._smart_mode_standby_task = task

    async def _async_apply_smart_mode_standby_after_idle(
        self,
        *,
        generation: int,
        device_id: str,
        transport: ZendureTransport,
        command: DeviceCommand,
        stop_requested_at: datetime,
    ) -> None:
        """Use persistent standby only after confirmed zero setpoints stay stable."""

        task = asyncio.current_task()
        loop = asyncio.get_running_loop()
        confirmation_deadline = (
            loop.time() + SMART_MODE_STANDBY_CONFIRMATION_TIMEOUT_SECONDS
        )
        idle_since: float | None = None
        try:
            while True:
                await asyncio.sleep(SMART_MODE_STANDBY_POLL_INTERVAL_SECONDS)
                if generation != self._smart_mode_standby_generations.get(device_id, 0):
                    return
                if (
                    self._status != STATUS_OBSERVING
                    or not self._control_enabled
                ):
                    return
                device = self._inventory.devices.get(device_id)
                state = self._states.get(device_id)
                if (
                    device is None
                    or state is None
                    or not _fresh_native_state(state, device=device)
                ):
                    return
                identity = _identity_for_transport(device, transport)
                matrix = (
                    resolve_zendure_device(identity)
                    if identity is not None
                    else None
                )
                if matrix is None or matrix.smart_mode_standby_value != 0:
                    return
                if self._effective_control_transport(device).transport is not transport:
                    return

                setpoint_confirmation = _confirmed_zero_setpoints(
                    state,
                    now=datetime.now(timezone.utc),
                    requested_at=stop_requested_at,
                )
                if setpoint_confirmation is None:
                    if loop.time() >= confirmation_deadline:
                        return
                    continue
                if not setpoint_confirmation:
                    return
                if idle_since is None:
                    idle_since = loop.time()
                if loop.time() - idle_since < SMART_MODE_STANDBY_DELAY_SECONDS:
                    continue

                confirmed_command = replace(
                    command,
                    should_write_mode=True,
                    should_write_input=False,
                    should_write_output=False,
                    metadata={
                        **command.metadata,
                        SMART_MODE_STANDBY_CONFIRMED_METADATA_KEY: True,
                        SMART_MODE_STANDBY_FORCE_WRITE_METADATA_KEY: True,
                        SMART_MODE_STANDBY_GENERATION_METADATA_KEY: generation,
                    },
                )
                await self.async_execute_device_command(
                    confirmed_command, device_id=device_id
                )
                return
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - isolate delayed standby write
            _LOGGER.warning(
                "Delayed Zendure standby Smart Mode write failed: %s",
                _safe_reason(error),
            )
        finally:
            if self._smart_mode_standby_tasks.get(device_id) is task:
                self._smart_mode_standby_tasks.pop(device_id, None)
            if (
                device_id == self._selected_device
                and self._smart_mode_standby_task is task
            ):
                self._smart_mode_standby_task = None

    def selected_offgrid_mode(self) -> str | None:
        """Return the selected system's current, documented native off-grid mode."""

        state = self.selected_device_state()
        if state is None:
            return None
        observed = state.diagnostics.get("gridOffMode")
        if observed is None or not observed.valid or isinstance(observed.value, bool):
            return None
        try:
            numeric = int(observed.value)
        except (TypeError, ValueError, OverflowError):
            return None
        if numeric != observed.value:
            return None
        return {0: "normal", 1: "eco", 2: "off"}.get(numeric)

    def native_offgrid_mode_control_available(self) -> bool:
        """Check whether a manual mode write can use the guarded ZenSDK path."""

        if (
            not self._control_enabled
            or self._status != STATUS_OBSERVING
            or self._selected_device is None
        ):
            return False
        state = self._states.get(self._selected_device)
        device = self._inventory.devices.get(self._selected_device)
        if state is None or device is None or not _fresh_native_state(state, device=device):
            return False
        if self.selected_offgrid_mode() is None:
            return False
        if self._effective_control_transport(device).transport is not ZendureTransport.ZENSDK:
            return False
        if not self._control_transport_ready(ZendureTransport.ZENSDK):
            return False
        matrix = resolve_zendure_device(device.native_identities[0]) if device.native_identities else None
        return bool(
            matrix is not None
            and matrix.native_control_approved
            and matrix.property_write_level(
                ZendureTransport.ZENSDK, "gridOffMode"
            ) is VerificationLevel.VERIFIED
        )

    async def async_select_offgrid_mode(self, option: str) -> CommandExecutionResult:
        """Send a user-selected native off-grid mode through the command gate."""

        if option not in {"normal", "eco", "off"}:
            return self._remember_command_result(_command_result(
                CommandExecutionStatus.SKIPPED, "invalid_offgrid_mode"
            ))
        if not self.native_offgrid_mode_control_available():
            return self._remember_command_result(_command_result(
                CommandExecutionStatus.SKIPPED, "native_offgrid_control_not_ready"
            ))
        command = DeviceCommand(
            ac_mode="output",
            input_limit_w=0,
            output_limit_w=0,
            reason="manual_offgrid_mode_selection",
            should_write_mode=False,
            should_write_input=False,
            should_write_output=False,
            should_write_offgrid_mode=True,
            offgrid_mode=option,
        )
        return await self.async_execute_device_command(command)

    def _remember_command_result(
        self, result: CommandExecutionResult
    ) -> CommandExecutionResult:
        """Keep one privacy-safe dispatch outcome for field diagnostics."""

        self._last_command_result = {
            "status": str(result.status),
            "reason": str(result.reason),
            "mode_written": bool(result.mode_written),
            "input_written": bool(result.input_written),
            "output_written": bool(result.output_written),
            "recorded_at": datetime.now(timezone.utc),
        }
        return result

    async def _discover_startup_bootstrap(self) -> tuple[Any, bool]:
        """Use a locally verified cache only when Cloud cannot be reached."""

        client = ZendureCloudClient(self._post_json)
        try:
            return await client.async_discover(self._app_token or ""), False
        except ZendureCloudError as error:
            if error.reason not in {"cannot_connect", "timeout"}:
                raise
            bootstrap = cached_local_bootstrap(
                self._device_setups,
                self._selected_device,
                self._controlled_group_members,
            )
            if bootstrap is None:
                raise
            # MQTT identities are verified by the local transport's fresh
            # property and connection gates before any control is allowed.
            if any(
                record.get("setup_status") == "configured"
                and record.get("transport") == ZendureTransport.LOCAL_MQTT.value
                for record in self._device_setups.values()
                if isinstance(record, Mapping)
            ) and self._local_mqtt_credentials is None:
                raise
            # ZenSDK identities must be verified by a live LAN report.
            probe = await async_read_zensdk_reports(
                bootstrap,
                self._get_json,
                address_overrides=self._zensdk_address_overrides,
            )
            confirmed = {
                message.device_candidate_id
                for message in probe.messages
                if message.transport == "zensdk"
            }
            required = frozenset(
                item.candidate.candidate_id for item in bootstrap.devices
                if self._device_setups[item.candidate.candidate_id].get("transport")
                == ZendureTransport.ZENSDK.value
            )
            if not required.issubset(confirmed):
                raise
            return bootstrap, True

    async def _async_run(self) -> None:
        try:
            self._set_status(STATUS_DISCOVERING)
            bootstrap, offline_bootstrap = await self._discover_startup_bootstrap()
            self._bootstrap_source = "local_verified" if offline_bootstrap else "cloud"
            self._bootstrap = bootstrap
            bootstrap.register_candidates(self._inventory)
            for candidate_id in tuple(self._inventory.candidates):
                self._inventory.add_observed_system(
                    candidate_id,
                    system_id=candidate_id,
                )
            selected_transport = self._startup_transport()
            device_transports = self._device_transport_preferences(
                tuple(item.candidate.candidate_id for item in bootstrap.devices)
            )
            # ACE devices configured for Local MQTT must not be proxied to
            # Zendure Cloud while waiting for their first local report.
            local_only = frozenset(
                item.candidate.candidate_id for item in bootstrap.devices
                if device_transports.get(item.candidate.candidate_id)
                is ZendureTransport.LOCAL_MQTT
                and (matrix := resolve_zendure_device(item.candidate.identity)) is not None
                and matrix.profile_key == ACE1500_PROFILE_KEY
            )
            use_cloud_mqtt = not offline_bootstrap and any(
                transport is not ZendureTransport.ZENSDK
                and device_id not in local_only
                for device_id, transport in device_transports.items()
            )
            if not local_only and selected_transport is not ZendureTransport.ZENSDK:
                use_cloud_mqtt = not offline_bootstrap
            self._normalizer = NativeSourceFusion(
                bootstrap,
                preferred_transport=selected_transport,
                preferred_transports=device_transports,
            )
            self._zensdk_command_adapter = ZendureZenSdkCommandAdapter(
                bootstrap,
                self._post_zensdk_write,
                self._command_verification,
                address_overrides=self._zensdk_address_overrides,
            )
            zensdk = await async_read_zensdk_reports(
                bootstrap,
                self._get_json,
                address_overrides=self._zensdk_address_overrides,
            )
            self._record_zensdk_cycle(zensdk)
            self._transport = (
                ZendureCloudMqttTransport(
                    bootstrap,
                    # Zendure routes account Cloud telemetry only to the assigned
                    # client identity.  Local selections still need that proven
                    # Cloud session while their Legacy handover is pending.
                    use_assigned_client_id=True,
                )
                if use_cloud_mqtt
                else None
            )
            if (
                ZendureTransport.LOCAL_MQTT in device_transports.values()
                and self._local_mqtt_credentials is not None
            ):
                candidate = ZendureLocalMqttTransport(
                    bootstrap, self._local_mqtt_credentials,
                    enable_cloud_bridge=not offline_bootstrap,
                    cloud_bridge_excluded_device_ids=frozenset(
                        item.candidate.identity.device_id for item in bootstrap.devices
                        if item.candidate.candidate_id in local_only
                        and item.candidate.identity.device_id
                    ),
                )
                if candidate.topics:
                    self._local_transport = candidate
                    try:
                        await self._local_transport.async_start()
                    except Exception as error:
                        _LOGGER.warning(
                            "Zendure Local MQTT remains unavailable: %s",
                            _safe_reason(error),
                        )
            self._set_status(STATUS_CONNECTING)
            self._set_status(STATUS_CAPTURING)
            if self._transport is not None:
                capture = await async_capture_initial_sync(
                    bootstrap,
                    self._transport,
                    initial_messages=zensdk.messages,
                    zensdk_attempts=zensdk.attempts,
                    completion_transport=(
                        ZendureTransport.CLOUD_MQTT.value
                        if use_cloud_mqtt
                        else None
                    ),
                )
            else:
                capture = capture_zensdk_initial_sync(
                    bootstrap,
                    messages=zensdk.messages,
                    zensdk_attempts=zensdk.attempts,
                    selected_device_id=self._selected_device,
                )
            self._capture_complete = capture.complete
            self._capture_reason = capture.completion_reason
            exported = await self._hass.async_add_executor_job(
                partial(
                    export_initial_sync_capture,
                    capture,
                    config_directory=self._hass.config.config_dir,
                )
            )
            self._capture_path = str(exported.path)
            self._consume_captured_messages(capture.messages)
            if self._capture_failure_is_fatal(capture.completion_reason):
                self._error = capture.completion_reason
                self._set_status(STATUS_ERROR)
                return
            self._set_status(STATUS_OBSERVING)
            if not offline_bootstrap and self._remember_local_identities is not None:
                confirmed = frozenset(
                    message.device_candidate_id
                    for message in zensdk.messages
                    if message.transport == "zensdk"
                )
                if confirmed:
                    self._remember_local_identities(bootstrap, confirmed)
            self._initialize_zensdk_schedule(asyncio.get_running_loop().time())
            while True:
                self._consume_messages()
                self._consume_local_messages()
                loop = asyncio.get_running_loop()
                await self._async_poll_zensdk(now_monotonic=loop.time())
                self._refresh_snapshots()
                await self._async_refresh_cloud_telemetry()
                await self._advance_local_handover()
                self._notify()
                await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self._transport_router.update_readiness(
                ready=False,
                reason="runtime_error",
            )
            self._error = _safe_reason(error)
            self._set_status(STATUS_ERROR)
            _LOGGER.warning(
                "Native Zendure read-only test stopped: %s", self._error
            )
            if self._transport is not None:
                await self._transport.async_stop()
            if self._local_transport is not None:
                await self._local_transport.async_stop()

    async def _async_refresh_cloud_telemetry(self) -> None:
        """Refresh sparse account telemetry even while regulation is disabled."""
        transport = self._transport
        if transport is None or transport.state is not ConnectionState.CONNECTED:
            return
        now = datetime.now(timezone.utc)
        for system_id, state in tuple(self._states.items()):
            if self._device_configured_transport(system_id) not in (None, ZendureTransport.CLOUD_MQTT):
                continue
            if cloud_telemetry_refresh_needed(state, now=now):
                await transport.async_request_state(system_id)

    def _capture_failure_is_fatal(self, reason: str) -> bool:
        """Keep a proven local transport alive when Cloud observation fails."""

        if reason.startswith("zensdk_initial_sync"):
            return False
        if reason in {"initial_sync_quiet", "hard_timeout"}:
            return False
        if (
            self._selected_local_transport() is ZendureTransport.LOCAL_MQTT
            and self._local_transport is not None
            and self._local_transport.state is ConnectionState.CONNECTED
        ):
            return False
        return not (
            self._startup_transport() is ZendureTransport.ZENSDK
            and self._selected_device is not None
            and self._selected_device in self._zensdk_last_success
        )

    async def _post_json(self, url: str, **kwargs: Any) -> _JsonPayloadResponse:
        session = async_get_clientsession(self._hass)
        async with session.post(url, **kwargs) as response:
            payload = await response.json(content_type=None)
        return _JsonPayloadResponse(payload, response.status)

    async def _post_zensdk_write(
        self, url: str, **kwargs: Any
    ) -> _JsonPayloadResponse:
        """Capture the LAN write's HTTP status without waiting on a body parse."""

        session = async_get_clientsession(self._hass)
        async with session.post(url, **kwargs) as response:
            return _JsonPayloadResponse(None, response.status)

    async def _get_json(self, url: str, **kwargs: Any) -> _JsonPayloadResponse:
        session = async_get_clientsession(self._hass)
        async with session.get(url, **kwargs) as response:
            payload = (
                await response.json(content_type=None)
                if response.status == 200
                else None
            )
            return _JsonPayloadResponse(payload, response.status)

    def _consume_messages(self) -> None:
        if self._transport is None or self._normalizer is None:
            return
        messages = self._transport.messages
        start = 0
        if self._last_processed_message is not None:
            for index, message in enumerate(messages):
                if message is self._last_processed_message:
                    start = index + 1
                    break
        new_messages = messages[start:]
        self._apply_messages(new_messages)
        if new_messages:
            self._last_processed_message = new_messages[-1]

    def _consume_local_messages(self) -> None:
        if self._local_transport is None or self._normalizer is None:
            return
        messages = self._local_transport.messages
        start = 0
        last_processed = self._last_processed_local_message
        if last_processed is not None:
            for index, message in enumerate(messages):
                if message is last_processed:
                    start = index + 1
                    break
        new_messages = messages[start:]
        self._apply_messages(new_messages)
        if new_messages:
            self._last_processed_local_message = new_messages[-1]

    def _consume_captured_messages(self, messages: tuple[Any, ...]) -> None:
        """Apply ZenSDK seed data and MQTT messages captured during startup."""

        self._apply_messages(messages)
        cloud_messages = [
            message for message in messages if message.transport == "cloud_mqtt"
        ]
        if cloud_messages:
            self._last_processed_message = cloud_messages[-1]

    async def _async_poll_zensdk(self, *, now_monotonic: float | None = None) -> None:
        if self._bootstrap is None:
            return
        current = (
            asyncio.get_running_loop().time()
            if now_monotonic is None else now_monotonic
        )
        due = self._due_zensdk_devices(current)
        if not due:
            return
        async with self._zensdk_poll_lock:
            result = await async_read_zensdk_reports(
                self._bootstrap,
                self._get_json,
                candidate_ids=frozenset(due),
                address_overrides=self._zensdk_address_overrides,
            )
        # Start the retry delay after the request finishes. Measuring it from
        # the poll's start can consume the whole backoff while trying the
        # device-list IP and derived hostname sequentially, causing immediate
        # retries after slow timeouts.
        completed = asyncio.get_running_loop().time()
        self._record_zensdk_cycle(result)
        self._apply_messages(result.messages)
        for candidate_id in due:
            self._schedule_zensdk_poll(candidate_id, completed)

    async def async_refresh_selected_zensdk_state(self, *, device_id: str | None = None) -> bool:
        """Poll the selected ZenSDK device once for an urgent phase update.

        A phase meter can trigger a limit reduction while its last device
        output report still shows the previous command. One short local read
        lets the same control cycle use the device's current output when the
        normal poll is not already in flight. If a poll is running, keep the
        conservative command history and let that poll finish normally.
        """

        target = device_id or self._selected_device
        if (
            not self._control_enabled
            or self._bootstrap is None
            or target is None
            or self._normalizer is None
        ):
            return False
        device = self._inventory.devices.get(target)
        if (
            device is None
            or self._selected_control_transport(device).transport
            is not ZendureTransport.ZENSDK
            or self._zensdk_poll_lock.locked()
        ):
            return False

        # Do not let a slow LAN request delay the urgent control cycle. The
        # no-await lock check above avoids queueing behind a normal poll.
        async with self._zensdk_poll_lock:
            result = await async_read_zensdk_reports(
                self._bootstrap,
                self._get_json,
                timeout=ZENSDK_URGENT_POLL_TIMEOUT,
                candidate_ids=frozenset({target}),
                address_overrides=self._zensdk_address_overrides,
            )
        if not any(
            message.device_candidate_id == target
            and message.transport == "zensdk"
            for message in result.messages
        ):
            return False

        completed = asyncio.get_running_loop().time()
        self._record_zensdk_cycle(result)
        self._apply_messages(result.messages)
        self._schedule_zensdk_poll(target, completed)
        self._refresh_snapshots()
        self._notify()
        return True

    def _initialize_zensdk_schedule(self, now_monotonic: float) -> None:
        """Schedule every supported local device independently."""

        for candidate_id in self._zensdk_last_result:
            self._schedule_zensdk_poll(candidate_id, now_monotonic)

    def _schedule_zensdk_poll(
        self, candidate_id: str, now_monotonic: float
    ) -> None:
        failures = self._zensdk_failures.get(candidate_id, 0)
        delay = (
            ZENSDK_POLL_INTERVAL
            if failures == 0
            else min(
                ZENSDK_MAX_RETRY_INTERVAL,
                ZENSDK_POLL_INTERVAL * (2 ** min(failures, 4)),
            )
        )
        self._zensdk_poll_delay[candidate_id] = delay
        self._zensdk_next_poll[candidate_id] = now_monotonic + delay

    def _due_zensdk_devices(self, now_monotonic: float) -> tuple[str, ...]:
        return tuple(
            candidate_id
            for candidate_id, due_at in sorted(self._zensdk_next_poll.items())
            if now_monotonic >= due_at
        )

    def _record_zensdk_cycle(self, result: ZenSdkReadResult) -> None:
        self._entity_overview_cache = None
        recorded_at = datetime.now(timezone.utc)
        for attempt in result.attempts:
            self._zensdk_attempt_history.append(
                {
                    "recorded_at": recorded_at,
                    "device_id": attempt.device_candidate_id,
                    "address_source": attempt.address_source,
                    "result": attempt.result,
                    "http_status": attempt.http_status,
                }
            )
            if attempt.result == "success":
                self._zensdk_last_success_source[
                    attempt.device_candidate_id
                ] = attempt.address_source
        if len(self._zensdk_attempt_history) > ZENSDK_DEBUG_ATTEMPT_LIMIT:
            del self._zensdk_attempt_history[:-ZENSDK_DEBUG_ATTEMPT_LIMIT]
        successful: dict[str, datetime] = {}
        for message in result.messages:
            device_id = message.device_candidate_id
            if device_id is not None and message.transport == "zensdk":
                successful[device_id] = max(
                    successful.get(device_id, message.received_at), message.received_at
                )
        attempted = {item.device_candidate_id for item in result.attempts}
        last_results = {
            candidate_id: next(
                item.result
                for item in reversed(result.attempts)
                if item.device_candidate_id == candidate_id
            )
            for candidate_id in attempted
        }
        for candidate_id in attempted:
            self._zensdk_last_attempt_at[candidate_id] = recorded_at
            self._zensdk_last_result[candidate_id] = last_results[candidate_id]
            if candidate_id in successful:
                self._zensdk_failures[candidate_id] = 0
                self._zensdk_last_success[candidate_id] = successful[candidate_id]
                if self._normalizer is not None:
                    self._set_normalizer_online(candidate_id, True)
                if candidate_id in self._inventory.devices:
                    self._inventory.mark_available(candidate_id)
                continue
            failures = self._zensdk_failures.get(candidate_id, 0) + 1
            self._zensdk_failures[candidate_id] = failures
            if failures >= ZENSDK_OFFLINE_AFTER_FAILURES:
                if self._normalizer is not None:
                    self._set_normalizer_online(candidate_id, False)
                if candidate_id in self._inventory.devices:
                    self._inventory.mark_unavailable(candidate_id)

    def _set_normalizer_online(self, system_id: str, online: bool) -> None:
        """Update only ZenSDK health while retaining old test-double support."""

        if isinstance(self._normalizer, NativeSourceFusion):
            self._normalizer.set_online(
                system_id, online, transport=ZendureTransport.ZENSDK
            )
        elif self._normalizer is not None:
            self._normalizer.set_online(system_id, online)

    def _refresh_snapshots(self) -> None:
        if self._normalizer is None:
            return
        now = datetime.now(timezone.utc)
        for system_id in tuple(self._inventory.devices):
            if self._transport is not None:
                self._transport_metrics.observe_connection(
                    device_id=system_id,
                    transport=ZendureTransport.CLOUD_MQTT,
                    connected=self._transport.state is ConnectionState.CONNECTED,
                )
            if self._local_transport is not None:
                if system_id in self._local_transport.device_states:
                    self._transport_metrics.observe_connection(
                        device_id=system_id,
                        transport=ZendureTransport.LOCAL_MQTT,
                        connected=(
                            self._local_transport.state
                            is ConnectionState.CONNECTED
                        ),
                    )
            if system_id in self._zensdk_last_result:
                self._transport_metrics.observe_connection(
                    device_id=system_id,
                    transport=ZendureTransport.ZENSDK,
                    connected=bool(self._zensdk_health(system_id, now)["available"]),
                )
            self._normalizer.set_hems_monitoring(
                system_id,
                (
                    self._transport is not None
                    and self._transport.state is ConnectionState.CONNECTED
                )
                or (
                    self._local_transport is not None
                    and self._local_transport.state is ConnectionState.CONNECTED
                    and system_id in self._local_transport.device_states
                )
                or (
                    system_id in self._zensdk_last_result
                    and self._zensdk_health(system_id, now)["availability"]
                    in {"available", "degraded"}
                ),
                observed_at=now,
            )
            result = self._normalizer.snapshot(
                system_id,
                now=now,
            )
            self._apply_state(result.state)
        self._refresh_write_authority()

    def _refresh_write_authority(self) -> None:
        """Continuously revoke or synchronize the one configured writer."""

        if not self._control_enabled or self._selected_device is None:
            self._transport_router.select(None, None)
            self._transport_router.update_readiness(
                ready=False,
                reason="native_control_disabled",
            )
            return
        if (
            self._migration_bound_device is not None
            and self._migration_bound_device != self._selected_device
        ):
            self._transport_router.select(self._selected_device, None)
            self._transport_router.update_readiness(
                ready=False,
                reason="migration_binding_mismatch",
            )
            return
        device = self._inventory.devices.get(self._selected_device)
        state = self._states.get(self._selected_device)
        if device is None:
            self._transport_router.select(self._selected_device, None)
            self._transport_router.update_readiness(
                ready=False,
                reason="selected_device_missing",
            )
            return
        selection = self._effective_control_transport(device)
        self._transport_router.select(self._selected_device, selection.transport)
        ready = bool(
            selection.transport is not None
            and state is not None
            and _fresh_native_state(state, device=device)
            and self._control_transport_ready(selection.transport)
        )
        self._transport_router.update_readiness(
            ready=ready,
            reason=(
                "ready"
                if ready
                else (
                    selection.reason
                    if selection.transport is None
                    else f"{selection.transport.value}_not_ready"
                )
            ),
        )

    def _hems_activity_diagnostics(self, system_id: str) -> dict[str, Any]:
        if self._normalizer is None:
            return {}
        value = self._normalizer.hems_diagnostics(
            system_id,
            now=datetime.now(timezone.utc),
        )
        return {
            "activity_source": value.source,
            "activity_monitoring": value.monitoring,
            "activity_monitoring_started": value.monitoring_started_at,
            "last_activity": value.last_activity_at,
            "activity_quiet_seconds": value.quiet_seconds,
            "activity_confirmation_window_seconds": (
                value.confirmation_window_seconds
            ),
        }

    def _zensdk_diagnostics(self, *, now: datetime | None = None) -> list[dict[str, Any]]:
        """Report local transport health independently of merged device state."""
        current = now or datetime.now(timezone.utc)
        return [
            {
                "device_id": candidate_id,
                "last_result": self._zensdk_last_result.get(candidate_id),
                "consecutive_failures": self._zensdk_failures.get(candidate_id, 0),
                "last_success": self._zensdk_last_success.get(candidate_id),
                "poll_delay_seconds": self._zensdk_poll_delay.get(candidate_id),
                "retry_interval_cap_seconds": ZENSDK_MAX_RETRY_INTERVAL,
                **self._zensdk_health(candidate_id, current),
            }
            for candidate_id in sorted(self._zensdk_last_result)
        ]

    def _local_mqtt_diagnostics(self) -> dict[str, Any]:
        transport = self._local_transport
        if transport is None:
            return {
                "configured": self._local_mqtt_credentials is not None,
                "state": "not_started",
                "devices": [],
                "command_verification": {"commands": []},
            }
        return {
            "configured": True,
            "state": transport.state.value,
            "connection_variant": transport.connection_variant,
            "connection_phase": transport.connection_phase,
            "connection": dict(transport.connection_diagnostics),
            "cloud_bridge_state": transport.bridge_status,
            "cloud_bridge_connected_devices": transport.bridge_connected_devices,
            "state_refresh": transport.refresh_diagnostics,
            "last_message_at": transport.last_message_at,
            "devices": [
                {
                    "device_id": candidate_id,
                    "last_message_at": state.last_message_at,
                    "online": state.online,
                    "property_count": len(state.property_updated_at),
                    "property_updated_at": dict(
                        sorted(state.property_updated_at.items())
                    ),
                }
                for candidate_id, state in sorted(
                    transport.device_states.items()
                )
            ],
            "recent_message_count_total": transport.diagnostic_message_count,
            "recent_messages_dropped": transport.diagnostic_messages_dropped,
            "recent_messages": list(transport.diagnostic_messages),
            "command_verification": transport.command_diagnostics,
        }

    def _cloud_mqtt_diagnostics(self) -> dict[str, Any]:
        transport = self._transport
        if transport is None:
            disabled_by_selection = (
                self._startup_transport() is ZendureTransport.ZENSDK
            )
            return {
                "configured": self._bootstrap is not None,
                "enabled": False,
                "state": (
                    "disabled_by_selected_transport"
                    if disabled_by_selection
                    else "not_started"
                ),
            }
        state = getattr(transport, "state", None)
        device_states = getattr(transport, "device_states", {})
        return {
            "configured": True,
            "state": getattr(state, "value", str(state or "unknown")),
            "connection_variant": getattr(
                transport, "connection_variant", "unknown"
            ),
            "connection_phase": getattr(transport, "connection_phase", "unknown"),
            "connection": dict(getattr(transport, "connection_diagnostics", {})),
            "state_refresh": getattr(transport, "state_refresh_diagnostics", None),
            "last_message_at": getattr(transport, "last_message_at", None),
            "devices": [
                {
                    "device_id": candidate_id,
                    "last_message_at": state.last_message_at,
                    "online": state.online,
                    "property_count": len(state.property_updated_at),
                    "property_updated_at": dict(
                        sorted(state.property_updated_at.items())
                    ),
                }
                for candidate_id, state in sorted(device_states.items())
            ],
            "recent_message_count_total": getattr(
                transport, "diagnostic_message_count", 0
            ),
            "recent_messages_dropped": getattr(
                transport, "diagnostic_messages_dropped", 0
            ),
            "recent_messages": list(
                getattr(transport, "diagnostic_messages", ())
            ),
        }

    def _zensdk_health(self, candidate_id: str, now: datetime) -> dict[str, Any]:
        last = self._zensdk_last_success.get(candidate_id)
        age = (now - last).total_seconds() if last is not None else None
        failures = self._zensdk_failures.get(candidate_id, 0)
        if failures >= ZENSDK_OFFLINE_AFTER_FAILURES:
            status = "offline"
        elif age is None:
            status = "unknown"
        elif age < 0 or age > ZENSDK_MAX_DATA_AGE:
            status = "stale"
        elif failures:
            status = "degraded"
        else:
            status = "available"
        return {
            "transport": "zensdk",
            "availability": status,
            "available": status == "available",
            "data_age_seconds": round(age, 3) if age is not None else None,
            "maximum_data_age_seconds": ZENSDK_MAX_DATA_AGE,
        }

    def _watchdog_data(self) -> dict[str, Any]:
        """Summarize selected-device reachability without relying on sensor age alone."""

        candidate_id = self._selected_device
        configured_transport = self._startup_transport()
        probe_supported = (
            candidate_id is not None
            and (
                candidate_id in self._zensdk_last_result
                or configured_transport is ZendureTransport.ZENSDK
            )
        )
        if not probe_supported:
            return {
                "status": "not_supported",
                "transport": (
                    configured_transport.value
                    if configured_transport is not None
                    else "unknown"
                ),
                "last_probe": None,
                "last_success": None,
                "consecutive_failures": None,
                "last_result": None,
                "probe_interval_seconds": None,
            }

        if candidate_id is None:
            return {
                "status": "unknown",
                "transport": ZendureTransport.ZENSDK.value,
                "last_probe": None,
                "last_success": None,
                "consecutive_failures": None,
                "last_result": None,
                "probe_interval_seconds": ZENSDK_POLL_INTERVAL,
            }

        now = datetime.now(timezone.utc)
        last_probe = self._zensdk_last_attempt_at.get(candidate_id)
        last_success = self._zensdk_last_success.get(candidate_id)
        failures = self._zensdk_failures.get(candidate_id, 0)
        last_result = self._zensdk_last_result.get(candidate_id)
        success_age = (
            (now - last_success).total_seconds() if last_success is not None else None
        )
        if failures >= ZENSDK_OFFLINE_AFTER_FAILURES or (
            success_age is not None and success_age > ZENSDK_MAX_DATA_AGE
        ):
            status = "offline"
        elif last_result is None:
            status = "unknown"
        elif failures:
            status = "degraded"
        elif last_result == "success" and success_age is not None:
            status = "online"
        else:
            status = "degraded"
        return {
            "status": status,
            "transport": ZendureTransport.ZENSDK.value,
            "last_probe": last_probe,
            "last_success": last_success,
            "consecutive_failures": failures,
            "last_result": last_result,
            "probe_interval_seconds": ZENSDK_POLL_INTERVAL,
        }

    def _apply_messages(self, messages: tuple[Any, ...]) -> None:
        if self._normalizer is None:
            return
        for message in messages:
            device_id = message.device_candidate_id
            try:
                message_transport = ZendureTransport(str(message.transport))
            except ValueError:
                message_transport = None
            if device_id is not None and message_transport is not None:
                self._transport_metrics.observe_telemetry(
                    device_id=device_id,
                    transport=message_transport,
                    observed_at=message.received_at,
                    retained=bool(getattr(message, "retained", False)),
                )
            if (
                message.transport == "zensdk"
                and self._zensdk_command_adapter is not None
                and message.device_candidate_id is not None
                and isinstance(message.parsed_payload, dict)
            ):
                properties = message.parsed_payload.get("properties")
                if isinstance(properties, dict):
                    self._zensdk_command_adapter.observe_properties(
                        device_id=message.device_candidate_id,
                        properties=properties,
                        observed_at=message.received_at,
                    )
            result = self._normalizer.apply(message)
            if result is None:
                continue
            self._apply_state(result.state)
        if messages:
            self._last_received_at = max(
                message.received_at for message in messages
            )
            self._processed_messages += len(messages)
            now_monotonic = asyncio.get_running_loop().time()
            if (
                self._last_message_count_sensor_update is None
                or now_monotonic - self._last_message_count_sensor_update
                >= NATIVE_MESSAGE_COUNT_SENSOR_UPDATE_INTERVAL
            ):
                self._reported_message_count = self._processed_messages
                self._last_message_count_sensor_update = now_monotonic

    def _control_transport_ready(
        self,
        transport: ZendureTransport,
        *,
        device_id: str | None = None,
    ) -> bool:
        if transport is ZendureTransport.ZENSDK:
            target_device_id = (
                device_id if device_id is not None else self._selected_device
            )
            return bool(
                self._bootstrap is not None
                and self._zensdk_command_adapter is not None
                and target_device_id is not None
                and self._zensdk_health(
                    target_device_id, datetime.now(timezone.utc)
                )["available"]
            )
        if transport is ZendureTransport.LOCAL_MQTT:
            target_device_id = (
                device_id if device_id is not None else self._selected_device
            )
            maximum_data_age = _native_state_maximum_age_seconds(
                self._inventory.devices.get(target_device_id or "")
            )
            if (
                self._local_transport is None
                or self._local_transport.state is not ConnectionState.CONNECTED
                or target_device_id is None
            ):
                return False
            local_state = self._local_transport.device_states.get(
                target_device_id
            )
            last = local_state.last_message_at if local_state is not None else None
            properties = (
                getattr(local_state, "property_updated_at", None)
                if local_state is not None
                else None
            )
            return bool(
                last is not None
                and properties
                and 0 <= (datetime.now(timezone.utc) - last).total_seconds()
                <= maximum_data_age
            )
        if transport is ZendureTransport.CLOUD_MQTT:
            target_device_id = (
                device_id if device_id is not None else self._selected_device
            )
            maximum_data_age = _native_state_maximum_age_seconds(
                self._inventory.devices.get(target_device_id or "")
            )
            if (
                self._transport is None
                or self._transport.state is not ConnectionState.CONNECTED
                or target_device_id is None
            ):
                return False
            cloud_state = self._transport.device_states.get(target_device_id)
            last = cloud_state.last_message_at if cloud_state is not None else None
            properties = (
                getattr(cloud_state, "property_updated_at", None)
                if cloud_state is not None
                else None
            )
            return bool(
                last is not None
                and properties
                and 0 <= (datetime.now(timezone.utc) - last).total_seconds()
                <= maximum_data_age
            )
        return False

    def _selected_local_transport(self) -> ZendureTransport | None:
        if self._selected_device is None:
            return None
        device = self._inventory.devices.get(self._selected_device)
        if device is None or not device.native_identities:
            return None
        return self._selected_control_transport(device).transport

    def _effective_control_transport(self, device: MainDevice):
        """Keep Cloud authoritative until a selected Local path is proven."""

        configured = self._selected_control_transport(device)
        if configured.transport is not ZendureTransport.LOCAL_MQTT:
            return configured
        if self._control_transport_ready(
            ZendureTransport.LOCAL_MQTT, device_id=device.system_id
        ):
            return configured
        if (
            not self._local_handover_complete
            and self._control_transport_ready(
                ZendureTransport.CLOUD_MQTT, device_id=device.system_id
            )
        ):
            from .native_transport_router import AutomaticTransportDecision

            return AutomaticTransportDecision(
                ZendureTransport.CLOUD_MQTT,
                "local_handover_cloud_bootstrap",
            )
        return configured

    async def _advance_local_handover(self) -> None:
        """Commit Local ownership once and retire the account Cloud reader."""

        if self._local_handover_complete or self._selected_device is None:
            return
        device = self._inventory.devices.get(self._selected_device)
        if (
            device is None
            or self._selected_control_transport(device).transport
            is not ZendureTransport.LOCAL_MQTT
            or not self._control_transport_ready(ZendureTransport.LOCAL_MQTT)
        ):
            return
        self._local_handover_complete = True
        if (
            self._transport is not None
            and self._transport.state is ConnectionState.CONNECTED
        ):
            await self._transport.async_stop()

    def _active_control_transport(self) -> ZendureTransport | None:
        """Return the sole path holding current confirmed write authority."""

        if self._selected_device is None:
            return None
        device = self._inventory.devices.get(self._selected_device)
        if device is None:
            return None
        transport = self._effective_control_transport(device).transport
        return transport if (
            transport is not None and self._control_transport_ready(transport)
        ) else None

    def _selected_control_transport(self, device: MainDevice):
        """Use the explicit choice; preserve pre-RC10 local installations."""

        configured_transport = self._device_configured_transport(device.system_id)
        if configured_transport is None:
            return automatic_control_transport(device)
        supported = {ZendureTransport.CLOUD_MQTT}
        for identity in device.native_identities:
            local = preferred_local_transport(identity)
            if local is not None:
                supported.add(local)
        if configured_transport not in supported:
            from .native_transport_router import AutomaticTransportDecision

            return AutomaticTransportDecision(None, "configured_transport_unsupported")
        from .native_transport_router import AutomaticTransportDecision

        return AutomaticTransportDecision(
            configured_transport,
            "configured_transport",
        )

    def _device_transport_preferences(
        self, device_ids: Sequence[str]
    ) -> dict[str, ZendureTransport]:
        """Return validated read-source preferences independently per device."""

        preferences: dict[str, ZendureTransport] = {}
        for device_id in device_ids:
            device = self._inventory.devices.get(device_id)
            if device is None:
                continue
            transport = self._selected_control_transport(device).transport
            if transport is not None:
                preferences[device_id] = transport
        return preferences

    def _startup_transport(self) -> ZendureTransport | None:
        """Resolve the selected path before opening any MQTT session."""

        device = self._inventory.devices.get(self._selected_device or "")
        if device is None:
            # Keep construction-time diagnostics and older entries usable
            # before the first discovery cycle restores inventory identities.
            return self._device_configured_transport(self._selected_device or "")
        return self._selected_control_transport(device).transport

    def _device_configured_transport(
        self, device_id: str
    ) -> ZendureTransport | None:
        """Read the durable per-device choice, with a legacy single-device fallback."""

        record = self._device_setups.get(device_id)
        if isinstance(record, Mapping):
            configured = _parse_transport(record.get("transport"))
            if configured is not None:
                return configured
        # Older installations stored only one global transport. It remains
        # applicable to that selected device during migration, never to others.
        if device_id == self._selected_device:
            return self._configured_transport
        return None

    def _control_sensor_state(self) -> str:
        configured = self._selected_local_transport()
        active = self._active_control_transport()
        if (
            configured is ZendureTransport.LOCAL_MQTT
            and active is ZendureTransport.CLOUD_MQTT
            and not self._local_handover_complete
        ):
            return "native_local_handover_cloud_active"
        transport = active
        if transport is None:
            return "native_transport_not_ready"
        if transport is ZendureTransport.ZENSDK:
            return "native_zensdk_active"
        if transport is ZendureTransport.LOCAL_MQTT:
            return "native_local_mqtt_active"
        if transport is ZendureTransport.CLOUD_MQTT:
            return "native_cloud_mqtt_active"
        return "native_local_unsupported"

    def _apply_state(self, state: Any) -> None:
        self._entity_overview_cache = None
        self._states[state.system_id] = state
        grid_diagnostic = self._grid_connection_diagnostics.get(state.system_id)
        if (
            grid_diagnostic is not None
            and grid_diagnostic.active
            and not grid_diagnostic.is_active(state, now=datetime.now(timezone.utc))
        ):
            grid_diagnostic.reset()
        self._update_statistics(state)
        device = self._inventory.devices[state.system_id]
        identity = device.native_identities[0] if device.native_identities else None
        profile = resolve_zendure_device(identity) if identity is not None else None
        self._transport_metrics.register_device(
            state.system_id,
            model=state.model or device.model or device.profile_key,
            firmware=_value(state.firmware),
        )
        capability = (
            profile.hems_status if profile is not None else VerificationLevel.UNKNOWN
        )
        decision = self._hems_gate.update(
            state.system_id,
            state.hems_active,
            capability=capability,
        )
        self._inventory.set_hems_status(
            state.system_id,
            decision.status,
            observed_at=decision.observed_at,
        )
        packs = tuple(
            BatteryPackIdentity(
                pack_id=pack.pack_id,
                parent_system_id=state.system_id,
                serial_number=pack.serial_number,
                pack_type=_value(pack.pack_type),
                firmware=_value(pack.firmware),
            )
            for pack in state.packs
        )
        self._inventory.reconcile_packs(state.system_id, packs)

    def _set_status(self, value: str) -> None:
        self._status = value
        self._notify()


def _parse_transport(value: str | None) -> ZendureTransport | None:
    """Keep missing values distinct for pre-RC10 compatibility migration."""

    if value is None:
        return None
    try:
        return ZendureTransport(str(value))
    except ValueError:
        return None


def _safe_reason(error: Exception) -> str:
    reason = getattr(error, "reason", None)
    allowed = {
        "invalid_token", "invalid_or_expired_token", "cannot_connect", "timeout",
        "invalid_response", "no_devices", "no_mqtt_credentials",
        "connection_timeout", "invalid_broker_url", "mqtt_dependency_missing",
        "no_routable_devices", "subscribe_failed", "capture_write_failed",
        "state_request_failed",
    }
    return str(reason) if reason in allowed else "native_test_failed"


def _control_path_name(transport: ZendureTransport | None) -> str:
    if transport is ZendureTransport.CLOUD_MQTT:
        return "Native Zendure Cloud"
    if transport is ZendureTransport.ZENSDK:
        return "Native Zendure ZenSDK"
    if transport is ZendureTransport.LOCAL_MQTT:
        return "Native Zendure Local MQTT"
    return "Native Zendure local transport unavailable"


def _value(measured: Any) -> str | None:
    return str(measured.value) if measured.validity is ValueValidity.VALID else None


def _numeric_value(measured: Any) -> float | None:
    if measured is None or getattr(measured, "validity", None) is not ValueValidity.VALID:
        return None
    try:
        return max(0.0, float(measured.value))
    except (TypeError, ValueError):
        return None


def _is_hyper_identity(device: MainDevice | None) -> bool:
    """Fresh discovered systems need not have the optional profile_key set."""
    return device is not None and any(
        matrix is not None and matrix.profile_key == "Hyper 2000"
        for matrix in (resolve_zendure_device(identity) for identity in device.native_identities)
    )


def _fresh_native_state(
    state: Any,
    *,
    maximum_age_seconds: float = NATIVE_CONTROL_MAX_DATA_AGE,
    device: MainDevice | None = None,
) -> bool:
    """Require fresh SoC control data; HEMS/protection have their own gates.

    The HEMS activity fallback deliberately keeps the timestamp of the last
    observed activity.  Once its quiet confirmation window has elapsed that
    timestamp may therefore be older than this generic state window while the
    dedicated HEMS command gate still has an explicit, safe decision.  Requiring
    it here as well would permanently suppress otherwise safe commands.
    """

    # The legacy Local MQTT protocol does not publish an explicit online flag.
    # Its transport state can therefore be ``unknown`` even while fresh, valid
    # SoC telemetry is arriving. Requiring that optional flag would turn such
    # a healthy device into ``soc_invalid``. A recent SoC timestamp also proves
    # that the device is still communicating. Protection has its own gate;
    # stale protection snapshots are handled there without indefinitely
    # blocking commands.
    # Hyper/Hub 2000 legacy firmware reports safety values in grouped,
    # infrequent updates. Match the normalizer's bounded 180-second window
    # only for these explicitly identified models; every other device keeps
    # the strict 30-second control gate.
    maximum_age_seconds = _native_state_maximum_age_seconds(
        device, default=maximum_age_seconds
    )
    now = datetime.now(timezone.utc)
    required = (state.soc_pct,)
    return all(
        item.valid
        and item.observed_at is not None
        and 0 <= (now - item.observed_at).total_seconds() <= maximum_age_seconds
        for item in required
    )


def _native_state_maximum_age_seconds(
    device: MainDevice | None,
    *,
    default: float = NATIVE_CONTROL_MAX_DATA_AGE,
) -> float:
    """Return the bounded freshness window used by native control paths."""

    model = "".join(
        character
        for character in str(
            (device.model or device.profile_key) if device else ""
        ).casefold()
        if character.isalnum()
    )
    if model in _LEGACY_GROUPED_CONTROL_MODELS:
        return max(default, LEGACY_GROUPED_CONTROL_MAX_DATA_AGE)
    return default


def _fresh_measured_value(
    measured: Any,
    *,
    maximum_age_seconds: float = 30.0,
) -> bool:
    """Return whether one native value is valid and recently observed."""

    if not measured.valid or measured.observed_at is None:
        return False
    age = (datetime.now(timezone.utc) - measured.observed_at).total_seconds()
    return 0 <= age <= maximum_age_seconds


def _fresh_at(
    measured: Any,
    *,
    now: datetime,
    maximum_age_seconds: float = 30.0,
) -> bool:
    """Evaluate measurement freshness against the coordinator cycle clock."""

    if not measured.valid or measured.observed_at is None:
        return False
    age = (now.astimezone(timezone.utc) - measured.observed_at).total_seconds()
    return 0 <= age <= maximum_age_seconds


def _maintenance_pack_conflict(state: Any, *, now: datetime) -> bool:
    """Reject pack protection or a contradiction to a reported full system."""

    main_soc = state.soc_pct
    main_value = float(main_soc.value) if _fresh_at(main_soc, now=now) else None
    for pack in state.packs:
        protection = pack.protection_active
        if _fresh_at(protection, now=now) and protection.value:
            return True
        pack_soc = pack.soc_pct
        if (
            main_value is not None
            and main_value >= 100.0
            and _fresh_at(pack_soc, now=now)
            and float(pack_soc.value) < 99.0
        ):
            return True
    return False


def _native_power_control_active(state: Any) -> bool:
    """Return whether a non-zero native charge or discharge target is active."""

    mode = state.mode.value if state.mode.valid else DeviceOperatingMode.UNKNOWN
    if mode is DeviceOperatingMode.CHARGE or str(mode) == "charge":
        return any(
            _positive_measurement(value)
            for value in (
                state.setpoints.input_limit_w,
                state.charge_power_w,
            )
        )
    if mode is DeviceOperatingMode.DISCHARGE or str(mode) == "discharge":
        return any(
            _positive_measurement(value)
            for value in (
                state.setpoints.output_limit_w,
                state.discharge_power_w,
            )
        )
    return False


def _positive_measurement(value: Any) -> bool:
    try:
        return bool(value.valid and float(value.value) > 0)
    except (TypeError, ValueError, OverflowError):
        return False


def _requests_active_direction(command: DeviceCommand) -> bool:
    """Return whether a new command contains a positive directional target."""

    try:
        return (
            float(command.input_limit_w) > 0
            or float(command.output_limit_w) > 0
        )
    except (TypeError, ValueError, OverflowError):
        return False


def _identity_for_transport(
    device: MainDevice,
    transport: ZendureTransport,
) -> NativeDeviceIdentity | None:
    """Resolve a device identity for a transport currently used for control."""

    identity = next(
        (item for item in device.native_identities if item.transport is transport),
        None,
    )
    if identity is not None or not device.native_identities:
        return identity
    # The runtime inventory keeps the observation identity canonical (usually
    # Cloud MQTT) even when a verified ZenSDK path is selected for writes.
    return replace(device.native_identities[0], transport=transport)


def _confirmed_zero_setpoints(
    state: Any,
    *,
    now: datetime,
    requested_at: datetime,
) -> bool | None:
    """Confirm both limits are zero, ignoring only pre-stop active readback."""

    for measured in (
        state.setpoints.input_limit_w,
        state.setpoints.output_limit_w,
    ):
        if not _fresh_at(measured, now=now) or measured.observed_at is None:
            return None
        if isinstance(measured.value, bool):
            return False
        try:
            value = float(measured.value)
        except (TypeError, ValueError, OverflowError):
            return False
        if not math.isfinite(value):
            return False
        if value != 0:
            if measured.observed_at < requested_at:
                return None
            return False
    return True


def _skip_matching_writes(
    command: DeviceCommand, state: Any, *, local_hyper: bool = False
) -> DeviceCommand:
    mode = state.mode
    mode_matches = mode.valid and (
        (command.ac_mode == "input" and str(mode.value) in {"charge", "input"})
        or (command.ac_mode == "output" and str(mode.value) in {"discharge", "output"})
    )
    input_value = state.setpoints.input_limit_w
    output_value = state.setpoints.output_limit_w
    charge_power = state.charge_power_w
    discharge_power = state.discharge_power_w
    zero_power_command = bool(
        not command.should_write_offgrid_mode
        and command.ac_mode == "output"
        and float(command.input_limit_w) == 0
        and float(command.output_limit_w) == 0
    )
    stopping_active_input = bool(
        zero_power_command
        and charge_power.valid
        and float(charge_power.value) > 30
    )
    stopping_active_discharge = bool(
        zero_power_command
        and discharge_power.valid
        and float(discharge_power.value) > 30
    )
    stopping_previous_target = bool(
        zero_power_command
        and any(
            float(command.metadata.get(key, 0.0) or 0.0) > 0
            for key in ("last_input_limit_w", "last_output_limit_w")
        )
    )
    force_atomic_idle = (
        stopping_active_input
        or stopping_active_discharge
        or stopping_previous_target
    )
    if (
        local_hyper
        and zero_power_command
        and not force_atomic_idle
        and input_value.valid
        and output_value.valid
        and float(input_value.value) == 0
        and float(output_value.value) == 0
        and charge_power.valid
        and discharge_power.valid
        and float(charge_power.value) <= 30
        and float(discharge_power.value) <= 30
    ):
        # An idle Hyper with both limits at zero is already safely stopped.
        # Do not publish another automation stop only to force acMode=output.
        mode_matches = True
    input_is_inactive = bool(
        float(command.input_limit_w) > 0
        and charge_power.valid
        and float(charge_power.value) <= 0
    )
    # AC can be supplied directly by PV while battery discharge remains zero.
    # Prefer the physical AC measurement when available.
    ac_output = getattr(state, "ac_output_power_w", None)
    output_flow = ac_output if ac_output is not None and ac_output.valid else discharge_power
    output_is_inactive = bool(
        float(command.output_limit_w) > 0
        and output_flow.valid
        and float(output_flow.value) <= 0
    )
    force_input_write = bool(
        command.ac_mode == "input"
        and float(command.input_limit_w) > 0
        and input_is_inactive
    )
    force_output_write = bool(
        command.ac_mode == "output"
        and float(command.output_limit_w) > 0
        and output_is_inactive
    )
    should_write_input = force_input_write or (
        command.should_write_input and not (
            not input_is_inactive
            and input_value.valid
            and float(input_value.value) == float(command.input_limit_w)
        )
    )
    should_write_output = force_atomic_idle or force_output_write or (
        command.should_write_output and not (
            not output_is_inactive
            and output_value.valid
            and float(output_value.value) == float(command.output_limit_w)
        )
    )
    should_write_mode = force_atomic_idle or (
        command.should_write_mode and not mode_matches
    )
    if command.metadata.get(SMART_MODE_STANDBY_FORCE_WRITE_METADATA_KEY) is True:
        should_write_mode = True
    return replace(
        command,
        metadata=dict(command.metadata),
        should_write_mode=should_write_mode,
        should_write_input=should_write_input,
        should_write_output=should_write_output,
        skipped=not any((
            should_write_mode,
            should_write_input,
            should_write_output,
            command.should_write_min_soc,
            command.should_write_max_soc,
            command.should_write_offgrid_mode,
        )),
        skip_reason=(
            "none"
            if any((
                should_write_mode, should_write_input, should_write_output,
                command.should_write_offgrid_mode,
            ))
            else command.skip_reason
        ),
    )


def _has_writes(command: DeviceCommand) -> bool:
    return any((
        command.should_write_mode, command.should_write_input,
        command.should_write_output, command.should_write_min_soc,
        command.should_write_max_soc,
        command.should_write_offgrid_mode,
    ))


def _command_result(
    status: CommandExecutionStatus, reason: str
) -> CommandExecutionResult:
    return CommandExecutionResult(status=status, reason=reason)


def _zensdk_read_write_path_comparison(
    selected_device: str | None,
    attempts: list[dict[str, Any]],
    last_write: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Summarize whether the selected ZenSDK read and write paths align.

    Only address-source labels are exported; private IPs and hostnames are
    never part of this comparison. The full attempt and write diagnostics are
    retained elsewhere in the same native debug snapshot.
    """

    raw_write = dict(last_write) if isinstance(last_write, Mapping) else None
    write_device = (
        str(raw_write.get("device_id"))
        if raw_write is not None and raw_write.get("device_id") is not None
        else None
    )
    write = (
        {
            key: raw_write[key]
            for key in (
                "recorded_at", "device_id", "properties", "result",
                "http_status", "address_source", "error_type",
                "elapsed_seconds",
            )
            if key in raw_write
        }
        if raw_write is not None else None
    )
    target_device = write_device or selected_device
    matching_attempts = [
        item for item in attempts
        if isinstance(item, Mapping)
        and item.get("device_id") == target_device
    ]
    last_attempt = matching_attempts[-1] if matching_attempts else None
    last_success = next(
        (
            item for item in reversed(matching_attempts)
            if item.get("result") == "success"
        ),
        None,
    )

    def read_summary(item: Mapping[str, Any] | None) -> dict[str, Any] | None:
        if item is None:
            return None
        return {
            "device_id": item.get("device_id"),
            "recorded_at": item.get("recorded_at"),
            "address_source": item.get("address_source"),
            "result": item.get("result"),
            "http_status": item.get("http_status"),
        }

    read_source = (
        last_success.get("address_source") if last_success is not None else None
    )
    write_source = write.get("address_source") if write is not None else None
    same_device = bool(
        selected_device is not None
        and write_device is not None
        and selected_device == write_device
    )
    return {
        "selected_device_id": selected_device,
        "write_device_id": write_device,
        "same_device": same_device if write_device is not None else None,
        "last_read_attempt": read_summary(last_attempt),
        "last_successful_read": read_summary(last_success),
        "last_write": write,
        "address_source_match": (
            read_source == write_source
            if read_source is not None and write_source is not None and same_device
            else None
        ),
    }
