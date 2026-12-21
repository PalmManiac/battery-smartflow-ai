"""Verify group diagnostics do not confuse requests, reports and measurements."""

import unittest
from types import SimpleNamespace

from custom_components.battery_smartflow_ai.core.models.device import (
    CommandExecutionResult,
    CommandExecutionStatus,
)
from custom_components.battery_smartflow_ai.core.models.regulation import DeviceCommand
from custom_components.battery_smartflow_ai.core.models.states import (
    MeasuredValue,
    ValueValidity,
)
from custom_components.battery_smartflow_ai.group_control_diagnostics import (
    build_group_control_diagnostics,
)
from custom_components.battery_smartflow_ai.hardware.zendure.privacy import (
    public_device_id,
)


class GroupControlDiagnosticsTests(unittest.TestCase):
    def test_targets_and_observations_are_separate_and_ids_are_private(self) -> None:
        value = MeasuredValue.available
        absent = MeasuredValue.absent(ValueValidity.UNAVAILABLE)
        state = SimpleNamespace(
            setpoints=SimpleNamespace(
                input_limit_w=value(200), output_limit_w=value(0)
            ),
            ac_input_power_w=value(180),
            charge_power_w=value(170),
            discharge_power_w=absent,
        )
        result = build_group_control_diagnostics(
            {
                "serial-a": DeviceCommand("input", input_limit_w=300),
                "serial-b": DeviceCommand("input", input_limit_w=100),
            },
            {"serial-a": state},
            status="group_handover:serial-a",
            results=[
                (
                    "serial-a",
                    CommandExecutionResult(CommandExecutionStatus.SKIPPED, "test"),
                )
            ],
            phase="handover_stop",
        )
        self.assertEqual(result["status"], "group_handover")
        self.assertEqual(result["phase"], "handover_stop")
        self.assertEqual(result["allocated_signed_w"], 400)
        member = result["members"][public_device_id("serial-a")]
        self.assertEqual(member["target_input_w"], 300)
        self.assertEqual(member["requested_input_w"], 0)
        self.assertIsNone(
            result["members"][public_device_id("serial-b")]["requested_input_w"]
        )
        self.assertEqual(member["reported_input_limit_w"], 200)
        self.assertEqual(member["measured_ac_input_w"], 180)
        self.assertIsNone(member["measured_discharge_w"])
        self.assertEqual(member["command_result"], "skipped")
        self.assertEqual(
            result["members"][public_device_id("serial-b")]["command_result"],
            "not_sent",
        )
        self.assertNotIn("serial-a", str(result))

    def test_group_target_is_separate_from_allocated_power(self):
        result = build_group_control_diagnostics(
            {"a": DeviceCommand("output", output_limit_w=400,
                                metadata={"group_target_w": -500}),
             "b": DeviceCommand("output", output_limit_w=80,
                                metadata={"group_target_w": -500})},
            {}, status="group_control_active",
        )
        self.assertEqual(result["group_target_w"], -500)
        self.assertEqual(result["allocated_signed_w"], -480)
