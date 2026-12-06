"""Tests for the native Home Assistant diagnostics download."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from support import bootstrap

bootstrap()

from custom_components.battery_smartflow_ai.const import DOMAIN
from custom_components.battery_smartflow_ai.debug_exporter import DEBUG_DIRECTORY
from custom_components.battery_smartflow_ai.diagnostics import (
    _load_latest_package,
    _multi_system_snapshot,
    async_get_config_entry_diagnostics,
)


class DebugDiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.config_directory = Path(self.tempdir.name)
        self.directory = self.config_directory / DEBUG_DIRECTORY
        self.directory.mkdir(parents=True)

    def test_download_loads_and_redacts_latest_owned_package(self) -> None:
        path = self.directory / "bsfai_debug_2026-08-12_13-13-43.json"
        path.write_text(
            json.dumps({"meta": {"schema": "battery_smartflow_ai.debug"}, "token": "secret"}),
            encoding="utf-8",
        )

        result = _load_latest_package(
            str(path),
            config_directory=str(self.config_directory),
        )

        self.assertEqual(result["meta"]["schema"], "battery_smartflow_ai.debug")
        self.assertEqual(result["token"], "[REDACTED]")

    def test_download_rejects_file_outside_owned_directory(self) -> None:
        outside = self.config_directory / "unrelated.json"
        outside.write_text('{"private": true}', encoding="utf-8")

        result = _load_latest_package(
            str(outside),
            config_directory=str(self.config_directory),
        )

        self.assertEqual(result["status"], "debug_package_unavailable")

    def test_multi_system_snapshot_includes_charge_commit_origin(self) -> None:
        coordinator = SimpleNamespace(
            entry=SimpleNamespace(options={}),
            native_zendure=None,
            _persist={
                "charge_commit_active": True,
                "charge_commit_source_reason": "learned_charge_window_active",
                "charge_commit_target_soc": 45.0,
                "charge_commit_price_per_kwh": 0.1536,
                "charge_commit_started_at": "2026-12-06T00:48:00+00:00",
            },
        )
        hass = SimpleNamespace(data={DOMAIN: {"entry": coordinator}})

        snapshot = _multi_system_snapshot(hass)

        commit = snapshot["systems"][0]["charge_commit"]
        self.assertTrue(commit["charge_commit_active"])
        self.assertEqual(commit["charge_commit_source_reason"], "learned_charge_window_active")
        self.assertEqual(commit["charge_commit_target_soc"], 45.0)
        self.assertEqual(commit["charge_commit_price_per_kwh"], 0.1536)

    async def _download_with_both_captures(self, *, debug_path: str | None):
        native_path = self.directory / "zendure_initial_sync_old.json"
        native_path.write_text(
            json.dumps({"meta": {"schema": "battery_smartflow_ai.zendure_initial_sync"}}),
            encoding="utf-8",
        )
        native = SimpleNamespace(
            capture_path=str(native_path), diagnostic_data=lambda: {"status": "ready"}
        )
        coordinator = SimpleNamespace(
            native_zendure=native,
            debug_last_package_path=debug_path,
            _full_charge_maintenance=None,
        )

        async def run_in_executor(job):
            return job()

        hass = SimpleNamespace(
            data={DOMAIN: {"entry": coordinator}},
            config=SimpleNamespace(config_dir=str(self.config_directory)),
            async_add_executor_job=run_in_executor,
        )
        with patch(
            "custom_components.battery_smartflow_ai.diagnostics._multi_system_snapshot",
            return_value={},
        ):
            return await async_get_config_entry_diagnostics(
                hass, SimpleNamespace(entry_id="entry")
            )

    async def test_download_prefers_completed_debug_recording(self) -> None:
        debug_path = self.directory / "bsfai_debug_new.json"
        debug_path.write_text(
            json.dumps({"meta": {"schema": "battery_smartflow_ai.debug"}}),
            encoding="utf-8",
        )

        result = await self._download_with_both_captures(debug_path=str(debug_path))

        self.assertEqual(result["package"]["meta"]["schema"], "battery_smartflow_ai.debug")
        self.assertNotIn("native_zendure", result)

    async def test_download_falls_back_to_native_capture(self) -> None:
        result = await self._download_with_both_captures(debug_path=None)

        self.assertEqual(
            result["package"]["meta"]["schema"],
            "battery_smartflow_ai.zendure_initial_sync",
        )
        self.assertEqual(result["native_zendure"], {"status": "ready"})


if __name__ == "__main__":
    unittest.main()
