# Tauwetter im Alltag

## Die Seiten von Tauwetter

Öffne **Tauwetter** in der Seitenleiste. Symbol und Seiten richten sich nach der Jahreszeit: Heizung oder Hitzeschutz.

![Die Seiten von Tauwetter in der Heizsaison und in der Hitzeschutzsaison, mit dem, was du dort tun kannst](../images/de/panneau.svg)

Die Jahreszeit wechselt von selbst. Tauwetter schaltet nach 5 Tagen ohne Heizen auf Hitzeschutz um, wenn Hitze droht. Sobald ein Raum geheizt wird, kehrt es zur Heizung zurück. Du kannst sie auch unter **Einstellungen** wählen. Heizung und Rollläden arbeiten in jedem Fall gleich.

Mit einer Wärmepumpe ist die Seite **Wärmepumpe** immer da.

## Die Fenster im richtigen Moment öffnen

In der Hitzeschutzsaison zeigt die **Übersicht**, wann Öffnen das Haus das nächste Mal abkühlt. Hast du ein Handy ausgewählt, sendet Tauwetter:

- die Abendvorhersage, am Anfang um 21:00. Sollst du die Fenster früher öffnen, kommt sie 30 Minuten vor dem Öffnen;
- eine Benachrichtigung im richtigen Moment, erst zum Öffnen, dann zum Schließen.

Bis zu 7 Tage vor großer Hitze empfiehlt es das Lüften, wenn das Haus diese Kühle speichert. Du kannst das unter **Einstellungen** deaktivieren.

## Die gewohnte Woche

Seite **Programm**: Wähle die Zone mit den Knöpfen oben. Tippe oder wische über die halben Stunden, in denen du es warm haben willst, und tippe dann auf **Speichern**. Ein oranges Feld steht für Komfort, der Rest für Eco. **Abbrechen** verwirft deine Änderungen. Beim ersten Mal brauchst du ein Administratorkonto von Home Assistant.

Am Anfang ist eine typische Woche vorgeschlagen. Dienstag bis Freitag folgen dem Montag, der Sonntag folgt dem Samstag. Ein geänderter Tag zeigt „geändert“ und einen Link „Montag übernehmen“ (oder „Samstag übernehmen“). Damit bekommt er wieder das Programm vom Montag (oder vom Samstag).

Eine Zone ohne gespeicherte Woche bleibt auf Frostschutz, und du erhältst eine Warnung.

## Die Ausnahmen

Unter dem Wochenplan steht im Kalender, was vom Üblichen abweicht. Die Integration liest ihn und schreibt nie hinein.

![Oben der Wochenplan, in der Mitte der Kalender für Ausnahmen, unten das Ergebnis](../../custom_components/chauffage_predictif/schemas/de/semaine.svg)

Erstelle ein Ereignis, dessen Titel ein Modus ist: Komfort, Eco, Abwesend oder Frostschutz.

- **Urlaub**: ein Ereignis Abwesend über die ganze Dauer.
- **Feiertag**: ein Ereignis Komfort zu den gewünschten Uhrzeiten. Gib an, wann es warm sein soll, und nicht, wann die Heizung starten soll.
- Mehrere Zonen: Der Titel beginnt mit dem Kalenderkürzel der Zone, zum Beispiel „Tag - Abwesend“.

Abwesend und Frostschutz haben Vorrang vor dem Wochenplan. Treffen beide zusammen, gilt die niedrigere Solltemperatur. Ein unbekannter Titel wird ignoriert und einmal gemeldet.

Bei einem Online-Kalender (iCloud, Google, CalDAV) erstellst oder änderst du das Ereignis in der Kalender-App deines Handys.

## Die Temperaturen einstellen

Seite **Programm**, ganz unten: Komfort, Eco, Abwesend, Frostschutz. Auf der Seite **Einstellungen** findest du **Gesamtheizung** (schaltet alles aus), **Echtbetrieb** und **Lernen**, dann die Feineinstellungen: **Mindestdauer eines Zyklus**, **Fenster offen: Temperaturabfall**, **Fenster offen: Dauer** und **Warten auf die Sonne**.

Mit einer Wärmepumpe stellst du die Temperaturen zum Kühlen auf der Seite **Wärmepumpe** ein.

## Die optionalen Funktionen

Seite **Einstellungen**, Knopf **Funktionen**: eine Karte pro Funktion. Sie zeigt, wozu die Funktion dient und was du dafür brauchst. Tippe auf **Aktivieren**, **Auswahl speichern** oder **Deaktivieren**. Die Integration lädt in wenigen Sekunden neu, ohne dass Home Assistant neu startet. Deaktivierst du eine Funktion, bleibt erhalten, was sie gelernt hat. Nur ein Administrator kann diese Funktionen ändern.

- **Kühlen** (Wärmepumpe): siehe [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md).
- **Rollläden**: siehe [SHUTTERS.md](SHUTTERS.md).
- **Anwesenheit** und **Lastabwurf** für Elektroheizkörper: siehe [PRESENCE.md](PRESENCE.md), dort steht auch der vorübergehende Komfort.
- **Feuchtigkeit**: erkennt in Räumen mit Feuchtigkeitssensor, wenn jemand duscht oder nachts dort schläft.
- **Batterie- und Signalüberwachung**: warnt vor einem Ausfall. Tippe nach einem Batteriewechsel auf der Seite **Batterien** auf den Knopf des Geräts.
- **Heiztests während der Abwesenheit**: kurze Heiztests, wenn niemand zu Hause ist, innerhalb eines Stundenbudgets.
- **Außenthermometer** und **Benachrichtigungen**.

> **Warmwasserheizung**
>
> **Gasverbrauch**: Verbrauch und Kosten pro Tag, Woche und Monat, ohne Grundgebühr. Die Messwerte von GRDF kommen 2 bis 3 Tage später an.

## Warnungen und was zu tun ist

Auf der Karte **Benachrichtigungen** der Seite **Einstellungen** legst du fest, was auf deinem Handy ankommt. Jede Benachrichtigung ist deaktiviert, normal oder dringend. Eine dringende erscheint auch im Fokus-Modus (iPhone). Jede dieser beiden Arten steht auf „An“ (zu jeder Zeit) oder auf „Eingeschränkt“ (zu den angezeigten Uhrzeiten deaktiviert). Dringende Benachrichtigungen können dann als normale ankommen. Eine Störung, die in dieser Zeit auftritt, wird danach gemeldet.

Die Warnungen erscheinen unter **Einstellungen, Reparaturen**.

| Warnung | Was tun |
|---|---|
| Kein Kalender gewählt oder der Kalender existiert nicht mehr | Wähle in der Warnung einen aus. |
| Dein Kalender antwortet nicht mehr | Nichts: Die Warnung verschwindet, sobald er antwortet. Die Heizung folgt nur dem Wochenplan. |
| Ein Raum ist in keiner Zone | Ordne ihn einer Zone zu. |
| Eine Einstellung liegt unter der Empfehlung | Erhöhe sie auf der Seite **Einstellungen** oder ignoriere die Warnung: Sie blockiert nichts. |
| Das Lernen ist schon zu lange pausiert | Tippe auf **Fortsetzen**, sobald die Warnung es anbietet. |
| Viele Funkbefehle | Prüfe Batterien und Signal auf der Seite **Batterien**. |
| Die Berechnung läuft nicht mehr | Lade die Integration auf ihrer Seite neu. |
| Neustart nötig | Starte Home Assistant neu. |

> **Warmwasserheizung**
>
> | Warnung | Was tun |
> |---|---|
> | Die Heizung ist aus Sicherheitsgründen gesperrt | Prüfe Heizkessel, Ventile und Thermometer, dann **Entsperren**. |
> | Die Heizung macht vorsichtshalber Pause | Warte: Sie läuft von selbst weiter. Nach drei Fehlversuchen in Folge wird sie gesperrt. |
> | Ein Thermostat hat den Test nicht bestanden | Wiederhole den Test oder bestätige unter **Inbetriebnahme**. |
> | Das Relais lehnt die Sicherheitsabschaltung ab | **Deaktivieren** oder das Relais aktualisieren. |
> | Eine Automatisierung verwendet auch den Heizkessel oder die Thermostate | Deaktiviere sie: Sie arbeitet gegen die Integration. |

> **Elektroheizkörper**
>
> | Warnung | Was tun |
> |---|---|
> | Ein Heizkörper hat den Test nicht bestanden | Wiederhole den Test oder bestätige unter **Inbetriebnahme**. |
> | Die Integration läuft nicht mehr | Aktiviere sie wieder unter **Einstellungen, Geräte & Dienste**. |
> | Tauwetter schaltet deine Heizkörper aus und steuert sie nicht mehr | **Echtbetrieb** wurde gerade ausgeschaltet: Nimm eine andere Heizung in Betrieb. |
> | Eine Automatisierung verwendet auch das Relais eines Heizkörpers | Deaktiviere sie: Sie arbeitet gegen die Integration. |

> **Wärmepumpe**
>
> | Warnung | Was tun |
> |---|---|
> | Ein Innengerät hat den Test nicht bestanden | Wiederhole den Test oder bestätige unter **Inbetriebnahme**. |
> | Ein Innengerät befolgt die Befehle nicht oder ist nicht erreichbar | Probiere die Fernbedienung aus, prüfe dann WLAN und Verbindung. |
> | Ein Zeitprogramm oder der Urlaubsmodus des Herstellers ist eingeschaltet | Schalte es in der App des Herstellers aus. |
> | Eine Automatisierung verwendet auch ein Innengerät | Deaktiviere sie: Sie arbeitet gegen die Integration. |
> | Zwei Innengeräte sind auf gegensätzliche Modi eingestellt | Stelle beide auf denselben Modus oder schalte eines aus. |
> | Die Klimaanlage läuft, aber der Raum wird nicht kühler | Schließe Fenster und Türen, schalte „Econo“ und „Intelligentes Auge“ aus. |
> | Wegen eines von Hand eingestellten Innengeräts bleibt ein Raum kalt | **Steuerung an Tauwetter zurückgeben**, Seite **Wärmepumpe**. |
> | Tageslimit für Befehle erreicht | Nichts: Um Mitternacht geht alles weiter. |
> | Tauwetter steuert deine Innengeräte nicht mehr | Aktiviere die Integration wieder: Die Innengeräte behalten ihre letzte Einstellung. |

## Häufige Fragen

### Hält der Raum seine Temperatur?

Seite **Räume**, **Letzte 24 Stunden**: die übliche Abweichung und die größte Überschreitung in der Komfortzeit. Die erste Stunde jeder Komfortzeit zählt nicht.

### Warum wird ein Raum nicht geheizt?

Seite **Räume**: Die Zeile „Warum?“ nennt den Grund.

### Eine Störung oder ein Test von Hand verfälscht das Lernen

Schalte **Messungen gestört** ein (Seite **Einstellungen**). Schalte es erst wieder aus, wenn nichts heizt und in den nächsten 2 Stunden kein Heizen geplant ist.

### Wie messe ich die Ausrichtung eines Fensters?

Stell dich vor die Scheibe und lies den Winkel am Kompass deines Handys ab.

![Eine Windrose, um die Ausrichtung der Scheibe zu wählen](../../custom_components/chauffage_predictif/schemas/de/orientation.svg)

### Wie füge ich einen Raum oder ein Fenster hinzu?

Auf der Seite der Integration: Füge den Raum hinzu oder tippe beim vorhandenen auf **Neu konfigurieren**.

### Wie kehre ich zur Simulation zurück?

Schalte **Echtbetrieb** aus. Tauwetter stoppt die Heizung und sendet danach keine Befehle mehr: Nimm deine bisherige Heizung wieder in Betrieb, sonst wird das Haus nicht mehr geheizt. Bei einer Wärmepumpe behalten die Innengeräte ihre letzte Einstellung.

### Wie lange dauert das Lernen?

Die Integration startet mit Durchschnittswerten und wird im Lauf der Wochen Raum für Raum genauer. Das genaue Modell wird erst nach 7 Lerntagen verwendet.

### Kann ich die Daten einer früheren Heizungssteuerung behalten?

Ja: **Konfigurieren**, **Gelernte Daten**. Nichts wird gelöscht, die alten Daten kommen ins Archiv.

### Brauche ich ein Claude-Konto?

Nein. Es gibt eine optionale Hilfe: [VOLET_CLAUDE.md](../VOLET_CLAUDE.md).

So kommen die Entscheidungen zustande: [HOW_IT_WORKS.md](HOW_IT_WORKS.md).
