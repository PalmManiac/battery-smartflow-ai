"""Conservative per-device delivery monitoring for productive groups."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

MAX_AGE_SECONDS = 30
FAILURE_SECONDS = 210
PROBE_FAILURE_SECONDS = 90
QUARANTINE_SECONDS = 300
HEALTHY_SECONDS = 30
PROBE_LIMIT_W = 100.0
MIN_TARGET_W = 60.0


@dataclass
class DeliveryState:
    phase: str = "normal"
    direction: str = ""
    mismatch_since: datetime | None = None
    healthy_since: datetime | None = None
    last_sample: datetime | None = None
    quarantined_at: float | None = None
    delivery_cap_w: float | None = None
    cap_review_at: float | None = None


def _number(value: Any, now: datetime) -> float | None:
    if value is None or not value.valid or value.observed_at is None:
        return None
    age = (now - value.observed_at).total_seconds()
    if not 0 <= age <= MAX_AGE_SECONDS or isinstance(value.value, bool):
        return None
    try:
        number = float(value.value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def confirmed_ac_stop(state: Any, *, now: datetime, requested_at: datetime) -> bool:
    """Require fresh, post-request zero limits and physical AC flow in both directions."""
    if state is None:
        return False
    for value in (state.setpoints.input_limit_w, state.setpoints.output_limit_w,
                  state.ac_input_power_w, state.ac_output_power_w):
        number = _number(value, now)
        if number is None or value.observed_at <= requested_at or number > 50:
            return False
    return True


class GroupDeliveryMonitor:
    """Limit persistently unresponsive members without assuming they stopped.

    The caller must perform a confirmed handover before increasing other members.
    A probe is capped and uses the same group handover as any other increase.
    """

    def __init__(self) -> None:
        self._states: dict[tuple[str, str], DeliveryState] = {}

    def evaluate(
        self, group_id: str, members: tuple[str, ...], direction: str,
        previous: Mapping[str, Any], telemetry: Mapping[str, Any], *,
        now: datetime, monotonic_now: float,
    ) -> dict[str, float]:
        """Return per-member caps, with zero for quarantine and 100 W for a probe."""
        caps: dict[str, float] = {}
        for key in tuple(self._states):
            if key[0] == group_id and key[1] not in members:
                del self._states[key]
        for device_id in members:
            key = (group_id, device_id)
            item = self._states.setdefault(key, DeliveryState())
            state = telemetry.get(device_id)
            old = previous.get(device_id, {})
            old = old if isinstance(old, Mapping) else {}
            target = abs(float(old.get("power_w", 0) or 0))
            valid_direction = direction in {"charge", "discharge"}
            if item.direction and item.direction != direction:
                item.mismatch_since = item.healthy_since = item.last_sample = None
                if item.phase == "limited":
                    item.phase = "normal"
                    item.delivery_cap_w = item.cap_review_at = None
            item.direction = direction
            if item.phase == "quarantined":
                if (valid_direction and item.quarantined_at is not None
                        and monotonic_now - item.quarantined_at >= QUARANTINE_SECONDS):
                    item.phase = "probe"
                    item.mismatch_since = item.healthy_since = item.last_sample = None
                else:
                    caps[device_id] = 0.0
                    continue
            if item.phase == "probe":
                caps[device_id] = PROBE_LIMIT_W
            if item.phase == "limited" and item.delivery_cap_w is not None:
                # Retry in small steps after a stable interval. A reduced
                # delivery must not remove a working device from the group.
                if item.cap_review_at is not None and monotonic_now >= item.cap_review_at:
                    item.delivery_cap_w += max(100.0, item.delivery_cap_w * 0.1)
                    item.cap_review_at = monotonic_now + QUARANTINE_SECONDS
                    item.mismatch_since = item.healthy_since = item.last_sample = None
                caps[device_id] = item.delivery_cap_w
            if (not valid_direction or state is None or target < MIN_TARGET_W
                    or old.get("direction") != direction):
                item.mismatch_since = item.healthy_since = item.last_sample = None
                continue
            mode = state.mode
            expected = "charge" if direction == "charge" else "discharge"
            protected = state.protection_active
            soc = _number(state.soc_pct, now)
            bound = _number(state.setpoints.max_soc_pct if direction == "charge"
                            else state.setpoints.min_soc_pct, now)
            if (not protected.valid or protected.observed_at is None
                    or not 0 <= (now - protected.observed_at).total_seconds() <= MAX_AGE_SECONDS
                    or protected.value is not False
                    or soc is None or bound is None
                    or (soc >= bound if direction == "charge" else soc <= bound)
                    or not mode.valid or mode.observed_at is None
                    or not 0 <= (now - mode.observed_at).total_seconds() <= MAX_AGE_SECONDS
                    or str(mode.value) != expected):
                item.mismatch_since = item.healthy_since = item.last_sample = None
                continue
            limit = _number(state.setpoints.input_limit_w if direction == "charge"
                            else state.setpoints.output_limit_w, now)
            flow_value = (state.ac_input_power_w if direction == "charge"
                          else state.ac_output_power_w)
            flow = _number(flow_value, now)
            opposite = _number(state.ac_output_power_w if direction == "charge"
                               else state.ac_input_power_w, now)
            if limit is None or abs(limit - target) > 1 or flow is None or opposite is None or opposite > 30:
                item.mismatch_since = item.healthy_since = item.last_sample = None
                continue
            stamp = flow_value.observed_at
            if item.last_sample is not None:
                gap = (stamp - item.last_sample).total_seconds()
                if gap < 0 or gap > MAX_AGE_SECONDS:
                    item.mismatch_since = item.healthy_since = None
                elif gap == 0:
                    continue
            item.last_sample = stamp
            if flow >= target - max(30.0, target * 0.1):
                item.mismatch_since = None
                if item.healthy_since is None:
                    item.healthy_since = stamp
                if (item.phase == "probe" and
                        (stamp - item.healthy_since).total_seconds() >= HEALTHY_SECONDS):
                    item.phase = "normal"
                    item.quarantined_at = None
                    caps.pop(device_id, None)
            else:
                item.healthy_since = None
                if item.mismatch_since is None:
                    item.mismatch_since = stamp
                duration = (stamp - item.mismatch_since).total_seconds()
                threshold = PROBE_FAILURE_SECONDS if item.phase == "probe" else FAILURE_SECONDS
                if duration >= threshold:
                    if item.phase != "probe" and flow >= max(100.0, target * 0.25):
                        # Sustained partial delivery is useful. Leave headroom
                        # for normal measurement variation and device ramping.
                        item.phase = "limited"
                        item.delivery_cap_w = min(target, flow + max(30.0, flow * 0.1))
                        item.cap_review_at = monotonic_now + QUARANTINE_SECONDS
                        caps[device_id] = item.delivery_cap_w
                    else:
                        item.phase = "quarantined"
                        item.quarantined_at = monotonic_now
                        item.delivery_cap_w = item.cap_review_at = None
                        caps[device_id] = 0.0
                    item.mismatch_since = item.healthy_since = None
        return caps
