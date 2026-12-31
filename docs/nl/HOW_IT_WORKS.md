# Hoe Dooi beslissingen neemt

Deze pagina is voor wie nieuwsgierig is. Je hoeft hier niets in te stellen.

De integratie beslist wanneer de verwarming aangaat, zodat het op de gevraagde tijd de gevraagde temperatuur is, met zo weinig mogelijk energie. Alles wat van je huis afhangt, komt uit de gegevens die je bij het instellen hebt ingevuld. Klopt een invoer niet, dan wordt die geweigerd met een duidelijke melding, of je ziet het in de waarschuwingen van Home Assistant.

> **Verwarming met water**
>
> De integratie stuurt een relais voor de cv-ketel aan, en thermostaatkranen die ze als gewone kranen gebruikt. Alles over gas, de cv-ketel en de thermostaatkranen geldt alleen voor dit type.

> **Elektrische radiatoren**
>
> De integratie stuurt één relais per radiator aan. Er is geen cv-ketel en geen thermostaatkraan. Ze maakt per relais een thermostaat: een hoge doeltemperatuur zet het relais aan, een lage zet het uit. Bij een doeltemperatuur daartussenin volgt het relais de thermometer in de kamer; zonder meting blijft het uit. Deze thermostaten luisteren alleen als **Echt aansturen** en **Hoofdschakelaar verwarming** aanstaan, en tijdens de radiatortest. Anders weigeren ze commando's en tonen ze de stand van het relais.

> **Lucht-luchtwarmtepomp**
>
> De berekening bepaalt wanneer en tot hoeveel graden elke kamer wordt verwarmd. Dooi zet dat om in commando's voor de units, die zelf hun vermogen regelen. Units op dezelfde buitenunit verwarmen allemaal of koelen allemaal. De afstandsbediening gaat voor ([GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md)). Alleen getest in simulatie.

## De vier rollen

| Rol | Wat die doet |
|---|---|
| Agenda | Leest het rooster en de uitzonderingen, en maakt per zone het schema voor de komende 48 uur |
| Verzamelen | Haalt elke 5 minuten de weersverwachting, de zon en de vochtigheid op |
| Leren | Past het warmtemodel van elke kamer aan |
| Regelaar | Beslist bij elke ronde: starten, stoppen, voorverwarmen |

Daarnaast is er een bewaker die waarschuwt, maar niets aanstuurt. De berekeningen lopen een voor een, in een vaste volgorde, en houden Home Assistant nooit op.

## Het type verwarming

Bij het instellen kies je het type verwarming. Dat bepaalt de startwaarden, niet de manier van beslissen. Zodra er een paar keer is verwarmd, vervangt het model ze door metingen.

- **Vloerverwarming**: heel traag. Het wordt 0,3 tot 0,5 °C per uur warmer en de dekvloer geeft na het stoppen nog warmte af. Voorverwarmen duurt uren.
- **Radiatoren**: reageren snel, na een paar minuten tot een uur, en het wordt 1 tot 2 °C per uur warmer. Elektrische radiatoren tellen als radiatoren.

![Vloerverwarming reageert pas na enkele uren, een radiator binnen een uur](../../custom_components/chauffage_predictif/schemas/nl/emetteurs.svg)

## Doeltemperaturen en agenda

De gewone week stel je in met het rooster op de pagina **Programma**. De integratie schrijft die week in een eigen lokale agenda, die ze maakt als je voor het eerst opslaat. In de agenda met je uitzonderingen leest ze alleen, ze schrijft er nooit in.

Elke zone volgt het rooster en de uitzonderingen samen. Comfort gaat voor Eco. Afwezig en Vorstbeveiliging gaan daar weer boven; gelden ze allebei, dan wint de laagste doeltemperatuur. Afspraken die Dooi niet herkent, tellen niet mee. Lukt het lezen van een agenda niet, dan blijft het vorige schema hooguit 24 uur gelden. Reageert maar één van de twee, dan wordt die gewoon gelezen en meldt een waarschuwing dat de andere ontbreekt.

Is er voor een moment helemaal geen doeltemperatuur, bijvoorbeeld omdat het rooster nooit is opgeslagen, dan geldt Vorstbeveiliging en krijg je een waarschuwing.

![Het rooster, de agenda met uitzonderingen en het resultaat](../../custom_components/chauffage_predictif/schemas/nl/semaine.svg)

## Het voorverwarmen

Om op de gevraagde tijd de Comfort-temperatuur te halen, berekent de integratie:

    duur = verschil / (opwarmsnelheid + verwachte zon) + reactietijd

Ze zoekt de kortste duur waarmee het op tijd warm is. Zo start de verwarming niet te laat en ook niet onnodig vroeg. Verwarmen duurt altijd minstens zo lang als de geleerde reactietijd: in het eerste uur zie je nog geen effect.

Het voorverwarmen mikt op de doeltemperatuur min een marge, standaard 0,5 °C. Een ruimere marge bespaart energie, maar dan is het aan het begin van Comfort iets koeler. Je stelt die marge in bij de geavanceerde instellingen van **Configureren**.

De verwarming stopt vóór het einde van Comfort, precies de geleerde reactietijd eerder: de opgeslagen warmte houdt de kamer tot het einde op temperatuur. Er wordt niets verwarmd voor de volgende periode.

![De verwarming start vóór de Comfort-tijd en stopt voor het einde](../../custom_components/chauffage_predictif/schemas/nl/prechauffe.svg)

## De zon

Voor elke kamer schat de integratie hoeveel zon er de komende 24 uur komt. Ze gebruikt daarvoor de weersverwachting, de bewolking, de ramen en de stand van de rolluiken. Met veel zon warmt de kamer sneller op, dus start de verwarming later. Brengt de zon de kamer binnen een half uur vanzelf op temperatuur, dan gaat er niets aan. Dat wachten heeft een grens: wordt de kamer niet warmer zoals verwacht, dan start de verwarming.

## Kleine kamers en open ruimtes

Is een kamer open naar een andere, dan mag ze meer afwijken zolang die andere kamer op temperatuur is. Het relais gaat alleen aan als minstens één kamer warmte vraagt.

> **Verwarming met water**
>
> Met de optie “Kleine kamer: de cv-ketel nooit alleen voor deze kamer inschakelen” wordt bijvoorbeeld een keuken tegelijk met een andere kamer verwarmd, of vlak voor de berekende start van die kamer.

## Het leren

Het leren past per kamer een aantal waarden aan, nooit de code. Dooi meet het warmteverlies, de warmte die binnen ontstaat, de zonnewinst via het glas, de opwarmsnelheid en de reactietijd.

- Het vergeet langzaam: na ongeveer een maand telt een meting nog maar half mee.
- Het laat verstoorde metingen weg: open raam, restwarmte, weinig verschil tussen binnen en buiten, snel stijgende vochtigheid, een sprong na het vervangen van een batterij.
- Het gebruikt de gemeten traagheid al vanaf de eerste meting, samen met de startwaarden.
- Het raadt niets: is de stand van een rolluik onbekend, dan telt die niet mee.

Bij een storing of een handmatige test pauzeer je het leren met de schakelaar **Verstoorde metingen**. Een waarschuwing herinnert je eraan om het op het juiste moment te hervatten.

![Bij een storing of een handmatige test pauzeer je het leren](../../custom_components/chauffage_predictif/schemas/nl/pause_apprentissage.svg)

### Het model met twee warmtevoorraden

Elke kamer heeft ook een nauwkeurig model. Dat maakt onderscheid tussen de lucht, die snel reageert, en het afgiftesysteem (de vloer of de radiator), dat traag reageert. Het simuleert honderden combinaties van vermogen, tijdconstante en reactietijd. Elke combinatie krijgt een score: hoe goed voorspelt ze de volgende temperatuur?

Het nauwkeurige model neemt het pas over van het eenvoudige model als:

- er 7 leerdagen voorbij zijn (instelbaar van 1 tot 60);
- de mediane afwijking over de laatste drie streeftijden hooguit 45 minuten is (20 bij radiatoren), en kleiner dan die van het eenvoudige model.

Wordt het minder nauwkeurig, dan neemt het eenvoudige model het weer over. In beide gevallen krijg je een melding. Het nauwkeurige model bepaalt alleen de starttijd, en die wijkt hooguit 2 uur af van het eenvoudige model (1 uur bij radiatoren). Het stoppen en de beveiligingen blijven die van het eenvoudige model.

> **Verwarming met water**
>
> Hebben de thermostaatkranen een eigen instelling voor temperatuurcorrectie, dan kan de integratie die correctie leren. Na elke Comfort-periode vergelijkt ze de temperatuur die de kraan meet met die van de thermometer. De voorwaarden zijn streng: de kamer is op 2 van de laatste 3 dagen verwarmd, de metingen zijn recent, de kamer zit dicht bij haar doeltemperatuur en de ramen zijn dicht. Vanaf 3 metingen vervangt de geleerde correctie de vaste. Bij observeren en bij simulatie wordt er niets verstuurd: de waarde staat op de pagina **Kamers**.

## Startwaarden

Instellingen met een getal krijgen in het begin een aanbevolen waarde. Voorbeelden: minimumduur van een cyclus 15 minuten, wachten op de zon 45 minuten, tests maximaal 6 uur. Een lagere waarde mag, maar dan zie je dat op de pagina **Start** en in een waarschuwing. De verwarming werkt gewoon door.

## De beveiligingen

- **Verwarming zonder effect**: wordt een zone lang verwarmd zonder dat het warmer wordt, dan telt dat als een fout. Na drie fouten wordt de verwarming geblokkeerd en krijg je een melding. Wordt het wel genoeg warmer, dan vervallen de fouten.
- **Thermometer zonder signaal**: komt er 120 minuten geen meting, dan rekent Dooi niet meer op die thermometer. Een defecte buitenthermometer wordt vervangen door de weerdienst.
- **Ander verwarmingssysteem**: stuurt dat systeem echt aan, dan blijven observeren en simuleren mogelijk, maar wordt “Echt aansturen” geweigerd. Duikt het op terwijl “Echt aansturen” aanstaat, dan gaat die schakelaar uit en legt een waarschuwing uit waarom.
- **De integratie stopt**: is ze uitgeschakeld, verwijderd of kan ze niet starten terwijl “Echt aansturen” aanstaat, dan zet ze de relais uit en meldt dat. Bij gewoon opnieuw laden gaat er niets uit. Bij simulatie zet ze niets uit: de relais horen bij je andere verwarming.
- **Radiocommando's**: die worden gespreid om het Zigbee-netwerk te ontlasten. Een relais uitschakelen gebeurt altijd meteen.
- **Ingebruikname**: “Echt aansturen” kan pas als de hele lijst klaar is. De test en de 3 dagen simulatie worden automatisch gecontroleerd. De rest vink je zelf aan.

![Na meerdere keren verwarmen zonder effect blokkeert de verwarming tot je op Deblokkeren drukt](../../custom_components/chauffage_predictif/schemas/nl/chauffe_sans_effet.svg)

> **Verwarming met water**
>
> Het relais gaat nooit aan voordat een thermostaatkraan heeft gemeld dat hij open is. De integratie leest de werkelijke status van de kraan, de getoonde doeltemperatuur is niet genoeg. Bij het stoppen gaat eerst het relais uit, dan gaan de kranen dicht. Zo pompt de pomp niet tegen dichte kranen in. Staat “Echt aansturen” aan, dan gaat een relais dat met de hand is ingeschakeld zonder warmtevraag na 5 minuten uit; bij simulatie krijg je alleen een melding. Zet je “Echt aansturen” uit, dan gaat het relais uit. Werkt de cv-ketel zelfstandig, dan krijgt elke thermostaatkraan één keer de Eco-temperatuur. Met de nooduitschakeling (optioneel) schakelt het relais vanzelf uit als Home Assistant stopt.

> **Lucht-luchtwarmtepomp**
>
> Is het in een kamer kouder dan 8 °C, dan gaat een aangestuurde unit weer verwarmen. Het aantal commando's per dag is beperkt. Stopt Home Assistant, dan houdt elke unit zijn laatste instelling.

> **Elektrische radiatoren**
>
> Bij het starten wordt er niets aangestuurd: de doeltemperatuur past zich aan de werkelijke stand van het relais aan. Wordt de integratie uitgeschakeld terwijl “Echt aansturen” aanstaat, dan gaan de ingeschakelde relais uit. Zet je **Echt aansturen** of **Hoofdschakelaar verwarming** uit, dan gaan de relais uit en worden ze daarna niet meer aangestuurd: een andere verwarming kan ze gebruiken.

## De optionele functies

Je zet ze een voor een aan op de pagina **Functies**. Zet je een functie uit, dan verdwijnt alleen de optie: geleerde gegevens, metingen en geschiedenis blijven bewaard.

- **Aanwezigheid**: is er iemand thuis, dan gaat de zone op Comfort tot 14:00, of tot de avond ([PRESENCE.md](PRESENCE.md)). Met **Tijdelijk Comfort** doe je dat zelf wanneer je wilt.
- **Vermogensbegrenzing** (elektrische radiatoren): verbruikt het huis te veel, dan wachten de minst koude kamers.
- **Koeling** (warmtepomp): volgt hetzelfde weekrooster; Comfort betekent 's zomers koel.
- **Vochtigheid**: herkent koken, douchen, luchten en aanwezigheid. Zo laat Dooi verstoorde metingen weg en wordt er niet voor niets verwarmd.
- **Rolluiken**: gelezen voor de zon, en aangestuurd als je dat wilt ([SHUTTERS.md](SHUTTERS.md)).
- **Batterijen en signaal**: volgt de spanning, herkent het type batterij, leert hoelang ze echt meegaat en waarschuwt voordat een apparaat uitvalt. Je ziet ook hoe goed het Zigbee-signaal van elk apparaat is. RSSI: goed vanaf −65 dBm, redelijk bij −75, zwak bij −85. Zonder RSSI, LQI: goed vanaf 150, redelijk bij 100, zwak bij 50.
- **Tests als je afwezig bent**: korte tests op Comfort of Eco, op tijden waarop de zone volgens de agenda op Afwezig of Vorstbeveiliging staat, of waarop er geen afspraak is. Nooit tijdens een gepland Comfort of Eco. Hooguit 6 uur per test en 2 tests per zone per dag, binnen een maximumaantal uren.

> **Verwarming met water**
>
> **Gas**: leest de verbruikssensor om de kosten te berekenen. De gasdag begint op het uur waarop de leverancier de meter uitleest. Het basisverbruik voor warm water gaat eraf, zodat alleen de verwarming overblijft.

![Als je afwezig bent: korte tests op Comfort of Eco, binnen een maximumaantal uren](../../custom_components/chauffage_predictif/schemas/nl/essais_absence.svg)
