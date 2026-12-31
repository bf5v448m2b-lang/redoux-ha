# Handleiding voor de lucht-luchtwarmtepomp

Wandunits of vloermodellen (“splitunits”), voor verwarming in de winter en, als je dat wilt, koeling in de zomer. Andere verwarming: [GUIDE_WATER.md](GUIDE_WATER.md), [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

> Dit type verwarming is getest in simulatie, nooit op een echt apparaat. Bekijk de beslissingen van Dooi voordat je je units laat aansturen, en houd een afstandsbediening bij de hand.

## 1. Wat je nodig hebt

Home Assistant 2026.12 of nieuwer, met je apparaten ingedeeld per ruimte.

![Altijd nodig: een Zigbee-stick en een thermometer per kamer; voor de warmtepomp ook units die met Home Assistant zijn verbonden](../../custom_components/chauffage_predictif/schemas/nl/prerequis_pac.svg)

- Units die in Home Assistant als thermostaat te zien zijn. Elk merk is geschikt, als je de units met de integratie van dat merk kunt aanzetten, uitzetten en instellen.
- Een thermometer per kamer, op ongeveer 1,5 m hoogte, uit de buurt van direct zonlicht en de luchtstroom van de unit. De unit zelf meet de lucht vlak onder het plafond: Dooi leert het verschil en past de doeltemperatuur aan.

### Veiligheid

Dooi werkt als een afstandsbediening. De beveiligingen van de warmtepomp blijven in het apparaat zitten en werken ook zonder Home Assistant.

- Valt Home Assistant of internet uit, dan houdt elke unit zijn laatste instelling. Niets zet hem voor je uit.
- Onderhoud, aansluiting en koudemiddel zijn werk voor een vakman.

Je installeert en gebruikt deze integratie op eigen verantwoordelijkheid, zonder garantie.

## 2. De units met Home Assistant verbinden

### Recente Daikin-units: via Onecta

Dit is de gewone weg voor FTXA-C-units (Stylish). Hun ingebouwde wifi laat in de versies die nu bekend zijn (tot 2.6.3) geen directe bediening via je eigen netwerk toe. De commando's gaan via internet.

![De commando's gaan van Dooi naar Home Assistant, dan naar de servers van Daikin en dan naar de units; de status komt langs dezelfde weg terug](../images/nl/pac_liaison.svg)

1. Voeg elke unit toe in de app Onecta. Neem wifi op 2,4 GHz en een wachtwoord zonder speciale tekens.
2. Maak een account op `developer.cloud.daikineurope.com`, met hetzelfde e-mailadres en dezelfde manier van inloggen als in Onecta.
3. Maak op die site een applicatie aan. Omleidingsadres (redirect URI): `https://my.home-assistant.io/redirect/oauth`. Noteer de client-ID en het client secret, en geef ze aan niemand.
4. Installeer “Daikin Onecta”, versie 6 of nieuwer, via de Marketplace van Home Assistant en herstart Home Assistant.
5. **Instellingen, Apparaten & diensten, Integratie toevoegen**, “Daikin Onecta”: vul de client-ID en het client secret in en geef toestemming.

Het is gelukt als je elke unit in Home Assistant ziet en de temperatuur daar kunt wijzigen.

Daikin staat 200 uitwisselingen per dag toe. Met de standaardinstellingen van de integratie gaat ongeveer de helft op aan het uitlezen van de units. Dooi stopt bij 60 commando's en houdt er 10 van over voor open ramen en vorst. Een instelling die je met de afstandsbediening doet, is soms pas na 10 tot 30 minuten te zien.

### Andere units

Sommige oudere Daikin-units en andere merken bedien je rechtstreeks via je eigen netwerk. Dat gaat sneller en werkt ook zonder internet. Probeer de integratie van jouw merk in Home Assistant.

De versie van de wifi, ook wel “firmware”, vind je in Onecta bij de gegevens van de unit. Is de unit verbonden, dan staat de versie ook op de pagina van het apparaat in Home Assistant.

## 3. Andere timers uitzetten

1. Zet de tijdschema's in de app van de fabrikant uit, en ook de timers op elke afstandsbediening (oranje lampje). Dooi ziet die timers niet.
2. Zet Intelligent Eye (de bewegingssensor) uit op elke Daikin-unit. Na 20 minuten zonder beweging verschuift die de temperatuur met 2 °C bij het verwarmen en met 1 of 2 °C bij het koelen, zonder dat aan Home Assistant te melden.
3. Zet de vakantiestand van Onecta uit. Gebruik **Afwezig** in je programma als je weg bent.
4. Vraag je installateur om de functie “voorrangskamer” uit te laten. Staat die aan, dan bepaalt één unit de stand voor alle units.

Units op dezelfde buitenunit verwarmen of koelen allemaal tegelijk. De eerste die aangaat, bepaalt de stand. Daarom zet Dooi alle units uit voordat het van stand wisselt.

![Om van koelen naar verwarmen te gaan, stoppen eerst alle units; daarna gaan de units die nodig zijn aan op verwarmen](../images/nl/pac_un_mode.svg)

Knippert er een lampje op een unit die je in de andere stand hebt aangezet? Dat is geen storing: de unit wacht.

## 4. Installeren en de vragen beantwoorden

Installeer “Warm Spell (Redoux)” zoals in [hoofdstuk 2 van de elektrische handleiding](GUIDE_ELECTRIC.md#2-installeren). Ga daarna naar **Instellingen, Apparaten & diensten, Integratie toevoegen**, “Warm Spell (Redoux)”: 15 minuten.

1. “Welkom”: laat **Beginnen met observeren (aanbevolen)** aangevinkt.
2. “Wat je wilt”: **Lucht-luchtwarmtepomp (splitunits)**.
3. “Veiligheid: lezen voordat je verdergaat”: lees de tekst en vink het vakje aan.
4. “Kamer 1 van N” en de volgende: naam, thermometer, **Units van deze kamer**, ramen.
5. “Buitenunit”: laat het vakje uitgevinkt als al je units op dezelfde buitenunit zijn aangesloten.
6. Laat op de andere schermen de voorgestelde keuzes staan.

Open daarna **Dooi** in de zijbalk en ga naar de pagina **Programma**. Tik op de halve uren voor Comfort en druk op **Opslaan**. Doe je dat niet, dan blijft het huis op Vorstbeveiliging. De eerste keer heb je een beheerdersaccount van Home Assistant nodig.

## 5. Simuleren, testen, aansturen

1. **Configureren**, **Bedrijfsmodus**, vink **Overgaan op simulatie** aan. Dooi noteert 3 dagen lang wat het zou hebben gedaan. Je blijft je units zelf instellen.
2. Bekijk de pagina **Warmtepomp**: de stand, per unit een regel met de reden, de commando's van vandaag en het logboek.
3. **Configureren**, **Units testen**, als het buiten kouder is dan 24 °C en geen enkele unit koelt. Blijf ernaast staan om te voelen of de lucht warm is.
4. **Configureren**, **Ingebruikname**: vink aan dat de timers uitstaan, als dat klopt.
5. Pagina **Instellingen**: zet **Echt aansturen** aan.

![We vragen de unit om te verwarmen, de unit laat zien dat het commando is ontvangen en gaat dan terug naar de vorige stand](../../custom_components/chauffage_predictif/schemas/nl/essai_pac.svg)

Wil je terug, zet **Echt aansturen** dan uit: de units houden hun laatste instelling, wijzigen doe je zelf.

### De afstandsbediening blijft van jou

| Wat jij wijzigt | Wat Dooi doet |
|---|---|
| Uit | De unit blijft uit tot het volgende Comfort, of tot jij hem weer aanzet. |
| Stand | Dooi houdt jouw stand aan en regelt alleen de temperatuur. Het neemt het weer over aan het begin van een afwezigheid, of na 2 uur als kamers door deze stand geen warmte of koelte krijgen. |
| Automatische stand | Na 3 minuten kiest Dooi verwarmen of koelen: de automaat van de fabrikant zou anders zelf van stand wisselen. |
| Temperatuur, hooguit 1 °C verschil | Dooi houdt die aan tot de volgende periode. |
| Temperatuur, meer dan 1 °C verschil | Dooi zet na 3 minuten zijn eigen doeltemperatuur terug. |
| Ventilator | Dooi laat jouw keuze staan. |
| Maximaal vermogen (Powerful) | Dooi wacht tot het klaar is. |

- Via Onecta ziet Dooi jouw instelling overdag met hooguit 10 minuten vertraging, 's nachts 30. De 3 minuten gaan in als Dooi ze ziet. Stuurt Dooi net op dat moment een commando, doe je instelling dan opnieuw.
- Het verschil wordt berekend met de temperatuur die naar de unit is gestuurd. Die zie je in Home Assistant. Ze is vaak hoger dan die van de kamer: de unit meet de lucht vlak onder het plafond.
- Bij elke druk op een knop kan een afstandsbediening al haar instellingen opnieuw sturen. Kijk dus eerst op het scherm.
- **Dooi laten overnemen**, op de pagina **Warmtepomp**, wist al jouw keuzes.
- **Hervatten bij Comfort** staat in het begin aan. Zet je dit uit, dan wacht de unit tot jij hem weer aanzet. Na 24 uur krijg je een herinnering als de kamer verwarming nodig heeft.
- **Aangestuurde units**: zet de schakelaar van een unit uit en Dooi stuurt er niets meer naartoe, ook niet als het erg koud is.
- **Stille ventilator** kiest tussen 22:00 en 7:00 de stilste snelheid. Een snelheid die jij hebt gekozen, blijft staan.
- Is het in een kamer kouder dan 8 °C, dan gaat een aangestuurde unit altijd verwarmen, wat er ook is ingesteld.

## 6. Winter en zomer

### In de winter

Elke unit begint te verwarmen vóór de gewenste tijd en houdt daarna de doeltemperatuur vast op lager vermogen. Hij stopt als de kamer 1 °C boven het doel komt. Tijdens het ontdooien komt er een paar minuten geen warme lucht: dat is normaal.

### In de zomer

Het koelen staat in het begin uit. Zet het aan op de pagina **Functies** en stel dan Comfort en Eco in op de pagina **Warmtepomp** (in het begin 26 en 28 °C). Hetzelfde weekrooster geldt het hele jaar: Comfort betekent 's zomers koel. Staat er een afwezigheid in de agenda, dan draait er niets.

Zet je het koelen liever zelf aan? Zet **Automatische start** uit: Dooi houdt dan de temperatuur vast van de units die je met de afstandsbediening aanzet.

Lucht niet terwijl er wordt gekoeld. De FTXA-C merkt niet dat er een raam openstaat. Heb je bij de kamer een raamcontact opgegeven, dan stopt de unit na 2 minuten en gaat hij weer aan als het raam dicht is. Zonder raamcontact waarschuwt Dooi je als de kamer niet meer afkoelt.

Stuurt Dooi ook je [rolluiken](SHUTTERS.md) aan, dan sluit het die voordat het gaat koelen.

Laat je de functie uit? Dan regel je het koelen helemaal zelf, ook de temperatuur. Dooi zet het alleen uit als een kamer bij fris weer verwarming nodig heeft.

### Daartussenin

Tussen verwarmen en koelen wacht Dooi 6 uur. Is er 's ochtends verwarmd, dan kan het koelen dus tot de avond duren: sluit de rolluiken of lucht. Is het gemiddelde dat voor 24 uur wordt verwacht lager dan 10 °C, dan koelt Dooi niet, ook niet in een kamer in de zon. De verwarming wacht dan niet.

## 7. De beperkingen

- Tot nu toe is er niets op een echt apparaat getest. Het huismodel in de tests is eenvoudig.
- Via Onecta hangt een commando af van internet en van de servers van Daikin. Bij een open raam stopt de unit niet meteen.
- Een buitenunit met meerdere binnenunits kan niet op heel laag vermogen draaien. In het voor- en najaar gaat hij soms kort aan en weer uit. Dooi zet alleen de kamers aan die erom vragen.
- De warmtesensor van de FTXA vindt warme en koude plekken in de kamer. De unit gebruikt hem om de lucht te richten. Onecta geeft die kaart niet door, en Dooi laat de luchtstroom met rust.
- Een kamer zonder temperatuurmeting wordt niet gekoeld. In de winter regelt de unit daar zelf de verwarming.

| Wat je ziet | Waarschijnlijke oorzaak | Wat je doet |
|---|---|---|
| Knipperend lampje, geen lucht | Een andere unit draait in de andere stand | Zet ze in dezelfde stand. |
| “Een unit volgt de commando's niet” | Verbinding of een timer van de fabrikant | Probeer de afstandsbediening. Controleer daarna de verbinding en de timers. |
| “Een unit is al meer dan een uur onbereikbaar” | Wifi, stroom of servers van de fabrikant | Controleer Onecta, daarna de wifi. |
| “Maximumaantal commando's voor vandaag bereikt” | Een ander programma wijzigt de instellingen | Zet dat uit. Om middernacht gaat alles weer verder. |

Verder: [DAILY_USE.md](DAILY_USE.md).
