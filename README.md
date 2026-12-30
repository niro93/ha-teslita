# Teslita für Home Assistant

Diese Integration zeigt in Home Assistant die von Teslita gespeicherten Fahrzeugdaten an. Sie fragt Fahrzeugdaten ausschließlich lesend ab und sendet keine Befehle an das Fahrzeug.

## Installation

Teslita benötigt ab Version 1.3.1 mindestens Home Assistant 2026.6.0.

### Marketplace (Home Assistant 2026.11 und neuer)

1. Öffne **Einstellungen → Marketplace** und wähle **Add from link**.
2. Gib `https://github.com/niro93/ha-teslita` ein und wähle **Add**. Falls nötig, wähle den Typ **Integration**.
3. Öffne **Teslita** im Marketplace und wähle **Install**.
4. Folge dem Einrichtungsdialog. Falls er nicht automatisch startet, füge **Teslita** unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** hinzu.

Bei der Einrichtung wird ein Teslita-API-Schlüssel mit der Berechtigung "Daten lesen" benötigt. Die anderen Berechtigungen sind nicht erforderlich.

## Teslita-API-Schlüssel anlegen

1. Öffne in Teslita [Einstellungen → API](https://teslita.com/settings/api).
2. Erstelle einen API-Schlüssel und aktiviere dafür nur die Berechtigung "Daten lesen".
3. Kopiere den Schlüssel und gib ihn bei der Einrichtung der Integration in Home Assistant ein. Der Schlüssel wird bei der Erstellung angezeigt; bewahre ihn daher sicher auf.

## Fahrzeugdaten

Die Integration stellt folgende Daten bereit:

- Batteriestand
- Ladestatus, Ladelimit und angeschlossenes Ladekabel
- Reichweite und Kilometerstand
- Installierte Softwareversion
- Klimastatus mit Lüftung, Vorklimatisierung und Überhitzungsschutz
- Reifendrücke in bar
- Tür- und Kofferraumzustände, Verriegelung, Fensterzustände und Wächter-Modus
- Standort als Geräte-Tracker
- Fahrzeugstatus
- API-Verbindung, Datenübertragung und Zeitpunkt des letzten Signals

Die Integration liest gespeicherte Fahrzeugdaten. Sie weckt oder steuert das Fahrzeug nicht.

## Seit der letzten Ladung

**Letzte Ladung** zeigt das Ende des letzten Ladevorgangs in der lokalen Zeitzone an. Für den Zeitraum danach zeigt die Integration Kilometer, Fahrzeit, Fahrverbrauch, Standverbrauch und Gesamtverbrauch an. Der **Ø Fahrverbrauch seit letzter Ladung** berücksichtigt ausschließlich die beim Fahren verbrauchte Energie in kWh pro 100 km.

Teslita aktualisiert den [laufenden Zeitraum](https://docs.teslita.com/de#charging-cycles) bis zum Ende der letzten abgeschlossenen Fahrt. Fehlt ein Messwert, bleibt der zugehörige Sensor unbekannt. Bei 0 km gibt es noch keinen Durchschnitt.

## Fahrzeugstatus

Ab Version 1.3.0 ersetzt **Fahrzeugstatus** den Binärsensor **Fahrzeug bewegt sich**. Passe bestehende Automationen und Dashboard-Karten an. Für eine Fahrt prüfst du den neuen Sensor auf den Zustand `Fährt`.

| Anzeige | Bedeutung |
| --- | --- |
| Fährt | Teslita meldet Fahrt. Auch bei eingelegter Fahrstufe kann das Fahrzeug kurz stillstehen. |
| Steht | Keine Fahrt gemeldet und das letzte Signal ist höchstens fünf Minuten alt. |
| Ruht | Das letzte Signal ist älter als fünf Minuten und Teslita meldet noch eine laufende Übertragung. |
| Schläft | Das Fahrzeug meldet keine Fahrt und seit mindestens zehn Minuten sind keine Daten eingegangen. |

Der Schlafzustand ist eine Schätzung. Auch eine unterbrochene Mobilfunkverbindung kann dazu führen. Fehlen die erforderlichen Angaben, bleibt der Status unbekannt oder ist nicht verfügbar.

## Einstellungen

Unter **Einstellungen → Geräte & Dienste → Teslita** kannst du die Integration konfigurieren.

- **Abfrageintervall** – Das eingestellte Intervall gilt für alle ausgewählten Fahrzeuge, auch beim Fahren, Laden und Vorklimatisieren. Standard sind 300 Sekunden, einstellbar von 60 bis 3600 Sekunden.
- **Standort erfassen** – Beim Ausschalten entfernt die Integration den Tracker und die Koordinaten aus ihrem Cache. Teslita liefert die Position zusammen mit dem Fahrstatus. Die Integration verwirft die Koordinaten dann sofort. Bereits gespeicherte Verlaufsdaten unterliegen den Recorder-Einstellungen.
- **Letzte bekannte Werte anzeigen** – Bei Verbindungsproblemen bleiben Messwerte standardmäßig sichtbar und können veraltet sein. Schaltest du die Option aus, sind betroffene Entitäten während des Ausfalls nicht verfügbar. Fahrzeugstatus und Datenübertragung verwenden nur aktuelle Abfragen.
- **Fahrzeuge** – Bei mehreren Fahrzeugen kannst du eine Auswahl treffen. Sind alle ausgewählt, werden neue Fahrzeuge automatisch eingebunden. Die Fahrzeugliste wird beim Start und alle sechs Stunden aktualisiert.

Pro ausgewähltem Fahrzeug erfolgen sechs Leseanfragen je Abfrage. Das Standardlimit von [Teslita](https://docs.teslita.com/) beträgt 120 Anfragen pro Minute und API-Schlüssel. Bei Ausfällen oder erreichtem Limit verlängert die Integration die Wartezeit automatisch.

## Diagnose

**API-Verbindung** zeigt, ob mindestens eine Fahrzeugabfrage erfolgreich war. **Fahrzeug sendet Daten** zeigt, ob Teslita in den letzten zehn Minuten Daten empfangen hat. Der zusätzliche Sensor **Letzte erfolgreiche Abfrage** erfasst den letzten vollständig erfolgreichen Abruf für das Fahrzeug. Du kannst ihn bei Bedarf in der Entitätenliste aktivieren.

## API-Schlüssel ändern

Wähle im Menü des Teslita-Eintrags **Neu konfigurieren** und gib einen neuen Schlüssel für dasselbe Konto ein. Bei ungültigem Schlüssel fordert Home Assistant dich zur erneuten Anmeldung auf.

## API-Schlüssel entfernen

Beim Löschen des Integrationseintrags entfernt Home Assistant den gespeicherten API-Schlüssel und den lokalen Cache der letzten Fahrzeugwerte. Der Schlüssel bleibt in Teslita aktiv und muss dort separat widerrufen werden.

## Entwicklung

Die Entwicklung dieser Integration erfolgte mit Unterstützung generativer KI.
