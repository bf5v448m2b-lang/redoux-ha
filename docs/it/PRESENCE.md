# Presenza, Comfort temporaneo e gestione dei carichi

## Comfort temporaneo

Pagina **Home**, scheda «Comfort temporaneo»: un interruttore per zona. Mette la zona in Comfort per la **Durata richiesta**, anche durante un'assenza. Spegnilo per tornare al programma.

Se un Comfort in programma inizia meno di un'ora dopo, la zona resta in Comfort tra i due.

Con un pavimento radiante, la durata proposta è di 4 ore: il calore ci mette diverse ore ad arrivare. Per gli altri tipi di riscaldamento, 2 ore.

Nei tuoi calendari non viene scritto nulla.

## Presenza

Funzione facoltativa. Quando c'è qualcuno in casa fuori dagli orari Comfort, la sua zona passa in Comfort:

- **al mattino**, fino alle 14:00;
- **al pomeriggio**, fino al Comfort della sera, senza interruzioni tra i due. Se la sera non è previsto nessun Comfort, fino alle 22:00.

Una presenza rilevata tra le 13:00 e le 14:00 conta per il pomeriggio: un'ora di riscaldamento non servirebbe a nulla. Se qualcuno era già in casa al mattino, il seguito dipende da ciò che succede dopo le 14:00. Quest'ora, le 14:00 all'inizio, è l'impostazione **Inizio del pomeriggio** in **Configura**, **Presenza**.

### Cosa indica una presenza

- **Una tapparella mossa sul posto.** Le tapparelle indicate nelle tue finestre vengono monitorate senza impostare nulla.
- **Un altro dispositivo azionato sul posto**, se lo aggiungi: interruttore, luce, pulsante, contatto di apertura.
- **Un sensore di presenza**, attivo per 5 minuti, oppure due volte in mezz'ora. Un passaggio breve non conta.

Ogni dispositivo conta per la zona della sua stanza. Se non è in una finestra indicata, assegnalo all'area giusta in Home Assistant.

### Cosa non conta

- Un comando passato da Home Assistant: schermo, app Home Assistant, assistente vocale, automazione, scena, altra integrazione. La persona potrebbe essere altrove.
- Un dispositivo che agisce allo stesso minuto quasi ogni giorno. È un orologio.
- Ciò che succede di notte, dopo il Comfort della sera, nella mezz'ora che segue un Comfort (stai uscendo) e nell'ora che ne precede uno (si sta già preparando).
- Ciò che succede durante un'assenza in programma, a meno che tu non spunti **Rileva anche durante un'assenza in programma**.
- Una casa vuota, se indichi le **Persone di casa**: il programma riprende un quarto d'ora dopo che è uscita l'ultima persona.

Se spegni il Comfort temporaneo di una zona, si ferma anche la presenza, fino alla mezza giornata successiva.

### I limiti

Una tapparella aperta quando esci, più di mezz'ora dopo la fine del Comfort, scalda la zona per niente fino alle 14:00. Allunga **Attesa dopo un Comfort**, oppure indica le persone di casa.

Un comando dato dall'app del produttore della tapparella, o dalle sue programmazioni, non passa da Home Assistant. Disgelo lo prende per un gesto sul posto. Meglio comandare queste tapparelle da Home Assistant. Un timer integrato in una tapparella viene preso per una persona nei primi tre giorni.

> **Radiatori elettrici**
>
> ## Gestione dei carichi
>
> Quando la casa supera la potenza scelta, Disgelo mette in attesa alcuni radiatori, a partire dalle stanze meno fredde. Li riaccende uno alla volta, dopo almeno 3 minuti. Se la casa consuma molto a lungo, le stanze si scaldano a turno.
>
> Serve un contatore che comunichi a Home Assistant la potenza di tutta la casa, almeno una volta al minuto. Sceglilo in **Configura**, **Gestione dei carichi**, con un limite un po' più basso della potenza del tuo contratto.
>
> Se il contatore non risponde più per 10 minuti, la gestione dei carichi si ferma e un avviso lo segnala. Il magnetotermico del quadro elettrico resta l'unica protezione del tuo impianto. In simulazione, la gestione dei carichi non tocca nessun radiatore.

Queste funzioni sono state provate in simulazione. Segui il loro registro nei primi giorni.
