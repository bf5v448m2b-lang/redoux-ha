# Aanwezigheid, Tijdelijk Comfort en vermogensbegrenzing

## Tijdelijk Comfort

Pagina **Start**, kaart “Tijdelijk Comfort”: een schakelaar per zone. Daarmee gaat de zone op Comfort voor de **Gevraagde duur**, ook tijdens een afwezigheid. Zet de schakelaar uit om terug te gaan naar het programma.

Begint er binnen een uur daarna een gepland Comfort, dan blijft de zone in de tussentijd op Comfort.

Bij vloerverwarming is de voorgestelde duur 4 uur: het duurt een paar uur voordat je de warmte voelt. Bij andere verwarming is dat 2 uur.

Er wordt niets in je agenda's geschreven.

## Aanwezigheid

Dit is een optionele functie. Is er iemand thuis buiten de Comfort-tijden, dan gaat de zone op Comfort:

- **'s ochtends** tot 14:00;
- **'s middags** tot het Comfort van de avond, zonder onderbreking. Is er 's avonds geen Comfort gepland, dan tot 22:00.

Is er tussen 13:00 en 14:00 iemand, dan telt dat al voor de middag: één uur verwarmen zou niets opleveren. Was er 's ochtends al iemand, dan hangt het vervolg af van wat er na 14:00 gebeurt. Die tijd, in het begin 14:00, is de instelling **Begin van de middag** bij **Configureren**, **Aanwezigheid**.

### Waaraan Dooi ziet dat er iemand is

- **Een rolluik dat thuis wordt bediend.** De rolluiken die je bij je ramen hebt opgegeven, worden vanzelf gevolgd.
- **Een ander apparaat dat thuis wordt bediend**, als je het toevoegt: schakelaar, lamp, knop, deur of raam.
- **Een aanwezigheidssensor** die 5 minuten actief is, of twee keer in een half uur. Even langslopen telt niet.

Elk apparaat telt voor de zone van de kamer waarin het staat. Hoort het niet bij een opgegeven raam, zet het dan in de juiste ruimte van Home Assistant.

### Wat niet telt

- Een commando via Home Assistant: scherm, Home Assistant-app, spraakassistent, automatisering, scène, andere integratie. Misschien is die persoon ergens anders.
- Een apparaat dat bijna elke dag op dezelfde minuut iets doet. Dat is een timer.
- Wat er 's nachts gebeurt, na het Comfort van de avond, in het half uur na een Comfort (je vertrekt) en in het uur vóór een Comfort (dat wordt al voorbereid).
- Wat er tijdens een geplande afwezigheid gebeurt, tenzij je **Ook detecteren tijdens een geplande afwezigheid** aanvinkt.
- Een leeg huis, als je de **Bewoners** opgeeft: een kwartier nadat de laatste is vertrokken, loopt het programma weer gewoon door.

Zet je Tijdelijk Comfort van een zone uit, dan stopt ook de aanwezigheid, tot het volgende dagdeel.

### De beperkingen

Open je een rolluik als je weggaat, meer dan een half uur na het einde van Comfort, dan wordt de zone voor niets verwarmd tot 14:00. Maak **Wachttijd na Comfort** langer, of geef de bewoners op.

Een commando via de app van de fabrikant van het rolluik, of via de timers van die app, loopt niet via Home Assistant. Dooi denkt dan dat er iemand thuis is. Bedien zulke rolluiken liever vanuit Home Assistant. Een timer die in een rolluik zelf zit, ziet Dooi de eerste drie dagen aan voor een persoon.

> **Elektrische radiatoren**
>
> ## Vermogensbegrenzing
>
> Vraagt het huis meer dan het gekozen vermogen, dan zet Dooi radiatoren in de wacht, te beginnen met de minst koude kamers. Daarna schakelt het ze een voor een weer in, na minstens 3 minuten. Verbruikt het huis lange tijd veel, dan worden de kamers om de beurt verwarmd.
>
> Je hebt een meter nodig die het vermogen van het hele huis aan Home Assistant doorgeeft, minstens één keer per minuut. Kies hem bij **Configureren**, **Vermogensbegrenzing**, met een grens die iets lager ligt dan wat je aansluiting aankan.
>
> Reageert de meter 10 minuten niet, dan stopt de vermogensbegrenzing en krijg je een waarschuwing. De automatische zekering blijft de enige bescherming van je installatie. Bij simulatie doet de vermogensbegrenzing niets met je radiatoren.

Deze functies zijn getest in simulatie. Bekijk de eerste dagen hun logboek.
