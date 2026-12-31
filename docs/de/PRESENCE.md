# Anwesenheit, vorübergehender Komfort und Lastabwurf

## Vorübergehender Komfort

Seite **Übersicht**, Karte „Vorübergehender Komfort“: ein Schalter pro Zone. Er stellt die Zone für die **Gewünschte Dauer** auf Komfort, auch während einer Abwesenheit. Schalte ihn aus, um zum Programm zurückzukehren.

Beginnt weniger als eine Stunde danach eine geplante Komfortzeit, bleibt die Zone dazwischen auf Komfort.

Bei einer Fußbodenheizung sind 4 Stunden vorgeschlagen: Die Wärme braucht mehrere Stunden, bis sie ankommt. Bei anderen Heizungen sind es 2 Stunden.

In deine Kalender wird nichts geschrieben.

## Anwesenheit

Das ist eine optionale Funktion. Ist jemand außerhalb der Komfortzeiten da, wechselt die Zone auf Komfort:

- **vormittags** bis 14:00;
- **nachmittags** bis zur Komfortzeit am Abend, ohne Pause dazwischen. Ist abends keine Komfortzeit geplant, bis 22:00.

Wird zwischen 13:00 und 14:00 jemand erkannt, zählt das für den Nachmittag: Eine Stunde Heizen würde nichts bringen. War schon am Vormittag jemand da, entscheidet das, was nach 14:00 geschieht, wie es weitergeht. Diese Uhrzeit, am Anfang 14:00, ist die Einstellung **Beginn des Nachmittags** unter **Konfigurieren**, **Anwesenheit**.

### Was als Anwesenheit zählt

- **Ein Rollladen, der vor Ort bedient wird.** Die Rollläden, die du bei deinen Fenstern angegeben hast, zählen ohne weitere Einstellung mit.
- **Ein anderes Gerät, das vor Ort bedient wird**, wenn du es hinzufügst: Schalter, Lampe, Taster, Tür- oder Fensterkontakt.
- **Ein Anwesenheitssensor**, der 5 Minuten lang oder zweimal in einer halben Stunde anspricht. Wer nur kurz vorbeigeht, zählt nicht.

Jedes Gerät zählt für die Zone seines Raums. Gehört es zu keinem angegebenen Fenster, ordne es in Home Assistant dem richtigen Bereich zu.

### Was nicht zählt

- Ein Befehl über Home Assistant: Bildschirm, Home-Assistant-App, Sprachassistent, Automatisierung, Szene, andere Integration. Die Person ist vielleicht woanders.
- Ein Gerät, das fast jeden Tag zur selben Minute schaltet. Das ist eine Zeitschaltuhr.
- Was nachts geschieht, nach der Komfortzeit am Abend, in der halben Stunde nach einer Komfortzeit (du gehst gerade) und in der Stunde vor einer Komfortzeit (sie wird schon vorbereitet).
- Was während einer geplanten Abwesenheit geschieht, außer du kreuzt **Auch während einer geplanten Abwesenheit erkennen** an.
- Ein leeres Haus, wenn du die **Bewohner** angibst: Das Programm gilt wieder, eine Viertelstunde nachdem der Letzte gegangen ist.

Schaltest du den vorübergehenden Komfort einer Zone aus, pausiert auch die Anwesenheitserkennung bis zum nächsten halben Tag.

### Die Grenzen

Öffnest du beim Weggehen einen Rollladen, mehr als eine halbe Stunde nach dem Ende der Komfortzeit, wird die Zone umsonst bis 14:00 geheizt. Verlängere **Wartezeit nach einer Komfortzeit** oder gib die Bewohner an.

Ein Befehl aus der App des Rollladenherstellers oder aus deren Zeitprogrammen läuft nicht über Home Assistant. Tauwetter hält ihn für eine Bedienung vor Ort. Steuere diese Rollläden besser über Home Assistant. Einen im Rollladen eingebauten Timer hält es an den ersten drei Tagen für eine Person.

> **Elektroheizkörper**
>
> ## Lastabwurf
>
> Überschreitet das Haus die gewählte Leistung, lässt Tauwetter Heizkörper warten. Es beginnt mit den Räumen, die am wenigsten kalt sind. Dann schaltet es sie einzeln wieder ein, frühestens nach 3 Minuten. Braucht das Haus lange Zeit viel Strom, werden die Räume abwechselnd geheizt.
>
> Du brauchst einen Zähler, der die Leistung des ganzen Hauses mindestens einmal pro Minute an Home Assistant meldet. Wähle ihn unter **Konfigurieren**, **Lastabwurf**, mit einer Grenze etwas unter der Anschlussleistung aus deinem Stromvertrag.
>
> Meldet der Zähler 10 Minuten lang nichts mehr, stoppt der Lastabwurf und eine Warnung weist darauf hin. Der Sicherungsautomat bleibt der einzige Schutz deiner Anlage. In der Simulation greift der Lastabwurf bei keinem Heizkörper ein.

Diese Funktionen wurden in der Simulation getestet. Sieh dir in den ersten Tagen ihr Protokoll an.
