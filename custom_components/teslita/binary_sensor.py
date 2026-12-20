"""Binary sensors for Teslita vehicle state."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, TESLITA_WEBSITE
from .coordinator import TeslitaCoordinator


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


SIGNAL_SENSORS = (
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
    """Set up movement sensors."""
    coordinator: TeslitaCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[BinarySensorEntity] = []
    for vin in coordinator.data:
        entities.append(TeslitaDrivingSensor(coordinator, vin))
        entities.extend(
            TeslitaSignalSensor(coordinator, vin, description)
            for description in SIGNAL_SENSORS
        )
    async_add_entities(entities)


class TeslitaDrivingSensor(
    CoordinatorEntity[TeslitaCoordinator], BinarySensorEntity
):
    """Indicate whether Teslita reports a vehicle as driving or moving."""

    _attr_has_entity_name = True
    _attr_name = "Fahrzeug bewegt sich"
    _attr_device_class = BinarySensorDeviceClass.MOVING

    def __init__(self, coordinator: TeslitaCoordinator, vin: str) -> None:
        """Initialize the movement sensor."""
        super().__init__(coordinator)
        self._vin = vin
        vehicle = coordinator.data[vin]["vehicle"]
        name = (
            vehicle.get("custom_name")
            or vehicle.get("display_name")
            or vehicle.get("model")
            or vin
        )
        self._attr_unique_id = f"{vin}_driving"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, vin)},
            name=name,
            manufacturer="Tesla",
            model=vehicle.get("model"),
            serial_number=vin,
            configuration_url=TESLITA_WEBSITE,
        )

    @property
    def is_on(self) -> bool | None:
        """Return Teslita's cached movement flag, when available."""
        location = self.coordinator.data.get(self._vin, {}).get("location") or {}
        return location.get("driving")


class TeslitaSignalSensor(CoordinatorEntity[TeslitaCoordinator], BinarySensorEntity):
    """Expose a selected lock, window, or sentry state from live signals."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: TeslitaCoordinator,
        vin: str,
        description: TeslitaSignalDescription,
    ) -> None:
        super().__init__(coordinator)
        self._vin = vin
        self._description = description
        self._attr_name = description.name
        self._attr_device_class = description.device_class
        self._attr_icon = description.icon
        vehicle = coordinator.data[vin]["vehicle"]
        name = (
            vehicle.get("custom_name")
            or vehicle.get("display_name")
            or vehicle.get("model")
            or vin
        )
        self._attr_unique_id = f"{vin}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, vin)},
            name=name,
            manufacturer="Tesla",
            model=vehicle.get("model"),
            serial_number=vin,
            configuration_url=TESLITA_WEBSITE,
        )

    @property
    def is_on(self) -> bool | None:
        """Return the selected live signal in Home Assistant's on/off sense."""
        live_signals = (
            self.coordinator.data.get(self._vin, {}).get("live_signals") or {}
        )
        value = live_signals.get(self._description.signal_key)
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
        return _sentry_mode_is_enabled(value)


def _window_is_open(value: Any) -> bool | None:
    """Map Tesla window enums to Home Assistant's open/closed state."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return {1: False, 2: True, 3: True}.get(int(value))
    normalized = str(value).lower().replace("_", "")
    if normalized.endswith("closed"):
        return False
    if "open" in normalized:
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


def _sentry_mode_is_enabled(value: Any) -> bool | None:
    """Treat every known Sentry state except off as enabled."""
    if isinstance(value, bool):
        return value
    normalized = str(value).lower().replace("_", "")
    if normalized.endswith("off"):
        return False
    if normalized.endswith("unknown"):
        return None
    return True
