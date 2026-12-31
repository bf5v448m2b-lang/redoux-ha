# Guida ai radiatori elettrici

Un relè per radiatore, dall'acquisto alla modalità reale. Riscaldamento ad acqua (pavimento radiante, caldaia): [GUIDE_WATER.md](GUIDE_WATER.md). Pompa di calore aria-aria: [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md).

## 1. Cosa ti serve

Home Assistant 2026.12 o più recente, con i tuoi dispositivi già assegnati alle stanze.

![Per tutti, una chiavetta Zigbee e un termometro per stanza; per i radiatori, un relè Zigbee per radiatore](../../custom_components/chauffage_predictif/schemas/it/prerequis_electrique.svg)

- Una chiavetta Zigbee, ad esempio SONOFF ZBDongle-E.
- Un termometro per stanza, a circa 1,5 m di altezza, lontano dal sole diretto, dalle finestre e dal radiatore. Meglio con batterie AA o AAA, che esistono anche ricaricabili: SONOFF SNZB-02B o SNZB-02DR2 (AAA).
- Un relè Zigbee per radiatore, scelto in base alla potenza:

| Radiatore | Relè |
|---|---|
| Fino a 1500 W | SONOFF ZBMINIR2 (10 A, con neutro) |
| Fino a 2500 W | SONOFF MINI-ZB1GS (16 A) |
| Collegato a una presa | presa SONOFF S60ZBTPF (16 A, presa francese) |

Un radiatore scalda per ore senza fermarsi: tieni un certo margine. Un modello da 2000 W assorbe 8,7 A. Non usare né ciabatte né prolunghe.

### Sicurezza

Disgelo comanda il tuo riscaldamento. Non sostituisce i dispositivi di sicurezza del tuo impianto: devono restare al loro posto e funzionare senza Home Assistant (protezione contro il surriscaldamento del radiatore). Un computer può bloccarsi, un relè può restare incollato, un collegamento radio può interrompersi.

Installi e usi questa integrazione sotto la tua responsabilità, senza garanzia. In caso di dubbio sul tuo impianto, chiedi consiglio a un elettricista.

- Imposta il termostato di ogni radiatore su una temperatura fissa, sopra la tua temperatura Comfort: ad esempio 23 °C. La regolazione la fa il relè; se il relè restasse incollato, il termostato del radiatore spegnerebbe a 23 °C.
- Il relè deve sopportare la corrente del radiatore, con un certo margine: non superare l'80% della corrente indicata sul relè. Corrente = potenza ÷ 230.
- Al ritorno della corrente, il relè deve restare spento. Impostalo così in Home Assistant (comportamento all'accensione: spento).
- Il collegamento a 230 V deve rispettare le norme elettriche del tuo paese (in Italia, la norma CEI 64-8). Se non sei qualificato, fallo fare a un elettricista.

![Il relè accende o spegne il radiatore; il suo termostato, impostato su una temperatura fissa, resta la protezione](../../custom_components/chauffage_predictif/schemas/it/securite_electrique.svg)

## 2. Installare

In **Impostazioni, Marketplace**, aggiungi il repository da un link: `https://github.com/bf5v448m2b-lang/redoux-ha`. Il Marketplace può chiederti di collegare un account GitHub. Installa «Warm Spell (Redoux)», poi riavvia Home Assistant se lo chiede.

## 3. Rispondere alla procedura guidata

**Impostazioni, Dispositivi e servizi, Aggiungi integrazione**, «Warm Spell (Redoux)»: 15 minuti. Da ogni schermata puoi tornare indietro senza perdere ciò che hai inserito.

![I termometri informano l'integrazione, che comanda i relè dei radiatori](../../custom_components/chauffage_predictif/schemas/it/principe_electrique.svg)

Alcune schermate spiegano soltanto: leggi, poi conferma. In queste, invece, devi scegliere:

1. «Benvenuto»: lascia spuntato **Inizia in osservazione (consigliato)**.
2. «Cosa vuoi»: radiatori elettrici. Per le tapparelle: [SHUTTERS.md](SHUTTERS.md).
3. «Sicurezza: da leggere prima di continuare»: leggi, poi spunta la casella.
4. «Meteo»: scegli le previsioni.
5. «Temperature di partenza»: Comfort, Eco, Assente, Antigelo.
6. «Stanze trovate»: togli la spunta a quelle da aggiungere più tardi.
7. «Stanza 1 di N», poi le successive: nome, termometro, **Relè dei radiatori di questa stanza**, finestre.
8. «Le tue zone di riscaldamento»: scegli **Una zona per tutte le stanze** se gli orari sono gli stessi dappertutto.
9. «Calendario delle eccezioni»: **Crea un calendario «Riscaldamento» per le tue eccezioni (consigliato)**.
10. «Opzioni»: mantieni le scelte proposte. Potrai cambiare tutto più tardi nella pagina **Funzioni**.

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

1. Relè spento: il radiatore resta freddo.
2. Relè acceso: il radiatore scalda in pochi minuti.
3. Togli la corrente al relè, poi ridagliela: il relè deve restare spento.
4. Dopo un'ora di riscaldamento, tocca il relè o la sua presa: devono restare tiepidi. Se sono caldi, spegni tutto e prendi un relè più potente.

La prova dei radiatori si fa dopo, da Configura, Prova dei radiatori. Spunta **Sono vicino ai radiatori e posso toccarli**, scegli i radiatori, conferma. Ognuno deve scaldare in meno di 3 minuti, poi spegnersi.

![Si accende il radiatore: il relè deve rispondere in meno di 3 minuti, poi lo si riporta allo stato di prima](../../custom_components/chauffage_predictif/schemas/it/essai_radiateurs.svg)

## 7. Passare alla modalità reale

Prima ferma il tuo vecchio sistema.

1. **Configura**, **Messa in servizio**: la prova e i 3 giorni vengono verificati in automatico. Spunta la casella dei relè solo se sono installati e provati.
2. Pagina **Impostazioni**: accendi **Modalità reale**.

![Tre condizioni prima della modalità reale](../../custom_components/chauffage_predictif/schemas/it/mise_en_service_electrique.svg)

Hai finito quando «A che punto sei?» annuncia «Passaggio 3 di 3: comandare». Per tornare indietro, spegni **Modalità reale**. Disgelo spegne allora i tuoi radiatori e non invia più nulla: rimetti in funzione il vecchio riscaldamento, altrimenti la casa non è più riscaldata.

## 8. E se qualcosa non va

| Segnale | Causa probabile | Cosa fare |
|---|---|---|
| «Nessuna misura di temperatura» | Batteria del termometro scarica | Cambia la batteria. |
| Zona in Antigelo | Settimana non salvata | **Programma**, **Salva**. |
| «Un radiatore non ha superato la prova» | Relè irraggiungibile | Rifai la prova, altrimenti conferma in **Messa in servizio**. |
| «I radiatori sono stati spenti per sicurezza» | L'integrazione è disattivata | Riattivala in **Impostazioni, Dispositivi e servizi**. |

Il magnetotermico scatta spesso? Leggi la gestione dei carichi in [PRESENCE.md](PRESENCE.md).

Continua: [DAILY_USE.md](DAILY_USE.md).
