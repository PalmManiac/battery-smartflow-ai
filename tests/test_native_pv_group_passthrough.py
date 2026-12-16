"""Regression tests for per-device PV output and autonomy attribution."""

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.autarky import (
    native_direct_pv_power,
)
from custom_components.battery_smartflow_ai.native_pv_passthrough import (
    allocate_native_pv_group,
    allocate_native_pv_output,
)


def snapshot(name, soc=80, floor=False):
    return {
        "name": name,
        "soc_pct": soc,
        "reserve_soc_pct": 10,
        "maximum_soc_pct": 100,
        "capacity_kwh": 3,
        "native_pv_at_soc_floor": floor,
    }


def test_native_pv_never_uses_another_devices_source():
    result = allocate_native_pv_output(
        500, {"a": (400, 800), "b": (100, 800), "c": (0, 800)}
    )
    assert result == {"a": 400, "b": 100, "c": 0}
    assert sum(allocate_native_pv_output(250, {"a": (400, 800), "b": (100, 800)}).values()) <= 250
    assert allocate_native_pv_output(1000, {"a": (1200, 800)}) == {"a": 800}


def test_invalid_or_missing_pv_pauses_allocation():
    for invalid in (None, float("nan"), float("inf"), -1):
        assert allocate_native_pv_output(200, {"a": (100, 800), "b": (invalid, 800)}) is None


def test_group_respects_circuit_and_soc_protection():
    sources = {"a": (400, 800), "b": (100, 800)}
    snapshots = {"a": snapshot("a"), "b": snapshot("b", soc=5)}
    circuits = {"a": ["shared"], "b": ["shared"]}
    topology = {"circuits": {"shared": {"max_power_w": 300, "max_current_a": 16}}}
    result = allocate_native_pv_group(500, sources, snapshots, circuits, topology)
    assert result["a"] <= 300
    assert result["b"] == 0
    assert sum(result.values()) <= 300
    snapshots["b"]["native_pv_at_soc_floor"] = True
    result = allocate_native_pv_group(
        500, sources, snapshots, {"a": ["shared"], "b": ["other"]}, topology
    )
    assert result["b"] > 0
    assert result["a"] <= 300


def test_native_autarky_only_counts_measured_direct_ac_delivery():
    assert native_direct_pv_power([(400, 0, 0, 380), (100, 100, 0, 0)]) == 380
    assert native_direct_pv_power([(100, 100, 0, 0)]) == 0
    assert native_direct_pv_power([(400, 0, 200, 300)]) == 100
    assert native_direct_pv_power([(400, 0, 0, float("nan"))]) is None
