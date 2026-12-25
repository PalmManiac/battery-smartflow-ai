"""External cooling control using Zendure system temperatures."""

from __future__ import annotations

import hashlib
import math
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from .const import CONF_EXTERNAL_COOLING_FAN_ENTITY

TEMPERATURE_MAX_AGE_SECONDS = 300.0
MINIMUM_ON_SECONDS = 300.0


def public_system_id(system_id: str) -> str:
    """Return the privacy-safe system identifier used by native entities."""

    digest = hashlib.sha256(f"bsfai:DEVICE:{system_id}".encode()).hexdigest()[:12]
    return f"ZD_DEVICE_{digest}"


def validate_external_cooling_settings(
    *,
    mode: str,
    upper_temp_c: float | None,
    lower_temp_c: float | None,
    manual_on: bool,
) -> dict[str, Any]:
    """Validate settings entered in the dashboard before persisting them."""

    if mode not in {"automatic", "manual"}:
        raise ValueError("invalid_external_cooling_mode")
    if not isinstance(manual_on, bool):
        raise ValueError("invalid_external_cooling_state")

    upper = _optional_temperature(upper_temp_c)
    lower = _optional_temperature(lower_temp_c)
    if mode == "automatic":
        if upper is None or lower is None or upper <= lower:
            raise ValueError("invalid_external_cooling_limits")
    elif (upper is None) != (lower is None) or (
        upper is not None and lower is not None and upper <= lower
    ):
        raise ValueError("invalid_external_cooling_limits")

    return {
        "mode": mode,
        "upper_temp_c": upper,
        "lower_temp_c": lower,
        "manual_on": manual_on,
    }


def _optional_temperature(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as err:
        raise ValueError("invalid_external_cooling_limits") from err
    if not math.isfinite(number) or not -40 <= number <= 120:
        raise ValueError("invalid_external_cooling_limits")
    return number


class ExternalCoolingController:
    """Apply per-system temperature rules and combine shared fan demands."""

    def __init__(self, hass) -> None:
        self.hass = hass
        self._device_demand: dict[str, bool] = {}
        self._fan_on_since: dict[str, float] = {}
        self._owned_on: set[str] = set()
        self._status: dict[str, Any] = {
            "state": "not_configured",
            "systems": {},
        }

    @property
    def status(self) -> dict[str, Any]:
        return self._status

    async def async_update(
        self,
        config: Mapping[str, Any] | None,
        device_states: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Evaluate every configured system and control mapped fans once."""

        records = config if isinstance(config, Mapping) else {}
        now = datetime.now(timezone.utc)
        monotonic_now = time.monotonic()
        per_system: dict[str, dict[str, Any]] = {}
        demands: dict[str, list[tuple[str, bool, bool]]] = {}
        active_system_ids: set[str] = set()

        for system_id, record in records.items():
            if not isinstance(system_id, str) or not isinstance(record, Mapping):
                continue
            fan_entity_id = record.get(CONF_EXTERNAL_COOLING_FAN_ENTITY)
            if not isinstance(fan_entity_id, str) or "." not in fan_entity_id:
                continue
            domain = fan_entity_id.split(".", 1)[0]
            if domain not in {"fan", "switch"}:
                continue

            active_system_ids.add(system_id)
            public_id = public_system_id(system_id)
            mode = record.get("mode", "manual")
            if mode not in {"automatic", "manual"}:
                mode = "manual"
            try:
                upper = _optional_temperature(record.get("upper_temp_c"))
                lower = _optional_temperature(record.get("lower_temp_c"))
            except ValueError:
                upper = None
                lower = None
            measurement = device_states.get(system_id)
            if isinstance(measurement, tuple) and len(measurement) == 2:
                measurement = measurement[1]
            temperature = getattr(measurement, "temperature_c", None)
            temperature_c, temperature_fresh = _fresh_temperature(temperature, now)

            warning = None
            if mode == "manual":
                request_on = record.get("manual_on") is True
                status = "manual_on" if request_on else "manual_off"
            elif upper is None or lower is None or upper <= lower:
                request_on = True
                status = "limits_missing"
                warning = "limits_missing"
            elif not temperature_fresh:
                request_on = True
                status = "temperature_unavailable"
                warning = "temperature_unavailable"
            else:
                previous = self._device_demand.get(system_id)
                if previous is None:
                    previous = False
                if temperature_c >= upper:
                    request_on = True
                elif temperature_c <= lower:
                    request_on = False
                else:
                    request_on = previous
                status = "automatic_on" if request_on else "automatic_off"

            self._device_demand[system_id] = request_on
            entity_state = self.hass.states.get(fan_entity_id)
            actual_state = entity_state.state if entity_state is not None else "unavailable"
            if actual_state in {"unknown", "unavailable"}:
                warning = "switch_failed"
                status = "switch_failed"
            demands.setdefault(fan_entity_id, []).append(
                (system_id, request_on, mode == "manual")
            )
            per_system[public_id] = {
                "status": status,
                "mode": mode,
                "temperature_c": temperature_c,
                "temperature_fresh": temperature_fresh,
                "upper_temp_c": upper,
                "lower_temp_c": lower,
                "fan_entity_id": fan_entity_id,
                "fan_state": actual_state,
                "requested_on": request_on,
                "warning": warning,
            }

        # A fan shared by multiple systems stays on while any one of them asks
        # for cooling. Manual off cannot cancel another system's request.
        entity_targets = {
            entity_id: any(request for _, request, _ in entries)
            for entity_id, entries in demands.items()
        }
        for entity_id in self._owned_on.difference(entity_targets):
            entity_targets[entity_id] = False

        for entity_id, desired_on in entity_targets.items():
            entries = demands.get(entity_id, [])
            minimum_hold = not any(manual for _system_id, _requested_on, manual in entries)
            entity_state = self.hass.states.get(entity_id)
            is_on = entity_state is not None and entity_state.state == "on"
            if is_on:
                self._fan_on_since.setdefault(entity_id, monotonic_now)
            elif not desired_on:
                self._fan_on_since.pop(entity_id, None)
            effective_on = desired_on
            if (
                not desired_on
                and is_on
                and minimum_hold
                and monotonic_now - self._fan_on_since.get(entity_id, monotonic_now)
                < MINIMUM_ON_SECONDS
            ):
                effective_on = True

            for system_id, _requested, _manual in entries:
                info = per_system.get(public_system_id(system_id))
                if info is not None:
                    info["shared_fan_requested_on"] = effective_on

            if is_on == effective_on:
                continue
            domain = entity_id.split(".", 1)[0]
            try:
                await self.hass.services.async_call(
                    domain,
                    "turn_on" if effective_on else "turn_off",
                    {"entity_id": entity_id},
                    blocking=True,
                )
            except Exception:  # noqa: BLE001 - HA service failures are reflected in status.
                for system_id, _requested, _manual in entries:
                    info = per_system.get(public_system_id(system_id))
                    if info is not None:
                        info["status"] = "switch_failed"
                        info["warning"] = "switch_failed"
                continue
            if effective_on:
                self._owned_on.add(entity_id)
                self._fan_on_since.setdefault(entity_id, monotonic_now)
            else:
                self._owned_on.discard(entity_id)
                self._fan_on_since.pop(entity_id, None)

        for public_id, info in per_system.items():
            entity_state = self.hass.states.get(info["fan_entity_id"])
            info["fan_state"] = entity_state.state if entity_state is not None else "unavailable"
            info["shared_fan_requested_on"] = info.get(
                "shared_fan_requested_on", info["requested_on"]
            )

        warning = any(info.get("warning") for info in per_system.values())
        any_on = any(info.get("fan_state") == "on" for info in per_system.values())
        self._status = {
            "state": (
                "not_configured"
                if not per_system
                else "warning"
                if warning
                else "cooling"
                if any_on
                else "idle"
            ),
            "systems": per_system,
        }
        self._device_demand = {
            system_id: demand
            for system_id, demand in self._device_demand.items()
            if system_id in active_system_ids
        }
        return self._status


def _fresh_temperature(measured: Any, now: datetime) -> tuple[float | None, bool]:
    """Return only finite, recent system temperatures."""

    if measured is None or not getattr(measured, "valid", False):
        return None, False
    try:
        value = float(measured.value)
    except (TypeError, ValueError):
        return None, False
    stamp = getattr(measured, "observed_at", None)
    if not math.isfinite(value) or not -40 <= value <= 120 or stamp is None:
        return None, False
    if stamp.tzinfo is None:
        return None, False
    age = (now - stamp.astimezone(timezone.utc)).total_seconds()
    return (value, True) if 0 <= age <= TEMPERATURE_MAX_AGE_SECONDS else (None, False)
