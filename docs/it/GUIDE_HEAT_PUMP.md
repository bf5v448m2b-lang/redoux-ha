# Guida alla pompa di calore aria-aria

Unità a parete o a pavimento («split»), per riscaldare d'inverno e, se vuoi, climatizzare d'estate. Altri tipi di riscaldamento: [GUIDE_WATER.md](GUIDE_WATER.md), [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

> Questo tipo di riscaldamento è stato provato in simulazione, mai su un apparecchio vero. Controlla le decisioni di Disgelo prima di affidargli le tue unità, e tieni un telecomando a portata di mano.

## 1. Cosa ti serve

Home Assistant 2026.12 o più recente, con i tuoi dispositivi già assegnati alle stanze.

![Per tutti, una chiavetta Zigbee e un termometro per stanza; per la pompa di calore, unità collegate a Home Assistant](../../custom_components/chauffage_predictif/schemas/it/prerequis_pac.svg)

- Unità visibili in Home Assistant come termostati. Va bene qualsiasi marca, se la sua integrazione permette di accenderle, spegnerle e regolarle.
- Un termometro per stanza, a circa 1,5 m di altezza, lontano dal sole diretto e dal getto d'aria dell'unità. Quello dell'unità misura l'aria vicino al soffitto: Disgelo impara la differenza e corregge la temperatura impostata.

### Sicurezza

Disgelo agisce come un telecomando. Le protezioni della pompa di calore restano nell'apparecchio e funzionano senza Home Assistant.

- Se Home Assistant o internet si ferma, ogni unità mantiene l'ultima impostazione. Nulla la spegne al posto tuo.
- La manutenzione, il collegamento elettrico e il refrigerante spettano a un professionista.

Installi e usi questa integrazione sotto la tua responsabilità, senza garanzia.

## 2. Collegare le unità a Home Assistant

### Unità Daikin recenti: con Onecta

È il caso normale per le unità FTXA-C (Stylish). Il loro wifi integrato, nelle versioni conosciute a oggi (fino alla 2.6.3), non permette nessun comando diretto tramite la tua rete. I comandi passano da internet.

![I comandi vanno da Disgelo a Home Assistant, ai server di Daikin, poi alle unità; lo stato torna per la stessa strada](../images/it/pac_liaison.svg)

1. Nell'app Onecta, aggiungi ogni unità. Usa il wifi a 2,4 GHz e una password senza caratteri speciali.
2. Crea un account su `developer.cloud.daikineurope.com`, con lo stesso indirizzo e lo stesso metodo di accesso che usi in Onecta.
3. Su quel sito crea un'applicazione. Indirizzo di ritorno: `https://my.home-assistant.io/redirect/oauth`. Annota l'identificativo e il segreto, senza darli a nessuno.
4. Nel Marketplace di Home Assistant, installa «Daikin Onecta», versione 6 o più recente, poi riavvia Home Assistant.
5. **Impostazioni, Dispositivi e servizi, Aggiungi integrazione**, «Daikin Onecta»: inserisci l'identificativo e il segreto, poi accetta l'accesso.

Hai finito quando ogni unità compare e puoi cambiarne la temperatura da Home Assistant.

Daikin permette 200 scambi al giorno. La lettura dello stato delle unità ne usa circa la metà, con le impostazioni originali dell'integrazione. Disgelo si ferma a 60 per i suoi comandi e ne tiene da parte 10 per le finestre aperte e il gelo. Una modifica fatta dal telecomando può metterci da 10 a 30 minuti a comparire.

### Altre unità

Alcune unità Daikin meno recenti e altre marche si comandano direttamente tramite la tua rete. È più veloce e funziona senza internet. Prova l'integrazione della tua marca in Home Assistant.

La versione del wifi, o «firmware», si legge nelle informazioni dell'unità in Onecta e, una volta collegata l'unità, nella pagina del dispositivo in Home Assistant.

## 3. Disattivare le altre programmazioni

1. Disattiva le programmazioni orarie nell'app del produttore e i timer di ogni telecomando (spia arancione). Disgelo non vede questi timer.
2. Disattiva l'occhio intelligente (sensore di movimento) su ogni unità Daikin: dopo 20 minuti senza movimento, sposta la temperatura di 2 °C in riscaldamento e di 1 o 2 °C in climatizzazione, senza dirlo a Home Assistant.
3. Disattiva la modalità vacanze di Onecta. Per le tue assenze, usa **Assente** nel tuo programma.
4. Chiedi al tuo installatore di lasciare disattivata la funzione «priorità locale». Se è attiva, è una sola unità a scegliere la modalità.

Le unità interne collegate alla stessa unità esterna scaldano o raffrescano insieme. La prima accesa impone la sua modalità. Perciò Disgelo ferma tutte le unità prima di cambiare modalità.

![Per passare dal freddo al caldo, tutte le unità si fermano, poi quelle che servono ripartono in riscaldamento](../images/it/pac_un_mode.svg)

Una spia lampeggiante su un'unità accesa nell'altra modalità non è un guasto: l'unità aspetta.

## 4. Installare e rispondere alla procedura guidata

Installa «Warm Spell (Redoux)» come nel [capitolo 2 della guida elettrica](GUIDE_ELECTRIC.md#2-installare). Poi **Impostazioni, Dispositivi e servizi, Aggiungi integrazione**, «Warm Spell (Redoux)»: 15 minuti.

1. «Benvenuto»: lascia spuntato **Inizia in osservazione (consigliato)**.
2. «Cosa vuoi»: **Pompa di calore aria-aria (split)**.
3. «Sicurezza: da leggere prima di continuare»: leggi, poi spunta la casella.
4. «Stanza 1 di N», poi le successive: nome, termometro, **Unità di questa stanza**, finestre.
5. «Unità esterna»: lascia la casella senza spunta se tutte le tue unità sono collegate allo stesso apparecchio esterno.
6. Nelle altre schermate, mantieni le scelte proposte.

Poi apri **Disgelo** nella barra laterale, pagina **Programma**. Tocca le mezz'ore di Comfort, poi **Salva**. Altrimenti la casa resta in Antigelo. La prima volta serve un account amministratore di Home Assistant.

## 5. Simulare, provare, comandare

1. **Configura**, **Modalità di funzionamento**, spunta **Passa alla simulazione**. Per 3 giorni, Disgelo annota cosa avrebbe fatto. Tu continui a regolare le tue unità.
2. Leggi la pagina **Pompa di calore**: la modalità, una riga per unità con il suo motivo, i comandi del giorno e il registro.
3. **Configura**, **Prova delle unità**, con meno di 24 °C fuori e nessuna unità in climatizzazione. Resta lì vicino per sentire l'aria calda.
4. **Configura**, **Messa in servizio**: spunta le programmazioni disattivate, se è vero.
5. Pagina **Impostazioni**: accendi **Modalità reale**.

![Si chiede all'unità di scaldare, lei mostra il comando ricevuto, poi torna come era prima](../../custom_components/chauffage_predictif/schemas/it/essai_pac.svg)

Per tornare indietro, spegni **Modalità reale**: le unità mantengono l'ultima impostazione, sta a te cambiarla.

### Puoi sempre usare il telecomando

| Tu cambi | Cosa fa Disgelo |
|---|---|
| Spegnimento | L'unità resta spenta fino al prossimo Comfort, o finché non la riaccendi tu. |
| Modalità | La mantiene e regola solo la temperatura. Riprende il comando all'inizio di un'assenza, oppure dopo 2 ore se questa modalità lascia delle stanze senza riscaldamento o senza fresco. |
| Modalità automatica | Dopo 3 minuti imposta il riscaldamento o la climatizzazione: l'automatico del produttore cambierebbe modalità da solo. |
| Temperatura, al massimo 1 °C di differenza | La mantiene fino al cambio di periodo. |
| Temperatura, più di 1 °C di differenza | Rimette la sua temperatura dopo 3 minuti. |
| Ventilazione | La mantiene. |
| Potenza massima (Powerful) | Aspetta la fine. |

- Con Onecta, Disgelo vede la tua modifica con un ritardo di 10 minuti al massimo di giorno, 30 di notte. I 3 minuti partono da quando la vede. Se nello stesso momento invia un comando, rifai la tua modifica.
- La differenza si calcola rispetto alla temperatura inviata all'unità, visibile in Home Assistant. Spesso è più alta di quella della stanza: l'unità misura l'aria vicino al soffitto.
- A ogni pressione, un telecomando può inviare di nuovo tutte le sue impostazioni. Guarda prima il suo schermo.
- **Restituisci il comando a Disgelo**, nella pagina **Pompa di calore**, cancella tutte le tue scelte.
- **Ripresa al Comfort** è accesa all'inizio. Se la spegni, l'unità aspetta che la riaccenda tu, con un promemoria dopo 24 ore se la stanza ha bisogno di riscaldamento.
- **Unità comandate**: spegni l'interruttore di un'unità e Disgelo non le invia più nulla, neanche quando fa molto freddo.
- **Ventilazione silenziosa** sceglie la velocità più silenziosa dalle 22:00 alle 7:00. Non tocca una velocità che hai scelto tu.
- Sotto gli 8 °C in una stanza, un'unità comandata riparte in riscaldamento in ogni caso.

## 6. L'inverno, l'estate

### L'inverno

Ogni unità scalda prima dell'ora che vuoi, poi mantiene la temperatura impostata riducendo la potenza. Si ferma se la stanza supera di 1 °C l'obiettivo. Lo sbrinamento interrompe l'aria calda per qualche minuto: è normale.

### L'estate

La climatizzazione è spenta all'inizio. Attivala nella pagina **Funzioni**, poi imposta Comfort ed Eco nella pagina **Pompa di calore** (26 e 28 °C all'inizio). La stessa griglia vale tutto l'anno: Comfort significa fresco d'estate. In caso di assenza in programma nel calendario, resta tutto spento.

Preferisci avviarla tu? Spegni **Avvio automatico**: Disgelo mantiene allora la temperatura delle unità accese dal telecomando.

Non arieggiare mentre è in funzione. Le FTXA-C non rilevano una finestra aperta. Se nella stanza hai indicato un contatto finestra, l'unità si ferma dopo 2 minuti, poi riparte quando chiudi. Altrimenti, Disgelo ti avvisa se la stanza non si rinfresca più.

Se Disgelo comanda anche le tue [tapparelle](SHUTTERS.md), le chiude prima di climatizzare.

Lasci la funzione spenta? La climatizzazione la gestisci tutta tu, temperatura compresa. Disgelo la ferma solo se una stanza ha bisogno di riscaldamento quando fuori fa fresco.

### Le mezze stagioni

Disgelo aspetta 6 ore tra il riscaldamento e la climatizzazione. Dopo una mattina riscaldata, il fresco può quindi arrivare solo la sera: chiudi le tapparelle o arieggia. Se la media prevista su 24 ore è sotto i 10 °C, non climatizza, nemmeno in una stanza al sole, e il riscaldamento non aspetta.

## 7. I limiti

- Finora nessuna prova su un apparecchio vero. Il modello di casa usato nei test è semplice.
- Con Onecta, un comando dipende da internet e dai server di Daikin. Una finestra aperta non ferma subito l'unità.
- Un'unità esterna con più unità interne non può scendere a una potenza molto bassa. Nelle mezze stagioni può funzionare a brevi cicli. Disgelo accende solo le stanze che lo richiedono.
- Il sensore termico delle FTXA, che individua le zone calde e fredde della stanza, serve all'unità per orientare l'aria. Onecta non trasmette questa mappa, e Disgelo non tocca il getto d'aria.
- Una stanza senza misura di temperatura non viene climatizzata. D'inverno, la sua unità si regola da sola.

| Segnale | Causa probabile | Cosa fare |
|---|---|---|
| Spia lampeggiante, niente aria | Un'altra unità funziona nell'altra modalità | Mettile nella stessa modalità. |
| «Un'unità non segue i comandi» | Collegamento o programmazione del produttore | Prova il telecomando, poi controlla il collegamento e le programmazioni. |
| «Un'unità è irraggiungibile da più di un'ora» | Wifi, corrente o server del produttore | Controlla Onecta, poi il wifi. |
| «Raggiunto il numero massimo di comandi al giorno» | Un altro programma cambia le impostazioni | Disattivalo. Tutto riprende a mezzanotte. |

Continua: [DAILY_USE.md](DAILY_USE.md).
