# Anleitung für die Luft-Luft-Wärmepumpe

Für Wand- oder Truhengeräte (Split-Klimageräte), die im Winter heizen und auf Wunsch im Sommer kühlen. Andere Heizungen: [GUIDE_WATER.md](GUIDE_WATER.md), [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

> Diese Heizungsart wurde in der Simulation getestet, nie an einem echten Gerät. Prüfe die Entscheidungen von Tauwetter, bevor du ihm deine Innengeräte anvertraust, und halte eine Fernbedienung griffbereit.

## 1. Was du brauchst

Home Assistant 2026.12 oder neuer. Deine Geräte sind dort schon ihrem Raum zugeordnet.

![Für alle ein Zigbee-Stick und ein Thermometer pro Raum; für die Wärmepumpe mit Home Assistant verbundene Innengeräte](../../custom_components/chauffage_predictif/schemas/de/prerequis_pac.svg)

- Innengeräte, die in Home Assistant als Thermostate erscheinen. Jede Marke ist geeignet, wenn du die Geräte über ihre Integration einschalten, ausschalten und einstellen kannst.
- Ein Thermometer pro Raum, in etwa 1,5 m Höhe, fern von direkter Sonne und vom Luftstrom des Innengeräts. Das Thermometer im Innengerät misst die Luft nahe der Decke: Tauwetter lernt die Abweichung und korrigiert die Solltemperatur.

### Sicherheit

Tauwetter wirkt wie eine Fernbedienung. Die Schutzfunktionen der Wärmepumpe bleiben im Gerät und funktionieren ohne Home Assistant.

- Fällt Home Assistant oder das Internet aus, behält jedes Innengerät seine letzte Einstellung. Nichts schaltet es an deiner Stelle aus.
- Wartung, Anschluss und Kältemittel sind Sache eines Fachbetriebs.

Du installierst und nutzt diese Integration auf eigene Verantwortung, ohne Gewähr.

## 2. Die Innengeräte mit Home Assistant verbinden

### Neuere Daikin-Geräte: über Onecta

Das ist der Normalfall für die Innengeräte FTXA-C (Stylish). Ihr eingebautes WLAN lässt in den bisher bekannten Versionen (bis 2.6.3) keine direkte Steuerung über dein Netzwerk zu. Die Befehle laufen über das Internet.

![Die Befehle gehen von Tauwetter an Home Assistant, an die Daikin-Server, dann an die Innengeräte; der Zustand kommt auf demselben Weg zurück](../images/de/pac_liaison.svg)

1. Füge in der App Onecta jedes Innengerät hinzu. Nimm das 2,4-GHz-WLAN und ein Passwort ohne Sonderzeichen.
2. Erstelle ein Konto auf `developer.cloud.daikineurope.com`, mit derselben E-Mail-Adresse und derselben Anmeldeart wie in Onecta.
3. Lege auf dieser Website eine Anwendung an. Rücksprungadresse (Redirect URI): `https://my.home-assistant.io/redirect/oauth`. Notiere die ID und das Secret und gib sie an niemanden weiter.
4. Installiere im Marketplace von Home Assistant „Daikin Onecta“, Version 6 oder neuer, und starte dann Home Assistant neu.
5. **Einstellungen, Geräte & Dienste, Integration hinzufügen**, „Daikin Onecta“: Gib die ID und das Secret ein und erlaube dann den Zugriff.

Geschafft, sobald jedes Innengerät erscheint und du seine Temperatur in Home Assistant ändern kannst.

Daikin erlaubt 200 Anfragen pro Tag. Etwa die Hälfte braucht das Lesen des Zustands der Innengeräte, mit den Standardeinstellungen der Integration. Tauwetter nutzt höchstens 60 für seine Befehle und hält 10 davon für offene Fenster und Frost zurück. Eine Einstellung mit der Fernbedienung erscheint manchmal erst nach 10 bis 30 Minuten.

### Andere Innengeräte

Einige ältere Daikin-Geräte und andere Marken lassen sich direkt über dein Netzwerk steuern. Das ist schneller und funktioniert ohne Internet. Probiere die Integration deiner Marke in Home Assistant aus.

Die WLAN-Version („Firmware“) findest du in Onecta in den Informationen zum Innengerät und, sobald es verbunden ist, auf der Seite des Geräts in Home Assistant.

## 3. Andere Zeitprogramme ausschalten

1. Schalte die Zeitprogramme in der App des Herstellers und die Timer jeder Fernbedienung aus (orange Anzeige). Tauwetter sieht diese Timer nicht.
2. Schalte an jedem Daikin-Innengerät „Intelligentes Auge“ (Bewegungsmelder) aus: Nach 20 Minuten ohne Bewegung verschiebt es die Temperatur um 2 °C beim Heizen und um 1 oder 2 °C beim Kühlen, ohne es Home Assistant zu melden.
3. Schalte den Urlaubsmodus von Onecta aus. Nutze für deine Abwesenheit **Abwesend** in deinem Programm.
4. Bitte deinen Installateur, die Funktion „Prioritätsraum“ ausgeschaltet zu lassen. Ist sie eingeschaltet, bestimmt ein einziges Innengerät den Modus.

Alle Innengeräte an einem Außengerät heizen oder kühlen gemeinsam. Das zuerst eingeschaltete gibt den Modus vor. Deshalb schaltet Tauwetter alle Innengeräte aus, bevor es den Modus wechselt.

![Beim Wechsel vom Kühlen zum Heizen gehen alle Innengeräte aus, dann starten die benötigten im Heizmodus](../images/de/pac_un_mode.svg)

Blinkt die Anzeige an einem Innengerät, das im anderen Modus eingeschaltet wurde, ist das keine Störung: Es wartet.

## 4. Installieren und die Fragen des Assistenten beantworten

Installiere „Warm Spell (Redoux)“ wie in [Kapitel 2 der Anleitung für Elektroheizkörper](GUIDE_ELECTRIC.md#2-installieren). Dann **Einstellungen, Geräte & Dienste, Integration hinzufügen**, „Warm Spell (Redoux)“: 15 Minuten.

1. „Willkommen“: Lass den Haken bei **Im Beobachtungsmodus starten (empfohlen)** gesetzt.
2. „Was du möchtest“: **Luft-Luft-Wärmepumpe (Split-Klimageräte)**.
3. „Sicherheit: vor dem Fortfahren lesen“: Lies den Text und kreuze dann das Kästchen an.
4. „Raum 1 von N“ und die folgenden: Name, Thermometer, **Innengeräte in diesem Raum**, Fenster.
5. „Außengerät“: Kreuze das Kästchen nicht an, wenn alle deine Innengeräte am selben Außengerät hängen.
6. Behalte auf den anderen Bildschirmen die Vorschläge.

Öffne danach **Tauwetter** in der Seitenleiste, Seite **Programm**. Tippe auf die halben Stunden für Komfort und dann auf **Speichern**. Sonst bleibt das Haus auf Frostschutz. Beim ersten Mal brauchst du ein Administratorkonto von Home Assistant.

## 5. Simulieren, testen, steuern

1. **Konfigurieren**, **Betriebsmodus**: Kreuze **Zur Simulation wechseln** an. 3 Tage lang notiert Tauwetter, was es getan hätte. Deine Innengeräte stellst du weiter selbst ein.
2. Lies die Seite **Wärmepumpe**: den Modus, eine Zeile pro Innengerät mit der Begründung, die Befehle des Tages und das Protokoll.
3. **Konfigurieren**, **Test der Innengeräte**, bei weniger als 24 °C draußen und wenn kein Innengerät kühlt. Bleib daneben, um die warme Luft zu spüren.
4. **Konfigurieren**, **Inbetriebnahme**: Kreuze an, dass die Zeitprogramme ausgeschaltet sind, wenn es stimmt.
5. Seite **Einstellungen**: Schalte **Echtbetrieb** ein.

![Das Innengerät soll heizen, zeigt den erhaltenen Befehl an und kehrt dann in seinen vorherigen Zustand zurück](../../custom_components/chauffage_predictif/schemas/de/essai_pac.svg)

Um zurückzugehen, schalte **Echtbetrieb** aus: Die Innengeräte behalten ihre letzte Einstellung. Ändern musst du sie selbst.

### Die Fernbedienung gehört weiter dir

| Du änderst | Was Tauwetter tut |
|---|---|
| Aus | Das Innengerät bleibt bis zur nächsten Komfortzeit aus oder bis du es wieder einschaltest. |
| Modus | Es behält ihn bei und stellt nur die Temperatur ein. Es übernimmt wieder, wenn eine Abwesenheit beginnt, oder nach 2 Stunden, wenn wegen dieses Modus Räume nicht geheizt oder gekühlt werden. |
| Automatikmodus | Nach 3 Minuten stellt es Heizen oder Kühlen ein: Die Automatik des Herstellers würde den Modus von selbst wechseln. |
| Temperatur, höchstens 1 °C Abweichung | Es behält sie bis zum nächsten Zeitabschnitt bei. |
| Temperatur, mehr als 1 °C Abweichung | Nach 3 Minuten stellt es seine Solltemperatur wieder ein. |
| Lüfterstufe | Es behält sie bei. |
| Maximale Leistung (Powerful) | Es wartet, bis sie endet. |

- Über Onecta sieht Tauwetter deine Einstellung tagsüber höchstens 10 Minuten später, nachts höchstens 30. Die 3 Minuten beginnen, wenn es sie sieht. Sendet es im selben Moment einen Befehl, wiederhole deine Einstellung.
- Die Abweichung zählt gegenüber der Temperatur, die an das Innengerät gesendet wurde. Du siehst sie in Home Assistant. Sie liegt oft über der Raumtemperatur, denn das Innengerät misst die Luft nahe der Decke.
- Bei jedem Tastendruck kann eine Fernbedienung alle ihre Einstellungen erneut senden. Schau vorher auf ihre Anzeige.
- **Steuerung an Tauwetter zurückgeben** auf der Seite **Wärmepumpe** löscht alles, was du von Hand gewählt hast.
- **Neustart zur Komfortzeit** ist am Anfang eingeschaltet. Schaltest du es aus, wartet das Innengerät, bis du es wieder einschaltest. Braucht der Raum Wärme, kommt nach 24 Stunden eine Erinnerung.
- **Gesteuerte Innengeräte**: Schalte den Schalter eines Innengeräts aus und Tauwetter sendet ihm nichts mehr, auch nicht bei großer Kälte.
- **Leiser Lüfter** wählt von 22:00 bis 7:00 die leiseste Stufe. Eine Stufe, die du selbst gewählt hast, bleibt unverändert.
- Unter 8 °C im Raum startet ein gesteuertes Innengerät in jedem Fall wieder mit dem Heizen.

## 6. Im Winter, im Sommer

### Im Winter

Jedes Innengerät heizt vor der gewünschten Uhrzeit und hält dann seine Solltemperatur mit weniger Leistung. Es geht aus, wenn der Raum 1 °C über dem Ziel liegt. Beim Abtauen kommt einige Minuten keine warme Luft: Das ist normal.

### Im Sommer

Das Kühlen ist am Anfang ausgeschaltet. Aktiviere es auf der Seite **Funktionen** und stelle dann Komfort und Eco auf der Seite **Wärmepumpe** ein (am Anfang 26 und 28 °C). Derselbe Wochenplan gilt das ganze Jahr: Komfort heißt im Sommer kühl. Während einer geplanten Abwesenheit im Kalender läuft nichts.

Willst du es lieber selbst starten? Schalte **Automatischer Start** aus: Dann hält Tauwetter die Temperatur der Innengeräte, die du mit der Fernbedienung einschaltest.

Lüfte nicht, während gekühlt wird. Die FTXA-C erkennen kein offenes Fenster. Hast du im Raum einen Fensterkontakt angegeben, geht das Innengerät nach 2 Minuten aus und startet wieder, wenn du das Fenster schließt. Ohne Kontakt meldet sich Tauwetter, wenn der Raum nicht mehr kühler wird.

Steuert Tauwetter auch deine [Rollläden](SHUTTERS.md), schließt es sie, bevor es kühlt.

Lässt du die Funktion ausgeschaltet? Dann gehört das Kühlen ganz dir, auch die Temperatur. Tauwetter beendet es nur, wenn bei kühlem Wetter ein Raum Wärme braucht.

### In der Übergangszeit

Tauwetter wartet 6 Stunden zwischen Heizen und Kühlen. Wurde am Vormittag geheizt, wird deshalb manchmal erst am Abend gekühlt: Schließe die Rollläden oder lüfte. Liegt der vorhergesagte Durchschnitt über 24 Stunden unter 10 °C, kühlt es nicht, auch nicht in einem sonnigen Raum, und das Heizen wartet nicht.

## 7. Die Grenzen

- Bisher gab es keinen Test an einem echten Gerät. Das Hausmodell in den Tests ist einfach.
- Über Onecta hängt ein Befehl vom Internet und von den Daikin-Servern ab. Bei einem offenen Fenster geht das Innengerät nicht sofort aus.
- Ein Außengerät mit mehreren Innengeräten kann seine Leistung nicht beliebig weit senken. In der Übergangszeit läuft es manchmal nur kurz. Tauwetter schaltet nur die Räume ein, die es brauchen.
- Der Wärmesensor der FTXA erkennt warme und kalte Stellen im Raum. Das Innengerät lenkt damit die Luft. Onecta gibt dieses Wärmebild nicht weiter, und Tauwetter verändert den Luftstrom nicht.
- Ein Raum ohne Temperaturmessung wird nicht gekühlt. Im Winter regelt sein Innengerät selbst.

| Anzeichen | Wahrscheinliche Ursache | Was tun |
|---|---|---|
| Blinkende Anzeige, keine Luft | Ein anderes Innengerät läuft im anderen Modus | Stelle alle auf denselben Modus. |
| „Ein Innengerät befolgt die Befehle nicht“ | Verbindung oder Zeitprogramm des Herstellers | Probiere die Fernbedienung aus, prüfe dann die Verbindung und die Zeitprogramme. |
| „Ein Innengerät ist seit über einer Stunde nicht erreichbar“ | WLAN, Strom oder Server des Herstellers | Prüfe Onecta, dann das WLAN. |
| „Tageslimit für Befehle erreicht“ | Ein anderes Programm ändert die Einstellungen | Schalte es aus. Um Mitternacht geht alles weiter. |

Weiter: [DAILY_USE.md](DAILY_USE.md).
