"""Banc pur : version et empreinte du code chargé, empreintes du code, classement disque / démarrage, relevé des fichiers, chargement
des modules du moteur depuis un instantané. Aucune importation de Home Assistant."""
import datetime as dt
import importlib
import os
import sys

import yaml

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable

runtime = moteur_importable.runtime()
moteur_importable.moteur()
vc = importlib.import_module("custom_components.chauffage_predictif.version_code")

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


print("--- Relevé du disque ---")
disque = vc.lire_fichiers(vc.DOSSIER_PAQUET)
check("__init__.py" in disque and "moteur/runtime.py" in disque and "moteur/regulateur.py" in disque,
      "tous les .py du paquet relevés (%d fichiers)" % len(disque))
check(not [c for c in disque if "__pycache__" in c or not c.endswith(".py")], "ni cache ni autre type de fichier")
check(list(vc.MODULES_MOTEUR) == runtime.ORDRE, "les 11 modules = ordre du runtime")
for nom in vc.MODULES_MOTEUR:
    check(vc.chemin_module(nom) in disque, "module du moteur présent : " + nom)

print("--- Empreintes ---")
e1 = vc.empreintes(disque)
e2 = vc.empreintes(dict(reversed(list(disque.items()))))
check(e1 == e2, "empreintes stables (indépendantes de l'ordre)")
check(len(e1["fichiers"]) == len(disque) and len(e1["globale"]) == 64 and len(e1["moteur"]) == 64, "SHA-256 par fichier, globale, moteur")
modifie = dict(disque)
modifie["moteur/gaz.py"] = disque["moteur/gaz.py"] + b" "
e3 = vc.empreintes(modifie)
check(e3["globale"] != e1["globale"] and e3["moteur"] != e1["moteur"], "un octet changé dans un module : globale et moteur changent")
check(e3["fichiers"]["moteur/gaz.py"] != e1["fichiers"]["moteur/gaz.py"]
      and e3["fichiers"]["moteur/piles.py"] == e1["fichiers"]["moteur/piles.py"], "seul le fichier touché change")
modifie = dict(disque)
modifie["__init__.py"] = disque["__init__.py"] + b" "
e4 = vc.empreintes(modifie)
check(e4["globale"] != e1["globale"] and e4["moteur"] == e1["moteur"], "un octet changé dans la colle : l'empreinte du moteur ne bouge pas")

print("--- Classement ---")
def classe(changes=None, ajouts=None, retraits=None):
    autre = dict(disque)
    for chemin in (changes or []):
        autre[chemin] = disque[chemin] + b"\n# change\n"
    for chemin in (ajouts or []):
        autre[chemin] = b"x = 1\n"
    for chemin in (retraits or []):
        del autre[chemin]
    return vc.classer(e1, vc.empreintes(autre))


check(classe() == vc.IDENTIQUE, "rien de changé : identique")
check(classe(["moteur/gaz.py"]) == vc.MOTEUR_SEUL, "un module du moteur : moteur_seul")
check(classe(["moteur/gaz.py", "moteur/regulateur.py"]) == vc.MOTEUR_SEUL, "plusieurs modules du moteur : moteur_seul")
check(classe(["__init__.py"]) == vc.COLLE_OU_FICHE, "la colle : colle_ou_fiche")
check(classe(["moteur/chauffage_fiche.py"]) == vc.COLLE_OU_FICHE, "la fiche : colle_ou_fiche")
check(classe(["moteur/runtime.py"]) == vc.COLLE_OU_FICHE, "le runtime : colle_ou_fiche")
check(classe(["moteur/gaz.py", "moteur_ha.py"]) == vc.COLLE_OU_FICHE, "module du moteur + colle : colle_ou_fiche")
check(classe(ajouts=["nouveau.py"]) == vc.COLLE_OU_FICHE, "fichier ajouté : colle_ou_fiche")
check(classe(retraits=["version_code.py"]) == vc.COLLE_OU_FICHE, "fichier retiré : colle_ou_fiche")
check(classe(retraits=["moteur/piles.py"]) == vc.MOTEUR_SEUL, "module du moteur retiré : moteur_seul")

print("--- Informations publiées ---")
i = vc.infos("0.2.0", vc.COLLE_OU_FICHE, e1["moteur"])
check(i == {"version_integration": "0.2.0", "empreinte_moteur": e1["moteur"][:16], "redemarrage_necessaire": True},
      "infos : colle_ou_fiche -> redémarrage nécessaire")
check(vc.infos("0.2.0", vc.MOTEUR_SEUL, "ab" * 32)["redemarrage_necessaire"] is False
      and vc.infos("0.2.0", vc.IDENTIQUE, "ab" * 32)["redemarrage_necessaire"] is False, "moteur_seul / identique : pas de redémarrage")

print("--- Chargement depuis un instantané (P13) ---")


class Monde(runtime.Monde):
    def lire(self, nom):
        return None

    def appeler(self, domaine, service, donnees, reponse):
        return None


class Horloge:
    def __call__(self):
        return dt.datetime(2054, 12, 10, 8, 0, tzinfo=dt.timezone.utc)


with open(os.path.join(ICI, "fiches", "plancher_5_pieces.yaml"), encoding="utf-8") as f:
    fiche = yaml.safe_load(f)
instantane = {vc.chemin_module("gaz"): disque["moteur/gaz.py"] + b"\nSENTINELLE_INSTANTANE = 42\n"}
c = runtime.Contexte(fiche, monde=Monde(), horloge=Horloge())
mods = runtime.charger_instance(c, ["gaz"], instantane)
check(getattr(mods["gaz"], "SENTINELLE_INSTANTANE", None) == 42, "module chargé depuis les octets de l'instantané")
check(getattr(mods["gaz"], "__file__", "").endswith("moteur/gaz.py") or getattr(mods["gaz"], "__file__", "").endswith("moteur\\gaz.py"),
      "chemin de fichier conservé (messages d'erreur lisibles)")
c = runtime.Contexte(fiche, monde=Monde(), horloge=Horloge())
mods = runtime.charger_instance(c, ["gaz"])
check(not hasattr(mods["gaz"], "SENTINELLE_INSTANTANE"), "sans instantané : module du disque")
c = runtime.Contexte(fiche, monde=Monde(), horloge=Horloge())
mods = runtime.charger_instance(c, ["gaz", "piles"], instantane)
check(hasattr(mods["gaz"], "SENTINELLE_INSTANTANE") and not hasattr(mods["piles"], "SENTINELLE_INSTANTANE"),
      "module absent de l'instantané : chargé du disque")
check(vc.sources_moteur(disque).keys() == {vc.chemin_module(n) for n in vc.MODULES_MOTEUR}, "sources_moteur : les 11 modules seulement")
reste = [n for n in sys.modules if n.endswith("_i%d" % c.numero) or n == "chauffage_fiche"]
check(reste == [], "aucun module d'instance ne reste dans sys.modules")

print()
print("RESULTAT : %s" % ("TOUT OK" if ok else "ÉCHEC"))
sys.exit(0 if ok else 1)
