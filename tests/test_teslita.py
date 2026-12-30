"""Lokale Regressionstests mit Home Assistant und simulierten API-Antworten."""

import json
import unittest
from datetime import datetime
from time import monotonic
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.exceptions import ConfigEntryAuthFailed

from custom_components.teslita import binary_sensor, config_flow, device_tracker, sensor
from custom_components.teslita.api import (
    AuthError,
    RateLimitError,
    TeslitaApi,
    TeslitaApiError,
)
from custom_components.teslita.coordinator import TeslitaCoordinator
from custom_components.teslita.diagnostics import async_get_config_entry_diagnostics
from custom_components.teslita.status import sentry_enabled, vehicle_status

VIN = "EXAMPLE0123456789"
CAR = {"vin": VIN, "model": "Model 3"}
PATHS = (
    "state", "location", "pack-health", "live-signals", "charging/plugged-in", "cycles"
)


class TeslitaTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.payload = {
            "vehicles": [CAR],
            "state": {"battery_level": 70, "charging_state": None},
            "location": {
                "driving": False,
                "is_fresh": True,
                "latitude": 51.2,
                "longitude": 8.5,
            },
            "pack-health": {"tpms_bar": {"front_left": 2.9}},
            "live-signals": {"streaming": True, "signals": {"Locked": {"value": True}}},
            "charging/plugged-in": {"plugged_in": False},
            "cycles": [],
        }
        self.api = TeslitaApi(MagicMock(), "test-secret")
        self.api._get = AsyncMock(side_effect=self.reply)
        self.hass = MagicMock()
        self.entry = SimpleNamespace(
            entry_id="test",
            options={},
            async_on_unload=MagicMock(),
            unique_id="123",
            update_listeners=[],
        )
        self.cache = AsyncMock()
        self.cache.async_load.return_value = None
        self.setup_coordinator()

    def setup_coordinator(self, **options):
        self.entry.options = options
        self.c = TeslitaCoordinator(self.hass, self.api, self.entry)
        self.entry.runtime_data = self.c
        self.c._store = self.cache

    async def reply(self, path):
        if path.startswith("/charging/cycles?"):
            data = self.payload["cycles"]
        else:
            data = self.payload[
                "vehicles" if path == "/vehicles" else path.split("/", 3)[-1]
            ]
        if isinstance(data, Exception):
            raise data
        return {"data": data}

    async def poll(self):
        self.c.data = await self.c._async_update_data()
        return self.c.data.get(VIN)

    def entity(self, key):
        for desc in sensor.SENSORS:
            if desc.key == key:
                return sensor.TeslitaSensor(self.c, VIN, desc)
        desc = next(d for d in binary_sensor.SIGNAL_SENSORS if d.key == key)
        return binary_sensor.TeslitaSignalSensor(self.c, VIN, desc)

    async def test_states(self):
        await self.poll()
        self.assertEqual(self.entity("vehicle_status").native_value, "Steht")
        self.assertEqual(self.entity("battery_level").name, "Batteriestand")
        self.assertFalse(self.entity("locked").is_on)
        self.assertTrue(self.entity("api_connection").is_on)
        self.assertEqual(
            self.entity("charging_state").native_value, "Nicht angeschlossen"
        )
        self.assertFalse(self.entity("plugged_in").is_on)
        self.assertFalse(self.entity("last_success").entity_registry_enabled_default)
        self.assertTrue(self.entity("streaming").is_on)
        self.assertEqual(device_tracker.TeslitaTracker(self.c, VIN).latitude, 51.2)
        self.assertEqual(self.entity("odometer_km").state_class, "total_increasing")
        self.assertEqual(
            self.entity("software_version").unique_id, VIN + "_software_version"
        )

    async def test_status_and_polling(self):
        # Auch eine bisher aktivierte Option darf das feste Intervall nicht ändern.
        self.setup_coordinator(scan_interval=180, dynamic_interval=True)
        for driving, recent, stream, status in [
            (True, True, True, "Fährt"),
            (False, True, True, "Steht"),
            (False, False, True, "Ruht"),
            (False, False, False, "Schläft"),
            (None, None, False, None),
        ]:
            self.payload["location"].update(driving=driving, is_fresh=recent)
            self.payload["live-signals"]["streaming"] = stream
            item = await self.poll()
            self.assertEqual(item["vehicle_status"], status)
            self.assertEqual(self.c.update_interval.total_seconds(), 180)
        self.assertIsNone(vehicle_status({}))
        self.payload["live-signals"] = {
            "streaming": True,
            "signals": {"HvacPower": {"value": "HvacPowerStatePrecondition"}},
        }
        await self.poll()
        self.assertEqual(self.c.update_interval.total_seconds(), 180)

    async def test_no_signal_or_location_permission(self):
        self.setup_coordinator(track_location=False)
        self.payload["location"].update(
            is_fresh=False, last_signal_at=None, gear="D", speed_kmh=70
        )
        self.payload["live-signals"]["streaming"] = False
        item = await self.poll()
        self.assertIsNone(item["vehicle_status"])
        self.assertEqual(set(item["location"]), {"driving", "is_fresh", "has_signal"})
        entry = SimpleNamespace(
            domain="device_tracker",
            unique_id=VIN + "_location",
            entity_id="device_tracker.car",
        )
        registry = MagicMock()
        add = MagicMock()
        with (
            patch.object(device_tracker.er, "async_get", return_value=registry),
            patch.object(
                device_tracker.er,
                "async_entries_for_config_entry",
                return_value=[entry],
            ),
        ):
            await device_tracker.async_setup_entry(self.hass, self.entry, add)
        registry.async_remove.assert_called_once_with(entry.entity_id)
        add.assert_not_called()

    async def test_charge(self):
        self.payload["charging/plugged-in"] = {"plugged_in": None}
        await self.poll()
        self.assertIsNone(self.entity("charging_state").native_value)
        self.payload["charging/plugged-in"] = {"plugged_in": True}
        self.payload["state"]["charging_state"] = "Charging"
        await self.poll()
        self.assertEqual(self.entity("charging_state").native_value, "Lädt")
        self.assertEqual(self.c.update_interval.total_seconds(), 300)
        self.payload["state"] = {}
        self.payload["charging/plugged-in"] = None
        await self.poll()
        self.assertEqual(self.entity("charging_state").native_value, "Lädt")

    async def test_charge_transitions(self):
        await self.poll()
        self.payload["charging/plugged-in"] = {"plugged_in": True}
        await self.poll()
        self.assertEqual(self.entity("charging_state").native_value, "Angeschlossen")
        self.payload["state"] = {"charging_state": "Charging"}
        await self.poll()
        self.payload["state"] = TeslitaApiError()
        await self.poll()
        self.assertEqual(self.entity("charging_state").native_value, "Lädt")
        self.payload["charging/plugged-in"] = {"plugged_in": False}
        await self.poll()
        self.assertEqual(
            self.entity("charging_state").native_value, "Nicht angeschlossen"
        )

    async def test_charge_from_plug(self):
        self.setup_coordinator(scan_interval=900, dynamic_interval=True)
        await self.poll()
        plug = {"plugged_in": True, "is_fresh": True}
        self.payload["charging/plugged-in"] = plug
        for state, expected in [
            (None, "Angeschlossen"),
            ("Idle", "Bereit"),
            ("Charging", "Lädt"),
            ("Stopped", "Gestoppt"),
            ("Charging", "Lädt"),
            ("Complete", "Abgeschlossen"),
        ]:
            with self.subTest(state=state):
                plug["charging_state"] = state
                self.api._get.reset_mock()
                await self.poll()
                self.assertEqual(self.entity("charging_state").native_value, expected)
                self.assertEqual(self.c.update_interval.total_seconds(), 900)
                self.assertEqual(self.api._get.await_count, len(PATHS))

    async def test_charge_details(self):
        self.payload["charging/plugged-in"] = {"plugged_in": True}
        for source in ("state", "charging/plugged-in"):
            with self.subTest(source=source):
                self.setup_coordinator()
                self.payload[source]["detailed_charge_state"] = (
                    "DetailedChargeStateCharging"
                )
                await self.poll()
                self.assertEqual(self.entity("charging_state").native_value, "Lädt")
                del self.payload[source]["detailed_charge_state"]

    async def test_charge_conflicts(self):
        plug = {"plugged_in": True, "charging_state": "Charging", "is_fresh": False}
        self.payload["charging/plugged-in"] = plug
        await self.poll()
        self.assertEqual(self.entity("charging_state").native_value, "Angeschlossen")
        plug["is_fresh"] = True
        self.payload["state"]["charging_state"] = "Connected"
        await self.poll()
        self.assertEqual(self.entity("charging_state").native_value, "Lädt")
        self.payload["state"]["charging_state"] = "Stopped"
        await self.poll()
        self.assertEqual(self.entity("charging_state").native_value, "Gestoppt")
        plug["plugged_in"] = False
        self.payload["state"]["charging_state"] = "Charging"
        await self.poll()
        self.assertEqual(self.entity("charging_state").native_value, "Nicht angeschlossen")

    async def test_cycle_sensors(self):
        cycle = {
            "vin": VIN,
            "is_open": True,
            "charge_started_at": "2026-12-28T15:06:12Z",
            "started_at": "2026-12-28T15:41:16Z",
            "distance_km": 96.2,
            "driving_seconds": 6482,
            "driving_kwh": 15.36,
            "parking_kwh": 0.76,
            "total_kwh": 16.12,
            "drives": [{"place": "Privater Ort"}],
            "stops": [{"trip_id": "123"}],
        }
        self.payload["cycles"] = [cycle]
        await self.poll()
        self.api._get.assert_any_await(f"/charging/cycles?vin={VIN}&limit=1")
        expected = {
            "last_charge": datetime.fromisoformat("2026-12-28T16:41:16+01:00"),
            "cycle_distance": 96.2,
            "cycle_driving_time": "1 Std. 48 Min.",
            "cycle_driving_energy": 15.36,
            "cycle_parking_energy": 0.76,
            "cycle_total_energy": 16.12,
            "cycle_average_driving": 15.97,
        }
        self.assertEqual(
            {desc.key for desc in sensor.SENSORS if desc.data_source == "cycle"},
            set(expected),
        )
        for key, value in expected.items():
            with self.subTest(key=key):
                entity = self.entity(key)
                self.assertEqual(entity.native_value, value)
                self.assertIsNone(entity.state_class)
        self.assertEqual(
            set(self.c._saved["data"][VIN]["cycle"]),
            {
                "started_at", "distance_km", "driving_seconds",
                "driving_kwh", "parking_kwh", "total_kwh",
            },
        )
        self.assertEqual(self.entity("cycle_distance").native_unit_of_measurement, "km")
        self.assertEqual(self.entity("cycle_total_energy").native_unit_of_measurement, "kWh")
        self.assertEqual(
            self.entity("cycle_average_driving").native_unit_of_measurement, "kWh/100 km"
        )
        await self.poll()
        self.cache.async_save.assert_awaited_once()

    async def test_cycle_reset_and_partial(self):
        self.payload["cycles"] = [
            {"is_open": True, "distance_km": 50, "driving_kwh": 8, "total_kwh": 9}
        ]
        await self.poll()
        self.assertEqual(self.entity("cycle_average_driving").native_value, 16)
        cycle = {
            "is_open": True,
            "partial": True,
            "distance_km": 0,
            "driving_seconds": 0,
            "driving_kwh": 0,
            "total_kwh": None,
        }
        self.payload["cycles"] = [cycle]
        await self.poll()
        self.assertIsNone(self.entity("cycle_average_driving").native_value)
        self.assertIsNone(self.entity("cycle_total_energy").native_value)
        self.assertIsNone(self.entity("cycle_parking_energy").native_value)
        self.assertEqual(self.entity("cycle_driving_time").native_value, "0 Min.")
        cycle.update(distance_km=5, driving_kwh=None, parking_kwh=-0.04)
        await self.poll()
        self.assertIsNone(self.entity("cycle_average_driving").native_value)
        self.assertEqual(self.entity("cycle_parking_energy").native_value, -0.04)
        cycle.update(is_open=False)
        await self.poll()
        self.assertIsNone(self.entity("cycle_distance").native_value)

    async def test_cycle_per_vehicle(self):
        self.payload["vehicles"] = [CAR, {"vin": "SECOND"}]
        self.payload["cycles"] = [{"vin": VIN, "is_open": True, "distance_km": 42}]
        await self.poll()
        self.api._get.assert_any_await("/charging/cycles?vin=SECOND&limit=1")
        self.assertEqual(self.entity("cycle_distance").native_value, 42)
        # Die Test-API liefert absichtlich auch für SECOND die Daten von VIN.
        self.assertNotIn("cycle", self.c.data["SECOND"])
        self.assertIn("cycle", self.c.data["SECOND"]["failed"])

    async def test_cycle_outage(self):
        self.payload["cycles"] = [{"is_open": True, "distance_km": 10}]
        await self.poll()
        self.cache.async_load.return_value = self.c._saved
        self.setup_coordinator()
        await self.c.async_load_cache()
        self.payload["cycles"] = TeslitaApiError()
        await self.poll()
        self.assertEqual(self.entity("cycle_distance").native_value, 10)
        self.assertTrue(self.entity("cycle_distance").available)
        self.c.keep = False
        self.assertFalse(self.entity("cycle_distance").available)
        self.assertTrue(self.entity("battery_level").available)
        self.payload["cycles"] = []
        await self.poll()
        self.assertIsNone(self.entity("cycle_distance").native_value)

    async def test_cache(self):
        first = await self.poll()
        await self.poll()
        self.cache.async_save.assert_awaited_once()
        self.payload["state"]["battery_level"] = 85
        self.payload["pack-health"] = None
        second = await self.poll()
        self.assertEqual(first["state"]["battery_level"], 70)
        self.assertEqual(second["state"]["battery_level"], 85)
        self.assertEqual(self.entity("tpms_front_left").native_value, 2.9)
        self.assertEqual(self.cache.async_save.await_count, 2)

    async def test_restore_and_privacy(self):
        await self.poll()
        self.cache.async_load.return_value = self.cache.async_save.call_args.args[0]
        self.setup_coordinator(track_location=False)
        await self.c.async_load_cache()
        self.assertNotIn("latitude", str(self.cache.async_save.call_args))
        self.payload["vehicles"] = TeslitaApiError()
        self.payload["state"] = TeslitaApiError()
        item = await self.poll()
        self.assertNotIn("longitude", str(item))
        self.assertEqual(self.entity("battery_level").native_value, 70)
        self.assertEqual(item["vehicle_status"], "Steht")
        info = json.dumps(
            await async_get_config_entry_diagnostics(self.hass, self.entry)
        )
        for value in (VIN, "51.2", "test-secret", "Model 3", "latitude"):
            self.assertNotIn(value, info)

    async def test_errors(self):
        self.setup_coordinator(keep_last_values=False)
        await self.poll()
        self.payload["location"] = TeslitaApiError()
        await self.poll()
        self.assertFalse(self.entity("vehicle_status").available)
        self.assertTrue(self.entity("battery_level").available)
        self.assertTrue(self.entity("api_connection").is_on)
        previous = self.c.last_success[VIN]
        backup = dict(self.payload)
        for key in PATHS:
            self.payload[key] = TeslitaApiError()
        for delay in (300, 600, 1200, 2400, 3600, 3600):
            item = await self.poll()
            self.assertFalse(self.entity("battery_level").available)
            self.assertFalse(self.entity("api_connection").is_on)
            self.assertIsNone(item["vehicle_status"])
            self.assertEqual(self.c.update_interval.total_seconds(), delay)
        self.assertEqual(previous, self.c.last_success[VIN])
        self.payload = backup
        await self.poll()
        self.assertEqual(self.c.update_interval.total_seconds(), 300)
        self.assertTrue(self.entity("battery_level").available)
        self.payload["live-signals"] = AuthError()
        with self.assertRaises(ConfigEntryAuthFailed):
            await self.poll()

    async def test_vehicles(self):
        await self.poll()
        self.payload["vehicles"] = [{"vin": "SECOND"}, CAR]
        self.c._next_discovery = 0
        await self.poll()
        self.assertEqual(len(self.c.data), 2)
        self.payload["vehicles"] = [{"vin": "SECOND"}]
        self.c._next_discovery = 0
        await self.poll()
        self.assertNotIn(VIN, self.c.data)
        self.setup_coordinator(vehicles=[VIN])
        self.payload["vehicles"] = [CAR, {"vin": "SECOND"}]
        self.api._get.reset_mock()
        await self.poll()
        self.assertNotIn("SECOND", str(self.api._get.call_args_list))
        self.assertEqual(set(self.c.data), {VIN})

    async def test_options(self):
        self.payload["vehicles"] = [CAR, {"vin": "SECOND"}]
        await self.poll()
        flow = config_flow.TeslitaOptionsFlow()
        flow.hass = self.hass
        flow.handler = "test"
        self.hass.config_entries.async_get_known_entry.return_value = self.entry
        form = await flow.async_step_init()
        schema = form["data_schema"]
        defaults = schema({})
        self.assertEqual(defaults["scan_interval"], 300)
        self.assertTrue(defaults["track_location"])
        self.assertNotIn("dynamic_interval", defaults)
        self.assertEqual(len(defaults["vehicles"]), 2)
        with self.assertRaises(config_flow.vol.Invalid):
            schema({"scan_interval": 59})
        for seconds in (60, 3600):
            self.assertEqual(schema({"scan_interval": seconds})["scan_interval"], seconds)
        result = await flow.async_step_init(defaults)
        self.assertNotIn("vehicles", result["data"])

    async def test_legacy_interval_options(self):
        self.setup_coordinator(scan_interval=120, dynamic_interval=True, track_location=False)
        await self.poll()
        flow = config_flow.TeslitaOptionsFlow()
        flow.hass = self.hass
        flow.handler = "test"
        self.hass.config_entries.async_get_known_entry.return_value = self.entry
        form = await flow.async_step_init()
        result = await flow.async_step_init(form["data_schema"]({}))
        self.assertNotIn("dynamic_interval", result["data"])
        self.assertEqual(result["data"]["scan_interval"], 120)
        self.assertFalse(result["data"]["track_location"])
        info = await async_get_config_entry_diagnostics(self.hass, self.entry)
        self.assertNotIn("dynamisch", info)
        self.assertEqual(info["aktuelles_intervall"], 120)

    async def test_key(self):
        flow = config_flow.TeslitaConfigFlow()
        flow.hass = self.hass
        flow.context = {"source": "reconfigure", "entry_id": "test"}
        self.hass.config_entries.async_get_known_entry.return_value = self.entry
        with (
            patch.object(config_flow, "async_get_clientsession"),
            patch.object(config_flow, "TeslitaApi") as client,
        ):
            client.return_value.get_me = AsyncMock(
                return_value={"user": {"id": "234"}, "key": {"scopes": ["read"]}}
            )
            result = await flow.async_step_reconfigure({"api_key": "test"})
            self.assertEqual(result["errors"]["base"], "wrong_account")
            client.return_value.get_me.return_value = {
                "user": {"id": "123"},
                "key": {"scopes": []},
            }
            result = await flow.async_step_reconfigure({"api_key": "test"})
            self.assertEqual(result["errors"]["base"], "missing_read")

    async def test_api(self):
        session = MagicMock()
        response = session.get.return_value.__aenter__.return_value
        api = TeslitaApi(session, "example")
        response.status = 200
        response.json = AsyncMock(side_effect=ValueError())
        with self.assertRaises(TeslitaApiError):
            await api.get_me()
        for status in (401, 403):
            response.status = status
            with self.assertRaises(AuthError):
                await api.get_me()
        response.status = 429
        response.headers = {"Retry-After": "120"}
        for _ in range(2):
            with self.assertRaises(RateLimitError):
                await api.get_me()
        self.assertGreater(api.blocked_until, monotonic() + 115)
        self.assertEqual(session.get.call_count, 4)

    async def test_migration_and_new_vehicle(self):
        await self.poll()
        self.entry.pref_disable_polling = True
        old = SimpleNamespace(
            domain="binary_sensor",
            unique_id=VIN + "_driving",
            entity_id="binary_sensor.car",
        )
        other = SimpleNamespace(
            domain="binary_sensor",
            unique_id=VIN + "_locked",
            entity_id="binary_sensor.lock",
        )
        registry = MagicMock()
        entities = []
        with (
            patch.object(binary_sensor.er, "async_get", return_value=registry),
            patch.object(
                binary_sensor.er,
                "async_entries_for_config_entry",
                return_value=[old, other],
            ),
        ):
            await binary_sensor.async_setup_entry(
                self.hass, self.entry, entities.extend
            )
        registry.async_remove.assert_called_once_with(old.entity_id)
        self.assertNotIn(VIN + "_driving", [e.unique_id for e in entities])
        self.assertEqual(len(entities), len(binary_sensor.SIGNAL_SENSORS))
        self.payload["vehicles"] = [CAR, {"vin": "SECOND"}]
        self.c._next_discovery = 0
        await self.poll()
        self.c.async_update_listeners()
        self.c.async_update_listeners()
        self.assertEqual(len(entities), 2 * len(binary_sensor.SIGNAL_SENSORS))
        self.payload["vehicles"] = [{"vin": "SECOND"}]
        self.c._next_discovery = 0
        await self.poll()
        self.assertFalse(entities[0].available)

    async def test_reauthentication(self):
        self.entry.title = "Teslita"
        self.entry.data = {"api_key": "old"}
        self.hass.config_entries.async_get_known_entry.return_value = self.entry
        for source in ("reauth", "reconfigure"):
            flow = config_flow.TeslitaConfigFlow()
            flow.hass = self.hass
            flow.context = {"source": source, "entry_id": "test"}
            with (
                patch.object(config_flow, "async_get_clientsession"),
                patch.object(config_flow, "TeslitaApi") as client,
            ):
                client.return_value.get_me = AsyncMock(
                    return_value={"user": {"id": "123"}, "key": {"scopes": ["read"]}}
                )
                form = await (
                    flow.async_step_reauth({})
                    if source == "reauth"
                    else flow.async_step_reconfigure()
                )
                self.assertEqual(form["type"], "form")
                step = getattr(flow, "async_step_" + form["step_id"])
                result = await step({"api_key": " new "})
                self.assertEqual(result["reason"], source + "_successful")
                self.assertEqual(
                    self.hass.config_entries.async_update_entry.call_args.kwargs[
                        "data"
                    ],
                    {"api_key": "new"},
                )

    async def test_real_refresh(self):
        from homeassistant.config_entries import ConfigEntryState

        self.entry.state = ConfigEntryState.SETUP_IN_PROGRESS
        self.entry.pref_disable_polling = True
        await self.c.async_config_entry_first_refresh()
        listener = MagicMock()
        self.c.async_add_listener(listener)
        await self.c.async_refresh()
        listener.assert_not_called()
        self.payload["location"]["driving"] = True
        await self.c.async_refresh()
        listener.assert_called_once()
        self.assertEqual(self.entity("vehicle_status").native_value, "Fährt")

    def test_sentry(self):
        self.assertIsNone(sentry_enabled("FutureState"))
        self.assertFalse(sentry_enabled("SentryModeStateOff"))
        self.assertTrue(sentry_enabled("SentryModeStateArmed"))
