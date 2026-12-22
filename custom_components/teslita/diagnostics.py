"""Diagnose ohne Schlüssel, Fahrzeugkennungen, Messwerte oder Koordinaten."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict:
    coordinator = entry.runtime_data
    return {
        "abfrageintervall": coordinator.interval,
        "aktuelles_intervall": coordinator.update_interval.total_seconds(),
        "dynamisch": coordinator.dynamic,
        "standort": coordinator.track,
        "letzte_werte": coordinator.keep,
        "fahrzeuge_im_konto": len(coordinator.vehicles),
        "fahrzeuge": [
            {
                "api_erreichbar": item["online"],
                "fehlerhafte_endpunkte": sorted(item["failed"]),
                "datenuebertragung": item["streaming"],
            }
            for item in coordinator.data.values()
        ],
    }
