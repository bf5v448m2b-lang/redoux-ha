"""Capacités détectées des appareils (thermomètres, têtes), ZHA et Zigbee2MQTT : la personne ne désigne jamais d'entité.

Module PUR : aucune importation de Home Assistant, aucune entrée-sortie. Il s'appuie sur `decouverte.py` (entités associées
à une tête, sonde externe, choix de sonde, intégration d'origine) et reçoit les registres sous la forme de
`decouverte` : `{"areas", "appareils", "entites", "etats"}` ; les entités du registre peuvent porter en plus
`disabled_by` et `device_class` (pour reconnaître un capteur de signal désactivé, qui n'a pas d'état).
Tout ce qui vient d'une heuristique de nom reste « à confirmer à l'essai » : rien n'est déduit du modèle de l'appareil.
"""
import copy

from . import decouverte

# Repère (minutes) au-delà duquel un thermomètre est jugé lent : le régulateur lit la température toutes les 5 minutes ;
# 15 minutes (3 relevés) est la limite au-delà de laquelle la pièce réagit avec retard.
REPERE_RELEVE_MIN = 15
# Nombre minimal de relevés pour juger leur fréquence (en dessous : rien n'est affirmé).
RELEVES_MIN = 4
# Consignes d'ouverture / fermeture proposées par défaut et bornes des champs de l'assistant (comme `flux_pur.f_tetes`).
OUVERTURE_DEFAUT = 30.0
FERMETURE_DEFAUT = 5.0
OUVERTURE_BORNES = (15.0, 40.0)
FERMETURE_BORNES = (5.0, 20.0)

CHAMPS_TETE = ("sonde_deportee", "sonde_deportee_choix", "choix_externe", "choix_interne", "decalage_entite",
               "batterie", "rssi", "lqi", "defaut")
CHAMPS_SONDE = ("sonde_batterie", "sonde_rssi", "sonde_lqi")

PRET = "pret"
A_VERIFIER = "a_verifier"


# ------------------------------------------------------------------ registres

def _index(registres):
    etats = {}
    for e in registres.get("etats") or []:
        etats[e.get("entity_id")] = e
    par_appareil = {}
    for e in registres.get("entites") or []:
        par_appareil.setdefault(e.get("device_id"), []).append(e)
    for liste in par_appareil.values():
        liste.sort(key=lambda x: x.get("entity_id") or "")
    appareils = {}
    for a in registres.get("appareils") or []:
        appareils[a.get("id")] = a
    return etats, par_appareil, appareils


def _attrs(etats, eid):
    return (etats.get(eid) or {}).get("attributes") or {}


def _classe(entite, etats):
    return _attrs(etats, entite["entity_id"]).get("device_class") or entite.get("device_class")


def _actif(entite):
    return not entite.get("disabled_by")


def appareil_de(entite_id, registres):
    """Identifiant de l'appareil d'une entité (None si inconnue)."""
    for e in registres.get("entites") or []:
        if e.get("entity_id") == entite_id:
            return e.get("device_id")
    return None


def source_zigbee(appareil, registres):
    """« zha », « zigbee2mqtt » ou None selon l'intégration d'origine de l'appareil (lue, jamais supposée)."""
    _etats, par_appareil, appareils = _index(registres)
    entites = par_appareil.get(appareil) or []
    integration = decouverte._integration(entites[0] if entites else None, appareils.get(appareil))
    if integration == "zha":
        return "zha"
    if integration == "mqtt":
        for ident in (appareils.get(appareil) or {}).get("identifiers") or []:
            if isinstance(ident, (list, tuple)) and len(ident) >= 2 and str(ident[1]).startswith("zigbee2mqtt"):
                return "zigbee2mqtt"
    return None


def _nom_appareil(appareil, appareils, etats, entite=None):
    nom = (appareils.get(appareil) or {}).get("name")
    if nom:
        return nom
    return (_attrs(etats, entite).get("friendly_name") if entite else None) or "appareil"


def _entite_climate(appareil, par_appareil, etats):
    for e in par_appareil.get(appareil) or []:
        if e["entity_id"].startswith("climate.") and _actif(e):
            return e["entity_id"]
    return None


def _est_temperature(e, etats):
    """Capteur de température actif ; une température prévue ou calculée par nos intégrations n'en est pas un."""
    return e["entity_id"].startswith("sensor.") and _actif(e) and _classe(e, etats) == "temperature" \
        and e.get("platform") not in decouverte.NOS_INTEGRATIONS


def _entite_temperature(appareil, par_appareil, etats):
    for e in par_appareil.get(appareil) or []:
        if _est_temperature(e, etats):
            return e["entity_id"]
    return None


def entites_appareil(appareil, registres):
    """Identifiants des entités actives d'un appareil (pour filtrer les sélecteurs de « Avancé »)."""
    _e, par_appareil, _a = _index(registres)
    res = []
    for e in par_appareil.get(appareil) or []:
        if _actif(e):
            res.append(e["entity_id"])
    return res


def appareils_tetes(registres):
    """Appareils qui portent un `climate`."""
    etats, par_appareil, _a = _index(registres)
    res = []
    for appareil in sorted(k for k in par_appareil if k):
        if _entite_climate(appareil, par_appareil, etats):
            res.append(appareil)
    return res


def appareils_thermometres(registres):
    """Appareils qui portent une température et pas de `climate` (la température d'une tête n'est jamais une sonde)."""
    etats, par_appareil, _a = _index(registres)
    res = []
    for appareil in sorted(k for k in par_appareil if k):
        if _entite_temperature(appareil, par_appareil, etats) and not _entite_climate(appareil, par_appareil, etats):
            res.append(appareil)
    return res


def _dans_zone(entite, appareil, zone, appareils):
    """Une entité est dans la zone si elle l'indique, ou si elle n'indique rien et que son appareil y est."""
    if entite.get("area_id"):
        return entite["area_id"] == zone
    return (appareils.get(appareil) or {}).get("area_id") == zone


def appareils_de_zone(zone, registres):
    """(appareil thermomètre ou None, [appareils têtes]) situés dans une zone de HA ; ordre alphabétique de
    l'appareil, une température mesurée passant avant une autre."""
    etats, par_appareil, appareils = _index(registres)
    therm, mesure = None, False
    tetes = []
    for appareil in sorted(k for k in par_appareil if k):
        for e in par_appareil[appareil]:
            if not _dans_zone(e, appareil, zone, appareils):
                continue
            if e["entity_id"].startswith("climate.") and _actif(e) and appareil not in tetes:
                tetes.append(appareil)
        if appareil in tetes:
            continue
        if not mesure and not _entite_climate(appareil, par_appareil, etats):
            for e in par_appareil[appareil]:
                if _est_temperature(e, etats) and _dans_zone(e, appareil, zone, appareils):
                    mesuree = decouverte.est_mesuree(_attrs(etats, e["entity_id"]))
                    if therm is None or mesuree:
                        therm, mesure = appareil, mesuree
                    break
    return therm, tetes


# ------------------------------------------------------------------ thermomètre et tête

def _mediane(valeurs):
    v = sorted(valeurs)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2.0


def frequence_releves(instants):
    """Écart médian (minutes, entier) entre des instants (secondes) ; None si trop peu de relevés pour l'affirmer."""
    if not instants or len(instants) < RELEVES_MIN:
        return None
    t = sorted(instants)
    ecarts = []
    for i in range(1, len(t)):
        ecarts.append(t[i] - t[i - 1])
    return int(round(_mediane(ecarts) / 60.0))


def _compagnons(entites, etats):
    """({rôle: entité} des capteurs actifs, signal désactivé) d'un appareil."""
    res = {}
    desactive = False
    for e in entites:
        eid = e["entity_id"]
        role = decouverte._role_compagnon(eid, {"device_class": _classe(e, etats)})
        if role is None:
            continue
        if not _actif(e):
            if role in ("rssi", "lqi"):
                desactive = True
            continue
        if role not in res:
            res[role] = eid
    if res.get("rssi") or res.get("lqi"):
        desactive = False
    return res, desactive


def thermometre(appareil, registres, historique=None):
    """Capacités d'un thermomètre : température (obligatoire, sinon None), humidité, batterie, signal (RSSI/LQI, noté
    « signal désactivé » si l'entité existe mais est désactivée), fréquence observée des relevés (`historique` :
    {entité: [instants en secondes]}, facultatif)."""
    etats, par_appareil, appareils = _index(registres)
    temp = _entite_temperature(appareil, par_appareil, etats)
    if temp is None:
        return None
    entites = par_appareil.get(appareil) or []
    comp, desactive = _compagnons(entites, etats)
    humidite = None
    for e in entites:
        if e["entity_id"].startswith("sensor.") and _actif(e) and _classe(e, etats) == "humidity":
            humidite = e["entity_id"]
            break
    return {"appareil": appareil, "nom": _nom_appareil(appareil, appareils, etats, temp), "entite": temp,
            "nom_entite": _attrs(etats, temp).get("friendly_name") or temp, "humidite": humidite,
            "batterie": comp.get("batterie"), "rssi": comp.get("rssi"), "lqi": comp.get("lqi"),
            "signal_desactive": desactive, "source": source_zigbee(appareil, registres),
            "releve_min": frequence_releves((historique or {}).get(temp))}


def _nombre(valeur):
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        return None
    return float(valeur)


def tete(appareil, registres):
    """Capacités d'une tête (appareil portant un `climate`) ; None si l'appareil n'en porte pas."""
    etats, par_appareil, appareils = _index(registres)
    climate = _entite_climate(appareil, par_appareil, etats)
    if climate is None:
        return None
    attrs = _attrs(etats, climate)
    assoc = decouverte.entites_associees(climate, registres)
    comp, desactive = _compagnons(par_appareil.get(appareil) or [], etats)
    res = {"appareil": appareil, "entite": climate, "nom": _nom_appareil(appareil, appareils, etats, climate),
           "nom_entite": attrs.get("friendly_name") or climate, "source": source_zigbee(appareil, registres),
           "hvac_action": "hvac_action" in attrs, "current_temperature": "current_temperature" in attrs,
           "min_temp": _nombre(attrs.get("min_temp")), "max_temp": _nombre(attrs.get("max_temp")),
           "pas": _nombre(attrs.get("target_temp_step")), "signal_desactive": desactive}
    for k in CHAMPS_TETE:
        res[k] = assoc.get(k)
    for k in ("type_choix", "options"):
        res[k] = assoc.get(k)
    for k in ("batterie", "rssi", "lqi", "defaut"):
        if res[k] is None:
            res[k] = comp.get(k)
    res["sonde_utilisable"] = bool(res["sonde_deportee"] and res["sonde_deportee_choix"]
                                   and (res["type_choix"] == "switch" or res["choix_externe"]))
    return res


def tete_sans_appareil(entite, registres):
    """Tête désignée par son entité seule (« Avancé ») quand elle n'a pas d'appareil connu : seules les valeurs lues sur son
    état sont renseignées, aucune capacité n'est supposée."""
    etats, _p, _a = _index(registres)
    attrs = _attrs(etats, entite)
    nom = attrs.get("friendly_name") or entite
    res = {"appareil": None, "entite": entite, "nom": nom, "nom_entite": nom, "source": None,
           "hvac_action": "hvac_action" in attrs, "current_temperature": "current_temperature" in attrs,
           "min_temp": _nombre(attrs.get("min_temp")), "max_temp": _nombre(attrs.get("max_temp")),
           "pas": _nombre(attrs.get("target_temp_step")), "signal_desactive": False, "type_choix": None,
           "options": None, "sonde_utilisable": False}
    for k in CHAMPS_TETE:
        res[k] = None
    return res


def _bloc_sonde(t):
    """Forme `decouverte.proposer` du bloc de sonde externe d'une tête (None sans sonde déportée)."""
    if not t.get("sonde_deportee"):
        return None
    return {"valeur": t["sonde_deportee"], "choix": t.get("sonde_deportee_choix"), "type_choix": t.get("type_choix"),
            "options": t.get("options"), "externe": t.get("choix_externe"), "interne": t.get("choix_interne")}


# ------------------------------------------------------------------ réglages proposés

def _arrondi(valeur, pas, bas):
    if not pas or pas <= 0:
        return valeur
    n = int(valeur / pas + (1e-9 if bas else 1 - 1e-9))
    return round(n * pas, 3)


def _borner(valeur, bornes):
    return max(bornes[0], min(bornes[1], valeur))


def proposer_reglages(emetteur, tetes):
    """Réglages proposés pour un ensemble de têtes (dictionnaires de `tete`) :
    - `confirmation` : « hvac_action » si TOUTES les têtes le publient, sinon « aucune » (+ avertissement par tête) ;
    - `role` : plancher -> vanne ; radiateurs -> consigne si la confirmation est possible et si chaque tête a une sonde
      déportée utilisable, sinon vanne ;
    - `consigne_ouverture` / `consigne_fermeture` : valeurs par défaut bornées par `max_temp` / `min_temp` des têtes et
      arrondies au pas (le plus grand pas des têtes) ;
    - `decalage` : vrai seulement si une tête a une entité de décalage."""
    tetes = list(tetes or [])
    sans_action = [t["nom"] for t in tetes if not t.get("hvac_action")]
    # Sans aucune tête détectée, rien n'est affirmé : valeur par défaut de la fiche.
    confirmation = "aucune" if sans_action else "hvac_action"
    tout_sonde = bool(tetes)
    for t in tetes:
        if not t.get("sonde_utilisable"):
            tout_sonde = False
    role = "consigne" if emetteur == "radiateurs" and confirmation == "hvac_action" and tout_sonde else "vanne"
    pas = None
    haut = OUVERTURE_DEFAUT
    bas = FERMETURE_DEFAUT
    for t in tetes:
        if t.get("pas") and (pas is None or t["pas"] > pas):
            pas = t["pas"]
        if t.get("max_temp") is not None and t["max_temp"] < haut:
            haut = t["max_temp"]
        if t.get("min_temp") is not None and t["min_temp"] > bas:
            bas = t["min_temp"]
    ouverture = _borner(_arrondi(haut, pas, True), OUVERTURE_BORNES)
    fermeture = _borner(_arrondi(bas, pas, False), FERMETURE_BORNES)
    decalage = False
    for t in tetes:
        if t.get("decalage_entite"):
            decalage = True
    return {"confirmation": confirmation, "role": role, "consigne_ouverture": ouverture,
            "consigne_fermeture": fermeture, "decalage": decalage, "sans_confirmation": sans_action}


def proposer_pour_pieces(emetteur, pieces_tetes):
    """Réglages communs + rôle par pièce. `pieces_tetes` : {clé de pièce: [têtes]}. Renvoie
    `{"commun": réglages sur toutes les têtes, "role_tetes": {clé: rôle}}` : le rôle commun est « consigne » seulement
    si toutes les pièces le sont ; `role_tetes` ne liste que les pièces dont le rôle diffère du rôle commun."""
    toutes = []
    for liste in pieces_tetes.values():
        toutes += list(liste)
    commun = proposer_reglages(emetteur, toutes)
    roles = {}
    for cle, liste in pieces_tetes.items():
        r = proposer_reglages(emetteur, liste)
        roles[cle] = r["role"] if commun["confirmation"] == "hvac_action" else "vanne"
    tous_consigne = bool(roles)
    for r in roles.values():
        if r != "consigne":
            tous_consigne = False
    commun["role"] = "consigne" if tous_consigne else "vanne"
    ecarts = {}
    for cle, r in roles.items():
        if r != commun["role"]:
            ecarts[cle] = r
    return {"commun": commun, "role_tetes": ecarts}


# ------------------------------------------------------------------ résolution d'une pièce

def resoudre_piece(registres, zone_ha=None, appareil_sonde=None, appareils_des_tetes=None, surcharges=None,
                   historique=None):
    """Entités d'une pièce choisie par zone de HA OU par appareils ; `surcharges` (« Avancé ») {sonde, tetes, humidite}
    l'emporte sur les appareils, qui l'emportent sur la zone. Renvoie un dictionnaire de la forme d'une pièce de
    `decouverte.proposer` (sonde, sonde_nom, sonde_batterie|rssi|lqi, humidite, tetes) plus `thermometre`, `details`
    (capacités des têtes) et `erreurs` {champ: clé d'erreur}."""
    surcharges = surcharges or {}
    erreurs = {}
    dev_sonde = appareil_sonde
    devs_tetes = list(appareils_des_tetes or [])
    if zone_ha:
        therm_zone, tetes_zone = appareils_de_zone(zone_ha, registres)
        dev_sonde = dev_sonde or therm_zone
        devs_tetes = devs_tetes or tetes_zone
    if surcharges.get("sonde"):
        dev_sonde = appareil_de(surcharges["sonde"], registres)
    if surcharges.get("tetes"):
        devs_tetes = []
        for e in surcharges["tetes"]:
            d = appareil_de(e, registres)
            devs_tetes.append(d if d else "?" + e)
    therm = thermometre(dev_sonde, registres, historique) if dev_sonde else None
    if surcharges.get("sonde"):
        if therm is None:
            therm = {"appareil": dev_sonde, "nom": surcharges["sonde"], "nom_entite": surcharges["sonde"], "humidite": None,
                     "batterie": None, "rssi": None, "lqi": None, "signal_desactive": False, "source": None,
                     "releve_min": None}
        etats_, _pa, _ap = _index(registres)
        therm = dict(therm, entite=surcharges["sonde"],
                     nom_entite=_attrs(etats_, surcharges["sonde"]).get("friendly_name") or surcharges["sonde"])
    etats, par_appareil, _ap = _index(registres)
    if dev_sonde and _entite_climate(dev_sonde, par_appareil, etats):
        erreurs["appareil_sonde"] = "sonde_est_une_tete"
        therm = None
    elif therm is None:
        erreurs["appareil_sonde"] = "sonde_introuvable"
    details = []
    for d in devs_tetes:
        t = tete_sans_appareil(d[1:], registres) if d.startswith("?") else tete(d, registres)
        if t is None:
            erreurs["appareils_tetes"] = "tetes_introuvables"
        else:
            details.append(t)
    if not devs_tetes:
        erreurs["appareils_tetes"] = "tetes_introuvables"
    if surcharges.get("tetes"):
        # Une surcharge par entité : la tête retenue est celle dont l'entité a été choisie.
        for i, e in enumerate(surcharges["tetes"]):
            for t in details:
                if t["appareil"] is not None and t["appareil"] == devs_tetes[i] and t["entite"] != e:
                    t["entite"] = e
    res = {"erreurs": erreurs, "thermometre": therm, "details": details, "sonde": None, "tetes": [], "humidite": None}
    if therm:
        res["sonde"] = therm["entite"]
        res["sonde_nom"] = therm["nom_entite"]
        res["humidite"] = surcharges.get("humidite") or therm.get("humidite")
        for k in ("batterie", "rssi", "lqi"):
            if therm.get(k):
                res["sonde_" + k] = therm[k]
    for t in details:
        fiche = {"entite": t["entite"], "nom": t["nom_entite"], "hvac_action": t["hvac_action"],
                 "sonde_deportee": _bloc_sonde(t)}
        for k in ("batterie", "rssi", "lqi", "defaut"):
            if t.get(k):
                fiche[k] = t[k]
        res["tetes"].append(fiche)
    return res


# ------------------------------------------------------------------ bilan lisible

def _ligne(niveau, texte, action=None):
    return {"niveau": niveau, "texte": texte, "action": action}


def bilan_piece(nom, thermo, details, reglages=None):
    """Lignes `{niveau: pret|a_verifier, texte, action}` d'une pièce (noms d'usage, une phrase chacune)."""
    lignes = []
    if thermo is None:
        return [_ligne(A_VERIFIER, "Pas de thermomètre trouvé pour « %s »" % nom, "choisissez l'appareil du thermomètre")]
    if thermo.get("releve_min") is not None and thermo["releve_min"] > REPERE_RELEVE_MIN:
        lignes.append(_ligne(A_VERIFIER, "Thermomètre de « %s » : une mesure toutes les %d min (conseillé : %d min au plus)"
                             % (nom, thermo["releve_min"], REPERE_RELEVE_MIN), "préférez un thermomètre dédié"))
    for t in details:
        if not t.get("hvac_action"):
            lignes.append(_ligne(A_VERIFIER, "%s : ne dit pas si elle chauffe, la sécurité est réduite" % t["nom"],
                                 "l'essai des têtes le confirmera"))
    sans_signal = []
    if thermo.get("signal_desactive"):
        sans_signal.append(thermo["nom"])
    for t in details:
        if t.get("signal_desactive"):
            sans_signal.append(t["nom"])
    if sans_signal:
        lignes.append(_ligne(A_VERIFIER, "Signal non suivi : %s" % ", ".join(sans_signal),
                             "activez les capteurs de signal de l'appareil (facultatif)"))
    if not lignes:
        lignes.append(_ligne(PRET, "Prêt"))
    return lignes


def resume_piece(nom, lignes, thermo=None, details=None, role=None):
    """Une entrée par pièce pour l'écran « Ce que l'intégration a trouvé » : niveau, intitulé, lignes à vérifier."""
    orange = [x for x in lignes if x["niveau"] == A_VERIFIER]
    morceaux = ["thermomètre"]
    if details:
        morceaux.append("%d tête%s" % (len(details), "s" if len(details) > 1 else ""))
    if thermo and thermo.get("humidite"):
        morceaux.append("humidité")
    return {"nom": nom, "niveau": A_VERIFIER if orange else PRET, "contenu": ", ".join(morceaux), "lignes": orange}


def texte_constat(resumes, maxi=2):
    """Texte (Markdown) de l'écran : une ligne par pièce, puis au plus `maxi` raisons pour une pièce à vérifier."""
    sortie = []
    for r in resumes:
        nom = r["nom"][:1].upper() + r["nom"][1:]
        if r["niveau"] == PRET:
            sortie.append("- **%s** : prêt (%s)" % (nom, r["contenu"]))
            continue
        sortie.append("- **%s** : à vérifier (%s)" % (nom, r["contenu"]))
        for x in r["lignes"][:maxi]:
            sortie.append("  - %s — %s" % (x["texte"], x["action"]))
        if len(r["lignes"]) > maxi:
            sortie.append("  - et %d autre(s) point(s) à vérifier" % (len(r["lignes"]) - maxi))
    return "\n".join(sortie) if sortie else "Aucune pièce."


# ------------------------------------------------------------------ re-détection

def _existe(eid, registres):
    for e in registres.get("entites") or []:
        if e.get("entity_id") == eid:
            return True
    for e in registres.get("etats") or []:
        if e.get("entity_id") == eid:
            return True
    return False


def _compare(ancienne, detectee, registres):
    """('apparu'|'disparu'|'remplace'|None) pour une entité configurée et l'entité détectée.
    Une entité choisie à la main qui existe toujours n'est jamais remise en cause."""
    if ancienne == detectee:
        return None
    if ancienne is None and detectee:
        return "apparu"
    if ancienne and not _existe(ancienne, registres):
        return "remplace" if detectee else "disparu"
    return None


LIBELLES_CHAMP = {"sonde_deportee": "sonde externe", "sonde_deportee_choix": "choix de la sonde",
                  "choix_externe": "option de sonde externe", "choix_interne": "option de sonde interne",
                  "decalage_entite": "décalage de température", "batterie": "batterie", "rssi": "signal",
                  "lqi": "qualité du signal", "defaut": "témoin de défaut", "sonde_batterie": "batterie du thermomètre",
                  "sonde_rssi": "signal du thermomètre", "sonde_lqi": "qualité du signal du thermomètre"}
VERBES = {"apparu": "est maintenant détecté(e)", "disparu": "n'existe plus", "remplace": "a changé"}


def ecarts(piece, registres):
    """Changements entre la pièce configurée (`piece` : données de la sous-entrée) et ce que détectent les registres :
    liste de `{"cle", "tete" (entité de la tête ou None), "champ", "ancienne", "nouvelle", "genre", "texte"}`.
    Seules les entités détectables sont comparées ; rien n'est appliqué ici (`appliquer_ecarts`)."""
    res = []
    nom_piece = piece.get("nom") or piece.get("cle")
    cle = piece.get("cle")
    sonde = piece.get("sonde")
    dev = appareil_de(sonde, registres) if sonde else None
    therm = thermometre(dev, registres) if dev else None
    if therm is not None and therm.get("entite") == sonde:
        for champ, cap in (("sonde_batterie", "batterie"), ("sonde_rssi", "rssi"), ("sonde_lqi", "lqi")):
            genre = _compare(piece.get(champ), therm.get(cap), registres)
            if genre:
                res.append({"cle": cle, "tete": None, "champ": champ, "ancienne": piece.get(champ),
                            "nouvelle": therm.get(cap), "genre": genre,
                            "texte": "%s du thermomètre de « %s » %s" % (LIBELLES_CHAMP[champ].capitalize(), nom_piece,
                                                                         VERBES[genre])})
    for t in piece.get("tetes") or []:
        d = appareil_de(t.get("entite"), registres)
        cap = tete(d, registres) if d else None
        if cap is None or cap["entite"] != t.get("entite"):
            continue
        nom_t = t.get("nom") or cap["nom"]
        for champ in CHAMPS_TETE:
            if champ in ("sonde_deportee", "sonde_deportee_choix", "choix_externe", "choix_interne") \
                    and not t.get("sonde_deportee") and not cap.get("sonde_deportee"):
                continue
            genre = _compare(t.get(champ), cap.get(champ), registres)
            if genre:
                res.append({"cle": cle, "tete": t.get("entite"), "champ": champ, "ancienne": t.get(champ),
                            "nouvelle": cap.get(champ), "genre": genre,
                            "texte": "%s de la tête « %s » %s" % (LIBELLES_CHAMP[champ].capitalize(), nom_t,
                                                                   VERBES[genre])})
    return res


def appliquer_ecarts(piece, liste):
    """Copie de la pièce avec les changements appliqués ; un changement dont l'ancienne valeur n'est plus celle de la
    configuration (modifiée entre-temps) est ignoré."""
    p = copy.deepcopy(piece)
    for e in liste:
        cible = p if e.get("tete") is None else None
        if cible is None:
            for t in p.get("tetes") or []:
                if t.get("entite") == e["tete"]:
                    cible = t
        if cible is None or cible.get(e["champ"]) != e["ancienne"]:
            continue
        if e["nouvelle"] is None:
            cible.pop(e["champ"], None)
        else:
            cible[e["champ"]] = e["nouvelle"]
    return p
