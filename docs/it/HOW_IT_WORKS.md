# Come vengono prese le decisioni

Questa pagina è per i curiosi. Qui non c'è nulla da impostare.

L'integrazione decide quando accendere per raggiungere la temperatura richiesta all'ora richiesta, consumando meno energia possibile. Tutto ciò che dipende dalla casa arriva dalla configurazione inserita nella procedura guidata. Un dato non valido viene rifiutato con un messaggio chiaro, oppure segnalato negli avvisi di Home Assistant.

> **Riscaldamento ad acqua**
>
> L'integrazione comanda un relè per la caldaia e delle testine termostatiche, usate come valvole. Il gas, la caldaia e le testine riguardano solo questo tipo.

> **Radiatori elettrici**
>
> L'integrazione comanda un relè per radiatore. Non ci sono né caldaia né testine. Crea un termostato per ogni relè: una temperatura impostata alta lo accende, una bassa lo spegne. Con una temperatura intermedia, il relè segue il termometro della stanza; senza misura, resta spento. Questi termostati obbediscono solo se **Modalità reale** e **Riscaldamento generale** sono accesi, e durante la prova dei radiatori. Altrimenti rifiutano i comandi e mostrano lo stato del relè.

> **Pompa di calore aria-aria**
>
> Il calcolo decide quando e a quanto scaldare ogni stanza, poi lo traduce in comandi alle unità, che regolano da sole la loro potenza. Le unità interne collegate alla stessa unità esterna sono tutte in caldo o tutte in freddo. Il telecomando ha la precedenza ([GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md)). Provato solo in simulazione.

## I quattro ruoli

| Ruolo | Cosa fa |
|---|---|
| Calendario | Legge la griglia e le eccezioni, pubblica il programma delle prossime 48 ore per zona |
| Raccolta | Riunisce ogni 5 minuti le previsioni, il sole, l'umidità |
| Apprendimento | Adatta il modello termico di ogni stanza |
| Regolatore | Decide a ogni passaggio: avviare, fermare, preriscaldare |

Un sistema di controllo avvisa senza comandare. I calcoli vengono eseguiti uno alla volta, in un ordine fisso, senza mai bloccare Home Assistant.

## Il tipo di riscaldamento

La procedura guidata chiede il tipo di riscaldamento. La scelta determina i valori di partenza, non la logica. Il modello li sostituisce con delle misure fin dalle prime accensioni.

- **Pavimento radiante**: ha un'inerzia molto alta. La temperatura sale da 0,3 a 0,5 °C all'ora e il massetto scalda ancora dopo lo spegnimento. Il preriscaldamento dura ore.
- **Radiatori**: risposta rapida, tempo di reazione da pochi minuti a un'ora, salita da 1 a 2 °C all'ora. I radiatori elettrici vengono trattati come radiatori.

![Un pavimento radiante reagisce in diverse ore, un radiatore in meno di un'ora](../../custom_components/chauffage_predictif/schemas/it/emetteurs.svg)

## Temperature impostate e calendario

La settimana abituale si imposta nella griglia della pagina **Programma**. L'integrazione la scrive nel suo calendario locale, creato al primo salvataggio. Il calendario delle tue eccezioni viene letto, mai scritto.

Ogni zona segue la griglia e le eccezioni, lette insieme. Comfort vince su Eco. Assente e Antigelo hanno la precedenza; tra i due, vince la temperatura impostata più bassa. Gli eventi non riconosciuti vengono ignorati. Se la lettura di un calendario fallisce, il programma precedente viene conservato per 24 ore al massimo. Se ne risponde solo uno dei due, si continua a leggere quello e un avviso lo segnala.

Un momento senza nessuna temperatura impostata, ad esempio una griglia mai salvata, fa scattare Antigelo e un avviso.

![La griglia, il calendario delle eccezioni e il risultato](../../custom_components/chauffage_predictif/schemas/it/semaine.svg)

## Il preriscaldamento

Per raggiungere la temperatura Comfort all'ora indicata, l'integrazione calcola:

    durata = differenza / (velocità di riscaldamento + sole atteso) + tempo di reazione

Cerca la durata più breve che permette di arrivare in orario. Niente avvii tardivi e niente avvii inutilmente anticipati. Un riscaldamento avviato dura almeno quanto il tempo di reazione appreso: la sua prima ora non produce ancora effetti visibili.

Il preriscaldamento punta alla temperatura impostata meno una tolleranza, di 0,5 °C per impostazione predefinita. Una tolleranza più ampia fa risparmiare energia, al prezzo di un inizio di Comfort un po' più fresco. Si regola nelle impostazioni avanzate di **Configura**.

Il riscaldamento si ferma prima della fine del Comfort, con un anticipo pari al tempo di reazione appreso: il calore accumulato mantiene la temperatura impostata fino alla fine. Non si scalda nulla per il periodo successivo.

![Il riscaldamento parte prima dell'ora Comfort e si ferma prima della fine](../../custom_components/chauffage_predictif/schemas/it/prechauffe.svg)

## Il sole

Per ogni stanza, l'integrazione stima il sole atteso nelle 24 ore. Parte dalle previsioni, dalle nuvole, dalle finestre e dalla posizione delle tapparelle. Il sole atteso accorcia la salita, quindi ritarda l'avvio. Se il sole da solo porta la stanza alla temperatura impostata entro mezz'ora, non si accende nulla. L'attesa è limitata: se la stanza non si riscalda come previsto, il riscaldamento parte.

## Stanze piccole e stanze aperte

Una stanza aperta su un'altra accetta una differenza più grande finché l'altra è alla giusta temperatura. Il relè si accende solo se almeno una stanza richiede calore.

> **Riscaldamento ad acqua**
>
> Con l'opzione «Stanza piccola: non accendere mai la caldaia solo per lei», una cucina, ad esempio, si scalda insieme a un'altra stanza, oppure poco prima del suo avvio calcolato.

## L'apprendimento

L'apprendimento adatta dei parametri per ogni stanza, mai il codice. Misura le perdite, gli apporti interni, il guadagno solare dei vetri, la velocità di riscaldamento, il tempo di reazione.

- Dimentica lentamente: una misura vale la metà dopo circa un mese.
- Scarta le misure falsate: finestra aperta, calore residuo, poca differenza tra interno ed esterno, umidità che sale in fretta, salto dopo un cambio di batteria.
- Usa l'inerzia fin dalla prima misura, combinata con i valori di partenza.
- Non tira a indovinare: una posizione di tapparella sconosciuta viene scartata.

Per un guasto o una prova a mano, l'interruttore **Misure disturbate** mette in pausa l'apprendimento. Un avviso ti ricorda di riprenderlo al momento giusto.

![Si mette in pausa l'apprendimento in caso di guasto o di prova a mano](../../custom_components/chauffage_predictif/schemas/it/pause_apprentissage.svg)

### Il modello a due serbatoi

Ogni stanza ha anche un modello preciso che separa l'aria, che reagisce in fretta, e il corpo scaldante (il pavimento o il radiatore), che reagisce lentamente. Simula centinaia di combinazioni di potenza, costante di tempo e tempo di reazione. Dà un voto a ognuna in base a come prevede la temperatura successiva.

Prende il comando al posto del modello semplice solo se:

- sono passati 7 giorni di apprendimento (regolabili da 1 a 60);
- sugli ultimi tre arrivi, l'errore mediano è di 45 minuti al massimo (20 per i radiatori) ed è inferiore a quello del modello semplice.

Restituisce il comando se peggiora, e una notifica avvisa in entrambi i casi. Decide solo l'ora di avvio, con al massimo 2 ore di differenza dal modello semplice (1 ora per i radiatori). Lo spegnimento e le protezioni restano quelli del modello semplice.

> **Riscaldamento ad acqua**
>
> Se le testine hanno un'impostazione di correzione della temperatura locale, l'integrazione può imparare questa correzione. Dopo ogni periodo Comfort, confronta la temperatura letta dalla testina con quella del termometro. Le condizioni sono rigide: stanza riscaldata 2 degli ultimi 3 giorni, misure recenti, stanza vicina alla sua temperatura impostata, finestre chiuse. Dopo 3 misure, la correzione appresa sostituisce quella fissa. In osservazione e in simulazione non viene inviato nulla: la pagina **Stanze** mostra il valore.

## Valori di partenza

Le impostazioni numeriche prendono un valore consigliato quando vengono create. Esempi: durata minima di un ciclo 15 minuti, attesa del sole 45 minuti, budget delle prove 6 ore. Un valore più basso resta possibile, ma la pagina **Home** e un avviso non bloccante lo segnalano.

## Le protezioni

- **Riscaldamento senza effetto**: se una zona scalda a lungo senza guadagnare temperatura, viene contato un difetto. Al terzo difetto, il riscaldamento viene bloccato e una notifica lo indica. Un aumento sufficiente cancella i difetti.
- **Termometro muto**: senza letture da 120 minuti, viene considerato muto. Un termometro esterno guasto viene sostituito dal meteo.
- **Altro sistema di riscaldamento**: se comanda davvero, l'osservazione e la simulazione restano possibili, ma la modalità reale viene rifiutata. Se ricompare durante la modalità reale, questa viene spenta e un avviso lo spiega.
- **Arresto dell'integrazione**: se viene disattivata, eliminata o non riesce ad avviarsi in modalità reale, spegne i relè e lo segnala. Un semplice ricaricamento non spegne nulla. In simulazione non spegne nulla: i relè appartengono all'altro riscaldamento.
- **Comandi radio**: distanziati per non sovraccaricare la rete Zigbee, tranne lo spegnimento di un relè, sempre immediato.
- **Messa in servizio**: la modalità reale è possibile solo quando la lista è completa. La prova e i 3 giorni di simulazione vengono verificati in automatico. Il resto è da spuntare.

![Dopo più accensioni senza effetto, il riscaldamento si blocca finché non premi Riarma](../../custom_components/chauffage_predictif/schemas/it/chauffe_sans_effet.svg)

> **Riscaldamento ad acqua**
>
> Il relè non si accende mai se una testina non ha confermato la sua apertura. L'integrazione legge lo stato reale della testina, la temperatura mostrata non basta. Allo spegnimento, prima si spegne il relè, poi si chiudono le testine, per non far girare il circolatore contro valvole chiuse. In modalità reale, un relè acceso a mano senza richiesta di riscaldamento viene spento dopo 5 minuti; in simulazione ricevi solo un avviso. Quando esci dalla modalità reale, il relè viene spento. Se la caldaia funziona da sola, ogni testina riceve una volta la temperatura Eco. Con lo spegnimento di sicurezza (facoltativo), il relè si spegne da solo se Home Assistant si ferma.

> **Pompa di calore aria-aria**
>
> Sotto gli 8 °C in una stanza, un'unità comandata riparte in riscaldamento. I comandi del giorno sono limitati. Se Home Assistant si ferma, ogni unità mantiene l'ultima impostazione.

> **Radiatori elettrici**
>
> All'avvio non viene comandato nulla: la temperatura impostata si allinea allo stato reale del relè. Se l'integrazione viene disattivata durante la modalità reale, i relè accesi vengono spenti. Quando spegni **Modalità reale** o **Riscaldamento generale**, i relè vengono spenti e poi non sono più comandati: un altro riscaldamento può usarli.

## Le funzioni facoltative

Ognuna si attiva dalla pagina **Funzioni**. Se disattivi una funzione, viene tolta solo la sua opzione: memoria, letture e storico vengono conservati.

- **Presenza**: una persona sul posto fa passare la sua zona in Comfort fino alle 14:00, oppure fino a sera ([PRESENCE.md](PRESENCE.md)). Il **Comfort temporaneo** lo fa su richiesta.
- **Gestione dei carichi** (radiatori elettrici): quando la casa consuma troppo, le stanze meno fredde aspettano.
- **Climatizzazione** (pompa di calore): segue la stessa griglia; Comfort significa fresco d'estate.
- **Umidità**: riconosce cottura, doccia, finestre aperte e presenza di persone, per scartare delle misure e non scaldare per niente.
- **Tapparelle**: lette per il sole, comandate se lo chiedi ([SHUTTERS.md](SHUTTERS.md)).
- **Batterie e segnale**: segue la tensione, riconosce il tipo di batteria, impara l'autonomia reale e avvisa prima dello spegnimento. Annota anche la qualità del segnale Zigbee di ogni dispositivo. RSSI: buono a −65 dBm o più, discreto a −75, debole a −85. Senza RSSI, LQI: buono a 150 o più, discreto a 100, debole a 50.
- **Prove durante l'assenza**: brevi prove in Comfort o in Eco, quando il calendario lascia la zona in Assente, in Antigelo o senza eventi. Mai durante un Comfort o un Eco in programma. Al massimo 6 ore per prova e 2 prove per zona al giorno, entro un budget di ore.

> **Riscaldamento ad acqua**
>
> **Gas**: legge il sensore di consumo per calcolare il costo. La giornata del gas inizia all'ora di lettura del fornitore. Viene sottratta una quota fissa per l'acqua calda, per isolare il riscaldamento.

![Durante un'assenza, brevi prove Comfort o Eco entro un budget](../../custom_components/chauffage_predictif/schemas/it/essais_absence.svg)
