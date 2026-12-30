"""Small read-only client for the Teslita API."""

from __future__ import annotations

import math
from collections import deque
from datetime import datetime
from time import monotonic
from typing import Any
from urllib.parse import quote

import aiohttp

from .const import BASE_URL

ERROR_MESSAGES = {
    "missing_auth": "Der API-Schlüssel fehlt.",
    "invalid_auth": "Der API-Schlüssel ist ungültig oder wurde widerrufen.",
    "forbidden": "Der API-Schlüssel hat keine ausreichende Berechtigung.",
    "not_found": "Die angeforderten Teslita-Daten wurden nicht gefunden.",
    "bad_request": "Die Anfrage an Teslita ist ungültig.",
    "rate_limited": "Das Teslita-Anfragelimit wurde erreicht.",
    "tesla_not_connected": "Mit diesem Teslita-Konto ist kein Tesla-Konto verbunden.",
    "upstream_error": "Der Tesla-Dienst ist derzeit nicht erreichbar.",
    "internal_error": "Bei Teslita ist ein interner Fehler aufgetreten.",
}


class TeslitaApiError(Exception):
    """Error returned by the Teslita API."""


class AuthError(TeslitaApiError):
    """Der Schlüssel ist ungültig oder hat keine Leserechte."""


class RateLimitError(TeslitaApiError):
    """Teslita begrenzt die Abfragen."""


def _data(payload: dict[str, Any]) -> dict[str, Any]:
    """Eine leere Telemetrieantwort ist zulässig."""
    data = payload.get("data", payload)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise TeslitaApiError("Unerwartetes Datenformat.")
    return data


def _number(value: Any) -> bool:
    return type(value) in (float, int) and math.isfinite(value)


def _charge_fields(data: dict[str, Any]) -> dict[str, str]:
    """Beide Endpunkte können denselben Ladevorgang melden."""
    fields = {}
    for key in ("charging_state", "detailed_charge_state"):
        value = data.get(key)
        if isinstance(value, str):
            value = value.strip()
            if value and not value.lower().endswith("unknown"):
                fields[key] = value
    return fields


class TeslitaApi:
    """Read-only Teslita API client."""

    def __init__(self, session: aiohttp.ClientSession, api_key: str) -> None:
        self._session = session
        self._api_key = api_key
        self._requests: deque[float] = deque()
        self.blocked_until = 0.0

    async def _get(self, path: str) -> dict[str, Any]:
        now = monotonic()
        while self._requests and self._requests[0] <= now - 60:
            self._requests.popleft()
        if len(self._requests) >= 120:
            self.blocked_until = max(self.blocked_until, self._requests[0] + 60)
        if now < self.blocked_until:
            raise RateLimitError(ERROR_MESSAGES["rate_limited"])
        self._requests.append(now)
        try:
            async with self._session.get(
                f"{BASE_URL}{path}",
                headers={"Authorization": f"Bearer {self._api_key}"},
                timeout=aiohttp.ClientTimeout(total=20),
                allow_redirects=False,
            ) as response:
                if response.status in (401, 403):
                    code = "forbidden" if response.status == 403 else "invalid_auth"
                    raise AuthError(ERROR_MESSAGES[code])
                if response.status == 429:
                    delay = response.headers.get("Retry-After", "")
                    seconds = (
                        int(delay) if delay.isdecimal() and len(delay) <= 8 else 60
                    )
                    self.blocked_until = max(
                        self.blocked_until, monotonic() + max(60, seconds)
                    )
                    raise RateLimitError(ERROR_MESSAGES["rate_limited"])
                payload = await response.json(content_type=None)
                if response.status >= 300:
                    error = (
                        payload.get("error", {}) if isinstance(payload, dict) else {}
                    )
                    code = str(error.get("code")) if isinstance(error, dict) else None
                    message = ERROR_MESSAGES.get(
                        code,
                        f"Teslita hat einen HTTP-Fehler {response.status} gemeldet.",
                    )
                    raise TeslitaApiError(message)
                if not isinstance(payload, dict):
                    raise TeslitaApiError(
                        "Teslita hat eine unerwartete Antwort gesendet."
                    )
                if payload.get("error"):
                    raise TeslitaApiError("Fehler in der Teslita-Antwort.")
                return payload
        except ValueError as err:
            raise TeslitaApiError("Ungültige JSON-Antwort von Teslita.") from err
        except TimeoutError as err:
            raise TeslitaApiError(
                "Zeitüberschreitung bei der Anfrage an Teslita."
            ) from err
        except aiohttp.ClientError as err:
            raise TeslitaApiError("Verbindung zur Teslita-API fehlgeschlagen.") from err

    async def get_me(self) -> dict[str, Any]:
        """Validate the key and return account metadata."""
        return await self._get("/me")

    async def get_vehicles(self) -> list[dict[str, Any]]:
        """Return currently connected vehicles, excluding archived vehicles."""
        response = await self._get("/vehicles")
        data = response.get("data")
        if not isinstance(data, list):
            raise TeslitaApiError("Ungültige Fahrzeugliste.")
        vehicles = []
        for item in data:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("vin"), str)
                or not item["vin"]
            ):
                raise TeslitaApiError("Ungültiger Fahrzeugeintrag.")
            if not item.get("disconnected_at"):
                vehicles.append(vehicle_info(item))
        return vehicles

    async def get_vehicle_state(self, vin: str) -> dict[str, Any]:
        data = _data(await self._get(f"/vehicles/{quote(vin, safe='')}/state"))
        result = {
            key: data[key]
            for key in (
                "battery_level",
                "charge_limit_soc",
                "rated_range_km",
                "odometer_km",
            )
            if _number(data.get(key)) and data[key] >= 0
        }
        result.update(_charge_fields(data))
        timestamp = data.get("last_signal_at")
        if isinstance(timestamp, str):
            try:
                if datetime.fromisoformat(timestamp).tzinfo is not None:
                    result["last_signal_at"] = timestamp
            except ValueError:
                pass
        return result

    async def get_charging_cycle(self, vin: str) -> dict[str, Any]:
        """Nur die Summen des aktuellen Zeitraums seit Ladeende übernehmen."""
        payload = await self._get(f"/charging/cycles?vin={quote(vin, safe='')}&limit=1")
        cycles = payload.get("data")
        if not isinstance(cycles, list):
            raise TeslitaApiError("Ungültige Ladezyklen.")
        if not cycles:
            return {}
        cycle = cycles[0]
        if not isinstance(cycle, dict) or cycle.get("vin", vin) != vin:
            raise TeslitaApiError("Ungültiger Ladezyklus.")
        # Ältere Seiten enthalten nur abgeschlossene Zeiträume.
        if cycle.get("is_open") is False:
            return {}

        result: dict[str, Any] = {}
        started = cycle.get("started_at")
        if isinstance(started, str):
            try:
                if datetime.fromisoformat(started).tzinfo is not None:
                    result["started_at"] = started
            except ValueError:
                pass
        for key in (
            "distance_km",
            "driving_seconds",
            "driving_kwh",
            "parking_kwh",
            "total_kwh",
        ):
            value = cycle.get(key)
            if not _number(value):
                continue
            if key in ("distance_km", "driving_seconds") and value < 0:
                continue
            if key == "total_kwh" and cycle.get("partial") is True:
                continue
            result[key] = value
        return result

    async def get_plug(self, vin: str) -> dict[str, Any]:
        payload = await self._get(
            f"/vehicles/{quote(vin, safe='')}/charging/plugged-in"
        )
        if isinstance(payload.get("data"), bool):
            return {"plugged_in": payload["data"]}
        data = _data(payload)
        value = data.get("plugged_in", payload.get("plugged_in"))
        result: dict[str, Any] = {}
        if data.get("is_fresh") is not False:
            result.update(_charge_fields(data))
        if isinstance(value, bool):
            result["plugged_in"] = value
        return result

    async def get_vehicle_location(self, vin: str, track: bool) -> dict[str, Any]:
        data = _data(await self._get(f"/vehicles/{quote(vin, safe='')}/location"))
        result = {
            key: data[key]
            for key in ("driving", "is_fresh")
            if isinstance(data.get(key), bool)
        }
        if "last_signal_at" in data:
            result["has_signal"] = bool(data["last_signal_at"])
        if track:
            lat, lon = data.get("latitude"), data.get("longitude")
            if (
                _number(lat)
                and _number(lon)
                and -90 <= lat <= 90
                and -180 <= lon <= 180
            ):
                result.update(latitude=lat, longitude=lon)
        return result

    async def get_pack_health(self, vin: str) -> dict[str, Any]:
        data = _data(await self._get(f"/vehicles/{quote(vin, safe='')}/pack-health"))
        tires = data.get("tpms_bar")
        if not isinstance(tires, dict):
            return {}
        return {
            "tpms_bar": {
                key: tires[key]
                for key in ("front_left", "front_right", "rear_left", "rear_right")
                if _number(tires.get(key))
            }
        }

    async def get_live_signals(self, vin: str) -> dict[str, Any]:
        data = _data(await self._get(f"/vehicles/{quote(vin, safe='')}/live-signals"))
        signals = data.get("signals", {})
        if not isinstance(signals, dict):
            raise TeslitaApiError("Ungültige Live-Signale.")
        result: dict[str, Any] = {}
        if isinstance(data.get("streaming"), bool):
            result["streaming"] = data["streaming"]
        for key in (
            "Locked",
            "FdWindow",
            "FpWindow",
            "RdWindow",
            "RpWindow",
            "SentryMode",
            "Version",
            "HvacPower",
            "DoorState",
        ):
            signal = signals.get(key)
            if not isinstance(signal, dict) or signal.get("unavailable") is True:
                continue
            value = signal.get("value")
            if value is None or (
                isinstance(value, str) and value.lower().endswith("unknown")
            ):
                continue
            if key == "Locked" and not isinstance(value, bool):
                continue
            if key == "DoorState" and not isinstance(value, (dict, str)):
                continue
            if key != "DoorState" and not isinstance(value, (str, bool, int, float)):
                continue
            result[key] = value
        return result


def vehicle_info(item: dict[str, Any]) -> dict[str, str]:
    """Nur die für die Geräteanzeige benötigten Fahrzeugdaten speichern."""
    return {
        key: item[key]
        for key in ("vin", "model", "custom_name", "display_name")
        if isinstance(item.get(key), str) and item[key]
    }
