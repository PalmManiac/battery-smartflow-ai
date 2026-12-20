"""Productive neutral DeviceCommand to native Cloud backend contracts."""

from __future__ import annotations

import asyncio
import sys
import unittest
from datetime import datetime, timedelta, timezone
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from support import bootstrap

bootstrap()

helpers_module = ModuleType("homeassistant.helpers")
aiohttp_module = ModuleType("homeassistant.helpers.aiohttp_client")
aiohttp_module.async_get_clientsession = lambda _hass: None
sys.modules.setdefault("homeassistant.helpers", helpers_module)
sys.modules.setdefault("homeassistant.helpers.aiohttp_client", aiohttp_module)

from custom_components.battery_smartflow_ai.core.models import (  # noqa: E402
    CommandExecutionStatus,
    DeviceCommand,
    DeviceControlState,
    DeviceInventory,
    DeviceOperatingMode,
    MainDevice,
    MeasuredValue,
    NativeDeviceIdentity,
    ReportedDeviceSetpoints,
    ValueValidity,
    ZendureTransport,
)
from custom_components.battery_smartflow_ai.native_command_verification import (  # noqa: E402
    CommandVerificationStatus,
    ReadbackPolicy,
)
from custom_components.battery_smartflow_ai.native_zendure_runtime import (  # noqa: E402
    STATUS_OBSERVING,
    SMART_MODE_ALWAYS_ONE_METADATA_KEY,
    SMART_MODE_STANDBY_FORCE_WRITE_METADATA_KEY,
    NativeZendureRuntime,
    _fresh_native_state,
    _maintenance_pack_conflict,
    _skip_matching_writes,
)
from custom_components.battery_smartflow_ai.hardware.zendure.cloud_mqtt import (
    ConnectionState,  # noqa: E402
)
from custom_components.battery_smartflow_ai.hardware.zendure.cloud_mqtt_commands import (  # noqa: E402
    CloudCommandResult,
    CloudCommandStatus,
)
from custom_components.battery_smartflow_ai.hardware.zendure.device_matrix import (
    VerificationLevel,  # noqa: E402
)
from custom_components.battery_smartflow_ai.hardware.zendure.local_mqtt_commands import (  # noqa: E402
    LocalMqttCommandResult,
    LocalMqttCommandStatus,
)
from custom_components.battery_smartflow_ai.hardware.zendure.zensdk_commands import (  # noqa: E402
    ZenSdkCommandResult,
    ZenSdkCommandStatus,
)

DEVICE = "cloud_mqtt:main-1"
NOW = datetime.now(timezone.utc)


def measured(value):
    return MeasuredValue.available(value, observed_at=NOW)


def state(
    *, input_w=0, output_w=0, charge_w=0, discharge_w=0, hems=False,
    online=True,
):
    return SimpleNamespace(
        online=(
            measured(online)
            if online is not None
            else MeasuredValue.absent(ValueValidity.UNKNOWN)
        ),
        soc_pct=measured(80),
        protection_active=measured(False),
        hems_active=measured(hems),
        charge_power_w=measured(charge_w),
        discharge_power_w=measured(discharge_w),
        last_message_at=NOW,
        packs=(),
        observed_transport=ZendureTransport.ZENSDK,
        mode=measured(DeviceOperatingMode.DISCHARGE),
        setpoints=ReportedDeviceSetpoints(
            measured(input_w), measured(output_w), measured(2400),
            measured(2400), measured(10), measured(100),
        ),
        offgrid_power_w=measured(0),
    )


class FakeTransport:
    state = ConnectionState.CONNECTED
    command_diagnostics = {"commands": []}
    last_message_at = None

    def __init__(self):
        self.commands = []
        self.stopped = False
        self.device_states = {
            DEVICE: SimpleNamespace(
                last_message_at=NOW,
                online=True,
                property_updated_at={"electricLevel": NOW},
            )
        }

    async def async_execute_authorized(self, authorized):
        self.commands.append(authorized)
        return CloudCommandResult(CloudCommandStatus.SENT, "awaiting_readback", ("id",), 1)

    async def async_stop(self):
        self.stopped = True
        self.state = ConnectionState.STOPPED


class FakeZenSdkAdapter:
    def __init__(self):
        self.commands = []

    async def execute(self, authorized):
        self.commands.append(authorized)
        return ZenSdkCommandResult(
            status=ZenSdkCommandStatus.SENT,
            reason="awaiting_readback",
            verification_ids=("zen-id",),
            writes_sent=4,
            requests_sent=1,
            http_status=200,
        )


class FakeLocalTransport:
    state = ConnectionState.CONNECTED
    command_diagnostics = {"commands": []}

    def __init__(self):
        self.commands = []
        self.device_states = {
            DEVICE: SimpleNamespace(
                last_message_at=NOW,
                online=True,
                property_updated_at={"electricLevel": NOW},
            )
        }

    async def async_execute_authorized(self, authorized):
        self.commands.append(authorized)
        return LocalMqttCommandResult(
            LocalMqttCommandStatus.SENT,
            "awaiting_readback",
            ("local-id",),
            1,
        )


def runtime(
    *, enabled=True, current_state=None, migration_bound_device=None,
    control_transport=None, always_smart_mode_1=True, battery_groups=None,
):
    result = NativeZendureRuntime(
        SimpleNamespace(), app_token="configured", selected_device=DEVICE,
        notify=lambda: None, control_enabled=enabled,
        migration_bound_device=migration_bound_device,
        battery_groups=battery_groups,
        control_transport=control_transport,
        always_smart_mode_1=always_smart_mode_1,
    )
    identity = NativeDeviceIdentity(
        ZendureTransport.CLOUD_MQTT, device_id="main-1",
        product_id="product-a", product_model="SolarFlow 2400 AC",
    )
    result._inventory = DeviceInventory(devices=(MainDevice(
        DEVICE, "Main", model="SolarFlow 2400 AC", profile_key="SF2400AC",
        selected_transport=ZendureTransport.CLOUD_MQTT,
        available_transports=frozenset({ZendureTransport.CLOUD_MQTT}),
        native_identities=(identity,),
    ),))
    result._states[DEVICE] = current_state or state()
    result._hems_gate.update(
        DEVICE, result._states[DEVICE].hems_active,
        capability=VerificationLevel.VERIFIED,
    )
    result._status = STATUS_OBSERVING
    result._transport = FakeTransport()
    result._bootstrap = SimpleNamespace()
    result._zensdk_command_adapter = FakeZenSdkAdapter()
    result._zensdk_last_success[DEVICE] = NOW
    result._zensdk_failures[DEVICE] = 0
    return result


def legacy_runtime(*, current_state=None, control_transport=None):
    result = runtime(
        current_state=current_state,
        control_transport=control_transport,
    )
    identity = NativeDeviceIdentity(
        ZendureTransport.CLOUD_MQTT,
        device_id="main-1",
        product_id="product-a",
        product_model="Hyper 2000",
    )
    result._inventory = DeviceInventory(devices=(MainDevice(
        DEVICE, "Legacy", model="Hyper 2000", profile_key="Hyper 2000",
        selected_transport=ZendureTransport.CLOUD_MQTT,
        available_transports=frozenset({ZendureTransport.CLOUD_MQTT}),
        native_identities=(identity,),
    ),))
    result._local_transport = FakeLocalTransport()
    return result


class NativePowerControllerTests(unittest.IsolatedAsyncioTestCase):
    async def test_group_retries_missing_ac_flow_despite_native_pv_charge(self):
        import time

        device = state(input_w=1000, charge_w=33)
        device.mode = measured(DeviceOperatingMode.CHARGE)
        device.ac_input_power_w = measured(0)
        device.ac_output_power_w = measured(0)
        target = runtime(current_state=device, control_transport=ZendureTransport.CLOUD_MQTT)
        command = DeviceCommand(
            "input", input_limit_w=1000, output_limit_w=0,
            should_write_mode=True, should_write_input=True, should_write_output=True,
            metadata={"group_allocation": True},
        )
        first = await target.async_execute_device_command(command)
        self.assertEqual(first.status, CommandExecutionStatus.SKIPPED)
        recovery = target._group_ac_recovery[DEVICE]
        recovery.mismatch_since = time.monotonic() - 31
        retried = await target.async_execute_device_command(command)
        self.assertEqual(retried.status, CommandExecutionStatus.APPLIED)
        self.assertEqual(recovery.retries, 1)
        again = await target.async_execute_device_command(command)
        self.assertEqual(again.status, CommandExecutionStatus.SKIPPED)
        self.assertEqual(recovery.retries, 1)

    def test_local_hyper_idle_zero_does_not_republish_stop(self):
        idle = state(charge_w=0, discharge_w=0)
        idle.mode = measured(DeviceOperatingMode.IDLE)
        command = DeviceCommand(
            "output", input_limit_w=0, output_limit_w=0,
            should_write_mode=True, should_write_input=True,
            should_write_output=True,
        )
        result = _skip_matching_writes(command, idle, local_hyper=True)
        self.assertTrue(result.skipped)
        active = state(charge_w=0, discharge_w=200)
        active.mode = measured(DeviceOperatingMode.IDLE)
        result = _skip_matching_writes(command, active, local_hyper=True)
        self.assertFalse(result.skipped)

    def test_entity_overview_is_reused_until_native_update(self):
        target = runtime()
        with patch.object(target, "hardware_overview", wraps=target.hardware_overview) as build:
            first = target.entity_hardware_overview()
            self.assertIs(target.entity_hardware_overview(), first)
            self.assertEqual(build.call_count, 1)

            # Control and diagnostics still request a fresh runtime view.
            target.hardware_overview()
            self.assertEqual(build.call_count, 2)

            target._notify()
            self.assertIsNot(target.entity_hardware_overview(), first)
            self.assertEqual(build.call_count, 3)

    def test_entity_overview_expires_without_native_notification(self):
        target = runtime()
        with (
            patch.object(target, "hardware_overview", wraps=target.hardware_overview) as build,
            patch("custom_components.battery_smartflow_ai.native_zendure_runtime.time.monotonic", side_effect=[10.0, 10.5, 11.0]),
        ):
            first = target.entity_hardware_overview()
            self.assertIs(target.entity_hardware_overview(), first)
            self.assertIsNot(target.entity_hardware_overview(), first)
            self.assertEqual(build.call_count, 2)

    def test_grouped_legacy_hyper_safety_window_is_model_scoped(self):
        old = NOW - timedelta(seconds=45)
        measured_state = state()
        measured_state.soc_pct = MeasuredValue.available(80, observed_at=old)
        measured_state.protection_active = MeasuredValue.available(False, observed_at=old)

        self.assertTrue(
            _fresh_native_state(
                measured_state,
                device=MainDevice("system", "Hyper", model="Hyper 2000"),
            )
        )
        self.assertFalse(
            _fresh_native_state(
                measured_state,
                device=MainDevice("system", "Other", model="SolarFlow 2400 AC"),
            )
        )

        too_old = NOW - timedelta(seconds=181)
        measured_state.soc_pct = MeasuredValue.available(80, observed_at=too_old)
        measured_state.protection_active = MeasuredValue.available(False, observed_at=too_old)
        self.assertFalse(
            _fresh_native_state(
                measured_state,
                device=MainDevice("system", "Hyper", model="Hyper 2000"),
            )
        )

    def test_calibration_diagnostics_never_claim_unverified_native_truth(self):
        diagnostic = runtime().diagnostic_data()["calibration_information"]
        self.assertEqual(diagnostic["information_source"], "bsfai_derived")
        self.assertEqual(diagnostic["native_calibration_command"], "unsupported")
        self.assertNotIn(DEVICE, str(diagnostic))

    def test_pack_soc_only_conflicts_with_a_reported_full_system(self):
        pack = SimpleNamespace(
            soc_pct=measured(80), protection_active=measured(False)
        )
        charging = state()
        charging.soc_pct = measured(90)
        charging.packs = (pack,)
        self.assertFalse(_maintenance_pack_conflict(charging, now=NOW))

        full = state()
        full.soc_pct = measured(100)
        full.packs = (pack,)
        self.assertTrue(_maintenance_pack_conflict(full, now=NOW))

    def test_maintenance_input_uses_only_selected_native_device(self):
        target = runtime()
        target._refresh_write_authority()

        result = target.full_charge_maintenance_input(
            now=NOW,
            enabled=True,
            pv_window_favorable=True,
        )

        self.assertEqual(target.selected_device_id, DEVICE)
        self.assertIsNotNone(result)
        self.assertEqual(result.soc_pct, 80.0)
        self.assertTrue(result.soc_fresh)
        self.assertTrue(result.device_ready)
        self.assertTrue(result.transport_available)
        self.assertTrue(result.pv_window_favorable)
        self.assertGreater(target.maximum_charge_power_for(DEVICE), 0.0)

    def test_maintenance_input_fails_closed_without_native_state(self):
        target = runtime()
        target._states.clear()

        result = target.full_charge_maintenance_input(now=NOW, enabled=True)

        self.assertIsNotNone(result)
        self.assertIsNone(result.soc_pct)
        self.assertFalse(result.soc_fresh)
        self.assertFalse(result.device_ready)
        self.assertFalse(result.transport_available)

    async def test_per_device_command_targets_configured_non_selected_system(self):
        target = runtime()
        second_id = "cloud_mqtt:main-2"
        identity = NativeDeviceIdentity(
            ZendureTransport.CLOUD_MQTT,
            device_id="main-2",
            product_id="product-a",
            product_model="SolarFlow 2400 AC",
        )
        second_device = MainDevice(
            second_id,
            "Second",
            model="SolarFlow 2400 AC",
            profile_key="SF2400AC",
            selected_transport=ZendureTransport.CLOUD_MQTT,
            available_transports=frozenset({ZendureTransport.CLOUD_MQTT}),
            native_identities=(identity,),
        )
        target._inventory = DeviceInventory(
            devices=(*target._inventory.devices.values(), second_device)
        )
        target._states[second_id] = state()
        target._transport.device_states[second_id] = SimpleNamespace(
            last_message_at=NOW,
            online=True,
            property_updated_at={"electricLevel": NOW},
        )
        target._device_setups[second_id] = {
            "setup_status": "configured",
            "transport": ZendureTransport.CLOUD_MQTT.value,
            "available_transports": [ZendureTransport.CLOUD_MQTT.value],
        }
        target._hems_gate.update(
            second_id,
            target._states[second_id].hems_active,
            capability=VerificationLevel.VERIFIED,
        )

        result = await target.async_execute_device_command(
            DeviceCommand(
                "input",
                input_limit_w=300,
                output_limit_w=0,
                should_write_mode=True,
                should_write_input=True,
                should_write_output=True,
            ),
            device_id=second_id,
        )

        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        self.assertEqual(target._transport.commands[-1].device_id, second_id)

    async def test_per_device_command_blocks_unconfigured_non_selected_system(self):
        target = runtime()
        result = await target.async_execute_device_command(
            DeviceCommand("input", input_limit_w=300),
            device_id="cloud_mqtt:unknown",
        )

        self.assertEqual(result.status, CommandExecutionStatus.SKIPPED)
        self.assertEqual(result.reason, "native_device_setup_incomplete")

    async def test_fresh_install_operates_natively_without_zha(self):
        target = runtime(migration_bound_device=None)
        target._refresh_write_authority()

        self.assertEqual(target.sensor_data()["native_zendure_device_count"], 1)
        overview = target.hardware_overview()
        self.assertEqual(len(overview), 1)
        self.assertTrue(overview[0].online)
        self.assertEqual(overview[0].measurements["discharge_power_w"].value, 0)

        result = await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=600,
        ))
        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        self.assertEqual(len(target._zensdk_command_adapter.commands), 1)

    async def test_migrated_v47_install_operates_natively_without_zha(self):
        target = runtime(migration_bound_device=DEVICE)
        target._refresh_write_authority()

        authority = target._transport_router.snapshot
        self.assertTrue(authority.synchronized)
        self.assertEqual(authority.device_id, DEVICE)
        result = await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=725,
        ))
        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        self.assertEqual(
            target._zensdk_command_adapter.commands[0].command.output_limit_w,
            725,
        )

    async def test_migration_binding_mismatch_revokes_write_authority(self):
        target = runtime(migration_bound_device="cloud_mqtt:other-device")
        target._refresh_write_authority()
        authority = target._transport_router.snapshot
        self.assertFalse(authority.synchronized)
        self.assertIsNone(authority.transport)
        self.assertEqual(authority.reason, "migration_binding_mismatch")

    async def test_hardware_status_separates_enabled_idle_from_active_control(self):
        idle = runtime(current_state=state())
        idle._refresh_write_authority()
        idle_overview = idle.hardware_overview()[0]
        self.assertEqual(idle_overview.control_state, DeviceControlState.ENABLED)
        self.assertTrue(idle_overview.control_enabled)
        self.assertFalse(idle_overview.actively_controlled)
        self.assertEqual(idle.overview_attributes()["systems"][0]["status"], "Control enabled")

        active = runtime(
            current_state=state(output_w=300, discharge_w=300)
        )
        active._refresh_write_authority()
        active_overview = active.hardware_overview()[0]
        self.assertEqual(active_overview.control_state, DeviceControlState.ACTIVE)
        self.assertTrue(active_overview.actively_controlled)
        self.assertEqual(active.overview_attributes()["systems"][0]["status"], "Actively controlled")

        disabled = runtime(enabled=False)
        disabled._refresh_write_authority()
        self.assertEqual(
            disabled.hardware_overview()[0].control_state,
            DeviceControlState.OBSERVATION,
        )
        self.assertEqual(disabled.overview_attributes()["systems"][0]["status"], "Observation mode")

    def test_active_group_member_has_own_control_status(self):
        second_id = "cloud_mqtt:main-2"
        target = runtime(
            current_state=state(output_w=300, discharge_w=300),
            battery_groups={"groups": {"home": {
                "control_enabled": True, "members": [DEVICE, second_id],
            }}},
        )
        second = MainDevice(
            second_id, "Second", model="SolarFlow 2400 AC", profile_key="SF2400AC",
            selected_transport=ZendureTransport.ZENSDK,
            available_transports=frozenset({ZendureTransport.ZENSDK}),
            native_identities=(NativeDeviceIdentity(
                ZendureTransport.ZENSDK, device_id="main-2",
                product_id="product-a", product_model="SolarFlow 2400 AC",
            ),),
        )
        target._inventory = DeviceInventory(devices=(*target._inventory.devices.values(), second))
        target._states[second_id] = state(output_w=400, discharge_w=400)
        target._device_setups[second_id] = {
            "setup_status": "configured", "transport": ZendureTransport.ZENSDK.value,
        }
        target._zensdk_last_success[second_id] = NOW
        target._zensdk_failures[second_id] = 0
        target._refresh_write_authority()

        self.assertEqual(target.hardware_overview()[1].control_state, DeviceControlState.ACTIVE)
        self.assertEqual(target.overview_attributes()["systems"][1]["status"], "Actively controlled")
        target._controlled_group_members = frozenset()
        self.assertEqual(target.hardware_overview()[1].control_state, DeviceControlState.OBSERVATION)
        target._controlled_group_members = frozenset((DEVICE, second_id))
        target._control_enabled = False
        self.assertEqual(target.hardware_overview()[1].control_state, DeviceControlState.OBSERVATION)

    def test_hardware_overview_keeps_configured_local_path_while_unready(self):
        target = legacy_runtime()
        target._configured_transport = ZendureTransport.LOCAL_MQTT
        target._local_transport = SimpleNamespace(
            state=ConnectionState.DISCONNECTED,
            device_states={},
        )

        overview = target.hardware_overview()[0]

        self.assertEqual(overview.selected_transport, ZendureTransport.LOCAL_MQTT)
        self.assertEqual(
            target._control_sensor_state(),
            "native_local_handover_cloud_active",
        )

    async def test_native_effectiveness_confirms_physical_effect_separately(self):
        target = runtime()
        verification = target._command_verification.prepare(
            device_id=DEVICE,
            command_type="outputLimit",
            target_key="outputLimit",
            transport=ZendureTransport.ZENSDK,
            requested_value=450,
            final_value=450,
            readback=ReadbackPolicy("outputLimit", 450),
            prepared_at=NOW - timedelta(seconds=3),
        )
        target._command_verification.gate(
            verification.command_id,
            accepted=True,
            at=NOW - timedelta(seconds=2.9),
        )
        target._command_verification.sent(
            verification.command_id,
            at=NOW - timedelta(seconds=2.8),
        )
        target._command_verification.transport_result(
            verification.command_id,
            ok=True,
            at=NOW - timedelta(seconds=2.7),
        )
        target._command_verification.observe_readback(
            verification.command_id,
            device_id=DEVICE,
            property_name="outputLimit",
            value=450,
            observed_at=NOW - timedelta(seconds=2),
        )

        confirmed = target.observe_command_effectiveness(
            direction="output",
            status="effective",
            observed_at=NOW,
        )

        self.assertTrue(confirmed)
        self.assertEqual(
            verification.status,
            CommandVerificationStatus.EFFECT_CONFIRMED,
        )
        self.assertEqual(
            verification.diagnostics()["send_to_effect_seconds"],
            2.8,
        )

    async def test_legacy_device_routes_exactly_once_to_local_mqtt(self):
        target = legacy_runtime()

        result = await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=450, should_write_output=True,
        ))

        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        self.assertEqual(len(target._local_transport.commands), 1)
        self.assertEqual(target._zensdk_command_adapter.commands, [])
        self.assertEqual(target._transport.commands, [])
        self.assertEqual(
            target.sensor_data()["native_zendure_control"],
            "native_local_mqtt_active",
        )

    async def test_local_handover_uses_cloud_until_local_properties_arrive(self):
        target = legacy_runtime()
        target._local_transport.device_states[DEVICE].last_message_at = None
        target._local_transport.device_states[DEVICE].property_updated_at = {}

        result = await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=450, should_write_output=True,
        ))

        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        self.assertEqual(len(target._transport.commands), 1)
        self.assertEqual(target._local_transport.commands, [])
        self.assertEqual(
            target.sensor_data()["native_zendure_control"],
            "native_local_handover_cloud_active",
        )

    async def test_first_local_properties_complete_handover_and_retire_cloud(self):
        target = legacy_runtime()

        await target._advance_local_handover()

        self.assertTrue(target._local_handover_complete)
        self.assertTrue(target._transport.stopped)
        self.assertEqual(
            target.sensor_data()["native_zendure_control"],
            "native_local_mqtt_active",
        )

    async def test_non_property_local_message_cannot_complete_handover(self):
        target = legacy_runtime()
        target._local_transport.device_states[DEVICE].property_updated_at = {}

        await target._advance_local_handover()

        self.assertFalse(target._local_handover_complete)
        self.assertFalse(target._transport.stopped)
        self.assertEqual(
            target.sensor_data()["native_zendure_control"],
            "native_local_handover_cloud_active",
        )

    async def test_explicit_cloud_selection_reads_and_writes_only_cloud(self):
        target = runtime(control_transport=ZendureTransport.CLOUD_MQTT.value)

        result = await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=450, should_write_output=True,
        ))

        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        self.assertEqual(len(target._transport.commands), 1)
        self.assertEqual(target._zensdk_command_adapter.commands, [])
        self.assertEqual(
            target.sensor_data()["native_zendure_control"],
            "native_cloud_mqtt_active",
        )

    async def test_cloud_hyper_stops_active_discharge_even_when_reported_limit_is_zero(self):
        target = legacy_runtime(
            current_state=state(output_w=0, discharge_w=632),
            control_transport=ZendureTransport.CLOUD_MQTT.value,
        )

        result = await target.async_execute_device_command(DeviceCommand(
            "output", input_limit_w=0, output_limit_w=0,
            should_write_mode=True, should_write_input=False,
            should_write_output=True,
        ))

        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        self.assertEqual(len(target._transport.commands), 1)
        self.assertEqual(target._local_transport.commands, [])
        command = target._transport.commands[-1].command
        self.assertTrue(command.should_write_mode)
        self.assertTrue(command.should_write_output)
        self.assertEqual(command.input_limit_w, 0)
        self.assertEqual(command.output_limit_w, 0)

    async def test_stale_local_mqtt_never_falls_back(self):
        target = legacy_runtime()
        target._local_handover_complete = True
        target._local_transport.device_states[DEVICE].last_message_at = (
            NOW - timedelta(minutes=5)
        )

        result = await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=450, should_write_output=True,
        ))

        self.assertEqual(result.status, CommandExecutionStatus.SKIPPED)
        self.assertEqual(result.reason, "native_local_mqtt_not_ready")
        self.assertEqual(target._local_transport.commands, [])
        self.assertEqual(target._zensdk_command_adapter.commands, [])
        self.assertEqual(target._transport.commands, [])
        self.assertEqual(
            target.sensor_data()["native_zendure_control"],
            "native_transport_not_ready",
        )

    async def test_conflicting_model_families_never_select_a_writer(self):
        target = runtime()
        current = target._inventory.devices[DEVICE]
        legacy = NativeDeviceIdentity(
            ZendureTransport.CLOUD_MQTT,
            device_id="legacy-alias",
            product_model="Hyper 2000",
        )
        target._inventory = DeviceInventory(devices=(MainDevice(
            current.system_id,
            current.display_name,
            model=current.model,
            profile_key=current.profile_key,
            selected_transport=current.selected_transport,
            available_transports=current.available_transports,
            native_identities=(*current.native_identities, legacy),
        ),))

        result = await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=450, should_write_output=True,
        ))

        self.assertEqual(result.status, CommandExecutionStatus.SKIPPED)
        self.assertEqual(result.reason, "native_local_transport_ambiguous")
        self.assertEqual(target._zensdk_command_adapter.commands, [])
        self.assertEqual(target._transport.commands, [])

    async def test_disconnect_revokes_authority_without_cloud_or_zha_fallback(self):
        target = runtime()
        command = DeviceCommand(
            "output", output_limit_w=450, should_write_output=True,
        )
        applied = await target.async_execute_device_command(command)
        initial_generation = target._transport_router.snapshot.generation
        target._zensdk_last_success[DEVICE] = NOW - timedelta(minutes=5)

        blocked = await target.async_execute_device_command(command)

        self.assertEqual(applied.status, CommandExecutionStatus.APPLIED)
        self.assertEqual(blocked.reason, "native_zensdk_not_ready")
        self.assertGreater(
            target._transport_router.snapshot.generation,
            initial_generation,
        )
        self.assertEqual(len(target._zensdk_command_adapter.commands), 1)
        self.assertEqual(target._transport.commands, [])
    async def test_fresh_running_setpoint_is_consumed_once_as_handover_baseline(self):
        target = runtime(current_state=state(output_w=950, discharge_w=947))

        self.assertEqual(
            target.consume_control_baseline(),
            ("output", 0, 950),
        )
        self.assertIsNone(target.consume_control_baseline())

    async def test_disabled_control_never_exposes_handover_baseline(self):
        target = runtime(
            enabled=False,
            current_state=state(output_w=950, discharge_w=947),
        )

        self.assertIsNone(target.consume_control_baseline())

    async def test_output_uses_only_explicitly_selected_zensdk_transport(self):
        target = runtime()

        result = await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=250, should_write_mode=False,
            should_write_input=False, should_write_output=True,
        ))

        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        self.assertEqual(len(target._zensdk_command_adapter.commands), 1)
        command = target._zensdk_command_adapter.commands[0]
        self.assertEqual(command.device_id, DEVICE)
        self.assertEqual(command.transport, ZendureTransport.ZENSDK)
        self.assertEqual(target._transport.commands, [])
        self.assertEqual(
            target.sensor_data()["native_zendure_control"],
            "native_zensdk_active",
        )

    async def test_verified_zensdk_directional_sequence_reaches_adapter(self):
        target = runtime()

        result = await target.async_execute_device_command(DeviceCommand(
            "input", input_limit_w=300, output_limit_w=0,
            should_write_mode=True, should_write_input=True,
            should_write_output=True,
        ))

        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        self.assertEqual(len(target._zensdk_command_adapter.commands), 1)
        command = target._zensdk_command_adapter.commands[0].command
        self.assertEqual(command.ac_mode, "input")
        self.assertEqual(command.metadata["native_offgrid_power_w"], 0.0)
        self.assertEqual(target._transport.commands, [])

    async def test_unavailable_zensdk_never_falls_back_to_cloud(self):
        target = runtime()
        target._zensdk_last_success[DEVICE] = NOW - timedelta(minutes=5)

        result = await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=250, should_write_mode=False,
            should_write_input=False, should_write_output=True,
        ))

        self.assertEqual(result.status, CommandExecutionStatus.SKIPPED)
        self.assertEqual(result.reason, "native_zensdk_not_ready")
        self.assertEqual(target._zensdk_command_adapter.commands, [])
        self.assertEqual(target._transport.commands, [])

    async def test_output_command_reaches_exact_local_device(self):
        target = runtime()
        result = await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=250, should_write_mode=False,
            should_write_input=False, should_write_output=True,
        ))
        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        self.assertTrue(result.output_written)
        self.assertEqual(len(target._zensdk_command_adapter.commands), 1)
        self.assertEqual(target._zensdk_command_adapter.commands[0].device_id, DEVICE)
        self.assertEqual(target._zensdk_command_adapter.commands[0].transport, ZendureTransport.ZENSDK)
        self.assertEqual(target._transport.commands, [])

    async def test_idle_zero_keeps_neutral_semantics(self):
        stop_target = runtime(current_state=state(output_w=100))
        stopped = await stop_target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=0, should_write_mode=False,
            should_write_input=False, should_write_output=True,
        ))
        self.assertEqual(stopped.status, CommandExecutionStatus.APPLIED)
        self.assertEqual(
            stop_target._zensdk_command_adapter.commands[-1].command.output_limit_w,
            0,
        )

    async def test_smart_mode_zero_is_delayed_until_fresh_stable_idle(self):
        target = runtime(
            current_state=state(output_w=100), always_smart_mode_1=False
        )
        with (
            patch(
                "custom_components.battery_smartflow_ai.native_zendure_runtime."
                "SMART_MODE_STANDBY_DELAY_SECONDS",
                0.02,
            ),
            patch(
                "custom_components.battery_smartflow_ai.native_zendure_runtime."
                "SMART_MODE_STANDBY_POLL_INTERVAL_SECONDS",
                0.001,
            ),
        ):
            stopped = await target.async_execute_device_command(DeviceCommand(
                "output", input_limit_w=0, output_limit_w=0,
                should_write_mode=True, should_write_input=False,
                should_write_output=True,
            ))
            self.assertEqual(stopped.status, CommandExecutionStatus.APPLIED)
            initial = target._zensdk_command_adapter.commands[-1].command
            self.assertNotIn(
                SMART_MODE_STANDBY_FORCE_WRITE_METADATA_KEY,
                initial.metadata,
            )

            observed_at = datetime.now(timezone.utc)
            confirmed = state(input_w=0, output_w=0)
            confirmed.setpoints = ReportedDeviceSetpoints(
                MeasuredValue.available(0, observed_at=observed_at),
                MeasuredValue.available(0, observed_at=observed_at),
                MeasuredValue.available(2400, observed_at=observed_at),
                MeasuredValue.available(2400, observed_at=observed_at),
                MeasuredValue.available(10, observed_at=observed_at),
                MeasuredValue.available(100, observed_at=observed_at),
            )
            confirmed.offgrid_power_w = MeasuredValue.available(
                20, observed_at=observed_at
            )
            target._states[DEVICE] = confirmed

            await asyncio.sleep(0.06)

        writes = target._zensdk_command_adapter.commands
        self.assertEqual(len(writes), 2)
        delayed = writes[-1].command
        self.assertFalse(delayed.metadata[SMART_MODE_ALWAYS_ONE_METADATA_KEY])
        self.assertTrue(delayed.metadata[SMART_MODE_STANDBY_FORCE_WRITE_METADATA_KEY])
        self.assertTrue(delayed.should_write_mode)

    async def test_default_policy_keeps_smart_mode_one_without_standby_task(self):
        target = runtime(current_state=state(output_w=100))

        result = await target.async_execute_device_command(DeviceCommand(
            "output", input_limit_w=0, output_limit_w=0,
            should_write_mode=True, should_write_input=False,
            should_write_output=True,
        ))

        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        command = target._zensdk_command_adapter.commands[-1].command
        self.assertTrue(command.metadata[SMART_MODE_ALWAYS_ONE_METADATA_KEY])
        self.assertIsNone(target._smart_mode_standby_task)

    async def test_active_command_cancels_pending_smart_mode_standby(self):
        target = runtime(
            current_state=state(output_w=100), always_smart_mode_1=False
        )
        with (
            patch(
                "custom_components.battery_smartflow_ai.native_zendure_runtime."
                "SMART_MODE_STANDBY_DELAY_SECONDS",
                0.03,
            ),
            patch(
                "custom_components.battery_smartflow_ai.native_zendure_runtime."
                "SMART_MODE_STANDBY_POLL_INTERVAL_SECONDS",
                0.001,
            ),
        ):
            await target.async_execute_device_command(DeviceCommand(
                "output", input_limit_w=0, output_limit_w=0,
                should_write_mode=True, should_write_input=False,
                should_write_output=True,
            ))
            observed_at = datetime.now(timezone.utc)
            confirmed = state(input_w=0, output_w=0)
            confirmed.setpoints = ReportedDeviceSetpoints(
                MeasuredValue.available(0, observed_at=observed_at),
                MeasuredValue.available(0, observed_at=observed_at),
                MeasuredValue.available(2400, observed_at=observed_at),
                MeasuredValue.available(2400, observed_at=observed_at),
                MeasuredValue.available(10, observed_at=observed_at),
                MeasuredValue.available(100, observed_at=observed_at),
            )
            confirmed.offgrid_power_w = MeasuredValue.available(
                0, observed_at=observed_at
            )
            target._states[DEVICE] = confirmed
            await asyncio.sleep(0.005)

            active = await target.async_execute_device_command(DeviceCommand(
                "output", input_limit_w=0, output_limit_w=250,
                should_write_mode=False, should_write_input=False,
                should_write_output=True,
            ))
            self.assertEqual(active.status, CommandExecutionStatus.APPLIED)
            await asyncio.sleep(0.05)

        self.assertEqual(len(target._zensdk_command_adapter.commands), 2)

    async def test_active_setpoint_readback_cancels_pending_smart_mode_standby(self):
        target = runtime(
            current_state=state(output_w=100), always_smart_mode_1=False
        )
        with (
            patch(
                "custom_components.battery_smartflow_ai.native_zendure_runtime."
                "SMART_MODE_STANDBY_DELAY_SECONDS",
                0.03,
            ),
            patch(
                "custom_components.battery_smartflow_ai.native_zendure_runtime."
                "SMART_MODE_STANDBY_POLL_INTERVAL_SECONDS",
                0.001,
            ),
        ):
            await target.async_execute_device_command(DeviceCommand(
                "output", input_limit_w=0, output_limit_w=0,
                should_write_mode=True, should_write_input=False,
                should_write_output=True,
            ))
            observed_at = datetime.now(timezone.utc)
            confirmed = state(input_w=0, output_w=0)
            confirmed.setpoints = ReportedDeviceSetpoints(
                MeasuredValue.available(0, observed_at=observed_at),
                MeasuredValue.available(0, observed_at=observed_at),
                MeasuredValue.available(2400, observed_at=observed_at),
                MeasuredValue.available(2400, observed_at=observed_at),
                MeasuredValue.available(10, observed_at=observed_at),
                MeasuredValue.available(100, observed_at=observed_at),
            )
            target._states[DEVICE] = confirmed
            await asyncio.sleep(0.01)

            observed_at = datetime.now(timezone.utc)
            changed = state(input_w=0, output_w=100)
            changed.setpoints = ReportedDeviceSetpoints(
                MeasuredValue.available(0, observed_at=observed_at),
                MeasuredValue.available(100, observed_at=observed_at),
                MeasuredValue.available(2400, observed_at=observed_at),
                MeasuredValue.available(2400, observed_at=observed_at),
                MeasuredValue.available(10, observed_at=observed_at),
                MeasuredValue.available(100, observed_at=observed_at),
            )
            target._states[DEVICE] = changed
            await asyncio.sleep(0.04)

        self.assertEqual(len(target._zensdk_command_adapter.commands), 1)

    async def test_idle_after_charge_forces_atomic_zero_even_with_stale_mode(self):
        target = runtime(current_state=state(charge_w=200))
        result = await target.async_execute_device_command(DeviceCommand(
            "output", input_limit_w=0, output_limit_w=0,
            should_write_mode=False, should_write_input=False,
            should_write_output=False, skipped=True,
            skip_reason="unchanged_within_tolerance",
        ))

        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        command = target._zensdk_command_adapter.commands[-1].command
        self.assertTrue(command.should_write_mode)
        self.assertTrue(command.should_write_output)
        self.assertEqual(command.input_limit_w, 0)
        self.assertEqual(command.output_limit_w, 0)

    async def test_idle_after_active_discharge_forces_atomic_zero_when_limit_matches(self):
        target = runtime(current_state=state(output_w=0, discharge_w=632))
        result = await target.async_execute_device_command(DeviceCommand(
            "output", input_limit_w=0, output_limit_w=0,
            should_write_mode=True, should_write_input=False,
            should_write_output=True,
        ))

        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        command = target._zensdk_command_adapter.commands[-1].command
        self.assertTrue(command.should_write_mode)
        self.assertTrue(command.should_write_output)
        self.assertEqual(command.input_limit_w, 0)
        self.assertEqual(command.output_limit_w, 0)

    async def test_idle_after_hardware_stopped_charge_clears_previous_target(self):
        target = runtime(current_state=state(charge_w=0, input_w=0, output_w=0))
        result = await target.async_execute_device_command(DeviceCommand(
            "output", input_limit_w=0, output_limit_w=0,
            should_write_mode=False, should_write_input=False,
            should_write_output=True,
            metadata={"last_input_limit_w": 800, "last_output_limit_w": 0},
        ))

        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        command = target._zensdk_command_adapter.commands[-1].command
        self.assertTrue(command.should_write_mode)
        self.assertTrue(command.should_write_output)
        self.assertEqual(command.input_limit_w, 0)
        self.assertEqual(command.output_limit_w, 0)

    async def test_idle_after_hardware_stopped_discharge_clears_previous_target(self):
        target = runtime(current_state=state(charge_w=0, discharge_w=0, output_w=0))
        result = await target.async_execute_device_command(DeviceCommand(
            "output", input_limit_w=0, output_limit_w=0,
            should_write_mode=False, should_write_input=False,
            should_write_output=True,
            metadata={"last_input_limit_w": 0, "last_output_limit_w": 650},
        ))

        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        command = target._zensdk_command_adapter.commands[-1].command
        self.assertTrue(command.should_write_mode)
        self.assertTrue(command.should_write_output)
        self.assertEqual(command.input_limit_w, 0)
        self.assertEqual(command.output_limit_w, 0)

    async def test_stable_idle_does_not_repeat_atomic_zero(self):
        target = runtime(current_state=state(charge_w=0, discharge_w=0))
        result = await target.async_execute_device_command(DeviceCommand(
            "output", input_limit_w=0, output_limit_w=0,
            should_write_mode=False, should_write_input=False,
            should_write_output=False, skipped=True,
            skip_reason="unchanged_within_tolerance",
            metadata={"last_input_limit_w": 0, "last_output_limit_w": 0},
        ))

        self.assertEqual(result.status, CommandExecutionStatus.SKIPPED)
        self.assertEqual(result.reason, "native_setpoints_unchanged")
        self.assertEqual(target._zensdk_command_adapter.commands, [])

    async def test_no_change_never_writes(self):
        target = runtime(current_state=state(output_w=250, discharge_w=250))
        result = await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=250, should_write_mode=True,
            should_write_input=False, should_write_output=True,
        ))
        self.assertEqual(result.status, CommandExecutionStatus.SKIPPED)
        self.assertEqual(result.reason, "native_setpoints_unchanged")
        self.assertEqual(target._zensdk_command_adapter.commands, [])

    async def test_matching_stored_limit_restarts_inactive_direction(self):
        target = runtime(current_state=state(output_w=250, discharge_w=0))
        result = await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=250, should_write_mode=False,
            should_write_input=False, should_write_output=False,
            skipped=True, skip_reason="unchanged_within_tolerance",
        ))
        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        command = target._zensdk_command_adapter.commands[-1].command
        self.assertTrue(command.should_write_output)
        self.assertFalse(command.skipped)

    async def test_pv_ac_output_does_not_repeat_matching_limit(self):
        current = state(output_w=600, charge_w=58, discharge_w=0)
        current.ac_output_power_w = measured(600)
        current.ac_input_power_w = measured(0)
        target = runtime(current_state=current)
        command = DeviceCommand(
            "output", input_limit_w=0, output_limit_w=600,
            should_write_mode=True, should_write_input=True, should_write_output=True,
            metadata={"group_allocation": True},
        )
        for _ in range(3):
            result = await target.async_execute_device_command(command)
            self.assertEqual(result.status, CommandExecutionStatus.SKIPPED)
        self.assertEqual(target._zensdk_command_adapter.commands, [])

    def test_missing_ac_output_is_not_hidden_by_battery_discharge(self):
        current = state(output_w=600, discharge_w=100)
        current.ac_output_power_w = measured(0)
        command = DeviceCommand(
            "output", input_limit_w=0, output_limit_w=600,
            should_write_mode=False, should_write_input=False,
            should_write_output=False, skipped=True,
        )
        result = _skip_matching_writes(command, current)
        self.assertTrue(result.should_write_output)

    async def test_confirmed_inactive_hems_remains_usable_after_quiet_window(self):
        current = state(output_w=250, discharge_w=0)
        current.hems_active = MeasuredValue.available(
            False, observed_at=NOW - timedelta(minutes=5)
        )
        target = runtime(current_state=current)

        result = await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=250, should_write_mode=False,
            should_write_input=False, should_write_output=False,
            skipped=True, skip_reason="unchanged_within_tolerance",
        ))

        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        self.assertEqual(len(target._zensdk_command_adapter.commands), 1)

    async def test_stale_soc_blocks_but_stale_protection_snapshot_does_not(self):
        for field in ("soc_pct", "protection_active"):
            with self.subTest(field=field):
                current = state(output_w=250, discharge_w=0)
                setattr(
                    current,
                    field,
                    MeasuredValue.available(
                        False,
                        observed_at=NOW - timedelta(minutes=5),
                    ),
                )
                target = runtime(current_state=current)

                result = await target.async_execute_device_command(DeviceCommand(
                    "output", output_limit_w=250, should_write_mode=False,
                    should_write_input=False, should_write_output=True,
                ))

                if field == "soc_pct":
                    self.assertEqual(result.status, CommandExecutionStatus.SKIPPED)
                    self.assertEqual(result.reason, "native_state_not_fresh")
                    self.assertEqual(target._zensdk_command_adapter.commands, [])
                else:
                    self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
                    self.assertEqual(len(target._zensdk_command_adapter.commands), 1)

    def test_fresh_local_telemetry_does_not_require_online_marker(self):
        """Hyper Legacy MQTT can deliver fresh telemetry without online state."""

        target = runtime(current_state=state(
            online=None,
        ))

        self.assertIs(target.selected_device_state(), target._states[DEVICE])

    async def test_last_dispatch_reason_is_visible_without_identity(self):
        target = runtime(current_state=state(output_w=250, discharge_w=250))
        await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=250, should_write_mode=False,
            should_write_input=False, should_write_output=False,
            skipped=True, skip_reason="unchanged_within_tolerance",
        ))
        diagnostic = target.diagnostic_data()["last_command_result"]
        self.assertEqual(diagnostic["status"], "skipped")
        self.assertEqual(diagnostic["reason"], "native_setpoints_unchanged")
        self.assertNotIn(DEVICE, repr(diagnostic))

    async def test_profile_limit_is_clamped_only_by_central_gate(self):
        target = runtime()
        result = await target.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=3000, should_write_mode=False,
            should_write_input=False, should_write_output=True,
        ))
        self.assertEqual(result.status, CommandExecutionStatus.APPLIED)
        self.assertEqual(
            target._zensdk_command_adapter.commands[-1].command.output_limit_w,
            2400,
        )

    async def test_disabled_hems_disconnect_and_restart_state_fail_closed(self):
        disabled = runtime(enabled=False)
        result = await disabled.async_execute_device_command(DeviceCommand("output"))
        self.assertEqual(result.reason, "native_control_disabled")
        self.assertEqual(disabled._zensdk_command_adapter.commands, [])

        blocked = runtime(current_state=state(hems=True))
        result = await blocked.async_execute_device_command(DeviceCommand(
            "output", output_limit_w=10, should_write_mode=False,
            should_write_input=False, should_write_output=True,
        ))
        self.assertIn("zendure_hems_active", result.reason)
        self.assertEqual(blocked._zensdk_command_adapter.commands, [])

        disconnected = runtime()
        disconnected._zensdk_last_success[DEVICE] = NOW - timedelta(minutes=5)
        result = await disconnected.async_execute_device_command(DeviceCommand("output"))
        self.assertEqual(result.reason, "native_zensdk_not_ready")

        restarting = runtime()
        restarting._status = "connecting"
        result = await restarting.async_execute_device_command(DeviceCommand("output"))
        self.assertEqual(result.reason, "native_transport_not_ready")


if __name__ == "__main__":
    unittest.main()
