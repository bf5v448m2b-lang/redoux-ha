# Guida al riscaldamento ad acqua

Pavimento radiante o radiatori ad acqua, dall'acquisto alla modalità reale. Radiatori elettrici: [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

## 1. Cosa ti serve

Serve Home Assistant 2026.12 o più recente. I tuoi dispositivi ci sono già, ognuno assegnato alla sua stanza.

![Il principio: termometri e testine informano l'integrazione, che comanda le testine e il relè](../../custom_components/chauffage_predictif/schemas/it/principe.svg)

- Una chiavetta Zigbee, ad esempio SONOFF ZBDongle-E.
- Un termometro per stanza, a circa 1,5 m di altezza, lontano dal sole diretto, dalle finestre e dal riscaldamento. Meglio con batterie AA o AAA, che esistono anche ricaricabili: SONOFF SNZB-02B o SNZB-02DR2 (AAA).
- Una testina termostatica Zigbee per ogni radiatore o circuito del pavimento radiante, ad esempio SONOFF TRVZB (3 batterie AA).
- Un relè, collegato al posto del termostato ambiente. Quale scegliere lo dice il libretto della caldaia:

| Ingresso termostato della caldaia | Relè |
|---|---|
| Contatto pulito, senza tensione (il caso più comune) | SONOFF MINI-ZBD |
| 230 V | SONOFF ZBMINIR2 (con neutro) |

Nel dubbio, chiedi a un tecnico della caldaia: un relè a 230 V su un ingresso a bassa tensione distrugge la scheda elettronica della caldaia.

Dettagli, monitoraggio del gas ed errori da evitare: [WATER_HARDWARE.md](WATER_HARDWARE.md).

### Sicurezza

Disgelo comanda il tuo riscaldamento. Non sostituisce i dispositivi di sicurezza del tuo impianto: devono restare al loro posto e funzionare senza Home Assistant (protezione contro il surriscaldamento della caldaia, termostato di sicurezza del pavimento radiante, valvola di sicurezza). Un computer può bloccarsi, un relè può restare incollato, un collegamento radio può interrompersi.

Installi e usi questa integrazione sotto la tua responsabilità, senza garanzia. In caso di dubbio sulla tua caldaia, chiedi consiglio a un tecnico della caldaia.

- Collega il relè al posto del termostato ambiente, all'ingresso previsto dal produttore (contatto pulito). Mai all'alimentazione elettrica della caldaia.
- Scegli un relè che resti spento (contatto aperto) al ritorno della corrente.
- Pavimento radiante: temperatura di mandata limitata a circa 35 °C, sulla caldaia o con una valvola miscelatrice. Rimetti il termostato di sicurezza del pavimento in serie con il relè.
- Lascia che la caldaia regoli da sola la temperatura dell'acqua e le sue protezioni. Nessun funzionamento forzato a mano in modalità reale.
- Un circolatore che pompa contro valvole tutte chiuse si consuma e può scaldarsi. Serve una valvola di by-pass oppure un radiatore senza testina, a meno che la caldaia non fermi da sola la sua pompa.

![La caldaia mantiene la sua protezione interna; il termostato del pavimento è in serie con il relè](../../custom_components/chauffage_predictif/schemas/it/securite.svg)

## 2. Installare

In **Impostazioni, Marketplace**, aggiungi il repository da un link: `https://github.com/bf5v448m2b-lang/redoux-ha`. Il Marketplace può chiederti di collegare un account GitHub. Installa «Warm Spell (Redoux)», poi riavvia Home Assistant se lo chiede.

## 3. Rispondere alla procedura guidata

**Impostazioni, Dispositivi e servizi, Aggiungi integrazione**, «Warm Spell (Redoux)»: 15 minuti. Da ogni schermata puoi tornare indietro senza perdere ciò che hai inserito.

Alcune schermate spiegano soltanto: leggi, poi conferma. In queste, invece, devi scegliere:

1. «Benvenuto»: lascia spuntato **Inizia in osservazione (consigliato)**.
2. «Cosa vuoi»: pavimento o radiatori ad acqua. Per le tapparelle: [SHUTTERS.md](SHUTTERS.md).
3. «Sicurezza: da leggere prima di continuare»: leggi, poi spunta la casella.
4. «Caldaia»: scegli il suo relè, oppure **La caldaia funziona da sola**. Se il relè ha un timer interno, spunta **Attiva lo spegnimento di sicurezza**.
5. «Testine termostatiche»: mantieni i valori trovati.
6. «Meteo»: scegli le previsioni.
7. «Temperature di partenza»: Comfort, Eco, Assente, Antigelo.
8. «Stanze trovate»: togli la spunta a quelle da aggiungere più tardi.
9. «Stanza 1 di N», poi le successive: nome, termometro, testine, finestre.
10. «Le tue zone di riscaldamento»: scegli **Una zona per tutte le stanze** se gli orari sono gli stessi dappertutto.
11. «Calendario delle eccezioni»: **Crea un calendario «Riscaldamento» per le tue eccezioni (consigliato)**.
12. «Opzioni»: mantieni le scelte proposte. Potrai cambiare tutto più tardi nella pagina **Funzioni**.

![Il relè acceso chiude il suo contatto e la caldaia si avvia](../../custom_components/chauffage_predictif/schemas/it/chaudiere.svg)

Hai finito quando **Disgelo** compare nella barra laterale.

## 4. Impostare la settimana

1. Apri **Disgelo** nella barra laterale, pagina **Programma**. Una settimana è già proposta.
2. Tocca le mezz'ore in cui vuoi avere caldo, oppure fai scorrere il dito. Arancione: Comfort. Il resto: Eco.
3. Premi **Salva**. Altrimenti la casa resta in Antigelo. La prima volta serve un account amministratore di Home Assistant.

Hai finito quando «A che punto sei?», nella pagina **Home**, non ti chiede più di salvare la settimana.

## 5. Lascia simulare per 3 giorni

L'integrazione calcola tutto, ma non accende e non spegne nulla. Il tuo riscaldamento attuale continua a funzionare.

Nella pagina dell'integrazione apri **Configura**, poi **Modalità di funzionamento**, e spunta **Passa alla simulazione**.

![Passaggio 2 di 3: simulare](../../custom_components/chauffage_predictif/schemas/it/trois_temps_simulation.svg)

«A che punto sei?» mostra il tempo rimanente. In **Stanze**, «Perché?» spiega ogni decisione: se ti sembra assurda, controlla prima il termometro.

## 6. Fare le prove

Sul posto, in una casa riscaldata.

1. Relè spento (contatto aperto), una testina aperta: la caldaia non scalda.
2. Relè acceso (contatto chiuso), una testina aperta: la caldaia parte in pochi minuti e il tubo della stanza diventa caldo.
3. Subito dopo un ciclo di riscaldamento, con il relè spento e tutte le testine chiuse: se il circolatore gira ancora dopo qualche minuto, verifica che l'acqua possa passare (by-pass o radiatore senza testina).
4. Togli la corrente al relè, poi ridagliela: il relè deve restare spento.
5. Pavimento radiante: mentre il riscaldamento è acceso, l'acqua di mandata non supera il limite impostato.
6. Se il tuo relè ha un timer interno, attiva lo spegnimento di sicurezza del relè (Configura, Caldaia), poi ferma Home Assistant mentre il riscaldamento è acceso: il relè deve spegnersi da solo entro il tempo impostato.

La prova delle testine si fa dopo, da Configura, Prova delle testine. Spunta **Sono vicino ai radiatori e posso toccarli**, scegli le testine, conferma. Ognuna deve scaldare in meno di 3 minuti, poi richiudersi.

![Si apre la testina: deve scaldare in meno di 3 minuti, poi la si riporta allo stato di prima](../../custom_components/chauffage_predictif/schemas/it/essai_tetes.svg)

Poi, per 30 minuti, verifica che nessuna testina si richiuda da sola quando il radiatore è caldo. Non fare questa prova in una casa fredda: con una correzione di temperatura di −6 °C, una testina a 11 °C crede di essere a 5 °C e non si chiude più.

## 7. Passare alla modalità reale

Prima ferma il tuo vecchio sistema.

1. **Configura**, **Messa in servizio**: la prova e i 3 giorni vengono verificati in automatico. Spunta il resto solo se è vero.
2. Pagina **Impostazioni**: accendi **Modalità reale**.

![Quattro condizioni prima della modalità reale](../../custom_components/chauffage_predictif/schemas/it/mise_en_service.svg)

Hai finito quando «A che punto sei?» annuncia «Passaggio 3 di 3: comandare». Per tornare indietro, spegni **Modalità reale**. Disgelo spegne allora la caldaia e non invia più nulla: rimetti in funzione il vecchio riscaldamento.

## 8. E se qualcosa non va

| Segnale | Causa probabile | Cosa fare |
|---|---|---|
| «Nessuna misura di temperatura» | Batteria del termometro scarica | Cambia la batteria. |
| Zona in Antigelo | Settimana non salvata | **Programma**, **Salva**. |
| «Una testina non ha superato la prova» | Testina troppo lontana dal segnale | Rifai la prova da vicino, altrimenti conferma in **Messa in servizio**. |
| Il circolatore gira dopo il riscaldamento | L'acqua non passa più | Aggiungi un by-pass o un radiatore senza testina. |
| «Il riscaldamento è bloccato per sicurezza» | Riscaldamento acceso senza aumento di temperatura | Controlla caldaia, valvole e termometri, poi **Riarma**. |
| Casa fredda: le testine non si chiudono più | Correzione negativa troppo forte | Alza la temperatura Assente o riduci la correzione. |

Continua: [DAILY_USE.md](DAILY_USE.md).
