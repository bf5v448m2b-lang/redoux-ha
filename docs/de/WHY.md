# Warum es so gemacht ist

Jede Entscheidung in ein bis zwei Sätzen: was die Integration tut und warum.

## Geräte und Steuerung

Die ersten vier Punkte betreffen die Warmwasserheizung.

- **Eigene Thermometer im Raum, nie die Messung der Heizkörperthermostate.** An einem heißen Rohr misst ein Thermostat dessen Wärme, nicht die des Raums.
- **Thermostate nur ganz auf oder ganz zu (30 °C offen, 5 °C geschlossen).** Tauwetter entscheidet allein, wann geheizt wird. Die eingebaute Regelung eines Thermostats käme ihm in die Quere.
- **Ein Relais statt der Regelung des Heizkessels.** Eine einzige Steuerung, die das Haus kennt, verhindert zwei Regelungen, die gegeneinander arbeiten.
- **Nie ein eingeschaltetes Relais ohne ein Thermostat, das als offen bestätigt ist.** Eine Umwälzpumpe, die gegen geschlossene Ventile läuft, verschleißt. Beim Abschalten geht zuerst das Relais aus.
- **Bestätigter Zustand statt angezeigter Solltemperatur.** Einen verlorenen Befehl erkennt man nur am tatsächlichen Zustand des Geräts.
- **Interner Timer des Relais (optional).** Stürzt Home Assistant ab, schaltet sich das Relais von selbst aus, statt die Heizung weiterlaufen zu lassen.
- **Zuerst immer die Simulation.** Du liest mehrere Tage lang die Entscheidungen, bevor die Integration steuern darf.

## Kalender und Vorheizen

- **Der Wochenplan für die Woche, der Kalender für die Ausnahmen.** Die Woche stellst du mit einem Finger am Handy ein. Die Ausnahmen bleiben in einem Kalender, den du schon benutzt und den die Integration nie verändert.
- **Vorrang.** Komfort hat Vorrang vor Eco. Abwesend und Frostschutz stehen über beiden, und die niedrigere Solltemperatur gilt: Das ist am sparsamsten und überrascht am wenigsten.
- **Vorheizen = Abstand / (Geschwindigkeit + Sonne) + Reaktionszeit.** Jeder Wert lässt sich messen. Die erwartete Sonne verschiebt den Start nach hinten, statt dass umsonst geheizt wird.
- **Toleranz bei der Ankunft.** Ein Grad weniger oder eine Stunde Verspätung zu Beginn der Komfortzeit kostet weniger als ein sehr frühes Vorheizen.
- **Vorheizen wird nicht abgebrochen.** In der ersten Stunde ist noch keine Wirkung zu sehen: Bricht man danach ab, war das Heizen umsonst.
- **Abschalten vor dem Ende.** Den Rest erledigt die gespeicherte Wärme. Für die Zeit danach wird nichts geheizt.

## Lernen

- **Messen oder aussortieren.** Eine nur vermutete Rollladenposition verfälscht die Berechnung, ohne dass man es merkt. Besser nicht wetten.
- **Langsam vergessen und ausschließen.** Die Jahreszeiten ändern sich, das Haus auch. Ein offenes Fenster oder Kochen würde die gemessenen Verluste verfälschen.
- **Trägheit ab der ersten Messung genutzt.** Zehn Zyklen abzuwarten, würde die ersten Tage verschenken. Gemischt mit den Startwerten ist das Ergebnis sofort brauchbar.
- **Das Modell lernt, der Code bleibt gleich.** Wie die Trägheit von Wetter, Sonne und Rollläden abhängt, ergibt sich aus den Messungen.
- **Messungen, die nicht zählen.** Ein Batteriewechsel oder eine Funkstörung erzeugt einen Sprung, der nichts mit Wärme zu tun hat.
- **Zwei Wärmespeicher.** Die Luft reagiert schnell, die Heizfläche langsam. Ein einziger Speicher liegt nach dem Abschalten falsch.
- **Übernahme nur, wenn das Modell genauer ist.** Es muss an vergangenen Aufheizzeiten zeigen, dass es besser ist. Wird es schlechter, gibt es wieder ab.

## Sonne und Wetter

- **Begrenztes Warten auf die Sonne.** Ohne Grenze bliebe der Raum kalt, wenn sich der Himmel zuzieht.
- **Rollläden gelesen, nicht vermutet.** Ein geschlossener Rollladen hält fast die ganze Wärme der Sonne ab.
- **Eine zweite Quelle für die Wolken.** Die Sonnenvorhersage allein ist zu optimistisch.

## Störungen und Sicherheit

- **Trotz einer Teilstörung weitermachen.** Antwortet das Thermometer eines Raums nicht mehr, wird dieser Raum nicht mehr geheizt, die anderen schon. Der Wetterdienst ersetzt das Außenthermometer. Der zuletzt gelesene Kalender bleibt gültig.
- **Heizen ohne Wirkung ab dem Tiefpunkt gezählt.** Kühlt ein Raum am Anfang noch etwas ab, gilt das nicht als Fehlversuch.
- **Eine Schutzüberwachung, die warnt, ohne zu steuern.** Ein zweiter Regler wäre eine zweite Steuerung.

## Wärmepumpe

- **Die Fernbedienung entscheidet.** Wer im Raum ist, weiß selbst, was angenehm ist: Ein Grad Abweichung wird akzeptiert, darüber hinaus gilt nach 3 Minuten wieder die Solltemperatur.
- **Ein einziger Modus pro Außengerät.** Zwei Innengeräte können nicht gleichzeitig heizen und kühlen.
- **Lüften wird nie vorausgesetzt.** Niemand lüftet immer zuverlässig, auch nicht, während gekühlt wird.

## Räume und Software

- **Räume, die zu einem anderen offen sind.** Den Heizkessel für einen kleinen Raum einzuschalten, kostet mehr, als es bringt.
- **Der Gas-Tag von 6:00 bis 6:00.** GRDF liest den Verbrauch von 6:00 bis 6:00 ab. Von Mitternacht bis Mitternacht gezählt, ergäben sich falsche Unterschiede.
- **Eine echte Integration statt Skripten.** Du kannst sie ohne technische Kenntnisse installieren, ohne eine Datei zu bearbeiten. Der Kern ist derselbe Code wie in der ursprünglichen Version: Erneut abgespielte Szenarien beweisen es.
- **Eigene Konstanten je Heizungsart.** Fußbodenheizung und Heizkörper unterscheiden sich um den Faktor 5 bis 10. Startwerte in der richtigen Größenordnung ersparen dir schlechte erste Tage.
