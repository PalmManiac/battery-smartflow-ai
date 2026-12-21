from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import NumberEntity, NumberEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers import entity_registry as er

from .const import (
    DOMAIN,
    INTEGRATION_MANUFACTURER,
    INTEGRATION_MODEL,
    INTEGRATION_VERSION,
    SETTING_BATTERY_PACKS,
    DEFAULT_BATTERY_PACKS,
    SETTING_PEAK_FACTOR,
    DEFAULT_PEAK_FACTOR,
    SETTING_SOC_MIN,
    SETTING_SOC_MAX,
    SETTING_MAX_CHARGE,
    SETTING_MAX_DISCHARGE,
    SETTING_EMERGENCY_CHARGE,
    SETTING_EMERGENCY_SOC,
    SETTING_PROFIT_MARGIN_PCT,
    SETTING_VERY_EXPENSIVE_THRESHOLD,
    DEFAULT_SOC_MIN,
    DEFAULT_SOC_MAX,
    DEFAULT_MAX_CHARGE,
    DEFAULT_MAX_DISCHARGE,
    DEFAULT_EMERGENCY_CHARGE,
    DEFAULT_EMERGENCY_SOC,
    DEFAULT_PROFIT_MARGIN_PCT,
    SETTING_VALLEY_FACTOR,
    DEFAULT_VALLEY_FACTOR,
    SETTING_VERY_CHEAP_PRICE,
    DEFAULT_VERY_CHEAP_PRICE,
    SETTING_PV_CHARGE_START_EXPORT_W,
    DEFAULT_PV_CHARGE_START_EXPORT_W,
    SETTING_FORECAST_BASE_LOAD,
    DEFAULT_FORECAST_BASE_LOAD,
)
from .device_profiles import get_profile_config
from .factor_display import (
    discount_pct_to_valley_factor,
    markup_pct_to_peak_factor,
    peak_factor_to_markup_pct,
    valley_factor_to_discount_pct,
)
from .price_currency import price_input_profile


PRICE_NUMBER_KEYS = frozenset(
    {
        SETTING_VERY_CHEAP_PRICE,
        SETTING_VERY_EXPENSIVE_THRESHOLD,
    }
)

POWER_LIMIT_PROFILE_FIELDS = {
    SETTING_MAX_CHARGE: "MAX_INPUT_W",
    SETTING_MAX_DISCHARGE: "MAX_OUTPUT_W",
}


@dataclass(frozen=True, kw_only=True)
class ZendureNumberEntityDescription(NumberEntityDescription):
    runtime_key: str
    factor_percentage_kind: str | None = None


NUMBERS: tuple[ZendureNumberEntityDescription, ...] = (
    ZendureNumberEntityDescription(
        key=SETTING_BATTERY_PACKS,
        translation_key="battery_packs",
        runtime_key=SETTING_BATTERY_PACKS,
        native_min_value=1,
        native_max_value=10,
        native_step=1,
        mode="box",
    ),
    ZendureNumberEntityDescription(
        key=SETTING_PEAK_FACTOR,
        translation_key="peak_factor",
        runtime_key=SETTING_PEAK_FACTOR,
        factor_percentage_kind="peak_markup",
        native_min_value=0,
        native_max_value=150,
        native_step=1,
        native_unit_of_measurement="%",
        mode="box",
        icon="mdi:chart-bell-curve",
    ),
    ZendureNumberEntityDescription(
        key=SETTING_VALLEY_FACTOR,
        translation_key="valley_factor",
        runtime_key=SETTING_VALLEY_FACTOR,
        factor_percentage_kind="valley_discount",
        native_min_value=0,
        native_max_value=50,
        native_step=1,
        native_unit_of_measurement="%",
        mode="box",
        icon="mdi:chart-bell-curve",
    ),
    ZendureNumberEntityDescription(
        key=SETTING_VERY_CHEAP_PRICE,
        translation_key="very_cheap_price",
        runtime_key=SETTING_VERY_CHEAP_PRICE,
        native_min_value=-1.0,
        native_max_value=1.0,
        native_step=0.01,
        icon="mdi:cash",
    ),
    ZendureNumberEntityDescription(
        key=SETTING_PV_CHARGE_START_EXPORT_W,
        translation_key="pv_charge_start_export_w",
        runtime_key=SETTING_PV_CHARGE_START_EXPORT_W,
        native_min_value=0,
        native_max_value=1000,
        native_step=10,
        native_unit_of_measurement="W",
        icon="mdi:solar-power-variant",
    ),
    ZendureNumberEntityDescription(
        key=SETTING_FORECAST_BASE_LOAD,
        translation_key="forecast_base_load",
        runtime_key=SETTING_FORECAST_BASE_LOAD,
        native_min_value=0,
        native_max_value=3000,
        native_step=10,
        native_unit_of_measurement="W",
        icon="mdi:home-lightning-bolt",
    ),
    ZendureNumberEntityDescription(
        key=SETTING_SOC_MIN,
        translation_key="soc_min",
        runtime_key=SETTING_SOC_MIN,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement="%",
        icon="mdi:battery-alert",
    ),
    ZendureNumberEntityDescription(
        key=SETTING_SOC_MAX,
        translation_key="soc_max",
        runtime_key=SETTING_SOC_MAX,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement="%",
        icon="mdi:battery-check",
    ),
    ZendureNumberEntityDescription(
        key=SETTING_MAX_CHARGE,
        translation_key="max_charge",
        runtime_key=SETTING_MAX_CHARGE,
        native_min_value=0,
        native_max_value=4000,
        native_step=50,
        native_unit_of_measurement="W",
        icon="mdi:battery-arrow-up",
    ),
    ZendureNumberEntityDescription(
        key=SETTING_MAX_DISCHARGE,
        translation_key="max_discharge",
        runtime_key=SETTING_MAX_DISCHARGE,
        native_min_value=0,
        native_max_value=4000,
        native_step=50,
        native_unit_of_measurement="W",
        icon="mdi:battery-arrow-down",
    ),
    ZendureNumberEntityDescription(
        key=SETTING_EMERGENCY_CHARGE,
        translation_key="emergency_charge",
        runtime_key=SETTING_EMERGENCY_CHARGE,
        native_min_value=0,
        native_max_value=4000,
        native_step=50,
        native_unit_of_measurement="W",
        icon="mdi:flash-alert",
    ),
    ZendureNumberEntityDescription(
        key=SETTING_EMERGENCY_SOC,
        translation_key="emergency_soc",
        runtime_key=SETTING_EMERGENCY_SOC,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement="%",
        icon="mdi:alert-circle",
    ),
    ZendureNumberEntityDescription(
        key=SETTING_PROFIT_MARGIN_PCT,
        translation_key="profit_margin_pct",
        runtime_key=SETTING_PROFIT_MARGIN_PCT,
        native_min_value=0,
        native_max_value=1000,
        native_step=1,
        native_unit_of_measurement="%",
        icon="mdi:chart-line",
    ),
    ZendureNumberEntityDescription(
        key=SETTING_VERY_EXPENSIVE_THRESHOLD,
        translation_key="very_expensive_threshold",
        runtime_key=SETTING_VERY_EXPENSIVE_THRESHOLD,
        native_min_value=0,
        native_max_value=2,
        native_step=0.01,
        icon="mdi:cash",
    ),
)


def _default_for_key(key: str, price_currency=None) -> float:
    if key == SETTING_VERY_EXPENSIVE_THRESHOLD and price_currency is not None:
        return price_input_profile(
            price_currency
        ).default_very_expensive_threshold

    defaults: dict[str, float] = {
        SETTING_BATTERY_PACKS: DEFAULT_BATTERY_PACKS,
        SETTING_PEAK_FACTOR: DEFAULT_PEAK_FACTOR,
        SETTING_VALLEY_FACTOR: DEFAULT_VALLEY_FACTOR,
        SETTING_VERY_CHEAP_PRICE: DEFAULT_VERY_CHEAP_PRICE,
        SETTING_PV_CHARGE_START_EXPORT_W: DEFAULT_PV_CHARGE_START_EXPORT_W,
        SETTING_FORECAST_BASE_LOAD: DEFAULT_FORECAST_BASE_LOAD,
        SETTING_SOC_MIN: DEFAULT_SOC_MIN,
        SETTING_SOC_MAX: DEFAULT_SOC_MAX,
        SETTING_MAX_CHARGE: DEFAULT_MAX_CHARGE,
        SETTING_MAX_DISCHARGE: DEFAULT_MAX_DISCHARGE,
        SETTING_EMERGENCY_CHARGE: DEFAULT_EMERGENCY_CHARGE,
        SETTING_EMERGENCY_SOC: DEFAULT_EMERGENCY_SOC,
        SETTING_PROFIT_MARGIN_PCT: DEFAULT_PROFIT_MARGIN_PCT,
        SETTING_VERY_EXPENSIVE_THRESHOLD: price_input_profile(
            "EUR"
        ).default_very_expensive_threshold,
    }
    return float(defaults.get(key, 0.0))


def _power_limit_maximum(coordinator, key: str) -> float:
    """Return the fixed hardware ceiling for a configurable power limit."""

    profile_field = POWER_LIMIT_PROFILE_FIELDS[key]
    profile_key = getattr(coordinator, "device_profile_key", "SF2400AC")
    profile = get_profile_config(profile_key)
    fallback = (
        DEFAULT_MAX_CHARGE
        if key == SETTING_MAX_CHARGE
        else DEFAULT_MAX_DISCHARGE
    )
    return max(0.0, float(profile.get(profile_field, fallback)))


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    add_entities: AddEntitiesCallback,
) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    native = entry.data.get("connection_type") == "native" or entry.options.get("native_zendure_control_enabled", False)
    registry = er.async_get(hass)
    pack_entity = registry.async_get_entity_id("number", DOMAIN, f"{entry.entry_id}_{SETTING_BATTERY_PACKS}")
    if pack_entity:
        registered = registry.async_get(pack_entity)
        if native and registered.disabled_by is None:
            registry.async_update_entity(pack_entity, disabled_by=er.RegistryEntryDisabler.INTEGRATION)
        elif not native and registered.disabled_by is er.RegistryEntryDisabler.INTEGRATION:
            registry.async_update_entity(pack_entity, disabled_by=None)

    entities = [
        ZendureSmartFlowNumber(entry, coordinator, description)
        for description in NUMBERS
        if not (native and description.runtime_key == SETTING_BATTERY_PACKS)
    ]

    from .battery_groups import reconcile_group_config
    from .const import CONF_BATTERY_GROUPS

    try:
        groups = reconcile_group_config(entry.options.get(CONF_BATTERY_GROUPS))["groups"]
    except (TypeError, ValueError):
        groups = {}
    group_entities = [
        BatteryGroupSocNumber(entry, coordinator, group_id, group["name"], description)
        for group_id, group in groups.items()
        for description in NUMBERS
        if description.runtime_key in (SETTING_SOC_MIN, SETTING_SOC_MAX)
    ]

    add_entities([*entities, *group_entities])

    for ent in entities:
        key = ent.entity_description.runtime_key

        if key not in coordinator.runtime_settings:
            coordinator.runtime_settings[key] = entry.options.get(
                key,
                _default_for_key(key, coordinator.price_currency),
            )


class BatteryGroupSocNumber(NumberEntity):
    """A persistent operational SoC limit for one virtual battery group."""

    _attr_has_entity_name = True
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "%"
    _attr_mode = "box"

    def __init__(self, entry, coordinator, group_id, group_name, description):
        self._entry = entry
        self.coordinator = coordinator
        self._group_id = group_id
        self.entity_description = description
        self._attr_unique_id = f"{DOMAIN}_{entry.entry_id}_group_{group_id}_{description.key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, f"{entry.entry_id}_group_{group_id}")},
            "name": f"{group_name} · BSFAI",
            "manufacturer": INTEGRATION_MANUFACTURER,
        }

    @property
    def native_value(self):
        low, high = self.coordinator.group_soc_bounds(self._group_id)
        return low if self.entity_description.runtime_key == SETTING_SOC_MIN else high

    async def async_set_native_value(self, value):
        from homeassistant.exceptions import HomeAssistantError

        from .group_health import CONF_GROUP_SOC_LIMITS, valid_soc_limits

        low, high = self.coordinator.group_soc_bounds(self._group_id)
        if self.entity_description.runtime_key == SETTING_SOC_MIN:
            low = value
        else:
            high = value
        pair = valid_soc_limits(low, high)
        if pair is None:
            raise HomeAssistantError("Group SoC minimum must be below maximum")
        stored = self._entry.options.get(CONF_GROUP_SOC_LIMITS, {})
        limits = dict(stored) if isinstance(stored, dict) else {}
        limits[self._group_id] = {"min": pair[0], "max": pair[1]}
        self.hass.config_entries.async_update_entry(
            self._entry, options={**self._entry.options, CONF_GROUP_SOC_LIMITS: limits}
        )
        self.async_write_ha_state()

    async def async_added_to_hass(self):
        self.async_on_remove(
            self.coordinator.async_add_listener(self.async_write_ha_state)
        )


class ZendureSmartFlowNumber(NumberEntity):
    _attr_has_entity_name = True

    def __init__(
        self,
        entry: ConfigEntry,
        coordinator,
        description: ZendureNumberEntityDescription,
    ) -> None:
        self.entity_description = description
        self.coordinator = coordinator
        self._entry = entry

        if description.runtime_key in PRICE_NUMBER_KEYS:
            profile = price_input_profile(coordinator.price_currency)
            self._attr_native_min_value = profile.minimum
            self._attr_native_max_value = profile.maximum
            self._attr_native_step = profile.step
            self._attr_suggested_display_precision = profile.display_precision
            self._attr_native_unit_of_measurement = (
                coordinator.price_currency.price_unit
            )
        elif description.runtime_key in POWER_LIMIT_PROFILE_FIELDS:
            self._attr_native_min_value = 0.0
            self._attr_native_max_value = _power_limit_maximum(
                coordinator, description.runtime_key
            )
            self._attr_mode = "box"

        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "translation_key": "control_and_planning",
            "manufacturer": INTEGRATION_MANUFACTURER,
            "model": INTEGRATION_MODEL,
            "sw_version": INTEGRATION_VERSION,
        }

        if description.runtime_key not in coordinator.runtime_settings:
            coordinator.runtime_settings[description.runtime_key] = entry.options.get(
                description.runtime_key,
                _default_for_key(
                    description.runtime_key,
                    coordinator.price_currency,
                ),
            )

    @property
    def native_value(self) -> float:
        value = float(
            self.coordinator.runtime_settings.get(
                self.entity_description.runtime_key,
                _default_for_key(
                    self.entity_description.runtime_key,
                    self.coordinator.price_currency,
                ),
            )
        )

        if self.entity_description.factor_percentage_kind == "peak_markup":
            return peak_factor_to_markup_pct(value)
        if self.entity_description.factor_percentage_kind == "valley_discount":
            return valley_factor_to_discount_pct(value)
        if self.entity_description.runtime_key in POWER_LIMIT_PROFILE_FIELDS:
            return min(max(0.0, value), self.native_max_value)
        return value

    async def async_set_native_value(self, value: float) -> None:
        value = float(value)

        if self.entity_description.runtime_key in POWER_LIMIT_PROFILE_FIELDS:
            value = min(max(0.0, value), self.native_max_value)

        if self.entity_description.factor_percentage_kind == "peak_markup":
            value = markup_pct_to_peak_factor(value)
        elif self.entity_description.factor_percentage_kind == "valley_discount":
            value = discount_pct_to_valley_factor(value)

        self.coordinator.runtime_settings[self.entity_description.runtime_key] = value

        self.hass.config_entries.async_update_entry(
            self._entry,
            options={
                **self._entry.options,
                self.entity_description.runtime_key: value,
            },
        )

        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            self.coordinator.async_add_listener(self.async_write_ha_state)
        )
