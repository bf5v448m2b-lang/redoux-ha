#!/bin/bash
# Un contrôle du suivi de chauffe (enveloppe de controle.py). Appelé par boucle.sh à chaque échéance ;
# aussi utilisable seul dans cron : `bash suivi/controle.sh --planifie`. Relu à chaque contrôle.
cd "$(dirname "$0")/.." || exit 1
exec python3 suivi/controle.py "$@"
