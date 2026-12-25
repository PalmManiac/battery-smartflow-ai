"""Explicit Cloud verification cannot enable an automatic controller."""

import asyncio
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch
from unittest.mock import Mock

import pytest
from test_zendure_zensdk import NativeZendureRuntime
from test_native_device_command_gate import main_device
from custom_components.battery_smartflow_ai.core.models import DeviceInventory, MeasuredValue, ZendureTransport
from custom_components.battery_smartflow_ai.hardware.zendure.cloud_mqtt_commands import CloudCommandStatus
from custom_components.battery_smartflow_ai.hardware.zendure.first_write import async_verify_reversible_write
from custom_components.battery_smartflow_ai.native_command_verification import NativeCommandVerificationManager


def setup(*, global_enabled=False, transport=ZendureTransport.CLOUD_MQTT,
          hems_allowed=True, reply=True, age=0, retained=False):
    device = main_device(active=False, transport=ZendureTransport.CLOUD_MQTT,
                         model="Hyper 2000", profile_key="Hyper 2000", product_id="legacy")
    # Production discovered inventory records do not populate profile_key.
    device = replace(device, profile_key=None)
    reading = MeasuredValue.available(100.0, observed_at=datetime.now(timezone.utc)-timedelta(seconds=age))
    state = SimpleNamespace(online=MeasuredValue.available(True),
                            protection_active=MeasuredValue.available(False),
                            setpoints=SimpleNamespace(output_limit_w=reading))
    calls = []

    class Transport:
        def __init__(self):
            self.command_diagnostics = {"commands": []}

        async def async_request_state(self, device_id):
            calls.append(("read", device_id))

        async def async_execute_authorized(self, authorized, *, property_test=False):
            calls.append(("write", authorized.command.output_limit_w, property_test))
            verification_id = str(len(self.command_diagnostics["commands"]) + 1)
            if reply:
                state.setpoints.output_limit_w = MeasuredValue.available(
                    float(authorized.command.output_limit_w), observed_at=datetime.now(timezone.utc))
            self.command_diagnostics["commands"].append({
                "command_id": verification_id,
                "readback_at": datetime.now(timezone.utc) if reply and not retained else None,
                "readback_value": float(authorized.command.output_limit_w) if reply and not retained else None,
            })
            return SimpleNamespace(status=CloudCommandStatus.SENT, verification_ids=(verification_id,))

    runtime = SimpleNamespace(
        _control_enabled=global_enabled, _bootstrap=object(), _transport=Transport(),
        _inventory=DeviceInventory(devices=(device,)),
        fresh_device_state_map=lambda: {device.system_id: state},
        _setup_status=lambda *_: "configured",
        _effective_control_transport=lambda _: SimpleNamespace(transport=transport),
        _hems_gate=SimpleNamespace(decision=lambda _: SimpleNamespace(
            command_allowed=hems_allowed, reason=None if hems_allowed else "zendure_hems_active")),
        _command_verification=NativeCommandVerificationManager(), _notify=lambda: None,
    )
    return runtime, device.system_id, calls


def test_cloud_write_and_restore_use_existing_session_with_controller_off():
    runtime, device_id, calls = setup()
    with patch("custom_components.battery_smartflow_ai.native_zendure_runtime._fresh_native_state", return_value=True):
        result = asyncio.run(NativeZendureRuntime._async_verify_hyper_cloud_property(runtime, device_id))
    assert result.status == "restored" and result.restore_status == "readback_confirmed"
    assert [c for c in calls if c[0] == "write"] == [("write", 101, True), ("write", 100, True)]
    assert runtime._control_enabled is False


def test_dispatch_resolves_hyper_from_identity_without_optional_profile_key():
    runtime, device_id, _ = setup()
    runtime._write_lock = asyncio.Lock()
    runtime._selected_device = device_id

    async def verify(target_id):
        assert target_id == device_id
        return "cloud_path"

    runtime._async_verify_hyper_cloud_property = verify
    assert asyncio.run(NativeZendureRuntime.async_run_first_write_test(runtime, device_id=device_id)) == "cloud_path"


def test_interrupted_one_watt_test_can_restore_its_known_original():
    runtime, device_id, calls = setup()
    with patch("custom_components.battery_smartflow_ai.native_zendure_runtime._fresh_native_state", return_value=True):
        result = asyncio.run(NativeZendureRuntime._async_verify_hyper_cloud_property(
            runtime, device_id, recovery_original_w=99))
    assert result.status == "restored" and result.restore_status == "readback_confirmed"
    assert [c for c in calls if c[0] == "write"] == [("write", 100, True), ("write", 99, True)]


def test_recovery_cannot_set_an_arbitrary_value():
    runtime, device_id, calls = setup()
    with pytest.raises(ValueError, match="recovery_not_within_one_watt"):
        asyncio.run(NativeZendureRuntime._async_verify_hyper_cloud_property(
            runtime, device_id, recovery_original_w=50))
    assert not calls


@pytest.mark.parametrize("options,error", [
    ({"global_enabled": True}, "disable_automatic_control_before_test"),
    ({"transport": ZendureTransport.LOCAL_MQTT}, "cloud_test_transport_not_selected"),
    ({"age": 76}, "output_limit_not_fresh"),
])
def test_preconditions_fail_without_writes(options, error):
    runtime, device_id, calls = setup(**options)
    with pytest.raises(ValueError, match=error):
        asyncio.run(NativeZendureRuntime._async_verify_hyper_cloud_property(runtime, device_id))
    assert not calls


@pytest.mark.parametrize("fresh,hems", [(False, True), (True, False)])
def test_real_safety_gate_still_blocks_stale_or_hems_owned_device(fresh, hems):
    runtime, device_id, calls = setup(hems_allowed=hems)
    with patch("custom_components.battery_smartflow_ai.native_zendure_runtime._fresh_native_state", return_value=fresh):
        result = asyncio.run(NativeZendureRuntime._async_verify_hyper_cloud_property(runtime, device_id))
    assert result.status == "blocked"
    assert not calls and runtime._control_enabled is False


@pytest.mark.parametrize("reply,retained", [(False, False), (True, True)])
def test_broker_acceptance_or_retained_sensor_cache_is_not_success(reply, retained):
    runtime, device_id, calls = setup(reply=reply, retained=retained)

    async def bounded(**kwargs):
        return await async_verify_reversible_write(**{**kwargs, "timeout": 0.01, "poll_interval": 0})

    with patch("custom_components.battery_smartflow_ai.native_zendure_runtime._fresh_native_state", return_value=True), \
         patch("custom_components.battery_smartflow_ai.native_zendure_runtime.async_verify_reversible_write", bounded):
        result = asyncio.run(NativeZendureRuntime._async_verify_hyper_cloud_property(runtime, device_id))
    assert result.status == "timeout" and result.restore_status == "failed"
    assert len([c for c in calls if c[0] == "write"]) == 2
    assert runtime._control_enabled is False


@pytest.mark.parametrize("model,window,reads", [("Hyper 2000", 75, 2), ("SolarFlow2400AC", 15, 1)])
def test_post_write_refresh_is_bounded_and_only_legacy_gets_longer_window(model, window, reads):
    from test_zendure_cloud_mqtt import bootstrap, FakeSession
    from test_zendure_cloud_mqtt_commands import envelope
    from custom_components.battery_smartflow_ai.core.models import DeviceCommand
    from custom_components.battery_smartflow_ai.hardware.zendure.cloud_mqtt import ZendureCloudMqttTransport

    async def run():
        data = await bootstrap([{"deviceKey": "main-1", "productKey": "product-a",
                                 "productModel": model, "online": True}])
        session = FakeSession(data.mqtt)
        tick = [0.0]
        cloud = ZendureCloudMqttTransport(data, session_factory=lambda _: session,
                                         monotonic=lambda: tick[0])
        await cloud.async_start()
        tick[0] = 61
        with patch.object(cloud, "_schedule_command_timeout") as schedule:
            result = await cloud.async_execute_authorized(envelope(DeviceCommand(
                "output", input_limit_w=0, output_limit_w=0,
                should_write_mode=False, should_write_input=True, should_write_output=True,
            )))
            assert result.status == CloudCommandStatus.SENT
            assert all(call.kwargs["timeout"] == window for call in schedule.call_args_list)
        assert len(session.state_requests) == reads
        await cloud.async_request_state("cloud_mqtt:main-1")
        assert len(session.state_requests) == (reads if model == "Hyper 2000" else 2)
        await cloud.async_stop()

    asyncio.run(run())


def test_cloud_property_and_automation_publications_use_qos1_without_retention():
    from custom_components.battery_smartflow_ai.hardware.zendure.cloud_mqtt import PahoReadOnlyMqttSession
    from custom_components.battery_smartflow_ai.hardware.zendure.cloud_mqtt_commands import CloudPropertyWrite, CloudFunctionInvocation

    session = object.__new__(PahoReadOnlyMqttSession)
    session._client = SimpleNamespace(publish=Mock(return_value=SimpleNamespace(rc=0)))
    assert session.write_properties("product", "device", (CloudPropertyWrite("outputLimit", 0, 1, 100),))
    invocation = CloudFunctionInvocation("deviceAutomation", ({
        "autoModelProgram": 0, "autoModelValue": 0, "msgType": 1, "autoModel": 0,
    },), {"outputLimit": 0})
    assert session.invoke_function("product", "device", invocation, 2, 100)
    assert all(call.kwargs == {"qos": 1, "retain": False}
               for call in session._client.publish.call_args_list)
