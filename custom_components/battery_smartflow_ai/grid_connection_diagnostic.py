"""Read-only diagnosis of missing AC flow while the grid is disconnected."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

CONFIRM_SECONDS = 30
MAX_AGE_SECONDS = 30
WARNING_LIFETIME_SECONDS = 300
MIN_REQUEST_W = 60
NO_FLOW_W = 30


def _number(value: Any, now: datetime) -> float | None:
    if value is None or not value.valid or value.observed_at is None:
        return None
    if not 0 <= (now - value.observed_at).total_seconds() <= MAX_AGE_SECONDS:
        return None
    if value.value is None or isinstance(value.value, bool):
        return None
    try:
        number = float(value.value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


@dataclass
class GridConnectionDiagnostic:
    """Observe commands and fresh AC telemetry without affecting control."""

    direction: str = ""
    since: datetime | None = None
    last_sample: datetime | None = None
    last_request: datetime | None = None
    active: bool = False

    def reset(self) -> None:
        self.direction = ""
        self.since = self.last_sample = self.last_request = None
        self.active = False

    def is_active(self, state: Any, *, now: datetime) -> bool:
        """Only show a confirmed warning while its evidence remains current."""
        if not self.active or self.last_request is None:
            return False
        age = (now - self.last_request).total_seconds()
        if not 0 <= age <= WARNING_LIFETIME_SECONDS:
            return False
        if _number(getattr(state, "diagnostics", {}).get("gridState"), now) != 0:
            return False
        flow = getattr(
            state,
            "ac_input_power_w" if self.direction == "input" else "ac_output_power_w",
            None,
        )
        return _number(flow, now) is not None and _number(flow, now) <= NO_FLOW_W

    def observe(self, state: Any, command: Any, *, now: datetime) -> None:
        """Confirm the mismatch using distinct, fresh directional AC samples."""
        if _number(getattr(state, "diagnostics", {}).get("gridState"), now) != 0:
            self.reset()
            return
        direction = command.ac_mode
        target = (
            command.input_limit_w if direction == "input"
            else command.output_limit_w if direction == "output" else 0
        )
        if (
            command.skipped or isinstance(target, bool)
            or not isinstance(target, (int, float))
            or not math.isfinite(target) or target < MIN_REQUEST_W
        ):
            # Keep a confirmed warning briefly when allocation stops requesting power.
            if not self.is_active(state, now=now):
                self.reset()
            return
        flow_value = getattr(
            state, "ac_input_power_w" if direction == "input" else "ac_output_power_w", None
        )
        flow = _number(flow_value, now)
        if flow is None or flow > NO_FLOW_W:
            self.reset()
            return
        stamp = flow_value.observed_at
        if (
            direction != self.direction or self.last_sample is None
            or not 0 <= (stamp - self.last_sample).total_seconds() <= MAX_AGE_SECONDS
        ):
            self.reset()
            self.direction = direction
            self.since = stamp
        self.last_request = now
        self.last_sample = stamp
        self.active = (stamp - self.since).total_seconds() >= CONFIRM_SECONDS
