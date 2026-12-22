"""Config flow for Teslita."""

from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry, OptionsFlowWithReload
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import AuthError, RateLimitError, TeslitaApi, TeslitaApiError
from .const import (
    CONF_API_KEY,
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
from .entity import vehicle_name


class TeslitaConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up Teslita using a read-scoped API key."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> TeslitaOptionsFlow:
        """Create the options flow for Teslita."""
        return TeslitaOptionsFlow()

    async def async_step_user(self, user_input=None):
        return await self._key_form("user", user_input)

    async def async_step_reconfigure(self, user_input=None):
        return await self._key_form(
            "reconfigure", user_input, self._get_reconfigure_entry()
        )

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        return await self._key_form(
            "reauth_confirm", user_input, self._get_reauth_entry()
        )

    async def _key_form(self, step, user_input, entry=None):
        errors = {}
        if user_input is not None:
            key = user_input[CONF_API_KEY].strip()
            api = TeslitaApi(async_get_clientsession(self.hass), key)
            try:
                if not key:
                    raise AuthError()
                account = await api.get_me()
                user = account.get("user")
                info = account.get("key")
                if (
                    not isinstance(user, dict)
                    or not user.get("id")
                    or not isinstance(info, dict)
                ):
                    raise TeslitaApiError()
                scopes = info.get("scopes")
                if not isinstance(scopes, list) or "read" not in scopes:
                    errors["base"] = "missing_read"
                elif entry and str(user["id"]) != entry.unique_id:
                    errors["base"] = "wrong_account"
                elif not entry and not await api.get_vehicles():
                    errors["base"] = "no_vehicles"
                else:
                    await self.async_set_unique_id(str(user["id"]))
                    data = {CONF_API_KEY: key}
                    if entry:
                        self._abort_if_unique_id_mismatch()
                        return self.async_update_reload_and_abort(
                            entry, data_updates=data
                        )
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=user.get("display_name") or "Teslita", data=data
                    )
            except AuthError:
                errors["base"] = "invalid_auth"
            except RateLimitError:
                errors["base"] = "rate_limited"
            except TeslitaApiError:
                errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id=step,
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_API_KEY): selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.PASSWORD
                        )
                    )
                }
            ),
            errors=errors,
        )


class TeslitaOptionsFlow(OptionsFlowWithReload):
    """Optionale Funktionen für dieses Konto."""

    async def async_step_init(self, user_input=None):
        options = self.config_entry.options
        coordinator = getattr(self.config_entry, "runtime_data", None)
        vehicles = getattr(coordinator, "vehicles", [])
        choices = {
            car["vin"]: f"{vehicle_name(car)} (…{car['vin'][-4:]})" for car in vehicles
        }
        selected = options.get(CONF_VEHICLES, [])
        show_selection = len(choices) > 1 or bool(selected and choices)
        errors = {}
        if user_input is not None:
            data = dict(user_input)
            if not show_selection and selected:
                data[CONF_VEHICLES] = selected
            elif show_selection:
                chosen = set(data.get(CONF_VEHICLES, []))
                if not chosen or not chosen.issubset(choices):
                    errors["base"] = "select_vehicle"
                elif chosen == choices.keys():
                    data.pop(CONF_VEHICLES, None)
            if not errors:
                return self.async_create_entry(title="", data=data)

        schema = {
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): vol.All(
                vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL)
            ),
            vol.Required(CONF_DYNAMIC, default=options.get(CONF_DYNAMIC, False)): bool,
            vol.Required(CONF_LOCATION, default=options.get(CONF_LOCATION, True)): bool,
            vol.Required(CONF_KEEP, default=options.get(CONF_KEEP, True)): bool,
        }
        if show_selection:
            enabled = [vin for vin in choices if not selected or vin in selected]
            schema[vol.Required(CONF_VEHICLES, default=enabled)] = (
                selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        multiple=True,
                        mode=selector.SelectSelectorMode.LIST,
                        options=[
                            {"value": vin, "label": name}
                            for vin, name in choices.items()
                        ],
                    )
                )
            )
        return self.async_show_form(
            step_id="init", data_schema=vol.Schema(schema), errors=errors
        )
