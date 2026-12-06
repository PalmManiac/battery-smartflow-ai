"""Safety and priority contracts for optional surplus consumers."""

import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

path = Path(__file__).resolve().parents[1] / "custom_components/battery_smartflow_ai/surplus_loads.py"
spec = spec_from_file_location("surplus_loads", path)
module = module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

SurplusLoad = module.SurplusLoad
SurplusObservation = module.SurplusObservation
SurplusLoadPlanner = module.SurplusLoadPlanner
configured_surplus_loads = module.configured_surplus_loads
measured_rated_power = module.measured_rated_power
only_surplus_loads_changed = module.only_surplus_loads_changed


def observation(t, export, *, import_w=0, discharge=0, full=True, fresh=True, states=None):
    return SurplusObservation(
        sampled_at=t,
        telemetry_fresh=fresh,
        batteries_full=full,
        grid_export_w=export,
        grid_import_w=import_w,
        battery_discharge_w=discharge,
        switch_on=states or {"switch.heater": False, "switch.second": False},
    )


def test_starts_only_after_sustained_export_and_full_batteries():
    planner = SurplusLoadPlanner([SurplusLoad("switch.heater", 800)])
    assert planner.evaluate(observation(0, 1000, full=False), managed_on=set()) is None
    assert planner.evaluate(observation(10, 899), managed_on=set()) is None
    assert planner.evaluate(observation(20, 900), managed_on=set()) is None
    assert planner.evaluate(observation(49, 900), managed_on=set()) is None
    action = planner.evaluate(observation(50, 900), managed_on=set())
    assert action.entity_id == "switch.heater" and action.turn_on


def test_staged_priority_and_reverse_order_shedding():
    planner = SurplusLoadPlanner([
        SurplusLoad("switch.second", 400, priority=2),
        SurplusLoad("switch.heater", 800, priority=1),
    ], start_delay_s=0)
    assert planner.evaluate(observation(0, 1500), managed_on=set()).entity_id == "switch.heater"
    states = {"switch.heater": True, "switch.second": False}
    assert planner.evaluate(observation(1, 600, states=states), managed_on={"switch.heater"}).entity_id == "switch.second"
    states["switch.second"] = True
    action = planner.evaluate(observation(2, 0, import_w=200, states=states), managed_on=set(states))
    assert action.entity_id == "switch.second" and not action.turn_on


def test_no_battery_support_and_no_manual_switch_takeover():
    planner = SurplusLoadPlanner([SurplusLoad("switch.heater", 800)], start_delay_s=0)
    states = {"switch.heater": True}
    assert planner.evaluate(observation(0, 0, discharge=200, states=states), managed_on=set()) is None
    action = planner.evaluate(observation(1, 0, discharge=200, states=states), managed_on={"switch.heater"})
    assert action.reason == "battery_discharge" and not action.turn_on


def test_missing_or_invalid_telemetry_sheds_owned_load():
    planner = SurplusLoadPlanner([SurplusLoad("switch.heater", 800)], start_delay_s=0)
    states = {"switch.heater": True}
    action = planner.evaluate(observation(0, 0, fresh=False, states=states), managed_on={"switch.heater"})
    assert action.reason == "telemetry_unavailable" and not action.turn_on


def test_no_start_from_missing_switch_state():
    planner = SurplusLoadPlanner([SurplusLoad("switch.heater", 800)], start_delay_s=0)
    assert planner.evaluate(observation(0, 2000, states={"switch.heater": None}), managed_on=set()) is None


def test_unknown_managed_switch_state_gets_a_safety_off_request():
    planner = SurplusLoadPlanner([SurplusLoad("switch.heater", 800)])
    action = planner.evaluate(
        observation(0, 0, fresh=False, states={"switch.heater": None}),
        managed_on={"switch.heater"},
    )
    assert action.entity_id == "switch.heater" and not action.turn_on


def test_unbounded_configuration_and_stable_preview_recommendation():
    records = [
        {"entity_id": f"switch.load_{index}", "rated_power_w": 100, "priority": index}
        for index in range(50)
    ]
    loads = configured_surplus_loads(records)
    assert len(loads) == 50
    planner = SurplusLoadPlanner(loads, start_delay_s=0)
    states = {load.entity_id: False for load in loads}
    first = planner.evaluate(observation(0, 1000, states=states), managed_on=set())
    second = planner.evaluate(observation(1, 1000, states=states), managed_on=set())
    assert first.entity_id == second.entity_id == "switch.load_0"


def test_fractional_priority_is_rejected():
    import pytest

    with pytest.raises(ValueError):
        configured_surplus_loads([
            {"entity_id": "switch.load", "rated_power_w": 100, "priority": 1.5}
        ])


def test_unmeasured_device_cannot_receive_a_start_recommendation():
    loads = configured_surplus_loads([
        {"entity_id": "switch.load", "power_entity_id": "sensor.load_power", "rated_power_w": 0, "priority": 1, "measurement_pending": True}
    ])
    planner = SurplusLoadPlanner(loads, start_delay_s=0)
    assert planner.evaluate(
        observation(0, 5000, states={"switch.load": False}), managed_on=set()
    ) is None


def test_zero_power_requires_pending_measurement():
    import pytest

    with pytest.raises(ValueError):
        configured_surplus_loads([
            {"entity_id": "switch.load", "rated_power_w": 0, "priority": 1}
        ])


def test_power_measurement_requires_sustained_valid_samples():
    assert measured_rated_power([500.0] * 89) is None
    assert measured_rated_power([500.0] * 100 + [2000.0]) == 500.0
    assert measured_rated_power([0.0] * 100) is None
    assert measured_rated_power([float("nan")] * 100) is None
    assert measured_rated_power([100.0] * 50 + [1000.0] * 50) is None


def test_only_consumer_list_edits_can_skip_full_reload():
    original = {"surplus_loads": [], "other_setting": 1}
    assert only_surplus_loads_changed(original, {"surplus_loads": [{"entity_id": "switch.a"}], "other_setting": 1})
    assert not only_surplus_loads_changed(original, {"surplus_loads": [], "other_setting": 1})
    assert not only_surplus_loads_changed(original, {"surplus_loads": [{"entity_id": "switch.a"}], "other_setting": 2})
