from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import partial
from typing import Any, Mapping

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .ai_status import map_ai_status
from .surplus_loads import SurplusLoadPlanner, SurplusObservation, configured_surplus_loads, measured_rated_power
from .external_cooling import ExternalCoolingController, validate_external_cooling_settings
from .cold_wakeup import cold_wakeup_50w_should_stop, cold_wakeup_evidence
from .adaptive_cell_protection import (
    VOLTAGE_TAPER_BAND_V,
    discharge_limit,
    update_protection,
)
from .cell_notice_policy import (
    DEFAULT_IDLE_CRITICAL_V,
    DEFAULT_IDLE_WARNING_V,
    DEFAULT_NOTICE_INTERVAL_MIN,
    filter_notices,
    idle_voltage_events,
    needs_ha_notification,
    operating_state,
)
from .soc_plausibility import SocAccountingDecision, evaluate_soc_for_accounting
from .const import (
    CONF_CELL_IDLE_MONITORING,
    CONF_CELL_IDLE_WARNING_V,
    CONF_CELL_IDLE_CRITICAL_V,
    CONF_CELL_NOTICE_INTERVAL_MIN,
    CONF_CELL_NOTICE_HA_NOTIFICATIONS,
    SETTING_DISCHARGE_GRID_TARGET_W,
    DOMAIN,
    UPDATE_INTERVAL,
    DIRECT_SHELLY_POLL_INTERVAL_S,
    DIRECT_SHELLY_REQUEST_TIMEOUT_S,
    GRID_EVENT_REFRESH_MIN_INTERVAL_S,
    INTEGRATION_VERSION,
    # config keys
    CONF_SOC_ENTITY,
    CONF_PV_ENTITY,
    CONF_NATIVE_PV_ENTITY,
    CONF_PV_FORECAST_TODAY_ENTITY,
    CONF_PV_FORECAST_TOMORROW_ENTITY,
    CONF_PV_FORECAST_CONFIG_ENTRIES,
    CONF_PRICE_EXPORT_ENTITY,
    CONF_PRICE_NOW_ENTITY,
    CONF_DYNAMIC_FEED_IN_PRICE_ENTITY,
    CONF_AC_MODE_ENTITY,
    CONF_INPUT_LIMIT_ENTITY,
    CONF_OUTPUT_LIMIT_ENTITY,
    CONF_GRID_MODE,
    CONF_GRID_POWER_ENTITY,
    CONF_GRID_IMPORT_ENTITY,
    CONF_GRID_EXPORT_ENTITY,
    CONF_SHELLY_PRO_3EM_HOST,
    CONF_SHELLY_PRO_3EM_PASSWORD,
    CONF_SHELLY_3EM_HOST,
    CONF_SHELLY_3EM_PASSWORD,
    CONF_SOC_LIMIT_ENTITY,
    CONF_PACK_CAPACITY_KWH,
    CONF_BATTERY_AC_POWER_ENTITY,
    CONF_ADDITIONAL_BATTERY_CHARGE_ENTITY,
    CONF_ADDITIONAL_BATTERY_DISCHARGE_ENTITY,
    CONF_BATTERY_GROUPS,
    CONF_SURPLUS_LOADS,
    CONF_SURPLUS_LOADS_ENABLED,
    CONF_ENERGY_SCOPES,
    CONF_EXTERNAL_COOLING,
    CONF_EXTERNAL_COOLING_FAN_ENTITY,
    CONF_NATIVE_ZENDURE_DEVICE_SETUPS,
    CONF_NATIVE_ZENDURE_SELECTED_DEVICE,
    CONF_DEVICE_PROFILE,
    CONF_PROFILE_OVERRIDES,
    CONF_REGULATION_TRAINING_CANDIDATE,
    CONF_INSTALLED_PV_WP,
    CONF_EXPERT_MODE_ENABLED,
    CONF_FEED_IN_TARIFF,
    CONF_PHASE_EXPORT_BUFFER_W,
    CONF_PHASE_EXPORT_FALLBACK_OUTPUT_W,
    CONF_PHASE_EXPORT_LIMIT_ENTITY,
    CONF_PHASE_EXPORT_LIMIT_W,
    CONF_PHASE_EXPORT_PV_ENTITIES,
    CONF_CELL_VOLTAGE_PROTECTION_ENABLED,
    CONF_ADAPTIVE_CELL_PROTECTION,
    CONF_OFFGRID_POWER_ENTITY,
    CONF_OFFGRID_MODE_ENTITY,
    LOWEST_CELL_VOLTAGE_CONFIG_KEYS,
    GRID_MODE_NONE,
    GRID_MODE_SINGLE,
    GRID_MODE_SPLIT,
    GRID_MODE_SHELLY_PRO_3EM,
    GRID_MODE_SHELLY_PRO_3EM_MODBUS,
    GRID_MODE_SHELLY_PRO_3EM_OPTIONS,
    GRID_MODE_DIRECT_METERS,
    GRID_MODE_KSEM,
    CONF_KSEM_HOST,
    CONF_KSEM_TLS,
    CONF_KSEM_UNIT,
    # settings keys (entry.options)
    SETTING_SOC_MIN,
    SETTING_SOC_MAX,
    SETTING_MAX_CHARGE,
    SETTING_MAX_DISCHARGE,
    SETTING_PRICE_THRESHOLD,
    SETTING_VERY_EXPENSIVE_THRESHOLD,
    SETTING_EMERGENCY_SOC,
    SETTING_EMERGENCY_CHARGE,
    SETTING_PROFIT_MARGIN_PCT,
    SETTING_BATTERY_PACKS,
    SETTING_PEAK_FACTOR,
    SETTING_VALLEY_FACTOR,
    SETTING_CELL_VOLTAGE_WARNING,
    SETTING_CELL_VOLTAGE_CUTOFF,
    SETTING_CELL_VOLTAGE_RESUME,
    SETTING_PV_CHARGE_START_EXPORT_W,
    SETTING_FORECAST_BASE_LOAD,
    SETTING_LEARNED_PLANNING_ENABLED,
    SETTING_FULL_CHARGE_MAINTENANCE_ENABLED,
    SETTING_COLD_PROTECTION_WAKEUP_ENABLED,
    SETTING_COLD_PROTECTION_WAKEUP_50W,
    SETTING_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS,
    DEFAULT_FULL_CHARGE_MAINTENANCE_ENABLED,
    DEFAULT_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS,
    # defaults
    DEFAULT_SOC_MIN,
    DEFAULT_SOC_MAX,
    DEFAULT_MAX_CHARGE,
    DEFAULT_MAX_DISCHARGE,
    DEFAULT_EMERGENCY_SOC,
    DEFAULT_EMERGENCY_CHARGE,
    DEFAULT_PROFIT_MARGIN_PCT,
    DEFAULT_BATTERY_PACKS,
    DEFAULT_PEAK_FACTOR,
    DEFAULT_VALLEY_FACTOR,
    DEFAULT_DEVICE_PROFILE,
    DEFAULT_INSTALLED_PV_WP,
    DEFAULT_EXPERT_MODE_ENABLED,
    DEFAULT_FEED_IN_TARIFF,
    DEFAULT_PHASE_EXPORT_BUFFER_W,
    DEFAULT_PHASE_EXPORT_FALLBACK_OUTPUT_W,
    DEFAULT_PHASE_EXPORT_LIMIT_W,
    DEFAULT_CELL_VOLTAGE_PROTECTION_ENABLED,
    DEFAULT_CELL_VOLTAGE_WARNING,
    DEFAULT_CELL_VOLTAGE_CUTOFF,
    DEFAULT_CELL_VOLTAGE_RESUME,
    DEFAULT_PV_CHARGE_START_EXPORT_W,
    DEFAULT_FORECAST_BASE_LOAD,
    DEFAULT_LEARNED_PLANNING_ENABLED,
    # modes
    AI_MODE_AUTOMATIC,
    AI_MODE_ECONOMIC,
    AI_MODE_SUMMER,
    AI_MODE_MANUAL,
    normalize_ai_mode,
    effective_manual_action,
    MANUAL_ACTIONS,
    MANUAL_STANDBY,
    # statuses
    STATUS_OK,
    STATUS_SENSOR_INVALID,
    AI_STATUS_STANDBY,
    RECO_STANDBY,
    RECO_CHARGE,
    RECO_DISCHARGE,
    RECO_EMERGENCY,
    ZENDURE_MODE_INPUT,
    ZENDURE_MODE_OUTPUT,
)
from .device_profiles import (
    get_device_profile,
    merge_profile_with_overrides,
    resolve_charge_limits,
)
from .decision_engine import (
    advance_pv_charge_hysteresis,
    compute_pv_attributable_export_w,
    DecisionEngine,
    DecisionResult,
)
from .core.models.runtime import RuntimeSnapshot
from .group_control_diagnostics import build_group_control_diagnostics
from .group_delivery import GroupDeliveryMonitor, confirmed_ac_stop
from .hardware.kostal_ksem import KsemError, async_read_ksem
from .hardware.shelly_pro_3em import (
    ShellyDigestSession,
    ShellyPro3EMError,
    ShellyPro3EMReading,
    async_read_shelly_pro_3em_reading,
)
from .hardware.shelly_pro_3em_modbus import (
    async_read_shelly_pro_3em_modbus,
)
from .hardware.shelly_3em import (
    Shelly3EMError,
    async_read_shelly_3em_power,
)
from .pv_measurements import normalize_pv_reading, resolve_pv_measurement
from .forecast import (
    async_build_forecast_summary,
    device_forecast_energy_until,
    forecast_covers_planned_charge,
)
from .learned_planning import (
    LearnedChargePlan,
    LEARNED_MODE_CLASSIC_FALLBACK,
    LEARNED_REASON_NOT_READY,
    LearningSample,
    LearningChargePowerSample,
    MIN_LEARNED_CHARGE_POWER_SAMPLE_W,
    ROLLING_DAYS,
    build_learned_charge_plan,
    build_profile_diagnostics,
    build_slot_model,
    evaluate_readiness,
    learned_typical_charge_power_w,
)
from .operation_plan import build_operation_plan
from .grid_history import GridHistory, build_grid_history_config
from .grid_sensor_grace import GridSensorGapGrace
from .soc_sensor_grace import (
    SOC_SENSOR_GAP_GRACE_SECONDS,
    may_reuse_cached_soc_during_gap,
)
from .charge_source_allocator import ChargeSourceAllocator
from .charge_commit_policy import (
    automatic_peak_reserve_abort_reason,
    charge_commit_should_yield_to_discharge,
    current_inactive_commit_abort_reason,
    completed_charge_stop_decision,
    learned_charge_price_conflict,
    learned_commit_is_forced,
    learned_commit_price_phase,
    learned_plan_may_complete_active_commit,
    preserved_learned_commit_power,
    strategic_reserve_price_conflict,
)
from .battery_protection import (
    cell_voltage_emergency_minimum_elapsed,
    next_cell_voltage_discharge_lock_state,
    next_cell_voltage_emergency_state,
)
from .charge_economics import (
    add_charge_evidence,
    classify_charge_pricing,
    pricing_from_charge_evidence,
    recent_charge_evidence,
    resolve_feed_in_tariff,
    trade_soc_min_reset_state,
)
from .economics import (
    EconomicPowerFlows,
    EconomicsEngine,
    EnergyAccumulator,
    direct_native_pv_to_home_power,
    priceable_energy_flows,
)
from .autarky import (
    AutarkyAccumulator,
    aggregate_charge_sources,
    household_source_power,
    native_direct_pv_power,
)
from .automatic_strategy import (
    AutomaticStrategy,
    economic_discharge_continuation_reason,
    forecast_blocks_pv_passthrough_start,
    forecast_supports_early_pv_passthrough,
    maintain_active_economic_discharge,
)
from .strategy_adapter import decision_to_strategy_intent
from .strategy_state import ChargeCommitState
from .mode_arbiter import ModeArbiter, build_mode_arbiter_config
from .regulation_models import RegulationRuntimeState
from .core.models import (
    CommandExecutionResult,
    CommandExecutionStatus,
    DeviceCapabilities,
    DeviceCommand,
    ZendureTransport,
    ValueValidity,
)
from .core.ports import Clock, DeviceBackendExecutionError
from .regulation_power_controller import (
    RegulationPowerController,
    build_regulation_power_config,
)
from .feedforward_shadow import evaluate_feedforward_shadow
from .device_command import DeviceCommandBuilder
from .phase_export_limit import (
    PHASE_EXPORT_FEEDBACK_AFTER_PHASE_MAX_S,
    PHASE_SENSOR_MAX_AGE_S,
    PHASE_EXPORT_STATE_LIMITING,
    PhaseExportCommandHistory,
    PhaseExportCommandTracker,
    PhaseExportPlausibility,
    PhaseExportReadingGuard,
    PhaseExportUrgentTrigger,
    active_phase_export_limits,
    device_phases,
    evaluate_phase_export_limit,
    phase_assignment_status,
    phase_assignment_unknown,
    phase_export_request_baseline_w,
    power_to_watts,
    PhaseExportFeedbackHold,
    resolve_phase_pv_power,
    select_phase_limits_for_device,
    topology_with_phase_export_caps,
)
from .command_execution_state import (
    confirmed_command_state_updates,
    confirmed_group_target_state_updates,
    confirmed_mode_change_timestamp,
    group_idle_output_confirmed,
)
from .adapters.home_assistant.clock import HomeAssistantClock
from .adapters.home_assistant.state_store import HomeAssistantStateStore
from .v5_migration import migrate_persisted_v47_state
from .command_effectiveness import (
    CommandEffectivenessConfig,
    CommandEffectivenessState,
    evaluate_command_effectiveness,
    resolve_observed_ac_mode,
    record_effectiveness_retry,
)
from .debug_recorder import DebugRecorder
from .regulation_training import (
    PassiveTrainingRecorder,
    RegulationProfileKey,
    TRAINING_CHECKPOINT_INTERVAL,
    TrainingDirection,
    compact_training_samples,
    recover_interrupted_training_session,
    regulation_training_profile_signature,
    retain_training_sessions,
    training_candidate_scope_matches,
    training_session_candidate_parameters,
)
from .regulation_shadow_evaluator import evaluate_training_sessions
from .debug_exporter import DebugExportError, export_debug_package
from .debug_sample_builder import (
    build_debug_sample,
    configured_entity_availability,
    configured_entity_snapshot,
)
from .price_currency import (
    PriceCurrency,
    migrate_legacy_price_fields,
    price_input_profile,
    resolve_price_currency,
)
from .price_math import comparison_tolerance
from .market_price import (
    ExportMarketPriceResolver,
    GenericStatePriceSource,
    read_import_price_forecast,
    MarketPrice,
    MarketPriceDirection,
    MarketPriceSourceAdapter,
    NumericPriceNormalizer,
    daily_price_statistics,
)
from .manual_standby import active_power_direction
from .full_charge_maintenance_runtime import FullChargeMaintenanceRuntime
from .full_charge_maintenance_control import apply_maintenance_charge_request
from .grid_event_refresh import grid_refresh_delay, grid_value_changed
from .energy_scopes import (
    GRID_MODE_SIGNED as ENERGY_GRID_MODE_SIGNED,
    GRID_MODE_SPLIT as ENERGY_GRID_MODE_SPLIT,
    normalize_energy_scope_config,
)

_LOGGER = logging.getLogger(__name__)

STORE_VERSION = 1
ACTIVE_STATUS_DISPLAY_HOLD_S = 60

CHARGE_COMMIT_PRICE_VALID_MINUTES = 20

# V4.3.0-dev5.8.3:
# Treat a strategic AC charge target as practically reached when the battery
# is close to the target but has continuously stopped accepting charge.
CHARGE_COMMIT_BMS_STALL_TARGET_GAP_PCT = 3.0
CHARGE_COMMIT_BMS_STALL_MAX_CHARGE_W = 25.0
CHARGE_COMMIT_BMS_STALL_SECONDS = 300.0

# V4.3.0-dev5.8.4:
# An active strategic charge may be considered economically complete when
# the battery is already very close to its near-full target and the current
# electricity price has entered the profitable discharge range.
CHARGE_COMMIT_DISCHARGE_WINDOW_TARGET_GAP_PCT = 3.0

CHARGE_COMMIT_PLANNING_REASONS = {
    "planning_latest_start",
    "planning_forecast_poor",
    "planning_forecast_mixed",
    "planning_forecast_reality_override",
}

CHARGE_COMMIT_LEARNED_REASONS = {
    "learned_charge_window_active",
    "learned_charge_window_latest_start_reached",
    "learned_charge_window_deadline_too_close_start_now",
}

CHARGE_COMMIT_PRICE_REASONS = {
    "very_cheap_force_charge",
    "valley_boost_charge",
    "valley_boost_charge_mixed_forecast",
    "valley_opportunity_charge",
    "valley_opportunity_charge_mixed_forecast",
}

CHARGE_COMMIT_RESERVE_REASONS = {
    "summer_peak_reserve_charge",
}

CHARGE_COMMIT_SOURCE_REASONS = (
    CHARGE_COMMIT_PLANNING_REASONS
    | CHARGE_COMMIT_LEARNED_REASONS
    | CHARGE_COMMIT_PRICE_REASONS
    | CHARGE_COMMIT_RESERVE_REASONS
)

SEASON_COUNTER_MIN = -100
SEASON_COUNTER_MAX = 100

# V4.2.3-Beta6:
# Do not evaluate winter signals in the evening/night.
# Low PV and low export after sunset must not count as "winter".
SEASON_WINTER_EVALUATION_START_HOUR = 10.0
SEASON_WINTER_EVALUATION_END_HOUR = 16.0

GROUP_LEAD_MINIMUM_RUNTIME_SECONDS = 600.0
GROUP_LEAD_SOC_HYSTERESIS_PCT = 10.0
GROUP_LEAD_IDLE_RESET_SECONDS = 60.0
GROUP_HANDOVER_POWER_TOLERANCE_W = 50.0
GROUP_HANDOVER_FLOW_MAX_AGE_SECONDS = 30.0
GROUP_HANDOVER_SETPOINT_MAX_AGE_SECONDS = 30.0


def _to_float(v: Any, default: float | None = None) -> float | None:
    try:
        if v is None:
            return default
        if isinstance(v, (int, float)):
            return float(v)
        s = str(v).strip()
        if s == "" or s.lower() in ("unknown", "unavailable", "none"):
            return default
        return float(s)
    except Exception:
        return default


def _native_battery_power_sample(charge, discharge) -> tuple[float, float] | None:
    """Use a valid active channel even when the inactive one is stale."""

    charge_value = (
        _to_float(charge.value) if charge is not None and charge.valid else None
    )
    discharge_value = (
        _to_float(discharge.value) if discharge is not None and discharge.valid else None
    )
    if charge_value is not None and not math.isfinite(charge_value):
        charge_value = None
    if discharge_value is not None and not math.isfinite(discharge_value):
        discharge_value = None
    if charge_value is not None and discharge_value is not None:
        return max(0.0, charge_value), max(0.0, discharge_value)
    if charge_value is not None and charge_value > 1.0:
        return charge_value, 0.0
    if discharge_value is not None and discharge_value > 1.0:
        return 0.0, discharge_value
    return None


def _native_battery_power_totals(states) -> tuple[float, float] | None:
    """Return complete native charge/discharge totals across main systems."""

    states = tuple(states or ())
    if len(states) < 2:
        return None

    charge_total = 0.0
    discharge_total = 0.0
    for state in states:
        sample = _native_battery_power_sample(
            state.charge_power_w, state.discharge_power_w
        )
        if sample is None:
            return None
        charge_total += sample[0]
        discharge_total += sample[1]

    return charge_total, discharge_total


def _native_discovered_device_ids(runtime: Any) -> tuple[str, ...] | None:
    """Return the native device inventory across property and method APIs."""

    if runtime is None:
        return ()
    try:
        raw_ids = getattr(runtime, "discovered_device_ids", ())
        raw_ids = raw_ids() if callable(raw_ids) else raw_ids
    except Exception:  # noqa: BLE001 - fail closed on an invalid runtime inventory
        return None
    if raw_ids is None:
        return ()
    if isinstance(raw_ids, (str, bytes, Mapping)):
        return None
    try:
        device_ids = tuple(raw_ids)
    except TypeError:
        return None
    if any(not isinstance(device_id, str) or not device_id for device_id in device_ids):
        return None
    return tuple(sorted(set(device_ids)))


def _clamp_season_counter(value: Any) -> int:
    """Limit the season hysteresis counter to a sane range.

    The counter is only used as hysteresis for the seasonal diagnostic context.
    It must not grow indefinitely after months of operation.
    """
    try:
        counter = int(value or 0)
    except Exception:
        counter = 0

    return max(SEASON_COUNTER_MIN, min(SEASON_COUNTER_MAX, counter))


@dataclass
class SelectedEntities:
    soc: str
    pv: str | None
    pv_entities: tuple[str, ...]
    native_pv: str | None
    pv_forecast_today: str | None
    pv_forecast_tomorrow: str | None
    pv_forecast_config_entries: tuple[str, ...]
    price_export: str | None
    price_now: str | None
    dynamic_feed_in_price: str | None
    ac_mode: str
    input_limit: str
    output_limit: str
    battery_ac_power: str
    additional_battery_charge: str | None
    additional_battery_discharge: str | None
    soc_limit: str | None
    grid_mode: str
    grid_power: str | None
    grid_power_entities: tuple[str, ...]
    grid_phase_power_entities: tuple[str, ...]
    grid_import: str | None
    grid_import_entities: tuple[str, ...]
    grid_export: str | None
    grid_export_entities: tuple[str, ...]
    lowest_cell_voltage_entities: tuple[str | None, ...]
    offgrid_power: str | None
    offgrid_mode: str | None


class ZendureSmartFlowCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    @staticmethod
    def _selected_energy_scope(entry: ConfigEntry) -> dict[str, Any]:
        """Resolve the EnergyScope assigned to the selected device's group."""

        selected_device_id = (
            entry.options.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE)
            or entry.data.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE)
        )
        if not isinstance(selected_device_id, str) or not selected_device_id:
            return {}
        group_config = entry.options.get(CONF_BATTERY_GROUPS, {})
        groups = group_config.get("groups", {}) if isinstance(group_config, Mapping) else {}
        selected_group_id = None
        if isinstance(groups, Mapping):
            for group_id, group in groups.items():
                members = group.get("members", ()) if isinstance(group, Mapping) else ()
                if selected_device_id in members:
                    selected_group_id = str(group_id)
                    break
        if selected_group_id is None:
            return {}
        try:
            scope_config = normalize_energy_scope_config(
                entry.options.get(CONF_ENERGY_SCOPES)
            )
        except (TypeError, ValueError):
            _LOGGER.exception("Invalid EnergyScope configuration; using legacy sources")
            return {}
        for scope in scope_config["scopes"].values():
            if selected_group_id in scope["group_ids"]:
                return scope
        return {}

    def _group_planning_energy(self, soc_min: float, soc_max: float):
        """Resolve only the controlled group's fresh, complete energy inventory."""
        from .battery_groups import reconcile_group_config
        from .group_planning_energy import group_planning_energy

        runtime = getattr(self, "native_zendure", None)
        selected = getattr(runtime, "selected_device_id", None)
        if not selected:
            return "single", None
        try:
            groups = reconcile_group_config(
                self.entry.options.get(CONF_BATTERY_GROUPS)
            )["groups"]
        except (TypeError, ValueError):
            return "invalid_group", None
        matches = [
            (group_id, group) for group_id, group in groups.items()
            if selected in group["members"] and group.get("control_enabled") is True
        ]
        if not matches:
            return "single", None
        if len(matches) != 1:
            return "invalid_group", None
        group_id, group = matches[0]
        members = group["members"]
        if len(members) < 2:
            return "single", None
        scope = self._selected_energy_scope(self.entry)
        scope_ids = scope.get("group_ids", ())
        if (
            group_id not in scope_ids
            or scope.get("grid_mode") not in {ENERGY_GRID_MODE_SIGNED, ENERGY_GRID_MODE_SPLIT}
            or sum(
                other.get("control_enabled") is True
                for key, other in groups.items() if key in scope_ids
            ) != 1
        ):
            return "invalid_scope", None
        get_readings = getattr(runtime, "planning_energy_readings", None)
        if not callable(get_readings):
            return "incomplete", None
        energy = group_planning_energy(members, get_readings(members), soc_min, soc_max)
        return ("ready", energy) if energy is not None else ("incomplete", None)

    def _shadow_group_allocation(
        self,
        *,
        strategy_intent: Any,
        charge_power_w: float,
        discharge_power_w: float,
        soc_min: float,
        soc_max: float,
    ) -> dict[str, Any]:
        """Build a per-group proposal from current regulation, without writes."""

        import hashlib
        from collections.abc import Sequence

        from .battery_groups import (
            GROUP_OBJECTIVE_UPS_PRICE_ARBITRAGE,
            resolve_group_objective_target,
            resolve_ups_price_target,
        )
        from .const import (
            CONF_ELECTRICAL_TOPOLOGY,
            SETTING_VERY_CHEAP_PRICE,
        )
        from .electrical_topology import normalize_electrical_topology
        from .shadow_allocator import ShadowDevice, allocate_staged_efficiency

        runtime = getattr(self, "native_zendure", None)
        selected_id = getattr(runtime, "selected_device_id", None)
        if not selected_id or runtime is None:
            return {"status": "no_selected_system", "writes_enabled": False}

        group_config = self.entry.options.get(CONF_BATTERY_GROUPS, {})
        groups = (
            group_config.get("groups", {})
            if isinstance(group_config, Mapping)
            else {}
        )
        selected_group_id = None
        selected_group = None
        if isinstance(groups, Mapping):
            for group_id, group in groups.items():
                members = group.get("members", ()) if isinstance(group, Mapping) else ()
                if selected_id in members:
                    selected_group_id = str(group_id)
                    selected_group = group
                    break
        if selected_group_id is None or not isinstance(selected_group, Mapping):
            return {"status": "selected_system_not_grouped", "writes_enabled": False}

        objective = selected_group.get("objective", "near_zero")
        scope = self._selected_energy_scope(self.entry)
        active_scope_groups = [
            group_id
            for group_id, group in groups.items()
            if group.get("control_enabled") is True
            and group_id in scope.get("group_ids", ())
        ]
        if len(active_scope_groups) > 1:
            return {
                "status": "group_energy_scope_conflict",
                "writes_enabled": False,
                "objective": objective,
            }
        effective_reserve_soc = soc_min
        effective_maximum_soc = soc_max
        if objective == GROUP_OBJECTIVE_UPS_PRICE_ARBITRAGE:
            effective_reserve_soc = max(
                soc_min, float(selected_group.get("ups_reserve_soc_pct", 20))
            )
            effective_maximum_soc = min(
                soc_max,
                float(selected_group.get("ups_charge_target_soc_pct", 80)),
            )
            if effective_reserve_soc >= effective_maximum_soc:
                return {
                    "status": "ups_soc_bounds_invalid",
                    "writes_enabled": False,
                    "objective": objective,
                }
        members = selected_group.get("members", ())
        if not isinstance(members, Sequence) or isinstance(members, (str, bytes)):
            members = ()
        members = tuple(member for member in members if isinstance(member, str))
        snapshots = runtime.shadow_allocation_snapshots(
            reserve_soc_pct=effective_reserve_soc,
            maximum_soc_pct=effective_maximum_soc,
        )
        snapshot_by_id = {item["device_id"]: item for item in snapshots}
        raw_topology = self.entry.options.get(CONF_ELECTRICAL_TOPOLOGY)
        topology_invalid = False
        try:
            topology = normalize_electrical_topology(raw_topology)
        except (TypeError, ValueError):
            topology = normalize_electrical_topology()
            topology_invalid = True
        circuit_by_device: dict[str, list[str]] = {}
        offgrid_circuit_by_device: dict[str, list[str]] = {}
        offgrid_domains_by_device: dict[str, set[str]] = {}
        has_topology_output: set[str] = set()
        has_grid_output: set[str] = set()
        for connection in topology["connections"]:
            device_id = connection["device_id"]
            has_topology_output.add(device_id)
            if connection["kind"] == "grid":
                has_grid_output.add(device_id)
                circuit_by_device.setdefault(device_id, []).append(
                    connection["circuit_id"]
                )
            elif connection["kind"] == "off_grid":
                offgrid_circuit_by_device.setdefault(device_id, []).append(
                    connection["circuit_id"]
                )
                offgrid_domains_by_device.setdefault(device_id, set()).add(
                    connection["load_domain_id"]
                )
        requested_mode = getattr(strategy_intent, "requested_mode", "idle")
        requested_power = getattr(strategy_intent, "requested_power_w", None)
        if requested_mode == "output":
            target = -abs(
                float(discharge_power_w if requested_power is None else requested_power)
            )
        elif requested_mode == "input":
            target = abs(
                float(charge_power_w if requested_power is None else requested_power)
            )
        else:
            target = 0.0
        devices = tuple(
            ShadowDevice(
                device_id=device_id,
                name=str(snapshot["name"]),
                available=bool(snapshot["available"]),
                configured=bool(snapshot["configured"]),
                supported=bool(snapshot["supported"]),
                hems_blocked=bool(snapshot["hems_blocked"]),
                protected=bool(snapshot["protected"]),
                soc_pct=snapshot["soc_pct"],
                reserve_soc_pct=float(snapshot["reserve_soc_pct"]),
                maximum_soc_pct=float(snapshot["maximum_soc_pct"]),
                capacity_kwh=snapshot["capacity_kwh"],
                max_charge_w=float(snapshot["max_charge_w"]),
                max_discharge_w=float(snapshot["max_discharge_w"]),
                circuit_ids=tuple(circuit_by_device.get(device_id, ())),
                block_reasons=(
                    (
                        ("electrical_topology_invalid",)
                        if topology_invalid
                        else ("offgrid_output_outside_grid_objective",)
                        if device_id in has_topology_output
                        and device_id not in has_grid_output
                        else ()
                    )
                    + (
                        ("pv_forecast_covers_charge",)
                        if target > 0
                        and getattr(strategy_intent, "intent", None) == "planned_charge"
                        and self._forecast_blocks_planned_ac_charge(device_id, snapshot)
                        else ()
                    )
                ),
            )
            for device_id in members
            if (snapshot := snapshot_by_id.get(device_id)) is not None
        )

        if objective == GROUP_OBJECTIVE_UPS_PRICE_ARBITRAGE:
            if any(device_id not in has_grid_output for device_id in members):
                return {
                    "status": "electrical_topology_incomplete",
                    "writes_enabled": False,
                    "objective": objective,
                }
            if any(not offgrid_circuit_by_device.get(device_id) for device_id in members):
                return {
                    "status": "ups_offgrid_topology_incomplete",
                    "writes_enabled": False,
                    "objective": objective,
                }
            group_domains = set().union(
                *(offgrid_domains_by_device.get(device_id, set()) for device_id in members)
            )
            for other_id, other_group in groups.items():
                if other_id == selected_group_id or other_group.get("control_enabled") is not True:
                    continue
                other_domains = set().union(
                    *(
                        offgrid_domains_by_device.get(device_id, set())
                        for device_id in other_group.get("members", ())
                    )
                )
                if group_domains.intersection(other_domains):
                    return {
                        "status": "group_ups_load_domain_conflict",
                        "writes_enabled": False,
                        "objective": objective,
                    }
            market_price = self._get_import_market_price(self._clock.utc_now())
            cheap_price = _to_float(
                self.runtime_settings.get(SETTING_VERY_CHEAP_PRICE), None
            )
            expensive_price = _to_float(
                self._get_setting(SETTING_VERY_EXPENSIVE_THRESHOLD, 0.3), None
            )
            if (
                selected_group_id not in scope.get("group_ids", ())
                or not scope.get("price_entity")
                or not market_price.valid
                or market_price.current_price is None
                or cheap_price is None
                or expensive_price is None
            ):
                return {
                    "status": "ups_price_unavailable",
                    "writes_enabled": False,
                    "objective": objective,
                }
            offgrid_loads = None
            if float(market_price.current_price) >= expensive_price:
                native_states = runtime.fresh_device_state_map()
                offgrid_loads = []
                for device_id in members:
                    state = native_states.get(device_id)
                    measured = getattr(state, "offgrid_power_w", None) if state else None
                    value = _to_float(
                        measured.value if measured is not None and measured.valid else None,
                        None,
                    )
                    if value is None:
                        return {
                            "status": "ups_offgrid_load_unavailable",
                            "writes_enabled": False,
                            "objective": objective,
                        }
                    offgrid_loads.append(value)
            target = resolve_ups_price_target(
                float(market_price.current_price),
                cheap_price,
                expensive_price,
                max_charge_w=sum(
                    float(snapshot_by_id[device_id]["max_charge_w"])
                    for device_id in members
                    if device_id in snapshot_by_id
                ),
                offgrid_loads_w=offgrid_loads,
            )
            if target is None:
                return {
                    "status": "ups_target_unavailable",
                    "writes_enabled": False,
                    "objective": objective,
                }
            if target < 0:
                devices = tuple(
                    replace(
                        device,
                        circuit_ids=tuple(offgrid_circuit_by_device.get(device.device_id, ())),
                    )
                    for device in devices
                )
        else:
            grid_import_w, grid_export_w = self._get_grid()
            target = resolve_group_objective_target(
                objective,
                target,
                grid_import_w=grid_import_w,
                grid_export_w=grid_export_w,
                peak_import_limit_w=selected_group.get("peak_import_limit_w", 3000),
            )
            if target is None:
                return {
                    "status": "objective_measurement_unavailable",
                    "writes_enabled": False,
                    "objective": objective,
                }
        lead_state = self._persist.get("group_control_lead_state")
        preferred_lead = (
            lead_state.get("device_id")
            if isinstance(lead_state, Mapping)
            and lead_state.get("group_id") == selected_group_id
            and target != 0.0
            else None
        )
        phase_plan = None
        phase_direction = None
        if selected_group.get("control_mode") == "phase_aware" and objective == "near_zero":
            intent_name = getattr(strategy_intent, "intent", None)
            if intent_name in {"cover_deficit", "pv_charge"} and not getattr(strategy_intent, "force", False):
                phase_direction = "discharge" if intent_name == "cover_deficit" else "charge"
            meta = getattr(strategy_intent, "metadata", {}) or {}
            if (
                intent_name == "idle" and isinstance(meta, Mapping)
                and meta.get("strategy_state") == "idle_ready"
                and meta.get("source_reason") in {"idle", "state_idle", "standby"}
                and getattr(strategy_intent, "allow_mode_switch", False)
                and getattr(self, "runtime_mode", {}).get("ai_mode") in {"automatic", "summer"}
                and not getattr(strategy_intent, "force", False)
            ):
                phase_direction = "discharge"
            if phase_direction:
                phase_plan = self._phase_group_plan(
                    selected_group, topology, members, phase_direction, runtime
                )
                if phase_plan is not None:
                    budgets, _, _ = phase_plan
                    target = sum(budgets.values()) * (-1 if phase_direction == "discharge" else 1)
        result = allocate_staged_efficiency(
            target,
            devices,
            topology,
            preferred_lead_device_id=preferred_lead,
            balancing_policy=selected_group.get("balancing_policy", "energy_weighted"),
            phase_targets_w=phase_plan[0] if phase_plan else None,
            device_phases=phase_plan[1] if phase_plan else None,
        )
        result_data = result.as_dict()
        public_ids = {
            item["device_id"]: "ZD_DEVICE_"
            + hashlib.sha256(
                f"bsfai:DEVICE:{item['device_id']}".encode()
            ).hexdigest()[:12]
            for item in snapshots
        }
        result_data["group_name"] = str(selected_group.get("name") or "")
        result_data["group_size"] = len(members)
        result_data["control_enabled"] = selected_group.get("control_enabled") is True
        result_data["balancing_policy"] = selected_group.get(
            "balancing_policy", "energy_weighted"
        )
        result_data["soc_delta_pct"] = selected_group.get("soc_delta_pct", 10)
        result_data["ups_charge_target_soc_pct"] = selected_group.get(
            "ups_charge_target_soc_pct", 80
        )
        result_data["ups_reserve_soc_pct"] = selected_group.get(
            "ups_reserve_soc_pct", 20
        )
        result_data["objective"] = objective
        result_data["peak_import_limit_w"] = selected_group.get(
            "peak_import_limit_w", 3000
        )
        result_data["lead_device_id"] = public_ids.get(result.lead_device_id)
        for item in result_data["devices"]:
            item["device_id"] = public_ids.get(item["device_id"])
        if phase_plan:
            budgets, by_device, grid = phase_plan
            result_data["phase_control"] = {
                "state": "active", "grid_w": grid, "targets_w": budgets,
                "direction": phase_direction,
                "devices": [
                    {
                        "device_id": public_ids.get(item["device_id"]),
                        "phase": by_device[item["device_id"]],
                        "target_input_w": item["proposed_power_w"] if phase_direction == "charge" else 0,
                        "target_output_w": item["proposed_power_w"] if phase_direction == "discharge" else 0,
                    }
                    for item in result.devices if item["device_id"] in by_device
                ],
            }
        elif phase_direction:
            result_data["phase_control"] = {"state": "phase_data_or_assignment_unavailable"}
            result_data["status"] = "unavailable"
            result_data["proposed_power_w"] = 0.0
            for item in result_data["devices"]:
                item["proposed_power_w"] = 0.0
                item.setdefault("reasons", []).append("phase_data_or_assignment_unavailable")
        missing_members = set(members).difference(snapshot_by_id)
        for device_id in sorted(missing_members):
            public_id = "ZD_DEVICE_" + hashlib.sha256(
                f"bsfai:DEVICE:{device_id}".encode()
            ).hexdigest()[:12]
            result_data["devices"].append(
                {
                    "device_id": public_id,
                    "name": None,
                    "proposed_power_w": 0.0,
                    "effective_limit_w": 0.0,
                    "reasons": ["device_not_discovered"],
                }
            )
        if missing_members:
            result_data["status"] = "incomplete_inventory"
        if len(members) < 2 and result_data["status"] == "complete":
            result_data["status"] = "single_device_group"
        return result_data

    def _stable_group_lead_device_id(
        self,
        *,
        group_id: str,
        target_w: float,
        natural_allocation: Any,
        snapshots_by_id: Mapping[str, Mapping[str, Any]],
        soc_delta_pct: float = GROUP_LEAD_SOC_HYSTERESIS_PCT,
    ) -> str | None:
        """Keep the current lead until a meaningful, sustained advantage appears."""

        natural_lead = natural_allocation.lead_device_id
        if abs(target_w) <= 0.5 or not natural_lead:
            return None

        eligible_ids = {
            str(item.get("device_id"))
            for item in natural_allocation.devices
            if _to_float(item.get("effective_limit_w"), 0.0) > 0.0
        }
        if natural_lead not in eligible_ids:
            return None

        now = self._clock.utc_now()
        previous = self._persist.get("group_control_lead_state")
        previous = previous if isinstance(previous, Mapping) else {}
        current_lead = previous.get("device_id")
        current_group = previous.get("group_id")
        last_active_at = dt_util.parse_datetime(
            str(previous.get("last_active_at") or "")
        )
        if last_active_at is not None:
            last_active_at = dt_util.as_utc(last_active_at)

        retain_current = bool(
            current_group == group_id
            and isinstance(current_lead, str)
            and current_lead in eligible_ids
            and last_active_at is not None
            and (now - last_active_at).total_seconds()
            <= GROUP_LEAD_IDLE_RESET_SECONDS
        )
        selected_lead = natural_lead
        if retain_current and current_lead != natural_lead:
            current_soc = _to_float(
                snapshots_by_id.get(current_lead, {}).get("soc_pct")
            )
            candidate_soc = _to_float(
                snapshots_by_id.get(natural_lead, {}).get("soc_pct")
            )
            advantage = None
            if current_soc is not None and candidate_soc is not None:
                advantage = (
                    candidate_soc - current_soc
                    if target_w < 0
                    else current_soc - candidate_soc
                )
            selected_at = dt_util.parse_datetime(
                str(previous.get("selected_at") or "")
            )
            selected_at = dt_util.as_utc(selected_at) if selected_at else None
            held_seconds = (
                (now - selected_at).total_seconds()
                if selected_at is not None
                else 0.0
            )
            if (
                advantage is None
                or advantage < soc_delta_pct
                or held_seconds < GROUP_LEAD_MINIMUM_RUNTIME_SECONDS
            ):
                selected_lead = current_lead

        selected_at = previous.get("selected_at")
        if selected_lead != current_lead or current_group != group_id:
            selected_at = now.isoformat()
        elif not selected_at:
            selected_at = now.isoformat()
        self._persist["group_control_lead_state"] = {
            "group_id": group_id,
            "device_id": selected_lead,
            "selected_at": selected_at,
            "last_active_at": now.isoformat(),
        }
        return selected_lead

    def _native_group_max_output_w(
        self,
        runtime: Any,
        *,
        selected_max_output_w: float,
        reserve_soc_pct: float,
        maximum_soc_pct: float,
    ) -> float | None:
        """Return the aggregate output capability for the active group.

        ``None`` keeps the established single-device limit. In a productive
        multi-device group the regulation target represents the group's total
        power, so its ceiling is the sum of member capabilities rather than
        the selected lead device's profile limit.
        """

        from .battery_groups import reconcile_group_config
        from .const import CONF_BATTERY_GROUPS

        selected_id = getattr(runtime, "selected_device_id", None)
        if (
            not bool(getattr(runtime, "control_enabled", False))
            or not isinstance(selected_id, str)
            or not selected_id
        ):
            return None
        try:
            groups = reconcile_group_config(
                self.entry.options.get(CONF_BATTERY_GROUPS)
            )["groups"]
        except (TypeError, ValueError):
            return None

        selected_group = next(
            (
                group
                for group in groups.values()
                if selected_id in group.get("members", ())
                and group.get("control_enabled") is True
            ),
            None,
        )
        if not isinstance(selected_group, Mapping):
            return None
        members = selected_group.get("members", ())
        if (
            not isinstance(members, Sequence)
            or isinstance(members, (str, bytes))
            or len(members) < 2
        ):
            return None

        try:
            snapshots = runtime.shadow_allocation_snapshots(
                reserve_soc_pct=reserve_soc_pct,
                maximum_soc_pct=maximum_soc_pct,
            )
        except (AttributeError, TypeError, ValueError):
            return None
        snapshot_by_id = {
            item.get("device_id"): item
            for item in snapshots
            if isinstance(item, Mapping)
        }
        if any(device_id not in snapshot_by_id for device_id in members):
            return None

        total_limit_w = 0.0
        for device_id in members:
            snapshot = snapshot_by_id[device_id]
            if snapshot.get("hardware_soc_limit") == 2:
                continue
            member_limit_w = _to_float(snapshot.get("max_discharge_w"), 0.0)
            if member_limit_w is None or not math.isfinite(member_limit_w):
                return None
            if device_id == selected_id:
                member_limit_w = min(
                    member_limit_w,
                    max(0.0, float(selected_max_output_w)),
                )
            if getattr(self, "runtime_mode", {}).get("ai_mode") != AI_MODE_MANUAL:
                member_limit_w = self._adaptive_cell_limit(
                    device_id, member_limit_w, reserve_soc_pct, maximum_soc_pct
                )
            total_limit_w += max(0.0, member_limit_w)
        return total_limit_w

    def _native_group_effectiveness_power(
        self,
        runtime: Any,
    ) -> tuple[bool, tuple[float, float] | None]:
        """Return complete measured charge/discharge power for the active group.

        Command effectiveness must observe the same group that receives the
        command. Falling back to the selected device alone would report a
        false zero when another controlled member is already supplying power.
        """

        selected_id = getattr(runtime, "selected_device_id", None)
        if (
            not bool(getattr(runtime, "control_enabled", False))
            or not isinstance(selected_id, str)
            or not selected_id
        ):
            return False, None

        from .battery_groups import reconcile_group_config
        from .const import CONF_BATTERY_GROUPS

        try:
            groups = reconcile_group_config(
                self.entry.options.get(CONF_BATTERY_GROUPS)
            )["groups"]
        except (TypeError, ValueError):
            return False, None

        selected_group = next(
            (
                group
                for group in groups.values()
                if selected_id in group.get("members", ())
                and group.get("control_enabled") is True
            ),
            None,
        )
        if not isinstance(selected_group, Mapping):
            return False, None

        raw_members = selected_group.get("members", ())
        if not isinstance(raw_members, Sequence) or isinstance(
            raw_members, (str, bytes)
        ):
            return True, None
        members = tuple(
            dict.fromkeys(
                member for member in raw_members if isinstance(member, str)
            )
        )
        if len(members) < 2:
            return False, None

        states_by_id = runtime.fresh_device_state_map()
        member_states = [states_by_id.get(device_id) for device_id in members]
        if any(state is None for state in member_states):
            return True, None

        return True, _native_battery_power_totals(member_states)

    def _native_group_max_input_w(
        self,
        runtime: Any,
        *,
        selected_max_input_w: float,
        reserve_soc_pct: float,
        maximum_soc_pct: float,
    ) -> float | None:
        """Return the aggregate AC input capability for the active group.

        Group input targets are aggregate values. Keep the selected device's
        configured/runtime cap, then add each other member's own AC input
        capability. The group allocator still applies every member and circuit
        limit before issuing device commands.
        """

        from .battery_groups import reconcile_group_config
        from .const import CONF_BATTERY_GROUPS

        selected_id = getattr(runtime, "selected_device_id", None)
        if (
            not bool(getattr(runtime, "control_enabled", False))
            or not isinstance(selected_id, str)
            or not selected_id
        ):
            return None
        try:
            groups = reconcile_group_config(
                self.entry.options.get(CONF_BATTERY_GROUPS)
            )["groups"]
        except (TypeError, ValueError):
            return None

        selected_group = next(
            (
                group
                for group in groups.values()
                if selected_id in group.get("members", ())
                and group.get("control_enabled") is True
            ),
            None,
        )
        if not isinstance(selected_group, Mapping):
            return None
        members = selected_group.get("members", ())
        if (
            not isinstance(members, Sequence)
            or isinstance(members, (str, bytes))
            or len(members) < 2
        ):
            return None

        try:
            snapshots = runtime.shadow_allocation_snapshots(
                reserve_soc_pct=reserve_soc_pct,
                maximum_soc_pct=maximum_soc_pct,
            )
        except (AttributeError, TypeError, ValueError):
            return None
        snapshot_by_id = {
            item.get("device_id"): item
            for item in snapshots
            if isinstance(item, Mapping)
        }
        if any(device_id not in snapshot_by_id for device_id in members):
            return None

        total_limit_w = 0.0
        for device_id in members:
            snapshot = snapshot_by_id[device_id]
            member_soc = _to_float(snapshot.get("soc_pct"), None)
            member_maximum_soc = _to_float(
                snapshot.get("maximum_soc_pct"), maximum_soc_pct
            )
            if (
                member_soc is not None
                and member_maximum_soc is not None
                and member_soc >= member_maximum_soc
            ):
                continue
            member_limit_w = _to_float(
                snapshot.get("max_charge_w"), 0.0
            )
            if member_limit_w is None or not math.isfinite(member_limit_w):
                return None
            if device_id == selected_id:
                member_limit_w = min(
                    member_limit_w,
                    max(0.0, float(selected_max_input_w)),
                )
            total_limit_w += max(0.0, member_limit_w)
        return total_limit_w

    def _productive_group_targets(
        self,
        command: DeviceCommand,
        runtime: Any,
        *,
        strategy_intent: Any | None = None,
    ) -> tuple[str, dict[str, DeviceCommand]] | tuple[str, None] | None:
        """Build safe per-device commands for an explicitly enabled group.

        ``None`` means the selected system should keep using the established
        single-device command path. A reason with no targets means an opted-in
        group is paused because its shared scope, topology, or members are not
        safe to control as a unit.
        """

        self._group_delivery_caps = {}
        intent_metadata = getattr(strategy_intent, "metadata", {})
        native_pv_passthrough = (
            str(getattr(strategy_intent, "intent", "") or "") == "passthrough"
            and isinstance(intent_metadata, Mapping)
            and bool(
                intent_metadata.get(
                    "pv_houseload_passthrough_native_pv_source",
                    False,
                )
            )
        )
        native_pv_wakeup = bool(
            native_pv_passthrough
            and isinstance(intent_metadata, Mapping)
            and intent_metadata.get("pv_houseload_passthrough_wakeup_active")
        )
        native_pv_wakeup_device_id = (
            intent_metadata.get("pv_houseload_passthrough_wakeup_device_id")
            if isinstance(intent_metadata, Mapping)
            else None
        )

        from collections.abc import Sequence

        from .battery_groups import (
            GROUP_OBJECTIVE_NEAR_ZERO,
            GROUP_OBJECTIVE_PEAK_SHAVING,
            GROUP_OBJECTIVE_UPS_PRICE_ARBITRAGE,
            reconcile_group_config,
            resolve_group_objective_target,
            resolve_ups_price_target,
        )
        from .const import CONF_ELECTRICAL_TOPOLOGY, SETTING_VERY_CHEAP_PRICE
        from .electrical_topology import normalize_electrical_topology
        from .shadow_allocator import ShadowDevice, allocate_staged_efficiency

        selected_id = getattr(runtime, "selected_device_id", None)
        if not isinstance(selected_id, str) or not selected_id:
            return None
        try:
            group_config = reconcile_group_config(
                self.entry.options.get(CONF_BATTERY_GROUPS)
            )
        except (TypeError, ValueError):
            previous_members = self._persist.get("group_control_members", ())
            previous_members = (
                list(previous_members)
                if isinstance(previous_members, Sequence)
                and not isinstance(previous_members, (str, bytes))
                else []
            )
            self._persist["group_control_members"] = list(
                dict.fromkeys([*previous_members, selected_id])
            )
            return ("group_configuration_invalid", None)
        selected_group_id = None
        selected_group = None
        for group_id, group in group_config["groups"].items():
            if selected_id in group["members"]:
                selected_group_id = group_id
                selected_group = group
                break
        if not isinstance(selected_group, Mapping) or not selected_group.get(
            "control_enabled", False
        ):
            return None
        members = selected_group.get("members", ())
        if not isinstance(members, Sequence) or isinstance(members, (str, bytes)):
            return ("group_members_invalid", None)
        members = tuple(member for member in members if isinstance(member, str))
        objective = selected_group.get("objective", GROUP_OBJECTIVE_NEAR_ZERO)
        if native_pv_passthrough and objective != GROUP_OBJECTIVE_NEAR_ZERO:
            return None
        if len(members) < 2 and objective == GROUP_OBJECTIVE_NEAR_ZERO:
            return None
        self._persist["group_control_members"] = list(members)

        scope = self._selected_energy_scope(self.entry)
        if (
            not scope
            or selected_group_id not in scope.get("group_ids", ())
            or scope.get("grid_mode") not in {ENERGY_GRID_MODE_SIGNED, ENERGY_GRID_MODE_SPLIT}
        ):
            return ("group_energy_scope_invalid", None)
        active_scope_groups = [
            group_id
            for group_id, group in group_config["groups"].items()
            if group.get("control_enabled") is True
            and group_id in scope.get("group_ids", ())
        ]
        if len(active_scope_groups) > 1:
            return ("group_energy_scope_conflict", None)
        try:
            topology = normalize_electrical_topology(
                self.entry.options.get(CONF_ELECTRICAL_TOPOLOGY)
            )
        except (TypeError, ValueError):
            return ("group_electrical_topology_invalid", None)

        grid_circuits_by_device: dict[str, list[str]] = {}
        offgrid_circuits_by_device: dict[str, list[str]] = {}
        offgrid_domains_by_device: dict[str, set[str]] = {}
        for connection in topology["connections"]:
            if connection["kind"] == "grid":
                grid_circuits_by_device.setdefault(connection["device_id"], []).append(
                    connection["circuit_id"]
                )
            elif connection["kind"] == "off_grid":
                offgrid_circuits_by_device.setdefault(connection["device_id"], []).append(
                    connection["circuit_id"]
                )
                offgrid_domains_by_device.setdefault(connection["device_id"], set()).add(
                    connection["load_domain_id"]
                )
        if any(not grid_circuits_by_device.get(device_id) for device_id in members):
            return ("group_electrical_topology_incomplete", None)

        if objective == GROUP_OBJECTIVE_UPS_PRICE_ARBITRAGE:
            if any(not offgrid_circuits_by_device.get(device_id) for device_id in members):
                return ("group_ups_offgrid_topology_incomplete", None)
            group_domains = set().union(
                *(offgrid_domains_by_device.get(device_id, set()) for device_id in members)
            )
            for other_id, other_group in group_config["groups"].items():
                if other_id == selected_group_id or not other_group.get("control_enabled"):
                    continue
                other_members = set(other_group.get("members", ()))
                other_domains = set().union(
                    *(
                        offgrid_domains_by_device.get(device_id, set())
                        for device_id in other_members
                    )
                ) if other_members else set()
                if group_domains.intersection(other_domains):
                    return ("group_ups_load_domain_conflict", None)

        base_reserve_soc, base_maximum_soc = self.group_soc_bounds(selected_group_id)
        if objective == GROUP_OBJECTIVE_UPS_PRICE_ARBITRAGE:
            base_reserve_soc = max(
                base_reserve_soc,
                float(selected_group.get("ups_reserve_soc_pct", 20)),
            )
            base_maximum_soc = min(
                base_maximum_soc,
                float(selected_group.get("ups_charge_target_soc_pct", 80)),
            )
            if base_reserve_soc >= base_maximum_soc:
                return ("group_ups_soc_bounds_invalid", None)
        snapshots = runtime.shadow_allocation_snapshots(
            reserve_soc_pct=base_reserve_soc,
            maximum_soc_pct=base_maximum_soc,
        )
        snapshot_by_id = {item["device_id"]: item for item in snapshots}
        if any(device_id not in snapshot_by_id for device_id in members):
            return ("group_member_unavailable", None)

        # A missing, offline, unsupported, unconfigured, HEMS-blocked, or
        # protected member may still hold its previous output. Pause the whole
        # group; never compensate by increasing the other devices blindly.
        for device_id in members:
            snapshot = snapshot_by_id[device_id]
            if not snapshot["available"]:
                return ("group_member_offline", None)
            if not snapshot["configured"]:
                return ("group_member_setup_incomplete", None)
            if not snapshot["supported"]:
                return ("group_member_unsupported", None)
            if snapshot["hems_blocked"]:
                return ("group_member_hems_blocked", None)
            if snapshot["protected"]:
                return ("group_member_protected", None)

        if native_pv_passthrough:
            # Each system can only pass through its own measured PV. A normal
            # battery allocator could request discharge from a different system.
            from .native_pv_passthrough import allocate_native_pv_group

            states = runtime.fresh_device_state_map()
            sources = {}
            for device_id in members:
                if not snapshot_by_id[device_id].get("supports_native_pv_passthrough"):
                    return ("group_native_pv_unsupported", None)
                reading = getattr(states.get(device_id), "pv_power_w", None)
                if reading is None or not reading.valid or reading.value is None:
                    return ("group_native_pv_unavailable", None)
                sources[device_id] = (
                    reading.value,
                    snapshot_by_id[device_id]["max_discharge_w"],
                )
            if native_pv_wakeup:
                # The MPPT cannot expose its clipped PV until the selected
                # SF800Pro receives a small output request. Keep this pulse on
                # that device only; other group members must not discharge to
                # manufacture the wake-up signal.
                if (
                    not isinstance(native_pv_wakeup_device_id, str)
                    or native_pv_wakeup_device_id not in members
                    or not snapshot_by_id[native_pv_wakeup_device_id].get(
                        "supports_native_pv_passthrough"
                    )
                ):
                    return ("group_native_pv_wakeup_target_unavailable", None)
                pulse_w = min(
                    max(0.0, float(command.output_limit_w or 0.0)),
                    max(
                        0.0,
                        float(
                            snapshot_by_id[native_pv_wakeup_device_id][
                                "max_discharge_w"
                            ]
                        ),
                    ),
                )
                return (
                    "group_native_pv_wakeup",
                    {
                        device_id: replace(
                            command,
                            ac_mode="output",
                            input_limit_w=0.0,
                            output_limit_w=(
                                pulse_w
                                if device_id == native_pv_wakeup_device_id
                                else 0.0
                            ),
                            should_write_mode=True,
                            should_write_input=True,
                            should_write_output=True,
                            metadata={
                                **command.metadata,
                                "group_allocation": True,
                                "group_native_pv_wakeup": True,
                                "group_objective": objective,
                            },
                        )
                        for device_id in members
                    },
                )
            allocation = allocate_native_pv_group(
                float(command.output_limit_w or 0.0),
                sources,
                snapshot_by_id,
                grid_circuits_by_device,
                topology,
            )
            if allocation is None:
                return ("group_native_pv_unavailable", None)
            return (
                "group_native_pv_passthrough",
                {
                    device_id: replace(
                        command,
                        ac_mode="output",
                        input_limit_w=0.0,
                        output_limit_w=power,
                        should_write_mode=True,
                        should_write_input=True,
                        should_write_output=True,
                        metadata={**command.metadata, "group_allocation": True,
                                  "group_objective": objective},
                    )
                    for device_id, power in allocation.items()
                },
            )

        charge_w = max(0.0, float(command.input_limit_w or 0.0))
        discharge_w = max(0.0, float(command.output_limit_w or 0.0))
        if charge_w and discharge_w:
            return ("group_command_direction_invalid", None)
        target_w = charge_w if charge_w > 0 else -discharge_w
        surplus_interlock = command.reason == "surplus_load_interlock"
        if surplus_interlock:
            # The consumer safety interlock has already zeroed any discharge
            # request. Do not let a group objective recalculate and restore it.
            target_w = charge_w
        elif objective == GROUP_OBJECTIVE_UPS_PRICE_ARBITRAGE:
            if not scope.get("price_entity"):
                return ("group_ups_price_unavailable", None)
            market_price = self._get_import_market_price(self._clock.utc_now())
            if not market_price.valid or market_price.current_price is None:
                return ("group_ups_price_unavailable", None)
            cheap_price = _to_float(
                self.runtime_settings.get(SETTING_VERY_CHEAP_PRICE), None
            )
            expensive_price = _to_float(
                self._get_setting(SETTING_VERY_EXPENSIVE_THRESHOLD, 0.3), None
            )
            if (
                cheap_price is None
                or expensive_price is None
                or not math.isfinite(cheap_price)
                or not math.isfinite(expensive_price)
                or cheap_price >= expensive_price
            ):
                return ("group_ups_price_thresholds_invalid", None)
            current_price = float(market_price.current_price)
            offgrid_loads = None
            if current_price >= expensive_price:
                native_states = runtime.fresh_device_state_map()
                offgrid_loads = []
                for device_id in members:
                    native_state = native_states.get(device_id)
                    measured_load = (
                        getattr(native_state, "offgrid_power_w", None)
                        if native_state is not None
                        else None
                    )
                    if measured_load is None or not measured_load.valid:
                        return ("group_ups_offgrid_load_unavailable", None)
                    load_w = _to_float(measured_load.value, None)
                    if load_w is None or not math.isfinite(load_w):
                        return ("group_ups_offgrid_load_unavailable", None)
                    offgrid_loads.append(load_w)
            target_w = resolve_ups_price_target(
                current_price,
                cheap_price,
                expensive_price,
                max_charge_w=sum(
                    float(snapshot_by_id[device_id]["max_charge_w"])
                    for device_id in members
                ),
                offgrid_loads_w=offgrid_loads,
            )
            if target_w is None:
                return ("group_ups_target_unavailable", None)
        else:
            grid_import_w, grid_export_w = self._get_grid()
            target_w = resolve_group_objective_target(
                objective,
                target_w,
                grid_import_w=grid_import_w,
                grid_export_w=grid_export_w,
                peak_import_limit_w=selected_group.get("peak_import_limit_w", 3000),
            )
            if target_w is None:
                reason = (
                    "group_peak_shaving_grid_unavailable"
                    if objective == GROUP_OBJECTIVE_PEAK_SHAVING
                    else "group_pv_storage_grid_unavailable"
                )
                return (reason, None)
        phase_targets = None
        phase_by_device = None
        self._last_group_phase_control = {"state": "aggregate"}
        if selected_group.get("control_mode") == "phase_aware":
            intent_name = getattr(strategy_intent, "intent", None)
            # Planned/manual charging and other objectives retain their own
            # strategy targets. Only grid-regulated near-zero operation uses
            # the phase controller.
            phase_direction = (
                "discharge" if intent_name == "cover_deficit" and command.ac_mode == "output"
                else "charge" if intent_name == "pv_charge" and command.ac_mode == "input"
                else None
            )
            # A netted meter can report zero while an assigned phase still
            # imports. Only wake near-zero discharge from an ordinary ready
            # state; protection, manual and planned-charge states stay intact.
            intent_meta = getattr(strategy_intent, "metadata", {}) or {}
            if (
                phase_direction is None and objective == GROUP_OBJECTIVE_NEAR_ZERO
                and intent_name == "idle" and isinstance(intent_meta, Mapping)
                and intent_meta.get("strategy_state") == "idle_ready"
                and intent_meta.get("source_reason") in {"idle", "state_idle", "standby"}
                and getattr(strategy_intent, "allow_mode_switch", False)
                and getattr(self, "runtime_mode", {}).get("ai_mode") in {"automatic", "summer"}
                and command.reason == "idle_zero_power"
                and not getattr(strategy_intent, "force", False)
            ):
                phase_direction = "discharge"
            if (
                objective == GROUP_OBJECTIVE_NEAR_ZERO and phase_direction
                and not getattr(strategy_intent, "force", False)
                and not surplus_interlock
                and (command.reason == "idle_zero_power" or
                     not command.reason.startswith(("blocked", "idle", "ramp_down")))
            ):
                phase_plan = self._phase_group_plan(selected_group, topology, members, phase_direction, runtime)
                if phase_plan is None:
                    self._last_group_phase_control = {"state": "phase_data_or_assignment_unavailable"}
                    return ("group_phase_data_or_assignment_unavailable", None)
                phase_targets, phase_by_device, grid = phase_plan
                target_w = sum(phase_targets.values()) * (-1 if phase_direction == "discharge" else 1)
                self._last_group_phase_control = {
                    "state": "active", "grid_w": grid, "targets_w": phase_targets,
                    "device_phases": phase_by_device, "direction": phase_direction,
                }
            else:
                self._last_group_phase_control = {"state": "strategy_target"}
        device_circuits = (
            offgrid_circuits_by_device
            if objective == GROUP_OBJECTIVE_UPS_PRICE_ARBITRAGE and target_w < 0
            else grid_circuits_by_device
        )
        intent_metadata = getattr(strategy_intent, "metadata", {})
        monitor = getattr(self, "_group_delivery_monitor", None)
        if monitor is None:
            monitor = self._group_delivery_monitor = GroupDeliveryMonitor()
        direction = "charge" if target_w > 0 else "discharge" if target_w < 0 else "idle"
        self._group_delivery_caps = monitor.evaluate(
            selected_group_id, members, direction,
            self._persist.get("group_control_last_targets", {}),
            runtime.fresh_device_state_map(),
            now=dt_util.as_utc(self._clock.utc_now()),
            monotonic_now=self._clock.monotonic(),
        )
        def protected_output(device_id):
            maximum = float(snapshot_by_id[device_id]["max_discharge_w"])
            if getattr(self, "runtime_mode", {}).get("ai_mode") != AI_MODE_MANUAL:
                maximum = self._adaptive_cell_limit(
                    device_id, maximum, base_reserve_soc, base_maximum_soc
                )
            return maximum

        selected_max_discharge_w = (
            _to_float(
                intent_metadata.get("soc_min_discharge_taper_max_output_w"),
                None,
            )
            if isinstance(intent_metadata, Mapping)
            else None
        )
        devices = tuple(
            ShadowDevice(
                device_id=device_id,
                name=str(snapshot_by_id[device_id]["name"]),
                available=True,
                configured=True,
                supported=True,
                hems_blocked=False,
                protected=False,
                soc_pct=snapshot_by_id[device_id]["soc_pct"],
                reserve_soc_pct=float(snapshot_by_id[device_id]["reserve_soc_pct"]),
                maximum_soc_pct=float(snapshot_by_id[device_id]["maximum_soc_pct"]),
                capacity_kwh=snapshot_by_id[device_id]["capacity_kwh"],
                max_charge_w=min(
                    float(snapshot_by_id[device_id]["max_charge_w"]),
                    self._group_delivery_caps.get(device_id, float("inf"))
                    if direction == "charge" else float("inf"),
                ),
                max_discharge_w=(
                    0.0
                    if snapshot_by_id[device_id].get("hardware_soc_limit") == 2
                    else min(
                        (
                            min(
                                protected_output(device_id),
                                max(0.0, selected_max_discharge_w),
                            )
                            if device_id == selected_id and selected_max_discharge_w is not None
                            else protected_output(device_id)
                        ),
                        self._group_delivery_caps.get(device_id, float("inf"))
                        if direction == "discharge" else float("inf"),
                        0.0
                        if target_w < 0
                        and device_circuits is grid_circuits_by_device
                        and active_phase_export_limits(scope.get("phase_export_limits") or ())
                        and phase_assignment_unknown(topology, device_id)
                        else float("inf"),
                    )
                ),
                circuit_ids=tuple(device_circuits[device_id]),
                block_reasons=tuple(
                    reason
                    for reason, blocked in (
                        (
                            "hardware_soc_lower_limit",
                            direction == "discharge"
                            and snapshot_by_id[device_id].get("hardware_soc_limit") == 2,
                        ),
                        (
                            "pv_forecast_covers_charge",
                            target_w > 0
                            and getattr(strategy_intent, "intent", None) == "planned_charge"
                            and self._forecast_blocks_planned_ac_charge(
                                device_id, snapshot_by_id[device_id]
                            ),
                        ),
                    )
                    if blocked
                ),
            )
            for device_id in members
        )
        balancing_policy = selected_group.get("balancing_policy", "energy_weighted")
        soc_delta_pct = float(selected_group.get("soc_delta_pct", 10))
        phase_export_statuses: list[dict[str, Any]] = []
        if target_w < 0 and device_circuits is grid_circuits_by_device:
            # Optional per-phase export limits: devices on one phase share
            # the export headroom through a shared upstream circuit cap.
            topology, phase_export_statuses = self._group_phase_export_topology(
                topology, members, scope
            )
        natural_allocation = allocate_staged_efficiency(
            target_w,
            devices,
            topology,
            balancing_policy=balancing_policy,
            phase_targets_w=phase_targets,
            device_phases=phase_by_device,
        )
        preferred_lead = self._stable_group_lead_device_id(
            group_id=selected_group_id,
            target_w=target_w,
            natural_allocation=natural_allocation,
            snapshots_by_id=snapshot_by_id,
            soc_delta_pct=soc_delta_pct,
        )
        allocation = allocate_staged_efficiency(
            target_w,
            devices,
            topology,
            preferred_lead_device_id=preferred_lead,
            balancing_policy=balancing_policy,
            phase_targets_w=phase_targets,
            device_phases=phase_by_device,
        )
        if allocation.status not in {"complete", "partial", "idle"}:
            return (f"group_allocation_{allocation.status}", None)

        targets: dict[str, DeviceCommand] = {}
        for allocation_item in allocation.devices:
            device_id = allocation_item["device_id"]
            if device_id not in members:
                continue
            power_w = float(allocation_item["proposed_power_w"])
            if allocation.direction == "charge":
                mode = "input"
                input_w, output_w = power_w, 0.0
            elif allocation.direction == "discharge":
                mode = "output"
                input_w, output_w = 0.0, power_w
            else:
                mode = command.ac_mode
                input_w = output_w = 0.0
            targets[device_id] = replace(
                command,
                ac_mode=mode,
                input_limit_w=input_w,
                output_limit_w=output_w,
                should_write_mode=True,
                should_write_input=True,
                should_write_output=True,
                metadata={
                    **command.metadata,
                    "group_allocation": True,
                    "group_objective": objective,
                    "group_target_w": target_w,
                },
            )
        for device_id in members:
            targets.setdefault(
                device_id,
                replace(
                    command,
                    input_limit_w=0.0,
                    output_limit_w=0.0,
                    should_write_mode=True,
                    should_write_input=True,
                    should_write_output=True,
                    metadata={
                        **command.metadata,
                        "group_allocation": True,
                        "group_objective": objective,
                        "group_target_w": target_w,
                    },
                ),
            )
        if phase_targets is not None:
            from .hardware.zendure.privacy import public_device_id

            self._last_group_phase_control["devices"] = [
                {
                    "device_id": public_device_id(device_id),
                    "phase": phase_by_device[device_id],
                    "target_input_w": float(target.input_limit_w or 0),
                    "target_output_w": float(target.output_limit_w or 0),
                }
                for device_id, target in targets.items()
            ]
        if scope.get("phase_export_limits"):
            self._record_group_phase_export(
                phase_export_statuses,
                {
                    device_id: float(target.output_limit_w or 0.0)
                    for device_id, target in targets.items()
                },
                partial=allocation.status == "partial",
            )
        return ("group_control_active", targets)

    def _forecast_blocks_planned_ac_charge(
        self, device_id: str, snapshot: Mapping[str, Any]
    ) -> bool:
        """Use only a device's own available forecast to defer planned grid charge."""

        forecast = getattr(self, "_device_forecast_charge_kwh", {}).get(device_id)
        capacity = _to_float(snapshot.get("capacity_kwh"), None)
        soc = _to_float(snapshot.get("soc_pct"), None)
        commit = self._get_charge_commit()
        target = _to_float(
            commit.target_soc if commit.active else snapshot.get("maximum_soc_pct"),
            None,
        )
        return forecast_covers_planned_charge(forecast, capacity, soc, target)

    def _native_group_pv_power(
        self, *, productive_only: bool = False
    ) -> tuple[bool, float | None]:
        """Sum fresh native PV readings for the selected group, without partial totals."""

        runtime = getattr(self, "native_zendure", None)
        selected_id = getattr(runtime, "selected_device_id", None)
        config = self.entry.options.get(CONF_BATTERY_GROUPS, {})
        if productive_only:
            from .battery_groups import reconcile_group_config

            try:
                config = reconcile_group_config(config)
            except (TypeError, ValueError):
                return False, None
        groups = config.get("groups", {}) if isinstance(config, Mapping) else {}
        if productive_only and not bool(getattr(runtime, "control_enabled", False)):
            return False, None
        for group in groups.values():
            members = group.get("members", ()) if isinstance(group, Mapping) else ()
            if (
                not isinstance(members, (list, tuple))
                or selected_id not in members
                or len(members) < 2
                or (
                    productive_only
                    and (
                        group.get("control_enabled") is not True
                        or group.get("objective", "near_zero") != "near_zero"
                    )
                )
            ):
                continue
            states = runtime.fresh_device_state_map()
            power = []
            for member in members:
                reading = getattr(states.get(member), "pv_power_w", None)
                if reading is None or not reading.valid or reading.value is None:
                    return True, None
                value = _to_float(reading.value, None)
                if value is None or not math.isfinite(value) or value < 0:
                    return True, None
                power.append(value)
            return True, sum(power)
        return False, None

    def _native_group_pv_wakeup_device_id(self) -> str | None:
        """Select an SF800Pro in the controlled group as the MPPT wake target."""

        runtime = getattr(self, "native_zendure", None)
        selected_id = getattr(runtime, "selected_device_id", None)
        profile_key_for = getattr(runtime, "device_profile_key_for", None)
        if (
            not bool(getattr(runtime, "control_enabled", False))
            or not callable(profile_key_for)
            or not isinstance(selected_id, str)
        ):
            return None

        from .battery_groups import reconcile_group_config

        try:
            config = reconcile_group_config(
                self.entry.options.get(CONF_BATTERY_GROUPS)
            )
        except (TypeError, ValueError):
            return None

        groups = config.get("groups", {})
        if not isinstance(groups, Mapping):
            return None
        for group in groups.values():
            members = group.get("members", ()) if isinstance(group, Mapping) else ()
            if (
                not isinstance(members, (list, tuple))
                or selected_id not in members
                or len(members) < 2
                or group.get("control_enabled") is not True
                or group.get("objective", "near_zero") != "near_zero"
            ):
                continue
            sf800pro_members = []
            for member in members:
                if not isinstance(member, str):
                    continue
                profile_key = profile_key_for(member)
                if profile_key != "SF800Pro":
                    continue
                if get_device_profile(profile_key).as_legacy_mapping().get(
                    "PV_HOUSELOAD_PASSTHROUGH_WAKEUP_ENABLED", False
                ):
                    sf800pro_members.append(member)
            if selected_id in sf800pro_members:
                return selected_id
            if sf800pro_members:
                return sf800pro_members[0]
        return None

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        *,
        clock: Clock | None = None,
        debug_recorder: DebugRecorder | None = None,
        debug_last_package: str | None = None,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.price_currency: PriceCurrency = resolve_price_currency(
            getattr(hass.config, "currency", None)
        )

        if self.price_currency.used_fallback:
            _LOGGER.warning(
                "Home Assistant has no valid system currency; using %s for "
                "Battery SmartFlow AI price units",
                self.price_currency.code,
            )
        self.price_comparison_tolerance = comparison_tolerance(
            price_input_profile(self.price_currency).step
        )

        self.device_profile_key = (
            entry.options.get(CONF_DEVICE_PROFILE)
            or entry.data.get(CONF_DEVICE_PROFILE)
            or DEFAULT_DEVICE_PROFILE
        )

        self._device_profile = get_device_profile(self.device_profile_key)
        self._device_profile_cfg = self._device_profile.as_legacy_mapping()

        self.runtime_settings: dict[str, float] = dict(entry.options)

        raw_forecast_entries = entry.data.get(CONF_PV_FORECAST_CONFIG_ENTRIES, ())
        if isinstance(raw_forecast_entries, str):
            raw_forecast_entries = (raw_forecast_entries,)

        selected_scope = self._selected_energy_scope(entry)
        self._energy_scope = selected_scope
        scoped_pv_entities = tuple(
            dict.fromkeys(
                entity_id
                for source in selected_scope.get("pv_sources", ())
                for entity_id in source.get("power_entities", ())
            )
        )
        if selected_scope:
            raw_forecast_entries = tuple(
                dict.fromkeys(
                    forecast_id
                    for source in selected_scope.get("pv_sources", ())
                    for forecast_id in source.get("forecast_entry_ids", ())
                )
            )
        scoped_grid_mode = selected_scope.get("grid_mode")
        grid_mode = (
            GRID_MODE_KSEM if selected_scope and selected_scope.get("grid_ksem") else
            GRID_MODE_SHELLY_PRO_3EM
            if selected_scope and selected_scope.get("grid_direct_shelly")
            else
            GRID_MODE_SINGLE
            if scoped_grid_mode == ENERGY_GRID_MODE_SIGNED
            else GRID_MODE_SPLIT
            if scoped_grid_mode == ENERGY_GRID_MODE_SPLIT
            else GRID_MODE_NONE
            if selected_scope
            else str(entry.data.get(CONF_GRID_MODE, GRID_MODE_NONE))
        )

        self.entities = SelectedEntities(
            soc=str(entry.data.get(CONF_SOC_ENTITY, "")),
            pv=entry.data.get(CONF_PV_ENTITY),
            pv_entities=scoped_pv_entities,
            native_pv=entry.data.get(CONF_NATIVE_PV_ENTITY),
            pv_forecast_today=(
                entry.data.get(CONF_PV_FORECAST_TODAY_ENTITY)
                if selected_scope and not raw_forecast_entries
                else None
                if selected_scope
                else entry.data.get(CONF_PV_FORECAST_TODAY_ENTITY)
            ),
            pv_forecast_tomorrow=(
                entry.data.get(CONF_PV_FORECAST_TOMORROW_ENTITY)
                if selected_scope and not raw_forecast_entries
                else None
                if selected_scope
                else entry.data.get(CONF_PV_FORECAST_TOMORROW_ENTITY)
            ),
            pv_forecast_config_entries=tuple(
                str(value)
                for value in raw_forecast_entries
                if value
            ),
            battery_ac_power=str(
                entry.options.get(CONF_BATTERY_AC_POWER_ENTITY)
                or entry.data.get(CONF_BATTERY_AC_POWER_ENTITY, "")
            ),
            additional_battery_charge=entry.data.get(CONF_ADDITIONAL_BATTERY_CHARGE_ENTITY),
            additional_battery_discharge=entry.data.get(CONF_ADDITIONAL_BATTERY_DISCHARGE_ENTITY),
            # The legacy price-export field contains an import-price forecast.
            # A scope's export_price_entity is the feed-in tariff instead.
            price_export=entry.data.get(CONF_PRICE_EXPORT_ENTITY),
            price_now=(
                selected_scope.get("price_entity")
                if selected_scope and selected_scope.get("price_entity")
                else entry.data.get(CONF_PRICE_NOW_ENTITY)
            ),
            dynamic_feed_in_price=(
                selected_scope.get("export_price_entity")
                if selected_scope and selected_scope.get("export_price_entity")
                else entry.data.get(CONF_DYNAMIC_FEED_IN_PRICE_ENTITY)
            ),
            ac_mode=str(entry.data.get(CONF_AC_MODE_ENTITY, "")),
            input_limit=str(entry.data.get(CONF_INPUT_LIMIT_ENTITY, "")),
            output_limit=str(entry.data.get(CONF_OUTPUT_LIMIT_ENTITY, "")),
            soc_limit=entry.data.get(CONF_SOC_LIMIT_ENTITY),
            grid_mode=grid_mode,
            grid_power=(
                None if selected_scope else entry.data.get(CONF_GRID_POWER_ENTITY)
            ),
            grid_power_entities=tuple(
                selected_scope.get("grid_power_entities", ()) if selected_scope else ()
            ),
            grid_phase_power_entities=tuple(
                selected_scope.get("grid_phase_power_entities", ())
                if selected_scope
                else ()
            ),
            grid_import=(
                None if selected_scope else entry.data.get(CONF_GRID_IMPORT_ENTITY)
            ),
            grid_import_entities=tuple(
                selected_scope.get("grid_import_entities", ()) if selected_scope else ()
            ),
            grid_export=(
                None if selected_scope else entry.data.get(CONF_GRID_EXPORT_ENTITY)
            ),
            grid_export_entities=tuple(
                selected_scope.get("grid_export_entities", ()) if selected_scope else ()
            ),
            offgrid_power=entry.data.get(CONF_OFFGRID_POWER_ENTITY),
            offgrid_mode=entry.data.get(CONF_OFFGRID_MODE_ENTITY),
            lowest_cell_voltage_entities=tuple(
                entry.options.get(key) for key in LOWEST_CELL_VOLTAGE_CONFIG_KEYS
            ),
        )
        self._shelly_pro_3em_host = str(
            entry.data.get(CONF_SHELLY_PRO_3EM_HOST, "") or ""
        )
        scoped_ksem = selected_scope.get("grid_ksem") if selected_scope else None
        self._ksem_config = dict(scoped_ksem) if scoped_ksem else {
            "host": entry.data.get(CONF_KSEM_HOST, ""),
            "tls": entry.data.get(CONF_KSEM_TLS, False),
            "unit": entry.data.get(CONF_KSEM_UNIT, 1),
        }
        self._shelly_pro_3em_password = str(
            entry.options.get(CONF_SHELLY_PRO_3EM_PASSWORD, "") or ""
        )
        self._shelly_digest = ShellyDigestSession(
            password=self._shelly_pro_3em_password
        )
        self._shelly_3em_host = str(entry.data.get(CONF_SHELLY_3EM_HOST, "") or "")
        self._shelly_3em_password = str(
            entry.options.get(CONF_SHELLY_3EM_PASSWORD, "") or ""
        )
        self._shelly_grid_power_w: float | None = None
        self._shelly_phase_power_w: dict[str, float | None] = {
            "a": None,
            "b": None,
            "c": None,
        }
        self._shelly_last_error: str | None = None
        self._shelly_last_read_at: datetime | None = None
        self._shelly_last_read_duration_s: float | None = None
        self._shelly_poll_in_progress = False
        self._shelly_poll_unsubscribe = None
        self._grid_event_unsubscribe = None
        self._grid_refresh_cancel = None
        self._grid_refresh_pending = False
        self._grid_last_refresh_monotonic: float | None = None
        self._phase_export_urgent_triggers: dict[str, PhaseExportUrgentTrigger] = {}
        self._phase_export_urgent_in_progress = False
        self._phase_export_urgent_retry_cancels: dict[str, Any] = {}
        self._control_cycle_lock = asyncio.Lock()

        self.runtime_mode: dict[str, Any] = {
            "ai_mode": AI_MODE_AUTOMATIC,
            "manual_action": MANUAL_STANDBY,
        }

        self._engine = DecisionEngine()
        self._debug_recorder = debug_recorder or DebugRecorder(
            integration_version=INTEGRATION_VERSION
        )
        self._training_recorder = PassiveTrainingRecorder()
        self._training_store = HomeAssistantStateStore(
            hass,
            version=1,
            key=f"{DOMAIN}_regulation_training_{entry.entry_id}",
        )
        self._training_sessions: list[dict[str, Any]] = []
        self._training_checkpoint_last_at: datetime | None = None
        self._training_last_result = "not_trained"
        self._training_last_evaluation: dict[str, Any] | None = None
        self._training_active_key: dict[str, Any] | None = None
        self._debug_last_package: str | None = debug_last_package
        self._debug_last_error: str | None = None
        self._debug_pending_package: Any | None = None
        self._debug_export_retry_after_monotonic = 0.0
        self._debug_export_in_progress = False
        self._automatic_strategy = AutomaticStrategy()
        self._charge_source_allocator = ChargeSourceAllocator()
        self._full_charge_maintenance = FullChargeMaintenanceRuntime()
        self._energy_accumulator = EnergyAccumulator(
            day_timezone=dt_util.get_default_time_zone()
        )
        self._autarky_accumulator = AutarkyAccumulator(
            day_timezone=dt_util.get_default_time_zone()
        )
        self._economics_engine = EconomicsEngine(
            currency=self.price_currency.code
        )
        
        self._grid_history = GridHistory(
            build_grid_history_config(self._get_active_profile())
        )
        
        self._mode_arbiter = ModeArbiter(
            build_mode_arbiter_config(
                self._get_active_profile(),
                self._device_profile.capabilities,
            )
        )
        
        self._regulation_power_controller = RegulationPowerController(
            build_regulation_power_config(
                self._get_active_profile(),
                capabilities=self._device_profile.capabilities,
                price_step=price_input_profile(self.price_currency).step,
            )
        )
        
        self._device_command_builder = DeviceCommandBuilder()
        self._command_effectiveness_config = CommandEffectivenessConfig()
        self._clock = clock or HomeAssistantClock()
        try:
            self._surplus_loads = configured_surplus_loads(
                entry.options.get(CONF_SURPLUS_LOADS)
            )
            self._surplus_load_config_valid = True
        except ValueError:
            self._surplus_loads = []
            self._surplus_load_config_valid = False
        self._surplus_load_planner = SurplusLoadPlanner(self._surplus_loads)
        self._surplus_loaded_options = dict(entry.options)
        self._surplus_load_control_enabled = (
            entry.options.get(CONF_SURPLUS_LOADS_ENABLED, False) is True
        )
        self._surplus_last_control: dict[str, Any] = {
            "status": "control_disabled",
            "enabled": self._surplus_load_control_enabled,
            "load_count": len(self._surplus_loads),
            "loads": [],
            "measurement": {"status": "idle"},
        }
        self._surplus_measurement_task: asyncio.Task | None = None
        self._surplus_measurement: dict[str, Any] = {"status": "idle"}
        self._external_cooling_controller = ExternalCoolingController(hass)
        self._external_cooling_loaded_options = dict(entry.options)

        self._grid_sensor_gap_grace = GridSensorGapGrace(
            grace_seconds=max(5.0, float(UPDATE_INTERVAL) * 1.5)
        )

        self._state_store = HomeAssistantStateStore(
            hass,
            version=STORE_VERSION,
            key=f"{DOMAIN}.{entry.entry_id}",
        )
        self._group_delivery_monitor = GroupDeliveryMonitor()
        self._group_delivery_caps: dict[str, float] = {}
        self._persist: dict[str, Any] = {
            "runtime_mode": dict(self.runtime_mode),
            "surplus_loads_managed_on": [],

            # last applied setpoints
            "last_set_mode": None,
            "last_set_input_w": None,
            "last_set_output_w": None,
            "prev_discharge_w": 0.0,
            "prev_charge_w": 0.0,

            # basic state
            "power_state": "idle",  # idle|charging|discharging|discharge_waiting_for_import|passthrough
            "emergency_active": False,
            "discharge_blocked_by_soc_min": False,
            "discharge_resume_soc": None,

            # analytics
            "trade_avg_charge_price": None,
            "trade_charged_kwh": 0.0,
            "trade_cycle_below_soc_min": False,
            "trade_soc_min_reset_count": 0,
            "prev_soc": None,
            "soc_accounting_last_accepted_at": None,
            "soc_outlier_pending_soc": None,
            "soc_outlier_pending_count": 0,
            "soc_outlier_status": "not_observed",
            "pending_charge_price_evidence": None,

            "avg_charge_price": None,
            "charged_kwh": 0.0,
            "discharged_kwh": 0.0,
            "profit": 0.0,
            "last_ts": None,
            "economics_energy_state": None,
            "economics_money_state": None,
            "economics_money_day": None,
            "economics_money_year": None,
            "autarky_state": None,
            "native_pv_home_accounting_supported": False,
            "full_charge_maintenance": None,

            # season detection
            "season_mode": "winter",
            "season_counter": 0,

            # cell voltage
            "global_lowest_cell_voltage": None,
            "cell_voltage_status": "disabled",
            "cell_voltage_emergency_active": False,
            "cell_voltage_emergency_started_at": None,
            "cell_voltage_emergency_devices": {},
            "per_system_cell_protection_command_active": {},
            "per_system_maintenance_command_active": {},
            "cell_voltage_discharge_blocked": False,
            "cell_voltage_resume_threshold": None,
            "cell_voltage_post_emergency_discharge_locked": False,
            "cell_voltage_normal_charge_observed": False,
            "cell_voltage_soc_plausibility": "not_available",

            # PV charge debounce / hysteresis
            "pv_charge_start_counter": 0,
            "pv_charge_stop_counter": 0,
            "pv_charge_latched": False,
            
            # Unified display-only status hysteresis.
            "active_status_display_hold_until": None,
            "active_status_display_action": "",
            "active_status_display_mode": "",
            "active_status_display_reason": "",
            "active_status_display_hold_reason": "none",

            # Forecast / reality override
            "forecast_wait_block_counter": 0,

            # V4.1.0 learned charge-window planning
            "learned_load_slots": {},
            "learned_load_last_ts": None,
            "learned_charge_power_samples": [],

            # SF800Pro PV house-load passthrough hysteresis
            "pv_houseload_passthrough_active": False,
            "pv_houseload_passthrough_started_ts": None,
            "pv_houseload_passthrough_export_counter": 0,
            "pv_houseload_passthrough_target_w": 0.0,
            "pv_houseload_passthrough_stop_reason": "none",
            "pv_houseload_passthrough_wakeup_active": False,
            "pv_houseload_passthrough_wakeup_started_ts": None,
            "pv_houseload_passthrough_wakeup_last_attempt_ts": None,
            "pv_houseload_passthrough_wakeup_stop_reason": "none",

            # SF800Pro passthrough output smoothing
            "sf800_passthrough_prev_output_w": 0.0,
            "sf800_passthrough_smoothed_target_w": 0.0,
            
            # V4.2.0 regulation runtime state
            "regulation_last_resolved_mode": "idle",
            "regulation_last_requested_mode": "idle",
            "regulation_last_mode_change_ts": None,
            "regulation_last_command_ts": None,
            "regulation_active_state": "none",
            "regulation_active_state_started_ts": None,
            "regulation_post_load_drop_hold_until": None,
            "regulation_post_output_overshoot_hold_until": None,
            "regulation_pv_charge_latch_started_ts": None,
            "regulation_discharge_latch_started_ts": None,
            "automatic_economic_discharge_source_reason": "",
            "regulation_passthrough_latch_started_ts": None,
            "regulation_skipped_write_reason": "none",

            # V4.3.0-dev6.2:
            # Bounded recovery when the active Number value still looks correct
            # but the battery no longer applies the INPUT/OUTPUT command.
            "command_effectiveness_direction": "none",
            "command_effectiveness_mismatch_cycles": 0,
            "command_effectiveness_retry_count": 0,
            "command_effectiveness_last_retry_at": None,
            "command_effectiveness_status": "inactive",
            "command_effectiveness_reason": "not_evaluated",
            "command_effectiveness_target_w": 0.0,
            "command_effectiveness_measured_w": 0.0,
            "command_effectiveness_retry_forced": False,
            
            # V4.3.0-dev5.6:
            # Strategic AC charge binding with explicit runtime phase.
            "charge_commit_active": False,
            "charge_commit_phase": "waiting",
            "charge_commit_type": "none",
            "charge_commit_source_state": "",
            "charge_commit_reason": "",
            "charge_commit_source_reason": "",
            "charge_commit_target_soc": None,
            "charge_commit_started_at": None,
            "charge_commit_updated_at": None,
            "charge_commit_valid_until": None,

            # Learned/planned charge-window context.
            "charge_commit_optimal_start": None,
            "charge_commit_latest_start": None,
            "charge_commit_deadline": None,
            "charge_commit_acceptable_price_per_kwh": None,

            "charge_commit_requested_power_w": 0.0,
            "charge_commit_allow_pv_blend": True,
            "charge_commit_abort_reason": "none",
            "charge_commit_price_per_kwh": None,

            # V4.3.0-dev5.8.3:
            # Start time of a continuously detected BMS/full-charge stall.
            "charge_commit_bms_stall_started_at": None,

            # debug
            "debug": "init",
        }

        super().__init__(
            hass,
            _LOGGER,
            name="Battery SmartFlow AI",
            update_interval=timedelta(seconds=UPDATE_INTERVAL),
        )

    def grid_event_entity_ids(self) -> tuple[str, ...]:
        """Return configured HA grid-power sources that can trigger a refresh."""

        if self.entities.grid_power_entities or self.entities.grid_phase_power_entities:
            entity_ids = self.entities.grid_power_entities or self.entities.grid_phase_power_entities
        elif self.entities.grid_import_entities or self.entities.grid_export_entities:
            entity_ids = (
                self.entities.grid_import_entities
                + self.entities.grid_export_entities
            )
        elif self.entities.grid_mode == GRID_MODE_SINGLE:
            entity_ids = (self.entities.grid_power,)
        elif self.entities.grid_mode == GRID_MODE_SPLIT:
            entity_ids = (self.entities.grid_import, self.entities.grid_export)
        else:
            # Direct Shelly measurements are polled through their own timer.
            entity_ids = ()
        phase_entities = self._configured_group_phase_entities()
        entity_ids = (*entity_ids, *phase_entities, *self._phase_export_limit_w_by_entity())
        return tuple(dict.fromkeys(str(entity_id) for entity_id in entity_ids if entity_id))

    def _configured_group_phase_entities(self) -> tuple[str, ...]:
        from .battery_groups import reconcile_group_config
        try:
            scope = self._selected_energy_scope(self.entry) or {}
            groups = reconcile_group_config(self.entry.options.get(CONF_BATTERY_GROUPS))["groups"]
        except (TypeError, ValueError):
            return ()
        return tuple(
            entity for group_id in scope.get("group_ids", ())
            for group in (groups.get(group_id, {}),)
            if group.get("control_mode") == "phase_aware" and group.get("phase_source") == "ha"
            for entity in group.get("phase_entities", {}).values() if entity
        )

    def _phase_group_plan(self, group, topology, members, direction, runtime):
        """Build a bounded phase plan from complete, fresh AC measurements."""
        from .phase_export_limit import device_phases
        from .phase_group_control import phase_group_targets

        phases = {device: device_phases(topology, device) for device in members}
        grid = self._group_phase_grid_readings(group)
        samples = {}
        now_utc = dt_util.as_utc(self._clock.utc_now())
        for device, state in runtime.fresh_device_state_map().items():
            if device not in members:
                continue
            readings = (getattr(state, "ac_input_power_w", None),
                        getattr(state, "ac_output_power_w", None))
            if all(
                reading is not None and reading.valid and reading.value is not None
                and reading.observed_at is not None
                and 0 <= (now_utc - dt_util.as_utc(reading.observed_at)).total_seconds()
                <= GROUP_HANDOVER_FLOW_MAX_AGE_SECONDS
                for reading in readings
            ):
                samples[device] = (float(readings[0].value), float(readings[1].value))
        targets = phase_group_targets(grid or {}, samples, phases, direction)
        if targets is None:
            return None
        by_device = {device: next(iter(p)) for device, p in phases.items()}
        config = self._regulation_power_controller.config
        current = sum(sample[1 if direction == "discharge" else 0] for sample in samples.values())
        step = config.discharge_max_step_up if direction == "discharge" else config.charge_max_step_up
        total = sum(targets.values())
        ceiling = current + max(0.0, float(step))
        if total > ceiling and total > 0:
            targets = {phase: value * ceiling / total for phase, value in targets.items()}
        return targets, by_device, grid

    def _group_phase_grid_readings(self, group: Mapping[str, Any]) -> dict[str, float] | None:
        """Read explicitly assigned, fresh signed phase measurements."""
        now = dt_util.as_utc(self._clock.utc_now())
        if group.get("phase_source") in ("shelly_pro_3em", "kostal_ksem"):
            if group.get("phase_source") == "kostal_ksem" and self.entities.grid_mode != GRID_MODE_KSEM:
                return None
            stamp = self._shelly_last_read_at
            if stamp is None:
                return None
            age = (now - dt_util.as_utc(stamp)).total_seconds()
            if not 0 <= age <= GROUP_HANDOVER_FLOW_MAX_AGE_SECONDS:
                return None
            values = dict(zip(("l1", "l2", "l3"), (
                self._shelly_phase_power_w.get("a"),
                self._shelly_phase_power_w.get("b"),
                self._shelly_phase_power_w.get("c"),
            )))
        else:
            values = {}
            for phase, entity in group.get("phase_entities", {}).items():
                state = self.hass.states.get(entity) if entity else None
                stamp = getattr(state, "last_reported", None) or getattr(state, "last_updated", None)
                if stamp is None:
                    continue
                age = (now - dt_util.as_utc(stamp)).total_seconds()
                if 0 <= age <= GROUP_HANDOVER_FLOW_MAX_AGE_SECONDS:
                    values[phase] = _to_float(state.state, None)
        return {phase: float(value) for phase, value in values.items()
                if value is not None and math.isfinite(float(value))} or None

    def async_start_grid_event_refresh(self):
        """Subscribe to meaningful selected-grid updates with bounded refreshes."""

        entity_ids = self.grid_event_entity_ids()
        has_direct_shelly = self.entities.grid_mode in GRID_MODE_DIRECT_METERS
        if not entity_ids and not has_direct_shelly:
            return None

        if entity_ids:
            self._grid_event_unsubscribe = async_track_state_change_event(
                self.hass,
                list(entity_ids),
                self._handle_grid_state_change,
            )
        if has_direct_shelly:
            self._shelly_poll_unsubscribe = async_track_time_interval(
                self.hass,
                self._async_poll_shelly_grid_power,
                timedelta(seconds=DIRECT_SHELLY_POLL_INTERVAL_S),
            )

        def _unsubscribe() -> None:
            if self._grid_event_unsubscribe is not None:
                self._grid_event_unsubscribe()
                self._grid_event_unsubscribe = None
            if self._shelly_poll_unsubscribe is not None:
                self._shelly_poll_unsubscribe()
                self._shelly_poll_unsubscribe = None
            if self._grid_refresh_cancel is not None:
                self._grid_refresh_cancel()
                self._grid_refresh_cancel = None
            for cancel in self._phase_export_urgent_retry_cancels.values():
                cancel()
            self._phase_export_urgent_retry_cancels.clear()
            self._grid_refresh_pending = False

        return _unsubscribe

    @callback
    def _handle_grid_state_change(self, event) -> None:
        """Queue a regulation refresh only when a selected grid value changes."""

        data = getattr(event, "data", {})
        self._grid_event_observed_at = self._clock.utc_now()
        old_state = data.get("old_state")
        new_state = data.get("new_state")
        if self._phase_export_urgent_refresh_due(
            data.get("entity_id"),
            power_to_watts(
                getattr(new_state, "state", None),
                (getattr(new_state, "attributes", None) or {}).get(
                    "unit_of_measurement"
                ),
            ),
            reading_at=getattr(new_state, "last_changed", None),
        ):
            # Schedule on the event loop like _flush_grid_event_refresh.
            self.hass.add_job(
                self._async_phase_export_urgent_refresh, str(data.get("entity_id"))
            )
            return
        if not grid_value_changed(
            getattr(old_state, "state", None),
            getattr(new_state, "state", None),
        ):
            return
        self._queue_grid_event_refresh()

    def _phase_export_limit_w_by_entity(self) -> dict[str, float]:
        """Return the export limit of every configured phase power sensor."""

        limits: dict[str, float] = {}
        configs, _ = self._phase_export_limit_configs()
        for config in configs:
            entity_id = config.get("power_entity")
            limit_w = _to_float(config.get("limit_w"), None)
            if entity_id and limit_w is not None:
                limits[str(entity_id)] = float(limit_w)
        return limits

    def _phase_export_urgent_refresh_due(
        self, entity_id: Any, raw_state: Any, *, reading_at: Any = None
    ) -> bool:
        """Return whether this phase reading needs a control cycle right now."""

        if (
            not entity_id
            or self._phase_export_urgent_in_progress
            or getattr(self, "_control_cycle_running", False)
        ):
            return False
        limit_w = self._phase_export_limit_w_by_entity().get(str(entity_id))
        if limit_w is None:
            return False
        if reading_at is not None:
            try:
                reading_age_s = (
                    dt_util.as_utc(self._clock.utc_now()) - dt_util.as_utc(reading_at)
                ).total_seconds()
            except (TypeError, ValueError):
                return False
            if not 0 <= reading_age_s <= PHASE_SENSOR_MAX_AGE_S:
                return False
        trigger = self._phase_export_urgent_triggers.setdefault(
            str(entity_id), PhaseExportUrgentTrigger()
        )
        due = trigger.should_refresh(
            now_s=self._clock.monotonic(),
            phase_power_w=raw_state,
            limit_w=limit_w,
            last_output_w=max(
                _to_float(self._persist.get("last_set_output_w"), 0.0) or 0.0,
                sum(
                    _to_float(value, 0.0) or 0.0
                    for value in getattr(
                        self, "_phase_export_group_outputs", {}
                    ).values()
                ),
            ),
        )
        retry_after_s = getattr(trigger, "retry_after_s", None)
        retry_cancels = self._phase_export_urgent_retry_cancels
        if due:
            cancel = retry_cancels.pop(str(entity_id), None)
            if cancel is not None:
                cancel()
        elif retry_after_s is not None:
            self._schedule_phase_export_urgent_retry(str(entity_id), retry_after_s)
        return due

    def _schedule_phase_export_urgent_retry(
        self, entity_id: str, delay_s: float
    ) -> None:
        """Look at a phase reading again once the urgent interval is over.

        A meter that only reports changes sends nothing while the export
        stays above the limit, so without this the violation would wait for
        the next regular cycle.
        """

        retry_cancels = self._phase_export_urgent_retry_cancels
        if retry_cancels.get(entity_id) is not None:
            return

        @callback
        def _retry(_now) -> None:
            retry_cancels.pop(entity_id, None)
            state = self.hass.states.get(entity_id)
            if state is None:
                return
            reading_at = getattr(state, "last_changed", None)
            if self._phase_export_urgent_refresh_due(
                entity_id,
                power_to_watts(
                    getattr(state, "state", None),
                    (getattr(state, "attributes", None) or {}).get(
                        "unit_of_measurement"
                    ),
                ),
                reading_at=reading_at,
            ):
                self.hass.add_job(self._async_phase_export_urgent_refresh, entity_id)

        retry_cancels[entity_id] = async_call_later(
            self.hass, max(0.05, float(delay_s)), _retry
        )

    async def _async_phase_export_urgent_refresh(self, entity_id: str | None = None) -> None:
        """Run one control cycle now, without the request-refresh cooldown.

        ``async_request_refresh`` is debounced by Home Assistant (10 s
        cooldown), so a load drop on the limited phase could stay unanswered
        for a full cycle while the device keeps exporting.
        """

        if self._phase_export_urgent_in_progress or getattr(self, "_control_cycle_running", False):
            if entity_id:
                self._schedule_phase_export_urgent_retry(entity_id, 0.25)
            return
        self._phase_export_urgent_in_progress = True
        try:
            await self.async_refresh()
        finally:
            self._phase_export_urgent_in_progress = False

    @callback
    def _flush_grid_event_refresh(self, _now) -> None:
        """Run one coalesced refresh for the latest grid reading."""

        self._grid_refresh_cancel = None
        if not self._grid_refresh_pending:
            return
        self._grid_refresh_pending = False
        self._grid_last_refresh_monotonic = self._clock.monotonic()
        # Schedule the refresh coroutine on Home Assistant's event loop.
        self.hass.add_job(self.async_request_refresh)

    async def async_initialize_direct_shelly_grid(self) -> None:
        """Acquire one initial Shelly sample before the first regulation cycle."""

        if self.entities.grid_mode in GRID_MODE_DIRECT_METERS:
            await self._async_refresh_shelly_grid_power()

    async def _async_poll_shelly_grid_power(self, _now=None) -> None:
        """Poll the local Shelly independently from the main 10-second cycle."""

        if self._shelly_poll_in_progress:
            return
        self._shelly_poll_in_progress = True
        previous_value = self._shelly_grid_power_w
        try:
            await self._async_refresh_shelly_grid_power()
        finally:
            self._shelly_poll_in_progress = False

        if (
            previous_value is not None and self._shelly_grid_power_w is None
        ) or grid_value_changed(previous_value, self._shelly_grid_power_w):
            self._queue_grid_event_refresh()

    def _queue_grid_event_refresh(self) -> None:
        """Queue one bounded control refresh after a new grid measurement."""

        self._grid_refresh_pending = True
        if self._grid_refresh_cancel is not None:
            return

        delay = grid_refresh_delay(
            now_monotonic=self._clock.monotonic(),
            last_refresh_monotonic=self._grid_last_refresh_monotonic,
            min_interval_s=GRID_EVENT_REFRESH_MIN_INTERVAL_S,
        )
        self._grid_refresh_cancel = async_call_later(
            self.hass,
            delay,
            self._flush_grid_event_refresh,
        )

    async def _load(self) -> None:
        load_result = await self._state_store.load()
        if load_result.usable:
            migration = self.entry.data.get("v5_migration", {})
            confirmed_native_id = (
                migration.get("native_candidate_id")
                if isinstance(migration, dict)
                and migration.get("binding_state") == "confirmed"
                else None
            )
            loaded_data = migrate_persisted_v47_state(
                load_result.data,
                legacy_system_id=f"config_entry:{self.entry.entry_id}",
                native_candidate_id=confirmed_native_id,
            )
            migrate_legacy_price_fields(loaded_data)
            self._persist.update(loaded_data)
            if hasattr(self.native_zendure, "restore_statistics"):
                self.native_zendure.restore_statistics(
                    self._persist.get("native_energy_statistics")
                )
            invalid_maintenance = self._full_charge_maintenance.restore(
                self._persist.get("full_charge_maintenance")
            )
            if invalid_maintenance:
                _LOGGER.warning(
                    "Skipped invalid full-charge maintenance records: %s",
                    ", ".join(invalid_maintenance),
                )

            # V4.2.2:
            # Normalize old persisted extreme values. Previous versions could let
            # season_counter grow indefinitely, e.g. -167000, effectively pinning
            # Automatic mode to winter for a very long time.
            self._persist["season_counter"] = _clamp_season_counter(
                self._persist.get("season_counter", 0)
            )

            if "runtime_mode" in loaded_data and isinstance(
                loaded_data["runtime_mode"], dict
            ):
                self.runtime_mode.update(loaded_data["runtime_mode"])
                
            self.runtime_mode["ai_mode"] = normalize_ai_mode(
                self.runtime_mode.get("ai_mode")
            )

            for legacy_key in (
                "pv_surplus_display_hold_until",
                "pv_surplus_display_hold_reason",
                "sf800_pv_charge_latched",
                "sf800_pv_charge_started_ts",
                "sf800_pv_charge_stop_counter",
                "sf800_mode_arbiter_state",
                "sf800_mode_arbiter_reason",
            ):
                self._persist.pop(legacy_key, None)

            self._energy_accumulator = EnergyAccumulator.from_state(
                self._persist.get("economics_energy_state"),
                day_timezone=dt_util.get_default_time_zone(),
            )
            self._autarky_accumulator = AutarkyAccumulator.from_state(
                self._persist.get("autarky_state"),
                day_timezone=dt_util.get_default_time_zone(),
            )
            self._economics_engine = EconomicsEngine.from_state(
                self._persist.get("economics_money_state"),
                currency=self.price_currency.code,
            )
            money_state = self._persist.get("economics_money_state")
            has_native_pv_energy = (
                isinstance(money_state, Mapping)
                and isinstance(money_state.get("daily"), Mapping)
                and isinstance(money_state.get("year_to_date"), Mapping)
                and isinstance(money_state.get("total"), Mapping)
                and "native_pv_to_home_kwh" in money_state["daily"]
                and "native_pv_to_home_kwh" in money_state["year_to_date"]
                and "native_pv_to_home_kwh" in money_state["total"]
            )
            if not has_native_pv_energy:
                try:
                    energy_snapshot = self._energy_accumulator.snapshot()
                    self._economics_engine.seed_native_pv_to_home_energy(
                        daily_kwh=energy_snapshot.daily.native_pv_to_home_kwh,
                        year_to_date_kwh=(
                            energy_snapshot.year_to_date.native_pv_to_home_kwh
                        ),
                        total_kwh=energy_snapshot.total.native_pv_to_home_kwh,
                    )
                except RuntimeError:
                    pass
        elif load_result.error:
            _LOGGER.warning(
                "Persistent state load skipped (%s): %s",
                load_result.status,
                load_result.error,
            )

    async def _save(self) -> None:
        self._persist["runtime_mode"] = dict(self.runtime_mode)
        if hasattr(self.native_zendure, "statistics_state"):
            self._persist["native_energy_statistics"] = (
                self.native_zendure.statistics_state()
            )
        self._persist["full_charge_maintenance"] = (
            self._full_charge_maintenance.persisted_state()
        )
        save_result = await self._state_store.save(self._persist)
        if not save_result.saved:
            _LOGGER.warning(
                "Persistent state save failed (%s): %s",
                save_result.status,
                save_result.error or "unknown error",
            )

    def group_soc_bounds(self, group_id):
        """Resolve group settings, retaining the instance settings as defaults."""
        from .group_health import CONF_GROUP_SOC_LIMITS, group_soc_limits

        return group_soc_limits(
            self.entry.options.get(CONF_GROUP_SOC_LIMITS), group_id,
            self._get_setting(SETTING_SOC_MIN, DEFAULT_SOC_MIN),
            self._get_setting(SETTING_SOC_MAX, DEFAULT_SOC_MAX),
        )

    def _selected_soc_bounds(self, default_min, default_max):
        """Apply group limits only to the explicitly controlled selected group."""
        from .battery_groups import reconcile_group_config
        from .group_health import CONF_GROUP_SOC_LIMITS, selected_group_soc_limits

        selected = getattr(getattr(self, "native_zendure", None), "selected_device_id", None)
        try:
            groups = reconcile_group_config(self.entry.options.get(CONF_BATTERY_GROUPS))["groups"]
        except (TypeError, ValueError):
            return default_min, default_max
        return selected_group_soc_limits(
            groups, selected, self.entry.options.get(CONF_GROUP_SOC_LIMITS),
            default_min, default_max,
        )

    def _group_system_metrics(self) -> dict[str, Any]:
        """Build read-only group totals using system-level native measurements."""
        from .battery_groups import reconcile_group_config
        from .group_system_metrics import group_system_metrics
        from .group_health import group_health_metrics, group_system_temperature

        try:
            groups = reconcile_group_config(self.entry.options.get(CONF_BATTERY_GROUPS))["groups"]
        except (TypeError, ValueError):
            return {}
        if not groups:
            return {}
        native_overviews = getattr(self.native_zendure, "group_system_overviews", None)
        systems = native_overviews() if callable(native_overviews) else {}
        health_reader = getattr(self.native_zendure, "group_health_readings", None)
        health = health_reader() if callable(health_reader) else {}
        ledgers = self._persist.setdefault("group_system_energy_ledgers", {})
        if not isinstance(ledgers, dict):
            ledgers = self._persist["group_system_energy_ledgers"] = {}
        for group_id in tuple(ledgers):
            if group_id not in groups:
                del ledgers[group_id]
        result = {}
        for group_id, group in groups.items():
            ledger = ledgers.setdefault(group_id, {})
            if not isinstance(ledger, dict):
                ledger = ledgers[group_id] = {}
            result[group_id] = group_system_metrics(group["members"], systems, ledger)
            result[group_id].update(group_health_metrics(group["members"], health))
            temperature, temperature_details = group_system_temperature(
                group["members"], systems, now=self._clock.utc_now()
            )
            result[group_id]["system_max_temperature_c"] = temperature
            result[group_id]["system_temperature_details"] = temperature_details
        return result
        
    def _charge_pricing_reason(self, decision_reason: str | None) -> str:
        """Return the reason that should be used for charge price attribution.

        During an active AC-Ladebindung the public decision reason becomes
        charge_commit_active. For price/source attribution we still need the
        original AC charge reason, e.g. valley_opportunity_charge.
        """
        reason = str(decision_reason or "idle")

        if reason == "charge_commit_active":
            source_reason = str(
                self._persist.get("charge_commit_source_reason", "") or ""
            )
            if source_reason:
                return source_reason

        return reason
        
    def _charge_commit_type_for_reason(self, reason: str) -> str:
        """Return the V4.3 charge commit type for a DecisionResult reason."""
        if reason in CHARGE_COMMIT_PLANNING_REASONS:
            return "planning"
        if reason in CHARGE_COMMIT_LEARNED_REASONS:
            return "learned"
        if reason == "very_cheap_force_charge":
            return "very_cheap"
        if reason in {
            "valley_boost_charge",
            "valley_boost_charge_mixed_forecast",
        }:
            return "valley"
        if reason in {
            "valley_opportunity_charge",
            "valley_opportunity_charge_mixed_forecast",
        }:
            return "opportunity"
        if reason in CHARGE_COMMIT_RESERVE_REASONS:
            return "reserve"
        return "none"


    def _charge_commit_source_state_for_type(self, commit_type: str) -> str:
        if commit_type == "planning":
            return "ac_charge_planned"
        if commit_type == "learned":
            return "ac_charge_learned"
        if commit_type in ("very_cheap", "valley", "opportunity"):
            return "ac_charge_price"
        if commit_type == "reserve":
            return "ac_charge_reserve"
        return ""


    def _parse_commit_dt(self, value: Any) -> datetime | None:
        if not value:
            return None
        try:
            parsed = dt_util.parse_datetime(str(value))
            if parsed is None:
                return None
            return dt_util.as_utc(parsed)
        except Exception:
            return None


    def _commit_dt_to_store(self, value: datetime | None) -> str | None:
        """Store charge commit timestamps in local HA time for diagnostics.

        Internally parsed values are normalized back to UTC when needed.
        The stored string is primarily shown in diagnostic sensors, so local
        Home Assistant time is easier to read than raw UTC.
        """
        if value is None:
            return None
        try:
            local_value = dt_util.as_local(value)
            return local_value.replace(microsecond=0).isoformat(timespec="seconds")
        except Exception:
            return None


    def _get_charge_commit(self) -> ChargeCommitState:
        return ChargeCommitState(
            active=bool(
                self._persist.get(
                    "charge_commit_active",
                    False,
                )
            ),
            phase=str(
                self._persist.get(
                    "charge_commit_phase",
                    "waiting",
                )
                or "waiting"
            ),
            commit_type=str(
                self._persist.get(
                    "charge_commit_type",
                    "none",
                )
                or "none"
            ),
            source_state=str(
                self._persist.get(
                    "charge_commit_source_state",
                    "",
                )
                or ""
            ),
            source_reason=str(
                self._persist.get(
                    "charge_commit_source_reason",
                    "",
                )
                or ""
            ),
            strategic_reason=str(
                self._persist.get(
                    "charge_commit_reason",
                    "",
                )
                or ""
            ),
            target_soc=_to_float(
                self._persist.get(
                    "charge_commit_target_soc",
                ),
                None,
            ),
            started_at=self._parse_commit_dt(
                self._persist.get(
                    "charge_commit_started_at",
                )
            ),
            updated_at=self._parse_commit_dt(
                self._persist.get(
                    "charge_commit_updated_at",
                )
            ),
            valid_until=self._parse_commit_dt(
                self._persist.get(
                    "charge_commit_valid_until",
                )
            ),
            optimal_start=self._parse_commit_dt(
                self._persist.get(
                    "charge_commit_optimal_start",
                )
            ),
            latest_start=self._parse_commit_dt(
                self._persist.get(
                    "charge_commit_latest_start",
                )
            ),
            deadline=self._parse_commit_dt(
                self._persist.get(
                    "charge_commit_deadline",
                )
            ),
            acceptable_price_per_kwh=_to_float(
                self._persist.get(
                    "charge_commit_acceptable_price_per_kwh",
                ),
                None,
            ),
            requested_power_w=_to_float(
                self._persist.get(
                    "charge_commit_requested_power_w",
                ),
                0.0,
            ),
            allow_pv_blend=bool(
                self._persist.get(
                    "charge_commit_allow_pv_blend",
                    True,
                )
            ),
            abort_reason=str(
                self._persist.get(
                    "charge_commit_abort_reason",
                    "none",
                )
                or "none"
            ),
        )


    def _store_charge_commit(
        self,
        commit: ChargeCommitState,
    ) -> None:
        self._persist["charge_commit_active"] = bool(
            commit.active
        )
        self._persist["charge_commit_phase"] = str(
            commit.phase or "waiting"
        )
        self._persist["charge_commit_type"] = str(
            commit.commit_type or "none"
        )
        self._persist["charge_commit_source_state"] = str(
            commit.source_state or ""
        )
        self._persist["charge_commit_reason"] = str(
            commit.strategic_reason or ""
        )
        self._persist["charge_commit_source_reason"] = str(
            commit.source_reason or ""
        )
        self._persist["charge_commit_target_soc"] = (
            commit.target_soc
        )

        self._persist["charge_commit_started_at"] = (
            self._commit_dt_to_store(
                commit.started_at
            )
        )
        self._persist["charge_commit_updated_at"] = (
            self._commit_dt_to_store(
                commit.updated_at
            )
        )
        self._persist["charge_commit_valid_until"] = (
            self._commit_dt_to_store(
                commit.valid_until
            )
        )

        self._persist["charge_commit_optimal_start"] = (
            self._commit_dt_to_store(
                commit.optimal_start
            )
        )
        self._persist["charge_commit_latest_start"] = (
            self._commit_dt_to_store(
                commit.latest_start
            )
        )
        self._persist["charge_commit_deadline"] = (
            self._commit_dt_to_store(
                commit.deadline
            )
        )

        self._persist[
            "charge_commit_acceptable_price_per_kwh"
        ] = commit.acceptable_price_per_kwh

        self._persist["charge_commit_requested_power_w"] = float(
            commit.requested_power_w or 0.0
        )
        self._persist["charge_commit_allow_pv_blend"] = bool(
            commit.allow_pv_blend
        )
        self._persist["charge_commit_abort_reason"] = str(
            commit.abort_reason or "none"
        )


    def _clear_charge_commit(
        self,
        abort_reason: str = "none",
        *,
        completed: bool = False,
    ) -> None:
        self._persist["charge_commit_active"] = False
        self._persist["charge_commit_phase"] = (
            "completed"
            if completed
            else "aborted"
            if abort_reason != "none"
            else "waiting"
        )

        self._persist["charge_commit_type"] = "none"
        self._persist["charge_commit_source_state"] = ""
        self._persist["charge_commit_reason"] = ""
        self._persist["charge_commit_source_reason"] = ""
        self._persist["charge_commit_target_soc"] = None
        self._persist["charge_commit_started_at"] = None
        self._persist["charge_commit_updated_at"] = None
        self._persist["charge_commit_valid_until"] = None

        self._persist["charge_commit_optimal_start"] = None
        self._persist["charge_commit_latest_start"] = None
        self._persist["charge_commit_deadline"] = None
        self._persist[
            "charge_commit_acceptable_price_per_kwh"
        ] = None

        self._persist["charge_commit_requested_power_w"] = 0.0
        self._persist["charge_commit_allow_pv_blend"] = True
        self._persist["charge_commit_abort_reason"] = str(
            abort_reason or "none"
        )
        self._persist["charge_commit_price_per_kwh"] = None
        self._persist["charge_commit_bms_stall_started_at"] = None


    def _price_commit_valid_until(
        self,
        now: datetime,
        commit_type: str,
    ) -> datetime | None:
        """Return optional validity timeout for AC-Ladebindungen.

        V4.3.0-dev2.2:
        Do not end price/opportunity charge bindings by a fixed timeout.

        A fixed 20-minute timeout can wrongly cancel an active AC-Ladebindung even
        when the current price is still good or even lower than at start. Until a
        real price-condition check is implemented, price-based AC-Ladebindungen are
        held until target SoC, protection, blocker or manual abort.
        """
        return None


    def _strategic_ac_charge_price_conflict(
        self,
        *,
        reason: str,
        price_now: float | None,
        effective_discharge_threshold: float | None,
        very_expensive_threshold: float | None,
        acceptable_charge_price_per_kwh: float | None = None,
    ) -> bool:
        """Return whether a strategic AC charge conflicts with discharge economics.

        Learned planning can optimize across future price slots, but its active
        and forced start reasons must still yield when the current price is
        already in the effective discharge range. Optional peak-reserve charging
        keeps the same guard against both configured and economic discharge.
        """

        if reason in CHARGE_COMMIT_RESERVE_REASONS:
            return strategic_reserve_price_conflict(
                reason=reason,
                price_now=price_now,
                effective_discharge_threshold=(
                    effective_discharge_threshold
                ),
                very_expensive_threshold=very_expensive_threshold,
                tolerance=float(self.price_comparison_tolerance),
            )

        return learned_charge_price_conflict(
            reason=reason,
            price_now=price_now,
            effective_discharge_threshold=effective_discharge_threshold,
            very_expensive_threshold=very_expensive_threshold,
            tolerance=float(self.price_comparison_tolerance),
            acceptable_charge_price_per_kwh=acceptable_charge_price_per_kwh,
        )


    def _strategic_ac_charge_blocked_decision(
        self,
        decision: DecisionResult,
    ) -> DecisionResult:
        """Return an idle decision when a learned charge hits the price guard."""
        return DecisionResult(
            action="idle",
            ac_mode="output",
            charge_w=0.0,
            discharge_w=0.0,
            reason="strategic_ac_charge_blocked_price_conflict",
            target_soc=decision.target_soc,
            current_peak_threshold=decision.current_peak_threshold,
            current_valley_threshold=decision.current_valley_threshold,
            economic_discharge_threshold=(
                decision.economic_discharge_threshold
            ),
            effective_discharge_threshold=(
                decision.effective_discharge_threshold
            ),
        )


    def _charge_commit_abort_reason(
        self,
        *,
        commit: ChargeCommitState,
        now: datetime,
        soc: float,
        soc_max: float,
        ai_mode: str,
        manual_action: str,
        additional_battery_discharge_w: float,
        offgrid_load_active: bool,
        cell_voltage_emergency_active: bool,
        price_now: float | None,
        effective_discharge_threshold: float | None,
        very_expensive_threshold: float | None,
        automatic_peak_reserve_allowed: bool,
        battery_charge_w: float,
        learned_charge_plan: Any | None,
    ) -> str:
        if not commit.active:
            return "none"

        if ai_mode == AI_MODE_SUMMER:
            return "autarky_mode_selected"

        if ai_mode == AI_MODE_MANUAL:
            return "manual_mode_selected"

        if bool(cell_voltage_emergency_active):
            return "protection_cutoff"

        if float(additional_battery_discharge_w or 0.0) > 50.0:
            return "additional_battery_discharging_blocks_charge"

        target_soc = commit.target_soc
        if target_soc is None:
            target_soc = float(soc_max)

        effective_target_soc = min(float(target_soc), float(soc_max))

        # Target completion is authoritative even if this same SoC update also
        # withdraws the hysteresis permission that originally allowed reserve.
        if float(soc) >= effective_target_soc - 0.2:
            if effective_target_soc >= float(soc_max) - 0.2:
                return "max_soc_reached"
            return "target_soc_reached"

        peak_reserve_abort_reason = automatic_peak_reserve_abort_reason(
            commit=commit,
            automatic_peak_reserve_allowed=(
                automatic_peak_reserve_allowed
            ),
        )
        if peak_reserve_abort_reason is not None:
            return peak_reserve_abort_reason

        # A falling live need must not replace an active binding's target SoC.
        # Only legacy targetless bindings retain the zero-need fail-safe.
        if learned_plan_may_complete_active_commit(
            commit=commit,
            learned_charge_plan=learned_charge_plan,
        ):
            return "learned_charge_no_longer_needed"

        # V4.3.0-dev8:
        # A continuously used island socket is an independent device path.
        # Its load must neither abort nor pause a valid AC charge binding.

        if self._strategic_ac_charge_price_conflict(
            reason=str(commit.source_reason or ""),
            price_now=price_now,
            effective_discharge_threshold=effective_discharge_threshold,
            very_expensive_threshold=very_expensive_threshold,
            acceptable_charge_price_per_kwh=(
                commit.acceptable_price_per_kwh
                if str(commit.commit_type or "") == "learned"
                else None
            ),
        ):
            return "price_condition_lost"
            
        # V4.3.0-dev5.8.4:
        # Once an active charge is practically complete, do not keep buying expensive
        # grid energy while the same energy could already be discharged profitably.
        #
        # This is deliberately narrow:
        # - waiting bindings are harmless since Dev5.8.1 and remain alive
        # - forced bindings must still reach their required energy target
        # - only near-full targets participate, so lower learned targets cannot
        #   repeatedly complete and immediately recreate themselves
        current_price = _to_float(price_now, None)
        discharge_threshold = _to_float(
            effective_discharge_threshold,
            None,
        )

        target_gap = max(
            0.0,
            float(effective_target_soc) - float(soc),
        )

        target_is_near_max = bool(
            float(effective_target_soc)
            >= (
                float(soc_max)
                - CHARGE_COMMIT_DISCHARGE_WINDOW_TARGET_GAP_PCT
            )
        )

        profitable_discharge_window = bool(
            current_price is not None
            and discharge_threshold is not None
            and float(discharge_threshold) > 0.0
            and float(current_price) >= float(discharge_threshold)
        )

        if (
            str(commit.phase or "") == "active"
            and target_is_near_max
            and target_gap
            <= CHARGE_COMMIT_DISCHARGE_WINDOW_TARGET_GAP_PCT
            and profitable_discharge_window
        ):
            return "target_nearly_reached_discharge_window"
            
        # V4.3.0-dev5.8.3:
        # Some batteries stop accepting AC charge shortly before the reported SoC
        # reaches the requested target. Without an escape hatch the charge binding
        # would keep INPUT active indefinitely.
        #
        # Only treat this as an effectively completed target when:
        # - the binding is really active/forced, never while merely waiting
        # - less than 3 percentage points remain
        # - the binding is still requesting meaningful charge power
        # - the configured battery AC-power sensor is valid
        # - measured battery charge stays <= 25 W continuously for 5 minutes
        target_gap = max(
            0.0,
            float(effective_target_soc) - float(soc),
        )

        battery_power_sensor_valid = (
            _to_float(
                self._state(self.entities.battery_ac_power),
                None,
            )
            is not None
        )

        bms_stall_candidate = bool(
            str(commit.phase or "") in ("active", "forced")
            and float(effective_target_soc) >= (
                float(soc_max) - CHARGE_COMMIT_BMS_STALL_TARGET_GAP_PCT
            )
            and target_gap <= CHARGE_COMMIT_BMS_STALL_TARGET_GAP_PCT
            and float(commit.requested_power_w or 0.0) > 50.0
            and battery_power_sensor_valid
            and float(battery_charge_w or 0.0)
            <= CHARGE_COMMIT_BMS_STALL_MAX_CHARGE_W
        )

        if bms_stall_candidate:
            stall_started_at = self._parse_commit_dt(
                self._persist.get(
                    "charge_commit_bms_stall_started_at"
                )
            )

            if stall_started_at is None:
                self._persist[
                    "charge_commit_bms_stall_started_at"
                ] = dt_util.as_utc(now).isoformat()

            else:
                stall_seconds = max(
                    0.0,
                    (
                        dt_util.as_utc(now)
                        - dt_util.as_utc(stall_started_at)
                    ).total_seconds(),
                )

                if stall_seconds >= CHARGE_COMMIT_BMS_STALL_SECONDS:
                    return "target_unreachable_battery_full"

        else:
            # Any meaningful charge recovery, larger target gap, waiting phase or
            # invalid sensor immediately cancels the pending full-BMS detection.
            self._persist["charge_commit_bms_stall_started_at"] = None

        # V4.3.0-dev5.8.5:
        # A learned charge binding exists to provide the required energy by its
        # planning deadline. Once that deadline has passed, the old binding no
        # longer has a valid strategic purpose and must not keep INPUT active.
        #
        # The stored deadline belongs to the original binding snapshot and is not
        # refreshed by later learned-plan recalculations.
        if (
            commit.deadline is not None
            and dt_util.as_utc(now) >= dt_util.as_utc(commit.deadline)
        ):
            return "deadline_passed"

        return "none"


    def _committed_charge_decision(
        self,
        *,
        base_decision: DecisionResult,
        commit: ChargeCommitState,
        max_charge_w: float,
    ) -> DecisionResult:
        requested_power = float(commit.requested_power_w or 0.0)
        if requested_power <= 0.0:
            requested_power = float(base_decision.charge_w or 0.0)
        if requested_power <= 0.0:
            requested_power = float(max_charge_w)

        requested_power = max(0.0, min(float(requested_power), float(max_charge_w)))

        return DecisionResult(
            action="charge",
            ac_mode="input",
            charge_w=requested_power,
            discharge_w=0.0,
            reason="charge_commit_active",
            target_soc=commit.target_soc,
            current_peak_threshold=base_decision.current_peak_threshold,
            current_valley_threshold=base_decision.current_valley_threshold,
            economic_discharge_threshold=base_decision.economic_discharge_threshold,
            effective_discharge_threshold=base_decision.effective_discharge_threshold,
        )
        
        
    def _waiting_charge_commit_decision(
        self,
        *,
        base_decision: DecisionResult,
        commit: ChargeCommitState,
    ) -> DecisionResult:
        """Keep a charge binding alive without reserving the whole system.

        A waiting or yielded AC charge binding only postpones its own grid charging.
        It must not suppress profitable discharge, PV passthrough or a real
        emergency charge.

        The binding itself remains active and may resume when its price
        condition is reached again.
        """

        action = str(base_decision.action or "")
        reason = str(base_decision.reason or "")

        # Real PV surplus may continue charging while the learned AC part waits.
        if (
            reason == "pv_surplus_charge"
            and action == "charge"
            and str(base_decision.ac_mode or "") == "input"
            and float(base_decision.charge_w or 0.0) > 0.0
        ):
            return base_decision

        # A waiting future charge must never suppress an emergency charge.
        if action == "emergency":
            return base_decision

        # Economic discharge and technical passthrough remain independent from
        # the waiting AC charge binding.
        if (
            action in ("discharge", "passthrough")
            and str(base_decision.ac_mode or "") == "output"
            and float(base_decision.discharge_w or 0.0) > 0.0
        ):
            return base_decision

        if str(commit.phase or "") == "yielded":
            return DecisionResult(
                action="idle",
                ac_mode="output",
                charge_w=0.0,
                discharge_w=0.0,
                reason="charge_commit_waiting_price",
                target_soc=commit.target_soc,
                current_peak_threshold=base_decision.current_peak_threshold,
                current_valley_threshold=base_decision.current_valley_threshold,
                economic_discharge_threshold=(
                    base_decision.economic_discharge_threshold
                ),
                effective_discharge_threshold=(
                    base_decision.effective_discharge_threshold
                ),
            )

        # Other AC/grid charge decisions stay postponed while the learned binding
        # is explicitly waiting for its original price condition.
        return DecisionResult(
            action="idle",
            ac_mode="output",
            charge_w=0.0,
            discharge_w=0.0,
            reason="charge_commit_waiting_price",
            target_soc=commit.target_soc,
            current_peak_threshold=(
                base_decision.current_peak_threshold
            ),
            current_valley_threshold=(
                base_decision.current_valley_threshold
            ),
            economic_discharge_threshold=(
                base_decision.economic_discharge_threshold
            ),
            effective_discharge_threshold=(
                base_decision.effective_discharge_threshold
            ),
        )
        
        
    def _learned_commit_plan_values(
        self,
        learned_charge_plan: Any | None,
    ) -> tuple[
        datetime | None,
        datetime | None,
        datetime | None,
        float | None,
    ]:
        """Extract learned planning data for an AC charge binding."""

        if learned_charge_plan is None:
            return None, None, None, None

        optimal_start = getattr(
            learned_charge_plan,
            "optimal_charge_start",
            None,
        )
        latest_start = getattr(
            learned_charge_plan,
            "latest_charge_start",
            None,
        )
        deadline = getattr(
            learned_charge_plan,
            "planning_deadline",
            None,
        )
        acceptable_price = _to_float(
            getattr(
                learned_charge_plan,
                "acceptable_charge_price_per_kwh",
                None,
            ),
            None,
        )

        try:
            optimal_start = (
                dt_util.as_utc(optimal_start)
                if optimal_start is not None
                else None
            )
        except Exception:
            optimal_start = None

        try:
            latest_start = (
                dt_util.as_utc(latest_start)
                if latest_start is not None
                else None
            )
        except Exception:
            latest_start = None

        try:
            deadline = (
                dt_util.as_utc(deadline)
                if deadline is not None
                else None
            )
        except Exception:
            deadline = None

        return (
            optimal_start,
            latest_start,
            deadline,
            acceptable_price,
        )


    def _apply_charge_commit(
        self,
        *,
        now: datetime,
        decision: DecisionResult,
        learned_charge_plan: Any | None,
        soc: float,
        soc_max: float,
        max_charge_w: float,
        ai_mode: str,
        manual_action: str,
        additional_battery_discharge_w: float,
        offgrid_load_active: bool,
        cell_voltage_emergency_active: bool,
        price_now: float | None,
        effective_discharge_threshold: float | None,
        very_expensive_threshold: float | None,
        automatic_peak_reserve_allowed: bool,
        battery_charge_w: float,
        group_max_charge_w: float | None = None,
    ) -> DecisionResult:
        """Start, hold or stop a strategic AC charge binding."""
        reason = str(decision.reason or "idle")
        now_utc = dt_util.as_utc(now)

        commit = self._get_charge_commit()
        
        (
            learned_optimal_start,
            learned_latest_start,
            learned_deadline,
            learned_acceptable_price,
        ) = self._learned_commit_plan_values(
            learned_charge_plan
        )

        # Active commit: check whether it must stop.
        if commit.active:
            abort_reason = self._charge_commit_abort_reason(
                commit=commit,
                now=now_utc,
                soc=float(soc),
                soc_max=float(soc_max),
                ai_mode=str(ai_mode),
                manual_action=str(manual_action),
                additional_battery_discharge_w=float(
                    additional_battery_discharge_w or 0.0
                ),
                offgrid_load_active=bool(offgrid_load_active),
                cell_voltage_emergency_active=bool(
                    cell_voltage_emergency_active
                ),
                price_now=price_now,
                effective_discharge_threshold=(
                    effective_discharge_threshold
                ),
                very_expensive_threshold=(
                    very_expensive_threshold
                ),
                automatic_peak_reserve_allowed=bool(
                    automatic_peak_reserve_allowed
                ),
                battery_charge_w=float(battery_charge_w or 0.0),
                learned_charge_plan=learned_charge_plan,
            )

            if abort_reason != "none":
                completed = abort_reason in {
                    "max_soc_reached",
                    "target_soc_reached",
                    "target_unreachable_battery_full",
                    "target_nearly_reached_discharge_window",
                    "learned_charge_no_longer_needed",
                }

                self._clear_charge_commit(
                    abort_reason,
                    completed=completed,
                )

                stop_decision = completed_charge_stop_decision(
                    decision=decision,
                    abort_reason=abort_reason,
                    target_soc=commit.target_soc,
                )
                if stop_decision is not None:
                    return stop_decision

                if (
                    abort_reason == "price_condition_lost"
                    and str(decision.action or "") == "charge"
                    and str(decision.ac_mode or "") == "input"
                    and float(decision.charge_w or 0.0) > 0.0
                ):
                    return self._strategic_ac_charge_blocked_decision(
                        decision
                    )

                return decision
                
            # V4.3.0-dev5.8:
            # Learned charge bindings are snapshots of the planning decision
            # that created them.
            #
            # Do not overwrite optimal_start, latest_start, deadline or the
            # acceptable price with a newly calculated LearnedChargePlan.
            #
            # Phase transitions are monotonic:
            #
            #   waiting -> active -> forced
            #          \-> forced
            #
            # Once AC charging has actually become active, a later price
            # recalculation must not send the same charge binding back to
            # waiting. The binding then continues until target SoC or a real
            # abort condition is reached.
            yield_latched = str(commit.phase or "") == "yielded"
            if str(commit.commit_type or "") == "learned":
                current_phase = str(
                    commit.phase or "waiting"
                )

                forced = learned_commit_is_forced(
                    commit=commit,
                    now=now_utc,
                )

                if forced:
                    commit.phase = "forced"

                else:
                    acceptable_price = _to_float(
                        commit.acceptable_price_per_kwh,
                        None,
                    )
                    current_price = _to_float(
                        price_now,
                        None,
                    )

                    price_too_high = bool(
                        acceptable_price is not None
                        and current_price is not None
                        and float(current_price)
                        > (
                            float(acceptable_price)
                            + float(
                                self.price_comparison_tolerance
                            )
                        )
                    )

                    commit.phase = learned_commit_price_phase(
                        current_phase=current_phase,
                        price_too_high=price_too_high,
                    )

            # The Decision Engine has already verified that economic discharge
            # is genuinely possible (SoC, protection, data and Automatic
            # permissions included). Every AC binding must yield instead of
            # overriding that selected OUTPUT action.
            should_yield_to_discharge = charge_commit_should_yield_to_discharge(
                commit=commit,
                selected_reason=str(decision.reason or ""),
                current_price=price_now,
                effective_discharge_threshold=(
                    effective_discharge_threshold
                ),
                price_hysteresis=float(
                    self.price_comparison_tolerance
                ),
                yield_latched=yield_latched,
            )
            if should_yield_to_discharge:
                commit.phase = "yielded"
            elif (
                yield_latched
                and str(commit.commit_type or "") != "learned"
            ):
                commit.phase = "active"

            commit.updated_at = now_utc
            self._store_charge_commit(commit)

            if commit.phase in {"waiting", "yielded"}:
                return self._waiting_charge_commit_decision(
                    base_decision=decision,
                    commit=commit,
                )

            if str(commit.commit_type or "") == "learned":
                # The target, timing and power form one planning snapshot. A
                # shrinking live need must not taper the stored 800 W request to
                # the planner's 100 W minimum while the old target SoC remains.
                commit.requested_power_w = preserved_learned_commit_power(
                    requested_power_w=float(commit.requested_power_w or 0.0),
                    max_charge_w=float(max_charge_w),
                )
                # Existing learned commits may have been stored with the
                # selected device's limit before group-aware planning was
                # applied. Once active, let the verified group limit replace
                # that stale single-device request so the stored price window
                # can use the group's available charge power.
                if group_max_charge_w is not None:
                    commit.requested_power_w = min(
                        float(max_charge_w),
                        max(
                            float(commit.requested_power_w or 0.0),
                            max(0.0, float(group_max_charge_w)),
                        ),
                    )
                commit.updated_at = now_utc
                self._store_charge_commit(commit)

            # If the same charge reason is still present, refresh power and
            # price-window timeout for optional price commits.
            if reason in CHARGE_COMMIT_SOURCE_REASONS:
                commit.requested_power_w = max(
                    0.0,
                    min(float(decision.charge_w or 0.0), float(max_charge_w)),
                )
                if commit.requested_power_w <= 0.0:
                    commit.requested_power_w = float(max_charge_w)
                commit.updated_at = now_utc
                refreshed_until = self._price_commit_valid_until(
                    now_utc,
                    str(commit.commit_type or "none"),
                )
                if refreshed_until is not None:
                    commit.valid_until = refreshed_until
                if price_now is not None:
                    self._persist["charge_commit_price_per_kwh"] = float(price_now)
                self._store_charge_commit(commit)
                
            return self._committed_charge_decision(
                base_decision=decision,
                commit=commit,
                max_charge_w=float(max_charge_w),
            )
            
        # V4.3.0-dev5.0.1:
        # Do not start a learned/planned AC-Ladebindung when the current price
        # is already in the effective discharge range.
        if self._strategic_ac_charge_price_conflict(
            reason=reason,
            price_now=price_now,
            effective_discharge_threshold=effective_discharge_threshold,
            very_expensive_threshold=very_expensive_threshold,
            acceptable_charge_price_per_kwh=(
                learned_acceptable_price
                if reason.startswith("learned_charge_window_")
                else None
            ),
        ):
            self._persist["charge_commit_abort_reason"] = (
                "price_condition_lost"
            )

            return self._strategic_ac_charge_blocked_decision(decision)

        # No active commit: start one for strategic AC charge decisions.
        if (
            reason in CHARGE_COMMIT_SOURCE_REASONS
            and str(decision.action or "") == "charge"
            and str(decision.ac_mode or "") == "input"
            and float(decision.charge_w or 0.0) > 0.0
            and float(soc) < float(soc_max)
        ):
            commit_type = self._charge_commit_type_for_reason(reason)
            target_soc = decision.target_soc
            if target_soc is None:
                target_soc = float(soc_max)

            initial_phase = "active"

            if commit_type == "learned":
                latest_start_reached = bool(
                    learned_latest_start is not None
                    and now_utc >= learned_latest_start
                )

                forced_reason = reason in {
                    "learned_charge_window_latest_start_reached",
                    "learned_charge_window_deadline_too_close_start_now",
                }

                if latest_start_reached or forced_reason:
                    initial_phase = "forced"
                else:
                    acceptable_price = _to_float(
                        learned_acceptable_price,
                        None,
                    )
                    current_price = _to_float(
                        price_now,
                        None,
                    )

                    if (
                        acceptable_price is not None
                        and current_price is not None
                        and float(current_price)
                        > (
                            float(acceptable_price)
                            + float(
                                self.price_comparison_tolerance
                            )
                        )
                    ):
                        initial_phase = "waiting"

            new_commit = ChargeCommitState(
                active=True,
                phase=initial_phase,
                commit_type=commit_type,
                source_state=(
                    self._charge_commit_source_state_for_type(
                        commit_type
                    )
                ),
                source_reason=reason,
                strategic_reason=reason,
                target_soc=float(target_soc),
                max_soc=float(soc_max),
                started_at=now_utc,
                updated_at=now_utc,
                valid_until=self._price_commit_valid_until(
                    now_utc,
                    commit_type,
                ),
                optimal_start=(
                    learned_optimal_start
                    if commit_type == "learned"
                    else None
                ),
                latest_start=(
                    learned_latest_start
                    if commit_type == "learned"
                    else None
                ),
                deadline=(
                    learned_deadline
                    if commit_type == "learned"
                    else None
                ),
                acceptable_price_per_kwh=(
                    learned_acceptable_price
                    if commit_type == "learned"
                    else None
                ),
                requested_power_w=min(
                    float(decision.charge_w or 0.0),
                    float(max_charge_w),
                ),
                allow_pv_blend=True,
                abort_reason="none",
            )
            self._store_charge_commit(new_commit)
            
            if price_now is not None:
                self._persist["charge_commit_price_per_kwh"] = float(price_now)
            else:
                self._persist["charge_commit_price_per_kwh"] = None
                
            if new_commit.phase in {"waiting", "yielded"}:
                return self._waiting_charge_commit_decision(
                    base_decision=decision,
                    commit=new_commit,
                )

            return self._committed_charge_decision(
                base_decision=decision,
                commit=new_commit,
                max_charge_w=float(max_charge_w),
            )

        self._persist["charge_commit_abort_reason"] = (
            current_inactive_commit_abort_reason(
                stored_abort_reason=str(
                    self._persist.get("charge_commit_abort_reason", "none") or "none"
                ),
                learned_charge_plan=learned_charge_plan,
            )
        )
        return decision

    def _state(self, entity_id: str | None) -> Any:
        if not entity_id:
            return None
        st = self.hass.states.get(entity_id)
        return st.state if st else None

    def _debug_status_data(self) -> dict[str, Any]:
        """Return the small V4.4.0 debug status surface for Home Assistant."""

        status = self._debug_recorder.status
        return {
            "debug_recording_active": status.active,
            "debug_recording_ends_at": status.recording_end,
            "debug_sample_count": status.sample_count,
            "debug_last_package": self._debug_last_package,
            "debug_last_error": self._debug_last_error,
        }

    def _training_status_data(self) -> dict[str, Any]:
        """Expose only small lifecycle counters, never raw training samples."""

        status = self._training_recorder.status
        evaluation = self._training_last_evaluation
        public_evaluation = None
        if isinstance(evaluation, dict):
            direction_fields = (
                "sample_count",
                "direction_sample_count",
                "unchanged_command_sample_count",
                "rejected_invalid_grid_count",
                "rejected_missing_error_count",
                "rejected_command_skip_count",
                "rejected_context_count",
                "rejected_profile_mismatch_count",
                "valid_sample_ratio",
                "minimum_confidence",
                "response_event_count",
                "confidence",
                "baseline_score",
                "candidate_score",
                "overshoot_rate",
                "relative_improvement",
                "selected_gain_factor",
                "parameters",
                "decision",
                "insufficient_reasons",
            )
            public_evaluation = {
                key: evaluation[key]
                for key in (
                    "status",
                    "method",
                    "interpretation",
                    "score_unit",
                    "sessions_aggregated",
                    "sessions_available",
                    "sessions_excluded_incompatible",
                    "charge_context_counts",
                    "charge_context_status",
                )
                if key in evaluation
            }
            public_evaluation["live_parameters_changed"] = False
            reversal_hysteresis = evaluation.get("reversal_hysteresis")
            if isinstance(reversal_hysteresis, dict):
                public_evaluation["reversal_hysteresis"] = reversal_hysteresis
            for direction in ("charge", "discharge"):
                result = evaluation.get(direction)
                public_evaluation[direction] = (
                    {
                        key: result[key]
                        for key in direction_fields
                        if key in result
                    }
                    if isinstance(result, dict)
                    else None
                )
        return {
            "regulation_training_active": status["active"],
            "regulation_training_started_at": status["started_at"],
            "regulation_training_ends_at": status["ends_at"],
            "regulation_training_direction": status["direction_scope"],
            "regulation_training_sample_count": status["sample_count"],
            "regulation_training_saved_sessions": len(self._training_sessions),
            "regulation_training_result": self._training_last_result,
            "regulation_training_interrupted": bool(
                self._training_sessions
                and self._training_sessions[-1].get("interrupted") is True
            ),
            "regulation_training_evaluation": public_evaluation,
            "regulation_training_candidate_active": self._training_candidate_is_active(),
            "regulation_training_candidate_available": self._training_candidate_is_available(),
        }

    async def async_load_regulation_training(self) -> None:
        """Load prior sessions and recover any checkpoint as interrupted."""

        try:
            result = await self._training_store.load()
        except Exception:  # pragma: no cover - HA storage failure boundary
            _LOGGER.exception("Could not load regulation training sessions")
            return
        stored = result.data
        if not isinstance(stored, dict) or stored.get("schema_version") != 1:
            return
        sessions = stored.get("sessions")
        if isinstance(sessions, list):
            self._training_sessions = retain_training_sessions(
                [item for item in sessions if isinstance(item, dict)]
            )
            if self._training_sessions:
                evaluation = self._training_sessions[-1].get("shadow_evaluation")
                if isinstance(evaluation, dict):
                    self._training_last_evaluation = evaluation
                    self._training_last_result = str(
                        evaluation.get("status", "not_trained")
                    )
        active_session = stored.get("active_session")
        if not isinstance(active_session, dict):
            return
        recovered = recover_interrupted_training_session(
            active_session, interrupted_at=self._clock.utc_now()
        )
        if recovered is None:
            _LOGGER.warning("Ignoring invalid persisted regulation training checkpoint")
            return
        await self._save_regulation_training_session(
            recovered, interrupted=True
        )

    def _candidate_parameters_from_session(
        self, session: Mapping[str, Any]
    ) -> dict[str, float]:
        """Return bounded proportional gains from an explicitly proposed run."""

        return training_session_candidate_parameters(session)

    def _training_candidate_is_active(self) -> bool:
        candidate = self.entry.options.get(CONF_REGULATION_TRAINING_CANDIDATE)
        return bool(
            isinstance(candidate, Mapping)
            and isinstance(self._training_active_key, dict)
            and training_candidate_scope_matches(
                candidate.get("key"), self._training_active_key
            )
            and isinstance(candidate.get("parameters"), Mapping)
            and candidate.get("parameters")
        )

    def _training_candidate_is_available(self) -> bool:
        if self._training_recorder.active or not self._training_sessions:
            return False
        try:
            latest = self._training_sessions[-1]
            return (
                latest.get("key") == self._regulation_training_key().as_dict()
                and latest.get("profile_signature")
                == regulation_training_profile_signature(self._get_active_profile())
                and bool(self._candidate_parameters_from_session(latest))
            )
        except (KeyError, TypeError, ValueError):
            return False

    def _rebuild_regulation_power_config(self) -> None:
        self._regulation_power_controller.config = build_regulation_power_config(
            self._get_active_profile(),
            capabilities=self._device_profile.capabilities,
            price_step=price_input_profile(self.price_currency).step,
        )

    async def async_apply_regulation_training_candidate(self) -> None:
        """Persist and activate the last reviewed candidate for this device only."""

        if self._training_recorder.active:
            raise ValueError("Stop regulation training before applying a candidate")
        if not self._training_sessions:
            raise ValueError("No completed regulation training session is available")
        session = self._training_sessions[-1]
        if session.get("interrupted") is True:
            raise ValueError("Interrupted training data cannot be applied")
        key = self._regulation_training_key().as_dict()
        if session.get("key") != key:
            raise ValueError("The latest training candidate belongs to a different device or transport")
        if session.get("profile_signature") != regulation_training_profile_signature(
            self._get_active_profile()
        ):
            raise ValueError(
                "The active regulation profile changed after this candidate was evaluated"
            )
        parameters = self._candidate_parameters_from_session(session)
        evaluation = session.get("shadow_evaluation")
        if not isinstance(evaluation, Mapping):
            raise ValueError("No validated regulation training evaluation is available")
        options = dict(self.entry.options)
        options[CONF_REGULATION_TRAINING_CANDIDATE] = {
            "key": key,
            "parameters": parameters,
            "trained_at": session.get("completed_at"),
            "validated_session_count": int(
                evaluation.get("sessions_aggregated", 0) or 0
            ),
        }
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        self._training_active_key = key
        self._rebuild_regulation_power_config()
        await self.async_request_refresh()

    async def async_reset_regulation_training_candidate(self) -> None:
        """Remove learned gains and return to the normal configured profile."""

        if self._training_recorder.active:
            raise ValueError("Stop regulation training before resetting the candidate")
        options = dict(self.entry.options)
        if CONF_REGULATION_TRAINING_CANDIDATE not in options:
            raise ValueError("No applied regulation training candidate is active")
        options.pop(CONF_REGULATION_TRAINING_CANDIDATE, None)
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        self._training_active_key = None
        self._rebuild_regulation_power_config()
        await self.async_request_refresh()

    def _regulation_training_key(self) -> RegulationProfileKey:
        """Build an internal, V6-ready per-device and per-transport key."""

        native_context = None
        context_getter = getattr(
            getattr(self, "native_zendure", None),
            "regulation_training_context",
            None,
        )
        if callable(context_getter):
            native_context = context_getter()
        if native_context:
            return RegulationProfileKey(
                device_id=str(native_context["device_id"]),
                transport=ZendureTransport(str(native_context["transport"])),
                device_model=str(native_context["device_model"]),
                firmware_context=native_context.get("firmware_context"),
            )
        native_runtime = getattr(self, "native_zendure", None)
        if getattr(native_runtime, "selected_device_id", None):
            raise ValueError(
                "The selected Zendure device is not ready for regulation training"
            )
        return RegulationProfileKey(
            device_id=str(self.entry.entry_id),
            transport=ZendureTransport.HOME_ASSISTANT,
            device_model=str(self.device_profile_key),
        )

    async def async_start_regulation_training(
        self, *, duration_minutes: int, direction: str
    ) -> None:
        """Start user-requested passive capture without changing regulation."""

        self._training_recorder.start(
            key=self._regulation_training_key(),
            now=self._clock.utc_now(),
            duration_minutes=duration_minutes,
            direction_scope=TrainingDirection(direction),
            profile_signature=regulation_training_profile_signature(
                self._get_active_profile()
            ),
        )
        self._training_last_result = "training"
        self._training_checkpoint_last_at = None
        await self.async_checkpoint_regulation_training(force=True)
        await self.async_request_refresh()

    async def async_stop_regulation_training(self) -> None:
        """Stop and persist a completed passive training capture."""

        session = self._training_recorder.stop(now=self._clock.utc_now())
        self._training_checkpoint_last_at = None
        if session is not None and session.samples:
            await self._save_regulation_training_session(session.as_dict())
        elif session is not None:
            self._training_last_result = "insufficient_data"
            self._training_last_evaluation = None
            try:
                await self._save_regulation_training_state(
                    self._training_sessions, active_session=None
                )
            except Exception:  # pragma: no cover - HA storage failure boundary
                _LOGGER.exception(
                    "Could not clear empty regulation training checkpoint"
                )
        await self.async_request_refresh()

    async def _save_regulation_training_session(
        self, session: dict[str, Any], *, interrupted: bool = False
    ) -> None:
        samples = session.get("samples")
        if isinstance(samples, list):
            session["samples"] = compact_training_samples(
                [item for item in samples if isinstance(item, dict)]
            )
            session["stored_sample_count"] = len(session["samples"])
        session["interrupted"] = interrupted
        previous_result = self._training_last_result
        previous_evaluation = self._training_last_evaluation
        previous_sessions = self._training_sessions
        self._training_sessions = retain_training_sessions(
            [*previous_sessions, session]
        )
        evaluation = evaluate_training_sessions(self._training_sessions)
        session["shadow_evaluation"] = evaluation
        self._training_last_result = (
            "interrupted" if interrupted else evaluation["status"]
        )
        self._training_last_evaluation = evaluation
        profile = session.get("profile")
        if isinstance(profile, dict):
            profile["state"] = evaluation["state"]
            for direction in ("charge", "discharge"):
                outcome = evaluation[direction]
                profile_direction = profile.get(direction)
                if not isinstance(profile_direction, dict):
                    continue
                profile_direction["parameters"] = outcome["parameters"]
                metrics = profile_direction.get("metrics")
                if isinstance(metrics, dict):
                    metrics["confidence"] = outcome["confidence"]
                    metrics["overshoot_rate"] = outcome["overshoot_rate"]
                    metrics["command_to_effect_p50_seconds"] = outcome[
                        "command_to_effect_p50_seconds"
                    ]
                    metrics["command_to_effect_p95_seconds"] = outcome[
                        "command_to_effect_p95_seconds"
                    ]
                    metrics["effective_ramp_w_per_second"] = outcome[
                        "effective_ramp_w_per_second"
                    ]
                    metrics["observed_overshoot_rate"] = outcome[
                        "observed_overshoot_rate"
                    ]
                    metrics["settling_time_p50_seconds"] = outcome[
                        "settling_time_p50_seconds"
                    ]
        try:
            await self._save_regulation_training_state(
                self._training_sessions, active_session=None
            )
        except Exception:  # pragma: no cover - HA storage failure boundary
            self._training_sessions = previous_sessions
            self._training_last_result = previous_result
            self._training_last_evaluation = previous_evaluation
            _LOGGER.exception("Could not save regulation training session")

    async def _save_regulation_training_state(
        self,
        sessions: list[dict[str, Any]],
        *,
        active_session: dict[str, Any] | None,
    ) -> None:
        """Atomically save completed sessions and the optional live checkpoint."""

        result = await self._training_store.save(
            {
                "schema_version": 1,
                "sessions": sessions,
                "active_session": active_session,
            }
        )
        if result.status.value != "saved":
            raise OSError(result.error or "training state save failed")

    async def async_checkpoint_regulation_training(
        self, *, force: bool = False
    ) -> None:
        """Persist an active run at a bounded interval without ending it."""

        if not self._training_recorder.active:
            return
        now = self._clock.utc_now()
        if (
            not force
            and self._training_checkpoint_last_at is not None
            and now - self._training_checkpoint_last_at
            < TRAINING_CHECKPOINT_INTERVAL
        ):
            return
        snapshot = self._training_recorder.snapshot(now=now)
        if snapshot is None:
            return
        active_session = snapshot.as_dict()
        active_session["checkpointed_at"] = now.isoformat()
        active_session["ends_at"] = self._training_recorder.status["ends_at"]
        try:
            await self._save_regulation_training_state(
                self._training_sessions, active_session=active_session
            )
        except Exception:  # pragma: no cover - HA storage failure boundary
            _LOGGER.exception("Could not checkpoint regulation training session")
        finally:
            # Avoid a storage retry on every 10-second coordinator refresh.
            self._training_checkpoint_last_at = now

    async def _capture_regulation_training_sample(
        self,
        *,
        now: datetime,
        details: dict[str, Any],
        observed_charge_w: float,
        observed_discharge_w: float,
    ) -> None:
        """Collect allowlisted snapshots and periodically checkpoint progress."""

        if not self._training_recorder.active:
            return
        session = self._training_recorder.tick(now=now)
        if session is not None:
            if session.samples:
                await self._save_regulation_training_session(session.as_dict())
            else:
                self._training_last_result = "insufficient_data"
                self._training_last_evaluation = None
                try:
                    await self._save_regulation_training_state(
                        self._training_sessions, active_session=None
                    )
                except Exception:  # pragma: no cover - HA storage failure boundary
                    _LOGGER.exception(
                        "Could not clear empty regulation training checkpoint"
                    )
            self._training_checkpoint_last_at = None
            return
        sample_details = {
            **details,
            "battery_charge_w": observed_charge_w,
            "battery_discharge_w": observed_discharge_w,
            "training_profile_signature": details.get("training_profile_signature"),
        }
        self._training_recorder.record(
            self._training_recorder.sample_from_details(
                timestamp=now, details=sample_details
            )
        )
        await self.async_checkpoint_regulation_training()

    @property
    def debug_last_package_path(self) -> str | None:
        """Return the latest package path for Home Assistant diagnostics."""

        return self._debug_last_package

    @property
    def debug_recording_status(self):
        """Return the sparse recording status for the options flow."""

        return self._debug_recorder.status

    @property
    def regulation_training_status(self) -> dict[str, Any]:
        """Return the sparse training status for HA controls."""

        return self._training_recorder.status

    @property
    def debug_recorder_for_reload(self) -> DebugRecorder:
        """Return the in-memory recorder so an options reload can reuse it."""

        return self._debug_recorder

    def _debug_configured_entities(self) -> dict[str, str | None]:
        """Return entity ids by diagnostic role without reading their contents."""

        return {
            "soc": self.entities.soc,
            "pv": self.entities.pv if not self._energy_scope else None,
            "legacy_pv": self.entities.pv if self._energy_scope else None,
            **{
                f"pv_scope_{index}": entity_id
                for index, entity_id in enumerate(self._configured_pv_entities(), 1)
            },
            "native_pv": self.entities.native_pv,
            "pv_forecast_today": self.entities.pv_forecast_today,
            "pv_forecast_tomorrow": self.entities.pv_forecast_tomorrow,
            "pv_forecast_config_entries": list(
                self.entities.pv_forecast_config_entries
            ),
            "price_now": self.entities.price_now,
            "price_export": self.entities.price_export,
            "dynamic_feed_in_price": self.entities.dynamic_feed_in_price,
            "ac_mode": self.entities.ac_mode,
            "input_limit": self.entities.input_limit,
            "output_limit": self.entities.output_limit,
            "battery_ac_power": self.entities.battery_ac_power,
            "additional_battery_charge": self.entities.additional_battery_charge,
            "additional_battery_discharge": self.entities.additional_battery_discharge,
            "soc_limit": self.entities.soc_limit,
            "grid_power": self.entities.grid_power,
            "grid_import": self.entities.grid_import,
            "grid_export": self.entities.grid_export,
            "offgrid_power": self.entities.offgrid_power,
            "offgrid_mode": self.entities.offgrid_mode,
        }

    def _managed_group_power_source(self, entity_id: str | None) -> bool:
        """Reject feedback from the controlled group as an external battery source."""
        if not entity_id:
            return False
        from .battery_groups import reconcile_group_config
        from .native_registry_identity import is_managed_group_power_sensor

        selected_id = getattr(getattr(self, "native_zendure", None), "selected_device_id", None)
        if not selected_id:
            return False
        try:
            groups = reconcile_group_config(self.entry.options.get(CONF_BATTERY_GROUPS))["groups"]
        except (TypeError, ValueError):
            return False
        for group_id, group in groups.items():
            members = tuple(member for member in group.get("members", ()) if member)
            if not group.get("control_enabled") or selected_id not in members:
                continue
            registered = er.async_get(self.hass).async_get(entity_id)
            return bool(
                registered is not None and registered.platform == DOMAIN
                and registered.config_entry_id == self.entry.entry_id
                and is_managed_group_power_sensor(
                    registered.unique_id, self.entry.entry_id, group_id, members
                )
            )
        return False

    def _debug_entity_availability(self) -> dict[str, bool | None]:
        """Return availability for configured diagnostic entities."""

        return configured_entity_availability(
            self._debug_configured_entities(),
            self.hass.states.get,
        )

    async def _async_export_debug_package(self, package) -> None:
        """Write a completed package and retain it in memory if export fails."""

        if self._debug_pending_package is None:
            self._debug_pending_package = package
        elif self._debug_pending_package is not package:
            self._debug_last_error = (
                "A previous debug package is still waiting for a successful export."
            )
            _LOGGER.error(
                "Refusing to replace an unexported debug package for config entry %s",
                self.entry.entry_id,
            )
            return
        if self._debug_export_in_progress:
            return
        self._debug_export_in_progress = True
        try:
            result = await self.hass.async_add_executor_job(
                partial(
                    export_debug_package,
                    package,
                    config_directory=self.hass.config.config_dir,
                )
            )
        except Exception as err:  # noqa: BLE001 - diagnostics must not break control
            self._debug_last_error = str(err)
            self._debug_export_retry_after_monotonic = (
                self._clock.monotonic() + 60.0
            )
            if isinstance(err, DebugExportError):
                _LOGGER.warning("Debug package export failed: %s", err)
            else:
                _LOGGER.exception("Unexpected debug package export failure")
            return
        finally:
            self._debug_export_in_progress = False
        self._debug_last_package = str(result.path)
        self._debug_last_error = None
        self._debug_pending_package = None
        self._debug_export_retry_after_monotonic = 0.0

    async def _async_retry_pending_debug_export(self) -> None:
        """Retry a failed export without discarding its completed package."""

        package = self._debug_pending_package
        if package is None:
            return
        if self._clock.monotonic() < self._debug_export_retry_after_monotonic:
            return
        await self._async_export_debug_package(package)

    async def async_start_debug_recording(self, *, duration_minutes: int) -> None:
        """Start a user-requested bounded debug recording."""

        if self._debug_pending_package is not None:
            await self._async_export_debug_package(self._debug_pending_package)
            if self._debug_pending_package is not None:
                raise DebugExportError(
                    "The previous debug package could not be saved yet; "
                    "it is being retained for another export attempt."
                )
        self._debug_recorder.start(
            duration_minutes=duration_minutes,
            now=self._clock.utc_now(),
            now_monotonic=self._clock.monotonic(),
            device_profile=self.device_profile_key,
            ai_mode=str(self.runtime_mode.get("ai_mode") or AI_MODE_AUTOMATIC),
            season_mode=str(self._persist.get("season_mode", "winter")),
            config={
                "configured_entities": self._debug_configured_entities(),
                # Options may change without recreating the coordinator. Keep
                # the debug package aligned with the live control settings.
                "runtime_settings": {
                    **self.runtime_settings,
                    **dict(self.entry.options),
                },
            },
            profile=self._get_active_profile(),
            native_zendure=self._debug_native_zendure_snapshot(),
        )
        self._debug_last_error = None
        await self.async_request_refresh()

    async def async_stop_debug_recording(self) -> None:
        """Stop the active debug recording and write its JSON package."""

        self._debug_recorder.update_native_zendure(
            self._debug_native_zendure_snapshot()
        )
        package = self._debug_recorder.stop(now=self._clock.utc_now())
        if package is not None:
            await self._async_export_debug_package(package)
        await self.async_request_refresh()

    async def _async_capture_debug_sample(
        self,
        *,
        now: datetime,
        details: dict[str, Any],
    ) -> None:
        """Capture one cycle only while a recording is active."""

        if not self._debug_recorder.is_active:
            return
        self._debug_recorder.update_native_zendure(
            self._debug_native_zendure_snapshot()
        )
        package = self._debug_recorder.record(
            build_debug_sample(
                timestamp=now,
                details=details,
                configured_entities=self._debug_configured_entities(),
                entity_availability=self._debug_entity_availability(),
                entity_snapshot=configured_entity_snapshot(
                    self._debug_configured_entities(), self.hass.states.get
                ),
                native_state=self._debug_native_state_snapshot(),
            ),
            now=now,
            now_monotonic=self._clock.monotonic(),
        )
        if package is not None:
            await self._async_export_debug_package(package)
            # Queue one follow-up refresh after an automatic completion so HA
            # publishes the inactive state and exported path immediately.
            self.hass.async_create_task(self.async_request_refresh())

    def _debug_native_zendure_snapshot(self) -> dict[str, Any]:
        """Return the current native runtime diagnostics for a debug package."""

        native = getattr(self, "native_zendure", None)
        diagnostic_data = getattr(native, "diagnostic_data", None)
        if not callable(diagnostic_data):
            return {}
        try:
            data = diagnostic_data()
        except Exception:  # pragma: no cover - defensive diagnostic boundary
            _LOGGER.exception("Could not capture native Zendure debug diagnostics")
            return {"status": "diagnostics_unavailable"}
        return dict(data) if isinstance(data, Mapping) else {}

    def _debug_native_state_snapshot(self) -> dict[str, Any]:
        """Return all normalized measurements for the selected device and packs."""

        native = getattr(self, "native_zendure", None)
        snapshot = getattr(native, "debug_state_snapshot", None)
        if not callable(snapshot):
            return {}
        try:
            data = snapshot()
        except Exception:  # pragma: no cover - defensive diagnostic boundary
            _LOGGER.exception("Could not capture native Zendure state snapshot")
            return {"status": "snapshot_unavailable"}
        return dict(data) if isinstance(data, Mapping) else {}

    def _attr(self, entity_id: str | None, attr: str) -> Any:
        if not entity_id:
            return None
        st = self.hass.states.get(entity_id)
        if not st:
            return None
        return st.attributes.get(attr)

    def _get_active_profile(self) -> dict[str, Any]:
        overrides = self.entry.options.get(CONF_PROFILE_OVERRIDES, {})
        if not isinstance(overrides, dict):
            overrides = {}
        profile = merge_profile_with_overrides(self.device_profile_key, overrides)
        # Preserve the device profile until the user explicitly selects a target.
        if SETTING_DISCHARGE_GRID_TARGET_W in self.entry.options:
            try:
                target = float(self.entry.options[SETTING_DISCHARGE_GRID_TARGET_W])
                if math.isfinite(target) and 0 <= target <= 50:
                    profile["DISCHARGE_TARGET_IMPORT_W"] = target
            except (TypeError, ValueError):
                pass
        candidate = self.entry.options.get(CONF_REGULATION_TRAINING_CANDIDATE)
        previous_key = self._training_active_key
        active_key = None
        parameters: dict[str, float] = {}
        if (
            isinstance(candidate, Mapping)
            and isinstance(candidate.get("parameters"), Mapping)
            and isinstance(candidate.get("validated_session_count"), (int, float))
            and candidate.get("validated_session_count", 0) >= 2
        ):
            try:
                current_key = self._regulation_training_key().as_dict()
                if training_candidate_scope_matches(
                    candidate.get("key"), current_key
                ):
                    parameters = {
                        str(name): float(value)
                        for name, value in candidate["parameters"].items()
                        if name in {"CHARGE_KP_UP", "CHARGE_KP_DOWN", "DISCHARGE_KP_UP", "DISCHARGE_KP_DOWN"}
                    }
                    within_safe_gain_envelope = bool(parameters) and all(
                        math.isfinite(value) and 0.1 <= value <= 2.0
                        and math.isfinite(float(profile.get(name, 0.0) or 0.0))
                        and float(profile.get(name, 0.0) or 0.0) > 0.0
                        and 0.95
                        <= value / float(profile.get(name, 0.0) or 0.0)
                        <= 1.05
                        for name, value in parameters.items()
                    )
                    if within_safe_gain_envelope:
                        active_key = current_key
                    else:
                        parameters = {}
            except (KeyError, TypeError, ValueError):
                # A native device may not be discovered until after startup.
                # The candidate is re-checked on subsequent coordinator cycles.
                pass
        self._training_active_key = active_key
        profile.update(parameters)
        if previous_key != active_key and hasattr(self, "_regulation_power_controller"):
            self._regulation_power_controller.config = build_regulation_power_config(
                profile,
                capabilities=self._device_profile.capabilities,
                price_step=price_input_profile(self.price_currency).step,
            )
        return profile

    def _get_installed_pv_wp(self) -> float:
        if self._energy_scope:
            sources = self._energy_scope.get("pv_sources", ())
            if sources and all(
                source.get("installed_power_wp") is not None
                for source in sources
            ):
                return sum(float(source["installed_power_wp"]) for source in sources)
        try:
            value = self.entry.options.get(
                CONF_INSTALLED_PV_WP,
                self.entry.data.get(CONF_INSTALLED_PV_WP, DEFAULT_INSTALLED_PV_WP),
            )
            return float(value)
        except Exception:
            return float(DEFAULT_INSTALLED_PV_WP)
            
    def _get_feed_in_tariff(self) -> float:
        price = self._get_export_market_price()
        return float(price.current_price) if price.valid else 0.0

    def _get_export_market_price(
        self,
        now: datetime | None = None,
    ) -> MarketPrice:
        """Return dynamic export price, static fallback, or explicit missing."""

        static_configured = bool(
            CONF_FEED_IN_TARIFF in self.entry.data
            or CONF_FEED_IN_TARIFF in self.entry.options
        )
        static_value = resolve_feed_in_tariff(
            data=self.entry.data,
            options=self.entry.options,
            default=DEFAULT_FEED_IN_TARIFF,
        )
        return ExportMarketPriceResolver(
            state_getter=self.hass.states.get,
            active_currency=self.price_currency.code,
            dynamic_entity_id=self.entities.dynamic_feed_in_price,
            static_value=static_value,
            static_configured=static_configured,
            now=now,
        ).resolve()

    def _expert_mode_enabled(self) -> bool:
        return bool(
            self.entry.options.get(
                CONF_EXPERT_MODE_ENABLED,
                DEFAULT_EXPERT_MODE_ENABLED,
            )
        )

    def _adaptive_cell_enabled(self) -> bool:
        native = getattr(self, "native_zendure", None)
        return bool(self.entry.options.get(CONF_ADAPTIVE_CELL_PROTECTION, False)
                    and self._cell_voltage_protection_enabled()
                    and native is not None and native.control_enabled)

    def _adaptive_cell_limit(self, device_id: str | None, maximum_w: float,
                             base_min: float, max_soc: float) -> float:
        if not self._adaptive_cell_enabled() or not device_id:
            return maximum_w
        sample = getattr(self, "_adaptive_cell_samples", {}).get(device_id, {})
        records = self._persist.get("adaptive_cell_records", {})
        return discharge_limit(
            records.get(device_id, {}), now=self._clock.utc_now().timestamp(),
            soc=sample.get("soc"), soc_at=sample.get("soc_at"),
            cell_v=sample.get("cell_v"), cell_at=sample.get("cell_at"),
            warning_v=self._get_setting(SETTING_CELL_VOLTAGE_WARNING, DEFAULT_CELL_VOLTAGE_WARNING),
            base_min=base_min, max_soc=max_soc, maximum_w=maximum_w,
        )

    def _update_adaptive_cell_protection(self, runtime: Any, *, base_min: float,
                                         max_soc: float) -> None:
        self._adaptive_cell_samples = {}
        self._adaptive_cell_diagnostics = {}
        if (not self._adaptive_cell_enabled() or runtime is None
            or not hasattr(runtime, "fresh_device_state_map")):
            return
        from hashlib import sha256
        from uuid import uuid4
        now = self._clock.utc_now().timestamp()
        records = self._persist.setdefault("adaptive_cell_records", {})
        notices = self._persist.setdefault("adaptive_cell_notices", [])
        warning = self._get_setting(SETTING_CELL_VOLTAGE_WARNING, DEFAULT_CELL_VOLTAGE_WARNING)
        cutoff = self._get_setting(SETTING_CELL_VOLTAGE_CUTOFF, DEFAULT_CELL_VOLTAGE_CUTOFF)
        group_names_by_device: dict[str, str] = {}
        setup_config = self.entry.options.get(CONF_NATIVE_ZENDURE_DEVICE_SETUPS, {})
        setup_records = (
            setup_config.get("devices", {})
            if isinstance(setup_config, Mapping)
            else {}
        )
        if not isinstance(setup_records, Mapping):
            setup_records = {}

        def reading(value):
            if value is None or not value.valid or value.observed_at is None:
                return None, None
            return _to_float(value.value, None), value.observed_at.timestamp()

        def display_text(value: Any) -> str:
            return str(value or "").strip()

        def system_label(device_id: str, state: Any | None = None) -> str:
            setup = setup_records.get(device_id, {})
            if not isinstance(setup, Mapping):
                setup = {}
            model = (
                display_text(getattr(state, "model", None))
                or display_text(setup.get("model"))
                or "Zendure"
            )
            candidates = (
                group_names_by_device.get(device_id),
                setup.get("display_name"),
                model,
            )
            parts = []
            seen = set()
            for candidate in candidates:
                text = display_text(candidate)
                normalized = text.casefold()
                if text and normalized not in seen:
                    parts.append(text)
                    seen.add(normalized)
            short_id = sha256(device_id.encode()).hexdigest()[:6]
            return " · ".join((*parts, short_id))

        def update_pending_notice_labels(old_label: Any, new_label: str) -> None:
            old_text = display_text(old_label)
            if not old_text or old_text == new_label:
                return
            for notice in notices:
                if isinstance(notice, dict) and notice.get("system") == old_text:
                    notice["system"] = new_label

        # Only learn for the selected controller and its explicitly controlled group.
        from .battery_groups import reconcile_group_config
        from .const import CONF_BATTERY_GROUPS
        selected = getattr(runtime, "selected_device_id", None)
        controlled = {selected} if selected else set()
        try:
            groups = reconcile_group_config(self.entry.options.get(CONF_BATTERY_GROUPS))["groups"]
            for group in groups.values():
                members = group.get("members", ())
                group_name = display_text(group.get("name"))
                if group_name:
                    for member in members:
                        if isinstance(member, str):
                            group_names_by_device[member] = group_name
                if group.get("control_enabled") and selected in members:
                    controlled.update(members)
        except (TypeError, ValueError):
            pass
        fresh_states = runtime.fresh_device_state_map()
        for device_id, state in fresh_states.items():
            if device_id not in controlled:
                continue
            soc_value, soc_at = reading(state.soc_pct)
            discharge, discharge_at = reading(state.discharge_power_w)
            if discharge_at is None or not 0 <= now - discharge_at <= 30:
                discharge = None
            charge, charge_at = reading(state.charge_power_w)
            if charge_at is None or not 0 <= now - charge_at <= 30:
                charge = None
            cells = [reading(pack.cell_min_v) for pack in state.packs]
            cells = [(v, t) for v, t in cells
                     if v is not None and t is not None and 0 <= now - t <= 30
                     and 0 < v < 5]
            # A missing pack reading must not hide a potentially weaker pack.
            cell_v, cell_at = (
                min(cells, default=(None, None), key=lambda item: item[0])
                if len(cells) == len(state.packs) else (None, None)
            )
            sample = dict(soc=soc_value, soc_at=soc_at, cell_v=cell_v, cell_at=cell_at)
            self._adaptive_cell_samples[device_id] = sample
            protection = state.protection_active
            bms_protected = (
                bool(protection.value) if protection.valid and protection.observed_at is not None
                and 0 <= now - protection.observed_at.timestamp() <= 30 else None
            )
            previous = records.get(device_id, {})
            if not isinstance(previous, Mapping):
                previous = {}
            label = system_label(device_id, state)
            update_pending_notice_labels(previous.get("system_label"), label)
            record, events = update_protection(
                previous, now=now, **sample, discharge_w=discharge,
                bms_protected=bms_protected,
                warning_v=warning, cutoff_v=cutoff, base_min=base_min, max_soc=max_soc,
            )
            record["system_label"] = label
            policy = record.setdefault("notice_policy", {})
            load_state = operating_state(policy, now=now, charge_w=charge, discharge_w=discharge)
            record["operating_state"] = load_state
            events = filter_notices(
                policy, events, now=now, cell_v=cell_v,
                recovery_v=warning + VOLTAGE_TAPER_BAND_V + 0.02,
                interval_min=self.entry.options.get(
                    CONF_CELL_NOTICE_INTERVAL_MIN, DEFAULT_NOTICE_INTERVAL_MIN
                ),
            )
            if self.entry.options.get(CONF_CELL_IDLE_MONITORING, False):
                idle_events = idle_voltage_events(
                    policy, now=now, state=load_state, cell_v=cell_v,
                    warning_v=self.entry.options.get(CONF_CELL_IDLE_WARNING_V, DEFAULT_IDLE_WARNING_V),
                    critical_v=self.entry.options.get(CONF_CELL_IDLE_CRITICAL_V, DEFAULT_IDLE_CRITICAL_V),
                )
                events.extend(filter_notices(
                    policy, idle_events, now=now, cell_v=cell_v,
                    recovery_v=warning + VOLTAGE_TAPER_BAND_V + 0.02,
                    interval_min=self.entry.options.get(
                        CONF_CELL_NOTICE_INTERVAL_MIN, DEFAULT_NOTICE_INTERVAL_MIN
                    ),
                ))
            else:
                policy.pop("idle_level", None)
            records[device_id] = record
            self._adaptive_cell_diagnostics[label] = {
                **sample,
                "warning_v": warning,
                "cutoff_v": cutoff,
                "taper_end_v": warning + VOLTAGE_TAPER_BAND_V,
                "voltage_level": record.get("voltage_level"),
                "telemetry_valid": record.get("telemetry_valid"),
                "learned_floor_pct": record.get("floor"),
                "operating_state": load_state,
            }
            for event in events:
                notice = {
                    **event, "id": uuid4().hex, "system": label,
                    "warning_v": warning, "cutoff_v": cutoff,
                    "taper_end_v": warning + VOLTAGE_TAPER_BAND_V,
                    "soc": soc_value, "cell_observed_at": cell_at,
                    "operating_state": load_state,
                }
                notices.append(notice)
                if (needs_ha_notification(event)
                    and self.entry.options.get(CONF_CELL_NOTICE_HA_NOTIFICATIONS, True)):
                    notification_id = (
                        f"bsfai_cell_{self.entry.entry_id}_{sha256(device_id.encode()).hexdigest()[:12]}"
                    )
                    self.hass.async_create_task(
                        self._async_notify_cell_incident(notification_id, notice)
                    )
        for device_id in controlled.difference(fresh_states):
            previous = records.get(device_id, {})
            if not isinstance(previous, Mapping):
                previous = {}
            label = system_label(device_id)
            update_pending_notice_labels(previous.get("system_label"), label)
            record, events = update_protection(
                previous, now=now, soc=None, soc_at=None, cell_v=None, cell_at=None,
                discharge_w=None, warning_v=warning, cutoff_v=cutoff,
                base_min=base_min, max_soc=max_soc,
            )
            record["system_label"] = label
            records[device_id] = record
            for event in events:
                notices.append({**event, "id": uuid4().hex, "system": label})
        self._persist["adaptive_cell_notices"] = notices[-8:]

    async def _async_notify_cell_incident(self, notification_id: str, notice: dict) -> None:
        """Upsert one HA notification per system for serious protection events."""
        messages = {
            "de": {
                "cell_cutoff": "Die Zellspannung hat die Abschaltgrenze erreicht.",
                "idle_cell_critical": "Die Zellspannung im bestätigten Leerlauf liegt an der kritischen Beobachtungsschwelle.",
                "bms_protection": "Das BMS meldet aktiven Schutz.",
                "soc_drop": "Der SoC ist auffällig gefallen; niedrige Zellspannung bestätigt den Vorfall.",
                "title": "BSFAI Batterieschutz",
                "advice": "Bitte Zellspannungen, Temperatur und Geräteprotokoll prüfen.",
            },
            "en": {
                "cell_cutoff": "Cell voltage reached the cutoff threshold.",
                "idle_cell_critical": "Cell voltage in confirmed idle reached the critical monitoring threshold.",
                "bms_protection": "The BMS reports active protection.",
                "soc_drop": "A sudden SoC drop was corroborated by low cell voltage.",
                "title": "BSFAI battery protection",
                "advice": "Please check cell voltages, temperature and the device log.",
            },
            "fr": {
                "cell_cutoff": "La tension de cellule a atteint le seuil de coupure.",
                "idle_cell_critical": "La tension de cellule au repos confirmé a atteint le seuil critique de surveillance.",
                "bms_protection": "Le BMS signale une protection active.",
                "soc_drop": "Une chute du SoC est confirmée par une faible tension de cellule.",
                "title": "Protection de batterie BSFAI",
                "advice": "Vérifiez les tensions, la température et le journal de l’appareil.",
            },
            "nl": {
                "cell_cutoff": "De celspanning heeft de uitschakelgrens bereikt.",
                "idle_cell_critical": "De celspanning in bevestigde rust heeft de kritieke bewakingsgrens bereikt.",
                "bms_protection": "Het BMS meldt actieve beveiliging.",
                "soc_drop": "Een plotselinge SoC-daling is bevestigd door een lage celspanning.",
                "title": "BSFAI-accubeveiliging",
                "advice": "Controleer celspanningen, temperatuur en het apparaatlogboek.",
            },
        }
        language = str(self.hass.config.language or "en").lower().split("-")[0]
        text = messages.get(language, messages["en"])
        message = f"{notice['system']}\n\n{text.get(notice['kind'], '')}\n\n{text['advice']}"
        if notice.get("cell_v") is not None:
            message += f" ({notice['cell_v']:.3f} V)"
        try:
            await self.hass.services.async_call("persistent_notification", "create", {
                "notification_id": notification_id, "title": text["title"], "message": message,
            }, blocking=True)
        except Exception:
            _LOGGER.exception("Could not publish battery protection notification")

    async def async_acknowledge_cell_notice(self, notice_id: str) -> None:
        notices = self._persist.get("adaptive_cell_notices", [])
        self._persist["adaptive_cell_notices"] = [
            item for item in notices if item.get("id") != notice_id
        ]
        await self._save()
        # Publish the acknowledgement immediately. A full coordinator refresh can
        # be delayed or fail independently of this UI-only operation.
        if self.data is not None:
            data = dict(self.data)
            details = dict(data.get("details") or {})
            details["adaptive_cell_notices"] = list(self._persist["adaptive_cell_notices"])
            data["details"] = details
            self.async_set_updated_data(data)

    def _cell_voltage_protection_enabled(self) -> bool:
        if not self._expert_mode_enabled():
            return False
        return bool(
            self.entry.options.get(
                CONF_CELL_VOLTAGE_PROTECTION_ENABLED,
                DEFAULT_CELL_VOLTAGE_PROTECTION_ENABLED,
            )
        )

    def _get_cell_voltage_minimums_by_device(self) -> dict[str, float]:
        native = getattr(self, "native_zendure", None)
        if native is None or not (
            native.control_enabled
            or self.entry.data.get("connection_type") == "native"
        ):
            return {}
        if hasattr(native, "cell_voltage_minimum_by_device"):
            return native.cell_voltage_minimum_by_device()
        state = native.selected_device_state()
        if state is None:
            return {}
        values = []
        for pack in state.packs:
            measured = pack.cell_min_v
            value = (
                _to_float(measured.value)
                if measured is not None and measured.valid
                else None
            )
            if value is not None and math.isfinite(value):
                values.append(float(value))
        return {native.selected_device_id: min(values)} if values else {}

    def _get_lowest_cell_voltage_values(self) -> list[float]:
        values: list[float] = []

        native = getattr(self, "native_zendure", None)
        if native is not None and (
            native.control_enabled
            or self.entry.data.get("connection_type") == "native"
        ):
            return list(self._get_cell_voltage_minimums_by_device().values())

        for entity_id in self.entities.lowest_cell_voltage_entities:
            val = _to_float(self._state(entity_id), None)
            if val is not None:
                values.append(float(val))

        return values

    def _get_global_lowest_cell_voltage(self) -> float | None:
        values = self._get_lowest_cell_voltage_values()
        if not values:
            return None
        return min(values)

    def _get_cell_voltage_status(
        self,
        global_lowest_cell_voltage: float | None,
    ) -> str:
        if not self._cell_voltage_protection_enabled():
            return "disabled"

        if global_lowest_cell_voltage is None:
            return "sensor_invalid"

        cutoff = self._get_setting(
            SETTING_CELL_VOLTAGE_CUTOFF,
            DEFAULT_CELL_VOLTAGE_CUTOFF,
        )
        warning = self._get_setting(
            SETTING_CELL_VOLTAGE_WARNING,
            DEFAULT_CELL_VOLTAGE_WARNING,
        )

        if global_lowest_cell_voltage <= float(cutoff):
            return "cutoff_active"
        if global_lowest_cell_voltage <= float(warning):
            return "warning"
        return "normal"

    def _get_cell_voltage_soc_plausibility(
        self,
        soc: float,
        soc_min: float,
        global_lowest_cell_voltage: float | None,
    ) -> str:
        """Diagnose whether SoC and cell voltage still look plausible together.

        This is a transparency-only signal. It does not change control behavior.
        """
        if not self._cell_voltage_protection_enabled():
            return "not_available"

        if global_lowest_cell_voltage is None:
            return "not_available"

        warning_v = self._get_setting(
            SETTING_CELL_VOLTAGE_WARNING,
            DEFAULT_CELL_VOLTAGE_WARNING,
        )
        cutoff_v = self._get_setting(
            SETTING_CELL_VOLTAGE_CUTOFF,
            DEFAULT_CELL_VOLTAGE_CUTOFF,
        )

        warning_soc_threshold = max(float(soc_min) + 10.0, 20.0)
        critical_soc_threshold = max(float(soc_min) + 15.0, 30.0)

        cell_v = float(global_lowest_cell_voltage)
        soc_val = float(soc)

        if cell_v <= float(cutoff_v) and soc_val >= critical_soc_threshold:
            return "critical"

        if cell_v <= float(warning_v) and soc_val >= warning_soc_threshold:
            return "warning"

        return "normal"

    def set_ai_mode(self, mode: str) -> None:
        self.runtime_mode["ai_mode"] = normalize_ai_mode(mode)

    def set_manual_action(self, action: str) -> None:
        self.runtime_mode["manual_action"] = action

    async def async_set_runtime_option(self, key: str, option: str) -> None:
        """Persist a user selection before an options reload can replace it."""
        if key == "ai_mode":
            self.set_ai_mode(option)
        elif key == "manual_action" and option in MANUAL_ACTIONS:
            self.set_manual_action(option)
        else:
            raise ValueError("invalid_runtime_option")
        await self._save()
        
    def _store_command_execution_result(
        self,
        result: CommandExecutionResult,
    ) -> None:
        """Expose neutral backend feedback without leaking HA details to core."""

        self._persist["command_execution_status"] = str(result.status)
        self._persist["command_execution_reason"] = str(result.reason)
        self._persist["command_execution_mode_written"] = bool(
            result.mode_written
        )
        self._persist["command_execution_input_written"] = bool(
            result.input_written
        )
        self._persist["command_execution_output_written"] = bool(
            result.output_written
        )
        self._persist["command_execution_error"] = result.error

    async def _async_stop_group_members(
        self,
        runtime: Any,
        members: Sequence[str],
    ) -> None:
        """Best-effort stop for every group member that can still be reached."""

        stop = DeviceCommand(
            ac_mode="output",
            input_limit_w=0.0,
            output_limit_w=0.0,
            reason="group_control_pause",
            should_write_mode=True,
            should_write_input=True,
            should_write_output=True,
            metadata={"command_path": "group_safe_stop"},
        )
        for device_id in members:
            await runtime.async_execute_device_command(stop, device_id=device_id)
        self._persist["group_control_last_targets"] = {}
        self._persist.pop("group_control_handover_pending", None)
        self._persist.pop("group_control_handover_observation", None)

    async def _execute_device_command(
        self,
        command: DeviceCommand,
        *,
        force_power: bool = True,
        power_before_mode: bool = False,
        strategy_intent: Any | None = None,
    ) -> CommandExecutionResult:
        """Execute one neutral command through the configured backend."""

        self._last_group_control_diagnostics = {}
        self._last_group_phase_control = {}
        try:
            native_runtime = getattr(self, "native_zendure", None)
            if native_runtime is not None and native_runtime.control_enabled:
                if command.reason in {
                    "cold_protection_wakeup", "cold_protection_wakeup_stop"
                }:
                    group_plan = None
                else:
                    group_plan = self._productive_group_targets(
                        command,
                        native_runtime,
                        strategy_intent=strategy_intent,
                    )
                if group_plan is None:
                    self._persist.pop("group_control_handover_pending", None)
                    self._persist.pop("group_control_handover_observation", None)
                    previous_members = self._persist.get("group_control_members", ())
                    selected_id = getattr(native_runtime, "selected_device_id", None)
                    if isinstance(previous_members, Sequence) and not isinstance(
                        previous_members, (str, bytes)
                    ):
                        secondary_members = [
                            device_id for device_id in previous_members
                            if device_id != selected_id
                        ]
                        if secondary_members:
                            await self._async_stop_group_members(
                                native_runtime, secondary_members
                            )
                    self._persist["group_control_members"] = []
                    command = self._phase_export_clamp_single_command(
                        command, selected_id
                    )
                    result = await native_runtime.async_execute_device_command(command)
                elif group_plan[1] is None:
                    self._last_group_control_diagnostics = build_group_control_diagnostics(
                        {}, {}, status=group_plan[0], phase="not_allocated"
                    )
                    await self._async_stop_group_members(
                        native_runtime,
                        self._persist.get("group_control_members", ()),
                    )
                    result = CommandExecutionResult(
                        status=CommandExecutionStatus.SKIPPED,
                        reason=group_plan[0],
                    )
                    self._persist["group_control_status"] = group_plan[0]
                else:
                    status, target_commands = group_plan
                    previous = self._persist.get("group_control_last_targets", {})
                    previous = previous if isinstance(previous, Mapping) else {}
                    lead_state = self._persist.get("group_control_lead_state")
                    active_group_id = (
                        lead_state.get("group_id")
                        if isinstance(lead_state, Mapping)
                        else None
                    )
                    pending_handover = self._persist.get(
                        "group_control_handover_pending"
                    )
                    pending_handover = (
                        pending_handover
                        if isinstance(pending_handover, Mapping)
                        and pending_handover.get("group_id")
                        == active_group_id
                        else None
                    )
                    if pending_handover is None:
                        self._persist.pop("group_control_handover_pending", None)
                    direction = (
                        "charge"
                        if any(item.input_limit_w > 0 for item in target_commands.values())
                        else "discharge"
                        if any(item.output_limit_w > 0 for item in target_commands.values())
                        else "idle"
                    )
                    signed_targets = {
                        device_id: (
                            float(item.input_limit_w)
                            if item.input_limit_w > 0
                            else -float(item.output_limit_w)
                            if item.output_limit_w > 0
                            else 0.0
                        )
                        for device_id, item in target_commands.items()
                    }
                    device_states = native_runtime.fresh_device_state_map()
                    self._last_group_control_diagnostics = build_group_control_diagnostics(
                        target_commands, device_states, status=status,
                        delivery_caps=self._group_delivery_caps,
                    )

                    def measured_flow(device_id: str) -> tuple[str | None, float, Any]:
                        state = device_states.get(device_id)
                        if state is None:
                            return None, 0.0, None
                        # Battery charging can continue from native PV after
                        # the AC input limit has reached zero. For a group
                        # handover, only AC input represents the controlled
                        # charge direction; using total battery charge here
                        # would keep the group waiting on PV production.
                        charge = state.ac_input_power_w
                        if not charge.valid or charge.value is None:
                            # Keep the existing conservative fallback on
                            # devices that do not report AC input power.
                            charge = state.charge_power_w
                        discharge = state.discharge_power_w
                        charge_w = (
                            max(0.0, float(charge.value))
                            if charge.valid and charge.value is not None
                            else 0.0
                        )
                        discharge_w = (
                            max(0.0, float(discharge.value))
                            if discharge.valid and discharge.value is not None
                            else 0.0
                        )
                        if charge_w >= discharge_w and charge_w > 0.5:
                            return "charge", charge_w, charge.observed_at
                        if discharge_w > 0.5:
                            return "discharge", discharge_w, discharge.observed_at
                        observed_at = max(
                            (
                                value.observed_at
                                for value in (charge, discharge)
                                if value.valid and value.observed_at is not None
                            ),
                            default=None,
                        )
                        return None, 0.0, observed_at

                    def zero_setpoints_confirmed(
                        device_id: str,
                    ) -> bool:
                        """Accept recent zero setpoint readback as stop confirmation.

                        Some devices do not publish a new physical power sample
                        for every setpoint update, and may not republish an
                        unchanged zero setpoint after the stop request. A recent
                        zero readback is a safe fallback when measured flow is
                        absent or stale; a newer active power sample still keeps
                        the handover paused below.
                        """
                        state = device_states.get(device_id)
                        setpoints = getattr(state, "setpoints", None)
                        if state is None or setpoints is None:
                            return False
                        now = dt_util.as_utc(self._clock.utc_now())
                        for measured in (
                            getattr(setpoints, "input_limit_w", None),
                            getattr(setpoints, "output_limit_w", None),
                        ):
                            if (
                                measured is None
                                or not measured.valid
                                or measured.value is None
                                or measured.observed_at is None
                            ):
                                return False
                            observed_at = dt_util.as_utc(measured.observed_at)
                            age_seconds = (now - observed_at).total_seconds()
                            if (
                                age_seconds < 0
                                or age_seconds > GROUP_HANDOVER_SETPOINT_MAX_AGE_SECONDS
                            ):
                                return False
                            try:
                                value = float(measured.value)
                            except (TypeError, ValueError, OverflowError):
                                return False
                            if (
                                not math.isfinite(value)
                                or abs(value) > GROUP_HANDOVER_POWER_TOLERANCE_W
                            ):
                                return False
                        return True

                    handover_ids: set[str] = set()
                    waiting_for_handover = False
                    handover_observation: dict[str, dict[str, Any]] = {}
                    if pending_handover is not None:
                        pending_devices = pending_handover.get("devices", {})
                        if isinstance(pending_devices, Mapping):
                            for device_id, pending_item in pending_devices.items():
                                if not isinstance(pending_item, Mapping):
                                    waiting_for_handover = True
                                    continue
                                handover_ids.add(str(device_id))
                                _, observed_w, observed_at = (
                                    measured_flow(str(device_id))
                                )
                                requested_at = dt_util.parse_datetime(
                                    str(pending_item.get("requested_at") or "")
                                )
                                if requested_at is not None:
                                    requested_at = dt_util.as_utc(requested_at)
                                if pending_item.get("require_physical_zero"):
                                    confirmed = bool(
                                        requested_at is not None and confirmed_ac_stop(
                                            device_states.get(str(device_id)),
                                            now=dt_util.as_utc(self._clock.utc_now()),
                                            requested_at=requested_at,
                                        )
                                    )
                                    handover_observation[str(device_id)] = {
                                        "physical_stop_confirmed": confirmed,
                                    }
                                    if not confirmed:
                                        waiting_for_handover = True
                                    continue
                                # The handover threshold is measured in watts.
                                # A detectable direction below that threshold
                                # is already within the safe zero tolerance.
                                flow_age_seconds = (
                                    (dt_util.as_utc(self._clock.utc_now())
                                     - dt_util.as_utc(observed_at)).total_seconds()
                                    if observed_at is not None
                                    else None
                                )
                                flow_observed_after_request = bool(
                                    observed_at is not None
                                    and requested_at is not None
                                    and dt_util.as_utc(observed_at) > requested_at
                                    and flow_age_seconds is not None
                                    and 0 <= flow_age_seconds
                                    <= GROUP_HANDOVER_FLOW_MAX_AGE_SECONDS
                                )
                                flow_still_active = bool(
                                    flow_observed_after_request
                                    and observed_w > GROUP_HANDOVER_POWER_TOLERANCE_W
                                )
                                flow_zero_confirmed = bool(
                                    flow_observed_after_request
                                    and observed_w <= GROUP_HANDOVER_POWER_TOLERANCE_W
                                )
                                setpoints_zero = zero_setpoints_confirmed(str(device_id))
                                handover_observation[str(device_id)] = {
                                    "flow_w": observed_w if flow_age_seconds is not None else None,
                                    "flow_age_seconds": flow_age_seconds,
                                    "flow_after_request": flow_observed_after_request,
                                    "flow_still_active": flow_still_active,
                                    "setpoints_zero": setpoints_zero,
                                }
                                if flow_still_active or not (
                                    flow_zero_confirmed
                                    or setpoints_zero
                                ):
                                    waiting_for_handover = True
                        else:
                            waiting_for_handover = True
                        if not waiting_for_handover:
                            self._persist.pop("group_control_handover_pending", None)
                            for device_id in handover_ids:
                                previous = {
                                    **previous,
                                    device_id: {"direction": "idle", "power_w": 0.0},
                                }
                    self._persist["group_control_handover_observation"] = handover_observation

                    if pending_handover is None:
                        reductions: set[str] = set()
                        increases: set[str] = set()
                        for device_id, target_value in signed_targets.items():
                            old_item = previous.get(device_id)
                            old_value = (
                                float(old_item.get("power_w", 0.0))
                                if isinstance(old_item, Mapping)
                                else 0.0
                            )
                            observed_direction, observed_w, observed_at = measured_flow(
                                device_id
                            )
                            target_direction = (
                                "charge" if target_value > 0.5
                                else "discharge" if target_value < -0.5
                                else None
                            )
                            target_magnitude = abs(target_value)
                            if isinstance(old_item, Mapping) and (
                                (old_value * target_value < -0.5)
                                or abs(target_value) + 0.5 < abs(old_value)
                            ):
                                same_direction_active_reduction = (
                                    old_value * target_value > 0.5
                                    and target_magnitude > 0.5
                                )
                                flow_age_seconds = (
                                    (dt_util.as_utc(self._clock.utc_now())
                                     - dt_util.as_utc(observed_at)).total_seconds()
                                    if observed_at is not None
                                    else None
                                )
                                flow_within_new_target = bool(
                                    same_direction_active_reduction
                                    and flow_age_seconds is not None
                                    and 0 <= flow_age_seconds
                                    <= GROUP_HANDOVER_FLOW_MAX_AGE_SECONDS
                                    and observed_direction in (None, target_direction)
                                    and observed_w <= (
                                        target_magnitude
                                        + GROUP_HANDOVER_POWER_TOLERANCE_W
                                    )
                                )
                                # A same-direction reduction is already safe when
                                # fresh physical flow is within its new target and
                                # the existing handover tolerance.
                                # Keep the existing zero handover for direction
                                # changes, zero targets, stale data, and flow that
                                # still exceeds the reduced target.
                                if not flow_within_new_target:
                                    reductions.add(device_id)
                            if (
                                abs(target_value) > abs(old_value) + 0.5
                                or old_value * target_value < -0.5
                            ):
                                increases.add(device_id)
                            if observed_direction is not None and (
                                observed_direction != target_direction
                                or observed_w > target_magnitude
                                + GROUP_HANDOVER_POWER_TOLERANCE_W
                            ):
                                reductions.add(device_id)

                        quarantined = {
                            device_id for device_id, cap in self._group_delivery_caps.items()
                            if cap == 0
                        }
                        if reductions and (increases or reductions.intersection(quarantined)):
                            handover_ids = reductions
                            self._persist["group_control_handover_pending"] = {
                                "group_id": active_group_id,
                                "devices": {
                                    device_id: {
                                        "requested_at": dt_util.as_utc(
                                            self._clock.utc_now()
                                        ).isoformat(),
                                        "require_physical_zero": device_id in quarantined,
                                    }
                                    for device_id in reductions
                                },
                            }
                            waiting_for_handover = True

                    if waiting_for_handover:
                        stop = DeviceCommand(
                            ac_mode="output",
                            input_limit_w=0.0,
                            output_limit_w=0.0,
                            reason="group_control_handover_wait",
                            should_write_mode=True,
                            should_write_input=True,
                            should_write_output=True,
                            metadata={"command_path": "group_safe_handover"},
                        )
                        stop_results = []
                        for device_id in sorted(handover_ids):
                            try:
                                stop_result = await native_runtime.async_execute_device_command(
                                    stop, device_id=device_id
                                )
                            except DeviceBackendExecutionError as err:
                                stop_results.append((device_id, err.result))
                                self._last_group_control_diagnostics = build_group_control_diagnostics(
                                    target_commands, device_states,
                                    status="group_handover_stop_failed",
                                    results=stop_results, phase="handover_stop",
                                    delivery_caps=self._group_delivery_caps,
                                )
                                raise
                            stop_results.append((device_id, stop_result))
                        failed_stop = next((
                            (device_id, item) for device_id, item in stop_results
                            if item.status is CommandExecutionStatus.FAILED
                            or (
                                item.status is CommandExecutionStatus.SKIPPED
                                and item.reason != "native_setpoints_unchanged"
                            )
                        ), None)
                        if failed_stop is not None:
                            self._persist.pop("group_control_handover_pending", None)
                            await self._async_stop_group_members(
                                native_runtime, list(target_commands)
                            )
                            failed_id, failed_result = failed_stop
                            result = CommandExecutionResult(
                                status=failed_result.status,
                                reason=(
                                    f"group_handover_stop_failed:{failed_id}:"
                                    f"{failed_result.reason}"
                                ),
                                error=failed_result.error,
                            )
                            self._persist["group_control_status"] = result.reason
                        else:
                            # Keep the original stop-request time across retries.
                            # Replacing it after every accepted stop write makes
                            # a zero-flow sample look older than the request.
                            # Completion still needs fresh zero telemetry.
                            self._persist["group_control_status"] = (
                                "group_control_handover_waiting_for_zero"
                            )
                            result = CommandExecutionResult(
                                status=CommandExecutionStatus.SKIPPED,
                                reason="group_control_handover_waiting_for_zero",
                            )

                    if waiting_for_handover:
                        self._last_group_control_diagnostics = build_group_control_diagnostics(
                            target_commands,
                            device_states,
                            status=result.reason,
                            results=stop_results,
                            phase="handover_stop",
                            delivery_caps=self._group_delivery_caps,
                        )
                        self._persist.update(
                            confirmed_command_state_updates(
                                command,
                                result,
                                current_last_set_input_w=self._persist.get(
                                    "last_set_input_w"
                                ),
                                current_last_set_output_w=self._persist.get(
                                    "last_set_output_w"
                                ),
                            )
                        )
                        self._store_command_execution_result(result)
                        return result
                    ordered_ids = list(target_commands)
                    target_order = {
                        device_id: index for index, device_id in enumerate(ordered_ids)
                    }
                    # Reduce or unwind existing output before increasing any
                    # member, keeping transient group power within the new goal.
                    ordered_ids.sort(
                        key=lambda device_id: (
                            0
                            if (
                                isinstance(previous.get(device_id), Mapping)
                                and (
                                    previous[device_id].get("direction") != direction
                                    or abs(signed_targets[device_id])
                                    < abs(float(previous[device_id].get("power_w", 0.0)))
                                )
                            )
                            else 1,
                            target_order[device_id],
                        )
                    )
                    results: list[tuple[str, CommandExecutionResult]] = []
                    failed_member = None
                    for device_id in ordered_ids:
                        try:
                            member_result = await native_runtime.async_execute_device_command(
                                target_commands[device_id], device_id=device_id
                            )
                        except DeviceBackendExecutionError as err:
                            results.append((device_id, err.result))
                            self._last_group_control_diagnostics = build_group_control_diagnostics(
                                target_commands, device_states,
                                status="group_member_command_failed", results=results,
                                delivery_caps=self._group_delivery_caps,
                            )
                            raise
                        results.append((device_id, member_result))
                        if member_result.status is CommandExecutionStatus.FAILED or (
                            member_result.status is CommandExecutionStatus.SKIPPED
                            and member_result.reason != "native_setpoints_unchanged"
                        ):
                            failed_member = (device_id, member_result)
                            break
                    if failed_member is not None:
                        failed_id, failed_result = failed_member
                        await self._async_stop_group_members(
                            native_runtime, list(target_commands)
                        )
                        result = CommandExecutionResult(
                            status=failed_result.status,
                            reason=(
                                f"group_member_command_failed:{failed_id}:"
                                f"{failed_result.reason}"
                            ),
                            error=failed_result.error,
                        )
                        self._persist["group_control_status"] = result.reason
                    else:
                        self._persist["group_control_members"] = list(target_commands)
                        self._persist["group_control_last_targets"] = {
                            device_id: {
                                "direction": direction,
                                "power_w": signed_targets[device_id],
                            }
                            for device_id in target_commands
                        }
                        if direction != "idle" or group_idle_output_confirmed({
                            device_id: (
                                max(0.0, float(state.discharge_power_w.value))
                                if (state := device_states.get(device_id)) is not None
                                and state.discharge_power_w.valid
                                and state.discharge_power_w.value is not None
                                else None
                            )
                            for device_id in target_commands
                        }):
                            self._persist.update(
                                confirmed_group_target_state_updates(signed_targets)
                            )
                        # The next strategy cycle must start from the power
                        # actually allocated to the group. The strategy's own
                        # previous decision can already be near zero while the
                        # regulated members are still discharging after a load
                        # drop; using it would abruptly idle every member.
                        self._persist["prev_discharge_w"] = (
                            sum(
                                abs(signed_targets[device_id])
                                for device_id in target_commands
                            )
                            if direction == "discharge"
                            else 0.0
                        )
                        applied = any(
                            member_result.status is CommandExecutionStatus.APPLIED
                            for _, member_result in results
                        )
                        result = CommandExecutionResult(
                            status=(
                                CommandExecutionStatus.APPLIED
                                if applied
                                else CommandExecutionStatus.SKIPPED
                            ),
                            reason=status,
                            mode_written=any(
                                member_result.mode_written
                                for _, member_result in results
                            ),
                            input_written=any(
                                member_result.input_written
                                for _, member_result in results
                            ),
                            output_written=any(
                                member_result.output_written
                                for _, member_result in results
                            ),
                        )
                        self._persist["group_control_status"] = status
                    self._last_group_control_diagnostics = build_group_control_diagnostics(
                        target_commands, device_states, status=result.reason, results=results,
                        delivery_caps=self._group_delivery_caps,
                    )
                self._persist.update(
                    confirmed_command_state_updates(
                        command,
                        result,
                        current_last_set_input_w=self._persist.get(
                            "last_set_input_w"
                        ),
                        current_last_set_output_w=self._persist.get(
                            "last_set_output_w"
                        ),
                    )
                )
            else:
                # V6 commands may only use the native per-system adapter. A
                # disabled/unavailable native path or an unconverted V5 entry
                # must never reach the legacy HA entity writers.
                result = CommandExecutionResult(
                    status=CommandExecutionStatus.SKIPPED,
                    reason=(
                        "native_control_disabled"
                        if self.entry.data.get("connection_type") == "native"
                        else "native_setup_required"
                    ),
                )
        except DeviceBackendExecutionError as err:
            self._store_command_execution_result(err.result)
            raise

        self._store_command_execution_result(result)
        return result


    def _get_setting(self, key: str, default: float) -> float:
        try:
            val = self.entry.options.get(key, default)
            return float(val)
        except Exception:
            return float(default)

    def _phase_export_limit_entity(self) -> str | None:
        entity_id = self.entry.options.get(
            CONF_PHASE_EXPORT_LIMIT_ENTITY,
            self.entry.data.get(CONF_PHASE_EXPORT_LIMIT_ENTITY),
        )
        return str(entity_id) if entity_id else None

    def _phase_export_limit_value(self, key: str, default: float) -> float:
        value = self.entry.options.get(key, self.entry.data.get(key, default))
        try:
            return float(value)
        except (TypeError, ValueError):
            return float(default)

    def _phase_export_limit_configs(self) -> tuple[list[dict[str, Any]], bool]:
        """Return ``(limit records, scope_based)``.

        Limits of the selected EnergyScope take precedence; the entry-level
        options describe one limit for installations without scopes.
        """

        scope = getattr(self, "_energy_scope", None)
        scope_limits = (
            scope.get("phase_export_limits") if isinstance(scope, Mapping) else None
        )
        if scope_limits:
            return [dict(limit) for limit in active_phase_export_limits(scope_limits)], True
        entity_id = self._phase_export_limit_entity()
        if not entity_id:
            return [], False
        raw_pv_entities = self.entry.options.get(
            CONF_PHASE_EXPORT_PV_ENTITIES,
            self.entry.data.get(CONF_PHASE_EXPORT_PV_ENTITIES),
        )
        return [
            {
                "phase": None,
                "power_entity": entity_id,
                "limit_w": self._phase_export_limit_value(
                    CONF_PHASE_EXPORT_LIMIT_W, DEFAULT_PHASE_EXPORT_LIMIT_W
                ),
                "buffer_w": self._phase_export_limit_value(
                    CONF_PHASE_EXPORT_BUFFER_W, DEFAULT_PHASE_EXPORT_BUFFER_W
                ),
                "fallback_output_w": self._phase_export_limit_value(
                    CONF_PHASE_EXPORT_FALLBACK_OUTPUT_W,
                    DEFAULT_PHASE_EXPORT_FALLBACK_OUTPUT_W,
                ),
                "pv_entities": list(raw_pv_entities)
                if isinstance(raw_pv_entities, (list, tuple))
                else [],
            }
        ], False

    def _evaluate_phase_export_config(
        self,
        config: Mapping[str, Any],
        *,
        last_output_w: Any,
        measured_output_w: float | None = None,
        requested_max_output_w: float | None = None,
        history_key: str = "single",
        feedback_output_w: Any = None,
        feedback_observed_at: Any = None,
    ) -> tuple[float | None, dict[str, Any]]:
        """Read the sensors of one limit record and evaluate it."""

        pv_entities = config.get("pv_entities") or ()
        phase_pv_power_w = None
        phase_pv_valid = True
        if pv_entities:
            # An invalid PV sensor counts as 0 W at night (no PV possible)
            # and stops the fallback output during the day.
            phase_pv_power_w, phase_pv_valid = resolve_phase_pv_power(
                [
                    self._phase_export_sensor_watts(
                        self.hass.states.get(str(pv_entity_id))
                    )
                    for pv_entity_id in pv_entities
                    if pv_entity_id
                ],
                sun_below_horizon=self._state("sun.sun") == "below_horizon",
            )
        power_entity = str(config.get("power_entity") or "")
        direct_phase = power_entity.removeprefix("ksem:") if power_entity.startswith("ksem:") else None
        phase_state = None if direct_phase else self.hass.states.get(power_entity)
        phase_power_age_s = None
        phase_reading_id = None
        direct_power = None
        if direct_phase in ("l1", "l2", "l3") and self.entities.grid_mode == GRID_MODE_KSEM:
            if self._shelly_last_read_at is not None:
                phase_reading_id = dt_util.as_utc(self._shelly_last_read_at)
                phase_power_age_s = max(0.0, (dt_util.as_utc(self._clock.utc_now()) - phase_reading_id).total_seconds())
                direct_power = self._shelly_phase_power_w.get({"l1": "a", "l2": "b", "l3": "c"}[direct_phase])
        elif phase_state is not None:
            # Count from the last value change: integrations may write the
            # last known value again while the device is offline, which
            # renews last_reported without a new measurement.
            changed = getattr(phase_state, "last_changed", None) or getattr(
                phase_state, "last_updated", None
            )
            if changed is not None:
                phase_reading_id = dt_util.as_utc(changed)
                phase_power_age_s = max(
                    0.0,
                    (
                        dt_util.as_utc(self._clock.utc_now()) - phase_reading_id
                    ).total_seconds(),
                )
        # The phase reading lags the command (device ramp + meter interval).
        # Track the commands of the settle window so the cap does not act
        # twice on a reading that still shows an older command.
        histories = getattr(self, "_phase_export_command_histories", None)
        if histories is None:
            histories = self._phase_export_command_histories = {}
        history = histories.setdefault(
            f"{history_key}:{config.get('phase')}", PhaseExportCommandHistory()
        )
        feedback_guard = getattr(self, "_phase_export_feedback_guard", None)
        phase_command_at = (
            feedback_guard.sent_at_for(power_entity)
            if feedback_guard is not None
            else None
        )
        recent_output_range_w = history.observe(
            self._clock.monotonic(), last_output_w or 0.0, phase_power_age_s,
            measured_output_w=feedback_output_w,
            measured_at=feedback_observed_at,
            phase_reading_at=phase_reading_id,
            phase_command_at=phase_command_at,
            now_utc=dt_util.as_utc(self._clock.utc_now()),
            max_feedback_after_phase_s=PHASE_EXPORT_FEEDBACK_AFTER_PHASE_MAX_S,
        )
        guards = getattr(self, "_phase_export_reading_guards", None)
        if guards is None:
            guards = self._phase_export_reading_guards = {}
        guard = guards.setdefault(
            f"{history_key}:{config.get('phase')}", PhaseExportReadingGuard()
        )
        previous_phase_cap = guard.previous_cap(phase_reading_id)
        cap_w, status = evaluate_phase_export_limit(
            config,
            same_reading_cap_w=previous_phase_cap,
            recent_output_range_w=recent_output_range_w,
            phase_power_w=direct_power if direct_phase else self._phase_export_sensor_watts(phase_state),
            phase_power_age_s=phase_power_age_s,
            last_output_w=last_output_w,
            measured_output_w=measured_output_w,
            phase_pv_power_w=phase_pv_power_w,
            phase_pv_valid=phase_pv_valid,
            requested_max_output_w=requested_max_output_w,
        )
        status["same_phase_reading"] = previous_phase_cap is not None
        status["phase_reading_changed_at"] = (
            phase_reading_id.isoformat() if phase_reading_id is not None else None
        )
        guard.record(
            phase_reading_id,
            cap_w,
            valid=status.get("phase_power_w") is not None,
        )
        # More export than battery and configured PV can deliver: the sensor
        # is probably inverted or a PV source on the phase is not configured.
        checks = getattr(self, "_phase_export_plausibility", None)
        if checks is None:
            checks = self._phase_export_plausibility = {}
        key = f"{history_key}:{config.get('phase')}"
        was_implausible = bool(
            getattr(self, "_phase_export_implausible", {}).get(key)
        )
        implausible = checks.setdefault(key, PhaseExportPlausibility()).observe(
            self._clock.monotonic(),
            status.get("phase_power_w"),
            max(
                _to_float(last_output_w, 0.0) or 0.0,
                _to_float(measured_output_w, 0.0) or 0.0,
                max(recent_output_range_w) if recent_output_range_w else 0.0,
            ),
            phase_pv_power_w,
        )
        status["phase_reading_implausible"] = implausible
        if implausible != was_implausible:
            if not hasattr(self, "_phase_export_implausible"):
                self._phase_export_implausible = {}
            self._phase_export_implausible[key] = implausible
            if implausible:
                _LOGGER.warning(
                    "Phase export limit: %s reports more export (%s W) than the "
                    "battery and the configured PV sensors deliver. Check the "
                    "sign of the sensor (positive = import) and whether another "
                    "PV source feeds this phase",
                    config.get("power_entity"),
                    status.get("phase_export_w"),
                )
        return cap_w, status

    @staticmethod
    def _phase_export_sensor_watts(state: Any) -> float | None:
        """Return a sensor state in W (kW converted, other units invalid)."""

        if state is None:
            return None
        return power_to_watts(
            _to_float(getattr(state, "state", None), None),
            (getattr(state, "attributes", None) or {}).get("unit_of_measurement"),
        )

    def _phase_export_topology(self) -> dict[str, Any] | None:
        from .const import CONF_ELECTRICAL_TOPOLOGY
        from .electrical_topology import normalize_electrical_topology

        try:
            return normalize_electrical_topology(
                self.entry.options.get(CONF_ELECTRICAL_TOPOLOGY)
            )
        except (TypeError, ValueError):
            return None

    def _phase_export_cap_w(
        self,
        measured_output_w: float | None = None,
        requested_max_output_w: float | None = None,
        group_controlled: bool = False,
        feedback_observed_at: Any = None,
    ) -> float | None:
        """Return this cycle's output cap from the phase export limit, if set.

        Also records ``_last_phase_export_status`` for diagnostics. Scope
        limits of a controlled group are enforced per phase by the group
        allocation instead (see ``_group_phase_export_topology``).
        """

        configs, scope_based = self._phase_export_limit_configs()
        self._phase_export_group_deferred = bool(scope_based and group_controlled)
        if self._phase_export_group_deferred:
            return None
        if scope_based:
            selected_device_id = self.entry.options.get(
                CONF_NATIVE_ZENDURE_SELECTED_DEVICE
            ) or self.entry.data.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE)
            if configs and phase_assignment_unknown(
                self._phase_export_topology(), str(selected_device_id or "")
            ):
                status = phase_assignment_status(str(selected_device_id or ""))
                self._last_phase_export_status = {**status, "phases": [status]}
                return 0.0
            configs = list(
                select_phase_limits_for_device(
                    configs,
                    device_phases(
                        self._phase_export_topology(), str(selected_device_id or "")
                    ),
                )
            )
        if not configs:
            self._last_phase_export_status = {"state": "disabled", "phases": []}
            return None
        tracker = getattr(self, "_phase_export_command_tracker", None)
        if tracker is None:
            tracker = self._phase_export_command_tracker = PhaseExportCommandTracker()
        last_output_w = self._persist.get("last_set_output_w", 0.0)
        # Device telemetry lags the phase meter: use it only once the
        # command has settled.
        feedback_output_w = measured_output_w
        if not tracker.observe(last_output_w or 0.0):
            measured_output_w = None
        results = [
            self._evaluate_phase_export_config(
                config,
                last_output_w=last_output_w,
                measured_output_w=measured_output_w,
                requested_max_output_w=requested_max_output_w,
                feedback_output_w=feedback_output_w,
                feedback_observed_at=feedback_observed_at,
            )
            for config in configs
        ]
        capped = [item for item in results if item[0] is not None]
        if not capped:
            self._last_phase_export_status = {
                "state": "disabled",
                "phases": [status for _, status in results],
            }
            return None
        cap_w, status = min(capped, key=lambda item: item[0])
        self._last_phase_export_status = {
            **status,
            "phases": [item_status for _, item_status in results],
        }
        return cap_w

    def _group_phase_export_topology(
        self,
        topology: Mapping[str, Any],
        members: Sequence[str],
        scope: Mapping[str, Any],
    ) -> tuple[Mapping[str, Any], list[dict[str, Any]]]:
        """Add this cycle's phase export caps to the allocation topology.

        All group members on one limited phase share that phase's headroom:
        the cap is based on their combined last commanded output.
        """

        limits = active_phase_export_limits(scope.get("phase_export_limits") or ())
        if not limits:
            return topology, []
        last_outputs = getattr(self, "_phase_export_group_outputs", {})
        caps: dict[str, float] = {}
        statuses: list[dict[str, Any]] = []
        statuses.extend(
            phase_assignment_status(device_id)
            for device_id in members
            if phase_assignment_unknown(topology, device_id)
        )
        for limit in limits:
            phase = limit.get("phase")
            phase_members = [
                device_id
                for device_id in members
                if phase in device_phases(topology, device_id)
            ]
            if not phase_members:
                continue
            cap_w, status = self._evaluate_phase_export_config(
                limit,
                last_output_w=sum(
                    float(last_outputs.get(device_id, 0.0) or 0.0)
                    for device_id in phase_members
                ),
                history_key="group",
            )
            status["device_ids"] = phase_members
            statuses.append(status)
            if cap_w is not None:
                caps[str(phase)] = cap_w
        if not caps:
            return topology, statuses
        return topology_with_phase_export_caps(topology, caps), statuses

    def _phase_export_clamp_single_command(
        self, command: DeviceCommand, selected_id: Any
    ) -> DeviceCommand:
        """Cap a single-device command when group allocation did not run.

        Scope limits of a controlled group are normally enforced by the group
        allocation. If the group plan is bypassed (e.g. native PV
        passthrough), the selected device is commanded alone and must still
        respect the limit of its phase.
        """

        if not getattr(self, "_phase_export_group_deferred", False):
            return command
        output_w = float(command.output_limit_w or 0.0)
        if output_w <= 0.0:
            self._phase_export_group_outputs = {}
            return command
        configs, _ = self._phase_export_limit_configs()
        if configs and phase_assignment_unknown(
            self._phase_export_topology(), str(selected_id or "")
        ):
            status = phase_assignment_status(str(selected_id or ""))
            self._last_phase_export_status = {**status, "phases": [status]}
            self._phase_export_group_outputs = {str(selected_id): 0.0}
            return replace(command, output_limit_w=0.0)
        configs = select_phase_limits_for_device(
            configs,
            device_phases(self._phase_export_topology(), str(selected_id or "")),
        )
        last_outputs = getattr(self, "_phase_export_group_outputs", {})
        results = [
            self._evaluate_phase_export_config(
                config,
                last_output_w=float(last_outputs.get(selected_id, 0.0) or 0.0),
                requested_max_output_w=output_w,
                history_key="group",
            )
            for config in configs
        ]
        capped = [item for item in results if item[0] is not None]
        if capped:
            cap_w, status = min(capped, key=lambda item: item[0])
            self._last_phase_export_status = {
                **status,
                "phases": [item_status for _, item_status in results],
            }
            if cap_w < output_w:
                output_w = cap_w
                command = replace(command, output_limit_w=cap_w)
        self._phase_export_group_outputs = {str(selected_id): output_w}
        return command

    def _record_group_phase_export(
        self,
        statuses: list[dict[str, Any]],
        outputs_by_device: Mapping[str, float],
        partial: bool,
    ) -> None:
        self._phase_export_group_outputs = dict(outputs_by_device)
        for status in statuses:
            cap_w = status.get("cap_w")
            if cap_w is None or status.get("state") != "ok":
                continue
            used_w = sum(
                float(outputs_by_device.get(device_id, 0.0))
                for device_id in status.get("device_ids", ())
            )
            if partial and cap_w - used_w < 1.0:
                status["state"] = PHASE_EXPORT_STATE_LIMITING
        if statuses:
            worst = min(
                statuses,
                key=lambda item: (
                    {"fallback": 0, "limiting": 1}.get(item.get("state"), 2),
                    item.get("cap_w") if item.get("cap_w") is not None else math.inf,
                ),
            )
            self._last_phase_export_status = {**worst, "phases": statuses}

    def _group_grid_debug_sources(self) -> dict[str, list[dict[str, Any]]]:
        """Record grid inputs in configured order without exposing entity IDs."""
        mode = self.entities.grid_mode
        if mode == GRID_MODE_NONE or mode in GRID_MODE_DIRECT_METERS:
            return {}
        if self.entities.grid_power_entities:
            sources = {"signed": self.entities.grid_power_entities}
        elif self.entities.grid_phase_power_entities:
            sources = {"phase": self.entities.grid_phase_power_entities}
        elif self.entities.grid_import_entities or self.entities.grid_export_entities:
            sources = {
                "import": self.entities.grid_import_entities,
                "export": self.entities.grid_export_entities,
            }
        elif mode == GRID_MODE_SINGLE and self.entities.grid_power:
            sources = {"signed": [self.entities.grid_power]}
        elif mode == GRID_MODE_SPLIT:
            sources = {
                "import": [self.entities.grid_import] if self.entities.grid_import else [],
                "export": [self.entities.grid_export] if self.entities.grid_export else [],
            }
        else:
            return {}
        now = self._clock.utc_now()
        result = {}
        for role, entity_ids in sources.items():
            readings = []
            for index, entity_id in enumerate(entity_ids or (), 1):
                state = self.hass.states.get(entity_id)
                value = _to_float(self._state(entity_id), None)
                if value is not None and not math.isfinite(value):
                    value = None
                updated = getattr(state, "last_updated", None)
                age = (now - updated).total_seconds() if updated is not None else None
                readings.append({"index": index, "power_w": value, "age_s": age})
            result[role] = readings
        return result

    def _get_grid(self) -> tuple[float | None, float | None]:
        """
        Returns (import_w, export_w).
        import_w > 0 means importing from grid
        export_w > 0 means exporting to grid
        """
        mode = self.entities.grid_mode

        if mode == GRID_MODE_NONE:
            return None, None

        if mode in GRID_MODE_DIRECT_METERS:
            gp = self._shelly_grid_power_w
            if mode == GRID_MODE_KSEM and (
                self._shelly_last_read_at is None or
                (dt_util.as_utc(self._clock.utc_now()) - dt_util.as_utc(self._shelly_last_read_at)).total_seconds() > 45
            ):
                return None, None
            if gp is None:
                return None, None
            if gp >= 0:
                return gp, 0.0
            return 0.0, abs(gp)

        if self.entities.grid_power_entities:
            readings = [
                _to_float(self._state(entity_id), None)
                for entity_id in self.entities.grid_power_entities
            ]
            if any(value is None or not math.isfinite(float(value)) for value in readings):
                return None, None
            signed_power = sum(float(value) for value in readings)
            return (
                (signed_power, 0.0)
                if signed_power >= 0
                else (0.0, abs(signed_power))
            )

        if self.entities.grid_phase_power_entities:
            readings = [
                _to_float(self._state(entity_id), None)
                for entity_id in self.entities.grid_phase_power_entities
            ]
            if any(value is None or not math.isfinite(float(value)) for value in readings):
                return None, None
            return (
                sum(max(0.0, float(value)) for value in readings),
                sum(max(0.0, -float(value)) for value in readings),
            )

        if self.entities.grid_import_entities or self.entities.grid_export_entities:
            imports = [
                _to_float(self._state(entity_id), None)
                for entity_id in self.entities.grid_import_entities
            ]
            exports = [
                _to_float(self._state(entity_id), None)
                for entity_id in self.entities.grid_export_entities
            ]
            if (
                not imports
                or not exports
                or any(value is None or not math.isfinite(float(value)) for value in imports + exports)
            ):
                return None, None
            return sum(float(value) for value in imports), sum(float(value) for value in exports)

        if mode == GRID_MODE_SINGLE and self.entities.grid_power:
            gp = _to_float(self._state(self.entities.grid_power), None)
            if gp is None:
                return None, None
            gp = float(gp)
            if gp >= 0:
                return gp, 0.0
            return 0.0, abs(gp)

        if mode == GRID_MODE_SPLIT and self.entities.grid_import and self.entities.grid_export:
            gi = _to_float(self._state(self.entities.grid_import), None)
            ge = _to_float(self._state(self.entities.grid_export), None)
            if gi is None or ge is None:
                return None, None
            return float(gi), float(ge)

        return None, None

    def _get_grid_state_age_seconds(self, now: datetime) -> float | None:
        """Return the age of the oldest configured HA grid reading.

        Direct Shelly reads do not expose a source timestamp, so their freshness
        is represented by the measured acquisition duration instead.
        """

        if self.entities.grid_power_entities or self.entities.grid_phase_power_entities:
            entity_ids = self.entities.grid_power_entities or self.entities.grid_phase_power_entities
        elif self.entities.grid_import_entities or self.entities.grid_export_entities:
            entity_ids = self.entities.grid_import_entities + self.entities.grid_export_entities
        elif self.entities.grid_mode == GRID_MODE_SINGLE:
            entity_ids = (self.entities.grid_power,)
        elif self.entities.grid_mode == GRID_MODE_SPLIT:
            entity_ids = (self.entities.grid_import, self.entities.grid_export)
        else:
            return None

        if any(not entity_id for entity_id in entity_ids):
            return None
        states = [self.hass.states.get(entity_id) for entity_id in entity_ids]
        if not states or any(state is None for state in states):
            return None

        now_utc = dt_util.as_utc(now)
        ages = [
            max(
                0.0,
                (
                    now_utc
                    - dt_util.as_utc(
                        getattr(state, "last_reported", None)
                        or state.last_updated
                    )
                ).total_seconds(),
            )
            for state in states
        ]
        return max(ages)

    def _configured_pv_entities(self) -> tuple[str, ...]:
        """Return the sources belonging to the selected energy scope."""

        return (
            self.entities.pv_entities
            if self._energy_scope
            else (self.entities.pv,) if self.entities.pv else ()
        )

    async def _async_refresh_shelly_grid_power(self) -> None:
        """Refresh the configured local Shelly grid reading."""

        mode = self.entities.grid_mode
        if mode not in GRID_MODE_DIRECT_METERS:
            return

        started = self._clock.monotonic()
        if mode == GRID_MODE_KSEM:
            model_name = "KOSTAL KSEM"
        elif mode in GRID_MODE_SHELLY_PRO_3EM_OPTIONS:
            model_name = "Shelly Pro 3EM"
        else:
            model_name = "Shelly 3EM"
        try:
            if mode == GRID_MODE_KSEM:
                reading = await async_read_ksem(**self._ksem_config)
            elif mode == GRID_MODE_SHELLY_PRO_3EM_MODBUS:
                reading = await async_read_shelly_pro_3em_modbus(
                    host=self._shelly_pro_3em_host,
                    timeout_seconds=DIRECT_SHELLY_REQUEST_TIMEOUT_S,
                )
            elif mode == GRID_MODE_SHELLY_PRO_3EM:
                from homeassistant.helpers.aiohttp_client import async_get_clientsession

                reading = await async_read_shelly_pro_3em_reading(
                    async_get_clientsession(self.hass),
                    host=self._shelly_pro_3em_host,
                    password=self._shelly_pro_3em_password,
                    auth=self._shelly_digest,
                    timeout_seconds=DIRECT_SHELLY_REQUEST_TIMEOUT_S,
                )
            else:
                from homeassistant.helpers.aiohttp_client import async_get_clientsession

                grid_power_w = await async_read_shelly_3em_power(
                    async_get_clientsession(self.hass),
                    host=self._shelly_3em_host,
                    password=self._shelly_3em_password,
                    timeout_seconds=1.5,
                )
                reading = ShellyPro3EMReading(total_power_w=grid_power_w)
            self._shelly_grid_power_w = _to_float(reading.total_power_w, None)
            self._shelly_phase_power_w = {
                "a": _to_float(reading.phase_a_power_w, None),
                "b": _to_float(reading.phase_b_power_w, None),
                "c": _to_float(reading.phase_c_power_w, None),
            }
            self._shelly_last_read_at = (
                self._clock.utc_now()
                if self._shelly_grid_power_w is not None
                else None
            )
            self._shelly_last_read_duration_s = max(
                0.0, self._clock.monotonic() - started
            )
        except Exception as err:
            self._shelly_grid_power_w = None
            self._shelly_phase_power_w = {"a": None, "b": None, "c": None}
            self._shelly_last_read_at = None
            self._shelly_last_read_duration_s = max(
                0.0, self._clock.monotonic() - started
            )
            reason = (
                str(err)
                if isinstance(err, (ShellyPro3EMError, Shelly3EMError, KsemError))
                else type(err).__name__
            )
            transport_name = (
                "Modbus TCP"
                if mode in (GRID_MODE_SHELLY_PRO_3EM_MODBUS, GRID_MODE_KSEM)
                else "local HTTP"
                if mode == GRID_MODE_SHELLY_PRO_3EM
                else "local HTTP"
            )
            if reason != self._shelly_last_error:
                _LOGGER.warning(
                    "%s %s grid reading is unavailable (%s)",
                    transport_name,
                    model_name,
                    reason,
                )
            self._shelly_last_error = reason
            return

        if self._shelly_last_error is not None:
            _LOGGER.info("Local %s grid reading recovered", model_name)
        self._shelly_last_error = None

    def _get_import_market_price(self, now: datetime) -> MarketPrice:
        """Build the canonical import price from the configured V4.5 sources."""

        source = GenericStatePriceSource(
            entity_id=self.entities.price_now or "not_configured",
            state_getter=self.hass.states.get,
        )
        current_price = MarketPriceSourceAdapter(
            source=source,
            normalizer=NumericPriceNormalizer(now=now),
            direction=MarketPriceDirection.IMPORT,
            active_currency=self.price_currency.code,
        ).read()

        forecast_trace: dict[str, object] | None = (
            {} if self._debug_recorder.is_active else None
        )
        forecast = read_import_price_forecast(
            entity_ids=(self.entities.price_export, self.entities.price_now),
            state_getter=self.hass.states.get,
            now=now,
            default_timezone=dt_util.get_default_time_zone(),
            parse_datetime=dt_util.parse_datetime,
            active_currency=self.price_currency.code,
            diagnostics=forecast_trace,
        )
        self._import_price_forecast_trace = forecast_trace

        return replace(current_price, forecast=forecast)

    def _normalize_offgrid_mode(self, raw: Any) -> str:
        if raw is None:
            return "not_configured"

        value = str(raw).strip().lower()

        if value in ("off", "aus", "0", "disabled"):
            return "off"

        if value in ("normal", "on"):
            return "normal"

        if value in ("eco", "economic", "ökonomisch", "oekonomisch"):
            return "eco"

        if value in ("unknown", "unavailable", "none", ""):
            return "unknown"

        return "unknown"

    def _get_soc_limit(self) -> int | None:
        native = getattr(self, "native_zendure", None)
        if native is not None and native.control_enabled:
            state = native.selected_device_state()
            if state is None:
                return None
            # ``socLimit`` is the device-reported SoC-limit state.  Do not
            # infer it from the current SoC and the configured minSoc/socSet:
            # those are setpoints, whereas socLimit tells us whether the BMS
            # is actually blocking charge or discharge right now.
            measured = state.diagnostics.get("socLimit")
            if measured is None or not measured.valid:
                return None
            value = _to_float(measured.value, None)
            if value is None or value not in (0, 1, 2):
                return None
            return int(value)
        if not self.entities.soc_limit:
            return None
        raw = self._state(self.entities.soc_limit)
        val = _to_float(raw, None)
        if val is None:
            return None
        try:
            return int(val)
        except Exception:
            return None

    def _get_battery_capacity(self) -> float:
        native = getattr(self, "native_zendure", None)
        if native is not None and (
            native.control_enabled or self.entry.data.get("connection_type") == "native"
        ):
            capacity = native.selected_capacity()
            if capacity.reason == "unknown_pack_profile":
                override = _to_float(self.entry.options.get("native_capacity_override_kwh"), None)
                if override is not None and math.isfinite(override) and override > 0:
                    return override
            return capacity.capacity_kwh or 0.0
        pack_capacity = float(self.entry.data.get(CONF_PACK_CAPACITY_KWH, 0))

        packs = self._get_setting(
            SETTING_BATTERY_PACKS,
            DEFAULT_BATTERY_PACKS,
        )

        try:
            packs = int(packs)
        except Exception:
            packs = DEFAULT_BATTERY_PACKS

        if pack_capacity <= 0 or packs <= 0:
            return 0.0

        return pack_capacity * packs

    def _stable_iso_minute(self, value: datetime | None) -> str | None:
        """Return a stable ISO timestamp rounded to full minutes.

        This avoids Recorder churn from second/microsecond jitter in timestamp
        sensors. Learned planning works in 15-minute slots, so second-level
        precision is not useful for Home Assistant states.
        """
        if value is None:
            return None

        try:
            dt = dt_util.as_local(value)
            dt = dt.replace(second=0, microsecond=0)
            return dt.isoformat()
        except Exception:
            return None

    def _learning_slot_start(self, ts: datetime) -> datetime:
        """Return the local 15-minute slot start for a timestamp."""
        local = dt_util.as_local(ts)

        minute = (local.minute // 15) * 15

        slot_local = local.replace(
            minute=minute,
            second=0,
            microsecond=0,
        )

        return dt_util.as_utc(slot_local)

    def _update_learned_load_history(
        self,
        now: datetime,
        house_load_w: float,
    ) -> None:
        """Accumulate learned house-load energy into 15-minute slots.

        Stored format:
            learned_load_slots = {
                "<slot_start_utc_iso>": energy_kwh
            }

        We store already aggregated 15-minute slot energy, not every 10-second
        sample, so the Store remains small enough for long-term use.
        """
        now_utc = dt_util.as_utc(now)

        slots_raw = self._persist.get("learned_load_slots", {})
        if not isinstance(slots_raw, dict):
            slots_raw = {}

        last_raw = self._persist.get("learned_load_last_ts")
        if not last_raw:
            self._persist["learned_load_last_ts"] = now_utc.isoformat()
            self._persist["learned_load_slots"] = slots_raw
            return

        try:
            last_dt = dt_util.parse_datetime(str(last_raw))
            if last_dt is None:
                raise ValueError("invalid learned_load_last_ts")
            last_utc = dt_util.as_utc(last_dt)
        except Exception:
            self._persist["learned_load_last_ts"] = now_utc.isoformat()
            self._persist["learned_load_slots"] = slots_raw
            return

        delta_seconds = (now_utc - last_utc).total_seconds()

        if delta_seconds <= 0:
            self._persist["learned_load_last_ts"] = now_utc.isoformat()
            self._persist["learned_load_slots"] = slots_raw
            return

        max_gap_seconds = max(60.0, float(UPDATE_INTERVAL) * 3.0)
        usable_seconds = min(delta_seconds, max_gap_seconds)

        load_w = max(0.0, min(float(house_load_w or 0.0), 20000.0))
        energy_kwh = load_w * (usable_seconds / 3600.0) / 1000.0

        if energy_kwh > 0.0:
            midpoint = last_utc + timedelta(seconds=usable_seconds / 2.0)
            slot_start = self._learning_slot_start(midpoint)
            key = slot_start.isoformat()

            old = 0.0
            try:
                old = float(slots_raw.get(key, 0.0) or 0.0)
            except Exception:
                old = 0.0

            slots_raw[key] = round(old + energy_kwh, 6)

        cutoff = now_utc - timedelta(days=15)
        cleaned: dict[str, float] = {}

        for key, value in slots_raw.items():
            try:
                slot_dt = dt_util.parse_datetime(str(key))
                if slot_dt is None:
                    continue

                slot_utc = dt_util.as_utc(slot_dt)
                if slot_utc < cutoff:
                    continue

                val = float(value or 0.0)
                if val <= 0.0:
                    continue

                cleaned[slot_utc.isoformat()] = round(val, 6)
            except Exception:
                continue

        self._persist["learned_load_slots"] = cleaned
        self._persist["learned_load_last_ts"] = now_utc.isoformat()

    def _get_learned_load_samples(self) -> list[LearningSample]:
        """Convert persisted 15-minute slot energy into LearningSample objects."""
        slots_raw = self._persist.get("learned_load_slots", {})
        if not isinstance(slots_raw, dict):
            return []

        samples: list[LearningSample] = []

        for key, value in slots_raw.items():
            try:
                start = dt_util.parse_datetime(str(key))
                if start is None:
                    continue

                start = dt_util.as_utc(start)
                energy_kwh = float(value or 0.0)

                if energy_kwh <= 0.0:
                    continue

                samples.append(
                    LearningSample(
                        start=start,
                        end=start + timedelta(minutes=15),
                        energy_kwh=energy_kwh,
                    )
                )
            except Exception:
                continue

        samples.sort(key=lambda s: s.start)
        return samples
        
    def _cleanup_learned_charge_power_samples(self, now: datetime) -> None:
        """Keep only recent, technically unthrottled charge-power samples."""

        cutoff = dt_util.as_utc(now) - timedelta(days=ROLLING_DAYS)

        cleaned: list[dict[str, object]] = []

        for item in self._persist.get("learned_charge_power_samples", []):
            if not isinstance(item, dict):
                continue

            try:
                ts_raw = item.get("ts")
                ts = dt_util.parse_datetime(str(ts_raw)) if ts_raw else None
                if ts is None:
                    continue

                ts_utc = dt_util.as_utc(ts)

                if ts_utc < cutoff:
                    continue

                power_w = float(item.get("power_w") or 0.0)
                if power_w < MIN_LEARNED_CHARGE_POWER_SAMPLE_W:
                    continue

                commanded_power_w = float(
                    item.get("commanded_power_w") or 0.0
                )
                charge_cap_w = float(item.get("charge_cap_w") or 0.0)

                # Drop legacy/self-throttled samples. They cannot prove the
                # maximum charge power the battery would have accepted.
                if (
                    charge_cap_w <= 0.0
                    or commanded_power_w < charge_cap_w * 0.90
                ):
                    continue

                cleaned.append(
                    {
                        "ts": ts_utc.isoformat(),
                        "power_w": round(power_w, 1),
                        "commanded_power_w": round(commanded_power_w, 1),
                        "charge_cap_w": round(charge_cap_w, 1),
                    }
                )
            except Exception:
                continue

        self._persist["learned_charge_power_samples"] = cleaned

    def _remember_learned_charge_power_sample(
        self,
        now: datetime,
        *,
        decision: DecisionResult,
        battery_charge_w: float,
        max_charge_w: float,
    ) -> None:
        """Store a charge-power sample from real charging phases.

        Use the final decision after all blockers/limit checks, so only the
        actually intended charging state is learned.
        """

        if decision.ac_mode != "input":
            return

        if float(decision.charge_w or 0.0) <= 0.0:
            return

        measured_charge_w = max(0.0, float(battery_charge_w or 0.0))
        commanded_charge_w = max(0.0, float(decision.charge_w or 0.0))
        charge_cap_w = max(0.0, float(max_charge_w or 0.0))

        # Only a practically unthrottled request can reveal the technically
        # reachable charge speed. This breaks the former 1161 W feedback loop.
        if charge_cap_w <= 0.0 or commanded_charge_w < charge_cap_w * 0.90:
            return

        # Prefer real measured AC charge power. If the battery power sensor does
        # not provide a negative charging value, fall back to the command.
        charge_power_w = measured_charge_w if measured_charge_w > 0.0 else commanded_charge_w

        if charge_power_w < MIN_LEARNED_CHARGE_POWER_SAMPLE_W:
            return

        self._persist.setdefault("learned_charge_power_samples", []).append(
            {
                "ts": dt_util.as_utc(now).isoformat(),
                "power_w": round(charge_power_w, 1),
                "commanded_power_w": round(commanded_charge_w, 1),
                "charge_cap_w": round(charge_cap_w, 1),
            }
        )

        self._cleanup_learned_charge_power_samples(now)

    def _get_learned_charge_power_samples(self) -> list[LearningChargePowerSample]:
        """Convert persisted charge-power samples into LearningChargePowerSample objects."""

        raw = self._persist.get("learned_charge_power_samples", [])
        if not isinstance(raw, list):
            return []

        samples: list[LearningChargePowerSample] = []

        for item in raw:
            if not isinstance(item, dict):
                continue

            try:
                ts_raw = item.get("ts")
                ts = dt_util.parse_datetime(str(ts_raw)) if ts_raw else None
                if ts is None:
                    continue

                power_w = float(item.get("power_w") or 0.0)
                if power_w < MIN_LEARNED_CHARGE_POWER_SAMPLE_W:
                    continue

                commanded_power_w = _to_float(
                    item.get("commanded_power_w"),
                    None,
                )
                charge_cap_w = _to_float(
                    item.get("charge_cap_w"),
                    None,
                )

                samples.append(
                    LearningChargePowerSample(
                        ts=dt_util.as_utc(ts),
                        power_w=power_w,
                        commanded_power_w=commanded_power_w,
                        charge_cap_w=charge_cap_w,
                    )
                )
            except Exception:
                continue

        samples.sort(key=lambda s: s.ts)
        return samples
        
    def _get_regulation_runtime_state(self) -> RegulationRuntimeState:
        """Build the authoritative regulation runtime state."""

        def _parse_dt(value):
            if not value:
                return None
            try:
                return dt_util.parse_datetime(str(value))
            except Exception:
                return None

        return RegulationRuntimeState(
            last_resolved_mode=str(
                self._persist.get("regulation_last_resolved_mode", "idle")
                or "idle"
            ),
            last_requested_mode=str(
                self._persist.get("regulation_last_requested_mode", "idle")
                or "idle"
            ),
            last_ac_mode=self._persist.get("last_set_mode"),
            last_input_limit_w=float(
                self._persist.get("last_set_input_w", 0.0) or 0.0
            ),
            last_output_limit_w=float(
                self._persist.get("last_set_output_w", 0.0) or 0.0
            ),
            last_mode_change_ts=_parse_dt(
                self._persist.get("regulation_last_mode_change_ts")
            ),
            last_command_ts=_parse_dt(
                self._persist.get("regulation_last_command_ts")
            ),
            active_regulation_state=str(
                self._persist.get("regulation_active_state", "none")
                or "none"
            ),
            active_state_started_ts=_parse_dt(
                self._persist.get("regulation_active_state_started_ts")
            ),
            post_load_drop_hold_until=_parse_dt(
                self._persist.get("regulation_post_load_drop_hold_until")
            ),
            post_output_overshoot_hold_until=_parse_dt(
                self._persist.get("regulation_post_output_overshoot_hold_until")
            ),
            pv_charge_latch_started_ts=_parse_dt(
                self._persist.get("regulation_pv_charge_latch_started_ts")
            ),
            discharge_latch_started_ts=_parse_dt(
                self._persist.get("regulation_discharge_latch_started_ts")
            ),
            passthrough_latch_started_ts=_parse_dt(
                self._persist.get("regulation_passthrough_latch_started_ts")
            ),
            skipped_write_reason=str(
                self._persist.get("regulation_skipped_write_reason", "none")
                or "none"
            ),
        )

    def _get_command_effectiveness_state(self) -> CommandEffectivenessState:
        """Build the bounded command-recovery state from persisted values."""

        last_retry_at = None
        last_retry_raw = self._persist.get(
            "command_effectiveness_last_retry_at"
        )
        if last_retry_raw:
            try:
                last_retry_at = dt_util.parse_datetime(str(last_retry_raw))
            except Exception:
                last_retry_at = None

        direction = str(
            self._persist.get("command_effectiveness_direction", "none")
            or "none"
        )
        if direction not in ("input", "output"):
            direction = "none"

        return CommandEffectivenessState(
            direction=direction,
            mismatch_cycles=int(
                self._persist.get(
                    "command_effectiveness_mismatch_cycles",
                    0,
                )
                or 0
            ),
            retry_count=int(
                self._persist.get(
                    "command_effectiveness_retry_count",
                    0,
                )
                or 0
            ),
            last_retry_at=last_retry_at,
        )

    def _store_command_effectiveness_result(self, result: Any) -> None:
        """Persist command-effectiveness state and diagnostics."""

        state = result.state
        self._persist["command_effectiveness_direction"] = state.direction
        self._persist["command_effectiveness_mismatch_cycles"] = int(
            state.mismatch_cycles
        )
        self._persist["command_effectiveness_retry_count"] = int(
            state.retry_count
        )
        self._persist["command_effectiveness_last_retry_at"] = (
            state.last_retry_at.isoformat()
            if state.last_retry_at is not None
            else None
        )
        self._persist["command_effectiveness_status"] = str(result.status)
        self._persist["command_effectiveness_reason"] = str(result.reason)
        self._persist["command_effectiveness_target_w"] = float(
            result.target_w
        )
        self._persist["command_effectiveness_measured_w"] = float(
            result.measured_w
        )
        self._persist["command_effectiveness_retry_forced"] = bool(
            result.retry_direction is not None
        )

    def _record_command_effectiveness_retry(
        self,
        *,
        now: datetime,
        direction: str,
    ) -> None:
        """Record a recovery write after its service call succeeded."""

        state = record_effectiveness_retry(
            now=dt_util.as_utc(now),
            direction=direction,
            previous=self._get_command_effectiveness_state(),
        )

        self._persist["command_effectiveness_direction"] = state.direction
        self._persist["command_effectiveness_mismatch_cycles"] = 0
        self._persist["command_effectiveness_retry_count"] = int(
            state.retry_count
        )
        self._persist["command_effectiveness_last_retry_at"] = (
            state.last_retry_at.isoformat()
            if state.last_retry_at is not None
            else None
        )
        self._persist["command_effectiveness_status"] = "retry_sent"
        self._persist["command_effectiveness_reason"] = (
            "active_command_repeated"
        )
        self._persist["command_effectiveness_retry_forced"] = True
        
    def _update_regulation_runtime_state(
        self,
        *,
        now: datetime,
        requested_mode: str,
        resolved_mode: str,
        active_state: str,
        command_skipped: bool,
        command_skip_reason: str,
        current_ac_mode: str | None,
        command_ac_mode: str,
        profile: dict[str, Any],
        grid: Any,
    ) -> None:
        """Persist V4.2.0 regulation runtime diagnostics.

        During the transition this state is mostly diagnostic. Once the V4.2
        command path is enabled, the same state is used for cooldowns, holds and
        cleaner command decisions.
        """

        now_utc = dt_util.as_utc(now)
        
        post_output_overshoot_hold_s = float(
            profile.get("POST_OUTPUT_OVERSHOOT_HOLD_S", 60.0) or 60.0
        )
        export_guard_w = float(profile.get("EXPORT_GUARD_W", 80.0) or 80.0)
        last_output_w = float(self._persist.get("last_set_output_w", 0.0) or 0.0)

        previous_active_state = str(
            self._persist.get("regulation_active_state", "none") or "none"
        )

        if active_state != previous_active_state:
            self._persist["regulation_active_state_started_ts"] = now_utc.isoformat()

        self._persist["regulation_last_requested_mode"] = str(requested_mode)
        self._persist["regulation_last_resolved_mode"] = str(resolved_mode)
        self._persist["regulation_active_state"] = str(active_state)
        self._persist["regulation_last_command_ts"] = now_utc.isoformat()
        self._persist["regulation_skipped_write_reason"] = (
            str(command_skip_reason) if command_skipped else "none"
        )

        if active_state == "pv_charge_active":
            if not self._persist.get("regulation_pv_charge_latch_started_ts"):
                self._persist["regulation_pv_charge_latch_started_ts"] = (
                    now_utc.isoformat()
                )
        else:
            self._persist["regulation_pv_charge_latch_started_ts"] = None

        if active_state == "discharge_active":
            if not self._persist.get("regulation_discharge_latch_started_ts"):
                self._persist["regulation_discharge_latch_started_ts"] = (
                    now_utc.isoformat()
                )
        else:
            self._persist["regulation_discharge_latch_started_ts"] = None

        if active_state == "passthrough_active":
            if not self._persist.get("regulation_passthrough_latch_started_ts"):
                self._persist["regulation_passthrough_latch_started_ts"] = (
                    now_utc.isoformat()
                )
        else:
            self._persist["regulation_passthrough_latch_started_ts"] = None
            
        # Post-output-overshoot hold:
        # If OUTPUT is really active and causes/keeps export beyond guard, block an
        # immediate INPUT handover. Do not extend this hold when output is already 0 W,
        # otherwise PV surplus charging can be blocked forever while stable export exists.
        grid_now_w = float(getattr(grid, "grid_now_w", 0.0) or 0.0)

        output_really_active = (
            last_output_w > 0.0
            and (
                previous_active_state == "discharge_active"
                or active_state == "discharge_active"
            )
        )

        if grid_now_w <= -abs(export_guard_w) and output_really_active:
            self._persist["regulation_post_output_overshoot_hold_until"] = (
                now_utc + timedelta(seconds=post_output_overshoot_hold_s)
            ).isoformat()

        # Cleanup expired post holds.
        for key in (
            "regulation_post_load_drop_hold_until",
            "regulation_post_output_overshoot_hold_until",
        ):
            raw = self._persist.get(key)
            if not raw:
                continue
            try:
                dt = dt_util.parse_datetime(str(raw))
                if dt is None or dt_util.as_utc(dt) <= now_utc:
                    self._persist[key] = None
            except Exception:
                self._persist[key] = None

    def _update_pv_charge_hysteresis(
        self,
        grid_import_w: float,
        grid_export_w: float,
        pv_w: float,
        pv_charge_start_export_w: float,
        battery_discharge_w: float = 0.0,
        previous_discharge_w: float = 0.0,
        last_output_w: float = 0.0,
        additional_battery_discharge_w: float = 0.0,
        mppt_clips_without_output: bool = False,
    ) -> tuple[int, int, bool]:
        start_counter = int(self._persist.get("pv_charge_start_counter", 0) or 0)
        stop_counter = int(self._persist.get("pv_charge_stop_counter", 0) or 0)
        latched = bool(self._persist.get("pv_charge_latched", False))

        start_counter, stop_counter, latched = advance_pv_charge_hysteresis(
            start_counter=start_counter,
            stop_counter=stop_counter,
            latched=latched,
            grid_import_w=grid_import_w,
            grid_export_w=grid_export_w,
            pv_w=pv_w,
            pv_charge_start_export_w=pv_charge_start_export_w,
            battery_discharge_w=battery_discharge_w,
            previous_discharge_w=previous_discharge_w,
            last_output_w=last_output_w,
            additional_battery_discharge_w=additional_battery_discharge_w,
            mppt_clips_without_output=mppt_clips_without_output,
        )

        self._persist["pv_charge_start_counter"] = start_counter
        self._persist["pv_charge_stop_counter"] = stop_counter
        self._persist["pv_charge_latched"] = latched

        return start_counter, stop_counter, latched

    def _compute_pv_houseload_passthrough_output(
        self,
        profile: dict[str, Any],
        raw_target_w: float,
        max_output_w: float,
        latch_active: bool,
        force_zero: bool = False,
        strict_source_cap: bool = False,
    ) -> float:
        """Smooth and rate-limit PV house-load passthrough output."""
        if force_zero:
            self._persist["sf800_passthrough_prev_output_w"] = 0.0
            self._persist["sf800_passthrough_smoothed_target_w"] = 0.0
            return 0.0

        raw_target = max(
            0.0,
            min(float(raw_target_w or 0.0), float(max_output_w or 0.0)),
        )

        prev_output = float(
            self._persist.get("sf800_passthrough_prev_output_w", 0.0) or 0.0
        )
        prev_smoothed = float(
            self._persist.get("sf800_passthrough_smoothed_target_w", raw_target)
            or raw_target
        )

        min_output = float(
            profile.get("PV_HOUSELOAD_PASSTHROUGH_MIN_OUTPUT_W", 80.0) or 80.0
        )
        max_step_up = float(
            profile.get("PV_HOUSELOAD_PASSTHROUGH_MAX_STEP_UP_W", 100.0) or 100.0
        )
        max_step_down = float(
            profile.get("PV_HOUSELOAD_PASSTHROUGH_MAX_STEP_DOWN_W", 150.0) or 150.0
        )
        alpha = float(
            profile.get("PV_HOUSELOAD_PASSTHROUGH_SMOOTHING_ALPHA", 0.30) or 0.30
        )

        alpha = max(0.05, min(alpha, 1.0))

        smoothed_target = (prev_smoothed * (1.0 - alpha)) + (raw_target * alpha)
        if strict_source_cap:
            # At the SoC floor the output must never outlive or exceed current
            # PV availability, even while the normal output smoother is
            # stepping down from a previous target.
            smoothed_target = min(smoothed_target, raw_target)

        if smoothed_target > prev_output:
            next_output = prev_output + min(smoothed_target - prev_output, max_step_up)
        else:
            next_output = prev_output - min(prev_output - smoothed_target, max_step_down)

        next_output = max(0.0, min(next_output, float(max_output_w or 0.0)))

        if latch_active and raw_target > 0.0:
            next_output = max(next_output, min_output)

        if not latch_active and next_output < min_output:
            next_output = 0.0

        if strict_source_cap:
            next_output = min(next_output, raw_target)
            if next_output < min_output:
                next_output = 0.0

        self._persist["sf800_passthrough_prev_output_w"] = float(next_output)
        self._persist["sf800_passthrough_smoothed_target_w"] = float(smoothed_target)

        return float(next_output)

    def _update_pv_houseload_passthrough(
        self,
        now,
        profile: dict[str, Any],
        soc: float,
        soc_min: float,
        soc_max: float,
        pv_w: float,
        house_load_w: float,
        grid_import_w: float,
        grid_export_w: float,
        max_output_w: float,
        pv_charge_start_export_w: float,
        discharge_blocked_by_soc_min: bool,
        cell_voltage_discharge_blocked: bool,
        cell_voltage_emergency_active: bool,
        additional_battery_charge_w: float,
        pv_charge_latched: bool,
        pv_sensor_valid: bool,
        current_output_limit_w: float | None,
        wakeup_enabled: bool,
        wakeup_device_id: str | None,
        automatic_mode_active: bool,
        price_now: float | None,
        very_expensive_threshold: float,
        forecast_status: str,
        pv_outlook: str,
        forecast_remaining_today_kwh: float,
        battery_capacity_kwh: float,
    ) -> tuple[bool, float, str]:
        capabilities = DeviceCapabilities.from_profile(profile)
        enabled = capabilities.supports_pv_house_load_passthrough

        active = bool(self._persist.get("pv_houseload_passthrough_active", False))
        started_ts_raw = self._persist.get("pv_houseload_passthrough_started_ts")
        export_counter = int(
            self._persist.get("pv_houseload_passthrough_export_counter", 0) or 0
        )
        wakeup_active = bool(
            self._persist.get("pv_houseload_passthrough_wakeup_active", False)
        )
        wakeup_started_ts_raw = self._persist.get(
            "pv_houseload_passthrough_wakeup_started_ts"
        )
        wakeup_last_attempt_ts_raw = self._persist.get(
            "pv_houseload_passthrough_wakeup_last_attempt_ts"
        )
        wakeup_stop_reason = str(
            self._persist.get(
                "pv_houseload_passthrough_wakeup_stop_reason", "none"
            )
            or "none"
        )

        hold_seconds = float(
            profile.get("PV_HOUSELOAD_PASSTHROUGH_HOLD_SECONDS", 300.0) or 300.0
        )
        min_pv_w = float(
            profile.get("PV_HOUSELOAD_PASSTHROUGH_MIN_PV_W", 120.0) or 120.0
        )
        min_house_load_w = float(
            profile.get("PV_HOUSELOAD_PASSTHROUGH_MIN_HOUSE_LOAD_W", 120.0) or 120.0
        )
        export_stop_cycles = int(
            profile.get("PV_HOUSELOAD_PASSTHROUGH_EXPORT_STOP_CYCLES", 18) or 18
        )

        stop_reason = "none"
        target_w = 0.0
        wakeup_output_w = max(
            1.0,
            float(
                profile.get(
                    "PV_HOUSELOAD_PASSTHROUGH_WAKEUP_OUTPUT_W", 10.0
                )
                or 10.0
            ),
        )
        wakeup_duration_s = max(
            10.0,
            float(
                profile.get(
                    "PV_HOUSELOAD_PASSTHROUGH_WAKEUP_DURATION_S", 30.0
                )
                or 30.0
            ),
        )
        wakeup_cooldown_s = max(
            wakeup_duration_s,
            float(
                profile.get(
                    "PV_HOUSELOAD_PASSTHROUGH_WAKEUP_COOLDOWN_S", 1800.0
                )
                or 1800.0
            ),
        )
        wakeup_enabled = bool(wakeup_enabled and wakeup_device_id)
        forced = False
        forced_prev = bool(
            self._persist.get(
                "pv_houseload_passthrough_forced",
                False,
            )
        )

        low_soc_passthrough = bool(
            profile.get("PV_HOUSELOAD_PASSTHROUGH_LOW_SOC", False)
            and (discharge_blocked_by_soc_min or float(soc) <= float(soc_min))
        )
        soc_protection_active = bool(
            discharge_blocked_by_soc_min or float(soc) <= float(soc_min)
        )
        cell_protection_active = bool(
            cell_voltage_discharge_blocked or cell_voltage_emergency_active
        )

        if not enabled:
            active = False
            target_w = 0.0
            stop_reason = "disabled"
            if wakeup_active:
                wakeup_last_attempt_ts_raw = dt_util.as_utc(now).isoformat()
            wakeup_active = False
            wakeup_started_ts_raw = None
            wakeup_stop_reason = "passthrough_disabled"

        elif cell_protection_active:
            active = False
            target_w = 0.0
            stop_reason = "protection_active"
            if wakeup_active:
                wakeup_last_attempt_ts_raw = dt_util.as_utc(now).isoformat()
            wakeup_active = False
            wakeup_started_ts_raw = None
            wakeup_stop_reason = "protection_active"

        elif soc_protection_active and not low_soc_passthrough:
            active = False
            target_w = 0.0
            stop_reason = "soc_min"
            if wakeup_active:
                wakeup_last_attempt_ts_raw = dt_util.as_utc(now).isoformat()
            wakeup_active = False
            wakeup_started_ts_raw = None
            wakeup_stop_reason = "soc_min"

        elif float(additional_battery_charge_w or 0.0) > 0.0:
            active = False
            target_w = 0.0
            stop_reason = "additional_battery_charging"
            if wakeup_active:
                wakeup_last_attempt_ts_raw = dt_util.as_utc(now).isoformat()
            wakeup_active = False
            wakeup_started_ts_raw = None
            wakeup_stop_reason = "additional_battery_charging"

        else:
            pv_val = max(0.0, float(pv_w or 0.0))
            house_val = max(0.0, float(house_load_w or 0.0))
            export_val = max(0.0, float(grid_export_w or 0.0))
            import_val = max(0.0, float(grid_import_w or 0.0))
            min_output_w = max(
                60.0,
                float(
                    profile.get(
                        "PV_HOUSELOAD_PASSTHROUGH_MIN_OUTPUT_W",
                        80.0,
                    )
                    or 80.0
                ),
            )
            price_priority_pv_use = bool(
                automatic_mode_active
                and price_now is not None
                and float(price_now) >= float(very_expensive_threshold)
                and import_val >= max(60.0, min_house_load_w * 0.5)
            )

            daylight_available = bool(
                pv_val >= max(20.0, min_pv_w * 0.25)
            )
            sun_state = self.hass.states.get("sun.sun")
            if sun_state is not None:
                daylight_available = bool(
                    str(sun_state.state or "") == "above_horizon"
                )
                if not daylight_available:
                    try:
                        daylight_available = bool(
                            float(
                                sun_state.attributes.get(
                                    "elevation",
                                    -90.0,
                                )
                            )
                            > 0.0
                        )
                    except (TypeError, ValueError):
                        daylight_available = False

            mppt_clips_without_output = capabilities.mppt_clips_without_output
            full_soc_threshold = max(
                float(soc_min),
                float(soc_max) - 1.0,
            )
            full_soc_release_threshold = max(
                float(soc_min),
                float(soc_max) - 2.0,
            )
            battery_near_full = bool(
                float(soc) >= full_soc_release_threshold
            )
            forecast_surplus_expected = forecast_supports_early_pv_passthrough(
                forecast_status=str(forecast_status),
                pv_outlook=str(pv_outlook),
                remaining_today_kwh=float(forecast_remaining_today_kwh or 0.0),
                battery_capacity_kwh=float(battery_capacity_kwh or 0.0),
                soc=float(soc),
                soc_max=float(soc_max),
            )
            # Full-battery passthrough is only useful when live PV is measured.
            # Daylight alone can otherwise force the minimum output from the
            # battery during cloudy or no-PV periods.
            forced = bool(
                pv_val > 0.0
                and mppt_clips_without_output
                and daylight_available
                and float(max_output_w or 0.0) >= 60.0
                and house_val >= 60.0
                and (
                    float(soc) >= full_soc_threshold
                    or (
                        forced_prev
                        and float(soc) >= full_soc_release_threshold
                    )
                )
            )

            wakeup_house_conditions = bool(
                wakeup_enabled
                and automatic_mode_active
                and bool(pv_sensor_valid)
                and not bool(pv_charge_latched)
                and battery_near_full
                and daylight_available
                and house_val >= min_house_load_w
                and import_val >= max(60.0, min_house_load_w * 0.5)
                and float(max_output_w or 0.0) >= wakeup_output_w
            )
            wakeup_output_limit_matches = bool(
                current_output_limit_w is not None
                and math.isfinite(float(current_output_limit_w))
                and float(current_output_limit_w) <= wakeup_output_w + 5.0
            )
            wakeup_pv_detected_threshold_w = min_pv_w

            if wakeup_active:
                wakeup_started = None
                try:
                    wakeup_started = dt_util.parse_datetime(
                        str(wakeup_started_ts_raw)
                    )
                except (TypeError, ValueError):
                    wakeup_started = None
                wakeup_elapsed_s = (
                    (dt_util.as_utc(now) - dt_util.as_utc(wakeup_started)).total_seconds()
                    if wakeup_started is not None
                    else wakeup_duration_s
                )
                if pv_val >= wakeup_pv_detected_threshold_w:
                    wakeup_active = False
                    active = False
                    started_ts_raw = None
                    wakeup_started_ts_raw = None
                    wakeup_last_attempt_ts_raw = dt_util.as_utc(now).isoformat()
                    wakeup_stop_reason = "pv_recovered"
                elif not wakeup_house_conditions or not wakeup_output_limit_matches:
                    wakeup_active = False
                    active = False
                    started_ts_raw = None
                    wakeup_started_ts_raw = None
                    wakeup_last_attempt_ts_raw = dt_util.as_utc(now).isoformat()
                    wakeup_stop_reason = "conditions_lost"
                elif wakeup_elapsed_s >= wakeup_duration_s:
                    wakeup_active = False
                    active = False
                    started_ts_raw = None
                    wakeup_started_ts_raw = None
                    wakeup_last_attempt_ts_raw = dt_util.as_utc(now).isoformat()
                    wakeup_stop_reason = "timeout"

            cooldown_ready = True
            if wakeup_last_attempt_ts_raw:
                try:
                    wakeup_last_attempt = dt_util.parse_datetime(
                        str(wakeup_last_attempt_ts_raw)
                    )
                    if wakeup_last_attempt is not None:
                        cooldown_ready = (
                            dt_util.as_utc(now) - dt_util.as_utc(wakeup_last_attempt)
                        ).total_seconds() >= wakeup_cooldown_s
                except (TypeError, ValueError):
                    cooldown_ready = True

            if (
                not wakeup_active
                and wakeup_house_conditions
                and current_output_limit_w is not None
                and math.isfinite(float(current_output_limit_w))
                and float(current_output_limit_w) <= 5.0
                and pv_val <= 5.0
                and cooldown_ready
            ):
                wakeup_active = True
                active = True
                started_ts_raw = dt_util.as_utc(now).isoformat()
                wakeup_started_ts_raw = started_ts_raw
                wakeup_last_attempt_ts_raw = started_ts_raw
                self._persist["pv_houseload_passthrough_started_ts"] = started_ts_raw
                wakeup_stop_reason = "pulse_active"

            raw_target_w = min(
                pv_val,
                house_val,
                float(max_output_w or 0.0),
            )
            low_soc_load_deficit = bool(
                low_soc_passthrough and pv_val <= house_val
            )

            target_w = raw_target_w

            enough_pv = pv_val >= min_pv_w
            enough_house_load = house_val >= min_house_load_w
            useful_target = raw_target_w >= 60.0

            stable_export_for_pv_charge = (
                export_val >= float(pv_charge_start_export_w or 0.0)
            )

            if stable_export_for_pv_charge:
                export_counter += 1
            else:
                export_counter = 0

            hold_active = False
            if active and started_ts_raw:
                try:
                    started = dt_util.parse_datetime(str(started_ts_raw))
                    if started is not None:
                        elapsed = (
                            dt_util.as_utc(now) - dt_util.as_utc(started)
                        ).total_seconds()
                        hold_active = elapsed < hold_seconds
                except Exception:
                    hold_active = False

            if wakeup_active:
                active = True
                export_counter = 0
                target_w = wakeup_output_w
                stop_reason = "wakeup_pulse"

            elif forced:
                if not active:
                    self._persist[
                        "pv_houseload_passthrough_started_ts"
                    ] = dt_util.as_utc(now).isoformat()

                active = True
                export_counter = 0
                target_w = min(
                    house_val,
                    float(max_output_w or 0.0),
                    max(
                        pv_val + 20.0,
                        min_output_w,
                    ),
                )
                stop_reason = "full_battery_pv_passthrough"

            elif (
                not low_soc_passthrough
                and not price_priority_pv_use
                and forecast_blocks_pv_passthrough_start(
                    mppt_clips_without_output=mppt_clips_without_output,
                    already_active=active,
                    battery_near_full=battery_near_full,
                    forecast_surplus_expected=forecast_surplus_expected,
                )
            ):
                # The forecast threshold is a start gate, not an exit signal.
                # Remaining forecast and battery headroom converge while PV is
                # charging, so using the same threshold to stop an already
                # active passthrough created repeated five-minute mode cycles.
                # Once active, the explicit PV/load/export/protection exits
                # below provide the required release hysteresis.
                active = False
                export_counter = 0
                target_w = 0.0
                stop_reason = "battery_not_near_full"

            elif active:
                if not enough_pv:
                    if hold_active:
                        stop_reason = "hold_pv_low"
                    else:
                        active = False
                        target_w = 0.0
                        stop_reason = "pv_low"

                elif not enough_house_load:
                    if hold_active:
                        stop_reason = "hold_house_load_low"
                    else:
                        active = False
                        target_w = 0.0
                        stop_reason = "house_load_low"

                elif export_counter >= export_stop_cycles and not hold_active:
                    active = False
                    target_w = 0.0
                    stop_reason = "stable_export_handover_to_pv_charge"

                elif not useful_target:
                    if hold_active:
                        stop_reason = "hold_target_low"
                    else:
                        active = False
                        target_w = 0.0
                        stop_reason = "target_low"

                else:
                    stop_reason = "active"

            else:
                export_counter = 0

                if (
                    (
                        not bool(pv_charge_latched)
                        or low_soc_load_deficit
                        or price_priority_pv_use
                    )
                    and enough_pv
                    and enough_house_load
                    and useful_target
                    and (
                        low_soc_load_deficit
                        or export_val < float(pv_charge_start_export_w or 0.0)
                    )
                    and (
                        low_soc_load_deficit
                        or price_priority_pv_use
                        or forecast_surplus_expected
                        or import_val <= max(250.0, house_val * 0.50)
                    )
                ):
                    active = True
                    self._persist["pv_houseload_passthrough_started_ts"] = (
                        dt_util.as_utc(now).isoformat()
                    )
                    stop_reason = "started"
                else:
                    target_w = 0.0
                    stop_reason = "conditions_not_met"

        if not active:
            self._persist["pv_houseload_passthrough_started_ts"] = None
            export_counter = 0

        if active:
            if wakeup_active:
                # This deliberately bypasses the normal 80 W passthrough floor
                # and smoothing. The pulse is the 10 W wake request itself.
                target_w = min(
                    wakeup_output_w,
                    max(0.0, float(max_output_w or 0.0)),
                )
                self._persist["sf800_passthrough_prev_output_w"] = target_w
                self._persist["sf800_passthrough_smoothed_target_w"] = target_w
            else:
                target_w = self._compute_pv_houseload_passthrough_output(
                    profile=profile,
                    raw_target_w=float(target_w or 0.0),
                    max_output_w=float(max_output_w or 0.0),
                    latch_active=True,
                    force_zero=False,
                    strict_source_cap=low_soc_passthrough,
                )
        else:
            target_w = self._compute_pv_houseload_passthrough_output(
                profile=profile,
                raw_target_w=0.0,
                max_output_w=float(max_output_w or 0.0),
                latch_active=False,
                force_zero=True,
            )

        self._persist["pv_houseload_passthrough_active"] = bool(active)
        self._persist["pv_houseload_passthrough_forced"] = bool(forced)
        self._persist["pv_houseload_passthrough_export_counter"] = int(export_counter)
        self._persist["pv_houseload_passthrough_target_w"] = float(target_w or 0.0)
        self._persist["pv_houseload_passthrough_stop_reason"] = str(stop_reason)
        self._persist["pv_houseload_passthrough_wakeup_active"] = bool(
            wakeup_active
        )
        self._persist["pv_houseload_passthrough_wakeup_started_ts"] = (
            str(wakeup_started_ts_raw) if wakeup_active else None
        )
        self._persist["pv_houseload_passthrough_wakeup_last_attempt_ts"] = (
            wakeup_last_attempt_ts_raw
        )
        self._persist["pv_houseload_passthrough_wakeup_stop_reason"] = str(
            wakeup_stop_reason
        )

        return bool(active), float(target_w or 0.0), str(stop_reason)

    def _update_discharge_resume_hysteresis(
        self,
        soc: float,
        soc_min: float,
        resume_margin: float,
    ) -> bool:
        blocked = bool(self._persist.get("discharge_blocked_by_soc_min", False))
        effective_resume_soc = float(soc_min) + max(0.0, float(resume_margin))

        if float(soc) <= float(soc_min):
            blocked = True
        elif float(soc) >= effective_resume_soc:
            blocked = False

        self._persist["discharge_blocked_by_soc_min"] = blocked
        self._persist["discharge_resume_soc"] = effective_resume_soc

        return blocked

    def _update_cell_voltage_discharge_hysteresis(
        self,
        global_lowest_cell_voltage: float | None,
    ) -> bool:
        blocked = bool(self._persist.get("cell_voltage_discharge_blocked", False))

        if not self._cell_voltage_protection_enabled():
            self._persist["cell_voltage_discharge_blocked"] = False
            self._persist["cell_voltage_resume_threshold"] = None
            return False

        cutoff = self._get_setting(
            SETTING_CELL_VOLTAGE_CUTOFF,
            DEFAULT_CELL_VOLTAGE_CUTOFF,
        )
        resume = self._get_setting(
            SETTING_CELL_VOLTAGE_RESUME,
            DEFAULT_CELL_VOLTAGE_RESUME,
        )

        self._persist["cell_voltage_resume_threshold"] = float(resume)

        if global_lowest_cell_voltage is None:
            self._persist["cell_voltage_discharge_blocked"] = True
            return True

        cell_v = float(global_lowest_cell_voltage)

        if cell_v <= float(cutoff):
            blocked = True
        elif cell_v >= float(resume):
            blocked = False

        self._persist["cell_voltage_discharge_blocked"] = blocked
        return blocked

    def _update_cell_voltage_emergency_hysteresis(
        self,
        global_lowest_cell_voltage: float | None,
    ) -> bool:
        now_utc = self._clock.utc_now()
        previously_active = bool(
            self._persist.get("cell_voltage_emergency_active", False)
        )
        started_at = self._parse_commit_dt(
            self._persist.get("cell_voltage_emergency_started_at")
        )

        if previously_active and started_at is None:
            # Safe upgrade/restart fallback for an already active emergency
            # charge without a stored Beta4 start timestamp.
            started_at = now_utc

        minimum_charge_elapsed = cell_voltage_emergency_minimum_elapsed(
            started_at=started_at if previously_active else None,
            now=now_utc,
        )

        active = next_cell_voltage_emergency_state(
            previously_active=previously_active,
            protection_enabled=self._cell_voltage_protection_enabled(),
            lowest_cell_voltage=global_lowest_cell_voltage,
            warning_voltage=float(
                self._get_setting(
                    SETTING_CELL_VOLTAGE_WARNING,
                    DEFAULT_CELL_VOLTAGE_WARNING,
                )
            ),
            resume_voltage=float(
                self._get_setting(
                    SETTING_CELL_VOLTAGE_RESUME,
                    DEFAULT_CELL_VOLTAGE_RESUME,
                )
            ),
            minimum_charge_elapsed=minimum_charge_elapsed,
        )

        if active:
            if started_at is None:
                started_at = now_utc
            self._persist["cell_voltage_emergency_started_at"] = (
                started_at.isoformat()
            )
        else:
            self._persist["cell_voltage_emergency_started_at"] = None

        self._persist["cell_voltage_emergency_active"] = active
        return active

    def _update_per_device_cell_voltage_emergencies(
        self, minimums_by_device: Mapping[str, float]
    ) -> dict[str, bool]:
        """Persist independent cell-emergency latches for native systems."""

        raw_previous = self._persist.get("cell_voltage_emergency_devices", {})
        previous = raw_previous if isinstance(raw_previous, Mapping) else {}
        result: dict[str, bool] = {}
        updated: dict[str, dict[str, Any]] = {}
        now = self._clock.utc_now()
        selected_id = getattr(
            getattr(self, "native_zendure", None), "selected_device_id", None
        )
        for system_id in set(previous).union(minimums_by_device):
            old = previous.get(system_id, {})
            old = old if isinstance(old, Mapping) else {}
            active_before = bool(old.get("active", False))
            if system_id == selected_id and not previous:
                active_before = bool(
                    self._persist.get("cell_voltage_emergency_active", False)
                )
            started_at = self._parse_commit_dt(old.get("started_at"))
            if system_id == selected_id and not previous and active_before:
                started_at = started_at or self._parse_commit_dt(
                    self._persist.get("cell_voltage_emergency_started_at")
                ) or now
            voltage = minimums_by_device.get(system_id)
            if voltage is None:
                active = active_before
            else:
                active = next_cell_voltage_emergency_state(
                    previously_active=active_before,
                    protection_enabled=self._cell_voltage_protection_enabled(),
                    lowest_cell_voltage=voltage,
                    warning_voltage=float(self._get_setting(
                        SETTING_CELL_VOLTAGE_WARNING,
                        DEFAULT_CELL_VOLTAGE_WARNING,
                    )),
                    resume_voltage=float(self._get_setting(
                        SETTING_CELL_VOLTAGE_RESUME,
                        DEFAULT_CELL_VOLTAGE_RESUME,
                    )),
                    minimum_charge_elapsed=cell_voltage_emergency_minimum_elapsed(
                        started_at=started_at if active_before else None,
                        now=now,
                    ),
                )
            if active and started_at is None:
                started_at = now
            if not active:
                started_at = None
            result[str(system_id)] = active
            updated[str(system_id)] = {
                "active": active,
                "started_at": started_at.isoformat() if started_at else None,
            }
        self._persist["cell_voltage_emergency_devices"] = updated
        return result

    def _update_cell_voltage_post_emergency_discharge_lock(
        self,
        *,
        cell_voltage_emergency_active: bool,
        decision_action: str,
        decision_reason: str,
        measured_charge_w: float,
        soc: float,
        resume_soc: float,
        global_lowest_cell_voltage: float | None,
    ) -> bool:
        """Keep discharge blocked after a pure cell-voltage emergency charge."""
        resume_voltage = float(
            self._get_setting(
                SETTING_CELL_VOLTAGE_RESUME,
                DEFAULT_CELL_VOLTAGE_RESUME,
            )
        )
        locked, normal_charge_observed = next_cell_voltage_discharge_lock_state(
            previously_locked=bool(
                self._persist.get(
                    "cell_voltage_post_emergency_discharge_locked", False
                )
            ),
            normal_charge_observed=bool(
                self._persist.get("cell_voltage_normal_charge_observed", False)
            ),
            cell_voltage_emergency_active=bool(cell_voltage_emergency_active),
            decision_action=str(decision_action or ""),
            decision_reason=str(decision_reason or ""),
            measured_charge_w=float(measured_charge_w or 0.0),
            soc=float(soc),
            resume_soc=float(resume_soc),
            lowest_cell_voltage=global_lowest_cell_voltage,
            resume_voltage=resume_voltage,
            protection_enabled=self._cell_voltage_protection_enabled(),
            battery_full=bool(self._get_soc_limit() == 1),
        )
        self._persist["cell_voltage_post_emergency_discharge_locked"] = locked
        self._persist["cell_voltage_normal_charge_observed"] = (
            normal_charge_observed
        )
        return locked

    def _season_detection(
        self,
        pv_w: float,
        export_w: float,
        now: datetime | None = None,
    ) -> str:
        season = self._persist.get("season_mode", "winter")
        counter = _clamp_season_counter(
            self._persist.get("season_counter", 0)
        )

        installed_pv_wp = self._get_installed_pv_wp()

        if installed_pv_wp <= 0:
            summer_pv_threshold = 1100.0
            summer_export_threshold = 350.0
            winter_pv_threshold = 500.0
            winter_export_threshold = 140.0
        else:
            summer_pv_threshold = max(900.0, installed_pv_wp * 0.46)
            summer_export_threshold = max(300.0, installed_pv_wp * 0.15)

            winter_pv_threshold = max(450.0, installed_pv_wp * 0.22)
            winter_export_threshold = max(120.0, installed_pv_wp * 0.06)

        summer_signal = (
            pv_w > summer_pv_threshold
            and export_w > summer_export_threshold
        )

        winter_signal = (
            pv_w < winter_pv_threshold
            and export_w < winter_export_threshold
        )
        
        try:
            local_now = dt_util.as_local(now or self._clock.utc_now())
            season_eval_hour = local_now.hour + (local_now.minute / 60.0)
        except Exception:
            season_eval_hour = 12.0

        winter_evaluation_active = (
            SEASON_WINTER_EVALUATION_START_HOUR
            <= season_eval_hour
            < SEASON_WINTER_EVALUATION_END_HOUR
        )

        if summer_signal:
            counter += 1

        elif winter_signal and winter_evaluation_active:
            counter -= 1

        elif winter_evaluation_active:
            # Only decay towards neutral during the daytime evaluation window.
            # Outside this window we keep the last season tendency stable, so
            # evening/night darkness does not undo a valid summer detection.
            if counter > 0:
                counter -= 1
            elif counter < 0:
                counter += 1

        counter = _clamp_season_counter(counter)

        thresh = 30
        if counter > thresh:
            season = "summer"
        elif counter < -thresh:
            season = "winter"

        self._persist["season_mode"] = season
        self._persist["season_counter"] = counter

        self._persist["season_thresholds"] = {
            "installed_pv_wp": installed_pv_wp,
            "summer_pv_threshold": summer_pv_threshold,
            "summer_export_threshold": summer_export_threshold,
            "winter_pv_threshold": winter_pv_threshold,
            "winter_export_threshold": winter_export_threshold,
            "counter": counter,
            "winter_evaluation_active": bool(winter_evaluation_active),
            "season_eval_hour": round(float(season_eval_hour), 2),
            "winter_evaluation_start_hour": float(
                SEASON_WINTER_EVALUATION_START_HOUR
            ),
            "winter_evaluation_end_hour": float(
                SEASON_WINTER_EVALUATION_END_HOUR
            ),
        }

        return season

    def _map_ai_status(self, ai_mode: str, action: str, reason: str) -> str:
        source_reason = None
        if reason == "charge_commit_active":
            source_reason = str(
                self._persist.get("charge_commit_source_reason", "") or ""
            )
        return map_ai_status(
            ai_mode,
            action,
            reason,
            source_reason=source_reason,
        )

    def _map_reco(self, action: str) -> str:
        if action == "passthrough":
            return RECO_STANDBY
        if action == "charge":
            return RECO_CHARGE
        if action == "discharge":
            return RECO_DISCHARGE
        if action == "emergency":
            return RECO_EMERGENCY
        return RECO_STANDBY

    def _map_charge_strategy(self, ai_mode: str, action: str, reason: str) -> str:
        if ai_mode == AI_MODE_MANUAL:
            return "manual"

        if action == "emergency":
            return "emergency"

        if reason == "pv_surplus_charge":
            return "pv_surplus"

        if reason == "planning_latest_start":
            return "planning_latest_start"

        if reason == "planning_forecast_poor":
            return "planning_forecast_poor"

        if reason == "planning_forecast_mixed":
            return "planning_forecast_mixed"

        if reason == "valley_boost_charge":
            return "valley_boost"

        if reason == "valley_boost_charge_mixed_forecast":
            return "valley_boost_mixed"

        if reason == "planning_forecast_reality_override":
            return "planning_reality_override"

        if reason == "very_cheap_force_charge":
            return "very_cheap"

        if reason == "valley_opportunity_charge":
            return "valley_opportunity"

        if reason == "valley_opportunity_charge_mixed_forecast":
            return "valley_opportunity_mixed"
            
        if reason == "summer_peak_reserve_charge":
            return "reserve"

        return "none"

    async def _enter_safe_idle(
        self,
        *,
        reason: str,
        raw_values: dict[str, Any],
    ) -> dict[str, Any]:
        """Stop the active command and expose a deterministic safe-idle state."""

        self._debug_recorder.update_native_zendure(
            self._debug_native_zendure_snapshot()
        )
        package = self._debug_recorder.tick(
            now=self._clock.utc_now(),
            now_monotonic=self._clock.monotonic(),
        )
        if package is not None:
            await self._async_export_debug_package(package)

        current_mode = str(
            self._state(self.entities.ac_mode)
            or self._persist.get("last_set_mode")
            or ""
        )
        last_input_w = float(
            self._persist.get("last_set_input_w", 0.0) or 0.0
        )
        last_output_w = float(
            self._persist.get("last_set_output_w", 0.0) or 0.0
        )

        stop_input = bool(
            current_mode == ZENDURE_MODE_INPUT or last_input_w > 0.0
        )
        stop_output = bool(
            not stop_input
            and (
                current_mode == ZENDURE_MODE_OUTPUT
                or last_output_w > 0.0
            )
        )
        safe_idle_command = DeviceCommand(
            ac_mode=("input" if stop_input else "output"),
            input_limit_w=0.0,
            output_limit_w=0.0,
            reason=reason,
            should_write_mode=False,
            should_write_input=stop_input,
            should_write_output=stop_output,
            skipped=not (stop_input or stop_output),
            skip_reason=("none" if stop_input or stop_output else "unchanged"),
            metadata={"command_path": "safe_idle"},
        )
        try:
            command_result = await self._execute_device_command(
                safe_idle_command,
                force_power=True,
            )
        except DeviceBackendExecutionError as err:
            await self._async_capture_safe_idle_debug_event(
                reason=reason,
                raw_values=raw_values,
                current_mode=current_mode,
                last_input_w=last_input_w,
                last_output_w=last_output_w,
                command=safe_idle_command,
                result=err.result,
            )
            raise
        await self._async_capture_safe_idle_debug_event(
            reason=reason,
            raw_values=raw_values,
            current_mode=current_mode,
            last_input_w=last_input_w,
            last_output_w=last_output_w,
            command=safe_idle_command,
            result=command_result,
        )

        self._persist["last_set_input_w"] = 0
        self._persist["last_set_output_w"] = 0
        self._persist["prev_charge_w"] = 0.0
        self._persist["prev_discharge_w"] = 0.0
        self._persist["power_state"] = "idle"
        self._persist["next_action_time"] = None
        self._persist["regulation_active_state"] = "none"
        self._persist["regulation_last_requested_mode"] = "idle"
        self._persist["regulation_last_resolved_mode"] = "idle"
        self._persist["regulation_skipped_write_reason"] = reason
        self._persist["debug"] = reason.upper()
        self._persist["last_ts"] = self._clock.utc_now().isoformat()
        await self._save()

        details = {
            **raw_values,
            "strategy_state": "idle_safe",
            "visible_state": "safe_idle",
            "strategic_reason": reason,
            "technical_reason": reason,
            "strategy_priority": 800,
            "regulation_command_path": "unified",
        }

        return {
            "status": STATUS_SENSOR_INVALID,
            "ai_status": AI_STATUS_STANDBY,
            "recommendation": RECO_STANDBY,
            "debug": reason.upper(),
            **self._debug_status_data(),
            "details": details,
            "decision_reason": reason,
            "next_action_time": None,
            "next_action_state": "none",
            "device_profile": self.device_profile_key,
            "season_mode": self._persist.get("season_mode", "winter"),
            "fault_level_status": "warning",
            "engine_health": reason,
            "strategy_state": "idle_safe",
            "visible_state": "safe_idle",
            "strategic_reason": reason,
            "technical_reason": reason,
            "strategy_priority": 800,
        }

    async def _async_capture_safe_idle_debug_event(
        self,
        *,
        reason: str,
        raw_values: dict[str, Any],
        current_mode: str,
        last_input_w: float,
        last_output_w: float,
        command: DeviceCommand,
        result: CommandExecutionResult,
    ) -> None:
        """Capture the exact trigger and outcome when a safe-idle stop is sent."""

        if not self._debug_recorder.is_active:
            return

        await self._async_capture_debug_sample(
            now=self._clock.utc_now(),
            details={
                "ai_mode": str(
                    self.runtime_mode.get("ai_mode") or AI_MODE_AUTOMATIC
                ),
                "decision_action": "standby",
                "decision_reason": reason,
                "strategy_state": "idle_safe",
                "visible_state": "safe_idle",
                "safe_idle_event": {
                    "trigger": reason,
                    "trigger_values": dict(raw_values),
                    "previous_mode": current_mode,
                    "last_commanded_input_w": last_input_w,
                    "last_commanded_output_w": last_output_w,
                    "command": {
                        "path": "safe_idle",
                        "requested_mode": command.ac_mode,
                        "requested_input_limit_w": (
                            command.input_limit_w
                            if command.should_write_input
                            else None
                        ),
                        "requested_output_limit_w": (
                            command.output_limit_w
                            if command.should_write_output
                            else None
                        ),
                        "writes_input_limit": command.should_write_input,
                        "writes_output_limit": command.should_write_output,
                        "skipped": command.skipped,
                        "skip_reason": command.skip_reason,
                        "backend_result_status": result.status.value,
                        "backend_result_reason": result.reason,
                        "mode_written": result.mode_written,
                        "input_written": result.input_written,
                        "output_written": result.output_written,
                        "error_present": bool(result.error),
                    },
                },
            },
        )

    async def _hold_active_output_during_grid_gap(
        self,
        *,
        now: datetime,
        elapsed_seconds: float,
        held_output_w: float,
        ai_mode: str,
    ) -> dict[str, Any]:
        """Preserve the existing automatic discharge briefly during a grid gap.

        This deliberately issues no device command and never increases output.
        If grid data remains unavailable beyond the grace window, the caller
        falls through to the normal safe-idle path.
        """

        grace_seconds = self._grid_sensor_gap_grace.grace_seconds
        details = {
            "strategy_state": "discharge_active_grid_sensor_gap",
            "visible_state": "discharging",
            "strategic_reason": "grid_sensor_invalid_grace_hold",
            "technical_reason": "grid_sensor_invalid_grace_hold",
            "grid_sensor_valid": False,
            "grid_sensor_gap_elapsed_seconds": round(
                max(0.0, float(elapsed_seconds)), 2
            ),
            "grid_sensor_gap_grace_seconds": round(grace_seconds, 2),
            "grid_sensor_gap_action": "hold_previous_output_without_increase",
            "held_output_limit_w": round(max(0.0, float(held_output_w)), 1),
            "regulation_command_path": "transient_grid_gap_hold",
        }
        await self._async_capture_debug_sample(now=now, details=details)

        return {
            "status": STATUS_SENSOR_INVALID,
            "ai_status": self._map_ai_status(
                ai_mode,
                "discharge",
                "grid_sensor_invalid_grace_hold",
            ),
            "recommendation": RECO_DISCHARGE,
            "debug": "GRID_SENSOR_INVALID_GRACE_HOLD",
            **self._debug_status_data(),
            **self._training_status_data(),
            "details": details,
            "decision_reason": "grid_sensor_invalid_grace_hold",
            "next_action_time": None,
            "next_action_state": "discharging_active",
            "device_profile": self.device_profile_key,
            "season_mode": (
                "summer"
                if ai_mode == AI_MODE_SUMMER
                else self._persist.get("season_mode", "winter")
            ),
            "fault_level_status": "warning",
            "engine_health": "grid_sensor_invalid",
            "strategy_state": "discharge_active_grid_sensor_gap",
            "visible_state": "discharging",
            "strategic_reason": "grid_sensor_invalid_grace_hold",
            "technical_reason": "grid_sensor_invalid_grace_hold",
            "strategy_priority": 800,
        }

    async def update_surplus_load_options(self, options: Mapping[str, Any]) -> None:
        """Apply consumer edits and safely release switches no longer managed."""

        self._surplus_loaded_options = dict(options)
        try:
            self._surplus_loads = configured_surplus_loads(options.get(CONF_SURPLUS_LOADS))
            self._surplus_load_config_valid = True
        except ValueError:
            self._surplus_loads = []
            self._surplus_load_config_valid = False
        self._surplus_load_control_enabled = (
            options.get(CONF_SURPLUS_LOADS_ENABLED, False) is True
        )
        self._surplus_load_planner = SurplusLoadPlanner(self._surplus_loads)
        running_entity = self._surplus_measurement.get("entity_id")
        if (
            self._surplus_measurement_task is not None
            and not self._surplus_measurement_task.done()
            and running_entity not in {load.entity_id for load in self._surplus_loads}
        ):
            self._surplus_measurement_task.cancel()

        managed = self._surplus_managed_on_entities()
        removed = managed - {load.entity_id for load in self._surplus_loads}
        if not self._surplus_load_control_enabled or not self._surplus_load_config_valid:
            removed = managed
        if removed:
            await self._async_shed_owned_surplus_loads(removed)

        self._surplus_last_control = {
            "status": (
                "configuration_invalid"
                if not self._surplus_load_config_valid
                else "not_configured"
                if not self._surplus_loads
                else "waiting_for_surplus"
            ),
            "enabled": self._surplus_load_control_enabled,
            "load_count": len(self._surplus_loads),
            "loads": self._surplus_load_descriptions(),
            "managed_on": sorted(self._surplus_managed_on_entities()),
            "measurement": self._surplus_measurement,
        }
        if self.data:
            data = dict(self.data)
            details = dict(data.get("details") or {})
            details["surplus_load_preview"] = self._surplus_load_preview()
            details["surplus_load_preview_status"] = details[
                "surplus_load_preview"
            ]["status"]
            data["details"] = details
            self.async_set_updated_data(data)

    @property
    def external_cooling_status(self) -> dict[str, Any]:
        """Return the latest external fan status for the status sensor."""

        return self._external_cooling_controller.status

    async def _async_update_external_cooling(self) -> None:
        """Run independent temperature based fan control for each cycle."""

        runtime = getattr(self, "native_zendure", None)
        states = (
            runtime.fresh_device_state_map()
            if runtime is not None
            and callable(getattr(runtime, "fresh_device_state_map", None))
            else {}
        )
        await self._external_cooling_controller.async_update(
            self.entry.options.get(CONF_EXTERNAL_COOLING),
            states,
        )

    async def update_external_cooling_options(
        self, options: Mapping[str, Any]
    ) -> None:
        """Apply cooling-only edits without restarting Zendure transport."""

        async with self._control_cycle_lock:
            self._external_cooling_loaded_options = dict(options)
            await self._async_update_external_cooling()
            if self.data:
                self.async_set_updated_data(dict(self.data))
        from .dashboard import async_update_dashboard_panel

        await async_update_dashboard_panel(self.hass)

    async def async_configure_external_cooling(
        self,
        *,
        public_system_id: str,
        mode: str,
        upper_temp_c: float | None = None,
        lower_temp_c: float | None = None,
        manual_on: bool | None = None,
    ) -> None:
        """Persist portal cooling settings for one mapped Zendure system."""

        runtime = getattr(self, "native_zendure", None)
        resolve = getattr(runtime, "setup_id_for_public_id", None)
        system_id = resolve(public_system_id) if callable(resolve) else None
        if not system_id:
            raise ValueError("external_cooling_system_missing")

        options = dict(self.entry.options)
        raw_config = options.get(CONF_EXTERNAL_COOLING, {})
        config = dict(raw_config) if isinstance(raw_config, Mapping) else {}
        current = config.get(system_id, {})
        current = dict(current) if isinstance(current, Mapping) else {}
        if not current.get(CONF_EXTERNAL_COOLING_FAN_ENTITY):
            raise ValueError("external_cooling_fan_not_configured")

        settings = validate_external_cooling_settings(
            mode=mode,
            upper_temp_c=(
                upper_temp_c
                if upper_temp_c is not None
                else current.get("upper_temp_c")
            ),
            lower_temp_c=(
                lower_temp_c
                if lower_temp_c is not None
                else current.get("lower_temp_c")
            ),
            manual_on=(
                bool(manual_on)
                if manual_on is not None
                else current.get("manual_on") is True
            ),
        )
        current.update(settings)
        config[system_id] = current
        options[CONF_EXTERNAL_COOLING] = config
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        await self.update_external_cooling_options(options)

    async def async_shutdown(self) -> None:
        """Stop owned consumer switches when the integration unloads."""

        task = self._surplus_measurement_task
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        await self._async_shed_owned_surplus_loads()

    def _surplus_managed_on_entities(self) -> set[str]:
        raw = self._persist.get("surplus_loads_managed_on", [])
        if not isinstance(raw, (list, tuple, set)):
            return set()
        return {
            entity_id
            for entity_id in raw
            if isinstance(entity_id, str) and entity_id.startswith("switch.")
        }

    async def _async_save_surplus_managed_on(self, entity_ids: set[str]) -> None:
        normalized = sorted(
            entity_id
            for entity_id in entity_ids
            if isinstance(entity_id, str) and entity_id.startswith("switch.")
        )
        if self._persist.get("surplus_loads_managed_on") == normalized:
            return
        self._persist["surplus_loads_managed_on"] = normalized
        await self._save()

    async def _async_apply_surplus_action(self, action) -> bool:
        """Run one planner action and confirm its resulting switch state."""

        managed = self._surplus_managed_on_entities()
        if action.turn_on:
            # Claim ownership before the physical switch call so a restart can
            # still turn the consumer off if the service call is interrupted.
            managed.add(action.entity_id)
            await self._async_save_surplus_managed_on(managed)
        try:
            await self.hass.services.async_call(
                "switch",
                "turn_on" if action.turn_on else "turn_off",
                {"entity_id": action.entity_id},
                blocking=True,
            )
        except Exception:
            _LOGGER.exception(
                "Could not switch surplus consumer %s %s",
                action.entity_id,
                "on" if action.turn_on else "off",
            )

        state = self.hass.states.get(action.entity_id)
        expected = "on" if action.turn_on else "off"
        if state is not None and state.state == expected:
            if action.turn_on:
                managed.add(action.entity_id)
            else:
                managed.discard(action.entity_id)
            await self._async_save_surplus_managed_on(managed)
            return True
        if action.turn_on and state is not None and state.state == "off":
            managed.discard(action.entity_id)
            await self._async_save_surplus_managed_on(managed)
        return False

    async def _async_shed_owned_surplus_loads(
        self, entity_ids: set[str] | None = None
    ) -> bool:
        """Turn off only switches previously turned on by this integration."""

        managed = self._surplus_managed_on_entities()
        requested = managed if entity_ids is None else managed & entity_ids
        already_off = {
            entity_id
            for entity_id in requested
            if (state := self.hass.states.get(entity_id)) is not None
            and state.state == "off"
        }
        managed -= already_off
        if already_off:
            await self._async_save_surplus_managed_on(managed)

        to_switch_off = {
            entity_id
            for entity_id in requested - already_off
            if (state := self.hass.states.get(entity_id)) is None
            or state.state != "off"
        }
        if to_switch_off:
            try:
                await self.hass.services.async_call(
                    "switch",
                    "turn_off",
                    {"entity_id": sorted(to_switch_off)},
                    blocking=True,
                )
            except Exception:
                _LOGGER.exception(
                    "Could not safely turn off owned surplus consumers"
                )

        turned_off = {
            entity_id
            for entity_id in to_switch_off
            if (state := self.hass.states.get(entity_id)) is not None
            and state.state == "off"
        }
        if turned_off:
            managed -= turned_off
            await self._async_save_surplus_managed_on(managed)
        return not bool(requested & managed)

    def _surplus_load_descriptions(self) -> list[dict[str, Any]]:
        return [
            {
                "entity_id": load.entity_id,
                "rated_power_w": load.rated_power_w,
                "priority": load.priority,
                "power_entity_id": load.power_entity_id,
                "measurement_pending": load.measurement_pending,
            }
            for load in self._surplus_loads
        ]

    def _surplus_batteries_full(
        self, *, soc: float | None, soc_max: float
    ) -> bool:
        batteries_full = soc is not None and float(soc) >= float(soc_max)
        runtime = getattr(self, "native_zendure", None)
        device_ids = _native_discovered_device_ids(runtime)
        if device_ids is None:
            return False
        if device_ids:
            try:
                states_by_id = runtime.fresh_device_state_map()
                batteries_full = all(
                    device_id in states_by_id
                    and (native_soc := states_by_id[device_id].soc_pct) is not None
                    and native_soc.valid
                    and _to_float(native_soc.value, None) is not None
                    and float(native_soc.value) >= float(soc_max)
                    for device_id in device_ids
                )
            except (AttributeError, TypeError, ValueError):
                batteries_full = False
        return batteries_full

    async def _async_control_surplus_loads(
        self,
        *,
        soc: float | None,
        soc_max: float,
        grid_import_w: float,
        grid_export_w: float,
        battery_discharge_w: float,
        requested_discharge_w: float,
        additional_battery_discharge_w: float,
        telemetry_fresh: bool,
    ) -> dict[str, Any]:
        """Evaluate one conservative action before applying a battery target."""

        runtime = getattr(self, "native_zendure", None)
        native_device_ids = _native_discovered_device_ids(runtime)
        if native_device_ids is None:
            telemetry_fresh = False
        elif native_device_ids:
            try:
                native_states = runtime.fresh_device_state_map()
                if any(device_id not in native_states for device_id in native_device_ids):
                    telemetry_fresh = False
                else:
                    native_samples = [
                        _native_battery_power_sample(
                            native_states[device_id].charge_power_w,
                            native_states[device_id].discharge_power_w,
                        )
                        for device_id in native_device_ids
                    ]
                    if any(sample is None for sample in native_samples):
                        telemetry_fresh = False
                    else:
                        native_discharge_w = sum(
                            sample[1] for sample in native_samples if sample is not None
                        )
                        primary_discharge_w = max(
                            0.0,
                            float(battery_discharge_w)
                            - max(0.0, float(additional_battery_discharge_w)),
                        )
                        battery_discharge_w = max(
                            primary_discharge_w, native_discharge_w
                        ) + max(0.0, float(additional_battery_discharge_w))
            except (AttributeError, TypeError, ValueError):
                telemetry_fresh = False

        managed = self._surplus_managed_on_entities()
        for entity_id in tuple(managed):
            state = self.hass.states.get(entity_id)
            if state is not None and state.state == "off":
                managed.discard(entity_id)
        await self._async_save_surplus_managed_on(managed)
        orphaned = managed - {load.entity_id for load in self._surplus_loads}
        if orphaned:
            await self._async_shed_owned_surplus_loads(orphaned)
            managed = self._surplus_managed_on_entities()
        if not self._surplus_load_control_enabled and managed:
            await self._async_shed_owned_surplus_loads()
            managed = self._surplus_managed_on_entities()

        if not self._surplus_load_config_valid:
            if managed:
                await self._async_shed_owned_surplus_loads()
            status = "configuration_invalid"
            batteries_full = False
            action = None
        elif not self._surplus_loads:
            if managed:
                await self._async_shed_owned_surplus_loads()
            status = "not_configured"
            batteries_full = False
            action = None
        else:
            batteries_full = self._surplus_batteries_full(
                soc=soc, soc_max=soc_max
            )
            states = {
                load.entity_id: (
                    True
                    if (state := self.hass.states.get(load.entity_id))
                    and state.state == "on"
                    else False
                    if state and state.state == "off"
                    else None
                )
                for load in self._surplus_loads
            }
            observation = SurplusObservation(
                sampled_at=self._clock.monotonic(),
                telemetry_fresh=telemetry_fresh,
                batteries_full=batteries_full,
                grid_export_w=max(0.0, float(grid_export_w)),
                grid_import_w=max(0.0, float(grid_import_w)),
                battery_discharge_w=max(0.0, float(battery_discharge_w)),
                requested_discharge_w=max(
                    0.0, float(requested_discharge_w)
                ),
                switch_on=states,
            )
            action = self._surplus_load_planner.evaluate(
                observation, managed_on=managed
            )
            if action is not None:
                if action.turn_on and not self._surplus_load_control_enabled:
                    status = "ready"
                else:
                    succeeded = await self._async_apply_surplus_action(action)
                    status = (
                        "consumer_activated"
                        if succeeded and action.turn_on
                        else "consumer_deactivated"
                        if succeeded
                        else "switch_error"
                    )
            elif not telemetry_fresh:
                status = "telemetry_unavailable"
            elif grid_import_w > 50:
                status = "grid_import"
            elif (
                battery_discharge_w > 30 or requested_discharge_w > 30
            ):
                status = "battery_discharge"
            elif not batteries_full:
                status = "batteries_not_full"
            elif any(state is None for state in states.values()):
                status = "switch_unavailable"
            elif states and all(states.values()):
                status = "all_on"
            else:
                status = "waiting_for_surplus"

        managed_after = self._surplus_managed_on_entities()
        managed_still_on = any(
            (state := self.hass.states.get(entity_id)) is None
            or state.state != "off"
            for entity_id in managed_after
        )
        managed_state_unknown = any(
            (state := self.hass.states.get(entity_id)) is None
            or state.state in {"unknown", "unavailable"}
            for entity_id in managed_after
        )
        requested_discharge_blocked = managed_still_on and (
            managed_state_unknown
            or not telemetry_fresh
            or grid_import_w > 50
            or max(requested_discharge_w, battery_discharge_w) > 30
            or not batteries_full
        )
        return {
            "status": status,
            "enabled": self._surplus_load_control_enabled,
            "recommended_entity_id": (
                action.entity_id
                if action is not None
                and action.turn_on
                and status in {"ready", "switch_error"}
                else None
            ),
            "last_action_entity_id": (
                action.entity_id
                if action is not None and status in {
                    "consumer_activated", "consumer_deactivated", "switch_error"
                }
                else None
            ),
            "last_action": (
                ("on" if action.turn_on else "off")
                if action is not None and status in {
                    "consumer_activated", "consumer_deactivated", "switch_error"
                }
                else None
            ),
            "reason": action.reason if action is not None else None,
            "grid_export_w": round(grid_export_w, 1),
            "grid_import_w": round(grid_import_w, 1),
            "battery_discharge_w": round(battery_discharge_w, 1),
            "requested_discharge_w": round(requested_discharge_w, 1),
            "batteries_full": batteries_full,
            "telemetry_fresh": telemetry_fresh,
            "battery_discharge_blocked": requested_discharge_blocked,
            "load_count": len(self._surplus_loads),
            "loads": self._surplus_load_descriptions(),
            "managed_on": sorted(managed_after),
            "measurement": self._surplus_measurement,
        }

    def _surplus_load_preview(self) -> dict[str, Any]:
        """Expose the latest controller decision to HA and the dashboard."""

        preview = dict(self._surplus_last_control)
        preview.update(
            {
                "enabled": self._surplus_load_control_enabled,
                "load_count": len(self._surplus_loads),
                "loads": self._surplus_load_descriptions(),
                "managed_on": sorted(self._surplus_managed_on_entities()),
                "measurement": self._surplus_measurement,
            }
        )
        return preview

    async def async_start_surplus_measurement(self, entity_id: str) -> None:
        """Start an explicitly confirmed ten-minute device power measurement."""

        if self._surplus_measurement_task and not self._surplus_measurement_task.done():
            raise ValueError("surplus_measurement_running")
        load = next((item for item in self._surplus_loads if item.entity_id == entity_id), None)
        if load is None:
            await self.update_surplus_load_options(self.entry.options)
            load = next((item for item in self._surplus_loads if item.entity_id == entity_id), None)
        if load is None or not load.power_entity_id:
            raise ValueError("surplus_measurement_sensor_missing")
        registry = er.async_get(self.hass)
        switch_entry = registry.async_get(entity_id)
        power_entry = registry.async_get(load.power_entity_id)
        if (
            switch_entry is None or power_entry is None
            or not switch_entry.device_id
            or switch_entry.device_id != power_entry.device_id
            or switch_entry.disabled_by or power_entry.disabled_by
        ):
            raise ValueError("surplus_measurement_device_mismatch")
        switch = self.hass.states.get(entity_id)
        if switch is None or switch.state != "off":
            raise ValueError("surplus_measurement_switch_must_be_off")
        standby_power = self._surplus_power_w(load.power_entity_id)
        if standby_power is None:
            raise ValueError("surplus_measurement_sensor_unavailable")
        if standby_power > 20:
            raise ValueError("surplus_measurement_sensor_active_while_off")
        self._surplus_measurement = {"status": "running", "entity_id": entity_id, "samples": 0}
        self._surplus_measurement_task = self.hass.async_create_task(
            self._async_measure_surplus_load(load),
            f"surplus measurement {entity_id}",
        )

    async def async_stop_surplus_measurement(self) -> None:
        """Cancel a running measurement and let its cleanup turn the switch off."""

        task = self._surplus_measurement_task
        if task is None or task.done():
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    def _surplus_power_w(self, entity_id: str) -> float | None:
        state = self.hass.states.get(entity_id)
        if state is None or state.attributes.get("device_class") != "power":
            return None
        unit = state.attributes.get("unit_of_measurement")
        if unit not in {"W", "kW"}:
            return None
        value = _to_float(state.state, None)
        if value is None or not math.isfinite(value) or value < 0:
            return None
        return value * (1000 if unit == "kW" else 1)

    async def _async_measure_surplus_load(self, load) -> None:
        samples: list[float] = []
        result: float | None = None
        failure = "insufficient_samples"
        try:
            await self.hass.services.async_call("switch", "turn_on", {"entity_id": load.entity_id}, blocking=True)
            for index in range(120):
                await asyncio.sleep(5)
                switch = self.hass.states.get(load.entity_id)
                if switch is None or switch.state != "on":
                    failure = "switch_off_during_measurement"
                    break
                power = self._surplus_power_w(load.power_entity_id)
                if power is None:
                    failure = "sensor_unavailable"
                    break
                if index >= 6:
                    samples.append(power)
                self._surplus_measurement = {"status": "running", "entity_id": load.entity_id, "samples": len(samples)}
            else:
                result = measured_rated_power(samples)
        except asyncio.CancelledError:
            failure = "cancelled"
            raise
        except Exception:
            failure = "service_error"
            _LOGGER.exception("Surplus consumer measurement failed")
        finally:
            try:
                final_switch = self.hass.states.get(load.entity_id)
                if final_switch is not None and final_switch.state == "on":
                    await self.hass.services.async_call("switch", "turn_off", {"entity_id": load.entity_id}, blocking=True)
            except Exception:
                _LOGGER.exception("Could not turn off measured surplus consumer")
                failure = "turn_off_failed"
                result = None
            self._surplus_measurement = {"status": "completed" if result is not None else failure, "entity_id": load.entity_id, "samples": len(samples), "rated_power_w": round(result, 1) if result is not None else None}
            self._surplus_measurement_task = None
        if result is not None:
            options = dict(self.entry.options)
            records = [dict(item) for item in options.get(CONF_SURPLUS_LOADS, [])]
            for item in records:
                if item.get("entity_id") == load.entity_id and item.get("power_entity_id") == load.power_entity_id:
                    item["rated_power_w"] = round(result, 1)
                    item.pop("measurement_pending", None)
                    options[CONF_SURPLUS_LOADS] = records
                    self.hass.config_entries.async_update_entry(self.entry, options=options)
                    break

    async def _async_update_data(self) -> dict[str, Any]:
        # An urgent phase export refresh must not start a second control
        # cycle while this one is still writing device commands.
        lock_requested = self._clock.monotonic()
        async with self._control_cycle_lock:
            self._control_lock_wait_seconds = max(0.0, self._clock.monotonic() - lock_requested)
            self._control_cycle_running = True
            try:
                return await self._async_run_control_cycle()
            finally:
                self._control_cycle_running = False

    async def _async_run_control_cycle(self) -> dict[str, Any]:
        # Include periodic cycles in the same throttle so grid events cannot
        # cause a second control evaluation immediately after one just ran.
        await self._async_retry_pending_debug_export()
        self._grid_last_refresh_monotonic = self._clock.monotonic()
        timing_enabled = self._debug_recorder.is_active
        cycle_started_monotonic = (
            self._clock.monotonic() if timing_enabled else None
        )
        grid_acquisition_seconds: float | None = None
        grid_state_age_seconds: float | None = None
        technical_decision_seconds: float | None = None
        command_execution_seconds: float | None = None
        command_started_at = None
        command_completed_at = None
        try:
            if self._persist.get("last_ts") is None:
                await self._load()
                self._persist["last_ts"] = self._clock.utc_now().isoformat()

            now = self._clock.utc_now()

            native_runtime = getattr(self, "native_zendure", None)
            await self._async_update_external_cooling()
            if (
                getattr(self, "_phase_export_urgent_in_progress", False)
                and native_runtime is not None
                and hasattr(native_runtime, "async_refresh_selected_zensdk_state")
            ):
                await native_runtime.async_refresh_selected_zensdk_state()
            native_baseline = (
                native_runtime.consume_control_baseline()
                if native_runtime is not None
                and hasattr(native_runtime, "consume_control_baseline")
                else None
            )
            if native_baseline is not None:
                baseline_mode, baseline_input_w, baseline_output_w = native_baseline
                self._persist["last_set_mode"] = baseline_mode
                self._persist["last_set_input_w"] = baseline_input_w
                self._persist["last_set_output_w"] = baseline_output_w
                self._persist["prev_charge_w"] = baseline_input_w
                self._persist["prev_discharge_w"] = baseline_output_w
                self._persist["native_handover_baseline_mode"] = baseline_mode
                self._persist["native_handover_baseline_input_w"] = baseline_input_w
                self._persist["native_handover_baseline_output_w"] = baseline_output_w

            native_state = (
                native_runtime.selected_device_state()
                if native_runtime is not None
                and (native_runtime.control_enabled or self.entry.data.get("connection_type") == "native")
                and hasattr(native_runtime, "selected_device_state")
                else None
            )
            native_mode = (
                native_state.mode.value
                if native_state is not None and native_state.mode.valid
                else None
            )
            current_ac_mode = resolve_observed_ac_mode(
                native_mode=(
                    str(native_mode) if native_mode is not None else None
                ),
                native_mode_valid=bool(
                    native_state is not None
                    and native_state.mode.valid
                ),
                entity_mode=self._state(self.entities.ac_mode),
            )
            native_soc = native_state.soc_pct if native_state is not None else None
            soc = (
                float(native_soc.value)
                if native_soc is not None and native_soc.valid
                else _to_float(self._state(self.entities.soc), None)
            )
            soc_source = (
                "native_zendure"
                if native_soc is not None and native_soc.valid
                else "home_assistant_entity"
            )
            pv_entity_ids = self._configured_pv_entities()
            pv_raw_values = []
            for entity_id in pv_entity_ids:
                state = self.hass.states.get(entity_id)
                unit = state.attributes.get("unit_of_measurement") if state else None
                pv_raw_values.append(normalize_pv_reading(self._state(entity_id), unit))
            native_pv = _to_float(self._state(self.entities.native_pv), None)
            if native_state is not None:
                native_pv = float(native_state.pv_power_w.value) if native_state.pv_power_w.valid else None
            native_pv_fallback = None
            if not pv_entity_ids and native_state is not None:
                grouped, group_pv = self._native_group_pv_power()
                native_pv_fallback = group_pv if grouped else native_pv
            pv_measurement = resolve_pv_measurement(
                tuple(zip(pv_entity_ids, pv_raw_values)),
                native_power_w=native_pv_fallback,
            )
            pv = pv_measurement.power_w

            if soc is not None and (
                not math.isfinite(float(soc))
                or not 0.0 <= float(soc) <= 100.0
            ):
                return await self._enter_safe_idle(
                    reason="soc_invalid",
                    raw_values={
                        "soc_raw": self._state(self.entities.soc),
                        "pv_raw": pv_raw_values,
                        "native_soc_validity": (
                            str(native_soc.validity)
                            if native_soc is not None
                            else None
                        ),
                    },
                )

            if soc is not None:
                soc = float(soc)
            pv_sensor_valid = pv is not None
            pv_w = float(pv or 0.0)
            native_pv_configured = native_state is not None or bool(self.entities.native_pv)
            native_pv_sensor_valid = native_pv is not None
            native_pv_w = float(native_pv or 0.0)
            native_passthrough_grouped, native_passthrough_group_w = (
                self._native_group_pv_power(productive_only=True)
                if native_runtime is not None
                else (False, None)
            )
            native_passthrough_pv_w = (
                native_passthrough_group_w if native_passthrough_grouped else native_pv
            )
            profile = self._get_active_profile()
            native_passthrough_source = bool(
                profile.get(
                    "PV_HOUSELOAD_PASSTHROUGH_USE_NATIVE_PV", False
                )
                or (
                    native_passthrough_grouped
                    and profile.get(
                        "PV_HOUSELOAD_PASSTHROUGH", False
                    )
                )
            )
            native_passthrough_wakeup_device_id = (
                self._native_group_pv_wakeup_device_id()
                if native_passthrough_grouped and native_passthrough_source
                else None
            )
            native_passthrough_wakeup_state = None
            if native_passthrough_wakeup_device_id and native_runtime is not None:
                native_passthrough_wakeup_state = (
                    native_runtime.fresh_device_state_map().get(
                        native_passthrough_wakeup_device_id
                    )
                )

            battery_capacity_kwh = self._get_battery_capacity()
            if native_runtime is not None and native_runtime.control_enabled and battery_capacity_kwh <= 0:
                return await self._enter_safe_idle(
                    reason="native_capacity_unavailable",
                    raw_values={"capacity_status": native_runtime.selected_capacity().reason},
                )

            device_capabilities = self._device_profile.capabilities

            export_market_price = self._get_export_market_price(now)
            feed_in_tariff = float(
                export_market_price.current_price
                if export_market_price.valid
                else 0.0
            )

            offgrid_raw = _to_float(
                self._state(self.entities.offgrid_power),
                None,
            )
            if native_state is not None:
                offgrid_raw = float(native_state.offgrid_power_w.value) if native_state.offgrid_power_w.valid else None

            offgrid_mode_raw = self._state(self.entities.offgrid_mode)
            offgrid_mode = self._normalize_offgrid_mode(offgrid_mode_raw)

            supports_offgrid_socket = bool(
                device_capabilities.supports_offgrid_socket
            ) or bool(self.entities.offgrid_power)

            supports_offgrid_input = device_capabilities.supports_offgrid_input

            offgrid_load_active_w = float(
                profile.get("OFFGRID_LOAD_ACTIVE_W", 50.0) or 50.0
            )

            offgrid_available = bool(
                supports_offgrid_socket
                and (native_state is not None or self.entities.offgrid_power)
                and offgrid_raw is not None
            )

            offgrid_power_raw_w = float(offgrid_raw or 0.0)

            # Confirmed for SF2400Pro/ZHA:
            # positive Off-Grid power means active load at the island socket.
            offgrid_power_w = max(0.0, offgrid_power_raw_w)

            offgrid_mode_allows_active = offgrid_mode not in ("off",)

            offgrid_load_active = bool(
                offgrid_available
                and offgrid_mode_allows_active
                and offgrid_power_w > offgrid_load_active_w
            )

            # Diagnostic only for now. Direction for Off-Grid input/source still
            # needs separate verification.
            offgrid_source_active = bool(
                supports_offgrid_input
                and offgrid_available
                and offgrid_power_raw_w < -offgrid_load_active_w
            )

            offgrid_active = bool(offgrid_load_active or offgrid_source_active)

            soc_min = self._get_setting(
                SETTING_SOC_MIN,
                profile.get("SOC_MIN", DEFAULT_SOC_MIN),
            )
            soc_max = self._get_setting(
                SETTING_SOC_MAX,
                profile.get("SOC_MAX", DEFAULT_SOC_MAX),
            )
            soc_min, soc_max = self._selected_soc_bounds(soc_min, soc_max)
            resume_margin = float(profile.get("SOC_DISCHARGE_RESUME_MARGIN", 3.0))

            max_charge = self._get_setting(
                SETTING_MAX_CHARGE,
                profile.get("MAX_CHARGE_W", DEFAULT_MAX_CHARGE),
            )
            max_discharge = self._get_setting(
                SETTING_MAX_DISCHARGE,
                profile.get("MAX_DISCHARGE_W", DEFAULT_MAX_DISCHARGE),
            )

            configured_max_charge = float(max_charge)
            profile_max_in = float(profile.get("MAX_INPUT_W", max_charge))
            profile_max_out = float(profile.get("MAX_OUTPUT_W", max_discharge))
            try:
                configured_packs = int(
                    self._get_setting(
                        SETTING_BATTERY_PACKS,
                        DEFAULT_BATTERY_PACKS,
                    )
                )
            except (TypeError, ValueError):
                configured_packs = DEFAULT_BATTERY_PACKS
            max_battery_charge_limit, max_ac_input, max_charge = resolve_charge_limits(
                profile,
                configured_charge_w=configured_max_charge,
                battery_packs=configured_packs,
                native_pv_w=native_pv_w,
                native_pv_valid=bool(
                    native_pv_configured and native_pv_sensor_valid
                ),
            )
            group_max_input_w = self._native_group_max_input_w(
                native_runtime,
                selected_max_input_w=float(max_ac_input),
                reserve_soc_pct=float(soc_min),
                maximum_soc_pct=float(soc_max),
            )
            aggregate_charge_limit_w = (
                float(group_max_input_w)
                if group_max_input_w is not None
                else float(max_charge)
            )
            aggregate_ac_input_limit_w = (
                float(group_max_input_w)
                if group_max_input_w is not None
                else float(max_ac_input)
            )
            aggregate_total_charge_limit_w = (
                max(
                    float(max_battery_charge_limit),
                    aggregate_charge_limit_w,
                )
                if group_max_input_w is not None
                else float(max_battery_charge_limit)
            )
            max_discharge = min(float(max_discharge), profile_max_out)

            soc_limits_valid = bool(
                0.0 <= float(soc_min) < float(soc_max) <= 100.0
            )
            power_limits_valid = bool(
                float(max_charge) >= 0.0
                and float(max_ac_input) >= 0.0
                and float(max_discharge) > 0.0
                and float(profile_max_in) > 0.0
                and float(profile_max_out) > 0.0
            )

            price_profile = price_input_profile(self.price_currency)
            expensive = self._get_setting(
                SETTING_PRICE_THRESHOLD,
                price_profile.default_expensive_threshold,
            )
            very_expensive = self._get_setting(
                SETTING_VERY_EXPENSIVE_THRESHOLD,
                price_profile.default_very_expensive_threshold,
            )
            emergency_soc = self._get_setting(SETTING_EMERGENCY_SOC, DEFAULT_EMERGENCY_SOC)
            emergency_w = self._get_setting(SETTING_EMERGENCY_CHARGE, DEFAULT_EMERGENCY_CHARGE)
            profit_margin_pct = self._get_setting(
                SETTING_PROFIT_MARGIN_PCT,
                DEFAULT_PROFIT_MARGIN_PCT,
            )
            forecast_base_load_w = self._get_setting(
                SETTING_FORECAST_BASE_LOAD,
                DEFAULT_FORECAST_BASE_LOAD,
            )
            learned_planning_enabled = bool(
                self.entry.options.get(
                    SETTING_LEARNED_PLANNING_ENABLED,
                    DEFAULT_LEARNED_PLANNING_ENABLED,
                )
            )

            ai_mode = normalize_ai_mode(
                self.runtime_mode.get("ai_mode", AI_MODE_AUTOMATIC)
            )
            self.runtime_mode["ai_mode"] = ai_mode

            previous_soc = _to_float(self._persist.get("prev_soc"), None)
            previous_soc_at = None
            try:
                previous_soc_at = dt_util.parse_datetime(
                    str(self._persist.get("soc_accounting_last_accepted_at") or "")
                )
                if previous_soc_at is not None:
                    previous_soc_at = dt_util.as_utc(previous_soc_at)
            except (TypeError, ValueError):
                previous_soc_at = None

            soc_sensor_gap_fallback = False
            soc_sensor_gap_age_seconds: float | None = None
            if soc is None:
                now_utc = dt_util.as_utc(now)
                if previous_soc_at is not None:
                    soc_sensor_gap_age_seconds = (
                        now_utc - previous_soc_at
                    ).total_seconds()

                last_input_w = max(
                    0.0,
                    float(self._persist.get("last_set_input_w", 0.0) or 0.0),
                )
                last_output_w = max(
                    0.0,
                    float(self._persist.get("last_set_output_w", 0.0) or 0.0),
                )
                power_state = str(self._persist.get("power_state") or "")
                active_command = bool(
                    (power_state == "charging" and last_input_w > 0.0)
                    or (power_state == "discharging" and last_output_w > 0.0)
                )
                automatic_mode = ai_mode in {
                    AI_MODE_AUTOMATIC,
                    AI_MODE_ECONOMIC,
                    AI_MODE_SUMMER,
                }
                native_soc_gap_eligible = bool(
                    native_soc is None
                    or native_soc.validity
                    in {
                        ValueValidity.MISSING,
                        ValueValidity.UNKNOWN,
                        ValueValidity.UNAVAILABLE,
                        ValueValidity.STALE,
                        ValueValidity.NEVER_RECEIVED,
                    }
                )
                native_device_not_offline = bool(
                    native_state is None
                    or (
                        native_state.online.value is not False
                        and native_state.online.validity is not ValueValidity.OFFLINE
                    )
                )
                soc_sensor_gap_fallback = bool(
                    previous_soc_at is not None
                    and may_reuse_cached_soc_during_gap(
                        age_seconds=(
                            soc_sensor_gap_age_seconds
                            if soc_sensor_gap_age_seconds is not None
                            else float("inf")
                        ),
                        automatic_mode=automatic_mode,
                        active_command=active_command,
                        source_allows_grace=(
                            native_soc_gap_eligible
                            and native_device_not_offline
                        ),
                        cached_soc_pct=previous_soc,
                        capacity_kwh=battery_capacity_kwh,
                        soc_min_pct=float(soc_min),
                        soc_max_pct=float(soc_max),
                        max_charge_w=float(max_charge),
                        max_discharge_w=float(max_discharge),
                    )
                )
                if soc_sensor_gap_fallback:
                    soc = float(previous_soc)
                    soc_source = "last_valid_grace"
                else:
                    return await self._enter_safe_idle(
                        reason="soc_invalid",
                        raw_values={
                            "soc_raw": self._state(self.entities.soc),
                            "pv_raw": pv_raw_values,
                            "soc_cached_value_pct": previous_soc,
                            "soc_cached_age_seconds": soc_sensor_gap_age_seconds,
                            "soc_sensor_gap_grace_seconds": (
                                SOC_SENSOR_GAP_GRACE_SECONDS
                            ),
                            "native_soc_validity": (
                                str(native_soc.validity)
                                if native_soc is not None
                                else None
                            ),
                        },
                    )

            manual_action = effective_manual_action(
                ai_mode, self.runtime_mode.get("manual_action")
            )

            if soc_sensor_gap_fallback:
                soc_accounting = SocAccountingDecision(
                    accounting_soc=float(previous_soc),
                    accepted=False,
                    status="sensor_gap_hold",
                    pending_soc=_to_float(
                        self._persist.get("soc_outlier_pending_soc"), None
                    ),
                    pending_count=int(
                        self._persist.get("soc_outlier_pending_count", 0) or 0
                    ),
                )
            else:
                soc_accounting = evaluate_soc_for_accounting(
                    raw_soc=soc,
                    previous_soc=previous_soc,
                    previous_at=previous_soc_at,
                    now=now,
                    capacity_kwh=battery_capacity_kwh,
                    max_charge_w=resolve_charge_limits(
                        profile,
                        configured_charge_w=DEFAULT_MAX_CHARGE,
                        battery_packs=self._get_setting(
                            SETTING_BATTERY_PACKS,
                            DEFAULT_BATTERY_PACKS,
                        ),
                    )[0],
                    max_discharge_w=float(
                        profile.get("MAX_OUTPUT_W", DEFAULT_MAX_DISCHARGE)
                        or DEFAULT_MAX_DISCHARGE
                    ),
                    pending_soc=_to_float(
                        self._persist.get("soc_outlier_pending_soc"), None
                    ),
                    pending_count=int(
                        self._persist.get("soc_outlier_pending_count", 0) or 0
                    ),
                )
            accounting_soc = float(soc_accounting.accounting_soc)
            if not soc_sensor_gap_fallback:
                self._persist["soc_outlier_status"] = soc_accounting.status
                self._persist["soc_outlier_pending_soc"] = soc_accounting.pending_soc
                self._persist["soc_outlier_pending_count"] = soc_accounting.pending_count

            delta_kwh = 0.0
            if (
                soc_accounting.accepted
                and previous_soc is not None
                and battery_capacity_kwh > 0
            ):
                delta_kwh = battery_capacity_kwh * (
                    (accounting_soc - previous_soc) / 100.0
                )
            if soc_accounting.accepted and not soc_sensor_gap_fallback:
                self._persist["prev_soc"] = accounting_soc
                self._persist["soc_accounting_last_accepted_at"] = now.isoformat()
            
            # V4.3.0-dev5.7:
            # Strategic PV handover policy.
            #
            # Automatic:
            #   React quickly to confirmed PV surplus. Short grid-import phases
            #   do not need to trigger immediate house-load coverage.
            #
            # Autarky (internal legacy key AI_MODE_SUMMER):
            #   Preserve stronger INPUT/OUTPUT hysteresis because continuous
            #   house-load coverage has priority and changing clouds must not
            #   cause rapid mode flapping.
            #
            # Manual:
            #   No automatic PV handover policy is required.
            if ai_mode in {AI_MODE_AUTOMATIC, AI_MODE_ECONOMIC}:
                pv_handover_policy = "fast"
                load_coverage_priority = False

            elif ai_mode == AI_MODE_SUMMER:
                pv_handover_policy = "stable"
                load_coverage_priority = True

            else:
                pv_handover_policy = "default"
                load_coverage_priority = False

            grid_sensor_configured = self.entities.grid_mode != GRID_MODE_NONE
            grid_acquisition_started = (
                self._clock.monotonic() if timing_enabled else None
            )
            grid_import_raw, grid_export_raw = self._get_grid()
            if grid_acquisition_started is not None:
                if self.entities.grid_mode in GRID_MODE_DIRECT_METERS:
                    grid_acquisition_seconds = self._shelly_last_read_duration_s
                    if self._shelly_last_read_at is not None:
                        grid_state_age_seconds = max(
                            0.0,
                            (
                                dt_util.as_utc(now)
                                - dt_util.as_utc(self._shelly_last_read_at)
                            ).total_seconds(),
                        )
                else:
                    grid_acquisition_seconds = max(
                        0.0,
                        self._clock.monotonic() - grid_acquisition_started,
                    )
                    grid_state_age_seconds = self._get_grid_state_age_seconds(now)
            grid_sensor_valid = bool(
                grid_sensor_configured
                and grid_import_raw is not None
                and grid_export_raw is not None
            )
            grid_power_w = (
                float(grid_import_raw) - float(grid_export_raw)
                if grid_sensor_valid
                else None
            )
            grid_sensor_gap_seconds = self._grid_sensor_gap_grace.observe(
                now=self._clock.monotonic(),
                valid=grid_sensor_valid,
            )
            grid_import = float(grid_import_raw or 0.0)
            grid_export = float(grid_export_raw or 0.0)
                
            grid_history_state = self._grid_history.update(
                grid_import_w=float(grid_import or 0.0),
                grid_export_w=float(grid_export or 0.0),
                valid=grid_sensor_valid,
            )

            import_market_price = self._get_import_market_price(now)
            price_now = (
                import_market_price.current_price
                if import_market_price.valid
                else None
            )
            price_points = list(
                import_market_price.forecast.points
                if import_market_price.forecast is not None
                else ()
            )

            forecast_by_entry: dict[str, Any] = {}
            forecast_summary = await async_build_forecast_summary(
                hass=self.hass,
                config_entry_ids=self.entities.pv_forecast_config_entries,
                today_entity_id=self.entities.pv_forecast_today,
                tomorrow_entity_id=self.entities.pv_forecast_tomorrow,
                installed_pv_wp=self._get_installed_pv_wp(),
                forecast_base_load_w=float(forecast_base_load_w),
                clock=self._clock,
                forecast_by_entry=forecast_by_entry,
            )

            charge_source = self._managed_group_power_source(self.entities.additional_battery_charge)
            discharge_source = self._managed_group_power_source(self.entities.additional_battery_discharge)
            additional_battery_charge_w = _to_float(
                self._state(self.entities.additional_battery_charge) if not charge_source else None,
                0.0,
            )
            additional_battery_charge_w = float(additional_battery_charge_w or 0.0)

            additional_battery_discharge_raw = (
                self._state(self.entities.additional_battery_discharge) if not discharge_source else None
            )
            additional_battery_discharge_value = _to_float(
                additional_battery_discharge_raw, None
            )
            additional_battery_discharge_sensor_valid = (
                self.entities.additional_battery_discharge is None
                or discharge_source
                or additional_battery_discharge_value is not None
            )
            additional_battery_discharge_w = additional_battery_discharge_value
            additional_battery_discharge_w = float(additional_battery_discharge_w or 0.0)
            additional_battery_discharge_active = additional_battery_discharge_w > 50.0

            if additional_battery_discharge_active:
                self._persist["pv_charge_latched"] = False
                self._persist["pv_charge_start_counter"] = 0
                self._persist["pv_charge_stop_counter"] = 0

            daily_avg_price = None
            daily_min_price = None
            daily_max_price = None

            price_stats = daily_price_statistics(
                price_points,
                now_local=self._clock.local_now(),
            )
            if price_stats is not None:
                daily_avg_price = price_stats.average
                daily_min_price = price_stats.minimum
                daily_max_price = price_stats.maximum

            peak_factor = float(
                self.runtime_settings.get(
                    SETTING_PEAK_FACTOR,
                    DEFAULT_PEAK_FACTOR,
                )
            )

            valley_factor = float(
                self.runtime_settings.get(
                    SETTING_VALLEY_FACTOR,
                    DEFAULT_VALLEY_FACTOR,
                ) or DEFAULT_VALLEY_FACTOR
            )

            pv_charge_start_export_w = self._get_setting(
                SETTING_PV_CHARGE_START_EXPORT_W,
                DEFAULT_PV_CHARGE_START_EXPORT_W,
            )

            battery_raw = self._state(self.entities.battery_ac_power)
            battery_power_value = _to_float(battery_raw, None)
            native_charge = (
                native_state.charge_power_w if native_state is not None else None
            )
            native_discharge = (
                native_state.discharge_power_w if native_state is not None else None
            )
            native_power_sample = _native_battery_power_sample(
                native_charge, native_discharge
            )
            if native_power_sample is not None:
                battery_charge_w, battery_discharge_w = native_power_sample
                battery_power = battery_discharge_w - battery_charge_w
                battery_ac_power_sensor_valid = True
                battery_power_source = "native_zendure"
            else:
                battery_ac_power_sensor_valid = battery_power_value is not None
                battery_power = float(battery_power_value or 0.0)
                battery_discharge_w = max(0.0, battery_power)
                battery_charge_w = max(0.0, -battery_power)
                battery_power_source = "home_assistant_entity"

            pv_attributable_export_w = compute_pv_attributable_export_w(
                grid_export_w=float(grid_export or 0.0),
                battery_discharge_w=float(battery_discharge_w),
                previous_discharge_w=float(
                    self._persist.get("prev_discharge_w", 0.0)
                    or 0.0
                ),
                last_output_w=float(
                    self._persist.get("last_set_output_w", 0.0)
                    or 0.0
                ),
                additional_battery_discharge_w=float(
                    additional_battery_discharge_w or 0.0
                ),
            )

            pv_charge_start_counter, pv_charge_stop_counter, pv_charge_latched = (
                self._update_pv_charge_hysteresis(
                    grid_import_w=float(grid_import or 0.0),
                    grid_export_w=float(grid_export or 0.0),
                    pv_w=float(pv_w or 0.0),
                    pv_charge_start_export_w=float(pv_charge_start_export_w),
                    battery_discharge_w=float(battery_discharge_w),
                    previous_discharge_w=float(
                        self._persist.get("prev_discharge_w", 0.0)
                        or 0.0
                    ),
                    last_output_w=float(
                        0.0
                        if current_ac_mode == "input"
                        else (
                            self._persist.get("last_set_output_w", 0.0)
                            or 0.0
                        )
                    ),
                    additional_battery_discharge_w=float(
                        additional_battery_discharge_w or 0.0
                    ),
                    mppt_clips_without_output=(
                        device_capabilities.mppt_clips_without_output
                    ),
                )
            )

            very_cheap_price = self.runtime_settings.get("very_cheap_price", None)
            if very_cheap_price is not None:
                try:
                    very_cheap_price = float(very_cheap_price)
                except Exception:
                    very_cheap_price = None

            engine_health = "ok"
            if not grid_sensor_valid:
                engine_health = "grid_sensor_invalid"
            elif not pv_sensor_valid:
                engine_health = "pv_sensor_invalid"
            elif not price_points:
                engine_health = "no_price_data"
            elif price_now is None:
                engine_health = "no_current_price"

            house_load_battery_charge_w = battery_charge_w
            house_load_battery_discharge_w = battery_discharge_w
            house_load_battery_power_source = battery_power_source
            all_native_states = getattr(
                native_runtime,
                "fresh_device_states",
                lambda: (),
            )()
            native_battery_totals = _native_battery_power_totals(
                all_native_states
            )
            if native_battery_totals is not None:
                (
                    house_load_battery_charge_w,
                    house_load_battery_discharge_w,
                ) = native_battery_totals
                house_load_battery_power_source = "native_multi_system"

            house_load = max(
                0.0,
                float(grid_import)
                + float(pv_w)
                + float(house_load_battery_discharge_w)
                - float(grid_export)
                - float(house_load_battery_charge_w)
            )

            # V4.1.0 learned charge-window planning:
            # Data collection and diagnostics only. No decision impact yet.
            self._update_learned_load_history(
                now=now,
                house_load_w=float(house_load),
            )

            learned_samples = self._get_learned_load_samples()

            learned_slot_model = build_slot_model(
                samples=learned_samples,
                now=now,
            )
            learned_profile_diagnostics = build_profile_diagnostics(
                model=learned_slot_model,
                now=now,
            )

            learned_readiness = evaluate_readiness(learned_slot_model)

            learned_charge_power_samples = self._get_learned_charge_power_samples()
            learned_charge_power = learned_typical_charge_power_w(
                samples=learned_charge_power_samples,
                now=now,
            )

            planning_energy_status, group_energy = self._group_planning_energy(
                float(soc_min), float(soc_max)
            )
            group_planning_unavailable = planning_energy_status not in {"single", "ready"}
            learned_charge_plan = build_learned_charge_plan(
                model=learned_slot_model,
                readiness=learned_readiness,
                now=now,
                market_price=import_market_price,
                forecast=forecast_summary,
                total_battery_capacity_kwh=(
                    group_energy.capacity_kwh if group_energy else float(battery_capacity_kwh)
                ),
                current_soc=group_energy.soc_pct if group_energy else float(soc),
                soc_min=float(soc_min),
                soc_max=float(soc_max),
                profile_charge_limit_w=float(aggregate_charge_limit_w),
                current_effective_charge_cap_w=float(aggregate_charge_limit_w),
                # The existing learned samples describe the selected system,
                # not the aggregate charge rate of a controlled group. Use
                # the verified sum of member input limits for group planning;
                # single-device plans retain the learned estimate.
                learned_typical_charge_power_w=(
                    float(group_max_input_w)
                    if group_max_input_w is not None
                    else learned_charge_power
                ),
                force_active=False,
                peak_factor=peak_factor,
                available_energy_kwh_override=(
                    group_energy.available_kwh if group_energy else None
                ),
                chargeable_energy_kwh_override=(
                    group_energy.chargeable_kwh if group_energy else None
                ),
            )
            if group_energy:
                learned_charge_plan = replace(
                    learned_charge_plan, planning_soc_pct=group_energy.soc_pct
                )
            elif group_planning_unavailable:
                learned_charge_plan = LearnedChargePlan(
                    status=learned_readiness.status,
                    mode=LEARNED_MODE_CLASSIC_FALLBACK,
                    blocking_reason=f"group_planning_{planning_energy_status}",
                    decision_reason=LEARNED_REASON_NOT_READY,
                )
                learned_planning_enabled = False

            charge_commit = self._get_charge_commit()
            forecast_deadline = (
                charge_commit.deadline
                if charge_commit.active and charge_commit.deadline is not None
                else learned_charge_plan.planning_deadline
            )
            self._device_forecast_charge_kwh = (
                device_forecast_energy_until(
                    self._energy_scope.get("pv_sources", []),
                    forecast_by_entry,
                    now_local=self._clock.local_now(),
                    deadline=forecast_deadline,
                    forecast_base_load_w=float(forecast_base_load_w),
                )
                if forecast_deadline is not None
                else {}
            )

            season = self._season_detection(
                pv_w=pv_w,
                export_w=float(grid_export),
                now=now,
            )
            
            # V4.3.0-dev5.0:
            # Build the new unified automatic-strategy context.
            #
            # Diagnostic only in dev5.0. DecisionEngine still uses the existing
            # strategy paths, so this must not change charging or discharging.
            automatic_season_context = (
                "summer_like"
                if str(season) == "summer"
                else "winter_like"
                if str(season) == "winter"
                else "neutral"
            )

            automatic_strategy_context = self._automatic_strategy.evaluate(
                automatic_mode_active=(
                    str(ai_mode) in {AI_MODE_AUTOMATIC, AI_MODE_ECONOMIC}
                ),
                season_context=automatic_season_context,
                pv_w=float(pv_w or 0.0),
                house_load_w=float(house_load or 0.0),
                installed_pv_wp=float(
                    self._get_installed_pv_wp()
                ),
                soc=float(soc),
                soc_min=float(soc_min),
                soc_max=float(soc_max),
                price_now=price_now,
                price_min=daily_min_price,
                price_max=daily_max_price,
                price_average=daily_avg_price,
                forecast_status=str(
                    forecast_summary.status
                ),
                pv_outlook=str(
                    forecast_summary.pv_outlook
                ),
                forecast_remaining_today_kwh=float(
                    forecast_summary.remaining_today_kwh
                ),
                forecast_tomorrow_kwh=float(
                    forecast_summary.tomorrow_kwh
                ),
                grid_import_w=float(grid_import or 0.0),
                metadata={
                    "legacy_season_mode": str(season),
                    "grid_import_w": round(
                        float(grid_import or 0.0),
                        2,
                    ),
                    "grid_export_w": round(
                        float(grid_export or 0.0),
                        2,
                    ),
                    "daily_min_price": daily_min_price,
                    "daily_max_price": daily_max_price,
                    "daily_average_price": daily_avg_price,
                },
            )

            if ai_mode != AI_MODE_MANUAL:
                self._update_adaptive_cell_protection(
                    native_runtime, base_min=float(soc_min), max_soc=float(soc_max)
                )
            else:
                self._adaptive_cell_samples = {}
                self._adaptive_cell_diagnostics = {}
            if native_runtime is not None and ai_mode != AI_MODE_MANUAL:
                max_discharge = self._adaptive_cell_limit(
                    getattr(native_runtime, "selected_device_id", None),
                    float(max_discharge), float(soc_min), float(soc_max)
                )
            global_lowest_cell_voltage = self._get_global_lowest_cell_voltage()
            cell_voltage_by_device = self._get_cell_voltage_minimums_by_device()
            selected_native_id = getattr(native_runtime, "selected_device_id", None)
            selected_cell_voltage = cell_voltage_by_device.get(
                selected_native_id,
                None
                if (
                    native_runtime is not None
                    and self.entry.data.get("connection_type") == "native"
                )
                else global_lowest_cell_voltage,
            )
            cell_voltage_status = self._get_cell_voltage_status(global_lowest_cell_voltage)
            cell_voltage_soc_plausibility = self._get_cell_voltage_soc_plausibility(
                soc=float(soc),
                soc_min=float(soc_min),
                global_lowest_cell_voltage=global_lowest_cell_voltage,
            )

            self._persist["global_lowest_cell_voltage"] = global_lowest_cell_voltage
            self._persist["cell_voltage_status"] = cell_voltage_status
            self._persist["cell_voltage_soc_plausibility"] = cell_voltage_soc_plausibility

            cell_voltage_discharge_blocked = self._update_cell_voltage_discharge_hysteresis(
                selected_cell_voltage
            )
            cell_voltage_discharge_blocked = bool(
                cell_voltage_discharge_blocked
                or self._persist.get(
                    "cell_voltage_post_emergency_discharge_locked", False
                )
            )

            discharge_blocked_by_soc_min = self._update_discharge_resume_hysteresis(
                soc=float(soc),
                soc_min=float(soc_min),
                resume_margin=float(resume_margin),
            )

            (
                trade_soc_min_reset_count,
                trade_cycle_below_soc_min,
            ) = trade_soc_min_reset_state(
                soc=accounting_soc,
                soc_min=float(soc_min),
                previous_count=int(
                    self._persist.get("trade_soc_min_reset_count", 0) or 0
                ),
                previously_confirmed=bool(
                    self._persist.get("trade_cycle_below_soc_min", False)
                ),
            )
            self._persist["trade_soc_min_reset_count"] = (
                trade_soc_min_reset_count
            )

            if trade_cycle_below_soc_min:
                self._persist["trade_avg_charge_price"] = 0.0
                self._persist["trade_charged_kwh"] = 0.0
                self._persist["trade_cycle_below_soc_min"] = True
                self._persist["pending_charge_price_evidence"] = None
            elif float(soc) > float(soc_min):
                self._persist["trade_cycle_below_soc_min"] = False

            per_device_cell_emergency = (
                self._update_per_device_cell_voltage_emergencies(
                    cell_voltage_by_device
                )
            )
            cell_voltage_emergency_active = (
                self._update_cell_voltage_emergency_hysteresis(
                    selected_cell_voltage
                )
            )
            if selected_native_id is not None:
                cell_voltage_emergency_active = per_device_cell_emergency.get(
                    selected_native_id, cell_voltage_emergency_active
                )
            emergency_commands_active_raw = self._persist.get(
                "per_system_cell_protection_command_active", {}
            )
            emergency_commands_active = (
                dict(emergency_commands_active_raw)
                if isinstance(emergency_commands_active_raw, Mapping)
                else {}
            )
            if (
                native_runtime is not None
                and bool(getattr(native_runtime, "control_enabled", False))
                and ai_mode != AI_MODE_MANUAL
                and self._cell_voltage_protection_enabled()
            ):
                for system_id, emergency_active in per_device_cell_emergency.items():
                    if (
                        system_id == selected_native_id
                        or not emergency_active
                        or system_id not in cell_voltage_by_device
                    ):
                        continue
                    device_limit_w = native_runtime.maximum_charge_power_for(
                        system_id
                    )
                    emergency_limit_w = min(
                        device_limit_w,
                        max(0.0, float(self._get_setting(
                            SETTING_EMERGENCY_CHARGE,
                            DEFAULT_EMERGENCY_CHARGE,
                        ))),
                    )
                    if emergency_limit_w <= 0.0:
                        continue
                    emergency_command = DeviceCommand(
                        ac_mode=ZENDURE_MODE_INPUT,
                        input_limit_w=emergency_limit_w,
                        output_limit_w=0.0,
                        reason="cell_voltage_emergency_charge",
                        should_write_mode=True,
                        should_write_input=True,
                        should_write_output=True,
                        metadata={"command_path": "per_system_cell_protection"},
                    )
                    result = await native_runtime.async_execute_device_command(
                        emergency_command,
                        device_id=system_id,
                    )
                    if result.status is not CommandExecutionStatus.APPLIED:
                        _LOGGER.debug(
                            "Per-system cell-protection command was not applied: %s",
                            result.reason,
                        )
                    else:
                        emergency_commands_active[system_id] = True
            if (
                native_runtime is not None
                and bool(getattr(native_runtime, "control_enabled", False))
            ):
                for system_id in tuple(emergency_commands_active):
                    should_release = (
                        ai_mode == AI_MODE_MANUAL
                        or not self._cell_voltage_protection_enabled()
                        or not per_device_cell_emergency.get(system_id, False)
                    )
                    if (
                        system_id == selected_native_id
                        or system_id not in cell_voltage_by_device
                        or not should_release
                    ):
                        continue
                    release_result = await native_runtime.async_execute_device_command(
                        DeviceCommand(
                            ac_mode=ZENDURE_MODE_OUTPUT,
                            input_limit_w=0.0,
                            output_limit_w=0.0,
                            reason="cell_voltage_emergency_release",
                            should_write_mode=True,
                            should_write_input=True,
                            should_write_output=True,
                            metadata={"command_path": "per_system_cell_protection"},
                        ),
                        device_id=system_id,
                    )
                    if release_result.status is CommandExecutionStatus.APPLIED:
                        emergency_commands_active.pop(system_id, None)
            self._persist["per_system_cell_protection_command_active"] = (
                emergency_commands_active
            )

            manual_mode_active = ai_mode == AI_MODE_MANUAL

            if manual_mode_active:
                sf800_stop_reason = "manual_mode"

                self._persist["pv_houseload_passthrough_active"] = False
                self._persist["pv_houseload_passthrough_forced"] = False
                self._persist["pv_houseload_passthrough_started_ts"] = None
                self._persist["pv_houseload_passthrough_export_counter"] = 0
                self._persist["pv_houseload_passthrough_target_w"] = 0.0
                self._persist["pv_houseload_passthrough_stop_reason"] = sf800_stop_reason
                self._persist["pv_houseload_passthrough_wakeup_active"] = False
                self._persist["pv_houseload_passthrough_wakeup_started_ts"] = None
                self._persist["pv_houseload_passthrough_wakeup_stop_reason"] = "manual_mode"

                pv_houseload_passthrough_active = False
                pv_houseload_passthrough_wakeup_active = False
                pv_houseload_passthrough_target_w = 0.0
                pv_houseload_passthrough_stop_reason = sf800_stop_reason
            else:
                passthrough_pv_w = float(pv_w or 0.0)
                if native_passthrough_source:
                    # The output is physically supplied by this Zendure
                    # system's DC PV input. Do not mistake unrelated household
                    # PV production for power available to this device.
                    passthrough_pv_w = float(native_passthrough_pv_w or 0.0)
                passthrough_pv_sensor_valid = bool(
                    native_passthrough_group_w is not None
                    if native_passthrough_grouped and native_passthrough_source
                    else (
                        native_pv_sensor_valid
                        if native_passthrough_source
                        else pv_sensor_valid
                    )
                )
                current_output_limit_w = None
                if (
                    native_passthrough_wakeup_state is not None
                    and native_passthrough_wakeup_state.setpoints.output_limit_w.valid
                ):
                    current_output_limit_w = _to_float(
                        native_passthrough_wakeup_state.setpoints.output_limit_w.value,
                        None,
                    )
                passthrough_group_limit = (
                    self._native_group_max_output_w(
                        native_runtime,
                        selected_max_output_w=float(max_discharge),
                        reserve_soc_pct=float(soc_min),
                        maximum_soc_pct=float(soc_max),
                    )
                    if native_passthrough_grouped
                    and native_passthrough_source
                    else None
                )
                pv_houseload_passthrough_active, pv_houseload_passthrough_target_w, pv_houseload_passthrough_stop_reason = (
                    self._update_pv_houseload_passthrough(
                        now=now,
                        profile=profile,
                        soc=float(soc),
                        soc_min=float(soc_min),
                        soc_max=float(soc_max),
                        pv_w=passthrough_pv_w,
                        house_load_w=float(house_load),
                        grid_import_w=float(grid_import or 0.0),
                        grid_export_w=float(grid_export or 0.0),
                        max_output_w=(
                            passthrough_group_limit
                            if passthrough_group_limit is not None
                            else float(max_discharge)
                        ),
                        pv_charge_start_export_w=float(pv_charge_start_export_w),
                        discharge_blocked_by_soc_min=bool(discharge_blocked_by_soc_min),
                        cell_voltage_discharge_blocked=bool(cell_voltage_discharge_blocked),
                        cell_voltage_emergency_active=bool(cell_voltage_emergency_active),
                        additional_battery_charge_w=float(additional_battery_charge_w or 0.0),
                        pv_charge_latched=bool(pv_charge_latched),
                        pv_sensor_valid=passthrough_pv_sensor_valid,
                        current_output_limit_w=current_output_limit_w,
                        wakeup_enabled=bool(
                            native_passthrough_wakeup_device_id
                        ),
                        wakeup_device_id=native_passthrough_wakeup_device_id,
                        automatic_mode_active=(
                            ai_mode in {AI_MODE_AUTOMATIC, AI_MODE_ECONOMIC}
                        ),
                        forecast_status=str(forecast_summary.status),
                        pv_outlook=str(forecast_summary.pv_outlook),
                        forecast_remaining_today_kwh=float(
                            forecast_summary.remaining_today_kwh
                        ),
                        price_now=(
                            float(price_now)
                            if price_now is not None
                            else None
                        ),
                        very_expensive_threshold=float(very_expensive),
                        battery_capacity_kwh=float(battery_capacity_kwh),
                    )
                )
            pv_houseload_passthrough_wakeup_active = bool(
                self._persist.get(
                    "pv_houseload_passthrough_wakeup_active", False
                )
            )

            # The strategy computes its discharge request before the technical
            # group allocator runs. Give it the group's available ceiling so a
            # selected device's profile cannot cap the entire group request.
            strategy_group_max_output_w = (
                self._native_group_max_output_w(
                    native_runtime,
                    selected_max_output_w=float(max_discharge),
                    reserve_soc_pct=float(soc_min),
                    maximum_soc_pct=float(soc_max),
                )
                if native_runtime is not None
                else None
            )
            strategy_max_discharge_w = (
                strategy_group_max_output_w
                if strategy_group_max_output_w is not None
                else float(max_discharge)
            )

            ctx = RuntimeSnapshot(
                now=now,
                soc=soc,
                soc_min=float(soc_min),
                soc_max=float(soc_max),
                emergency_soc=float(emergency_soc),
                emergency_charge_w=float(emergency_w),
                max_charge_w=float(aggregate_charge_limit_w),
                max_discharge_w=float(strategy_max_discharge_w),
                grid_import_w=float(grid_import),
                grid_export_w=float(grid_export),
                pv_w=float(pv_w),
                house_load_w=float(house_load),
                battery_discharge_w=float(battery_discharge_w),
                battery_charge_w=float(battery_charge_w),
                last_output_w=float(
                    self._persist.get("last_set_output_w", 0.0)
                    or 0.0
                ),
                avg_charge_price=self._persist.get("trade_avg_charge_price"),
                economics_average_battery_charge_price=(
                    self._economics_engine.total_snapshot().average_battery_charge_price
                ),
                expensive_threshold=float(expensive),
                very_expensive_threshold=float(very_expensive),
                profit_margin_pct=float(profit_margin_pct),
                import_market_price=import_market_price,
                export_market_price=export_market_price,
                ai_mode=ai_mode,
                manual_action=manual_action,
                season=season,
                profile=profile,
                prev_discharge_w=float(self._persist.get("prev_discharge_w", 0.0)),
                prev_charge_w=float(self._persist.get("prev_charge_w", 0.0)),
                battery_capacity_kwh=battery_capacity_kwh,
                peak_factor=peak_factor,
                valley_factor=valley_factor,
                very_cheap_price=very_cheap_price,
                additional_battery_charge_w=additional_battery_charge_w,
                additional_battery_discharge_w=additional_battery_discharge_w,
                pv_charge_start_export_w=float(pv_charge_start_export_w),
                cell_voltage_emergency_active=cell_voltage_emergency_active,
                forecast=forecast_summary,
                pv_charge_start_counter=int(pv_charge_start_counter),
                pv_charge_stop_counter=int(pv_charge_stop_counter),
                pv_charge_latched=bool(pv_charge_latched),
                forecast_wait_block_counter=int(self._persist.get("forecast_wait_block_counter", 0)),
                discharge_blocked_by_soc_min=bool(discharge_blocked_by_soc_min),
                cell_voltage_discharge_blocked=bool(cell_voltage_discharge_blocked),
                pv_houseload_passthrough_active=bool(pv_houseload_passthrough_active),
                pv_houseload_passthrough_target_w=float(pv_houseload_passthrough_target_w),
                pv_houseload_passthrough_stop_reason=str(pv_houseload_passthrough_stop_reason),
                learned_charge_plan=learned_charge_plan,
                learned_planning_enabled=bool(learned_planning_enabled),
                offgrid_power_w=float(offgrid_power_w),
                offgrid_mode=str(offgrid_mode),
                offgrid_available=bool(offgrid_available),
                offgrid_active=bool(offgrid_active),
                offgrid_load_active=bool(offgrid_load_active),
                offgrid_source_active=bool(offgrid_source_active),
                automatic_strategy_active=bool(
                    automatic_strategy_context.active
                ),
                automatic_weighting=str(
                    automatic_strategy_context.weighting
                ),
                automatic_pv_weight=float(
                    automatic_strategy_context.pv_weight
                ),
                automatic_price_weight=float(
                    automatic_strategy_context.price_weight
                ),
                automatic_reserve_weight=float(
                    automatic_strategy_context.reserve_weight
                ),
                automatic_forecast_weight=float(
                    automatic_strategy_context.forecast_weight
                ),
                automatic_discharge_allowed=bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_discharge_allowed",
                        False,
                    )
                ),
                automatic_discharge_reason=str(
                    automatic_strategy_context.metadata.get(
                        "automatic_discharge_reason",
                        "not_evaluated",
                    )
                ),
                automatic_peak_reserve_allowed=bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_peak_reserve_allowed",
                        False,
                    )
                ),
                automatic_peak_reserve_reason=str(
                    automatic_strategy_context.metadata.get(
                        "automatic_peak_reserve_reason",
                        "not_evaluated",
                    )
                ),
                automatic_valley_charge_allowed=bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_valley_charge_allowed",
                        False,
                    )
                ),
                automatic_valley_charge_reason=str(
                    automatic_strategy_context.metadata.get(
                        "automatic_valley_charge_reason",
                        "not_evaluated",
                    )
                ),
                automatic_planning_allowed=bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_planning_allowed",
                        False,
                    )
                ),
                automatic_planning_reason=str(
                    automatic_strategy_context.metadata.get(
                        "automatic_planning_reason",
                        "not_evaluated",
                    )
                ),
                grid_sensor_configured=bool(grid_sensor_configured),
                grid_sensor_valid=bool(grid_sensor_valid),
                pv_sensor_valid=bool(pv_sensor_valid),
                pv_partial_w=pv_measurement.partial_power_w,
                soc_limits_valid=bool(soc_limits_valid),
                power_limits_valid=bool(power_limits_valid),
            )

            base_required_kwh = (
                battery_capacity_kwh
                * max(0.0, float(soc_max) - float(soc))
                / 100.0
            )

            if (
                self._engine._forecast_supports_waiting(ctx, base_required_kwh)
                and self._engine._is_valley_price_now(ctx)
                and self._engine._is_real_pv_underperforming(ctx)
            ):
                self._persist["forecast_wait_block_counter"] = int(
                    self._persist.get("forecast_wait_block_counter", 0)
                ) + 1
            else:
                self._persist["forecast_wait_block_counter"] = 0

            ctx.forecast_wait_block_counter = int(
                self._persist.get("forecast_wait_block_counter", 0)
            )

            learned_planning_blocks_competing_grid_charge = bool(
                self._engine._learned_planning_waits_for_window(ctx)
            )

            maintenance_status = self._full_charge_maintenance.sensor_data(
                getattr(native_runtime, "selected_device_id", None)
            )
            maintenance_decision = None
            per_system_maintenance: list[tuple[str, Any]] = []
            maintenance_pv_share_w = max(
                0.0, float(pv_attributable_export_w or 0.0)
            )
            maintenance_enabled = bool(self.entry.options.get(
                SETTING_FULL_CHARGE_MAINTENANCE_ENABLED,
                DEFAULT_FULL_CHARGE_MAINTENANCE_ENABLED,
            ))
            if (
                native_runtime is not None
                and hasattr(native_runtime, "full_charge_maintenance_input")
                and getattr(native_runtime, "discovered_device_ids", ())
            ):
                for system_id in native_runtime.discovered_device_ids:
                    maintenance_input = native_runtime.full_charge_maintenance_input(
                        device_id=system_id,
                        now=now,
                        enabled=maintenance_enabled,
                        # The source-aware latch has already verified live PV
                        # attribution and the configured export threshold. A
                        # zero threshold must not make 0 W export a PV window.
                        pv_window_favorable=bool(pv_charge_latched),
                        price_window_favorable=bool(
                            price_now is not None
                            and self._engine._is_valley_price_now(ctx)
                        ),
                        strategic_charge_active=bool(
                            system_id == native_runtime.selected_device_id
                            and self._persist.get("charge_commit_active", False)
                        ),
                        automation_allowed=bool(ai_mode != AI_MODE_MANUAL),
                    )
                    if maintenance_input is None:
                        continue
                    system_decision = self._full_charge_maintenance.evaluate(
                        system_id,
                        maintenance_input,
                        interval_days=int(self.entry.options.get(
                            SETTING_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS,
                            DEFAULT_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS,
                        )),
                    )
                    per_system_maintenance.append((system_id, system_decision))
                    if system_id == native_runtime.selected_device_id:
                        maintenance_decision = system_decision
                        if system_decision.temporary_user_limit_override:
                            ctx.soc_max = 100.0
                pv_request_count = sum(
                    decision_item.request_full_charge
                    and decision_item.temporary_user_limit_override
                    and decision_item.selected_window.value == "pv_surplus"
                    for system_id, decision_item in per_system_maintenance
                )
                maintenance_pv_share_w = (
                    max(0.0, float(pv_attributable_export_w or 0.0))
                    / max(1, pv_request_count)
                )
                maintenance_commands_raw = self._persist.get(
                    "per_system_maintenance_command_active", {}
                )
                maintenance_commands_active = (
                    dict(maintenance_commands_raw)
                    if isinstance(maintenance_commands_raw, Mapping)
                    else {}
                )
                for system_id, system_decision in per_system_maintenance:
                    if (
                        system_id == native_runtime.selected_device_id
                        or per_device_cell_emergency.get(system_id, False)
                        or not system_decision.request_full_charge
                        or not system_decision.temporary_user_limit_override
                        or not maintenance_enabled
                        or ai_mode == AI_MODE_MANUAL
                    ):
                        continue
                    charge_limit_w = native_runtime.maximum_charge_power_for(
                        system_id
                    )
                    if charge_limit_w <= 0.0:
                        continue
                    if system_decision.selected_window.value == "pv_surplus":
                        charge_limit_w = min(
                            charge_limit_w,
                            maintenance_pv_share_w,
                        )
                    if charge_limit_w <= 0.0:
                        continue
                    maintenance_command = DeviceCommand(
                        ac_mode=ZENDURE_MODE_INPUT,
                        input_limit_w=charge_limit_w,
                        output_limit_w=0.0,
                        reason="full_charge_maintenance",
                        should_write_mode=True,
                        should_write_input=True,
                        should_write_output=True,
                        metadata={"command_path": "per_system_maintenance"},
                    )
                    result = await native_runtime.async_execute_device_command(
                        maintenance_command,
                        device_id=system_id,
                    )
                    if result.status is not CommandExecutionStatus.APPLIED:
                        _LOGGER.debug(
                            "Per-system full-charge maintenance command was not "
                            "applied for a configured device: %s",
                            result.reason,
                        )
                    else:
                        maintenance_commands_active[system_id] = True
                requested_secondary = {
                    system_id
                    for system_id, system_decision in per_system_maintenance
                    if (
                        system_id != native_runtime.selected_device_id
                        and system_decision.request_full_charge
                        and system_decision.temporary_user_limit_override
                        and maintenance_enabled
                        and ai_mode != AI_MODE_MANUAL
                        and not per_device_cell_emergency.get(system_id, False)
                    )
                }
                for system_id in tuple(maintenance_commands_active):
                    if system_id in requested_secondary:
                        continue
                    if per_device_cell_emergency.get(system_id, False):
                        maintenance_commands_active.pop(system_id, None)
                        continue
                    if system_id not in cell_voltage_by_device:
                        continue
                    release_result = await native_runtime.async_execute_device_command(
                        DeviceCommand(
                            ac_mode=ZENDURE_MODE_OUTPUT,
                            input_limit_w=0.0,
                            output_limit_w=0.0,
                            reason="full_charge_maintenance_complete",
                            should_write_mode=True,
                            should_write_input=True,
                            should_write_output=True,
                            metadata={"command_path": "per_system_maintenance"},
                        ),
                        device_id=system_id,
                    )
                    if release_result.status is CommandExecutionStatus.APPLIED:
                        maintenance_commands_active.pop(system_id, None)
                self._persist["per_system_maintenance_command_active"] = (
                    maintenance_commands_active
                )
                maintenance_status = self._full_charge_maintenance.sensor_data(
                    getattr(native_runtime, "selected_device_id", None)
                )

            decision = self._engine.evaluate(ctx)
            strategy_selection = self._engine.last_strategy_selection

            maintenance_application = apply_maintenance_charge_request(
                decision,
                maintenance_decision,
                configured_soc_max=float(soc_max),
                max_charge_w=float(aggregate_charge_limit_w),
                grid_export_w=(
                    maintenance_pv_share_w
                    if (
                        maintenance_decision is not None
                        and maintenance_decision.selected_window.value == "pv_surplus"
                    )
                    else float(grid_export or 0.0)
                ),
                automation_allowed=bool(
                    ai_mode != AI_MODE_MANUAL and maintenance_enabled
                ),
            )
            decision = maintenance_application.decision
            if maintenance_application.applied:
                soc_max = maintenance_application.effective_soc_max

            cell_voltage_post_emergency_discharge_locked = (
                self._update_cell_voltage_post_emergency_discharge_lock(
                    cell_voltage_emergency_active=bool(
                        cell_voltage_emergency_active
                    ),
                    decision_action=str(decision.action or ""),
                    decision_reason=str(decision.reason or ""),
                    measured_charge_w=float(battery_charge_w or 0.0),
                    soc=float(soc),
                    resume_soc=float(soc_min) + max(0.0, float(resume_margin)),
                    global_lowest_cell_voltage=selected_cell_voltage,
                )
            )
            cell_voltage_discharge_blocked = bool(
                cell_voltage_discharge_blocked
                or cell_voltage_post_emergency_discharge_locked
            )

            strict_low_soc_protection = bool(profile.get("LOW_SOC_PROTECTION_STRICT", False))
            low_soc_pv_charge_requires_export = bool(
                profile.get("LOW_SOC_PV_CHARGE_REQUIRES_EXPORT", False)
            )
            protection_active = bool(
                discharge_blocked_by_soc_min or cell_voltage_discharge_blocked
            )

            if (
                strict_low_soc_protection
                and low_soc_pv_charge_requires_export
                and protection_active
                and decision.ac_mode == "input"
                and float(decision.charge_w or 0.0) > 0.0
                and decision.reason == "pv_surplus_charge"
            ):
                if (
                    float(grid_export or 0.0) < float(pv_charge_start_export_w)
                    or float(grid_import or 0.0) > 30.0
                ):
                    decision.charge_w = 0.0
                    decision.discharge_w = 0.0
                    decision.action = "idle"
                    decision.ac_mode = "output"
                    decision.reason = "pv_charge_blocked_by_discharge_protection"
                    
            soc_limit = self._get_soc_limit()
            pv_houseload_passthrough_selected = bool(
                decision.reason == "pv_house_load_passthrough"
            )
            native_pv_passthrough_selected = bool(
                pv_houseload_passthrough_selected
                and native_passthrough_source
            )
            if (
                native_pv_passthrough_selected
                and not pv_houseload_passthrough_wakeup_active
            ):
                # The 2400Pro can route its own live PV input to AC output.
                # Clamp once more at the final strategic decision boundary so
                # neither an earlier target nor a stale smoothing value can
                # request more output than the measured native PV source.
                decision.discharge_w = min(
                    max(0.0, float(decision.discharge_w or 0.0)),
                    max(0.0, float(native_passthrough_pv_w or 0.0)),
                )

            # V4.3.0-dev8:
            # Off-Grid load remains visible in diagnostics but no longer
            # rewrites the selected INPUT/OUTPUT strategy. The device itself
            # supplies the island socket independently from the AC house path.

            if soc_limit == 1 and decision.ac_mode == "input" and float(decision.charge_w or 0.0) > 0:
                decision.charge_w = 0.0
                decision.action = "idle"
                decision.reason = "soc_limit_upper"
            elif (
                soc_limit == 2
                and decision.ac_mode == "output"
                and float(decision.discharge_w or 0.0) > 0
                and not native_pv_passthrough_selected
            ):
                decision.discharge_w = 0.0
                decision.action = "idle"
                decision.reason = "soc_limit_lower"

            if (
                decision.ac_mode == "output"
                and float(decision.discharge_w or 0.0) > 0.0
                and discharge_blocked_by_soc_min
                and decision.reason != "pv_house_load_passthrough"
            ):
                decision.discharge_w = 0.0
                decision.action = "idle"
                decision.reason = "soc_min_resume_block"

            if (
                decision.ac_mode == "output"
                and float(decision.discharge_w or 0.0) > 0.0
                and cell_voltage_discharge_blocked
                and decision.reason != "pv_house_load_passthrough"
            ):
                decision.discharge_w = 0.0
                decision.action = "idle"
                decision.reason = (
                    "cell_voltage_sensor_invalid"
                    if cell_voltage_status == "sensor_invalid"
                    else "cell_voltage_cutoff_block"
                )

            # Keep active discharge stable without coupling Automatic mode to
            # the seasonal diagnostic context.
            #
            # - Explicit Autarkie mode keeps the existing house-load coverage.
            # - Automatic only keeps an already active economic discharge while
            #   AutomaticStrategy permits discharge and the effective price
            #   threshold remains reached.
            autarky_cover_mode_active = bool(
                ai_mode == AI_MODE_SUMMER
            )

            previous_regulation_state = str(
                self._persist.get("regulation_active_state", "none") or "none"
            )

            last_output_w = max(
                0.0,
                float(self._persist.get("last_set_output_w", 0.0) or 0.0),
            )

            automatic_economic_hold_active = maintain_active_economic_discharge(
                automatic_mode_active=(
                    ai_mode in {AI_MODE_AUTOMATIC, AI_MODE_ECONOMIC}
                ),
                strategy_active=bool(automatic_strategy_context.active),
                strategy_allows_discharge=bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_discharge_allowed",
                        False,
                    )
                ),
                effective_price_reached=(
                    self._engine._is_effective_discharge_price_reached(ctx)
                ),
                previous_regulation_state=previous_regulation_state,
                active_output_w=last_output_w,
            )

            discharge_hold_mode_active = bool(
                autarky_cover_mode_active
                or automatic_economic_hold_active
            )

            original_discharge_reason = str(decision.reason or "")

            previous_economic_discharge_source_reason = str(
                self._persist.get(
                    "automatic_economic_discharge_source_reason",
                    "",
                )
                or ""
            )

            economic_discharge_source_reason = (
                economic_discharge_continuation_reason(
                    hold_active=automatic_economic_hold_active,
                    decision_action=str(decision.action or ""),
                    decision_reason=original_discharge_reason,
                    previous_source_reason=(
                        previous_economic_discharge_source_reason
                    ),
                )
            )

            previous_discharge_w = max(
                0.0,
                float(
                    self._persist.get(
                        "prev_discharge_w",
                        0.0,
                    )
                    or 0.0
                ),
            )

            active_discharge_output_w = max(
                previous_discharge_w,
                last_output_w,
            )

            stable_export_cycles = int(
                getattr(
                    grid_history_state,
                    "stable_export_cycles",
                    0,
                )
                or 0
            )

            discharge_exit_cycles = int(
                profile.get(
                    "DISCHARGE_EXIT_EXPORT_CYCLES",
                    8,
                )
                or 8
            )

            discharge_exit_export_w = max(
                80.0,
                float(
                    profile.get(
                        "EXPORT_GUARD_W",
                        80.0,
                    )
                    or 80.0
                ),
            )

            grid_export_now_w = max(
                0.0,
                float(grid_export or 0.0),
            )

            discharge_exit_confirmed = bool(
                grid_export_now_w >= discharge_exit_export_w
                and stable_export_cycles >= discharge_exit_cycles
            )

            if (
                discharge_hold_mode_active
                and ai_mode != AI_MODE_MANUAL
                and decision.action == "idle"
                and (
                    (
                        autarky_cover_mode_active
                        and original_discharge_reason
                        in {"idle", "state_idle", "standby"}
                    )
                    or (
                        automatic_economic_hold_active
                        and economic_discharge_source_reason is not None
                    )
                )
                and active_discharge_output_w > 0.0
                and float(soc) > float(soc_min)
                and not bool(discharge_blocked_by_soc_min)
                and not bool(cell_voltage_discharge_blocked)
                and not bool(cell_voltage_emergency_active)
                and float(additional_battery_charge_w or 0.0) <= 50.0
                and soc_limit != 2
                and not discharge_exit_confirmed
            ):
                hold_discharge_w = max(
                    self._engine._discharge_keepalive_w(ctx),
                    min(
                        active_discharge_output_w,
                        float(max_discharge),
                    ),
                )

                hold_reason = (
                    "summer_cover_deficit"
                    if autarky_cover_mode_active
                    else economic_discharge_source_reason
                )

                decision = DecisionResult(
                    action="discharge",
                    ac_mode="output",
                    charge_w=0.0,
                    discharge_w=hold_discharge_w,
                    reason=hold_reason,
                    target_soc=decision.target_soc,
                    current_peak_threshold=(
                        decision.current_peak_threshold
                    ),
                    current_valley_threshold=(
                        decision.current_valley_threshold
                    ),
                    economic_discharge_threshold=(
                        decision.economic_discharge_threshold
                    ),
                    effective_discharge_threshold=(
                        decision.effective_discharge_threshold
                    ),
                )

                if autarky_cover_mode_active:
                    self._persist["summer_discharge_latch_reason"] = (
                        f"hold_{original_discharge_reason}"
                    )
                    self._persist[
                        "automatic_discharge_latch_reason"
                    ] = "none"
                else:
                    self._persist["summer_discharge_latch_reason"] = "none"
                    self._persist[
                        "automatic_discharge_latch_reason"
                    ] = f"hold_{original_discharge_reason}"

            else:
                self._persist["summer_discharge_latch_reason"] = "none"
                self._persist["automatic_discharge_latch_reason"] = "none"

            if (
                ai_mode in {AI_MODE_AUTOMATIC, AI_MODE_ECONOMIC}
                and economic_discharge_source_reason is not None
                and str(decision.action or "") == "discharge"
            ):
                self._persist[
                    "automatic_economic_discharge_source_reason"
                ] = economic_discharge_source_reason
            else:
                self._persist[
                    "automatic_economic_discharge_source_reason"
                ] = ""
            
            regulation_runtime = self._get_regulation_runtime_state()

            # V4.2 PV charge latch continuation:
            # In the improved regulation path, do not let a short idle cycle from
            # the strategic DecisionEngine immediately stop an already active PV
            # charge. This can happen in the morning transition when charging
            # consumes the visible export for one or more cycles.
            #
            # The technical regulation should continue PV charging and let the
            # PowerController reduce input smoothly until stable grid import
            # confirms that PV charge should really exit.
            pv_charge_exit_import_cycles = int(
                profile.get("PV_CHARGE_EXIT_IMPORT_CYCLES", 3) or 3
            )

            original_decision_reason = str(decision.reason or "")

            if (
                ai_mode != AI_MODE_MANUAL
                and str(regulation_runtime.active_regulation_state)
                == "pv_charge_active"
                and bool(pv_charge_latched)
                and decision.action == "idle"
                and original_decision_reason in (
                    "idle",
                    "state_idle",
                    "standby",
                )
                and int(grid_history_state.stable_import_cycles or 0)
                < pv_charge_exit_import_cycles
                and soc_limit != 1
                and not additional_battery_discharge_active
                and not bool(cell_voltage_emergency_active)
                and float(soc) < float(soc_max)
            ):
                decision = DecisionResult(
                    action="charge",
                    ac_mode="input",
                    charge_w=max(
                        0.0,
                        float(self._persist.get("last_set_input_w", 0.0) or 0.0),
                    ),
                    discharge_w=0.0,
                    reason="pv_surplus_charge",
                    target_soc=decision.target_soc,
                )

                self._persist["regulation_pv_charge_latch_continue_reason"] = (
                    original_decision_reason
                )
            else:
                self._persist["regulation_pv_charge_latch_continue_reason"] = "none"

            critical_data_reason = str(decision.reason or "") in {
                "sensor_invalid",
                "soc_invalid",
                "grid_sensor_invalid",
                "soc_limits_invalid",
                "power_limits_invalid",
                "cell_voltage_sensor_invalid",
            }

            if critical_data_reason:
                critical_reason = str(decision.reason or "sensor_invalid")
                previous_output_w = max(
                    0.0,
                    float(self._persist.get("last_set_output_w", 0.0) or 0.0),
                )
                active_discharge = bool(
                    self._persist.get("power_state") == "discharging"
                    and previous_output_w > 0.0
                )
                automatic_mode = ai_mode in {
                    AI_MODE_AUTOMATIC,
                    AI_MODE_ECONOMIC,
                    AI_MODE_SUMMER,
                }
                if (
                    critical_reason == "grid_sensor_invalid"
                    and self._grid_sensor_gap_grace.may_hold_discharge(
                        elapsed_seconds=grid_sensor_gap_seconds,
                        automatic_mode=automatic_mode,
                        active_discharge=active_discharge,
                    )
                ):
                    return await self._hold_active_output_during_grid_gap(
                        now=now,
                        elapsed_seconds=grid_sensor_gap_seconds,
                        held_output_w=previous_output_w,
                        ai_mode=ai_mode,
                    )

                if bool(self._persist.get("charge_commit_active", False)):
                    self._clear_charge_commit(
                        critical_reason
                    )

                return await self._enter_safe_idle(
                    reason=critical_reason,
                    raw_values={
                        "soc": float(soc),
                        "pv_w": float(pv_w),
                        "pv_sensor_valid": bool(pv_sensor_valid),
                        "deficit": float(grid_import),
                        "surplus": float(grid_export),
                        "grid_sensor_configured": bool(
                            grid_sensor_configured
                        ),
                        "grid_sensor_valid": bool(grid_sensor_valid),
                        "soc_limits_valid": bool(soc_limits_valid),
                        "power_limits_valid": bool(power_limits_valid),
                    },
                )
                
            # The strategic AC charge binding runs before power tracking and
            # StrategyIntent creation so the unified regulation sees it.
            if not maintenance_application.applied:
                decision = self._apply_charge_commit(
                    now=now,
                    decision=decision,
                    learned_charge_plan=learned_charge_plan,
                    soc=float(soc),
                    soc_max=float(soc_max),
                    max_charge_w=float(aggregate_charge_limit_w),
                    group_max_charge_w=(
                        float(group_max_input_w)
                        if group_max_input_w is not None
                        else None
                    ),
                    ai_mode=str(ai_mode),
                    manual_action=str(manual_action),
                    additional_battery_discharge_w=float(
                        additional_battery_discharge_w or 0.0
                    ),
                    offgrid_load_active=bool(offgrid_load_active),
                    cell_voltage_emergency_active=bool(
                        cell_voltage_emergency_active
                    ),
                    price_now=price_now,
                    effective_discharge_threshold=(
                        decision.effective_discharge_threshold
                    ),
                    very_expensive_threshold=float(very_expensive),
                    automatic_peak_reserve_allowed=bool(
                        automatic_strategy_context.metadata.get(
                            "automatic_peak_reserve_allowed",
                            False,
                        )
                    ),
                    battery_charge_w=float(battery_charge_w or 0.0),
                )

            # V4.3.0-dev5.6.3:
            # Charge source classification, economic accounting and diagnostics
            # must use the final decision after protection, technical holds and
            # strategic AC charge binding have been applied.            
            charge_price_applied = None
            charge_source = "no_charge_delta"
            charge_price_bootstrap_active = False
            is_grid_charge = False
            charge_grid_part_w = 0.0
            charge_pv_part_w = 0.0

            # V4.3.0-dev2.1:
            # Use the original AC charge reason for price/source attribution while an
            # AC-Ladebindung is active. The strategy reason itself remains
            # charge_commit_active, but the price logic needs e.g. valley_opportunity_charge.
            charge_pricing_reason = self._charge_pricing_reason(decision.reason)

            stored_commit_price = _to_float(
                self._persist.get("charge_commit_price_per_kwh"),
                None,
            )
            pricing_price_now = (
                float(price_now)
                if price_now is not None
                else stored_commit_price
            )

            current_charge_pricing = classify_charge_pricing(
                grid_import_w=float(grid_import or 0.0),
                grid_export_w=float(grid_export or 0.0),
                decision_charge_w=float(decision.charge_w or 0.0),
                decision_ac_mode=str(decision.ac_mode),
                price_now=pricing_price_now,
                feed_in_tariff=float(feed_in_tariff),
                battery_charge_w=float(battery_charge_w),
                decision_reason=charge_pricing_reason,
                native_pv_w=float(native_pv_w),
                native_pv_valid=bool(
                    native_pv_configured and native_pv_sensor_valid
                ),
            )

            # Charge pricing may fall back to the requested charge power when
            # measured charging is absent. The physical energy ledger must
            # never account that command as delivered energy, so only reuse
            # the pricing attribution when actual battery charge is measured.
            measured_charge_pricing = (
                current_charge_pricing
                if float(battery_charge_w) > 30.0
                else None
            )

            # V4.6.0 economics energy accounting uses measured battery/grid
            # power and the already centralized charge-source attribution.
            # Each physical direction is represented once: total grid export
            # remains an export flow, while its battery-attributable subset is
            # tracked separately for later benefit calculations.
            battery_to_grid_w = min(
                float(battery_discharge_w), float(grid_export)
            )
            battery_to_home_w = max(
                0.0, float(battery_discharge_w) - battery_to_grid_w
            )
            autarky_native_pv_w = float(native_pv_w)
            autarky_native_pv_valid = bool(
                native_pv_configured and native_pv_sensor_valid
            )
            if len(all_native_states) > 1:
                native_pv_values = []
                for device_state in all_native_states:
                    measured_pv = device_state.pv_power_w
                    if measured_pv is None or not measured_pv.valid:
                        native_pv_values = []
                        break
                    try:
                        value = float(measured_pv.value)
                    except (TypeError, ValueError):
                        native_pv_values = []
                        break
                    if not math.isfinite(value):
                        native_pv_values = []
                        break
                    native_pv_values.append(max(0.0, value))
                if len(native_pv_values) == len(all_native_states):
                    autarky_native_pv_w = sum(native_pv_values)
                    autarky_native_pv_valid = True
                else:
                    # A partial PV sum could wrongly label grid-charged energy
                    # as solar-origin, so use only the global flow fallback.
                    autarky_native_pv_w = 0.0
                    autarky_native_pv_valid = False

            autarky_charge_pricing = None
            if float(house_load_battery_charge_w) > 30.0:
                # This classification is used only for the physical PV/grid
                # split. Unlike economic accounting, unknown price data must
                # not make grid energy look like PV-origin energy.
                autarky_charge_pricing = classify_charge_pricing(
                    grid_import_w=float(grid_import or 0.0),
                    grid_export_w=float(grid_export or 0.0),
                    decision_charge_w=float(decision.charge_w or 0.0),
                    decision_ac_mode=str(decision.ac_mode),
                    price_now=(
                        pricing_price_now
                        if pricing_price_now is not None
                        else 0.0
                    ),
                    feed_in_tariff=float(feed_in_tariff),
                    battery_charge_w=float(house_load_battery_charge_w),
                    decision_reason=charge_pricing_reason,
                    native_pv_w=autarky_native_pv_w,
                    native_pv_valid=autarky_native_pv_valid,
                )
            autarky_grid_charge_w, autarky_pv_charge_w = (
                aggregate_charge_sources(
                    total_charge_w=float(house_load_battery_charge_w),
                    measured_charge_w=float(house_load_battery_charge_w),
                    pricing=autarky_charge_pricing,
                    grid_import_w=float(grid_import),
                    grid_export_w=float(grid_export),
                )
            )
            (
                autarky_direct_pv_to_home_w,
                autarky_battery_to_home_w,
            ) = household_source_power(
                house_load_w=float(house_load),
                pv_w=float(pv_w),
                grid_import_w=float(grid_import),
                grid_export_w=float(grid_export),
                battery_charge_w=float(house_load_battery_charge_w),
                battery_discharge_w=float(house_load_battery_discharge_w),
                grid_charge_w=autarky_grid_charge_w,
                pv_charge_w=autarky_pv_charge_w,
            )
            # Native PV can be absent from the configured HA PV sensor.
            # Credit only measured AC delivery after excluding battery flows.
            # The maximum avoids counting the same PV twice when the HA
            # sensor already includes the native devices.
            native_readings = []
            for state in all_native_states:
                battery_sample = _native_battery_power_sample(
                    state.charge_power_w, state.discharge_power_w
                )
                pv_reading = state.pv_power_w
                ac_reading = state.ac_output_power_w
                if (
                    battery_sample is None
                    or not pv_reading.valid
                    or not ac_reading.valid
                    or pv_reading.value is None
                    or ac_reading.value is None
                ):
                    native_readings = []
                    break
                native_readings.append(
                    (pv_reading.value, *battery_sample, ac_reading.value)
                )
            native_direct = (
                native_direct_pv_power(native_readings) if native_readings else None
            )
            autarky_house_load_w = float(house_load)
            if native_direct is not None:
                # The configured PV sensor can omit native DC production.
                # Use the larger complete reading to avoid counting the
                # same devices twice when both sources include them.
                autarky_pv_w = max(
                    float(pv_w), sum(float(reading[0]) for reading in native_readings)
                )
                autarky_house_load_w = max(
                    0.0,
                    float(grid_import) + autarky_pv_w
                    + float(house_load_battery_discharge_w)
                    - float(grid_export) - float(house_load_battery_charge_w),
                )
                (
                    autarky_direct_pv_to_home_w,
                    autarky_battery_to_home_w,
                ) = household_source_power(
                    house_load_w=autarky_house_load_w,
                    pv_w=autarky_pv_w,
                    grid_import_w=float(grid_import),
                    grid_export_w=float(grid_export),
                    battery_charge_w=float(house_load_battery_charge_w),
                    battery_discharge_w=float(house_load_battery_discharge_w),
                    grid_charge_w=autarky_grid_charge_w,
                    pv_charge_w=autarky_pv_charge_w,
                )
                native_home = max(
                    0.0, native_direct - max(0.0, float(grid_export))
                )
                autarky_direct_pv_to_home_w = min(
                    autarky_house_load_w,
                    max(autarky_direct_pv_to_home_w, native_home),
                )
                autarky_battery_to_home_w = min(
                    autarky_battery_to_home_w,
                    max(0.0, autarky_house_load_w - autarky_direct_pv_to_home_w),
                )
            autarky_runtime_values = self._autarky_accumulator.add_sample(
                sampled_at=now,
                valid=bool(
                    grid_sensor_valid
                    and (pv_sensor_valid or native_direct is not None)
                    and (
                        battery_ac_power_sensor_valid
                        or house_load_battery_power_source == "native_multi_system"
                    )
                ),
                house_load_w=autarky_house_load_w,
                direct_pv_to_home_w=autarky_direct_pv_to_home_w,
                battery_to_home_w=autarky_battery_to_home_w,
                grid_charge_w=autarky_grid_charge_w,
            )
            self._persist["autarky_state"] = self._autarky_accumulator.to_state()
            native_ac_output = (
                native_state.ac_output_power_w
                if native_state is not None
                else None
            )
            native_pv_home_sample_valid = bool(
                native_pv_sensor_valid
                and native_ac_output is not None
                and native_ac_output.valid
                and native_power_sample is not None
                and battery_power_source == "native_zendure"
            )
            native_pv_to_home_w = (
                direct_native_pv_to_home_power(
                    native_pv_w=float(native_pv_w),
                    native_pv_to_battery_w=float(
                        measured_charge_pricing.pv_part_w
                        if measured_charge_pricing is not None
                        and measured_charge_pricing.active
                        else 0.0
                    ),
                    ac_output_w=float(native_ac_output.value),
                    battery_discharge_w=float(battery_discharge_w),
                )
                if native_pv_home_sample_valid
                else 0.0
            )
            if native_pv_home_sample_valid:
                self._persist["native_pv_home_accounting_supported"] = True
            economics_energy_result = self._energy_accumulator.add_sample(
                sampled_at=now,
                power=EconomicPowerFlows(
                    grid_to_battery_w=float(
                        measured_charge_pricing.grid_part_w
                        if measured_charge_pricing is not None
                        and measured_charge_pricing.active
                        else 0.0
                    ),
                    pv_to_battery_w=float(
                        measured_charge_pricing.pv_part_w
                        if measured_charge_pricing is not None
                        and measured_charge_pricing.active
                        else 0.0
                    ),
                    grid_export_w=float(grid_export),
                    battery_to_home_w=battery_to_home_w,
                    battery_to_grid_w=battery_to_grid_w,
                    native_pv_to_home_w=native_pv_to_home_w,
                ),
            )
            economics_energy_snapshot = self._energy_accumulator.snapshot()
            self._persist[
                "economics_energy_state"
            ] = self._energy_accumulator.to_state()
            economics_day = economics_energy_snapshot.day.isoformat()
            if self._persist.get("economics_money_day") != economics_day:
                self._economics_engine.reset_daily()
            economics_year = economics_energy_snapshot.year
            if self._persist.get("economics_money_year") != economics_year:
                self._economics_engine.reset_year_to_date()
            priceable_total = priceable_energy_flows(
                economics_energy_result.energy,
                import_price=import_market_price,
                export_price=export_market_price,
            )
            priceable_daily = priceable_energy_flows(
                economics_energy_result.daily_energy,
                import_price=import_market_price,
                export_price=export_market_price,
            )
            priceable_year_to_date = priceable_energy_flows(
                economics_energy_result.year_to_date_energy,
                import_price=import_market_price,
                export_price=export_market_price,
            )
            self._economics_engine.record_grid_flows(
                flows=priceable_total.flows,
                daily_flows=priceable_daily.flows,
                year_to_date_flows=priceable_year_to_date.flows,
                import_price=import_market_price,
                export_price=export_market_price,
            )
            self._economics_engine.record_battery_value_flows(
                flows=priceable_total.flows,
                daily_flows=priceable_daily.flows,
                year_to_date_flows=priceable_year_to_date.flows,
                import_price=import_market_price,
                export_price=export_market_price,
            )
            economics_daily_snapshot = self._economics_engine.daily_snapshot()
            economics_year_to_date_snapshot = (
                self._economics_engine.year_to_date_snapshot()
            )
            economics_total_snapshot = self._economics_engine.total_snapshot()
            self._persist["economics_money_day"] = economics_day
            self._persist["economics_money_year"] = economics_year
            self._persist[
                "economics_money_state"
            ] = self._economics_engine.to_state()
            economics_runtime_values = {
                **{
                    f"economics_daily_{key}": value
                    for key, value in economics_daily_snapshot.as_dict().items()
                    if key != "currency"
                },
                **{
                    f"economics_year_to_date_{key}": value
                    for key, value in economics_year_to_date_snapshot.as_dict().items()
                    if key != "currency"
                },
                **{
                    f"economics_total_{key}": value
                    for key, value in economics_total_snapshot.as_dict().items()
                    if key != "currency"
                },
                **{
                    f"economics_daily_{key}": value
                    for key, value in economics_energy_snapshot.daily.as_dict().items()
                },
                **{
                    f"economics_year_to_date_{key}": value
                    for key, value in economics_energy_snapshot.year_to_date.as_dict().items()
                },
                **{
                    f"economics_total_{key}": value
                    for key, value in economics_energy_snapshot.total.as_dict().items()
                },
                "economics_average_grid_charge_price": (
                    economics_total_snapshot.average_grid_charge_price
                ),
                "economics_average_pv_opportunity_value": (
                    economics_total_snapshot.average_pv_opportunity_value
                ),
                "economics_average_battery_charge_price": (
                    economics_total_snapshot.average_battery_charge_price
                ),
                "economics_average_export_price": (
                    economics_total_snapshot.average_export_price
                ),
                "economics_average_battery_discharge_value": (
                    economics_total_snapshot.average_battery_discharge_value
                ),
                "economics_average_native_pv_to_home_return": (
                    economics_total_snapshot.average_native_pv_to_home_return
                ),
                "economics_total_economic_efficiency_pct": (
                    self._economics_engine.total_economic_efficiency_pct()
                ),
                "economics_year_to_date_economic_efficiency_pct": (
                    self._economics_engine.year_to_date_economic_efficiency_pct()
                ),
                **autarky_runtime_values,
            }
            if not bool(
                self._persist.get("native_pv_home_accounting_supported", False)
            ):
                for key in (
                    "economics_daily_native_pv_to_home_kwh",
                    "economics_total_native_pv_to_home_kwh",
                    "economics_year_to_date_native_pv_to_home_kwh",
                    "economics_daily_native_pv_self_consumption_value",
                    "economics_total_native_pv_self_consumption_value",
                    "economics_year_to_date_native_pv_self_consumption_value",
                    "economics_average_native_pv_to_home_return",
                ):
                    economics_runtime_values[key] = None

            sample_duration_seconds = float(UPDATE_INTERVAL)
            try:
                previous_update = dt_util.parse_datetime(
                    str(self._persist.get("last_ts") or "")
                )
                if previous_update is not None:
                    sample_duration_seconds = max(
                        1.0,
                        (now - dt_util.as_utc(previous_update)).total_seconds(),
                    )
            except Exception:
                sample_duration_seconds = float(UPDATE_INTERVAL)

            pending_charge_evidence = recent_charge_evidence(
                self._persist.get("pending_charge_price_evidence"),
                now=now,
            )

            if current_charge_pricing.active:
                pending_charge_evidence = add_charge_evidence(
                    pending_charge_evidence,
                    pricing=current_charge_pricing,
                    duration_seconds=sample_duration_seconds,
                    now=now,
                )

            if delta_kwh > 0:
                is_below_soc_min_cycle = bool(
                    self._persist.get("trade_cycle_below_soc_min", False)
                )
                delta_charge_pricing = pricing_from_charge_evidence(
                    pending_charge_evidence,
                    now=now,
                )
                if delta_charge_pricing is None:
                    delta_charge_pricing = current_charge_pricing

                if delta_charge_pricing.active:
                    is_grid_charge = bool(
                        delta_charge_pricing.is_grid_charge
                    )
                    charge_price_applied = float(
                        delta_charge_pricing.price_per_kwh
                    )
                    charge_source = str(delta_charge_pricing.source)
                    charge_grid_part_w = float(
                        delta_charge_pricing.grid_part_w
                    )
                    charge_pv_part_w = float(
                        delta_charge_pricing.pv_part_w
                    )

                    if not is_below_soc_min_cycle:
                        charged_kwh = float(
                            self._persist.get("trade_charged_kwh", 0.0)
                            or 0.0
                        )
                        avg_price = self._persist.get(
                            "trade_avg_charge_price"
                        )
                        applied_price = float(
                            delta_charge_pricing.price_per_kwh
                        )
                        new_total_kwh = charged_kwh + float(delta_kwh)

                        if new_total_kwh > 0:
                            if avg_price is None:
                                new_avg = applied_price
                            else:
                                new_avg = (
                                    float(avg_price) * charged_kwh
                                    + applied_price * float(delta_kwh)
                                ) / new_total_kwh
                        else:
                            new_avg = 0.0

                        self._persist["trade_charged_kwh"] = new_total_kwh
                        self._persist["trade_avg_charge_price"] = new_avg

                # The pending samples describe the energy represented by this
                # SoC increase. Begin a fresh evidence window afterwards.
                pending_charge_evidence = None

            elif delta_kwh < 0:
                # Never carry charge evidence across a discharge interval.
                pending_charge_evidence = None

            elif current_charge_pricing.active:
                # Show the opportunity/grid price immediately, while the
                # economic energy ledger still waits for a real SoC increase.
                is_grid_charge = bool(current_charge_pricing.is_grid_charge)
                charge_price_applied = float(
                    current_charge_pricing.price_per_kwh
                )
                charge_source = str(current_charge_pricing.source)
                charge_grid_part_w = float(current_charge_pricing.grid_part_w)
                charge_pv_part_w = float(current_charge_pricing.pv_part_w)

            self._persist[
                "pending_charge_price_evidence"
            ] = pending_charge_evidence
                    
            # V4.3.0-dev5.2.1:
            # Bootstrap the economic charge-price basis during a confirmed
            # strategic grid charge even when the SoC sensor has not yet
            # produced a positive delta_kwh.
            #
            # The real energy ledger is still updated only by delta_kwh > 0.
            # This fallback only prevents the average charge price from staying
            # at a zero price throughout a real AC charge because of coarse or
            # delayed SoC updates.
            current_trade_avg_price = _to_float(
                self._persist.get("trade_avg_charge_price"),
                None,
            )
            current_trade_charged_kwh = max(
                0.0,
                float(
                    self._persist.get(
                        "trade_charged_kwh",
                        0.0,
                    )
                    or 0.0
                ),
            )

            confirmed_grid_charge_reasons = (
                CHARGE_COMMIT_PLANNING_REASONS
                | CHARGE_COMMIT_LEARNED_REASONS
                | CHARGE_COMMIT_PRICE_REASONS
                | CHARGE_COMMIT_RESERVE_REASONS
            )

            bootstrap_pricing_reason = self._charge_pricing_reason(
                decision.reason
            )

            confirmed_strategic_grid_charge = bool(
                str(decision.ac_mode) == "input"
                and float(decision.charge_w or 0.0) > 0.0
                and str(bootstrap_pricing_reason)
                in confirmed_grid_charge_reasons
                and float(grid_import or 0.0) > 60.0
                and charge_price_applied is not None
            )

            if (
                confirmed_strategic_grid_charge
                and current_trade_charged_kwh <= 0.0
                and (
                    current_trade_avg_price is None
                    or current_trade_avg_price <= 0.0001
                )
            ):
                self._persist["trade_avg_charge_price"] = float(
                    charge_price_applied
                )

                charge_price_bootstrap_active = True                

            if (
                delta_kwh < 0
                and price_now is not None
                and decision.ac_mode == "output"
                and float(decision.discharge_w or 0.0) > 0.0
                and decision.reason
                not in {
                    "pv_house_load_passthrough",
                    "offgrid_load_support",
                }
            ):
                sold_kwh = abs(float(delta_kwh))
                avg_price = self._persist.get("trade_avg_charge_price")

                tracked_kwh = max(
                    0.0,
                    float(self._persist.get("trade_charged_kwh", 0.0) or 0.0),
                )

                # V4.2.5:
                # trade_charged_kwh is only the internally priced charge ledger,
                # not the physical battery energy. It can be depleted while the
                # battery still contains energy, e.g. after restarts, updates,
                # SoC jumps or incomplete historic charge tracking.
                #
                # Therefore only book profit for the part of the discharge that
                # is still covered by priced charge energy, but do not reset the
                # average charge price here.
                accounted_sold_kwh = min(float(sold_kwh), float(tracked_kwh))

                if avg_price is not None and accounted_sold_kwh > 0:
                    profit = (
                        float(price_now) - float(avg_price)
                    ) * float(accounted_sold_kwh)

                    self._persist["profit"] = (
                        float(self._persist.get("profit", 0.0))
                        + float(profit)
                    )

                remaining_kwh = max(
                    0.0,
                    float(tracked_kwh) - float(accounted_sold_kwh),
                )

                self._persist["trade_charged_kwh"] = remaining_kwh

                # Important:
                # Do not set trade_avg_charge_price to 0 here.
                # The real reset is handled above when SoC reaches SoC-Min.

            adaptive_peak_active = decision.reason == "adaptive_peak_discharge"
            
            # V4.3.1-dev9:
            # Calculate the PV/grid split for an active strategic AC charge binding.
            # The binding target is the TOTAL battery charge target. Usable PV
            # therefore reduces only the AC/grid share instead of being added on
            # top of the full binding target.
            charge_source_allocation = self._charge_source_allocator.allocate(
                charge_commit_active=bool(
                    self._persist.get("charge_commit_active", False)
                ),
                allow_pv_blend=bool(
                    self._persist.get("charge_commit_allow_pv_blend", True)
                ),
                total_target_w=float(
                    self._persist.get(
                        "charge_commit_requested_power_w",
                        decision.charge_w or 0.0,
                    )
                    or 0.0
                ),
                pv_w=float(pv_w or 0.0),
                house_load_w=float(house_load or 0.0),
                max_grid_input_w=float(aggregate_ac_input_limit_w),
                max_total_charge_w=float(aggregate_total_charge_limit_w),
                native_pv_w=float(native_pv_w),
                native_pv_valid=bool(
                    native_pv_configured and native_pv_sensor_valid
                ),
            )

            if (
                charge_source_allocation.active
                and bool(
                    self._persist.get(
                        "charge_commit_allow_pv_blend",
                        True,
                    )
                )
                and str(decision.action or "") == "charge"
                and str(decision.ac_mode or "") == "input"
                and (
                    str(decision.reason or "") == "charge_commit_active"
                    or str(decision.reason or "")
                    in CHARGE_COMMIT_SOURCE_REASONS
                )
            ):
                # Keep the binding active even when PV covers the complete
                # target. The SF AC input expects TOTAL charging power; using
                # only grid_requested_w here would turn a PV-covered target
                # into INPUT 0 W and export the available surplus.
                decision.charge_w = max(
                    0.0,
                    float(
                        charge_source_allocation.device_input_w
                        or 0.0
                    ),
                )
                
            # Store final effective previous power only after all protection and limit
            # blockers have modified the decision. Otherwise a blocked discharge can leave
            # a stale prev_discharge_w > 0 and suppress PV charging in the next cycle.
            if decision.reason == "pv_house_load_passthrough":
                self._persist["prev_discharge_w"] = 0.0
            else:
                self._persist["prev_discharge_w"] = float(decision.discharge_w or 0.0)

            if decision.ac_mode == "input" and float(decision.charge_w or 0.0) > 0.0:
                self._persist["prev_charge_w"] = float(decision.charge_w)
            else:
                self._persist["prev_charge_w"] = 0.0

            if group_max_input_w is None:
                self._remember_learned_charge_power_sample(
                    now,
                    decision=decision,
                    battery_charge_w=float(battery_charge_w),
                    max_charge_w=float(max_charge),
                )
            
            strategy_intent = decision_to_strategy_intent(
                decision,
                pv_handover_policy=pv_handover_policy,
                load_coverage_priority=load_coverage_priority,
            )

            # Smooth Autarky output within the configured band above the actual
            # SoC minimum. Keep this taper separate from the resume hysteresis:
            # anchoring it at the resume threshold creates a zero-output region
            # while discharge is already allowed above the configured minimum.
            soc_min_discharge_taper_range_pct = max(
                0.0,
                float(
                    profile.get("SOC_MIN_DISCHARGE_TAPER_RANGE_PCT", 0.0)
                    or 0.0
                ),
            )
            soc_min_discharge_taper_start_pct = float(soc_min)
            soc_min_discharge_taper_end_pct = (
                soc_min_discharge_taper_start_pct
                + soc_min_discharge_taper_range_pct
            )
            soc_min_discharge_taper_fraction = 1.0
            if (
                ai_mode == AI_MODE_SUMMER
                and soc_min_discharge_taper_range_pct > 0.0
                and float(soc) < soc_min_discharge_taper_end_pct
            ):
                soc_min_discharge_taper_fraction = max(
                    0.0,
                    min(
                        1.0,
                        (
                            float(soc)
                            - soc_min_discharge_taper_start_pct
                        )
                        / soc_min_discharge_taper_range_pct,
                    ),
                )
            soc_min_discharge_taper_active = bool(
                ai_mode == AI_MODE_SUMMER
                and soc_min_discharge_taper_range_pct > 0.0
                and float(soc) < soc_min_discharge_taper_end_pct
            )
            soc_min_discharge_taper_max_output_w = (
                float(max_discharge)
                * soc_min_discharge_taper_fraction
            )
            strategy_intent.metadata.update(
                {
                    "soc_min_discharge_taper_active": (
                        soc_min_discharge_taper_active
                    ),
                    "soc_min_discharge_taper_start_soc_pct": (
                        soc_min_discharge_taper_start_pct
                    ),
                    "soc_min_discharge_taper_end_soc_pct": (
                        soc_min_discharge_taper_end_pct
                    ),
                    "soc_min_discharge_taper_max_output_w": (
                        soc_min_discharge_taper_max_output_w
                    ),
                }
            )

            regulation_max_input_w = (
                group_max_input_w
                if group_max_input_w is not None
                else float(max_ac_input)
            )
            requested_charge_w = _to_float(
                strategy_intent.requested_power_w,
                None,
            )
            if (
                group_max_input_w is not None
                and group_max_input_w > float(max_ac_input) + 0.5
                and str(strategy_intent.requested_mode).lower() == "input"
                and (
                    str(getattr(strategy_intent, "intent", "") or "")
                    != "planned_charge"
                )
                and requested_charge_w is not None
                and float(max_ac_input) > 0.0
                and abs(requested_charge_w - float(max_ac_input)) <= 1.0
            ):
                # Expand a saturated device-level request so the group allocator
                # can use the other members too. A planned charge request is
                # already the planner's aggregate target; expanding it here
                # would override the selected plan and can cause charge swings.
                strategy_intent.requested_power_w = group_max_input_w
                strategy_intent.metadata.update(
                    {
                        "group_input_target_expanded": True,
                        "group_max_input_w": round(group_max_input_w, 2),
                    }
                )
            selected_output_limit_w = (
                min(
                    (
                        strategy_group_max_output_w
                        if native_passthrough_grouped
                        and strategy_group_max_output_w is not None
                        else float(max_discharge)
                    ),
                    max(0.0, float(decision.discharge_w or 0.0)),
                )
                if native_pv_passthrough_selected
                else soc_min_discharge_taper_max_output_w
            )
            group_max_output_w = (
                None
                if native_pv_passthrough_selected
                else self._native_group_max_output_w(
                    native_runtime,
                    selected_max_output_w=selected_output_limit_w,
                    reserve_soc_pct=float(soc_min),
                    maximum_soc_pct=float(soc_max),
                )
            )
            regulation_max_output_w = (
                group_max_output_w
                if group_max_output_w is not None
                else selected_output_limit_w
            )
            if native_pv_passthrough_selected:
                # Passthrough output represents PV sent directly to the house,
                # not battery discharge. Keep the command at or below this
                # cycle's PV-limited request rather than applying SoC taper or
                # allowing the output smoother to draw from the battery.
                regulation_max_output_w = min(
                    regulation_max_output_w,
                    selected_output_limit_w,
                )
            # Optional per-phase export limit: a hard cap on the output
            # command in every operating mode. Measurements stay untouched.
            # Measured output is only comparable to the command for a single
            # device; a group ceiling covers several devices.
            phase_cap_ac_output = (
                native_state.ac_output_power_w
                if native_state is not None and group_max_output_w is None
                else None
            )
            phase_export_cap_w = self._phase_export_cap_w(
                measured_output_w=(
                    float(phase_cap_ac_output.value)
                    if phase_cap_ac_output is not None
                    and phase_cap_ac_output.valid
                    and phase_cap_ac_output.value is not None
                    else None
                ),
                requested_max_output_w=float(regulation_max_output_w),
                group_controlled=group_max_output_w is not None,
                feedback_observed_at=(
                    phase_cap_ac_output.observed_at
                    if phase_cap_ac_output is not None and phase_cap_ac_output.valid
                    else None
                ),
            )
            if phase_export_cap_w is not None:
                regulation_max_output_w = min(
                    float(regulation_max_output_w),
                    float(phase_export_cap_w),
                )
                if group_max_output_w is not None:
                    # The regulation controller uses the group ceiling
                    # instead of max_output_w, so cap it as well.
                    group_max_output_w = min(
                        float(group_max_output_w),
                        float(phase_export_cap_w),
                    )
            
            strategy_intent.metadata.update(
                {
                    "phase_export_cap_w": (
                        None
                        if phase_export_cap_w is None
                        else round(float(phase_export_cap_w), 1)
                    ),
                    # The technical layer must not keep a stale PV INPUT hold
                    # after the source-aware strategic latch has released.
                    "pv_charge_latched": bool(pv_charge_latched),
                    "pv_charge_stop_counter": int(pv_charge_stop_counter),
                    # V4.3.0-dev7:
                    # Keep the full strategic candidate selection internally
                    # visible even when a later safety, charge-binding or
                    # technical handover adjusts the selected DecisionResult.
                    "strategy_candidate_count": int(
                        strategy_selection.get(
                            "candidate_count",
                            0,
                        )
                    ),
                    "strategy_eligible_candidate_count": int(
                        strategy_selection.get(
                            "eligible_candidate_count",
                            0,
                        )
                    ),
                    "strategy_selected_rule": str(
                        strategy_selection.get(
                            "selected_rule",
                            "unknown",
                        )
                    ),
                    "strategy_selected_reason": str(
                        strategy_selection.get(
                            "selected_reason",
                            "idle",
                        )
                    ),
                    "strategy_selected_state": str(
                        strategy_selection.get(
                            "selected_state",
                            "idle_ready",
                        )
                    ),
                    "strategy_selected_priority": int(
                        strategy_selection.get(
                            "selected_priority",
                            0,
                        )
                    ),
                    "strategy_selection_override_reason": (
                        "none"
                        if str(
                            strategy_selection.get(
                                "selected_reason",
                                "idle",
                            )
                        )
                        == str(decision.reason or "idle")
                        else str(decision.reason or "idle")
                    ),
                    "strategy_candidates": list(
                        strategy_selection.get(
                            "candidates",
                            [],
                        )
                    ),
                    "pv_handover_policy": str(
                        strategy_intent.pv_handover_policy
                    ),
                    "load_coverage_priority": bool(
                        strategy_intent.load_coverage_priority
                    ),
                    "pv_houseload_passthrough_native_pv_source": bool(
                        native_pv_passthrough_selected
                    ),
                    "pv_houseload_passthrough_wakeup_active": bool(
                        pv_houseload_passthrough_wakeup_active
                    ),
                    "pv_houseload_passthrough_wakeup_device_id": (
                        native_passthrough_wakeup_device_id
                        if pv_houseload_passthrough_wakeup_active
                        else None
                    ),
                    "charge_source_allocation_active": bool(
                        charge_source_allocation.active
                    ),
                    "charge_total_target_w": float(
                        charge_source_allocation.total_target_w
                    ),
                    "charge_pv_available_w": float(
                        charge_source_allocation.pv_available_w
                    ),
                    "charge_pv_allocated_w": float(
                        charge_source_allocation.pv_allocated_w
                    ),
                    "charge_native_pv_available_w": float(
                        charge_source_allocation.native_pv_available_w
                    ),
                    "charge_native_pv_allocated_w": float(
                        charge_source_allocation.native_pv_allocated_w
                    ),
                    "charge_grid_requested_w": float(
                        charge_source_allocation.grid_requested_w
                    ),
                    "charge_device_input_w": float(
                        charge_source_allocation.device_input_w
                    ),
                    "charge_unfilled_w": float(
                        charge_source_allocation.unfilled_w
                    ),
                    "charge_pv_share_pct": float(
                        charge_source_allocation.pv_share_pct
                    ),
                    "charge_grid_share_pct": float(
                        charge_source_allocation.grid_share_pct
                    ),
                    "charge_source_allocation_reason": str(
                        charge_source_allocation.reason
                    ),
                    "automatic_strategy_active": bool(
                        automatic_strategy_context.active
                    ),
                    "automatic_weighting": str(
                        automatic_strategy_context.weighting
                    ),
                    "automatic_season_context": str(
                        automatic_strategy_context.season_context
                    ),
                    "automatic_pv_weight": float(
                        automatic_strategy_context.pv_weight
                    ),
                    "automatic_price_weight": float(
                        automatic_strategy_context.price_weight
                    ),
                    "automatic_reserve_weight": float(
                        automatic_strategy_context.reserve_weight
                    ),
                    "automatic_forecast_weight": float(
                        automatic_strategy_context.forecast_weight
                    ),
                    "automatic_strategy_reason": str(
                        automatic_strategy_context.reason
                    ),
                    "automatic_discharge_allowed": bool(
                        automatic_strategy_context.metadata.get(
                            "automatic_discharge_allowed",
                            False,
                        )
                    ),
                    "automatic_discharge_reason": str(
                        automatic_strategy_context.metadata.get(
                            "automatic_discharge_reason",
                            "not_evaluated",
                        )
                    ),
                    "automatic_peak_reserve_allowed": bool(
                        automatic_strategy_context.metadata.get(
                            "automatic_peak_reserve_allowed",
                            False,
                        )
                    ),
                    "automatic_peak_reserve_reason": str(
                        automatic_strategy_context.metadata.get(
                            "automatic_peak_reserve_reason",
                            "not_evaluated",
                        )
                    ),
                    "automatic_valley_charge_allowed": bool(
                        automatic_strategy_context.metadata.get(
                            "automatic_valley_charge_allowed",
                            False,
                        )
                    ),
                    "automatic_valley_charge_reason": str(
                        automatic_strategy_context.metadata.get(
                            "automatic_valley_charge_reason",
                            "not_evaluated",
                        )
                    ),
                    "automatic_planning_allowed": bool(
                        automatic_strategy_context.metadata.get(
                            "automatic_planning_allowed",
                            False,
                        )
                    ),
                    "automatic_planning_reason": str(
                        automatic_strategy_context.metadata.get(
                            "automatic_planning_reason",
                            "not_evaluated",
                        )
                    ),                    
                    "automatic_pv_weight_reason": str(
                        automatic_strategy_context.metadata.get(
                            "pv_weight_reason",
                            "unknown",
                        )
                    ),
                    "automatic_price_weight_reason": str(
                        automatic_strategy_context.metadata.get(
                            "price_weight_reason",
                            "unknown",
                        )
                    ),
                    "automatic_reserve_weight_reason": str(
                        automatic_strategy_context.metadata.get(
                            "reserve_weight_reason",
                            "unknown",
                        )
                    ),
                    "automatic_forecast_weight_reason": str(
                        automatic_strategy_context.metadata.get(
                            "forecast_weight_reason",
                            "unknown",
                        )
                    ),
                }
            )

            # V4.3.0-dev3.1:
            # Provide economic grid-target data to the technical PowerController.
            #
            # The PowerController does not decide whether charging or discharging
            # should start. It only uses these values to shift the small technical
            # target range toward slight export when that is economically preferable.
            feed_in_tariff_configured = bool(export_market_price.valid)

            battery_value_per_kwh = _to_float(
                self._persist.get("trade_avg_charge_price"),
                None,
            )

            # Compatibility fallback for older persisted installations.
            if battery_value_per_kwh is None:
                battery_value_per_kwh = _to_float(
                    self._persist.get("avg_charge_price"),
                    None,
                )

            strategy_intent.metadata.update(
                {
                    "feed_in_tariff_configured": bool(
                        feed_in_tariff_configured
                    ),
                    "feed_in_tariff_per_kwh": float(
                        feed_in_tariff or 0.0
                    ),
                    "battery_value_per_kwh": battery_value_per_kwh,
                }
            )

            strategy_meta = dict(strategy_intent.metadata or {})

            strategy_state = str(strategy_meta.get("strategy_state", "idle_ready"))
            visible_state = str(strategy_meta.get("visible_state", "ready"))
            strategic_reason = str(
                strategy_meta.get("strategic_reason", decision.reason or "idle")
            )
            technical_reason = str(strategy_meta.get("technical_reason", "none"))
            strategy_priority = int(strategy_meta.get("strategy_priority", strategy_intent.priority))
            source_reason = str(strategy_meta.get("source_reason", decision.reason or "idle"))
            source_action = str(strategy_meta.get("source_action", decision.action or "idle"))
            source_ac_mode = str(strategy_meta.get("source_ac_mode", decision.ac_mode or "output"))
            strategy_candidate_count = int(
                strategy_meta.get(
                    "strategy_candidate_count",
                    0,
                )
            )
            strategy_eligible_candidate_count = int(
                strategy_meta.get(
                    "strategy_eligible_candidate_count",
                    0,
                )
            )
            strategy_selected_rule = str(
                strategy_meta.get(
                    "strategy_selected_rule",
                    "unknown",
                )
            )
            strategy_selected_reason = str(
                strategy_meta.get(
                    "strategy_selected_reason",
                    "idle",
                )
            )
            strategy_selected_state = str(
                strategy_meta.get(
                    "strategy_selected_state",
                    "idle_ready",
                )
            )
            strategy_selected_priority = int(
                strategy_meta.get(
                    "strategy_selected_priority",
                    0,
                )
            )
            strategy_selection_override_reason = str(
                strategy_meta.get(
                    "strategy_selection_override_reason",
                    "none",
                )
            )
            strategy_candidates = list(
                strategy_meta.get(
                    "strategy_candidates",
                    [],
                )
            )
            
            charge_commit_active = bool(self._persist.get("charge_commit_active", False))
            charge_commit_type = str(self._persist.get("charge_commit_type", "none") or "none")
            charge_commit_reason = str(self._persist.get("charge_commit_reason", "") or "")
            charge_commit_source_reason = str(
                self._persist.get("charge_commit_source_reason", "") or ""
            )
            charge_commit_target_soc = self._persist.get("charge_commit_target_soc")
            charge_commit_started_at = self._persist.get("charge_commit_started_at")
            charge_commit_valid_until = self._persist.get("charge_commit_valid_until")
            charge_commit_abort_reason = str(
                self._persist.get("charge_commit_abort_reason", "none") or "none"
            )
            charge_commit_requested_power_w = float(
                self._persist.get("charge_commit_requested_power_w", 0.0) or 0.0
            )
            charge_commit_allow_pv_blend = bool(
                self._persist.get("charge_commit_allow_pv_blend", True)
            )

            # Hard discharge permission for the unified regulation chain.
            # The DecisionEngine decision is already sanitized above, but the
            # ModeArbiter may still have an active discharge/passthrough latch
            # from a previous cycle. This explicit flag prevents such technical
            # holds from producing a short output pulse at SoC minimum or during
            # cell-voltage discharge protection.
            low_soc_passthrough_allowed = bool(
                native_pv_passthrough_selected
                and profile.get("PV_HOUSELOAD_PASSTHROUGH_LOW_SOC", False)
                and (
                    discharge_blocked_by_soc_min
                    or float(soc) <= float(soc_min)
                )
            )
            discharge_allowed_for_regulation = bool(
                not cell_voltage_discharge_blocked
                and (
                    soc_limit != 2
                    or native_pv_passthrough_selected
                    or (
                        group_max_output_w is not None
                        and float(group_max_output_w) > 0.0
                    )
                )
                and (
                    not discharge_blocked_by_soc_min
                    or low_soc_passthrough_allowed
                    or (
                        group_max_output_w is not None
                        and float(group_max_output_w) > 0.0
                    )
                )
            )

            technical_decision_started = (
                self._clock.monotonic() if timing_enabled else None
            )
            mode_arbiter_result = self._mode_arbiter.evaluate(
                now=now,
                intent=strategy_intent,
                grid=grid_history_state,
                runtime=regulation_runtime,
                current_ac_mode=current_ac_mode,
                additional_battery_discharge_w=float(additional_battery_discharge_w or 0.0),
                discharge_allowed=bool(discharge_allowed_for_regulation),
                offgrid_power_w=float(offgrid_power_w),
                offgrid_mode=str(offgrid_mode),
                offgrid_load_active=bool(offgrid_load_active),
                offgrid_source_active=bool(offgrid_source_active),
            )
            
            regulation_power_result = self._regulation_power_controller.calculate(
                intent=strategy_intent,
                arbiter=mode_arbiter_result,
                grid=grid_history_state,
                previous_input_w=float(self._persist.get("last_set_input_w", 0.0) or 0.0),
                previous_output_w=float(self._persist.get("last_set_output_w", 0.0) or 0.0),
                max_input_w=float(max_ac_input),
                max_output_w=float(regulation_max_output_w),
                group_max_input_w=(
                    float(group_max_input_w)
                    if group_max_input_w is not None
                    else None
                ),
                group_max_output_w=(
                    float(group_max_output_w)
                    if group_max_output_w is not None
                    else None
                ),
            )

            # A fresh meter reading can still precede the device's response
            # to the last phase reduction. Hold only ordinary export corrections
            # while the phase cap, strategy and safety ceilings remain active.
            phase_status = getattr(self, "_last_phase_export_status", {}) or {}
            feedback_hold = getattr(self, "_phase_export_feedback_guard", None)
            if feedback_hold is None:
                feedback_hold = self._phase_export_feedback_guard = PhaseExportFeedbackHold()
            phase_key = (
                str(phase_status["entity_id"])
                if grid_sensor_valid and group_max_output_w is None
                and not pv_houseload_passthrough_wakeup_active
                and phase_status.get("state") == "limiting"
                and phase_status.get("entity_id")
                and mode_arbiter_result.allowed
                and mode_arbiter_result.resolved_mode == "output"
                else None
            )
            hold_w = feedback_hold.hold(
                phase_key=phase_key,
                now_s=self._clock.monotonic(),
                measured_w=(
                    phase_cap_ac_output.value
                    if phase_cap_ac_output is not None and phase_cap_ac_output.valid
                    else None
                ),
                observed_at=(
                    phase_cap_ac_output.observed_at
                    if phase_cap_ac_output is not None and phase_cap_ac_output.valid
                    else None
                ),
                cap_w=phase_status.get("cap_w"),
                previous_w=self._persist.get("last_set_output_w", 0.0),
                proposed_w=regulation_power_result.final_power_w,
                maximum_w=regulation_max_output_w,
                requested_w=strategy_intent.requested_power_w,
                reason=regulation_power_result.reason,
            )
            if hold_w is not None:
                regulation_power_result = replace(
                    regulation_power_result,
                    raw_target_w=round(hold_w, 2),
                    limited_target_w=round(hold_w, 2),
                    final_power_w=round(hold_w, 2),
                    applied_step_w=round(
                        hold_w - float(self._persist.get("last_set_output_w", 0.0) or 0.0), 2
                    ),
                    reason="phase_export_hold_device_feedback",
                    metadata={
                        **regulation_power_result.metadata,
                        "phase_export_feedback_hold": True,
                        "unheld_power_w": regulation_power_result.final_power_w,
                    },
                )

            native_power_observed_at = None
            if (
                battery_power_source == "native_zendure"
                and native_charge is not None
                and native_charge.valid
                and native_discharge is not None
                and native_discharge.valid
                and native_charge.observed_at is not None
                and native_discharge.observed_at is not None
            ):
                native_power_observed_at = min(
                    native_charge.observed_at,
                    native_discharge.observed_at,
                )

            feedforward_max_input_w = float(regulation_max_input_w)
            if strategy_intent.intent == "pv_charge":
                target_import_w = float(
                    regulation_power_result.metadata.get(
                        "target_import_w",
                        0.0,
                    )
                )
                current_grid_w = float(grid_history_state.grid_now_w or 0.0)
                previous_input_w = float(
                    self._persist.get("last_set_input_w", 0.0) or 0.0
                )
                current_grid_safe_cap_w = max(
                    0.0,
                    previous_input_w + target_import_w - current_grid_w,
                )
                feedforward_max_input_w = min(
                    feedforward_max_input_w,
                    current_grid_safe_cap_w,
                )

            feedforward_max_output_w = float(regulation_max_output_w)
            requested_discharge_w = float(
                strategy_intent.requested_power_w or 0.0
            )
            if requested_discharge_w > 0.0:
                feedforward_max_output_w = min(
                    feedforward_max_output_w,
                    requested_discharge_w + 80.0,
                )

            feedforward_shadow = evaluate_feedforward_shadow(
                intent=strategy_intent.intent,
                error_w=regulation_power_result.metadata.get("error_w"),
                measured_battery_power_w=(
                    battery_power
                    if battery_power_source == "native_zendure"
                    else None
                ),
                observed_at=native_power_observed_at,
                now=now,
                max_input_w=feedforward_max_input_w,
                max_output_w=feedforward_max_output_w,
            )
            regulation_power_result.metadata.update(
                {
                    f"feedforward_shadow_{key}": value
                    for key, value in feedforward_shadow.diagnostics().items()
                }
            )
            
            regulation_device_command = self._device_command_builder.build(
                intent=strategy_intent,
                arbiter=mode_arbiter_result,
                power=regulation_power_result,
                current_ac_mode=current_ac_mode,
                last_input_limit_w=float(self._persist.get("last_set_input_w", 0.0) or 0.0),
                last_output_limit_w=float(self._persist.get("last_set_output_w", 0.0) or 0.0),
                current_input_limit_w=_to_float(
                    self._state(self.entities.input_limit),
                    None,
                ),
                current_output_limit_w=_to_float(
                    self._state(self.entities.output_limit),
                    None,
                ),
                max_input_w=float(regulation_max_input_w),
                max_output_w=float(regulation_max_output_w),
            )
            if technical_decision_started is not None:
                technical_decision_seconds = max(
                    0.0,
                    self._clock.monotonic() - technical_decision_started,
                )

            technical_reason = (
                str(strategic_reason)
                if strategy_state == "idle_safe"
                else str(
                    regulation_device_command.reason
                    or mode_arbiter_result.reason
                    or regulation_power_result.reason
                    or "none"
                )
            )
            strategy_intent.metadata["technical_reason"] = technical_reason

            ac_mode = (
                ZENDURE_MODE_INPUT
                if regulation_device_command.ac_mode == "input"
                else ZENDURE_MODE_OUTPUT
            )
            in_w = (
                float(regulation_device_command.input_limit_w)
                if ac_mode == ZENDURE_MODE_INPUT
                else 0.0
            )
            out_w = (
                float(regulation_device_command.output_limit_w)
                if ac_mode == ZENDURE_MODE_OUTPUT
                else 0.0
            )

            native_runtime = getattr(self, "native_zendure", None)
            effectiveness_battery_charge_w = float(battery_charge_w)
            effectiveness_battery_discharge_w = float(battery_discharge_w)
            effectiveness_battery_sensor_valid = bool(
                battery_ac_power_sensor_valid
            )
            if native_runtime is not None:
                group_power_active, group_power_totals = (
                    self._native_group_effectiveness_power(native_runtime)
                )
                if group_power_active:
                    if group_power_totals is None:
                        # Do not retry a group command using only one member's
                        # telemetry when the complete group measurement is
                        # unavailable.
                        effectiveness_battery_sensor_valid = False
                    else:
                        (
                            effectiveness_battery_charge_w,
                            effectiveness_battery_discharge_w,
                        ) = group_power_totals
                        effectiveness_battery_sensor_valid = True

            surplus_battery_discharge_w = max(
                max(0.0, float(effectiveness_battery_discharge_w or 0.0)),
                max(0.0, float(battery_discharge_w or 0.0)),
            ) + max(0.0, float(additional_battery_discharge_w or 0.0))
            self._surplus_last_control = await self._async_control_surplus_loads(
                soc=_to_float(soc, None),
                soc_max=float(soc_max),
                grid_import_w=float(grid_import or 0.0),
                grid_export_w=float(grid_export or 0.0),
                battery_discharge_w=surplus_battery_discharge_w,
                requested_discharge_w=float(out_w),
                additional_battery_discharge_w=float(
                    additional_battery_discharge_w or 0.0
                ),
                telemetry_fresh=bool(
                    grid_sensor_valid
                    and effectiveness_battery_sensor_valid
                    and additional_battery_discharge_sensor_valid
                ),
            )
            surplus_discharge_blocked = bool(
                self._surplus_last_control.get("battery_discharge_blocked")
            )
            if surplus_discharge_blocked:
                regulation_device_command.output_limit_w = 0.0
                regulation_device_command.should_write_output = True
                regulation_device_command.skipped = False
                regulation_device_command.skip_reason = "surplus_load_interlock"
                regulation_device_command.reason = "surplus_load_interlock"
                out_w = 0.0
                strategy_intent.metadata["technical_reason"] = (
                    "surplus_load_interlock"
                )

            command_effectiveness_result = evaluate_command_effectiveness(
                now=dt_util.as_utc(now),
                requested_mode=str(ac_mode),
                input_target_w=float(in_w),
                output_target_w=float(out_w),
                battery_charge_w=effectiveness_battery_charge_w,
                battery_discharge_w=effectiveness_battery_discharge_w,
                battery_sensor_valid=effectiveness_battery_sensor_valid,
                grid_import_w=float(grid_import or 0.0),
                current_ac_mode=current_ac_mode,
                # The command builder flags refer to a write that will happen
                # later in this update. This effectiveness check runs before
                # execution, so treating that future write as pending resets
                # the mismatch counter on every cycle (notably for ZenSDK,
                # where no HA Number entity mirrors the output limit).
                active_command_write_pending=False,
                previous=self._get_command_effectiveness_state(),
                config=self._command_effectiveness_config,
                check_input_underperformance=bool(
                    in_w <= float(max_ac_input) + 0.5
                ),
            )
            if not surplus_discharge_blocked:
                self._store_command_effectiveness_result(
                    command_effectiveness_result
                )
            if (
                native_runtime is not None
                and native_runtime.control_enabled
                and not surplus_discharge_blocked
                and hasattr(native_runtime, "observe_command_effectiveness")
            ):
                native_runtime.observe_command_effectiveness(
                    direction=str(command_effectiveness_result.state.direction),
                    status=str(command_effectiveness_result.status),
                    observed_at=dt_util.as_utc(now),
                )

            effectiveness_retry_direction = (
                command_effectiveness_result.retry_direction
            )

            if effectiveness_retry_direction == "input":
                regulation_device_command.should_write_input = True
                regulation_device_command.skipped = False
                regulation_device_command.skip_reason = "none"
            elif effectiveness_retry_direction == "output":
                regulation_device_command.should_write_output = True
                regulation_device_command.skipped = False
                regulation_device_command.skip_reason = "none"

            # The consumer interlock takes precedence over an effectiveness
            # retry: never restore an output target while an owned load remains
            # on or its off-state could not be confirmed.
            if surplus_discharge_blocked:
                effectiveness_retry_direction = None
                regulation_device_command.output_limit_w = 0.0
                regulation_device_command.should_write_output = True
                regulation_device_command.skipped = False
                regulation_device_command.skip_reason = "surplus_load_interlock"
                regulation_device_command.reason = "surplus_load_interlock"

            regulation_device_command.metadata[
                "effectiveness_retry_direction"
            ] = effectiveness_retry_direction
                
            self._update_regulation_runtime_state(
                now=now,
                requested_mode=str(mode_arbiter_result.requested_mode),
                resolved_mode=str(mode_arbiter_result.resolved_mode),
                active_state=str(mode_arbiter_result.active_regulation_state),
                command_skipped=bool(regulation_device_command.skipped),
                command_skip_reason=str(regulation_device_command.skip_reason),
                current_ac_mode=current_ac_mode,
                command_ac_mode=str(ac_mode),
                profile=profile,
                grid=grid_history_state,
            )

            is_passthrough = decision.reason in {
                "pv_house_load_passthrough",
                "offgrid_load_support",
            }
            
            manual_standby_no_command = bool(
                ai_mode == AI_MODE_MANUAL
                and str(manual_action) == MANUAL_STANDBY
                and not self._persist.get("cold_wakeup_active_since")
            )
            command_execution_started = None

            if manual_standby_no_command:
                # Stop BSFAI's active side exactly once when manual standby is
                # entered. Later standby cycles stay passive, so external
                # controls are not overwritten. The persisted latch also makes
                # an update/restart in an already active standby safe.
                if not bool(self._persist.get("manual_standby_stop_applied")):
                    standby_direction = active_power_direction(
                        current_ac_mode=current_ac_mode,
                        last_ac_mode=self._persist.get("last_set_mode"),
                        current_input_limit_w=_to_float(
                            self._state(self.entities.input_limit), 0.0
                        ),
                        current_output_limit_w=_to_float(
                            self._state(self.entities.output_limit), 0.0
                        ),
                        last_input_limit_w=_to_float(
                            self._persist.get("last_set_input_w"), 0.0
                        ),
                        last_output_limit_w=_to_float(
                            self._persist.get("last_set_output_w"), 0.0
                        ),
                        measured_charge_w=battery_charge_w,
                        measured_discharge_w=battery_discharge_w,
                    )

                    standby_command = DeviceCommand(
                        ac_mode=ZENDURE_MODE_OUTPUT,
                        input_limit_w=0.0,
                        output_limit_w=0.0,
                        reason="manual_standby",
                        should_write_mode=standby_direction == "input",
                        should_write_input=standby_direction == "input",
                        should_write_output=standby_direction == "output",
                        skipped=standby_direction is None,
                        skip_reason=(
                            "none"
                            if standby_direction is not None
                            else "unchanged"
                        ),
                        metadata={"command_path": "manual_standby"},
                    )
                    command_execution_started = (
                        self._clock.monotonic() if timing_enabled else None
                    )
                    command_started_at = self._clock.utc_now() if timing_enabled else None
                    await self._execute_device_command(
                        standby_command,
                        force_power=True,
                        # Preserve the established INPUT-stop then OUTPUT-mode
                        # sequence used when entering passive manual standby.
                        power_before_mode=standby_direction == "input",
                    )
                    if command_execution_started is not None:
                        command_completed_at = self._clock.utc_now()
                        command_execution_seconds = max(
                            0.0,
                            self._clock.monotonic() - command_execution_started,
                        )

                    self._persist["last_set_input_w"] = 0
                    self._persist["last_set_output_w"] = 0
                    self._persist["last_set_mode"] = ZENDURE_MODE_OUTPUT
                    self._persist["manual_standby_stop_applied"] = True

                    self._persist["regulation_skipped_write_reason"] = (
                        f"manual_standby_stopped_active_{standby_direction}"
                        if standby_direction
                        else "manual_standby_no_active_power"
                    )
                else:
                    self._persist["regulation_skipped_write_reason"] = (
                        "manual_standby_no_command"
                    )

            else:
                self._persist["manual_standby_stop_applied"] = False
                cold_wakeup_stop = False
                active_since_raw = self._persist.get("cold_wakeup_active_since")
                active_50w = bool(self._persist.get("cold_wakeup_50w_active"))
                if active_since_raw and native_state is None:
                    cold_wakeup_stop = True
                if active_since_raw and native_state is not None:
                    try:
                        active_seconds = (
                            now - datetime.fromisoformat(active_since_raw)
                        ).total_seconds()
                    except (TypeError, ValueError):
                        active_seconds = 180.0
                    protected = native_state.protection_active
                    ac_input = native_state.ac_input_power_w
                    heating = native_state.heating_active
                    pv_input = native_state.pv_power_w
                    if protected.valid and not protected.value:
                        self._persist["cold_wakeup_active_since"] = None
                        self._persist["cold_wakeup_50w_active"] = False
                    else:
                        cold_wakeup_stop = cold_wakeup_stop or bool(
                            (
                                ai_mode == AI_MODE_MANUAL
                                and str(manual_action) == MANUAL_STANDBY
                            )
                            or not self.entry.options.get(
                                SETTING_COLD_PROTECTION_WAKEUP_ENABLED, False
                            )
                            or (
                                active_50w
                                and cold_wakeup_50w_should_stop(
                                    ac_input=ac_input,
                                    pv_input=pv_input,
                                    now=now,
                                    active_seconds=active_seconds,
                                    enabled=bool(self.entry.options.get(
                                        SETTING_COLD_PROTECTION_WAKEUP_50W, False
                                    )),
                                    heating_active=heating,
                                    protection_active=protected,
                                )
                            )
                            or (ac_input.valid and float(ac_input.value) > 150)
                            or (
                                active_seconds >= 180
                                and not (
                                    heating.valid and heating.value
                                    and ac_input.valid
                                    and pv_input.valid
                                    and float(pv_input.value) > 5
                                )
                            )
                        )
                cold_wakeup_requested = False
                if (
                    not cold_wakeup_stop
                    and not self._persist.get("cold_wakeup_active_since")
                    and native_runtime is not None
                    and bool(getattr(native_runtime, "control_enabled", False))
                    and bool(self.entry.options.get(
                        SETTING_COLD_PROTECTION_WAKEUP_ENABLED, False
                    ))
                    and native_state is not None
                    and cold_wakeup_evidence(native_state, now=now)
                ):
                    last_attempt_raw = self._persist.get("cold_wakeup_last_attempt")
                    try:
                        last_attempt = datetime.fromisoformat(last_attempt_raw)
                        retry_ready = (now - last_attempt).total_seconds() >= 900
                    except (TypeError, ValueError):
                        retry_ready = True
                    manual_request = bool(
                        ai_mode == AI_MODE_MANUAL
                        and str(manual_action) == "charge"
                    )
                    sun_state = self.hass.states.get("sun.sun")
                    forecast_request = bool(
                        ai_mode != AI_MODE_MANUAL
                        and sun_state is not None
                        and sun_state.state == "above_horizon"
                        and forecast_summary.status == "available"
                        and forecast_summary.gross_next_3h_kwh >= 0.3
                    )
                    cold_wakeup_requested = bool(
                        retry_ready and (manual_request or forecast_request)
                    )
                if cold_wakeup_stop:
                    regulation_device_command = DeviceCommand(
                        ac_mode=ZENDURE_MODE_OUTPUT,
                        input_limit_w=0.0,
                        output_limit_w=0.0,
                        reason="cold_protection_wakeup_stop",
                        should_write_mode=True,
                        should_write_input=True,
                        should_write_output=True,
                        metadata={"command_path": "cold_protection_wakeup_stop"},
                    )
                elif cold_wakeup_requested:
                    wakeup_50w = bool(self.entry.options.get(
                        SETTING_COLD_PROTECTION_WAKEUP_50W, False
                    ))
                    regulation_device_command = DeviceCommand(
                        ac_mode=ZENDURE_MODE_INPUT,
                        input_limit_w=50.0 if wakeup_50w else 0.0,
                        output_limit_w=0.0,
                        reason="cold_protection_wakeup",
                        should_write_mode=True,
                        should_write_input=wakeup_50w,
                        should_write_output=False,
                        metadata={"command_path": "cold_protection_wakeup"},
                    )
                    self._persist["cold_wakeup_last_attempt"] = now.isoformat()
                # DeviceCommandBuilder already applied the write tolerance.
                # Force the selected active-side command so a direction change
                # cannot be skipped merely because the Number entity still
                # displays the same watt value as an earlier cycle.
                command_execution_started = (
                    self._clock.monotonic() if timing_enabled else None
                )
                command_started_at = self._clock.utc_now() if timing_enabled else None
                try:
                    previous_command_mode = self._persist.get("last_set_mode")
                    previous_phase_output_w = self._persist.get("last_set_output_w")
                    execution_result = await self._execute_device_command(
                        regulation_device_command,
                        force_power=True,
                        strategy_intent=strategy_intent,
                    )
                    if (
                        execution_result.status is CommandExecutionStatus.APPLIED
                        and execution_result.output_written
                        and phase_key is not None
                        and regulation_device_command.ac_mode == ZENDURE_MODE_OUTPUT
                    ):
                        feedback_hold.record(
                            phase_key=phase_key, now_s=self._clock.monotonic(),
                            sent_at=self._clock.utc_now(),
                            previous_w=previous_phase_output_w,
                            sent_w=regulation_device_command.output_limit_w,
                            cap_w=phase_status.get("cap_w"),
                        )
                    confirmed_change_at = confirmed_mode_change_timestamp(
                        previous_mode=previous_command_mode,
                        confirmed_mode=self._persist.get("last_set_mode"),
                        result=execution_result,
                        timestamp=dt_util.as_utc(now).isoformat(),
                    )
                    if confirmed_change_at is not None:
                        self._persist["regulation_last_mode_change_ts"] = (
                            confirmed_change_at
                        )
                    if (
                        cold_wakeup_requested
                        and execution_result.status is CommandExecutionStatus.APPLIED
                    ):
                        self._persist["cold_wakeup_active_since"] = now.isoformat()
                        self._persist["cold_wakeup_50w_active"] = wakeup_50w
                    if cold_wakeup_stop and execution_result.status is CommandExecutionStatus.APPLIED:
                        self._persist["cold_wakeup_active_since"] = None
                        self._persist["cold_wakeup_50w_active"] = False
                except DeviceBackendExecutionError as err:
                    # A rejected write does not invalidate measurements already
                    # collected for this update. Keep the coordinator data
                    # available, retain the failed command result, and retry
                    # through the normal regulation cycle.
                    execution_result = err.result
                    _LOGGER.error(
                        "Zendure regulation write failed; keeping the latest "
                        "coordinator data available: %s",
                        err.result.error or err.result.reason,
                    )
                if command_execution_started is not None:
                    command_completed_at = self._clock.utc_now()
                    command_execution_seconds = max(
                        0.0,
                        self._clock.monotonic() - command_execution_started,
                    )

                if (
                    effectiveness_retry_direction == "input"
                    and execution_result.input_written
                ):
                    self._record_command_effectiveness_retry(
                        now=now,
                        direction="input",
                    )
                elif (
                    effectiveness_retry_direction == "output"
                    and execution_result.output_written
                ):
                    self._record_command_effectiveness_retry(
                        now=now,
                        direction="output",
                    )

            request_baseline_w = phase_export_request_baseline_w(
                limiting=phase_key is not None,
                intent=getattr(strategy_intent, "intent", None),
                request_w=self._persist.get("prev_discharge_w", 0.0),
                sent_w=self._persist.get("last_set_output_w", 0.0),
            )
            if request_baseline_w is not None:
                self._persist["prev_discharge_w"] = request_baseline_w

            is_charging = ac_mode == ZENDURE_MODE_INPUT and in_w > 0.0

            discharge_command_active = (
                ac_mode == ZENDURE_MODE_OUTPUT
                and out_w > 0.0
                and not is_passthrough
            )

            real_discharge_threshold_w = 30.0

            real_discharge_active = (
                float(battery_discharge_w or 0.0) > real_discharge_threshold_w
            )

            no_relevant_grid_import = float(grid_import or 0.0) <= max(
                60.0,
                float(profile.get("TARGET_IMPORT_W", 10.0) or 10.0)
                + float(
                    profile.get(
                        "DISCHARGE_DEADBAND_W",
                        30.0,
                    )
                    or 30.0
                ),
            )

            pv_covers_load = (
                float(grid_export or 0.0) > 0.0
                or float(pv_w or 0.0) >= max(
                    120.0,
                    float(house_load or 0.0) * 0.80,
                )
            )

            discharge_waiting_for_import = (
                discharge_command_active
                and decision.action == "discharge"
                and not real_discharge_active
                and no_relevant_grid_import
                and pv_covers_load
            )

            is_discharging = (
                discharge_command_active
                and real_discharge_active
            )

            if is_passthrough and out_w > 0.0:
                self._persist["power_state"] = "passthrough"
            elif is_charging:
                self._persist["power_state"] = "charging"
            elif discharge_waiting_for_import:
                self._persist["power_state"] = "discharge_waiting_for_import"
            elif is_discharging:
                self._persist["power_state"] = "discharging"
            else:
                self._persist["power_state"] = "idle"

            if (
                is_charging
                or is_discharging
                or discharge_waiting_for_import
                or (is_passthrough and out_w > 0.0)
            ):
                if not self._persist.get("next_action_time"):
                    self._persist["next_action_time"] = self._stable_iso_minute(now)
            else:
                self._persist["next_action_time"] = None
                
            # Dev9 display-only status hysteresis.
            # The command decision remains authoritative. A single neutral cycle
            # may keep the last active user-facing status for up to one minute,
            # but hard blockers and safe-idle reasons are shown immediately.
            display_decision = decision
            now_utc = dt_util.as_utc(now)
            display_hold_eligible = bool(
                ai_mode != AI_MODE_MANUAL
                and decision.action in {"charge", "discharge", "passthrough"}
                and str(decision.reason or "")
                not in {
                    "emergency_latched_charge",
                    "cell_voltage_emergency_charge",
                }
            )

            if display_hold_eligible:
                self._persist["active_status_display_hold_until"] = (
                    now_utc
                    + timedelta(seconds=ACTIVE_STATUS_DISPLAY_HOLD_S)
                ).isoformat()
                self._persist["active_status_display_action"] = str(
                    decision.action
                )
                self._persist["active_status_display_mode"] = str(
                    decision.ac_mode
                )
                self._persist["active_status_display_reason"] = str(
                    decision.reason
                )
                self._persist["active_status_display_hold_reason"] = "active"

            elif (
                decision.action == "idle"
                and str(decision.reason or "") in ("idle", "state_idle", "standby")
                and ai_mode != AI_MODE_MANUAL
                and engine_health
                in {
                    "pv_sensor_invalid",
                    "no_price_data",
                    "no_current_price",
                }
            ):
                hold_raw = self._persist.get(
                    "active_status_display_hold_until"
                )
                hold_active = False
                if hold_raw:
                    try:
                        hold_dt = dt_util.parse_datetime(str(hold_raw))
                        hold_active = bool(
                            hold_dt is not None and dt_util.as_utc(hold_dt) > now_utc
                        )
                    except Exception:
                        hold_active = False

                no_hard_blocker = (
                    bool(soc_limits_valid)
                    and bool(power_limits_valid)
                    and bool(grid_sensor_valid)
                    and not bool(cell_voltage_emergency_active)
                )

                held_reason = str(
                    self._persist.get(
                        "active_status_display_reason",
                        "",
                    )
                    or ""
                )
                held_action = str(
                    self._persist.get(
                        "active_status_display_action",
                        "",
                    )
                    or ""
                )
                held_mode = str(
                    self._persist.get(
                        "active_status_display_mode",
                        "",
                    )
                    or ""
                )

                if (
                    hold_active
                    and no_hard_blocker
                    and held_action in {"charge", "discharge", "passthrough"}
                    and held_mode in {"input", "output"}
                    and held_reason
                ):
                    display_decision = DecisionResult(
                        action=held_action,
                        ac_mode=held_mode,
                        charge_w=0.0,
                        discharge_w=0.0,
                        reason=held_reason,
                        target_soc=decision.target_soc,
                        current_peak_threshold=decision.current_peak_threshold,
                        current_valley_threshold=decision.current_valley_threshold,
                        economic_discharge_threshold=decision.economic_discharge_threshold,
                        effective_discharge_threshold=decision.effective_discharge_threshold,
                    )
                    self._persist[
                        "active_status_display_hold_reason"
                    ] = "display_hold"
                else:
                    self._persist[
                        "active_status_display_hold_reason"
                    ] = "none"

            else:
                self._persist["active_status_display_hold_until"] = None
                self._persist["active_status_display_hold_reason"] = "none"

            ai_status = self._map_ai_status(
                ai_mode=ai_mode,
                action=display_decision.action,
                reason=display_decision.reason,
            )

            recommendation = self._map_reco(display_decision.action)

            charge_strategy = self._map_charge_strategy(
                ai_mode=ai_mode,
                action=display_decision.action,
                reason=display_decision.reason,
            )

            transparency_ctx = RuntimeSnapshot(
                now=now,
                soc=soc,
                soc_min=float(soc_min),
                soc_max=float(soc_max),
                emergency_soc=float(emergency_soc),
                emergency_charge_w=float(emergency_w),
                max_charge_w=float(aggregate_charge_limit_w),
                max_discharge_w=float(max_discharge),
                grid_import_w=float(grid_import),
                grid_export_w=float(grid_export),
                pv_w=float(pv_w),
                house_load_w=float(house_load),
                battery_discharge_w=float(battery_discharge_w),
                last_output_w=float(
                    self._persist.get("last_set_output_w", 0.0)
                    or 0.0
                ),
                avg_charge_price=self._persist.get("trade_avg_charge_price"),
                economics_average_battery_charge_price=(
                    economics_total_snapshot.average_battery_charge_price
                ),
                expensive_threshold=float(expensive),
                very_expensive_threshold=float(very_expensive),
                profit_margin_pct=float(profit_margin_pct),
                import_market_price=import_market_price,
                export_market_price=export_market_price,
                ai_mode=ai_mode,
                manual_action=manual_action,
                season=season,
                profile=profile,
                prev_discharge_w=float(self._persist.get("prev_discharge_w", 0.0)),
                prev_charge_w=float(self._persist.get("prev_charge_w", 0.0)),
                battery_capacity_kwh=battery_capacity_kwh,
                peak_factor=peak_factor,
                valley_factor=valley_factor,
                very_cheap_price=very_cheap_price,
                additional_battery_charge_w=additional_battery_charge_w,
                additional_battery_discharge_w=additional_battery_discharge_w,
                pv_charge_start_export_w=float(pv_charge_start_export_w),
                cell_voltage_emergency_active=cell_voltage_emergency_active,
                forecast=forecast_summary,
                pv_charge_start_counter=int(pv_charge_start_counter),
                pv_charge_stop_counter=int(pv_charge_stop_counter),
                pv_charge_latched=bool(pv_charge_latched),
                forecast_wait_block_counter=int(self._persist.get("forecast_wait_block_counter", 0)),
                discharge_blocked_by_soc_min=bool(discharge_blocked_by_soc_min),
                cell_voltage_discharge_blocked=bool(cell_voltage_discharge_blocked),
                pv_houseload_passthrough_active=bool(pv_houseload_passthrough_active),
                pv_houseload_passthrough_target_w=float(pv_houseload_passthrough_target_w),
                pv_houseload_passthrough_stop_reason=str(pv_houseload_passthrough_stop_reason),
                learned_charge_plan=learned_charge_plan,
                learned_planning_enabled=bool(learned_planning_enabled),
                offgrid_power_w=float(offgrid_power_w),
                offgrid_mode=str(offgrid_mode),
                offgrid_available=bool(offgrid_available),
                offgrid_active=bool(offgrid_active),
                offgrid_load_active=bool(offgrid_load_active),
                offgrid_source_active=bool(offgrid_source_active),
                automatic_strategy_active=bool(
                    automatic_strategy_context.active
                ),
                automatic_weighting=str(
                    automatic_strategy_context.weighting
                ),
                automatic_pv_weight=float(
                    automatic_strategy_context.pv_weight
                ),
                automatic_price_weight=float(
                    automatic_strategy_context.price_weight
                ),
                automatic_reserve_weight=float(
                    automatic_strategy_context.reserve_weight
                ),
                automatic_forecast_weight=float(
                    automatic_strategy_context.forecast_weight
                ),
                automatic_discharge_allowed=bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_discharge_allowed",
                        False,
                    )
                ),
                automatic_discharge_reason=str(
                    automatic_strategy_context.metadata.get(
                        "automatic_discharge_reason",
                        "not_evaluated",
                    )
                ),
                automatic_peak_reserve_allowed=bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_peak_reserve_allowed",
                        False,
                    )
                ),
                automatic_peak_reserve_reason=str(
                    automatic_strategy_context.metadata.get(
                        "automatic_peak_reserve_reason",
                        "not_evaluated",
                    )
                ),
                automatic_valley_charge_allowed=bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_valley_charge_allowed",
                        False,
                    )
                ),
                automatic_valley_charge_reason=str(
                    automatic_strategy_context.metadata.get(
                        "automatic_valley_charge_reason",
                        "not_evaluated",
                    )
                ),
                automatic_planning_allowed=bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_planning_allowed",
                        False,
                    )
                ),
                automatic_planning_reason=str(
                    automatic_strategy_context.metadata.get(
                        "automatic_planning_reason",
                        "not_evaluated",
                    )
                ),
                grid_sensor_configured=bool(grid_sensor_configured),
                grid_sensor_valid=bool(grid_sensor_valid),
                pv_sensor_valid=bool(pv_sensor_valid),
                pv_partial_w=pv_measurement.partial_power_w,
                soc_limits_valid=bool(soc_limits_valid),
                power_limits_valid=bool(power_limits_valid),
            )

            transparency_result = self._engine._with_thresholds(
                transparency_ctx,
                DecisionResult(
                    action=display_decision.action,
                    ac_mode=display_decision.ac_mode,
                    charge_w=float(display_decision.charge_w or 0.0),
                    discharge_w=float(display_decision.discharge_w or 0.0),
                    reason=display_decision.reason,
                    target_soc=display_decision.target_soc,
                ),
            )

            current_peak_threshold = transparency_result.current_peak_threshold
            current_valley_threshold = transparency_result.current_valley_threshold
            economic_discharge_threshold = transparency_result.economic_discharge_threshold
            effective_discharge_threshold = transparency_result.effective_discharge_threshold

            operation_charge_start = None
            operation_charge_end = None
            operation_charge_source = None
            operation_charge_committed = False
            operation_charge_target_soc = None
            operation_charge_energy_kwh = None
            operation_soc_pct = (
                group_energy.soc_pct if group_energy else float(soc)
            )
            if (
                learned_planning_enabled
                and learned_charge_plan.optimal_charge_start is not None
                and learned_charge_plan.optimal_charge_end is not None
                and float(learned_charge_plan.required_charge_energy_kwh or 0.0) > 0.0
            ):
                operation_charge_start = learned_charge_plan.optimal_charge_start
                operation_charge_end = learned_charge_plan.optimal_charge_end
                operation_charge_source = "learned_plan"
                operation_charge_target_soc = float(soc_max)
                operation_charge_energy_kwh = float(
                    learned_charge_plan.required_charge_energy_kwh
                )
            if charge_commit.active:
                operation_charge_start = (
                    charge_commit.optimal_start or charge_commit.started_at
                )
                if charge_commit.commit_type == "learned":
                    operation_charge_end = (
                        learned_charge_plan.optimal_charge_end
                        or charge_commit.valid_until
                        or charge_commit.deadline
                    )
                else:
                    operation_charge_end = (
                        charge_commit.valid_until or charge_commit.deadline
                    )
                operation_charge_source = (
                    f"charge_commit_{charge_commit.commit_type}"
                )
                operation_charge_committed = True
                operation_charge_target_soc = charge_commit.target_soc or float(soc_max)
                operation_charge_energy_kwh = (
                    float(learned_charge_plan.required_charge_energy_kwh or 0.0)
                    if charge_commit.commit_type == "learned"
                    else None
                )
            operation_plan = build_operation_plan(
                now=now,
                price_points=price_points,
                price_unit=(
                    f"{import_market_price.currency}/{import_market_price.unit}"
                    if import_market_price.currency and import_market_price.unit
                    else import_market_price.unit
                ),
                current_soc_pct=operation_soc_pct,
                soc_min_pct=float(soc_min),
                soc_max_pct=float(soc_max),
                charge_start=operation_charge_start,
                charge_end=operation_charge_end,
                charge_source=operation_charge_source,
                charge_committed=operation_charge_committed,
                charge_target_soc_pct=operation_charge_target_soc,
                charge_energy_kwh=operation_charge_energy_kwh,
                discharge_threshold=effective_discharge_threshold,
                allow_discharge_forecast=bool(
                    ai_mode in {AI_MODE_AUTOMATIC, AI_MODE_ECONOMIC}
                    and (ai_mode == AI_MODE_ECONOMIC or automatic_strategy_context.active)
                    and operation_soc_pct is not None
                    and float(operation_soc_pct) > float(soc_min)
                ),
                active_action=(
                    str(self._persist.get("power_state"))
                    if self._persist.get("power_state")
                    in {"charging", "discharging"}
                    else None
                ),
            )

            self._persist["debug"] = "OK"
            self._persist["last_ts"] = now.isoformat()

            group_metrics = self._group_system_metrics()
            charge_matches_group_output = bool(
                additional_battery_charge_w > 50
                and any(
                    isinstance(group.get("ac_output_power_w"), (int, float))
                    and abs(group["ac_output_power_w"] - additional_battery_charge_w) <= 10
                    for group in group_metrics.values()
                )
            )
            await self._save()

            details = {
                "group_system_metrics": group_metrics,
                **maintenance_status,
                "adaptive_cell_notices": list(self._persist.get("adaptive_cell_notices", []))
                    if self._adaptive_cell_enabled() else [],
                "soc": soc,
                "soc_accounting_value": accounting_soc,
                "soc_accounting_status": soc_accounting.status,
                "soc_accounting_outlier_pending_soc": soc_accounting.pending_soc,
                "soc_accounting_outlier_pending_count": soc_accounting.pending_count,
                "pv_w": pv_w,
                "pv_sensor_valid": bool(pv_sensor_valid),
                "pv_measurement_source": pv_measurement.source,
                "pv_partial_w": pv_measurement.partial_power_w,
                "pv_source_readings": list(pv_measurement.readings),
                "native_pv_w": native_pv_w,
                "native_pv_configured": native_pv_configured,
                "native_pv_sensor_valid": native_pv_sensor_valid,
                "deficit": float(grid_import),
                "surplus": float(grid_export),
                "grid_power_w": grid_power_w,
                "grid_phase_a_power_w": self._shelly_phase_power_w["a"],
                "grid_phase_b_power_w": self._shelly_phase_power_w["b"],
                "grid_phase_c_power_w": self._shelly_phase_power_w["c"],
                "grid_sensor_configured": bool(grid_sensor_configured),
                "grid_sensor_valid": bool(grid_sensor_valid),
                "soc_limits_valid": bool(soc_limits_valid),
                "power_limits_valid": bool(power_limits_valid),
                "house_load": int(round(house_load, 0)),
                "house_load_battery_charge_w": round(
                    house_load_battery_charge_w, 1
                ),
                "house_load_battery_discharge_w": round(
                    house_load_battery_discharge_w, 1
                ),
                "house_load_battery_power_source": (
                    house_load_battery_power_source
                ),
                
                # V4.2.0 regulation / grid history diagnostics
                "regulation_grid_now_w": float(grid_history_state.grid_now_w),
                "regulation_grid_avg_short_w": float(grid_history_state.grid_avg_short_w),
                "regulation_grid_avg_medium_w": float(grid_history_state.grid_avg_medium_w),
                "regulation_grid_delta_w": float(grid_history_state.grid_delta_w),
                "regulation_stable_import_cycles": int(
                    grid_history_state.stable_import_cycles
                ),
                "regulation_stable_export_cycles": int(
                    grid_history_state.stable_export_cycles
                ),
                "regulation_near_target_cycles": int(
                    grid_history_state.near_target_cycles
                ),
                "regulation_fast_load_rise_detected": bool(
                    grid_history_state.fast_load_rise_detected
                ),
                "regulation_fast_load_drop_detected": bool(
                    grid_history_state.fast_load_drop_detected
                ),
                "regulation_post_load_drop_hold_active": bool(
                    grid_history_state.post_load_drop_hold_active
                ),
                "regulation_post_output_overshoot_hold_active": bool(
                    grid_history_state.post_output_overshoot_hold_active
                ),
                
                "price_now": price_now,
                "import_price_forecast_trace": self._import_price_forecast_trace,
                "feed_in_tariff": float(feed_in_tariff),
                "feed_in_tariff_source": str(export_market_price.source),
                "feed_in_tariff_is_dynamic": bool(
                    export_market_price.is_dynamic
                ),
                "feed_in_tariff_is_fallback": bool(
                    export_market_price.is_fallback
                ),
                "feed_in_tariff_validity": str(
                    export_market_price.validity
                ),
                "pv_opportunity_price": float(feed_in_tariff),
                "avg_charge_price": self._persist.get("trade_avg_charge_price"),
                "economic_discharge_threshold": economic_discharge_threshold,
                "effective_discharge_threshold": effective_discharge_threshold,
                "operation_plan": operation_plan,
                "operation_plan_status": operation_plan["status"],
                "planned_next_action": operation_plan["next_action"]["state"],
                "planned_next_action_time": operation_plan["next_action"]["start"],
                "planned_next_action_end": operation_plan["next_action"]["end"],
                "planned_charge_start": (
                    operation_plan["charging_windows"][0]["start"]
                    if operation_plan["charging_windows"]
                    else None
                ),
                "planned_charge_end": (
                    operation_plan["charging_windows"][0]["end"]
                    if operation_plan["charging_windows"]
                    else None
                ),
                "planned_discharge_start": (
                    operation_plan["discharging_windows"][0]["start"]
                    if operation_plan["discharging_windows"]
                    else None
                ),
                "planned_discharge_end": (
                    operation_plan["discharging_windows"][0]["end"]
                    if operation_plan["discharging_windows"]
                    else None
                ),
                # Keep the existing entity runtime key stable so Home Assistant
                # does not create a replacement entity during the update. The
                # displayed monetary unit is supplied dynamically by sensor.py.
                "profit_eur": float(self._persist.get("profit") or 0.0),
                "delta_kwh": float(delta_kwh),
                "is_grid_charge": is_grid_charge,
                "charge_source": charge_source,
                "charge_price_applied": charge_price_applied,
                "charge_price_bootstrap_active": bool(
                    charge_price_bootstrap_active
                ),
                "charge_grid_part_w": float(charge_grid_part_w),
                "charge_pv_part_w": float(charge_pv_part_w),
                "charge_mixed_price_active": bool(
                    float(charge_grid_part_w or 0.0) > 0.0
                    and float(charge_pv_part_w or 0.0) > 0.0
                ),
                "economics_energy_sample_status": economics_energy_result.status,
                "economics_accounting_status": priceable_total.status,
                "economics_energy_elapsed_seconds": float(
                    economics_energy_result.elapsed_seconds
                ),
                "economics_energy_accounted_seconds": float(
                    economics_energy_result.accounted_seconds
                ),
                "economics_energy_day": economics_energy_snapshot.day.isoformat(),
                "economics_energy_year": economics_energy_snapshot.year,
                "economics_energy_daily": (
                    economics_energy_snapshot.daily.as_dict()
                ),
                "economics_energy_year_to_date": (
                    economics_energy_snapshot.year_to_date.as_dict()
                ),
                "economics_energy_total": (
                    economics_energy_snapshot.total.as_dict()
                ),
                "economics_daily": economics_daily_snapshot.as_dict(),
                "economics_year_to_date": (
                    economics_year_to_date_snapshot.as_dict()
                ),
                "economics_total": economics_total_snapshot.as_dict(),
                **economics_runtime_values,
                "soc_source": soc_source,
                "soc_sensor_gap_fallback": bool(soc_sensor_gap_fallback),
                "soc_sensor_gap_age_seconds": (
                    round(soc_sensor_gap_age_seconds, 2)
                    if soc_sensor_gap_fallback
                    and soc_sensor_gap_age_seconds is not None
                    else None
                ),
                "soc_sensor_gap_grace_seconds": (
                    SOC_SENSOR_GAP_GRACE_SECONDS
                ),
                "soc_cached_value_pct": (
                    previous_soc if soc_sensor_gap_fallback else None
                ),
                "battery_ac_power_raw": battery_power,
                "battery_power_source": battery_power_source,
                "battery_ac_power_sensor_valid": bool(
                    battery_ac_power_sensor_valid
                ),
                "battery_charge_w_est": battery_charge_w,
                "battery_discharge_w_est": battery_discharge_w,
                "discharge_blocked_by_soc_min": discharge_blocked_by_soc_min,
                "discharge_resume_soc": float(
                    self._persist.get("discharge_resume_soc", float(soc_min))
                ),
                "soc_discharge_resume_margin": float(resume_margin),
                "soc_min_discharge_taper_active": (
                    soc_min_discharge_taper_active
                ),
                "soc_min_discharge_taper_start_soc_pct": (
                    soc_min_discharge_taper_start_pct
                ),
                "soc_min_discharge_taper_end_soc_pct": (
                    soc_min_discharge_taper_end_pct
                ),
                "soc_min_discharge_taper_max_output_w": (
                    soc_min_discharge_taper_max_output_w
                ),
                "low_soc_protection_strict": bool(profile.get("LOW_SOC_PROTECTION_STRICT", False)),
                "low_soc_pv_charge_requires_export": bool(
                    profile.get("LOW_SOC_PV_CHARGE_REQUIRES_EXPORT", False)
                ),
                "low_soc_discharge_requires_cell_resume": bool(
                    profile.get("LOW_SOC_DISCHARGE_REQUIRES_CELL_RESUME", False)
                ),
                "discharge_protection_active": bool(
                    discharge_blocked_by_soc_min or cell_voltage_discharge_blocked
                ),
                "max_charge": max_charge,
                "max_ac_input": max_ac_input,
                "group_max_ac_input": (
                    float(group_max_input_w)
                    if group_max_input_w is not None
                    else None
                ),
                "aggregate_charge_limit": float(aggregate_charge_limit_w),
                "configured_ac_charge_limit": configured_max_charge,
                "max_battery_charge_limit": max_battery_charge_limit,
                "max_discharge": max_discharge,
                "set_mode": ac_mode,
                "set_input_w": int(round(in_w, 0)),
                "set_output_w": int(round(out_w, 0)),
                
                # V4.3.0-dev5.7:
                # AC mode write diagnostics.
                "mode_write_requested": self._persist.get(
                    "mode_write_requested"
                ),
                "mode_write_entity_state_before_write": self._persist.get(
                    "mode_write_entity_state"
                ),
                "mode_write_live_entity_state": str(
                    self._state(self.entities.ac_mode) or ""
                ),
                "mode_write_skipped": bool(
                    self._persist.get(
                        "mode_write_skipped",
                        False,
                    )
                ),
                "mode_write_skip_reason": str(
                    self._persist.get(
                        "mode_write_skip_reason",
                        "none",
                    )
                    or "none"
                ),
                "mode_write_last_success": self._persist.get(
                    "mode_write_last_success"
                ),
                
                # V4.3.0-dev5.7:
                # INPUT/OUTPUT write diagnostics.
                "input_write_requested_w": self._persist.get(
                    "input_write_requested_w"
                ),
                "input_write_effective_w": self._persist.get(
                    "input_write_effective_w"
                ),
                "input_write_entity_min_w": self._persist.get(
                    "input_write_entity_min_w"
                ),
                "input_write_entity_max_w": self._persist.get(
                    "input_write_entity_max_w"
                ),
                "input_write_clamped": bool(
                    self._persist.get(
                        "input_write_clamped",
                        False,
                    )
                ),
                "input_write_entity_state_w": self._persist.get(
                    "input_write_entity_state_w"
                ),
                "input_write_skipped": bool(
                    self._persist.get(
                        "input_write_skipped",
                        False,
                    )
                ),
                "input_write_skip_reason": str(
                    self._persist.get(
                        "input_write_skip_reason",
                        "none",
                    )
                    or "none"
                ),
                "input_write_last_success_w": self._persist.get(
                    "input_write_last_success_w"
                ),

                "output_write_requested_w": self._persist.get(
                    "output_write_requested_w"
                ),
                "output_write_effective_w": self._persist.get(
                    "output_write_effective_w"
                ),
                "output_write_entity_min_w": self._persist.get(
                    "output_write_entity_min_w"
                ),
                "output_write_entity_max_w": self._persist.get(
                    "output_write_entity_max_w"
                ),
                "output_write_clamped": bool(
                    self._persist.get(
                        "output_write_clamped",
                        False,
                    )
                ),
                "input_live_entity_state_w": _to_float(
                    self._state(self.entities.input_limit),
                    None,
                ),
                "output_live_entity_state_w": _to_float(
                    self._state(self.entities.output_limit),
                    None,
                ),
                
                "output_write_entity_state_w": self._persist.get(
                    "output_write_entity_state_w"
                ),
                "output_write_skipped": bool(
                    self._persist.get(
                        "output_write_skipped",
                        False,
                    )
                ),
                "output_write_skip_reason": str(
                    self._persist.get(
                        "output_write_skip_reason",
                        "none",
                    )
                    or "none"
                ),
                "output_write_last_success_w": self._persist.get(
                    "output_write_last_success_w"
                ),

                # V4.3.0-dev6.2:
                # Bounded recovery diagnostics for a lost active command.
                "command_effectiveness_direction": str(
                    self._persist.get(
                        "command_effectiveness_direction",
                        "none",
                    )
                ),
                "command_effectiveness_status": str(
                    self._persist.get(
                        "command_effectiveness_status",
                        "inactive",
                    )
                ),
                "command_effectiveness_reason": str(
                    self._persist.get(
                        "command_effectiveness_reason",
                        "not_evaluated",
                    )
                ),
                "command_effectiveness_target_w": float(
                    self._persist.get(
                        "command_effectiveness_target_w",
                        0.0,
                    )
                    or 0.0
                ),
                "command_effectiveness_measured_w": float(
                    self._persist.get(
                        "command_effectiveness_measured_w",
                        0.0,
                    )
                    or 0.0
                ),
                "command_effectiveness_mismatch_cycles": int(
                    self._persist.get(
                        "command_effectiveness_mismatch_cycles",
                        0,
                    )
                    or 0
                ),
                "command_effectiveness_retry_count": int(
                    self._persist.get(
                        "command_effectiveness_retry_count",
                        0,
                    )
                    or 0
                ),
                "command_effectiveness_last_retry_at": self._persist.get(
                    "command_effectiveness_last_retry_at"
                ),
                "command_effectiveness_retry_forced": bool(
                    self._persist.get(
                        "command_effectiveness_retry_forced",
                        False,
                    )
                ),
                "command_effectiveness_max_retries": int(
                    self._command_effectiveness_config.max_retries
                ),
                "command_effectiveness_retry_cooldown_s": float(
                    self._command_effectiveness_config.retry_cooldown_s
                ),

                "regulation_command_path": "unified",
                
                "ai_mode": ai_mode,
                "season_mode": (
                    "manual"
                    if ai_mode == AI_MODE_MANUAL
                    else "summer"
                    if ai_mode == AI_MODE_SUMMER
                    else self._persist.get("season_mode", "winter")
                ),
                "manual_action": manual_action,
                "decision_action": display_decision.action,
                "decision_reason": decision.reason,
                "charge_strategy": charge_strategy,
                "current_peak_threshold": current_peak_threshold,
                "current_valley_threshold": current_valley_threshold,
                
                # V4.2.0 regulation / strategy intent diagnostics
                "regulation_strategy_intent": strategy_intent.intent,
                "regulation_requested_mode": strategy_intent.requested_mode,
                "regulation_requested_power_w": (
                    float(strategy_intent.requested_power_w)
                    if strategy_intent.requested_power_w is not None
                    else None
                ),
                "regulation_strategy_reason": strategy_intent.reason,
                "regulation_strategy_priority": int(strategy_intent.priority),
                "regulation_strategy_allow_mode_switch": bool(
                    strategy_intent.allow_mode_switch
                ),
                "regulation_strategy_force": bool(strategy_intent.force),
                "regulation_pv_handover_policy": str(
                    strategy_intent.pv_handover_policy
                ),
                "regulation_load_coverage_priority": bool(
                    strategy_intent.load_coverage_priority
                ),
                "regulation_discharge_allowed": bool(
                    discharge_allowed_for_regulation
                ),
                
                "regulation_resolved_mode": mode_arbiter_result.resolved_mode,
                "regulation_mode_allowed": bool(mode_arbiter_result.allowed),
                "regulation_mode_arbiter_reason": mode_arbiter_result.reason,
                "regulation_active_state": mode_arbiter_result.active_regulation_state,
                "regulation_active_hold_remaining_s": float(
                    mode_arbiter_result.active_hold_remaining_s
                ),
                "regulation_cooldown_remaining_s": float(
                    mode_arbiter_result.cooldown_remaining_s
                ),
                
                # V4.2.0 regulation / power controller diagnostics
                "regulation_control_grid_w": round(
                    float(
                        regulation_power_result.metadata.get(
                            "control_grid_w",
                            float(grid_history_state.grid_now_w) * 0.6
                            + float(grid_history_state.grid_avg_short_w) * 0.4,
                        )
                        if isinstance(regulation_power_result.metadata, dict)
                        else float(grid_history_state.grid_now_w) * 0.6
                        + float(grid_history_state.grid_avg_short_w) * 0.4
                    ),
                    2,
                ),
                "regulation_raw_target_w": float(regulation_power_result.raw_target_w),
                "regulation_limited_target_w": float(
                    regulation_power_result.limited_target_w
                ),
                "regulation_applied_step_w": float(
                    regulation_power_result.applied_step_w
                ),
                "regulation_final_power_w": float(
                    regulation_power_result.final_power_w
                ),
                "regulation_power_reason": regulation_power_result.reason,
                # V4.3.0-dev5.8:
                # Near-zero regulation diagnostics.
                # Expose the already calculated PowerController metadata without
                # changing regulation behavior.
                "regulation_target_import_w": (
                    regulation_power_result.metadata.get("target_import_w")
                    if isinstance(regulation_power_result.metadata, dict)
                    else None
                ),
                "regulation_effective_deadband_w": (
                    regulation_power_result.metadata.get("effective_deadband_w")
                    if isinstance(regulation_power_result.metadata, dict)
                    else None
                ),
                "regulation_adaptive_step_limit_up_w": (
                    regulation_power_result.metadata.get("adaptive_step_limit_up_w")
                    if isinstance(regulation_power_result.metadata, dict)
                    else None
                ),
                "regulation_adaptive_step_limit_down_w": (
                    regulation_power_result.metadata.get("adaptive_step_limit_down_w")
                    if isinstance(regulation_power_result.metadata, dict)
                    else None
                ),
                "regulation_error_w": (
                    regulation_power_result.metadata.get("error_w")
                    if isinstance(regulation_power_result.metadata, dict)
                    else None
                ),
                "regulation_near_zero_active": (
                    regulation_power_result.metadata.get("near_zero_active")
                    if isinstance(regulation_power_result.metadata, dict)
                    else None
                ),
                "regulation_near_zero_reason": (
                    regulation_power_result.metadata.get("near_zero_reason")
                    if isinstance(regulation_power_result.metadata, dict)
                    else None
                ),
                "regulation_near_zero_trim_w": (
                    regulation_power_result.metadata.get("near_zero_trim_w")
                    if isinstance(regulation_power_result.metadata, dict)
                    else None
                ),
                "regulation_economic_target_active": (
                    regulation_power_result.metadata.get("economic_target_active")
                    if isinstance(regulation_power_result.metadata, dict)
                    else None
                ),
                "regulation_economic_target_reason": (
                    regulation_power_result.metadata.get("economic_target_reason")
                    if isinstance(regulation_power_result.metadata, dict)
                    else None
                ),
                "regulation_economic_effective_target_import_w": (
                    regulation_power_result.metadata.get(
                        "economic_effective_target_import_w"
                    )
                    if isinstance(regulation_power_result.metadata, dict)
                    else None
                ),
                "regulation_profile_limited": bool(
                    regulation_power_result.profile_limited
                ),
                "regulation_step_limited": bool(
                    regulation_power_result.step_limited
                ),
                
                # V4.2.0 regulation / device command diagnostics
                "regulation_command_ac_mode": regulation_device_command.ac_mode,
                "regulation_command_input_limit_w": float(
                    regulation_device_command.input_limit_w
                ),
                "regulation_command_output_limit_w": float(
                    regulation_device_command.output_limit_w
                ),
                "regulation_command_reason": regulation_device_command.reason,
                "regulation_command_should_write_mode": bool(
                    regulation_device_command.should_write_mode
                ),
                "regulation_command_should_write_input": bool(
                    regulation_device_command.should_write_input
                ),
                "regulation_command_should_write_output": bool(
                    regulation_device_command.should_write_output
                ),
                "regulation_command_skipped": bool(regulation_device_command.skipped),
                "regulation_command_skip_reason": regulation_device_command.skip_reason,
                
                # V4.2.0 regulation / runtime diagnostics
                "regulation_runtime_last_requested_mode": str(
                    self._persist.get("regulation_last_requested_mode", "idle")
                ),
                "regulation_runtime_last_resolved_mode": str(
                    self._persist.get("regulation_last_resolved_mode", "idle")
                ),
                "regulation_runtime_last_mode_change_ts": self._persist.get(
                    "regulation_last_mode_change_ts"
                ),
                "regulation_runtime_last_command_ts": self._persist.get(
                    "regulation_last_command_ts"
                ),
                "regulation_runtime_active_state": str(
                    self._persist.get("regulation_active_state", "none")
                ),
                "regulation_runtime_active_state_started_ts": self._persist.get(
                    "regulation_active_state_started_ts"
                ),
                "regulation_runtime_pv_charge_latch_started_ts": self._persist.get(
                    "regulation_pv_charge_latch_started_ts"
                ),
                "regulation_runtime_discharge_latch_started_ts": self._persist.get(
                    "regulation_discharge_latch_started_ts"
                ),
                "regulation_runtime_passthrough_latch_started_ts": self._persist.get(
                    "regulation_passthrough_latch_started_ts"
                ),
                "regulation_runtime_skipped_write_reason": str(
                    self._persist.get("regulation_skipped_write_reason", "none")
                ),
                
                "regulation_runtime_post_load_drop_hold_until": self._persist.get(
                    "regulation_post_load_drop_hold_until"
                ),
                "regulation_runtime_post_output_overshoot_hold_until": self._persist.get(
                    "regulation_post_output_overshoot_hold_until"
                ),
                
                "adaptive_peak_active": adaptive_peak_active,
                "device_profile": self.device_profile_key,
                "training_profile_signature": regulation_training_profile_signature(
                    profile
                ),
                "profile_max_input_w": profile_max_in,
                "profile_max_output_w": profile_max_out,
                
                # V4.2.0 regulation / active profile values
                "regulation_profile_target_import_w": float(
                    profile.get("TARGET_IMPORT_W", 0.0) or 0.0
                ),
                "regulation_profile_export_guard_w": float(
                    profile.get("EXPORT_GUARD_W", 0.0) or 0.0
                ),
                "regulation_profile_grid_history_short_samples": int(
                    profile.get("GRID_HISTORY_SHORT_SAMPLES", 0) or 0
                ),
                "regulation_profile_grid_history_medium_samples": int(
                    profile.get("GRID_HISTORY_MEDIUM_SAMPLES", 0) or 0
                ),
                "regulation_profile_grid_history_max_samples": int(
                    profile.get("GRID_HISTORY_MAX_SAMPLES", 0) or 0
                ),
                "regulation_profile_fast_load_change_w": float(
                    profile.get("FAST_LOAD_CHANGE_W", 0.0) or 0.0
                ),
                "regulation_profile_supports_fast_mode_switch": bool(
                    profile.get("SUPPORTS_FAST_MODE_SWITCH", True)
                ),
                "regulation_profile_mode_switch_cooldown_s": float(
                    profile.get("MODE_SWITCH_COOLDOWN_S", 0.0) or 0.0
                ),
                "regulation_profile_input_after_output_block_s": float(
                    profile.get("INPUT_AFTER_OUTPUT_BLOCK_S", 0.0) or 0.0
                ),
                "regulation_profile_output_after_input_block_s": float(
                    profile.get("OUTPUT_AFTER_INPUT_BLOCK_S", 0.0) or 0.0
                ),
                "regulation_profile_stable_export_cycles_for_pv_charge": int(
                    profile.get("STABLE_EXPORT_CYCLES_FOR_PV_CHARGE", 0) or 0
                ),
                "regulation_profile_stable_import_cycles_for_discharge": int(
                    profile.get("STABLE_IMPORT_CYCLES_FOR_DISCHARGE", 0) or 0
                ),
                "regulation_profile_pv_charge_latch_min_hold_s": float(
                    profile.get("PV_CHARGE_LATCH_MIN_HOLD_S", 0.0) or 0.0
                ),
                "regulation_profile_pv_charge_exit_import_cycles": int(
                    profile.get("PV_CHARGE_EXIT_IMPORT_CYCLES", 0) or 0
                ),
                "regulation_profile_discharge_latch_min_hold_s": float(
                    profile.get("DISCHARGE_LATCH_MIN_HOLD_S", 0.0) or 0.0
                ),
                "regulation_profile_discharge_exit_export_cycles": int(
                    profile.get("DISCHARGE_EXIT_EXPORT_CYCLES", 0) or 0
                ),
                "regulation_profile_passthrough_latch_min_hold_s": float(
                    profile.get("PASSTHROUGH_LATCH_MIN_HOLD_S", 0.0) or 0.0
                ),
                "regulation_profile_passthrough_exit_cycles": int(
                    profile.get("PASSTHROUGH_EXIT_CYCLES", 0) or 0
                ),
                "regulation_profile_post_load_drop_hold_s": float(
                    profile.get("POST_LOAD_DROP_HOLD_S", 0.0) or 0.0
                ),
                "regulation_profile_post_output_overshoot_hold_s": float(
                    profile.get("POST_OUTPUT_OVERSHOOT_HOLD_S", 0.0) or 0.0
                ),
                "regulation_profile_external_battery_discharge_block_w": float(
                    profile.get("EXTERNAL_BATTERY_DISCHARGE_BLOCK_W", 0.0) or 0.0
                ),
                "regulation_profile_supports_passthrough": bool(
                    profile.get("SUPPORTS_PASSTHROUGH", False)
                ),
                "regulation_profile_output_zero_is_neutral": bool(
                    profile.get("OUTPUT_ZERO_IS_NEUTRAL", True)
                ),
                "regulation_profile_input_keepalive_safe": bool(
                    profile.get("INPUT_KEEPALIVE_SAFE", True)
                ),
                "regulation_profile_requires_stable_export_for_input": bool(
                    profile.get("REQUIRES_STABLE_EXPORT_FOR_INPUT", False)
                ),
                "regulation_profile_discharge_target_import_w": float(
                    profile.get(
                        "DISCHARGE_TARGET_IMPORT_W",
                        profile.get("TARGET_IMPORT_W", 10.0),
                    )
                    or 0.0
                ),
                # V4.3.0-dev5.8:
                # Charge-binding diagnostics for learned-planning price gating.
                "charge_commit_phase_debug": self._persist.get(
                    "charge_commit_phase"
                ),
                "charge_commit_optimal_start_debug": self._persist.get(
                    "charge_commit_optimal_start"
                ),
                "charge_commit_latest_start_debug": self._persist.get(
                    "charge_commit_latest_start"
                ),
                "charge_commit_deadline_debug": self._persist.get(
                    "charge_commit_deadline"
                ),
                "charge_commit_acceptable_price_per_kwh_debug": self._persist.get(
                    "charge_commit_acceptable_price_per_kwh"
                ),

                # PV house-load passthrough / arbiter debug
                "pv_houseload_passthrough_enabled": bool(
                    profile.get("PV_HOUSELOAD_PASSTHROUGH", False)
                ),
                "pv_houseload_passthrough_active": bool(
                    pv_houseload_passthrough_active
                ),
                "pv_houseload_passthrough_applied": (
                    decision.reason == "pv_house_load_passthrough"
                ),
                "pv_houseload_passthrough_forced": bool(
                    self._persist.get(
                        "pv_houseload_passthrough_forced",
                        False,
                    )
                ),
                "pv_houseload_passthrough_mppt_clip_capable": bool(
                    profile.get(
                        "MPPT_CLIPS_WITHOUT_OUTPUT",
                        False,
                    )
                ),
                "pv_houseload_passthrough_target_w": float(
                    pv_houseload_passthrough_target_w
                ),
                "pv_houseload_passthrough_stop_reason": str(
                    pv_houseload_passthrough_stop_reason
                ),
                "pv_houseload_passthrough_wakeup_enabled": bool(
                    native_passthrough_wakeup_device_id
                ),
                "pv_houseload_passthrough_wakeup_active": bool(
                    pv_houseload_passthrough_wakeup_active
                ),
                "pv_houseload_passthrough_wakeup_device_id": (
                    native_passthrough_wakeup_device_id
                    if pv_houseload_passthrough_wakeup_active
                    else None
                ),
                "pv_houseload_passthrough_wakeup_started_ts": self._persist.get(
                    "pv_houseload_passthrough_wakeup_started_ts"
                ),
                "pv_houseload_passthrough_wakeup_last_attempt_ts": self._persist.get(
                    "pv_houseload_passthrough_wakeup_last_attempt_ts"
                ),
                "pv_houseload_passthrough_wakeup_stop_reason": str(
                    self._persist.get(
                        "pv_houseload_passthrough_wakeup_stop_reason", "none"
                    )
                ),
                "pv_houseload_passthrough_export_counter": int(
                    self._persist.get("pv_houseload_passthrough_export_counter", 0)
                ),
                "pv_houseload_passthrough_hold_seconds": float(
                    profile.get("PV_HOUSELOAD_PASSTHROUGH_HOLD_SECONDS", 0.0)
                ),
                "sf800_passthrough_prev_output_w": float(
                    self._persist.get("sf800_passthrough_prev_output_w", 0.0) or 0.0
                ),
                "sf800_passthrough_smoothed_target_w": float(
                    self._persist.get("sf800_passthrough_smoothed_target_w", 0.0) or 0.0
                ),
                "sf800_passthrough_min_output_w": float(
                    profile.get("PV_HOUSELOAD_PASSTHROUGH_MIN_OUTPUT_W", 0.0) or 0.0
                ),
                "sf800_passthrough_max_step_up_w": float(
                    profile.get("PV_HOUSELOAD_PASSTHROUGH_MAX_STEP_UP_W", 0.0) or 0.0
                ),
                "sf800_passthrough_max_step_down_w": float(
                    profile.get("PV_HOUSELOAD_PASSTHROUGH_MAX_STEP_DOWN_W", 0.0) or 0.0
                ),
                "sf800_passthrough_smoothing_alpha": float(
                    profile.get("PV_HOUSELOAD_PASSTHROUGH_SMOOTHING_ALPHA", 0.0) or 0.0
                ),

                "soc_limit": soc_limit,
                "additional_battery_charge_w": additional_battery_charge_w,
                "additional_battery_charge_source_managed_group": charge_source,
                "additional_battery_discharge_source_managed_group": discharge_source,
                "additional_battery_charge_matches_group_output": charge_matches_group_output,
                "additional_battery_discharge_w": additional_battery_discharge_w,
                "additional_battery_discharge_active": bool(additional_battery_discharge_active),
                "additional_battery_discharge_block_threshold_w": 50.0,

                # V4.2.x Off-Grid / Inselsteckdose
                "offgrid_power_w": float(offgrid_power_w),
                "offgrid_power_raw_w": float(offgrid_power_raw_w),
                "offgrid_mode": str(offgrid_mode),
                "offgrid_mode_raw": offgrid_mode_raw,
                "offgrid_available": bool(offgrid_available),
                "offgrid_active": bool(offgrid_active),
                "offgrid_load_active": bool(offgrid_load_active),
                "offgrid_source_active": bool(offgrid_source_active),
                "offgrid_load_active_w": float(offgrid_load_active_w),
                "offgrid_rule_reason": (
                    "offgrid_load_observed"
                    if bool(offgrid_load_active)
                    else "none"
                ),
                "offgrid_max_internal_supply_w": float(
                    profile.get("OFFGRID_MAX_INTERNAL_SUPPLY_W", 0.0) or 0.0
                ),
                "offgrid_load_blocks_ac_charge": False,
                "offgrid_strategy_policy": "independent_observation",
                "offgrid_input_affects_energy_balance": bool(
                    profile.get("OFFGRID_INPUT_AFFECTS_ENERGY_BALANCE", False)
                ),
                "offgrid_support_active": False,
                "offgrid_support_target_w": 0.0,

                "pv_charge_start_export_w": float(pv_charge_start_export_w),
                "pv_attributable_export_w": round(
                    float(pv_attributable_export_w),
                    1,
                ),
                "pv_charge_latched": bool(pv_charge_latched),
                "pv_charge_start_counter": int(self._persist.get("pv_charge_start_counter", 0)),
                "pv_charge_stop_counter": int(self._persist.get("pv_charge_stop_counter", 0)),
                "pv_charge_hold_export_threshold_w": max(20.0, float(pv_charge_start_export_w) * 0.5),
                "pv_charge_stop_import_tolerance_w": 100.0,
                "installed_pv_wp": self._get_installed_pv_wp(),
                "soc_limit_status": (
                    "not_configured"
                    if soc_limit is None
                    else "no_limit"
                    if soc_limit == 0
                    else "upper_limit_active"
                    if soc_limit == 1
                    else "lower_limit_active"
                ),
                "effective_target_import_w": profile.get("TARGET_IMPORT_W"),
                "effective_deadband_w": profile.get("DEADBAND_W"),
                "effective_export_guard_w": profile.get("EXPORT_GUARD_W"),
                "effective_kp_up": profile.get("KP_UP"),
                "effective_kp_down": profile.get("KP_DOWN"),
                "effective_max_step_up": profile.get("MAX_STEP_UP"),
                "effective_max_step_down": profile.get("MAX_STEP_DOWN"),
                
                "effective_discharge_deadband_w": profile.get("DISCHARGE_DEADBAND_W"),
                "effective_discharge_kp_up": profile.get("DISCHARGE_KP_UP"),
                "effective_discharge_kp_down": profile.get("DISCHARGE_KP_DOWN"),
                "effective_discharge_max_step_up": profile.get("DISCHARGE_MAX_STEP_UP"),
                "effective_discharge_max_step_down": profile.get("DISCHARGE_MAX_STEP_DOWN"),
                "effective_charge_deadband_w": profile.get("CHARGE_DEADBAND_W"),
                "effective_charge_kp_up": profile.get("CHARGE_KP_UP"),
                "effective_charge_kp_down": profile.get("CHARGE_KP_DOWN"),
                "effective_charge_max_step_up": profile.get("CHARGE_MAX_STEP_UP"),
                "effective_charge_max_step_down": profile.get("CHARGE_MAX_STEP_DOWN"),
                
                "effective_keepalive_min_deficit_w": profile.get("KEEPALIVE_MIN_DEFICIT_W"),
                "effective_keepalive_min_output_w": profile.get("KEEPALIVE_MIN_OUTPUT_W"),
                "effective_soc_discharge_resume_margin": profile.get("SOC_DISCHARGE_RESUME_MARGIN"),
                "effective_soc_min_discharge_taper_range_pct": profile.get(
                    "SOC_MIN_DISCHARGE_TAPER_RANGE_PCT",
                    0.0,
                ),
                "expert_mode_enabled": self._expert_mode_enabled(),
                "cell_voltage_protection_enabled": self._cell_voltage_protection_enabled(),
                "configured_lowest_cell_voltage_sensor_count": len(
                    [e for e in self.entities.lowest_cell_voltage_entities if e]
                ),
                "global_lowest_cell_voltage": global_lowest_cell_voltage,
                "cell_voltage_status": cell_voltage_status,
                "cell_voltage_soc_plausibility": cell_voltage_soc_plausibility,
                "cell_voltage_soc_warning_threshold": max(float(soc_min) + 10.0, 20.0),
                "cell_voltage_soc_critical_threshold": max(float(soc_min) + 15.0, 30.0),
                "cell_voltage_warning": self._get_setting(
                    SETTING_CELL_VOLTAGE_WARNING,
                    DEFAULT_CELL_VOLTAGE_WARNING,
                ),
                "cell_voltage_cutoff": self._get_setting(
                    SETTING_CELL_VOLTAGE_CUTOFF,
                    DEFAULT_CELL_VOLTAGE_CUTOFF,
                ),
                "cell_voltage_resume": self._get_setting(
                    SETTING_CELL_VOLTAGE_RESUME,
                    DEFAULT_CELL_VOLTAGE_RESUME,
                ),
                "cell_voltage_discharge_blocked": cell_voltage_discharge_blocked,
                "cell_voltage_resume_threshold": self._persist.get(
                    "cell_voltage_resume_threshold"
                ),
                "cell_voltage_emergency_active": cell_voltage_emergency_active,
                "cell_voltage_post_emergency_discharge_locked": bool(
                    self._persist.get(
                        "cell_voltage_post_emergency_discharge_locked", False
                    )
                ),
                "cell_voltage_normal_charge_observed": bool(
                    self._persist.get("cell_voltage_normal_charge_observed", False)
                ),
                "forecast_status": forecast_summary.status,
                "pv_outlook": forecast_summary.pv_outlook,
                "forecast_remaining_today_kwh": float(forecast_summary.remaining_today_kwh),
                "forecast_tomorrow_kwh": float(forecast_summary.tomorrow_kwh),
                "forecast_gross_remaining_today_kwh": float(
                    forecast_summary.gross_remaining_today_kwh
                ),
                "forecast_gross_tomorrow_kwh": float(
                    forecast_summary.gross_tomorrow_kwh
                ),
                "forecast_next_3h_kwh": float(forecast_summary.next_3h_kwh),
                "forecast_next_6h_kwh": float(forecast_summary.next_6h_kwh),
                "forecast_gross_next_3h_kwh": float(
                    forecast_summary.gross_next_3h_kwh
                ),
                "forecast_gross_next_6h_kwh": float(
                    forecast_summary.gross_next_6h_kwh
                ),
                "forecast_peak_today_w": float(forecast_summary.peak_today_w),
                "forecast_peak_tomorrow_w": float(forecast_summary.peak_tomorrow_w),
                "forecast_source_name": forecast_summary.source_name,
                "forecast_sources": forecast_summary.source_diagnostics,
                "forecast_wait_block_counter": int(
                    self._persist.get("forecast_wait_block_counter", 0)
                ),
                "forecast_base_load_w": float(forecast_base_load_w),

                # V4.1.0 learned charge-window planning diagnostics
                "learned_planning_status": learned_charge_plan.status,
                "learned_planning_mode": learned_charge_plan.mode,
                "learned_planning_blocking_reason": learned_charge_plan.blocking_reason,
                "learned_planning_decision_reason": learned_charge_plan.decision_reason,
                "learned_planning_blocks_competing_grid_charge": bool(
                    learned_planning_blocks_competing_grid_charge
                ),
                "learned_planning_history_days": int(learned_readiness.history_days),
                "learned_planning_usable_days": int(learned_readiness.usable_days),
                "learned_planning_night_window_days": int(learned_readiness.night_window_days),
                "learned_planning_morning_window_days": int(learned_readiness.morning_window_days),
                "learned_planning_evening_window_days": int(learned_readiness.evening_window_days),
                "learned_planning_data_coverage": round(float(learned_readiness.data_coverage), 3),
                "learned_planning_sample_count": len(learned_samples),
                "learned_planning_charge_power_sample_count": len(
                    learned_charge_power_samples
                ),
                "learned_planning_learned_charge_power_w": (
                    round(float(learned_charge_power), 1)
                    if learned_charge_power is not None
                    else None
                ),
                "learned_planning_expected_consumption_kwh": float(
                    learned_charge_plan.expected_consumption_kwh
                ),
                "learned_planning_energy_source": (
                    "group" if group_energy else planning_energy_status
                ),
                "learned_planning_group_capacity_kwh": (
                    round(group_energy.capacity_kwh, 3) if group_energy else None
                ),
                "learned_planning_group_soc_pct": (
                    round(group_energy.soc_pct, 2) if group_energy else None
                ),
                "learned_planning_available_battery_energy_kwh": float(
                    learned_charge_plan.available_battery_energy_kwh
                ),
                "learned_planning_reserve_margin_kwh": float(
                    learned_charge_plan.reserve_margin_kwh
                ),
                "learned_planning_forecast_adjustment_kwh": float(
                    learned_charge_plan.forecast_adjustment_kwh
                ),
                "learned_planning_pv_forecast_credit_kwh": float(
                    learned_charge_plan.forecast_pv_credit_kwh
                ),
                "learned_planning_required_charge_energy_kwh": float(
                    learned_charge_plan.required_charge_energy_kwh
                ),
                "learned_planning_minimum_actionable_charge_energy_kwh": float(
                    learned_charge_plan.minimum_actionable_charge_energy_kwh
                ),
                "learned_planning_effective_charge_power_w": float(
                    learned_charge_plan.effective_charge_power_w
                ),
                "learned_planning_effective_window_slots": int(
                    learned_charge_plan.effective_window_slots
                ),
                "learned_planning_effective_window_minutes": int(
                    learned_charge_plan.effective_window_minutes
                ),
                "learned_planning_deadline": self._stable_iso_minute(
                    learned_charge_plan.planning_deadline
                ),
                "learned_planning_coverage_end": self._stable_iso_minute(
                    learned_charge_plan.charge_coverage_end
                ),
                "learned_planning_deadline_reason": learned_charge_plan.deadline_reason,
                "learned_planning_optimal_charge_start": self._stable_iso_minute(
                    learned_charge_plan.optimal_charge_start
                ),
                "learned_planning_optimal_charge_end": self._stable_iso_minute(
                    learned_charge_plan.optimal_charge_end
                ),
                "learned_planning_window_score": learned_charge_plan.window_score,
                "learned_planning_enabled": bool(learned_planning_enabled),
                "learned_profile_typical_daily_consumption_kwh": float(
                    learned_profile_diagnostics.typical_daily_consumption_kwh
                ),
                "learned_profile_average_house_load_w": float(
                    learned_profile_diagnostics.average_house_load_w
                ),
                "learned_profile_current_slot_consumption_kwh": float(
                    learned_profile_diagnostics.current_slot_consumption_kwh
                ),
                "learned_profile_current_slot_average_w": float(
                    learned_profile_diagnostics.current_slot_average_w
                ),
                "learned_profile_current_slot_index": int(
                    learned_profile_diagnostics.current_slot_index
                ),
                "strategy_state": strategy_state,
                # V4.3.0-dev5.0 unified automatic-strategy context
                "automatic_strategy_active": bool(
                    automatic_strategy_context.active
                ),
                "automatic_weighting": str(
                    automatic_strategy_context.weighting
                ),
                "automatic_season_context": str(
                    automatic_strategy_context.season_context
                ),
                "automatic_pv_weight": float(
                    automatic_strategy_context.pv_weight
                ),
                "automatic_price_weight": float(
                    automatic_strategy_context.price_weight
                ),
                "automatic_reserve_weight": float(
                    automatic_strategy_context.reserve_weight
                ),
                "automatic_forecast_weight": float(
                    automatic_strategy_context.forecast_weight
                ),
                "automatic_strategy_reason": str(
                    automatic_strategy_context.reason
                ),
                "automatic_discharge_allowed": bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_discharge_allowed",
                        False,
                    )
                ),
                "automatic_discharge_reason": str(
                    automatic_strategy_context.metadata.get(
                        "automatic_discharge_reason",
                        "not_evaluated",
                    )
                ),
                "automatic_peak_reserve_allowed": bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_peak_reserve_allowed",
                        False,
                    )
                ),
                "automatic_peak_reserve_reason": str(
                    automatic_strategy_context.metadata.get(
                        "automatic_peak_reserve_reason",
                        "not_evaluated",
                    )
                ),
                "automatic_valley_charge_allowed": bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_valley_charge_allowed",
                        False,
                    )
                ),
                "automatic_valley_charge_reason": str(
                    automatic_strategy_context.metadata.get(
                        "automatic_valley_charge_reason",
                        "not_evaluated",
                    )
                ),
                "automatic_planning_allowed": bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_planning_allowed",
                        False,
                    )
                ),
                "automatic_planning_reason": str(
                    automatic_strategy_context.metadata.get(
                        "automatic_planning_reason",
                        "not_evaluated",
                    )
                ),
                "automatic_discharge_latch_reason": str(
                    self._persist.get(
                        "automatic_discharge_latch_reason",
                        "none",
                    )
                    or "none"
                ),                
                "automatic_pv_weight_reason": str(
                    automatic_strategy_context.metadata.get(
                        "pv_weight_reason",
                        "unknown",
                    )
                ),
                "automatic_price_weight_reason": str(
                    automatic_strategy_context.metadata.get(
                        "price_weight_reason",
                        "unknown",
                    )
                ),
                "automatic_reserve_weight_reason": str(
                    automatic_strategy_context.metadata.get(
                        "reserve_weight_reason",
                        "unknown",
                    )
                ),
                "automatic_forecast_weight_reason": str(
                    automatic_strategy_context.metadata.get(
                        "forecast_weight_reason",
                        "unknown",
                    )
                ),
                "visible_state": visible_state,
                "strategic_reason": strategic_reason,
                "technical_reason": technical_reason,
                "strategy_priority": strategy_priority,
                "strategy_candidate_count": strategy_candidate_count,
                "strategy_eligible_candidate_count": (
                    strategy_eligible_candidate_count
                ),
                "strategy_selected_rule": strategy_selected_rule,
                "strategy_selected_reason": strategy_selected_reason,
                "strategy_selected_state": strategy_selected_state,
                "strategy_selected_priority": strategy_selected_priority,
                "strategy_selection_override_reason": (
                    strategy_selection_override_reason
                ),
                "strategy_candidates": strategy_candidates,
                "automatic_discharge_diagnostics": (
                    self._engine.last_discharge_diagnostics
                ),
                "source_reason": source_reason,
                "source_action": source_action,
                "source_ac_mode": source_ac_mode,
                "charge_commit_active": charge_commit_active,
                "charge_commit_type": charge_commit_type,
                "charge_commit_reason": charge_commit_reason,
                "charge_commit_source_reason": charge_commit_source_reason,
                "charge_commit_target_soc": charge_commit_target_soc,
                "charge_commit_started_at": charge_commit_started_at,
                "charge_commit_valid_until": charge_commit_valid_until,
                "charge_commit_abort_reason": charge_commit_abort_reason,
                "charge_commit_requested_power_w": charge_commit_requested_power_w,
                "charge_commit_allow_pv_blend": charge_commit_allow_pv_blend,
                # V4.3.0-dev4.0 charge source allocation
                "charge_source_allocation_active": bool(
                    charge_source_allocation.active
                ),
                "charge_total_target_w": float(
                    charge_source_allocation.total_target_w
                ),
                "charge_pv_available_w": float(
                    charge_source_allocation.pv_available_w
                ),
                "charge_pv_allocated_w": float(
                    charge_source_allocation.pv_allocated_w
                ),
                "charge_native_pv_available_w": float(
                    charge_source_allocation.native_pv_available_w
                ),
                "charge_native_pv_allocated_w": float(
                    charge_source_allocation.native_pv_allocated_w
                ),
                "charge_grid_requested_w": float(
                    charge_source_allocation.grid_requested_w
                ),
                "charge_device_input_w": float(
                    charge_source_allocation.device_input_w
                ),
                "charge_unfilled_w": float(
                    charge_source_allocation.unfilled_w
                ),
                "charge_pv_share_pct": float(
                    charge_source_allocation.pv_share_pct
                ),
                "charge_grid_share_pct": float(
                    charge_source_allocation.grid_share_pct
                ),
                "charge_source_allocation_reason": str(
                    charge_source_allocation.reason
                ),
            }

            details["shadow_allocation"] = self._shadow_group_allocation(
                strategy_intent=strategy_intent,
                charge_power_w=float(in_w or 0.0),
                discharge_power_w=float(out_w or 0.0),
                soc_min=float(soc_min),
                soc_max=float(soc_max),
            )
            if isinstance(details["shadow_allocation"], dict):
                live_phase = getattr(self, "_last_group_phase_control", {})
                if live_phase.get("state") in {"active", "phase_data_or_assignment_unavailable"}:
                    details["shadow_allocation"]["phase_control"] = {
                        key: value for key, value in live_phase.items() if key != "device_phases"
                    }
            group_diagnostics = getattr(self, "_last_group_control_diagnostics", {})
            if group_diagnostics:
                grid_import, grid_export = self._get_grid()
                group_diagnostics = {
                    **group_diagnostics,
                    "grid_import_w": grid_import,
                    "grid_export_w": grid_export,
                    "grid_signed_w": (
                        grid_import - grid_export
                        if grid_import is not None and grid_export is not None else None
                    ),
                    "grid_mode": self.entities.grid_mode,
                    "grid_sources": self._group_grid_debug_sources(),
                }
            details["group_control_diagnostics"] = group_diagnostics
            details["adaptive_cell_diagnostics"] = getattr(
                self, "_adaptive_cell_diagnostics", {}
            )
            details["phase_export_limit"] = getattr(
                self, "_last_phase_export_status", {}
            )
            details["phase_export_feedback_hold"] = bool(
                regulation_power_result.metadata.get("phase_export_feedback_hold")
            )
            details["phase_export_unheld_power_w"] = regulation_power_result.metadata.get(
                "unheld_power_w"
            )
            details["phase_export_feedback_pending"] = feedback_hold.diagnostics(
                self._clock.monotonic()
            )
            details["phase_export_feedback_measured_w"] = (
                phase_cap_ac_output.value
                if phase_cap_ac_output is not None and phase_cap_ac_output.valid
                else None
            )
            details["phase_export_limit_status"] = str(
                details["phase_export_limit"].get("state") or "disabled"
            )
            details["shadow_allocation_status"] = details[
                "shadow_allocation"
            ]["status"]
            details["surplus_load_preview"] = self._surplus_load_preview()
            details["surplus_load_preview_status"] = details[
                "surplus_load_preview"
            ]["status"]

            if timing_enabled and cycle_started_monotonic is not None:
                details.update(
                    {
                        "timing_grid_event_observed_at": (
                            dt_util.as_utc(self._grid_event_observed_at).isoformat()
                            if getattr(self, "_grid_event_observed_at", None) else None
                        ),
                        "timing_device_output_observed_at": (
                            dt_util.as_utc(native_state.ac_output_power_w.observed_at).isoformat()
                            if native_state is not None
                            and native_state.ac_output_power_w.observed_at else None
                        ),
                        "timing_control_lock_wait_seconds": getattr(
                            self, "_control_lock_wait_seconds", None
                        ),
                        "timing_command_started_at": (
                            dt_util.as_utc(command_started_at).isoformat() if command_started_at else None
                        ),
                        "timing_command_completed_at": (
                            dt_util.as_utc(command_completed_at).isoformat() if command_completed_at else None
                        ),
                        "timing_cycle_observed_at": dt_util.as_utc(now).isoformat(),
                        "timing_cycle_completed_at": dt_util.as_utc(
                            self._clock.utc_now()
                        ).isoformat(),
                        "timing_cycle_duration_seconds": max(
                            0.0,
                            self._clock.monotonic() - cycle_started_monotonic,
                        ),
                        "timing_grid_acquisition_seconds": grid_acquisition_seconds,
                        "timing_grid_state_age_seconds": grid_state_age_seconds,
                        "timing_grid_source": str(self.entities.grid_mode),
                        "timing_technical_decision_seconds": (
                            technical_decision_seconds
                        ),
                        "timing_command_execution_seconds": (
                            command_execution_seconds
                        ),
                    }
                )

            def _iso_or_none(val):
                try:
                    if not val:
                        return None
                    dt = dt_util.parse_datetime(str(val))
                    return dt_util.as_utc(dt).isoformat() if dt else None
                except Exception:
                    return None

            next_action_time_state = _iso_or_none(self._persist.get("next_action_time"))

            next_action_state = (
                "charging_active"
                if self._persist.get("power_state") == "charging"
                else "discharging_active"
                if self._persist.get("power_state") == "discharging"
                else "discharge_waiting_for_import"
                if self._persist.get("power_state") == "discharge_waiting_for_import"
                else "pv_house_load_passthrough_active"
                if self._persist.get("power_state") == "passthrough"
                else "none"
            )

            await self._capture_regulation_training_sample(
                now=now,
                details=details,
                observed_charge_w=float(battery_charge_w),
                observed_discharge_w=float(battery_discharge_w),
            )
            await self._async_capture_debug_sample(now=now, details=details)

            return {
                "status": (
                    STATUS_SENSOR_INVALID
                    if strategic_reason
                    in {
                        "sensor_invalid",
                        "soc_invalid",
                        "grid_sensor_invalid",
                        "soc_limits_invalid",
                        "power_limits_invalid",
                        "cell_voltage_sensor_invalid",
                    }
                    else STATUS_OK
                ),
                "ai_status": ai_status,
                "recommendation": recommendation,
                "debug": "OK",
                **self._debug_status_data(),
                **self._training_status_data(),
                "details": details,
                "grid_power_w": grid_power_w,
                "grid_phase_a_power_w": self._shelly_phase_power_w["a"],
                "grid_phase_b_power_w": self._shelly_phase_power_w["b"],
                "grid_phase_c_power_w": self._shelly_phase_power_w["c"],
                "decision_reason": decision.reason,
                "next_action_time": next_action_time_state,
                "next_action_state": next_action_state,
                "device_profile": self.device_profile_key,
                "season_mode": (
                    "manual"
                    if ai_mode == AI_MODE_MANUAL
                    else "summer"
                    if ai_mode == AI_MODE_SUMMER
                    else self._persist.get("season_mode", "winter")
                ),
                "fault_level_status": "normal",
                "price_daily_average": daily_avg_price,
                "current_peak_threshold": current_peak_threshold,
                "current_valley_threshold": current_valley_threshold,
                "economic_discharge_threshold": economic_discharge_threshold,
                "effective_discharge_threshold": effective_discharge_threshold,
                "engine_health": engine_health,
                # V4.3.0-dev5.0 unified automatic-strategy context
                "automatic_strategy_active": bool(
                    automatic_strategy_context.active
                ),
                "automatic_weighting": str(
                    automatic_strategy_context.weighting
                ),
                "automatic_season_context": str(
                    automatic_strategy_context.season_context
                ),
                "automatic_pv_weight": float(
                    automatic_strategy_context.pv_weight
                ),
                "automatic_price_weight": float(
                    automatic_strategy_context.price_weight
                ),
                "automatic_reserve_weight": float(
                    automatic_strategy_context.reserve_weight
                ),
                "automatic_forecast_weight": float(
                    automatic_strategy_context.forecast_weight
                ),
                "automatic_strategy_reason": str(
                    automatic_strategy_context.reason
                ),
                "automatic_peak_reserve_allowed": bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_peak_reserve_allowed",
                        False,
                    )
                ),
                "automatic_peak_reserve_reason": str(
                    automatic_strategy_context.metadata.get(
                        "automatic_peak_reserve_reason",
                        "not_evaluated",
                    )
                ),
                "automatic_valley_charge_allowed": bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_valley_charge_allowed",
                        False,
                    )
                ),
                "automatic_valley_charge_reason": str(
                    automatic_strategy_context.metadata.get(
                        "automatic_valley_charge_reason",
                        "not_evaluated",
                    )
                ),
                "automatic_planning_allowed": bool(
                    automatic_strategy_context.metadata.get(
                        "automatic_planning_allowed",
                        False,
                    )
                ),
                "automatic_planning_reason": str(
                    automatic_strategy_context.metadata.get(
                        "automatic_planning_reason",
                        "not_evaluated",
                    )
                ),
                "strategy_state": strategy_state,
                "visible_state": visible_state,
                "strategic_reason": strategic_reason,
                "technical_reason": technical_reason,
                "strategy_priority": strategy_priority,
                "strategy_candidate_count": strategy_candidate_count,
                "strategy_eligible_candidate_count": (
                    strategy_eligible_candidate_count
                ),
                "strategy_selected_rule": strategy_selected_rule,
                "strategy_selected_reason": strategy_selected_reason,
                "strategy_selected_state": strategy_selected_state,
                "strategy_selected_priority": strategy_selected_priority,
                "strategy_selection_override_reason": (
                    strategy_selection_override_reason
                ),
                "strategy_candidates": strategy_candidates,
                "source_reason": source_reason,
                "source_action": source_action,
                "source_ac_mode": source_ac_mode,
                "charge_commit_active": charge_commit_active,
                "charge_commit_type": charge_commit_type,
                "charge_commit_reason": charge_commit_reason,
                "charge_commit_source_reason": charge_commit_source_reason,
                "charge_commit_target_soc": charge_commit_target_soc,
                "charge_commit_started_at": charge_commit_started_at,
                "charge_commit_valid_until": charge_commit_valid_until,
                "charge_commit_abort_reason": charge_commit_abort_reason,
                "charge_commit_requested_power_w": charge_commit_requested_power_w,
                "charge_commit_allow_pv_blend": charge_commit_allow_pv_blend,
                "charge_source_allocation_active": bool(
                    charge_source_allocation.active
                ),
                "charge_total_target_w": float(
                    charge_source_allocation.total_target_w
                ),
                "charge_pv_available_w": float(
                    charge_source_allocation.pv_available_w
                ),
                "charge_pv_allocated_w": float(
                    charge_source_allocation.pv_allocated_w
                ),
                "charge_native_pv_available_w": float(
                    charge_source_allocation.native_pv_available_w
                ),
                "charge_native_pv_allocated_w": float(
                    charge_source_allocation.native_pv_allocated_w
                ),
                "charge_grid_requested_w": float(
                    charge_source_allocation.grid_requested_w
                ),
                "charge_device_input_w": float(
                    charge_source_allocation.device_input_w
                ),
                "charge_unfilled_w": float(
                    charge_source_allocation.unfilled_w
                ),
                "charge_pv_share_pct": float(
                    charge_source_allocation.pv_share_pct
                ),
                "charge_grid_share_pct": float(
                    charge_source_allocation.grid_share_pct
                ),
                "charge_source_allocation_reason": str(
                    charge_source_allocation.reason
                ),
            }

        except Exception as err:
            raise UpdateFailed(str(err)) from err
