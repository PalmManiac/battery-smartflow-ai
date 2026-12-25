"""Tests for mapping coordinator diagnostics into V4.4.0 samples."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from support import bootstrap


bootstrap()

from custom_components.battery_smartflow_ai.debug_sample_builder import (  # noqa: E402
    build_debug_sample,
    build_entity_diagnostics,
    configured_entity_availability,
    configured_entity_snapshot,
)


class DebugSampleBuilderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 8, 12, 12, 0, tzinfo=timezone.utc)

    def test_forecast_config_entries_report_provider_status(self) -> None:
        sample = build_debug_sample(
            timestamp=self.now,
            details={"forecast_status": "available", "forecast_gross_tomorrow_kwh": 0.734},
            configured_entities={"pv_forecast_config_entries": ["east", "west"]},
        ).as_dict()
        diagnostic = sample["raw_values"]["entities"]["pv_forecast_config_entries"]
        self.assertEqual(diagnostic["status"], "available")
        self.assertEqual(diagnostic["count"], 2)
        self.assertTrue(diagnostic["available"])

    def test_import_forecast_trace_is_in_price_debug_section(self) -> None:
        trace = {"result": "no_usable_forecast", "sources": [
            {"source_index": 0, "forecast_item_count": 232, "point_count": 0}
        ]}
        sample = build_debug_sample(
            timestamp=self.now,
            details={"price_now": 0.3861569, "import_price_forecast_trace": trace},
        )
        self.assertEqual(sample.prices["import_price_forecast_trace"], trace)

    def test_groups_existing_diagnostics_without_inventing_missing_values(self) -> None:
        details = {
            "soc": 56.5,
            "pv_w": 840.0,
            "configured_ac_charge_limit": 800.0,
            "deficit": 120.0,
            "price_now": 0.21,
            "economics_average_battery_charge_price": 0.38,
            "season_mode": "summer",
            "decision_action": "charge",
            "decision_reason": "pv_surplus",
            "automatic_strategy_active": True,
            "automatic_strategy_reason": "balanced",
            "charge_source_allocation_active": True,
            "charge_source_allocation_reason": "mixed_pv_grid_charge",
            "charge_total_target_w": 900.0,
            "charge_pv_allocated_w": 400.0,
            "charge_grid_requested_w": 500.0,
            "charge_device_input_w": 900.0,
            "regulation_strategy_intent": "charge",
            "regulation_strategy_priority": 40,
            "regulation_grid_avg_short_w": 110.0,
            "regulation_raw_target_w": 500.0,
            "regulation_command_ac_mode": "input",
            "regulation_command_should_write_input": True,
            "learned_planning_status": "ready",
            "learned_planning_required_charge_energy_kwh": 1.2,
            "forecast_status": "ready",
            "forecast_tomorrow_kwh": 8.4,
            "pv_outlook": "high",
            "charge_commit_active": True,
            "charge_commit_reason": "learned_window",
            "full_charge_maintenance_state": "charging_to_full",
            "full_charge_maintenance_block_reason": "none",
            "full_charge_maintenance_active": True,
            "set_mode": "input",
            "set_input_w": 500,
            "mode_write_requested": "input",
            "mode_write_entity_state_before_write": "output",
            "mode_write_live_entity_state": "input",
            "mode_write_last_success": "input",
            "input_write_requested_w": 500,
            "input_write_effective_w": 500,
            "input_write_skipped": False,
            "command_effectiveness_status": "effective",
        }

        result = build_debug_sample(timestamp=self.now, details=details).as_dict()

        self.assertEqual(result["raw_values"]["soc"], 56.5)
        self.assertEqual(
            result["raw_values"]["configured_ac_charge_limit"],
            800.0,
        )
        self.assertNotIn("battery_ac_power_raw", result["raw_values"])
        self.assertEqual(result["prices"]["price_now"], 0.21)
        self.assertEqual(
            result["prices"]["economics_average_battery_charge_price"],
            0.38,
        )
        self.assertEqual(result["strategy"]["decision_action"], "charge")
        self.assertEqual(result["strategy"]["season_mode"], "summer")
        self.assertTrue(result["strategy"]["automatic"]["strategy_active"])
        self.assertEqual(
            result["planning"]["full_charge_maintenance"]["state"],
            "charging_to_full",
        )
        self.assertEqual(result["strategy"]["intent"]["intent"], "charge")
        allocation = result["strategy"]["charge_source_allocation"]
        self.assertTrue(allocation["active"])
        self.assertEqual(allocation["reason"], "mixed_pv_grid_charge")
        self.assertEqual(allocation["charge_total_target_w"], 900.0)
        self.assertEqual(allocation["charge_pv_allocated_w"], 400.0)
        self.assertEqual(allocation["charge_grid_requested_w"], 500.0)
        self.assertEqual(allocation["charge_device_input_w"], 900.0)
        self.assertEqual(result["regulation"]["grid_avg_short_w"], 110.0)

        self.assertNotIn("command_ac_mode", result["regulation"])
        self.assertEqual(result["planning"]["learned"]["status"], "ready")
        self.assertEqual(result["planning"]["forecast"]["pv_outlook"], "high")
        self.assertTrue(result["planning"]["charge_commit"]["active"])
        self.assertEqual(result["command"]["requested"]["set_input_w"], 500)
        self.assertEqual(result["command"]["regulation"]["ac_mode"], "input")
        self.assertEqual(result["command"]["mode_write"]["requested"], "input")
        self.assertEqual(
            result["command"]["mode_write"]["entity_state_before_write"],
            "output",
        )
        self.assertEqual(
            result["command"]["mode_write"]["live_entity_state"],
            "input",
        )
        self.assertEqual(
            result["command"]["mode_write"]["last_success"],
            "input",
        )
        self.assertNotIn("entity_state", result["command"]["mode_write"])
        self.assertEqual(result["command"]["input_write"]["effective_w"], 500)
        self.assertEqual(result["command"]["effectiveness"]["status"], "effective")

    def test_soc_gap_fallback_is_captured_with_its_age_and_source(self) -> None:
        sample = build_debug_sample(
            timestamp=self.now,
            details={
                "soc": 56.5,
                "soc_source": "last_valid_grace",
                "soc_sensor_gap_fallback": True,
                "soc_sensor_gap_age_seconds": 42.0,
                "soc_sensor_gap_grace_seconds": 120.0,
                "soc_cached_value_pct": 56.5,
            },
        )

        raw_values = sample.as_dict()["raw_values"]
        self.assertEqual(raw_values["soc_source"], "last_valid_grace")
        self.assertTrue(raw_values["soc_sensor_gap_fallback"])
        self.assertEqual(raw_values["soc_sensor_gap_age_seconds"], 42.0)
        self.assertEqual(raw_values["soc_sensor_gap_grace_seconds"], 120.0)
        self.assertEqual(raw_values["soc_cached_value_pct"], 56.5)

    def test_groups_optional_control_timing_measurements(self) -> None:
        result = build_debug_sample(
            timestamp=self.now,
            details={
                "timing_cycle_observed_at": "2026-08-12T12:00:00+00:00",
                "timing_cycle_completed_at": "2026-08-12T12:00:00.180000+00:00",
                "timing_cycle_duration_seconds": 0.18,
                "timing_grid_acquisition_seconds": 0.025,
                "timing_grid_state_age_seconds": 0.7,
                "timing_grid_source": "single",
                "timing_technical_decision_seconds": 0.002,
                "timing_command_execution_seconds": 0.11,
                "timing_private_identifier": "must-not-be-captured",
            },
        ).as_dict()

        self.assertEqual(
            result["timing"]["cycle_observed_at"],
            "2026-08-12T12:00:00+00:00",
        )
        self.assertEqual(result["timing"]["cycle_duration_seconds"], 0.18)
        self.assertEqual(result["timing"]["grid_state_age_seconds"], 0.7)
        self.assertEqual(result["timing"]["grid_source"], "single")
        self.assertNotIn("private_identifier", result["timing"])

    def test_groups_feedforward_shadow_diagnostics_under_regulation(self) -> None:
        result = build_debug_sample(
            timestamp=self.now,
            details={
                "regulation_feedforward_shadow_available": True,
                "regulation_feedforward_shadow_reason": (
                    "candidate_only_no_control_change"
                ),
                "regulation_feedforward_shadow_candidate_power_w": 850.0,
                "regulation_feedforward_shadow_measurement_age_seconds": 2.0,
            },
        ).as_dict()

        self.assertTrue(result["regulation"]["feedforward_shadow_available"])
        self.assertEqual(
            result["regulation"]["feedforward_shadow_candidate_power_w"],
            850.0,
        )

    def test_sample_omits_repeated_profile_and_healthy_entity_details(self) -> None:
        result = build_debug_sample(
            timestamp=self.now,
            details={
                "soc": 50.0,
                "regulation_grid_now_w": 10.0,
                "regulation_profile_target_import_w": 10.0,
            },
            configured_entities={
                "soc": "sensor.private_battery_name",
                "pv": "sensor.private_pv_name",
            },
            entity_availability={"soc": True, "pv": False},
        ).as_dict()

        self.assertEqual(result["regulation"]["grid_now_w"], 10.0)
        self.assertNotIn("profile_target_import_w", result["regulation"])
        self.assertNotIn("soc", result["raw_values"]["entities"])
        self.assertNotIn("offgrid", result["raw_values"]["entities"])
        self.assertEqual(
            result["raw_values"]["entities"]["pv"]["status"],
            "unavailable",
        )
        self.assertNotIn(
            "entity_id",
            result["raw_values"]["entities"]["pv"],
        )

    def test_entity_diagnostics_distinguish_all_availability_states(self) -> None:
        result = build_entity_diagnostics(
            {
                "soc": "sensor.battery_soc",
                "pv": "sensor.pv_power",
                "offgrid": None,
                "optional_cell_voltage": "sensor.lowest_cell_voltage",
            },
            {
                "soc": True,
                "pv": False,
                "optional_cell_voltage": None,
            },
        )

        self.assertEqual(result["soc"]["status"], "available")
        self.assertEqual(result["pv"]["status"], "unavailable")
        self.assertEqual(result["offgrid"]["status"], "not_configured")
        self.assertEqual(result["optional_cell_voltage"]["status"], "unknown")

    def test_builder_filters_secrets_before_returning_sample(self) -> None:
        sample = build_debug_sample(
            timestamp=self.now,
            details={
                "decision_reason": "test",
                "regulation_command_reason": {"api_key": "must-not-leak"},
            },
            configured_entities={"token_sensor": "sensor.harmless"},
            entity_availability={"token_sensor": False},
        )

        result = sample.as_dict()

        self.assertEqual(
            result["command"]["regulation"]["reason"]["api_key"],
            "[REDACTED]",
        )
        self.assertEqual(
            result["raw_values"]["entities"]["token_sensor"],
            "[REDACTED]",
        )

    def test_availability_skips_structured_forecast_source_selection(self) -> None:
        requested: list[str] = []

        def get_state(entity_id: str):
            requested.append(entity_id)
            return object() if entity_id == "sensor.battery_soc" else None

        result = configured_entity_availability(
            {
                "soc": "sensor.battery_soc",
                "pv_forecast_config_entries": ["forecast-east", "forecast-west"],
                "optional": None,
            },
            get_state,
        )

        self.assertEqual(requested, ["sensor.battery_soc"])
        self.assertTrue(result["soc"])
        self.assertIsNone(result["pv_forecast_config_entries"])
        self.assertIsNone(result["optional"])

    def test_source_mapping_changes_do_not_change_built_sample(self) -> None:
        details = {"soc": 40.0, "automatic_strategy_active": True}
        sample = build_debug_sample(timestamp=self.now, details=details)

        details["soc"] = 99.0
        details["automatic_strategy_active"] = False

        result = sample.as_dict()
        self.assertEqual(result["raw_values"]["soc"], 40.0)
        self.assertTrue(result["strategy"]["automatic"]["strategy_active"])

    def test_captures_unclassified_details_and_native_state(self) -> None:
        sample = build_debug_sample(
            timestamp=self.now,
            details={
                "new_sensor_or_state": {"value": 12, "validity": "valid"},
                "soc": 55,
            },
            native_state={"device_state": {"pv_power_w": {"value": 42}}},
        ).as_dict()

        self.assertEqual(
            sample["additional"]["new_sensor_or_state"]["value"], 12
        )
        self.assertEqual(sample["native_state"]["device_state"]["pv_power_w"]["value"], 42)

    def test_captures_safe_idle_trigger_and_command_outcome(self) -> None:
        sample = build_debug_sample(
            timestamp=self.now,
            details={
                "decision_reason": "native_capacity_unavailable",
                "safe_idle_event": {
                    "trigger": "native_capacity_unavailable",
                    "trigger_values": {"capacity_status": "pack_count_unavailable"},
                    "command": {
                        "path": "safe_idle",
                        "requested_output_limit_w": 0.0,
                        "backend_result_status": "applied",
                        "output_written": True,
                    },
                },
            },
            configured_entities={"grid_power": "sensor.grid_power"},
            entity_availability={"grid_power": False},
            native_state={"status": "captured"},
        ).as_dict()

        self.assertEqual(
            sample["strategy"]["decision_reason"],
            "native_capacity_unavailable",
        )
        self.assertEqual(
            sample["command"]["safe_idle"]["trigger_values"][
                "capacity_status"
            ],
            "pack_count_unavailable",
        )
        self.assertEqual(
            sample["command"]["safe_idle"]["command"][
                "requested_output_limit_w"
            ],
            0.0,
        )
        self.assertTrue(
            sample["command"]["safe_idle"]["command"][
                "output_written"
            ]
        )
        self.assertEqual(
            sample["raw_values"]["entities"]["grid_power"]["status"],
            "unavailable",
        )
        self.assertEqual(sample["native_state"]["status"], "captured")

    def test_configured_entity_snapshot_captures_state_and_safe_metadata(self) -> None:
        class State:
            state = "123.4"
            attributes = {
                "unit_of_measurement": "W",
                "device_class": "power",
                "state_class": "measurement",
                "ip_address": "192.168.1.20",
                "friendly_name": "Private Entity Name",
            }
            last_changed = self.now
            last_updated = self.now

        snapshot = configured_entity_snapshot(
            {"grid_power": "sensor.private_grid_power"},
            lambda _entity_id: State(),
        )

        self.assertEqual(snapshot["grid_power"]["state"], "123.4")
        self.assertEqual(snapshot["grid_power"]["attributes"]["unit_of_measurement"], "W")
        self.assertNotIn("ip_address", snapshot["grid_power"]["attributes"])
        self.assertNotIn("friendly_name", snapshot["grid_power"]["attributes"])
        self.assertNotIn("entity_id", snapshot["grid_power"])


if __name__ == "__main__":
    unittest.main()
