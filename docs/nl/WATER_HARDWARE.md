# Apparaten voor verwarming met water

Je bent aan geen enkel merk gebonden: het gaat om wat een apparaat kan. Zie [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md) voor elektrische radiatoren.

## Wat je nodig hebt

Home Assistant 2026.12 of nieuwer, met een Zigbee-koppeling: **ZHA** of **Zigbee2MQTT**. De apparaten moeten al zijn toegevoegd en in de juiste ruimte staan.

### Altijd nodig

- **Home Assistant** met een Zigbee-stick (bijvoorbeeld SONOFF ZBDongle-E).
- **Een thermometer per kamer**, op ongeveer 1,5 m hoogte, uit de buurt van direct zonlicht, ramen en verwarming.
- **Batterijen**: kies zo veel mogelijk apparaten met AA- of AAA-batterijen.
- Voorbeelden met AAA-batterijen: SONOFF SNZB-02B, SONOFF SNZB-02DR2.
- Je kunt er oplaadbare NiMH-batterijen in doen. Knoopcellen (CR2032, CR2450, CR2477) kun je niet opladen. Met oplaadbare batterijen melden sommige apparaten te vroeg dat de batterij bijna leeg is. De optie Batterijbewaking houdt daar rekening mee.

### Verwarming met water

- **Een Zigbee-thermostaatkraan per radiator of per groep van de vloerverwarming.**
- **Een relais voor de cv-ketel**, aangesloten in plaats van de kamerthermostaat.
- Vloerverwarming: een begrensde aanvoertemperatuur (ongeveer 35 °C) en een veiligheidsthermostaat voor de vloerverwarming.
- Voorbeeld van een thermostaatkraan: SONOFF TRVZB (3 AA-batterijen).
- Hoort op de thermostaatingang van je cv-ketel een potentiaalvrij contact (zonder spanning, dat komt het meest voor)? Dan: SONOFF MINI-ZBD (potentiaalvrij contact, 12 tot 48 V, 1 A).
- Werkt die ingang op 230 V? Dan: SONOFF ZBMINIR2 (10 A, met nuldraad).
- Dit staat in de handleiding van de cv-ketel. Twijfel je, vraag het dan een cv-installateur: een relais van 230 V op een laagspanningsingang maakt de printplaat van de cv-ketel kapot.

### Gasverbruik volgen

- **Een slimme gasmeter Gazpar** van GRDF.
- **De integratie “GrDF Gazpar”**, die je installeert via de Marketplace van Home Assistant, met je GRDF-account.
- De meterstanden komen 2 tot 3 dagen na het verbruik binnen: de laatste dagen zie je later.
- Vul de prijs per kWh in bij Configureren, Opties en meldingen. De bedragen zijn zonder vaste kosten.
- Ook zonder deze functie werkt de verwarming precies hetzelfde.

## Andere onderdelen

- **Thermometer**: minstens één meting per kwartier, op 0,1 °C nauwkeurig of beter. Een aanwezigheidssensor is minder geschikt: die meet niet vaak en de batterij is snel leeg.
- **Weerdienst**: een integratie met voorspellingen per uur, bijvoorbeeld Météo-France. Zonder buitenthermometer komt ook de buitentemperatuur daarvandaan.
- **Buitenthermometer** (optioneel): hier heb je het meeste aan. Hang hem in de schaduw, niet tegen metaal, niet in een dicht zakje en niet achter een rolluik. Een dicht rolluik hindert het radiosignaal: is het signaal 's nachts zwakker, dan komt dat door het rolluik, niet door de kou. Een thermometer op een slechte plek is erger dan geen thermometer.
- **Oplaadbare batterijen**: de batterijbewaking leert hoelang ze echt meegaan. Ze herkent een oplaadbare batterij aan de spanning.
- **Relais met interne timer** (optioneel, ZHA): het relais schakelt vanzelf uit als Home Assistant stopt. Daarvoor is recente firmware nodig. Een te oud relais weigert de timer: je krijgt dan een waarschuwing en kunt hem uitschakelen. Zigbee2MQTT kan deze timer niet aansturen.

## Valkuilen

- **Kranen die vanzelf dichtgaan.** Een thermostaatkraan naast een hete radiator kan denken dat de kamer al warm genoeg is. Een temperatuurcorrectie in de kraan zelf (bijvoorbeeld −6 °C) lost dat op. De test van de thermostaatkranen controleert of de kraan binnen 3 minuten opengaat. Kijk daarna nog 30 minuten: de kraan mag niet vanzelf dichtgaan als de radiator warm is.
- **Negatieve correctie en een koud huis.** Met −6 °C denkt een kraan die 11 °C meet dat het 5 °C is: met de sluittemperatuur van 5 °C gaat hij dan niet meer dicht. In een leeg huis van 11 tot 12 °C kun je de kamers niet meer apart regelen. Houd de temperatuur van Afwezig hoger of de correctie kleiner, en doe de test in een verwarmd huis.
- **Kranen helemaal open of helemaal dicht.** Bij het instellen worden 30 °C om te openen en 5 °C om te sluiten voorgesteld. De temperatuur die een kraan zelf meet, telt niet mee: de hete leiding maakt die meting onbetrouwbaar.
- **Vloerverwarming: begrensde aanvoer.** Begrens de aanvoertemperatuur op ongeveer 35 °C, op de cv-ketel of met een mengklep. Anders kan de dekvloer beschadigd raken. Zet “Echt aansturen” niet eerder aan. Houd een veiligheidsthermostaat voor de vloerverwarming in serie met het relais: het relais vervangt die niet. Een nieuwe vloer moet eerst drogen met alleen de cv-ketel, zonder Dooi, volgens de voorschriften van de fabrikant.
- **Radiatoren.** Je hoeft vooraf niets bijzonders in te stellen.
- **Relais van de cv-ketel.** Dit komt in de plaats van de kamerthermostaat. De interne beveiligingen van de cv-ketel blijven zitten en moeten ook zonder Home Assistant werken. Controleer na een stroomstoring of het relais uitgeschakeld is gebleven.
- **Pomp.** Een pomp die tegen dichte kranen in pompt, slijt. Zorg voor een bypass of een radiator zonder thermostaatkraan.
- **Zigbee-netwerk.** Voeg minstens één apparaat op netstroom toe dat het Zigbee-signaal doorgeeft, bijvoorbeeld een slimme stekker. Is het relais van de cv-ketel het enige, dan hoor je bij een storing ook niets meer van de sensoren die via dat relais verbonden zijn. De signaalsensoren van ZHA staan standaard uit. Zet je ze aan, dan wordt ZHA opnieuw geladen (ongeveer 1 minuut). Ze helpen je om een goede plek voor je apparaten te vinden.
- **Batterijen.** Met een bijna lege batterij meet een thermometer onregelmatig. Batterijbewaking is aan te raden voor thermostaatkranen en thermometers.

## Kranen die zelf regelen, cv-ketel die zelf start

Dit zijn twee keuzes bij het instellen, allebei optioneel.

- **Kranen met doeltemperatuur.** De kraan regelt zelf hoe ver hij opengaat. Hij moet melden of hij verwarmt. Een externe sensor is optioneel: als de kraan die ondersteunt, stuurt de integratie hem de temperatuur van de kamer. Zonder externe sensor leert de integratie het verschil tussen kraan en kamer en corrigeert dat. Bij vloerverwarming is dit af te raden: de dekvloer reageert te traag voor een kraan die zelf regelt.
- **Cv-ketel die zelf start.** De integratie stuurt alleen de kranen aan. Zonder een sensor op de ketel weet ze niet of die heeft gebrand: het leren kan er dan naast zitten en de draaiuren op gas zijn een schatting. Heb je al zo'n sensor in Home Assistant, dan is dat opgelost. De cv-ketel kan tegen dichte kranen in pompen: zorg voor een bypass.
