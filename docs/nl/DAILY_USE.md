# Dooi gebruiken

## De pagina's van Dooi

Open **Dooi** in de zijbalk. Het pictogram en de pagina's volgen het seizoen: de verwarming, of de bescherming tegen de hitte.

![De pagina's van Dooi in het stookseizoen en in het warme seizoen, met wat je er doet](../images/nl/panneau.svg)

Het seizoen wisselt vanzelf. Na 5 dagen zonder verwarming gaat Dooi over op bescherming, als er hitte dreigt. Zodra er een kamer wordt verwarmd, gaat het terug naar de verwarming. Je kunt het seizoen ook zelf kiezen bij **Instellingen**. De verwarming en de rolluiken werken in beide gevallen hetzelfde.

Met een warmtepomp is de pagina **Warmtepomp** er altijd.

## De ramen op het juiste moment openen

In het warme seizoen zie je op de pagina **Start** wanneer je de ramen weer kunt openen om het huis af te koelen. Heb je een telefoon gekozen, dan stuurt Dooi:

- de voorspelling voor de avond, in het begin om 21:00. Moet je eerder openen, dan komt ze 30 minuten daarvoor;
- een melding op het juiste moment, om te openen en later om te sluiten.

Tot 7 dagen voordat het erg heet wordt, raadt Dooi aan om te luchten, als het huis die koelte vasthoudt. Je kunt dit uitzetten bij **Instellingen**.

## De gewone week

Pagina **Programma**: kies de zone met de knoppen bovenaan. Tik op de halve uren waarop je het warm wilt hebben, of veeg eroverheen. Druk dan op **Opslaan**. Een oranje vakje is Comfort, de rest is Eco. Met **Annuleren** gooi je je wijzigingen weg. De eerste keer heb je een beheerdersaccount van Home Assistant nodig.

In het begin staat er een voorgestelde week. Dinsdag tot en met vrijdag volgen maandag, en zondag volgt zaterdag. Bij een aangepaste dag staat “gewijzigd” en een link “volg maandag” (of “volg zaterdag”). Met die link krijgt de dag weer het programma van maandag (of zaterdag).

Een zone zonder opgeslagen week blijft op Vorstbeveiliging, met een waarschuwing.

## De uitzonderingen

Onder het rooster staat de agenda, voor alles wat afwijkt van de gewone week. De integratie leest de agenda en schrijft er nooit in.

![Bovenaan het rooster, in het midden de agenda met uitzonderingen, onderaan het resultaat](../../custom_components/chauffage_predictif/schemas/nl/semaine.svg)

Maak een afspraak met een stand als titel: Comfort, Eco, Afwezig of Vorstbeveiliging.

- **Vakantie**: een afspraak Afwezig voor de hele periode.
- **Feestdag**: een afspraak Comfort op de gewenste tijden. Vul in hoe laat je het warm wilt hebben, niet hoe laat de verwarming aan moet.
- Meerdere zones: de titel begint met de agendacode van de zone, bijvoorbeeld “Dag - Afwezig”.

Afwezig en Vorstbeveiliging gaan voor het rooster. Gelden ze allebei, dan wint de laagste doeltemperatuur. Een titel die Dooi niet herkent, telt niet mee en wordt één keer gemeld.

Gebruik je een online agenda (iCloud, Google, CalDAV), voeg de afspraak dan toe in de agenda-app van je telefoon, of wijzig hem daar.

## De temperaturen instellen

Pagina **Programma**, onderaan: Comfort, Eco, Afwezig, Vorstbeveiliging. Op de pagina **Instellingen** vind je **Hoofdschakelaar verwarming** (alles uitzetten), **Echt aansturen** en **Leren**. Daarna komen de fijnere instellingen: **Minimumduur van een cyclus**, **Temperatuurdaling bij open raam**, **Duur bij open raam** en **Wachten op de zon**.

Met een warmtepomp stel je de temperaturen voor het koelen in op de pagina **Warmtepomp**.

## De optionele functies

Pagina **Instellingen**, knop **Functies**: per functie een kaart, met wat je eraan hebt en wat je ervoor nodig hebt. Druk op **Inschakelen**, **Keuzes opslaan** of **Uitschakelen**. De integratie wordt in een paar seconden opnieuw geladen, zonder Home Assistant te herstarten. Zet je een functie uit, dan blijft bewaard wat ze heeft geleerd. Alleen een beheerder kan deze functies wijzigen.

- **Koeling** (warmtepomp): zie [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md).
- **Rolluiken**: zie [SHUTTERS.md](SHUTTERS.md).
- **Aanwezigheid**, en **Vermogensbegrenzing** voor elektrische radiatoren: zie [PRESENCE.md](PRESENCE.md), ook voor Tijdelijk Comfort.
- **Vochtigheid**: herkent douches en nachten in de kamers met een vochtigheidssensor.
- **Batterij- en signaalbewaking**: waarschuwt je voordat een apparaat uitvalt. Heb je een batterij vervangen, druk dan op de knop van het apparaat op de pagina **Batterijen en signaal**.
- **Tests als je afwezig bent**: korte verwarmingstests als het huis leeg is, binnen een maximumaantal uren.
- **Buitenthermometer** en **Meldingen**.

> **Verwarming met water**
>
> **Gasverbruik volgen**: verbruik en kosten per dag, week en maand, zonder vaste kosten. De meterstanden van GRDF komen 2 tot 3 dagen later binnen.

## Waarschuwingen en wat je doet

Met de kaart **Meldingen** op de pagina **Instellingen** regel je de berichten op je telefoon. Elk bericht is uit, gewoon of dringend. Een dringende melding zie je ook in een Focus-modus (iPhone). Elke soort staat op “Aan” (op elk moment) of “Beperkt” (uit tijdens de getoonde tijden). Dringende meldingen kunnen dan als gewone binnenkomen. Een storing in die uren wordt daarna gemeld.

De waarschuwingen staan bij **Instellingen, Reparaties**.

| Waarschuwing | Wat je doet |
|---|---|
| Geen agenda gekozen, of de agenda bestaat niet meer | Kies een agenda in de waarschuwing. |
| Je agenda reageert niet meer | Niets: de waarschuwing verdwijnt als de agenda weer reageert. De verwarming volgt alleen het rooster. |
| Een kamer zit in geen enkele zone | Zet de kamer in een zone. |
| Een instelling staat lager dan aanbevolen | Verhoog die op de pagina **Instellingen**, of negeer dit: de verwarming werkt gewoon door. |
| Het leren staat al te lang gepauzeerd | Druk op **Hervatten** als de waarschuwing dat voorstelt. |
| Veel radiocommando's | Controleer batterijen en signaal op de pagina **Batterijen en signaal**. |
| De berekening draait niet meer | Laad de integratie opnieuw op haar pagina. |
| Herstart nodig | Herstart Home Assistant. |

> **Verwarming met water**
>
> | Waarschuwing | Wat je doet |
> |---|---|
> | De verwarming is voor de veiligheid geblokkeerd | Controleer cv-ketel, kranen en thermometers, dan **Deblokkeren**. |
> | De verwarming pauzeert uit voorzorg | Wacht: ze gaat vanzelf weer verder. Na drie mislukte pogingen achter elkaar wordt ze geblokkeerd. |
> | Een thermostaatkraan is niet door de test gekomen | Doe de test opnieuw, of bevestig bij **Ingebruikname**. |
> | Het relais weigert de nooduitschakeling | Kies **Uitschakelen**, of werk de software van het relais bij. |
> | Een automatisering gebruikt de cv-ketel of de thermostaatkranen | Zet die uit, want die werkt de integratie tegen. |

> **Elektrische radiatoren**
>
> | Waarschuwing | Wat je doet |
> |---|---|
> | Een radiator is niet door de test gekomen | Doe de test opnieuw, of bevestig bij **Ingebruikname**. |
> | De integratie draait niet meer | Zet de integratie weer aan bij **Instellingen, Apparaten & diensten**. |
> | Dooi zet je radiatoren uit en stuurt ze niet meer aan | **Echt aansturen** is net uitgezet: zet een andere verwarming aan. |
> | Een automatisering gebruikt een radiatorrelais | Zet die uit, want die werkt de integratie tegen. |

> **Warmtepomp**
>
> | Waarschuwing | Wat je doet |
> |---|---|
> | Een unit is niet door de test gekomen | Doe de test opnieuw, of bevestig bij **Ingebruikname**. |
> | Een unit volgt de commando's niet, of is onbereikbaar | Probeer de afstandsbediening. Controleer daarna de wifi en de verbinding. |
> | Een timer of de vakantiestand van de fabrikant staat aan | Zet die uit in de app van de fabrikant. |
> | Een automatisering gebruikt een unit | Zet die uit, want die werkt de integratie tegen. |
> | Twee units staan in tegengestelde standen | Zet ze in dezelfde stand, of zet een van de twee uit. |
> | De airco draait zonder de kamer te koelen | Sluit ramen en deuren, en zet Econo en Intelligent Eye uit. |
> | Een kamer blijft koud door een unit die met de hand is ingesteld | **Dooi laten overnemen**, pagina **Warmtepomp**. |
> | Maximumaantal commando's voor vandaag bereikt | Niets: om middernacht gaat alles weer verder. |
> | Dooi stuurt je units niet meer aan | Zet de integratie weer aan: de units houden hun laatste instelling. |

## Veelgestelde vragen

### Blijft de kamer op temperatuur?

Pagina **Kamers**, **Laatste 24 uur**: hoeveel de kamer tijdens Comfort meestal afwijkt, en hoe ver ze er hooguit boven kwam. Het eerste uur van elk Comfort telt niet mee.

### Waarom wordt een kamer niet warm?

Pagina **Kamers**: achter “Waarom?” staat de reden.

### Een storing of een handmatige test verstoort het leren

Zet **Verstoorde metingen** aan (pagina **Instellingen**). Zet het pas uit als er niets wordt verwarmd en er de komende 2 uur ook niets is gepland.

### Hoe meet ik de oriëntatie van een raam?

Houd het kompas van je telefoon recht voor het glas en lees de hoek af.

![Een windroos om de oriëntatie van het raam te kiezen](../../custom_components/chauffage_predictif/schemas/nl/orientation.svg)

### Hoe voeg ik een kamer of een raam toe?

Op de pagina van de integratie: voeg de kamer toe, of kies **Opnieuw configureren** bij een bestaande kamer.

### Hoe ga ik terug naar de simulatie?

Zet **Echt aansturen** uit. Dooi stopt de verwarming en stuurt daarna geen commando's meer: zet je oude verwarming weer aan, anders wordt het huis niet meer verwarmd. Bij een warmtepomp houden de units hun laatste instelling.

### Hoelang duurt het leren?

De integratie begint met gemiddelde waarden en wordt per kamer nauwkeuriger, met de weken. Het nauwkeurige model wordt pas na 7 leerdagen gebruikt.

### Kan ik de geleerde gegevens van een oud verwarmingssysteem houden?

Ja: **Configureren**, **Geleerde gegevens**. Er wordt niets gewist, de oude gegevens gaan naar het archief.

### Heb ik een Claude-account nodig?

Nee. Er is wel optionele hulp: [VOLET_CLAUDE.md](../VOLET_CLAUDE.md).

Wil je de beslissingen begrijpen, lees dan [HOW_IT_WORKS.md](HOW_IT_WORKS.md).
