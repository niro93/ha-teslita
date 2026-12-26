"""Anzeigen aus den Signalen derselben Abfrage ableiten."""


def vehicle_status(fresh: dict) -> str | None:
    """Keine Fahrt und keinen Schlaf aus einem alten Cache ableiten."""
    location = fresh.get("location", {})
    driving = location.get("driving")
    recent = location.get("is_fresh")
    streaming = fresh.get("live_signals", {}).get("streaming")
    if driving is True and recent is not False:
        return "Fährt"
    if driving is False and recent is True:
        return "Steht"
    if recent is False and driving is False and location.get("has_signal") is not False:
        if streaming is False:
            return "Schläft"
        if streaming is True:
            return "Ruht"
    return None


def charging_state(fresh: dict, previous: str | None = None) -> str | None:
    """Ein fehlender Ladezustand allein sagt nichts über das Ladekabel aus."""
    cable = fresh.get("plug", {})
    plug = cable.get("plugged_in")
    if plug is False:
        return "Disconnected"
    live = fresh.get("state", {})
    state = live.get("charging_state")
    if state in (None, "Connected"):
        state = cable.get("charging_state") or state
    if state in (None, "Connected"):
        for source in (live, cable):
            detail = source.get("detailed_charge_state", "")
            detail = detail.removeprefix("DetailedChargeState")
            if detail in {
                "Charging", "Starting", "Complete", "Stopped", "Idle", "Disconnected"
            }:
                state = detail
                break
    if plug is True and (
        state == "Disconnected"
        or (state is None and previous in (None, "Disconnected"))
    ):
        return "Connected"
    return state


def sentry_enabled(value: object) -> bool | None:
    """Nur bekannte Tesla-Modi auswerten."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return {1: False, 2: True, 3: True, 4: True, 5: True, 6: True}.get(value)
    mode = str(value).lower().replace("_", "").removeprefix("sentrymodestate")
    if mode == "off":
        return False
    if mode in {"idle", "armed", "aware", "panic", "quiet"}:
        return True
    return None
