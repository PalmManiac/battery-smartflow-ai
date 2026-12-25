"""Transport-neutral native Zendure state normalization tests."""

from __future__ import annotations

import json
import unittest
from base64 import b64encode
from dataclasses import fields
from datetime import datetime, timedelta, timezone

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.core.models import (
    DeviceOperatingMode,
    NeutralDeviceState,
    ValueValidity,
    ZendureTransport,
)
from custom_components.battery_smartflow_ai.hardware.zendure.cloud import (
    ZendureCloudClient,
)
from custom_components.battery_smartflow_ai.hardware.zendure.cloud_mqtt import (
    CloudMqttMessage,
)
from custom_components.battery_smartflow_ai.hardware.zendure.initial_sync import (
    ZendureInitialSyncRecorder,
)
from custom_components.battery_smartflow_ai.hardware.zendure.normalizer import (
    MAIN_PROPERTY_MAPPINGS,
    PACK_PROPERTY_MAPPINGS,
    MappingScope,
    ZendureCloudNormalizer,
)


class Response:
    def __init__(self, value):
        self.value = value

    async def json(self):
        return self.value


async def make_bootstrap(primary_model="SolarFlow2400AC"):
    token = b64encode(b"https://api.example.com.app-secret").decode()

    async def post(*_args, **_kwargs):
        return Response(
            {
                "code": 200,
                "success": True,
                "data": {
                    "deviceList": [
                        {
                            "deviceKey": "device-1",
                            "productKey": "product-1",
                            "productModel": primary_model,
                            "deviceName": "Primary",
                            "online": True,
                        },
                        {
                            "deviceKey": "device-2",
                            "productKey": "product-2",
                            "productModel": "SolarFlow800Pro",
                            "deviceName": "Secondary",
                            "online": True,
                        },
                    ],
                    "mqtt": {
                        "clientId": "client-secret",
                        "url": "mqtts://broker.secret:8883",
                        "username": "user-secret",
                        "password": "password-secret",
                    },
                },
            }
        )

    return await ZendureCloudClient(post).async_discover(token)


def report(at, payload, *, device="device-1", topic="properties/report"):
    raw = json.dumps(payload).encode()
    return CloudMqttMessage(
        received_at=at,
        topic=f"/product-1/{device}/{topic}",
        payload=raw,
        parsed_payload=payload,
        payload_format="json",
        device_candidate_id=f"cloud_mqtt:{device}",
        pack_id=None,
        known_topic=True,
        session_number=1,
    )


class ZendureNormalizerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bootstrap = await make_bootstrap()
        self.at = datetime(2026, 9, 2, 15, 0, tzinfo=timezone.utc)

    def full_payload(self):
        return {
            "properties": {
                "electricLevel": 55,
                "outputPackPower": 276,
                "packInputPower": 0,
                "gridInputPower": 279,
                "outputHomePower": 0,
                "solarInputPower": 620,
                "gridOffPower": 37,
                "acMode": 1,
                "inputLimit": 279,
                "outputLimit": 0,
                "chargeMaxLimit": 2400,
                "inverseMaxPower": 1800,
                "minSoc": 100,
                "socSet": 930,
                "socLimit": 1,
                "hemsState": 0,
                "faultLevel": 0,
                "heatState": 0,
                "hyperTmp": 2961,
                "BatVolt": 4953,
                "masterSoftVersion": 4106,
                "remainOutTime": 327,
                "oldMode": 0,
                "futureProperty": {"kept": "only in raw diagnostics"},
            },
            "packData": [
                {
                    "sn": "pack-a",
                    "packType": 5,
                    "socLevel": 54,
                    "state": 1,
                    "power": 227,
                    "maxTemp": 2961,
                    "totalVol": 4940,
                    "batcur": 46,
                    "maxVol": 330,
                    "minVol": 329,
                    "softVersion": 4106,
                    "heatState": 0,
                    "futurePackProperty": 123,
                },
                {
                    "sn": "pack-b",
                    "packType": 300,
                    "socLevel": 56,
                    "state": 2,
                    "power": 19,
                    "maxTemp": 2941,
                    "totalVol": 4930,
                    "batcur": 65532,
                    "maxVol": 329,
                    "minVol": 328,
                    "softVersion": 4123,
                },
            ],
        }

    async def test_complete_main_and_mixed_pack_state(self):
        result = ZendureCloudNormalizer(self.bootstrap).apply(
            report(self.at, self.full_payload())
        )
        self.assertIsNotNone(result)
        state = result.state
        self.assertIsInstance(state, NeutralDeviceState)
        self.assertEqual(state.observed_transport, ZendureTransport.CLOUD_MQTT)
        self.assertEqual(state.soc_pct.value, 55.0)
        self.assertEqual(state.charge_power_w.value, 276.0)
        self.assertEqual(state.offgrid_power_w.value, 37.0)
        self.assertEqual(state.discharge_power_w.value, 0.0)
        self.assertEqual(state.ac_input_power_w.value, 279.0)
        self.assertEqual(state.ac_output_power_w.value, 0.0)
        self.assertEqual(state.pv_power_w.value, 620.0)
        self.assertEqual(state.mode.value, DeviceOperatingMode.CHARGE)
        self.assertEqual(state.setpoints.input_limit_w.value, 279.0)
        self.assertEqual(state.setpoints.output_limit_w.value, 0.0)
        self.assertEqual(state.setpoints.min_soc_pct.value, 10.0)
        self.assertEqual(state.setpoints.max_soc_pct.value, 93.0)
        self.assertEqual(state.diagnostics["socLimit"].value, 1)
        self.assertTrue(state.diagnostics["socLimit"].valid)
        # remainOutTime (minutes until empty) must be captured as a raw diagnostic
        # so the timestamp sensor can derive an "empty at" estimate from it.
        self.assertEqual(state.diagnostics["remainOutTime"].value, 327)
        self.assertTrue(state.diagnostics["remainOutTime"].valid)
        # Regression: the device reports camelCase "oldMode"; the raw diagnostic
        # key must match that casing or the entity can never be populated.
        self.assertEqual(state.diagnostics["oldMode"].value, 0)
        self.assertTrue(state.diagnostics["oldMode"].valid)
        self.assertFalse(state.hems_active.value)
        self.assertAlmostEqual(state.temperature_c.value, 22.95)
        self.assertEqual(state.battery_voltage_v.value, 49.53)
        self.assertEqual(state.firmware.value, "4106")
        self.assertEqual(len(state.packs), 2)
        first, second = state.packs
        self.assertEqual(first.pack_id, "pack-a")
        self.assertEqual(first.serial_number, "pack-a")
        self.assertEqual(first.parent_system_id, state.system_id)
        self.assertEqual(first.charge_power_w.value, 227.0)
        self.assertEqual(first.discharge_power_w.value, 0.0)
        self.assertEqual(first.voltage_v.value, 49.4)
        self.assertEqual(first.current_a.value, 4.6)
        self.assertEqual(first.cell_min_v.value, 3.29)
        self.assertEqual(first.cell_max_v.value, 3.3)
        self.assertEqual(second.charge_power_w.value, 0.0)
        self.assertEqual(second.discharge_power_w.value, 19.0)
        self.assertEqual(second.current_a.value, -0.4)

    async def test_flat_cloud_state_applies_partial_device_and_pack_updates(self):
        bootstrap = await make_bootstrap(primary_model="Hyper 2000")
        normalizer = ZendureCloudNormalizer(bootstrap)
        initial = normalizer.apply(report(self.at, self.full_payload()))
        self.assertIsNotNone(initial)

        update_time = self.at + timedelta(seconds=45)
        flat_state = {
            "sn": "device-1",
            "hyperTmp": 3000,
            "solarInputPower": 740,
            "packData": [{"sn": "pack-a", "socLevel": 57}],
        }
        result = normalizer.apply(
            report(update_time, flat_state, topic="state"),
        )

        self.assertIsNotNone(result)
        state = result.state
        self.assertAlmostEqual(state.temperature_c.value, 26.85)
        self.assertEqual(state.pv_power_w.value, 740.0)
        # Partial updates do not erase other, previously observed values.
        self.assertEqual(state.ac_input_power_w.value, 279.0)
        self.assertEqual(state.soc_pct.value, 55.0)
        self.assertEqual(state.ac_input_power_w.observed_at, self.at)
        self.assertEqual(state.pv_power_w.observed_at, update_time)
        self.assertEqual(state.packs[0].soc_pct.value, 57.0)
        self.assertEqual(state.packs[1].soc_pct.value, 56.0)
        self.assertNotIn("sn", result.unknown_main_properties)
        self.assertEqual(result.unknown_main_properties, ("futureProperty",))
        self.assertEqual(
            result.unknown_pack_properties, ("futurePackProperty",)
        )

    async def test_pack_power_uses_same_report_current_when_state_is_omitted(self):
        normalizer = ZendureCloudNormalizer(self.bootstrap)
        normalizer.apply(report(self.at, self.full_payload()))

        later = self.at + timedelta(seconds=45)
        result = normalizer.apply(report(later, {
            "packData": [
                {"sn": "pack-a", "power": 167, "batcur": 65502},
                {"sn": "pack-b", "power": 83, "batcur": 17},
            ],
        }))
        self.assertEqual(result.state.packs[0].charge_power_w.value, 0.0)
        self.assertEqual(result.state.packs[0].discharge_power_w.value, 167.0)
        self.assertEqual(result.state.packs[1].charge_power_w.value, 83.0)
        self.assertEqual(result.state.packs[1].discharge_power_w.value, 0.0)
        self.assertEqual(result.state.packs[0].discharge_power_w.observed_at, later)

        unknown = normalizer.apply(report(later + timedelta(seconds=1), {
            "packData": [{"sn": "pack-b", "power": 100}],
        }))
        unknown_pack = next(pack for pack in unknown.state.packs if pack.pack_id == "pack-b")
        self.assertEqual(unknown_pack.discharge_power_w.validity, ValueValidity.INVALID)
        self.assertEqual(unknown_pack.reported_power_w.value, 100)
        self.assertEqual(unknown_pack.reported_power_w.observed_at, later + timedelta(seconds=1))

    async def test_hyper_split_pack_power_uses_only_recent_matching_current(self):
        normalizer = ZendureCloudNormalizer(await make_bootstrap("Hyper2000"))
        normalizer.apply(report(self.at, {
            "properties": {"packNum": 2, "electricLevel": 41},
            "packData": [
                {"sn": "pack-a", "totalVol": 4960, "batcur": 6, "state": 1, "power": 29},
                {"sn": "pack-b", "totalVol": 4960, "batcur": 6, "state": 1, "power": 29},
            ],
        }))
        later = self.at + timedelta(seconds=10)
        result = normalizer.apply(report(later, {"packData": [{"sn": "pack-b", "power": 29}]}))
        pack = next(p for p in result.state.packs if p.pack_id == "pack-b")
        self.assertEqual(pack.charge_power_w.value, 29)
        self.assertEqual(pack.discharge_power_w.value, 0)
        self.assertEqual(pack.current_a.observed_at, self.at)
        diagnostic = normalizer.pack_power_diagnostics("cloud_mqtt:device-1")["packs"]["pack-b"]
        self.assertEqual(diagnostic["direction_source"], "recent_pack_current")
        self.assertEqual(diagnostic["current_observed_at"], self.at)
        self.assertEqual(diagnostic["raw_fields"], {"power": 29})

        for seconds, power in ((31, 29), (15, 200)):
            result = normalizer.apply(report(
                self.at + timedelta(seconds=seconds),
                {"packData": [{"sn": "pack-b", "power": power}]},
            ))
            pack = next(p for p in result.state.packs if p.pack_id == "pack-b")
            self.assertEqual(pack.charge_power_w.validity, ValueValidity.INVALID)
            self.assertEqual(pack.discharge_power_w.validity, ValueValidity.INVALID)
            self.assertEqual(
                normalizer.pack_power_diagnostics("cloud_mqtt:device-1")["packs"]["pack-b"]["reason"],
                "direction_unavailable",
            )

    async def test_sparse_hyper_power_can_be_displayed_without_changing_normalized_direction(self):
        from custom_components.battery_smartflow_ai.native_pack_display import (
            infer_pack_display_direction,
        )

        normalizer = ZendureCloudNormalizer(await make_bootstrap("Hyper2000"))
        result = normalizer.apply(report(self.at, {
            "properties": {"packNum": 2, "outputPackPower": 84, "packInputPower": 0},
            "packData": [
                {"sn": "pack-a", "state": 1, "power": 39},
                {"sn": "pack-b", "power": 39},
            ],
        }))
        state = result.state
        pack = next(p for p in state.packs if p.pack_id == "pack-b")
        self.assertEqual(pack.charge_power_w.validity, ValueValidity.INVALID)
        estimate = infer_pack_display_direction(
            model="Hyper2000", online=True, now=self.at,
            system={"charge_power_w": state.charge_power_w,
                    "discharge_power_w": state.discharge_power_w},
            pack={"reported_power_w": pack.reported_power_w,
                  "charge_power_w": pack.charge_power_w,
                  "discharge_power_w": pack.discharge_power_w,
                  "state_code": pack.state_code, "current_a": pack.current_a},
        )
        self.assertEqual((estimate.charge_w, estimate.discharge_w), (39, 0))
        self.assertEqual(pack.charge_power_w.validity, ValueValidity.INVALID)

    async def test_pack_power_diagnostics_do_not_copy_arbitrary_raw_fields(self):
        normalizer = ZendureCloudNormalizer(self.bootstrap)
        normalizer.apply(report(self.at, {
            "packData": [{"sn": "pack-b", "power": "unexpected secret", "token": "secret"}],
        }))
        diagnostic = normalizer.pack_power_diagnostics("cloud_mqtt:device-1")["packs"]["pack-b"]
        self.assertEqual(diagnostic["reason"], "power_not_numeric")
        self.assertEqual(diagnostic["raw_fields"], {"power": {"type": "str"}})

    async def test_split_power_direction_is_pack_local_and_model_scoped(self):
        for model, expected in (
            ("Hyper 2000", ValueValidity.VALID),
            ("SolarFlow2400AC", ValueValidity.INVALID),
        ):
            normalizer = ZendureCloudNormalizer(await make_bootstrap(model))
            normalizer.apply(report(self.at, {
                "packData": [
                    {"sn": "pack-a", "totalVol": 4960, "batcur": 6},
                    {"sn": "pack-b", "totalVol": 4960, "batcur": 65530},
                ],
            }))
            result = normalizer.apply(report(
                self.at + timedelta(seconds=5),
                {"packData": [{"sn": "pack-b", "power": 29}]},
            ))
            pack = next(p for p in result.state.packs if p.pack_id == "pack-b")
            self.assertEqual(pack.discharge_power_w.validity, expected)
            if expected is ValueValidity.VALID:
                self.assertEqual(pack.discharge_power_w.value, 29)
                self.assertEqual(pack.charge_power_w.value, 0)

    async def test_complete_report_retires_packs_missing_from_inventory(self):
        normalizer = ZendureCloudNormalizer(self.bootstrap)
        initial = normalizer.apply(report(self.at, self.full_payload()))
        self.assertEqual(
            {pack.pack_id for pack in initial.state.packs},
            {"pack-a", "pack-b"},
        )

        replacement_time = self.at + timedelta(minutes=5)
        replacement = normalizer.apply(
            report(
                replacement_time,
                {"properties": {"electricLevel": 60}, "packData": [
                    {"sn": "pack-new", "packType": 5, "socLevel": 62},
                ]},
            )
        )

        self.assertEqual(
            [pack.pack_id for pack in replacement.state.packs], ["pack-new"]
        )

    async def test_hyper_inventory_requires_confirmation_for_pack_additions(self):
        normalizer = ZendureCloudNormalizer(
            await make_bootstrap(primary_model="Hyper 2000")
        )
        one_pack = {
            "properties": {},
            "packData": [
                {"sn": "pack-a", "packType": 5, "socLevel": 70},
            ],
        }
        two_packs = {
            "properties": {},
            "packData": [
                {"sn": "pack-a", "packType": 5, "socLevel": 70},
                {"sn": "pack-b", "packType": 5, "socLevel": 68},
            ],
        }
        replacement_packs = {
            "properties": {},
            "packData": [
                {"sn": "pack-a", "packType": 5, "socLevel": 70},
                {"sn": "pack-c", "packType": 5, "socLevel": 66},
            ],
        }

        initial = normalizer.apply(report(self.at, one_pack))
        self.assertEqual(
            [pack.pack_id for pack in initial.state.packs], ["pack-a"]
        )

        transient_addition = normalizer.apply(
            report(self.at + timedelta(seconds=1), two_packs)
        )
        self.assertEqual(
            [pack.pack_id for pack in transient_addition.state.packs], ["pack-a"]
        )
        confirmed_addition = normalizer.apply(
            report(self.at + timedelta(seconds=2), two_packs)
        )
        self.assertEqual(
            {pack.pack_id for pack in confirmed_addition.state.packs},
            {"pack-a", "pack-b"},
        )

        transient_identity_change = normalizer.apply(
            report(self.at + timedelta(seconds=3), replacement_packs)
        )
        self.assertEqual(
            {pack.pack_id for pack in transient_identity_change.state.packs},
            {"pack-a", "pack-b"},
        )
        confirmed_identity_change = normalizer.apply(
            report(self.at + timedelta(seconds=4), replacement_packs)
        )
        self.assertEqual(
            {pack.pack_id for pack in confirmed_identity_change.state.packs},
            {"pack-a", "pack-c"},
        )

    async def test_hyper_inventory_ignores_single_report_with_missing_pack(self):
        normalizer = ZendureCloudNormalizer(
            await make_bootstrap(primary_model="Hyper 2000")
        )
        both_packs = {
            "properties": {},
            "packData": [
                {"sn": "pack-a", "packType": 5, "socLevel": 70},
                {"sn": "pack-b", "packType": 5, "socLevel": 68},
            ],
        }
        only_first_pack = {
            "properties": {},
            "packData": [
                {"sn": "pack-a", "packType": 5, "socLevel": 70},
            ],
        }

        normalizer.apply(report(self.at, both_packs))
        transient = normalizer.apply(
            report(self.at + timedelta(seconds=1), only_first_pack)
        )
        self.assertEqual(
            {pack.pack_id for pack in transient.state.packs},
            {"pack-a", "pack-b"},
        )

        recovered = normalizer.apply(
            report(self.at + timedelta(seconds=2), both_packs)
        )
        self.assertEqual(
            {pack.pack_id for pack in recovered.state.packs},
            {"pack-a", "pack-b"},
        )

        normalizer.apply(report(self.at + timedelta(seconds=3), only_first_pack))
        confirmed_removal = normalizer.apply(
            report(self.at + timedelta(seconds=4), only_first_pack)
        )
        self.assertEqual(
            [pack.pack_id for pack in confirmed_removal.state.packs], ["pack-a"]
        )

    async def test_hyper_pack_count_prevents_sparse_group_from_shrinking_inventory(self):
        normalizer = ZendureCloudNormalizer(
            await make_bootstrap(primary_model="Hyper 2000")
        )
        pack_s = {"sn": "C01F-pack-s", "packType": 300, "socLevel": 70}
        pack_x = {"sn": "C01E-pack-x", "packType": 300, "socLevel": 68}

        partial_initial = normalizer.apply(
            report(
                self.at,
                {"properties": {"packNum": 2}, "packData": [pack_s]},
            )
        )
        self.assertEqual(partial_initial.state.packs, ())

        complete = normalizer.apply(
            report(
                self.at + timedelta(seconds=1),
                {"properties": {"packNum": 2}, "packData": [pack_s, pack_x]},
            )
        )
        self.assertEqual(
            {pack.pack_id for pack in complete.state.packs},
            {"C01F-pack-s", "C01E-pack-x"},
        )

        sparse_group = None
        for second in (2, 3, 4):
            sparse_group = normalizer.apply(
                report(
                    self.at + timedelta(seconds=second),
                    {"properties": {"packNum": 2}, "packData": [pack_s]},
                )
            )
        self.assertEqual(
            {pack.pack_id for pack in sparse_group.state.packs},
            {"C01F-pack-s", "C01E-pack-x"},
        )
        self.assertEqual(
            next(pack for pack in sparse_group.state.packs if pack.pack_id == "C01E-pack-x").soc_pct.value,
            68.0,
        )

        first_removed_pack_report = normalizer.apply(
            report(
                self.at + timedelta(seconds=5),
                {"properties": {"packNum": 1}, "packData": [pack_s]},
            )
        )
        self.assertEqual(len(first_removed_pack_report.state.packs), 2)
        confirmed_removal = normalizer.apply(
            report(
                self.at + timedelta(seconds=6),
                {"properties": {"packNum": 1}, "packData": [pack_s]},
            )
        )
        self.assertEqual(
            [pack.pack_id for pack in confirmed_removal.state.packs],
            ["C01F-pack-s"],
        )

    async def test_command_echo_cannot_become_reported_device_state(self):
        normalizer = ZendureCloudNormalizer(self.bootstrap)
        result = normalizer.apply(
            report(
                self.at,
                {"properties": {"minSoc": 100, "socSet": 1000}},
                topic="properties/write",
            )
        )
        self.assertIsNone(result)

    async def test_incremental_update_preserves_previous_values_and_valid_zero(self):
        normalizer = ZendureCloudNormalizer(self.bootstrap)
        normalizer.apply(report(self.at, self.full_payload()))
        result = normalizer.apply(
            report(
                self.at + timedelta(seconds=5),
                {"properties": {"electricLevel": 0, "inputLimit": 0}},
            )
        )
        self.assertEqual(result.state.soc_pct.value, 0.0)
        self.assertTrue(result.state.soc_pct.valid)
        self.assertEqual(result.state.setpoints.input_limit_w.value, 0.0)
        self.assertEqual(result.state.pv_power_w.value, 620.0)
        self.assertEqual(
            result.state.pv_power_w.observed_at,
            self.at,
        )

    async def test_hyper_zero_battery_voltage_is_unavailable_not_zero_volts(self):
        normalizer = ZendureCloudNormalizer(
            await make_bootstrap(primary_model="Hyper 2000")
        )
        result = normalizer.apply(
            report(self.at, {"properties": {"BatVolt": 0}})
        )
        self.assertFalse(result.state.battery_voltage_v.valid)
        self.assertIsNone(result.state.battery_voltage_v.value)
        self.assertEqual(
            result.state.battery_voltage_v.validity,
            ValueValidity.UNAVAILABLE,
        )

    async def test_explicit_no_error_overrides_nonzero_zensdk_fault_level(self):
        """SF2400AC faultLevel=2 is no protection block when is_error=0."""
        result = ZendureCloudNormalizer(self.bootstrap).apply(
            report(
                self.at,
                {"properties": {"faultLevel": 2, "is_error": 0}},
            )
        )

        self.assertTrue(result.state.protection_active.valid)
        self.assertFalse(result.state.protection_active.value)

    async def test_empty_cloud_error_event_clears_fault_level_fallback(self):
        """The Cloud error snapshot is authoritative for ZenSDK devices."""
        normalizer = ZendureCloudNormalizer(self.bootstrap)
        initial = normalizer.apply(
            report(self.at, {"properties": {"faultLevel": 2}})
        )
        self.assertTrue(initial.state.protection_active.value)

        cleared = normalizer.apply(
            report(
                self.at + timedelta(milliseconds=1),
                {"offData": 0, "eventId": 3, "data": []},
                topic="event/error",
            )
        )

        self.assertTrue(cleared.state.protection_active.valid)
        self.assertFalse(cleared.state.protection_active.value)
        self.assertEqual(
            cleared.state.protection_active.observed_at,
            self.at + timedelta(milliseconds=1),
        )

    async def test_populated_cloud_error_event_sets_explicit_error(self):
        normalizer = ZendureCloudNormalizer(self.bootstrap)
        result = normalizer.apply(
            report(
                self.at,
                {"offData": 0, "eventId": 3, "data": [{"code": 17}]},
                topic="event/error",
            )
        )

        self.assertTrue(result.state.protection_active.valid)
        self.assertTrue(result.state.protection_active.value)

    async def test_hyper_clear_fault_level_overrides_sticky_cloud_error_event(self):
        normalizer = ZendureCloudNormalizer(
            await make_bootstrap(primary_model="Hyper 2000")
        )
        normalizer.apply(
            report(self.at, {"properties": {"faultLevel": 0}})
        )

        result = normalizer.apply(
            report(
                self.at + timedelta(seconds=1),
                {"offData": 1, "eventId": 3, "data": []},
                topic="event/error",
            )
        )

        self.assertTrue(result.state.fault_code.valid)
        self.assertEqual(result.state.fault_code.value, 0)
        self.assertTrue(result.state.protection_active.valid)
        self.assertFalse(result.state.protection_active.value)
        self.assertEqual(result.state.protection_active.observed_at, self.at)

    async def test_hyper_error_event_still_blocks_with_active_fault_level(self):
        normalizer = ZendureCloudNormalizer(
            await make_bootstrap(primary_model="Hyper 2000")
        )
        normalizer.apply(
            report(self.at, {"properties": {"faultLevel": 2}})
        )

        result = normalizer.apply(
            report(
                self.at + timedelta(seconds=1),
                {"offData": 1, "eventId": 3, "data": []},
                topic="event/error",
            )
        )

        self.assertTrue(result.state.protection_active.valid)
        self.assertTrue(result.state.protection_active.value)

    async def test_cloud_device_report_does_not_refresh_error_snapshot(self):
        normalizer = ZendureCloudNormalizer(
            self.bootstrap, stale_after_seconds=30
        )
        initial = normalizer.apply(
            report(
                self.at,
                {"offData": 1, "eventId": 3, "data": []},
                topic="event/error",
            )
        )
        self.assertTrue(initial.state.protection_active.value)

        refreshed_at = self.at + timedelta(seconds=31)
        result = normalizer.apply(
            report(
                refreshed_at,
                {"properties": {"electricLevel": 55}},
            ),
            now=refreshed_at,
        )

        self.assertFalse(result.state.protection_active.valid)
        self.assertEqual(result.state.protection_active.validity, ValueValidity.STALE)
        self.assertEqual(result.state.protection_active.observed_at, self.at)

    async def test_cloud_getall_echo_cannot_refresh_confirmed_error_state(self):
        normalizer = ZendureCloudNormalizer(
            self.bootstrap, stale_after_seconds=30
        )
        normalizer.apply(
            report(
                self.at,
                {"offData": 0, "eventId": 3, "data": []},
                topic="event/error",
            )
        )

        after_window = self.at + timedelta(seconds=31)
        result = normalizer.apply(
            report(
                after_window,
                {"properties": ["getAll"]},
                topic="properties/read",
            ),
            now=after_window,
        )

        self.assertIsNone(result)
        snapshot = normalizer.snapshot("cloud_mqtt:device-1", now=after_window)
        self.assertFalse(snapshot.state.protection_active.valid)

    async def test_missing_invalid_unsupported_stale_and_offline_are_distinct(self):
        system_id = "cloud_mqtt:device-1"
        normalizer = ZendureCloudNormalizer(
            self.bootstrap,
            stale_after_seconds=10,
            supported_device_targets={
                system_id: frozenset({"soc_pct", "pv_power_w"})
            },
        )
        initial = normalizer.snapshot(system_id, now=self.at)
        self.assertEqual(
            initial.state.soc_pct.validity,
            ValueValidity.NEVER_RECEIVED,
        )
        self.assertEqual(
            initial.state.hems_active.validity,
            ValueValidity.UNSUPPORTED,
        )
        invalid = normalizer.apply(
            report(self.at, {"properties": {"electricLevel": "55"}})
        )
        self.assertEqual(invalid.state.soc_pct.validity, ValueValidity.INVALID)
        normalizer.apply(
            report(self.at, {"properties": {"electricLevel": 55}})
        )
        stale = normalizer.snapshot(
            system_id, now=self.at + timedelta(seconds=11)
        )
        self.assertEqual(stale.state.soc_pct.value, 55.0)
        self.assertEqual(stale.state.soc_pct.validity, ValueValidity.STALE)
        normalizer.set_online(system_id, False)
        offline = normalizer.snapshot(system_id, now=self.at)
        self.assertEqual(offline.state.soc_pct.value, 55.0)
        self.assertEqual(offline.state.soc_pct.validity, ValueValidity.OFFLINE)
        self.assertFalse(offline.state.online.value)

    async def test_hyper_cloud_display_values_bridge_grouped_reports(self):
        """Legacy Cloud groups must not flash unavailable between reports."""

        bootstrap = await make_bootstrap("Hyper 2000")
        normalizer = ZendureCloudNormalizer(bootstrap)
        normalizer.apply(
            report(self.at, {"properties": {"electricLevel": 55}})
        )

        between_groups = normalizer.snapshot(
            "cloud_mqtt:device-1",
            now=self.at + timedelta(seconds=179),
        )
        self.assertTrue(between_groups.state.soc_pct.valid)
        self.assertEqual(between_groups.state.soc_pct.value, 55.0)

        expired = normalizer.snapshot(
            "cloud_mqtt:device-1",
            now=self.at + timedelta(seconds=181),
        )
        self.assertEqual(expired.state.soc_pct.validity, ValueValidity.STALE)

    async def test_out_of_range_and_non_finite_values_are_invalid(self):
        normalizer = ZendureCloudNormalizer(self.bootstrap)
        invalid = normalizer.apply(
            report(
                self.at,
                {
                    "properties": {
                        "electricLevel": 101,
                        "solarInputPower": float("inf"),
                    }
                },
            )
        )
        self.assertEqual(invalid.state.soc_pct.validity, ValueValidity.INVALID)
        self.assertEqual(invalid.state.pv_power_w.validity, ValueValidity.INVALID)

    async def test_hems_energy_topic_is_observed_as_blocker_input_only(self):
        normalizer = ZendureCloudNormalizer(self.bootstrap)
        system_id = self.bootstrap.devices[0].candidate.candidate_id
        normalizer.set_hems_monitoring(system_id, True, observed_at=self.at)
        result = normalizer.apply(
            report(self.at, {}, topic="properties/energy")
        )
        self.assertTrue(result.state.hems_active.value)
        self.assertTrue(result.state.hems_active.valid)

    async def test_zensdk_report_without_hems_does_not_imply_inactive(self):
        normalizer = ZendureCloudNormalizer(self.bootstrap)
        result = normalizer.apply(
            report(
                self.at,
                {"properties": {"smartMode": 0, "IOTState": 2, "bindstate": 0}},
                topic="zensdk/properties/report",
            )
        )
        self.assertIsNone(result.state.hems_active.value)
        self.assertEqual(
            result.state.hems_active.validity,
            ValueValidity.NEVER_RECEIVED,
        )

    async def test_unknown_device_message_is_not_guessed(self):
        normalizer = ZendureCloudNormalizer(self.bootstrap)
        unknown = report(self.at, self.full_payload(), device="not-discovered")
        self.assertIsNone(normalizer.apply(unknown))

    async def test_mapping_contract_records_units_scale_sign_type_and_scope(self):
        min_soc = MAIN_PROPERTY_MAPPINGS["minSoc"]
        current = PACK_PROPERTY_MAPPINGS["batcur"]
        wifi_state = MAIN_PROPERTY_MAPPINGS["wifiState"]
        self.assertEqual(min_soc.target, "min_soc_pct")
        self.assertEqual(min_soc.scale, 0.1)
        self.assertEqual(wifi_state.target, "wifiState")
        self.assertEqual(wifi_state.scope, MappingScope.MAIN)
        self.assertEqual(min_soc.scope, MappingScope.MAIN)
        self.assertEqual(current.raw_types, (int,))
        self.assertEqual(current.raw_unit, "0.1 A signed16")
        self.assertEqual(current.target_unit, "A")
        self.assertEqual(current.sign, "signed")

    async def test_neutral_models_have_no_credentials_or_raw_property_names(self):
        field_names = {item.name for item in fields(NeutralDeviceState)}
        forbidden = {
            "username",
            "password",
            "client_id",
            "broker",
            "electricLevel",
            "inputLimit",
            "outputLimit",
        }
        self.assertFalse(field_names & forbidden)
        state = ZendureCloudNormalizer(self.bootstrap).apply(
            report(self.at, self.full_payload())
        ).state
        representation = repr(state)
        for secret in (
            "client-secret",
            "user-secret",
            "password-secret",
            "broker.secret",
        ):
            self.assertNotIn(secret, representation)

    async def test_initial_sync_summary_reports_mapper_coverage_for_packs(self):
        recorder = ZendureInitialSyncRecorder(
            self.bootstrap,
            quiet_period=1,
            hard_timeout=2,
        )
        recorder.observe_message(report(self.at, self.full_payload()))
        summary = recorder.finish(complete=True, reason="test").as_dict()[
            "bsfai_interpretation"
        ]["properties"]
        self.assertEqual(summary["electricLevel"]["mapping_status"], "mapped")
        self.assertEqual(summary["futureProperty"]["mapping_status"], "unmapped")
        self.assertEqual(summary["packData[].socLevel"]["mapping_status"], "mapped")
        self.assertEqual(
            summary["packData[].futurePackProperty"]["mapping_status"],
            "unmapped",
        )


if __name__ == "__main__":
    unittest.main()
