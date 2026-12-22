"""Binary sensors for Teslita vehicle state."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TeslitaCoordinator
from .entity import TeslitaEntity, watch_vehicles
from .status import sentry_enabled


@dataclass(frozen=True)
class TeslitaSignalDescription:
    """Describe a selected live signal exposed as a binary sensor."""

    key: str
    name: str
    signal_key: str
    device_class: BinarySensorDeviceClass
    value_type: str
    icon: str | None = None
    door_key: str | None = None
    source: str = "live_signals"


SIGNAL_SENSORS = (
    TeslitaSignalDescription(
        key="plugged_in",
        name="Ladekabel angeschlossen",
        signal_key="plugged_in",
        device_class=BinarySensorDeviceClass.PLUG,
        value_type="bool",
        source="plug",
    ),
    TeslitaSignalDescription(
        key="api_connection",
        name="API-Verbindung",
        signal_key="online",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_type="diagnostic",
        source="online",
        icon="mdi:cloud-check",
    ),
    TeslitaSignalDescription(
        key="streaming",
        name="Fahrzeug sendet Daten",
        signal_key="streaming",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_type="diagnostic",
        source="streaming",
        icon="mdi:access-point",
    ),
    TeslitaSignalDescription(
        key="locked",
        name="Verriegelung",
        signal_key="Locked",
        device_class=BinarySensorDeviceClass.LOCK,
        value_type="locked",
    ),
    TeslitaSignalDescription(
        key="window_front_left",
        name="Fenster vorne links",
        signal_key="FdWindow",
        device_class=BinarySensorDeviceClass.WINDOW,
        value_type="window",
    ),
    TeslitaSignalDescription(
        key="window_front_right",
        name="Fenster vorne rechts",
        signal_key="FpWindow",
        device_class=BinarySensorDeviceClass.WINDOW,
        value_type="window",
    ),
    TeslitaSignalDescription(
        key="window_rear_left",
        name="Fenster hinten links",
        signal_key="RdWindow",
        device_class=BinarySensorDeviceClass.WINDOW,
        value_type="window",
    ),
    TeslitaSignalDescription(
        key="window_rear_right",
        name="Fenster hinten rechts",
        signal_key="RpWindow",
        device_class=BinarySensorDeviceClass.WINDOW,
        value_type="window",
    ),
    TeslitaSignalDescription(
        key="sentry_mode",
        name="Wächter-Modus",
        signal_key="SentryMode",
        device_class=BinarySensorDeviceClass.RUNNING,
        value_type="sentry_mode",
        icon="mdi:shield-car",
    ),
    TeslitaSignalDescription(
        key="door_driver_front",
        name="Tür Fahrerseite vorne",
        signal_key="DoorState",
        device_class=BinarySensorDeviceClass.DOOR,
        value_type="door",
        door_key="DriverFront",
    ),
    TeslitaSignalDescription(
        key="door_passenger_front",
        name="Tür Beifahrerseite vorne",
        signal_key="DoorState",
        device_class=BinarySensorDeviceClass.DOOR,
        value_type="door",
        door_key="PassengerFront",
    ),
    TeslitaSignalDescription(
        key="door_driver_rear",
        name="Tür Fahrerseite hinten",
        signal_key="DoorState",
        device_class=BinarySensorDeviceClass.DOOR,
        value_type="door",
        door_key="DriverRear",
    ),
    TeslitaSignalDescription(
        key="door_passenger_rear",
        name="Tür Beifahrerseite hinten",
        signal_key="DoorState",
        device_class=BinarySensorDeviceClass.DOOR,
        value_type="door",
        door_key="PassengerRear",
    ),
    TeslitaSignalDescription(
        key="trunk_front",
        name="Frunk",
        signal_key="DoorState",
        device_class=BinarySensorDeviceClass.DOOR,
        value_type="door",
        door_key="TrunkFront",
    ),
    TeslitaSignalDescription(
        key="trunk_rear",
        name="Kofferraum",
        signal_key="DoorState",
        device_class=BinarySensorDeviceClass.DOOR,
        value_type="door",
        door_key="TrunkRear",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Den bisherigen Bewegungssensor durch den Fahrzeugstatus ersetzen."""
    registry = er.async_get(hass)
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        if item.domain == "binary_sensor" and item.unique_id.endswith("_driving"):
            registry.async_remove(item.entity_id)
    watch_vehicles(
        entry,
        async_add_entities,
        lambda vin: (
            TeslitaSignalSensor(entry.runtime_data, vin, description)
            for description in SIGNAL_SENSORS
        ),
    )


class TeslitaSignalSensor(TeslitaEntity, BinarySensorEntity):
    """Fahrzeugsignale und Diagnose anzeigen."""

    def __init__(
        self,
        coordinator: TeslitaCoordinator,
        vin: str,
        description: TeslitaSignalDescription,
    ) -> None:
        super().__init__(coordinator, vin, description.key, description.source)
        self._description = description
        self._attr_name = description.name
        self._attr_device_class = description.device_class
        self._attr_icon = description.icon
        if description.value_type == "diagnostic":
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool | None:
        if self._description.value_type == "diagnostic":
            return self.vehicle_data.get(self._description.signal_key)
        value = self.vehicle_data.get(self.source, {}).get(self._description.signal_key)
        if self._description.value_type == "bool":
            return value
        if value is None:
            return None
        if self._description.value_type == "locked":
            return not value if isinstance(value, bool) else None
        if self._description.value_type == "window":
            return _window_is_open(value)
        if self._description.value_type == "door":
            if self._description.door_key is None:
                return None
            return _door_is_open(value, self._description.door_key)
        return sentry_enabled(value)


def _window_is_open(value: Any) -> bool | None:
    """Map Tesla window enums to Home Assistant's open/closed state."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return {1: False, 2: True, 3: True}.get(value)
    normalized = str(value).lower().replace("_", "")
    mode = normalized.removeprefix("windowstate")
    if mode == "closed":
        return False
    if mode in {"open", "opened", "partiallyopen", "partiallyopened"}:
        return True
    return None


def _door_is_open(value: Any, door_key: str) -> bool | None:
    """Return whether one Tesla door or trunk is open."""
    if isinstance(value, dict):
        doors = value.get("doorValue", value.get("door_value", value))
        if not isinstance(doors, dict):
            return None
        state = doors.get(door_key)
        return state if isinstance(state, bool) else None
    if isinstance(value, str):
        open_doors = {part.strip() for part in value.split("|") if part.strip()}
        known_doors = {
            "DriverFront",
            "DriverRear",
            "PassengerFront",
            "PassengerRear",
            "TrunkFront",
            "TrunkRear",
        }
        if open_doors and open_doors <= known_doors:
            return door_key in open_doors
    return None
