"""Build V4.4.0 debug samples from existing coordinator diagnostics."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Mapping

from .debug_package import DebugSample, redact_secrets


_RAW_VALUE_KEYS = (
    "soc",
    "soc_source",
    "soc_sensor_gap_fallback",
    "soc_sensor_gap_age_seconds",
    "soc_sensor_gap_grace_seconds",
    "soc_cached_value_pct",
    "pv_w",
    "pv_sensor_valid",
    "pv_measurement_source",
    "pv_partial_w",
    "pv_source_readings",
    "native_pv_w",
    "native_pv_configured",
    "native_pv_sensor_valid",
    "deficit",
    "surplus",
    "grid_sensor_configured",
    "grid_sensor_valid",
    "house_load",
    "battery_ac_power_raw",
    "battery_ac_power_sensor_valid",
    "battery_charge_w_est",
    "battery_discharge_w_est",
    "max_charge",
    "max_ac_input",
    "configured_ac_charge_limit",
    "max_battery_charge_limit",
    "max_discharge",
    "soc_limit",
    "soc_limits_valid",
    "power_limits_valid",
    "additional_battery_charge_w",
    "additional_battery_charge_source_managed_group",
    "additional_battery_discharge_source_managed_group",
    "additional_battery_charge_matches_group_output",
    "additional_battery_discharge_w",
    "additional_battery_discharge_active",
    "offgrid_power_w",
    "offgrid_power_raw_w",
    "offgrid_mode",
    "offgrid_mode_raw",
    "cell_voltage_protection_enabled",
    "configured_lowest_cell_voltage_sensor_count",
    "global_lowest_cell_voltage",
    "cell_voltage_status",
    "cell_voltage_discharge_blocked",
    "cell_voltage_emergency_active",
)

_PRICE_KEYS = (
    "price_now",
    "import_price_forecast_trace",
    "feed_in_tariff",
    "pv_opportunity_price",
    "avg_charge_price",
    "economics_average_battery_charge_price",
    "economic_discharge_threshold",
    "effective_discharge_threshold",
    "current_peak_threshold",
    "current_valley_threshold",
    "charge_price_applied",
    "charge_source",
    "charge_grid_part_w",
    "charge_pv_part_w",
)

_STRATEGY_KEYS = (
    "ai_mode",
    "season_mode",
    "manual_action",
    "decision_action",
    "decision_reason",
    "charge_strategy",
    "strategy_state",
)

_TIMING_KEYS = (
    "timing_grid_event_observed_at",
    "timing_device_output_observed_at",
    "timing_control_lock_wait_seconds",
    "timing_command_started_at",
    "timing_command_completed_at",
    "timing_cycle_observed_at",
    "timing_cycle_completed_at",
    "timing_cycle_duration_seconds",
    "timing_grid_acquisition_seconds",
    "timing_grid_state_age_seconds",
    "timing_grid_source",
    "timing_technical_decision_seconds",
    "timing_command_execution_seconds",
)


def _selected(source: Mapping[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    """Copy only keys that are actually present in the source mapping."""

    return {key: source[key] for key in keys if key in source}


def _prefixed(
    source: Mapping[str, Any],
    prefix: str,
    *,
    exclude_prefixes: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Copy a diagnostic namespace and remove its redundant prefix."""

    return {
        key.removeprefix(prefix): value
        for key, value in source.items()
        if key.startswith(prefix)
        and not any(key.startswith(excluded) for excluded in exclude_prefixes)
    }


def build_entity_diagnostics(
    configured_entities: Mapping[str, Any] | None,
    entity_availability: Mapping[str, bool | None] | None,
    *,
    compact: bool = False,
) -> dict[str, dict[str, Any]]:
    """Describe configured, optional and unavailable entities explicitly."""

    configured_entities = configured_entities or {}
    entity_availability = entity_availability or {}
    result: dict[str, dict[str, Any]] = {}
    for role, entity_id in configured_entities.items():
        configured = bool(entity_id)
        available = entity_availability.get(role) if configured else None
        if not configured:
            status = "not_configured"
        elif available is True:
            status = "available"
        elif available is False:
            status = "unavailable"
        else:
            status = "unknown"
        diagnostic = {
            "configured": configured,
            "available": available,
            "status": status,
        }
        if not compact:
            diagnostic["entity_id"] = entity_id
        # Configured and available is the normal case and already documented
        # once in config.configured_entities. Per-sample data only needs to
        # retain exceptions and transitions away from that state.
        if not compact or status in {"unavailable", "unknown"}:
            result[str(role)] = diagnostic
    return redact_secrets(result)


def configured_entity_availability(
    configured_entities: Mapping[str, Any] | None,
    state_getter: Callable[[str], Any],
) -> dict[str, bool | None]:
    """Read availability only for actual Home Assistant entity IDs.

    Debug configuration also contains structured source selections such as the
    list of Energy dashboard forecast config entries. Those values describe a
    provider, not an entity, and must never be passed to ``hass.states.get``.
    """

    return {
        str(role): (
            state_getter(entity_id) is not None
            if isinstance(entity_id, str) and bool(entity_id)
            else None
        )
        for role, entity_id in (configured_entities or {}).items()
    }


def configured_entity_snapshot(
    configured_entities: Mapping[str, Any] | None,
    state_getter: Callable[[str], Any],
) -> dict[str, dict[str, Any]]:
    """Capture configured HA states and safe metadata without entity IDs."""

    result: dict[str, dict[str, Any]] = {}
    safe_attributes = (
        "device_class",
        "state_class",
        "unit_of_measurement",
        "suggested_display_precision",
    )
    for role, entity_id in (configured_entities or {}).items():
        if not isinstance(entity_id, str) or not entity_id:
            continue
        state = state_getter(entity_id)
        if state is None:
            result[str(role)] = {"status": "missing"}
            continue
        state_value = getattr(state, "state", None)
        attributes = getattr(state, "attributes", {})
        metadata = {
            key: attributes[key]
            for key in safe_attributes
            if isinstance(attributes, Mapping) and key in attributes
        }
        snapshot: dict[str, Any] = {
            "status": (
                "unknown"
                if state_value is None
                else "available"
                if state_value not in {"unknown", "unavailable"}
                else str(state_value)
            ),
            "state": str(state_value)[:256] if state_value is not None else None,
            "attributes": metadata,
        }
        for attr_name in ("last_changed", "last_updated"):
            timestamp = getattr(state, attr_name, None)
            if timestamp is not None:
                snapshot[attr_name] = timestamp
        result[str(role)] = snapshot
    return redact_secrets(result)


def build_debug_sample(
    *,
    timestamp: datetime,
    details: Mapping[str, Any],
    configured_entities: Mapping[str, Any] | None = None,
    entity_availability: Mapping[str, bool | None] | None = None,
    entity_snapshot: Mapping[str, Any] | None = None,
    native_state: Mapping[str, Any] | None = None,
) -> DebugSample:
    """Group existing coordinator diagnostics into one schema-v1 sample.

    Missing values remain missing instead of receiving invented defaults.  This
    preserves the distinction between a measured zero and unavailable data.
    """

    raw_values = _selected(details, _RAW_VALUE_KEYS)
    raw_values["entities"] = build_entity_diagnostics(
        configured_entities,
        entity_availability,
        compact=True,
    )
    raw_values["entity_states"] = dict(entity_snapshot or {})
    forecast_entries = (configured_entities or {}).get("pv_forecast_config_entries")
    if isinstance(forecast_entries, (list, tuple)):
        status = details.get("forecast_status", "unknown") if forecast_entries else "not_configured"
        source_diagnostic = {
            "kind": "config_entries", "count": len(forecast_entries), "status": status,
        }
        raw_values["entities"]["pv_forecast_config_entries"] = {
            "configured": bool(forecast_entries),
            "available": status == "available" if forecast_entries else None,
            **source_diagnostic,
        }
        raw_values["entity_states"]["pv_forecast_config_entries"] = source_diagnostic

    strategy = _selected(details, _STRATEGY_KEYS)
    strategy["automatic"] = _prefixed(details, "automatic_")
    strategy["intent"] = _prefixed(details, "regulation_strategy_")
    strategy["charge_source_allocation"] = {
        **_prefixed(details, "charge_source_allocation_"),
        **_selected(
            details,
            (
                "charge_total_target_w",
                "charge_pv_available_w",
                "charge_pv_allocated_w",
                "charge_native_pv_available_w",
                "charge_native_pv_allocated_w",
                "charge_grid_requested_w",
                "charge_device_input_w",
                "charge_unfilled_w",
                "charge_pv_share_pct",
                "charge_grid_share_pct",
            ),
        ),
    }

    regulation = _prefixed(
        details,
        "regulation_",
        exclude_prefixes=(
            "regulation_command_",
            "regulation_strategy_",
            "regulation_profile_",
        ),
    )

    planning = {
        "learned": _prefixed(details, "learned_planning_"),
        "forecast": _prefixed(details, "forecast_"),
        "charge_commit": _prefixed(details, "charge_commit_"),
        "full_charge_maintenance": _prefixed(
            details, "full_charge_maintenance_"
        ),
    }
    if "pv_outlook" in details:
        planning["forecast"]["pv_outlook"] = details["pv_outlook"]

    command = {
        "requested": _selected(details, ("set_mode", "set_input_w", "set_output_w")),
        "regulation": _prefixed(details, "regulation_command_"),
        "mode_write": _prefixed(details, "mode_write_"),
        "input_write": _prefixed(details, "input_write_"),
        "output_write": _prefixed(details, "output_write_"),
        "effectiveness": _prefixed(details, "command_effectiveness_"),
    }
    safe_idle_event = details.get("safe_idle_event")
    if isinstance(safe_idle_event, Mapping):
        command["safe_idle"] = safe_idle_event
    timing = _selected(details, _TIMING_KEYS)
    timing = {
        key.removeprefix("timing_"): value
        for key, value in timing.items()
    }

    additional = {
        key: value
        for key, value in details.items()
        if key not in _RAW_VALUE_KEYS
        and key not in _PRICE_KEYS
        and key not in _STRATEGY_KEYS
        and key not in _TIMING_KEYS
        and key
        not in {
            "set_mode",
            "set_input_w",
            "set_output_w",
            "pv_outlook",
            "safe_idle_event",
        }
        and not key.startswith((
            "automatic_", "regulation_", "charge_source_allocation_",
            "learned_planning_", "forecast_", "charge_commit_",
            "full_charge_maintenance_", "mode_write_", "input_write_",
            "output_write_", "command_effectiveness_",
        ))
    }

    return DebugSample(
        timestamp=timestamp,
        strategy=strategy,
        regulation=regulation,
        raw_values=raw_values,
        prices=_selected(details, _PRICE_KEYS),
        planning=planning,
        command=command,
        timing=timing,
        additional=additional,
        native_state=dict(native_state or {}),
    ).redacted_copy()
