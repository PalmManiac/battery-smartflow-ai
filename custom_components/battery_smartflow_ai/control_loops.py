"""Independent meter contexts sharing one native transport and write lock."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any
import math

from .const import (
    CONF_BATTERY_GROUPS, CONF_ENERGY_SCOPES,
    CONF_NATIVE_ZENDURE_SELECTED_DEVICE,
)
from .energy_scopes import normalize_energy_scope_config
from .electrical_topology import normalize_electrical_topology
from .core.models import CommandExecutionResult, CommandExecutionStatus

AUTARKY_KEYS = tuple(f"autarky_{period}_pct" for period in (
    "now", "today", "week", "month", "quarter", "year",
))


def loop_autarky_unique_id(entry_id: str, group_id: str, key: str) -> str:
    """Keep every period separate without changing existing entity identities."""
    return f"battery_smartflow_ai_{entry_id}_loop_{group_id}_{key}"


def loop_autarky(data: Mapping[str, Any]) -> dict[str, float | None]:
    """Expose only valid percentages from this loop's own accumulator."""
    valid_grid = (data.get("details") or {}).get("grid_sensor_valid") is True
    result = {}
    for key in AUTARKY_KEYS:
        value = (data.get("details") or {}).get(key, data.get(key))
        result[key] = (float(value) if valid_grid and not isinstance(value, bool)
                       and isinstance(value, (int, float)) and math.isfinite(value)
                       and 0 <= value <= 100 else None)
    return result


def loop_event_entities(loop: ControlLoop, groups: Mapping[str, Any]) -> tuple[str, ...]:
    """Include the loop's meters and beta4 phase-limit/phase-control sources."""
    return tuple(dict.fromkeys((
        *_meter_entities(loop.scope),
        *(limit["power_entity"] for limit in loop.scope.get("phase_export_limits", ())
          if limit.get("enabled", True) and limit.get("power_entity")),
        *(entity for entity in groups.get(loop.group_id, {}).get("phase_entities", {}).values()
          if entity),
    )))


def loop_house_load_unique_id(entry_id: str, group_id: str) -> str:
    """Keep the entity identity stable when a group is renamed or reordered."""
    return f"battery_smartflow_ai_{entry_id}_loop_{group_id}_house_load"


def loop_house_load(data: Mapping[str, Any]) -> float | None:
    """Use this loop's computed house load only with a valid grid reading."""
    details = data.get("details") or {}
    if details.get("grid_sensor_valid") is not True:
        return None
    value = details.get("house_load", data.get("house_load"))
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value >= 0 else None


def house_load_row(data: Mapping[str, Any] | None, group_id: str) -> dict[str, Any]:
    """Read exactly one loop; never fall back to another group's value."""
    return next((row for row in ((data or {}).get("details") or {}).get("control_loops", ())
                 if row.get("group_id") == group_id), {})


@dataclass(frozen=True)
class ControlLoop:
    group_id: str
    name: str
    members: tuple[str, ...]
    selected_device: str
    scope: dict[str, Any]
    enabled: bool
    error: str | None = None


def configured_control_loops(entry: Any) -> tuple[ControlLoop, ...]:
    """Fail closed on overlapping ownership or ambiguous meter assignments."""
    options = getattr(entry, "options", {})
    raw = options.get(CONF_BATTERY_GROUPS, {})
    groups = raw.get("groups", {}) if isinstance(raw, Mapping) else {}
    if not isinstance(groups, Mapping):
        return ()
    try:
        scopes = normalize_energy_scope_config(
            options.get(CONF_ENERGY_SCOPES)
        )["scopes"]
    except (TypeError, ValueError):
        scopes = {}
    selected = options.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE)
    loops = []
    for group_id, group in groups.items():
        if not isinstance(group, Mapping):
            continue
        raw_members = group.get("members", ())
        members = tuple(dict.fromkeys(
            item for item in (raw_members if isinstance(raw_members, (list, tuple)) else ())
            if isinstance(item, str) and item
        ))
        if not members:
            continue
        assigned = [s for s in scopes.values() if group_id in s["group_ids"]]
        scope = assigned[0] if len(assigned) == 1 else {}
        error = None
        if len(assigned) != 1 or scope.get("group_ids") != [group_id]:
            error = "control_loop_scope_ambiguous"
        elif scope.get("grid_mode") not in {"signed", "split"}:
            error = "control_loop_meter_missing"
        elif not _meter_entities(scope):
            error = "control_loop_meter_missing"
        loops.append(ControlLoop(
            str(group_id), str(group.get("name") or group_id), members,
            selected if selected in members else members[0], scope,
            group.get("control_enabled") is True, error,
        ))
    # Sharing a meter requires a joint allocator, not independent controllers.
    errors = {}
    try:
        topology = normalize_electrical_topology(options.get("electrical_topology"))
        connections = [c for c in topology["connections"] if c["kind"] == "grid"]
    except (TypeError, ValueError):
        topology = {"circuits": {}}
        connections = []
    circuits_by_group = {}
    for loop in loops:
        connected = {c["device_id"] for c in connections}
        if not set(loop.members).issubset(connected):
            errors[loop.group_id] = "group_electrical_topology_incomplete"
        circuits_by_group[loop.group_id] = {
            c["circuit_id"] for c in connections if c["device_id"] in loop.members
        }
        # Independent allocators cannot enforce a shared upstream circuit cap.
        # Treat ancestors as shared resources too, until a joint allocator exists.
        for circuit_id in tuple(circuits_by_group[loop.group_id]):
            parent_id = topology["circuits"][circuit_id]["parent_circuit_id"]
            while parent_id:
                circuits_by_group[loop.group_id].add(parent_id)
                parent_id = topology["circuits"][parent_id]["parent_circuit_id"]
    for i, first in enumerate(loops):
        first_meters = set(_meter_entities(first.scope))
        for second in loops[i + 1:]:
            if set(first.members).intersection(second.members):
                errors[first.group_id] = errors[second.group_id] = "control_loop_device_conflict"
            if first_meters.intersection(_meter_entities(second.scope)):
                errors[first.group_id] = errors[second.group_id] = "control_loop_meter_conflict"
            if circuits_by_group[first.group_id].intersection(circuits_by_group[second.group_id]):
                errors.setdefault(first.group_id, "control_loop_circuit_conflict")
                errors.setdefault(second.group_id, "control_loop_circuit_conflict")
    return tuple(ControlLoop(
        item.group_id, item.name, item.members, item.selected_device,
        item.scope, item.enabled, item.error or errors.get(item.group_id),
    ) for item in loops)


def _meter_entities(scope: Mapping) -> tuple[str, ...]:
    return tuple(entity for key in (
        "grid_power_entities", "grid_phase_power_entities",
        "grid_import_entities", "grid_export_entities",
    ) for entity in scope.get(key, ()))


def scoped_entry(entry: Any, loop: ControlLoop, *, secondary: bool) -> Any:
    """Virtual coordinator input; never registered as another HA config entry."""
    options = deepcopy(dict(entry.options))
    data = dict(entry.data)
    options[CONF_NATIVE_ZENDURE_SELECTED_DEVICE] = loop.selected_device
    if secondary:
        # Consumer ownership remains with the original coordinator.
        options["surplus_loads"] = []
        options["surplus_loads_enabled"] = False
        options["external_cooling"] = {}
        # Entry-wide legacy sources belong to the primary loop. Secondary
        # inputs come from their EnergyScope or their own native device.
        from .const import (
            CONF_ADDITIONAL_BATTERY_CHARGE_ENTITY, CONF_ADDITIONAL_BATTERY_DISCHARGE_ENTITY,
            CONF_OFFGRID_POWER_ENTITY, CONF_OFFGRID_MODE_ENTITY,
            CONF_PV_ENTITY, CONF_NATIVE_PV_ENTITY, CONF_PV_FORECAST_TODAY_ENTITY,
            CONF_PV_FORECAST_TOMORROW_ENTITY, CONF_PRICE_NOW_ENTITY,
            CONF_PRICE_EXPORT_ENTITY, CONF_DYNAMIC_FEED_IN_PRICE_ENTITY,
            CONF_BATTERY_AC_POWER_ENTITY, CONF_PV_FORECAST_CONFIG_ENTRIES,
        )
        for key in (
            CONF_ADDITIONAL_BATTERY_CHARGE_ENTITY, CONF_ADDITIONAL_BATTERY_DISCHARGE_ENTITY,
            CONF_OFFGRID_POWER_ENTITY, CONF_OFFGRID_MODE_ENTITY,
            CONF_PV_ENTITY, CONF_NATIVE_PV_ENTITY, CONF_PV_FORECAST_TODAY_ENTITY,
            CONF_PV_FORECAST_TOMORROW_ENTITY, CONF_PRICE_NOW_ENTITY,
            CONF_PRICE_EXPORT_ENTITY, CONF_DYNAMIC_FEED_IN_PRICE_ENTITY,
            CONF_BATTERY_AC_POWER_ENTITY, CONF_PV_FORECAST_CONFIG_ENTRIES,
        ):
            data.pop(key, None)
            options.pop(key, None)
    return SimpleNamespace(
        entry_id=f"{entry.entry_id}_loop_{loop.group_id}" if secondary else entry.entry_id,
        title=loop.name, data=data, options=options,
    )


class GroupNativeView:
    """Read/command scope only: owns no session, socket, timer or write lock."""

    def __init__(self, shared: Any, loop: ControlLoop, *, primary: bool) -> None:
        self.shared = shared
        self.loop = loop
        self.primary = primary
        self._baseline_consumed = False

    def __getattr__(self, name: str) -> Any:
        return getattr(self.shared, name)

    @property
    def selected_device_id(self):
        return self.loop.selected_device

    @property
    def control_enabled(self):
        return bool(self.shared.control_enabled and self.loop.enabled and not self.loop.error)

    @property
    def discovered_device_ids(self):
        return tuple(sorted(set(self.shared.discovered_device_ids).intersection(self.loop.members)))

    def fresh_device_state_map(self):
        return {key: value for key, value in self.shared.fresh_device_state_map().items()
                if key in self.loop.members}

    def fresh_device_states(self):
        states = self.fresh_device_state_map()
        return tuple(states[key] for key in self.loop.members) if len(states) == len(self.loop.members) else ()

    def selected_device_state(self):
        return self.fresh_device_state_map().get(self.selected_device_id)

    def selected_capacity(self):
        return self.shared.capacity_for(self.selected_device_id)

    def regulation_training_context(self):
        return self.shared.regulation_training_context(device_id=self.selected_device_id)

    async def async_refresh_selected_zensdk_state(self):
        if not self.control_enabled:
            return False
        return await self.shared.async_refresh_selected_zensdk_state(device_id=self.selected_device_id)

    def cell_voltage_minimum_by_device(self):
        return {key: value for key, value in self.shared.cell_voltage_minimum_by_device().items()
                if key in self.loop.members}

    def shadow_allocation_snapshots(self, **kwargs):
        return tuple(item for item in self.shared.shadow_allocation_snapshots(**kwargs)
                     if item["device_id"] in self.loop.members)

    def full_charge_maintenance_input(self, **kwargs):
        target = kwargs.pop("device_id", None) or self.selected_device_id
        if target not in self.loop.members:
            return None
        # Maintenance is also disabled when either control switch is off.
        kwargs["automation_allowed"] = bool(kwargs.get("automation_allowed", True) and self.control_enabled)
        return self.shared.full_charge_maintenance_input(device_id=target, **kwargs)

    def observe_command_effectiveness(self, **kwargs):
        return self.shared.observe_command_effectiveness(device_id=self.selected_device_id, **kwargs)

    def consume_control_baseline(self):
        if self._baseline_consumed or not self.control_enabled:
            return None
        state = self.selected_device_state()
        if state is None:
            return None
        mode, input_w, output_w = state.mode, state.setpoints.input_limit_w, state.setpoints.output_limit_w
        if not all(item.valid for item in (mode, input_w, output_w)):
            return None
        self._baseline_consumed = True
        if str(mode.value) in {"charge", "input"}:
            return ("input", int(max(0, input_w.value)), 0)
        if str(mode.value) in {"discharge", "output"}:
            return ("output", 0, int(max(0, output_w.value)))
        return ("idle", 0, 0)

    def restore_statistics(self, values):
        if self.primary:
            self.shared.restore_statistics(values)

    def statistics_state(self):
        return self.shared.statistics_state() if self.primary else {}

    async def async_execute_device_command(self, command, *, device_id=None):
        target = device_id or self.selected_device_id
        if not self.control_enabled or target not in self.loop.members:
            return CommandExecutionResult(
                status=CommandExecutionStatus.SKIPPED,
                reason=self.loop.error or ("control_loop_disabled" if not self.control_enabled else "control_loop_wrong_device"),
            )
        return await self.shared.async_execute_device_command(command, device_id=target)
