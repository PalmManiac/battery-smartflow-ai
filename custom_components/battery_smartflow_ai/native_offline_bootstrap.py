"""Rebuild configured local inventories when Cloud is unavailable."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .core.models import DiscoveryCandidate, NativeDeviceIdentity, ZendureTransport
from .hardware.zendure.cloud import (
    CloudMqttCredentials,
    ZendureCloudBootstrap,
    ZendureCloudDevice,
)
from .hardware.zendure.device_matrix import (
    preferred_local_transport,
    resolve_zendure_device,
)


def cached_zensdk_bootstrap(
    records: Mapping[str, Any],
    selected_device: str | None,
    required_members: frozenset[str],
) -> ZendureCloudBootstrap | None:
    """Use only configured ZenSDK records with full, matching identities."""
    return _cached_bootstrap(records, selected_device, required_members, allow_mqtt=False)


def cached_local_bootstrap(
    records: Mapping[str, Any],
    selected_device: str | None,
    required_members: frozenset[str],
) -> ZendureCloudBootstrap | None:
    """Restore explicitly configured local devices, pending live verification."""
    return _cached_bootstrap(records, selected_device, required_members, allow_mqtt=True)


def _cached_bootstrap(
    records: Mapping[str, Any],
    selected_device: str | None,
    required_members: frozenset[str],
    *,
    allow_mqtt: bool,
) -> ZendureCloudBootstrap | None:

    if not selected_device or not records:
        return None
    devices = []
    for candidate_id, record in records.items():
        if not isinstance(candidate_id, str) or not isinstance(record, Mapping):
            return None
        if record.get("setup_status") != "configured":
            continue
        transport = record.get("transport")
        allowed = {ZendureTransport.ZENSDK.value}
        if allow_mqtt:
            allowed.add(ZendureTransport.LOCAL_MQTT.value)
        if transport not in allowed:
            return None
        prefix = f"{ZendureTransport.CLOUD_MQTT.value}:"
        serial = record.get("serial_number")
        model = record.get("model")
        if (
            not candidate_id.startswith(prefix)
            or not candidate_id[len(prefix):]
            or not isinstance(serial, str)
            or not serial.strip()
            or not isinstance(model, str)
            or not model.strip()
        ):
            return None
        identity = NativeDeviceIdentity(
            transport=ZendureTransport.CLOUD_MQTT,
            device_id=candidate_id[len(prefix):],
            serial_number=serial,
            product_id=record.get("product_id") or None,
            product_model=model,
        )
        expected = ZendureTransport(transport)
        if (
            resolve_zendure_device(identity) is None
            or preferred_local_transport(identity) is not expected
            or (expected is ZendureTransport.LOCAL_MQTT and not identity.product_id)
        ):
            return None
        candidate = DiscoveryCandidate(
            identity=identity,
            display_name=str(record.get("display_name") or model),
            supported=True,
            pack_count=record.get("pack_count"),
        )
        devices.append(ZendureCloudDevice(candidate, None, candidate.pack_count))
    ids = {device.candidate.candidate_id for device in devices}
    if selected_device not in ids or not required_members.issubset(ids):
        return None
    return ZendureCloudBootstrap(
        devices=tuple(devices),
        mqtt=CloudMqttCredentials("", "", "", ""),
    )
