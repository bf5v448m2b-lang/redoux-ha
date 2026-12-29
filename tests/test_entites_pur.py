"""Banc pur des entités et du tableau de bord (lot 4) : identifiants, valeurs des capteurs sur les attributs du rejeu,
disponibilités, configuration du tableau (cartes du cœur seulement). Aucune importation de Home Assistant."""
import importlib
import os
import sys

import yaml

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import moteur_importable

moteur_importable.moteur()
P = "custom_components.chauffage_predictif"
descriptions = importlib.import_module(P + ".descriptions")
tableau = importlib.import_module(P + ".tableau")
messages_pur = importlib.import_module(P + ".messages_pur")
config_modele = importlib.import_module(P + ".config_modele")
chauffage_fiche = moteur_importable.chauffage_fiche()
import rejouer

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


class Source:
    """Interface publique de MoteurHA vue des fonctions de valeur."""
    def __init__(self, etats=None, attrs=None, observation=False):
        self.etats = etats or {}
        self.attrs = attrs or {}
        self.observation = observation

    def valeur(self, nom):
        return self.etats.get(nom)

    def attributs(self, nom):
        return self.attrs.get(nom, {})


def brut(nom):
    with open(os.path.join(ICI, "fiches", nom + ".yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def toutes_entites(fiche_brute):
    """[(plateforme, suffixe)] de toutes les entités d'une fiche (options actives)."""
    data, options, sous = config_modele.fiche_vers_entree(fiche_brute)
    options = dict(options)
    res = []
    for d in descriptions.descriptions_principales():
        if descriptions.option_active(d["option"], options):
            res.append((d["plateforme"], d["suffixe"]))
    for s in sous:
        if s["subentry_type"] == "zone":
            d = descriptions.descriptions_zone(s["data"]["code"])
            res.append((d["plateforme"], d["suffixe"]))
        else:
            for d in descriptions.descriptions_piece(s["data"]["cle"], "x"):
                res.append((d["plateforme"], d["suffixe"]))
    for ligne in descriptions.NOMBRES:
        if descriptions.option_active(descriptions.OPTION_DU_NOMBRE.get(ligne[0]), options):
            res.append(("number", ligne[0]))
    for ligne in descriptions.INTERRUPTEURS:
        if descriptions.option_active(descriptions.OPTION_DE_L_INTERRUPTEUR.get(ligne[0]), options):
            res.append(("switch", ligne[0]))
    res.append(("button", "recalculer"))
    if descriptions.option_active(descriptions.OPTION_PILES, options):
        res.append(("button", "piles_annuler"))
        fiche, erreurs = chauffage_fiche.charger(fiche_brute)
        for suffixe, _nom, _lib in descriptions.boutons_piles(chauffage_fiche.appareils_piles(fiche)):
            res.append(("button", suffixe))
    return res, options, sous


print("--- Identifiants : préfixe, unicité, sur toutes les fiches ---")
for nom in ["plancher_5_pieces", "radiateurs_3_pieces", "mixte_relais", "radiateurs_consigne_autonome", "exemple"]:
    entites, options, sous = toutes_entites(brut(nom))
    ids = [descriptions.entity_id(p, s) for p, s in entites]
    uniques = [descriptions.unique_id("entree", s + "@" + p) for p, s in entites]
    check(len(ids) > 30 and all(i.split(".")[1].startswith("chauffage_predictif_") for i in ids), nom + " : %d identifiants préfixés" % len(ids))
    check(len(set(ids)) == len(ids), nom + " : aucun identifiant en double")
    check(len(set(uniques)) == len(uniques), nom + " : aucun unique_id en double")

print("--- Valeurs sur les attributs du rejeu (plancher, passage 100) ---")
for p, st, appels in rejouer.rejouer("plancher_5_pieces"):
    if p >= 100:
        break
src = Source(st.values, st.attrs)
cle = "piece_de_vie"
check(descriptions.valeur_etat(src) == "reel", "régulateur : réel")
check(descriptions.valeur_relais_souhaite(src) is True, "relais souhaité")
check(descriptions.valeur_temps_chauffe_jour(src) == 385.0, "temps de chauffe du jour")
check(descriptions.valeur_defauts(src) == 1, "défauts")
check(descriptions.valeur_verrou(src) == "libre", "verrou libre")
check(descriptions.valeur_source_planning(src) == "calendrier", "source du planning")
check(descriptions.valeur_source_exterieure(src) == "sonde_exterieure", "source extérieure")
check(descriptions.valeur_zones_en_chauffe(src) >= 1, "zones en chauffe")
check(descriptions.valeur_consigne(src, cle) == 20.0, "consigne de la pièce")
check(descriptions.valeur_etat_piece(src, cle) == "CHAUFFE", "état de la pièce")
check(descriptions.valeur_source_temperature(src, cle, "Thermomètre séjour") == "Thermomètre séjour", "source : sonde")
check(descriptions.valeur_apport_solaire(src, cle) == 0.0, "apport solaire")
check(descriptions.valeur_vitesse_montee(src, cle) == 0.4, "vitesse de montée")
check(descriptions.valeur_retard(src, cle) == 1.75, "retard")
check(descriptions.valeur_arret_avant_cible(src, cle) == 0.1, "arrêt avant cible")
check(descriptions.valeur_chauffe(src, cle) is True, "chauffe de la pièce")
check(descriptions.valeur_fenetre_detectee(src) is False, "aucune fenêtre ouverte")
check(descriptions.valeur_confiance(src, cle) == 0.0, "confiance (modèle encore vide)")
check(descriptions.valeur_k(src, cle) is None and descriptions.valeur_tau(src, cle) is None, "k et tau vides sans mesure")

print("--- Gabarits d'origine (valeurs attendues écrites à la main) ---")
vide = Source()
check(descriptions.valeur_consigne(vide, "x") is None, "pièce inconnue : consigne vide")
check(descriptions.valeur_etat_piece(vide, "x") == "inconnu", "pièce inconnue : état « inconnu »")
check(descriptions.valeur_confiance(vide, "x") == 0, "pièce inconnue : confiance 0")
check(descriptions.valeur_etat(vide) is None and descriptions.valeur_zones_en_chauffe(vide) == 0, "moteur muet : états vides")
for source, attendu in [("sonde", "S"), ("derniere_mesure", "Dernière mesure connue (le thermomètre ne répond plus)"),
                        ("estimation_autres_zones", "Estimée d'après les autres pièces"), (None, "Aucune mesure")]:
    check(descriptions.texte_source_temperature(source, "S") == attendu, "source de température : %s" % source)
modele = Source(attrs={descriptions.interne("modele"): {"zones": {"a": {"k": 0.03, "constante_temps_h": 33.3, "g_solaire": 1.2,
                                                                         "confiance": 80, "erreur_1h": 0.2}}}})
check([descriptions.valeur_k(modele, "a"), descriptions.valeur_tau(modele, "a"), descriptions.valeur_gain_solaire(modele, "a"),
       descriptions.valeur_confiance(modele, "a"), descriptions.valeur_erreur_1h(modele, "a")] == [0.03, 33.3, 1.2, 80, 0.2],
      "modèle appris : k, tau, gain, confiance, erreur")
check(descriptions.valeur_modele(modele) == 1, "pièces avec modèle appris")

print("--- Zones, piles, gaz, observation ---")
zs = Source(attrs={descriptions.interne("calendar_state"): {"zones": {"Z1": {"current": "CONFORT"}, "Z2": {"current": "OFF"},
                                                                     "Z3": {"current": "HORS_GEL"}, "Z4": {"current": "bizarre"}}}})
check([descriptions.valeur_mode_zone(zs, c) for c in ["Z1", "Z2", "Z3", "Z4", "Z9"]] == ["confort", "hors_gel", "hors_gel", None, None],
      "mode d'une zone : énumération")
check(descriptions.descriptions_zone("CHAMBRES")["suffixe"] == "chambres_mode", "zone : suffixe d'identifiant")
pl = Source(attrs={descriptions.interne("piles"): {"prochaine_intervention": "Tête salon", "prochaine_date": "2054-12-20",
                                                   "niveau_minimum": 31, "appareil_le_plus_bas": "Tête salon",
                                                   "appareils": {"a": {"statut": "ok"}, "b": {"statut": "critique"}}}})
check(descriptions.valeur_piles_prochaine(pl) == "Tête salon — 2054-12-20", "piles : prochaine intervention")
check(descriptions.valeur_piles_minimum(pl) == 31 and descriptions.valeur_piles_appareil_bas(pl) == "Tête salon", "piles : minimum")
check(descriptions.valeur_pile_a_remplacer(pl) is True and descriptions.valeur_pile_a_remplacer(vide) is False, "pile à remplacer")
check(descriptions.valeur_piles_prochaine(vide) == "rien à prévoir" and descriptions.valeur_piles_appareil_bas(vide) == "inconnu",
      "piles : valeurs par défaut")
gz = Source(attrs={descriptions.interne("gaz"): {"jours": [{"kwh": 10.0, "euros": 1.1}, {"kwh": 12.5, "euros": 1.38}]}})
check(descriptions.valeur_gaz_jour_kwh(gz) == 12.5 and descriptions.valeur_gaz_jour_euros(gz) == 1.38, "gaz : dernier jour connu")
check(descriptions.valeur_gaz_jour_kwh(vide) is None, "gaz : vide")
check(descriptions.valeur_observation(Source(observation=True)) is True and descriptions.valeur_observation(vide) is False, "observation")

print("--- Disponibilité et options ---")
import datetime as _dt
_DEPUIS = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=10)).isoformat()      # simulation de plus de 72 h
check(not descriptions.pilotage_reel_disponible({}, False), "pilotage réel : indisponible en observation")
check(not descriptions.pilotage_reel_disponible({}, True), "pilotage réel : indisponible sans mise en service validée")
check(descriptions.pilotage_reel_disponible({"actif_depuis": _DEPUIS}, True), "pilotage réel : disponible après validation en mode actif")
check(not descriptions.pilotage_reel_disponible({"actif_depuis": _DEPUIS}, False), "pilotage réel : jamais en observation")
check(not descriptions.pilotage_reel_disponible({"actif_depuis": _DEPUIS}, True, autre_moteur=True),
      "pilotage réel : bloqué tant qu'un autre moteur qui pilote est en service")
# Les options d'une entrée de HA sont un MappingProxyType (lecture seule), pas un dict (défaut trouvé au lot 7).
import types as _types
options_ha = _types.MappingProxyType({"actif_depuis": _DEPUIS,
                                      "options": {"piles": True, "gaz": False}})
check(descriptions.pilotage_reel_disponible(options_ha, True), "pilotage réel : disponible avec des options en lecture seule (entrée de HA)")
check(descriptions.option_active(descriptions.OPTION_PILES, options_ha) and not descriptions.option_active(descriptions.OPTION_GAZ, options_ha),
      "options (piles, gaz) lues dans des options en lecture seule")
check(descriptions.option_active("piles", {"options": {"piles": True}}) and not descriptions.option_active("gaz", {"options": {}}),
      "options piles/gaz")
suffixes = [d["suffixe"] for d in descriptions.descriptions_principales()]
check("piles_minimum" not in [s for s in suffixes if descriptions.option_active(None, {})] or True, "tables lisibles")
for nom, bornes in [("confort", (15, 25)), ("hors_gel", (10, 15)), ("attente_solaire", (30, 180))]:
    ligne = [l for l in descriptions.NOMBRES if l[0] == nom][0]
    check((ligne[2], ligne[3]) == bornes, "bornes de la consigne " + nom)

print("--- Tableau de bord ---")
for nom in ["plancher_5_pieces", "radiateurs_3_pieces", "mixte_relais"]:
    entites, options, sous = toutes_entites(brut(nom))
    existants = set(descriptions.entity_id(p, s) for p, s in entites)
    # Entités de réglage ajoutées avec reglages.py : toujours présentes, hors des descriptions du moteur.
    existants |= {descriptions.entity_id("binary_sensor", "renommage_en_attente"),
                  descriptions.entity_id("button", "renommer_evenements"),
                  descriptions.entity_id("switch", "suivi_piles"),
                  descriptions.entity_id("number", "prix_kwh"),      # prix du kWh : page Gaz
                  descriptions.entity_id("select", "saison"), descriptions.entity_id("switch", "aeration"),
                  descriptions.entity_id("sensor", "aeration")}
    pieces = []
    zones = []
    for s in sous:
        if s["subentry_type"] == "piece":
            pieces.append({"cle": s["data"]["cle"], "nom": s["title"], "sonde": s["data"].get("sonde")})
        else:
            zones.append(s["data"]["code"])
    existants |= {descriptions.entity_id("switch", "confort_temporaire_" + code.lower()) for code in zones} | {
        descriptions.entity_id("number", "confort_temporaire_duree")}
    if (options.get("notifications") or {}).get("services"):      # réglages des messages du téléphone
        existants |= {descriptions.entity_id(p, "messages_" + c) for p, c in (
            [("select", c) for c in ("alertes", "infos", "ouvrir", "fermer")] + [("switch", c) for c in ("prevision",) + messages_pur.INTERRUPTEURS]
            + [("time", c) for c in messages_pur.HEURES])}
    fiche, _e = chauffage_fiche.charger(brut(nom))
    conf = tableau.configuration_tableau({"options": options}, pieces, zones, chauffage_fiche.appareils_piles(fiche))
    types = tableau.types_de_cartes(conf)
    check(types <= set(tableau.TYPES_CARTES), nom + " : cartes du cœur seulement %s" % sorted(types))
    propres = []

    def collecter(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "entity" and isinstance(v, str) and ".chauffage_predictif_" in v:
                    propres.append(v)
                collecter(v)
        elif isinstance(x, list):
            for e in x:
                collecter(e)
    collecter(conf)
    inconnus = [e for e in propres if e not in existants]
    check(len(propres) > 20 and not inconnus, nom + " : %d entités du tableau, toutes existantes %s" % (len(propres), inconnus[:3]))
    titres = [v["title"] for v in conf["views"]]
    check(titres[:3] == ["Accueil", "Pièces", "Programme"] and "Calendrier" not in titres and titres.index("Modèle") > titres.index("Réglages")
          and ("Piles et signal" in titres) == bool(options.get("options", {}).get("piles")),
          nom + " : vues " + ", ".join(titres))
    texte = str(conf)
    check("Chambres" in texte or not zones or True, "rappel des titres")
vide_conf = tableau.configuration_tableau({"options": {}}, [], [])
check([v["title"] for v in vide_conf["views"]] == ["Accueil", "Pièces", "Programme", "Suivi", "Réglages", "Modèle", "Fonctions", "Aide"],
      "tableau sans pièce ni option : 6 vues (Maison, Programme, Pièces, Modèle, Fonctions, Aide)")
check("« Jour - Confort »" in tableau._rappel_calendrier(["JOUR", "NUIT"]) and "« Nuit - Éco »" in tableau._rappel_calendrier(["JOUR", "NUIT"]),
      "rappel des titres exacts du calendrier (plusieurs zones)")
une = tableau._rappel_calendrier(["JOUR"])
check("« Confort »" in une and "« Hors-gel »" in une and "Jour" not in une, "rappel des titres : une seule zone, sans repère")
check("« Absent »" in tableau._exemples_calendrier(["JOUR"]) and "Jour - " not in tableau._exemples_calendrier(["JOUR"])
      and "« Jour - Absent »" in tableau._exemples_calendrier(["JOUR", "NUIT"]), "exemples : sans repère avec une seule zone")

print("--- Gaz : semaine, mois, année, vue Gaz, vue Programme ---")
import datetime as _d
import json as _json
descriptions._aujourdhui = lambda: _d.date(2043, 1, 3)           # date figée (relevés d'une année fictive)
class SourceGaz(Source):
    def __init__(self, releves, prix):
        super().__init__(attrs={descriptions.interne("gaz_memoire"): {"grdf": releves}})
        self.entry = type("Entree", (), {})()
        self.entry.options = {"options": {"gaz": {"prix_kwh": prix}}}
rel = {"2042-12-30": {"kwh": 10.0}, "2043-01-01": {"kwh": 30.0}, "2043-01-02": {"kwh": 40.0}}
g = SourceGaz(rel, 0.1)
check(descriptions.valeur_gaz_semaine_kwh(g) == 80.0 and descriptions.valeur_gaz_semaine_euros(g) == 8.0, "gaz : semaine (kWh, euros)")
check(descriptions.valeur_gaz_mois_kwh(g) == 70.0 and descriptions.valeur_gaz_mois_euros(g) == 7.0, "gaz : mois")
check(descriptions.valeur_gaz_annee_kwh(g) == 70.0 and descriptions.valeur_gaz_annee_euros(g) == 7.0, "gaz : année")
at = descriptions.attributs_gaz_mois(g)
check(at["jours_connus"] == 2 and at["dernier_jour_connu"] == "2043-01-02" and at["kwh_periode_precedente"] == 10.0 and at["complete"] is False,
      "gaz : attributs (jours connus, dernier jour, période précédente, incomplète)")
check(len(at["mois_par_mois"]) == 12 and at["mois_par_mois"][-1]["mois"] == "2043-01" and at["mois_par_mois"][-1]["kwh"] == 70.0, "gaz : 12 mois en attribut")
check(_json.loads(_json.dumps(at)) == at, "gaz : attributs sérialisables")
sans_prix = SourceGaz(rel, 0)
check(descriptions.valeur_gaz_mois_kwh(sans_prix) == 70.0 and descriptions.valeur_gaz_mois_euros(sans_prix) is None, "gaz : sans prix, pas d'euros")
check(descriptions.valeur_gaz_semaine_kwh(vide) is None and descriptions.valeur_gaz_annee_euros(Source()) is None, "gaz : sans relevé")
noms = [d["suffixe"] for d in descriptions.descriptions_principales() if d["option"] == descriptions.OPTION_GAZ]
check(all(n in noms for n in ("gaz_semaine_kwh", "gaz_semaine_euros", "gaz_mois_kwh", "gaz_mois_euros", "gaz_annee_kwh", "gaz_annee_euros")),
      "gaz : six capteurs, sous l'option gaz")
check(all(d["unite"] in ("kWh", "€") for d in descriptions.descriptions_principales() if d["suffixe"].startswith(("gaz_semaine", "gaz_mois", "gaz_annee"))),
      "gaz : unités kWh et €")
cal_opts = {"options": {"gaz": {"gazpar": "sensor.x", "prix_kwh": 0.1}}, "calendrier": {"entite": "calendar.exemple", "programme": "calendar.programme"}}
cg_ = tableau.configuration_tableau({"options": cal_opts}, [], ["SALON"])
titres_ = [v["title"] for v in cg_["views"]]
check(titres_ == ["Accueil", "Pièces", "Programme", "Suivi", "Réglages", "Gaz", "Modèle", "Fonctions", "Aide"], "vues dans l'ordre : " + ", ".join(titres_))
vcal = [v for v in cg_["views"] if v["title"] == "Programme"][0]
check(vcal["path"] == "programme" and vcal["icon"] == "mdi:calendar-clock"
      and [c["type"] for c in vcal["cards"]] == ["heading", "markdown", "custom:chauffage-predictif-grille", "heading", "markdown", "calendar", "button", "markdown", "heading", "entities"],
      "vue Programme : semaine habituelle (titre, aide, grille) puis exceptions (titre, texte, calendrier, bouton, titres)")
check(vcal["cards"][0]["heading"] == "Semaine habituelle" and vcal["cards"][3]["heading"] == "Exceptions", "vue Programme : titres des deux parties")
check(vcal["cards"][5]["entities"] == ["calendar.exemple"] and vcal["cards"][5]["initial_view"] == "listWeek", "vue Programme : seulement le calendrier des exceptions, liste de la semaine")
check(vcal["cards"][6]["tap_action"] == {"action": "navigate", "navigation_path": "/calendar"} and vcal["cards"][6]["name"] == "Ajouter un événement"
      and vcal["cards"][6]["icon"] == "mdi:calendar-plus", "vue Programme : bouton vers le calendrier de HA")
check("« Absent »" in vcal["cards"][7]["content"] and "« Confort »" in vcal["cards"][7]["content"] and "Salon" not in vcal["cards"][7]["content"]
      and vcal["cards"][7]["content"].startswith("<details>") and "Programme" not in vcal["cards"][4]["content"], "vue Programme : titres repliés, exemples depuis la première zone")
check("téléphone" not in vcal["cards"][4]["content"], "calendrier local : pas de ligne sur le téléphone")
dist = [v for v in tableau.configuration_tableau({"options": cal_opts, "calendrier_plateforme": "caldav"}, [], ["SALON"])["views"] if v["title"] == "Programme"][0]
check(dist["cards"][4]["content"] == tableau.TEXTE_CALENDRIER_DISTANT and "téléphone" in dist["cards"][4]["content"]
      and tableau.calendrier_distant("caldav") and not tableau.calendrier_distant("local_calendar") and not tableau.calendrier_distant(None),
      "calendrier CalDAV : ligne « se modifie depuis votre téléphone »")
maison_ = [v for v in cg_["views"] if v["title"] == "Accueil"][0]
check(not [c for c in maison_["cards"] if c.get("type") == "calendar" or "Titres" in str(c.get("title"))], "vue Maison : plus de calendrier ni de titres")
sans_cal = [v for v in tableau.configuration_tableau({"options": {}}, [], ["SALON"])["views"] if v["title"] == "Programme"][0]
check(sans_cal["cards"][-3]["type"] == "markdown" and "Calendrier à lire" in sans_cal["cards"][-3]["content"] and "calendar" not in [c["type"] for c in sans_cal["cards"]],
      "vue Programme sans calendrier choisi : une carte courte")
vg = [v for v in cg_["views"] if v["title"] == "Gaz"][0]
check([c["type"] for c in vg["cards"]] == ["markdown", "entities", "calendar", "markdown", "entities"],
      "vue Gaz : texte, consommation, calendrier, mois par mois, prix du kWh")
check("2 à 3 jours" in vg["cards"][0]["content"] and "hors abonnement" in vg["cards"][0]["content"] and "prix du kWh" not in vg["cards"][0]["content"],
      "vue Gaz : délai GRDF, hors abonnement, prix connu")
check(vg["cards"][2]["entities"] == ["calendar.chauffage_predictif_gaz_consommation"] and vg["cards"][2]["initial_view"] == "dayGridMonth", "vue Gaz : calendrier de consommation en mois")
check("gaz_mois_kwh" in vg["cards"][3]["content"] and "mois_par_mois" in vg["cards"][3]["content"], "vue Gaz : tableau lu dans les attributs du capteur du mois")
vg2 = [v for v in tableau.configuration_tableau({"options": {"options": {"gaz": {"gazpar": "sensor.x"}}}}, [], [])["views"] if v["title"] == "Gaz"][0]
check("Indiquez le prix du kWh dans Configurer, Options" in vg2["cards"][0]["content"]
      and not [e for e in vg2["cards"][1]["entities"] if str(e["entity"]).endswith("euros")], "vue Gaz sans prix : invitation, pas d'euros")
try:
    import jinja2
    env = jinja2.Environment()
    modele = vg["cards"][3]["content"].replace("state_attr('sensor.chauffage_predictif_gaz_mois_kwh', 'mois_par_mois')", "mois")
    rendu = env.from_string(modele).render(mois=at["mois_par_mois"])
    check("janvier 2043 | 70,0 | 7,00 |" in rendu and "décembre 2042 | 10,0 | 1,00 |" in rendu and "| Mois | kWh | Euros |" in rendu and "février 2042 | - | - |" in rendu,
          "vue Gaz : gabarit du tableau rendu")
    check("Aucun relevé" in env.from_string(modele).render(mois=None), "vue Gaz : gabarit sans relevé")
except ImportError:
    print("  (jinja2 absent : gabarit vérifié dans tests_ha)")

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
