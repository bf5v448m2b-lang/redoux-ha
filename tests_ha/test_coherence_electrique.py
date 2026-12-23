"""Cohérence des textes et des images selon le type de chauffage : une personne qui a choisi des radiateurs électriques ne
voit jamais « tête », « chaudière », « vanne » ni « plancher » (assistant, Configurer, sous-entrée pièce, tableau de bord,
réparations) ; avec de l'eau, rien ne parle de relais de radiateur."""
import json
import re
import unicodedata
from pathlib import Path

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar

from custom_components.chauffage_predictif import controles, exploitation, mise_en_service, schemas, tableau, textes_info
from custom_components.chauffage_predictif.const import DOMAIN

from .test_detection import valeurs_proposees
from .test_flux import etape, preparer_maison
from .test_radiateurs_electriques import R_SEJOUR_1, entree_electrique, installer

FR = json.load(open(Path(__file__).parents[1] / "custom_components/chauffage_predictif/translations/fr.json", encoding="utf-8"))
INTERDITS = re.compile(r"tete|chaudiere|vanne|plancher")
# Écrans où le choix du type de chauffage est proposé, ou génériques : ils peuvent citer tous les types.
EXEMPTES = ("besoins", "user", "presentation")
IMAGES_EAU = ("tetes_roles", "chaudiere", "securite_relais", "essai_tetes", "emetteurs", "securite.svg", "principe.svg",
              "piles.svg", "mise_en_service.svg")


def normalise(texte):
    sans = unicodedata.normalize("NFD", str(texte).lower())
    return "".join(c for c in sans if unicodedata.category(c) != "Mn")


def fautes_de(texte, d):
    """Mots interdits et images de l'eau dans `texte` (le nom de l'écran `d` sert au message)."""
    res = ["%s : %s" % (d, m.group(0)) for m in INTERDITS.finditer(normalise(texte))]
    for nom in re.findall(r"/schemas/([a-z_]+\.svg)", texte):
        if any(nom == i + ("" if i.endswith(".svg") else ".svg") for i in IMAGES_EAU):
            res.append("%s : image %s" % (d, nom))
    return res


def textes_ecran(section, r):
    """Tous les textes affichés d'un formulaire : titre, description avec ses marqueurs remplacés, libellés et aides des
    champs montrés (sections comprises)."""
    traduction = section.get(r["step_id"], {})
    desc = traduction.get("description", "")
    for k, v in (r.get("description_placeholders") or {}).items():
        desc = desc.replace("{" + k + "}", str(v))
    textes = [traduction.get("title", ""), desc]
    schema = r.get("data_schema")
    for cle, val in (schema.schema if schema else {}).items():
        nom = str(cle)
        sec = traduction.get("sections", {}).get(nom)
        if sec:
            textes += [sec.get("name", ""), sec.get("description", "")]
            for sous in getattr(getattr(val, "schema", None), "schema", {}):
                textes += [sec.get("data", {}).get(str(sous), ""), sec.get("data_description", {}).get(str(sous), "")]
        else:
            textes += [traduction.get("data", {}).get(nom, ""), traduction.get("data_description", {}).get(nom, "")]
    return "\n".join(textes)


async def parcourir_assistant(hass, type_chauffage, calendrier="existant"):
    preparer_maison(hass)
    hass.states.async_set("switch.test_rad_a", "off", {})
    hass.states.async_set("cover.test_volet", "open", {"current_position": 100})
    ecrans = {}
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    zone_id = ar.async_get(hass).async_get_area_by_name("Séjour").id
    assert zone_id
    for _ in range(60):
        if r["type"] is not FlowResultType.FORM:
            break
        s = r["step_id"]
        ecrans[s] = textes_ecran(FR["config"]["step"], r)
        if s == "user":
            saisie = {"observation": True}
        elif s == "besoins":
            saisie = {"type_chauffage": type_chauffage, "volets_pilotes": True}
        elif s == "securite":
            saisie = {"securite_lue": True}
        elif s == "chaudiere":
            saisie = {"commande": "relais", "relais": "switch.test_relais"}
        elif s == "calendrier_choix":
            saisie = {"mode": calendrier}
        else:
            saisie = dict(valeurs_proposees(r["data_schema"])) if r.get("data_schema") else {}
            if s in ("piece", "piece_electrique"):
                if type_chauffage == "electrique":
                    saisie["relais"] = ["switch.test_rad_a"]
                fs = dict(saisie.get("fenetres_section") or {})
                fs["fenetres"] = [{"orientation": "S", "largeur": 120, "hauteur": 140, "volet": "cover.test_volet"}]
                saisie["fenetres_section"] = fs
        r = await etape(hass, r["flow_id"], saisie)
    assert r["type"] is FlowResultType.CREATE_ENTRY
    ecrans["fin"] = str(r.get("description_placeholders"))
    return ecrans, r


async def test_assistant_electrique_sans_tete_chaudiere_vanne_plancher(hass, services_simules):
    ecrans, _r = await parcourir_assistant(hass, "electrique")
    assert "piece_electrique" in ecrans and "piece" not in ecrans
    assert "donnees" in ecrans and "securite" in ecrans and "pieces_trouvees" in ecrans
    fautes = []
    for nom, texte in ecrans.items():
        if nom not in EXEMPTES:
            fautes += fautes_de(texte, nom)
    assert fautes == []
    # Les images propres à l'électrique sont bien choisies.
    assert "principe_electrique.svg" in ecrans["donnees"] and "securite_electrique.svg" in ecrans["securite"]
    assert "decouverte_simple.svg" in ecrans["pieces_trouvees"]
    assert "essai des radiateurs se fait" in ecrans["securite"]
    assert "grille" in ecrans["donnees"] and "grille" in ecrans["calendrier_choix"]


@pytest.mark.parametrize("type_chauffage", ["plancher", "radiateurs"])
async def test_assistant_eau_sans_relais_de_radiateur(hass, services_simules, type_chauffage):
    ecrans, _r = await parcourir_assistant(hass, type_chauffage)
    assert "piece" in ecrans and "piece_electrique" not in ecrans
    for nom, texte in ecrans.items():
        assert "relais des radiateurs" not in normalise(texte).replace("  ", " ") or nom == "besoins" or nom == "prerequis" \
            or nom == "presentation", nom
        assert "_electrique.svg" not in texte, nom


async def test_configurer_electrique_sans_tete_chaudiere_vanne_plancher(hass, services_simules):
    entree, _appels = await installer(hass, services_simules, mode="actif")
    r = await hass.config_entries.options.async_init(entree.entry_id)
    assert r["type"] is FlowResultType.MENU
    init = FR["options"]["step"]["init"]
    fautes = fautes_de(init["title"] + init["description"] + " ".join(init["menu_options"][o] for o in r["menu_options"]), "menu")
    section = FR["options"]["step"]
    for nom in ("mise_en_service", "essai_radiateurs", "options", "meteo", "calendrier", "avance", "volets", "mode"):
        r = await hass.config_entries.options.async_init(entree.entry_id)
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": nom})
        if r["type"] is FlowResultType.ABORT:
            fautes += fautes_de(FR["options"]["abort"].get(r["reason"], ""), "abort " + r["reason"])
        if r["type"] is FlowResultType.FORM:
            fautes += fautes_de(textes_ecran(section, r), r["step_id"])
            if nom == "mise_en_service":
                assert r["step_id"] == "mise_en_service_electrique"
                assert "relais_radiateurs" in [str(k) for k in r["data_schema"].schema]
            if nom == "essai_radiateurs":
                assert "essai_radiateurs.svg" in r["description_placeholders"]["schema"]
        if r["type"] is FlowResultType.FORM:
            hass.config_entries.options.async_abort(r["flow_id"])
    assert fautes == []
    await hass.config_entries.async_unload(entree.entry_id)


async def test_mise_en_service_electrique_exige_la_case_des_relais(hass, services_simules):
    entree, _appels = await installer(hass, services_simules, mode="actif")
    assert mise_en_service.cases_requises(entree.options) == ["relais_radiateurs"]
    r = await hass.config_entries.options.async_init(entree.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "mise_en_service"})
    assert "relais des radiateurs" in normalise(r["description_placeholders"]["reste"]) or "radiateurs" in normalise(r["description_placeholders"]["reste"])
    assert "tete" not in normalise(r["description_placeholders"]["reste"])
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"relais_radiateurs": True})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert entree.options["mise_en_service"]["relais_radiateurs"] is True
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entree.entry_id)


async def test_sous_entree_piece_electrique_textes(hass, services_simules):
    entree, _appels = await installer(hass, services_simules)
    manager = hass.config_entries.subentries
    chambre = [s for s in entree.subentries.values() if s.data.get("cle") == "chambre"][0]
    r = await manager.async_init((entree.entry_id, "piece"), context={"source": "reconfigure", "subentry_id": chambre.subentry_id})
    assert r["step_id"] == "piece_electrique"
    texte = textes_ecran(FR["config_subentries"]["piece"]["step"], r)
    assert fautes_de(texte, "piece") == []
    manager.async_abort(r["flow_id"])
    r = await manager.async_init((entree.entry_id, "piece"), context={"source": "user"})
    if r["type"] is FlowResultType.FORM:
        assert fautes_de(textes_ecran(FR["config_subentries"]["piece"]["step"], r), r["step_id"]) == []
    await hass.config_entries.async_unload(entree.entry_id)


def toutes_les_chaines(valeur):
    if isinstance(valeur, str):
        yield valeur
    elif isinstance(valeur, dict):
        for v in valeur.values():
            yield from toutes_les_chaines(v)
    elif isinstance(valeur, (list, tuple)):
        for v in valeur:
            yield from toutes_les_chaines(v)


OPTIONS_ELEC = {"emetteur": "radiateurs", "type_chauffage": "electrique", "volets_pilotage": {"actif": True},
                "options": {"essais": True, "piles": True}}


def test_aide_et_tableau_electriques():
    aide = tableau.cartes_information(OPTIONS_ELEC)
    texte = "\n".join(c["title"] + "\n" + c["content"] for c in aide)
    assert fautes_de(texte, "information") == []
    config = tableau.configuration_tableau({"options": OPTIONS_ELEC}, [], [])
    vues = config["views"]
    fautes = []
    for vue in vues:
        brut = "\n".join(toutes_les_chaines(vue))
        fautes += fautes_de(brut, "vue " + str(vue.get("title")))
    assert fautes == []
    cartes = vues[-1]["cards"]
    contenu = "\n".join(c.get("content", "") for c in cartes)
    assert "principe_electrique.svg" in contenu and "piles_electrique.svg" in contenu and "securite_electrique.svg" in contenu
    assert "securite_relais" not in contenu and "Les thermomètres de chaque pièce renseignent l'intégration" in contenu
    assert "relais des radiateurs" in contenu


def test_aide_eau_inchangee():
    for emetteur in ("plancher", "radiateurs"):
        vue = tableau.configuration_tableau({"options": {"emetteur": emetteur, "options": {"piles": True}}}, [], [])["views"][-1]
        contenu = "\n".join(toutes_les_chaines(vue))
        assert "_electrique.svg" not in contenu and "securite_relais.svg" in contenu and "relais des radiateurs" not in contenu


def test_reparations_electriques_sans_tete_ni_chaudiere():
    issues = FR["issues"]
    # Réparations qui peuvent s'ouvrir en électrique : textes neutres ou variante `_electrique`.
    ouvrables = ["configuration_invalide", "calendrier_absent", "calendrier_disparu", "entite_disparue", "piece_sans_zone",
                 "zone_sans_piece", "zone_piece_inconnue", "piece_plusieurs_zones", "code_zone_double", "code_zone_invalide",
                 "cle_piece_double", "moteur_pyscript_actif", "memoire_protegee", "tableau_indisponible",
                 "redemarrage_necessaire", "chauffage_arrete_electrique", "moteur_en_erreur", "moteur_muet",
                 "apprentissage_en_pause", "apprentissage_en_pause_chauffe", "commande_concurrente_electrique",
                 "fuseau_different", "tete_echouee_electrique", "detection", "volets_autre_pilote",
                 "volets_commande_concurrente"]
    fautes = []
    for cle in ouvrables:
        corps = dict(issues[cle])
        if "fix_flow" in corps:
            corps = dict(corps, fix_flow={k: v for k, v in corps["fix_flow"].items() if k == "step"})
        fautes += fautes_de(re.sub(r"\{[a-z_]+\}", "", "\n".join(toutes_les_chaines(corps))), cle)
    # `detection` : l'abort `mise_a_jour_invalide` ne concerne que le rôle « consigne » des têtes réelles (jamais ouvert ici).
    assert [f for f in fautes if not f.startswith("detection")] == []
    # Les parties du moteur nommées dans « Une partie du calcul ne fonctionne plus » ne citent ni chaudière ni tête.
    assert fautes_de(" ".join(exploitation.PARTIES_MOTEUR.values()), "parties") == []


def test_cles_de_reparation_selon_le_type():
    etat = {"actif": True, "concurrentes": ["Une automatisation"], "electrique": True}
    p = exploitation.probleme_concurrente(etat, None)[0]
    assert p["cle"] == "commande_concurrente_electrique" and p["marqueurs"]["schema"] == ""
    etat["electrique"] = False
    p = exploitation.probleme_concurrente(etat, None)[0]
    assert p["cle"] == "commande_concurrente" and "securite_relais.svg" in p["marqueurs"]["schema"]
    options = {"mode": "actif", "type_chauffage": "electrique", "essai_tetes": {"resultats": {
        "climate.a": {"etat": "echoue", "raison": "Le radiateur ne chauffe pas."}}}}
    tetes = [{"entite": "climate.a", "nom": "radiateur du séjour", "piece": "séjour"}]
    p = mise_en_service.problemes(options, tetes)[0]
    assert p["cle"] == "tete_echouee_electrique" and "essai_radiateurs.svg" in p["marqueurs"]["schema"]
    options["type_chauffage"] = "radiateurs"
    p = mise_en_service.problemes(options, tetes)[0]
    assert p["cle"] == "tete_echouee" and "essai_tetes.svg" in p["marqueurs"]["schema"]
    refs = controles.references_entites({"type_chauffage": "electrique"}, [{"subentry_type": "piece", "data": {
        "cle": "sejour", "nom": "Séjour", "tetes": [{"entite": "climate.x"}], "relais_radiateurs": ["switch.y"]}}])
    assert ("climate.x", "un radiateur de la pièce « Séjour »") in refs and ("switch.y", "le relais d'un radiateur de la pièce « Séjour »") in refs


def test_pour_type():
    assert schemas.pour_type("decouverte", "electrique") == "decouverte_simple" and schemas.pour_type("decouverte") == "decouverte"
    assert schemas.pour_type("principe", "electrique") == "principe_electrique"
    assert schemas.pour_type("principe", "plancher") == "principe" and schemas.pour_type("principe") == "principe"
    assert schemas.pour_type("essai_tetes", "electrique") == "essai_radiateurs"
    assert schemas.pour_type("mise_en_service", "electrique") == "mise_en_service_electrique"
    assert schemas.pour_type("piles", "electrique") == "piles_electrique"
    assert schemas.pour_type("emetteurs", "electrique") == "emetteurs"
    assert schemas.pour_type("user", "electrique") == "user"
    assert schemas.pour_reparation("commande_concurrente", "electrique") == ""
    assert "essai_radiateurs.svg" in schemas.pour_reparation("tete_echouee_electrique")
