"""Presentation-only direction fallback for sparse legacy pack reports.

Never use this estimate for control, safety, energy accounting or regulation.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from math import isfinite

from .core.models.states import MeasuredValue
from .hardware.zendure.pack_inventory import LEGACY_GROUPED_PACK_MODELS

_MAX_AGE_SECONDS = 30
_TRANSITION_MAX_SKEW_SECONDS = 10
_TRANSITION_MIN_OLD_SECONDS = 2


@dataclass(frozen=True, slots=True)
class PackDisplayDirection:
    """A display estimate, separate from normalized measurements."""

    charge_w: float
    discharge_w: float
    observed_at: datetime
    source: str = "system_direction"
    confidence: str = "inferred"


def _fresh_number(value: MeasuredValue | None, now: datetime) -> float | None:
    if value is None or not value.valid or value.observed_at is None:
        return None
    try:
        age = (now - value.observed_at).total_seconds()
    except TypeError:
        return None
    number = value.value
    if (
        not 0 <= age <= _MAX_AGE_SECONDS
        or isinstance(number, bool)
        or not isinstance(number, (int, float))
        or not isfinite(number)
    ):
        return None
    return float(number)


def _superseded_pack_evidence(
    evidence: MeasuredValue | None,
    magnitude: MeasuredValue,
    system: Mapping[str, MeasuredValue],
) -> bool:
    """Only disregard an older pack indication with newer, nearby system evidence."""
    if evidence is None or evidence.observed_at is None or magnitude.observed_at is None:
        return False
    try:
        age_before_power = (magnitude.observed_at - evidence.observed_at).total_seconds()
        system_times = [system[key].observed_at for key in ("charge_power_w", "discharge_power_w")]
        return (
            age_before_power >= _TRANSITION_MIN_OLD_SECONDS
            and all(t is not None and t > evidence.observed_at
                    and abs((t - magnitude.observed_at).total_seconds())
                    <= _TRANSITION_MAX_SKEW_SECONDS for t in system_times)
        )
    except (TypeError, KeyError):
        return False


def evaluate_pack_display_direction(
    *,
    model: str | None,
    online: bool,
    system: Mapping[str, MeasuredValue],
    pack: Mapping[str, MeasuredValue],
    now: datetime,
) -> tuple[PackDisplayDirection | None, str]:
    """Explain a display-only estimate or its rejection without changing telemetry."""
    model_key = "".join(c for c in (model or "").casefold() if c.isalnum())
    if not online:
        return None, "system_offline"
    if model_key not in LEGACY_GROUPED_PACK_MODELS:
        return None, "model_not_supported"
    magnitude = _fresh_number(pack.get("reported_power_w"), now)
    if magnitude is None or magnitude <= 0:
        return None, "pack_power_missing_stale_or_zero"
    charge = _fresh_number(system.get("charge_power_w"), now)
    discharge = _fresh_number(system.get("discharge_power_w"), now)
    if charge is None or discharge is None:
        return None, "system_power_missing_or_stale"
    if charge < 0 or discharge < 0 or (charge > 0) == (discharge > 0):
        return None, "system_direction_ambiguous"
    active = charge if charge > 0 else discharge
    if magnitude > active + max(5.0, active * 0.2):
        return None, "pack_power_exceeds_system"

    # A future-dated pack indication cannot be ordered reliably against power.
    for key in ("charge_power_w", "discharge_power_w", "state_code", "current_a"):
        value = pack.get(key)
        if value is not None and value.valid and value.observed_at is not None:
            try:
                if value.observed_at > now:
                    return None, "pack_evidence_in_future"
            except TypeError:
                return None, "pack_evidence_timestamp_invalid"

    # Direct pack measurements remain authoritative. A previous directional
    # value can be superseded only by a newer magnitude and nearby system data.
    power = pack["reported_power_w"]
    for key in ("charge_power_w", "discharge_power_w"):
        value = pack.get(key)
        if _fresh_number(value, now) is not None and not _superseded_pack_evidence(
            value, power, system
        ):
            return None, "direct_pack_measurement"
    state = _fresh_number(pack.get("state_code"), now)
    current = _fresh_number(pack.get("current_a"), now)
    if (
        state is not None and state != (1 if charge > 0 else 2)
        and not _superseded_pack_evidence(pack.get("state_code"), power, system)
    ):
        return None, "conflicting_pack_state"
    if (
        current is not None and (current < 0 if charge > 0 else current > 0)
        and not _superseded_pack_evidence(pack.get("current_a"), power, system)
    ):
        return None, "conflicting_pack_current"
    if power.observed_at is None:
        return None, "pack_power_missing_timestamp"
    return PackDisplayDirection(
        magnitude if charge > 0 else 0.0,
        magnitude if discharge > 0 else 0.0,
        power.observed_at,
    ), "inferred"


def infer_pack_display_direction(
    *,
    model: str | None,
    online: bool,
    system: Mapping[str, MeasuredValue],
    pack: Mapping[str, MeasuredValue],
    now: datetime,
) -> PackDisplayDirection | None:
    """Return a display estimate for a fresh magnitude and clear system flow."""
    return evaluate_pack_display_direction(
        model=model, online=online, system=system, pack=pack, now=now
    )[0]


def pack_display_diagnostics(state, now: datetime, *, model: str | None, online: bool) -> dict:
    """Return display decisions alongside, never inside, normalized measurements."""
    system = {
        "charge_power_w": state.charge_power_w,
        "discharge_power_w": state.discharge_power_w,
    }
    result = {}
    for pack in state.packs:
        values = {key: getattr(pack, key) for key in (
            "reported_power_w", "charge_power_w", "discharge_power_w",
            "state_code", "current_a",
        )}
        estimate, reason = evaluate_pack_display_direction(
            model=model,
            online=online,
            system=system, pack=values, now=now,
        )
        result[pack.pack_id] = {
            "reason": reason,
            "direction_source": estimate.source if estimate else None,
            "confidence": estimate.confidence if estimate else None,
            "charge_w": estimate.charge_w if estimate else None,
            "discharge_w": estimate.discharge_w if estimate else None,
            "power_observed_at": pack.reported_power_w.observed_at,
            "state_observed_at": pack.state_code.observed_at,
        }
    return result
