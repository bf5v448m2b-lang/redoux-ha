#!/bin/bash
# Boucle du suivi de chauffe : un contrôle par jour à l'heure de local/suivi.json, jusqu'au jour de fin inclus
# (le dernier contrôle écrit le diagnostic, puis la boucle s'arrête). Lancée par demarrer.sh dans une session tmux.
# Options : « maintenant » = un contrôle immédiat avant d'attendre ; « --essai » = affiche la prochaine échéance
# sans lancer Claude ni attendre.
# Sans tmux (PC), préférer une tâche planifiée : voir docs/VOLET_CLAUDE.md (`python3 suivi/controle.py --planifie`).

RACINE="$(cd "$(dirname "$0")/.." && pwd)"
JOURNAL="${SUIVI_LOCAL:-$RACINE/local}/suivi_logs"
mkdir -p "$JOURNAL"
cd "$RACINE" || exit 1

# Sous HAOS, le jeton du superviseur peut manquer dans l'environnement d'une session tmux : relu depuis le conteneur.
ENV_CONTENEUR=/run/s6/container_environment
if [ -z "$SUPERVISOR_TOKEN" ] && [ -z "$HA_TOKEN" ] && [ -r "$ENV_CONTENEUR/SUPERVISOR_TOKEN" ]; then
    export SUPERVISOR_TOKEN="$(cat "$ENV_CONTENEUR/SUPERVISOR_TOKEN")"
fi
if [ -z "$SUPERVISOR_TOKEN" ] && [ -z "$HA_TOKEN" ]; then
    echo "$(date -Iseconds) ATTENTION : ni SUPERVISOR_TOKEN ni HA_TOKEN, les contrôles ne pourront pas lire HA" >> "$JOURNAL/boucle.log"
fi

if [ "$1" = "--essai" ]; then
    attente=$(python3 suivi/contexte.py prochain)
    echo "prochain contrôle dans $((attente / 60)) min"
    python3 suivi/contexte.py parametres
    exit 0
fi
if [ "$1" = "maintenant" ]; then
    bash suivi/controle.sh
fi
while true; do
    if python3 suivi/contexte.py termine; then
        echo "suivi terminé (diagnostic écrit)" | tee -a "$JOURNAL/boucle.log"
        python3 suivi/contexte.py battement termine
        break
    fi
    attente=$(python3 suivi/contexte.py prochain)
    [ -z "$attente" ] && attente=3600
    echo "prochain contrôle dans $((attente / 60)) min" | tee -a "$JOURNAL/boucle.log"
    sleep "$attente"
    bash suivi/controle.sh
done
