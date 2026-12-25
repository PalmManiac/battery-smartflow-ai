"""Group health readings and operational SoC limits."""

import sys
import unittest
from datetime import UTC, datetime, timedelta
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from support import bootstrap

bootstrap()

helpers = ModuleType("homeassistant.helpers")
aiohttp = ModuleType("homeassistant.helpers.aiohttp_client")
aiohttp.async_get_clientsession = lambda _hass: None
sys.modules.setdefault("homeassistant.helpers", helpers)
sys.modules.setdefault("homeassistant.helpers.aiohttp_client", aiohttp)

from custom_components.battery_smartflow_ai.group_health import (
    group_health_metrics,
    group_soc_limits,
    group_system_temperature,
    selected_group_soc_limits,
    valid_soc_limits,
)
from custom_components.battery_smartflow_ai.native_zendure_runtime import (
    NativeZendureRuntime,
)


class GroupHealthTests(unittest.TestCase):
    def test_system_temperature_is_separate_from_pack_temperature(self):
        now = datetime.now(UTC)

        def system(name, temperature, age=0, online=True):
            return SimpleNamespace(
                public_id=name, display_name=name, online=online,
                measurements={"temperature_c": SimpleNamespace(
                    valid=True, value=temperature, observed_at=now - timedelta(seconds=age)
                )},
            )

        systems = {"a": system("A", 32.5), "b": system("B", 41.2),
                   "other": system("Other", 90)}
        value, details = group_system_temperature(["a", "b"], systems, now=now)
        self.assertEqual(value, 41.2)
        self.assertEqual(details["hottest_system_name"], "B")
        self.assertEqual(details["temperatures_c"], {"A": 32.5, "B": 41.2})
        for invalid in (system("B", 41, age=181), system("B", 41, online=False),
                        system("B", float("nan")), system("B", True)):
            systems["b"] = invalid
            self.assertEqual(group_system_temperature(["a", "b"], systems, now=now),
                             (None, None))
        self.assertEqual(group_system_temperature(["a", "missing"], systems, now=now),
                         (None, None))

    def test_group_extremes_use_only_members(self):
        readings = {
            "a": [{"temperature_c": 24.1, "cell_min_v": 3.21}],
            "b": [{"temperature_c": 28.7, "cell_min_v": 3.18},
                  {"temperature_c": 26.3, "cell_min_v": 3.24}],
            "other": [{"temperature_c": 50, "cell_min_v": 2.9}],
        }
        self.assertEqual(group_health_metrics(["a", "b"], readings), {
            "battery_max_temperature_c": 28.7, "battery_min_cell_voltage_v": 3.18,
        })

    def test_missing_values_do_not_look_complete(self):
        readings = {
            "a": [{"temperature_c": 24, "cell_min_v": 3.2}],
            "b": [{"temperature_c": None, "cell_min_v": 3.1}],
        }
        result = group_health_metrics(["a", "b"], readings)
        self.assertIsNone(result["battery_max_temperature_c"])
        self.assertEqual(result["battery_min_cell_voltage_v"], 3.1)
        self.assertTrue(all(v is None for v in group_health_metrics(["a", "c"], readings).values()))
        readings["b"][0]["cell_min_v"] = float("nan")
        self.assertIsNone(group_health_metrics(["a", "b"], readings)["battery_min_cell_voltage_v"])

    def test_group_limits_are_independent_and_default_to_instance(self):
        settings = {"garden": {"min": 15, "max": 95}}
        self.assertEqual(group_soc_limits(settings, "garden", 10, 100), (15, 95))
        self.assertEqual(group_soc_limits(settings, "front", 10, 100), (10, 100))
        self.assertEqual(group_soc_limits({"garden": {"min": 99, "max": 50}},
                                          "garden", 10, 100), (10, 100))
        for pair in ((50, 50), (-1, 100), (10, 101), (float("nan"), 90), (True, 90)):
            self.assertIsNone(valid_soc_limits(*pair))
        groups = {
            "garden": {"members": ["a", "b"], "control_enabled": True},
            "front": {"members": ["c"], "control_enabled": False},
        }
        settings["front"] = {"min": 25, "max": 80}
        self.assertEqual(selected_group_soc_limits(groups, "b", settings, 10, 100), (15, 95))
        self.assertEqual(selected_group_soc_limits(groups, "c", settings, 10, 100), (10, 100))
        self.assertEqual(selected_group_soc_limits(groups, "other", settings, 10, 100), (10, 100))

    def test_native_readings_require_complete_fresh_pack_inventory(self):
        now = datetime.now(UTC)

        def measured(value, age=0):
            return SimpleNamespace(value=value, valid=True, observed_at=now - timedelta(seconds=age))

        pack = SimpleNamespace(pack_id="p", temperature_c=measured(28), cell_min_v=measured(3.2, 600))
        state = SimpleNamespace(packs=[pack], diagnostics={"packNum": measured(1)})
        runtime = object.__new__(NativeZendureRuntime)
        runtime._bootstrap = None
        runtime._inventory = SimpleNamespace(devices={"a": None})
        with patch.object(runtime, "fresh_device_state_map", return_value={"a": state}):
            readings = runtime.group_health_readings()
            self.assertEqual(readings["a"][0]["temperature_c"], 28)
            self.assertIsNone(readings["a"][0]["cell_min_v"])
            state.diagnostics["packNum"] = measured(2)
            self.assertEqual(runtime.group_health_readings(), {})
