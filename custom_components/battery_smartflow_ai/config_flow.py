from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any
from uuid import uuid4

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector

from .battery_groups import (
    GROUP_CONTROL_AGGREGATE,
    GROUP_CONTROL_PHASE,
    PHASE_SOURCE_HA,
    PHASE_SOURCE_KSEM,
    PHASE_SOURCE_SHELLY,
    DEFAULT_GROUP_OBJECTIVE,
    DEFAULT_PEAK_IMPORT_LIMIT_W,
    DEFAULT_UPS_CHARGE_TARGET_SOC_PCT,
    DEFAULT_UPS_RESERVE_SOC_PCT,
    GROUP_OBJECTIVES,
    migrate_single_device_group,
    remove_group,
    save_group,
)
from .const import (
    SETTING_DISCHARGE_GRID_TARGET_W,
    CONF_AC_MODE_ENTITY,
    CONF_ADDITIONAL_BATTERY_CHARGE_ENTITY,
    CONF_ADDITIONAL_BATTERY_DISCHARGE_ENTITY,
    CONF_BATTERY_AC_POWER_ENTITY,
    CONF_BATTERY_GROUPS,
    CONF_CELL_VOLTAGE_PROTECTION_ENABLED,
    CONF_ADAPTIVE_CELL_PROTECTION,
    CONF_CELL_NOTICE_INTERVAL_MIN,
    CONF_CELL_NOTICE_HA_NOTIFICATIONS,
    CONF_CELL_IDLE_MONITORING,
    CONF_CELL_IDLE_WARNING_V,
    CONF_CELL_IDLE_CRITICAL_V,
    CONF_DEVICE_PROFILE,
    CONF_DYNAMIC_FEED_IN_PRICE_ENTITY,
    CONF_ELECTRICAL_TOPOLOGY,
    CONF_ENERGY_SCOPES,
    CONF_EXTERNAL_COOLING,
    CONF_EXTERNAL_COOLING_FAN_ENTITY,
    # V3.5.0
    CONF_EXPERT_MODE_ENABLED,
    CONF_FEED_IN_TARIFF,
    CONF_PHASE_EXPORT_BUFFER_W,
    CONF_PHASE_EXPORT_FALLBACK_OUTPUT_W,
    CONF_PHASE_EXPORT_LIMIT_ENTITY,
    CONF_PHASE_EXPORT_LIMIT_W,
    CONF_PHASE_EXPORT_PV_ENTITIES,
    CONF_GRID_EXPORT_ENTITY,
    CONF_GRID_IMPORT_ENTITY,
    CONF_GRID_MODE,
    CONF_GRID_POWER_ENTITY,
    CONF_HEMS_DASHBOARD_ENABLED,
    CONF_INPUT_LIMIT_ENTITY,
    CONF_INSTALLED_PV_WP,
    CONF_NATIVE_PV_ENTITY,
    CONF_NATIVE_ZENDURE_ACTIVE_DEVICE,
    CONF_NATIVE_ZENDURE_ALWAYS_SMART_MODE_1,
    CONF_NATIVE_ZENDURE_APP_TOKEN,
    CONF_NATIVE_ZENDURE_CONTROL_ENABLED,
    CONF_NATIVE_ZENDURE_CONTROL_TRANSPORT,
    CONF_NATIVE_ZENDURE_DEVICE_SETUPS,
    CONF_NATIVE_ZENDURE_LEGACY_PROVISION,
    CONF_NATIVE_ZENDURE_LEGACY_WIFI_PASSWORD,
    CONF_NATIVE_ZENDURE_LEGACY_WIFI_SSID,
    CONF_NATIVE_ZENDURE_LOCAL_MQTT_PASSWORD,
    CONF_NATIVE_ZENDURE_LOCAL_MQTT_PORT,
    CONF_NATIVE_ZENDURE_LOCAL_MQTT_SERVER,
    CONF_NATIVE_ZENDURE_LOCAL_MQTT_USERNAME,
    CONF_NATIVE_ZENDURE_SELECTED_DEVICE,
    CONF_NATIVE_ZENDURE_ZENSDK_IP,
    CONF_NATIVE_ZENDURE_ZENSDK_IP_CLEAR,
    CONF_OFFGRID_MODE_ENTITY,
    CONF_OFFGRID_POWER_ENTITY,
    CONF_OUTPUT_LIMIT_ENTITY,
    CONF_PACK_CAPACITY_KWH,
    CONF_PRICE_EXPORT_ENTITY,
    CONF_PRICE_NOW_ENTITY,
    CONF_PV_ENTITY,
    CONF_PV_FORECAST_CONFIG_ENTRIES,
    CONF_PV_FORECAST_TODAY_ENTITY,
    CONF_PV_FORECAST_TOMORROW_ENTITY,
    CONF_SHELLY_3EM_HOST,
    CONF_SHELLY_3EM_PASSWORD,
    CONF_SHELLY_PRO_3EM_HOST,
    CONF_KSEM_HOST,
    CONF_KSEM_TLS,
    CONF_KSEM_UNIT,
    CONF_SHELLY_PRO_3EM_PASSWORD,
    CONF_SOC_ENTITY,
    CONF_SOC_LIMIT_ENTITY,
    CONF_SURPLUS_LOADS,
    CONF_SURPLUS_LOADS_ENABLED,
    DEFAULT_BATTERY_PACKS,
    DEFAULT_CELL_VOLTAGE_CUTOFF,
    DEFAULT_CELL_VOLTAGE_PROTECTION_ENABLED,
    DEFAULT_CELL_VOLTAGE_RESUME,
    DEFAULT_CELL_VOLTAGE_WARNING,
    DEFAULT_DEVICE_PROFILE,
    DEFAULT_EXPERT_MODE_ENABLED,
    DEFAULT_FEED_IN_TARIFF,
    DEFAULT_PHASE_EXPORT_BUFFER_W,
    DEFAULT_PHASE_EXPORT_FALLBACK_OUTPUT_W,
    DEFAULT_PHASE_EXPORT_LIMIT_W,
    DEFAULT_FULL_CHARGE_MAINTENANCE_ENABLED,
    DEFAULT_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS,
    DEFAULT_INSTALLED_PV_WP,
    DEFAULT_LEARNED_PLANNING_ENABLED,
    DEFAULT_PACK_CAPACITY_KWH,
    DOMAIN,
    GRID_MODE_DIRECT_SHELLY,
    GRID_MODE_KSEM,
    GRID_MODE_NONE,
    GRID_MODE_SHELLY_3EM,
    GRID_MODE_SHELLY_PRO_3EM,
    GRID_MODE_SHELLY_PRO_3EM_MODBUS,
    GRID_MODE_SHELLY_PRO_3EM_OPTIONS,
    GRID_MODE_SINGLE,
    GRID_MODE_SPLIT,
    LOWEST_CELL_VOLTAGE_CONFIG_KEYS,
    SETTING_BATTERY_PACKS,
    SETTING_CELL_VOLTAGE_CUTOFF,
    SETTING_CELL_VOLTAGE_RESUME,
    SETTING_CELL_VOLTAGE_WARNING,
    SETTING_COLD_PROTECTION_WAKEUP_50W,
    SETTING_COLD_PROTECTION_WAKEUP_ENABLED,
    SETTING_FULL_CHARGE_MAINTENANCE_ENABLED,
    SETTING_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS,
    SETTING_LEARNED_PLANNING_ENABLED,
)
from .cell_notice_policy import (
    DEFAULT_IDLE_CRITICAL_V,
    DEFAULT_IDLE_WARNING_V,
    DEFAULT_NOTICE_INTERVAL_MIN,
)
from .core.models import ZendureTransport
from .device_profiles import (
    DEVICE_PROFILE_MODELS,
    remove_deprecated_profile_overrides,
)
from .electrical_topology import normalize_electrical_topology, save_electrical_topology
from .phase_export_limit import (
    LIMITED_PHASES,
    normalize_phase_export_limits,
    phase_export_limit_input_error,
)
from .energy_scopes import (
    GRID_MODE_NONE as ENERGY_GRID_MODE_NONE,
)
from .energy_scopes import (
    GRID_MODE_SIGNED as ENERGY_GRID_MODE_SIGNED,
)
from .energy_scopes import (
    GRID_MODE_SPLIT as ENERGY_GRID_MODE_SPLIT,
)
from .energy_scopes import (
    PV_SOURCE_AGGREGATE,
    PV_SOURCE_COMPONENTS,
    normalize_energy_scope_config,
    remove_energy_scope,
    save_energy_scope,
)
from .forecast import async_energy_forecast_sources
from .hardware.kostal_ksem import KsemError, async_read_ksem, validate_ksem_host, validate_ksem_unit
from .hardware.shelly_pro_3em import validate_shelly_host
from .hardware.zendure.ace1500 import (
    ACE1500_DEFAULT_MODE,
    ACE1500_MODE_HUB_PAIRED,
    ACE1500_MODE_KEY,
    ACE1500_MODE_STANDALONE,
    ACE1500_PROFILE_KEY,
)
from .hardware.zendure.cloud import ZendureCloudClient, ZendureCloudError
from .hardware.zendure.device_matrix import (
    VerificationLevel,
    preferred_local_transport,
    resolve_zendure_device,
)
from .hardware.zendure.legacy import (
    async_provision_legacy_device,
    legacy_provisioning_default,
)
from .hardware.zendure.zensdk import normalize_zensdk_ipv4
from .native_config_ui import (
    STORED_APP_TOKEN_MASK,
    native_device_label,
    native_device_summary_line,
    resolve_app_token_input,
)
from .native_offline_bootstrap import cached_local_bootstrap
from .native_device_setup import (
    SETUP_COMPLETE,
    reconcile_device_setups,
    save_device_setup,
    setup_is_complete,
)
from .price_currency import price_input_profile, resolve_price_currency
from .surplus_loads import configured_surplus_loads

EMPTY_ENTITY_VALUES = {
    "",
    "none",
    "null",
    "unknown",
    "unavailable",
}


def _shelly_grid_keys(grid_mode: str) -> tuple[str | None, str | None]:
    """Return the config keys for the selected locally polled Shelly model."""

    if grid_mode in GRID_MODE_SHELLY_PRO_3EM_OPTIONS:
        return CONF_SHELLY_PRO_3EM_HOST, CONF_SHELLY_PRO_3EM_PASSWORD
    if grid_mode == GRID_MODE_SHELLY_3EM:
        return CONF_SHELLY_3EM_HOST, CONF_SHELLY_3EM_PASSWORD
    return None, None


def _ksem_schema(current: dict[str, Any], *, required_host: bool = True) -> dict:
    """Connection fields shared by the entry and group setup."""
    return {
        (vol.Required if required_host else vol.Optional)(
            CONF_KSEM_HOST, default=current.get(CONF_KSEM_HOST, "")
        ): selector.TextSelector(),
        vol.Optional(CONF_KSEM_TLS, default=current.get(CONF_KSEM_TLS, False)): selector.BooleanSelector(),
        vol.Optional(CONF_KSEM_UNIT, default=current.get(CONF_KSEM_UNIT, 1)): selector.NumberSelector(
            selector.NumberSelectorConfig(min=1, max=247, step=1, mode=selector.NumberSelectorMode.BOX)
        ),
        vol.Optional("ksem_test", default=False): selector.BooleanSelector(),
    }


async def _validate_ksem_input(data: dict[str, Any]) -> str | None:
    """Normalize settings and optionally perform a read-only connection test."""
    try:
        data[CONF_KSEM_HOST] = validate_ksem_host(data.get(CONF_KSEM_HOST, ""))
        raw_unit = data.get(CONF_KSEM_UNIT, 1)
        if isinstance(raw_unit, bool) or float(raw_unit) != int(raw_unit):
            raise ValueError
        data[CONF_KSEM_UNIT] = validate_ksem_unit(int(raw_unit))
        data[CONF_KSEM_TLS] = data.get(CONF_KSEM_TLS) is True
    except (TypeError, ValueError, OverflowError):
        return "invalid_ksem_settings"
    if data.pop("ksem_test", False):
        try:
            await async_read_ksem(host=data[CONF_KSEM_HOST], tls=data[CONF_KSEM_TLS], unit=data[CONF_KSEM_UNIT])
        except KsemError as err:
            return "ksem_tls_failed" if str(err) == "tls_verification_failed" else "ksem_connection_failed"
    return None


def _native_transport_options(identity) -> tuple[ZendureTransport, ...]:
    """Expose Cloud plus only the verified local path for one model."""

    local = preferred_local_transport(identity)
    return (
        (ZendureTransport.CLOUD_MQTT, local)
        if local is not None
        else (ZendureTransport.CLOUD_MQTT,)
    )


def _requested_native_transport(user_input, identity) -> ZendureTransport:
    """Parse an explicit choice; new setups start safely on Cloud."""

    raw = user_input.get(
        CONF_NATIVE_ZENDURE_CONTROL_TRANSPORT,
        ZendureTransport.CLOUD_MQTT.value,
    )
    try:
        return ZendureTransport(str(raw))
    except ValueError:
        return ZendureTransport.CLOUD_MQTT


def _normalize_phase_export_limit(data: dict[str, Any]) -> None:
    """Normalize the optional per-phase export limit fields in place."""

    data[CONF_PHASE_EXPORT_LIMIT_W] = max(
        0.0,
        _normalize_optional_float(
            data.get(CONF_PHASE_EXPORT_LIMIT_W), DEFAULT_PHASE_EXPORT_LIMIT_W
        ),
    )
    data[CONF_PHASE_EXPORT_BUFFER_W] = max(
        0.0,
        _normalize_optional_float(
            data.get(CONF_PHASE_EXPORT_BUFFER_W), DEFAULT_PHASE_EXPORT_BUFFER_W
        ),
    )
    data[CONF_PHASE_EXPORT_FALLBACK_OUTPUT_W] = max(
        0.0,
        _normalize_optional_float(
            data.get(CONF_PHASE_EXPORT_FALLBACK_OUTPUT_W),
            DEFAULT_PHASE_EXPORT_FALLBACK_OUTPUT_W,
        ),
    )
    raw_pv_entities = data.get(CONF_PHASE_EXPORT_PV_ENTITIES)
    if isinstance(raw_pv_entities, str):
        raw_pv_entities = [raw_pv_entities]
    if not isinstance(raw_pv_entities, (list, tuple, set)):
        raw_pv_entities = []
    data[CONF_PHASE_EXPORT_PV_ENTITIES] = list(
        dict.fromkeys(
            str(entity_id).strip()
            for entity_id in raw_pv_entities
            if entity_id and str(entity_id).strip()
        )
    )


def _phase_export_limit_error(
    hass, *, power_entity, limit_w, buffer_w, grid_entities=()
) -> str | None:
    """Check a phase export limit against the selected sensors."""

    state = hass.states.get(str(power_entity)) if power_entity else None
    return phase_export_limit_input_error(
        power_entity=power_entity,
        limit_w=limit_w,
        buffer_w=buffer_w,
        grid_entities=grid_entities,
        unit=state.attributes.get("unit_of_measurement") if state else None,
    )


def _entry_phase_export_limit_error(hass, data: dict[str, Any]) -> str | None:
    return _phase_export_limit_error(
        hass,
        power_entity=data.get(CONF_PHASE_EXPORT_LIMIT_ENTITY),
        limit_w=data.get(CONF_PHASE_EXPORT_LIMIT_W),
        buffer_w=data.get(CONF_PHASE_EXPORT_BUFFER_W),
        grid_entities=(
            data.get(CONF_GRID_POWER_ENTITY),
            data.get(CONF_GRID_IMPORT_ENTITY),
            data.get(CONF_GRID_EXPORT_ENTITY),
        ),
    )


OPTIONAL_ENTITY_KEYS = (
    CONF_NATIVE_PV_ENTITY,
    CONF_PRICE_EXPORT_ENTITY,
    CONF_PRICE_NOW_ENTITY,
    CONF_DYNAMIC_FEED_IN_PRICE_ENTITY,
    CONF_PHASE_EXPORT_LIMIT_ENTITY,
    CONF_SOC_LIMIT_ENTITY,
    CONF_ADDITIONAL_BATTERY_CHARGE_ENTITY,
    CONF_ADDITIONAL_BATTERY_DISCHARGE_ENTITY,
    CONF_OFFGRID_POWER_ENTITY,
    CONF_OFFGRID_MODE_ENTITY,
    CONF_PV_FORECAST_TODAY_ENTITY,
    CONF_PV_FORECAST_TOMORROW_ENTITY,
)

# These belonged to the V5 single-device/Z-HA control model. Native V6 obtains
# battery state and sends commands through its per-system device adapter.
# Additional-battery signals remain external inputs shared across both paths.
LEGACY_BATTERY_ENTITY_KEYS = (
    CONF_SOC_ENTITY,
    CONF_SOC_LIMIT_ENTITY,
    CONF_PACK_CAPACITY_KWH,
    CONF_BATTERY_AC_POWER_ENTITY,
    CONF_NATIVE_PV_ENTITY,
    CONF_AC_MODE_ENTITY,
    CONF_INPUT_LIMIT_ENTITY,
    CONF_OUTPUT_LIMIT_ENTITY,
    CONF_OFFGRID_POWER_ENTITY,
    CONF_OFFGRID_MODE_ENTITY,
)


def _normalize_optional_entity(value: Any) -> str | None:
    """Normalize optional entity values stored by older config flows.

    Older entries may contain string values like "None". Those are truthy,
    but invalid as EntitySelector defaults.
    """

    if value is None:
        return None

    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned.lower() in EMPTY_ENTITY_VALUES:
            return None
        return cleaned

    return None


def _cleanup_optional_entities(data: dict[str, Any]) -> None:
    """Remove empty/invalid optional entity placeholders in-place."""

    for key in OPTIONAL_ENTITY_KEYS:
        value = _normalize_optional_entity(data.get(key))
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value


def _normalize_forecast_entries(value: Any) -> list[str]:
    """Normalize the multi-select value and remove duplicate entry IDs."""

    if not isinstance(value, (list, tuple, set)):
        return []
    return list(dict.fromkeys(str(item) for item in value if str(item).strip()))


def _apply_forecast_selection(data: dict[str, Any]) -> None:
    """Prefer Energy forecast entries while retaining untouched legacy data."""

    if CONF_PV_FORECAST_CONFIG_ENTRIES not in data:
        return
    selected = _normalize_forecast_entries(data[CONF_PV_FORECAST_CONFIG_ENTRIES])
    if selected:
        data[CONF_PV_FORECAST_CONFIG_ENTRIES] = selected
    else:
        data.pop(CONF_PV_FORECAST_CONFIG_ENTRIES, None)
    data.pop(CONF_PV_FORECAST_TODAY_ENTITY, None)
    data.pop(CONF_PV_FORECAST_TOMORROW_ENTITY, None)
            
            
def _normalize_optional_float(value: Any, default: float = 0.0) -> float:
    """Normalize optional numeric config values.

    Accepts stored floats, ints and strings. Strings with comma decimal
    separators are accepted for resilience, although Home Assistant number
    selectors normally submit dot decimals.
    """

    try:
        if value is None:
            return float(default)

        if isinstance(value, str):
            value = value.strip().replace(",", ".")
            if value == "" or value.lower() in EMPTY_ENTITY_VALUES:
                return float(default)

        return max(0.0, float(value))
    except Exception:
        return float(default)
        
        
def _validate_feed_in_tariff(value: Any) -> float:
    """Validate feed-in tariff from config/reconfigure forms."""

    return _normalize_optional_float(value, DEFAULT_FEED_IN_TARIFF)


def _validate_native_zensdk_ip(
    user_input: Mapping[str, Any], identity: Any
) -> tuple[str | None, str | None, bool]:
    """Validate a per-device direct ZenSDK IPv4 override from the setup form."""

    raw_ip = str(user_input.get(CONF_NATIVE_ZENDURE_ZENSDK_IP, "")).strip()
    clear_ip = bool(user_input.get(CONF_NATIVE_ZENDURE_ZENSDK_IP_CLEAR, False))
    if raw_ip and clear_ip:
        return "zensdk_ip_clear_conflict", None, False
    if not raw_ip:
        return None, None, clear_ip
    matrix = resolve_zendure_device(identity)
    if (
        matrix is None
        or matrix.transport(ZendureTransport.ZENSDK).read
        is VerificationLevel.UNSUPPORTED
    ):
        return "zensdk_ip_unsupported", None, False
    try:
        return None, normalize_zensdk_ipv4(raw_ip), False
    except ValueError:
        return "invalid_zensdk_ip", None, False


def _update_native_zensdk_ip(
    setup_map: Mapping[str, Any],
    device_id: str,
    address: str | None,
    *,
    clear: bool = False,
    clear_blank: bool = False,
) -> dict[str, Any]:
    """Persist only this device's explicit LAN address in the setup map."""

    result = reconcile_device_setups((), setup_map)
    record = result["devices"].get(device_id)
    if record is None:
        raise ValueError("native_device_not_discovered")
    if clear or (clear_blank and address is None):
        record.pop("zensdk_ip", None)
    elif address is not None:
        record["zensdk_ip"] = address
    return result


class ZendureSmartFlowConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Config flow for Battery SmartFlow AI."""

    VERSION = 7

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        return await self.async_step_native_login(user_input)

    async def async_step_native_login(self, user_input=None):
        """Discover first; native setup never requires entities from another integration."""
        errors = {}
        if user_input is not None:
            existing_options = dict(getattr(self, "_native_options", {}))
            token = resolve_app_token_input(
                user_input.get(CONF_NATIVE_ZENDURE_APP_TOKEN),
                existing_options.get(CONF_NATIVE_ZENDURE_APP_TOKEN),
            )
            try:
                from homeassistant.helpers.aiohttp_client import async_get_clientsession

                session = async_get_clientsession(self.hass)

                async def post_json(url, **kwargs):
                    async with session.post(url, **kwargs) as response:
                        payload = await response.json(content_type=None)

                    class Response:
                        async def json(self):
                            return payload

                    return Response()

                self._native_bootstrap = await ZendureCloudClient(
                    post_json
                ).async_discover(token)
                self._native_options = dict(
                    getattr(self, "_native_options", {})
                )
                self._native_options[CONF_NATIVE_ZENDURE_APP_TOKEN] = token
                self._native_setup_map = reconcile_device_setups(
                    self._native_bootstrap.devices,
                    self._native_options.get(CONF_NATIVE_ZENDURE_DEVICE_SETUPS),
                    legacy_selected_device=self._native_options.get(
                        CONF_NATIVE_ZENDURE_SELECTED_DEVICE
                    ),
                    legacy_transport=self._native_options.get(
                        CONF_NATIVE_ZENDURE_CONTROL_TRANSPORT
                    ),
                )
                if getattr(self, "_native_reconfigure", False):
                    self._native_reconfigure_device_ids = [
                        item.candidate.candidate_id
                        for item in self._native_bootstrap.devices
                        if item.candidate.supported
                    ]
                    self._native_reconfigure_index = 0
                    if not self._native_reconfigure_device_ids:
                        return self.async_show_form(
                            step_id="native_login",
                            errors={"base": "no_supported_devices"},
                            data_schema=vol.Schema(
                                {
                                    vol.Optional(
                                        CONF_NATIVE_ZENDURE_APP_TOKEN,
                                        default=STORED_APP_TOKEN_MASK,
                                    ): selector.TextSelector(
                                        selector.TextSelectorConfig(
                                            type=selector.TextSelectorType.PASSWORD
                                        )
                                    )
                                }
                            ),
                        )
                else:
                    self._native_reconfigure_device_ids = None
                return await self.async_step_native_device()
            except ZendureCloudError as error:
                errors["base"] = error.reason
            except Exception:
                errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id="native_login", errors=errors,
            data_schema=vol.Schema({
                (
                    vol.Optional(
                        CONF_NATIVE_ZENDURE_APP_TOKEN,
                        default=STORED_APP_TOKEN_MASK,
                    )
                    if getattr(self, "_native_reconfigure", False)
                    and getattr(self, "_native_options", {}).get(
                        CONF_NATIVE_ZENDURE_APP_TOKEN
                    )
                    else vol.Required(CONF_NATIVE_ZENDURE_APP_TOKEN)
                ): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
            }),
        )

    async def async_step_native_device(self, user_input=None):
        devices = self._native_bootstrap.devices
        if getattr(self, "_native_setup_map", None) is None:
            self._native_setup_map = reconcile_device_setups(devices)
        if getattr(self, "_native_reconfigure_device_ids", None) is not None:
            pending = (
                self._native_reconfigure_device_ids[
                    self._native_reconfigure_index
                ]
                if self._native_reconfigure_index
                < len(self._native_reconfigure_device_ids)
                else None
            )
        else:
            pending = next(
                (
                    item.candidate.candidate_id
                    for item in devices
                    if item.candidate.supported
                    and self._native_setup_map["devices"].get(
                        item.candidate.candidate_id, {}
                    ).get("setup_status") != SETUP_COMPLETE
                ),
                None,
            )
        errors = {}
        if user_input is not None:
            selected = next(
                (
                    item for item in devices
                    if item.candidate.candidate_id
                    == user_input.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE)
                ),
                None,
            )
            profile = resolve_zendure_device(selected.candidate.identity) if selected else None
            if selected is None:
                errors["base"] = "device_not_found"
            elif (
                pending is not None
                and selected.candidate.candidate_id != pending
            ):
                errors["base"] = "unexpected_device_selection"
            elif profile is None:
                errors["base"] = "unsupported_device"
            else:
                chosen_transport = _requested_native_transport(
                    user_input, selected.candidate.identity
                )
                ip_error, zensdk_ip, clear_zensdk_ip = _validate_native_zensdk_ip(
                    user_input, selected.candidate.identity
                )
                if ip_error is not None:
                    errors["base"] = ip_error
                elif chosen_transport not in _native_transport_options(
                    selected.candidate.identity
                ):
                    errors["base"] = "unsupported_transport"
                elif (
                    chosen_transport is ZendureTransport.LOCAL_MQTT
                    and not str(user_input.get(
                        CONF_NATIVE_ZENDURE_LOCAL_MQTT_SERVER, ""
                    )).strip()
                ):
                    errors["base"] = "local_mqtt_required"
                elif (
                    profile.profile_key == ACE1500_PROFILE_KEY
                    and user_input.get(
                        ACE1500_MODE_KEY, ACE1500_DEFAULT_MODE
                    ) not in {
                        ACE1500_MODE_HUB_PAIRED,
                        ACE1500_MODE_STANDALONE,
                    }
                ):
                    errors["base"] = "invalid_ace1500_mode"
                else:
                    if (
                        chosen_transport is ZendureTransport.LOCAL_MQTT
                        and bool(user_input.get(
                            CONF_NATIVE_ZENDURE_LEGACY_PROVISION, False
                        ))
                    ):
                        local_port = int(user_input.get(
                            CONF_NATIVE_ZENDURE_LOCAL_MQTT_PORT, 1883
                        ))
                        wifi_ssid = str(user_input.get(
                            CONF_NATIVE_ZENDURE_LEGACY_WIFI_SSID, ""
                        )).strip()
                        wifi_password = resolve_app_token_input(
                            user_input.get(
                                CONF_NATIVE_ZENDURE_LEGACY_WIFI_PASSWORD
                            ),
                            self._native_options.get(
                                CONF_NATIVE_ZENDURE_LEGACY_WIFI_PASSWORD
                            ),
                        )
                        if local_port != 1883:
                            errors["base"] = "legacy_port_required"
                        elif not wifi_ssid or not wifi_password:
                            errors["base"] = "legacy_wifi_required"
                        else:
                            identity = selected.candidate.identity
                            try:
                                if not identity.device_id:
                                    raise ValueError("legacy_device_id_missing")
                                await async_provision_legacy_device(
                                    self.hass,
                                    serial_number=str(
                                        identity.serial_number or ""
                                    ),
                                    display_name=selected.candidate.display_name,
                                    mqtt_server=str(user_input[
                                        CONF_NATIVE_ZENDURE_LOCAL_MQTT_SERVER
                                    ]).strip(),
                                    wifi_ssid=wifi_ssid,
                                    wifi_password=wifi_password,
                                )
                            except Exception as error:
                                reason = str(error) or type(error).__name__
                                errors["base"] = (
                                    reason
                                    if reason in {
                                        "legacy_ble_device_not_found",
                                        "legacy_device_id_missing",
                                    }
                                    else "legacy_provision_failed"
                                )
                    if errors:
                        return self.async_show_form(
                            step_id="native_device",
                            errors=errors,
                            data_schema=ZendureSmartFlowOptionsFlow._native_device_schema(
                                devices,
                                bool(user_input.get(
                                    CONF_NATIVE_ZENDURE_CONTROL_ENABLED,
                                    getattr(self, "_native_options", {}).get(
                                        CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False
                                    ),
                                )),
                                getattr(self, "_native_options", None),
                                target_device_id=pending,
                            ),
                            description_placeholders={
                                "device_summary": ZendureSmartFlowOptionsFlow._native_device_summary(
                                    devices
                                )
                            },
                        )
                    self._native_setup_map = save_device_setup(
                        self._native_setup_map,
                        selected.candidate.candidate_id,
                        chosen_transport.value,
                    )
                    if profile.profile_key == ACE1500_PROFILE_KEY:
                        self._native_setup_map["devices"][
                            selected.candidate.candidate_id
                        ][ACE1500_MODE_KEY] = str(
                            user_input.get(
                                ACE1500_MODE_KEY, ACE1500_DEFAULT_MODE
                            )
                        )
                    self._native_setup_map = _update_native_zensdk_ip(
                        self._native_setup_map,
                        selected.candidate.candidate_id,
                        zensdk_ip,
                        clear=clear_zensdk_ip,
                        clear_blank=True,
                    )
                    active_device_id = self._native_options.get(
                        CONF_NATIVE_ZENDURE_SELECTED_DEVICE
                    )
                    if not active_device_id:
                        active_device_id = selected.candidate.candidate_id
                        self._native_options[
                            CONF_NATIVE_ZENDURE_SELECTED_DEVICE
                        ] = active_device_id
                    # This is an integration-wide permission, so a value
                    # submitted while configuring any device must be retained.
                    self._native_options[
                        CONF_NATIVE_ZENDURE_CONTROL_ENABLED
                    ] = bool(
                        user_input.get(
                            CONF_NATIVE_ZENDURE_CONTROL_ENABLED,
                            self._native_options.get(
                                CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False
                            ),
                        )
                    )
                    if selected.candidate.candidate_id == active_device_id:
                        self._native_options[
                            CONF_NATIVE_ZENDURE_CONTROL_TRANSPORT
                        ] = chosen_transport.value
                    for key in (
                        CONF_NATIVE_ZENDURE_LOCAL_MQTT_SERVER,
                        CONF_NATIVE_ZENDURE_LOCAL_MQTT_PORT,
                        CONF_NATIVE_ZENDURE_LOCAL_MQTT_USERNAME,
                        CONF_NATIVE_ZENDURE_LOCAL_MQTT_PASSWORD,
                        CONF_NATIVE_ZENDURE_LEGACY_WIFI_SSID,
                        CONF_NATIVE_ZENDURE_LEGACY_WIFI_PASSWORD,
                    ):
                        if key in user_input:
                            if key in {
                                CONF_NATIVE_ZENDURE_LOCAL_MQTT_PASSWORD,
                                CONF_NATIVE_ZENDURE_LEGACY_WIFI_PASSWORD,
                            }:
                                self._native_options[key] = resolve_app_token_input(
                                    user_input[key],
                                    self._native_options.get(key),
                                )
                            else:
                                self._native_options[key] = user_input[key]
                    if getattr(self, "_native_reconfigure_device_ids", None) is not None:
                        self._native_reconfigure_index += 1
                        if self._native_reconfigure_index < len(
                            self._native_reconfigure_device_ids
                        ):
                            next_id = self._native_reconfigure_device_ids[
                                self._native_reconfigure_index
                            ]
                            return self.async_show_form(
                                step_id="native_device",
                                data_schema=(
                                    ZendureSmartFlowOptionsFlow._native_device_schema(
                                        devices,
                                        bool(
                                            self._native_options.get(
                                                CONF_NATIVE_ZENDURE_CONTROL_ENABLED,
                                                False,
                                            )
                                        ),
                                        self._native_options,
                                        target_device_id=next_id,
                                    )
                                ),
                                description_placeholders={
                                    "device_summary": (
                                        ZendureSmartFlowOptionsFlow._native_device_summary(
                                            devices
                                        )
                                    )
                                },
                            )
                        self._native_options[
                            CONF_NATIVE_ZENDURE_DEVICE_SETUPS
                        ] = self._native_setup_map
                        entry = self._migration_entry
                        self._user_input["connection_type"] = "native"
                        self._user_input.setdefault(
                            CONF_DEVICE_PROFILE, profile.profile_key
                        )
                        return self.async_update_and_abort(
                            entry,
                            data=self._user_input,
                            options=self._native_options,
                            reason="reconfigure_success",
                        )
                    if setup_is_complete(self._native_setup_map):
                        self._native_options[
                            CONF_NATIVE_ZENDURE_DEVICE_SETUPS
                        ] = self._native_setup_map
                        self._native_options.setdefault(
                            CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False
                        )
                        self._native_options.update({
                            key: value for key, value in user_input.items()
                            if key in {
                                CONF_NATIVE_ZENDURE_LOCAL_MQTT_SERVER,
                                CONF_NATIVE_ZENDURE_LOCAL_MQTT_PORT,
                                CONF_NATIVE_ZENDURE_LOCAL_MQTT_USERNAME,
                                CONF_NATIVE_ZENDURE_LOCAL_MQTT_PASSWORD,
                                CONF_NATIVE_ZENDURE_LEGACY_WIFI_SSID,
                                CONF_NATIVE_ZENDURE_LEGACY_WIFI_PASSWORD,
                            }
                        })
                        self._user_input = dict(
                            getattr(self, "_migration_entry", None).data
                            if getattr(self, "_migration_entry", None) is not None
                            else {}
                        )
                        self._user_input["connection_type"] = "native"
                        self._user_input[CONF_DEVICE_PROFILE] = profile.profile_key
                        return await self.async_step_native_external()
                    next_id = next(
                        item.candidate.candidate_id for item in devices
                        if item.candidate.supported
                        and self._native_setup_map["devices"].get(
                            item.candidate.candidate_id, {}
                        ).get("setup_status") != SETUP_COMPLETE
                    )
                    return self.async_show_form(
                        step_id="native_device",
                        data_schema=ZendureSmartFlowOptionsFlow._native_device_schema(
                            devices,
                            bool(
                                self._native_options.get(
                                    CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False
                                )
                            ),
                            self._native_options,
                            target_device_id=next_id,
                        ),
                        description_placeholders={
                            "device_summary": (
                                ZendureSmartFlowOptionsFlow._native_device_summary(
                                    devices
                                )
                            )
                        },
                    )
        return self.async_show_form(
            step_id="native_device", errors=errors,
            data_schema=ZendureSmartFlowOptionsFlow._native_device_schema(
                devices,
                bool(
                    getattr(self, "_native_options", {}).get(
                        CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False
                    )
                ),
                getattr(self, "_native_options", None),
                target_device_id=pending,
            ),
            description_placeholders={
                "device_summary": (
                    ZendureSmartFlowOptionsFlow._native_device_summary(devices)
                ),
            },
        )

    async def async_step_native_external(self, user_input=None):
        migration_entry = getattr(self, "_migration_entry", None)
        if user_input is not None:
            self._user_input.update(user_input)
            return await self.async_step_grid()
        return self.async_show_form(
            step_id="native_external",
            data_schema=self._base_schema(
                migration_entry,
                native=True,
                forecast_options=await self._forecast_options(),
            ),
        )

    async def async_step_grid(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        grid_mode = self._user_input.get(CONF_GRID_MODE, GRID_MODE_NONE)

        if user_input is not None:
            self._user_input.update(user_input)

            if grid_mode == GRID_MODE_KSEM:
                if error := await _validate_ksem_input(self._user_input):
                    errors["base"] = error
            shelly_host_key, shelly_password_key = _shelly_grid_keys(grid_mode)
            if shelly_host_key:
                try:
                    self._user_input[shelly_host_key] = validate_shelly_host(
                        self._user_input.get(shelly_host_key, "")
                    )
                except ValueError:
                    errors["base"] = "invalid_shelly_host"

            if grid_mode == GRID_MODE_SPLIT:
                if (
                    not user_input.get(CONF_GRID_IMPORT_ENTITY)
                    or not user_input.get(CONF_GRID_EXPORT_ENTITY)
                ):
                    errors["base"] = "grid_split_missing"

            _cleanup_optional_entities(self._user_input)
            _apply_forecast_selection(self._user_input)
            
            self._user_input[CONF_FEED_IN_TARIFF] = _normalize_optional_float(
                self._user_input.get(CONF_FEED_IN_TARIFF),
                DEFAULT_FEED_IN_TARIFF,
            )
            _normalize_phase_export_limit(self._user_input)
            phase_limit_error = _entry_phase_export_limit_error(
                self.hass, self._user_input
            )
            if phase_limit_error and not errors:
                errors["base"] = phase_limit_error

            if grid_mode != GRID_MODE_SINGLE:
                self._user_input.pop(CONF_GRID_POWER_ENTITY, None)

            if grid_mode != GRID_MODE_SPLIT:
                self._user_input.pop(CONF_GRID_IMPORT_ENTITY, None)
                self._user_input.pop(CONF_GRID_EXPORT_ENTITY, None)

            for host_key in (CONF_SHELLY_PRO_3EM_HOST, CONF_SHELLY_3EM_HOST):
                if host_key != shelly_host_key:
                    self._user_input.pop(host_key, None)

            shelly_password = str(self._user_input.pop(shelly_password_key, "") or "").strip() if shelly_password_key else ""
            for password_key in (CONF_SHELLY_PRO_3EM_PASSWORD, CONF_SHELLY_3EM_PASSWORD):
                self._user_input.pop(password_key, None)
            if shelly_password and shelly_password != STORED_APP_TOKEN_MASK:
                self._native_options = getattr(self, "_native_options", {})
                self._native_options[shelly_password_key] = shelly_password

            migration_entry = getattr(self, "_migration_entry", None)
            if not errors and migration_entry is not None:
                # Preserve the config entry identity and non-hardware inputs.
                # Home Assistant state storage is keyed by entry_id, so this
                # also retains learned state and accumulated statistics.
                for key in LEGACY_BATTERY_ENTITY_KEYS:
                    self._user_input.pop(key, None)
                self._user_input["connection_type"] = "native"

                options = dict(migration_entry.options)
                options.update(getattr(self, "_native_options", {}))
                for key in (
                    *LEGACY_BATTERY_ENTITY_KEYS,
                    *LOWEST_CELL_VOLTAGE_CONFIG_KEYS,
                ):
                    options.pop(key, None)
                options.pop(CONF_DEVICE_PROFILE, None)
                return self.async_update_and_abort(
                    migration_entry,
                    data=self._user_input,
                    options=options,
                    reason="reconfigure_success",
                )

            if not errors:
                options = dict(getattr(self, "_native_options", {}))
                # The portal is the primary guided configuration surface for
                # new V6 installations. Existing entries keep their explicit
                # preference when they are reconfigured.
                options.setdefault(CONF_HEMS_DASHBOARD_ENABLED, True)
                return self.async_create_entry(
                    title="Battery SmartFlow AI",
                    data=self._user_input,
                    options=options,
                )

        return self.async_show_form(
            step_id="grid",
            data_schema=self._grid_schema(
                grid_mode, getattr(self, "_migration_entry", None)
            ),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None):
        entry = self._get_reconfigure_entry()

        if entry.data.get("connection_type") != "native":
            # Convert the existing config entry in place so its options and
            # entry-id-backed runtime store survive the move from V5 controls.
            self._migration_entry = entry
            self._native_options = dict(entry.options)
            return await self.async_step_native_login()

        self._migration_entry = entry
        self._native_options = dict(entry.options)
        self._native_reconfigure = True

        if user_input is not None:
            self._user_input = dict(entry.data)
            self._user_input.update(user_input)
            return await self.async_step_reconfigure_grid()

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self._base_schema(
                entry, forecast_options=await self._forecast_options()
            ),
        )

    async def async_step_reconfigure_grid(
        self,
        user_input: dict[str, Any] | None = None,
    ):
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        grid_mode = self._user_input.get(CONF_GRID_MODE, GRID_MODE_NONE)

        if user_input is not None:
            cleaned = dict(self._user_input)
            cleaned.update(user_input)

            if grid_mode == GRID_MODE_KSEM:
                if error := await _validate_ksem_input(cleaned):
                    errors["base"] = error
            else:
                for key in (CONF_KSEM_HOST, CONF_KSEM_TLS, CONF_KSEM_UNIT, "ksem_test"):
                    cleaned.pop(key, None)
            shelly_host_key, shelly_password_key = _shelly_grid_keys(grid_mode)
            if shelly_host_key:
                try:
                    cleaned[shelly_host_key] = validate_shelly_host(
                        cleaned.get(shelly_host_key, "")
                    )
                except ValueError:
                    errors["base"] = "invalid_shelly_host"

            if grid_mode != GRID_MODE_SINGLE:
                cleaned.pop(CONF_GRID_POWER_ENTITY, None)

            if grid_mode != GRID_MODE_SPLIT:
                cleaned.pop(CONF_GRID_IMPORT_ENTITY, None)
                cleaned.pop(CONF_GRID_EXPORT_ENTITY, None)

            for host_key in (CONF_SHELLY_PRO_3EM_HOST, CONF_SHELLY_3EM_HOST):
                if host_key != shelly_host_key:
                    cleaned.pop(host_key, None)

            if grid_mode == GRID_MODE_SPLIT:
                if (
                    not cleaned.get(CONF_GRID_IMPORT_ENTITY)
                    or not cleaned.get(CONF_GRID_EXPORT_ENTITY)
                ):
                    errors["base"] = "grid_split_missing"

            _cleanup_optional_entities(cleaned)
            _apply_forecast_selection(cleaned)

            shelly_password = str(cleaned.pop(shelly_password_key, "") or "").strip() if shelly_password_key else ""
            for password_key in (CONF_SHELLY_PRO_3EM_PASSWORD, CONF_SHELLY_3EM_PASSWORD):
                cleaned.pop(password_key, None)
            options_updates = dict(entry.options)
            for password_key in (CONF_SHELLY_PRO_3EM_PASSWORD, CONF_SHELLY_3EM_PASSWORD):
                if password_key != shelly_password_key or not shelly_password:
                    options_updates.pop(password_key, None)
            if shelly_password_key and shelly_password and shelly_password != STORED_APP_TOKEN_MASK:
                options_updates[shelly_password_key] = shelly_password
            
            cleaned[CONF_FEED_IN_TARIFF] = _normalize_optional_float(
                cleaned.get(CONF_FEED_IN_TARIFF),
                DEFAULT_FEED_IN_TARIFF,
            )
            _normalize_phase_export_limit(cleaned)
            phase_limit_error = _entry_phase_export_limit_error(self.hass, cleaned)
            if phase_limit_error and not errors:
                errors["base"] = phase_limit_error

            if not errors:
                if getattr(self, "_native_reconfigure", False):
                    self._user_input = cleaned
                    self._native_options = dict(entry.options)
                    self._native_options.update(options_updates)
                    return await self.async_step_native_login()
                # The entry update listener reloads the integration after the
                # data/options change, so use the non-reloading flow helper.
                return self.async_update_and_abort(
                    entry,
                    data=cleaned,
                    options=options_updates,
                    reason="reconfigure_success",
                )

        return self.async_show_form(
            step_id="reconfigure_grid",
            data_schema=self._grid_schema(grid_mode, entry),
            errors=errors,
        )

    @staticmethod
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        return ZendureSmartFlowOptionsFlow()

    def _base_schema(
        self,
        entry: config_entries.ConfigEntry | None = None,
        *, native: bool = False,
        forecast_options: list[dict[str, str]] | None = None,
    ) -> vol.Schema:
        def _val(key: str):
            if not entry:
                return None

            value = entry.data.get(key)

            if key in OPTIONAL_ENTITY_KEYS:
                return _normalize_optional_entity(value)

            return value

        schema: dict[Any, Any] = {}
        currency = resolve_price_currency(
            getattr(self.hass.config, "currency", None)
        )
        price_profile = price_input_profile(currency)

        schema[
            vol.Required(
                CONF_DEVICE_PROFILE,
                default=_val(CONF_DEVICE_PROFILE) or DEFAULT_DEVICE_PROFILE,
            )
        ] = selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    {
                        "value": key,
                        "label": DEVICE_PROFILE_MODELS[key].label,
                    }
                    for key in DEVICE_PROFILE_MODELS
                ],
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )

        schema[
            vol.Required(CONF_SOC_ENTITY, default=_val(CONF_SOC_ENTITY))
        ] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor")
        )

        soc_limit_val = _val(CONF_SOC_LIMIT_ENTITY)
        if soc_limit_val:
            schema[
                vol.Optional(CONF_SOC_LIMIT_ENTITY, default=soc_limit_val)
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )
        else:
            schema[
                vol.Optional(CONF_SOC_LIMIT_ENTITY)
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )

        schema[
            vol.Required(
                CONF_PACK_CAPACITY_KWH,
                default=_val(CONF_PACK_CAPACITY_KWH) or DEFAULT_PACK_CAPACITY_KWH,
            )
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0.1,
                max=20.0,
                step=0.01,
                mode=selector.NumberSelectorMode.BOX,
            )
        )

        schema[
            vol.Optional(
                CONF_INSTALLED_PV_WP,
                default=_val(CONF_INSTALLED_PV_WP) or DEFAULT_INSTALLED_PV_WP,
            )
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0,
                max=50000,
                step=10,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="Wp",
            )
        )

        is_native = native or bool(
            entry and entry.data.get("connection_type") == "native"
        )
        if is_native:
            pv_value = _val(CONF_PV_ENTITY)
            pv_entity_key = (
                vol.Optional(CONF_PV_ENTITY, default=pv_value)
                if pv_value
                else vol.Optional(CONF_PV_ENTITY)
            )
        else:
            pv_entity_key = vol.Required(
                CONF_PV_ENTITY, default=_val(CONF_PV_ENTITY)
            )
        schema[pv_entity_key] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor")
        )

        native_pv_val = _val(CONF_NATIVE_PV_ENTITY)
        if native_pv_val:
            schema[
                vol.Optional(CONF_NATIVE_PV_ENTITY, default=native_pv_val)
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )
        else:
            schema[vol.Optional(CONF_NATIVE_PV_ENTITY)] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )
        
        schema[
            vol.Optional(
                CONF_FEED_IN_TARIFF,
                default=_normalize_optional_float(
                    _val(CONF_FEED_IN_TARIFF),
                    DEFAULT_FEED_IN_TARIFF,
                ),
            )
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0.0,
                max=price_profile.maximum,
                step=price_profile.step,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement=currency.price_unit,
            )
        )

        dynamic_feed_in_val = _val(CONF_DYNAMIC_FEED_IN_PRICE_ENTITY)
        if dynamic_feed_in_val:
            schema[
                vol.Optional(
                    CONF_DYNAMIC_FEED_IN_PRICE_ENTITY,
                    default=dynamic_feed_in_val,
                )
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )
        else:
            schema[
                vol.Optional(CONF_DYNAMIC_FEED_IN_PRICE_ENTITY)
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )

        phase_limit_val = _val(CONF_PHASE_EXPORT_LIMIT_ENTITY)
        schema[
            vol.Optional(CONF_PHASE_EXPORT_LIMIT_ENTITY, default=phase_limit_val)
            if phase_limit_val
            else vol.Optional(CONF_PHASE_EXPORT_LIMIT_ENTITY)
        ] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor")
        )
        for key, default in (
            (CONF_PHASE_EXPORT_LIMIT_W, DEFAULT_PHASE_EXPORT_LIMIT_W),
            (CONF_PHASE_EXPORT_BUFFER_W, DEFAULT_PHASE_EXPORT_BUFFER_W),
            (
                CONF_PHASE_EXPORT_FALLBACK_OUTPUT_W,
                DEFAULT_PHASE_EXPORT_FALLBACK_OUTPUT_W,
            ),
        ):
            schema[
                vol.Optional(
                    key, default=_normalize_optional_float(_val(key), default)
                )
            ] = selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=10000,
                    step=10,
                    mode=selector.NumberSelectorMode.BOX,
                    unit_of_measurement="W",
                )
            )

        phase_pv_val = _val(CONF_PHASE_EXPORT_PV_ENTITIES)
        schema[
            vol.Optional(
                CONF_PHASE_EXPORT_PV_ENTITIES,
                default=list(phase_pv_val)
                if isinstance(phase_pv_val, (list, tuple))
                else [],
            )
        ] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", multiple=True)
        )

        selected_forecasts = _normalize_forecast_entries(
            _val(CONF_PV_FORECAST_CONFIG_ENTRIES)
        )
        available_forecasts = list(forecast_options or [])
        known_ids = {item["value"] for item in available_forecasts}
        for entry_id in selected_forecasts:
            if entry_id not in known_ids:
                available_forecasts.append(
                    {"value": entry_id, "label": entry_id}
                )
        forecast_key = (
            vol.Optional(
                CONF_PV_FORECAST_CONFIG_ENTRIES,
                default=selected_forecasts,
            )
            if selected_forecasts
            else vol.Optional(CONF_PV_FORECAST_CONFIG_ENTRIES)
        )
        schema[forecast_key] = selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=available_forecasts,
                multiple=True,
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )

        schema[
            vol.Required(
                CONF_BATTERY_AC_POWER_ENTITY,
                default=_val(CONF_BATTERY_AC_POWER_ENTITY),
            )
        ] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor")
        )

        additional_battery_val = _val(CONF_ADDITIONAL_BATTERY_CHARGE_ENTITY)
        if additional_battery_val:
            schema[
                vol.Optional(
                    CONF_ADDITIONAL_BATTERY_CHARGE_ENTITY,
                    default=additional_battery_val,
                )
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )
        else:
            schema[
                vol.Optional(CONF_ADDITIONAL_BATTERY_CHARGE_ENTITY)
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )

        additional_battery_discharge_val = _val(CONF_ADDITIONAL_BATTERY_DISCHARGE_ENTITY)
        if additional_battery_discharge_val:
            schema[
                vol.Optional(
                    CONF_ADDITIONAL_BATTERY_DISCHARGE_ENTITY,
                    default=additional_battery_discharge_val,
                )
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )
        else:
            schema[
                vol.Optional(CONF_ADDITIONAL_BATTERY_DISCHARGE_ENTITY)
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )

        offgrid_power_val = _val(CONF_OFFGRID_POWER_ENTITY)
        if offgrid_power_val:
            schema[
                vol.Optional(
                    CONF_OFFGRID_POWER_ENTITY,
                    default=offgrid_power_val,
                )
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )
        else:
            schema[
                vol.Optional(CONF_OFFGRID_POWER_ENTITY)
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )

        offgrid_mode_val = _val(CONF_OFFGRID_MODE_ENTITY)
        if offgrid_mode_val:
            schema[
                vol.Optional(
                    CONF_OFFGRID_MODE_ENTITY,
                    default=offgrid_mode_val,
                )
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="select")
            )
        else:
            schema[
                vol.Optional(CONF_OFFGRID_MODE_ENTITY)
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="select")
            )

        price_export_val = _val(CONF_PRICE_EXPORT_ENTITY)
        if price_export_val:
            schema[
                vol.Optional(CONF_PRICE_EXPORT_ENTITY, default=price_export_val)
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )
        else:
            schema[
                vol.Optional(CONF_PRICE_EXPORT_ENTITY)
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )

        price_now_val = _val(CONF_PRICE_NOW_ENTITY)
        if price_now_val:
            schema[
                vol.Optional(CONF_PRICE_NOW_ENTITY, default=price_now_val)
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )
        else:
            schema[
                vol.Optional(CONF_PRICE_NOW_ENTITY)
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )

        schema[
            vol.Required(CONF_AC_MODE_ENTITY, default=_val(CONF_AC_MODE_ENTITY))
        ] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="select")
        )

        schema[
            vol.Required(
                CONF_INPUT_LIMIT_ENTITY,
                default=_val(CONF_INPUT_LIMIT_ENTITY),
            )
        ] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="number")
        )

        schema[
            vol.Required(
                CONF_OUTPUT_LIMIT_ENTITY,
                default=_val(CONF_OUTPUT_LIMIT_ENTITY),
            )
        ] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="number")
        )

        schema[
            vol.Required(
                CONF_GRID_MODE,
                default=_val(CONF_GRID_MODE) or GRID_MODE_SINGLE,
            )
        ] = selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    GRID_MODE_NONE,
                    GRID_MODE_SINGLE,
                    GRID_MODE_SPLIT,
                    GRID_MODE_SHELLY_PRO_3EM,
                    GRID_MODE_SHELLY_PRO_3EM_MODBUS,
                    GRID_MODE_SHELLY_3EM,
                    GRID_MODE_KSEM,
                ],
                translation_key="grid_mode",
            )
        )

        if native or (entry and (
            entry.data.get("connection_type") == "native"
            or entry.options.get(CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False)
        )):
            hardware_keys = {
                CONF_DEVICE_PROFILE, CONF_SOC_ENTITY, CONF_SOC_LIMIT_ENTITY,
                CONF_PACK_CAPACITY_KWH, CONF_NATIVE_PV_ENTITY,
                CONF_BATTERY_AC_POWER_ENTITY,
                CONF_AC_MODE_ENTITY,
                CONF_INPUT_LIMIT_ENTITY, CONF_OUTPUT_LIMIT_ENTITY,
                CONF_OFFGRID_POWER_ENTITY, CONF_OFFGRID_MODE_ENTITY,
            }
            schema = {key: value for key, value in schema.items() if key.schema not in hardware_keys}
        return vol.Schema(schema)

    async def _forecast_options(self) -> list[dict[str, str]]:
        """List the same solar-forecast providers exposed to HA Energy."""

        try:
            return await async_energy_forecast_sources(self.hass)
        except Exception:
            return []

    def _grid_schema(
        self,
        grid_mode: str,
        entry: config_entries.ConfigEntry | None = None,
    ) -> vol.Schema:
        def _val(key: str):
            if not entry:
                return None

            value = entry.data.get(key)

            if isinstance(value, str):
                cleaned = value.strip()
                if cleaned.lower() in EMPTY_ENTITY_VALUES:
                    return None
                return cleaned

            return value

        schema: dict[Any, Any] = {}

        if grid_mode == GRID_MODE_SINGLE:
            schema[
                vol.Required(
                    CONF_GRID_POWER_ENTITY,
                    default=_val(CONF_GRID_POWER_ENTITY),
                )
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )

        if grid_mode == GRID_MODE_KSEM:
            schema.update(_ksem_schema({
                key: _val(key) for key in (CONF_KSEM_HOST, CONF_KSEM_TLS, CONF_KSEM_UNIT)
                if _val(key) is not None
            }))

        if grid_mode in GRID_MODE_DIRECT_SHELLY:
            host_key, password_key = _shelly_grid_keys(grid_mode)
            schema[
                vol.Required(
                    host_key,
                    default=_val(host_key) or "",
                )
            ] = selector.TextSelector()
            stored_password = (
                entry.options.get(password_key)
                if entry is not None
                else None
            )
            if grid_mode != GRID_MODE_SHELLY_PRO_3EM_MODBUS:
                schema[
                    vol.Optional(
                        password_key,
                        default=(STORED_APP_TOKEN_MASK if stored_password else ""),
                    )
                ] = selector.TextSelector(
                    selector.TextSelectorConfig(
                        type=selector.TextSelectorType.PASSWORD
                    )
                )

        if grid_mode == GRID_MODE_SPLIT:
            schema[
                vol.Required(
                    CONF_GRID_IMPORT_ENTITY,
                    default=_val(CONF_GRID_IMPORT_ENTITY),
                )
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )
            schema[
                vol.Required(
                    CONF_GRID_EXPORT_ENTITY,
                    default=_val(CONF_GRID_EXPORT_ENTITY),
                )
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )

        return vol.Schema(schema)


class ZendureSmartFlowOptionsFlow(config_entries.OptionsFlow):
    """Options flow for user-facing system and expert settings."""

    def __init__(self) -> None:
        self._working_options: dict[str, Any] = {}
        self._native_bootstrap = None
        self._native_token: str | None = None
        self._native_setup_map: dict[str, Any] | None = None
        self._native_controller_candidate: str | None = None

    def _get_battery_packs(self) -> int:
        try:
            val = self.config_entry.options.get(
                SETTING_BATTERY_PACKS,
                self.config_entry.data.get(
                    SETTING_BATTERY_PACKS,
                    DEFAULT_BATTERY_PACKS,
                ),
            )
            packs = int(val)
            return min(max(packs, 1), 6)
        except Exception:
            return DEFAULT_BATTERY_PACKS

    def _current_options(self) -> dict[str, Any]:
        return dict(self.config_entry.options)

    def _merged_preview(self) -> dict[str, Any]:
        merged = self._current_options()
        merged.update(self._working_options)
        return merged
        
    def _build_merged_options(
        self,
        user_input: dict[str, Any],
    ) -> dict[str, Any]:
        merged_options = remove_deprecated_profile_overrides(
            self.config_entry.options
        )

        installed_pv_wp = user_input.get(
            CONF_INSTALLED_PV_WP,
            self.config_entry.options.get(
                CONF_INSTALLED_PV_WP,
                self.config_entry.data.get(
                    CONF_INSTALLED_PV_WP,
                    DEFAULT_INSTALLED_PV_WP,
                ),
            ),
        )

        merged_options[CONF_INSTALLED_PV_WP] = float(installed_pv_wp)

        if CONF_EXPERT_MODE_ENABLED in user_input:
            merged_options[CONF_EXPERT_MODE_ENABLED] = bool(
                user_input[CONF_EXPERT_MODE_ENABLED]
            )

        if CONF_CELL_VOLTAGE_PROTECTION_ENABLED in user_input:
            merged_options[CONF_CELL_VOLTAGE_PROTECTION_ENABLED] = bool(
                user_input[CONF_CELL_VOLTAGE_PROTECTION_ENABLED]
            )
            
        if CONF_ADAPTIVE_CELL_PROTECTION in user_input:
            merged_options[CONF_ADAPTIVE_CELL_PROTECTION] = bool(
                user_input[CONF_ADAPTIVE_CELL_PROTECTION]
            )

        if SETTING_LEARNED_PLANNING_ENABLED in user_input:
            merged_options[SETTING_LEARNED_PLANNING_ENABLED] = bool(
                user_input[SETTING_LEARNED_PLANNING_ENABLED]
            )

        if SETTING_FULL_CHARGE_MAINTENANCE_ENABLED in user_input:
            merged_options[SETTING_FULL_CHARGE_MAINTENANCE_ENABLED] = bool(
                user_input[SETTING_FULL_CHARGE_MAINTENANCE_ENABLED]
            )
        if SETTING_COLD_PROTECTION_WAKEUP_ENABLED in user_input:
            merged_options[SETTING_COLD_PROTECTION_WAKEUP_ENABLED] = bool(
                user_input[SETTING_COLD_PROTECTION_WAKEUP_ENABLED]
            )
        if SETTING_COLD_PROTECTION_WAKEUP_50W in user_input:
            merged_options[SETTING_COLD_PROTECTION_WAKEUP_50W] = bool(
                user_input[SETTING_COLD_PROTECTION_WAKEUP_50W]
            )
        if SETTING_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS in user_input:
            merged_options[SETTING_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS] = int(
                user_input[SETTING_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS]
            )
            
        for key in LOWEST_CELL_VOLTAGE_CONFIG_KEYS:
            if key in user_input:
                if user_input.get(key):
                    merged_options[key] = user_input[key]
                else:
                    merged_options.pop(key, None)

        for key in (
            SETTING_CELL_VOLTAGE_WARNING,
            SETTING_CELL_VOLTAGE_CUTOFF,
            SETTING_CELL_VOLTAGE_RESUME,
        ):
            if key not in user_input:
                continue
            value = user_input.get(key)
            if value is None:
                continue
            try:
                merged_options[key] = float(value)
            except (TypeError, ValueError):
                continue

        return merged_options

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        self._working_options = {}
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "general",
                "expert",
                "cell_protection_settings",
                "dashboard",
                "smart_mode",
                "native_zendure",
                "external_cooling",
                "surplus_loads",
                "training",
                "debug",
            ],
        )

    def _surplus_load_records(self) -> list[dict[str, Any]]:
        return [
            {
                "entity_id": load.entity_id,
                "rated_power_w": load.rated_power_w,
                "priority": load.priority,
                **({"power_entity_id": load.power_entity_id} if load.power_entity_id else {}),
                **({"measurement_pending": True} if load.measurement_pending else {}),
            }
            for load in configured_surplus_loads(
                self.config_entry.options.get(CONF_SURPLUS_LOADS)
            )
        ]

    async def async_step_surplus_loads(self, user_input=None):
        """Manage any number of optional switch consumers."""

        menu = ["surplus_load_control", "surplus_load_add"]
        if self._surplus_device_candidates():
            menu.insert(0, "surplus_load_device")
        if self._surplus_load_records():
            menu.extend(("surplus_load_edit_select", "surplus_load_remove"))
        return self.async_show_menu(step_id="surplus_loads", menu_options=menu)

    async def async_step_surplus_load_control(self, user_input=None):
        """Explicitly opt in to automatic switching of configured loads."""

        enabled = self.config_entry.options.get(
            CONF_SURPLUS_LOADS_ENABLED, False
        ) is True
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SURPLUS_LOADS_ENABLED, default=enabled
                ): selector.BooleanSelector()
            }
        )
        if user_input is None:
            return self.async_show_form(
                step_id="surplus_load_control", data_schema=schema
            )
        options = dict(self.config_entry.options)
        options[CONF_SURPLUS_LOADS_ENABLED] = bool(
            user_input.get(CONF_SURPLUS_LOADS_ENABLED, False)
        )
        return self.async_create_entry(title="", data=options)

    def _surplus_device_candidates(self) -> dict[str, dict[str, Any]]:
        """List HA devices with an actual switch and power sensor."""

        devices = dr.async_get(self.hass)
        entities = er.async_get(self.hass)
        result: dict[str, dict[str, Any]] = {}
        for item in entities.entities.values():
            if not item.device_id or item.disabled_by:
                continue
            if item.domain not in {"switch", "sensor"}:
                continue
            if item.domain == "sensor":
                state = self.hass.states.get(item.entity_id)
                if state is None or state.attributes.get("device_class") != "power":
                    continue
                if state.attributes.get("unit_of_measurement") not in {"W", "kW"}:
                    continue
            record = result.setdefault(item.device_id, {"switches": [], "sensors": []})
            record["switches" if item.domain == "switch" else "sensors"].append(item.entity_id)
        return {
            device_id: {**record, "label": (devices.async_get(device_id).name_by_user or devices.async_get(device_id).name or device_id) if devices.async_get(device_id) else device_id}
            for device_id, record in result.items()
            if record["switches"] and record["sensors"]
        }

    async def async_step_surplus_load_device(self, user_input=None):
        candidates = self._surplus_device_candidates()
        if not candidates:
            return self.async_abort(reason="surplus_device_missing")
        if user_input is not None:
            device_id = user_input.get("device_id")
            if device_id not in candidates:
                return self.async_show_form(step_id="surplus_load_device", data_schema=self._surplus_device_schema(candidates), errors={"base": "surplus_device_missing"})
            self._surplus_selected_device = device_id
            return await self.async_step_surplus_load_device_entities()
        return self.async_show_form(step_id="surplus_load_device", data_schema=self._surplus_device_schema(candidates))

    def _surplus_device_schema(self, candidates):
        return vol.Schema({vol.Required("device_id"): selector.SelectSelector(selector.SelectSelectorConfig(
            options=[{"value": key, "label": value["label"]} for key, value in sorted(candidates.items(), key=lambda pair: pair[1]["label"])],
            mode=selector.SelectSelectorMode.DROPDOWN,
        ))})

    async def async_step_surplus_load_device_entities(self, user_input=None):
        candidate = self._surplus_device_candidates().get(getattr(self, "_surplus_selected_device", ""))
        if candidate is None:
            return self.async_abort(reason="surplus_device_missing")
        schema = vol.Schema({
            vol.Required("entity_id", default=candidate["switches"][0]): selector.SelectSelector(selector.SelectSelectorConfig(
                options=sorted(candidate["switches"]), mode=selector.SelectSelectorMode.DROPDOWN)),
            vol.Required("power_entity_id", default=candidate["sensors"][0]): selector.SelectSelector(selector.SelectSelectorConfig(
                options=sorted(candidate["sensors"]), mode=selector.SelectSelectorMode.DROPDOWN)),
            vol.Required("priority", default=len(self._surplus_load_records()) + 1): selector.NumberSelector(selector.NumberSelectorConfig(
                min=0, max=1000000, step=1, mode=selector.NumberSelectorMode.BOX)),
        })
        if user_input is None:
            return self.async_show_form(step_id="surplus_load_device_entities", data_schema=schema)
        if user_input.get("entity_id") not in candidate["switches"] or user_input.get("power_entity_id") not in candidate["sensors"]:
            return self.async_show_form(step_id="surplus_load_device_entities", data_schema=schema, errors={"base": "invalid_surplus_load"})
        records = self._surplus_load_records()
        records.append({"entity_id": user_input["entity_id"], "power_entity_id": user_input["power_entity_id"], "rated_power_w": 0, "priority": int(user_input["priority"]), "measurement_pending": True})
        try:
            configured_surplus_loads(records)
        except ValueError:
            return self.async_show_form(step_id="surplus_load_device_entities", data_schema=schema, errors={"base": "invalid_surplus_load"})
        options = dict(self.config_entry.options)
        options[CONF_SURPLUS_LOADS] = records
        return self.async_create_entry(title="", data=options)

    def _surplus_load_schema(self, current: dict[str, Any] | None = None):
        current = current or {}
        entity_marker = (
            vol.Required("entity_id", default=current["entity_id"])
            if current.get("entity_id")
            else vol.Required("entity_id")
        )
        return vol.Schema({
            entity_marker: selector.EntitySelector(
                selector.EntitySelectorConfig(domain="switch")
            ),
            vol.Required(
                "rated_power_w", default=current.get("rated_power_w", 1000)
            ): selector.NumberSelector(selector.NumberSelectorConfig(
                min=0 if current.get("measurement_pending") else 1, max=100000, step=1,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="W",
            )),
            vol.Required(
                "priority", default=current.get("priority", 1)
            ): selector.NumberSelector(selector.NumberSelectorConfig(
                min=0, max=1000000, step=1,
                mode=selector.NumberSelectorMode.BOX,
            )),
        })

    async def _surplus_load_editor(self, user_input, *, edit: bool):
        step_id = "surplus_load_edit" if edit else "surplus_load_add"
        records = self._surplus_load_records()
        original = getattr(self, "_surplus_edit_entity", None) if edit else None
        current = next(
            (item for item in records if item["entity_id"] == original), None
        ) if edit else None
        if edit and current is None:
            return self.async_abort(reason="surplus_load_missing")
        if user_input is not None:
            try:
                replacement = {
                    "entity_id": str(user_input["entity_id"]).strip(),
                    "rated_power_w": float(user_input["rated_power_w"]),
                    "priority": int(user_input["priority"]),
                    **({"power_entity_id": current["power_entity_id"]} if current and current.get("power_entity_id") else {}),
                    **({"measurement_pending": True} if current and current.get("measurement_pending") and float(user_input["rated_power_w"]) == 0 else {}),
                }
            except (KeyError, TypeError, ValueError, OverflowError):
                return self.async_show_form(
                    step_id=step_id,
                    data_schema=self._surplus_load_schema(current),
                    errors={"base": "invalid_surplus_load"},
                )
            candidate = [
                item for item in records if item["entity_id"] != original
            ] + [replacement]
            try:
                configured_surplus_loads(candidate)
            except ValueError:
                return self.async_show_form(
                    step_id=step_id,
                    data_schema=self._surplus_load_schema(user_input),
                    errors={"base": "invalid_surplus_load"},
                )
            options = dict(self.config_entry.options)
            options[CONF_SURPLUS_LOADS] = candidate
            return self.async_create_entry(title="", data=options)
        return self.async_show_form(
            step_id=step_id,
            data_schema=self._surplus_load_schema(
                current or {"priority": len(records) + 1}
            ),
        )

    async def async_step_surplus_load_add(self, user_input=None):
        return await self._surplus_load_editor(user_input, edit=False)

    async def async_step_surplus_load_edit_select(self, user_input=None):
        records = self._surplus_load_records()
        if not records:
            return self.async_abort(reason="surplus_load_missing")
        if user_input is not None:
            self._surplus_edit_entity = user_input["entity_id"]
            return await self.async_step_surplus_load_edit()
        return self.async_show_form(
            step_id="surplus_load_edit_select",
            data_schema=vol.Schema({
                vol.Required("entity_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[{
                            "value": item["entity_id"],
                            "label": f"{item['entity_id']} · {item['rated_power_w']:g} W",
                        } for item in records],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }),
        )

    async def async_step_surplus_load_edit(self, user_input=None):
        return await self._surplus_load_editor(user_input, edit=True)

    async def async_step_surplus_load_remove(self, user_input=None):
        records = self._surplus_load_records()
        if not records:
            return self.async_abort(reason="surplus_load_missing")
        if user_input is not None:
            options = dict(self.config_entry.options)
            options[CONF_SURPLUS_LOADS] = [
                item for item in records
                if item["entity_id"] != user_input["entity_id"]
            ]
            return self.async_create_entry(title="", data=options)
        return self.async_show_form(
            step_id="surplus_load_remove",
            data_schema=vol.Schema({
                vol.Required("entity_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[{
                            "value": item["entity_id"],
                            "label": f"{item['entity_id']} · {item['rated_power_w']:g} W",
                        } for item in records],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }),
        )

    def _energy_scope_config(self):
        return normalize_energy_scope_config(
            self.config_entry.options.get(CONF_ENERGY_SCOPES)
        )

    def _energy_scope_choices(self):
        scopes = self._energy_scope_config()["scopes"]
        return [
            {"value": scope_id, "label": scope["name"]}
            for scope_id, scope in sorted(
                scopes.items(), key=lambda item: item[1]["name"].casefold()
            )
        ]

    async def async_step_energy_scopes(self, user_input=None):
        """Manage persistent measurement and forecast scopes."""

        menu_options = ["energy_scope_create"]
        if self._energy_scope_choices():
            menu_options.extend(
                ("energy_scope_edit_select", "energy_scope_remove_select")
            )
        return self.async_show_menu(
            step_id="energy_scopes", menu_options=menu_options
        )

    def _energy_scope_schema(self, current=None):
        current = current or {}
        groups = self._group_choices()
        if not groups:
            groups = [{"value": "", "label": "Keine Gruppe zugeordnet"}]
        return vol.Schema(
            {
                vol.Required("name", default=current.get("name", "")): str,
                vol.Optional("group_ids", default=current.get("group_ids", [])): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=groups,
                        multiple=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(
                    "grid_mode", default=current.get("grid_mode", ENERGY_GRID_MODE_NONE)
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            ENERGY_GRID_MODE_NONE,
                            ENERGY_GRID_MODE_SIGNED,
                            ENERGY_GRID_MODE_SPLIT,
                        ],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                        translation_key="energy_scope_grid_mode",
                    )
                ),
                vol.Optional(
                    "grid_power_entities",
                    default=current.get("grid_power_entities", []),
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor", multiple=True)
                ),
                vol.Optional(
                    "grid_phase_power_entities",
                    default=current.get("grid_phase_power_entities", []),
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor", multiple=True)
                ),
                vol.Optional(
                    "grid_import_entities",
                    default=current.get("grid_import_entities", []),
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor", multiple=True)
                ),
                vol.Optional(
                    "grid_export_entities",
                    default=current.get("grid_export_entities", []),
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor", multiple=True)
                ),
                vol.Optional(
                    "price_entity",
                    description={"suggested_value": current["price_entity"]}
                    if current.get("price_entity") else None,
                ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
                vol.Optional(
                    "export_price_entity",
                    description={"suggested_value": current["export_price_entity"]}
                    if current.get("export_price_entity") else None,
                ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            }
        )

    async def async_step_energy_scope_create(self, user_input=None):
        if user_input is not None:
            self._active_energy_scope_id = uuid4().hex
            self._draft_energy_scope = {
                **user_input,
                "pv_sources": [],
            }
            return self.async_show_menu(
                step_id="energy_scope_pv_sources",
                menu_options=[
                    "energy_scope_pv_add",
                    "energy_scope_phase_limit",
                    "energy_scope_save",
                ],
            )
        return self.async_show_form(
            step_id="energy_scope_create",
            data_schema=self._energy_scope_schema(),
        )

    async def async_step_energy_scope_pv_sources(self, user_input=None):
        """Collect and map each PV source and its forecast provider."""

        menu_options = [
            "energy_scope_pv_add",
            "energy_scope_phase_limit",
            "energy_scope_save",
        ]
        if self._draft_energy_scope.get("pv_sources"):
            menu_options.append("energy_scope_pv_remove_select")
        if self._draft_energy_scope.get("phase_export_limits"):
            menu_options.append("energy_scope_phase_limit_remove_select")
        if self._active_energy_scope_id in self._energy_scope_config()["scopes"]:
            menu_options.insert(0, "energy_scope_edit")
        return self.async_show_menu(
            step_id="energy_scope_pv_sources", menu_options=menu_options
        )

    async def async_step_energy_scope_edit_select(self, user_input=None):
        choices = self._energy_scope_choices()
        if user_input is not None:
            scope_id = str(user_input["scope_id"])
            scope = self._energy_scope_config()["scopes"].get(scope_id)
            if scope is None:
                return self.async_abort(reason="scope_not_found")
            self._active_energy_scope_id = scope_id
            self._draft_energy_scope = dict(scope)
            return await self.async_step_energy_scope_pv_sources()
        return self.async_show_form(
            step_id="energy_scope_edit_select",
            data_schema=vol.Schema(
                {
                    vol.Required("scope_id"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=choices,
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
        )

    async def async_step_energy_scope_edit(self, user_input=None):
        if user_input is not None:
            if self._draft_energy_scope.get("grid_ksem") and (
                user_input.get("grid_mode") != ENERGY_GRID_MODE_SIGNED or any(
                    user_input.get(key) for key in ("grid_power_entities", "grid_phase_power_entities",
                                                    "grid_import_entities", "grid_export_entities")
                )
            ):
                self._draft_energy_scope.pop("grid_ksem", None)
            self._draft_energy_scope.update({
                **user_input,
                "price_entity": user_input.get("price_entity") or "",
                "export_price_entity": user_input.get("export_price_entity") or "",
            })
            return await self.async_step_energy_scope_pv_sources()
        return self.async_show_form(
            step_id="energy_scope_edit",
            data_schema=self._energy_scope_schema(self._draft_energy_scope),
        )

    async def async_step_energy_scope_pv_add(self, user_input=None):
        errors = {}
        if user_input is not None:
            source = {
                "id": uuid4().hex,
                "name": user_input["source_name"],
                "mode": user_input["source_mode"],
                "power_entities": user_input.get("power_entities", []),
                "forecast_entry_ids": user_input.get("forecast_entry_ids", []),
                "installed_power_wp": user_input.get("installed_power_wp"),
            }
            if user_input.get("device_id"):
                source["device_id"] = user_input["device_id"]
            candidates = [*self._draft_energy_scope.get("pv_sources", []), source]
            try:
                save_energy_scope(
                    self._energy_scope_config(),
                    scope_id=self._active_energy_scope_id,
                    scope={**self._draft_energy_scope, "pv_sources": candidates},
                )
            except (TypeError, ValueError) as err:
                code = str(err)
                errors["base"] = code if code in {
                    "duplicate_pv_source_name", "duplicate_pv_forecast",
                    "invalid_pv_source",
                } else "invalid_energy_scope"
            else:
                self._draft_energy_scope["pv_sources"] = candidates
                return await self.async_step_energy_scope_pv_sources()
        try:
            forecast_options = await async_energy_forecast_sources(self.hass)
        except Exception:
            forecast_options = []
        device_options = self._pv_source_device_choices(
            self._draft_energy_scope.get("group_ids", [])
        )
        return self.async_show_form(
            step_id="energy_scope_pv_add",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required("source_name"): str,
                    vol.Required("source_mode", default=PV_SOURCE_AGGREGATE): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[PV_SOURCE_AGGREGATE, PV_SOURCE_COMPONENTS],
                            mode=selector.SelectSelectorMode.DROPDOWN,
                            translation_key="energy_scope_pv_mode",
                        )
                    ),
                    vol.Optional("power_entities", default=[]): selector.EntitySelector(
                        selector.EntitySelectorConfig(domain="sensor", multiple=True)
                    ),
                    vol.Optional("installed_power_wp"): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=0,
                            max=100000,
                            step=10,
                            mode=selector.NumberSelectorMode.BOX,
                            unit_of_measurement="Wp",
                        )
                    ),
                    vol.Optional(
                        "forecast_entry_ids", default=[]
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=forecast_options,
                            multiple=True,
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    **(
                        {
                            vol.Optional("device_id"): selector.SelectSelector(
                                selector.SelectSelectorConfig(
                                    options=device_options,
                                    mode=selector.SelectSelectorMode.DROPDOWN,
                                )
                            )
                        }
                        if device_options
                        else {}
                    ),
                }
            ),
        )

    async def async_step_energy_scope_pv_remove_select(self, user_input=None):
        sources = self._draft_energy_scope.get("pv_sources", [])
        choices = [
            {"value": source["id"], "label": source["name"]}
            for source in sources
        ]
        if user_input is not None:
            source_id = str(user_input["source_id"])
            self._draft_energy_scope["pv_sources"] = [
                source for source in sources if source["id"] != source_id
            ]
            return await self.async_step_energy_scope_pv_sources()
        if not choices:
            return self.async_abort(reason="no_pv_sources")
        return self.async_show_form(
            step_id="energy_scope_pv_remove_select",
            data_schema=vol.Schema(
                {
                    vol.Required("source_id"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=choices,
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
        )

    async def async_step_energy_scope_phase_limit(self, user_input=None):
        """Add or replace the optional export limit of one physical phase."""

        errors = {}
        limits = list(self._draft_energy_scope.get("phase_export_limits", []))
        # Show the values of the limit being changed instead of the defaults.
        shown = dict(limits[0]) if limits else {}
        if user_input is not None:
            phase_entity = (
                f"ksem:{user_input['phase']}" if self._draft_energy_scope.get("grid_ksem")
                else user_input.get("phase_power_entity")
            )
            shown = {
                "phase": user_input.get("phase"),
                "power_entity": phase_entity,
                "limit_w": user_input.get("phase_export_limit_w"),
                "buffer_w": user_input.get("phase_export_buffer_w"),
                "fallback_output_w": user_input.get(
                    "phase_export_fallback_output_w"
                ),
                "pv_entities": user_input.get("phase_export_pv_entities", []),
            }
            record = {
                "phase": user_input["phase"],
                "power_entity": phase_entity or "",
                "limit_w": user_input.get("phase_export_limit_w"),
                "buffer_w": user_input.get("phase_export_buffer_w"),
                "fallback_output_w": user_input.get(
                    "phase_export_fallback_output_w"
                ),
                "pv_entities": user_input.get("phase_export_pv_entities", []),
            }
            candidates = [
                limit for limit in limits if limit.get("phase") != record["phase"]
            ] + [record]
            try:
                candidates = normalize_phase_export_limits(candidates)
            except (TypeError, ValueError) as err:
                code = str(err)
                errors["base"] = code if code in {
                    "phase_export_limit_sensor_required",
                    "phase_export_limit_sensor_conflict",
                    "invalid_phase_export_limit_value",
                } else "invalid_energy_scope"
            else:
                draft = self._draft_energy_scope
                input_error = _phase_export_limit_error(
                    self.hass,
                    power_entity=record["power_entity"],
                    limit_w=record["limit_w"],
                    buffer_w=record["buffer_w"],
                    grid_entities=(
                        *(draft.get("grid_power_entities") or ()),
                        *(draft.get("grid_import_entities") or ()),
                        *(draft.get("grid_export_entities") or ()),
                    ),
                )
                if input_error:
                    errors["base"] = input_error
                else:
                    draft["phase_export_limits"] = candidates
                    return await self.async_step_energy_scope_pv_sources()

        def _watts(key: str, default: float):
            current = _normalize_optional_float(
                shown.get(key.removeprefix("phase_export_")), default
            )
            return {
                vol.Optional(key, default=current): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0,
                        max=10000,
                        step=10,
                        mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="W",
                    )
                )
            }

        return self.async_show_form(
            step_id="energy_scope_phase_limit",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "phase",
                        default=shown.get("phase")
                        if shown.get("phase") in LIMITED_PHASES
                        else "l1",
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                {"value": phase, "label": phase.upper()}
                                for phase in LIMITED_PHASES
                            ],
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    **({} if self._draft_energy_scope.get("grid_ksem") else {(
                        vol.Required(
                            "phase_power_entity", default=shown["power_entity"]
                        )
                        if shown.get("power_entity")
                        else vol.Required("phase_power_entity")
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(domain="sensor")
                    )}),
                    **_watts("phase_export_limit_w", DEFAULT_PHASE_EXPORT_LIMIT_W),
                    **_watts("phase_export_buffer_w", DEFAULT_PHASE_EXPORT_BUFFER_W),
                    **_watts(
                        "phase_export_fallback_output_w",
                        DEFAULT_PHASE_EXPORT_FALLBACK_OUTPUT_W,
                    ),
                    vol.Optional(
                        "phase_export_pv_entities",
                        default=list(shown.get("pv_entities") or []),
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(domain="sensor", multiple=True)
                    ),
                }
            ),
        )

    async def async_step_energy_scope_phase_limit_remove_select(
        self, user_input=None
    ):
        limits = self._draft_energy_scope.get("phase_export_limits", [])
        if user_input is not None:
            phase = str(user_input["phase"])
            self._draft_energy_scope["phase_export_limits"] = [
                limit for limit in limits if limit.get("phase") != phase
            ]
            return await self.async_step_energy_scope_pv_sources()
        if not limits:
            return await self.async_step_energy_scope_pv_sources()
        return self.async_show_form(
            step_id="energy_scope_phase_limit_remove_select",
            data_schema=vol.Schema(
                {
                    vol.Required("phase"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                {
                                    "value": limit["phase"],
                                    "label": (
                                        f"{limit['phase'].upper()} · "
                                        f"{limit['limit_w']:g} W · "
                                        f"{limit['power_entity']}"
                                    ),
                                }
                                for limit in limits
                            ],
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
        )

    async def async_step_energy_scope_save(self, user_input=None):
        scope_id = getattr(self, "_active_energy_scope_id", None)
        scope = getattr(self, "_draft_energy_scope", None)
        if not scope_id or not isinstance(scope, dict):
            return self.async_abort(reason="scope_not_found")
        try:
            config = save_energy_scope(
                self._energy_scope_config(), scope_id=scope_id, scope=scope
            )
        except (TypeError, ValueError):
            return self.async_show_form(
                step_id="energy_scope_edit",
                data_schema=self._energy_scope_schema(scope),
                errors={"base": "invalid_energy_scope"},
            )
        options = dict(self.config_entry.options)
        options[CONF_ENERGY_SCOPES] = config
        return self.async_create_entry(title="", data=options)

    async def async_step_energy_scope_remove_select(self, user_input=None):
        choices = self._energy_scope_choices()
        if user_input is not None:
            options = dict(self.config_entry.options)
            options[CONF_ENERGY_SCOPES] = remove_energy_scope(
                self._energy_scope_config(), str(user_input["scope_id"])
            )
            return self.async_create_entry(title="", data=options)
        return self.async_show_form(
            step_id="energy_scope_remove_select",
            data_schema=vol.Schema(
                {
                    vol.Required("scope_id"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=choices,
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
        )

    def _electrical_topology_config(self):
        stored = getattr(self, "_draft_electrical_topology", None)
        if stored is not None:
            return normalize_electrical_topology(stored)
        return normalize_electrical_topology(
            self.config_entry.options.get(CONF_ELECTRICAL_TOPOLOGY)
        )

    def _set_electrical_topology_draft(self, config):
        self._draft_electrical_topology = save_electrical_topology(config)

    def _save_electrical_topology(self, config):
        options = dict(self.config_entry.options)
        options[CONF_ELECTRICAL_TOPOLOGY] = save_electrical_topology(config)
        return self.async_create_entry(title="", data=options)

    async def async_step_electrical_topology(self, user_input=None):
        """Start a single guided draft and save only at the final step."""
        self._draft_electrical_topology = self._electrical_topology_config()
        return await self.async_step_topology_circuits()

    async def async_step_topology_circuits(self, user_input=None):
        config = self._electrical_topology_config()
        menu = ["topology_circuit_add"]
        if config["circuits"]:
            menu.extend(("topology_circuit_edit_select", "topology_circuit_remove"))
        if getattr(self, "_group_wizard_draft", None) is not None:
            menu.append("group_wizard_back_strategy")
        menu.append("topology_continue_domains")
        return self.async_show_menu(step_id="topology_circuits", menu_options=menu)

    async def async_step_topology_domains(self, user_input=None):
        config = self._electrical_topology_config()
        menu = ["topology_domain_add"]
        if config["load_domains"]:
            menu.extend(("topology_domain_edit_select", "topology_domain_remove"))
        menu.extend(("topology_back_circuits", "topology_continue_connections"))
        return self.async_show_menu(step_id="topology_domains", menu_options=menu)

    async def async_step_topology_connections(self, user_input=None):
        config = self._electrical_topology_config()
        menu = []
        if config["circuits"] and self._group_device_choices():
            menu.append("topology_connection_add")
        if config["connections"]:
            menu.extend(("topology_connection_edit_select", "topology_connection_remove"))
        menu.extend(("topology_back_domains", "topology_continue_review"))
        return self.async_show_menu(step_id="topology_connections", menu_options=menu)

    async def async_step_topology_review(self, user_input=None):
        preview = json.dumps(self._topology_preview_payload(), ensure_ascii=False)
        return self.async_show_menu(
            step_id="topology_review",
            menu_options=[
                "topology_back_circuits",
                "topology_back_domains",
                "topology_back_connections",
                "topology_save",
            ],
            description_placeholders={"topology_preview": preview},
        )

    def _topology_preview_payload(self):
        config = self._electrical_topology_config()
        device_ids = tuple(item["device_id"] for item in config["connections"])
        device_labels = {
            item["value"]: item["label"]
            for item in self._group_device_choices(include_members=device_ids)
        }
        circuits = [
            {
                "id": circuit_id,
                "name": circuit["name"],
                "phase": circuit["phase"],
                "max_current_a": circuit["max_current_a"],
                "max_power_w": circuit["max_power_w"],
                "upstream": config["circuits"].get(circuit["parent_circuit_id"], {}).get("name"),
            }
            for circuit_id, circuit in config["circuits"].items()
        ]
        domains = list(config["load_domains"].values())
        connections = [
            {
                "device": device_labels.get(item["device_id"], "Zendure"),
                "output_id": item["output_id"],
                "kind": item["kind"],
                "circuit_id": item["circuit_id"],
                "circuit": config["circuits"].get(item["circuit_id"], {}).get("name"),
                "load_domain": config["load_domains"].get(item["load_domain_id"], {}).get("name"),
            }
            for item in config["connections"]
        ]
        return {"circuits": circuits, "load_domains": domains, "connections": connections}

    async def async_step_topology_continue_domains(self, user_input=None):
        return await self.async_step_topology_domains()

    async def async_step_topology_continue_connections(self, user_input=None):
        return await self.async_step_topology_connections()

    async def async_step_topology_continue_review(self, user_input=None):
        return await self.async_step_topology_review()

    async def async_step_topology_back_circuits(self, user_input=None):
        return await self.async_step_topology_circuits()

    async def async_step_topology_back_domains(self, user_input=None):
        return await self.async_step_topology_domains()

    async def async_step_topology_back_connections(self, user_input=None):
        return await self.async_step_topology_connections()

    async def async_step_topology_save(self, user_input=None):
        config = self._electrical_topology_config()
        try:
            save_electrical_topology(config)
        except (TypeError, ValueError):
            return await self.async_step_topology_review()
        if getattr(self, "_group_wizard_draft", None) is not None:
            self._group_wizard_topology = save_electrical_topology(config)
            return await self.async_step_group_wizard_sensors()
        return self._save_electrical_topology(config)

    async def async_step_group_wizard_sensors(self, user_input=None):
        """Collect the group's measurement context before the one final save."""
        existing_scopes = self._energy_scope_config()["scopes"]
        existing = next(
            (item for item in existing_scopes.items() if self._group_wizard_id in item[1].get("group_ids", [])),
            None,
        )
        self._group_wizard_scope_id = existing[0] if existing else uuid4().hex
        current_scope = existing[1] if existing else {}
        if user_input is not None:
            self._group_wizard_scope_draft = {
                "name": user_input["scope_name"],
                "group_ids": list(dict.fromkeys([
                    *current_scope.get("group_ids", []),
                    self._group_wizard_id,
                ])),
                "grid_mode": user_input["grid_mode"],
                "grid_power_entities": user_input.get("grid_power_entities", []),
                "grid_phase_power_entities": user_input.get("grid_phase_power_entities", []),
                "grid_import_entities": user_input.get("grid_import_entities", []),
                "grid_export_entities": user_input.get("grid_export_entities", []),
                "price_entity": user_input.get("price_entity") or "",
                "export_price_entity": user_input.get("export_price_entity") or "",
                "pv_sources": current_scope.get("pv_sources", []),
                **({"phase_export_limits": current_scope["phase_export_limits"]}
                   if current_scope.get("phase_export_limits") else {}),
            }
            return await self.async_step_group_wizard_pv_sources()
        return self.async_show_form(
            step_id="group_wizard_sensors",
            data_schema=self._group_wizard_sensor_schema(current_scope),
        )

    def _group_wizard_sensor_schema(self, current=None):
        current = current or {}
        return vol.Schema({
            vol.Required("scope_name", default=current.get("name", self._group_wizard_draft["name"])): str,
            vol.Required("grid_mode", default=current.get("grid_mode", ENERGY_GRID_MODE_NONE)): selector.SelectSelector(
                selector.SelectSelectorConfig(options=[ENERGY_GRID_MODE_NONE, ENERGY_GRID_MODE_SIGNED, ENERGY_GRID_MODE_SPLIT], translation_key="energy_scope_grid_mode", mode=selector.SelectSelectorMode.DROPDOWN)
            ),
            vol.Optional("grid_power_entities", default=current.get("grid_power_entities", [])): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", multiple=True)),
            vol.Optional("grid_phase_power_entities", default=current.get("grid_phase_power_entities", [])): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", multiple=True)),
            vol.Optional("grid_import_entities", default=current.get("grid_import_entities", [])): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", multiple=True)),
            vol.Optional("grid_export_entities", default=current.get("grid_export_entities", [])): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", multiple=True)),
            vol.Optional("price_entity", description={"suggested_value": current["price_entity"]} if current.get("price_entity") else None): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            vol.Optional("export_price_entity", description={"suggested_value": current["export_price_entity"]} if current.get("export_price_entity") else None): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
        })

    async def async_step_group_wizard_review(self, user_input=None):
        """Show the completed group and topology before committing the draft."""
        preview = json.dumps(self._topology_preview_payload(), ensure_ascii=False)
        choices = {
            item["value"]: item["label"]
            for item in self._group_device_choices(
                include_members=self._group_wizard_draft.get("members", [])
            )
        }
        return self.async_show_menu(
            step_id="group_wizard_review",
            menu_options=["group_wizard_back_sensors", "group_wizard_save"],
            description_placeholders={
                "group_name": self._group_wizard_draft["name"],
                "member_count": str(len(self._group_wizard_draft.get("members", []))),
                "members": json.dumps([choices.get(device_id, "Zendure") for device_id in self._group_wizard_draft.get("members", [])], ensure_ascii=False),
                "objective": str(self._group_wizard_draft.get("objective", DEFAULT_GROUP_OBJECTIVE)),
                "ups_charge_target_soc_pct": str(
                    self._group_wizard_draft.get(
                        "ups_charge_target_soc_pct",
                        DEFAULT_UPS_CHARGE_TARGET_SOC_PCT,
                    )
                ),
                "ups_reserve_soc_pct": str(
                    self._group_wizard_draft.get(
                        "ups_reserve_soc_pct", DEFAULT_UPS_RESERVE_SOC_PCT
                    )
                ),
                "scope_name": self._group_wizard_scope_draft["name"],
                "grid_mode": self._group_wizard_scope_draft["grid_mode"],
                "grid_sensors": json.dumps(
                    [
                        *self._group_wizard_scope_draft.get("grid_power_entities", []),
                        *self._group_wizard_scope_draft.get("grid_phase_power_entities", []),
                        *self._group_wizard_scope_draft.get("grid_import_entities", []),
                        *self._group_wizard_scope_draft.get("grid_export_entities", []),
                    ],
                    ensure_ascii=False,
                ),
                "pv_sources": json.dumps(
                    [source.get("name", "") for source in self._group_wizard_scope_draft.get("pv_sources", [])],
                    ensure_ascii=False,
                ),
                "topology_preview": preview,
            },
        )

    async def async_step_group_wizard_pv_sources(self, user_input=None):
        """Optionally add PV sensors and forecast providers to this scope."""
        menu_options = ["group_wizard_continue_review", "group_wizard_pv_add"]
        if self._group_wizard_scope_draft.get("pv_sources"):
            menu_options.append("group_wizard_pv_remove_select")
        return self.async_show_menu(step_id="group_wizard_pv_sources", menu_options=menu_options)

    async def async_step_group_wizard_pv_add(self, user_input=None):
        errors = {}
        if user_input is not None:
            source = {
                "id": uuid4().hex,
                "name": user_input["source_name"],
                "mode": user_input["source_mode"],
                "power_entities": user_input.get("power_entities", []),
                "forecast_entry_ids": user_input.get("forecast_entry_ids", []),
                "installed_power_wp": user_input.get("installed_power_wp"),
            }
            if user_input.get("device_id"):
                source["device_id"] = user_input["device_id"]
            candidates = [*self._group_wizard_scope_draft.get("pv_sources", []), source]
            try:
                save_energy_scope(
                    self._energy_scope_config(),
                    scope_id=self._group_wizard_scope_id,
                    scope={**self._group_wizard_scope_draft, "pv_sources": candidates},
                )
            except (TypeError, ValueError) as err:
                code = str(err)
                errors["base"] = code if code in {
                    "duplicate_pv_source_name", "duplicate_pv_forecast",
                    "invalid_pv_source",
                } else "invalid_energy_scope"
            else:
                self._group_wizard_scope_draft["pv_sources"] = candidates
                return await self.async_step_group_wizard_pv_sources()
        try:
            forecast_options = await async_energy_forecast_sources(self.hass)
        except Exception:
            forecast_options = []
        device_options = [
            choice
            for choice in self._group_device_choices(
                include_members=self._group_wizard_draft.get("members", [])
            )
            if choice["value"] in self._group_wizard_draft.get("members", [])
        ]
        return self.async_show_form(step_id="group_wizard_pv_add", errors=errors, data_schema=vol.Schema({
            vol.Required("source_name"): str,
            vol.Required("source_mode", default=PV_SOURCE_AGGREGATE): selector.SelectSelector(
                selector.SelectSelectorConfig(options=[PV_SOURCE_AGGREGATE, PV_SOURCE_COMPONENTS], translation_key="energy_scope_pv_mode", mode=selector.SelectSelectorMode.DROPDOWN)
            ),
            vol.Optional("power_entities", default=[]): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", multiple=True)),
            vol.Optional("installed_power_wp"): selector.NumberSelector(selector.NumberSelectorConfig(min=0, max=100000, step=10, mode=selector.NumberSelectorMode.BOX, unit_of_measurement="Wp")),
            vol.Optional("forecast_entry_ids", default=[]): selector.SelectSelector(selector.SelectSelectorConfig(options=forecast_options, multiple=True, mode=selector.SelectSelectorMode.DROPDOWN)),
            **({vol.Optional("device_id"): selector.SelectSelector(selector.SelectSelectorConfig(options=device_options, mode=selector.SelectSelectorMode.DROPDOWN))} if device_options else {}),
        }))

    async def async_step_group_wizard_pv_remove_select(self, user_input=None):
        sources = self._group_wizard_scope_draft.get("pv_sources", [])
        if user_input is not None:
            source_id = str(user_input["source_id"])
            self._group_wizard_scope_draft["pv_sources"] = [item for item in sources if item["id"] != source_id]
            return await self.async_step_group_wizard_pv_sources()
        choices = [{"value": item["id"], "label": item["name"]} for item in sources]
        return self.async_show_form(step_id="group_wizard_pv_remove_select", data_schema=vol.Schema({
            vol.Required("source_id"): selector.SelectSelector(selector.SelectSelectorConfig(options=choices, mode=selector.SelectSelectorMode.DROPDOWN))
        }))

    async def async_step_group_wizard_continue_review(self, user_input=None):
        return await self.async_step_group_wizard_review()

    async def async_step_group_wizard_back_sensors(self, user_input=None):
        return self.async_show_form(
            step_id="group_wizard_sensors",
            data_schema=self._group_wizard_sensor_schema(self._group_wizard_scope_draft),
        )

    async def async_step_group_wizard_back_strategy(self, user_input=None):
        return await self.async_step_group_wizard_strategy()

    async def async_step_group_wizard_save(self, user_input=None):
        draft = self._group_wizard_draft
        try:
            groups = save_group(
                self._group_config(),
                group_id=self._group_wizard_id,
                name=draft["name"],
                members=draft.get("members", []),
                control_enabled=draft.get("control_enabled", False),
                control_mode=draft.get("control_mode"),
                phase_source=draft.get("phase_source"),
                phase_entities={
                    phase: draft.get(f"phase_{phase}_entity")
                    or (draft.get("phase_entities") or {}).get(phase, "")
                    for phase in ("l1", "l2", "l3")
                },
                balancing_policy=draft.get("balancing_policy"),
                soc_delta_pct=draft.get("soc_delta_pct"),
                objective=draft.get("objective"),
                peak_import_limit_w=draft.get("peak_import_limit_w"),
                ups_charge_target_soc_pct=draft.get("ups_charge_target_soc_pct"),
                ups_reserve_soc_pct=draft.get("ups_reserve_soc_pct"),
                move_members=True,
            )
            if draft.get("control_mode") == GROUP_CONTROL_PHASE or draft.get("phase_source") == PHASE_SOURCE_KSEM:
                scope_draft = self._group_wizard_scope_draft
                direct = draft.get("phase_source") == PHASE_SOURCE_SHELLY
                ksem = draft.get("phase_source") == PHASE_SOURCE_KSEM
                if (direct or ksem) and len(scope_draft.get("group_ids", ())) > 1:
                    raise ValueError("phase_scope_shared")
                scope_draft["grid_direct_shelly"] = direct
                scope_draft.pop("grid_ksem", None)
                if ksem:
                    scope_draft["grid_ksem"] = {
                        "host": draft[CONF_KSEM_HOST], "tls": draft[CONF_KSEM_TLS],
                        "unit": draft[CONF_KSEM_UNIT],
                    }
                    for limit in scope_draft.get("phase_export_limits", []):
                        limit["power_entity"] = f"ksem:{limit['phase']}"
                if direct or ksem:
                    scope_draft["grid_mode"] = ENERGY_GRID_MODE_SIGNED
                    for key in ("grid_power_entities", "grid_phase_power_entities",
                                "grid_import_entities", "grid_export_entities"):
                        scope_draft[key] = []
                elif not any(scope_draft.get(key) for key in (
                    "grid_power_entities", "grid_phase_power_entities",
                    "grid_import_entities", "grid_export_entities",
                )):
                    scope_draft["grid_mode"] = ENERGY_GRID_MODE_SIGNED
                    scope_draft["grid_phase_power_entities"] = [
                        draft.get(f"phase_{phase}_entity")
                        or (draft.get("phase_entities") or {}).get(phase)
                        for phase in ("l1", "l2", "l3")
                        if draft.get(f"phase_{phase}_entity")
                        or (draft.get("phase_entities") or {}).get(phase)
                    ]
            else:
                self._group_wizard_scope_draft.pop("grid_direct_shelly", None)
                self._group_wizard_scope_draft.pop("grid_ksem", None)
            scopes = save_energy_scope(
                self._energy_scope_config(),
                scope_id=self._group_wizard_scope_id,
                scope=self._group_wizard_scope_draft,
            )
            topology = save_electrical_topology(self._group_wizard_topology)
        except (KeyError, TypeError, ValueError) as err:
            code = str(err)
            return self.async_show_form(
                step_id="group_wizard_sensors",
                data_schema=self._group_wizard_sensor_schema(self._group_wizard_scope_draft),
                errors={"base": code if code in {
                    "duplicate_pv_source_name", "duplicate_pv_forecast",
                    "invalid_pv_source", "phase_scope_shared",
                } else "invalid_energy_scope"},
            )
        options = dict(self.config_entry.options)
        options[CONF_BATTERY_GROUPS] = groups
        options[CONF_ENERGY_SCOPES] = scopes
        options[CONF_ELECTRICAL_TOPOLOGY] = topology
        self._group_wizard_draft = None
        self._group_wizard_scope_draft = None
        self._group_wizard_topology = None
        return self.async_create_entry(title="", data=options)

    @staticmethod
    def _topology_select(choices):
        return selector.SelectSelector(selector.SelectSelectorConfig(options=choices, mode=selector.SelectSelectorMode.DROPDOWN))

    def _topology_connection_choices(self, connections):
        device_ids = tuple(item["device_id"] for item in connections)
        devices = {
            item["value"]: item["label"]
            for item in self._group_device_choices(include_members=device_ids)
        }
        return [
            {
                "value": item["id"],
                "label": f"{devices.get(item['device_id'], 'Zendure')} · {item['output_id']} · {item['kind']}",
            }
            for item in connections
        ]

    async def async_step_topology_circuit_add(self, user_input=None):
        config = self._electrical_topology_config()
        if user_input is not None:
            config["circuits"][uuid4().hex] = {
                "name": user_input["name"], "phase": user_input["phase"],
                "max_current_a": user_input.get("max_current_a"),
                "max_power_w": user_input.get("max_power_w"),
                "parent_circuit_id": user_input.get("parent_circuit_id") or None,
            }
            try:
                self._set_electrical_topology_draft(config)
                return await self.async_step_topology_circuits()
            except (TypeError, ValueError):
                return self.async_abort(reason="invalid_electrical_topology")
        parents = [{"value": "", "label": "—"}] + [
            {"value": key, "label": item["name"]} for key, item in config["circuits"].items()
        ]
        return self.async_show_form(step_id="topology_circuit_add", data_schema=vol.Schema({
            vol.Required("name"): str,
            vol.Required("phase", default="unknown"): self._topology_select([
                {"value": phase, "label": phase.upper()} for phase in ("l1", "l2", "l3", "unknown")
            ]),
            vol.Optional("max_current_a"): selector.NumberSelector(selector.NumberSelectorConfig(
                min=0.1, step=0.1, mode=selector.NumberSelectorMode.BOX, unit_of_measurement="A")),
            vol.Optional("max_power_w"): selector.NumberSelector(selector.NumberSelectorConfig(
                min=1, step=1, mode=selector.NumberSelectorMode.BOX, unit_of_measurement="W")),
            vol.Optional("parent_circuit_id", default=""): self._topology_select(parents),
        }))

    async def async_step_topology_circuit_edit_select(self, user_input=None):
        config = self._electrical_topology_config()
        choices = [{"value": key, "label": item["name"]} for key, item in config["circuits"].items()]
        if user_input is not None:
            self._active_topology_circuit_id = str(user_input["record_id"])
            return await self.async_step_topology_circuit_edit()
        return self.async_show_form(step_id="topology_circuit_edit_select", data_schema=vol.Schema({
            vol.Required("record_id"): self._topology_select(choices),
        }))

    async def async_step_topology_circuit_edit(self, user_input=None):
        config = self._electrical_topology_config()
        circuit_id = getattr(self, "_active_topology_circuit_id", "")
        current = config["circuits"].get(circuit_id)
        if current is None:
            return self.async_abort(reason="topology_record_missing")
        if user_input is not None:
            config["circuits"][circuit_id] = {
                "name": user_input["name"], "phase": user_input["phase"],
                "max_current_a": user_input.get("max_current_a"),
                "max_power_w": user_input.get("max_power_w"),
                "parent_circuit_id": user_input.get("parent_circuit_id") or None,
            }
            try:
                self._set_electrical_topology_draft(config)
                return await self.async_step_topology_circuits()
            except (TypeError, ValueError):
                return self.async_abort(reason="invalid_electrical_topology")
        parents = [{"value": "", "label": "—"}] + [
            {"value": key, "label": item["name"]} for key, item in config["circuits"].items() if key != circuit_id
        ]
        return self.async_show_form(step_id="topology_circuit_edit", data_schema=vol.Schema({
            vol.Required("name", default=current["name"]): str,
            vol.Required("phase", default=current["phase"]): self._topology_select([
                {"value": phase, "label": phase.upper()} for phase in ("l1", "l2", "l3", "unknown")
            ]),
            vol.Optional("max_current_a", default=current["max_current_a"]): selector.NumberSelector(selector.NumberSelectorConfig(
                min=0.1, step=0.1, mode=selector.NumberSelectorMode.BOX, unit_of_measurement="A")),
            vol.Optional("max_power_w", default=current["max_power_w"]): selector.NumberSelector(selector.NumberSelectorConfig(
                min=1, step=1, mode=selector.NumberSelectorMode.BOX, unit_of_measurement="W")),
            vol.Optional("parent_circuit_id", default=current["parent_circuit_id"] or ""): self._topology_select(parents),
        }))

    async def async_step_topology_domain_add(self, user_input=None):
        config = self._electrical_topology_config()
        if user_input is not None:
            config["load_domains"][uuid4().hex] = {"name": user_input["name"], "kind": user_input["kind"]}
            self._set_electrical_topology_draft(config)
            return await self.async_step_topology_domains()
        return self.async_show_form(step_id="topology_domain_add", data_schema=vol.Schema({
            vol.Required("name"): str,
            vol.Required("kind"): self._topology_select([
                {"value": "grid", "label": "Grid / Netz"},
                {"value": "off_grid", "label": "Off-grid / Inselbetrieb"},
            ]),
        }))

    async def async_step_topology_domain_edit_select(self, user_input=None):
        config = self._electrical_topology_config()
        choices = [{"value": key, "label": item["name"]} for key, item in config["load_domains"].items()]
        if user_input is not None:
            self._active_topology_domain_id = str(user_input["record_id"])
            return await self.async_step_topology_domain_edit()
        return self.async_show_form(step_id="topology_domain_edit_select", data_schema=vol.Schema({
            vol.Required("record_id"): self._topology_select(choices),
        }))

    async def async_step_topology_domain_edit(self, user_input=None):
        config = self._electrical_topology_config()
        domain_id = getattr(self, "_active_topology_domain_id", "")
        current = config["load_domains"].get(domain_id)
        if current is None:
            return self.async_abort(reason="topology_record_missing")
        if user_input is not None:
            config["load_domains"][domain_id] = {"name": user_input["name"], "kind": user_input["kind"]}
            try:
                self._set_electrical_topology_draft(config)
                return await self.async_step_topology_domains()
            except (TypeError, ValueError):
                return self.async_abort(reason="topology_record_in_use")
        return self.async_show_form(step_id="topology_domain_edit", data_schema=vol.Schema({
            vol.Required("name", default=current["name"]): str,
            vol.Required("kind", default=current["kind"]): self._topology_select([
                {"value": "grid", "label": "Grid / Netz"},
                {"value": "off_grid", "label": "Off-grid / Inselbetrieb"},
            ]),
        }))

    async def async_step_topology_connection_add(self, user_input=None):
        config = self._electrical_topology_config()
        if user_input is not None:
            config["connections"].append({
                "id": uuid4().hex, "device_id": user_input["device_id"],
                "output_id": user_input["output_id"], "kind": user_input["kind"],
                "circuit_id": user_input.get("circuit_id") or None,
                "load_domain_id": user_input.get("load_domain_id") or None,
            })
            try:
                self._set_electrical_topology_draft(config)
                return await self.async_step_topology_connections()
            except (TypeError, ValueError):
                return self.async_abort(reason="invalid_electrical_topology")
        circuits = [
            {"value": key, "label": item["name"]} for key, item in config["circuits"].items()
        ]
        domains = [{"value": "", "label": "—"}] + [
            {"value": key, "label": item["name"]} for key, item in config["load_domains"].items()
        ]
        return self.async_show_form(step_id="topology_connection_add", data_schema=vol.Schema({
            vol.Required("device_id"): self._topology_select(self._group_device_choices()),
            vol.Required("output_id"): str,
            vol.Required("kind"): self._topology_select([
                {"value": "grid", "label": "Netzausgang"},
                {"value": "off_grid", "label": "Off-Grid-Ausgang"},
            ]),
            vol.Required("circuit_id"): self._topology_select(circuits),
            vol.Optional("load_domain_id", default=""): self._topology_select(domains),
        }))

    async def async_step_topology_connection_edit_select(self, user_input=None):
        config = self._electrical_topology_config()
        choices = self._topology_connection_choices(config["connections"])
        if user_input is not None:
            self._active_topology_connection_id = str(user_input["record_id"])
            return await self.async_step_topology_connection_edit()
        return self.async_show_form(step_id="topology_connection_edit_select", data_schema=vol.Schema({
            vol.Required("record_id"): self._topology_select(choices),
        }))

    async def async_step_topology_connection_edit(self, user_input=None):
        config = self._electrical_topology_config()
        connection_id = getattr(self, "_active_topology_connection_id", "")
        current = next((item for item in config["connections"] if item["id"] == connection_id), None)
        if current is None:
            return self.async_abort(reason="topology_record_missing")
        if user_input is not None:
            config["connections"] = [item for item in config["connections"] if item["id"] != connection_id]
            config["connections"].append({
                "id": connection_id, "device_id": user_input["device_id"],
                "output_id": user_input["output_id"], "kind": user_input["kind"],
                "circuit_id": user_input.get("circuit_id") or None,
                "load_domain_id": user_input.get("load_domain_id") or None,
            })
            try:
                self._set_electrical_topology_draft(config)
                return await self.async_step_topology_connections()
            except (TypeError, ValueError):
                return self.async_abort(reason="invalid_electrical_topology")
        circuits = [
            {"value": key, "label": item["name"]} for key, item in config["circuits"].items()
        ]
        domains = [{"value": "", "label": "—"}] + [
            {"value": key, "label": item["name"]} for key, item in config["load_domains"].items()
        ]
        devices = self._group_device_choices(include_members=(current["device_id"],))
        return self.async_show_form(step_id="topology_connection_edit", data_schema=vol.Schema({
            vol.Required("device_id", default=current["device_id"]): self._topology_select(devices),
            vol.Required("output_id", default=current["output_id"]): str,
            vol.Required("kind", default=current["kind"]): self._topology_select([
                {"value": "grid", "label": "Netzausgang"},
                {"value": "off_grid", "label": "Off-Grid-Ausgang"},
            ]),
            vol.Required("circuit_id", default=current["circuit_id"]): self._topology_select(circuits),
            vol.Optional("load_domain_id", default=current["load_domain_id"] or ""): self._topology_select(domains),
        }))

    async def _topology_remove_step(self, user_input, *, collection, step_id):
        config = self._electrical_topology_config()
        records = config[collection]
        if user_input is not None:
            selected_id = str(user_input.get("record_id") or "")
            if collection == "circuits" and any(
                item.get("circuit_id") == selected_id or item.get("parent_circuit_id") == selected_id
                for item in [*config["connections"], *config["circuits"].values()]
            ):
                return self.async_show_form(
                    step_id=step_id,
                    data_schema=vol.Schema({
                        vol.Required("record_id"): self._topology_select(
                            self._topology_connection_choices(records)
                            if collection == "connections"
                            else [
                                {"value": key, "label": item["name"]}
                                for key, item in records.items()
                            ]
                        )
                    }),
                    errors={"base": "topology_record_in_use"},
                )
            if collection == "load_domains" and any(
                item.get("load_domain_id") == selected_id for item in config["connections"]
            ):
                return self.async_show_form(
                    step_id=step_id,
                    data_schema=vol.Schema({
                        vol.Required("record_id"): self._topology_select(
                            [
                                {"value": key, "label": item["name"]}
                                for key, item in records.items()
                            ]
                        )
                    }),
                    errors={"base": "topology_record_in_use"},
                )
            if collection == "connections":
                config[collection] = [item for item in records if item["id"] != selected_id]
            else:
                records.pop(selected_id, None)
            self._set_electrical_topology_draft(config)
            next_step = {
                "circuits": self.async_step_topology_circuits,
                "load_domains": self.async_step_topology_domains,
                "connections": self.async_step_topology_connections,
            }[collection]
            return await next_step()
        if collection == "connections":
            choices = self._topology_connection_choices(records)
        else:
            choices = [{"value": key, "label": item["name"]} for key, item in records.items()]
        return self.async_show_form(step_id=step_id, data_schema=vol.Schema({
            vol.Required("record_id"): self._topology_select(choices),
        }))

    async def async_step_topology_circuit_remove(self, user_input=None):
        return await self._topology_remove_step(user_input, collection="circuits", step_id="topology_circuit_remove")

    async def async_step_topology_domain_remove(self, user_input=None):
        return await self._topology_remove_step(user_input, collection="load_domains", step_id="topology_domain_remove")

    async def async_step_topology_connection_remove(self, user_input=None):
        return await self._topology_remove_step(user_input, collection="connections", step_id="topology_connection_remove")

    async def async_step_systems_groups(
        self, user_input: dict[str, Any] | None = None
    ):
        """Open the persistent device and battery-group editor."""

        menu_options = ["group_create"]
        if self._group_choices():
            menu_options.extend(("group_edit_select", "group_remove"))
        return self.async_show_menu(
            step_id="systems_groups", menu_options=menu_options
        )

    def _group_config(self):
        """Read groups and include the safe one-time legacy-system migration."""

        options = self.config_entry.options
        return migrate_single_device_group(
            options.get(CONF_BATTERY_GROUPS),
            setup_map=options.get(CONF_NATIVE_ZENDURE_DEVICE_SETUPS),
            selected_device_id=options.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE),
        )

    def _group_device_choices(self, *, include_members=()):
        """Build safe display labels for configured systems and saved members."""

        options = self.config_entry.options
        setup_map = options.get(CONF_NATIVE_ZENDURE_DEVICE_SETUPS, {})
        records = setup_map.get("devices", {}) if isinstance(setup_map, Mapping) else {}
        choices = {}
        if isinstance(records, Mapping):
            for device_id, record in records.items():
                if not isinstance(device_id, str) or not isinstance(record, Mapping):
                    continue
                if record.get("setup_status") != SETUP_COMPLETE:
                    continue
                name = str(record.get("display_name") or record.get("model") or "Zendure")
                model = str(record.get("model") or "").strip()
                if model and model.casefold() not in name.casefold():
                    name = f"{name} – {model}"
                suffix = record.get("serial_suffix")
                if suffix:
                    name = f"{name} · SN {suffix}"
                # This persisted flag is a setup snapshot and may lag behind
                # the live native inventory. Device choice must not show a
                # configured, reachable system as offline based on stale data.
                choices[device_id] = name
        groups = self._group_config()
        for group in groups["groups"].values():
            for device_id in group["members"]:
                if device_id not in choices:
                    public_suffix = hashlib.sha256(device_id.encode()).hexdigest()[:6]
                    choices[device_id] = f"Offline / derzeit nicht erkannt ({public_suffix})"
        for device_id in include_members:
            if device_id not in choices:
                public_suffix = hashlib.sha256(device_id.encode()).hexdigest()[:6]
                choices[device_id] = f"Offline / derzeit nicht erkannt ({public_suffix})"
        label_counts: dict[str, int] = {}
        for label in choices.values():
            normalized = label.casefold()
            label_counts[normalized] = label_counts.get(normalized, 0) + 1
        for device_id, label in tuple(choices.items()):
            if label_counts.get(label.casefold(), 0) <= 1:
                continue
            record = records.get(device_id, {}) if isinstance(records, Mapping) else {}
            serial_suffix = (
                str(record.get("serial_suffix") or "").strip()
                if isinstance(record, Mapping)
                else ""
            )
            suffix = serial_suffix or hashlib.sha256(device_id.encode()).hexdigest()[:6]
            marker = "SN" if serial_suffix else "ID"
            choices[device_id] = f"{label} · {marker} {suffix}"
        return [
            {"value": device_id, "label": label}
            for device_id, label in sorted(choices.items(), key=lambda item: item[1].casefold())
        ]

    def _pv_source_device_choices(self, group_ids):
        """Offer only systems in the groups assigned to this sensor scope."""
        groups = self._group_config()["groups"]
        members = {
            device_id
            for group_id in group_ids
            for device_id in groups.get(group_id, {}).get("members", ())
        }
        return [
            choice
            for choice in self._group_device_choices(include_members=members)
            if choice["value"] in members
        ]

    def _group_choices(self):
        groups = self._group_config()["groups"]
        return [
            {"value": group_id, "label": group["name"]}
            for group_id, group in sorted(groups.items(), key=lambda item: item[1]["name"].casefold())
        ]

    async def async_step_group_create(self, user_input=None):
        """Collect the group identity and systems before its strategy step."""
        if user_input is not None:
            if getattr(self, "_group_wizard_draft", None) is None:
                self._group_wizard_id = uuid4().hex
                self._group_wizard_draft = dict(user_input)
            else:
                self._group_wizard_draft.update(user_input)
            return await self.async_step_group_wizard_strategy()
        return self.async_show_form(
            step_id="group_create",
            data_schema=vol.Schema(
                {
                    vol.Required("name", default=getattr(self, "_group_wizard_draft", {}).get("name", "")): str,
                    vol.Optional("members", default=getattr(self, "_group_wizard_draft", {}).get("members", [])): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=self._group_device_choices(),
                            multiple=True,
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    ),
                }
            ),
        )

    async def async_step_group_wizard_strategy(self, user_input=None):
        """Collect how the selected systems should cooperate."""
        errors = {}
        existing_scope = next((scope for scope in self._energy_scope_config()["scopes"].values()
                               if self._group_wizard_id in scope.get("group_ids", ())), {})
        ksem = existing_scope.get("grid_ksem") or {}
        for key, value in ((CONF_KSEM_HOST, ksem.get("host", self.config_entry.data.get(CONF_KSEM_HOST, ""))),
                           (CONF_KSEM_TLS, ksem.get("tls", self.config_entry.data.get(CONF_KSEM_TLS, False))),
                           (CONF_KSEM_UNIT, ksem.get("unit", self.config_entry.data.get(CONF_KSEM_UNIT, 1)))):
            self._group_wizard_draft.setdefault(key, value)
        if user_input is not None:
            for phase in ("l1", "l2", "l3"):
                self._group_wizard_draft.pop(f"phase_{phase}_entity", None)
            self._group_wizard_draft.update(user_input)
            if self._group_wizard_draft.get("phase_source") == PHASE_SOURCE_KSEM:
                if error := await _validate_ksem_input(self._group_wizard_draft):
                    errors["base"] = error
            self._group_wizard_draft["phase_entities"] = {
                phase: user_input.get(f"phase_{phase}_entity") or ""
                for phase in ("l1", "l2", "l3")
            }
            if self._group_wizard_draft.get("control_mode") == GROUP_CONTROL_PHASE:
                if self._group_wizard_draft.get("phase_source") == PHASE_SOURCE_KSEM:
                    pass  # The connection settings were validated above.
                elif self._group_wizard_draft.get("phase_source") == PHASE_SOURCE_SHELLY:
                    if not self.config_entry.data.get(CONF_SHELLY_PRO_3EM_HOST):
                        errors["base"] = "phase_shelly_not_configured"
                else:
                    entities = [
                        self._group_wizard_draft.get(f"phase_{phase}_entity")
                        or (self._group_wizard_draft.get("phase_entities") or {}).get(phase)
                        for phase in ("l1", "l2", "l3")
                    ]
                    assigned = [entity for entity in entities if entity]
                    if not assigned or len(assigned) != len(set(assigned)):
                        errors["base"] = "invalid_phase_grid_entities"
            # Optional selector fields can be omitted by some Home Assistant
            # form clients. Keep the existing value (or the normal default for
            # a new group) in the wizard draft so later topology/sensor steps
            # cannot silently reset the UPS targets.
            for key, default in (
                ("peak_import_limit_w", DEFAULT_PEAK_IMPORT_LIMIT_W),
                ("ups_charge_target_soc_pct", DEFAULT_UPS_CHARGE_TARGET_SOC_PCT),
                ("ups_reserve_soc_pct", DEFAULT_UPS_RESERVE_SOC_PCT),
            ):
                if self._group_wizard_draft.get(key) is None:
                    self._group_wizard_draft[key] = default
            if not errors:
                self._draft_electrical_topology = self._electrical_topology_config()
                return await self.async_step_topology_circuits()
        return self.async_show_form(
            step_id="group_wizard_strategy",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Optional("control_enabled", default=self._group_wizard_draft.get("control_enabled", False)): selector.BooleanSelector(),
                    vol.Optional("control_mode", default=self._group_wizard_draft.get("control_mode", GROUP_CONTROL_AGGREGATE)): selector.SelectSelector(
                        selector.SelectSelectorConfig(options=[GROUP_CONTROL_AGGREGATE, GROUP_CONTROL_PHASE], translation_key="group_control_mode", mode=selector.SelectSelectorMode.DROPDOWN)
                    ),
                    vol.Optional("phase_source", default=self._group_wizard_draft.get("phase_source", PHASE_SOURCE_HA)): selector.SelectSelector(
                        selector.SelectSelectorConfig(options=[PHASE_SOURCE_HA, PHASE_SOURCE_SHELLY, PHASE_SOURCE_KSEM], translation_key="group_phase_source", mode=selector.SelectSelectorMode.DROPDOWN)
                    ),
                    **_ksem_schema(self._group_wizard_draft, required_host=False),
                    **{
                        vol.Optional(
                            f"phase_{phase}_entity",
                            description={"suggested_value": self._group_wizard_draft.get(f"phase_{phase}_entity")
                            or (self._group_wizard_draft.get("phase_entities") or {}).get(phase)}
                            if self._group_wizard_draft.get(f"phase_{phase}_entity")
                            or (self._group_wizard_draft.get("phase_entities") or {}).get(phase) else None,
                        ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor"))
                        for phase in ("l1", "l2", "l3")
                    },
                    vol.Optional("balancing_policy", default=self._group_wizard_draft.get("balancing_policy", "energy_weighted")): selector.SelectSelector(
                        selector.SelectSelectorConfig(options=["energy_weighted", "soc_delta"], translation_key="balancing_policy", mode=selector.SelectSelectorMode.DROPDOWN)
                    ),
                    vol.Optional("soc_delta_pct", default=self._group_wizard_draft.get("soc_delta_pct", 10)): selector.NumberSelector(
                        selector.NumberSelectorConfig(min=1, max=50, step=1, mode=selector.NumberSelectorMode.BOX)
                    ),
                    vol.Optional("objective", default=self._group_wizard_draft.get("objective", DEFAULT_GROUP_OBJECTIVE)): selector.SelectSelector(
                        selector.SelectSelectorConfig(options=sorted(GROUP_OBJECTIVES), translation_key="group_objective", mode=selector.SelectSelectorMode.DROPDOWN)
                    ),
                    vol.Optional("peak_import_limit_w", default=self._group_wizard_draft.get("peak_import_limit_w", DEFAULT_PEAK_IMPORT_LIMIT_W)): selector.NumberSelector(
                        selector.NumberSelectorConfig(min=0, max=100000, step=100, mode=selector.NumberSelectorMode.BOX, unit_of_measurement="W")
                    ),
                    vol.Optional("ups_charge_target_soc_pct", default=self._group_wizard_draft.get("ups_charge_target_soc_pct", DEFAULT_UPS_CHARGE_TARGET_SOC_PCT)): selector.NumberSelector(
                        selector.NumberSelectorConfig(min=5, max=100, step=1, mode=selector.NumberSelectorMode.BOX, unit_of_measurement="%")
                    ),
                    vol.Optional("ups_reserve_soc_pct", default=self._group_wizard_draft.get("ups_reserve_soc_pct", DEFAULT_UPS_RESERVE_SOC_PCT)): selector.NumberSelector(
                        selector.NumberSelectorConfig(min=0, max=95, step=1, mode=selector.NumberSelectorMode.BOX, unit_of_measurement="%")
                    ),
                }
            ),
        )

    async def async_step_group_wizard_back_systems(self, user_input=None):
        if getattr(self, "_active_group_id", None):
            return await self.async_step_group_edit()
        return await self.async_step_group_create()

    async def async_step_group_edit_select(self, user_input=None):
        """Select a saved group to rename or move configured devices."""

        choices = self._group_choices()
        if not choices:
            return self.async_abort(reason="no_groups")
        if user_input is not None:
            self._active_group_id = str(user_input["group_id"])
            return await self.async_step_group_edit()
        return self.async_show_form(
            step_id="group_edit_select",
            data_schema=vol.Schema(
                {vol.Required("group_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=choices, mode=selector.SelectSelectorMode.DROPDOWN)
                )}
            ),
        )

    async def async_step_group_edit(self, user_input=None):
        """Persist one group edit and atomically move selected memberships."""

        group_id = getattr(self, "_active_group_id", None)
        groups = self._group_config()
        current = groups["groups"].get(group_id)
        if current is None:
            return self.async_abort(reason="group_not_found")
        if user_input is not None:
            self._group_wizard_id = group_id
            self._group_wizard_draft = {**current, **user_input}
            self._draft_electrical_topology = self._electrical_topology_config()
            return await self.async_step_group_wizard_strategy()
        schema = vol.Schema(
            {
                vol.Required("name"): str,
                vol.Optional("members", default=[]): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=self._group_device_choices(
                            include_members=current["members"]
                        ),
                        multiple=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="group_edit",
            data_schema=self.add_suggested_values_to_schema(
                schema,
                {
                    "name": current["name"],
                    "members": current["members"],
                },
            ),
        )

    async def async_step_group_remove(self, user_input=None):
        """Remove only the selected group, leaving its devices ungrouped."""

        choices = self._group_choices()
        if not choices:
            return self.async_abort(reason="no_groups")
        if user_input is not None:
            options = dict(self.config_entry.options)
            options[CONF_BATTERY_GROUPS] = remove_group(
                self._group_config(),
                str(user_input["group_id"]),
            )
            return self.async_create_entry(title="", data=options)
        return self.async_show_form(
            step_id="group_remove",
            data_schema=vol.Schema(
                {vol.Required("group_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=choices, mode=selector.SelectSelectorMode.DROPDOWN)
                )}
            ),
        )

    async def async_step_smart_mode(
        self, user_input: dict[str, Any] | None = None
    ):
        """Choose whether Zendure devices should stay in Smart Mode 1 at idle."""

        if user_input is not None:
            options = dict(self.config_entry.options)
            options.update(self._working_options)
            options[CONF_NATIVE_ZENDURE_ALWAYS_SMART_MODE_1] = bool(
                user_input.get(CONF_NATIVE_ZENDURE_ALWAYS_SMART_MODE_1, True)
            )
            return self.async_create_entry(title="", data=options)

        return self.async_show_form(
            step_id="smart_mode",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_NATIVE_ZENDURE_ALWAYS_SMART_MODE_1,
                        default=bool(
                            self.config_entry.options.get(
                                CONF_NATIVE_ZENDURE_ALWAYS_SMART_MODE_1, True
                            )
                        ),
                    ): selector.BooleanSelector(),
                }
            ),
        )

    async def async_step_dashboard(self, user_input: dict[str, Any] | None = None):
        """Configure the optional standalone HEMS dashboard."""

        if user_input is not None:
            if "_portal_action" in user_input:
                portal_steps = {
                    "systems_groups": self.async_step_systems_groups,
                    "group_create": self.async_step_group_create,
                    "group_edit_select": self.async_step_group_edit_select,
                    "group_remove": self.async_step_group_remove,
                    "energy_scopes": self.async_step_energy_scopes,
                    "electrical_topology": self.async_step_electrical_topology,
                    "cell_protection_settings": self.async_step_cell_protection_settings,
                    "external_cooling": self.async_step_external_cooling,
                }
                portal_step = user_input.get("_portal_action")
                if portal_step not in portal_steps:
                    return self.async_abort(reason="invalid_portal_action")
                return await portal_steps[portal_step]()
            options = dict(self.config_entry.options)
            options[CONF_HEMS_DASHBOARD_ENABLED] = bool(
                user_input.get(CONF_HEMS_DASHBOARD_ENABLED, False)
            )
            return self.async_create_entry(title="", data=options)

        return self.async_show_form(
            step_id="dashboard",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_HEMS_DASHBOARD_ENABLED,
                        default=bool(
                            self.config_entry.options.get(
                                CONF_HEMS_DASHBOARD_ENABLED, False
                            )
                        ),
                    ): selector.BooleanSelector(),
                },
                # The portal passes a private dispatch key through this gateway.
                extra=vol.ALLOW_EXTRA,
            ),
        )

    async def async_step_external_cooling(
        self, user_input: dict[str, Any] | None = None
    ):
        """Choose which configured Zendure system will use an external fan."""

        setup_map = self.config_entry.options.get(
            CONF_NATIVE_ZENDURE_DEVICE_SETUPS, {}
        )
        devices = setup_map.get("devices", {}) if isinstance(setup_map, Mapping) else {}
        choices = []
        if isinstance(devices, Mapping):
            for system_id, record in devices.items():
                if not isinstance(system_id, str) or not isinstance(record, Mapping):
                    continue
                if record.get("setup_status") not in {"configured", "setup_required"}:
                    continue
                label = str(record.get("display_name") or record.get("model") or "Zendure")
                model = str(record.get("model") or "").strip()
                if model and model.casefold() not in label.casefold():
                    label = f"{label} – {model}"
                if record.get("serial_suffix"):
                    label = f"{label} · SN {record['serial_suffix']}"
                choices.append({"value": system_id, "label": label})
        choices.sort(key=lambda item: item["label"].casefold())
        if not choices:
            return self.async_abort(reason="external_cooling_no_devices")

        if user_input is not None:
            system_id = user_input.get("system_id")
            if system_id not in {item["value"] for item in choices}:
                return self.async_abort(reason="external_cooling_system_missing")
            self._external_cooling_system_id = str(system_id)
            return await self.async_step_external_cooling_fan()

        return self.async_show_form(
            step_id="external_cooling",
            data_schema=vol.Schema(
                {
                    vol.Required("system_id"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=choices,
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
        )

    async def async_step_external_cooling_fan(
        self, user_input: dict[str, Any] | None = None
    ):
        """Assign or remove only the external fan entity for one system."""

        system_id = getattr(self, "_external_cooling_system_id", None)
        setup_map = self.config_entry.options.get(
            CONF_NATIVE_ZENDURE_DEVICE_SETUPS, {}
        )
        devices = setup_map.get("devices", {}) if isinstance(setup_map, Mapping) else {}
        record = devices.get(system_id) if isinstance(devices, Mapping) else None
        if not isinstance(record, Mapping):
            return self.async_abort(reason="external_cooling_system_missing")

        current = self.config_entry.options.get(CONF_EXTERNAL_COOLING, {})
        current = current if isinstance(current, Mapping) else {}
        current_record = current.get(system_id, {})
        current_record = current_record if isinstance(current_record, Mapping) else {}
        current_entity = current_record.get(CONF_EXTERNAL_COOLING_FAN_ENTITY)
        if user_input is not None:
            updated = dict(current)
            if user_input.get("clear_mapping") is True:
                updated.pop(system_id, None)
            else:
                entity_id = user_input.get(CONF_EXTERNAL_COOLING_FAN_ENTITY)
                if not isinstance(entity_id, str) or "." not in entity_id:
                    return self.async_abort(reason="external_cooling_fan_required")
                if entity_id.split(".", 1)[0] not in {"fan", "switch"}:
                    return self.async_abort(reason="external_cooling_fan_required")
                updated_record = dict(current_record)
                updated_record[CONF_EXTERNAL_COOLING_FAN_ENTITY] = entity_id
                updated[system_id] = updated_record
            options = dict(self.config_entry.options)
            if updated:
                options[CONF_EXTERNAL_COOLING] = updated
            else:
                options.pop(CONF_EXTERNAL_COOLING, None)
            return self.async_create_entry(title="", data=options)

        schema = {
            vol.Optional("clear_mapping", default=False): selector.BooleanSelector()
        }
        if current_entity:
            schema[
                vol.Optional(
                    CONF_EXTERNAL_COOLING_FAN_ENTITY,
                    default=current_entity,
                )
            ] = selector.EntitySelector(
                selector.EntitySelectorConfig(
                    filter=[{"domain": "fan"}, {"domain": "switch"}]
                )
            )
        else:
            schema[vol.Optional(CONF_EXTERNAL_COOLING_FAN_ENTITY)] = selector.EntitySelector(
                selector.EntitySelectorConfig(
                    filter=[{"domain": "fan"}, {"domain": "switch"}]
                )
            )
        return self.async_show_form(
            step_id="external_cooling_fan",
            data_schema=vol.Schema(schema),
            description_placeholders={
                "system_name": str(
                    record.get("display_name") or record.get("model") or "Zendure"
                )
            },
        )

    async def async_step_native_zendure(
        self, user_input: dict[str, Any] | None = None
    ):
        """Validate the App Token and discover devices without storing MQTT data."""

        errors: dict[str, str] = {}
        if user_input is not None:
            token = resolve_app_token_input(
                user_input.get(CONF_NATIVE_ZENDURE_APP_TOKEN),
                self.config_entry.options.get(CONF_NATIVE_ZENDURE_APP_TOKEN),
            )
            try:
                from homeassistant.helpers.aiohttp_client import async_get_clientsession

                session = async_get_clientsession(self.hass)

                async def post_json(url: str, **kwargs: Any):
                    async with session.post(url, **kwargs) as response:
                        payload = await response.json(content_type=None)

                    class Response:
                        async def json(self):
                            return payload

                    return Response()

                try:
                    self._native_bootstrap = await ZendureCloudClient(
                        post_json
                    ).async_discover(token)
                except ZendureCloudError as error:
                    if error.reason not in {"cannot_connect", "timeout"}:
                        raise
                    options = self.config_entry.options
                    if token != options.get(CONF_NATIVE_ZENDURE_APP_TOKEN):
                        raise
                    setups = options.get(CONF_NATIVE_ZENDURE_DEVICE_SETUPS, {})
                    records = setups.get("devices", {}) if isinstance(setups, Mapping) else {}
                    self._native_bootstrap = cached_local_bootstrap(
                        records, options.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE),
                        frozenset(),
                    )
                    if self._native_bootstrap is None:
                        raise
                self._native_token = token
                self._native_controller_candidate = None
                self._native_setup_map = reconcile_device_setups(
                    self._native_bootstrap.devices,
                    self.config_entry.options.get(CONF_NATIVE_ZENDURE_DEVICE_SETUPS),
                    legacy_selected_device=self.config_entry.options.get(
                        CONF_NATIVE_ZENDURE_SELECTED_DEVICE
                    ),
                    legacy_transport=self.config_entry.options.get(
                        CONF_NATIVE_ZENDURE_CONTROL_TRANSPORT
                    ),
                )
                return await self.async_step_native_zendure_device()
            except ZendureCloudError as error:
                errors["base"] = error.reason
            except Exception:
                errors["base"] = "cannot_connect"

        return self.async_show_form(
            step_id="native_zendure",
            data_schema=self._native_token_schema(),
            errors=errors,
        )

    def _native_token_schema(self) -> vol.Schema:
        configured = bool(
            self.config_entry.options.get(CONF_NATIVE_ZENDURE_APP_TOKEN)
        )
        token_key = (
            vol.Optional(
                CONF_NATIVE_ZENDURE_APP_TOKEN,
                default=STORED_APP_TOKEN_MASK,
            )
            if configured
            else vol.Required(CONF_NATIVE_ZENDURE_APP_TOKEN)
        )
        schema: dict[Any, Any] = {
            token_key: selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            )
        }
        return vol.Schema(schema)

    async def async_step_native_zendure_device(
        self, user_input: dict[str, Any] | None = None
    ):
        """Select one test system while retaining all devices for observation."""

        if self._native_bootstrap is None or self._native_token is None:
            return await self.async_step_native_zendure()

        devices = self._native_bootstrap.devices
        if self._native_setup_map is None:
            self._native_setup_map = reconcile_device_setups(
                devices,
                self.config_entry.options.get(CONF_NATIVE_ZENDURE_DEVICE_SETUPS),
                legacy_selected_device=self.config_entry.options.get(
                    CONF_NATIVE_ZENDURE_SELECTED_DEVICE
                ),
                legacy_transport=self.config_entry.options.get(
                    CONF_NATIVE_ZENDURE_CONTROL_TRANSPORT
                ),
            )
        pending = next(
            (
                item.candidate.candidate_id
                for item in devices
                if item.candidate.supported
                and self._native_setup_map["devices"].get(
                    item.candidate.candidate_id, {}
                ).get("setup_status") != SETUP_COMPLETE
            ),
            None,
        )
        if pending is None:
            return await self.async_step_native_zendure_controller()
        if user_input is not None:
            selected = str(user_input[CONF_NATIVE_ZENDURE_SELECTED_DEVICE])
            valid = {item.candidate.candidate_id for item in devices}
            if selected not in valid or (pending is not None and selected != pending):
                return self.async_show_form(
                    step_id="native_zendure_device",
                    data_schema=self._native_device_schema(
                        devices,
                        bool(user_input.get(
                            CONF_NATIVE_ZENDURE_CONTROL_ENABLED,
                            self.config_entry.options.get(
                                CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False
                            ),
                        )),
                        self.config_entry.options,
                        target_device_id=pending,
                    ),
                    errors={"base": "device_not_found"},
                    description_placeholders={
                        "device_summary": self._native_device_summary(devices)
                    },
                )
            options = dict(self.config_entry.options)
            options.update(self._working_options)
            options[CONF_NATIVE_ZENDURE_APP_TOKEN] = self._native_token
            selected_device = next(
                item for item in devices
                if item.candidate.candidate_id == selected
            )
            if not selected_device.candidate.supported:
                return self.async_show_form(
                    step_id="native_zendure_device",
                    data_schema=self._native_device_schema(
                        devices,
                        bool(options.get(CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False)),
                        options,
                        target_device_id=pending,
                    ),
                    errors={"base": "unsupported_device"},
                    description_placeholders={
                        "device_summary": self._native_device_summary(devices)
                    },
                )
            chosen_transport = _requested_native_transport(
                user_input, selected_device.candidate.identity
            )
            ip_error, zensdk_ip, clear_zensdk_ip = _validate_native_zensdk_ip(
                user_input, selected_device.candidate.identity
            )
            if ip_error is not None:
                return self.async_show_form(
                    step_id="native_zendure_device",
                    data_schema=self._native_device_schema(
                        devices,
                        bool(options.get(CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False)),
                        options,
                        target_device_id=selected if pending is not None else None,
                    ),
                    errors={"base": ip_error},
                    description_placeholders={
                        "device_summary": self._native_device_summary(devices)
                    },
                )
            if chosen_transport not in _native_transport_options(
                selected_device.candidate.identity
            ):
                return self.async_show_form(
                    step_id="native_zendure_device",
                    data_schema=self._native_device_schema(
                        devices,
                        bool(options.get(CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False)),
                        options,
                        target_device_id=pending,
                    ),
                    errors={"base": "device_not_found"},
                    description_placeholders={
                        "device_summary": self._native_device_summary(devices)
                    },
                )
            # Native control is an integration-wide gate. The form is also
            # shown while configuring non-selected group members, so persist
            # its submitted value regardless of which device is being set up.
            options[CONF_NATIVE_ZENDURE_CONTROL_ENABLED] = bool(
                user_input.get(
                    CONF_NATIVE_ZENDURE_CONTROL_ENABLED,
                    options.get(CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False),
                )
            )
            if chosen_transport is ZendureTransport.LOCAL_MQTT:
                server = str(
                    user_input.get(CONF_NATIVE_ZENDURE_LOCAL_MQTT_SERVER, "")
                ).strip()
                if not server:
                    return self.async_show_form(
                        step_id="native_zendure_device",
                        data_schema=self._native_device_schema(
                            devices,
                            bool(user_input.get(
                                CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False
                            )),
                            options,
                            target_device_id=selected,
                        ),
                        errors={"base": "local_mqtt_required"},
                        description_placeholders={
                            "device_summary": self._native_device_summary(devices)
                        },
                    )
                options[CONF_NATIVE_ZENDURE_LOCAL_MQTT_SERVER] = server
                local_port = int(
                    user_input.get(CONF_NATIVE_ZENDURE_LOCAL_MQTT_PORT, 1883)
                )
                options[CONF_NATIVE_ZENDURE_LOCAL_MQTT_PORT] = local_port
                options[CONF_NATIVE_ZENDURE_LOCAL_MQTT_USERNAME] = str(
                    user_input.get(CONF_NATIVE_ZENDURE_LOCAL_MQTT_USERNAME, "")
                ).strip()
                options[CONF_NATIVE_ZENDURE_LOCAL_MQTT_PASSWORD] = (
                    resolve_app_token_input(
                        user_input.get(CONF_NATIVE_ZENDURE_LOCAL_MQTT_PASSWORD),
                        options.get(CONF_NATIVE_ZENDURE_LOCAL_MQTT_PASSWORD),
                    )
                )
                wifi_ssid = str(
                    user_input.get(CONF_NATIVE_ZENDURE_LEGACY_WIFI_SSID, "")
                ).strip()
                wifi_password = resolve_app_token_input(
                    user_input.get(CONF_NATIVE_ZENDURE_LEGACY_WIFI_PASSWORD),
                    options.get(CONF_NATIVE_ZENDURE_LEGACY_WIFI_PASSWORD),
                )
                if wifi_ssid:
                    options[CONF_NATIVE_ZENDURE_LEGACY_WIFI_SSID] = wifi_ssid
                if wifi_password:
                    options[CONF_NATIVE_ZENDURE_LEGACY_WIFI_PASSWORD] = wifi_password
                if bool(user_input.get(CONF_NATIVE_ZENDURE_LEGACY_PROVISION, False)):
                    if local_port != 1883:
                        return self.async_show_form(
                            step_id="native_zendure_device",
                            data_schema=self._native_device_schema(
                                devices,
                                bool(options.get(CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False)),
                                options,
                            ),
                            errors={"base": "legacy_port_required"},
                            description_placeholders={
                                "device_summary": self._native_device_summary(devices)
                            },
                        )
                    if not wifi_ssid or not wifi_password:
                        return self.async_show_form(
                            step_id="native_zendure_device",
                            data_schema=self._native_device_schema(
                                devices,
                                bool(options.get(CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False)),
                                options,
                            ),
                            errors={"base": "legacy_wifi_required"},
                            description_placeholders={
                                "device_summary": self._native_device_summary(devices)
                            },
                        )
                    identity = selected_device.candidate.identity
                    try:
                        if not identity.device_id:
                            raise ValueError("legacy_device_id_missing")
                        await async_provision_legacy_device(
                            self.hass,
                            serial_number=str(identity.serial_number or ""),
                            display_name=selected_device.candidate.display_name,
                            mqtt_server=server,
                            wifi_ssid=wifi_ssid,
                            wifi_password=wifi_password,
                        )
                    except Exception as error:
                        reason = str(error) or type(error).__name__
                        allowed = {
                            "legacy_ble_device_not_found",
                            "legacy_device_id_missing",
                        }
                        return self.async_show_form(
                            step_id="native_zendure_device",
                            data_schema=self._native_device_schema(
                                devices,
                                bool(options.get(CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False)),
                                options,
                            ),
                            errors={
                                "base": reason if reason in allowed else "legacy_provision_failed"
                            },
                            description_placeholders={
                                "device_summary": self._native_device_summary(devices)
                            },
                        )
            self._native_setup_map = save_device_setup(
                self._native_setup_map, selected, chosen_transport.value
            )
            if selected_device.candidate.identity.product_model and (
                (selected_matrix := resolve_zendure_device(
                    selected_device.candidate.identity
                )) is not None
                and selected_matrix.profile_key == ACE1500_PROFILE_KEY
            ):
                ace_mode = str(
                    user_input.get(ACE1500_MODE_KEY, ACE1500_DEFAULT_MODE)
                )
                if ace_mode not in {
                    ACE1500_MODE_HUB_PAIRED,
                    ACE1500_MODE_STANDALONE,
                }:
                    return self.async_show_form(
                        step_id="native_zendure_device",
                        data_schema=self._native_device_schema(
                            devices,
                            bool(options.get(CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False)),
                            options,
                            target_device_id=selected,
                        ),
                        errors={"base": "invalid_ace1500_mode"},
                        description_placeholders={
                            "device_summary": self._native_device_summary(devices)
                        },
                    )
                self._native_setup_map["devices"][selected][ACE1500_MODE_KEY] = (
                    ace_mode
                )
            self._native_setup_map = _update_native_zensdk_ip(
                self._native_setup_map,
                selected,
                zensdk_ip,
                clear=clear_zensdk_ip,
                clear_blank=pending is not None,
            )
            options[CONF_NATIVE_ZENDURE_DEVICE_SETUPS] = self._native_setup_map
            self._working_options = options
            # The device just configured is the user's most recent explicit
            # choice. Offer it on the final controller page without changing
            # the active controller until that page is submitted.
            self._native_controller_candidate = selected
            migration = self.config_entry.data.get("v5_migration")
            if isinstance(migration, Mapping):
                from .v5_migration import confirm_native_binding

                data = dict(self.config_entry.data)
                data["v5_migration"] = confirm_native_binding(
                    migration,
                    native_candidate_id=selected,
                )
                self.hass.config_entries.async_update_entry(
                    self.config_entry,
                    data=data,
                )
            next_pending = next(
                (
                    item.candidate.candidate_id
                    for item in devices
                    if item.candidate.supported
                    and self._native_setup_map["devices"].get(
                        item.candidate.candidate_id, {}
                    ).get("setup_status") != SETUP_COMPLETE
                ),
                None,
            )
            if next_pending is not None:
                return self.async_show_form(
                    step_id="native_zendure_device",
                    data_schema=self._native_device_schema(
                        devices,
                        bool(options.get(CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False)),
                        options,
                        target_device_id=next_pending,
                    ),
                    description_placeholders={
                        "device_summary": self._native_device_summary(devices)
                    },
                )
            return await self.async_step_native_zendure_controller()

        return self.async_show_form(
            step_id="native_zendure_device",
            data_schema=self._native_device_schema(
                devices,
                bool(self.config_entry.options.get(
                    CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False
                )),
                self.config_entry.options,
                target_device_id=pending,
            ),
            description_placeholders={
                "device_summary": self._native_device_summary(devices)
            },
        )

    async def async_step_native_zendure_controller(
        self, user_input: dict[str, Any] | None = None
    ):
        """Choose explicitly which configured system receives single-device control."""

        if self._native_bootstrap is None or self._native_token is None:
            return await self.async_step_native_zendure()

        devices = self._native_bootstrap.devices
        options = dict(self.config_entry.options)
        options.update(self._working_options)
        setup_map = self._native_setup_map or reconcile_device_setups(
            devices,
            options.get(CONF_NATIVE_ZENDURE_DEVICE_SETUPS),
            legacy_selected_device=options.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE),
            legacy_transport=options.get(CONF_NATIVE_ZENDURE_CONTROL_TRANSPORT),
        )
        setup_records = setup_map.get("devices", {})
        choices = {
            item.candidate.candidate_id: item
            for item in devices
            if item.candidate.supported
            and isinstance(setup_records.get(item.candidate.candidate_id), Mapping)
            and setup_records[item.candidate.candidate_id].get("setup_status")
            == SETUP_COMPLETE
        }
        if not choices:
            return await self.async_step_native_zendure_device()

        errors: dict[str, str] = {}
        if user_input is not None:
            selected_id = str(user_input.get(CONF_NATIVE_ZENDURE_ACTIVE_DEVICE, ""))
            if selected_id not in choices:
                errors["base"] = "controller_device_not_configured"
            else:
                selected_device = choices[selected_id]
                setup_record = setup_records[selected_id]
                configured_transport = setup_record.get("transport")
                try:
                    transport = ZendureTransport(str(configured_transport))
                except ValueError:
                    transport = ZendureTransport.CLOUD_MQTT
                if transport not in _native_transport_options(
                    selected_device.candidate.identity
                ):
                    transport = (
                        preferred_local_transport(selected_device.candidate.identity)
                        or ZendureTransport.CLOUD_MQTT
                    )
                options[CONF_NATIVE_ZENDURE_APP_TOKEN] = self._native_token
                options[CONF_NATIVE_ZENDURE_DEVICE_SETUPS] = setup_map
                options[CONF_NATIVE_ZENDURE_SELECTED_DEVICE] = selected_id
                options[CONF_NATIVE_ZENDURE_CONTROL_TRANSPORT] = transport.value
                options[CONF_NATIVE_ZENDURE_CONTROL_ENABLED] = bool(
                    user_input.get(
                        CONF_NATIVE_ZENDURE_CONTROL_ENABLED,
                        options.get(CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False),
                    )
                )
                return self.async_create_entry(title="", data=options)

        selected_default = self._native_controller_candidate
        if selected_default not in choices:
            selected_default = options.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE)
        if selected_default not in choices:
            selected_default = next(iter(choices))
        return self.async_show_form(
            step_id="native_zendure_controller",
            data_schema=self._native_controller_schema(
                choices,
                selected_default,
                bool(options.get(CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False)),
            ),
            errors=errors,
            description_placeholders={
                "device_summary": self._native_device_summary(devices),
            },
        )

    @staticmethod
    def _native_controller_schema(
        devices, selected_default: str, control_enabled: bool
    ) -> vol.Schema:
        device_choices = [
            {
                "value": device_id,
                "label": native_device_label(
                    item.candidate.display_name,
                    item.candidate.identity.product_model,
                    item.pack_count,
                ),
            }
            for device_id, item in devices.items()
        ]
        return vol.Schema(
            {
                vol.Required(
                    CONF_NATIVE_ZENDURE_ACTIVE_DEVICE,
                    default=selected_default,
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=device_choices,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(
                    CONF_NATIVE_ZENDURE_CONTROL_ENABLED,
                    default=control_enabled,
                ): selector.BooleanSelector(),
            }
        )

    @staticmethod
    def _native_device_schema(
        devices,
        native_control_enabled: bool = False,
        stored_options: dict[str, Any] | None = None,
        target_device_id: str | None = None,
    ) -> vol.Schema:
        options = stored_options or {}
        setup_map = options.get(CONF_NATIVE_ZENDURE_DEVICE_SETUPS, {})
        setup_records = (
            setup_map.get("devices", {})
            if isinstance(setup_map, Mapping)
            else {}
        )
        device_record = (
            setup_records.get(target_device_id, {})
            if isinstance(setup_records, Mapping) and target_device_id
            else {}
        )
        stored_transport = device_record.get("transport") or (
            options.get(CONF_NATIVE_ZENDURE_CONTROL_TRANSPORT)
            if target_device_id is None
            or target_device_id == options.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE)
            else None
        )
        if stored_transport not in {item.value for item in ZendureTransport}:
            selected_id = options.get(CONF_NATIVE_ZENDURE_SELECTED_DEVICE)
            selected_item = next(
                (
                    item for item in devices
                    if item.candidate.candidate_id == selected_id
                ),
                None,
            )
            inherited = (
                preferred_local_transport(selected_item.candidate.identity)
                if stored_options is not None and selected_item is not None
                else None
            )
            # Legacy Local MQTT is usable only after the physical device has
            # accepted its broker configuration and publishes fresh properties
            # there. Older entries have no explicit choice, so start them on
            # the reliable Cloud path instead of silently selecting Local.
            if inherited is ZendureTransport.LOCAL_MQTT:
                inherited = None
            stored_transport = (
                inherited.value
                if inherited is not None
                else ZendureTransport.CLOUD_MQTT.value
            )
        transport_devices = [
            item for item in devices
            if target_device_id is None
            or item.candidate.candidate_id == target_device_id
        ]
        available_transports = sorted(
            {
                transport.value
                for item in transport_devices
                for transport in _native_transport_options(item.candidate.identity)
            },
            key=lambda value: (
                value != ZendureTransport.CLOUD_MQTT.value,
                value,
            ),
        )
        zensdk_devices = [
            item
            for item in transport_devices
            if (
                (matrix := resolve_zendure_device(item.candidate.identity))
                is not None
                and matrix.transport(ZendureTransport.ZENSDK).read
                is not VerificationLevel.UNSUPPORTED
            )
        ]
        device_choices = [
            {
                "value": item.candidate.candidate_id,
                "label": native_device_label(
                    item.candidate.display_name,
                    item.candidate.identity.product_model,
                    item.pack_count,
                ),
            }
            for item in devices
            if item.candidate.supported
            and (
                target_device_id is None
                or item.candidate.candidate_id == target_device_id
            )
        ]
        device_choice_ids = {item["value"] for item in device_choices}
        selected_device_default = target_device_id
        if selected_device_default not in device_choice_ids:
            selected_device_default = options.get(
                CONF_NATIVE_ZENDURE_SELECTED_DEVICE
            )
        if selected_device_default not in device_choice_ids:
            selected_device_default = (
                device_choices[0]["value"] if len(device_choices) == 1 else None
            )
        selected_device_key = (
            vol.Required(
                CONF_NATIVE_ZENDURE_SELECTED_DEVICE,
                default=selected_device_default,
            )
            if selected_device_default is not None
            else vol.Required(CONF_NATIVE_ZENDURE_SELECTED_DEVICE)
        )
        schema = {
                selected_device_key:
                    selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=device_choices,
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    ),
                vol.Required(
                    CONF_NATIVE_ZENDURE_CONTROL_TRANSPORT,
                    default=stored_transport,
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=available_transports,
                        translation_key="zendure_transport",
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(
                    CONF_NATIVE_ZENDURE_CONTROL_ENABLED,
                    default=native_control_enabled,
                ): selector.BooleanSelector(),
            }
        target_item = next(
            (
                item for item in devices
                if target_device_id is not None
                and item.candidate.candidate_id == target_device_id
            ),
            None,
        )
        target_matrix = (
            resolve_zendure_device(target_item.candidate.identity)
            if target_item is not None
            else None
        )
        if (
            target_matrix is not None
            and target_matrix.profile_key == ACE1500_PROFILE_KEY
        ):
            ace_mode = device_record.get(ACE1500_MODE_KEY, ACE1500_DEFAULT_MODE)
            if ace_mode not in {
                ACE1500_MODE_HUB_PAIRED,
                ACE1500_MODE_STANDALONE,
            }:
                ace_mode = ACE1500_DEFAULT_MODE
            schema[vol.Required(ACE1500_MODE_KEY, default=ace_mode)] = (
                selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            ACE1500_MODE_HUB_PAIRED,
                            ACE1500_MODE_STANDALONE,
                        ],
                        translation_key="ace1500_mode",
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            )
        if zensdk_devices:
            schema.update({
                vol.Optional(
                    CONF_NATIVE_ZENDURE_ZENSDK_IP,
                    default=(
                        device_record.get("zensdk_ip", "")
                        if target_device_id is not None
                        else ""
                    ),
                ): selector.TextSelector(),
                vol.Optional(
                    CONF_NATIVE_ZENDURE_ZENSDK_IP_CLEAR,
                    default=False,
                ): selector.BooleanSelector(),
            })
        if any(
            preferred_local_transport(item.candidate.identity)
            is ZendureTransport.LOCAL_MQTT
            for item in devices
        ):
            schema.update({
                vol.Optional(
                    CONF_NATIVE_ZENDURE_LOCAL_MQTT_SERVER,
                    default=options.get(CONF_NATIVE_ZENDURE_LOCAL_MQTT_SERVER, ""),
                ): selector.TextSelector(),
                vol.Optional(
                    CONF_NATIVE_ZENDURE_LOCAL_MQTT_PORT,
                    default=options.get(CONF_NATIVE_ZENDURE_LOCAL_MQTT_PORT, 1883),
                ): selector.NumberSelector(selector.NumberSelectorConfig(
                    min=1, max=65535, mode=selector.NumberSelectorMode.BOX,
                )),
                vol.Optional(
                    CONF_NATIVE_ZENDURE_LOCAL_MQTT_USERNAME,
                    default=options.get(CONF_NATIVE_ZENDURE_LOCAL_MQTT_USERNAME, ""),
                ): selector.TextSelector(),
                vol.Optional(
                    CONF_NATIVE_ZENDURE_LOCAL_MQTT_PASSWORD,
                    default=(
                        STORED_APP_TOKEN_MASK
                        if options.get(CONF_NATIVE_ZENDURE_LOCAL_MQTT_PASSWORD)
                        else ""
                    ),
                ): selector.TextSelector(selector.TextSelectorConfig(
                    type=selector.TextSelectorType.PASSWORD
                )),
                vol.Optional(
                    CONF_NATIVE_ZENDURE_LEGACY_WIFI_SSID,
                    default=options.get(CONF_NATIVE_ZENDURE_LEGACY_WIFI_SSID, ""),
                ): selector.TextSelector(),
                vol.Optional(
                    CONF_NATIVE_ZENDURE_LEGACY_WIFI_PASSWORD,
                    default=(
                        STORED_APP_TOKEN_MASK
                        if options.get(CONF_NATIVE_ZENDURE_LEGACY_WIFI_PASSWORD)
                        else ""
                    ),
                ): selector.TextSelector(selector.TextSelectorConfig(
                    type=selector.TextSelectorType.PASSWORD
                )),
                vol.Optional(
                    CONF_NATIVE_ZENDURE_LEGACY_PROVISION,
                    default=legacy_provisioning_default(stored_transport),
                ): selector.BooleanSelector(),
            })
        return vol.Schema(schema)

    @staticmethod
    def _native_device_summary(devices) -> str:
        return "\n".join(
            native_device_summary_line(
                item.candidate.display_name,
                item.candidate.identity.product_model,
                item.pack_count,
                item.online,
            )
            for item in devices
        )

    def _debug_coordinator(self):
        """Return the loaded coordinator for this options-flow entry."""

        return self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)

    async def async_step_training(self, user_input: dict[str, Any] | None = None):
        """Route to the training action without changing integration options."""

        coordinator = self._debug_coordinator()
        if coordinator is None:
            return self.async_abort(reason="debug_integration_not_loaded")
        if coordinator.regulation_training_status["active"]:
            return await self.async_step_training_stop()
        return await self.async_step_training_start()

    async def async_step_training_start(
        self, user_input: dict[str, Any] | None = None
    ):
        """Start a bounded passive training session from the settings menu."""

        coordinator = self._debug_coordinator()
        if coordinator is None:
            return self.async_abort(reason="debug_integration_not_loaded")
        if coordinator.regulation_training_status["active"]:
            return await self.async_step_training_stop()

        if user_input is not None:
            await coordinator.async_start_regulation_training(
                duration_minutes=int(user_input["duration_minutes"]),
                direction=str(user_input["direction"]),
            )
            return await self.async_step_training_started()

        return self.async_show_form(
            step_id="training_start",
            data_schema=vol.Schema(
                {
                    vol.Required("duration_minutes", default="1440"):
                        selector.SelectSelector(
                            selector.SelectSelectorConfig(
                                options=["10", "30", "60", "120", "1440"],
                                mode=selector.SelectSelectorMode.DROPDOWN,
                            )
                        ),
                    vol.Required("direction", default="both"):
                        selector.SelectSelector(
                            selector.SelectSelectorConfig(
                                options=["both", "charge", "discharge"],
                                mode=selector.SelectSelectorMode.DROPDOWN,
                            )
                        ),
                }
            ),
        )

    async def async_step_training_stop(
        self, user_input: dict[str, Any] | None = None
    ):
        """Confirm and stop the active passive training session."""

        coordinator = self._debug_coordinator()
        if coordinator is None:
            return self.async_abort(reason="debug_integration_not_loaded")
        status = coordinator.regulation_training_status
        if not status["active"]:
            return await self.async_step_init()
        if user_input is not None:
            await coordinator.async_stop_regulation_training()
            return await self.async_step_training_stopped()

        return self.async_show_form(
            step_id="training_stop",
            data_schema=vol.Schema({}),
            description_placeholders={
                "training_end": str(status["ends_at"] or "—"),
                "sample_count": str(status["sample_count"]),
            },
        )

    async def async_step_training_started(
        self, user_input: dict[str, Any] | None = None
    ):
        """Confirm that passive training started without writing options."""

        if user_input is not None:
            return await self.async_step_init()
        return self.async_show_form(
            step_id="training_started", data_schema=vol.Schema({})
        )

    async def async_step_training_stopped(
        self, user_input: dict[str, Any] | None = None
    ):
        """Confirm that training stopped and return to integration settings."""

        if user_input is not None:
            return await self.async_step_init()
        return self.async_show_form(
            step_id="training_stopped", data_schema=vol.Schema({})
        )

    async def async_step_debug(self, user_input: dict[str, Any] | None = None):
        """Route to the current recording action without changing options."""

        coordinator = self._debug_coordinator()
        if coordinator is None:
            return self.async_abort(reason="debug_integration_not_loaded")

        status = coordinator.debug_recording_status
        if status.active:
            return await self.async_step_debug_stop()
        return await self.async_step_debug_start()

    async def async_step_debug_start(
        self, user_input: dict[str, Any] | None = None
    ):
        """Start one bounded debug recording."""

        coordinator = self._debug_coordinator()
        if coordinator is None:
            return self.async_abort(reason="debug_integration_not_loaded")
        if coordinator.debug_recording_status.active:
            return await self.async_step_debug_stop()

        if user_input is not None:
            await coordinator.async_start_debug_recording(
                duration_minutes=int(user_input["duration_minutes"])
            )
            return await self.async_step_debug_started()

        return self.async_show_form(
            step_id="debug_start",
            data_schema=vol.Schema(
                {
                    vol.Required("duration_minutes", default="10"):
                        selector.SelectSelector(
                            selector.SelectSelectorConfig(
                                options=["10", "30", "60", "120"],
                                mode=selector.SelectSelectorMode.DROPDOWN,
                            )
                        ),
                }
            ),
        )

    async def async_step_debug_stop(
        self, user_input: dict[str, Any] | None = None
    ):
        """Show current progress and optionally stop the recording."""

        coordinator = self._debug_coordinator()
        if coordinator is None:
            return self.async_abort(reason="debug_integration_not_loaded")
        status = coordinator.debug_recording_status
        if not status.active:
            return self.async_abort(reason="debug_recording_already_stopped")
        if user_input is not None:
            await coordinator.async_stop_debug_recording()
            return await self.async_step_debug_stopped()

        recording_end = (
            status.recording_end.isoformat()
            if status.recording_end is not None
            else "—"
        )
        return self.async_show_form(
            step_id="debug_stop",
            data_schema=vol.Schema({}),
            description_placeholders={
                "recording_end": recording_end,
                "sample_count": str(status.sample_count),
            },
        )

    async def async_step_debug_started(
        self, user_input: dict[str, Any] | None = None
    ):
        """Show a translated confirmation without writing integration options."""

        if user_input is not None:
            return await self.async_step_init()
        return self.async_show_form(
            step_id="debug_started",
            data_schema=vol.Schema({}),
        )

    async def async_step_debug_stopped(
        self, user_input: dict[str, Any] | None = None
    ):
        """Show a translated export confirmation without writing options."""

        if user_input is not None:
            return await self.async_step_init()
        return self.async_show_form(
            step_id="debug_stopped",
            data_schema=vol.Schema({}),
        )

    async def async_step_general(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            merged_options = self._build_merged_options(user_input)
            return self.async_create_entry(title="", data=merged_options)

        options_schema = vol.Schema(
            {
                vol.Optional(CONF_INSTALLED_PV_WP): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0,
                        max=50000,
                        step=10,
                        mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="Wp",
                    )
                ),
            }
        )

        suggested_values = {
            CONF_INSTALLED_PV_WP: self.config_entry.options.get(
                CONF_INSTALLED_PV_WP,
                self.config_entry.data.get(
                    CONF_INSTALLED_PV_WP,
                    DEFAULT_INSTALLED_PV_WP,
                ),
            ),
        }

        return self.async_show_form(
            step_id="general",
            data_schema=self.add_suggested_values_to_schema(
                options_schema,
                suggested_values,
            ),
        )

    async def async_step_cell_protection_settings(self, user_input=None):
        """Configure protection from the portal or the integration options menu."""
        options = dict(self.config_entry.options)
        errors = {}
        if user_input is not None:
            expert = bool(user_input.get(CONF_EXPERT_MODE_ENABLED, False))
            voltage = bool(user_input.get(CONF_CELL_VOLTAGE_PROTECTION_ENABLED, False))
            adaptive = bool(user_input.get(CONF_ADAPTIVE_CELL_PROTECTION, False))
            idle_warning = float(user_input.get(CONF_CELL_IDLE_WARNING_V, DEFAULT_IDLE_WARNING_V))
            idle_critical = float(user_input.get(CONF_CELL_IDLE_CRITICAL_V, DEFAULT_IDLE_CRITICAL_V))
            if idle_critical >= idle_warning:
                errors["base"] = "invalid_cell_idle_thresholds"
                options.update(user_input)
            elif (voltage and not expert) or (adaptive and not (expert and voltage)):
                errors["base"] = "invalid_cell_protection_dependencies"
                options.update(user_input)
            else:
                for key in (CONF_EXPERT_MODE_ENABLED, CONF_CELL_VOLTAGE_PROTECTION_ENABLED,
                            CONF_ADAPTIVE_CELL_PROTECTION, SETTING_FULL_CHARGE_MAINTENANCE_ENABLED):
                    options[key] = bool(user_input.get(key, False))
                options[CONF_CELL_NOTICE_HA_NOTIFICATIONS] = bool(
                    user_input.get(CONF_CELL_NOTICE_HA_NOTIFICATIONS, True)
                )
                options[CONF_CELL_NOTICE_INTERVAL_MIN] = int(
                    user_input.get(CONF_CELL_NOTICE_INTERVAL_MIN, DEFAULT_NOTICE_INTERVAL_MIN)
                )
                options[CONF_CELL_IDLE_MONITORING] = bool(user_input.get(CONF_CELL_IDLE_MONITORING, False))
                options[CONF_CELL_IDLE_WARNING_V] = idle_warning
                options[CONF_CELL_IDLE_CRITICAL_V] = idle_critical
                return self.async_create_entry(title="", data=options)
        return self.async_show_form(
            step_id="cell_protection_settings",
            errors=errors,
            data_schema=vol.Schema({
                vol.Required(CONF_EXPERT_MODE_ENABLED, default=bool(
                    options.get(CONF_EXPERT_MODE_ENABLED, DEFAULT_EXPERT_MODE_ENABLED)
                )): selector.BooleanSelector(),
                vol.Required(CONF_CELL_VOLTAGE_PROTECTION_ENABLED, default=bool(
                    options.get(CONF_CELL_VOLTAGE_PROTECTION_ENABLED, DEFAULT_CELL_VOLTAGE_PROTECTION_ENABLED)
                )): selector.BooleanSelector(),
                vol.Required(CONF_ADAPTIVE_CELL_PROTECTION, default=bool(
                    options.get(CONF_ADAPTIVE_CELL_PROTECTION, False)
                )): selector.BooleanSelector(),
                vol.Required(SETTING_FULL_CHARGE_MAINTENANCE_ENABLED, default=bool(
                    options.get(SETTING_FULL_CHARGE_MAINTENANCE_ENABLED, False)
                )): selector.BooleanSelector(),
                vol.Required(CONF_CELL_NOTICE_INTERVAL_MIN, default=options.get(
                    CONF_CELL_NOTICE_INTERVAL_MIN, DEFAULT_NOTICE_INTERVAL_MIN
                )): selector.NumberSelector(selector.NumberSelectorConfig(
                    min=0, max=1440, step=1, mode=selector.NumberSelectorMode.BOX,
                    unit_of_measurement="min",
                )),
                vol.Required(CONF_CELL_NOTICE_HA_NOTIFICATIONS, default=bool(
                    options.get(CONF_CELL_NOTICE_HA_NOTIFICATIONS, True)
                )): selector.BooleanSelector(),
                vol.Required(CONF_CELL_IDLE_MONITORING, default=bool(
                    options.get(CONF_CELL_IDLE_MONITORING, False)
                )): selector.BooleanSelector(),
                vol.Required(CONF_CELL_IDLE_WARNING_V, default=options.get(
                    CONF_CELL_IDLE_WARNING_V, DEFAULT_IDLE_WARNING_V
                )): selector.NumberSelector(selector.NumberSelectorConfig(
                    min=2.5, max=3.5, step=0.01, mode=selector.NumberSelectorMode.BOX,
                    unit_of_measurement="V",
                )),
                vol.Required(CONF_CELL_IDLE_CRITICAL_V, default=options.get(
                    CONF_CELL_IDLE_CRITICAL_V, DEFAULT_IDLE_CRITICAL_V
                )): selector.NumberSelector(selector.NumberSelectorConfig(
                    min=2.5, max=3.5, step=0.01, mode=selector.NumberSelectorMode.BOX,
                    unit_of_measurement="V",
                )),
            }),
        )

    async def async_step_expert(self, user_input: dict[str, Any] | None = None):
        preview = self._merged_preview()

        if user_input is not None:
            self._working_options.update(user_input)

            if bool(user_input.get(CONF_EXPERT_MODE_ENABLED, False)):
                return await self.async_step_expert_cell_voltage()

            merged_options = self._current_options()
            merged_options.update(self._working_options)
            return self.async_create_entry(title="", data=merged_options)

        options_schema = vol.Schema(
            {
                vol.Optional(SETTING_DISCHARGE_GRID_TARGET_W): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=0, max=50, step=1,
                        mode=selector.NumberSelectorMode.BOX, unit_of_measurement="W")
                ),
                vol.Optional(CONF_EXPERT_MODE_ENABLED): selector.BooleanSelector(),
                vol.Optional(SETTING_LEARNED_PLANNING_ENABLED): selector.BooleanSelector(),
                vol.Optional(SETTING_FULL_CHARGE_MAINTENANCE_ENABLED): selector.BooleanSelector(),
                vol.Optional(SETTING_COLD_PROTECTION_WAKEUP_ENABLED): selector.BooleanSelector(),
                vol.Optional(SETTING_COLD_PROTECTION_WAKEUP_50W): selector.BooleanSelector(),
                vol.Optional(SETTING_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=7,
                        max=90,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
            }
        )

        coordinator = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        runtime = getattr(coordinator, "native_zendure", None)
        if (runtime is not None and hasattr(runtime, "selected_capacity")
            and runtime.selected_capacity().reason == "unknown_pack_profile"):
            options_schema = options_schema.extend({
                vol.Optional("native_capacity_override_kwh", default=preview.get("native_capacity_override_kwh", 0)):
                    selector.NumberSelector(selector.NumberSelectorConfig(
                        min=0, step=0.01, mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="kWh",
                    )),
            })

        suggested_values = {
            **({SETTING_DISCHARGE_GRID_TARGET_W: preview[SETTING_DISCHARGE_GRID_TARGET_W]}
               if SETTING_DISCHARGE_GRID_TARGET_W in preview else {}),
            CONF_EXPERT_MODE_ENABLED: preview.get(
                CONF_EXPERT_MODE_ENABLED,
                DEFAULT_EXPERT_MODE_ENABLED,
            ),
            SETTING_LEARNED_PLANNING_ENABLED: preview.get(
                SETTING_LEARNED_PLANNING_ENABLED,
                DEFAULT_LEARNED_PLANNING_ENABLED,
            ),
            SETTING_FULL_CHARGE_MAINTENANCE_ENABLED: preview.get(
                SETTING_FULL_CHARGE_MAINTENANCE_ENABLED,
                DEFAULT_FULL_CHARGE_MAINTENANCE_ENABLED,
            ),
            SETTING_COLD_PROTECTION_WAKEUP_ENABLED: preview.get(
                SETTING_COLD_PROTECTION_WAKEUP_ENABLED,
                False,
            ),
            SETTING_COLD_PROTECTION_WAKEUP_50W: preview.get(
                SETTING_COLD_PROTECTION_WAKEUP_50W,
                False,
            ),
            SETTING_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS: preview.get(
                SETTING_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS,
                DEFAULT_FULL_CHARGE_MAINTENANCE_INTERVAL_DAYS,
            ),
        }

        return self.async_show_form(
            step_id="expert",
            data_schema=self.add_suggested_values_to_schema(
                options_schema,
                suggested_values,
            ),
        )

    async def async_step_expert_cell_voltage(
        self,
        user_input: dict[str, Any] | None = None,
    ):
        preview = self._merged_preview()

        if user_input is not None:
            self._working_options.update(user_input)

            if bool(user_input.get(CONF_CELL_VOLTAGE_PROTECTION_ENABLED, False)):
                return await self.async_step_expert_cell_voltage_config()

            merged_options = self._current_options()
            merged_options.update(self._working_options)
            return self.async_create_entry(title="", data=merged_options)

        options_schema = vol.Schema(
            {
                vol.Optional(CONF_CELL_VOLTAGE_PROTECTION_ENABLED): selector.BooleanSelector(),
                vol.Optional(CONF_ADAPTIVE_CELL_PROTECTION): selector.BooleanSelector(),
            }
        )

        suggested_values = {
            CONF_ADAPTIVE_CELL_PROTECTION: preview.get(CONF_ADAPTIVE_CELL_PROTECTION, False),
            CONF_CELL_VOLTAGE_PROTECTION_ENABLED: preview.get(
                CONF_CELL_VOLTAGE_PROTECTION_ENABLED,
                DEFAULT_CELL_VOLTAGE_PROTECTION_ENABLED,
            ),
        }

        return self.async_show_form(
            step_id="expert_cell_voltage",
            data_schema=self.add_suggested_values_to_schema(
                options_schema,
                suggested_values,
            ),
        )

    async def async_step_expert_cell_voltage_config(
        self,
        user_input: dict[str, Any] | None = None,
    ):
        packs = self._get_battery_packs()
        if (self.config_entry.data.get("connection_type") == "native"
            or self.config_entry.options.get(CONF_NATIVE_ZENDURE_CONTROL_ENABLED, False)):
            packs = 0  # Native pack measurements are inputs, not entity selectors.
        preview = self._merged_preview()

        if user_input is not None:
            self._working_options.update(user_input)
            merged_options = self._current_options()
            merged_options.update(self._working_options)
            return self.async_create_entry(title="", data=merged_options)

        schema_dict: dict[Any, Any] = {}

        for idx in range(packs):
            key = LOWEST_CELL_VOLTAGE_CONFIG_KEYS[idx]
            schema_dict[vol.Optional(key)] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            )

        schema_dict[
            vol.Optional(SETTING_CELL_VOLTAGE_WARNING)
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=2.50,
                max=3.40,
                step=0.01,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="V",
            )
        )
        schema_dict[
            vol.Optional(SETTING_CELL_VOLTAGE_CUTOFF)
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=2.50,
                max=3.30,
                step=0.01,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="V",
            )
        )
        schema_dict[
            vol.Optional(SETTING_CELL_VOLTAGE_RESUME)
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=2.50,
                max=3.40,
                step=0.01,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="V",
            )
        )

        options_schema = vol.Schema(schema_dict)

        suggested_values: dict[str, Any] = {
            SETTING_CELL_VOLTAGE_WARNING: preview.get(
                SETTING_CELL_VOLTAGE_WARNING,
                DEFAULT_CELL_VOLTAGE_WARNING,
            ),
            SETTING_CELL_VOLTAGE_CUTOFF: preview.get(
                SETTING_CELL_VOLTAGE_CUTOFF,
                DEFAULT_CELL_VOLTAGE_CUTOFF,
            ),
            SETTING_CELL_VOLTAGE_RESUME: preview.get(
                SETTING_CELL_VOLTAGE_RESUME,
                DEFAULT_CELL_VOLTAGE_RESUME,
            ),
        }

        for idx in range(packs):
            key = LOWEST_CELL_VOLTAGE_CONFIG_KEYS[idx]
            suggested_values[key] = preview.get(key)

        return self.async_show_form(
            step_id="expert_cell_voltage_config",
            data_schema=self.add_suggested_values_to_schema(
                options_schema,
                suggested_values,
            ),
        )
