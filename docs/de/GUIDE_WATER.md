# Anleitung für die Warmwasserheizung

Für Fußbodenheizung oder Heizkörper mit Warmwasser, vom Kauf bis zum Echtbetrieb. Elektroheizkörper: [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

## 1. Was du brauchst

Du brauchst Home Assistant 2026.12 oder neuer. Deine Geräte sind dort schon eingebunden und ihrem Raum zugeordnet.

![Das Prinzip: Thermometer und Thermostate liefern Werte an die Integration, die Thermostate und Relais steuert](../../custom_components/chauffage_predictif/schemas/de/principe.svg)

- Einen Zigbee-Stick, zum Beispiel SONOFF ZBDongle-E.
- Ein Thermometer pro Raum, in etwa 1,5 m Höhe, fern von direkter Sonne, Fenstern und Heizung. Nimm am besten Geräte mit AA- oder AAA-Batterien, denn dafür gibt es Akkus: SONOFF SNZB-02B oder SNZB-02DR2 (AAA).
- Ein Zigbee-Heizkörperthermostat pro Heizkörper oder pro Heizkreis der Fußbodenheizung, zum Beispiel SONOFF TRVZB (3 AA-Batterien).
- Ein Relais, angeschlossen anstelle des Raumthermostats. Welches du brauchst, steht in der Anleitung des Heizkessels:

| Thermostateingang des Heizkessels | Relais |
|---|---|
| Potentialfreier Kontakt, ohne Spannung (am häufigsten) | SONOFF MINI-ZBD |
| 230 V | SONOFF ZBMINIR2 (mit Neutralleiter) |

Frag im Zweifel einen Heizungsbauer: Ein 230-V-Relais an einem Eingang für Kleinspannung zerstört die Platine des Heizkessels.

Einzelheiten, Gasverbrauch und typische Fehler: [WATER_HARDWARE.md](WATER_HARDWARE.md).

### Sicherheit

Tauwetter steuert deine Heizung. Es ersetzt nicht die Sicherheitseinrichtungen deiner Anlage: Sie müssen eingebaut bleiben und ohne Home Assistant funktionieren (Überhitzungsschutz des Heizkessels, Sicherheitsthermostat der Fußbodenheizung, Sicherheitsventil). Ein Computer kann abstürzen, ein Relais kann kleben bleiben, eine Funkverbindung kann ausfallen.

Du installierst und nutzt diese Integration auf eigene Verantwortung, ohne Gewähr. Bist du bei deinem Heizkessel unsicher, frag einen Heizungsbauer um Rat.

- Schließe das Relais anstelle des Raumthermostats an den vom Hersteller vorgesehenen Eingang an (potentialfreier Kontakt). Nie an die Stromversorgung des Heizkessels.
- Wähle ein Relais, das nach einem Stromausfall ausgeschaltet bleibt (Kontakt offen).
- Fußbodenheizung: Vorlauftemperatur auf etwa 35 °C begrenzt, am Heizkessel oder durch ein Mischventil. Schalte das Sicherheitsthermostat der Fußbodenheizung wieder in Reihe mit dem Relais.
- Lass den Heizkessel seine Wassertemperatur und seine Sicherheitseinrichtungen selbst regeln. Stelle ihn nicht von Hand auf Dauerbetrieb, solange Tauwetter steuert.
- Eine Umwälzpumpe, die gegen lauter geschlossene Ventile pumpt, verschleißt und kann heiß werden. Es braucht ein Überströmventil (Bypass) oder einen Heizkörper ohne Thermostat, außer der Heizkessel stoppt seine Pumpe selbst.

![Der Heizkessel behält seine eingebaute Sicherheitseinrichtung; das Thermostat der Fußbodenheizung liegt in Reihe mit dem Relais](../../custom_components/chauffage_predictif/schemas/de/securite.svg)

## 2. Installieren

Füge unter **Einstellungen, Marketplace** das Repository über einen Link hinzu: `https://github.com/bf5v448m2b-lang/redoux-ha`. Der Marketplace fordert dich eventuell auf, ein GitHub-Konto zu verbinden. Installiere „Warm Spell (Redoux)“ und starte dann Home Assistant neu, falls es dich dazu auffordert.

## 3. Die Fragen des Assistenten beantworten

**Einstellungen, Geräte & Dienste, Integration hinzufügen**, „Warm Spell (Redoux)“: 15 Minuten. Du kannst auf jedem Bildschirm zurückgehen, ohne deine Eingaben zu verlieren.

Einige Bildschirme erklären nur etwas: Lies sie und bestätige. Auf diesen hier triffst du eine Wahl:

1. „Willkommen“: Lass den Haken bei **Im Beobachtungsmodus starten (empfohlen)** gesetzt.
2. „Was du möchtest“: Fußbodenheizung oder Heizkörper mit Warmwasser. Für die Rollläden: [SHUTTERS.md](SHUTTERS.md).
3. „Sicherheit: vor dem Fortfahren lesen“: Lies den Text und kreuze dann das Kästchen an.
4. „Heizkessel“: Wähle sein Relais oder **Der Heizkessel arbeitet selbstständig**. Hat das Relais einen internen Timer, kreuze **Sicherheitsabschaltung aktivieren** an.
5. „Heizkörperthermostate“: Behalte die gefundenen Werte.
6. „Wetterdienst“: Wähle die Vorhersage.
7. „Starttemperaturen“: Komfort, Eco, Abwesend, Frostschutz.
8. „Gefundene Räume“: Entferne den Haken bei allen, die du später hinzufügen willst.
9. „Raum 1 von N“ und die folgenden: Name, Thermometer, Thermostate, Fenster.
10. „Deine Heizzonen“: Nimm **Eine Zone für alle Räume**, wenn überall dieselben Zeiten gelten.
11. „Kalender für Ausnahmen“: **Einen Kalender „Heizung“ für deine Ausnahmen erstellen (empfohlen)**.
12. „Optionen“: Behalte die Vorschläge. Ändern kannst du alles später auf der Seite **Funktionen**.

![Das eingeschaltete Relais schließt seinen Kontakt und der Heizkessel startet](../../custom_components/chauffage_predictif/schemas/de/chaudiere.svg)

Geschafft, sobald **Tauwetter** in der Seitenleiste erscheint.

## 4. Die Woche einstellen

1. Öffne **Tauwetter** in der Seitenleiste, Seite **Programm**. Eine Woche ist schon vorgeschlagen.
2. Tippe oder wische über die halben Stunden, in denen du es warm haben willst. Orange: Komfort. Der Rest: Eco.
3. Tippe auf **Speichern**. Sonst bleibt das Haus auf Frostschutz. Beim ersten Mal brauchst du ein Administratorkonto von Home Assistant.

Geschafft, sobald dich „Wo stehst du?“ auf der Seite **Übersicht** nicht mehr auffordert, die Woche zu speichern.

## 5. 3 Tage simulieren

Die Integration berechnet alles, schaltet aber nichts ein oder aus. Deine bisherige Heizung läuft weiter.

Öffne auf der Seite der Integration **Konfigurieren**, dann **Betriebsmodus**, und kreuze **Zur Simulation wechseln** an.

![Schritt 2 von 3: simulieren, nichts wird gesteuert](../../custom_components/chauffage_predictif/schemas/de/trois_temps_simulation.svg)

„Wo stehst du?“ zeigt die verbleibende Zeit. Unter **Räume** erklärt „Warum?“ jede Entscheidung. Wirkt eine unsinnig, prüfe zuerst das Thermometer.

## 6. Die Tests machen

Vor Ort, in einem beheizten Haus.

1. Relais aus (Kontakt offen), ein Thermostat offen: Der Heizkessel heizt nicht.
2. Relais ein (Kontakt geschlossen), ein Thermostat offen: Der Heizkessel startet in wenigen Minuten und die Leitung zum Raum wird heiß.
3. Direkt nach dem Heizen, Relais aus und alle Thermostate geschlossen: Läuft die Umwälzpumpe noch länger als ein paar Minuten, prüfe, ob das Wasser durchkommt (Bypass oder Heizkörper ohne Thermostat).
4. Schalte den Strom des Relais aus und wieder ein: Danach muss das Relais ausgeschaltet sein.
5. Fußbodenheizung: Während des Heizens überschreitet die Vorlauftemperatur die eingestellte Grenze nicht.
6. Hat dein Relais einen internen Timer, aktiviere die Sicherheitsabschaltung des Relais (Konfigurieren, Heizkessel) und stoppe dann Home Assistant, während geheizt wird: Das Relais muss sich innerhalb der eingestellten Zeit von selbst ausschalten.

Die Thermostate testest du danach unter Konfigurieren, Test der Thermostate. Kreuze **Ich bin bei den Heizkörpern und kann sie anfassen** an, wähle die Thermostate und bestätige. Jedes muss in weniger als 3 Minuten heizen und sich dann wieder schließen.

![Das Thermostat wird geöffnet, muss in weniger als 3 Minuten heizen und kehrt dann in seinen ursprünglichen Zustand zurück](../../custom_components/chauffage_predictif/schemas/de/essai_tetes.svg)

Achte dann 30 Minuten lang darauf, dass sich kein Thermostat von selbst schließt, wenn der Heizkörper heiß ist. Mach diesen Test nicht in einem kalten Haus: Mit einer Temperaturkorrektur von −6 °C meint ein Thermostat bei 11 °C, es seien 5 °C, und schließt sich nicht mehr.

## 7. Den Echtbetrieb einschalten

Stoppe zuerst deine bisherige Heizungssteuerung.

1. **Konfigurieren**, **Inbetriebnahme**: Der Test und die 3 Tage werden automatisch geprüft. Kreuze den Rest nur an, wenn es stimmt.
2. Seite **Einstellungen**: Schalte **Echtbetrieb** ein.

![Vier Bedingungen vor dem Echtbetrieb](../../custom_components/chauffage_predictif/schemas/de/mise_en_service.svg)

Geschafft, sobald „Wo stehst du?“ den „Schritt 3 von 3: steuern“ meldet. Um zurückzugehen, schalte **Echtbetrieb** aus. Tauwetter schaltet dann den Heizkessel aus und sendet nichts mehr: Nimm deine bisherige Heizung wieder in Betrieb.

## 8. Wenn etwas nicht klappt

| Anzeichen | Wahrscheinliche Ursache | Was tun |
|---|---|---|
| „Keine Temperaturmessung“ | Batterie des Thermometers schwach | Wechsle die Batterie. |
| Zone auf Frostschutz | Woche nicht gespeichert | **Programm**, **Speichern**. |
| „Ein Thermostat hat den Test nicht bestanden“ | Thermostat außer Reichweite | Wiederhole den Test aus der Nähe oder bestätige unter **Inbetriebnahme**. |
| Umwälzpumpe läuft nach dem Heizen weiter | Das Wasser kommt nicht mehr durch | Ergänze einen Bypass oder einen Heizkörper ohne Thermostat. |
| „Die Heizung ist aus Sicherheitsgründen gesperrt“ | Heizen, ohne dass die Temperatur steigt | Prüfe Heizkessel, Ventile und Thermometer, dann **Entsperren**. |
| Kaltes Haus: Die Thermostate schließen sich nicht mehr | Zu starke negative Korrektur | Erhöhe die Abwesend-Temperatur oder verringere die Korrektur. |

Weiter: [DAILY_USE.md](DAILY_USE.md).
