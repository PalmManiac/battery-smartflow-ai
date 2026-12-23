"""Exercise the notice acknowledgement without requiring Home Assistant."""

import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock


def coordinator_method(name):
    path = Path(__file__).parents[1] / "custom_components/battery_smartflow_ai/coordinator.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
               and node.name == "ZendureSmartFlowCoordinator")
    method = next(node for node in cls.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                  and node.name == name)
    module = ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[]))
    namespace = {}
    exec(compile(module, str(path), "exec"), namespace)  # noqa: S102
    return namespace[name]


def test_acknowledgement_publishes_remaining_notices_without_full_refresh():
    acknowledge = coordinator_method("async_acknowledge_cell_notice")
    first, second = {"id": "first"}, {"id": "second"}
    coordinator = SimpleNamespace(
        _persist={"adaptive_cell_notices": [first, second]},
        data={"details": {"adaptive_cell_notices": [first, second], "other": 1}},
        _save=AsyncMock(),
        async_set_updated_data=Mock(),
    )
    asyncio.run(acknowledge(coordinator, "first"))
    coordinator._save.assert_awaited_once()
    coordinator.async_set_updated_data.assert_called_once_with({
        "details": {"adaptive_cell_notices": [second], "other": 1},
    })
    assert coordinator._persist["adaptive_cell_notices"] == [second]


def test_threshold_reads_current_options():
    get_setting = coordinator_method("_get_setting")
    coordinator = SimpleNamespace(entry=SimpleNamespace(options={"cell_voltage_warning": 3.15}))
    assert get_setting(coordinator, "cell_voltage_warning", 3.1) == 3.15
    coordinator.entry.options["cell_voltage_warning"] = 3.2
    assert get_setting(coordinator, "cell_voltage_warning", 3.1) == 3.2
    assert get_setting(coordinator, "missing", 3.1) == 3.1
