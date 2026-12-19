"""Regression tests for HA callback dispatch and display grace expiry."""

import ast
from pathlib import Path
from types import SimpleNamespace

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.native_device_overview import (
    NativeDisplayValueGrace,
)

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "battery_smartflow_ai"


def method_nodes(filename, class_name):
    tree = ast.parse((ROOT / filename).read_text(encoding="utf-8"))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name)
    return {node.name: node for node in cls.body if isinstance(node, ast.FunctionDef)}


def test_ha_dispatches_registered_callbacks_in_event_loop():
    for filename, cls, names in (
        ("sensor.py", "NativeZendureHardwareSensor", ("_handle_coordinator_update", "_handle_display_grace_expired")),
        ("sensor.py", "ZendureSmartFlowSensor", ("_handle_coordinator_update",)),
        ("coordinator.py", "ZendureSmartFlowCoordinator", ("_handle_grid_state_change", "_flush_grid_event_refresh")),
    ):
        methods = method_nodes(filename, cls)
        for name in names:
            assert any(isinstance(d, ast.Name) and d.id == "callback" for d in methods[name].decorator_list)


def test_expiry_runs_once_and_never_reschedules_an_expired_window():
    methods = method_nodes("sensor.py", "NativeZendureHardwareSensor")
    names = ("_schedule_display_grace_expiry", "_handle_display_grace_expired", "_cancel_display_grace_timer")
    clock = SimpleNamespace(now=10.0)
    timers = []
    writes = []

    def schedule(_hass, delay, fn):
        timer = SimpleNamespace(delay=delay, fn=fn, cancelled=False)
        timers.append(timer)
        def cancel():
            timer.cancelled = True
        return cancel

    # Execute the production methods without importing the full HA platform.
    cls = ast.ClassDef(name="Display", bases=[], keywords=[],
                       body=[methods[name] for name in names], decorator_list=[])
    module = ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[]))
    scope = {"callback": lambda fn: fn, "time": SimpleNamespace(monotonic=lambda: clock.now),
             "async_call_later": schedule}
    exec(compile(module, "sensor.py", "exec"), scope)  # noqa: S102
    sensor = scope["Display"]()
    sensor.hass = object()
    sensor._display_grace_cancel = None
    sensor._display_value_is_stale = True
    sensor._display_value_grace = NativeDisplayValueGrace(5)
    sensor.async_write_ha_state = lambda: writes.append(clock.now)
    sensor._display_value_grace.update(42, valid=True, transient_failure=False, now_monotonic=9)
    sensor._display_value_grace.update(None, valid=False, transient_failure=True, now_monotonic=10)
    sensor._schedule_display_grace_expiry()
    assert timers[-1].delay == 5
    clock.now = 14.99
    timers[-1].fn(None)
    assert len(timers) == 2 and not writes
    clock.now = 15
    timers[-1].fn(None)
    assert writes == [15] and not sensor._display_value_is_stale
    sensor._schedule_display_grace_expiry()
    assert len(timers) == 2
    assert sensor._display_value_grace.remaining_seconds(now_monotonic=16) is None
