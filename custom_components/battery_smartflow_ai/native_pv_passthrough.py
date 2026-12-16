"""Allocate direct native PV output without borrowing another battery's PV."""

from __future__ import annotations

from collections.abc import Mapping
from math import floor, isfinite


def allocate_native_pv_output(
    target_w: float, sources: Mapping[str, tuple[float, float]]
) -> dict[str, float] | None:
    """Split an output request within each device's own PV and output limit.

    An unknown reading pauses the allocation. Whole watts are rounded down so
    the requested total never exceeds the available PV or the group target.
    """
    try:
        target = float(target_w)
        limits = {
            device: min(float(pv), float(limit))
            for device, (pv, limit) in sources.items()
        }
        if not isfinite(target) or any(
            not isfinite(float(pv)) or not isfinite(float(limit))
            or float(pv) < 0 or float(limit) < 0
            for pv, limit in sources.values()
        ):
            return None
    except (TypeError, ValueError, OverflowError):
        return None
    total = sum(limits.values())
    if not isfinite(total):
        return None
    if target <= 0 or total <= 0:
        return dict.fromkeys(limits, 0.0)
    target = min(target, total)
    return {
        device: float(floor(target * limit / total))
        for device, limit in limits.items()
    }


def allocate_native_pv_group(
    target_w: float,
    sources: Mapping[str, tuple[float, float]],
    snapshots: Mapping[str, Mapping],
    circuits: Mapping[str, list[str]],
    topology: Mapping,
) -> dict[str, float] | None:
    """Apply circuit limits and each member's SoC protection to direct PV."""
    from .shadow_allocator import ShadowDevice, allocate_staged_efficiency

    allocation = allocate_native_pv_output(target_w, sources)
    if allocation is None:
        return None
    devices = []
    try:
        for device_id, power in allocation.items():
            snapshot = snapshots[device_id]
            soc = snapshot.get("soc_pct")
            reserve = float(snapshot["reserve_soc_pct"])
            if soc is not None:
                soc = float(soc)
                if not isfinite(soc):
                    soc = None
            devices.append(
                ShadowDevice(
                    device_id=device_id,
                    name=str(snapshot["name"]),
                    available=True,
                    configured=True,
                    supported=True,
                    hems_blocked=False,
                    protected=False,
                    soc_pct=soc,
                    # Approved direct-PV profiles can run at the battery
                    # reserve without requesting battery discharge.
                    reserve_soc_pct=(
                        -1.0 if snapshot.get("native_pv_at_soc_floor") else reserve
                    ),
                    maximum_soc_pct=float(snapshot["maximum_soc_pct"]),
                    capacity_kwh=snapshot.get("capacity_kwh"),
                    max_charge_w=0.0,
                    max_discharge_w=power,
                    circuit_ids=tuple(circuits[device_id]),
                )
            )
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    limited = allocate_staged_efficiency(-sum(allocation.values()), devices, topology)
    result = dict.fromkeys(allocation, 0.0)
    for item in limited.devices:
        device_id = item["device_id"]
        if device_id in allocation:
            result[device_id] = float(
                floor(min(allocation[device_id], float(item["proposed_power_w"])))
            )
    return result
