"""Stable Home Assistant registry identities for native Zendure hardware."""

from __future__ import annotations

from .const import DOMAIN


def native_hardware_unique_id(
    entry_id: str,
    kind: str,
    public_id: str,
    entity_key: str,
) -> str:
    """Return the established native entity identity without raw device IDs."""

    if kind not in {"main", "pack"}:
        raise ValueError("unsupported native hardware kind")
    if not all((entry_id, public_id, entity_key)):
        raise ValueError("native registry identity parts must not be empty")
    return f"{DOMAIN}_{entry_id}_native_{kind}_{public_id}_{entity_key}"


def native_main_device_identifier(public_id: str) -> tuple[str, str]:
    if not public_id:
        raise ValueError("public_id must not be empty")
    return DOMAIN, f"native_zendure_{public_id}"


def native_pack_device_identifier(public_id: str) -> tuple[str, str]:
    if not public_id:
        raise ValueError("public_id must not be empty")
    return DOMAIN, f"native_zendure_pack_{public_id}"


def is_managed_group_power_sensor(
    unique_id: str, entry_id: str, group_id: str, members: tuple[str, ...]
) -> bool:
    """Identify a BSFAI power sensor belonging to the actively controlled group."""
    power_keys = (
        "charge_power_w", "discharge_power_w", "ac_input_power_w",
        "ac_output_power_w", "power_w",
    )
    return any(
        unique_id == f"{DOMAIN}_{entry_id}_group_{group_id}_{key}"
        or any(
            unique_id == native_hardware_unique_id(entry_id, "main", member, key)
            for member in members
        )
        for key in power_keys
    )
