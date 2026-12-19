# Teslita für Home Assistant

Diese Integration zeigt in Home Assistant die von Teslita gespeicherten Fahrzeugdaten an. Sie fragt Fahrzeugdaten ausschließlich lesend ab und sendet keine Befehle an das Fahrzeug.

## Installation

### Marketplace (Home Assistant 2026.11 und neuer)

1. Öffne **Einstellungen → Marketplace** und wähle **Add from link**.
2. Gib `https://github.com/niro93/ha-teslita` ein und wähle **Add**. Falls nötig, wähle den Typ **Integration**.
3. Öffne **Teslita** im Marketplace und wähle **Install**.
4. Folge dem Einrichtungsdialog. Falls er nicht automatisch startet, füge **Teslita** unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** hinzu.

Bei der Einrichtung wird ein Teslita-API-Schlüssel mit dem Lesebereich `read` benötigt. Die Bereiche `write` und `control` sind nicht erforderlich.

## Teslita-API-Schlüssel anlegen

1. Öffne in Teslita [Einstellungen → API](https://teslita.com/settings/api).
2. Erstelle einen API-Schlüssel und aktiviere dafür nur den Lesebereich `read`.
3. Kopiere den Schlüssel und gib ihn bei der Einrichtung der Integration in Home Assistant ein. Der Schlüssel wird bei der Erstellung angezeigt; bewahre ihn daher sicher auf.

## Fahrzeugdaten

Die Integration stellt folgende Daten bereit:

- Batteriestand
- Ladestatus (deutsche Anzeige) und Ladelimit
- Reichweite und Kilometerstand (mit Langzeitstatistiken für den Kilometerstand)
- Installierte Softwareversion des Fahrzeugs
- Reifendrücke in bar
- Tür- und Kofferraumzustände, Verriegelung, Fensterzustände und Wächter-Modus
- Standort als Geräte-Tracker
- Bewegungsstatus als Binärsensor
- Zeitpunkt des letzten Signals (`last_signal_at`)

### Beispielansicht der Entitäten in Home Assistant

![Entitäten der Teslita-Integration in Home Assistant](screenshots/teslita-entitaeten.png)

Der Screenshot zeigt den Stand vor den Tür- und Kofferraumsensoren.

Die Integration liest Teslitas gespeicherte Telemetrie aus. Sie weckt oder steuert das Fahrzeug nicht. Für Verriegelung, Fenster und Wächter-Modus werden ausschließlich diese sechs Werte aus der Live-Signalantwort verarbeitet. Bei API-Ausfällen oder fehlenden Einzelwerten zeigt sie den letzten bekannten Wert an; die Werte können dadurch veraltet sein. `last_signal_at` gibt den Zeitpunkt des letzten beliebigen Signals an, nicht den individuellen Aktualisierungszeitpunkt jedes Werts.

## Abfrageintervall

Das Intervall ist in den Optionen der Integration einstellbar. Standardmäßig werden Daten alle 300 Sekunden abgerufen; möglich sind 60 bis 3600 Sekunden. Teslita dokumentiert ein Limit von 120 Anfragen pro Minute und API-Schlüssel. Dieses Limit teilen sich alle Anwendungen, die denselben Schlüssel verwenden.

## API-Schlüssel entfernen

Beim Löschen des Integrationseintrags entfernt Home Assistant den gespeicherten API-Schlüssel und den lokalen Cache der letzten Fahrzeugwerte. Der Schlüssel bleibt in Teslita aktiv und muss dort separat widerrufen werden.

## Entwicklung

Die Entwicklung dieser Integration erfolgte mit Unterstützung generativer KI.
