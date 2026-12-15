"""Tests for the optional per-phase export limit."""

from __future__ import annotations

import unittest

from support import bootstrap


bootstrap()

from custom_components.battery_smartflow_ai.phase_export_limit import (  # noqa: E402
    apply_phase_export_limit,
)


class PhaseExportLimitTests(unittest.TestCase):
    def test_total_wins_while_phase_export_is_below_limit(self):
        # Total import 300 W, battery phase exports 200 W: no change.
        self.assertEqual(apply_phase_export_limit(300.0, 0.0, -200.0, 800.0, 200.0), (300.0, 0.0))

    def test_phase_limit_reports_virtual_export_when_phase_exports_too_much(self):
        # Total 0 W but the battery phase exports 900 W: allowed 600 W,
        # so the controller must see 300 W export and reduce discharge.
        self.assertEqual(apply_phase_export_limit(0.0, 0.0, -900.0, 800.0, 200.0), (0.0, 300.0))

    def test_phase_limit_can_turn_import_into_virtual_export(self):
        # Other phases import 1000 W, battery phase exports 800 W.
        self.assertEqual(apply_phase_export_limit(200.0, 0.0, -800.0, 800.0, 100.0), (0.0, 100.0))

    def test_real_export_is_kept_when_larger(self):
        self.assertEqual(apply_phase_export_limit(0.0, 500.0, -100.0, 800.0, 0.0), (0.0, 500.0))

    def test_disabled_limit_passes_through(self):
        self.assertEqual(apply_phase_export_limit(0.0, 0.0, -2000.0, 0.0, 200.0), (0.0, 0.0))

    def test_invalid_phase_reading_invalidates_grid(self):
        self.assertEqual(apply_phase_export_limit(100.0, 0.0, None, 800.0, 200.0), (None, None))
        self.assertEqual(apply_phase_export_limit(100.0, 0.0, float("nan"), 800.0, 200.0), (None, None))

    def test_missing_grid_reading_is_kept(self):
        self.assertEqual(apply_phase_export_limit(None, None, -900.0, 800.0, 200.0), (None, None))

    def test_buffer_larger_than_limit_means_no_export(self):
        self.assertEqual(apply_phase_export_limit(0.0, 0.0, -50.0, 100.0, 300.0), (0.0, 50.0))


if __name__ == "__main__":
    unittest.main()
