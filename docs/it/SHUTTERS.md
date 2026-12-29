# Le tapparelle

L'integrazione legge la posizione delle tue tapparelle. Se lo chiedi, le comanda: apertura al mattino, chiusura la sera, protezione dal caldo.

![Periodo caldo: la tapparella si chiude prima del sole, poi si riapre. Periodo freddo: il sole entra](../../custom_components/chauffage_predictif/schemas/it/volets.svg)

## Cosa ti serve

- **Le tue tapparelle devono apparire in Home Assistant come entità di tipo «Tapparella»**, che puoi aprire e chiudere da Home Assistant.
- **Devono indicare la loro posizione.**
- Senza la posizione, l'integrazione non vede quando muovi una tapparella a mano e non può rispettare la tua scelta.
- Somfy: box TaHoma, integrazione Overkiz di Home Assistant. I motori io-homecontrol indicano la loro posizione. I motori RTS no.
- Bubendorff o Legrand: box iDiamant with Netatmo, integrazione Netatmo di Home Assistant.
- Tapparelle cablate: un modulo Zigbee per tapparelle, installato dietro l'interruttore.

## Iniziare

1. Nella schermata di ogni stanza, indica la tapparella di ogni finestra. Nella pagina dell'integrazione, usa **Riconfigura** sulla stanza.
2. Apri **Configura**, **Tapparelle**. Spunta **Comanda le tapparelle** e scegli quelle da comandare. Le altre restano a te.
3. Lascia che l'integrazione annoti cosa farebbe, per qualche giorno. Il registro del sensore «Tapparelle» mostra le ultime 40 decisioni. Esempio: «Avrebbe chiuso Vetrata del soggiorno: sole sul vetro».
4. Se le decisioni ti vanno bene, accendi **Modalità reale delle tapparelle** (pagina **Tapparelle**), spenta all'inizio.

I comandi partono solo se la casella è spuntata, l'interruttore è acceso, l'osservazione è terminata e nessun altro sistema comanda le tue tapparelle. Il riscaldamento può restare in simulazione.

## La protezione solare

Con il periodo **Automatico**, l'integrazione prevede la temperatura di ogni stanza per due giorni, con le tapparelle aperte.

- Resta sotto il suo limite: il sole entra.
- Lo supererebbe: le tapparelle necessarie si chiudono prima dell'arrivo del sole, poi si riaprono quando è passato.
- Meno di 12 °C fuori in media in questi due giorni: nessuna tapparella si chiude per il sole.

Il limite è l'impostazione «Temperatura massima». Alzala se una stanza è troppo buia. Tre eccezioni:

- Senza il sole, la stanza avrebbe bisogno di riscaldamento: il limite sale a 25 °C.
- È previsto un grande caldo: il limite scende di un grado.
- Disgelo climatizza ([pompa di calore](GUIDE_HEAT_PUMP.md)): il limite resta 1 °C sotto il Comfort della climatizzazione.

La pagina **Tapparelle** mostra **Periodo caldo** se è prevista una protezione, **Periodo freddo** altrimenti, e dice perché. Esempio: «Soggiorno raggiungerebbe 26,4 °C al sole, con un limite di 25 °C».

Puoi anche imporre il periodo:

- **Sempre caldo**: le tapparelle al sole si chiudono.
- **Sempre freddo**: nessuna tapparella si chiude per il sole.

La previsione usa ciò che l'integrazione ha imparato di ogni stanza, altrimenti una stima basata sui vetri. Non conta mai sul fatto che tu arieggi. Senza previsioni orarie, contano solo i periodi di grande caldo.

Disgelo dice anche quando aprire e richiudere le finestre: vedi [Aprire le finestre al momento giusto](DAILY_USE.md#aprire-le-finestre-al-momento-giusto). Non installare in più l'integrazione «Frescura»: fa la stessa cosa, per le case che Disgelo non riscalda.

## Le impostazioni

Nella pagina **Tapparelle** o in **Configura**, **Tapparelle**: gli stessi valori.

- **Apertura della zona giorno** e **Apertura delle camere**: mai prima di quest'ora, 07:30 e 09:00 all'inizio. Una tapparella non si apre mai prima dell'alba.
- «Chiusura della sera: minuti prima del tramonto»: 30 all'inizio.
- «Temperatura massima»: il limite di ogni stanza in estate, 20 °C all'inizio e sempre almeno Comfort + 2 °C.
- **Sensore di presenza** (facoltativo): la chiusura della sera avviene solo se nessuno è stato rilevato durante la giornata.

## Le funzioni, una per una

Ogni funzione ha un interruttore nella scheda «Funzioni delle tapparelle». Agiscono solo se **Comanda le tapparelle** è spuntato.

| Funzione | Cosa fa | All'inizio |
|---|---|---|
| Apertura del mattino | Apre dopo l'alba, mai prima dell'ora impostata | attiva |
| Chiusura della sera | Chiude prima del tramonto se nessuno è passato durante la giornata | attiva |
| Protezione solare | Chiude prima del sole se la stanza si scalderebbe troppo, poi riapre | attiva |
| Rispetta i tuoi movimenti a mano | Non tocca una tapparella per 2 ore dopo che l'hai mossa tu | attiva |
| Modalità assenza | Tiene chiuse le tapparelle senza spunta quando una zona è in modalità Assente | attiva |
| Sensore di presenza | Evita la chiusura della sera se è passato qualcuno | attiva |
| Apri tutte le tapparelle | Vedi sotto | spenta |
| Chiudi l'ultima tapparella | Vedi sotto | spenta |

Se spegni **Protezione solare**, si riaprono le tapparelle che l'integrazione aveva chiuso per il sole.

## Due aperture, due chiusure

«Apertura del mattino» apre da sola, all'ora impostata. «Apri tutte le tapparelle» aspetta un tuo gesto: al mattino, quando apri una tapparella a mano, si aprono anche le altre. Le camere non si muovono, a meno che tu non le abbia scelte.

Allo stesso modo, «Chiusura della sera» chiude da sola. «Chiudi l'ultima tapparella» aspetta che tutte le altre siano chiuse, poi chiude l'ultima.

Scegli le tapparelle, i giorni e gli orari in **Configura**, **Tapparelle**: fino a 4 regole di apertura e una di chiusura. Le fa scattare solo il gesto di una persona, mai un comando dell'integrazione.

## Assenza

Quando una zona è in modalità Assente, le tapparelle comandate restano chiuse. Solo quelle con la spunta **Aperte anche durante un'assenza** continuano ad aprirsi e a chiudersi. Una tapparella che apri a mano resta aperta 2 ore, poi si richiude.

## Protezioni

- Una tapparella si muove al massimo 12 volte al giorno, con almeno 20 minuti tra due movimenti.
- Una tapparella si apre o si chiude del tutto. Escludi tende da sole e frangisole: temono il vento.
- Se un altro sistema comanda già le tue tapparelle, **Modalità reale delle tapparelle** non si accende.
- Un avviso segnala le automazioni che comandano anche una tapparella comandata dall'integrazione. Non vengono mai modificate. Perché ignorino i movimenti dell'integrazione, aggiungi una condizione sullo stato «Tapparella in movimento».
