"""Beta4 ownership, urgent phase reads and independent autarky displays."""

import ast
import asyncio
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

from support import bootstrap
bootstrap()

from test_control_loops import entry, Shared, command
from custom_components.battery_smartflow_ai.control_loops import (
    AUTARKY_KEYS, GroupNativeView, configured_control_loops, loop_autarky,
    loop_autarky_unique_id, loop_event_entities, scoped_entry,
)
from custom_components.battery_smartflow_ai import const


def test_shared_ancestor_fails_closed_even_with_separate_leaf_circuits():
    original = entry(True)
    topology = original.options["electrical_topology"]
    topology["circuits"]["shared"] = {"name": "Common supply", "max_power_w": 2000}
    for group in ("house", "garden"):
        topology["circuits"][group]["parent_circuit_id"] = "shared"
    loops = configured_control_loops(original)
    assert all(loop.error == "control_loop_circuit_conflict" for loop in loops)
    shared = Shared()
    for loop in loops:
        assert asyncio.run(GroupNativeView(shared, loop, primary=False).
                           async_execute_device_command(command())).reason == "control_loop_circuit_conflict"
    assert not shared.writes


def test_secondary_does_not_inherit_primary_meter_price_forecast_or_fan_settings():
    original = entry()
    keys = (const.CONF_PRICE_NOW_ENTITY, const.CONF_PRICE_EXPORT_ENTITY,
            const.CONF_OFFGRID_POWER_ENTITY, const.CONF_ADDITIONAL_BATTERY_CHARGE_ENTITY,
            const.CONF_PV_FORECAST_CONFIG_ENTRIES, const.CONF_BATTERY_AC_POWER_ENTITY)
    original.data.update({key: "sensor.primary_only" for key in keys})
    original.options.update({key: "sensor.primary_only" for key in keys})
    original.options["external_cooling"] = {"og": {"fan_entity_id": "switch.fan"}}
    before = deepcopy((original.data, original.options))
    house, garden = configured_control_loops(original)
    secondary = scoped_entry(original, garden, secondary=True)
    assert all(key not in secondary.data and key not in secondary.options for key in keys)
    assert secondary.options["external_cooling"] == {}
    assert scoped_entry(original, house, secondary=False).options["external_cooling"]
    assert (original.data, original.options) == before


def test_beta4_phase_sources_are_watched_for_both_meters():
    original = entry()
    for group in ("house", "garden"):
        scope = original.options["energy_scopes"]["scopes"][group]
        scope["phase_export_limits"] = [{"phase": "l1", "power_entity": f"sensor.{group}_limit",
                                         "limit_w": 800, "buffer_w": 50}]
        original.options["battery_groups"]["groups"][group]["phase_entities"] = {"l1": f"sensor.{group}_phase"}
    groups = original.options["battery_groups"]["groups"]
    for loop in configured_control_loops(original):
        entities = loop_event_entities(loop, groups)
        assert f"sensor.{loop.group_id}_phase" in entities
        assert f"sensor.{loop.group_id}_limit" in entities
        assert not any(other in entities for other in
                       (f"sensor.{('garden' if loop.group_id == 'house' else 'house')}_limit",))


def test_urgent_zensdk_reads_target_the_correct_group_and_respect_opt_out():
    class Runtime(Shared):
        async def async_refresh_selected_zensdk_state(self, *, device_id):
            self.writes.append(device_id)
            return True
    shared = Runtime()
    for loop in configured_control_loops(entry(True)):
        assert asyncio.run(GroupNativeView(shared, loop, primary=False).async_refresh_selected_zensdk_state())
    assert shared.writes == ["og", "gt"]
    shared.control_enabled = False
    for loop in configured_control_loops(entry(True)):
        assert not asyncio.run(GroupNativeView(shared, loop, primary=False).async_refresh_selected_zensdk_state())
    assert shared.writes == ["og", "gt"]


def test_autarky_percentages_never_mix_groups_or_make_unknown_zero():
    first = {"details": {"grid_sensor_valid": True, **dict.fromkeys(AUTARKY_KEYS, 0)}}
    second = {"details": {"grid_sensor_valid": True, **dict.fromkeys(AUTARKY_KEYS, 75)}}
    assert set(loop_autarky(first).values()) == {0}
    assert set(loop_autarky(second).values()) == {75}
    for bad in (None, True, "75", -1, 101, float("nan"), float("inf")):
        second["details"]["autarky_now_pct"] = bad
        assert loop_autarky(second)["autarky_now_pct"] is None
        assert loop_autarky(second)["autarky_today_pct"] == 75
    second["details"]["grid_sensor_valid"] = False
    assert set(loop_autarky(second).values()) == {None}
    assert set(loop_autarky({}).values()) == {None}
    ids = {loop_autarky_unique_id("existing", group, key)
           for group in ("house", "garden") for key in AUTARKY_KEYS}
    assert len(ids) == 12
    assert "battery_smartflow_ai_existing_autarky_now_pct" not in ids


def test_autarky_sensor_reads_own_period_and_keeps_stable_identity():
    tree = ast.parse((Path(__file__).parents[1] / "custom_components/battery_smartflow_ai/sensor.py").read_text())
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
               and node.name == "ControlLoopAutarkySensor")
    class HouseSensor:
        def __init__(self, entry, coordinator, loop):
            self.coordinator, self._group_id = coordinator, loop.group_id
            self._attr_name = "House load"
    from custom_components.battery_smartflow_ai.control_loops import house_load_row
    namespace = {"ControlLoopHouseLoadSensor": HouseSensor, "DeviceInfo": dict,
                 "DOMAIN": "battery_smartflow_ai", "house_load_row": house_load_row,
                 "loop_autarky_unique_id": loop_autarky_unique_id}
    exec(compile(ast.Module(body=[cls], type_ignores=[]), "autarky_sensor", "exec"), namespace)
    coordinator = SimpleNamespace(data={"details": {"control_loops": [
        {"group_id": "house", "autarky": {"autarky_today_pct": 10}},
        {"group_id": "garden", "autarky": {"autarky_today_pct": 90}},
    ]}})
    description = SimpleNamespace(key="autarky_today_pct", translation_key="autarky_today_pct")
    sensor = namespace["ControlLoopAutarkySensor"]
    house = sensor(SimpleNamespace(entry_id="existing"), coordinator,
                   SimpleNamespace(group_id="house", name="Haus1"), description)
    garden = sensor(SimpleNamespace(entry_id="existing"), coordinator,
                    SimpleNamespace(group_id="garden", name="Haus2"), description)
    assert house.native_value == 10 and garden.native_value == 90
    assert house._attr_unique_id != garden._attr_unique_id
    assert "_attr_name" not in house.__dict__
    assert house._attr_translation_key == "autarky_today_pct"
    coordinator.data["details"]["control_loops"].pop()
    assert garden.native_value is None and house.native_value == 10


def test_real_autarky_accumulators_keep_all_periods_independent_and_restore():
    from datetime import UTC, datetime, timedelta
    from custom_components.battery_smartflow_ai.autarky import AutarkyAccumulator
    house, garden = AutarkyAccumulator(), AutarkyAccumulator()
    now = datetime(2026, 12, 25, 12, tzinfo=UTC)
    for step in (0, 60):
        values = []
        for accumulator, own_supply in ((house, 20), (garden, 80)):
            values.append(accumulator.add_sample(
                sampled_at=now + timedelta(seconds=step), valid=True, house_load_w=100,
                direct_pv_to_home_w=own_supply, battery_to_home_w=0, grid_charge_w=0))
    assert set(values[0].values()) == {20}
    assert set(values[1].values()) == {80}
    for accumulator, expected in ((house, 20), (garden, 80)):
        restored = AutarkyAccumulator.from_state(accumulator.to_state())
        assert restored.values()["autarky_today_pct"] == expected
    saved = deepcopy(garden.to_state())
    house.add_sample(sampled_at=now + timedelta(seconds=120), valid=False, house_load_w=0,
                     direct_pv_to_home_w=0, battery_to_home_w=0, grid_charge_w=0)
    assert garden.to_state() == saved


def test_complete_beta4_cycles_are_serialized_and_secondary_failure_is_isolated():
    from test_dev1_5_cell_voltage_and_house_load import ZendureSmartFlowCoordinator
    import time

    trace = []
    class Worker(ZendureSmartFlowCoordinator):
        def __init__(self, hass, config_entry, **kwargs):
            self.hass, self.entry = hass, config_entry
            self._persist, self.runtime_mode = {"last_ts": "loaded"}, {}
            self._clock = SimpleNamespace(monotonic=time.monotonic)
            self._control_cycle_lock = asyncio.Lock()
            self.data = None
        def _get_grid(self):
            if self.entry.options["native_zendure_selected_device"] == "gt":
                raise ValueError("Missing secondary meter")
            return (100, 0)
        async def _async_update_single_group_data(self):
            group = self.native_zendure.loop.group_id
            trace.append((group, "start"))
            await asyncio.sleep(0)
            trace.append((group, "end"))
            return {"details": {"grid_sensor_valid": True, "house_load": 100,
                                "autarky_now_pct": 25}}

    async def run():
        worker = Worker({}, entry())
        worker.native_zendure = Shared()
        results = await asyncio.gather(worker._async_update_data(), worker._async_update_data())
        assert trace == [(group, stage) for _ in range(2)
                         for group in ("house", "garden") for stage in ("start", "end")]
        for result in results:
            house, garden = result["details"]["control_loops"]
            assert house["house_load_w"] == 100
            assert house["autarky"]["autarky_now_pct"] == 25
            assert garden["status"] == "update_failed"
            assert garden["house_load_w"] is None
            assert all(value is None for value in garden["autarky"].values())
        assert not worker._control_cycle_running
        assert not worker.native_zendure.shared.writes
    asyncio.run(run())


def test_external_cooling_keeps_one_owner_and_all_account_temperatures():
    from test_dev1_5_cell_voltage_and_house_load import ZendureSmartFlowCoordinator

    class FanController:
        def __init__(self): self.calls = []
        async def async_update(self, options, states):
            self.calls.append((options, set(states)))
    original = entry()
    original.options["external_cooling"] = {"gt": {"fan_entity_id": "switch.fan"}}
    loops = configured_control_loops(original)
    shared = Shared()
    controllers = []
    async def run():
        for index, loop in enumerate(loops):
            worker = SimpleNamespace(entry=scoped_entry(original, loop, secondary=bool(index)),
                                     native_zendure=GroupNativeView(shared, loop, primary=not index),
                                     _external_cooling_controller=FanController())
            await ZendureSmartFlowCoordinator._async_update_external_cooling(worker)
            controllers.append(worker._external_cooling_controller)
    asyncio.run(run())
    assert controllers[0].calls == [(original.options["external_cooling"], set(shared.states))]
    assert controllers[1].calls == [({}, set(shared.states))]
