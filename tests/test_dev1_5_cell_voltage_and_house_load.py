from __future__ import annotations

import sys
from types import ModuleType

from support import bootstrap

bootstrap()

ha_helpers = ModuleType("homeassistant.helpers")
ha_helpers.__path__ = []
ha_entity_registry = ModuleType("homeassistant.helpers.entity_registry")
ha_entity_registry.async_get = lambda _hass: None
ha_helpers.entity_registry = ha_entity_registry
sys.modules.setdefault("homeassistant.helpers.entity_registry", ha_entity_registry)
sys.modules.setdefault("homeassistant.helpers", ha_helpers)
ha_event = ModuleType("homeassistant.helpers.event")
ha_event.async_call_later = lambda *_args, **_kwargs: None
ha_event.async_track_state_change_event = lambda *_args, **_kwargs: None
ha_event.async_track_time_interval = lambda *_args, **_kwargs: None
sys.modules.setdefault("homeassistant.helpers.event", ha_event)
ha_storage = ModuleType("homeassistant.helpers.storage")


class _Store:
    def __init__(self, *_args, **_kwargs):
        pass


ha_storage.Store = _Store
sys.modules.setdefault("homeassistant.helpers.storage", ha_storage)
ha_coordinator = ModuleType("homeassistant.helpers.update_coordinator")


class _DataUpdateCoordinator:
    @classmethod
    def __class_getitem__(cls, _item):
        return cls

    def __init__(self, *_args, **_kwargs):
        pass


class _UpdateFailed(Exception):
    pass


ha_coordinator.DataUpdateCoordinator = _DataUpdateCoordinator
ha_coordinator.UpdateFailed = _UpdateFailed
sys.modules.setdefault("homeassistant.helpers.update_coordinator", ha_coordinator)
ha_aiohttp = ModuleType("homeassistant.helpers.aiohttp_client")
ha_aiohttp.async_get_clientsession = lambda *_args, **_kwargs: None
sys.modules.setdefault("homeassistant.helpers.aiohttp_client", ha_aiohttp)

from types import SimpleNamespace
from datetime import datetime, timedelta, timezone

from custom_components.battery_smartflow_ai.const import (
    CONF_CELL_VOLTAGE_PROTECTION_ENABLED,
    CONF_EXPERT_MODE_ENABLED,
)
from custom_components.battery_smartflow_ai.coordinator import (
    ZendureSmartFlowCoordinator,
    _native_battery_power_sample,
    _native_battery_power_totals,
)

# The coordinator only needs the Store adapter as a type here. Let the store
# contract tests install their own controllable FakeHAStore implementation.
sys.modules.pop("custom_components.battery_smartflow_ai.adapters.home_assistant.state_store", None)
sys.modules.pop("homeassistant.helpers.storage", None)
from custom_components.battery_smartflow_ai.core.models.states import (
    MeasuredValue,
    ValueValidity,
)


def _device_state(charge: float | None, discharge: float | None):
    def measured(value):
        return (
            MeasuredValue.available(value)
            if value is not None
            else MeasuredValue.absent(ValueValidity.MISSING)
        )

    return SimpleNamespace(
        charge_power_w=measured(charge),
        discharge_power_w=measured(discharge),
    )


def test_native_battery_power_totals_sum_all_systems() -> None:
    states = (
        _device_state(2400.0, 0.0),
        _device_state(2399.0, 0.0),
        _device_state(2399.0, 0.0),
    )

    totals = _native_battery_power_totals(states)
    assert totals is not None
    assert totals == (7198.0, 0.0)
    assert round(max(0.0, 7545.9 + 364.8 + totals[1] - totals[0]), 0) == 713


def test_native_battery_power_totals_require_complete_system_readings() -> None:
    states = (
        _device_state(2400.0, 0.0),
        _device_state(2399.0, 0.0),
        _device_state(None, None),
    )

    assert _native_battery_power_totals(states) is None


def test_native_power_uses_discharge_when_inactive_charge_is_stale() -> None:
    state = _device_state(None, 750.0)
    assert _native_battery_power_sample(
        state.charge_power_w, state.discharge_power_w
    ) == (0.0, 750.0)


def test_native_power_uses_charge_when_inactive_discharge_is_stale() -> None:
    state = _device_state(800.0, None)
    assert _native_battery_power_sample(
        state.charge_power_w, state.discharge_power_w
    ) == (800.0, 0.0)


def test_native_power_requires_valid_direction_when_both_are_idle_or_stale() -> None:
    state = _device_state(0.0, None)
    assert _native_battery_power_sample(
        state.charge_power_w, state.discharge_power_w
    ) is None


def test_native_cell_voltage_measurements_include_all_systems_when_protection_off() -> None:
    coordinator = ZendureSmartFlowCoordinator.__new__(ZendureSmartFlowCoordinator)
    states = {
        "system-a": SimpleNamespace(
            packs=(SimpleNamespace(cell_min_v=MeasuredValue.available(3.09)),)
        ),
        "system-b": SimpleNamespace(
            packs=(SimpleNamespace(cell_min_v=MeasuredValue.available(3.02)),)
        ),
    }
    coordinator.entry = SimpleNamespace(
        options={
            CONF_EXPERT_MODE_ENABLED: True,
            CONF_CELL_VOLTAGE_PROTECTION_ENABLED: False,
        },
        data={"connection_type": "native"},
    )
    coordinator.entities = SimpleNamespace(lowest_cell_voltage_entities=())
    coordinator.native_zendure = SimpleNamespace(
        control_enabled=False,
        fresh_device_state_map=lambda: states,
        cell_voltage_minimum_by_device=lambda: {
            "system-a": 3.09,
            "system-b": 3.02,
        },
    )

    assert coordinator._get_lowest_cell_voltage_values() == [3.09, 3.02]


def test_cell_voltage_emergency_latches_are_independent_per_system() -> None:
    now = datetime(2026, 10, 21, tzinfo=timezone.utc)
    coordinator = ZendureSmartFlowCoordinator.__new__(ZendureSmartFlowCoordinator)
    coordinator._persist = {"cell_voltage_emergency_devices": {}}
    coordinator._clock = SimpleNamespace(utc_now=lambda: now)
    coordinator._cell_voltage_protection_enabled = lambda: True
    coordinator._get_setting = lambda _key, default: default

    first = coordinator._update_per_device_cell_voltage_emergencies(
        {"system-a": 3.05, "system-b": 3.25}
    )
    assert first == {"system-a": True, "system-b": False}

    coordinator._clock = SimpleNamespace(
        utc_now=lambda: now + timedelta(minutes=21)
    )
    second = coordinator._update_per_device_cell_voltage_emergencies(
        {"system-a": 3.18, "system-b": 3.25}
    )
    assert second == {"system-a": False, "system-b": False}


def test_group_charge_ceiling_excludes_members_at_maximum_soc() -> None:
    coordinator = ZendureSmartFlowCoordinator.__new__(ZendureSmartFlowCoordinator)
    coordinator.entry = SimpleNamespace(options={
        "battery_groups": {"version": 1, "groups": {
            "home": {
                "name": "Home",
                "members": ["sf800-a", "sf800-b", "sf2400"],
                "control_enabled": True,
            },
        }},
    })
    snapshots = [
        {"device_id": "sf800-a", "soc_pct": 100, "maximum_soc_pct": 100, "max_charge_w": 1000},
        {"device_id": "sf800-b", "soc_pct": 100, "maximum_soc_pct": 100, "max_charge_w": 1000},
        {"device_id": "sf2400", "soc_pct": 81, "maximum_soc_pct": 100, "max_charge_w": 2400},
    ]
    runtime = SimpleNamespace(
        control_enabled=True,
        selected_device_id="sf2400",
        shadow_allocation_snapshots=lambda **_kwargs: snapshots,
    )

    assert coordinator._native_group_max_input_w(
        runtime,
        selected_max_input_w=2400,
        reserve_soc_pct=5,
        maximum_soc_pct=100,
    ) == 2400


def test_group_discharge_ceiling_sums_member_limits_without_raising_device_limit() -> None:
    coordinator = ZendureSmartFlowCoordinator.__new__(ZendureSmartFlowCoordinator)
    coordinator.entry = SimpleNamespace(options={
        "battery_groups": {"version": 1, "groups": {
            "home": {
                "name": "Home",
                "members": ["hyper-a", "hyper-b"],
                "control_enabled": True,
            },
        }},
    })
    runtime = SimpleNamespace(
        control_enabled=True,
        selected_device_id="hyper-a",
        shadow_allocation_snapshots=lambda **_kwargs: [
            {"device_id": "hyper-a", "max_discharge_w": 1200},
            {"device_id": "hyper-b", "max_discharge_w": 1200},
        ],
    )

    assert coordinator._native_group_max_output_w(
        runtime,
        selected_max_output_w=1200,
        reserve_soc_pct=5,
        maximum_soc_pct=100,
    ) == 2400


def test_native_pv_group_uses_all_members_and_pauses_on_missing_reading() -> None:
    coordinator = ZendureSmartFlowCoordinator.__new__(ZendureSmartFlowCoordinator)
    coordinator.entry = SimpleNamespace(options={
        "battery_groups": {"version": 1, "groups": {
            "home": {"name": "Home", "members": ["a", "b"], "control_enabled": True},
        }},
    })
    states = {
        "a": SimpleNamespace(pv_power_w=MeasuredValue.available(400)),
        "b": SimpleNamespace(pv_power_w=MeasuredValue.available(60)),
    }
    runtime = SimpleNamespace(
        control_enabled=True, selected_device_id="a",
        fresh_device_state_map=lambda: states,
    )
    coordinator.native_zendure = runtime
    assert coordinator._native_group_pv_power(productive_only=True) == (True, 460)
    states.pop("b")
    assert coordinator._native_group_pv_power(productive_only=True) == (True, None)
    runtime.control_enabled = False
    assert coordinator._native_group_pv_power(productive_only=True) == (False, None)


def test_native_pv_group_commands_are_bounded_by_each_system() -> None:
    from custom_components.battery_smartflow_ai.core.models.regulation import DeviceCommand

    coordinator = ZendureSmartFlowCoordinator.__new__(ZendureSmartFlowCoordinator)
    coordinator._persist = {}
    coordinator.entry = SimpleNamespace(options={
        "battery_groups": {"version": 1, "groups": {
            "home": {"name": "Home", "members": ["a", "b"], "control_enabled": True},
        }},
        "electrical_topology": {
            "version": 1,
            "circuits": {"c": {"name": "Circuit", "max_power_w": 1600}},
            "connections": [
                {"id": device, "device_id": device, "output_id": "ac",
                 "kind": "grid", "circuit_id": "c"}
                for device in ("a", "b")
            ],
        },
    })
    coordinator._selected_energy_scope = lambda _entry: {
        "group_ids": ["home"], "grid_mode": "signed",
    }
    coordinator._get_setting = lambda _key, default: default
    states = {
        "a": SimpleNamespace(pv_power_w=MeasuredValue.available(400)),
        "b": SimpleNamespace(pv_power_w=MeasuredValue.available(60)),
    }
    snapshots = [
        {"device_id": device, "name": device, "available": True, "configured": True,
         "supported": True, "supports_native_pv_passthrough": True,
         "hems_blocked": False, "protected": False, "soc_pct": 80,
         "reserve_soc_pct": 10, "maximum_soc_pct": 100, "capacity_kwh": 3,
         "max_discharge_w": 800}
        for device in ("a", "b")
    ]
    runtime = SimpleNamespace(
        selected_device_id="a", fresh_device_state_map=lambda: states,
        shadow_allocation_snapshots=lambda **_kwargs: snapshots,
    )
    intent = SimpleNamespace(
        intent="passthrough", metadata={"pv_houseload_passthrough_native_pv_source": True}
    )
    command = DeviceCommand(ac_mode="output", output_limit_w=460)
    status, targets = coordinator._productive_group_targets(
        command, runtime, strategy_intent=intent
    )
    assert status == "group_native_pv_passthrough"
    assert targets["a"].output_limit_w == 400
    assert targets["b"].output_limit_w == 60
    states.pop("b")
    assert coordinator._productive_group_targets(
        command, runtime, strategy_intent=intent
    ) == ("group_native_pv_unavailable", None)

def test_adaptive_group_ceiling_is_limited_per_system() -> None:
    from datetime import datetime, timezone

    coordinator = ZendureSmartFlowCoordinator.__new__(ZendureSmartFlowCoordinator)
    coordinator.entry = SimpleNamespace(options={
        "expert_mode_enabled": True, "cell_voltage_protection_enabled": True,
        "adaptive_cell_protection": True,
        "battery_groups": {"version": 1, "groups": {
            "home": {"name": "Home", "members": ["a", "b"], "control_enabled": True},
        }},
    })
    now = datetime.now(timezone.utc)
    coordinator._clock = SimpleNamespace(utc_now=lambda: now)
    coordinator._persist = {"adaptive_cell_records": {"a": {"floor": 30}}}
    coordinator._adaptive_cell_samples = {
        "a": {"soc": 30, "soc_at": now.timestamp(), "cell_v": 3.3, "cell_at": now.timestamp()},
        "b": {"soc": 60, "soc_at": now.timestamp(), "cell_v": 3.3, "cell_at": now.timestamp()},
    }
    coordinator.runtime_mode = {"ai_mode": "automatic"}
    runtime = SimpleNamespace(
        control_enabled=True, selected_device_id="a",
        shadow_allocation_snapshots=lambda **_: [
            {"device_id": "a", "max_discharge_w": 800},
            {"device_id": "b", "max_discharge_w": 800},
        ],
    )
    coordinator.native_zendure = runtime
    assert coordinator._native_group_max_output_w(
        runtime, selected_max_output_w=800, reserve_soc_pct=10, maximum_soc_pct=100,
    ) == 800
