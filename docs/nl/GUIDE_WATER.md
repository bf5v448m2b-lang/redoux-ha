# Handleiding voor verwarming met water

Vloerverwarming of radiatoren met water, van aankoop tot echt aansturen. Elektrische radiatoren: [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

## 1. Wat je nodig hebt

Je hebt Home Assistant 2026.12 of nieuwer nodig. Je apparaten staan er al in, elk in de juiste ruimte.

![Het principe: thermometers en thermostaatkranen geven hun metingen door, de integratie stuurt de kranen en het relais aan](../../custom_components/chauffage_predictif/schemas/nl/principe.svg)

- Een Zigbee-stick, bijvoorbeeld SONOFF ZBDongle-E.
- Een thermometer per kamer, op ongeveer 1,5 m hoogte, uit de buurt van direct zonlicht, ramen en verwarming. Kies liefst een model op AA- of AAA-batterijen, want die zijn er ook oplaadbaar: SONOFF SNZB-02B of SNZB-02DR2 (AAA).
- Een Zigbee-thermostaatkraan per radiator of per groep van de vloerverwarming, bijvoorbeeld SONOFF TRVZB (3 AA-batterijen).
- Een relais, aangesloten in plaats van de kamerthermostaat. In de handleiding van de cv-ketel staat welk type je nodig hebt:

| Thermostaatingang van de cv-ketel | Relais |
|---|---|
| Potentiaalvrij contact, zonder spanning (dat komt het meest voor) | SONOFF MINI-ZBD |
| 230 V | SONOFF ZBMINIR2 (met nuldraad) |

Twijfel je, vraag het dan aan een cv-installateur: een 230 V-relais op een laagspanningsingang maakt de printplaat van de cv-ketel kapot.

Meer details, gasverbruik volgen en valkuilen: [WATER_HARDWARE.md](WATER_HARDWARE.md).

### Veiligheid

Dooi stuurt je verwarming aan. Het vervangt niet de beveiligingen van je installatie: die moeten blijven zitten en ook zonder Home Assistant werken (oververhittingsbeveiliging van de cv-ketel, veiligheidsthermostaat van de vloerverwarming, veiligheidsventiel). Een computer kan vastlopen, een relais kan blijven plakken, een radioverbinding kan wegvallen.

Je installeert en gebruikt deze integratie op eigen verantwoordelijkheid, zonder garantie. Twijfel je over je cv-ketel, vraag dan advies aan een cv-installateur.

- Sluit het relais aan in plaats van de kamerthermostaat, op de ingang die de fabrikant daarvoor heeft gemaakt (potentiaalvrij contact). Nooit op de stroomvoorziening van de cv-ketel.
- Kies een relais dat na een stroomstoring uitgeschakeld blijft (contact open).
- Vloerverwarming: begrens de aanvoertemperatuur van het water op ongeveer 35 °C, op de cv-ketel of met een mengklep. Zet de veiligheidsthermostaat van de vloerverwarming weer in serie met het relais.
- Laat de cv-ketel zelf zijn watertemperatuur en zijn beveiligingen regelen. Zet hem niet met de hand op continu branden zolang Dooi aanstuurt.
- Een pomp die tegen dichte kranen in pompt, slijt en kan heet worden. Er is een bypassventiel nodig, of een radiator zonder thermostaatkraan, behalve als de cv-ketel zijn pomp zelf uitzet.

![De cv-ketel houdt zijn eigen beveiliging; de thermostaat van de vloerverwarming staat in serie met het relais](../../custom_components/chauffage_predictif/schemas/nl/securite.svg)

## 2. Installeren

Voeg bij **Instellingen, Marketplace** de repository toe via een link: `https://github.com/bf5v448m2b-lang/redoux-ha`. De Marketplace kan je vragen een GitHub-account te koppelen. Installeer “Warm Spell (Redoux)” en herstart Home Assistant als daarom wordt gevraagd.

## 3. De vragen beantwoorden

**Instellingen, Apparaten & diensten, Integratie toevoegen**, “Warm Spell (Redoux)”: 15 minuten. Op elk scherm kun je terug, zonder iets kwijt te raken van wat je hebt ingevuld.

Sommige schermen geven alleen uitleg: lees ze en ga verder. Op deze schermen maak je een keuze:

1. “Welkom”: laat **Beginnen met observeren (aanbevolen)** aangevinkt.
2. “Wat je wilt”: vloerverwarming of radiatoren met water. Voor de rolluiken: [SHUTTERS.md](SHUTTERS.md).
3. “Veiligheid: lezen voordat je verdergaat”: lees de tekst en vink het vakje aan.
4. “Cv-ketel”: kies het relais, of **De cv-ketel werkt zelfstandig**. Heeft het relais een interne timer, vink dan **Nooduitschakeling gebruiken** aan.
5. “Thermostaatkranen”: laat de gevonden waarden staan.
6. “Weerdienst”: kies de weersverwachting.
7. “Starttemperaturen”: Comfort, Eco, Afwezig, Vorstbeveiliging.
8. “Gevonden kamers”: vink uit wat je later wilt toevoegen.
9. “Kamer 1 van N” en de volgende: naam, thermometer, thermostaatkranen, ramen.
10. “Je verwarmingszones”: neem **Eén zone voor alle kamers** als de tijden overal gelijk zijn.
11. “Agenda voor uitzonderingen”: **Een agenda “Verwarming” maken voor je uitzonderingen (aanbevolen)**.
12. “Opties”: laat de voorgestelde keuzes staan. Later pas je alles aan op de pagina **Functies**.

![Het ingeschakelde relais sluit zijn contact en de cv-ketel gaat aan](../../custom_components/chauffage_predictif/schemas/nl/chaudiere.svg)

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

Doe dit ter plekke, in een verwarmd huis.

1. Relais uitgeschakeld (contact open), één thermostaatkraan open: de cv-ketel verwarmt niet.
2. Relais ingeschakeld (contact gesloten), één thermostaatkraan open: de cv-ketel start binnen een paar minuten en de leiding naar de kamer wordt warm.
3. Vlak na het verwarmen, met het relais uitgeschakeld en alle thermostaatkranen dicht: draait de pomp na een paar minuten nog, controleer dan of het water ergens doorheen kan (bypass of radiator zonder thermostaatkraan).
4. Haal de stroom van het relais en zet die er weer op: het relais moet uitgeschakeld blijven.
5. Vloerverwarming: de aanvoertemperatuur komt tijdens het verwarmen niet boven de ingestelde grens.
6. Heeft je relais een interne timer? Zet dan de nooduitschakeling van het relais aan (Configureren, Cv-ketel) en stop Home Assistant terwijl er wordt verwarmd. Het relais moet binnen de ingestelde tijd vanzelf uitgaan.

Daarna test je de thermostaatkranen via Configureren, Thermostaatkranen testen. Vink **Ik sta bij de radiatoren en kan ze aanraken** aan, kies de kranen en bevestig. Elke radiator moet binnen 3 minuten warm worden, daarna moet de kraan weer dichtgaan.

![We openen de kraan, die moet binnen 3 minuten verwarmen, daarna zetten we hem terug zoals hij stond](../../custom_components/chauffage_predictif/schemas/nl/essai_tetes.svg)

Controleer daarna 30 minuten lang of er geen kraan vanzelf dichtgaat als de radiator warm is. Doe deze test niet in een koud huis: met een temperatuurcorrectie van −6 °C denkt een kraan van 11 °C dat het 5 °C is, en gaat hij niet meer dicht.

## 7. Overgaan op echt aansturen

Zet eerst je oude systeem uit.

1. **Configureren**, **Ingebruikname**: de test en de 3 dagen worden automatisch gecontroleerd. Vink de rest alleen aan als het klopt.
2. Pagina **Instellingen**: zet **Echt aansturen** aan.

![Vier voorwaarden voordat je Dooi echt laat aansturen](../../custom_components/chauffage_predictif/schemas/nl/mise_en_service.svg)

Het is gelukt als bij “Waar sta je?” staat: “Stap 3 van 3: aansturen”. Wil je terug, zet **Echt aansturen** dan uit. Dooi zet dan de cv-ketel uit en stuurt niets meer: zet je oude verwarming weer aan.

## 8. Als het niet goed gaat

| Wat je ziet | Waarschijnlijke oorzaak | Wat je doet |
|---|---|---|
| “Geen temperatuurmeting” | Batterij van de thermometer bijna leeg | Vervang de batterij. |
| Zone op Vorstbeveiliging | Week niet opgeslagen | **Programma**, **Opslaan**. |
| “Een thermostaatkraan is niet door de test gekomen” | Kraan buiten bereik | Doe de test opnieuw van dichtbij, of bevestig bij **Ingebruikname**. |
| De pomp draait door na het verwarmen | Het water kan nergens heen | Plaats een bypass of een radiator zonder thermostaatkraan. |
| “De verwarming is voor de veiligheid geblokkeerd” | Er is verwarmd zonder dat de temperatuur steeg | Controleer cv-ketel, kranen en thermometers, dan **Deblokkeren**. |
| Koud huis: de kranen gaan niet meer dicht | Te sterke negatieve correctie | Verhoog de temperatuur van Afwezig of maak de correctie kleiner. |

Verder: [DAILY_USE.md](DAILY_USE.md).
