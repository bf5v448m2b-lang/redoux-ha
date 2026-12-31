# Handleiding voor elektrische radiatoren

Een relais per radiator, van aankoop tot echt aansturen. Verwarming met water (vloerverwarming, cv-ketel): [GUIDE_WATER.md](GUIDE_WATER.md). Lucht-luchtwarmtepomp: [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md).

## 1. Wat je nodig hebt

Home Assistant 2026.12 of nieuwer, met je apparaten ingedeeld per ruimte.

![Altijd nodig: een Zigbee-stick en een thermometer per kamer; voor de radiatoren ook een Zigbee-relais per radiator](../../custom_components/chauffage_predictif/schemas/nl/prerequis_electrique.svg)

- Een Zigbee-stick, bijvoorbeeld SONOFF ZBDongle-E.
- Een thermometer per kamer, op ongeveer 1,5 m hoogte, uit de buurt van direct zonlicht, ramen en radiator. Kies liefst een model op AA- of AAA-batterijen, want die zijn er ook oplaadbaar: SONOFF SNZB-02B of SNZB-02DR2 (AAA).
- Een Zigbee-relais per radiator, gekozen op vermogen:

| Radiator | Relais |
|---|---|
| Tot 1500 W | SONOFF ZBMINIR2 (10 A, met nuldraad) |
| Tot 2500 W | SONOFF MINI-ZB1GS (16 A) |
| Met stekker in het stopcontact | slimme stekker SONOFF S60ZBTPF (16 A, Frans type) |

Een radiator verwarmt uren achter elkaar: neem het ruim. Een model van 2000 W trekt 8,7 A. Gebruik geen stekkerdoos en geen verlengsnoer.

### Veiligheid

Dooi stuurt je verwarming aan. Het vervangt niet de beveiligingen van je installatie: die moeten blijven zitten en ook zonder Home Assistant werken (oververhittingsbeveiliging van de radiator). Een computer kan vastlopen, een relais kan blijven plakken, een radioverbinding kan wegvallen.

Je installeert en gebruikt deze integratie op eigen verantwoordelijkheid, zonder garantie. Twijfel je over je installatie, vraag dan advies aan een elektricien.

- Zet de thermostaat van elke radiator op een vaste temperatuur boven je Comfort-temperatuur, bijvoorbeeld 23 °C. Het relais regelt de verwarming. Blijft het relais plakken, dan schakelt de thermostaat van de radiator uit bij 23 °C.
- Het relais moet de stroom van de radiator ruim aankunnen: ga niet boven 80 % van de stroom die op het relais staat. Stroom = vermogen ÷ 230.
- Na een stroomstoring moet het relais uitgeschakeld blijven. Stel dat zo in Home Assistant in (gedrag bij inschakelen van de stroom: uit).
- De aansluiting op 230 V moet voldoen aan de installatienorm van je land (in Frankrijk: NF C 15-100). Laat dit door een elektricien doen als je er niet voor bent opgeleid.

![Het relais schakelt de radiator aan of uit; de thermostaat van de radiator, op een vaste temperatuur, blijft de beveiliging](../../custom_components/chauffage_predictif/schemas/nl/securite_electrique.svg)

## 2. Installeren

Voeg bij **Instellingen, Marketplace** de repository toe via een link: `https://github.com/bf5v448m2b-lang/redoux-ha`. De Marketplace kan je vragen een GitHub-account te koppelen. Installeer “Warm Spell (Redoux)” en herstart Home Assistant als daarom wordt gevraagd.

## 3. De vragen beantwoorden

**Instellingen, Apparaten & diensten, Integratie toevoegen**, “Warm Spell (Redoux)”: 15 minuten. Op elk scherm kun je terug, zonder iets kwijt te raken van wat je hebt ingevuld.

![De thermometers geven hun metingen door aan de integratie, die de relais van de radiatoren aanstuurt](../../custom_components/chauffage_predictif/schemas/nl/principe_electrique.svg)

Sommige schermen geven alleen uitleg: lees ze en ga verder. Op deze schermen maak je een keuze:

1. “Welkom”: laat **Beginnen met observeren (aanbevolen)** aangevinkt.
2. “Wat je wilt”: elektrische radiatoren. Voor de rolluiken: [SHUTTERS.md](SHUTTERS.md).
3. “Veiligheid: lezen voordat je verdergaat”: lees de tekst en vink het vakje aan.
4. “Weerdienst”: kies de weersverwachting.
5. “Starttemperaturen”: Comfort, Eco, Afwezig, Vorstbeveiliging.
6. “Gevonden kamers”: vink uit wat je later wilt toevoegen.
7. “Kamer 1 van N” en de volgende: naam, thermometer, **Relais van de radiatoren in deze kamer**, ramen.
8. “Je verwarmingszones”: neem **Eén zone voor alle kamers** als de tijden overal gelijk zijn.
9. “Agenda voor uitzonderingen”: **Een agenda “Verwarming” maken voor je uitzonderingen (aanbevolen)**.
10. “Opties”: laat de voorgestelde keuzes staan. Later pas je alles aan op de pagina **Functies**.

Het is gelukt als **Dooi** in de zijbalk staat.

## 4. De week instellen

1. Open **Dooi** in de zijbalk en ga naar de pagina **Programma**. Er staat al een voorgestelde week.
2. Tik op de halve uren waarop je het warm wilt hebben, of veeg eroverheen. Oranje: Comfort. De rest: Eco.
3. Druk op **Opslaan**. Doe je dat niet, dan blijft het huis op Vorstbeveiliging. De eerste keer heb je een beheerdersaccount van Home Assistant nodig.

Het is gelukt als “Waar sta je?” op de pagina **Start** niet meer vraagt om de week op te slaan.

## 5. Laat 3 dagen simuleren

De integratie berekent alles, maar zet niets aan of uit. Je huidige verwarming blijft gewoon werken.

Open op de pagina van de integratie **Configureren**, dan **Bedrijfsmodus**, en vink **Overgaan op simulatie** aan.

![Stap 2 van 3: simuleren zonder iets aan te sturen](../../custom_components/chauffage_predictif/schemas/nl/trois_temps_simulation.svg)

“Waar sta je?” toont hoelang het nog duurt. Op de pagina **Kamers** legt “Waarom?” elke beslissing uit. Lijkt een beslissing onzinnig, controleer dan eerst de thermometer.

## 6. De tests doen

1. Relais uitgeschakeld: de radiator blijft koud.
2. Relais ingeschakeld: de radiator wordt binnen een paar minuten warm.
3. Haal de stroom van het relais en zet die er weer op: het relais moet uitgeschakeld blijven.
4. Raak na een uur verwarmen het relais of de tussenstekker aan: ze mogen hooguit lauw zijn. Zijn ze heet, zet dan alles uit en neem een zwaarder relais.

Daarna test je de radiatoren via Configureren, Radiatoren testen. Vink **Ik sta bij de radiatoren en kan ze aanraken** aan, kies de radiatoren en bevestig. Elke radiator moet binnen 3 minuten warm worden en daarna uitgaan.

![We zetten de radiator aan: het relais moet binnen 3 minuten reageren, daarna zetten we het terug zoals het stond](../../custom_components/chauffage_predictif/schemas/nl/essai_radiateurs.svg)

## 7. Overgaan op echt aansturen

Zet eerst je oude systeem uit.

1. **Configureren**, **Ingebruikname**: de test en de 3 dagen worden automatisch gecontroleerd. Vink het vakje van de relais alleen aan als ze geplaatst en getest zijn.
2. Pagina **Instellingen**: zet **Echt aansturen** aan.

![Drie voorwaarden voordat je Dooi echt laat aansturen](../../custom_components/chauffage_predictif/schemas/nl/mise_en_service_electrique.svg)

Het is gelukt als bij “Waar sta je?” staat: “Stap 3 van 3: aansturen”. Wil je terug, zet **Echt aansturen** dan uit. Dooi zet dan je radiatoren uit en stuurt niets meer: zet je oude verwarming weer aan, anders wordt het huis niet meer verwarmd.

## 8. Als het niet goed gaat

| Wat je ziet | Waarschijnlijke oorzaak | Wat je doet |
|---|---|---|
| “Geen temperatuurmeting” | Batterij van de thermometer bijna leeg | Vervang de batterij. |
| Zone op Vorstbeveiliging | Week niet opgeslagen | **Programma**, **Opslaan**. |
| “Een radiator is niet door de test gekomen” | Relais onbereikbaar | Doe de test opnieuw, of bevestig bij **Ingebruikname**. |
| “De radiatoren zijn voor de veiligheid uitgezet” | De integratie is uitgeschakeld | Zet de integratie weer aan bij **Instellingen, Apparaten & diensten**. |

Slaat de automatische zekering vaak uit? Lees over vermogensbegrenzing in [PRESENCE.md](PRESENCE.md).

Verder: [DAILY_USE.md](DAILY_USE.md).
