# Environnement d'exécution (voir _env.py) : les noms que pyscript fournissait sont importés explicitement.
from ._env import state, service, pyscript, time_trigger
import chauffage_fiche

# Publie l'état de la fiche de la maison (maison.yaml) : preuve que la bonne version est chargée.
# État « ok » ou « erreur » ; attributs : erreurs, empreinte, version_fiche, pieces, emetteur, version_code.
# Après un déploiement, tous les modules publient la même `empreinte_fiche` : on la compare à celle-ci.

FICHE_ETAT = "pyscript.chauffage_fiche"
VERSION_CODE = "0.1.0"   # version du code de chauffage partagé ; à incrémenter à chaque livraison

FICHE, ERREURS_FICHE = chauffage_fiche.charger(pyscript.config.get("chauffage"))


def publier_fiche():
    pieces = list(FICHE["pieces"].keys())
    state.set(FICHE_ETAT, "erreur" if ERREURS_FICHE else "ok", new_attributes={
        "erreurs": list(ERREURS_FICHE),
        "empreinte": chauffage_fiche.empreinte(FICHE),
        "version_fiche": FICHE["version_fiche"],
        "pieces": pieces,
        "emetteur": FICHE["emetteur"],
        "version_code": VERSION_CODE,
    })


# Publication dès le chargement du script (un `pyscript.reload` ne rejoue pas « startup »).
publier_fiche()


@time_trigger("startup")
def chauffage_fiche_demarrage():
    publier_fiche()


@service
def chauffage_fiche_publier():
    """Republie l'état de la fiche (la fiche elle-même est relue par `pyscript.reload`)."""
    publier_fiche()
