"""Fail-closed Cloud MQTT command mapping and verification contracts."""

from __future__ import annotations

import asyncio
import unittest
from base64 import b64encode
from datetime import datetime, timedelta, timezone

from custom_components.battery_smartflow_ai.core.models import (
    DeviceCommand,
    ZendureTransport,
)
from custom_components.battery_smartflow_ai.hardware.zendure.cloud import (
    ZendureCloudClient,
)
from custom_components.battery_smartflow_ai.hardware.zendure.cloud_mqtt_commands import (
    CloudCommandStatus,
    ZendureCloudCommandAdapter,
    map_cloud_command,
    plan_cloud_command,
)
from custom_components.battery_smartflow_ai.native_command_verification import (
    CommandVerificationStatus,
    NativeCommandVerificationManager,
)
from custom_components.battery_smartflow_ai.native_device_command_gate import (
    AuthorizedNativeCommand,
)


class Response:
    def __init__(self, data): self.data = data
    async def json(self): return self.data


async def bootstrap(model="SolarFlow 2400 AC"):
    token = b64encode(b"https://api.example.com.app-key").decode()
    async def post(*_args, **_kwargs):
        return Response({"code": 200, "success": True, "data": {
            "deviceList": [{"deviceKey": "main-1", "productKey": "product-a", "productModel": model, "snNumber": "serial-1", "online": True}],
            "mqtt": {"clientId": "client-secret", "url": "broker:1883", "username": "user-secret", "password": "pass-secret"},
        }})
    return await ZendureCloudClient(post).async_discover(token)


def envelope(command, *, device_id="cloud_mqtt:main-1", transport=ZendureTransport.CLOUD_MQTT):
    return AuthorizedNativeCommand("correlation-1", device_id, transport, command)


class Publisher:
    def __init__(self, result=True):
        self.result = result
        self.calls = []
    def write_properties(self, product_id, device_id, writes):
        self.calls.append((product_id, device_id, writes))
        return self.result

    def invoke_function(
        self, product_id, device_id, invocation, message_id, timestamp
    ):
        if not hasattr(self, "invocations"):
            self.invocations = []
        self.invocations.append(
            (product_id, device_id, invocation, message_id, timestamp)
        )
        return self.result


class CloudCommandMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = asyncio.run(bootstrap())

    def test_maps_mode_limits_and_soc_in_explicit_order(self):
        command = DeviceCommand(
            "input", input_limit_w=123, output_limit_w=0,
            min_soc_pct=10.5, max_soc_pct=93,
            should_write_mode=True, should_write_input=True,
            should_write_output=True, should_write_min_soc=True,
            should_write_max_soc=True,
        )
        product, device, writes = map_cloud_command(
            envelope(command), self.data, first_message_id=4, timestamp=100
        )
        self.assertEqual((product, device), ("product-a", "main-1"))
        self.assertEqual(
            [(item.property_name, item.value, item.message_id) for item in writes],
            [("smartMode", 1, 4), ("acMode", 1, 5), ("outputLimit", 0, 6), ("inputLimit", 123, 7), ("minSoc", 105, 8), ("socSet", 930, 9)],
        )

    def test_output_mode_and_valid_zero_are_preserved(self):
        command = DeviceCommand(
            "output", output_limit_w=0, should_write_mode=True,
            should_write_input=False, should_write_output=True,
            metadata={"native_offgrid_power_w": 0},
        )
        *_, writes = map_cloud_command(envelope(command), self.data, first_message_id=1, timestamp=1)
        self.assertEqual([(item.property_name, item.value) for item in writes], [("smartMode", 0), ("acMode", 2), ("outputLimit", 0), ("inputLimit", 0)])

    def test_zero_command_uses_model_standby_smart_mode(self):
        for model, offgrid_power, expected in (
            ("SolarFlow 2400 AC", 0, 0),
            ("SolarFlow 2400 AC", None, 1),
            ("SolarFlow 2400 AC", 12, 1),
            ("SolarFlow 2400 Pro", 0, 1),
            ("SolarFlow 2400 AC+", 0, 1),
            ("SolarFlow 800", 0, 1),
        ):
            with self.subTest(model=model, offgrid_power=offgrid_power):
                data = asyncio.run(bootstrap(model))
                command = DeviceCommand(
                    "output", output_limit_w=0, should_write_mode=True,
                    should_write_input=False, should_write_output=True,
                    metadata={"native_offgrid_power_w": offgrid_power},
                )
                *_, writes = map_cloud_command(
                    envelope(command), data, first_message_id=1, timestamp=1
                )
                self.assertEqual(writes[0].property_name, "smartMode")
                self.assertEqual(writes[0].value, expected)

    def test_active_output_is_complete_directional_command(self):
        command = DeviceCommand(
            "output", output_limit_w=351, should_write_mode=False,
            should_write_input=False, should_write_output=True,
        )
        *_, writes = map_cloud_command(
            envelope(command), self.data, first_message_id=1, timestamp=1
        )
        self.assertEqual(
            [(item.property_name, item.value) for item in writes],
            [("smartMode", 1), ("acMode", 2), ("outputLimit", 351), ("inputLimit", 0)],
        )

    def test_wrong_transport_device_pack_or_model_never_maps(self):
        command = DeviceCommand("output", should_write_mode=False, should_write_input=False, should_write_output=True)
        cases = (
            envelope(command, transport=ZendureTransport.ZENSDK),
            envelope(command, device_id="cloud_mqtt:pack-1"),
        )
        for item in cases:
            with self.subTest(item=item), self.assertRaises(ValueError):
                map_cloud_command(item, self.data, first_message_id=1, timestamp=1)
        unknown = asyncio.run(bootstrap("Unknown Future"))
        with self.assertRaisesRegex(ValueError, "model_not_approved"):
            map_cloud_command(envelope(command), unknown, first_message_id=1, timestamp=1)

    def test_fractional_power_is_rounded_like_other_native_transports(self):
        fractional_power = DeviceCommand("output", output_limit_w=1.5, should_write_mode=False, should_write_input=False, should_write_output=True)
        *_, writes = map_cloud_command(
            envelope(fractional_power), self.data, first_message_id=1, timestamp=1
        )
        self.assertEqual(
            [(item.property_name, item.value) for item in writes],
            [("smartMode", 1), ("acMode", 2), ("outputLimit", 2), ("inputLimit", 0)],
        )

    def test_negative_and_non_finite_power_are_rejected(self):
        for value in (-1.0, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaisesRegex(
                ValueError, "invalid_power_value"
            ):
                map_cloud_command(
                    envelope(DeviceCommand(
                        "output", output_limit_w=value,
                        should_write_mode=False, should_write_input=False,
                        should_write_output=True,
                    )),
                    self.data, first_message_id=1, timestamp=1,
                )

    def test_execute_records_publish_then_fresh_readback(self):
        publisher = Publisher()
        verification = NativeCommandVerificationManager()
        now = datetime(2026, 9, 4, 16, 0, tzinfo=timezone.utc)
        adapter = ZendureCloudCommandAdapter(self.data, publisher, verification, clock=lambda: now)
        command = DeviceCommand("output", output_limit_w=77, should_write_mode=False, should_write_input=False, should_write_output=True)
        result = adapter.execute(envelope(command))
        self.assertEqual(result.status, CloudCommandStatus.SENT)
        self.assertEqual(result.writes_sent, 4)
        tracked = verification.get(result.verification_ids[2])
        self.assertEqual(tracked.status, CommandVerificationStatus.TRANSPORT_OK)
        self.assertEqual(adapter.observe_properties(device_id="cloud_mqtt:main-1", properties={"outputLimit": 77}, observed_at=now + timedelta(seconds=1)), 1)
        self.assertEqual(tracked.status, CommandVerificationStatus.READBACK_CONFIRMED)
        self.assertEqual(len(publisher.calls), 1)

    def test_newer_same_target_supersedes_old_and_publish_failure_stops(self):
        publisher = Publisher(result=True)
        verification = NativeCommandVerificationManager()
        adapter = ZendureCloudCommandAdapter(self.data, publisher, verification)
        def command(value):
            return envelope(DeviceCommand("output", output_limit_w=value, should_write_mode=False, should_write_input=False, should_write_output=True))
        first = adapter.execute(command(10))
        second = adapter.execute(command(20))
        self.assertEqual(verification.get(first.verification_ids[0]).status, CommandVerificationStatus.SUPERSEDED)
        self.assertEqual(verification.get(second.verification_ids[0]).status, CommandVerificationStatus.TRANSPORT_OK)
        failed_adapter = ZendureCloudCommandAdapter(self.data, Publisher(False), NativeCommandVerificationManager())
        failed = failed_adapter.execute(command(30))
        self.assertEqual(failed.status, CloudCommandStatus.TRANSPORT_ERROR)
        self.assertEqual(failed.writes_sent, 0)

    def test_fractional_follow_up_command_is_published(self):
        publisher = Publisher()
        adapter = ZendureCloudCommandAdapter(
            self.data, publisher, NativeCommandVerificationManager()
        )
        first = adapter.execute(envelope(DeviceCommand(
            "output", output_limit_w=300.0, should_write_mode=False,
            should_write_input=False, should_write_output=True,
        )))
        follow_up = adapter.execute(envelope(DeviceCommand(
            "output", output_limit_w=310.4, should_write_mode=False,
            should_write_input=False, should_write_output=True,
        )))

        self.assertEqual(first.status, CloudCommandStatus.SENT)
        self.assertEqual(follow_up.status, CloudCommandStatus.SENT)
        self.assertEqual(publisher.calls[1][2][2].value, 310)

    def test_diagnostics_contain_no_route_or_credentials(self):
        verification = NativeCommandVerificationManager()
        adapter = ZendureCloudCommandAdapter(self.data, Publisher(), verification)
        result = adapter.execute(envelope(DeviceCommand("output", output_limit_w=1, should_write_mode=False, should_write_input=False, should_write_output=True)))
        text = repr(verification.diagnostics()) + repr(result)
        for secret in ("main-1", "serial-1", "product-a", "client-secret", "user-secret", "pass-secret"):
            self.assertNotIn(secret, text)

    def test_hyper_cloud_uses_legacy_device_automation_protocol(self):
        data = asyncio.run(bootstrap("Hyper 2000"))
        publisher = Publisher()
        now = datetime(2026, 9, 4, 16, 0, tzinfo=timezone.utc)
        adapter = ZendureCloudCommandAdapter(
            data, publisher, NativeCommandVerificationManager(), clock=lambda: now
        )

        def output(value):
            return envelope(
                DeviceCommand(
                    "output", output_limit_w=value,
                    should_write_mode=False,
                    should_write_input=False,
                    should_write_output=True,
                )
            )

        first = adapter.execute(output(250))
        second = adapter.execute(output(300))
        self.assertEqual(first.status, CloudCommandStatus.SENT)
        self.assertEqual(second.status, CloudCommandStatus.SENT)
        self.assertEqual(publisher.calls, [])
        self.assertEqual(len(publisher.invocations), 2)
        self.assertEqual(
            publisher.invocations[0][2].function, "deviceAutomation"
        )
        self.assertEqual(
            publisher.invocations[0][2].arguments[0]["autoModelValue"],
            {"chargingType": 0, "chargingPower": 0, "freq": 0, "outPower": 250},
        )
        self.assertEqual(
            publisher.invocations[1][2].arguments[0]["autoModelValue"]["outPower"],
            300,
        )
        self.assertEqual(publisher.invocations[0][3], 1)
        self.assertEqual(publisher.invocations[1][3], 2)

    def test_hyper_cloud_charge_uses_legacy_device_automation_program(self):
        data = asyncio.run(bootstrap("Hyper 2000"))
        publisher = Publisher()
        adapter = ZendureCloudCommandAdapter(
            data, publisher, NativeCommandVerificationManager()
        )
        result = adapter.execute(
            envelope(
                DeviceCommand(
                    "input",
                    input_limit_w=600,
                    should_write_mode=False,
                    should_write_input=True,
                    should_write_output=False,
                )
            )
        )
        self.assertEqual(result.status, CloudCommandStatus.SENT)
        arguments = publisher.invocations[0][2].arguments[0]
        self.assertEqual(arguments["autoModelProgram"], 1)
        self.assertEqual(arguments["autoModelValue"]["chargingPower"], 600)
        self.assertEqual(arguments["autoModelValue"]["prices"], [1] * 24)

    def test_hyper_stop_explicitly_zeros_both_stored_limits(self):
        data = asyncio.run(bootstrap("Hyper 2000"))
        for mode in ("input", "output"):
            with self.subTest(mode=mode):
                plan = plan_cloud_command(envelope(DeviceCommand(
                    mode, input_limit_w=0, output_limit_w=0,
                    should_write_mode=True, should_write_input=True,
                    should_write_output=True,
                )), data, first_message_id=1, timestamp=100)
                self.assertIsNone(plan.invocation)
                self.assertEqual([(w.property_name, w.value) for w in plan.property_writes],
                                 [("acMode", 1 if mode == "input" else 2),
                                  ("inputLimit", 0), ("outputLimit", 0)])

    def test_hyper_stop_retains_real_readback_requirement(self):
        data = asyncio.run(bootstrap("Hyper 2000"))
        publisher = Publisher()
        manager = NativeCommandVerificationManager()
        now = datetime.now(timezone.utc)
        adapter = ZendureCloudCommandAdapter(data, publisher, manager, clock=lambda: now)
        adapter.execute(envelope(DeviceCommand(
            "output", input_limit_w=0, output_limit_w=0,
            should_write_mode=False, should_write_input=True, should_write_output=True,
        )))
        self.assertFalse(hasattr(publisher, "invocations"))
        self.assertTrue(all(c["status"] == "transport_ok" for c in manager.diagnostics()["commands"]))
        adapter.observe_properties(device_id="cloud_mqtt:main-1", properties={"inputLimit": 1200},
                                   observed_at=now+timedelta(seconds=1))
        self.assertEqual(manager.diagnostics()["commands"][0]["status"], "readback_mismatch")
        adapter.observe_properties(device_id="cloud_mqtt:main-1", properties={"outputLimit": 0},
                                   observed_at=now+timedelta(seconds=1), retained=True)
        self.assertEqual(manager.diagnostics()["commands"][1]["status"], "transport_ok")

    def test_single_device_zero_limit_stops_use_explicit_paired_properties(self):
        data = asyncio.run(bootstrap("Hyper 2000"))
        for mode, write_input, write_output in (("input", True, False), ("output", False, True)):
            with self.subTest(mode=mode):
                plan = plan_cloud_command(envelope(DeviceCommand(
                    mode, input_limit_w=0, output_limit_w=0,
                    should_write_mode=False, should_write_input=write_input,
                    should_write_output=write_output,
                )), data, first_message_id=1, timestamp=100)
                self.assertIsNone(plan.invocation)
                self.assertEqual([(w.property_name, w.value) for w in plan.property_writes],
                                 [("inputLimit", 0), ("outputLimit", 0)])

    def test_explicit_hyper_property_test_does_not_change_mode_or_automation(self):
        data = asyncio.run(bootstrap("Hyper 2000"))
        publisher = Publisher()
        adapter = ZendureCloudCommandAdapter(data, publisher, NativeCommandVerificationManager())
        for value in (101, 100):
            result = adapter.execute(envelope(DeviceCommand(
                "output", output_limit_w=value, should_write_mode=False,
                should_write_input=False, should_write_output=True,
            )), property_test=True)
            self.assertEqual(result.status, CloudCommandStatus.SENT)
        self.assertFalse(hasattr(publisher, "invocations"))
        self.assertEqual([[(w.property_name, w.value) for w in c[2]] for c in publisher.calls],
                         [[("outputLimit", 101)], [("outputLimit", 100)]])

    def test_property_test_rejects_other_models_and_command_shapes(self):
        for model in ("Hyper 2000", "SolarFlow 2400 AC"):
            data = asyncio.run(bootstrap(model))
            for command in (DeviceCommand("output", output_limit_w=1, should_write_mode=True),
                            DeviceCommand("input", input_limit_w=1)):
                with self.subTest(model=model, command=command):
                    with self.assertRaisesRegex(ValueError, "unsupported_property_test"):
                        plan_cloud_command(envelope(command), data, first_message_id=1,
                                           timestamp=100, property_test=True)


if __name__ == "__main__":
    unittest.main()
