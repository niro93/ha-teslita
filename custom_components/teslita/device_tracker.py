"""Device trackers for Teslita vehicle locations."""

from __future__ import annotations

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import TeslitaCoordinator
from .entity import TeslitaEntity, watch_vehicles


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up location entities."""
    coordinator = entry.runtime_data
    if not coordinator.track:
        registry = er.async_get(hass)
        for item in er.async_entries_for_config_entry(registry, entry.entry_id):
            if item.domain == "device_tracker" and item.unique_id.endswith("_location"):
                registry.async_remove(item.entity_id)
        return
    watch_vehicles(
        entry, async_add_entities, lambda vin: [TeslitaTracker(coordinator, vin)]
    )


class TeslitaTracker(TeslitaEntity, TrackerEntity):
    """Expose the most recently received vehicle coordinates."""

    _attr_has_entity_name = True
    _attr_name = "Standort"
    _attr_source_type = SourceType.GPS

    def __init__(self, coordinator: TeslitaCoordinator, vin: str) -> None:
        super().__init__(coordinator, vin, "location", "location")

    @property
    def latitude(self) -> float | None:
        """Return the last known latitude."""
        location = self.vehicle_data.get("location") or {}
        return location.get("latitude")

    @property
    def longitude(self) -> float | None:
        """Return the last known longitude."""
        location = self.vehicle_data.get("location") or {}
        return location.get("longitude")
