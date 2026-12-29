# Disgelo (Redoux) per Home Assistant: riscaldamento predittivo stanza per stanza, e tapparelle contro il caldo

[English](../../README.md) · [Français](../../README.fr.md) · [Deutsch](../de/README.md) · [Nederlands](../nl/README.md) · **Italiano** · [Español](../es/README.md) · [Polski](../pl/README.md)

<img src="../../custom_components/chauffage_predictif/brand/icon.png" width="160" alt="Una casa: tapparella chiusa al sole dal lato estate, neve che si scioglie e finestra illuminata dal lato inverno">

**La giusta temperatura all'ora che vuoi in inverno, una casa protetta dal troppo caldo in estate.**

Il disgelo è il momento in cui, in pieno inverno, la temperatura risale e il ghiaccio si scioglie. A casa tua arriva all'ora che vuoi.

Tu dici quando vuoi avere caldo. Disgelo impara come ogni stanza si scalda e si raffredda, tiene conto del meteo, poi accende al momento giusto. Evita di scaldare prima del necessario, per il pianeta e per la bolletta.

- **Anticipo.** Il riscaldamento parte prima quando fa molto freddo, più tardi quando il sole darà una mano. Si ferma prima della fine quando il calore già accumulato basta.
- **Apprendimento.** Per ogni stanza, l'integrazione misura la velocità con cui si scalda, il tempo di reazione del riscaldamento, le perdite in base alla temperatura esterna e il sole ricevuto. Parte da valori medi, poi si affina nel corso delle settimane.
- **Calendario.** Imposti la settimana di ogni zona (Comfort o Eco) in una griglia oraria, e le eccezioni, come le vacanze, in un calendario di Home Assistant.
- **Tapparelle (facoltativo).** L'integrazione ne legge la posizione per sapere quanto sole entra. Può anche comandarle: apertura al mattino, chiusura la sera. Quando una stanza rischia di scaldarsi troppo, chiude le sue tapparelle prima dell'arrivo del sole, poi le riapre quando è passato.
- **Controllo.** Ogni volta che si accende, il riscaldamento deve far salire la temperatura. Altrimenti Disgelo ferma il riscaldamento e ti avvisa.

All'inizio non viene comandato nulla: l'integrazione osserva e annota cosa avrebbe fatto. Attiverai la modalità reale più tardi, quando le sue decisioni ti sembreranno giuste.

**Novità della versione 0.5.0**

- **Sette lingue**: francese, inglese, tedesco, olandese, italiano, spagnolo e polacco.
- **Arieggiare.** D'estate, una previsione serale dice quando aprire le finestre e quando richiuderle.
- **Pagine secondo la stagione**: il riscaldamento d'inverno, la protezione dal caldo d'estate.

**Versione beta.** Controlla le sue decisioni in simulazione prima di affidarle il tuo riscaldamento.

![Dall'hardware alla modalità reale, in sette passaggi](../images/it/parcours.svg)

## Quale guida leggere

Servono Home Assistant 2026.12 o più recente, una chiavetta Zigbee e un termometro per stanza. L'integrazione si installa dal Marketplace di Home Assistant e si imposta dall'interfaccia, senza file da modificare.

| Il tuo riscaldamento | Guida |
|---|---|
| Pavimento radiante o radiatori ad acqua, con caldaia | [GUIDE_WATER.md](GUIDE_WATER.md) |
| Radiatori elettrici | [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md) |
| Pompa di calore aria-aria (split), provata solo in simulazione | [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md) |

Poi: [DAILY_USE.md](DAILY_USE.md) per l'uso di tutti i giorni, [SHUTTERS.md](SHUTTERS.md) per le tapparelle, [PRESENCE.md](PRESENCE.md) per la presenza e la gestione dei carichi, [WATER_HARDWARE.md](WATER_HARDWARE.md) per i dettagli sui dispositivi del riscaldamento ad acqua, [HOW_IT_WORKS.md](HOW_IT_WORKS.md) e [WHY.md](WHY.md) per capire.

## Installare

[![Apri questo repository nel Marketplace del tuo Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=bf5v448m2b-lang&repository=redoux-ha&category=integration)

1. In **Impostazioni, Marketplace**, aggiungi il repository da un link: `https://github.com/bf5v448m2b-lang/redoux-ha`.
2. Installa «Warm Spell (Redoux)», poi riavvia se Home Assistant lo chiede.
3. Aggiungila in **Impostazioni, Dispositivi e servizi**.

## Sicurezza

L'integrazione comanda il tuo riscaldamento. Un computer può bloccarsi, un relè può restare incollato, un collegamento radio può interrompersi: i dispositivi di sicurezza del tuo impianto devono restare al loro posto e funzionare senza Home Assistant.

Prima della modalità reale, leggi la parte «Sicurezza» della tua guida e fai le prove: [riscaldamento ad acqua](GUIDE_WATER.md#sicurezza), [radiatori elettrici](GUIDE_ELECTRIC.md#sicurezza) o [pompa di calore](GUIDE_HEAT_PUMP.md#sicurezza). Installi e usi questa integrazione sotto la tua responsabilità, senza garanzia.

## L'aiuto di Claude (facoltativo)

Con un account Claude puoi aggiungere un aiuto per risolvere i problemi e un controllo di 30 giorni, in sola lettura: [VOLET_CLAUDE.md](../VOLET_CLAUDE.md), [DIAGNOSTIC_1ER_MOIS.md](../DIAGNOSTIC_1ER_MOIS.md) (in francese). Il riscaldamento non ha mai bisogno dell'account Claude.

## Domande frequenti

**Come avere caldo all'ora giusta senza accendere troppo presto?**
Disgelo misura quanto in fretta si scalda ogni stanza, legge il meteo e calcola l'ora di avvio. Tu imposti solo l'ora in cui vuoi avere caldo.

**Che differenza c'è con un termostato programmabile?**
Un termostato programmabile parte a un'ora fissa. Disgelo parte prima quando fa molto freddo, più tardi quando il sole darà una mano, e si ferma prima della fine se il calore accumulato basta.

**Con quali tipi di riscaldamento funziona?**
Pavimento radiante, radiatori ad acqua, radiatori elettrici, pompa di calore aria-aria.

**Posso provarlo senza rischi?**
Sì. All'inizio Disgelo osserva e annota cosa avrebbe fatto. Non comanda nulla prima del tuo consenso.

**Serve un account o un servizio online?**
No. Tutto viene calcolato a casa tua, dentro Home Assistant.

## Repository

`custom_components/chauffage_predictif/`: l'integrazione. `suivi/` e `outils/`: l'aiuto di Claude e gli strumenti. `tests/`, `tests_ha/`: i test. `docs/`: la documentazione, compreso [il metodo di lavoro](../METHODE.md) (in francese).

## Licenza

[MIT](../../LICENSE): puoi usarla, modificarla e condividerla liberamente.
