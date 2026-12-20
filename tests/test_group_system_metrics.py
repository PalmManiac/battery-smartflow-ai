"""Tests for virtual battery group metrics and persistent energy totals."""

import ast
import json
from pathlib import Path
from types import SimpleNamespace

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.group_system_metrics import (
    GROUP_METRIC_KEYS,
    group_system_metrics,
)


def system(*, online=True, **values):
    return SimpleNamespace(
        online=online,
        measurements={key: SimpleNamespace(valid=True, value=value) for key, value in values.items()},
    )


def test_group_sums_systems_and_weights_soc_by_capacity():
    systems = {
        "a": system(capacity_kwh=2, soc_pct=20, charge_power_w=100, power_w=-100,
                    available_energy_kwh=0.4, charged_energy_kwh=10),
        "b": system(capacity_kwh=6, soc_pct=80, charge_power_w=300, power_w=-300,
                    available_energy_kwh=4.8, charged_energy_kwh=20),
    }
    ledger = {}
    metrics = group_system_metrics(["a", "b", "a"], systems, ledger)
    assert metrics["member_count"] == 2
    assert metrics["capacity_kwh"] == 8
    assert metrics["soc_pct"] == 65
    assert metrics["charge_power_w"] == 400
    assert metrics["power_w"] == -400
    assert metrics["available_energy_kwh"] == 5.2
    assert metrics["charged_energy_kwh"] == 30
    assert metrics["pv_power_w"] is None


def test_incomplete_or_offline_live_data_is_not_treated_as_zero():
    systems = {"a": system(capacity_kwh=2, soc_pct=50, charge_power_w=100),
               "b": system(online=False, capacity_kwh=4, soc_pct=60, charge_power_w=200)}
    metrics = group_system_metrics(["a", "b"], systems, {})
    assert metrics["capacity_kwh"] == 6
    assert metrics["soc_pct"] is None
    assert metrics["charge_power_w"] is None
    metrics = group_system_metrics(["a", "missing"], systems, {})
    assert metrics["missing_member_count"] == 1
    assert metrics["capacity_kwh"] is None


def test_energy_ledger_survives_restart_membership_changes_and_counter_reset():
    ledger = {}
    systems = {"a": system(charged_energy_kwh=10), "b": system(charged_energy_kwh=20),
               "c": system(charged_energy_kwh=100)}
    assert group_system_metrics(["a", "b"], systems, ledger)["charged_energy_kwh"] == 30
    ledger = json.loads(json.dumps(ledger))
    systems["a"] = system(charged_energy_kwh=11)
    systems["c"] = system(charged_energy_kwh=101)
    assert group_system_metrics(["a", "c"], systems, ledger)["charged_energy_kwh"] == 31
    systems["c"] = system(charged_energy_kwh=102)
    systems["a"] = system(charged_energy_kwh=0)
    assert group_system_metrics(["a", "c"], systems, ledger)["charged_energy_kwh"] == 32
    systems["a"] = system(charged_energy_kwh=1)
    assert group_system_metrics(["a", "c"], systems, ledger)["charged_energy_kwh"] == 33
    group_system_metrics([], systems, ledger)
    systems["a"] = system(charged_energy_kwh=50)
    assert group_system_metrics(["a"], systems, ledger)["charged_energy_kwh"] == 33


def test_missing_counter_does_not_initialize_partial_total_or_lose_later_increment():
    ledger = {}
    systems = {"a": system(charged_energy_kwh=10)}
    assert group_system_metrics(["a", "b"], systems, ledger)["charged_energy_kwh"] is None
    systems["b"] = system(charged_energy_kwh=20)
    assert group_system_metrics(["a", "b"], systems, ledger)["charged_energy_kwh"] == 30
    del systems["b"]
    assert group_system_metrics(["a", "b"], systems, ledger)["charged_energy_kwh"] == 30
    systems["b"] = system(charged_energy_kwh=22)
    assert group_system_metrics(["a", "b"], systems, ledger)["charged_energy_kwh"] == 32


def test_invalid_measurements_never_become_zero_or_nan():
    systems = {"a": system(capacity_kwh=float("nan"), soc_pct=True, power_w=float("inf"))}
    metrics = group_system_metrics(["a"], systems, {})
    assert metrics["capacity_kwh"] is None
    assert metrics["soc_pct"] is None
    assert metrics["power_w"] is None


def test_every_group_metric_has_a_home_assistant_sensor_description():
    # Inspect descriptions without importing Home Assistant in the unit-test environment.
    source = Path(__file__).parents[1] / "custom_components/battery_smartflow_ai/sensor.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    keys = set()
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else (
            [node.target] if isinstance(node, ast.AugAssign) else []
        )
        if not any(isinstance(t, ast.Name) and t.id == "NATIVE_MAIN_SENSORS" for t in targets):
            continue
        for call in ast.walk(node.value):
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id == "NativeHardwareSensorDescription"):
                keys.update(kw.value.value for kw in call.keywords if kw.arg == "key"
                            and isinstance(kw.value, ast.Constant))
    assert set(GROUP_METRIC_KEYS) <= keys


def test_invalid_persisted_ledger_is_reinitialized_from_complete_readings():
    ledger = {"charged_energy_kwh": {"initialized": True, "total": "bad"}}
    metrics = group_system_metrics(["a"], {"a": system(charged_energy_kwh=12)}, ledger)
    assert metrics["charged_energy_kwh"] == 12
