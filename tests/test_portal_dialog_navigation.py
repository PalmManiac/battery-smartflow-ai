"""Regression tests for opening portal-only options dialogs."""

import asyncio
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from test_native_beta2 import load_flow_namespace

ROOT = Path(__file__).resolve().parents[1]


def test_dashboard_dispatches_portal_editors_without_saving_settings():
    flow = load_flow_namespace()["ZendureSmartFlowOptionsFlow"]()
    flow.config_entry = SimpleNamespace(options={"hems_dashboard_enabled": True})
    flow.async_abort = lambda **kwargs: {"abort": kwargs["reason"]}
    actions = {
        "systems_groups": "async_step_systems_groups",
        "group_create": "async_step_group_create",
        "group_edit_select": "async_step_group_edit_select",
        "group_remove": "async_step_group_remove",
        "energy_scopes": "async_step_energy_scopes",
        "electrical_topology": "async_step_electrical_topology",
    }

    menu = asyncio.run(flow.async_step_init())["menu_options"]
    assert "dashboard" in menu
    assert "energy_scopes" not in menu
    assert "electrical_topology" not in menu
    form = asyncio.run(flow.async_step_dashboard())
    schema = form["data_schema"]
    for action, method in actions.items():
        assert callable(getattr(flow, method))
        handler = AsyncMock(return_value={"opened": method})
        setattr(flow, method, handler)
        data = schema({"_portal_action": action})
        assert asyncio.run(flow.async_step_dashboard(data)) == {"opened": method}
        handler.assert_awaited_once_with()
    assert asyncio.run(flow.async_step_dashboard(schema({"_portal_action": "unknown"}))) == {
        "abort": "invalid_portal_action"
    }
    assert flow.config_entry.options == {"hems_dashboard_enabled": True}


def test_portal_navigation_uses_valid_home_assistant_flow_routes():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for the frontend navigation test")
    version = subprocess.check_output([node, "--version"], text=True).strip()
    if int(version.lstrip("v").split(".")[0]) < 18:
        pytest.skip("Node.js 18 or newer is required for the frontend navigation test")
    subprocess.run([node, str(ROOT / "tests" / "portal_dialog_navigation.cjs")], check=True)
    subprocess.run([node, str(ROOT / "tests" / "portal_sensor_search.cjs")], check=True)
