# Dispositivi per il riscaldamento ad acqua

Nessuna marca è obbligatoria: contano le funzioni. Per i radiatori elettrici, vedi [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

## Cosa serve

Home Assistant 2026.12 o più recente, con un gateway Zigbee: **ZHA** o **Zigbee2MQTT**. I dispositivi devono essere già aggiunti e assegnati alla loro stanza.

### Per tutti

- **Home Assistant** con una chiavetta Zigbee (ad esempio SONOFF ZBDongle-E).
- **Un termometro per stanza**, posto a circa 1,5 m di altezza, lontano dal sole diretto, dalle finestre e dal riscaldamento.
- **Batterie**: scegli per quanto possibile dispositivi a batterie AA o AAA.
- Esempi a batterie AAA: SONOFF SNZB-02B, SONOFF SNZB-02DR2.
- Potrai metterci batterie ricaricabili NiMH. Le batterie a bottone (CR2032, CR2450, CR2477) non si ricaricano. Con le ricaricabili, alcuni dispositivi segnalano la batteria scarica troppo presto: l'opzione Monitoraggio delle batterie lo sa e ne tiene conto.

### Riscaldamento ad acqua

- **Una testina termostatica Zigbee per ogni radiatore ad acqua o circuito del pavimento radiante.**
- **Un relè per la caldaia**, collegato al posto del termostato ambiente.
- Pavimento radiante: un limite di temperatura di mandata (circa 35 °C) e un termostato di sicurezza del pavimento.
- Esempio di testina: SONOFF TRVZB (3 batterie AA).
- Se l'ingresso termostato della tua caldaia richiede un contatto pulito (senza tensione, il caso più comune): SONOFF MINI-ZBD (contatto pulito, da 12 a 48 V, 1 A).
- Se è a 230 V: SONOFF ZBMINIR2 (10 A, con neutro).
- Lo dice il libretto della caldaia. Nel dubbio, chiedi a un tecnico della caldaia: un relè a 230 V su un ingresso a bassa tensione distrugge la scheda elettronica della caldaia.

### Monitoraggio del gas

- **Un contatore del gas intelligente Gazpar**, di GRDF.
- **L'integrazione «GrDF Gazpar»**, da installare dal Marketplace di Home Assistant, con il tuo account GRDF.
- Le letture arrivano 2 o 3 giorni dopo il consumo: gli ultimi giorni appaiono più tardi.
- Indica il prezzo del kWh in Configura, Opzioni e notifiche. Gli importi non comprendono l'abbonamento.
- Senza questo monitoraggio, il riscaldamento funziona allo stesso modo.

## Altri elementi

- **Termometro**: almeno una lettura ogni quarto d'ora, con una precisione di 0,1 °C o migliore. Un sensore di presenza non è adatto: letture rade e batteria che si scarica in fretta.
- **Meteo**: un'integrazione di previsioni orarie, ad esempio Météo-France. Senza un termometro esterno, la temperatura esterna arriva da lì.
- **Termometro esterno** (facoltativo): è l'aggiunta più utile. Mettilo all'ombra, mai contro il metallo, in un sacchetto chiuso o dietro una tapparella. Una tapparella chiusa disturba la radio: se il segnale cala di notte, la causa è la tapparella, non il freddo. Un termometro messo male è peggio di nessun termometro.
- **Batterie ricaricabili**: il monitoraggio delle batterie impara la loro autonomia reale. Riconosce una batteria ricaricabile dalla tensione.
- **Relè con timer interno** (facoltativo, ZHA): il relè si spegne da solo se Home Assistant si ferma. Serve un firmware recente. Un relè troppo vecchio rifiuta il timer: un avviso lo segnala e propone di disattivarlo. Zigbee2MQTT non comanda questo timer.

## Errori da evitare

- **Testine che si chiudono da sole.** Una testina montata vicino a un radiatore caldo può credere di aver già raggiunto la temperatura. Una correzione di temperatura impostata nella testina (ad esempio −6 °C) corregge questo errore. La prova delle testine verifica l'apertura in meno di 3 minuti. Poi osserva per 30 minuti: la testina non deve richiudersi da sola quando il radiatore è caldo.
- **Correzione negativa e casa fredda.** Con −6 °C, una testina che misura 11 °C crede di essere a 5 °C: la temperatura di chiusura di 5 °C non la chiude più. In una casa vuota, a circa 11 o 12 °C, le stanze non si regolano più una per una. Mantieni una temperatura Assente più alta o una correzione più piccola, e fai la prova in una casa riscaldata.
- **Testine tutto o niente.** La procedura guidata propone una temperatura di apertura di 30 °C e di chiusura di 5 °C. La temperatura misurata da una testina viene ignorata: il tubo la falsa.
- **Pavimento radiante: mandata limitata.** Limita la temperatura di mandata a circa 35 °C, sulla caldaia o con una valvola miscelatrice. Altrimenti il massetto può rovinarsi. Non attivare la modalità reale prima di averlo fatto. Mantieni un termostato di sicurezza del pavimento, in serie con il relè: il relè non lo sostituisce. Un pavimento nuovo deve prima asciugare con la sola caldaia, senza Disgelo, secondo le istruzioni del produttore.
- **Radiatori.** Nessuna impostazione di mandata particolare.
- **Relè della caldaia.** Sostituisce il termostato ambiente. Le protezioni interne della caldaia restano al loro posto e devono funzionare senza Home Assistant. Dopo un'interruzione di corrente, verifica che il relè sia rimasto spento.
- **Circolatore.** Contro valvole tutte chiuse, si consuma. Prevedi un by-pass o un radiatore senza testina.
- **Rete Zigbee.** Aggiungi almeno un dispositivo alimentato dalla rete elettrica che faccia da ripetitore Zigbee, ad esempio una presa. Se il relè della caldaia è l'unico, i sensori che passano da lui tacciono quando si guasta. Gli indicatori di segnale di ZHA sono disattivati per impostazione predefinita. Se li attivi, ZHA si ricarica (circa 1 minuto); servono a trovare il posto giusto per i dispositivi.
- **Batterie.** Una batteria scarica rende irregolare un termometro. Il monitoraggio delle batterie è consigliato per le testine e i termometri.

## Testine che modulano, caldaia che si avvia da sola

Due scelte della procedura guidata, entrambe facoltative.

- **Testine a temperatura impostata.** La testina regola da sola la sua apertura. Deve indicare se sta scaldando. Una sonda esterna è facoltativa: se la testina la accetta, l'integrazione le invia la temperatura della stanza. Senza sonda, l'integrazione impara la differenza tra la testina e la stanza e la compensa. Con il pavimento radiante è sconsigliato: il massetto è troppo lento per una testina che modula.
- **Caldaia che si avvia da sola.** L'integrazione comanda solo le testine. Senza un sensore di funzionamento, non sa se la caldaia ha scaldato: l'apprendimento può sbagliare e le ore di gas sono stimate. Un sensore già presente in Home Assistant risolve questo punto. La caldaia può pompare contro testine chiuse: prevedi un by-pass.
