"""Aktualisierung der Teslita-Daten und Speicherung der letzten Messwerte."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from random import uniform
from time import monotonic
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import AuthError, TeslitaApi, TeslitaApiError, vehicle_info
from .const import (
    CONF_DYNAMIC,
    CONF_KEEP,
    CONF_LOCATION,
    CONF_SCAN_INTERVAL,
    CONF_VEHICLES,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .status import charging_state, vehicle_status

_LOGGER = logging.getLogger(__name__)
_CACHE_VERSION = 1
SOURCES = ("state", "location", "pack_health", "live_signals", "plug")


def _cache_key(entry_id: str) -> str:
    return f"{DOMAIN}_{entry_id}_last_known_data"


async def async_remove_cache(hass: HomeAssistant, entry_id: str) -> None:
    await Store(hass, _CACHE_VERSION, _cache_key(entry_id)).async_remove()


def _merge_last_known(old: Any, new: Any) -> Any:
    """Nur neu gelieferte Werte ersetzen, auch bei einzelnen Reifen und Türen."""
    if new is None:
        return old
    if isinstance(new, dict):
        merged = dict(old) if isinstance(old, dict) else {}
        for key, value in new.items():
            if value is not None:
                merged[key] = _merge_last_known(merged.get(key), value)
        return merged
    return new


class TeslitaCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Trennt gespeicherte Messwerte vom aktuellen Verbindungszustand."""

    def __init__(
        self, hass: HomeAssistant, api: TeslitaApi, entry: ConfigEntry
    ) -> None:
        self.api = api
        self.interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        self.dynamic = entry.options.get(CONF_DYNAMIC, False)
        self.track = entry.options.get(CONF_LOCATION, True)
        self.keep = entry.options.get(CONF_KEEP, True)
        self.selection = set(entry.options.get(CONF_VEHICLES, []))
        self.vehicles: list[dict[str, str]] = []
        self._next_discovery = 0.0
        self._catalog_loaded = False
        self._store = Store(hass, _CACHE_VERSION, _cache_key(entry.entry_id))
        self._saved: dict[str, Any] = {}
        self._failures = 0
        self._resume_vin: str | None = None
        self._problems: set[str] = set()
        self.last_success: dict[str, datetime] = {}
        self.timestamp_listeners: set[str] = set()
        super().__init__(
            hass,
            logger=_LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(seconds=self.interval),
            always_update=False,
        )

    async def async_load_cache(self) -> None:
        cached = await self._store.async_load()
        if not isinstance(cached, dict):
            return
        self._saved = cached
        vehicles = cached.get("vehicles")
        if isinstance(vehicles, list):
            self.vehicles = [
                vehicle_info(v)
                for v in vehicles
                if isinstance(v, dict) and isinstance(v.get("vin"), str) and v["vin"]
            ]
            self._catalog_loaded = True
        old_data = cached.get("data")
        clean = {}
        if isinstance(old_data, dict):
            for vin in self.selected_vins:
                old = old_data.get(vin)
                if not isinstance(old, dict):
                    continue
                values = {k: old[k] for k in SOURCES if isinstance(old.get(k), dict)}
                if not self.track and "location" in values:
                    values["location"] = {
                        k: v
                        for k, v in values["location"].items()
                        if k in ("driving", "is_fresh", "has_signal")
                    }
                clean[vin] = values
        # Datenschutzoptionen auch bei fehlender Verbindung sofort anwenden.
        await self._save(clean)

    @property
    def selected_vins(self) -> set[str]:
        return {
            v["vin"]
            for v in self.vehicles
            if not self.selection or v["vin"] in self.selection
        }

    async def _save(self, values: dict[str, Any]) -> None:
        snapshot = {"vehicles": self.vehicles, "data": values}
        if snapshot != self._saved:
            await self._store.async_save(snapshot)
            self._saved = snapshot

    async def _discover(self) -> None:
        if monotonic() < self._next_discovery:
            return
        try:
            self.vehicles = await self.api.get_vehicles()
        except AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except TeslitaApiError as err:
            if not self._catalog_loaded:
                raise UpdateFailed(str(err)) from err
            self._problem("Fahrzeugliste", True)
            return
        self._problem("Fahrzeugliste", False)
        self._next_discovery = monotonic() + 6 * 3600
        self._catalog_loaded = True

    def _problem(self, name: str, failed: bool) -> None:
        if failed and name not in self._problems:
            self._problems.add(name)
            _LOGGER.warning("Teslita – %s nicht erreichbar", name)
        elif not failed and name in self._problems:
            self._problems.remove(name)
            _LOGGER.info("Teslita – %s wieder erreichbar", name)

    async def _fetch(self, vin: str) -> dict[str, dict[str, Any]]:
        """Ein fehlerhafter Endpunkt blockiert die übrigen Sensoren nicht."""
        results = await asyncio.gather(
            self.api.get_vehicle_state(vin),
            self.api.get_vehicle_location(vin, self.track),
            self.api.get_pack_health(vin),
            self.api.get_live_signals(vin),
            self.api.get_plug(vin),
            return_exceptions=True,
        )
        fresh = {}
        for name, result in zip(SOURCES, results, strict=True):
            if isinstance(result, AuthError):
                raise ConfigEntryAuthFailed(str(result)) from result
            if isinstance(result, TeslitaApiError):
                continue
            if isinstance(result, BaseException):
                raise result
            fresh[name] = result
        return fresh

    async def _async_update_data(self) -> dict[str, Any]:
        await self._discover()
        active = self.selected_vins
        data = {}
        cache = {}
        failures = set()
        fast = False
        reachable = False
        self.last_success = {
            vin: ts for vin, ts in self.last_success.items() if vin in active
        }
        cars = [car for car in self.vehicles if car["vin"] in active]
        # Bei einer Drosselung im nächsten Durchlauf mit dem betroffenen Auto anfangen.
        if self._resume_vin in active:
            start = next(
                i for i, car in enumerate(cars) if car["vin"] == self._resume_vin
            )
            cars = cars[start:] + cars[:start]
        self._resume_vin = None
        for vehicle in cars:
            vin = vehicle["vin"]
            fresh = await self._fetch(vin)
            if self.api.blocked_until > monotonic() and self._resume_vin is None:
                self._resume_vin = vin
            failed = set(SOURCES).difference(fresh)
            failures.update(failed)
            reachable |= bool(fresh)
            if not failed:
                self.last_success[vin] = datetime.now(UTC)
            previous = self._saved.get("data", {}).get(vin, {})
            values = _merge_last_known(previous, fresh)
            charge = charging_state(
                fresh, previous.get("state", {}).get("charging_state")
            )
            if charge is not None:
                values.setdefault("state", {})
                values["state"] = {**values["state"], "charging_state": charge}
            cache[vin] = values
            status = vehicle_status(fresh)
            signals = fresh.get("live_signals", {})
            fast |= status == "Fährt" or (
                signals.get("streaming") is not False
                and (
                    charge == "Charging"
                    or signals.get("HvacPower") == "HvacPowerStatePrecondition"
                )
            )
            data[vin] = {
                **values,
                "vehicle": vehicle,
                "failed": failed,
                "vehicle_status": status,
                "online": bool(fresh),
                "streaming": signals.get("streaming"),
            }
            if vin in self.timestamp_listeners:
                data[vin]["last_success"] = self.last_success.get(vin)

        limited = self.api.blocked_until > monotonic()
        down = bool(active) and not reachable
        self._problem("API", down and not limited)
        if limited != ("limit" in self._problems):
            if limited:
                self._problems.add("limit")
                _LOGGER.warning("Teslita-Anfragelimit erreicht. Abfragen pausieren.")
            else:
                self._problems.discard("limit")
                _LOGGER.info("Teslita-Abfragen werden fortgesetzt.")
        for source in SOURCES:
            if not down and not limited:
                self._problem(source, source in failures)
        if down or limited:
            self._failures = min(7, self._failures + 1)
            delay = min(MAX_SCAN_INTERVAL, self.interval * 2 ** (self._failures - 1))
            if limited:
                delay = max(delay, self.api.blocked_until - monotonic()) + uniform(1, 5)
        else:
            self._failures = 0
            delay = MIN_SCAN_INTERVAL if self.dynamic and fast else self.interval
        self.update_interval = timedelta(seconds=delay)
        await self._save(cache)
        return data
