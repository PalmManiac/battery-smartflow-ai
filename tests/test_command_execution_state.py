"""Successful native command feedback advances the regulator setpoint."""

from __future__ import annotations

import unittest

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.command_execution_state import (  # noqa: E402
    confirmed_command_state_updates,
    confirmed_group_target_state_updates,
    confirmed_mode_change_timestamp,
    group_idle_output_confirmed,
)
from custom_components.battery_smartflow_ai.core.models import (  # noqa: E402
    CommandExecutionResult,
    CommandExecutionStatus,
    DeviceCommand,
)
from custom_components.battery_smartflow_ai.decision_engine import (  # noqa: E402
    advance_pv_charge_hysteresis,
)


class CommandExecutionStateTests(unittest.TestCase):
    def test_failed_group_charge_does_not_restart_mode_cooldown(self) -> None:
        timestamp = "2026-12-02T11:42:56+00:00"
        for status, reason in (
            (CommandExecutionStatus.SKIPPED, "hems_state_unknown"),
            (CommandExecutionStatus.FAILED, "group_member_command_failed"),
        ):
            with self.subTest(status=status):
                self.assertIsNone(confirmed_mode_change_timestamp(
                    previous_mode="output",
                    confirmed_mode="output",
                    result=CommandExecutionResult(status, reason),
                    timestamp=timestamp,
                ))

    def test_confirmed_group_charge_starts_mode_cooldown(self) -> None:
        timestamp = "2026-12-02T11:42:56+00:00"
        self.assertEqual(confirmed_mode_change_timestamp(
            previous_mode="output",
            confirmed_mode="input",
            result=CommandExecutionResult(CommandExecutionStatus.APPLIED, "complete"),
            timestamp=timestamp,
        ), timestamp)
        self.assertEqual(confirmed_mode_change_timestamp(
            previous_mode="output",
            confirmed_mode="input",
            result=CommandExecutionResult(
                CommandExecutionStatus.SKIPPED, "group_control_active"
            ),
            timestamp=timestamp,
        ), timestamp)

    def test_zero_export_setting_does_not_confirm_import_or_output_overshoot(self) -> None:
        for grid_import, grid_export, output in ((180, 0, 0), (0, 28, 180)):
            state = (0, 0, False)
            for _ in range(8):
                state = advance_pv_charge_hysteresis(
                    start_counter=state[0], stop_counter=state[1], latched=state[2],
                    grid_import_w=grid_import, grid_export_w=grid_export, pv_w=190,
                    pv_charge_start_export_w=0, last_output_w=output,
                )
            self.assertFalse(state[2])
        state = (0, 0, False)
        for _ in range(2):
            state = advance_pv_charge_hysteresis(
                start_counter=state[0], stop_counter=state[1], latched=state[2],
                grid_import_w=0, grid_export_w=100, pv_w=300,
                pv_charge_start_export_w=0,
            )
        self.assertTrue(state[2])

    def test_idle_group_clears_stale_output_that_blocks_pv_charge(self) -> None:
        self.assertTrue(group_idle_output_confirmed({"east": 0.0, "west": 0.0}))
        updates = confirmed_group_target_state_updates({"east": 0.0, "west": 0.0})

        self.assertEqual(updates["last_set_output_w"], 0)
        self.assertEqual(updates["last_set_input_w"], 0)
        sample = dict(
            start_counter=0,
            stop_counter=0,
            latched=False,
            grid_import_w=0.0,
            grid_export_w=350.0,
            pv_w=100.0,
            pv_charge_start_export_w=80.0,
            battery_discharge_w=0.0,
            previous_discharge_w=0.0,
        )
        self.assertEqual(
            advance_pv_charge_hysteresis(last_output_w=152.0, **sample)[0], 0
        )
        self.assertEqual(
            advance_pv_charge_hysteresis(
                last_output_w=updates["last_set_output_w"], **sample
            )[0],
            1,
        )

    def test_idle_group_waits_for_every_member_to_stop(self) -> None:
        self.assertFalse(group_idle_output_confirmed({"east": 0.0, "west": 152.0}))
        self.assertFalse(group_idle_output_confirmed({"east": 0.0, "west": None}))

    def test_group_discharge_and_charge_use_aggregate_targets(self) -> None:
        discharge = confirmed_group_target_state_updates(
            {"east": -800.0, "west": -600.0}
        )
        charge = confirmed_group_target_state_updates(
            {"east": 1000.0, "west": 900.0}
        )

        self.assertEqual(discharge["last_set_output_w"], 1400)
        self.assertEqual(discharge["last_set_input_w"], 0)
        self.assertEqual(charge["last_set_input_w"], 1900)
        self.assertEqual(charge["last_set_output_w"], 0)

    def test_applied_output_advances_previous_regulation_value(self) -> None:
        updates = confirmed_command_state_updates(
            DeviceCommand(
                "output",
                output_limit_w=807.0,
                should_write_output=True,
            ),
            CommandExecutionResult(
                CommandExecutionStatus.APPLIED,
                "awaiting_readback",
                output_written=True,
            ),
        )

        self.assertEqual(updates["last_set_mode"], "output")
        self.assertEqual(updates["last_set_output_w"], 807)
        self.assertEqual(updates["last_set_input_w"], 0)

    def test_applied_input_keeps_input_as_active_atomic_side(self) -> None:
        updates = confirmed_command_state_updates(
            DeviceCommand(
                "input",
                input_limit_w=425.0,
                output_limit_w=0.0,
                should_write_input=True,
                should_write_output=True,
            ),
            CommandExecutionResult(
                CommandExecutionStatus.APPLIED,
                "awaiting_readback",
                input_written=True,
                output_written=True,
            ),
        )

        self.assertEqual(updates["last_set_mode"], "input")
        self.assertEqual(updates["last_set_input_w"], 425)
        self.assertEqual(updates["last_set_output_w"], 0)

    def test_skipped_and_failed_commands_never_advance_cache(self) -> None:
        command = DeviceCommand(
            "output",
            output_limit_w=900.0,
            should_write_output=True,
        )

        for status in (
            CommandExecutionStatus.SKIPPED,
            CommandExecutionStatus.FAILED,
        ):
            with self.subTest(status=status):
                self.assertEqual(
                    confirmed_command_state_updates(
                        command,
                        CommandExecutionResult(
                            status,
                            "not_applied",
                            output_written=True,
                        ),
                    ),
                    {},
                )

    def test_mode_only_feedback_updates_no_power_value(self) -> None:
        updates = confirmed_command_state_updates(
            DeviceCommand("output", should_write_mode=True),
            CommandExecutionResult(
                CommandExecutionStatus.APPLIED,
                "applied",
                mode_written=True,
            ),
        )

        self.assertEqual(updates, {"last_set_mode": "output"})

    def test_matching_native_output_is_adopted_after_restart(self) -> None:
        updates = confirmed_command_state_updates(
            DeviceCommand(
                "output",
                output_limit_w=300.0,
                should_write_output=True,
            ),
            CommandExecutionResult(
                CommandExecutionStatus.SKIPPED,
                "native_setpoints_unchanged",
            ),
        )

        self.assertEqual(updates["last_set_mode"], "output")
        self.assertEqual(updates["last_set_output_w"], 300)
        self.assertEqual(updates["last_set_input_w"], 0)
        self.assertNotIn("output_write_last_success_w", updates)

    def test_matching_native_input_is_adopted_after_restart(self) -> None:
        updates = confirmed_command_state_updates(
            DeviceCommand(
                "input",
                input_limit_w=450.0,
                should_write_input=True,
            ),
            CommandExecutionResult(
                CommandExecutionStatus.SKIPPED,
                "native_setpoints_unchanged",
            ),
        )

        self.assertEqual(updates["last_set_mode"], "input")
        self.assertEqual(updates["last_set_input_w"], 450)
        self.assertEqual(updates["last_set_output_w"], 0)
        self.assertNotIn("input_write_last_success_w", updates)

    def test_other_skipped_native_reason_is_never_adopted(self) -> None:
        self.assertEqual(
            confirmed_command_state_updates(
                DeviceCommand(
                    "output",
                    output_limit_w=300.0,
                    should_write_output=True,
                ),
                CommandExecutionResult(
                    CommandExecutionStatus.SKIPPED,
                    "native_state_not_fresh",
                ),
            ),
            {},
        )


if __name__ == "__main__":
    unittest.main()
