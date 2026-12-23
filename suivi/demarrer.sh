#!/bin/bash
# Démarre le suivi de chauffe en arrière-plan dans la session tmux « suivi », s'il ne tourne pas déjà.
#     bash suivi/demarrer.sh            démarre la boucle
#     bash suivi/demarrer.sh maintenant démarre et fait aussi un contrôle immédiat
# Sous HAOS (module Claude Terminal), l'appeler au démarrage de Claude avec un crochet SessionStart (voir
# docs/VOLET_CLAUDE.md). Sans tmux (PC), utiliser une tâche planifiée : `python3 suivi/controle.py --planifie`.

RACINE="$(cd "$(dirname "$0")/.." && pwd)"
JOURNAL="${SUIVI_LOCAL:-$RACINE/local}/suivi_logs"
mkdir -p "$JOURNAL"
exec >> "$JOURNAL/demarrage.log" 2>&1
echo "--- $(date -Iseconds) demarrer.sh $1"

cd "$RACINE" || exit 1
if python3 suivi/contexte.py termine; then
    echo "Suivi terminé (diagnostic écrit) : pas de relance. Pour le reprendre, changer la date de fin dans local/suivi.json."
    exit 0
fi
if ! command -v tmux > /dev/null 2>&1; then
    echo "tmux absent : utiliser une tâche planifiée (python3 suivi/controle.py --planifie, une fois par jour)."
    exit 1
fi
if tmux has-session -t suivi 2>/dev/null; then
    echo "Le suivi tourne déjà (session tmux « suivi »). Pour le voir : tmux attach -t suivi (sortie : Ctrl+B puis D)."
    exit 0
fi
python3 -c "import websockets, yaml" 2>/dev/null || pip3 install --quiet --break-system-packages -r requirements-outils.txt
tmux new-session -d -s suivi "bash '$RACINE/suivi/boucle.sh' $1"
sleep 2
if tmux has-session -t suivi 2>/dev/null; then
    echo "Suivi démarré. Journal : $JOURNAL/boucle.log"
else
    echo "ÉCHEC : la session tmux « suivi » n'a pas démarré."
    exit 1
fi
