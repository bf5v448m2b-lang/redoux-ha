# De rolluiken

De integratie leest de stand van je rolluiken. Als je dat wilt, stuurt ze ze ook aan: 's ochtends open, 's avonds dicht en bescherming tegen de hitte.

![Warme periode: het rolluik gaat dicht voordat de zon komt en daarna weer open. Koude periode: de zon mag binnen](../../custom_components/chauffage_predictif/schemas/nl/volets.svg)

## Wat je nodig hebt

- **Je rolluiken moeten in Home Assistant te zien zijn als entiteiten van het type “Rolluik”**, die je vanuit Home Assistant kunt openen en sluiten.
- **Ze moeten hun stand melden.**
- Zonder de stand ziet de integratie niet wanneer je een rolluik met de hand beweegt. Ze kan dan geen rekening houden met jouw keuze.
- Somfy: TaHoma-box, met de integratie Overkiz van Home Assistant. Motoren met io-homecontrol melden hun stand. RTS-motoren niet.
- Bubendorff of Legrand: box iDiamant with Netatmo, met de integratie Netatmo van Home Assistant.
- Bedrade rolluiken: een Zigbee-rolluikmodule achter de schakelaar.

## Aan de slag

1. Geef op het scherm van elke kamer op welk rolluik bij welk raam hoort. Kies daarvoor op de pagina van de integratie **Opnieuw configureren** bij de kamer.
2. Open **Configureren**, **Rolluiken**. Vink **Rolluiken aansturen** aan en kies welke rolluiken meedoen. De andere bedien je zelf.
3. Laat de integratie een paar dagen noteren wat ze zou doen. In het logboek van de sensor “Rolluiken” staan de laatste 40 beslissingen. Voorbeeld: “Zou Schuifpui woonkamer hebben gesloten: zon op het glas”.
4. Ben je tevreden met de beslissingen, zet dan **Rolluiken echt aansturen** aan (pagina **Rolluiken**). In het begin staat dit uit.

Er gaan alleen commando's naar je rolluiken als het vakje is aangevinkt, de schakelaar aanstaat, het observeren klaar is en geen ander systeem je rolluiken aanstuurt. De verwarming mag intussen op simulatie blijven staan.

## De zonbescherming

Staat de periode op **Automatisch**, dan voorspelt de integratie voor elke kamer de temperatuur van de komende twee dagen, met open rolluiken.

- Blijft de kamer onder de limiet: de zon mag binnen.
- Zou de kamer erboven komen: de nodige rolluiken gaan dicht voordat de zon komt, en weer open als de zon weg is.
- Is het buiten in die twee dagen gemiddeld kouder dan 12 °C: er gaat geen rolluik dicht voor de zon.

De limiet is de instelling “Maximumtemperatuur”. Verhoog die als een kamer te donker is. Er zijn drie uitzonderingen:

- Zonder de zon zou de kamer verwarming nodig hebben: de limiet gaat omhoog naar 25 °C.
- Er wordt grote hitte verwacht: de limiet gaat één graad omlaag.
- Dooi koelt ([warmtepomp](GUIDE_HEAT_PUMP.md)): de limiet blijft 1 °C onder de Comfort-temperatuur voor koelen.

Op de pagina **Rolluiken** staat **Warme periode** als er bescherming nodig is, en anders **Koude periode**, met de reden erbij. Voorbeeld: “Woonkamer zou in de zon 26,4 °C worden, bij een limiet van 25 °C”.

Je kunt de periode ook zelf vastzetten:

- **Altijd warm**: rolluiken in de zon gaan dicht.
- **Altijd koud**: er gaat geen rolluik dicht voor de zon.

De voorspelling gebruikt wat de integratie over elke kamer heeft geleerd, en anders een schatting op basis van het glas. Ze rekent er nooit op dat je lucht. Is er geen weersverwachting per uur, dan telt alleen grote hitte.

Dooi zegt ook wanneer je de ramen kunt openen en sluiten: zie [De ramen op het juiste moment openen](DAILY_USE.md#de-ramen-op-het-juiste-moment-openen). Installeer de integratie “In de koelte” er niet bij: die doet hetzelfde, voor huizen die Dooi niet verwarmt.

## De instellingen

Op de pagina **Rolluiken** of bij **Configureren**, **Rolluiken**: het zijn dezelfde waarden.

- **Openingstijd van de woonzone** en **Openingstijd van de slaapkamers**: vanaf hoe laat de rolluiken open mogen, in het begin 07:30 en 09:00. Een rolluik gaat nooit vóór zonsopgang open.
- “'s Avonds sluiten: minuten vóór zonsondergang”: in het begin 30.
- “Maximumtemperatuur”: de limiet van elke kamer in de zomer, in het begin 20 °C en altijd minstens Comfort + 2 °C.
- **Aanwezigheidssensor** (optioneel): de avondsluiting gaat alleen door als er de hele dag niemand is gezien.

## De functies, een voor een

Elke functie heeft een schakelaar op de kaart “Functies van de rolluiken”. Ze werken alleen als **Rolluiken aansturen** is aangevinkt.

| Functie | Wat ze doet | In het begin |
|---|---|---|
| Ochtendopening | Opent na zonsopgang, nooit vóór de ingestelde tijd | aan |
| Avondsluiting | Sluit vóór zonsondergang als er de hele dag niemand is geweest | aan |
| Zonbescherming | Sluit voordat de zon komt als de kamer te warm zou worden, en opent daarna weer | aan |
| Handmatige bediening respecteren | Laat een rolluik 2 uur met rust nadat je het zelf hebt bediend | aan |
| Afwezigheid | Houdt de niet-gekozen rolluiken dicht als een zone op Afwezig staat | aan |
| Aanwezigheidssensor | Slaat de avondsluiting over als er iemand is geweest | aan |
| Alle rolluiken openen | Zie hieronder | uit |
| Laatste rolluik sluiten | Zie hieronder | uit |

Zet je **Zonbescherming** uit, dan gaan de rolluiken weer open die de integratie voor de zon had gesloten.

## Twee manieren van openen, twee van sluiten

“Ochtendopening” opent vanzelf, op de ingestelde tijd. “Alle rolluiken openen” wacht op jou: open je 's ochtends zelf een rolluik, dan gaan de andere ook open. De slaapkamers doen niet mee, tenzij je ze hebt gekozen.

Zo is het ook met sluiten. “Avondsluiting” sluit vanzelf. “Laatste rolluik sluiten” wacht tot alle andere dicht zijn en sluit dan het laatste.

De rolluiken, de dagen en de tijden kies je bij **Configureren**, **Rolluiken**: maximaal 4 regels voor openen en één voor sluiten. Alleen als iemand zelf een rolluik bedient, gaan ze werken, nooit door een commando van de integratie.

## Afwezigheid

Staat een zone op Afwezig, dan blijven de aangestuurde rolluiken dicht. Alleen de rolluiken bij **Gaan ook open als je afwezig bent** gaan gewoon open en dicht. Een rolluik dat je met de hand opent, blijft 2 uur open en gaat dan weer dicht.

## Veiligheidsgrenzen

- Een rolluik beweegt hooguit 12 keer per dag, met minstens 20 minuten tussen twee bewegingen.
- Een rolluik gaat helemaal open of helemaal dicht. Kies geen zonneschermen of buitenjaloezieën: die kunnen niet goed tegen wind.
- Stuurt een ander systeem je rolluiken al aan, dan gaat **Rolluiken echt aansturen** niet aan.
- Je krijgt een waarschuwing als een automatisering ook een aangestuurd rolluik bedient. Dooi verandert die automatisering nooit. Moet die de bewegingen van de integratie negeren, controleer in de automatisering dan de status “Rolluik in beweging”.
