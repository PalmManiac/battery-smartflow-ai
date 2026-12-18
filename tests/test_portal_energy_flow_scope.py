"""Regression coverage for the portal's selected energy scope."""

import unittest

from custom_components.battery_smartflow_ai.energy_scopes import selected_energy_scope


class PortalEnergyFlowScopeTests(unittest.TestCase):
    def setUp(self):
        self.groups = {
            "groups": {
                "home": {"members": ["device-a", "device-b"]},
                "other": {"members": ["device-c"]},
            }
        }
        self.scopes = {
            "version": 1,
            "scopes": {
                "home-meter": {
                    "name": "Home",
                    "group_ids": ["home"],
                    "grid_mode": "split",
                    "grid_import_entities": ["sensor.import"],
                    "grid_export_entities": ["sensor.export"],
                },
                "other-meter": {
                    "name": "Other",
                    "group_ids": ["other"],
                    "grid_mode": "signed",
                    "grid_power_entities": ["sensor.other"],
                },
            },
        }

    def test_selects_only_the_selected_devices_group(self):
        scope = selected_energy_scope(self.groups, self.scopes, "device-b")
        self.assertEqual(scope["grid_import_entities"], ["sensor.import"])
        other = selected_energy_scope(self.groups, self.scopes, "device-c")
        self.assertEqual(other["grid_power_entities"], ["sensor.other"])

    def test_no_scope_for_ungrouped_or_unselected_device(self):
        for device in (None, "", "unknown"):
            self.assertEqual(selected_energy_scope(self.groups, self.scopes, device), {})

    def test_explicit_no_grid_scope_is_preserved(self):
        self.scopes["scopes"]["home-meter"] = {
            "name": "Home", "group_ids": ["home"], "grid_mode": "none"
        }
        scope = selected_energy_scope(self.groups, self.scopes, "device-a")
        self.assertEqual(scope["grid_mode"], "none")
        self.assertEqual(scope["grid_import_entities"], [])
