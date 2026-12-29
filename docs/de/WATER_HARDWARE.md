# Geräte für die Warmwasserheizung

Keine Marke ist vorgeschrieben: Es kommt auf die Funktionen an. Für Elektroheizkörper siehe [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

## Was du brauchst

Home Assistant 2026.12 oder neuer, mit einem Zigbee-Gateway: **ZHA** oder **Zigbee2MQTT**. Die Geräte müssen schon hinzugefügt und ihrem Raum zugeordnet sein.

### Für alle

- **Home Assistant** mit einem Zigbee-Stick (zum Beispiel SONOFF ZBDongle-E).
- **Ein Thermometer pro Raum**, in etwa 1,5 m Höhe, fern von direkter Sonne, Fenstern und Heizung.
- **Batterien**: Wähle möglichst Geräte mit AA- oder AAA-Batterien.
- Beispiele mit AAA-Batterien: SONOFF SNZB-02B, SONOFF SNZB-02DR2.
- Du kannst dort NiMH-Akkus einsetzen. Knopfzellen (CR2032, CR2450, CR2477) lassen sich nicht aufladen. Mit Akkus melden manche Geräte zu früh eine schwache Batterie: Die Option Batterieüberwachung berücksichtigt das.

### Warmwasserheizung

- **Ein Zigbee-Heizkörperthermostat pro Heizkörper oder pro Heizkreis der Fußbodenheizung.**
- **Ein Relais für den Heizkessel**, angeschlossen anstelle des Raumthermostats.
- Fußbodenheizung: eine Begrenzung der Vorlauftemperatur (etwa 35 °C) und ein Sicherheitsthermostat für die Fußbodenheizung.
- Beispiel für ein Heizkörperthermostat: SONOFF TRVZB (3 AA-Batterien).
- Erwartet der Thermostateingang deines Heizkessels einen potentialfreien Kontakt (ohne Spannung, am häufigsten): SONOFF MINI-ZBD (potentialfreier Kontakt, 12 bis 48 V, 1 A).
- Arbeitet der Eingang mit 230 V: SONOFF ZBMINIR2 (10 A, mit Neutralleiter).
- Das steht in der Anleitung des Heizkessels. Frag im Zweifel einen Heizungsbauer: Ein 230-V-Relais an einem Eingang für Kleinspannung zerstört die Platine des Heizkessels.

### Gasverbrauch

- **Der fernauslesbare Gaszähler Gazpar** von GRDF.
- **Die Integration „GrDF Gazpar“**. Du installierst sie über den Marketplace von Home Assistant, mit deinem GRDF-Konto.
- Die Messwerte kommen 2 bis 3 Tage nach dem Verbrauch an: Die letzten Tage erscheinen später.
- Gib den Preis pro kWh unter Konfigurieren, Optionen und Benachrichtigungen an. Die Beträge verstehen sich ohne Grundgebühr.
- Ohne diese Daten funktioniert die Heizung genauso.

## Weitere Geräte und Dienste

- **Thermometer**: mindestens ein Messwert pro Viertelstunde, auf 0,1 °C genau oder besser. Ein Anwesenheitssensor eignet sich schlecht: Er misst zu selten und seine Batterie ist schnell leer.
- **Wetterdienst**: eine Integration mit stündlicher Vorhersage, zum Beispiel Météo-France. Ohne Außenthermometer kommt die Außentemperatur von dort.
- **Außenthermometer** (optional): die nützlichste Ergänzung. Platziere es im Schatten, nicht an Metall, nicht in einem geschlossenen Beutel und nicht hinter einem Rollladen. Ein geschlossener Rollladen stört den Funk: Wird das Signal nachts schwächer, liegt das am Rollladen, nicht an der Kälte. Ein schlecht platziertes Thermometer ist schlechter als gar keines.
- **Akkus**: Die Batterieüberwachung lernt ihre tatsächliche Laufzeit. Sie erkennt einen Akku an seiner Spannung.
- **Relais mit internem Timer** (optional, ZHA): Das Relais schaltet sich von selbst aus, wenn Home Assistant ausfällt. Dafür braucht es eine aktuelle Firmware. Ein zu altes Relais lehnt den Timer ab: Eine Warnung meldet das und bietet an, ihn zu deaktivieren. Zigbee2MQTT kann diesen Timer nicht steuern.

## Typische Fehler

- **Thermostate, die sich von selbst schließen.** Ein Thermostat nahe an einem heißen Heizkörper meint manchmal, die Temperatur sei schon erreicht. Eine Temperaturkorrektur im Thermostat (zum Beispiel −6 °C) behebt diesen Fehler. Der Test der Thermostate prüft, ob sie sich in weniger als 3 Minuten öffnen. Beobachte sie danach 30 Minuten: Das Thermostat darf sich nicht von selbst schließen, wenn der Heizkörper heiß ist.
- **Negative Korrektur und kaltes Haus.** Bei −6 °C meint ein Thermostat, das 11 °C misst, es seien 5 °C: Die Solltemperatur von 5 °C zum Schließen schließt es nicht mehr. Steht das Haus während einer Abwesenheit bei etwa 11 bis 12 °C, lassen sich die Räume nicht mehr einzeln regeln. Wähle eine höhere Abwesend-Temperatur oder eine kleinere Korrektur und mach den Test in einem beheizten Haus.
- **Thermostate nur ganz auf oder ganz zu.** Der Assistent schlägt 30 °C zum Öffnen und 5 °C zum Schließen vor. Die Temperatur, die ein Thermostat misst, wird ignoriert: Das Heizungsrohr verfälscht sie.
- **Fußbodenheizung: Vorlauf begrenzt.** Begrenze die Vorlauftemperatur auf etwa 35 °C, am Heizkessel oder durch ein Mischventil. Sonst kann der Estrich Schaden nehmen. Schalte den Echtbetrieb nicht vorher ein. Behalte ein Sicherheitsthermostat für die Fußbodenheizung in Reihe mit dem Relais: Das Relais ersetzt es nicht. Ein neuer Estrich muss zuerst nur mit dem Heizkessel trocknen, ohne Steuerung und nach den Vorgaben des Herstellers.
- **Heizkörper.** Hier ist beim Vorlauf nichts Besonderes einzustellen.
- **Relais des Heizkessels.** Es ersetzt das Raumthermostat. Die eingebauten Sicherheitseinrichtungen des Heizkessels bleiben erhalten und müssen ohne Home Assistant funktionieren. Prüfe nach einem Stromausfall, dass das Relais ausgeschaltet geblieben ist.
- **Umwälzpumpe.** Gegen lauter geschlossene Ventile verschleißt sie. Sieh einen Bypass oder einen Heizkörper ohne Thermostat vor.
- **Zigbee-Netz.** Füge mindestens ein Gerät mit Netzstrom hinzu, das Zigbee weiterleitet, zum Beispiel einen Zwischenstecker. Ist das Relais des Heizkessels das einzige, verstummen bei seinem Ausfall alle Sensoren, die über es laufen. Die Signalsensoren von ZHA sind standardmäßig deaktiviert. Aktivierst du sie, lädt ZHA neu (etwa 1 Minute). Sie helfen dir, die Geräte gut zu platzieren.
- **Batterien.** Mit einer schwachen Batterie misst ein Thermometer unregelmäßig. Die Batterieüberwachung ist für Thermostate und Thermometer empfohlen.

## Thermostate, die selbst regeln, Heizkessel, der selbst startet

Zwei Möglichkeiten im Assistenten, beide optional.

- **Thermostate mit Solltemperatur.** Das Thermostat regelt sein Ventil selbst. Es muss melden, ob es heizt. Ein externer Fühler ist optional: Unterstützt ihn das Thermostat, sendet ihm die Integration die Raumtemperatur. Sonst lernt die Integration die Abweichung zwischen Thermostat und Raum und gleicht sie aus. Bei Fußbodenheizung ist das nicht zu empfehlen: Der Estrich ist zu träge für ein Thermostat, das selbst regelt.
- **Heizkessel, der selbst startet.** Die Integration steuert nur die Thermostate. Ohne Betriebssensor weiß sie nicht, ob der Heizkessel geheizt hat: Das Lernen kann falsch liegen und die Betriebsstunden für das Gas sind geschätzt. Ein Sensor, den es in Home Assistant schon gibt, löst das Problem. Der Heizkessel pumpt möglicherweise gegen geschlossene Thermostate: Sieh einen Bypass vor.
