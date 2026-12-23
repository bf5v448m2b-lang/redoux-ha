# Volet Claude (facultatif)

**Le compte Claude n'est jamais nécessaire au fonctionnement du chauffage.** L'intégration régule, apprend, notifie
et se dépanne par ses propres réparations et diagnostics, sans Claude. Ce volet s'adresse à la personne qui a un
compte Claude et veut en plus :

- une **aide au dépannage** : Claude lit l'état de l'intégration, explique un comportement chiffres à l'appui ;
- un **suivi de 30 jours** : un contrôle quotidien en lecture seule, un rapport par jour, un diagnostic final
  ([DIAGNOSTIC_1ER_MOIS.md](DIAGNOSTIC_1ER_MOIS.md)).

## Ce que Claude peut faire

- Lire l'état du moteur (service `chauffage_predictif.lire_etat`), le capteur d'état du régulateur et son
  historique, les diagnostics de l'intégration, le journal de HA.
- Écrire dans le dossier `local/` du dépôt (rapports, journal, données de collecte).
- Envoyer une notification (service de notification de HA, ou notification persistante) et signaler l'état du suivi
  (service `chauffage_predictif.signaler_suivi`).
- Proposer des réglages chiffrés.

## Ce que Claude ne fait jamais

Redémarrer Home Assistant ; modifier la configuration, les consignes, le calendrier ou un réglage ; effacer ou
remplacer la mémoire apprise ; passer en mode actif ou activer le pilotage réel ; commander les têtes ou le relais.
Ces règles sont dans `CLAUDE.md` et dans `suivi/CONSIGNES.md`. Les corrections se décident avec vous, en session.

## Installation

Dans les deux cas, il faut d'abord que l'intégration soit installée et configurée dans Home Assistant
([GUIDE_EAU.md](GUIDE_EAU.md) ou [GUIDE_ELECTRIQUE.md](GUIDE_ELECTRIQUE.md)).

### Sous Home Assistant OS : module Claude Terminal

1. Installer le module complémentaire « Claude Terminal » et vous connecter à votre compte Claude.
2. Dans le terminal du module : cloner ce dépôt dans `/config/chauffage_claude`
   (`git clone <adresse du dépôt> /config/chauffage_claude`).
3. Rien à configurer : la variable `SUPERVISOR_TOKEN` est déjà présente, l'accès à Home Assistant est automatique.

### Sur un PC (ou Home Assistant Container / Core)

1. Installer [Claude Code](https://claude.com/claude-code) et le dépôt (`git clone`), puis
   `pip install -r requirements-outils.txt`.
2. Dans votre profil Home Assistant, créer un **jeton d'accès longue durée** (compte administrateur : il faut lire
   les diagnostics de l'intégration).
3. Définir `HA_URL` (par exemple `http://homeassistant.local:8123`) et `HA_TOKEN` dans l'environnement du terminal.
   Ne jamais écrire le jeton dans un fichier du dépôt.

### Précautions avec un module terminal
- Faites une **sauvegarde complète** de Home Assistant avant d'installer un module terminal.
- N'ouvrez **aucun port** du module sur le réseau local ; coupez sa mise à jour automatique.
- Les identifiants de connexion se trouvent dans `/config` : ils partent dans les sauvegardes et dans un éventuel
  partage réseau du dossier. Protégez-les.
- Avant d'attribuer une automatisation ou un comportement à l'intégration, vérifiez son origine.

### Connexion qui expire
La connexion ordinaire à Claude expire. Pour un suivi sans surveillance, créez une connexion durable avec
`claude setup-token` dans un terminal. Un contrôle manqué (connexion, limite d'utilisation, Home Assistant
injoignable) est signalé par une notification, une fois par jour et par cause.

### Notifications du suivi

Les diagnostics de HA masquent le nom du service de notification de votre téléphone : sans réglage, le suivi
envoie une notification persistante dans HA. Pour recevoir les notifications sur le téléphone, définir la variable
`SUIVI_NOTIFY` (par exemple `mobile_app_mon_telephone`).

## Lancer le suivi de 30 jours

```
python3 suivi/contexte.py initialiser      # date d'installation et fin (+ 30 jours), à faire une fois
bash suivi/demarrer.sh                     # démarre la boucle (session tmux « suivi »)
```

Le contrôle tourne chaque jour à l'heure choisie (20 h par défaut, `local/suivi.json`). Sans `tmux` (PC), planifier
`python3 suivi/controle.py --planifie` une fois par jour. Sous HAOS, pour qu'il démarre avec Claude, copier
`.claude/settings.exemple.json` en `.claude/settings.local.json`. Le dernier jour, `local/DIAGNOSTIC.md` est écrit ;
on le discute ensemble.

État en direct, à tout moment : `python3 suivi/suivi_chauffe.py 4` (lecture seule).
