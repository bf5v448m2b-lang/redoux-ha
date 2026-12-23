"""Banc des outils du volet Claude : `outils/ha_api.py` (choix de l'accès, jeton jamais affiché, lecture de l'état du moteur).

Aucun accès réseau : faux client en mémoire.
"""
import os
import sys

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(RACINE, "outils"))
import ha_api  # noqa: E402

ok = True


def check(condition, message):
    global ok
    print(("OK  " if condition else "ÉCHEC ") + message)
    if not condition:
        ok = False


u, j, mode = ha_api._lire_environnement({"HA_URL": "http://ha.exemple:8123/", "HA_TOKEN": "secret-xyz"})
check((u, j, mode) == ("http://ha.exemple:8123", "secret-xyz", "url"), "ha_api : HA_URL + HA_TOKEN utilisés")
u, j, mode = ha_api._lire_environnement({"SUPERVISOR_TOKEN": "sup"})
check((u, mode) == ("http://supervisor/core", "haos"), "ha_api : SUPERVISOR_TOKEN -> supervisor")
u, j, mode = ha_api._lire_environnement({"HA_URL": "http://a", "HA_TOKEN": "t", "SUPERVISOR_TOKEN": "sup"})
check(mode == "url", "ha_api : HA_URL prioritaire sur SUPERVISOR_TOKEN")
for env, nom in [({}, "aucun accès"), ({"HA_URL": "http://a"}, "HA_URL seul"), ({"HA_TOKEN": "t"}, "HA_TOKEN seul")]:
    try:
        ha_api._lire_environnement(env)
        check(False, "ha_api : erreur claire pour " + nom)
    except ha_api.ErreurHA as e:
        check("secret" not in str(e) and len(str(e)) > 20, "ha_api : erreur claire pour " + nom)
cl = ha_api.ClientHA("http://a", "secret-xyz")
check("secret-xyz" not in repr(cl) and "secret-xyz" not in str(cl), "ha_api : le jeton n'apparaît pas dans repr")

# etat_moteur : réponse de `lire_etat` (enveloppe `service_response` de l'API de HA ou réponse directe)
REPONSE = {"mode": "observation", "cles": {
    "x.chauffage_regulateur": {"etat": "ok", "attributs": {"zones": {"a": 1}}},
    "x.chauffage_regulateur_memoire": {"etat": "m", "attributs": {"journal": []}},
    "x.chauffage_gaz": {"etat": None, "attributs": {}}}, "reglages": {"input_number.chauffage_confort": "20"}}


class Faux(ha_api.ClientHA):
    def __init__(self, reponse):
        super().__init__("http://a", "t")
        self.reponse = reponse
        self.appels = []

    def post(self, chemin, donnees=None):
        self.appels.append((chemin, donnees))
        return self.reponse


f = Faux({"changed_states": [], "service_response": REPONSE})
check(f.etat_moteur() == REPONSE and f.appels[0][0] == "/api/services/chauffage_predictif/lire_etat?return_response",
      "etat_moteur : appelle lire_etat avec return_response et rend la réponse du service")
check(Faux(REPONSE).etat_moteur() == REPONSE, "etat_moteur : réponse directe acceptée")
r = f.etat_moteur("regulateur")
check(r == {"state": "ok", "attributes": {"zones": {"a": 1}}}, "etat_moteur(nom) : état interne exact (pas « regulateur_memoire »)")
check(f.etat_moteur("inconnu") is None and f.etat_moteur("gaz")["state"] is None, "etat_moteur(nom) : absent -> None ; état vide conservé")
try:
    Faux("pas un dictionnaire").etat_moteur()
    check(False, "etat_moteur : réponse invalide refusée")
except ha_api.ErreurHA:
    check(True, "etat_moteur : réponse invalide refusée")
check(not hasattr(ha_api, "dossier_config_ha"), "ha_api : plus de dossier de configuration (aucun déploiement)")

print("\nRÉSULTAT : " + ("TOUS LES TESTS OK" if ok else "ÉCHECS"))
sys.exit(0 if ok else 1)
