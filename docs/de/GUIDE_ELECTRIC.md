# Anleitung für Elektroheizkörper

Ein Relais pro Heizkörper, vom Kauf bis zum Echtbetrieb. Warmwasserheizung (Fußbodenheizung, Heizkessel): [GUIDE_WATER.md](GUIDE_WATER.md). Luft-Luft-Wärmepumpe: [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md).

## 1. Was du brauchst

Home Assistant 2026.12 oder neuer. Deine Geräte sind dort schon ihrem Raum zugeordnet.

![Für alle ein Zigbee-Stick und ein Thermometer pro Raum; für die Heizkörper ein Zigbee-Relais pro Heizkörper](../../custom_components/chauffage_predictif/schemas/de/prerequis_electrique.svg)

- Ein Zigbee-Stick, zum Beispiel SONOFF ZBDongle-E.
- Ein Thermometer pro Raum, in etwa 1,5 m Höhe, fern von direkter Sonne, Fenstern und Heizkörper. Nimm am besten Geräte mit AA- oder AAA-Batterien, denn dafür gibt es Akkus: SONOFF SNZB-02B oder SNZB-02DR2 (AAA).
- Ein Zigbee-Relais pro Heizkörper, passend zu seiner Leistung:

| Heizkörper | Relais |
|---|---|
| Bis 1500 W | SONOFF ZBMINIR2 (10 A, mit Neutralleiter) |
| Bis 2500 W | SONOFF MINI-ZB1GS (16 A) |
| Mit Stecker an einer Steckdose | Zwischenstecker SONOFF S60ZBTPF (16 A, Typ E/F) |

Ein Heizkörper heizt stundenlang ohne Pause: Plane Reserve ein. Ein Modell mit 2000 W zieht 8,7 A. Verwende weder Mehrfachsteckdosen noch Verlängerungskabel.

### Sicherheit

Tauwetter steuert deine Heizung. Es ersetzt nicht die Sicherheitseinrichtungen deiner Anlage: Sie müssen eingebaut bleiben und ohne Home Assistant funktionieren (Überhitzungsschutz des Heizkörpers). Ein Computer kann abstürzen, ein Relais kann kleben bleiben, eine Funkverbindung kann ausfallen.

Du installierst und nutzt diese Integration auf eigene Verantwortung, ohne Gewähr. Bist du bei deiner Anlage unsicher, frag einen Elektriker um Rat.

- Stelle das Thermostat jedes Heizkörpers auf eine feste Temperatur über deiner Komforttemperatur ein: zum Beispiel 23 °C. Das Relais regelt. Bleibt es kleben, schaltet das Thermostat des Heizkörpers bei 23 °C ab.
- Das Relais muss den Strom des Heizkörpers mit Reserve aushalten: Überschreite nicht 80 % des Stroms, der auf dem Relais angegeben ist. Strom = Leistung ÷ 230.
- Nach einem Stromausfall muss das Relais ausgeschaltet bleiben. Stelle es in Home Assistant so ein (Verhalten beim Einschalten der Stromversorgung: aus).
- Der 230-V-Anschluss muss den Normen deines Landes entsprechen (in Deutschland DIN VDE 0100). Lass ihn von einem Elektriker ausführen, wenn du nicht qualifiziert bist.

![Das Relais schaltet den Heizkörper ein oder aus; sein Thermostat, auf eine feste Temperatur eingestellt, bleibt die Sicherung](../../custom_components/chauffage_predictif/schemas/de/securite_electrique.svg)

## 2. Installieren

Füge unter **Einstellungen, Marketplace** das Repository über einen Link hinzu: `https://github.com/bf5v448m2b-lang/redoux-ha`. Der Marketplace fordert dich eventuell auf, ein GitHub-Konto zu verbinden. Installiere „Warm Spell (Redoux)“ und starte dann Home Assistant neu, falls es dich dazu auffordert.

## 3. Die Fragen des Assistenten beantworten

**Einstellungen, Geräte & Dienste, Integration hinzufügen**, „Warm Spell (Redoux)“: 15 Minuten. Du kannst auf jedem Bildschirm zurückgehen, ohne deine Eingaben zu verlieren.

![Die Thermometer liefern Werte an die Integration, die die Relais der Heizkörper steuert](../../custom_components/chauffage_predictif/schemas/de/principe_electrique.svg)

Einige Bildschirme erklären nur etwas: Lies sie und bestätige. Auf diesen hier triffst du eine Wahl:

1. „Willkommen“: Lass den Haken bei **Im Beobachtungsmodus starten (empfohlen)** gesetzt.
2. „Was du möchtest“: Elektroheizkörper. Für die Rollläden: [SHUTTERS.md](SHUTTERS.md).
3. „Sicherheit: vor dem Fortfahren lesen“: Lies den Text und kreuze dann das Kästchen an.
4. „Wetterdienst“: Wähle die Vorhersage.
5. „Starttemperaturen“: Komfort, Eco, Abwesend, Frostschutz.
6. „Gefundene Räume“: Entferne den Haken bei allen, die du später hinzufügen willst.
7. „Raum 1 von N“ und die folgenden: Name, Thermometer, **Relais der Heizkörper in diesem Raum**, Fenster.
8. „Deine Heizzonen“: Nimm **Eine Zone für alle Räume**, wenn überall dieselben Zeiten gelten.
9. „Kalender für Ausnahmen“: **Einen Kalender „Heizung“ für deine Ausnahmen erstellen (empfohlen)**.
10. „Optionen“: Behalte die Vorschläge. Ändern kannst du alles später auf der Seite **Funktionen**.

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

1. Relais aus: Der Heizkörper bleibt kalt.
2. Relais ein: Der Heizkörper wird in wenigen Minuten warm.
3. Schalte den Strom des Relais aus und wieder ein: Danach muss das Relais ausgeschaltet sein.
4. Berühre nach einer Stunde Heizen das Relais oder seine Steckdose: Sie dürfen höchstens lauwarm sein. Sind sie heiß, schalte alles ab und nimm ein stärkeres Relais.

Die Heizkörper testest du danach unter Konfigurieren, Test der Heizkörper. Kreuze **Ich bin bei den Heizkörpern und kann sie anfassen** an, wähle die Heizkörper und bestätige. Jeder muss in weniger als 3 Minuten heizen und dann ausgehen.

![Der Heizkörper wird eingeschaltet: Das Relais muss in weniger als 3 Minuten antworten und kehrt dann in seinen ursprünglichen Zustand zurück](../../custom_components/chauffage_predictif/schemas/de/essai_radiateurs.svg)

## 7. Den Echtbetrieb einschalten

Stoppe zuerst deine bisherige Heizungssteuerung.

1. **Konfigurieren**, **Inbetriebnahme**: Der Test und die 3 Tage werden automatisch geprüft. Kreuze das Kästchen zu den Relais nur an, wenn sie eingebaut und getestet sind.
2. Seite **Einstellungen**: Schalte **Echtbetrieb** ein.

![Drei Bedingungen vor dem Echtbetrieb](../../custom_components/chauffage_predictif/schemas/de/mise_en_service_electrique.svg)

Geschafft, sobald „Wo stehst du?“ den „Schritt 3 von 3: steuern“ meldet. Um zurückzugehen, schalte **Echtbetrieb** aus. Tauwetter schaltet dann deine Heizkörper aus und sendet nichts mehr: Nimm deine bisherige Heizung wieder in Betrieb, sonst wird das Haus nicht mehr geheizt.

## 8. Wenn etwas nicht klappt

| Anzeichen | Wahrscheinliche Ursache | Was tun |
|---|---|---|
| „Keine Temperaturmessung“ | Batterie des Thermometers schwach | Wechsle die Batterie. |
| Zone auf Frostschutz | Woche nicht gespeichert | **Programm**, **Speichern**. |
| „Ein Heizkörper hat den Test nicht bestanden“ | Relais nicht erreichbar | Wiederhole den Test oder bestätige unter **Inbetriebnahme**. |
| „Die Heizkörper wurden aus Sicherheitsgründen ausgeschaltet“ | Die Integration ist deaktiviert | Aktiviere sie wieder unter **Einstellungen, Geräte & Dienste**. |

Fliegt oft die Sicherung heraus? Lies den Abschnitt zum Lastabwurf in [PRESENCE.md](PRESENCE.md).

Weiter: [DAILY_USE.md](DAILY_USE.md).
