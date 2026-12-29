# Perché queste scelte

Ogni scelta in una o due frasi: cosa fa l'integrazione, e perché.

## Dispositivi e comando

I primi quattro punti riguardano il riscaldamento ad acqua.

- **Termometri di stanza separati, mai la misura delle testine.** Montata su un tubo caldo, una testina misura il calore del tubo, non quello della stanza.
- **Testine tutto o niente (30 °C aperta, 5 °C chiusa).** Solo Disgelo decide quando scaldare. La regolazione interna di una testina entrerebbe in conflitto con lui.
- **Un relè invece della regolazione della caldaia.** Un solo direttore d'orchestra, che conosce la casa, evita due regolazioni che si contraddicono.
- **Mai un relè acceso senza una testina confermata aperta.** Un circolatore che gira contro valvole chiuse si consuma. Allo spegnimento, prima si spegne il relè.
- **Lo stato confermato, non la temperatura mostrata.** Un comando perso si vede solo dallo stato reale del dispositivo.
- **Timer interno del relè (facoltativo).** Se Home Assistant si blocca, il relè si spegne da solo invece di lasciare acceso il riscaldamento.
- **Simulazione come punto di partenza.** Per diversi giorni si leggono le decisioni, prima di lasciare il comando all'integrazione.

## Calendario e preriscaldamento

- **La griglia per la settimana, il calendario per le eccezioni.** La settimana si imposta con un dito sul telefono. Le eccezioni restano in un calendario che usi già, e che l'integrazione non modifica mai.
- **Priorità.** Comfort vince su Eco. Assente e Antigelo hanno la precedenza su entrambi, e tra i due vince la temperatura impostata più bassa: è la lettura più economica e meno sorprendente.
- **Preriscaldamento = differenza / (velocità + sole) + tempo di reazione.** Ogni termine si misura. Il sole atteso ritarda l'avvio, invece di scaldare per niente.
- **Tolleranza all'arrivo.** Un grado in meno o un'ora di ritardo all'inizio del Comfort costa meno di un preriscaldamento molto anticipato.
- **Preriscaldamento mantenuto.** La prima ora di riscaldamento non dà effetti visibili: interromperlo lo renderebbe inutile.
- **Spegnimento prima della fine.** Il calore accumulato completa il lavoro. Non si scalda nulla per il periodo dopo.

## Apprendimento

- **Misurare o scartare.** Una posizione di tapparella supposta falsa i calcoli senza che si veda. Meglio non scommettere.
- **Oblio lento ed esclusioni.** Le stagioni cambiano, la casa anche. Una finestra aperta o una cottura falserebbero le perdite.
- **Inerzia usata dalla prima misura.** Aspettare dieci cicli rovina i primi giorni. Combinarla con i valori di partenza dà subito un risultato utile.
- **Il modello impara, il codice resta stabile.** L'inerzia secondo il meteo, il sole e le tapparelle si ricava dalle misure.
- **Misure messe da parte.** Un cambio di batteria o un disturbo radio produce un salto che non è termico.
- **Due serbatoi.** L'aria reagisce in fretta, il corpo scaldante lentamente. Un solo serbatoio sbaglia dopo lo spegnimento.
- **Prende il comando solo se il modello è più preciso.** Deve dimostrare, sugli arrivi passati, che fa meglio. Restituisce il comando se peggiora.

## Sole e meteo

- **Attesa del sole limitata.** Senza limite, un cielo che si copre lascerebbe la stanza fredda.
- **Tapparelle lette, non supposte.** Una tapparella chiusa ferma quasi tutto il calore del sole.
- **Una seconda fonte per le nuvole.** Da sole, le previsioni del sole sono troppo ottimistiche.

## Guasti e sicurezza

- **Continuare nonostante un guasto parziale.** Una stanza il cui termometro non risponde più non viene più riscaldata, le altre continuano. Il meteo sostituisce il termometro esterno. L'ultimo calendario letto viene conservato.
- **Riscaldamento senza effetto calcolato a partire dal minimo.** Una stanza che si raffredda ancora un po' all'inizio non conta come un fallimento.
- **Un sistema di controllo che avvisa senza comandare.** Un secondo regolatore creerebbe un secondo capo.

## Pompa di calore

- **Il telecomando decide.** Chi è nella stanza sa cosa sente: una differenza di un grado viene accettata, oltre torna la temperatura impostata dopo 3 minuti.
- **Una sola modalità per unità esterna.** Due unità, una in caldo e una in freddo, non possono funzionare insieme.
- **Non si suppone mai che qualcuno arieggi.** Nessuno arieggia di sicuro, nemmeno mentre la climatizzazione è in funzione.

## Stanze e software

- **Stanze aperte su un'altra.** Accendere la caldaia per una stanza piccola costa più di quanto rende.
- **Giornata del gas dalle 6:00 alle 6:00.** GRDF legge il consumo dalle 6:00 alle 6:00. Contare da mezzanotte a mezzanotte darebbe differenze false.
- **Un'integrazione nativa invece di script.** Chi non ha conoscenze tecniche può installarla senza modificare file. Il motore usa lo stesso codice della versione originale: lo dimostrano scenari rieseguiti.
- **Costanti per tipo di riscaldamento.** Un pavimento radiante e un radiatore differiscono di un fattore da 5 a 10. Valori di partenza dell'ordine giusto evitano primi giorni difficili.
