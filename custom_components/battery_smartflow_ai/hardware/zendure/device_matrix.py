"""Single native Zendure model/capability authority for V5."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from types import MappingProxyType

from ...core.models import DeviceProfile, NativeDeviceIdentity, ZendureTransport
from ...device_profiles import DEVICE_PROFILE_MODELS


class VerificationLevel(StrEnum):
    """Evidence level; only VERIFIED may later participate in a write gate."""

    VERIFIED = "verified"
    REFERENCE_ONLY = "reference_only"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"


class CloudCommandProtocol(StrEnum):
    """Wire-level command family used by a model on Zendure Cloud MQTT."""

    PROPERTIES = "properties"
    DEVICE_AUTOMATION_OBJECT = "device_automation_object"
    DEVICE_AUTOMATION_VALUE = "device_automation_value"


SMART_MODE_ALWAYS_ONE_METADATA_KEY = "native_smart_mode_always_one"
SMART_MODE_STANDBY_CONFIRMED_METADATA_KEY = (
    "native_smart_mode_standby_confirmed"
)


@dataclass(frozen=True, slots=True)
class TransportCapability:
    transport: ZendureTransport
    read: VerificationLevel
    write: VerificationLevel
    discovery: VerificationLevel
    notes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CalibrationCapability:
    raw_status: VerificationLevel
    next_due_from_device: VerificationLevel
    notes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ZenSDKHemsDefaults:
    """HEMS defaults compiled into one ZenSDK firmware build."""

    min_soc_pct: float
    max_soc_pct: float
    charge_limit_w: float
    discharge_limit_w: float


@dataclass(frozen=True, slots=True)
class ZenSDKComponentVersion:
    """Component firmware/version entry reported with a ZenSDK snapshot.

    This records the supplied version list and does not assert that a matching
    battery pack is physically connected or installed.
    """

    component: str
    version: str


@dataclass(frozen=True, slots=True)
class ZenSDKConfigSnapshot:
    """Normalized, versioned hardware/config facts from ``zen_sdkconfig``.

    Port counts reflect the firmware profile's ``*_PORT_COUNT`` values, not
    live PV activity or a count of connected battery packs. HEMS defaults are
    kept alongside, but separate from, immutable hardware limits.
    """

    firmware_version: str
    product_model: str
    chip: str
    reported_component_versions: tuple[ZenSDKComponentVersion, ...]
    pv_port_count: int
    pv_port_max: int
    offgrid_port_count: int
    offgrid_port_max: int
    max_ac_charge_w: float
    max_discharge_w: float
    min_output_w: float
    rs485_present: bool
    rs485_protocol: str | None
    ethernet_present: bool
    hems_defaults: ZenSDKHemsDefaults


@dataclass(frozen=True, slots=True)
class ZendureDeviceMatrixEntry:
    """One exact native-model mapping without duplicating profile limits."""

    profile_key: str
    canonical_model: str
    model_aliases: frozenset[str]
    confirmed_product_ids: frozenset[str]
    transports: Mapping[ZendureTransport, TransportCapability]
    readable_main_properties: frozenset[str]
    readable_pack_properties: frozenset[str]
    writable_main_properties: Mapping[str, VerificationLevel]
    writable_main_properties_by_transport: Mapping[
        ZendureTransport, Mapping[str, VerificationLevel]
    ]
    neutral_device_targets: frozenset[str]
    neutral_pack_targets: frozenset[str]
    hems_status: VerificationLevel
    calibration: CalibrationCapability
    cloud_command_protocol: CloudCommandProtocol = CloudCommandProtocol.PROPERTIES
    native_control_approved: bool = False
    smart_mode_standby_value: int = 1
    zensdk_config_snapshots: tuple[ZenSDKConfigSnapshot, ...] = ()

    def __post_init__(self) -> None:
        if self.profile_key not in DEVICE_PROFILE_MODELS:
            raise ValueError("Native matrix references an unknown device profile")
        if self.smart_mode_standby_value not in (0, 1):
            raise ValueError("Smart Mode standby value must be 0 or 1")
        object.__setattr__(self, "transports", MappingProxyType(dict(self.transports)))
        object.__setattr__(
            self,
            "writable_main_properties",
            MappingProxyType(dict(self.writable_main_properties)),
        )
        object.__setattr__(
            self,
            "writable_main_properties_by_transport",
            MappingProxyType(
                {
                    transport: MappingProxyType(dict(properties))
                    for transport, properties in self.writable_main_properties_by_transport.items()
                }
            ),
        )
        object.__setattr__(
            self,
            "zensdk_config_snapshots",
            tuple(self.zensdk_config_snapshots),
        )

    @property
    def profile(self) -> DeviceProfile:
        """Use the established profile as the sole hardware-limit authority."""

        return DEVICE_PROFILE_MODELS[self.profile_key]

    def transport(self, value: ZendureTransport) -> TransportCapability:
        return self.transports.get(
            value,
            TransportCapability(
                value,
                VerificationLevel.UNSUPPORTED,
                VerificationLevel.UNSUPPORTED,
                VerificationLevel.UNSUPPORTED,
            ),
        )

    def property_write_level(
        self, transport: ZendureTransport, property_name: str
    ) -> VerificationLevel:
        """Return evidence for one property on one exact transport."""

        return self.writable_main_properties_by_transport.get(transport, {}).get(
            property_name, VerificationLevel.UNSUPPORTED
        )

    def smart_mode_for_setpoint(
        self, active_w: int, metadata: Mapping[str, object]
    ) -> int:
        """Select temporary or model-specific standby Smart Mode safely.

        Models use persistent Smart Mode 1 by default. An explicit user
        preference may retain that mode at idle or opt into the model-specific
        standby value after the runtime confirms sustained zero setpoints.
        A transient stop at a charge/discharge reversal remains in mode 1.
        """

        if (
            active_w > 0
            or metadata.get(SMART_MODE_ALWAYS_ONE_METADATA_KEY) is True
        ):
            return 1
        if self.smart_mode_standby_value == 0:
            return (
                0
                if metadata.get(SMART_MODE_STANDBY_CONFIRMED_METADATA_KEY) is True
                else 1
            )
        offgrid_power = metadata.get("native_offgrid_power_w")
        if offgrid_power is None:
            return 1
        if isinstance(offgrid_power, bool):
            raise ValueError("invalid_offgrid_power")
        try:
            return (
                1
                if float(offgrid_power) > 0
                else self.smart_mode_standby_value
            )
        except (TypeError, ValueError) as error:
            raise ValueError("invalid_offgrid_power") from error


_COMMON_MAIN_READS = frozenset(
    {
        "electricLevel",
        "outputPackPower",
        "packInputPower",
        "gridInputPower",
        "outputHomePower",
        "solarInputPower",
        "gridOffPower",
        "acMode",
        "inputLimit",
        "outputLimit",
        "chargeMaxLimit",
        "inverseMaxPower",
        "minSoc",
        "socSet",
        "smartMode",
        "hemsState",
        "faultLevel",
        "heatState",
        "hyperTmp",
        "BatVolt",
        "masterSoftVersion",
    }
)
_COMMON_PACK_READS = frozenset(
    {
        "packType",
        "softVersion",
        "socLevel",
        "power",
        "totalVol",
        "batcur",
        "minVol",
        "maxVol",
        "maxTemp",
        "state",
        "faultLevel",
        "heatState",
    }
)
_REFERENCE_WRITES = {
    "smartMode": VerificationLevel.REFERENCE_ONLY,
    "acMode": VerificationLevel.REFERENCE_ONLY,
    "inputLimit": VerificationLevel.REFERENCE_ONLY,
    "outputLimit": VerificationLevel.REFERENCE_ONLY,
    "minSoc": VerificationLevel.REFERENCE_ONLY,
    "socSet": VerificationLevel.REFERENCE_ONLY,
}
_COMMON_DEVICE_TARGETS = frozenset(
    {
        "soc_pct",
        "charge_power_w",
        "discharge_power_w",
        "ac_input_power_w",
        "ac_output_power_w",
        "pv_power_w",
        "offgrid_power_w",
        "mode",
        "input_limit_w",
        "output_limit_w",
        "configured_charge_limit_w",
        "configured_discharge_limit_w",
        "min_soc_pct",
        "max_soc_pct",
        "hems_active",
        "fault_code",
        "protection_active",
        "heating_active",
        "temperature_c",
        "battery_voltage_v",
        "firmware",
    }
)
_COMMON_PACK_TARGETS = frozenset(
    {
        "pack_type",
        "firmware",
        "soc_pct",
        "charge_power_w",
        "discharge_power_w",
        "voltage_v",
        "current_a",
        "cell_min_v",
        "cell_max_v",
        "temperature_c",
        "state_code",
        "fault_code",
        "protection_active",
        "heating_active",
    }
)


def _normalize_model(value: str) -> str:
    return re.sub(r"[^a-z0-9+]", "", value.casefold())


def _transport_matrix() -> Mapping[ZendureTransport, TransportCapability]:
    """Return evidence for the four initial current-generation models."""

    return {
        ZendureTransport.CLOUD_MQTT: TransportCapability(
            ZendureTransport.CLOUD_MQTT,
            VerificationLevel.VERIFIED,
            VerificationLevel.VERIFIED,
            VerificationLevel.VERIFIED,
            ("Typed properties/write mapping implemented in issue #335",),
        ),
        ZendureTransport.ZENSDK: TransportCapability(
            ZendureTransport.ZENSDK,
            VerificationLevel.REFERENCE_ONLY,
            VerificationLevel.REFERENCE_ONLY,
            VerificationLevel.REFERENCE_ONLY,
            ("Implementation and real-device verification follow in #340-#342",),
        ),
        ZendureTransport.LOCAL_MQTT: TransportCapability(
            ZendureTransport.LOCAL_MQTT,
            VerificationLevel.UNKNOWN,
            VerificationLevel.UNKNOWN,
            VerificationLevel.UNKNOWN,
            ("Do not infer Local MQTT support from Cloud MQTT compatibility",),
        ),
    }


def _entry(
    profile_key: str,
    canonical_model: str,
    *aliases: str,
    product_ids: tuple[str, ...] = (),
    cloud_command_protocol: CloudCommandProtocol = CloudCommandProtocol.PROPERTIES,
    zensdk_verified: bool = False,
    local_mqtt_verified: bool = False,
    local_mqtt_input_verified: bool = True,
    smart_mode_standby_value: int = 1,
    zensdk_config_snapshots: tuple[ZenSDKConfigSnapshot, ...] = (),
) -> ZendureDeviceMatrixEntry:
    transports = dict(_transport_matrix())
    writes = dict(_REFERENCE_WRITES)
    transport_writes = {
        ZendureTransport.CLOUD_MQTT: {
            property_name: VerificationLevel.VERIFIED
            for property_name in writes
        },
        ZendureTransport.ZENSDK: dict(_REFERENCE_WRITES),
        ZendureTransport.LOCAL_MQTT: {
            property_name: VerificationLevel.UNKNOWN for property_name in writes
        },
    }
    if zensdk_verified:
        transports[ZendureTransport.ZENSDK] = TransportCapability(
            ZendureTransport.ZENSDK,
            VerificationLevel.VERIFIED,
            VerificationLevel.VERIFIED,
            VerificationLevel.REFERENCE_ONLY,
            (
                "ZendureZenSdk directional command contract verified from the "
                "shared implementation and matching field payloads",
            ),
        )
        for property_name in ("smartMode", "acMode", "inputLimit", "outputLimit"):
            writes[property_name] = VerificationLevel.VERIFIED
            transport_writes[ZendureTransport.ZENSDK][property_name] = (
                VerificationLevel.VERIFIED
            )
        # Zendure-HA implements this documented property as a direct select;
        # ZenSDK reports expose the same numeric field for native readback.
        writes["gridOffMode"] = VerificationLevel.VERIFIED
        transport_writes[ZendureTransport.ZENSDK]["gridOffMode"] = (
            VerificationLevel.VERIFIED
        )
    if local_mqtt_verified:
        transports[ZendureTransport.ZENSDK] = TransportCapability(
            ZendureTransport.ZENSDK,
            VerificationLevel.UNSUPPORTED,
            VerificationLevel.UNSUPPORTED,
            VerificationLevel.UNSUPPORTED,
            ("Zendure-HA classifies this model family as ZendureLegacy",),
        )
        transports[ZendureTransport.LOCAL_MQTT] = TransportCapability(
            ZendureTransport.LOCAL_MQTT,
            VerificationLevel.VERIFIED,
            VerificationLevel.VERIFIED,
            VerificationLevel.REFERENCE_ONLY,
            (
                "Zendure-HA legacy Local MQTT report and deviceAutomation "
                "mapping verified by reference",
            ),
        )
        local_properties = ["acMode", "outputLimit"]
        if local_mqtt_input_verified:
            local_properties.append("inputLimit")
        for property_name in local_properties:
            writes[property_name] = VerificationLevel.VERIFIED
            transport_writes[ZendureTransport.LOCAL_MQTT][property_name] = (
                VerificationLevel.VERIFIED
            )
    return ZendureDeviceMatrixEntry(
        profile_key=profile_key,
        canonical_model=canonical_model,
        model_aliases=frozenset(
            _normalize_model(value) for value in (canonical_model, *aliases)
        ),
        confirmed_product_ids=frozenset(product_ids),
        transports=transports,
        readable_main_properties=_COMMON_MAIN_READS,
        readable_pack_properties=_COMMON_PACK_READS,
        writable_main_properties=writes,
        writable_main_properties_by_transport=transport_writes,
        neutral_device_targets=_COMMON_DEVICE_TARGETS,
        neutral_pack_targets=_COMMON_PACK_TARGETS,
        hems_status=VerificationLevel.REFERENCE_ONLY,
        calibration=CalibrationCapability(
            raw_status=VerificationLevel.REFERENCE_ONLY,
            next_due_from_device=VerificationLevel.UNKNOWN,
            notes=(
                "socStatus/batCalTime require field interpretation",
                "Zendure-HA nextCalibration is derived, not a device due date",
            ),
        ),
        cloud_command_protocol=cloud_command_protocol,
        native_control_approved=True,
        smart_mode_standby_value=smart_mode_standby_value,
        zensdk_config_snapshots=zensdk_config_snapshots,
    )


_HEMS_DEFAULTS_FW_3_0_25 = ZenSDKHemsDefaults(
    min_soc_pct=5.0,
    max_soc_pct=100.0,
    charge_limit_w=800.0,
    discharge_limit_w=800.0,
)

_HEMS_DEFAULTS_FW_3_0_21 = ZenSDKHemsDefaults(
    min_soc_pct=5.0,
    max_soc_pct=100.0,
    charge_limit_w=800.0,
    discharge_limit_w=800.0,
)

_SF2400AC_ZENSDK_SNAPSHOT = ZenSDKConfigSnapshot(
    firmware_version="3.0.25",
    product_model="solarFlow2400AC",
    chip="esp32c3",
    reported_component_versions=(),
    pv_port_count=0,
    pv_port_max=4,
    offgrid_port_count=1,
    offgrid_port_max=2,
    max_ac_charge_w=2400.0,
    max_discharge_w=2400.0,
    min_output_w=50.0,
    rs485_present=False,
    rs485_protocol=None,
    ethernet_present=False,
    hems_defaults=_HEMS_DEFAULTS_FW_3_0_25,
)

_SF2400PRO_ZENSDK_SNAPSHOT = ZenSDKConfigSnapshot(
    firmware_version="3.0.25",
    product_model="solarFlow2400Pro",
    chip="esp32c3",
    reported_component_versions=(
        ZenSDKComponentVersion("MASTER", "1.0.45"),
        ZenSDKComponentVersion("AC", "1.0.35"),
        ZenSDKComponentVersion("BMS_AB2000", "1.1.2"),
        ZenSDKComponentVersion("MPPT", "1.1.5"),
        ZenSDKComponentVersion("BMS_AB2400Pro", "1.1.3"),
        ZenSDKComponentVersion("BMS_AB3000L", "1.1.3"),
        ZenSDKComponentVersion("ESP32", "3.0.25"),
    ),
    pv_port_count=4,
    pv_port_max=4,
    offgrid_port_count=1,
    offgrid_port_max=2,
    max_ac_charge_w=2400.0,
    max_discharge_w=2400.0,
    min_output_w=50.0,
    rs485_present=True,
    rs485_protocol="TLV",
    ethernet_present=False,
    hems_defaults=_HEMS_DEFAULTS_FW_3_0_25,
)

_SF2400PRO_ZENSDK_SNAPSHOT_2 = replace(
    _SF2400PRO_ZENSDK_SNAPSHOT,
    reported_component_versions=(
        ZenSDKComponentVersion("MASTER", "1.0.45"),
        ZenSDKComponentVersion("AC", "1.0.35"),
        ZenSDKComponentVersion("BMS_AB2000", "1.1.2"),
        ZenSDKComponentVersion("MPPT", "1.1.5"),
        ZenSDKComponentVersion("BMS_AB2400Pro", "1.1.3"),
        ZenSDKComponentVersion("ESP32", "3.0.25"),
    ),
)

_SF2400ACPLUS_ZENSDK_SNAPSHOT = ZenSDKConfigSnapshot(
    firmware_version="3.0.25",
    product_model="solarFlow2400AC+",
    chip="esp32c3",
    reported_component_versions=(
        ZenSDKComponentVersion("MASTER", "1.0.45"),
        ZenSDKComponentVersion("AC", "1.0.35"),
        ZenSDKComponentVersion("BMS_AB2400Pro", "1.1.3"),
        ZenSDKComponentVersion("BMS_AB3000L", "1.1.3"),
        ZenSDKComponentVersion("ESP32", "3.0.25"),
    ),
    pv_port_count=0,
    pv_port_max=4,
    offgrid_port_count=1,
    offgrid_port_max=2,
    max_ac_charge_w=2400.0,
    max_discharge_w=2400.0,
    min_output_w=50.0,
    rs485_present=True,
    rs485_protocol="TLV",
    ethernet_present=False,
    hems_defaults=_HEMS_DEFAULTS_FW_3_0_25,
)

_SF800PRO_ZENSDK_SNAPSHOT = ZenSDKConfigSnapshot(
    firmware_version="3.0.25",
    product_model="solarFlow800Pro",
    chip="esp32c3",
    reported_component_versions=(
        ZenSDKComponentVersion("MASTER", "2.0.21"),
        ZenSDKComponentVersion("AC", "1.1.39"),
        ZenSDKComponentVersion("BMS_AB2000", "1.1.2"),
        ZenSDKComponentVersion("MPPT", "1.1.12"),
        ZenSDKComponentVersion("ESP32", "3.0.25"),
    ),
    pv_port_count=4,
    pv_port_max=4,
    offgrid_port_count=1,
    offgrid_port_max=2,
    max_ac_charge_w=1000.0,
    max_discharge_w=800.0,
    min_output_w=30.0,
    rs485_present=False,
    rs485_protocol=None,
    ethernet_present=False,
    hems_defaults=_HEMS_DEFAULTS_FW_3_0_25,
)

_SF800PLUS_ZENSDK_SNAPSHOT = ZenSDKConfigSnapshot(
    firmware_version="3.0.21",
    product_model="solarFlow800Plus",
    chip="esp32c3",
    reported_component_versions=(),
    pv_port_count=2,
    pv_port_max=4,
    offgrid_port_count=0,
    offgrid_port_max=2,
    max_ac_charge_w=1000.0,
    max_discharge_w=800.0,
    min_output_w=30.0,
    rs485_present=False,
    rs485_protocol=None,
    ethernet_present=False,
    hems_defaults=_HEMS_DEFAULTS_FW_3_0_21,
)


ZENDURE_DEVICE_MATRIX: Mapping[str, ZendureDeviceMatrixEntry] = MappingProxyType(
    {
        entry.profile_key: entry
        for entry in (
            _entry(
                "SF2400AC",
                "SolarFlow 2400 AC",
                "solarFlow2400AC",
                "SF2400AC",
                product_ids=("BC8B7F",),
                zensdk_verified=True,
                # Field reports describe residual output on this model unless
                # the persistent-storage stop mode is used.
                smart_mode_standby_value=0,
                zensdk_config_snapshots=(_SF2400AC_ZENSDK_SNAPSHOT,),
            ),
            _entry(
                "SF4000MixPro",
                "SolarFlow 4000 Mix Pro",
                "SolarFlow 4000 MIX Pro",
                "solarFlow4000MixPro",
                "SF4000MixPro",
                zensdk_verified=True,
            ),
            _entry(
                "SF2400Pro",
                "SolarFlow 2400 Pro",
                "solarFlow2400Pro",
                "SF2400Pro",
                zensdk_verified=True,
                zensdk_config_snapshots=(
                    _SF2400PRO_ZENSDK_SNAPSHOT,
                    _SF2400PRO_ZENSDK_SNAPSHOT_2,
                ),
            ),
            _entry(
                "SF2400AC+",
                "SolarFlow 2400 AC+",
                "solarFlow2400AC+",
                "SF2400AC+",
                zensdk_verified=True,
                zensdk_config_snapshots=(_SF2400ACPLUS_ZENSDK_SNAPSHOT,),
            ),
            _entry(
                "SF1600AC",
                "SolarFlow 1600 AC+",
                "SF1600AC",
                "solarFlow1600AC+",
                "SF1600AC+",
                zensdk_verified=True,
            ),
            _entry(
                "SF800",
                "SolarFlow 800",
                "solarFlow800",
                "SF800",
                product_ids=("a4ss5P",),
                zensdk_verified=True,
            ),
            _entry(
                "SF800Plus",
                "SolarFlow 800 Plus",
                "solarFlow800Plus",
                "SF800Plus",
                zensdk_verified=True,
                zensdk_config_snapshots=(_SF800PLUS_ZENSDK_SNAPSHOT,),
            ),
            _entry(
                "SF800Pro",
                "SolarFlow 800 Pro",
                "solarFlow800Pro",
                "SF800Pro",
                product_ids=("R3mn8U",),
                zensdk_verified=True,
                zensdk_config_snapshots=(_SF800PRO_ZENSDK_SNAPSHOT,),
            ),
            _entry(
                "SF800Pro2",
                "SolarFlow 800 Pro 2",
                "SolarFlow 800 Pro2",
                "solarFlow800Pro2",
                "SF800Pro2",
                zensdk_verified=True,
            ),
            _entry(
                "Hyper 2000",
                "Hyper 2000",
                "Hyper2000",
                cloud_command_protocol=CloudCommandProtocol.DEVICE_AUTOMATION_OBJECT,
                local_mqtt_verified=True,
            ),
            _entry(
                "HUB 2000",
                "SolarFlow Hub 2000",
                "SolarFlow Hub2000",
                "Hub 2000",
                "Hub2000",
                cloud_command_protocol=CloudCommandProtocol.DEVICE_AUTOMATION_VALUE,
                local_mqtt_verified=True,
                local_mqtt_input_verified=False,
            ),
            _entry(
                "ACE 1500",
                "Zendure ACE 1500",
                "ACE1500",
                cloud_command_protocol=CloudCommandProtocol.DEVICE_AUTOMATION_OBJECT,
                local_mqtt_verified=True,
            ),
        )
    }
)

_BY_MODEL = {
    alias: entry
    for entry in ZENDURE_DEVICE_MATRIX.values()
    for alias in entry.model_aliases
}
_BY_PRODUCT_ID = {
    product_id: entry
    for entry in ZENDURE_DEVICE_MATRIX.values()
    for product_id in entry.confirmed_product_ids
}


def resolve_zendure_device(
    identity: NativeDeviceIdentity,
) -> ZendureDeviceMatrixEntry | None:
    """Resolve only exact evidence; conflicting identity remains unsupported."""

    by_model = (
        _BY_MODEL.get(_normalize_model(identity.product_model))
        if identity.product_model
        else None
    )
    by_product = (
        _BY_PRODUCT_ID.get(identity.product_id)
        if identity.product_id
        else None
    )
    if by_model is not None and by_product is not None and by_model is not by_product:
        return None
    return by_product or by_model


def preferred_local_transport(
    identity: NativeDeviceIdentity,
) -> ZendureTransport | None:
    """Return the model family's local path without user transport choice."""

    entry = resolve_zendure_device(identity)
    if entry is None:
        return None
    for transport in (ZendureTransport.ZENSDK, ZendureTransport.LOCAL_MQTT):
        capability = entry.transport(transport)
        if capability.read in {
            VerificationLevel.VERIFIED,
            VerificationLevel.REFERENCE_ONLY,
        }:
            return transport
    return None
