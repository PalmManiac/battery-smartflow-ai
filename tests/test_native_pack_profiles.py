"""Verified native battery model and capacity resolution."""

import unittest
from types import SimpleNamespace

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.native_capacity import (
    native_capacity,
    pack_capacity_kwh,
    resolve_pack_profile,
)


class NativePackProfileTests(unittest.TestCase):
    def test_serial_profiles_resolve_model_and_capacity_together(self):
        cases = {
            ("A003-test", None): ("AIO2400", 2.4),
            ("A000-test", None): ("AB1000", 0.96),
            ("B000-test", None): ("AB1000S", 0.96),
            ("B000-test", "70"): ("AB1000S", 0.96),
            ("C00F-test", None): ("AB2000S", 1.92),
            ("C00E-test", None): ("AB2000X", 1.92),
            ("C00A-test", None): ("AB2000", 1.92),
            ("F000-test", None): ("AB3000", 2.88),
            ("G000-test", None): ("AB3000L", 2.88),
            ("J02A-test", None): ("I2400", 2.4),
        }
        for (serial, pack_type), expected in cases.items():
            with self.subTest(serial=serial, pack_type=pack_type):
                profile = resolve_pack_profile(serial, pack_type)
                self.assertIsNotNone(profile)
                self.assertEqual((profile.model, profile.capacity_kwh), expected)
                self.assertEqual(
                    pack_capacity_kwh(serial, pack_type), expected[1]
                )

    def test_pack_type_fallback_handles_missing_or_short_serial(self):
        cases = {
            "5": ("AB3000X", 2.88),
            "250": ("AB1000", 0.96),
            "300": ("AB2000S / AB2000X", 1.92),
            "500": ("I2400", 2.4),
        }
        for pack_type, expected in cases.items():
            with self.subTest(pack_type=pack_type):
                profile = resolve_pack_profile("", pack_type)
                self.assertEqual((profile.model, profile.capacity_kwh), expected)

    def test_unknown_or_ambiguous_evidence_does_not_guess(self):
        self.assertIsNone(resolve_pack_profile(None, None))
        self.assertIsNone(resolve_pack_profile("short", "999"))
        self.assertEqual(pack_capacity_kwh(None, "5"), 2.88)
        self.assertIsNone(resolve_pack_profile(None, "70"))

    def test_type_70_needs_sf4000_parent_for_internal_pack(self):
        self.assertEqual(
            pack_capacity_kwh("B000-test", "70", "SolarFlow 800"), 0.96
        )
        self.assertEqual(
            pack_capacity_kwh("B000-test", "70", "SF4000MixAC+"), 8.0
        )
        self.assertEqual(
            resolve_pack_profile(None, "70", "SF4000MixAC+").model, "I8000"
        )

    def test_solarflow_800_four_ab1000s_total_384_kwh(self):
        packs = tuple(
            SimpleNamespace(
                pack_id=f"pack-{index}",
                serial_number=f"B000-{index}",
                pack_type=SimpleNamespace(valid=True, value="70"),
                soc_pct=SimpleNamespace(valid=True),
            )
            for index in range(4)
        )
        state = SimpleNamespace(model="SolarFlow 800", packs=packs, diagnostics={})

        result = native_capacity(state, expected_count=4)

        self.assertEqual(result.capacity_kwh, 3.84)
        self.assertEqual(result.reason, "pack_profiles")


if __name__ == "__main__":
    unittest.main()
