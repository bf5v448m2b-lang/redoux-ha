"""Découverte des pièces à partir des registres de HA : propositions pour l'assistant (port de `outils/decouvrir.py`).

Module PUR : aucune importation de Home Assistant, aucune entrée-sortie. Il reçoit les registres et les états sous
forme de listes de dictionnaires (formes des registres de HA et de `/api/states`) :
- `areas` : [{"area_id", "name"}] ; `appareils` : [{"id", "area_id", "identifiers", "name"}] ;
- `entites` : [{"entity_id", "device_id", "area_id", "platform"}] ;
- `etats` : [{"entity_id", "attributes": {...}}] ; `services` : [{"domain", "services": {nom: ...}}].
Mêmes règles que l'outil d'origine : une pièce par zone HA qui contient au moins une tête (`climate`) et un
thermomètre ; la température d'une entité qui partage l'appareil d'une tête n'est JAMAIS proposée comme sonde.
Tout ce qui vient d'une heuristique de nom (sonde déportée, décalage local) est une proposition à confirmer à l'essai.
"""
import re
import unicodedata

def slug(texte):
    """Clé de pièce valide (^[a-z][a-z0-9_]{0,30}$) à partir d'un nom."""
    t = unicodedata.normalize("NFKD", texte or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[^a-z0-9]+", "_", t).strip("_")
    if not t or not t[0].isalpha():
        t = "piece_" + t if t else "piece"
    return t[:31].rstrip("_")


def _par_entite(registre):
    res = {}
    for e in registre or []:
        res[e.get("entity_id")] = e
    return res


def _par_appareil(registre):
    res = {}
    for a in registre or []:
        res[a.get("id")] = a
    return res


# Nos intégrations ne sont pas des appareils de la maison : « Maximum prévu » d'À la fraîche est rangé dans la pièce comme un
# thermomètre, mais c'est une prévision ; leurs interrupteurs sont des réglages, jamais le relais de la chaudière.
NOS_INTEGRATIONS = ("a_la_fraiche", "chauffage_predictif")


MOTS_CHAUDIERE = ("chaudiere", "boiler", "bruleur", "burner", "flame", "flamme")


# « Décalage de température locale » : Home Assistant nomme l'entité dans sa langue.
MOTS_DECALAGE = ("calibration", "offset", "decalage", "kalibr", "versatz", "calibraci", "desfase", "calibrazion", "scostamento", "przesuniec")


def est_mesuree(attrs):
    """Vrai si Home Assistant présente la valeur comme une mesure (et non une prévision ou un calcul)."""
    return (attrs or {}).get("state_class") == "measurement"


def _integration(entite_reg, appareil_reg):
    """Intégration d'une entité : « zha », « mqtt »… (plateforme de l'entité, sinon identifiants de l'appareil)."""
    if entite_reg and entite_reg.get("platform"):
        return entite_reg["platform"]
    if appareil_reg:
        for ident in appareil_reg.get("identifiers") or []:
            if isinstance(ident, (list, tuple)) and ident:
                return str(ident[0])
    return None


def _role_compagnon(eid, attrs):
    """Rôle facultatif d'une entité rattachée à l'appareil d'une tête ou d'un thermomètre, ou None.

    batterie : capteur de classe « battery » ; rssi : classe « signal_strength » ; lqi : capteur dont l'identifiant
    se termine par « _lqi » ou « linkquality » ; defaut : capteur binaire de classe « problem ».
    """
    domaine = eid.split(".")[0]
    classe = attrs.get("device_class")
    if domaine == "sensor":
        if classe == "battery":
            return "batterie"
        if classe == "signal_strength":
            return "rssi"
        if eid.endswith("_lqi") or eid.endswith("linkquality"):
            return "lqi"
    elif domaine == "binary_sensor" and classe == "problem":
        return "defaut"
    return None


def _normaliser(texte):
    """Minuscules sans accent, séparateurs ramenés à une espace : « Décalage_Température » -> « decalage temperature »."""
    texte = "".join(c for c in unicodedata.normalize("NFKD", texte or "") if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", texte.lower()).strip()


def _cle_nom_piece(texte):
    """Nom de pièce comparable : sans accent, sans casse, sans séparateur (« Salle_de bain » = « salle de bain »)."""
    texte = unicodedata.normalize("NFKD", str(texte or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "", texte.lower())


def piece_ha_correspondante(piece, areas):
    """Pièce de Home Assistant à proposer pour l'appareil d'une pièce du chauffage : celle dont l'identifiant est noté
    dans la pièce (`zone_ha` ou `zone_ha_id`), sinon celle qui porte le même nom (« chambre 1 » -> « Chambre 1 »), sans
    tenir compte des accents, de la casse ni des espaces. `areas` : [{"area_id", "name"}]. None si aucune ou plusieurs."""
    piece = piece if isinstance(piece, dict) else {}
    ids = {a.get("area_id") for a in areas}
    for cle in ("zone_ha", "zone_ha_id"):
        if piece.get(cle) in ids and piece.get(cle):
            return piece[cle]
    for nom in (piece.get("nom"), piece.get("titre")):
        cle_nom = _cle_nom_piece(nom)
        if not cle_nom:
            continue
        trouvees = [a.get("area_id") for a in areas if _cle_nom_piece(a.get("name")) == cle_nom]
        if len(trouvees) == 1:
            return trouvees[0]
    return None


def _sonde_externe(eid, attrs):
    """Vrai si l'identifiant ou le nom parle d'une température externe (heuristique de nom, permise ici seulement)."""
    texte = _normaliser(eid.split(".", 1)[1]) + " " + _normaliser(attrs.get("friendly_name"))
    return "external" in texte and "temperature" in texte


def choix_sonde_select(options):
    """(option « externe », option « interne ») d'une liste de choix de sonde, d'après les options lues.
    Externe : parmi celles qui contiennent « extern », la plus courte (« external » plutôt que « external_2 »).
    Interne : la plus courte qui contient « intern » ou « local ». None si absente. Heuristique à confirmer à l'essai."""
    externes, internes = [], []
    for o in options or []:
        bas = str(o).lower()
        if "extern" in bas:
            externes.append(str(o))
        elif "intern" in bas or "local" in bas:
            internes.append(str(o))
    externes.sort(key=lambda x: (len(x), x))
    internes.sort(key=lambda x: (len(x), x))
    return (externes[0] if externes else None), (internes[0] if internes else None)


def _nom(etat):
    return (etat.get("attributes") or {}).get("friendly_name") or etat.get("entity_id")


def any_mot(texte, mots):
    """Vrai si l'un des mots figure dans le texte."""
    for m in mots:
        if m in texte:
            return True
    return False


def analyser(etats, reg_entites=None, reg_appareils=None, reg_pieces=None, services=None):
    """Classe les entités candidates. Renvoie un dictionnaire (voir clés ci-dessous), sans aucune écriture."""
    par_entite = _par_entite(reg_entites)
    par_appareil = _par_appareil(reg_appareils)
    pieces_ha = {}
    for p in reg_pieces or []:
        pieces_ha[p.get("area_id")] = p.get("name")

    def infos(eid):
        er = par_entite.get(eid) or {}
        app = par_appareil.get(er.get("device_id")) or {}
        area = er.get("area_id") or app.get("area_id")
        return {"appareil": er.get("device_id"), "piece_ha": pieces_ha.get(area) if area else None, "area_id": area,
                "integration": _integration(er, app)}

    res = {"tetes": [], "thermometres": [], "humidites": [], "relais": [], "meteo": [], "meteo_nuages": [],
           "calendriers": [], "volets": [], "notifications": [], "zone_home": False, "ecartes_tetes": [], "marches": []}
    appareils_tetes = {}
    for e in etats:
        if e["entity_id"].startswith("climate."):
            appareils_tetes[infos(e["entity_id"])["appareil"]] = True
    appareils_tetes.pop(None, None)
    # Sonde déportée possible d'une tête : entités « température externe » du même appareil (ZHA : number + switch ;
    # Zigbee2MQTT : number + select dont une option contient « extern »). Toujours « à confirmer à l'essai ».
    sondes_appareil = {}
    for e in sorted(etats, key=lambda x: x["entity_id"]):
        eid = e["entity_id"]
        domaine = eid.split(".")[0]
        attrs = e.get("attributes") or {}
        appareil = infos(eid)["appareil"]
        if appareil not in appareils_tetes:
            continue
        bloc = sondes_appareil.setdefault(appareil, {})
        if domaine == "number" and _sonde_externe(eid, attrs) and "valeur" not in bloc:
            bloc["valeur"] = eid
        elif domaine == "switch" and _sonde_externe(eid, attrs) and "choix" not in bloc:
            bloc["choix"] = eid
            bloc["type_choix"] = "switch"
        elif domaine == "select" and "choix" not in bloc:
            options = attrs.get("options") or []
            externe, interne = choix_sonde_select(options)
            if externe is not None:
                bloc["choix"] = eid
                bloc["type_choix"] = "select"
                bloc["options"] = [str(o) for o in options]
                bloc["externe"] = externe
                bloc["interne"] = interne
    # Capteurs facultatifs (batterie, signal, défaut) de chaque appareil : le premier trouvé (ordre alphabétique) par rôle.
    compagnons = {}
    for e in sorted(etats, key=lambda x: x["entity_id"]):
        role = _role_compagnon(e["entity_id"], e.get("attributes") or {})
        appareil = infos(e["entity_id"])["appareil"]
        if role and appareil:
            if appareil not in compagnons:
                compagnons[appareil] = {}
            if role not in compagnons[appareil]:
                compagnons[appareil][role] = e["entity_id"]

    for e in sorted(etats, key=lambda x: x["entity_id"]):
        eid = e["entity_id"]
        domaine = eid.split(".")[0]
        attrs = e.get("attributes") or {}
        i = infos(eid)
        fiche = {"entite": eid, "nom": _nom(e), "piece_ha": i["piece_ha"], "zone_ha_id": i["area_id"],
                 "integration": i["integration"],
                 "appareil": i["appareil"], "compagnons": compagnons.get(i["appareil"]) or {}}
        if domaine == "climate":
            fiche["hvac_action"] = "hvac_action" in attrs
            bloc = sondes_appareil.get(i["appareil"]) or {}
            fiche["sonde_deportee"] = bloc if bloc.get("valeur") else None
            res["tetes"].append(fiche)
        elif domaine == "sensor":
            classe = attrs.get("device_class")
            if classe == "temperature":
                if i["appareil"] in appareils_tetes or i["integration"] in NOS_INTEGRATIONS:
                    res["ecartes_tetes"].append(eid)          # température d'une tête ou prévue : jamais une sonde
                else:
                    res["thermometres"].append(fiche)
            elif classe == "humidity":
                if i["appareil"] not in appareils_tetes:
                    res["humidites"].append(fiche)
        elif domaine == "switch":
            # Un interrupteur d'une tête (sonde externe, verrou enfant…) n'est pas le relais de la chaudière.
            # Ni le réglage d'un appareil (« Mode turbo », voyant…), que Home Assistant range dans sa configuration.
            if i["appareil"] not in appareils_tetes and i["integration"] not in NOS_INTEGRATIONS \
                    and not (par_entite.get(eid) or {}).get("categorie"):
                res["relais"].append(fiche)
        elif domaine == "binary_sensor":
            # Marche de la chaudière (facultative) : classe « heat » / « running » ou nom évocateur ; jamais un capteur de tête.
            if i["appareil"] not in appareils_tetes and attrs.get("device_class") != "problem":
                texte = _normaliser(eid.split(".", 1)[1]) + " " + _normaliser(attrs.get("friendly_name"))
                if attrs.get("device_class") in ("heat", "running") or any_mot(texte, MOTS_CHAUDIERE):
                    res["marches"].append(fiche)
        elif domaine == "weather":
            res["meteo"].append(fiche)
            # Une météo qui donne la couverture nuageuse peut servir aussi de source de nébulosité .
            if attrs.get("cloud_coverage") is not None:
                res["meteo_nuages"].append(fiche)
        elif domaine == "calendar":
            res["calendriers"].append(fiche)
        elif domaine == "cover":
            res["volets"].append(fiche)
        elif eid == "zone.home":
            res["zone_home"] = True
    for bloc in services or []:
        if bloc.get("domain") == "notify":
            for nom in sorted((bloc.get("services") or {}).keys()):
                if nom.startswith("mobile_app_"):
                    res["notifications"].append("notify." + nom)
    return res


# Forme d'une adresse IEEE ZHA (8 octets en hexadécimal séparés par « : »).
MOTIF_IEEE = re.compile(r"^([0-9a-fA-F]{2}:){7}[0-9a-fA-F]{2}$")


def _cle_unique(nom_ha, deja):
    """Clé de pièce unique (slug du nom de la zone HA, suffixe numérique en cas de doublon)."""
    cle = slug(nom_ha)
    n = 2
    while cle in deja:
        suffixe = "_" + str(n)
        cle = cle[:31 - len(suffixe)].rstrip("_") + suffixe
        n += 1
    return cle


def _libelle(nom, nb_tetes, humidite):
    """« Séjour : thermomètre + 2 têtes + humidité » (texte de la liste à cocher)."""
    morceaux = ["thermomètre", "%d tête%s" % (nb_tetes, "s" if nb_tetes > 1 else "")]
    if humidite:
        morceaux.append("humidité")
    return "%s : %s" % (nom, " + ".join(morceaux))


# Plateforme (intégration) dont les prévisions sont à l'heure en France : proposée d'office pour les prévisions.
PLATEFORME_METEO_RECOMMANDEE = "meteo_france"


def _tete_proposee(t):
    """Tête d'une pièce proposée (entité, nom, appareil, capteurs facultatifs) depuis la fiche d'une entité `climate`."""
    tete = {"entite": t["entite"], "nom": t["nom"], "hvac_action": bool(t.get("hvac_action")),
            "appareil": t["appareil"],
            "sonde_deportee": t.get("sonde_deportee")}
    for role in ["batterie", "rssi", "lqi", "defaut"]:
        if t["compagnons"].get(role):
            tete[role] = t["compagnons"][role]
    return tete


def proposer(areas, appareils, entites, etats, services=None, electrique=False):
    """Propositions de pièces et candidats, sans aucune écriture.

    Renvoie un dictionnaire :
    - `pieces` : liste de {"cle", "nom", "zone_ha", "libelle", "sonde", "sonde_nom", "humidite", "sonde_batterie",
      "sonde_rssi", "sonde_lqi", "tetes": [{"entite", "nom", "batterie", "rssi", "lqi", "defaut", "hvac_action",
      "sonde_deportee": bloc ou None}]} ; clés présentes seulement si une valeur a été trouvée, sauf `humidite`
      (None si absente) ;
    - `incompletes` : [{"zone_ha", "manque", "libelle"}] (« Bureau : pas de thermomètre ») ;
    - `relais`, `marches`, `meteo`, `calendriers`, `volets` : listes d'identifiants d'entités ; `notifications` :
      services `notify.mobile_app_*` ; `zone_home` : booléen ; `ecartes_tetes` : températures de têtes écartées ;
      `meteo_france` : entités météo de la plateforme recommandée en France.
    Une zone `incompletes` « pas de thermomètre » porte aussi `zone_ha_id` et ses `tetes` (même forme que celles d'une
    pièce) : l'assistant propose de les rattacher à une pièce trouvée.

    `electrique` : radiateurs électriques par relais. Aucune tête n'est attendue : chaque zone de Home Assistant qui a un
    thermomètre devient une pièce proposée, sans tête (les relais sont choisis à l'écran de la pièce, jamais devinés)."""
    analyse = analyser(etats or [], entites or [], appareils or [], areas or [], services or [])
    therm = analyse["thermometres"]
    tetes = analyse["tetes"]
    hum = analyse["humidites"]
    mesures = [e["entity_id"] for e in etats or [] if est_mesuree(e.get("attributes"))]
    noms_zones = []
    for x in therm + ([] if electrique else tetes):
        if x["piece_ha"] and x["piece_ha"] not in noms_zones:
            noms_zones.append(x["piece_ha"])
    pieces = []
    incompletes = []
    cles = []
    for nom_ha in noms_zones:
        sondes = sorted([t for t in therm if t["piece_ha"] == nom_ha], key=lambda t: t["entite"] not in mesures)
        ses_tetes = [] if electrique else [t for t in tetes if t["piece_ha"] == nom_ha]
        if not sondes:
            incompletes.append({"zone_ha": nom_ha, "manque": "thermometre", "zone_ha_id": ses_tetes[0]["zone_ha_id"] if ses_tetes else None,
                                "libelle": "%s : pas de thermomètre" % nom_ha,
                                "tetes": [_tete_proposee(t) for t in ses_tetes]})
            continue
        if not ses_tetes and not electrique:
            incompletes.append({"zone_ha": nom_ha, "manque": "tete", "libelle": "%s : pas de tête" % nom_ha})
            continue
        cle = _cle_unique(nom_ha, cles)
        cles.append(cle)
        sonde = sondes[0]
        piece = {"cle": cle, "nom": nom_ha.lower(), "zone_ha": nom_ha, "sonde": sonde["entite"],
                 "sonde_nom": sonde["nom"], "humidite": None, "zone_ha_id": sonde["zone_ha_id"] or (ses_tetes[0]["zone_ha_id"] if ses_tetes else None),
                 "appareil_sonde": sonde["appareil"]}
        for role in ["batterie", "rssi", "lqi"]:
            if sonde["compagnons"].get(role):
                piece["sonde_" + role] = sonde["compagnons"][role]
        for h in hum:
            if sonde["appareil"] and h["appareil"] == sonde["appareil"]:
                piece["humidite"] = h["entite"]
                break
        piece["tetes"] = []
        for t in ses_tetes:
            piece["tetes"].append(_tete_proposee(t))
        if electrique:
            piece["libelle"] = "%s : thermomètre%s" % (nom_ha, " + humidité" if piece["humidite"] is not None else "")
        else:
            piece["libelle"] = _libelle(nom_ha, len(ses_tetes), piece["humidite"] is not None)
        pieces.append(piece)
    # Une tête ou un thermomètre sans zone HA n'est proposé nulle part : il reste dans les listes de candidats.
    def ids(liste):
        return [x["entite"] for x in liste]
    return {"pieces": pieces, "incompletes": incompletes, "relais": ids(analyse["relais"]),
            "relais_chaudiere": [x["entite"] for x in analyse["relais"]
                                 if any_mot(_normaliser(x["entite"]) + " " + _normaliser(x["nom"]), MOTS_CHAUDIERE)],
            "marches": ids(analyse["marches"]), "meteo": ids(analyse["meteo"]),
            "meteo_nuages": ids(analyse["meteo_nuages"]),
            "meteo_france": [x["entite"] for x in analyse["meteo"] if x.get("integration") == PLATEFORME_METEO_RECOMMANDEE],
            "calendriers": ids(analyse["calendriers"]), "volets": ids(analyse["volets"]),
            "notifications": list(analyse["notifications"]), "zone_home": analyse["zone_home"],
            "ecartes_tetes": list(analyse["ecartes_tetes"])}


def _appareil_de(entite_id, entites):
    for e in entites or []:
        if e.get("entity_id") == entite_id:
            return e.get("device_id")
    return None


def _decalage_local(eid, attrs):
    """Vrai si le nom évoque un décalage de température locale (calibration, offset) : heuristique à confirmer."""
    texte = _normaliser(eid.split(".", 1)[1]) + " " + _normaliser(attrs.get("friendly_name"))
    return "temperat" in texte and any_mot(texte, MOTS_DECALAGE)


def entites_associees(climate, registres):
    """Entités rattachées à l'appareil d'une tête (`climate`), à proposer dans l'écran de la pièce.

    `registres` : {"entites", "appareils", "etats"} (formes ci-dessus ; "areas" non utilisé). Renvoie un dictionnaire
    dont les clés sont présentes seulement si l'entité existe : `sonde_deportee` (number d'entrée de température
    externe), `sonde_deportee_choix` (switch ou select) avec `type_choix`, `options`, `choix_externe`, `choix_interne`
    (select seulement), `decalage_entite` (number de décalage local), `batterie`, `rssi`, `lqi`, `defaut`.
    Heuristiques de nom : propositions « à confirmer à l'essai », jamais déduites du modèle de la tête."""
    entites = registres.get("entites") or []
    appareil = _appareil_de(climate, entites)
    res = {}
    if not appareil:
        return res
    par_entite = {}
    for e in entites:
        par_entite[e.get("entity_id")] = e
    for etat in sorted(registres.get("etats") or [], key=lambda x: x["entity_id"]):
        eid = etat["entity_id"]
        if eid == climate or (par_entite.get(eid) or {}).get("device_id") != appareil:
            continue
        domaine = eid.split(".")[0]
        attrs = etat.get("attributes") or {}
        if domaine == "number":
            if _sonde_externe(eid, attrs) and "sonde_deportee" not in res:
                res["sonde_deportee"] = eid
            elif _decalage_local(eid, attrs) and "decalage_entite" not in res:
                res["decalage_entite"] = eid
        elif domaine == "switch" and _sonde_externe(eid, attrs) and "sonde_deportee_choix" not in res:
            res["sonde_deportee_choix"] = eid
            res["type_choix"] = "switch"
        elif domaine == "select" and "sonde_deportee_choix" not in res:
            options = attrs.get("options") or []
            externe, interne = choix_sonde_select(options)
            if externe is not None:
                res["sonde_deportee_choix"] = eid
                res["type_choix"] = "select"
                res["options"] = [str(o) for o in options]
                res["choix_externe"] = externe
                if interne is not None:
                    res["choix_interne"] = interne
        role = _role_compagnon(eid, attrs)
        if role and role not in res:
            res[role] = eid
    return res


def ieee_zha(switch, registres):
    """Adresse IEEE ZHA de l'appareil d'un interrupteur (relais), lue dans le registre des appareils ; None sinon.

    Jamais saisie par l'utilisateur. None aussi si l'entité n'est pas ZHA ou si l'identifiant n'a pas la forme d'une
    adresse IEEE (rien n'est supposé)."""
    entites = registres.get("entites") or []
    appareils = registres.get("appareils") or []
    entite = None
    for e in entites:
        if e.get("entity_id") == switch:
            entite = e
            break
    if not entite or not entite.get("device_id"):
        return None
    for a in appareils:
        if a.get("id") != entite["device_id"]:
            continue
        for ident in a.get("identifiers") or []:
            if isinstance(ident, (list, tuple)) and len(ident) >= 2 and ident[0] == "zha" \
                    and isinstance(ident[1], str) and MOTIF_IEEE.match(ident[1]):
                return ident[1]
    return None
