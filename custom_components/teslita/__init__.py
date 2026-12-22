"""Teslita Home Assistant integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import TeslitaApi, TeslitaApiError
from .const import CONF_API_KEY, DOMAIN, PLATFORMS
from .coordinator import TeslitaCoordinator, async_remove_cache
from .entity import vehicle_name


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Teslita from a config entry."""
    api = TeslitaApi(async_get_clientsession(hass), entry.data[CONF_API_KEY])
    coordinator = TeslitaCoordinator(hass, api, entry)
    await coordinator.async_load_cache()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    registry = dr.async_get(hass)
    names = {
        vin: vehicle_name(item["vehicle"]) for vin, item in coordinator.data.items()
    }

    @callback
    def update_names():
        for vin, item in coordinator.data.items():
            name = vehicle_name(item["vehicle"])
            if names.get(vin) != name:
                names[vin] = name
                if device := registry.async_get_device(identifiers={(DOMAIN, vin)}):
                    registry.async_update_device(device.id, name=name)

    entry.async_on_unload(coordinator.async_add_listener(update_names))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload Teslita platforms."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove cached vehicle data when the integration entry is deleted."""
    await async_remove_cache(hass, entry.entry_id)


async def async_remove_config_entry_device(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    device_entry: dr.DeviceEntry,
) -> bool:
    """Allow removing vehicles that are no longer connected to Teslita."""
    vins = {
        identifier
        for domain, identifier in device_entry.identifiers
        if domain == DOMAIN
    }
    if len(vins) != 1:
        return False

    api = TeslitaApi(async_get_clientsession(hass), config_entry.data[CONF_API_KEY])
    try:
        vehicles = await api.get_vehicles()
    except TeslitaApiError:  # Keep the device if its status cannot be confirmed.
        return False
    active_vins = {vehicle["vin"] for vehicle in vehicles}
    return not vins.intersection(active_vins)
