"""Suivi de la chauffe réelle : consommation d'abord, sécurité ensuite (lecture seule).

Usage : python3 suivi/suivi_chauffe.py [heures]   (fenêtre d'analyse, 4 h par défaut ; le contrôle quotidien prend 24)
Écrit les données brutes dans local/donnees/AAAAMMJJ_HHMM.json et affiche un rapport texte.
Ne commande RIEN dans Home Assistant. Les entités suivies viennent de la configuration de l'intégration (diagnostics),
l'état du moteur du service `chauffage_predictif.lire_etat`, l'accès à HA de `outils/ha_api.py` (jeton jamais affiché).

Indicateurs de surconsommation :
- temps de marche réel du relais (historique du switch), nombre de démarrages, marche continue ;
- chauffe alors que la pièce est déjà à sa cible ou au-dessus ;
- dépassement : température au-dessus de la cible demandée (gaz dépensé pour rien) ;
- préchauffe trop tôt : cible atteinte longtemps avant le début de l'événement ;
- chauffe en mode Absent / Hors gel au-dessus de leur consigne ;
- vanne ouverte relais en marche pour une zone qui ne demande rien.
"""
import json
import os
import sys
import urllib.parse
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import contexte  # noqa: E402  (met aussi `outils/` et le moteur dans le chemin)
import chauffage_fiche  # noqa: E402
import ha_api  # noqa: E402

RACINE = contexte.RACINE
HEURES = float(sys.argv[1]) if len(sys.argv) > 1 else 4.0
DELAI_LECTURE_S = 120        # l'historique de 24 h est volumineux : délai de lecture large

try:
    FICHE = contexte.charger_fiche()
    CLIENT = contexte.client_ha(DELAI_LECTURE_S)
except (contexte.ErreurSuivi, ha_api.ErreurHA) as erreur:
    print("Collecte impossible : %s" % erreur)
    sys.exit(1)

_install = contexte.parametres()["installation"]
# Début de la période suivie : date d'installation (local/installation.json) ; None si inconnue.
DEBUT_SUIVI = datetime(_install.year, _install.month, _install.day).astimezone() if _install else None
COMMANDE = chauffage_fiche.commande_chaudiere(FICHE)       # « relais » (défaut) ou « aucune » (chaudière autonome)
RELAIS = FICHE["chaudiere"]["relais"]                       # None en commande « aucune »
MARCHE = FICHE["chaudiere"].get("marche")                   # capteur de marche (« aucune » seulement, facultatif)
ROLES = chauffage_fiche.roles_zones(FICHE)                  # {pièce: « vanne » | « consigne »}
ENTITE_MARCHE = RELAIS if COMMANDE == "relais" else MARCHE  # historique de marche (None : non mesurée)
TETES = list(chauffage_fiche.tetes_regulateur(FICHE).keys())
DECALAGES = chauffage_fiche.decalages(FICHE)          # {tête: entité du décalage local} (têtes qui en déclarent un)
SONDES = []
for _cle in FICHE["pieces"]:
    SONDES.append(FICHE["pieces"][_cle]["sonde"])
if FICHE["exterieur"].get("sonde"):
    SONDES.append(FICHE["exterieur"]["sonde"])
CONSTANTES = chauffage_fiche.constantes(FICHE)
# Noms des réglages dans `lire_etat` (clés « reglages » de la réponse de l'intégration).
CONSIGNES = ["input_number.chauffage_confort", "input_number.chauffage_eco", "input_number.chauffage_absent",
             "input_number.chauffage_hors_gel", "input_number.chauffage_cycle_min", "input_number.chauffage_attente_solaire",
             "input_boolean.chauffage_general", "input_boolean.chauffage_pilotage_reel"]

maintenant = datetime.now().astimezone()
rapport = []
donnees = {"genere_a": maintenant.isoformat(timespec="seconds"), "fenetre_h": HEURES}


def dire(texte=""):
    rapport.append(texte)


def get(chemin):
    return CLIENT.get("/api/" + chemin)


def etat(entite):
    try:
        return CLIENT.etat(entite)
    except ha_api.ErreurHA:
        return None


def historique(entites, debut, attributs=True):
    url = ("history/period/" + urllib.parse.quote(debut.isoformat()) + "?end_time=" + urllib.parse.quote(maintenant.isoformat())
           + "&filter_entity_id=" + ",".join(entites) + "&significant_changes_only=0"
           + ("" if attributs else "&no_attributes&minimal_response"))
    resultat = {}
    for serie in get(url) or []:
        if serie:
            resultat[serie[0]["entity_id"]] = serie
    return resultat


def instant(texte):
    try:
        return datetime.fromisoformat(str(texte)).astimezone()
    except Exception:
        return None


def h(dt):
    return dt.strftime("%d/%m %H:%M") if dt else "?"


def minutes_on(serie, debut):
    """Minutes à « on » et nombre de passages à « on » dans [debut, maintenant]."""
    total, demarrages, precedent, depuis = 0.0, 0, None, None
    for point in serie:
        t = max(instant(point["last_changed"]), debut)
        if precedent == "on" and depuis is not None:
            total += (t - depuis).total_seconds() / 60.0
        if point["state"] == "on" and precedent != "on" and instant(point["last_changed"]) >= debut:
            demarrages += 1
        precedent, depuis = point["state"], t
    if precedent == "on" and depuis is not None:
        total += (maintenant - depuis).total_seconds() / 60.0
    return round(total, 1), demarrages


# ------------------------------------------------------------------ contexte
dire("# Suivi de chauffe — %s (fenêtre %s h)" % (h(maintenant), HEURES))
r = contexte.etat_interne("regulateur", CLIENT) or {"attributes": {}}
ra = r["attributes"]
reglages = {}
for e in CONSIGNES:
    reglages[e.split(".")[1]] = contexte.reglage(e, CLIENT)
donnees["reglages"] = reglages
if COMMANDE == "relais":
    dire("Mode %s | relais souhaité %s, réel %s depuis %s | extérieur %s °C (%s)" % (
        ra.get("mode"), ra.get("relais_souhaite"), ra.get("relais_etat_reel"), str(ra.get("relais_depuis"))[5:16],
        ra.get("temperature_exterieure"), ra.get("source_temperature_exterieure")))
else:
    dire("Mode %s | chaudière autonome (aucune commande) : demande de chaleur %s depuis %s, marche %s | extérieur %s °C (%s)" % (
        ra.get("mode"), ra.get("relais_souhaite"), str(ra.get("relais_depuis"))[5:16], ra.get("chaudiere_marche"),
        ra.get("temperature_exterieure"), ra.get("source_temperature_exterieure")))
roles_texte = []
for _cle in ROLES:
    z_ = (ra.get("zones") or {}).get(_cle) or {}
    roles_texte.append("%s : %s%s%s" % (_cle, ROLES[_cle],
                                         (" consigne tête %s" % z_.get("consigne_tete")) if ROLES[_cle] == "consigne" else "",
                                         (" demande têtes %s" % z_.get("demande_tetes")) if ROLES[_cle] == "consigne" else ""))
dire("Rôle des têtes : " + " | ".join(roles_texte))
dire("Consignes : Confort %s, Éco %s, Absent %s, Hors-gel %s | cycle min %s min | attente soleil %s min" % (
    reglages.get("chauffage_confort"), reglages.get("chauffage_eco"), reglages.get("chauffage_absent"),
    reglages.get("chauffage_hors_gel"), reglages.get("chauffage_cycle_min"), reglages.get("chauffage_attente_solaire")))

# ------------------------------------------------------------------ énergie : relais
dire("\n## 1. Consommation (" + ("relais = brûleur + circulateur" if COMMANDE == "relais" else "chaudière autonome : marche lue sur le capteur de marche, s'il existe") + ")")
energie = {}
periodes = [("fenetre", maintenant - timedelta(hours=HEURES)), ("24h", maintenant - timedelta(hours=24))]
if DEBUT_SUIVI is not None:
    periodes.append(("depuis_debut_suivi", DEBUT_SUIVI))
for nom, debut in periodes:
    try:
        if ENTITE_MARCHE is None:
            energie[nom] = (None, None)      # marche non mesurée : aucune valeur supposée
            continue
        serie = historique([ENTITE_MARCHE], debut, attributs=False).get(ENTITE_MARCHE, [])
        energie[nom] = minutes_on(serie, debut)
    except Exception as erreur:
        energie[nom] = ("erreur", str(erreur))
for nom in ["fenetre", "24h", "depuis_debut_suivi"]:
    energie.setdefault(nom, (None, None))     # période inconnue (installation non datée)
donnees["relais"] = energie
continu = None
if COMMANDE == "relais" and ra.get("relais_etat_reel") == "on" and instant(ra.get("relais_depuis")):
    continu = round((maintenant - instant(ra.get("relais_depuis"))).total_seconds() / 3600.0, 2)
donnees["marche_continue_h"] = continu
dire("Relais en marche : %s min sur %s h (%s démarrages) | %s min sur 24 h (%s démarrages) | %s min depuis le début du suivi (%s démarrages)" % (
    energie["fenetre"][0], HEURES, energie["fenetre"][1], energie["24h"][0], energie["24h"][1],
    energie["depuis_debut_suivi"][0], energie["depuis_debut_suivi"][1]))
if continu is not None:
    dire("Marche continue en cours : %s h" % continu)

# ------------------------------------------------------------------ énergie : par zone (historique du régulateur)
dire("\n## 2. Chauffe par zone (historique du régulateur, fenêtre %s h)" % HEURES)
zones_bilan = {}
try:
    lignes = historique([contexte.ENTITE_ETAT], maintenant - timedelta(hours=max(HEURES, 24))).get(contexte.ENTITE_ETAT, [])
except Exception as erreur:
    lignes = []
    dire("Historique du régulateur illisible : %s" % erreur)
debut_fenetre = maintenant - timedelta(hours=HEURES)
for i, ligne in enumerate(lignes):
    a = ligne.get("attributes", {})
    t = instant(ligne["last_updated"])
    t_suivant = instant(lignes[i + 1]["last_updated"]) if i + 1 < len(lignes) else maintenant
    duree = max(0.0, (t_suivant - t).total_seconds() / 60.0)
    relais = a.get("relais_souhaite") and a.get("mode") == "REEL"
    # L'historique ne garde pas `zones` (trop gros pour le recorder avec 10 pièces) mais `zones_resume` (P12).
    for nom, z in (a.get("zones_resume") or a.get("zones") or {}).items():
        b = zones_bilan.setdefault(nom, {"chauffe_min": 0.0, "chauffe_au_dessus_cible_min": 0.0, "depassement_max": None,
                                         "au_dessus_cible_05_min": 0.0, "chauffe_absent_horsgel_min": 0.0,
                                         "vanne_ouverte_sans_demande_min": 0.0, "prechauffes": {}, "temp_min": None, "temp_max": None})
        temp, cible, demandee = z.get("temperature"), z.get("cible_optimisee"), z.get("cible_demandee")
        if t >= debut_fenetre and temp is not None:
            b["temp_min"] = temp if b["temp_min"] is None else min(b["temp_min"], temp)
            b["temp_max"] = temp if b["temp_max"] is None else max(b["temp_max"], temp)
        en_chauffe = bool(z.get("chauffe")) and bool(z.get("vanne_ouverte")) and relais
        if t >= debut_fenetre:
            if en_chauffe:
                b["chauffe_min"] += duree
                if temp is not None and cible is not None and temp >= cible:
                    b["chauffe_au_dessus_cible_min"] += duree
                if z.get("mode_demande") in ["ABSENT", "HORS_GEL"]:
                    b["chauffe_absent_horsgel_min"] += duree
            if relais and z.get("vanne_ouverte") and not z.get("chauffe"):
                b["vanne_ouverte_sans_demande_min"] += duree
            # Dépassement : au-dessus de la cible réellement visée (préchauffe comprise).
            reference = None
            for valeur in [demandee, cible]:
                if valeur is not None and (reference is None or valeur > reference):
                    reference = valeur
            if temp is not None and reference is not None:
                ecart = round(temp - reference, 2)
                b["depassement_max"] = ecart if b["depassement_max"] is None else max(b["depassement_max"], ecart)
                if ecart > 0.5:
                    b["au_dessus_cible_05_min"] += duree
        # Préchauffes (sur 24 h) : heure à laquelle la cible est atteinte vs début de l'événement
        rel = z.get("prochaine_relance") or {}
        if z.get("etat") in ["PRECHAUFFE", "PRECHAUFFE_ATTEINTE"] and rel.get("debut_evenement"):
            p = b["prechauffes"].setdefault(rel["debut_evenement"], {"cible": rel.get("cible"), "debut_chauffe": None, "atteinte": None,
                                                                    "demarrage_calcule": rel.get("demarrage_calcule")})
            if p["debut_chauffe"] is None and z.get("etat") == "PRECHAUFFE" and en_chauffe:
                p["debut_chauffe"] = t.isoformat(timespec="minutes")
            if p["atteinte"] is None and temp is not None and rel.get("cible") is not None and temp >= rel["cible"] - 0.3:
                p["atteinte"] = t.isoformat(timespec="minutes")
for nom, b in zones_bilan.items():
    for cle in ["chauffe_min", "chauffe_au_dessus_cible_min", "au_dessus_cible_05_min", "chauffe_absent_horsgel_min", "vanne_ouverte_sans_demande_min"]:
        b[cle] = round(b[cle], 1)
    dire("- %-13s T %s→%s °C | chauffe %s min | chauffe déjà à la cible %s min | dépassement max %s °C (%s min > +0,5) | chauffe en Absent/Hors-gel %s min | vanne ouverte sans demande %s min" % (
        nom, b["temp_min"], b["temp_max"], b["chauffe_min"], b["chauffe_au_dessus_cible_min"], b["depassement_max"],
        b["au_dessus_cible_05_min"], b["chauffe_absent_horsgel_min"], b["vanne_ouverte_sans_demande_min"]))
    for debut_ev, p in sorted(b["prechauffes"].items()):
        avance = None
        if p["atteinte"] and instant(debut_ev):
            avance = round((instant(debut_ev) - instant(p["atteinte"])).total_seconds() / 60.0)
        p["avance_min"] = avance
        dire("    préchauffe pour %s (%s °C) : démarrage calculé %s, chauffe dès %s, cible atteinte %s → %s" % (
            h(instant(debut_ev)), p["cible"], str(p["demarrage_calcule"])[5:16], str(p["debut_chauffe"])[5:16], str(p["atteinte"])[5:16],
            ("%s min d'avance" % avance) if avance is not None and avance >= 0 else (("%s min de retard" % -avance) if avance is not None else "pas encore atteinte")))
donnees["zones"] = zones_bilan

# ------------------------------------------------------------------ état instantané des zones
dire("\n## 3. Zones maintenant")
for nom, z in (ra.get("zones") or {}).items():
    rel = z.get("prochaine_relance") or {}
    dire("- %-13s %-19s %s °C (%s) → cible %s (%s) | chauffe %s vanne %s tête %s | vitesse %s (%s) retard %s h (%s) | relance %s à %s, démarrage %s" % (
        nom, z.get("etat"), z.get("temperature"), z.get("source_temperature"), z.get("cible_optimisee"), z.get("mode_demande"),
        z.get("chauffe"), z.get("vanne_ouverte"), z.get("tete_confirme_ouverture"), z.get("vitesse_montee"), z.get("vitesse_source"),
        z.get("retard_plancher_h"), z.get("retard_source"), rel.get("mode"), str(rel.get("debut_evenement"))[5:16],
        str(rel.get("demarrage_calcule"))[5:16]))
donnees["zones_maintenant"] = ra.get("zones")

# ------------------------------------------------------------------ inertie apprise
dire("\n## 4. Inertie apprise (valeurs de départ de l'émetteur : %s °C/h, retard %s h)" % (
    CONSTANTES.get("VITESSE_MONTEE_DEFAUT"), CONSTANTES.get("RETARD_REPONSE_DEFAUT_H")))
m = (contexte.etat_interne("modele", CLIENT) or {"attributes": {}})["attributes"]
for nom, z in (m.get("zones") or {}).items():
    dire("- %-13s mesures de chauffe %s | vitesse %s °C/h | retard %s min (départ à froid %s, à chaud %s) | dérive %s °C (n=%s) | k %s, confiance %s %%, erreur 1 h %s" % (
        nom, z.get("chauffe_n"), z.get("chauffe_vitesse_moyenne"), z.get("retard_reponse_min"), z.get("retard_dalle_froide_min"),
        z.get("retard_dalle_tiede_min"), z.get("derive_apres_arret"), z.get("derive_apres_arret_n"), z.get("k"), z.get("confiance"),
        z.get("erreur_1h")))
    # Dérive mesurée jusqu'au pic
    dd = z.get("derive_derniere") or {}
    if z.get("derive_en_cours_depuis") or dd:
        texte = "mesure en cours (arrêt %s)" % str(z.get("derive_en_cours_depuis"))[11:16] if z.get("derive_en_cours_depuis") else "aucune mesure en cours"
        if dd:
            texte += " | dernière : arrêt %s à %s °C, dérive %s °C, pic %s min après l'arrêt, chauffe %s min, %s" % (
                str(dd.get("arret"))[5:16], dd.get("temperature_arret"), dd.get("derive"), dd.get("delai_pic_min"),
                dd.get("duree_chauffe_min"), "enregistrée" if dd.get("enregistree") else "écartée : " + str(dd.get("ecartee")))
        dire("  %-13s dérive : %s" % ("", texte))
donnees["modele"] = m.get("zones")

# Modèle air + dalle en parallèle : appris, comparaisons avec le modèle actuel, prise de main
md = (contexte.etat_interne("modele_dalle", CLIENT) or {"attributes": {}})["attributes"]
if md:
    dire("\n## 4 bis. Modèle air + dalle (en parallèle, aucune commande) : %s jour(s) d'apprentissage, passage %s ms"
         % (md.get("jours_apprentissage", md.get("jours_absence_appris")), md.get("duree_passage_ms")))
    for nom, p in (md.get("pieces") or {}).items():
        dire("- %-13s cycles appris %s | dalle %s °C/h, charge %s h, eau %s min (netteté %s) | écarts moyens %s | libre 3 h %s | prêt %s %s" % (
            nom, p.get("cycles_appris"), p.get("puissance_dalle_c_h"), p.get("temps_charge_dalle_h"), p.get("delai_eau_min"),
            p.get("nettete"), p.get("ecarts_moyens"), p.get("ecarts_libres_3h"), p.get("pret_a_prendre_la_main"),
            "; ".join(p.get("raisons") or [])))
        for c in p.get("dernieres_comparaisons") or []:
            dire("    %s : %s" % (str(c.get("debut"))[5:16], c))
    donnees["modele_dalle"] = md

# ------------------------------------------------------------------ sécurité
dire("\n## 5. Sécurité")
dire("Défauts de chauffe %s, verrou %s, coupures têtes refermées %s" % (ra.get("defauts_chauffe"), ra.get("verrou_chauffe"), ra.get("coupures_tetes_fermees")))
if COMMANDE == "relais" and ra.get("mode") == "REEL" and ra.get("relais_souhaite") is not None:
    attendu = "on" if ra.get("relais_souhaite") else "off"
    if ra.get("relais_etat_reel") != attendu:
        dire("ALERTE : relais %s alors que le régulateur le veut %s" % (ra.get("relais_etat_reel"), attendu))
for tete in TETES:
    s = etat(tete)
    d = etat(DECALAGES[tete]) if tete in DECALAGES else None
    dire("- %-32s %s consigne %s action %s | décalage %s" % (tete, s["state"] if s else "?", (s or {}).get("attributes", {}).get("temperature"),
                                                            (s or {}).get("attributes", {}).get("hvac_action"),
                                                            d["state"] if d else "non géré"))
for sonde in SONDES:
    s = etat(sonde)
    age = None
    if s and instant(s.get("last_reported") or s.get("last_updated")):
        age = round((maintenant - instant(s.get("last_reported") or s.get("last_updated"))).total_seconds() / 60.0)
    dire("- %-45s %s (relevé il y a %s min)" % (sonde, s["state"] if s else "?", age))
try:
    journal_ha = CLIENT.ws({"type": "system_log/list"})
except Exception as erreur:
    journal_ha = []
    dire("journal de HA illisible : %s" % erreur)
try:
    zha = CLIENT.ws({"type": "zha/devices"})      # absent si l'installation n'utilise pas ZHA
except Exception:
    zha = []
erreurs = []
for entree in journal_ha or []:
    quand = datetime.fromtimestamp(entree.get("timestamp", 0)).astimezone()
    if quand >= maintenant - timedelta(hours=max(HEURES, 4)) and ("chauffage_predictif" in entree.get("name", "") or entree.get("level") in ["ERROR", "CRITICAL"]):
        erreurs.append("%s %s x%s %s : %s" % (h(quand), entree.get("level"), entree.get("count"), entree.get("name"), " | ".join(entree.get("message", []))[:200]))
dire("Journal HA (%s h) : %s" % (max(HEURES, 4), "rien" if not erreurs else ""))
for e in erreurs:
    dire("  " + e)
indisponibles = [a.get("user_given_name") or a.get("name") for a in (zha or []) if not a.get("available")]
dire("Zigbee indisponibles : %s" % (", ".join(indisponibles) if indisponibles else "aucun"))
# Réparations ouvertes de l'intégration (liste des diagnostics), en noms d'usage : jamais un identifiant dans le rapport.
REPARATIONS = {
    "verrou_securite": "chauffage bloqué par sécurité (chauffe sans effet)",
    "pause_securite": "chauffage en pause par précaution",
    "chauffage_arrete": "chaudière arrêtée par sécurité parce que l'intégration ne tournait plus",
    "moteur_en_erreur": "une partie du calcul ne fonctionne plus",
    "moteur_muet": "le calcul ne tourne plus",
    "minuterie_refusee": "le relais refuse la minuterie de secours",
    "apprentissage_en_pause": "apprentissage en pause depuis trop longtemps",
    "apprentissage_en_pause_chauffe": "apprentissage en pause alors qu'une pièce va chauffer",
    "commande_concurrente": "une automatisation touche à la chaudière ou aux têtes",
    "fuseau_different": "fuseau horaire du système différent de celui de Home Assistant",
    "redemarrage_necessaire": "redémarrage de Home Assistant nécessaire après une mise à jour",
    "memoire_protegee": "mémoire apprise illisible",
    "moteur_pyscript_actif": "un autre moteur de chauffage commande en même temps",
}
reparations = []
try:
    diag = contexte.diagnostic_depuis_ha(CLIENT)
    diag = diag.get("data") if isinstance(diag, dict) and isinstance(diag.get("data"), dict) else diag
    for identifiant in (diag or {}).get("reparations") or []:
        identifiant = str(identifiant)
        if identifiant.startswith("tete_echouee_"):
            reparations.append("une tête a échoué à l'essai (pilotage réel en attente de confirmation)")
        else:
            reparations.append(REPARATIONS.get(identifiant, "autre réparation ouverte (voir la page de l'intégration)"))
except Exception as erreur:
    dire("réparations illisibles : %s" % erreur)
dire("Réparations ouvertes : %s" % ("; ".join(reparations) if reparations else "aucune"))
donnees["securite"] = {"journal": erreurs, "zigbee_indisponibles": indisponibles, "reparations": reparations}

# ------------------------------------------------------------------ journal du régulateur
mem = (contexte.etat_interne("regulateur_memoire", CLIENT) or {"attributes": {}})["attributes"]
dire("\n## 6. Journal du régulateur (fenêtre)")
for j in mem.get("journal") or []:
    if instant(j.get("heure")) and instant(j.get("heure")) >= debut_fenetre:
        dire("  %s %-13s %-26s %s" % (str(j.get("heure"))[5:16], j.get("zone"), j.get("evenement"), j.get("detail")))

# ------------------------------------------------------------------ calendrier
c = (contexte.etat_interne("calendar_state", CLIENT) or {"attributes": {}})["attributes"]
dire("\n## 7. Calendrier : ok=%s, ignorés %s" % (c.get("calendar_ok"), c.get("evenements_ignores")))
for zone, z in sorted((c.get("zones") or {}).items()):
    dire("- %s : %s (%s °C) jusqu'au %s | puis %s (%s °C) le %s" % (zone, z.get("current"), z.get("current_temperature"),
                                                                  str(z.get("current_end"))[5:16], z.get("next"), z.get("next_temperature"), str(z.get("next_start"))[5:16]))

# ------------------------------------------------------------------ gaz (option gaz de la configuration, lecture seule)
if FICHE["options"].get("gaz"):
    gz = contexte.etat_interne("gaz", CLIENT) or {"state": None, "attributes": {}}
    a = gz["attributes"]
    dire("\n## 8. Gaz : %s €/h de chauffe, %s kWh/h sur %s h | base eau chaude %s kWh/j (%s j) | dernier jour relevé %s | mois %s kWh = %s €"
         % (gz["state"], a.get("kwh_par_heure_marche"), a.get("heures_retenues"), a.get("base_eau_chaude_kwh_jour"),
            a.get("base_jours"), a.get("dernier_jour_grdf"), a.get("kwh_mois_grdf"), a.get("euros_mois_grdf")))
    for j in (a.get("jours") or [])[-7:]:
        dire("- %s : marche %s h | %s kWh (%s €) | chauffage %s kWh, %s kWh/h | T ext du relevé %s"
             % (j.get("jour"), j.get("heures_marche"), j.get("kwh"), j.get("euros"), j.get("kwh_chauffage"),
                j.get("kwh_par_heure"), j.get("t_ext_grdf")))
    donnees["gaz"] = a

# ------------------------------------------------------------------ sortie
dossier = os.path.join(contexte.LOCAL, "donnees")
os.makedirs(dossier, exist_ok=True)
with open(os.path.join(dossier, maintenant.strftime("%Y%m%d_%H%M") + ".json"), "w", encoding="utf-8") as fichier:
    json.dump(donnees, fichier, ensure_ascii=False, indent=1, default=str)
print("\n".join(rapport))
