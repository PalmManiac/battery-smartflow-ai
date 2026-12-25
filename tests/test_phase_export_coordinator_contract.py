"""Exercise phase-limit coordinator methods without a Home Assistant runtime."""

import ast
import asyncio
import time
import unittest
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai import const
from custom_components.battery_smartflow_ai.phase_export_limit import (
    device_phases,
    phase_assignment_status,
    phase_assignment_unknown,
    select_phase_limits_for_device,
)


def coordinator_methods():
    path = Path(__file__).parents[1] / "custom_components/battery_smartflow_ai/coordinator.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    coordinator = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                       and node.name == "ZendureSmartFlowCoordinator")
    names = {"_phase_export_cap_w", "_phase_export_clamp_single_command", "_async_update_data"}
    methods = [node for node in coordinator.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
               and node.name in names]
    cls = ast.ClassDef(name="Coordinator", bases=[], keywords=[], body=methods, decorator_list=[])
    future = ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0)
    module = ast.fix_missing_locations(ast.Module(body=[future, cls], type_ignores=[]))
    namespace = {
        "replace": replace,
        "CONF_NATIVE_ZENDURE_SELECTED_DEVICE": const.CONF_NATIVE_ZENDURE_SELECTED_DEVICE,
        "device_phases": device_phases,
        "phase_assignment_status": phase_assignment_status,
        "phase_assignment_unknown": phase_assignment_unknown,
        "select_phase_limits_for_device": select_phase_limits_for_device,
    }
    exec(compile(module, str(path), "exec"), namespace)  # noqa: S102
    return namespace["Coordinator"]


@dataclass
class Command:
    output_limit_w: float


class PhaseCoordinatorTests(unittest.IsolatedAsyncioTestCase):
    def test_unknown_phase_blocks_single_device(self):
        coordinator = coordinator_methods()()
        coordinator.entry = SimpleNamespace(
            options={const.CONF_NATIVE_ZENDURE_SELECTED_DEVICE: "device"}, data={}
        )
        coordinator._phase_export_limit_configs = lambda: ([{"phase": "l1"}], True)
        coordinator._phase_export_topology = lambda: None
        self.assertEqual(coordinator._phase_export_cap_w(), 0.0)
        self.assertEqual(coordinator._last_phase_export_status["reason"], "phase_assignment_unknown")
        coordinator._phase_export_group_deferred = True
        self.assertEqual(coordinator._phase_export_clamp_single_command(Command(1200), "device"), Command(0))

    async def test_control_cycles_do_not_overlap_even_after_failure(self):
        coordinator = coordinator_methods()()
        coordinator._control_cycle_lock = asyncio.Lock()
        coordinator._clock = SimpleNamespace(monotonic=time.monotonic)
        active = 0
        peak = 0
        calls = 0

        async def run_cycle():
            nonlocal active, peak, calls
            active += 1
            peak = max(peak, active)
            calls += 1
            try:
                await asyncio.sleep(0)
                if calls == 1:
                    raise ValueError("test")
                return {"ok": True}
            finally:
                active -= 1

        coordinator._async_run_control_cycle = run_cycle
        results = await asyncio.gather(coordinator._async_update_data(),
                                       coordinator._async_update_data(), return_exceptions=True)
        self.assertIsInstance(results[0], ValueError)
        self.assertEqual(results[1], {"ok": True})
        self.assertEqual(peak, 1)
        self.assertFalse(coordinator._control_cycle_running)
