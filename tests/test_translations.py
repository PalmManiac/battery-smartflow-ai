"""Translation coverage tests for the Beta2 language baseline."""

from __future__ import annotations

import ast
from copy import deepcopy
import json
from pathlib import Path
import unittest

from support import bootstrap


bootstrap()

from custom_components.battery_smartflow_ai import const  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "battery_smartflow_ai"
TRANSLATIONS = COMPONENT / "translations"
LANGUAGES = ("de", "en", "fr", "nl")


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def leaf_paths(value: object, prefix: tuple[str, ...] = ()) -> set[tuple[str, ...]]:
    if isinstance(value, dict):
        result: set[tuple[str, ...]] = set()
        for key, child in value.items():
            result.update(leaf_paths(child, (*prefix, key)))
        return result
    return {prefix}


def translation_keys(module_name: str) -> set[str]:
    tree = ast.parse((COMPONENT / f"{module_name}.py").read_text(encoding="utf-8"))
    keys: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name) and node.func.id == "DeviceInfo":
            continue
        for keyword in node.keywords:
            if keyword.arg != "translation_key":
                continue
            if isinstance(keyword.value, ast.Constant) and isinstance(keyword.value.value, str):
                keys.add(keyword.value.value)
    return keys


def literal_assignments(tree: ast.Module) -> dict[str, object]:
    values: dict[str, object] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        try:
            values[target.id] = ast.literal_eval(node.value)
        except (ValueError, TypeError):
            continue
    return values


def resolve_options(node: ast.AST, local_values: dict[str, object]) -> list[str] | None:
    if isinstance(node, ast.Name):
        value = local_values.get(node.id, getattr(const, node.id, None))
    else:
        try:
            value = ast.literal_eval(node)
        except (ValueError, TypeError):
            return None
    if isinstance(value, (list, tuple)) and all(isinstance(item, str) for item in value):
        return list(value)
    return None


def enum_translation_options() -> dict[tuple[str, str], set[str]]:
    result: dict[tuple[str, str], set[str]] = {}
    for platform in ("sensor", "select"):
        tree = ast.parse((COMPONENT / f"{platform}.py").read_text(encoding="utf-8"))
        local_values = literal_assignments(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            keywords = {keyword.arg: keyword.value for keyword in node.keywords if keyword.arg}
            translation_node = keywords.get("translation_key")
            options_node = keywords.get("options")
            if not isinstance(translation_node, ast.Constant) or not isinstance(
                translation_node.value, str
            ):
                continue
            if options_node is None:
                continue
            if platform == "sensor":
                device_class = keywords.get("device_class")
                if not (
                    isinstance(device_class, ast.Attribute)
                    and device_class.attr == "ENUM"
                ):
                    continue
            options = resolve_options(options_node, local_values)
            if options is not None:
                result[(platform, translation_node.value)] = set(options)
    return result


class TranslationCoverageTests(unittest.TestCase):
    def test_device_names_and_virtual_model_are_localized(self) -> None:
        expected = {
            "de": (
                "Battery SmartFlow AI – Steuerung & Planung",
                "Battery SmartFlow AI – Wirtschaft & Preise",
                "Virtuelles Gerät",
            ),
            "en": (
                "Battery SmartFlow AI – Control & Planning",
                "Battery SmartFlow AI – Economics & Prices",
                "Virtual device",
            ),
            "fr": (
                "Battery SmartFlow AI – Commande et planification",
                "Battery SmartFlow AI – Économie et prix",
                "Appareil virtuel",
            ),
            "nl": (
                "Battery SmartFlow AI – Besturing en planning",
                "Battery SmartFlow AI – Economie en prijzen",
                "Virtueel apparaat",
            ),
        }
        for language, values in expected.items():
            with self.subTest(language=language):
                devices = load_json(TRANSLATIONS / f"{language}.json")["device"]
                self.assertEqual(devices["control_and_planning"]["name"], values[0])
                self.assertEqual(devices["economics_and_prices"]["name"], values[1])
                self.assertEqual(const.virtual_device_model(language), values[2])

        self.assertEqual(const.virtual_device_model("de-DE"), "Virtuelles Gerät")
        self.assertEqual(const.virtual_device_model("es"), "Virtual device")

    def test_debug_abort_reasons_exist_on_config_flow_surface(self) -> None:
        expected = {
            "debug_recording_started",
            "debug_recording_stopped",
            "debug_recording_already_stopped",
            "debug_integration_not_loaded",
        }
        files = [
            COMPONENT / "strings.json",
            *(TRANSLATIONS / f"{lang}.json" for lang in LANGUAGES),
        ]
        for path in files:
            with self.subTest(file=path.name):
                data = load_json(path)
                self.assertTrue(expected <= set(data["config"]["abort"]))
                self.assertNotIn("abort", data["services"])

    def test_grid_mode_selector_options_are_translated(self) -> None:
        expected = {
            "none",
            "single",
            "split",
            "shelly_pro_3em",
            "shelly_pro_3em_modbus",
            "shelly_3em",
            "kostal_ksem",
        }
        files = [
            COMPONENT / "strings.json",
            *(TRANSLATIONS / f"{lang}.json" for lang in LANGUAGES),
        ]
        for path in files:
            with self.subTest(file=path.name):
                data = load_json(path)
                self.assertEqual(
                    set(data["selector"]["grid_mode"]["options"]),
                    expected,
                )

        config_flow = (COMPONENT / "config_flow.py").read_text(encoding="utf-8")
        self.assertIn('translation_key="grid_mode"', config_flow)
        self.assertNotIn('"label": "Kein Netzsensor"', config_flow)

    def test_options_ui_only_exposes_user_facing_sections(self) -> None:
        expected_steps = {
            "init",
            "general",
            "debug_start",
            "debug_stop",
            "debug_started",
            "debug_stopped",
            "training_start",
            "training_stop",
            "training_started",
            "training_stopped",
            "expert",
            "expert_cell_voltage",
            "expert_cell_voltage_config",
            "native_zendure",
            "native_zendure_device",
            "dashboard",
            "smart_mode",
        }
        files = [
            COMPONENT / "strings.json",
            *(TRANSLATIONS / f"{lang}.json" for lang in LANGUAGES),
        ]

        for path in files:
            with self.subTest(file=path.name):
                steps = load_json(path)["options"]["step"]
                self.assertEqual(set(steps), expected_steps)
                self.assertEqual(
                    set(steps["init"]["menu_options"]),
                    {
                        "general",
                        "dashboard",
                        "smart_mode",
                        "expert",
                        "native_zendure",
                        "training",
                        "debug",
                    },
                )
                self.assertEqual(
                    set(steps["debug_start"]["data"]),
                    {"duration_minutes"},
                )
                self.assertEqual(
                    set(steps["training_start"]["data"]),
                    {"duration_minutes", "direction"},
                )
                self.assertEqual(
                    set(steps["general"]["data"]),
                    {"installed_pv_wp"},
                )
                self.assertEqual(
                    set(steps["general"]["data_description"]),
                    {"installed_pv_wp"},
                )
                self.assertEqual(
                    set(steps["smart_mode"]["data"]),
                    {"native_zendure_always_smart_mode_1"},
                )
                self.assertEqual(
                    set(steps["smart_mode"]["data_description"]),
                    {"native_zendure_always_smart_mode_1"},
                )

    def test_removed_tuning_steps_are_not_reachable(self) -> None:
        tree = ast.parse((COMPONENT / "config_flow.py").read_text(encoding="utf-8"))
        method_names = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        self.assertNotIn("async_step_charge", method_names)
        self.assertNotIn("async_step_discharge", method_names)

    def test_options_save_removes_deprecated_profile_overrides(self) -> None:
        tree = ast.parse((COMPONENT / "config_flow.py").read_text(encoding="utf-8"))
        build_method = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
            and node.name == "_build_merged_options"
        )
        method_source = ast.unparse(build_method)
        self.assertIn("remove_deprecated_profile_overrides", method_source)
        self.assertNotIn("CONF_PROFILE_OVERRIDES", method_source)

    def test_all_language_files_have_the_same_keys(self) -> None:
        reference = leaf_paths(load_json(TRANSLATIONS / "de.json"))
        for language in LANGUAGES[1:]:
            with self.subTest(language=language):
                self.assertEqual(
                    leaf_paths(load_json(TRANSLATIONS / f"{language}.json")),
                    reference,
                )

    def test_strings_json_is_the_complete_english_source(self) -> None:
        strings = deepcopy(load_json(COMPONENT / "strings.json"))
        self.assertEqual(strings.pop("title"), "Battery SmartFlow AI")
        self.assertEqual(strings, load_json(TRANSLATIONS / "en.json"))

    def test_native_control_active_paths_use_compact_labels(self) -> None:
        expected = {
            "de": {"native_cloud_mqtt_active": "Cloud", "native_zensdk_active": "ZenSDK", "native_local_mqtt_active": "Lokal"},
            "en": {"native_cloud_mqtt_active": "Cloud", "native_zensdk_active": "ZenSDK", "native_local_mqtt_active": "Local"},
        }
        for language, labels in expected.items():
            states = load_json(TRANSLATIONS / f"{language}.json")["entity"]["sensor"]["native_zendure_control"]["state"]
            self.assertEqual({key: states[key] for key in labels}, labels)

    def test_entity_translation_keys_match_the_code(self) -> None:
        files = [COMPONENT / "strings.json", *(TRANSLATIONS / f"{lang}.json" for lang in LANGUAGES)]
        for platform in ("sensor", "number", "select"):
            expected = translation_keys(platform)
            if platform == "select":
                # This option-dependent entity is created outside SELECTS.
                expected.add("offgrid_mode_control")
            if platform == "sensor":
                tree = ast.parse((COMPONENT / "sensor.py").read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if not isinstance(node, ast.Call):
                        continue
                    if not (
                        isinstance(node.func, ast.Name)
                        and node.func.id == "NativeHardwareSensorDescription"
                    ):
                        continue
                    keywords = {keyword.arg: keyword.value for keyword in node.keywords}
                    if "key" not in keywords:
                        for keyword in node.keywords:
                            if (
                                keyword.arg == "translation_key"
                                and isinstance(keyword.value, ast.Constant)
                                and isinstance(keyword.value.value, str)
                            ):
                                expected.add(keyword.value.value)
                expected.update(
                    {"learned_planning_coverage_end", "learned_planning_pv_forecast_credit_kwh"}
                )
                for node in ast.walk(tree):
                    if not isinstance(node, ast.Assign):
                        continue
                    if not any(
                        isinstance(target, ast.Name)
                        and target.id == "_DOCUMENTED_ZENDURE_STATUS_SENSORS"
                        for target in node.targets
                    ):
                        continue
                    expected.update(item[1] for item in ast.literal_eval(node.value))
            for path in files:
                with self.subTest(platform=platform, file=path.name):
                    actual = set(load_json(path)["entity"][platform])
                    self.assertEqual(actual, expected)

    def test_every_enum_state_is_translated(self) -> None:
        enum_options = enum_translation_options()
        files = [COMPONENT / "strings.json", *(TRANSLATIONS / f"{lang}.json" for lang in LANGUAGES)]
        for (platform, key), expected in enum_options.items():
            if (platform, key) == ("sensor", "device_profile"):
                # Model identifiers are intentionally displayed unchanged.
                continue
            for path in files:
                with self.subTest(platform=platform, key=key, file=path.name):
                    entity = load_json(path)["entity"][platform][key]
                    self.assertEqual(set(entity.get("state", {})), expected)


if __name__ == "__main__":
    unittest.main()
