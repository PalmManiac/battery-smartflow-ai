"""Tests for the optional per-phase export limit (discharge cap)."""

from __future__ import annotations

import unittest

from support import bootstrap


bootstrap()

from custom_components.battery_smartflow_ai.phase_export_limit import (  # noqa: E402
    allowed_phase_export_w,
    compute_phase_export_cap_w,
)


def cap(phase, last, limit=800.0, buffer=200.0):
    return compute_phase_export_cap_w(
        phase_power_w=phase, last_output_w=last, limit_w=limit, buffer_w=buffer
    )


class PhaseExportCapTests(unittest.TestCase):
    def test_disabled_limit_returns_none(self):
        self.assertIsNone(cap(-2000.0, 2400.0, limit=0.0))
        self.assertIsNone(cap(-2000.0, 2400.0, limit=None))

    def test_allowed_export(self):
        self.assertEqual(allowed_phase_export_w(800.0, 200.0), 600.0)
        self.assertEqual(allowed_phase_export_w(100.0, 300.0), 0.0)

    def test_cap_above_output_while_phase_export_below_allowed(self):
        # Phase exports 200 W at 1500 W output: 400 W headroom.
        self.assertEqual(cap(-200.0, 1500.0), 1900.0)

    def test_cap_reduces_output_by_excess_export(self):
        # Phase exports 900 W at 2000 W output: 300 W too much.
        self.assertEqual(cap(-900.0, 2000.0), 1700.0)

    def test_phase_import_adds_headroom(self):
        self.assertEqual(cap(300.0, 1000.0), 1900.0)

    def test_cap_never_negative(self):
        self.assertEqual(cap(-2000.0, 500.0), 0.0)

    def test_invalid_phase_reading_uses_fixed_fallback_output(self):
        for reading in (None, float("nan"), "unavailable"):
            self.assertEqual(
                compute_phase_export_cap_w(
                    phase_power_w=reading,
                    last_output_w=2000.0,
                    limit_w=800.0,
                    buffer_w=200.0,
                ),
                800.0,
            )
        self.assertEqual(
            compute_phase_export_cap_w(
                phase_power_w=None,
                last_output_w=2000.0,
                limit_w=800.0,
                buffer_w=200.0,
                fallback_output_w=500.0,
            ),
            500.0,
        )

    def test_converges_to_allowed_export(self):
        # Simple plant: phase power = house load on phase - output.
        load_on_phase, output = 400.0, 2400.0
        for _ in range(5):
            phase = load_on_phase - output
            output = min(2400.0, cap(phase, output))
        self.assertAlmostEqual(load_on_phase - output, -600.0)


if __name__ == "__main__":
    unittest.main()
