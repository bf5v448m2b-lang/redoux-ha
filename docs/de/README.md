# Tauwetter (Redoux) für Home Assistant: vorausschauende Heizungssteuerung für jeden Raum, Rollladensteuerung als Hitzeschutz

[English](../../README.md) · [Français](../../README.fr.md) · **Deutsch** · [Nederlands](../nl/README.md) · [Italiano](../it/README.md) · [Español](../es/README.md) · [Polski](../pl/README.md)

<img src="../../custom_components/chauffage_predictif/brand/icon.png" width="160" alt="Ein Haus: auf der Sommerseite geschlossener Rollladen in der Sonne, auf der Winterseite schmelzender Schnee und ein erleuchtetes Fenster">

**Im Winter zur gewünschten Zeit angenehm warm, im Sommer vor Überhitzung geschützt.**

Bei Tauwetter wird es mitten im Winter wieder wärmer. Bei dir zu Hause kommt es genau dann, wenn du es willst.

Du sagst, wann es warm sein soll. Tauwetter lernt, wie sich jeder Raum aufheizt und abkühlt, beachtet die Wettervorhersage und schaltet die Heizung genau rechtzeitig ein. So heizt es nicht früher als nötig, der Umwelt und deiner Rechnung zuliebe.

- **Vorausplanung.** Bei großer Kälte beginnt das Heizen früher, später, wenn die Sonne helfen wird. Es endet vorzeitig, wenn die schon gespeicherte Wärme reicht.
- **Lernen.** Für jeden Raum misst die Integration, wie schnell er warm wird, wie lange die Heizung zum Reagieren braucht, wie viel Wärme er je nach Außentemperatur verliert und wie viel Sonne er bekommt. Sie startet mit Durchschnittswerten und wird im Lauf der Wochen genauer.
- **Kalender.** Die gewohnte Woche jeder Zone (Komfort oder Eco) stellst du in einem Wochenplan ein, Ausnahmen wie Urlaub in einem Kalender von Home Assistant.
- **Rollläden (optional).** Die Integration liest ihre Position, um zu wissen, wie viel Sonne hereinkommt. Sie kann sie auch steuern: morgens öffnen, abends schließen. Wenn ein Raum zu warm würde, schließt sie seine Rollläden, bevor die Sonne kommt, und öffnet sie wieder, wenn sie vorbei ist.
- **Überwachung.** Jedes Mal, wenn geheizt wird, muss die Temperatur steigen. Sonst stoppt Tauwetter das Heizen und benachrichtigt dich.

Am Anfang wird nichts gesteuert: Die Integration beobachtet und notiert, was sie getan hätte. Den Echtbetrieb schaltest du später ein, wenn dir ihre Entscheidungen richtig erscheinen.

**Neu in 0.5.0**

- **Sieben Sprachen**: Französisch, Englisch, Deutsch, Niederländisch, Italienisch, Spanisch und Polnisch.
- **Lüften.** Im Sommer sagt dir abends eine Vorhersage, wann du die Fenster öffnen und wann du sie wieder schließen sollst.
- **Seiten je nach Jahreszeit**: im Winter die Heizung, im Sommer der Hitzeschutz.

**Beta-Version.** Prüfe die Entscheidungen in der Simulation, bevor du Tauwetter deine Heizung anvertraust.

![Von den Geräten zum Echtbetrieb in sieben Schritten](../images/de/parcours.svg)

## Welche Anleitung du brauchst

Du brauchst Home Assistant 2026.12 oder neuer, einen Zigbee-Stick und ein Thermometer pro Raum. Du installierst die Integration über den Marketplace von Home Assistant und richtest sie in der Oberfläche ein. Dateien musst du nicht bearbeiten.

| Deine Heizung | Anleitung |
|---|---|
| Fußbodenheizung oder Heizkörper mit Warmwasser und Heizkessel | [GUIDE_WATER.md](GUIDE_WATER.md) |
| Elektroheizkörper | [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md) |
| Luft-Luft-Wärmepumpe (Split-Klimageräte), nur in der Simulation getestet | [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md) |

Danach: [DAILY_USE.md](DAILY_USE.md) für den Alltag, [SHUTTERS.md](SHUTTERS.md) für die Rollläden, [PRESENCE.md](PRESENCE.md) für Anwesenheit und Lastabwurf, [WATER_HARDWARE.md](WATER_HARDWARE.md) für die Geräte der Warmwasserheizung im Detail, [HOW_IT_WORKS.md](HOW_IT_WORKS.md) und [WHY.md](WHY.md) zum Verstehen.

## Installieren

[![Dieses Repository im Marketplace deines Home Assistant öffnen](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=bf5v448m2b-lang&repository=redoux-ha&category=integration)

1. Füge unter **Einstellungen, Marketplace** das Repository über einen Link hinzu: `https://github.com/bf5v448m2b-lang/redoux-ha`.
2. Installiere „Warm Spell (Redoux)“ und starte neu, wenn Home Assistant es verlangt.
3. Füge die Integration unter **Einstellungen, Geräte & Dienste** hinzu.

## Sicherheit

Die Integration steuert deine Heizung. Ein Computer kann abstürzen, ein Relais kann kleben bleiben, eine Funkverbindung kann ausfallen: Die Sicherheitseinrichtungen deiner Anlage müssen eingebaut bleiben und ohne Home Assistant funktionieren.

Lies vor dem Echtbetrieb den Abschnitt „Sicherheit“ in deiner Anleitung und mach die Tests: [Warmwasserheizung](GUIDE_WATER.md#sicherheit), [Elektroheizkörper](GUIDE_ELECTRIC.md#sicherheit) oder [Wärmepumpe](GUIDE_HEAT_PUMP.md#sicherheit). Du installierst und nutzt diese Integration auf eigene Verantwortung, ohne Gewähr.

## Hilfe von Claude (optional)

Mit einem Claude-Konto kannst du eine Hilfe bei Störungen und eine 30-tägige Begleitung hinzufügen, beide nur mit Lesezugriff: [VOLET_CLAUDE.md](../VOLET_CLAUDE.md), [DIAGNOSTIC_1ER_MOIS.md](../DIAGNOSTIC_1ER_MOIS.md) (auf Französisch). Für die Heizung brauchst du nie ein Claude-Konto.

## Häufige Fragen

**Wie wird es zur gewünschten Zeit warm, ohne dass zu früh geheizt wird?**
Tauwetter misst, wie schnell jeder Raum warm wird, liest die Wettervorhersage und berechnet die Startzeit. Du stellst nur ein, wann es warm sein soll.

**Was ist der Unterschied zu einem programmierbaren Thermostat?**
Ein programmierbares Thermostat startet immer zur selben Uhrzeit. Tauwetter startet bei großer Kälte früher und später, wenn die Sonne helfen wird. Es hört vorzeitig auf, wenn die gespeicherte Wärme reicht.

**Mit welchen Heizungen funktioniert es?**
Mit Fußbodenheizung, Heizkörpern mit Warmwasser, Elektroheizkörpern und Luft-Luft-Wärmepumpen.

**Kann ich es ohne Risiko ausprobieren?**
Ja. Am Anfang beobachtet Tauwetter nur und notiert, was es getan hätte. Ohne deine Zustimmung wird nichts gesteuert.

**Brauche ich ein Konto oder einen Onlinedienst?**
Nein. Alles wird bei dir zu Hause berechnet, in Home Assistant.

## Repository

`custom_components/chauffage_predictif/`: die Integration. `suivi/` und `outils/`: die Hilfe von Claude und die Werkzeuge. `tests/`, `tests_ha/`: die Tests. `docs/`: die Dokumentation, darunter [die Arbeitsweise](../METHODE.md) (auf Französisch).

## Lizenz

[MIT](../../LICENSE): Du darfst es frei nutzen, ändern und weitergeben.
