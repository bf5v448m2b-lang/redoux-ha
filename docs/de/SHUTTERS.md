# Die Rollläden

Die Integration liest die Position deiner Rollläden. Wenn du willst, steuert sie sie auch: morgens öffnen, abends schließen, vor Hitze schützen.

![Warme Periode: Der Rollladen schließt sich vor der Sonne und öffnet sich dann wieder. Kalte Periode: Die Sonne kommt herein](../../custom_components/chauffage_predictif/schemas/de/volets.svg)

## Was du brauchst

- **Deine Rollläden müssen in Home Assistant als Entitäten vom Typ „Abdeckung“ (cover) erscheinen**, die du über Home Assistant öffnen und schließen kannst.
- **Sie müssen ihre Position melden.**
- Ohne die Position merkt die Integration nicht, wenn du einen Rollladen von Hand bewegst, und kann deine Wahl nicht respektieren.
- Somfy: TaHoma-Box, Overkiz-Integration von Home Assistant. Die io-homecontrol-Motoren melden ihre Position. Die RTS-Motoren nicht.
- Bubendorff oder Legrand: Box iDiamant with Netatmo, Netatmo-Integration von Home Assistant.
- Rollläden mit Kabelschalter: ein Zigbee-Rollladenaktor hinter dem Schalter.

## Einrichten

1. Gib im Bildschirm jedes Raums den Rollladen jedes Fensters an. Tippe dafür auf der Seite der Integration beim Raum auf **Neu konfigurieren**.
2. Öffne **Konfigurieren**, **Rollläden**. Kreuze **Rollläden steuern** an und wähle die gewünschten Rollläden aus. Die anderen bedienst du weiter selbst.
3. Lass die Integration einige Tage lang notieren, was sie tun würde. Das Protokoll des Sensors „Rollläden“ zeigt die letzten 40 Entscheidungen. Beispiel: „Hätte Wohnzimmerfenster geschlossen: Sonne auf der Scheibe“.
4. Bist du mit den Entscheidungen zufrieden, schalte **Echtbetrieb der Rollläden** ein (Seite **Rollläden**). Er ist am Anfang ausgeschaltet.

Befehle werden nur gesendet, wenn das Kästchen angekreuzt, der Schalter eingeschaltet und die Beobachtung beendet ist und kein anderes System deine Rollläden steuert. Die Heizung kann in der Simulation bleiben.

## Der Sonnenschutz

In der Periode **Automatisch** sagt die Integration die Temperatur jedes Raums für zwei Tage voraus, bei offenen Rollläden.

- Bleibt sie unter der Grenze, darf die Sonne herein.
- Würde sie die Grenze überschreiten, schließen sich die nötigen Rollläden, bevor die Sonne kommt, und öffnen sich wieder, wenn sie vorbei ist.
- Liegt die Außentemperatur an diesen zwei Tagen im Durchschnitt unter 12 °C, schließt sich kein Rollladen wegen der Sonne.

Die Grenze ist die Einstellung „Maximale Raumtemperatur“. Erhöhe sie, wenn ein Raum zu dunkel ist. Drei Ausnahmen:

- Ohne die Sonne müsste der Raum geheizt werden: Die Grenze steigt auf 25 °C.
- Große Hitze ist angekündigt: Die Grenze sinkt um ein Grad.
- Tauwetter kühlt ([Wärmepumpe](GUIDE_HEAT_PUMP.md)): Die Grenze bleibt 1 °C unter der Kühltemperatur Komfort.

Die Seite **Rollläden** zeigt **Warme Periode**, wenn ein Schutz geplant ist, sonst **Kalte Periode**, und nennt den Grund. Beispiel: „Wohnzimmer würde in der Sonne 26,4 °C erreichen, bei einer Grenze von 25 °C“.

Du kannst die Periode auch fest vorgeben:

- **Immer warm**: Die Rollläden in der Sonne schließen sich.
- **Immer kalt**: Kein Rollladen schließt sich wegen der Sonne.

Die Vorhersage nutzt, was die Integration über jeden Raum gelernt hat, sonst eine Schätzung anhand seiner Fenster. Mit dem Lüften rechnet sie nie. Ohne stündliche Vorhersage zählt nur große Hitze.

Tauwetter sagt dir auch, wann du die Fenster öffnen und wieder schließen sollst: siehe [Die Fenster im richtigen Moment öffnen](DAILY_USE.md#die-fenster-im-richtigen-moment-öffnen). Installiere nicht zusätzlich die Integration „Sommerfrische“: Sie tut dasselbe, für Häuser, die Tauwetter nicht heizt.

## Die Einstellungen

Auf der Seite **Rollläden** oder unter **Konfigurieren**, **Rollläden**: Es sind dieselben Werte.

- **Früheste Öffnungszeit der Wohnräume** und **Früheste Öffnungszeit der Schlafzimmer**: am Anfang 07:30 und 09:00. Ein Rollladen öffnet sich nie vor Sonnenaufgang.
- „Abends schließen: Minuten vor Sonnenuntergang“: am Anfang 30.
- „Maximale Raumtemperatur“: die Grenze für jeden Raum im Sommer, am Anfang 20 °C und immer mindestens Komfort + 2 °C.
- **Anwesenheitssensor** (optional): Abends schließen sich die Rollläden nur, wenn den ganzen Tag niemand erkannt wurde.

## Die Funktionen im Einzelnen

Jede Funktion hat einen Schalter auf der Karte „Funktionen der Rollläden“. Sie wirken nur, wenn **Rollläden steuern** angekreuzt ist.

| Funktion | Was sie tut | Am Anfang |
|---|---|---|
| Morgens öffnen | Öffnet nach Sonnenaufgang, nie vor der eingestellten Uhrzeit | ein |
| Abends schließen | Schließt vor Sonnenuntergang, wenn den ganzen Tag niemand da war | ein |
| Sonnenschutz | Schließt vor der Sonne, wenn der Raum zu warm würde, und öffnet danach wieder | ein |
| Handbedienung hat Vorrang | Lässt einen Rollladen 2 Stunden in Ruhe, nachdem du ihn bewegt hast | ein |
| Abwesenheitsmodus | Hält die nicht angekreuzten Rollläden geschlossen, wenn eine Zone auf Abwesend steht | ein |
| Anwesenheitssensor | Verhindert das Schließen am Abend, wenn jemand da war | ein |
| Alle Rollläden öffnen | Siehe unten | aus |
| Letzten Rollladen schließen | Siehe unten | aus |

Schaltest du **Sonnenschutz** aus, öffnen sich die Rollläden wieder, die die Integration wegen der Sonne geschlossen hatte.

## Zweimal Öffnen, zweimal Schließen

„Morgens öffnen“ öffnet von selbst, zur eingestellten Uhrzeit. „Alle Rollläden öffnen“ wartet auf dich: Wenn du morgens einen Rollladen von Hand öffnest, öffnen sich die anderen auch. In den Schlafzimmern bewegt sich nichts, außer du hast sie ausgewählt.

Genauso schließt „Abends schließen“ von selbst. „Letzten Rollladen schließen“ wartet, bis alle anderen geschlossen sind, und schließt dann den letzten.

Wähle Rollläden, Tage und Uhrzeiten unter **Konfigurieren**, **Rollläden**: bis zu 4 Regeln zum Öffnen und eine zum Schließen. Sie werden nur ausgelöst, wenn ein Mensch einen Rollladen bewegt, nie durch einen Befehl der Integration.

## Abwesenheit

Steht eine Zone auf Abwesend, bleiben die gesteuerten Rollläden geschlossen. Nur die mit Haken bei **Auch bei Abwesenheit öffnen** öffnen und schließen sich weiter. Öffnest du einen Rollladen von Hand, bleibt er 2 Stunden offen und schließt sich dann wieder.

## Schutzregeln

- Ein Rollladen bewegt sich höchstens 12-mal am Tag, mit mindestens 20 Minuten Abstand.
- Ein Rollladen öffnet oder schließt sich immer ganz. Lass Markisen und Raffstores (Außenjalousien) aus: Sie vertragen keinen Wind.
- Steuert schon ein anderes System deine Rollläden, lässt sich **Echtbetrieb der Rollläden** nicht einschalten.
- Eine Warnung nennt die Automatisierungen, die ebenfalls einen gesteuerten Rollladen bewegen. Sie werden nie geändert. Damit sie die Bewegungen der Integration ignorieren, prüfe in ihnen den Zustand „Rollladen in Bewegung“.
