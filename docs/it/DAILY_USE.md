# Usare Disgelo

## Le pagine di Disgelo

Apri **Disgelo** nella barra laterale. L'icona e le pagine seguono la stagione: il riscaldamento, oppure la protezione dal caldo.

![Le pagine di Disgelo nella stagione del riscaldamento e in quella della protezione, con ciò che ci puoi fare](../images/it/panneau.svg)

La stagione cambia da sola. Disgelo passa in protezione dopo 5 giorni senza riscaldamento, se è in arrivo il caldo. Torna al riscaldamento appena si accende in una stanza. Puoi anche sceglierla tu in **Impostazioni**. Il riscaldamento e le tapparelle funzionano allo stesso modo nei due casi.

Con una pompa di calore, la pagina **Pompa di calore** è sempre presente.

## Aprire le finestre al momento giusto

In protezione, la pagina **Home** indica la prossima fascia oraria in cui aprire rinfresca la casa. Se hai scelto un telefono, Disgelo invia:

- la previsione della sera, alle 21:00 all'inizio. Se bisogna aprire prima, parte 30 minuti prima dell'apertura;
- una notifica al momento giusto, per aprire e poi per richiudere.

Fino a 7 giorni prima di un forte caldo, consiglia di arieggiare se la casa conserva questo fresco. Puoi disattivarlo in **Impostazioni**.

## La settimana abituale

Pagina **Programma**: scegli la zona con i pulsanti in alto. Tocca o fai scorrere il dito sulle mezz'ore in cui vuoi avere caldo, poi premi **Salva**. Una casella arancione è in Comfort, il resto in Eco. **Annulla** scarta le tue modifiche. La prima volta serve un account amministratore di Home Assistant.

All'inizio viene proposta una settimana tipo. Dal martedì al venerdì, i giorni seguono il lunedì; la domenica segue il sabato. Un giorno modificato mostra «modificato» e un link «segui lunedì» (o «segui sabato»). Questo link gli ridà il programma del lunedì (o del sabato).

Una zona senza settimana salvata resta in Antigelo, con un avviso.

## Le eccezioni

Sotto la griglia, il calendario contiene ciò che esce dall'ordinario. L'integrazione lo legge e non ci scrive mai.

![In alto la griglia, al centro il calendario delle eccezioni, in basso il risultato](../../custom_components/chauffage_predictif/schemas/it/semaine.svg)

Crea un evento che ha come titolo una modalità: Comfort, Eco, Assente o Antigelo.

- **Vacanze**: un evento Assente per tutta la durata.
- **Giorno festivo**: un evento Comfort negli orari che vuoi. Indica l'ora in cui vuoi avere caldo, non l'ora di accensione.
- Più zone: il titolo inizia con il codice della zona, ad esempio «Giorno - Assente».

Assente e Antigelo hanno la precedenza sulla griglia. Tra i due, vince la temperatura impostata più bassa. Un titolo non riconosciuto viene ignorato e segnalato una volta.

Con un calendario online (iCloud, Google, CalDAV), aggiungi o modifica l'evento nell'app Calendario del tuo telefono.

## Impostare le temperature

Pagina **Programma**, in basso: Comfort, Eco, Assente, Antigelo. Nella pagina **Impostazioni** trovi **Riscaldamento generale** (spegne tutto), **Modalità reale** e **Apprendimento**, poi le impostazioni fini: **Durata minima di un ciclo**, **Finestra aperta: calo**, **Finestra aperta: durata** e **Attesa del sole**.

Con una pompa di calore, le temperature della climatizzazione si impostano nella pagina **Pompa di calore**.

## Le funzioni facoltative

Pagina **Impostazioni**, pulsante **Funzioni**: una scheda per funzione, con la sua utilità e ciò che serve. Premi **Attiva**, **Salva le scelte** o **Disattiva**. L'integrazione si ricarica in pochi secondi, senza riavviare Home Assistant. Se disattivi una funzione, ciò che ha imparato viene conservato. Solo un amministratore può cambiare queste funzioni.

- **Climatizzazione** (pompa di calore): vedi [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md).
- **Tapparelle**: vedi [SHUTTERS.md](SHUTTERS.md).
- **Presenza**, e **Gestione dei carichi** dei radiatori elettrici: vedi [PRESENCE.md](PRESENCE.md), con il Comfort temporaneo.
- **Umidità**: riconosce docce e notti nelle stanze con un sensore di umidità.
- **Monitoraggio di batterie e segnale**: avvisa prima di un guasto. Dopo un cambio di batteria, premi il pulsante del dispositivo nella pagina **Batterie e segnale**.
- **Prove durante l'assenza**: brevi prove di riscaldamento quando la casa è vuota, entro un budget di ore.
- **Termometro esterno** e **Notifiche**.

> **Riscaldamento ad acqua**
>
> **Monitoraggio del gas**: consumo e costo per giorno, settimana e mese, abbonamento escluso. Le letture di GRDF arrivano 2 o 3 giorni dopo.

## Avvisi e cosa fare

La scheda **Notifiche** della pagina **Impostazioni** regola i messaggi del telefono. Ogni messaggio è disattivato, standard o urgente. Una notifica urgente appare anche con una Full immersion attiva (iPhone). Ogni tipo è «Attive» (a qualsiasi ora) o «Limitate» (disattivate negli orari mostrati). In quel caso le urgenti possono arrivare come standard. Un guasto segnalato in quegli orari viene inviato dopo.

Gli avvisi compaiono in **Impostazioni, Riparazioni**.

| Avviso | Cosa fare |
|---|---|
| Nessun calendario scelto, o il calendario non esiste più | Scegline uno nell'avviso. |
| Il tuo calendario non risponde più | Nulla: l'avviso scompare quando risponde. Il riscaldamento segue solo la griglia. |
| Una stanza non è in nessuna zona | Mettila in una zona. |
| Un'impostazione è più bassa del consigliato | Alzala nella pagina **Impostazioni**, oppure ignora: non blocca nulla. |
| L'apprendimento è in pausa da troppo tempo | Premi **Riprendi** quando l'avviso lo propone. |
| Molti comandi radio | Controlla batterie e segnale nella pagina **Batterie e segnale**. |
| Il calcolo non è più in funzione | Ricarica l'integrazione dalla sua pagina. |
| Riavvio necessario | Riavvia Home Assistant. |

> **Riscaldamento ad acqua**
>
> | Avviso | Cosa fare |
> |---|---|
> | Il riscaldamento è bloccato per sicurezza | Controlla caldaia, valvole e termometri, poi **Riarma**. |
> | Il riscaldamento è in pausa per precauzione | Aspetta: riprende da solo. Dopo tre tentativi falliti di seguito, si blocca. |
> | Una testina non ha superato la prova | Rifai la prova, oppure conferma in **Messa in servizio**. |
> | Il relè rifiuta lo spegnimento di sicurezza | **Disattiva** lo spegnimento di sicurezza, oppure aggiorna il relè. |
> | Un'automazione interviene sulla caldaia o sulle testine | Disattivala: contraddice l'integrazione. |

> **Radiatori elettrici**
>
> | Avviso | Cosa fare |
> |---|---|
> | Un radiatore non ha superato la prova | Rifai la prova, oppure conferma in **Messa in servizio**. |
> | L'integrazione non è più in funzione | Riattivala in **Impostazioni, Dispositivi e servizi**. |
> | Disgelo spegne i tuoi radiatori e non li comanda più | **Modalità reale** è appena stata spenta: metti in funzione un altro riscaldamento. |
> | Un'automazione interviene sul relè di un radiatore | Disattivala: contraddice l'integrazione. |

> **Pompa di calore**
>
> | Avviso | Cosa fare |
> |---|---|
> | Un'unità non ha superato la prova | Rifai la prova, oppure conferma in **Messa in servizio**. |
> | Un'unità non segue i comandi, o è irraggiungibile | Prova il telecomando, poi controlla il wifi e il collegamento. |
> | Una programmazione o la modalità vacanze del produttore è attiva | Disattivala nell'app del produttore. |
> | Un'automazione interviene su un'unità | Disattivala: contraddice l'integrazione. |
> | Due unità sono impostate in modalità opposte | Mettile nella stessa modalità, oppure spegni una delle due. |
> | La climatizzazione funziona senza raffrescare | Chiudi finestre e porte, spegni Econo e l'occhio intelligente. |
> | Un'unità tenuta a mano lascia una stanza fredda | **Restituisci il comando a Disgelo**, pagina **Pompa di calore**. |
> | Raggiunto il numero massimo di comandi al giorno | Nulla: tutto riprende a mezzanotte. |
> | Disgelo non comanda più le tue unità | Riattiva l'integrazione: le unità mantengono l'ultima impostazione. |

## Domande frequenti

### La stanza mantiene la sua temperatura?

Pagina **Stanze**, **Ultime 24 ore**: la differenza abituale e il superamento più grande durante il Comfort. La prima ora di ogni Comfort non conta.

### Perché una stanza non si riscalda?

Pagina **Stanze**: la riga «Perché?» indica il motivo.

### Un guasto o una prova a mano falsa l'apprendimento

Accendi **Misure disturbate** (pagina **Impostazioni**). Spegni l'interruttore solo quando il riscaldamento è fermo e non è prevista nessuna accensione entro 2 ore.

### Come misuro l'orientamento di una finestra?

Metti la bussola del telefono di fronte al vetro e leggi l'angolo.

![Una rosa dei venti per scegliere l'orientamento del vetro](../../custom_components/chauffage_predictif/schemas/it/orientation.svg)

### Come aggiungo una stanza o una finestra?

Dalla pagina dell'integrazione: aggiungi la stanza, oppure **Riconfigura** quella esistente.

### Come torno alla simulazione?

Spegni **Modalità reale**. Disgelo ferma il riscaldamento, poi non invia più alcun comando: rimetti in funzione il vecchio riscaldamento, altrimenti la casa non è più riscaldata. Con una pompa di calore, le unità mantengono l'ultima impostazione.

### Quanto tempo serve per imparare?

L'integrazione parte da valori medi e si affina stanza per stanza, nel corso delle settimane. Il modello preciso entra in uso solo dopo 7 giorni di apprendimento.

### Posso conservare la memoria di un vecchio sistema di riscaldamento?

Sì: **Configura**, **Memoria appresa**. Non viene cancellato nulla, la vecchia memoria viene archiviata.

### Serve un account Claude?

No. Esiste un aiuto facoltativo: [VOLET_CLAUDE.md](../VOLET_CLAUDE.md).

Per capire le decisioni: [HOW_IT_WORKS.md](HOW_IT_WORKS.md).
