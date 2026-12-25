"""Shared-session multi-meter isolation and explicit write opt-in."""

from support import bootstrap
bootstrap()

from copy import deepcopy
from types import SimpleNamespace
import asyncio
import time
import pytest

from custom_components.battery_smartflow_ai.control_loops import (
    configured_control_loops, GroupNativeView, scoped_entry,
)
from custom_components.battery_smartflow_ai.core.models import DeviceCommand


def entry(enabled=False):
    return SimpleNamespace(entry_id="existing", title="Existing", data={"connection_type": "native"}, options={
        "native_zendure_selected_device": "og",
        "battery_groups": {"version": 1, "groups": {
            "house": {"name": "House", "members": ["eg1", "eg2", "og"], "control_enabled": enabled},
            "garden": {"name": "Garden", "members": ["gt"], "control_enabled": enabled},
        }},
        "energy_scopes": {"version": 1, "scopes": {
            group: {"name": group, "group_ids": [group], "grid_mode": "signed",
                    "grid_power_entities": [f"sensor.meter_{meter}"], "price_entity": f"sensor.price_{group}"}
            for group, meter in (("house", "500"), ("garden", "512"))
        }},
        "electrical_topology": {"version": 1, "circuits": {
            group: {"name": group, "phase": "unknown", "max_power_w": 1000}
            for group in ("house", "garden")
        }, "connections": [
            {"id": member, "device_id": member, "output_id": "ac", "kind": "grid", "circuit_id": group}
            for group, members in (("house", ("eg1", "eg2", "og")), ("garden", ("gt",))) for member in members
        ]},
    })


class Shared:
    control_enabled = True
    discovered_device_ids = ("eg1", "eg2", "og", "gt")
    def __init__(self):
        self.writes = []
        self.states = {key: object() for key in self.discovered_device_ids}
    def fresh_device_state_map(self):
        return self.states
    async def async_execute_device_command(self, command, *, device_id):
        self.writes.append((device_id, command.output_limit_w))
        return "applied"


def command(watts=100):
    return DeviceCommand(ac_mode="output", input_limit_w=0, output_limit_w=watts,
                         reason="test", should_write_mode=True, should_write_input=True, should_write_output=True)


def test_scopes_and_persistent_names_do_not_change_original_settings():
    original = entry()
    before = deepcopy(original.options)
    house, garden = configured_control_loops(original)
    assert house.selected_device == "og"
    assert garden.selected_device == "gt"
    h = scoped_entry(original, house, secondary=False)
    g = scoped_entry(original, garden, secondary=True)
    assert h.entry_id == "existing"
    assert g.entry_id == "existing_loop_garden"
    assert g.options["native_zendure_selected_device"] == "gt"
    g.options["battery_groups"]["groups"]["house"]["members"].clear()
    assert original.options == before


def test_one_cloud_runtime_separate_readings_and_missing_garden_does_not_hide_house():
    house, garden = configured_control_loops(entry(True))
    shared = Shared()
    h, g = GroupNativeView(shared, house, primary=True), GroupNativeView(shared, garden, primary=False)
    assert h.shared is g.shared
    assert set(h.fresh_device_state_map()) == {"eg1", "eg2", "og"}
    assert set(g.fresh_device_state_map()) == {"gt"}
    del shared.states["gt"]
    assert len(h.fresh_device_states()) == 3
    assert g.fresh_device_states() == ()


def test_disabled_groups_emit_no_commands_including_zero_and_emergency():
    shared = Shared()
    for loop in configured_control_loops(entry(False)):
        view = GroupNativeView(shared, loop, primary=False)
        for watts in (0, 100):
            result = asyncio.run(view.async_execute_device_command(command(watts)))
            assert str(result.status) == "skipped"
    assert shared.writes == []


def test_global_opt_out_and_cross_group_command_are_rejected():
    house, garden = configured_control_loops(entry(True))
    shared = Shared()
    h = GroupNativeView(shared, house, primary=True)
    assert asyncio.run(h.async_execute_device_command(command(), device_id="gt")).reason == "control_loop_wrong_device"
    assert shared.writes == []
    assert asyncio.run(h.async_execute_device_command(command())) == "applied"
    assert shared.writes == [("og", 100)]
    shared.control_enabled = False
    g = GroupNativeView(shared, garden, primary=False)
    assert asyncio.run(g.async_execute_device_command(command())).reason == "control_loop_disabled"
    assert len(shared.writes) == 1


def test_duplicate_meters_and_devices_fail_closed_for_both_loops():
    original = entry(True)
    original.options["energy_scopes"]["scopes"]["garden"]["grid_power_entities"] = ["sensor.meter_500"]
    assert all(loop.error == "control_loop_meter_conflict" for loop in configured_control_loops(original))
    original = entry(True)
    original.options["battery_groups"]["groups"]["garden"]["members"].append("og")
    assert all(loop.error == "control_loop_device_conflict" for loop in configured_control_loops(original))


def test_missing_topology_and_shared_circuits_fail_closed():
    original = entry(True)
    original.options["electrical_topology"] = {}
    assert all(loop.error == "group_electrical_topology_incomplete" for loop in configured_control_loops(original))
    original = entry(True)
    for connection in original.options["electrical_topology"]["connections"]:
        connection["circuit_id"] = "house"
    assert all(loop.error == "control_loop_circuit_conflict" for loop in configured_control_loops(original))


@pytest.mark.parametrize("enabled", [False, True])
def test_coordinator_runs_two_isolated_loops_without_starting_another_transport(enabled):
    from test_dev1_5_cell_voltage_and_house_load import ZendureSmartFlowCoordinator

    class Worker(ZendureSmartFlowCoordinator):
        def __init__(self, hass, config_entry, **kwargs):
            self.hass, self.entry = hass, config_entry
            self._persist, self.runtime_mode = {"last_ts": "loaded"}, {"ai_mode": "automatic"}
            self._clock = SimpleNamespace(monotonic=time.monotonic)
            self._control_cycle_lock = asyncio.Lock()
            self.data = None
        def _get_grid(self):
            scope = self._selected_energy_scope(self.entry)
            watts = self.hass[scope["grid_power_entities"][0]]
            return (max(watts, 0), max(-watts, 0))
        async def _async_update_single_group_data(self):
            self._persist["cycles"] = self._persist.get("cycles", 0) + 1
            self._persist["members"] = tuple(self.native_zendure.fresh_device_state_map())
            result = await self.native_zendure.async_execute_device_command(command(self._get_grid()[0]))
            self._persist["command_execution_reason"] = getattr(result, "reason", result)
            return {"details": {"price": self._selected_energy_scope(self.entry)["price_entity"],
                                "house_load": self._get_grid()[0] + len(self._persist["members"]) * 100,
                                "grid_sensor_valid": True}}

    shared = Shared()
    worker = Worker({"sensor.meter_500": 700, "sensor.meter_512": 120}, entry(enabled))
    worker.native_zendure = shared
    result = asyncio.run(worker._async_update_data())
    assert [loop["grid_import_w"] for loop in result["details"]["control_loops"]] == [700, 120]
    assert [loop["price_entity"] for loop in result["details"]["control_loops"]] == ["sensor.price_house", "sensor.price_garden"]
    assert [loop["house_load_w"] for loop in result["details"]["control_loops"]] == [1000, 220]
    child = worker._control_loop_children["garden"]
    assert child.native_zendure.shared is shared
    assert set(worker._persist["members"]) == {"eg1", "eg2", "og"}
    assert child._persist["members"] == ("gt",)
    assert child._persist is not worker._persist
    worker.hass["sensor.meter_512"] = -250
    result = asyncio.run(worker._async_update_data())
    assert result["details"]["control_loops"][0]["grid_import_w"] == 700
    assert result["details"]["control_loops"][1]["grid_export_w"] == 250
    assert child is worker._control_loop_children["garden"]
    assert worker._persist["cycles"] == child._persist["cycles"] == 2
    assert shared.writes == ([("og", 700), ("gt", 120), ("og", 700), ("gt", 0)] if enabled else [])
