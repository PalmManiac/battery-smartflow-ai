"""Map verified Zendure reports into transport-neutral V5 runtime states."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from ...core.models import (
    DeviceOperatingMode,
    MeasuredValue,
    NeutralDeviceState,
    NeutralPackState,
    ReportedDeviceSetpoints,
    ValueValidity,
    ZendureTransport,
)
from .ace1500 import ACE1500_PROFILE_KEY
from .cloud import ZendureCloudBootstrap
from .cloud_mqtt import (
    CLOUD_STATE_METADATA_KEYS,
    CloudMqttMessage,
    is_zendure_state_message,
)
from .device_matrix import resolve_zendure_device
from .hems_activity import HemsActivityDiagnostic, HemsActivityTracker
from .pack_inventory import (
    LEGACY_GROUPED_PACK_MODELS,
    PackMembershipStabilizer,
    normalize_pack_count,
    reported_pack_count,
    requires_stable_pack_membership,
)

# Zendure systems normally report individual property groups close enough for
# a short visual freshness window.  The Legacy Hyper 2000 and Hub 2000 use a
# much slower, grouped Cloud cadence: field reports show valid groups arriving
# only after the generic window has expired.  Keep their *display* values long
# enough to bridge that cadence.  Native command eligibility remains
# independently fail-closed at 30 seconds in ``native_zendure_runtime``.
DEFAULT_STALE_AFTER_SECONDS = 90.0
LEGACY_GROUPED_REPORT_STALE_AFTER_SECONDS = 180.0
PACK_POWER_DIRECTION_MAX_AGE_SECONDS = 30.0
_LEGACY_GROUPED_REPORT_MODELS = LEGACY_GROUPED_PACK_MODELS


class MappingScope(StrEnum):
    MAIN = "main"
    PACK = "pack"


@dataclass(frozen=True, slots=True)
class PropertyMapping:
    """Auditable raw-to-neutral conversion contract."""

    raw_name: str
    target: str
    scope: MappingScope
    raw_types: tuple[type, ...]
    raw_unit: str | None
    target_unit: str | None
    scale: float = 1.0
    sign: str = "positive_magnitude"
    minimum: float | None = None
    maximum: float | None = None
    converter: Callable[[Any], Any] | None = None


def _mode(value: Any) -> DeviceOperatingMode:
    return {
        0: DeviceOperatingMode.IDLE,
        1: DeviceOperatingMode.CHARGE,
        2: DeviceOperatingMode.DISCHARGE,
    }.get(value, DeviceOperatingMode.UNKNOWN)


def _binary(value: Any) -> bool:
    if value in (0, False):
        return False
    if value in (1, True):
        return True
    raise ValueError("not_binary")


def _strict_pack_count(value: Any) -> int:
    count = normalize_pack_count(value)
    if count is None:
        raise ValueError("invalid_pack_count")
    return count


def _kelvin_tenths_to_celsius(value: Any) -> float:
    return round(float(value) / 10.0 - 273.15, 2)


def _signed_16_tenths(value: Any) -> float:
    number = int(value)
    if number > 32767:
        number -= 65536
    return number / 10.0


def _ace1500_input_limit_magnitude(value: Any) -> float:
    """Normalize the ACE's negative standalone input setpoint as watts."""

    return abs(float(value))


def _mapping(
    raw_name: str,
    target: str,
    scope: MappingScope,
    raw_types: tuple[type, ...],
    raw_unit: str | None = None,
    target_unit: str | None = None,
    **kwargs: Any,
) -> PropertyMapping:
    return PropertyMapping(
        raw_name,
        target,
        scope,
        raw_types,
        raw_unit,
        target_unit,
        **kwargs,
    )


MAIN_PROPERTY_MAPPINGS = {
    item.raw_name: item
    for item in (
        _mapping(
            "electricLevel", "soc_pct", MappingScope.MAIN,
            (int, float), "%", "%", minimum=0, maximum=100,
        ),
        _mapping(
            "outputPackPower", "charge_power_w", MappingScope.MAIN,
            (int, float), "W", "W", minimum=0,
        ),
        _mapping(
            "packInputPower", "discharge_power_w", MappingScope.MAIN,
            (int, float), "W", "W", minimum=0,
        ),
        _mapping(
            "gridInputPower", "ac_input_power_w", MappingScope.MAIN,
            (int, float), "W", "W", minimum=0,
        ),
        _mapping(
            "outputHomePower", "ac_output_power_w", MappingScope.MAIN,
            (int, float), "W", "W", minimum=0,
        ),
        _mapping(
            "solarInputPower", "pv_power_w", MappingScope.MAIN,
            (int, float), "W", "W", minimum=0,
        ),
        _mapping(
            "gridOffPower", "offgrid_power_w", MappingScope.MAIN,
            (int, float), "W", "W", minimum=0,
        ),
        _mapping("acMode", "mode", MappingScope.MAIN, (int,), converter=_mode),
        _mapping(
            "inputLimit", "input_limit_w", MappingScope.MAIN,
            (int, float), "W", "W", minimum=0,
        ),
        _mapping(
            "outputLimit", "output_limit_w", MappingScope.MAIN,
            (int, float), "W", "W", minimum=0,
        ),
        _mapping(
            "chargeMaxLimit", "configured_charge_limit_w", MappingScope.MAIN,
            (int, float), "W", "W", minimum=0,
        ),
        _mapping(
            "inverseMaxPower", "configured_discharge_limit_w",
            MappingScope.MAIN, (int, float), "W", "W", minimum=0,
        ),
        _mapping(
            "minSoc", "min_soc_pct", MappingScope.MAIN,
            (int, float), "0.1 %", "%", scale=0.1, minimum=0, maximum=100,
        ),
        _mapping(
            "socSet", "max_soc_pct", MappingScope.MAIN,
            (int, float), "0.1 %", "%", scale=0.1, minimum=0, maximum=100,
        ),
        _mapping(
            "hemsState", "hems_active", MappingScope.MAIN,
            (bool, int), converter=_binary,
        ),
        _mapping("faultLevel", "fault_code", MappingScope.MAIN, (int,)),
        _mapping(
            "heatState", "heating_active", MappingScope.MAIN,
            (bool, int), converter=_binary,
        ),
        _mapping(
            "hyperTmp", "temperature_c", MappingScope.MAIN,
            (int, float), "0.1 K", "°C",
            converter=_kelvin_tenths_to_celsius,
        ),
        _mapping(
            "BatVolt", "battery_voltage_v", MappingScope.MAIN,
            (int, float), "0.01 V", "V", scale=0.01, minimum=0,
        ),
        _mapping(
            "masterSoftVersion", "firmware", MappingScope.MAIN,
            (str, int), converter=str,
        ),
        _mapping(
            "softVersion", "firmware", MappingScope.MAIN,
            (str, int), converter=str,
        ),
    )
}


PACK_PROPERTY_MAPPINGS = {
    item.raw_name: item
    for item in (
        _mapping(
            "packType", "pack_type", MappingScope.PACK,
            (str, int), converter=str,
        ),
        _mapping(
            "softVersion", "firmware", MappingScope.PACK,
            (str, int), converter=str,
        ),
        _mapping(
            "socLevel", "soc_pct", MappingScope.PACK,
            (int, float), "%", "%", minimum=0, maximum=100,
        ),
        _mapping(
            "totalVol", "voltage_v", MappingScope.PACK,
            (int, float), "0.01 V", "V", scale=0.01, minimum=0,
        ),
        _mapping(
            "batcur", "current_a", MappingScope.PACK,
            (int,), "0.1 A signed16", "A", sign="signed",
            converter=_signed_16_tenths,
        ),
        _mapping(
            "minVol", "cell_min_v", MappingScope.PACK,
            (int, float), "0.01 V", "V", scale=0.01, minimum=0,
        ),
        _mapping(
            "maxVol", "cell_max_v", MappingScope.PACK,
            (int, float), "0.01 V", "V", scale=0.01, minimum=0,
        ),
        _mapping(
            "maxTemp", "temperature_c", MappingScope.PACK,
            (int, float), "0.1 K", "°C",
            converter=_kelvin_tenths_to_celsius,
        ),
        _mapping("state", "state_code", MappingScope.PACK, (int,)),
        _mapping("faultLevel", "fault_code", MappingScope.PACK, (int,)),
        _mapping(
            "heatState", "heating_active", MappingScope.PACK,
            (bool, int), converter=_binary,
        ),
    )
}

# Keep unverified vendor status codes as raw diagnostics, not control decisions.
RAW_MAIN_DIAGNOSTICS = (
    "acStatus", "aiState", "batCalTime", "bindstate", "dataReady", "dcStatus",
    "factoryModeState", "gridStandard", "gridState", "IOTState", "is_error",
    "LCNState", "localAPIEnable", "net", "oldMode", "OTAState", "phaseSwitch",
    "pvStatus", "rssi", "wifiState", "smartMode", "socStatus", "socLimit", "socCompSwitch", "writeRsp",
    "pass", "reverseState", "gridOffMode", "remainOutTime",
    "packNum", "solarPower1", "solarPower2", "solarPower3", "solarPower4",
    "solarPower5", "solarPower6", "PowerCycle",
)

for _raw in RAW_MAIN_DIAGNOSTICS:
    MAIN_PROPERTY_MAPPINGS[_raw] = _mapping(
        _raw, _raw, MappingScope.MAIN, (bool, int, float),
        converter=(float if _raw in {"rssi", "solarPower1", "solarPower2", "solarPower3", "solarPower4", "solarPower5", "solarPower6"} else int),
    )
MAIN_PROPERTY_MAPPINGS["packNum"] = _mapping(
    "packNum", "packNum", MappingScope.MAIN, (int, float, str),
    converter=_strict_pack_count,
)
MAIN_PROPERTY_MAPPINGS["PowerCycle"] = _mapping(
    "PowerCycle", "switching_count", MappingScope.MAIN, (int, float), minimum=0,
)


@dataclass(frozen=True, slots=True)
class NormalizationResult:
    state: NeutralDeviceState
    unknown_main_properties: tuple[str, ...]
    unknown_pack_properties: tuple[str, ...]


@dataclass(slots=True)
class _Observed:
    value: Any
    validity: ValueValidity
    observed_at: datetime


@dataclass(slots=True)
class _PackAccumulator:
    values: dict[str, _Observed]
    serial_number: str | None = None
    last_message_at: datetime | None = None
    position: int | None = None
    power_diagnostic: dict[str, Any] | None = None


class ZendureCloudNormalizer:
    """Incrementally normalize Cloud reports without strategy decisions."""

    def __init__(
        self,
        bootstrap: ZendureCloudBootstrap,
        *,
        stale_after_seconds: float = DEFAULT_STALE_AFTER_SECONDS,
        supported_device_targets: Mapping[str, frozenset[str]] | None = None,
        supported_pack_targets: Mapping[str, frozenset[str]] | None = None,
    ) -> None:
        if stale_after_seconds <= 0:
            raise ValueError("stale_after_seconds must be positive")
        self._stale_after = stale_after_seconds
        self._models = {
            item.candidate.candidate_id: item.candidate.identity.product_model
            for item in bootstrap.devices
        }
        self._main_property_mappings = {
            candidate_id: MAIN_PROPERTY_MAPPINGS
            for candidate_id in self._models
        }
        for item in bootstrap.devices:
            matrix = resolve_zendure_device(item.candidate.identity)
            if matrix is None or matrix.profile_key != ACE1500_PROFILE_KEY:
                continue
            ace_mappings = dict(MAIN_PROPERTY_MAPPINGS)
            ace_mappings["inputLimit"] = _mapping(
                "inputLimit",
                "input_limit_w",
                MappingScope.MAIN,
                (int, float),
                "W",
                "W",
                converter=_ace1500_input_limit_magnitude,
            )
            self._main_property_mappings[item.candidate.candidate_id] = (
                ace_mappings
            )
        self._online = {
            item.candidate.candidate_id: item.online
            for item in bootstrap.devices
        }
        self._device_values: dict[str, dict[str, _Observed]] = {
            candidate_id: {} for candidate_id in self._models
        }
        self._pack_values: dict[str, dict[str, _PackAccumulator]] = {
            candidate_id: {} for candidate_id in self._models
        }
        self._pack_memberships = {
            candidate_id: PackMembershipStabilizer()
            for candidate_id in self._models
        }
        self._reported_pack_counts: dict[str, int | None] = {
            candidate_id: None for candidate_id in self._models
        }
        self._last_message: dict[str, datetime | None] = {
            candidate_id: None for candidate_id in self._models
        }
        self._hems_activity = {
            candidate_id: HemsActivityTracker() for candidate_id in self._models
        }
        self._observed_transport: dict[str, ZendureTransport] = {
            candidate_id: ZendureTransport.CLOUD_MQTT
            for candidate_id in self._models
        }
        self._unknown_main = {
            candidate_id: set() for candidate_id in self._models
        }
        self._unknown_pack = {
            candidate_id: set() for candidate_id in self._models
        }
        matrix_device_targets: dict[str, frozenset[str]] = {}
        matrix_pack_targets: dict[str, frozenset[str]] = {}
        for item in bootstrap.devices:
            entry = resolve_zendure_device(item.candidate.identity)
            candidate_id = item.candidate.candidate_id
            matrix_device_targets[candidate_id] = (
                entry.neutral_device_targets if entry is not None else frozenset()
            )
            if entry is not None:
                matrix_pack_targets[candidate_id] = entry.neutral_pack_targets
        self._supported_device_targets = (
            dict(supported_device_targets)
            if supported_device_targets is not None
            else matrix_device_targets
        )
        self._supported_pack_targets = (
            dict(supported_pack_targets)
            if supported_pack_targets is not None
            else matrix_pack_targets
        )

    def apply(
        self,
        message: CloudMqttMessage,
        *,
        now: datetime | None = None,
    ) -> NormalizationResult | None:
        if not is_zendure_state_message(message):
            return None
        system_id = message.device_candidate_id
        if system_id is None or system_id not in self._models:
            return None
        observed_at = message.received_at
        self._last_message[system_id] = observed_at
        self._observed_transport[system_id] = (
            ZendureTransport.ZENSDK
            if message.transport == "zensdk"
            else (
                ZendureTransport.LOCAL_MQTT
                if message.transport == "local_mqtt"
                else ZendureTransport.CLOUD_MQTT
            )
        )
        payload = message.parsed_payload
        if isinstance(payload, Mapping):
            pack_count = reported_pack_count(payload)
            if pack_count is not None:
                self._reported_pack_counts[system_id] = pack_count
            self._apply_error_event(
                self._device_values[system_id],
                message.topic,
                payload,
                observed_at,
            )
            properties = payload.get("properties")
            if isinstance(properties, Mapping):
                self._apply_properties(
                    self._device_values[system_id],
                    properties,
                    self._main_property_mappings[system_id],
                    self._unknown_main[system_id],
                    observed_at,
                )
                self._invalidate_legacy_zero_battery_voltage(
                    system_id,
                    properties,
                    observed_at,
                )
            elif message.topic.rstrip("/").endswith("/state"):
                # Cloud state reports use top-level property/value pairs,
                # unlike ZenSDK's {"properties": {...}} report envelope.
                # They are partial updates, so absent properties deliberately
                # keep their previous observation and timestamp.
                state_properties = {
                    key: value
                    for key, value in payload.items()
                    if key not in CLOUD_STATE_METADATA_KEYS
                }
                self._apply_properties(
                    self._device_values[system_id],
                    state_properties,
                    self._main_property_mappings[system_id],
                    self._unknown_main[system_id],
                    observed_at,
                )
                self._invalidate_legacy_zero_battery_voltage(
                    system_id,
                    state_properties,
                    observed_at,
                )
            self._apply_packs(
                system_id,
                payload.get("packData"),
                observed_at,
                complete_snapshot=message.topic.rstrip("/").endswith(
                    "/properties/report"
                ),
                expected_count=self._reported_pack_counts[system_id],
            )
        if (
            message.topic.endswith("/properties/energy")
            and not message.retained
        ):
            self._hems_activity[system_id].observe_energy(observed_at=observed_at)
        return self.snapshot(system_id, now=now or observed_at)

    @staticmethod
    def _apply_error_event(
        values: dict[str, _Observed],
        topic: str,
        payload: Mapping[str, Any],
        observed_at: datetime,
    ) -> None:
        """Translate the Cloud error snapshot into the explicit error flag.

        ZenSDK-class devices may report a non-zero ``faultLevel`` during
        healthy operation.  Cloud MQTT supplies the authoritative current
        error state separately through ``event/error``: an empty data list
        with ``offData=0`` means that no error is active.  Routine property
        reports do not refresh this event snapshot; it expires under the same
        bounded freshness policy as other telemetry.
        """

        if not topic.endswith("/event/error"):
            return
        data = payload.get("data")
        off_data = payload.get("offData")
        if not isinstance(data, list) or isinstance(off_data, bool):
            return
        if not isinstance(off_data, (int, float)):
            return
        values["is_error"] = _Observed(
            int(bool(data) or float(off_data) != 0),
            ValueValidity.VALID,
            observed_at,
        )

    def set_hems_monitoring(
        self,
        system_id: str,
        available: bool,
        *,
        observed_at: datetime,
    ) -> None:
        """Tell the tracker whether a native observation path is healthy."""

        if system_id not in self._models:
            raise KeyError(system_id)
        self._hems_activity[system_id].set_monitoring(
            available,
            observed_at=observed_at,
        )

    def hems_diagnostics(
        self,
        system_id: str,
        *,
        now: datetime,
    ) -> HemsActivityDiagnostic:
        if system_id not in self._models:
            raise KeyError(system_id)
        return self._hems_activity[system_id].diagnostics(now=now)

    def set_online(self, system_id: str, online: bool | None) -> None:
        if system_id not in self._models:
            raise KeyError(system_id)
        self._online[system_id] = online

    def snapshot(
        self,
        system_id: str,
        *,
        now: datetime | None = None,
    ) -> NormalizationResult:
        if system_id not in self._models:
            raise KeyError(system_id)
        current = now or datetime.now(timezone.utc)
        online = self._online[system_id]
        values = self._device_values[system_id]
        supported = self._supported_device_targets.get(system_id, frozenset())

        def device_value(target: str) -> MeasuredValue[Any]:
            return self._value(
                values, target, supported, online, current, system_id
            )

        direct_hems = device_value("hems_active")
        hems_active = (
            direct_hems
            if direct_hems.validity
            not in {ValueValidity.NEVER_RECEIVED, ValueValidity.MISSING}
            else self._hems_activity[system_id].measurement(now=current)
        )

        pack_membership = self._pack_memberships[system_id].current
        if requires_stable_pack_membership(self._models.get(system_id)):
            # If the live packNum is known but no report yet contains that
            # many unique IDs, expose no provisional inventory.
            visible_pack_ids = (
                pack_membership
                if pack_membership is not None
                else frozenset()
            )
        else:
            visible_pack_ids = None
        packs = tuple(
            self._pack_snapshot(system_id, pack_id, accumulator, current, online)
            for pack_id, accumulator in sorted(
                self._pack_values[system_id].items(),
                key=lambda item: (
                    item[1].position is None,
                    item[1].position if item[1].position is not None else 0,
                ),
            )
            if visible_pack_ids is None or pack_id in visible_pack_ids
        )
        state = NeutralDeviceState(
            system_id=system_id,
            observed_transport=self._observed_transport[system_id],
            model=self._models[system_id],
            firmware=device_value("firmware"),
            online=MeasuredValue(
                value=online,
                validity=(
                    ValueValidity.UNKNOWN
                    if online is None
                    else ValueValidity.VALID
                ),
                observed_at=self._last_message[system_id],
            ),
            soc_pct=device_value("soc_pct"),
            charge_power_w=device_value("charge_power_w"),
            discharge_power_w=device_value("discharge_power_w"),
            ac_input_power_w=device_value("ac_input_power_w"),
            ac_output_power_w=device_value("ac_output_power_w"),
            pv_power_w=device_value("pv_power_w"),
            mode=device_value("mode"),
            setpoints=ReportedDeviceSetpoints(
                input_limit_w=device_value("input_limit_w"),
                output_limit_w=device_value("output_limit_w"),
                configured_charge_limit_w=device_value(
                    "configured_charge_limit_w"
                ),
                configured_discharge_limit_w=device_value(
                    "configured_discharge_limit_w"
                ),
                min_soc_pct=device_value("min_soc_pct"),
                max_soc_pct=device_value("max_soc_pct"),
            ),
            hems_active=hems_active,
            fault_code=device_value("fault_code"),
            protection_active=_device_protection_state(
                model=self._models[system_id],
                fault_code=device_value("fault_code"),
                is_error=self._value(
                    values,
                    "is_error",
                    frozenset({"is_error"}),
                    online,
                    current,
                    system_id,
                ),
            ),
            heating_active=device_value("heating_active"),
            temperature_c=device_value("temperature_c"),
            battery_voltage_v=device_value("battery_voltage_v"),
            last_message_at=self._last_message[system_id],
            packs=packs,
            offgrid_power_w=device_value("offgrid_power_w"),
            diagnostics={
                key: self._value(
                    values,
                    key,
                    frozenset(RAW_MAIN_DIAGNOSTICS),
                    online,
                    current,
                    system_id,
                )
                for key in RAW_MAIN_DIAGNOSTICS
                if key in values
            },
        )
        return NormalizationResult(
            state,
            tuple(sorted(self._unknown_main[system_id])),
            tuple(sorted(self._unknown_pack[system_id])),
        )

    def _apply_properties(
        self,
        destination: dict[str, _Observed],
        properties: Mapping[str, Any],
        mappings: Mapping[str, PropertyMapping],
        unknown: set[str],
        observed_at: datetime,
    ) -> None:
        for raw_name, raw_value in properties.items():
            mapping = mappings.get(str(raw_name))
            if mapping is None:
                unknown.add(str(raw_name))
                continue
            destination[mapping.target] = _normalize(
                mapping, raw_value, observed_at
            )

    def _invalidate_legacy_zero_battery_voltage(
        self,
        system_id: str,
        properties: Mapping[str, Any],
        observed_at: datetime,
    ) -> None:
        """Do not present the Hyper's zero sentinel as a physical voltage.

        Hyper 2000 Cloud reports use ``BatVolt: 0`` while the device is online
        and otherwise reporting healthy measurements.  A battery voltage of
        zero is not a usable measurement in that state, so it must remain
        unavailable rather than be displayed as ``0.00 V``.
        """

        raw_voltage = properties.get("BatVolt")
        model_key = "".join(
            character
            for character in str(self._models.get(system_id, "")).casefold()
            if character.isalnum()
        )
        if (
            model_key not in _LEGACY_GROUPED_REPORT_MODELS
            or isinstance(raw_voltage, bool)
            or not isinstance(raw_voltage, (int, float))
            or float(raw_voltage) != 0.0
        ):
            return
        self._device_values[system_id]["battery_voltage_v"] = _Observed(
            None,
            ValueValidity.UNAVAILABLE,
            observed_at,
        )

    def _apply_packs(
        self,
        system_id: str,
        raw_packs: Any,
        observed_at: datetime,
        *,
        complete_snapshot: bool = False,
        expected_count: int | None = None,
    ) -> None:
        if not isinstance(raw_packs, list):
            return
        pack_ids = tuple(
            _pack_id(raw_pack) if isinstance(raw_pack, Mapping) else None
            for raw_pack in raw_packs
        )
        if complete_snapshot and all(pack_id is not None for pack_id in pack_ids):
            membership = self._pack_memberships[system_id].observe(
                frozenset(pack_ids),
                confirm_changes=requires_stable_pack_membership(
                    self._models.get(system_id)
                ),
                expected_count=expected_count,
            )
            for pack_id in tuple(self._pack_values[system_id]):
                if pack_id not in membership:
                    del self._pack_values[system_id][pack_id]
            # The array order is the device's pack numbering. Only apply it
            # when the complete membership snapshot has been accepted; sparse
            # or still-unconfirmed reports must not renumber the visible packs.
            if (
                len(set(pack_ids)) == len(pack_ids)
                and (expected_count is None or len(pack_ids) == expected_count)
                and frozenset(pack_ids) == membership
            ):
                for position, pack_id in enumerate(pack_ids, start=1):
                    self._pack_values[system_id].setdefault(
                        pack_id, _PackAccumulator({})
                    ).position = position
        for raw_pack in raw_packs:
            if not isinstance(raw_pack, Mapping):
                continue
            pack_id = _pack_id(raw_pack)
            if pack_id is None:
                self._unknown_pack[system_id].add("pack_without_identity")
                continue
            accumulator = self._pack_values[system_id].setdefault(
                pack_id, _PackAccumulator({})
            )
            serial_number = raw_pack.get("sn")
            if isinstance(serial_number, (str, int)) and not isinstance(
                serial_number, bool
            ):
                serial_text = str(serial_number).strip()
                if serial_text:
                    accumulator.serial_number = serial_text
            accumulator.last_message_at = observed_at
            self._apply_properties(
                accumulator.values,
                {
                    key: value
                    for key, value in raw_pack.items()
                    if key not in {"sn", "packId", "packKey", "power"}
                },
                PACK_PROPERTY_MAPPINGS,
                self._unknown_pack[system_id],
                observed_at,
            )
            model_key = "".join(
                character for character in str(self._models.get(system_id, "")).casefold()
                if character.isalnum()
            )
            self._apply_pack_power(
                accumulator, raw_pack, observed_at,
                allow_recent_current=model_key in _LEGACY_GROUPED_REPORT_MODELS,
            )

    def pack_power_diagnostics(self, system_id: str) -> dict[str, Any]:
        """Return the last power decision per pack for the debug export."""
        return {
            "packs": {
                pack_id: dict(pack.power_diagnostic)
                for pack_id, pack in self._pack_values.get(system_id, {}).items()
                if pack.power_diagnostic is not None
            }
        }

    def _apply_pack_power(
        self,
        accumulator: _PackAccumulator,
        raw_pack: Mapping[str, Any],
        observed_at: datetime,
        *,
        allow_recent_current: bool = False,
    ) -> None:
        power = raw_pack.get("power")
        if "power" in raw_pack:
            accumulator.values["reported_power_w"] = _Observed(
                float(power) if _is_number(power) and power >= 0 else None,
                ValueValidity.VALID if _is_number(power) and power >= 0 else ValueValidity.INVALID,
                observed_at,
            )
        state = raw_pack.get("state")
        direction_source = "state" if state is not None else None
        current_observed_at = None
        direction_detail = None
        if state is None and _is_number(power):
            # Hyper pack reports often split state and power into different
            # messages. A current in this same report gives the direction
            # without relying on an old, possibly stale state code.
            current = raw_pack.get("batcur")
            if power == 0:
                state = 0
                direction_source = "zero_power"
            elif isinstance(current, int) and not isinstance(current, bool):
                signed_current = _signed_16_tenths(current)
                state = 1 if signed_current > 0 else 2 if signed_current < 0 else None
                direction_source = "same_report_current" if state is not None else None
            elif allow_recent_current and "batcur" not in raw_pack:
                # Legacy Hyper reports can split power and current across messages.
                # Only use a recent measurement of this same pack. Do not refresh
                # its timestamp or infer direction from a different pack.
                previous = accumulator.values.get("current_a")
                voltage = accumulator.values.get("voltage_v")
                direction_detail = "pack_current_or_voltage_unavailable"
                if (
                    previous is not None and previous.validity is ValueValidity.VALID
                    and voltage is not None and voltage.validity is ValueValidity.VALID
                ):
                    age = (observed_at - previous.observed_at).total_seconds()
                    voltage_age = (observed_at - voltage.observed_at).total_seconds()
                    direction_detail = (
                        "pack_current_or_voltage_stale"
                        if not (0 <= age <= PACK_POWER_DIRECTION_MAX_AGE_SECONDS
                                and 0 <= voltage_age <= PACK_POWER_DIRECTION_MAX_AGE_SECONDS)
                        else "power_current_mismatch"
                    )
                    if (
                        0 <= age <= PACK_POWER_DIRECTION_MAX_AGE_SECONDS
                        and 0 <= voltage_age <= PACK_POWER_DIRECTION_MAX_AGE_SECONDS
                        and _is_number(previous.value) and previous.value != 0
                        and _is_number(voltage.value) and voltage.value > 0
                        and abs(abs(previous.value * voltage.value) - power)
                        <= max(5.0, power * 0.2)
                    ):
                        state = 1 if previous.value > 0 else 2
                        direction_source = "recent_pack_current"
                        current_observed_at = previous.observed_at
                        direction_detail = None
        if "power" in raw_pack:
            raw_fields = {}
            for key in ("power", "state", "batcur"):
                if key not in raw_pack:
                    continue
                value = raw_pack[key]
                raw_fields[key] = (
                    value if value is None or _is_number(value) or isinstance(value, bool)
                    else {"type": type(value).__name__}
                )
            reason = (
                "power_null" if power is None else
                "power_not_numeric" if not _is_number(power) else
                "negative_power" if power < 0 else
                "direction_unavailable" if not _is_number(state) or state not in (0, 1, 2)
                else "valid"
            )
            accumulator.power_diagnostic = {
                "observed_at": observed_at,
                "reason": reason,
                "direction_source": direction_source,
                "direction_detail": direction_detail,
                "current_observed_at": current_observed_at,
                "raw_fields": raw_fields,
            }
        if _is_number(power) and power >= 0 and _is_number(state) and state in (0, 1, 2):
            accumulator.values["charge_power_w"] = _Observed(
                float(power) if state == 1 else 0.0,
                ValueValidity.VALID,
                observed_at,
            )
            accumulator.values["discharge_power_w"] = _Observed(
                float(power) if state == 2 else 0.0,
                ValueValidity.VALID,
                observed_at,
            )
        elif power is not None:
            for target in ("charge_power_w", "discharge_power_w"):
                accumulator.values[target] = _Observed(
                    None, ValueValidity.INVALID, observed_at
                )

    def _pack_snapshot(
        self,
        system_id: str,
        pack_id: str,
        accumulator: _PackAccumulator,
        now: datetime,
        online: bool | None,
    ) -> NeutralPackState:
        supported = self._supported_pack_targets.get(system_id, frozenset())

        def value(target: str) -> MeasuredValue[Any]:
            return self._value(
                accumulator.values, target, supported, online, now, system_id
            )

        return NeutralPackState(
            pack_id=pack_id,
            parent_system_id=system_id,
            serial_number=accumulator.serial_number,
            pack_type=value("pack_type"),
            firmware=value("firmware"),
            soc_pct=value("soc_pct"),
            charge_power_w=value("charge_power_w"),
            discharge_power_w=value("discharge_power_w"),
            reported_power_w=self._value(
                accumulator.values, "reported_power_w",
                supported | {"reported_power_w"}, online, now, system_id,
            ),
            voltage_v=value("voltage_v"),
            current_a=value("current_a"),
            cell_min_v=value("cell_min_v"),
            cell_max_v=value("cell_max_v"),
            temperature_c=value("temperature_c"),
            state_code=value("state_code"),
            fault_code=value("fault_code"),
            protection_active=_fault_block(value("fault_code")),
            heating_active=value("heating_active"),
            last_message_at=accumulator.last_message_at,
        )

    def _value(
        self,
        values: Mapping[str, _Observed],
        target: str,
        supported: frozenset[str],
        online: bool | None,
        now: datetime,
        system_id: str,
    ) -> MeasuredValue[Any]:
        if target not in supported:
            return MeasuredValue.absent(ValueValidity.UNSUPPORTED)
        observed = values.get(target)
        if observed is None:
            validity = (
                ValueValidity.OFFLINE
                if online is False
                else ValueValidity.NEVER_RECEIVED
            )
            return MeasuredValue.absent(validity)
        validity = observed.validity
        if online is False:
            validity = ValueValidity.OFFLINE
        elif (
            validity is ValueValidity.VALID
            and (now - observed.observed_at).total_seconds()
            > self._stale_after_for(system_id)
        ):
            validity = ValueValidity.STALE
        return MeasuredValue(observed.value, validity, observed.observed_at)

    def _stale_after_for(self, system_id: str) -> float:
        """Return the presentation freshness window for one model family."""

        model_key = "".join(
            character
            for character in str(self._models.get(system_id, "")).casefold()
            if character.isalnum()
        )
        if model_key in _LEGACY_GROUPED_REPORT_MODELS:
            return max(
                self._stale_after,
                LEGACY_GROUPED_REPORT_STALE_AFTER_SECONDS,
            )
        return self._stale_after


def _fault_block(*values):
    """Fail closed on missing evidence; heating is not a fault indicator."""
    available = [value for value in values if value.valid]
    if not available:
        return MeasuredValue.absent(ValueValidity.UNAVAILABLE)
    return MeasuredValue.available(
        any(float(value.value) != 0 for value in available),
        observed_at=min((value.observed_at for value in available if value.observed_at), default=None),
    )


def _device_protection_state(*, model, fault_code, is_error):
    """Use the explicit error flag before interpreting model-specific fault levels.

    ZenSDK devices can report a non-zero ``faultLevel`` during normal operation
    (the SF2400AC has been observed with ``faultLevel=2`` and ``is_error=0``).
    When the explicit flag is available it is therefore authoritative. The raw
    fault level remains a conservative fallback for devices that do not expose
    ``is_error`` at all. The legacy Hyper 2000 can keep a Cloud ``is_error=1``
    snapshot after its current grouped ``faultLevel`` has returned to zero, so
    a fresh, explicit zero fault level clears that advisory snapshot for control.
    """
    model_key = "".join(
        character for character in str(model).casefold() if character.isalnum()
    )
    is_legacy_hyper = model_key in {"hyper2000", "zendurehyper2000"}
    if (
        is_legacy_hyper
        and fault_code.valid
        and float(fault_code.value) == 0
        and is_error.valid
        and float(is_error.value) != 0
    ):
        return MeasuredValue.available(
            False,
            observed_at=fault_code.observed_at,
        )
    if is_error.valid:
        return MeasuredValue.available(
            float(is_error.value) != 0,
            observed_at=is_error.observed_at,
        )
    if is_error.validity is ValueValidity.STALE:
        # A saved Cloud error event must not remain a permanent control lock.
        # Surface it as stale and let the command gate apply its bounded policy.
        return MeasuredValue.absent(
            ValueValidity.STALE,
            observed_at=is_error.observed_at,
        )
    return _fault_block(fault_code)


def _normalize(
    mapping: PropertyMapping,
    raw_value: Any,
    observed_at: datetime,
) -> _Observed:
    if isinstance(raw_value, bool) and bool not in mapping.raw_types:
        return _Observed(None, ValueValidity.INVALID, observed_at)
    if not isinstance(raw_value, mapping.raw_types):
        return _Observed(None, ValueValidity.INVALID, observed_at)
    try:
        if mapping.converter is not None:
            value = mapping.converter(raw_value)
        else:
            value = round(float(raw_value) * mapping.scale, 9)
            if mapping.raw_types == (int,) and mapping.scale == 1:
                value = int(raw_value)
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("non_finite")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if mapping.minimum is not None and value < mapping.minimum:
                raise ValueError("below_range")
            if mapping.maximum is not None and value > mapping.maximum:
                raise ValueError("above_range")
    except (TypeError, ValueError, OverflowError):
        return _Observed(None, ValueValidity.INVALID, observed_at)
    return _Observed(value, ValueValidity.VALID, observed_at)


def _pack_id(raw_pack: Mapping[str, Any]) -> str | None:
    for key in ("sn", "packId", "packKey"):
        value = raw_pack.get(key)
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            text = str(value).strip()
            if text:
                return text
    return None


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )
