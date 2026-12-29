"""Banc des schémas illustrés (lot S1) : fichiers SVG autonomes, lisibles sur téléphone et en thème clair comme sombre,
correspondance avec `SCHEMAS`, marqueurs markdown purs, enregistrement du chemin statique."""
import asyncio
import importlib.util
import os
import re
import sys
import types
import xml.etree.ElementTree as ET

ICI = os.path.dirname(os.path.abspath(__file__))
INTEGRATION = os.path.join(ICI, "..", "custom_components", "chauffage_predictif")
DOSSIER = os.path.join(INTEGRATION, "schemas")
NS = "{http://www.w3.org/2000/svg}"

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


spec = importlib.util.spec_from_file_location("schemas_testes", os.path.join(INTEGRATION, "schemas.py"))
schemas = importlib.util.module_from_spec(spec)
spec.loader.exec_module(schemas)

fichiers = sorted(f[:-4] for f in os.listdir(DOSSIER) if f.endswith(".svg"))
autres = [f for f in os.listdir(DOSSIER) if not f.endswith(".svg")]
check(sorted(autres) == ["de", "en", "es", "it", "nl", "pl"], "des .svg, et un dossier par langue %s" % autres)
check(all(sorted(n[:-4] for n in os.listdir(os.path.join(DOSSIER, l))) == fichiers for l in autres), "chaque langue a tous les schémas")
check(sorted(schemas.SCHEMAS) == fichiers, "SCHEMAS et fichiers identiques (%d)" % len(fichiers))
check(len(fichiers) >= 22 and "volets" in fichiers, "au moins 22 schémas (dont « volets »)")

INTERDITS = re.compile(r"<script|foreignObject|javascript:|onload|onclick|<image|<use|@import|url\(\s*['\"]?(?!#)|https?://(?!www\.w3\.org/2000/svg)", re.I)
IDENTIFIANTS = re.compile(r"\b(sensor|climate|binary_sensor|switch|number|input_\w+|pyscript)\.\w+|\b\d{1,3}(?:\.\d{1,3}){3}\b|@", re.I)
FRANCAIS = re.compile(r"[éèêàç]|\b(le|la|les|de|du|des|un|une|on|vous|et|ou)\b", re.I)

for nom in fichiers:
    chemin = os.path.join(DOSSIER, nom + ".svg")
    with open(chemin, encoding="utf-8") as f:
        texte = f.read()
    try:
        racine = ET.fromstring(texte)
    except ET.ParseError as e:
        check(False, nom + " : XML invalide %s" % e)
        continue
    check(racine.tag == NS + "svg", nom + " : racine svg")
    vb = racine.get("viewBox", "").split()
    check(len(vb) == 4 and vb[0] == "0" and vb[1] == "0" and vb[2] == "360" and 0 < float(vb[3]) <= 480, nom + " : viewBox 360 de large, 480 de haut au plus %s" % vb)
    # : une largeur « 100% » sans hauteur donnait une image de taille nulle dans <img> : taille explicite = viewBox.
    check(racine.get("width") == vb[2] and racine.get("height") == vb[3] and racine.get("width").isdigit()
          and racine.get("height").isdigit(), nom + " : width et height numériques égaux au viewBox")
    titre = racine.find(NS + "title")
    desc = racine.find(NS + "desc")
    check(titre is not None and bool(titre.text and titre.text.strip()), nom + " : <title>")
    check(desc is not None and bool(desc.text and desc.text.strip()), nom + " : <desc>")
    check(schemas.SCHEMAS[nom] == (desc.text if desc is not None else None), nom + " : texte alternatif = <desc>")
    fond = [r for r in racine.findall(NS + "rect") if r.get("width") == "360" and r.get("x") == "0" and r.get("y") == "0"]
    check(len(fond) == 1 and fond[0].get("fill") == "#F7F7F5" and float(fond[0].get("rx", 0)) > 0, nom + " : fond clair arrondi propre")
    tailles = [float(t.get("font-size", 0)) for t in racine.iter(NS + "text")]
    check(tailles and min(tailles) >= 13, nom + " : police >= 13 (min %s)" % (min(tailles) if tailles else None))
    check(0 < len(tailles) <= 25, nom + " : %d libellés (25 au plus)" % len(tailles))
    check(not INTERDITS.search(texte), nom + " : ni script, ni foreignObject, ni référence externe")
    check(not any(k.endswith("href") for e in racine.iter() for k in e.attrib), nom + " : aucun lien href")
    check(len(texte.encode("utf-8")) < 15 * 1024, nom + " : < 15 Ko (%d o)" % len(texte.encode("utf-8")))
    blocs = " ".join(t.text or "" for t in racine.iter(NS + "text"))
    check(not IDENTIFIANTS.search(texte), nom + " : aucun identifiant ni adresse")
    check(bool(FRANCAIS.search(blocs)), nom + " : texte en français")
    check(texte.count("<text") == texte.count("</text>"), nom + " : textes bien fermés")

print("--- Marqueurs markdown ---")
for nom in fichiers:
    m = schemas.image(nom)
    attendu = "](%s/%s.svg?v=%s)" % (schemas.URL_BASE, nom, schemas.VERSION)
    check(m.startswith("![") and m.endswith(attendu), nom + " : image()")
    check(schemas.lien(nom) == "[Voir le schéma](%s/%s.svg?v=%s)" % (schemas.URL_BASE, nom, schemas.VERSION), nom + " : lien()")
check(schemas.URL_BASE == "/chauffage_predictif/schemas", "URL_BASE")
check(schemas.VERSION != "0", "version lue dans le manifeste : " + schemas.VERSION)
try:
    schemas.image("inconnu")
    check(False, "nom inconnu refusé")
except KeyError:
    check(True, "nom inconnu refusé")

print("--- Chemin statique ---")
appels = []


class Http:
    async def async_register_static_paths(self, configs):
        appels.extend(configs)


class StaticPathConfig:
    def __init__(self, url_path, path, cache_headers=True):
        self.url_path, self.path, self.cache_headers = url_path, path, cache_headers


for nom_mod in ("homeassistant", "homeassistant.components", "homeassistant.components.http"):
    sys.modules.setdefault(nom_mod, types.ModuleType(nom_mod))
sys.modules["homeassistant.components.http"].StaticPathConfig = StaticPathConfig


class Hass:
    def __init__(self, http):
        self.http, self.data = http, {}


sans = Hass(None)
asyncio.run(schemas.async_enregistrer(sans))
check(not appels and not sans.data, "sans serveur web : rien")
h = Hass(Http())
asyncio.run(schemas.async_enregistrer(h))
asyncio.run(schemas.async_enregistrer(h))
check(len(appels) == 1, "enregistrement idempotent")
check(appels and appels[0].url_path == schemas.URL_BASE and os.path.isdir(appels[0].path) and appels[0].cache_headers is True,
      "chemin statique : URL et dossier existant")

print("RÉSULTAT :", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
