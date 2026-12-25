"""Persistent EnergyScope configuration and source validation for V6."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from .hardware.kostal_ksem import validate_ksem_host, validate_ksem_unit
from .phase_export_limit import normalize_phase_export_limits

ENERGY_SCOPES_SCHEMA_VERSION = 1

GRID_MODE_NONE = "none"
GRID_MODE_SIGNED = "signed"
GRID_MODE_SPLIT = "split"
GRID_MODES = {GRID_MODE_NONE, GRID_MODE_SIGNED, GRID_MODE_SPLIT}

PV_SOURCE_AGGREGATE = "aggregate"
PV_SOURCE_COMPONENTS = "components"
PV_SOURCE_MODES = {PV_SOURCE_AGGREGATE, PV_SOURCE_COMPONENTS}


def empty_energy_scope_config() -> dict[str, Any]:
    """Return an empty, versioned EnergyScope configuration."""

    return {"version": ENERGY_SCOPES_SCHEMA_VERSION, "scopes": {}}


def _string_list(value: Any, *, label: str) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise TypeError(f"{label} must be a list of identifiers")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            continue
        normalized = item.strip()
        if normalized not in result:
            result.append(normalized)
    return result


def normalize_energy_scope_config(value: Any = None) -> dict[str, Any]:
    """Validate and normalize saved scopes without pruning offline IDs.

    PV source records explicitly identify whether their selected sensors are
    one aggregate or separate components. Exact duplicate entities and
    duplicate forecast mappings are rejected to avoid accidental double
    accounting.
    """

    if isinstance(value, Mapping):
        stored_version = value.get("version")
        if (
            stored_version is not None
            and stored_version != ENERGY_SCOPES_SCHEMA_VERSION
        ):
            raise ValueError(
                f"Unsupported EnergyScope schema version: {stored_version}"
            )
    raw_scopes = value.get("scopes") if isinstance(value, Mapping) else None
    if not isinstance(raw_scopes, Mapping):
        return empty_energy_scope_config()

    scopes: dict[str, dict[str, Any]] = {}
    claimed_groups: set[str] = set()
    for raw_scope_id, raw_scope in raw_scopes.items():
        if not isinstance(raw_scope_id, str) or not raw_scope_id.strip():
            continue
        if not isinstance(raw_scope, Mapping):
            continue
        scope_id = raw_scope_id.strip()
        name = str(raw_scope.get("name") or "").strip()
        if not name:
            raise ValueError("EnergyScope name is required")

        group_ids = _string_list(raw_scope.get("group_ids", ()), label="group_ids")
        duplicates = claimed_groups.intersection(group_ids)
        if duplicates:
            raise ValueError("A battery group may use only one EnergyScope")
        claimed_groups.update(group_ids)

        grid_mode = str(raw_scope.get("grid_mode", GRID_MODE_NONE)).strip().lower()
        if grid_mode not in GRID_MODES:
            raise ValueError(f"Unsupported EnergyScope grid mode: {grid_mode}")
        grid_power_entities = _string_list(
            raw_scope.get("grid_power_entities", ()), label="grid_power_entities"
        )
        grid_phase_power_entities = _string_list(
            raw_scope.get("grid_phase_power_entities", ()),
            label="grid_phase_power_entities",
        )
        grid_import_entities = _string_list(
            raw_scope.get("grid_import_entities", ()), label="grid_import_entities"
        )
        grid_export_entities = _string_list(
            raw_scope.get("grid_export_entities", ()), label="grid_export_entities"
        )
        grid_direct_shelly = raw_scope.get("grid_direct_shelly") is True
        grid_ksem = raw_scope.get("grid_ksem")
        if grid_ksem is not None:
            if not isinstance(grid_ksem, Mapping) or grid_direct_shelly:
                raise ValueError("Invalid KSEM grid configuration")
            if grid_power_entities or grid_phase_power_entities or grid_import_entities or grid_export_entities:
                raise ValueError("KSEM and Home Assistant grid sensors cannot be combined in one scope")
            grid_ksem = {
                "host": validate_ksem_host(grid_ksem.get("host", "")),
                "tls": grid_ksem.get("tls") is True,
                "unit": validate_ksem_unit(grid_ksem.get("unit", 1)),
            }
        if grid_mode == GRID_MODE_SIGNED:
            if (
                (not grid_power_entities and not grid_phase_power_entities and not grid_direct_shelly and not grid_ksem)
                or grid_import_entities
                or grid_export_entities
            ):
                raise ValueError(
                    "Signed grid mode requires signed grid or per-phase sensors"
                )
        elif grid_mode == GRID_MODE_SPLIT:
            if (
                not grid_import_entities
                or not grid_export_entities
                or grid_power_entities
                or grid_phase_power_entities or grid_ksem
            ):
                raise ValueError("Split grid mode requires import and export sensors")
        elif (
            grid_direct_shelly or grid_ksem
            or
            grid_power_entities
            or grid_phase_power_entities
            or grid_import_entities
            or grid_export_entities
        ):
            raise ValueError("Grid sensors are not allowed when grid mode is none")

        all_grid_entities = (
            grid_power_entities
            + grid_phase_power_entities
            + grid_import_entities
            + grid_export_entities
        )
        if len(set(all_grid_entities)) != len(all_grid_entities):
            raise ValueError("A grid sensor may be assigned only once per EnergyScope")

        raw_pv_sources = raw_scope.get("pv_sources", ())
        if not isinstance(raw_pv_sources, Sequence) or isinstance(
            raw_pv_sources, (str, bytes)
        ):
            raise TypeError("pv_sources must be a list")
        pv_sources: list[dict[str, Any]] = []
        pv_ids: set[str] = set()
        pv_names: dict[str, set[str]] = {}
        pv_entities: set[str] = set()
        forecast_ids: set[str] = set()
        for raw_source in raw_pv_sources:
            if not isinstance(raw_source, Mapping):
                continue
            source_id = str(raw_source.get("id") or "").strip()
            source_name = str(raw_source.get("name") or "").strip()
            mode = str(raw_source.get("mode") or PV_SOURCE_AGGREGATE).strip().lower()
            normalized_source_name = source_name.casefold()
            device_id = str(raw_source.get("device_id") or "").strip()
            previous_device_ids = pv_names.get(normalized_source_name, set())
            if not source_id or source_id in pv_ids or not source_name:
                raise ValueError("invalid_pv_source")
            if normalized_source_name in pv_names and (
                not device_id
                or "" in previous_device_ids
                or device_id in previous_device_ids
            ):
                raise ValueError("duplicate_pv_source_name")
            if mode not in PV_SOURCE_MODES:
                raise ValueError(f"Unsupported PV source mode: {mode}")
            power_entities = _string_list(
                raw_source.get("power_entities", ()), label="power_entities"
            )
            if mode == PV_SOURCE_AGGREGATE and len(power_entities) > 1:
                raise ValueError(
                    "An aggregate PV source may have only one power sensor"
                )
            if pv_entities.intersection(power_entities):
                raise ValueError(
                    "A PV power sensor may be counted only once per EnergyScope"
                )
            pv_entities.update(power_entities)
            source_forecasts = _string_list(
                raw_source.get("forecast_entry_ids", ()), label="forecast_entry_ids"
            )
            if forecast_ids.intersection(source_forecasts):
                raise ValueError("duplicate_pv_forecast")
            forecast_ids.update(source_forecasts)
            pv_ids.add(source_id)
            pv_names.setdefault(normalized_source_name, set()).add(device_id)
            normalized_source = {
                "id": source_id,
                "name": source_name,
                "mode": mode,
                "power_entities": power_entities,
                "forecast_entry_ids": source_forecasts,
                "installed_power_wp": _optional_nonnegative_number(
                    raw_source.get("installed_power_wp"),
                    label="installed_power_wp",
                ),
            }
            if device_id:
                normalized_source["device_id"] = device_id
            pv_sources.append(normalized_source)
        if set(all_grid_entities).intersection(pv_entities):
            raise ValueError("A sensor may not be assigned as both grid and PV power")

        scopes[scope_id] = {
            "name": name,
            "group_ids": group_ids,
            "grid_mode": grid_mode,
            "grid_power_entities": grid_power_entities,
            "grid_phase_power_entities": grid_phase_power_entities,
            "grid_import_entities": grid_import_entities,
            "grid_export_entities": grid_export_entities,
            "pv_sources": pv_sources,
            "price_entity": str(raw_scope.get("price_entity") or "").strip() or None,
            "export_price_entity": str(
                raw_scope.get("export_price_entity") or ""
            ).strip()
            or None,
        }
        if grid_direct_shelly:
            scopes[scope_id]["grid_direct_shelly"] = True
        if grid_ksem:
            scopes[scope_id]["grid_ksem"] = grid_ksem
        # Optional per-phase export limits; the key is only stored when
        # configured so existing scopes stay byte-identical.
        phase_export_limits = normalize_phase_export_limits(
            raw_scope.get("phase_export_limits")
        )
        if phase_export_limits:
            scopes[scope_id]["phase_export_limits"] = phase_export_limits

    return {"version": ENERGY_SCOPES_SCHEMA_VERSION, "scopes": scopes}


def _optional_nonnegative_number(value: Any, *, label: str) -> float | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise TypeError(f"{label} must be a nonnegative number")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise TypeError(f"{label} must be a nonnegative number") from error
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{label} must be a nonnegative number")
    return number


def save_energy_scope(
    config: Mapping[str, Any], *, scope_id: str, scope: Mapping[str, Any]
) -> dict[str, Any]:
    """Add or replace one scope and revalidate unique group ownership."""

    normalized_id = str(scope_id).strip()
    if not normalized_id:
        raise ValueError("EnergyScope ID is required")
    current = normalize_energy_scope_config(config)
    scopes = dict(current["scopes"])
    scopes[normalized_id] = dict(scope)
    return normalize_energy_scope_config(
        {"version": ENERGY_SCOPES_SCHEMA_VERSION, "scopes": scopes}
    )


def remove_energy_scope(config: Mapping[str, Any], scope_id: str) -> dict[str, Any]:
    """Remove one scope without changing any battery groups."""

    current = normalize_energy_scope_config(config)
    current["scopes"].pop(str(scope_id), None)
    return current


def selected_energy_scope(
    group_config: Any, scope_config: Any, selected_device_id: Any
) -> dict[str, Any]:
    """Resolve the scope of the selected device using the coordinator's rules."""
    groups = group_config.get("groups", {}) if isinstance(group_config, Mapping) else {}
    if not isinstance(selected_device_id, str) or not selected_device_id:
        return {}
    if not isinstance(groups, Mapping):
        return {}
    group_id = next(
        (
            str(key)
            for key, group in groups.items()
            if isinstance(group, Mapping)
            and selected_device_id in group.get("members", ())
        ),
        None,
    )
    if group_id is None:
        return {}
    scopes = normalize_energy_scope_config(scope_config)["scopes"]
    return next(
        (scope for scope in scopes.values() if group_id in scope["group_ids"]),
        {},
    )
