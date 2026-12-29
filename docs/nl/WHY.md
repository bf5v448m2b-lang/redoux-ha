# Waarom deze keuzes

Elke keuze in een of twee zinnen: wat de integratie doet, en waarom.

## Apparaten en aansturing

De eerste vier punten gaan over verwarming met water.

- **Aparte kamerthermometers, nooit de meting van de thermostaatkranen.** Een kraan zit op een hete leiding en meet die warmte, niet die van de kamer.
- **Kranen helemaal open of helemaal dicht (30 °C open, 5 °C dicht).** Alleen Dooi beslist wanneer er wordt verwarmd. Als een kraan ook zelf regelt, werken ze elkaar tegen.
- **Een relais in plaats van de regeling van de cv-ketel.** Eén dirigent die het huis kent, voorkomt dat twee regelingen elkaar tegenspreken.
- **Het relais nooit aan zonder een kraan die zeker open is.** Een pomp die tegen dichte kranen in pompt, slijt. Bij het stoppen gaat het relais als eerste uit.
- **De bevestigde status, niet de getoonde doeltemperatuur.** Dat een commando verloren is gegaan, zie je alleen aan de werkelijke status van het apparaat.
- **Interne timer van het relais (optioneel).** Loopt Home Assistant vast, dan schakelt het relais vanzelf uit en blijft de verwarming niet aanstaan.
- **Standaard simulatie.** Je bekijkt de beslissingen een paar dagen voordat je de integratie laat aansturen.

## Agenda en voorverwarmen

- **Het rooster voor de week, de agenda voor de uitzonderingen.** De week stel je met één vinger in op je telefoon. De uitzonderingen blijven in een agenda die je al gebruikt, en die de integratie nooit wijzigt.
- **Voorrang.** Comfort gaat voor Eco. Afwezig en Vorstbeveiliging gaan daar weer boven, en de laagste doeltemperatuur wint: dat is het zuinigst en geeft de minste verrassingen.
- **Voorverwarmen = verschil / (snelheid + zon) + reactietijd.** Elk onderdeel is te meten. Wordt er zon verwacht, dan start de verwarming later in plaats van voor niets te verwarmen.
- **Marge bij de start.** Eén graad minder of een uur later warm aan het begin van Comfort kost minder dan heel vroeg voorverwarmen.
- **Voorverwarmen niet onderbreken.** In het eerste uur zie je nog geen effect: stop je dan, dan was het voor niets.
- **Stoppen vóór het einde.** De opgeslagen warmte is genoeg voor de rest. Er wordt niets verwarmd voor daarna.

## Leren

- **Meten of weglaten.** Raad je de stand van een rolluik, dan kloppen de berekeningen niet, zonder dat je het merkt. Dan liever niet gokken.
- **Langzaam vergeten en uitsluiten.** De seizoenen veranderen, het huis ook. Een open raam of koken zou het warmteverlies vertekenen.
- **Traagheid gebruiken vanaf de eerste meting.** Wachten op tien cycli bederft de eerste dagen. Door te mengen met de startwaarden heb je meteen een bruikbaar resultaat.
- **Het model leert, de code blijft gelijk.** Hoe traag een kamer is bij welk weer, met zon en rolluiken, blijkt uit de metingen.
- **Metingen die niet meetellen.** Een nieuwe batterij of een radiostoring geeft een sprong die niets met warmte te maken heeft.
- **Twee warmtevoorraden.** De lucht reageert snel, het afgiftesysteem traag. Met één voorraad klopt de berekening na het stoppen niet.
- **Alleen overnemen als het model nauwkeuriger is.** Het moet met eerdere streeftijden bewijzen dat het beter is. Wordt het slechter, dan geeft het de beslissing terug.

## Zon en weer

- **Niet eindeloos wachten op de zon.** Zonder grens zou de kamer koud blijven als het toch bewolkt wordt.
- **Rolluiken gelezen, niet geraden.** Een dicht rolluik houdt bijna alle zonnewarmte tegen.
- **Een tweede bron voor de bewolking.** Zonvoorspellingen alleen zijn te optimistisch.

## Storingen en veiligheid

- **Doorgaan bij een gedeeltelijke storing.** Reageert de thermometer van een kamer niet meer, dan wordt die kamer niet meer verwarmd, maar de andere wel. De weerdienst vervangt de buitenthermometer. De laatst gelezen agenda blijft gelden.
- **Verwarming zonder effect tellen vanaf de laagste temperatuur.** Een kamer die in het begin nog wat afkoelt, telt niet als mislukt.
- **Een bewaker die waarschuwt, maar niet aanstuurt.** Een tweede regelaar zou een tweede baas zijn.

## Warmtepomp

- **De afstandsbediening beslist.** Wie in de kamer zit, weet wat hij voelt: één graad verschil mag. Is het meer, dan komt de doeltemperatuur na 3 minuten terug.
- **Eén stand per buitenunit.** Twee units kunnen niet tegelijk verwarmen en koelen.
- **Er wordt nooit op luchten gerekend.** Niemand lucht gegarandeerd, ook niet terwijl de airco draait.

## Kamers en software

- **Kamers die open zijn naar een andere.** De cv-ketel aanzetten voor een kleine kamer kost meer dan het oplevert.
- **Gasdag van 6:00 tot 6:00.** GRDF meet het verbruik van 6:00 tot 6:00. Tellen van middernacht tot middernacht zou verkeerde verschillen geven.
- **Een echte integratie in plaats van scripts.** Ook zonder technische kennis kun je die installeren, zonder bestanden te bewerken. De rekenkern is dezelfde code als in de oorspronkelijke versie: opnieuw afgespeelde scenario's bewijzen dat.
- **Vaste waarden per type verwarming.** Vloerverwarming en een radiator verschillen een factor 5 tot 10. Met startwaarden van de juiste orde van grootte verlopen de eerste dagen goed.
