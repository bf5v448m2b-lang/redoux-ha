# So kommen die Entscheidungen zustande

Diese Seite ist für Neugierige. Hier gibt es nichts einzustellen.

Die Integration entscheidet, wann sie einschaltet, damit die gewünschte Temperatur zur gewünschten Zeit erreicht ist, mit so wenig Energie wie möglich. Alles, was vom Haus abhängt, stammt aus den Angaben im Assistenten. Eine fehlerhafte Eingabe wird mit einer klaren Meldung abgelehnt oder in den Warnungen von Home Assistant gemeldet.

> **Warmwasserheizung**
>
> Die Integration steuert ein Relais für den Heizkessel und Heizkörperthermostate, die sie wie Ventile benutzt. Gas, Heizkessel und Thermostate betreffen nur diese Heizungsart.

> **Elektroheizkörper**
>
> Die Integration steuert ein Relais pro Heizkörper. Es gibt weder Heizkessel noch Heizkörperthermostate. Sie legt pro Relais ein Thermostat an: Eine hohe Solltemperatur schaltet es ein, eine niedrige schaltet es aus. Bei einer Solltemperatur dazwischen folgt das Relais dem Thermometer des Raums; ohne Messung bleibt es aus. Diese Thermostate gehorchen nur, wenn **Echtbetrieb** und **Gesamtheizung** eingeschaltet sind, und während des Tests der Heizkörper. Sonst lehnen sie Befehle ab und zeigen den Zustand des Relais.

> **Luft-Luft-Wärmepumpe**
>
> Die Berechnung entscheidet, wann und auf welche Temperatur jeder Raum geheizt wird, und macht daraus Befehle an die Innengeräte. Ihre Leistung regeln diese selbst. Die Innengeräte an einem Außengerät heizen alle oder kühlen alle. Die Fernbedienung behält Vorrang ([GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md)). Nur in der Simulation getestet.

## Die vier Aufgaben

| Aufgabe | Was sie leistet |
|---|---|
| Kalender | Liest den Wochenplan und die Ausnahmen, veröffentlicht den Zeitplan der nächsten 48 Stunden pro Zone |
| Datensammlung | Sammelt alle 5 Minuten Vorhersage, Sonne und Feuchtigkeit |
| Lernen | Passt das Wärmemodell jedes Raums an |
| Regler | Entscheidet bei jedem Durchgang: starten, stoppen, vorheizen |

Eine Schutzüberwachung warnt, ohne zu steuern. Die Berechnungen laufen einzeln und in fester Reihenfolge, ohne Home Assistant je zu blockieren.

## Die Heizungsart

Der Assistent fragt nach der Heizungsart. Die Wahl bestimmt die Startwerte, nicht die Logik. Schon ab den ersten Heizphasen ersetzt das Modell sie durch Messwerte.

- **Fußbodenheizung**: sehr träge. Die Temperatur steigt um 0,3 bis 0,5 °C pro Stunde und der Estrich heizt nach dem Abschalten noch nach. Das Vorheizen dauert Stunden.
- **Heizkörper**: reagieren schnell, nach wenigen Minuten bis zu einer Stunde, und die Temperatur steigt um 1 bis 2 °C pro Stunde. Elektroheizkörper werden wie Heizkörper behandelt.

![Eine Fußbodenheizung reagiert in mehreren Stunden, ein Heizkörper in weniger als einer Stunde](../../custom_components/chauffage_predictif/schemas/de/emetteurs.svg)

## Solltemperaturen und Kalender

Die gewohnte Woche stellst du im Wochenplan auf der Seite **Programm** ein. Die Integration schreibt sie in ihren eigenen lokalen Kalender, den sie beim ersten Speichern anlegt. Der Kalender für deine Ausnahmen wird nur gelesen, nie beschrieben.

Jede Zone folgt dem Wochenplan und den Ausnahmen, die zusammen gelesen werden. Komfort hat Vorrang vor Eco. Abwesend und Frostschutz stehen über beiden; treffen sie zusammen, gilt die niedrigere Solltemperatur. Unbekannte Ereignisse werden ignoriert. Lässt sich ein Kalender nicht lesen, gilt der bisherige Zeitplan höchstens 24 Stunden weiter. Antwortet nur einer der beiden, wird er weiter gelesen und eine Warnung weist darauf hin.

Gibt es für einen Zeitpunkt keine Solltemperatur, zum Beispiel weil nie ein Wochenplan gespeichert wurde, gilt Frostschutz und du erhältst eine Warnung.

![Der Wochenplan, der Kalender für Ausnahmen und das Ergebnis](../../custom_components/chauffage_predictif/schemas/de/semaine.svg)

## Das Vorheizen

Damit die Komforttemperatur pünktlich erreicht ist, berechnet die Integration:

    Dauer = Abstand / (Aufheizgeschwindigkeit + erwartete Sonne) + Reaktionszeit

Sie sucht die kürzeste Dauer, mit der die Temperatur rechtzeitig stimmt. So startet die Heizung weder zu spät noch unnötig früh. Einmal gestartet, läuft sie mindestens so lange wie die gelernte Reaktionszeit: In der ersten Stunde ist noch keine Wirkung zu sehen.

Das Vorheizen zielt auf die Solltemperatur abzüglich einer Toleranz von standardmäßig 0,5 °C. Eine größere Toleranz spart Energie, dafür ist es zu Beginn der Komfortzeit etwas kühler. Du änderst sie in den erweiterten Einstellungen unter **Konfigurieren**.

Das Heizen stoppt vor dem Ende der Komfortzeit, und zwar um die gelernte Reaktionszeit früher: Die gespeicherte Wärme hält die Solltemperatur bis zum Schluss. Für die Zeit danach wird nichts geheizt.

![Die Heizung startet vor der Komfortzeit und stoppt vor ihrem Ende](../../custom_components/chauffage_predictif/schemas/de/prechauffe.svg)

## Die Sonne

Für jeden Raum schätzt die Integration die erwartete Sonne über 24 Stunden. Sie nutzt dafür die Vorhersage, die Wolken, die Fenster und die Position der Rollläden. Die erwartete Sonne verkürzt das Aufheizen, also beginnt es später. Bringt die Sonne allein den Raum in der nächsten halben Stunde auf die Solltemperatur, wird nichts eingeschaltet. Das Warten ist begrenzt: Wird der Raum nicht wie vorhergesagt wärmer, startet das Heizen.

## Kleine und offene Räume

Bei einem Raum, der zu einem anderen offen ist, ist eine größere Abweichung erlaubt, solange der andere die richtige Temperatur hat. Das Relais schaltet nur ein, wenn mindestens ein Raum Wärme anfordert.

> **Warmwasserheizung**
>
> Mit der Option „Kleiner Raum: Heizkessel nie für ihn allein einschalten“ wird zum Beispiel eine Küche zusammen mit einem anderen Raum geheizt oder kurz vor dessen berechnetem Start.

## Das Lernen

Beim Lernen ändern sich Werte pro Raum, nie der Code. Gemessen werden die Verluste, die Wärme aus dem Raum selbst, der Solargewinn durch die Fenster, die Aufheizgeschwindigkeit und die Reaktionszeit.

- Es vergisst langsam: Nach etwa einem Monat zählt eine Messung nur noch halb so viel.
- Es sortiert verfälschte Messungen aus: offenes Fenster, Restwärme, geringer Unterschied zwischen innen und außen, schnell steigende Feuchtigkeit, Sprung nach einem Batteriewechsel.
- Es nutzt die Trägheit ab der ersten Messung, gemischt mit den Startwerten.
- Es rät nie: Ist die Position eines Rollladens unbekannt, zählt sie nicht.

Bei einer Störung oder einem Test von Hand pausiert der Schalter **Messungen gestört** das Lernen. Eine Warnung erinnert dich im richtigen Moment daran, es fortzusetzen.

![Bei einer Störung oder einem Test von Hand wird das Lernen pausiert](../../custom_components/chauffage_predictif/schemas/de/pause_apprentissage.svg)

### Das Modell mit zwei Wärmespeichern

Jeder Raum hat außerdem ein genaues Modell. Es trennt die Luft, die schnell reagiert, von der Heizfläche (Fußboden oder Heizkörper), die langsam reagiert. Es simuliert Hunderte Kombinationen aus Leistung, Zeitkonstante und Reaktionszeit. Jede bewertet es danach, wie gut sie die nächste Temperatur vorhersagt.

Es übernimmt vom einfachen Modell nur, wenn:

- 7 Lerntage vergangen sind (einstellbar von 1 bis 60);
- bei den letzten drei Aufheizzeiten der mittlere Fehler (Median) höchstens 45 Minuten beträgt (20 bei Heizkörpern) und kleiner ist als beim einfachen Modell.

Wird es schlechter, gibt es wieder ab. In beiden Fällen erhältst du eine Benachrichtigung. Es bestimmt nur die Startzeit, höchstens 2 Stunden vom einfachen Modell entfernt (1 Stunde bei Heizkörpern). Für das Abschalten und die Sicherheit bleibt das einfache Modell zuständig.

> **Warmwasserheizung**
>
> Haben die Thermostate eine Einstellung zur Temperaturkorrektur, kann die Integration diese Korrektur lernen. Nach jeder Komfortzeit vergleicht sie die Temperatur des Thermostats mit der des Thermometers. Die Bedingungen sind streng: Raum an 2 der letzten 3 Tage geheizt, aktuelle Messungen, Raum nahe an seiner Solltemperatur, Fenster geschlossen. Ab 3 Messungen ersetzt die gelernte Korrektur die feste. Im Beobachtungsmodus und in der Simulation wird nichts gesendet: Die Seite **Räume** zeigt den Wert.

## Startwerte

Einstellungen mit Zahlen erhalten beim Anlegen einen empfohlenen Wert. Beispiele: Mindestdauer eines Zyklus 15 Minuten, Warten auf die Sonne 45 Minuten, Stundenbudget für Heiztests 6 Stunden. Ein niedrigerer Wert bleibt erlaubt, aber die Seite **Übersicht** und eine Warnung, die nichts blockiert, weisen darauf hin.

## Die Schutzfunktionen

- **Heizen ohne Wirkung**: Wird eine Zone lange geheizt, ohne wärmer zu werden, zählt das als Fehlversuch. Nach drei Fehlversuchen wird die Heizung gesperrt und du erhältst eine Benachrichtigung. Steigt die Temperatur genug, werden die Fehlversuche gelöscht.
- **Stummes Thermometer**: Kommt 120 Minuten lang kein Messwert, gilt es als stumm. Fällt ein Außenthermometer aus, springt der Wetterdienst ein.
- **Andere Heizungssteuerung**: Steuert sie im Echtbetrieb, bleiben Beobachtung und Simulation möglich, der Echtbetrieb wird aber abgelehnt. Taucht sie während des Echtbetriebs wieder auf, wird dieser ausgeschaltet und eine Warnung erklärt es.
- **Ende der Integration**: Wird sie im Echtbetrieb deaktiviert oder gelöscht oder kann sie nicht starten, schaltet sie die Relais aus und meldet es. Beim bloßen Neuladen wird nichts ausgeschaltet. In der Simulation schaltet sie nichts aus: Die Relais gehören zu deiner anderen Heizung.
- **Funkbefehle**: Sie werden mit Abstand gesendet, um das Zigbee-Netz zu schonen. Nur das Ausschalten eines Relais geschieht immer sofort.
- **Inbetriebnahme**: Der Echtbetrieb ist erst möglich, wenn die Liste vollständig ist. Der Test und die 3 Tage Simulation werden automatisch geprüft. Den Rest kreuzt du an.

![Nach mehreren Heizphasen ohne Wirkung wird die Heizung gesperrt, bis du auf „Entsperren“ tippst](../../custom_components/chauffage_predictif/schemas/de/chauffe_sans_effet.svg)

> **Warmwasserheizung**
>
> Das Relais schaltet nie ein, ohne dass ein Thermostat bestätigt hat, dass es offen ist. Die Integration liest den tatsächlichen Zustand des Thermostats, die angezeigte Solltemperatur genügt nicht. Beim Abschalten geht zuerst das Relais aus, dann schließen sich die Thermostate. So läuft die Umwälzpumpe nicht gegen geschlossene Ventile. Im Echtbetrieb wird ein Relais, das ohne Wärmeanforderung von Hand eingeschaltet wurde, nach 5 Minuten ausgeschaltet; in der Simulation bekommst du nur eine Meldung. Wenn du den Echtbetrieb beendest, wird das Relais ausgeschaltet. Arbeitet der Heizkessel selbstständig, erhält jedes Thermostat einmal die Eco-Temperatur. Mit der Sicherheitsabschaltung (optional) schaltet sich das Relais von selbst aus, wenn Home Assistant ausfällt.

> **Luft-Luft-Wärmepumpe**
>
> Unter 8 °C im Raum startet ein gesteuertes Innengerät wieder mit dem Heizen. Die Zahl der Befehle pro Tag ist begrenzt. Fällt Home Assistant aus, behält jedes Innengerät seine letzte Einstellung.

> **Elektroheizkörper**
>
> Beim Start wird nichts gesteuert: Die Solltemperatur richtet sich nach dem tatsächlichen Zustand des Relais. Wird die Integration im Echtbetrieb deaktiviert, werden die eingeschalteten Relais ausgeschaltet. Wenn du **Echtbetrieb** oder **Gesamtheizung** ausschaltest, werden die Relais ausgeschaltet und danach nicht mehr gesteuert: Eine andere Heizung kann sie nutzen.

## Die optionalen Funktionen

Jede aktivierst du auf der Seite **Funktionen**. Deaktivierst du eine Funktion, entfällt nur ihre Option: Gelernte Daten, Messwerte und Verlauf bleiben erhalten.

- **Anwesenheit**: Ist jemand da, wechselt die Zone bis 14:00 oder bis zum Abend auf Komfort ([PRESENCE.md](PRESENCE.md)). Mit **Vorübergehender Komfort** machst du das auf Wunsch selbst.
- **Lastabwurf** (Elektroheizkörper): Braucht das Haus zu viel Strom, warten die Räume, die am wenigsten kalt sind.
- **Kühlen** (Wärmepumpe): folgt demselben Wochenplan; Komfort heißt im Sommer kühl.
- **Feuchtigkeit**: erkennt Kochen, Duschen, Lüften und ob jemand da ist, um Messungen auszusortieren und nicht umsonst zu heizen.
- **Rollläden**: für die Sonne gelesen, auf Wunsch gesteuert ([SHUTTERS.md](SHUTTERS.md)).
- **Batterien und Signal**: verfolgt die Spannung, erkennt den Batterietyp, lernt die tatsächliche Laufzeit und warnt, bevor ein Gerät ausfällt. Die Funktion bewertet auch das Zigbee-Signal jedes Geräts. RSSI: gut ab −65 dBm, mittel bei −75, schwach bei −85. Ohne RSSI, LQI: gut ab 150, mittel bei 100, schwach bei 50.
- **Heiztests während der Abwesenheit**: kurze Tests mit Komfort oder Eco, wenn die Zone laut Kalender auf Abwesend oder Frostschutz steht oder kein Ereignis hat. Nie während einer geplanten Zeit mit Komfort oder Eco. Höchstens 6 Stunden pro Test und 2 Tests pro Zone und Tag, innerhalb eines Stundenbudgets.

> **Warmwasserheizung**
>
> **Gas**: liest den Verbrauchssensor, um die Kosten zu berechnen. Der Gas-Tag beginnt zur Ablesezeit des Versorgers. Ein Grundverbrauch für Warmwasser wird abgezogen, damit nur die Heizung zählt.

![Während einer Abwesenheit kurze Tests mit Komfort oder Eco innerhalb eines Stundenbudgets](../../custom_components/chauffage_predictif/schemas/de/essais_absence.svg)
