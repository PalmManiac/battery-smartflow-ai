"""Only a previously configured ZenSDK device may start without Cloud."""

import asyncio
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, patch

from support import bootstrap

bootstrap()

helpers_module = ModuleType("homeassistant.helpers")
aiohttp_module = ModuleType("homeassistant.helpers.aiohttp_client")
aiohttp_module.async_get_clientsession = lambda _hass: None
sys.modules.setdefault("homeassistant.helpers", helpers_module)
sys.modules.setdefault("homeassistant.helpers.aiohttp_client", aiohttp_module)

from custom_components.battery_smartflow_ai.hardware.zendure.cloud import (
    ZendureCloudError,
)
from custom_components.battery_smartflow_ai.hardware.zendure.zensdk import (
    ZenSdkReadResult,
)
from custom_components.battery_smartflow_ai.native_offline_bootstrap import (
    cached_local_bootstrap,
    cached_zensdk_bootstrap,
)
from custom_components.battery_smartflow_ai.native_zendure_runtime import (
    NativeZendureRuntime,
)

DEVICE_ID = "cloud_mqtt:device-1"


def _records():
    return {
        DEVICE_ID: {
            "setup_status": "configured",
            "transport": "zensdk",
            "serial_number": "WOB1NHMAM123456",
            "model": "solarFlow2400Pro",
            "display_name": "SolarFlow 2400 Pro",
        }
    }


def test_cached_zensdk_identity_can_be_rebuilt() -> None:
    result = cached_zensdk_bootstrap(_records(), DEVICE_ID, frozenset({DEVICE_ID}))
    assert result is not None
    candidate = result.devices[0].candidate
    assert candidate.candidate_id == DEVICE_ID
    assert candidate.identity.serial_number == "WOB1NHMAM123456"


def test_missing_full_serial_or_wrong_selected_device_blocks_offline_start() -> None:
    records = _records()
    records[DEVICE_ID].pop("serial_number")
    assert cached_zensdk_bootstrap(records, DEVICE_ID, frozenset()) is None
    assert cached_zensdk_bootstrap(_records(), "cloud_mqtt:other", frozenset()) is None


def test_mixed_or_legacy_transports_cannot_use_cached_zensdk_bootstrap() -> None:
    for transport in ("cloud_mqtt", "local_mqtt"):
        records = _records()
        records[DEVICE_ID]["transport"] = transport
        assert cached_zensdk_bootstrap(records, DEVICE_ID, frozenset()) is None


def test_missing_group_member_blocks_offline_group_start() -> None:
    assert cached_zensdk_bootstrap(
        _records(), DEVICE_ID, frozenset({DEVICE_ID, "cloud_mqtt:device-2"})
    ) is None


def test_offline_start_requires_matching_local_report() -> None:
    asyncio.run(_offline_start_requires_matching_local_report())


async def _offline_start_requires_matching_local_report() -> None:
    runtime = NativeZendureRuntime(
        SimpleNamespace(),
        app_token="configured",
        selected_device=DEVICE_ID,
        device_setups={"devices": _records()},
        notify=lambda: None,
    )
    cloud_failure = ZendureCloudError("cannot_connect")
    with (
        patch(
            "custom_components.battery_smartflow_ai.native_zendure_runtime."
            "ZendureCloudClient.async_discover",
            new=AsyncMock(side_effect=cloud_failure),
        ),
        patch(
            "custom_components.battery_smartflow_ai.native_zendure_runtime."
            "async_read_zensdk_reports",
            new=AsyncMock(return_value=ZenSdkReadResult(
                (SimpleNamespace(device_candidate_id=DEVICE_ID, transport="zensdk"),),
                (),
            )),
        ),
    ):
        result, offline = await runtime._discover_startup_bootstrap()
    assert offline is True
    assert result.devices[0].candidate.candidate_id == DEVICE_ID


def test_offline_start_rejects_missing_local_report() -> None:
    asyncio.run(_offline_start_rejects_missing_local_report())


async def _offline_start_rejects_missing_local_report() -> None:
    runtime = NativeZendureRuntime(
        SimpleNamespace(),
        app_token="configured",
        selected_device=DEVICE_ID,
        device_setups={"devices": _records()},
        notify=lambda: None,
    )
    with (
        patch(
            "custom_components.battery_smartflow_ai.native_zendure_runtime."
            "ZendureCloudClient.async_discover",
            new=AsyncMock(side_effect=ZendureCloudError("cannot_connect")),
        ),
        patch(
            "custom_components.battery_smartflow_ai.native_zendure_runtime."
            "async_read_zensdk_reports",
            new=AsyncMock(return_value=ZenSdkReadResult((), ())),
        ),
    ):
        try:
            await runtime._discover_startup_bootstrap()
        except ZendureCloudError as error:
            assert error.reason == "cannot_connect"
        else:
            raise AssertionError("unverified local device must not start")


def test_invalid_token_does_not_use_local_cache() -> None:
    asyncio.run(_invalid_token_does_not_use_local_cache())


async def _invalid_token_does_not_use_local_cache() -> None:
    runtime = NativeZendureRuntime(
        SimpleNamespace(),
        app_token="configured",
        selected_device=DEVICE_ID,
        device_setups={"devices": _records()},
        notify=lambda: None,
    )
    with patch(
        "custom_components.battery_smartflow_ai.native_zendure_runtime."
        "ZendureCloudClient.async_discover",
        new=AsyncMock(side_effect=ZendureCloudError("invalid_or_expired_token")),
    ):
        try:
            await runtime._discover_startup_bootstrap()
        except ZendureCloudError as error:
            assert error.reason == "invalid_or_expired_token"
        else:
            raise AssertionError("invalid token must not be hidden by cached setup")

def _ace_records():
    return {
        "cloud_mqtt:ace-1": {
            "setup_status": "configured",
            "transport": "local_mqtt",
            "serial_number": "ACE-SERIAL",
            "product_id": "ace-product",
            "model": "Ace 1500",
        }
    }


def test_cached_local_mqtt_requires_complete_matching_identity():
    records = _ace_records()
    result = cached_local_bootstrap(records, "cloud_mqtt:ace-1", frozenset())
    assert result is not None
    assert result.devices[0].candidate.candidate_id == "cloud_mqtt:ace-1"
    assert cached_zensdk_bootstrap(records, "cloud_mqtt:ace-1", frozenset()) is None
    for field in ("product_id", "serial_number", "model"):
        incomplete = _ace_records()
        incomplete["cloud_mqtt:ace-1"].pop(field)
        assert cached_local_bootstrap(incomplete, "cloud_mqtt:ace-1", frozenset()) is None
    assert cached_local_bootstrap(records, "cloud_mqtt:ace-1", frozenset({"missing"})) is None
    records["cloud_mqtt:ace-1"]["transport"] = "cloud_mqtt"
    assert cached_local_bootstrap(records, "cloud_mqtt:ace-1", frozenset()) is None


def test_local_mqtt_can_bootstrap_without_cloud_but_requires_broker():
    async def run():
        for broker in (None, "127.0.0.1"):
            runtime = NativeZendureRuntime(
                SimpleNamespace(), app_token="configured",
                selected_device="cloud_mqtt:ace-1",
                device_setups={"devices": _ace_records()},
                local_mqtt_server=broker, notify=lambda: None,
            )
            with (
                patch("custom_components.battery_smartflow_ai.native_zendure_runtime."
                      "ZendureCloudClient.async_discover",
                      new=AsyncMock(side_effect=ZendureCloudError("cannot_connect"))),
                patch("custom_components.battery_smartflow_ai.native_zendure_runtime."
                      "async_read_zensdk_reports", new=AsyncMock(return_value=ZenSdkReadResult((), ()))),
            ):
                if broker is None:
                    try:
                        await runtime._discover_startup_bootstrap()
                    except ZendureCloudError:
                        continue
                    raise AssertionError("missing broker must prevent offline startup")
                result, offline = await runtime._discover_startup_bootstrap()
                assert offline
                assert result.devices[0].candidate.candidate_id == "cloud_mqtt:ace-1"
    asyncio.run(run())


def test_legacy_cloud_bridge_excludes_local_only_ace():
    from custom_components.battery_smartflow_ai.hardware.zendure.legacy import ZendureLegacyCloudBridge

    bootstrap_data = cached_local_bootstrap(_ace_records(), "cloud_mqtt:ace-1", frozenset())
    bridge = ZendureLegacyCloudBridge(
        bootstrap_data, lambda *_: False, excluded_device_ids=frozenset({"ace-1"})
    )
    assert not bridge._routes
