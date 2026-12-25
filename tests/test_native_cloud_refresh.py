"""Sparse unchanged Cloud powers are refreshed by reads, never re-stamped."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from support import bootstrap
bootstrap()

from test_zendure_cloud_mqtt import bootstrap as cloud_bootstrap, FakeSession
from test_zendure_normalizer import make_bootstrap, report
from test_zendure_zensdk import NativeZendureRuntime
from custom_components.battery_smartflow_ai.core.models import MeasuredValue, ValueValidity, ZendureTransport
from custom_components.battery_smartflow_ai.hardware.zendure.cloud_mqtt import (
    CloudMqttError, ConnectionState, PahoReadOnlyMqttSession, ZendureCloudMqttTransport,
)
from custom_components.battery_smartflow_ai.hardware.zendure.normalizer import ZendureCloudNormalizer
from custom_components.battery_smartflow_ai.native_cloud_refresh import cloud_telemetry_refresh_needed

NOW = datetime(2026, 12, 25, 12, tzinfo=timezone.utc)
FLOW_KEYS = ("charge_power_w", "discharge_power_w", "pv_power_w", "ac_output_power_w")


def state(age=0, transport=ZendureTransport.CLOUD_MQTT):
    return SimpleNamespace(
        observed_transport=transport, online=MeasuredValue.available(True),
        **{key: MeasuredValue.available(0.0, observed_at=NOW-timedelta(seconds=age))
           for key in FLOW_KEYS},
    )


@pytest.mark.parametrize("age,expected", [(0, False), (59, False), (60, True), (181, True), (-1, True)])
def test_refresh_is_requested_before_unchanged_values_expire(age, expected):
    sample = state(age)
    before = sample.charge_power_w
    assert cloud_telemetry_refresh_needed(sample, now=NOW) is expected
    assert sample.charge_power_w is before


def test_offline_and_local_devices_are_not_cloud_polled():
    for transport in (ZendureTransport.LOCAL_MQTT, ZendureTransport.ZENSDK):
        assert not cloud_telemetry_refresh_needed(state(181, transport), now=NOW)
    sample = state(181)
    sample.online = MeasuredValue.available(False)
    assert not cloud_telemetry_refresh_needed(sample, now=NOW)


def test_missing_invalid_or_future_flow_requests_a_read_without_becoming_zero():
    for value in (MeasuredValue.absent(ValueValidity.NEVER_RECEIVED),
                  MeasuredValue(None, ValueValidity.INVALID),
                  MeasuredValue.available(float("nan"), observed_at=NOW)):
        sample = state()
        sample.charge_power_w = value
        assert cloud_telemetry_refresh_needed(sample, now=NOW)
        assert sample.charge_power_w is value
    sample.charge_power_w = MeasuredValue.available(0.0, observed_at=NOW.replace(tzinfo=None))
    assert cloud_telemetry_refresh_needed(sample, now=NOW)


def test_sparse_report_does_not_confirm_idle_power_but_genuine_full_reply_does():
    async def run():
        normalizer = ZendureCloudNormalizer(await make_bootstrap("Hyper 2000"))
        full = {"properties": {"outputPackPower": 0, "packInputPower": 0,
                               "solarInputPower": 40, "outputHomePower": 40}}
        normalizer.apply(report(NOW, full))
        later = NOW + timedelta(seconds=181)
        sparse = normalizer.apply(report(later, {"properties": {"solarInputPower": 41}})).state
        assert sparse.charge_power_w.validity is ValueValidity.STALE
        assert sparse.discharge_power_w.validity is ValueValidity.STALE
        assert cloud_telemetry_refresh_needed(sparse, now=later)
        # A request or its echo must not make old zeros fresh.
        normalizer.apply(report(later, {"properties": ["getAll"]}, topic="iot/product/device/properties/read"))
        unchanged = normalizer.snapshot(sparse.system_id, now=later).state
        assert unchanged.charge_power_w.observed_at == NOW
        response_at = later + timedelta(seconds=1)
        confirmed = normalizer.apply(report(response_at, full)).state
        assert confirmed.charge_power_w.valid and confirmed.discharge_power_w.valid
        assert confirmed.charge_power_w.observed_at == response_at
        assert not cloud_telemetry_refresh_needed(confirmed, now=response_at)
    asyncio.run(run())


async def transport_fixture():
    data = await cloud_bootstrap([
        {"deviceKey": "main-1", "productKey": "product-a", "productModel": "Hyper 2000", "online": True},
        {"deviceKey": "main-2", "productKey": "product-b", "productModel": "Hyper 2000", "online": True},
    ])
    sessions = []
    clock = [0.0]
    def factory(credentials):
        session = FakeSession(credentials)
        sessions.append(session)
        return session
    transport = ZendureCloudMqttTransport(data, session_factory=factory,
                                         clock=lambda: NOW, monotonic=lambda: clock[0])
    await transport.async_start()
    return transport, sessions, clock, tuple(item.candidate.candidate_id for item in data.devices)


def test_state_refresh_coalesces_per_device_and_never_uses_command_path():
    async def run():
        transport, sessions, clock, (first, second) = await transport_fixture()
        try:
            assert not await transport.async_request_state(first)  # connect already read it
            clock[0] = 60.0
            results = await asyncio.gather(transport.async_request_state(first),
                                           transport.async_request_state(first),
                                           transport.async_request_state(second))
            assert results.count(True) == 2
            assert len(sessions) == 1 and len(sessions[0].state_requests) == 4
            assert not sessions[0].property_writes
            assert not transport.command_diagnostics["commands"]
            assert transport.state_refresh_diagnostics["requests"] == 4
            assert not await transport.async_request_state("unknown")
            assert transport.connection_diagnostics["reconnect_count"] == 0
        finally:
            await transport.async_stop()
        clock[0] = 120
        assert not await transport.async_request_state(first)
    asyncio.run(run())


def test_failed_read_is_rate_limited_and_does_not_disconnect_or_write():
    async def run():
        transport, sessions, clock, (first, _) = await transport_fixture()
        try:
            clock[0] = 60
            sessions[0].request_all = Mock(side_effect=CloudMqttError("state_request_failed"))
            assert not await transport.async_request_state(first)
            assert not await transport.async_request_state(first)
            assert sessions[0].request_all.call_count == 1
            assert transport.state is ConnectionState.CONNECTED
            assert transport.state_refresh_diagnostics["failures"] == 1
            assert not sessions[0].property_writes
        finally:
            await transport.async_stop()
    asyncio.run(run())


def test_get_all_is_qos_one_nonretained_and_read_topic_only():
    session = object.__new__(PahoReadOnlyMqttSession)
    session._client = SimpleNamespace(publish=Mock(return_value=SimpleNamespace(rc=0)))
    session.request_all("product", "device", 12, 100)
    args, kwargs = session._client.publish.call_args
    assert args[0] == "iot/product/device/properties/read"
    assert '"properties":["getAll"]' in args[1]
    assert kwargs == {"qos": 1, "retain": False}


def test_runtime_refresh_works_with_control_disabled_and_respects_transport_choice():
    async def run():
        calls = []
        class Transport:
            state = ConnectionState.CONNECTED
            async def async_request_state(self, device_id): calls.append(device_id)
        stale = state(181)
        # Use a relative timestamp because the runtime has a real UTC clock.
        for key in FLOW_KEYS:
            setattr(stale, key, MeasuredValue.available(0.0, observed_at=datetime.now(timezone.utc)-timedelta(seconds=181)))
        runtime = SimpleNamespace(_transport=Transport(), _states={"cloud": stale, "local": stale},
                                  _control_enabled=False,
                                  _device_configured_transport=lambda key: ZendureTransport.CLOUD_MQTT if key=="cloud" else ZendureTransport.LOCAL_MQTT)
        await NativeZendureRuntime._async_refresh_cloud_telemetry(runtime)
        assert calls == ["cloud"] and runtime._control_enabled is False
    asyncio.run(run())
