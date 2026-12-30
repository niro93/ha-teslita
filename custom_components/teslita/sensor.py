"""Sensors for Teslita vehicle state."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfEnergy, UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TeslitaCoordinator
from .entity import TeslitaEntity, watch_vehicles


@dataclass(frozen=True, kw_only=True)
class TeslitaSensorDescription(SensorEntityDescription):
    """Describe a sensor and its field in a cached API response."""

    value_key: str
    data_source: str = "state"


SENSORS = (
    TeslitaSensorDescription(
        key="vehicle_status",
        name="Fahrzeugstatus",
        value_key="vehicle_status",
        data_source="vehicle_status",
        icon="mdi:car-info",
    ),
    TeslitaSensorDescription(
        key="last_success",
        name="Letzte erfolgreiche Abfrage",
        value_key="last_success",
        data_source="last_success",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    TeslitaSensorDescription(
        key="battery_level",
        name="Batteriestand",
        value_key="battery_level",
        native_unit_of_measurement=PERCENTAGE,
        icon="mdi:battery",
    ),
    TeslitaSensorDescription(
        key="charging_state",
        name="Ladestatus",
        value_key="charging_state",
        icon="mdi:ev-station",
    ),
    TeslitaSensorDescription(
        key="charge_limit_soc",
        name="Ladelimit",
        value_key="charge_limit_soc",
        native_unit_of_measurement=PERCENTAGE,
        icon="mdi:battery-charging",
    ),
    TeslitaSensorDescription(
        key="last_charge",
        name="Letzte Ladung",
        value_key="started_at",
        data_source="cycle",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:ev-station",
    ),
    TeslitaSensorDescription(
        key="cycle_distance",
        name="Kilometer seit letzter Ladung",
        value_key="distance_km",
        data_source="cycle",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        icon="mdi:map-marker-distance",
    ),
    TeslitaSensorDescription(
        key="cycle_driving_time",
        name="Fahrzeit seit letzter Ladung",
        value_key="driving_seconds",
        data_source="cycle",
        icon="mdi:timer-outline",
    ),
    TeslitaSensorDescription(
        key="cycle_driving_energy",
        name="Fahrverbrauch seit letzter Ladung",
        value_key="driving_kwh",
        data_source="cycle",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        icon="mdi:car-electric",
    ),
    TeslitaSensorDescription(
        key="cycle_parking_energy",
        name="Standverbrauch seit letzter Ladung",
        value_key="parking_kwh",
        data_source="cycle",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        icon="mdi:parking",
    ),
    TeslitaSensorDescription(
        key="cycle_total_energy",
        name="Gesamtverbrauch seit letzter Ladung",
        value_key="total_kwh",
        data_source="cycle",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        icon="mdi:lightning-bolt",
    ),
    TeslitaSensorDescription(
        key="cycle_average_driving",
        name="Ø Fahrverbrauch seit letzter Ladung",
        value_key="driving_kwh",
        data_source="cycle",
        native_unit_of_measurement="kWh/100 km",
        suggested_display_precision=2,
        icon="mdi:gauge",
    ),
    TeslitaSensorDescription(
        key="rated_range_km",
        name="Reichweite",
        value_key="rated_range_km",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        icon="mdi:map-marker-distance",
    ),
    TeslitaSensorDescription(
        key="odometer_km",
        name="Kilometerstand",
        value_key="odometer_km",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    TeslitaSensorDescription(
        key="software_version",
        name="Softwareversion",
        value_key="Version",
        data_source="live_signals",
        icon="mdi:car-cog",
    ),
    TeslitaSensorDescription(
        key="climate_status",
        name="Klimastatus",
        value_key="HvacPower",
        data_source="live_signals",
        icon="mdi:air-conditioner",
    ),
    TeslitaSensorDescription(
        key="last_signal_at",
        name="Letztes Signal",
        value_key="last_signal_at",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    TeslitaSensorDescription(
        key="tpms_front_left",
        name="Reifendruck vorne links",
        value_key="front_left",
        data_source="pack_health",
        native_unit_of_measurement="bar",
        device_class=SensorDeviceClass.PRESSURE,
    ),
    TeslitaSensorDescription(
        key="tpms_front_right",
        name="Reifendruck vorne rechts",
        value_key="front_right",
        data_source="pack_health",
        native_unit_of_measurement="bar",
        device_class=SensorDeviceClass.PRESSURE,
    ),
    TeslitaSensorDescription(
        key="tpms_rear_left",
        name="Reifendruck hinten links",
        value_key="rear_left",
        data_source="pack_health",
        native_unit_of_measurement="bar",
        device_class=SensorDeviceClass.PRESSURE,
    ),
    TeslitaSensorDescription(
        key="tpms_rear_right",
        name="Reifendruck hinten rechts",
        value_key="rear_right",
        data_source="pack_health",
        native_unit_of_measurement="bar",
        device_class=SensorDeviceClass.PRESSURE,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up vehicle sensors."""
    coordinator: TeslitaCoordinator = entry.runtime_data
    entity_registry = er.async_get(hass)
    removed_sensor_suffixes = ("_energy_remaining_kwh",)
    for entity_entry in er.async_entries_for_config_entry(
        entity_registry, entry.entry_id
    ):
        if entity_entry.unique_id.endswith(removed_sensor_suffixes):
            entity_registry.async_remove(entity_entry.entity_id)
    watch_vehicles(
        entry,
        async_add_entities,
        lambda vin: (
            TeslitaSensor(coordinator, vin, description) for description in SENSORS
        ),
    )


class TeslitaSensor(TeslitaEntity, SensorEntity):
    """Expose a field from Teslita's read-only cached state."""

    entity_description: TeslitaSensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: TeslitaCoordinator,
        vin: str,
        description: TeslitaSensorDescription,
    ) -> None:
        super().__init__(coordinator, vin, description.key, description.data_source)
        self.entity_description = description

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if self.source == "last_success":
            self.coordinator.timestamp_listeners.add(self._vin)
            self.async_on_remove(
                lambda: self.coordinator.timestamp_listeners.discard(self._vin)
            )

    @property
    def native_value(self) -> Any:
        """Return the latest cached value."""
        vehicle_data = self.vehicle_data
        if self.source == "vehicle_status":
            return vehicle_data.get("vehicle_status")
        if self.source == "last_success":
            return self.coordinator.last_success.get(self._vin)
        if self.entity_description.data_source == "live_signals":
            value = (vehicle_data.get("live_signals") or {}).get(
                self.entity_description.value_key
            )
            if self.entity_description.key == "climate_status":
                return {
                    "HvacPowerStateOff": "Aus",
                    "HvacPowerStateOn": "Läuft",
                    "HvacPowerStatePrecondition": "Vorklimatisierung",
                    "HvacPowerStateOverheatProtect": "Überhitzungsschutz aktiv",
                }.get(value, value)
            return value
        if self.entity_description.data_source == "pack_health":
            tpms_bar = (vehicle_data.get("pack_health") or {}).get("tpms_bar") or {}
            return tpms_bar.get(self.entity_description.value_key)
        source = vehicle_data.get(self.source) or {}
        value = source.get(self.entity_description.value_key)
        if self.entity_description.key == "cycle_average_driving":
            distance = source.get("distance_km")
            if value is None or not distance:
                return None
            return round(value / distance * 100, 2)
        if self.entity_description.key == "cycle_driving_time" and value is not None:
            hours, minutes = divmod(int(value) // 60, 60)
            return f"{hours} Std. {minutes} Min." if hours else f"{minutes} Min."
        if self.entity_description.key == "charging_state":
            return {
                "Disconnected": "Nicht angeschlossen",
                "Connected": "Angeschlossen",
                "Starting": "Ladevorgang startet",
                "Idle": "Bereit",
                "Charging": "Lädt",
                "Complete": "Abgeschlossen",
                "Stopped": "Gestoppt",
            }.get(value, value)
        if (
            self.entity_description.device_class == SensorDeviceClass.TIMESTAMP
            and isinstance(value, str)
        ):
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                return None
        return value
