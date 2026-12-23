"""Les textes traduits passent par formatjs (ICU) dans l'interface de HA : une balise HTML non protégée (`<details>`)
ou une accolade qui n'est pas un repère (`{"cle": x}`) fait afficher une erreur à la place de l’écran.
Protection ICU : la balise est entourée d'apostrophes, ex. '<details><summary>'Titre'</summary>'."""
import json
import os
import re
import unittest

FICHIER = os.path.join(os.path.dirname(__file__), "..", "custom_components", "chauffage_predictif", "translations",
                       "fr.json")
FICHIER_LOT_B = os.path.join(os.path.dirname(FICHIER), "_fr_lotB.json")
FICHIER_LOT_E = os.path.join(os.path.dirname(FICHIER), "_fr_lotE.json")
REPERE = re.compile(r"\{\w+\}")
PROTEGE = re.compile(r"'[<{][^']*'")


def textes(o, chemin=""):
    if isinstance(o, dict):
        res = []
        for k in o:
            res += textes(o[k], chemin + "." + k)
        return res
    if isinstance(o, str):
        return [(chemin, o)]
    return []


class TestTraductionsFormatjs(unittest.TestCase):
    def test_balises_et_accolades(self):
        with open(FICHIER, encoding="utf-8") as f:
            donnees = json.load(f)
        if os.path.exists(FICHIER_LOT_B):
            with open(FICHIER_LOT_B, encoding="utf-8") as f:
                donnees = {"fr": donnees, "lotB": json.load(f)}
        if os.path.exists(FICHIER_LOT_E):
            with open(FICHIER_LOT_E, encoding="utf-8") as f:
                donnees = {"fr": donnees, "lotE": json.load(f)} if "lotE" not in donnees else dict(donnees, lotE=json.load(f))
        fautes = []
        for chemin, texte in textes(donnees):
            reste = PROTEGE.sub("", texte)
            reste = REPERE.sub("", reste)
            if re.search(r"<[A-Za-z/]", reste) or "{" in reste or "}" in reste:
                fautes.append(chemin)
            if "''<" in texte or ">''" in texte:
                fautes.append(chemin + " (apostrophes accolées : protection annulée)")
        self.assertEqual(fautes, [])


if __name__ == "__main__":
    unittest.main()
