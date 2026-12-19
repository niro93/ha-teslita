"""Coordinator for cached Teslita vehicle data."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import TeslitaApi, TeslitaApiError
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
_CACHE_VERSION = 1


def _cache_key(entry_id: str) -> str:
    """Return the storage key for a config entry's last-known vehicle values."""
    return f"{DOMAIN}_{entry_id}_last_known_data"


async def async_remove_cache(hass: HomeAssistant, entry_id: str) -> None:
    """Remove a config entry's last-known vehicle values."""
    await Store(hass, _CACHE_VERSION, _cache_key(entry_id)).async_remove()


def _merge_last_known(old: Any, new: Any) -> Any:
    """Keep old values when the latest response omits or nulls a field."""
    if new is None:
        return old
    if isinstance(new, dict):
        merged = dict(old) if isinstance(old, dict) else {}
        for key, value in new.items():
            if key == "charging_state":
                # Teslita uses explicit null to signal a disconnected charger.
                merged[key] = value
            elif value is not None:
                merged[key] = _merge_last_known(merged.get(key), value)
        return merged
    return new


class TeslitaCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetch each vehicle's latest cached telemetry once per update cycle."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: TeslitaApi,
        scan_interval: int,
        entry_id: str,
    ) -> None:
        self.api = api
        self.vehicles: list[dict[str, Any]] = []
        self._last_data: dict[str, dict[str, Any]] = {}
        self._store = Store(hass, _CACHE_VERSION, _cache_key(entry_id))
        super().__init__(
            hass,
            logger=_LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=scan_interval),
        )

    async def async_load_cache(self) -> None:
        """Load the last known vehicle values saved by this config entry."""
        cached = await self._store.async_load()
        if not isinstance(cached, dict):
            return

        vehicles = cached.get("vehicles")
        data = cached.get("data")
        if isinstance(vehicles, list):
            self.vehicles = [
                vehicle
                for vehicle in vehicles
                if isinstance(vehicle, dict) and vehicle.get("vin")
            ]
        if isinstance(data, dict):
            self._last_data = {
                vin: vehicle_data
                for vin, vehicle_data in data.items()
                if isinstance(vin, str) and isinstance(vehicle_data, dict)
            }

    async def _async_update_data(self) -> dict[str, Any]:
        if not self.vehicles:
            try:
                self.vehicles = await self.api.get_vehicles()
            except TeslitaApiError as err:
                if not self.vehicles:
                    self.vehicles = [
                        vehicle_data["vehicle"]
                        for vehicle_data in self._last_data.values()
                        if isinstance(vehicle_data.get("vehicle"), dict)
                        and vehicle_data["vehicle"].get("vin")
                    ]
                if not self.vehicles:
                    raise UpdateFailed(str(err)) from err
                _LOGGER.warning(
                    "Teslita-Fahrzeugliste nicht erreichbar; nutze Cache: %s", err
                )

        active_vins = {vehicle["vin"] for vehicle in self.vehicles}
        self._last_data = {
            vin: data for vin, data in self._last_data.items() if vin in active_vins
        }

        endpoint_results = await asyncio.gather(
            *(
                asyncio.gather(
                    self.api.get_vehicle_state(vehicle["vin"]),
                    self.api.get_vehicle_location(vehicle["vin"]),
                    self.api.get_pack_health(vehicle["vin"]),
                    self.api.get_live_signals(vehicle["vin"]),
                    return_exceptions=True,
                )
                for vehicle in self.vehicles
            )
        )

        for vehicle, results in zip(self.vehicles, endpoint_results, strict=True):
            vin = vehicle["vin"]
            current = self._last_data.get(vin, {})
            current["vehicle"] = vehicle
            for key, result in zip(
                ("state", "location", "pack_health", "live_signals"),
                results,
                strict=True,
            ):
                if isinstance(result, asyncio.CancelledError):
                    raise result
                if isinstance(result, Exception):
                    _LOGGER.warning(
                        "Teslita-Endpunkt %s für Fahrzeug %s fehlgeschlagen; "
                        "nutze den letzten bekannten Wert: %s",
                        key,
                        vin,
                        result,
                    )
                    continue
                current[key] = _merge_last_known(current.get(key), result)
            self._last_data[vin] = current

        await self._store.async_save(
            {"vehicles": self.vehicles, "data": self._last_data}
        )
        return self._last_data
