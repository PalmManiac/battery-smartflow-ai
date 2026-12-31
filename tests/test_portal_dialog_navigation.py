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
        "cell_protection_settings": "async_step_cell_protection_settings",
    }

    menu = asyncio.run(flow.async_step_init())["menu_options"]
    assert "dashboard" in menu
    assert "cell_protection_settings" in menu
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


def test_cell_protection_settings_require_prerequisites_and_preserve_other_options():
    flow = load_flow_namespace()["ZendureSmartFlowOptionsFlow"]()
    flow.config_entry = SimpleNamespace(options={"other_option": 42})
    initial = asyncio.run(flow.async_step_cell_protection_settings())
    assert initial["step_id"] == "cell_protection_settings"
    invalid = asyncio.run(flow.async_step_cell_protection_settings({
        "adaptive_cell_protection": True,
    }))
    assert invalid["errors"] == {"base": "invalid_cell_protection_dependencies"}
    result = asyncio.run(flow.async_step_cell_protection_settings({
        "expert_mode_enabled": True,
        "cell_voltage_protection_enabled": True,
        "adaptive_cell_protection": True,
        "full_charge_maintenance_enabled": False,
    }))
    assert result["data"]["other_option"] == 42
    assert result["data"]["adaptive_cell_protection"] is True
    assert result["data"]["full_charge_maintenance_enabled"] is False
    assert result["data"]["cell_notice_interval_min"] == 60
    assert result["data"]["cell_idle_monitoring"] is False
    invalid_idle = asyncio.run(flow.async_step_cell_protection_settings({
        "cell_idle_warning_v": 3.10,
        "cell_idle_critical_v": 3.15,
    }))
    assert invalid_idle["errors"] == {"base": "invalid_cell_idle_thresholds"}


def test_external_cooling_mapping_is_preserved_when_clear_mapping_is_false():
    flow = load_flow_namespace()["ZendureSmartFlowOptionsFlow"]()
    existing_mapping = {
        "fan_entity_id": "switch.cooling",
        "mode": "automatic",
        "upper_temp_c": 40.0,
        "lower_temp_c": 35.0,
    }
    flow.config_entry = SimpleNamespace(options={
        "native_zendure_device_setups": {
            "devices": {"system-1": {"display_name": "SolarFlow"}},
        },
        "external_cooling": {"system-1": existing_mapping},
    })
    flow._external_cooling_system_id = "system-1"

    result = asyncio.run(flow.async_step_external_cooling_fan({
        "fan_entity_id": "switch.cooling",
        "clear_mapping": False,
    }))

    assert result["data"]["external_cooling"]["system-1"] == existing_mapping


def test_portal_navigation_uses_valid_home_assistant_flow_routes():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for the frontend navigation test")
    version = subprocess.check_output([node, "--version"], text=True).strip()
    if int(version.lstrip("v").split(".")[0]) < 18:
        pytest.skip("Node.js 18 or newer is required for the frontend navigation test")
    subprocess.run([node, str(ROOT / "tests" / "portal_dialog_navigation.cjs")], check=True)
    subprocess.run([node, str(ROOT / "tests" / "portal_entity_selector_domains.cjs")], check=True)
    subprocess.run([node, str(ROOT / "tests" / "portal_sensor_search.cjs")], check=True)
