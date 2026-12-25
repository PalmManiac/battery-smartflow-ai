"""Per-meter house-load display: validity, ownership and stable identities."""
from support import bootstrap
bootstrap()

import ast
from pathlib import Path
from types import SimpleNamespace
import pytest
from custom_components.battery_smartflow_ai.control_loops import (
    house_load_row, loop_house_load, loop_house_load_unique_id,
)


@pytest.mark.parametrize("value", [0, 42, 123.5])
def test_valid_zero_and_numeric_house_load(value):
    assert loop_house_load({"details": {"grid_sensor_valid": True, "house_load": value}}) == value


@pytest.mark.parametrize("value", [None, "123", True, -1, float("nan"), float("inf")])
def test_unknown_or_invalid_does_not_turn_into_zero(value):
    assert loop_house_load({"details": {"grid_sensor_valid": True, "house_load": value}}) is None
    assert loop_house_load({"details": {"grid_sensor_valid": False, "house_load": 123}}) is None


def test_stale_grid_blocks_cached_house_load():
    assert loop_house_load({"details": {"grid_sensor_valid": False, "house_load": 999}}) is None
    assert loop_house_load({}) is None


def test_sensor_reads_own_loop_and_preserves_existing_unique_id():
    tree = ast.parse((Path(__file__).parents[1] / "custom_components/battery_smartflow_ai/sensor.py").read_text(encoding="utf-8"))
    sensor = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ControlLoopHouseLoadSensor")
    class CoordinatorEntity:
        def __init__(self, coordinator): self.coordinator = coordinator
    class SensorEntity: pass
    namespace = {"CoordinatorEntity": CoordinatorEntity, "SensorEntity": SensorEntity,
                 "UnitOfPower": SimpleNamespace(WATT="W"), "SensorDeviceClass": SimpleNamespace(POWER="power"),
                 "SensorStateClass": SimpleNamespace(MEASUREMENT="measurement"),
                 "DeviceInfo": dict, "DOMAIN": "battery_smartflow_ai", "house_load_row": house_load_row,
                 "loop_house_load_unique_id": loop_house_load_unique_id}
    exec(compile(ast.Module(body=[sensor], type_ignores=[]), "sensor_contract", "exec"), namespace)
    coordinator = SimpleNamespace(hass=SimpleNamespace(config=SimpleNamespace(language="de")),
                                  last_update_success=True, data={"details": {"control_loops": [
                                      {"group_id": "500", "name": "House", "house_load_w": 750},
                                      {"group_id": "512", "name": "Garden", "house_load_w": 125},
                                  ]}})
    cls = namespace["ControlLoopHouseLoadSensor"]
    house = cls(SimpleNamespace(entry_id="existing"), coordinator, SimpleNamespace(group_id="500", name="House"))
    garden = cls(SimpleNamespace(entry_id="existing"), coordinator, SimpleNamespace(group_id="512", name="Garden"))
    assert house.native_value == 750 and garden.native_value == 125
    assert house.available and garden.available
    old_id = "battery_smartflow_ai_existing_house_load"
    assert house._attr_unique_id != old_id and garden._attr_unique_id != old_id
    renamed = cls(SimpleNamespace(entry_id="existing"), coordinator, SimpleNamespace(group_id="500", name="Renamed"))
    assert renamed._attr_unique_id == house._attr_unique_id
    coordinator.data["details"]["control_loops"].pop()
    assert not garden.available and garden.native_value is None
    assert house.native_value == 750
    coordinator.last_update_success = False
    assert not house.available
