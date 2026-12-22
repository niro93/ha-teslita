"""Gemeinsame Fahrzeugdaten und Erkennung neuer Fahrzeuge."""

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, TESLITA_WEBSITE
from .coordinator import TeslitaCoordinator


def vehicle_name(vehicle):
    return (
        vehicle.get("custom_name")
        or vehicle.get("display_name")
        or vehicle.get("model")
        or "Tesla"
    )


@callback
def watch_vehicles(entry, async_add_entities, factory):
    coordinator = entry.runtime_data
    known = set()

    @callback
    def add_new():
        new = [vin for vin in coordinator.data if vin not in known]
        if new:
            known.update(new)
            async_add_entities([entity for vin in new for entity in factory(vin)])

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))


class TeslitaEntity(CoordinatorEntity[TeslitaCoordinator]):
    """Verfügbarkeit getrennt je Fahrzeug und Datenquelle auswerten."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, vin, key, source):
        super().__init__(coordinator)
        self._vin = vin
        self.source = source
        vehicle = coordinator.data[vin]["vehicle"]
        self._attr_unique_id = f"{vin}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, vin)},
            name=vehicle_name(vehicle),
            manufacturer="Tesla",
            model=vehicle.get("model"),
            serial_number=vin,
            configuration_url=TESLITA_WEBSITE,
        )

    @property
    def vehicle_data(self):
        return self.coordinator.data.get(self._vin, {})

    @property
    def available(self) -> bool:
        if not super().available or not self.vehicle_data:
            return False
        failed = self.vehicle_data["failed"]
        if self.source == "vehicle_status":
            return "location" not in failed and (
                "live_signals" not in failed
                or self.vehicle_data.get("vehicle_status") is not None
            )
        if self.source == "streaming":
            return "live_signals" not in failed
        return self.coordinator.keep or self.source not in failed
