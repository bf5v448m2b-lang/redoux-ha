"""Protection solaire en période « Automatique » : traduit la maison de Redoux pour le cœur `protection_coeur` (budget de soleil
de chaque pièce sur deux jours) et rend une réponse simple par volet. Décisions PURES : ni Home Assistant, ni entrée-sortie.

`protection_coeur.py` est la copie exacte du cœur de l'intégration « Protection thermique » : ne pas le modifier ici.

L'aération n'est jamais tenue pour acquise : la prévision se fait fenêtres fermées. Si quelqu'un a aéré, la mesure le montre au
passage suivant.

Modèle d'une pièce :
- k et apports internes : ceux que le moteur a appris ; à défaut, les valeurs de départ du cœur. Le moteur apprend k toute
  l'année : l'été, une fenêtre ouverte la nuit passe pour une pièce qui perd vite sa chaleur, et la prévision compterait sur
  cette fraîcheur. On garde donc le k vu par temps froid (`pertes_retenues`), fenêtres fermées ;
- g : le moteur apprend des °C/h par kW reçu SUR la vitre, avec une formule du soleil plus simple que celle du cœur, qui compte
  les kWh qui la TRAVERSENT. On garde la chaleur que le moteur prévoirait : g = g_solaire x soleil du moteur / soleil du cœur,
  sur les heures de jour à venir (`rapport_soleils`) ;
- g inconnu : valeur de départ du cœur pour une surface au sol déduite des vitres (`surface_deduite`).
Limite d'une pièce : la température d'activation effective (au moins Confort + 2 °C), avec trois exceptions :
- la pièce aurait besoin de chauffage d'ici deux jours sans soleil : le soleil est utile, il entre jusqu'à LIMITE_BESOIN_CHALEUR_C ;
- une climatisation active (`cfg["limite_clim"]`) : la limite reste 1 °C dessous, même quand le soleil est utile, sinon elle
  refroidirait une pièce que le soleil chauffe ;
- forte chaleur annoncée (`volets_pur.critere_previsions`) : protection au maximum, priorité « fraîcheur » du cœur.

Un volet qui couvre des vitres de plusieurs orientations se ferme dès que le plan le demande pour l'une d'elles."""
from datetime import timedelta, timezone

from . import protection_coeur as coeur
from . import volets_pur as vp

# Une pièce a en général de 6 à 10 m² de sol par m² de vitre. On retient le haut de la fourchette, et jamais moins de 10 m² :
# une pièce plus grande chauffe moins au soleil, donc un gain inconnu ne fait pas fermer sur une simple supposition.
SOL_PAR_VITRAGE = 10.0
SOL_MINIMUM_M2 = 10.0
INERTIE_SUPPOSEE = "moyenne"
AGE_MAX_TEMPERATURE_H = 24.0        # au-delà, la dernière température connue d'une pièce ne sert plus
REPLI_MIN_C, REPLI_MAX_C = 20.0, 26.0
LIMITE_BESOIN_CHALEUR_C = 25.0      # confort : au-delà, le soleil gêne même si la pièce doit être chauffée la nuit
FENETRES_FERMEES_C = 10.0           # moyenne prévue sur 24 h : en dessous, personne ne laisse une fenêtre ouverte
RAPPORT_SOLEILS = (1.0, 3.0)        # bornes du rapport soleil du cœur / soleil du moteur (mesuré : 1,3 à 2,8)
JOURS_FORTE_CHALEUR = 2
HORIZON_BIENTOT_H = 2.0             # un volet encore fermé n'est pas ouvert si le plan le referme dans ce délai


def completer_nebulosite(liste):
    """Liste horaire de la météo où la nébulosité absente est déduite du temps annoncé (Météo-France ne la donne pas)."""
    if not isinstance(liste, list):
        return []
    return [dict(p, cloud_coverage=coeur.nuages_point(p)) for p in liste if isinstance(p, dict)]


def points_meteo(liste, maintenant, secours=None):
    """[(heures depuis maintenant, °C, nuages % ou None)] triés, heure en cours comprise ; sans prévisions horaires, les six
    échéances de la collecte (`secours`)."""
    points = []
    for item in completer_nebulosite(liste):
        moment = vp.parse_time(item.get("datetime"), maintenant.tzinfo)
        valeur = coeur.nombre(item.get("temperature"))
        if moment is None or valeur is None:
            continue
        heures = (moment - maintenant).total_seconds() / 3600.0
        if -1.0 < heures <= vp.HORIZON_PREVISIONS_H:
            points.append((heures, valeur, item["cloud_coverage"]))
    if not points:
        secours = vp.as_dict(secours)
        for h in vp.SECOURS_ECHEANCES_H:
            prefixe = "meteo_prevision_%dh_" % h
            valeur = coeur.nombre(secours.get(prefixe + "temperature"))
            if valeur is not None:
                points.append((float(h), valeur, coeur.nuages_point({"cloud_coverage": secours.get(prefixe + "nuages"),
                                                                     "condition": secours.get(prefixe + "condition")})))
    points.sort(key=lambda p: p[0])
    return points


def surface_deduite(vitrage_m2):
    """Surface au sol supposée (m²) d'une pièce dont on ne connaît que les vitres."""
    return max(SOL_MINIMUM_M2, SOL_PAR_VITRAGE * vitrage_m2)


def soleil_du_jour(maintenant, latitude, longitude, meteo):
    """[(hauteur, azimut, nuages %)] heure par heure sur 24 h, soleil levé seulement."""
    pas = int(1 / coeur.PAS_H)
    depart = maintenant.astimezone(timezone.utc)      # le changement d'heure ne décale rien
    heures = [(coeur.position_soleil(depart + timedelta(hours=(e + 0.5) * coeur.PAS_H), latitude, longitude), meteo[e][1])
              for e in range(0, int(24 / coeur.PAS_H), pas)]
    return [(h, a, n) for (h, a), n in heures if h > 0]


def rapport_soleils(vitrages, soleils):
    """Soleil reçu SUR les vitres selon le cœur, divisé par celui du moteur, sur la journée. `vitrages` : [(m², orientation)]."""
    moteur = sum([vp.exposition_a([[s, o]], h, a, n) for s, o in vitrages for h, a, n in soleils])
    neuf = sum([s * coeur.soleil_sur_vitre({"orientation": o}, h, a, n)[0] for s, o in vitrages for h, a, n in soleils])
    if moteur <= 0 or neuf <= 0:
        return 1.0
    return max(RAPPORT_SOLEILS[0], min(RAPPORT_SOLEILS[1], neuf / moteur))


def pertes_retenues(k_moteur, k_froid, meteo):
    """(k à utiliser ou None, k à garder en mémoire). Par temps froid les fenêtres sont fermées : le k du moteur est juste, on le
    garde. Le reste de l'année, il ne sert que s'il est plus faible que celui-là ; sans hiver connu, il est plafonné à la valeur de
    départ."""
    k = coeur.nombre(k_moteur)
    froid = coeur.nombre(k_froid)
    if k is None or k <= 0:
        return froid, froid
    jour = [m[0] for m in meteo[:int(24 / coeur.PAS_H)]]
    if sum(jour) / len(jour) < FENETRES_FERMEES_C:
        return k, k
    return min(k, coeur.K_DEPART[INERTIE_SUPPOSEE] if froid is None else froid), froid


def modele_piece(infos, vitrages, soleils):
    """Modèle du cœur pour une pièce, à partir de ce que le moteur a appris (bornes du cœur appliquées)."""
    vitrage_m2 = sum([s for s, _o in vitrages])
    modele = coeur.modele_depart(surface_deduite(vitrage_m2), INERTIE_SUPPOSEE)
    k, g, b = [coeur.nombre(infos.get(c)) for c in ("k", "g_solaire", "apports_internes")]
    if k is not None and k > 0:
        modele["k"] = k
    if g is not None and g > 0:
        modele["g"] = g / coeur.FACTEUR_SOLAIRE_DEFAUT / rapport_soleils(vitrages, soleils)
    if b is not None:
        modele["b"] = b
    return {c: max(coeur.BORNES[c][0], min(coeur.BORNES[c][1], v)) for c, v in modele.items()}


def temperature_piece(piece, ent, memoire, meteo, maintenant):
    """(température, d'où elle vient si ce n'est pas une mesure du moment). Repli : dernière valeur de moins de 24 h, sinon
    moyenne des autres pièces, sinon moyenne prévue dehors sur 24 h, entre 20 et 26 °C."""
    pieces = vp.as_dict(ent.get("pieces"))
    mesure = coeur.nombre(vp.as_dict(pieces.get(piece)).get("temperature"))
    if mesure is not None:
        return mesure, None
    ancienne = vp.as_dict(vp.as_dict(memoire.get("temperatures")).get(piece))
    age = vp.minutes_depuis(ancienne.get("h"), maintenant)
    if coeur.nombre(ancienne.get("t")) is not None and age is not None and 0 <= age < AGE_MAX_TEMPERATURE_H * 60:
        return ancienne["t"], "dernière mesure connue"
    autres = [coeur.nombre(vp.as_dict(i).get("temperature")) for p, i in pieces.items() if p != piece]
    autres = [t for t in autres if t is not None]
    if autres:
        return sum(autres) / len(autres), "moyenne des autres pièces"
    jour = [m[0] for m in meteo[:int(24 / coeur.PAS_H)]]
    return max(REPLI_MIN_C, min(REPLI_MAX_C, sum(jour) / len(jour))), "estimation d'après la météo"


def vitrages_piece(piece, cfg):
    """[(m², orientation)] de toutes les vitres de la pièce, avec ou sans volet."""
    avec = [(vitrage[0], vitrage[1]) for v in cfg["volets"].values() if v["piece"] == piece for vitrage in v["vitrages"]]
    return avec + [(s, o) for s, o in vp.as_dict(cfg.get("vitrages_sans_volet")).get(piece) or []]


def limite_piece(limite, confort, temperature, modele, meteo, forte_chaleur, limite_clim=None):
    """(limite de la pièce en °C, précision à dire). Sans soleil ni chauffage, passerait-elle sous la consigne Confort d'ici deux
    jours ? Alors le soleil remplace du chauffage : on le laisse entrer jusqu'à LIMITE_BESOIN_CHALEUR_C, sans jamais dépasser
    `limite_clim`. `limite` tient déjà compte de `limite_clim` (voir `volets_ha.py`)."""
    confort = coeur.nombre(confort)
    if forte_chaleur:
        return limite, "abaissée d'un degré, forte chaleur annoncée"
    besoin = LIMITE_BESOIN_CHALEUR_C if limite_clim is None else min(LIMITE_BESOIN_CHALEUR_C, limite_clim)
    if confort is not None and limite < besoin:
        seule = coeur.simuler(temperature, modele, [m[0] for m in meteo], [0.0] * coeur.ETAPES)
        if min(seule) < confort:
            return besoin, "relevée tant que la pièce a besoin de chaleur"
    return limite, "1 °C sous la climatisation" if limite_clim is not None and limite >= limite_clim else None


def fenetres_piece(piece, cfg, ent, memoire, delegues, absence):
    """(fenêtres du cœur, {volet: [identifiants de ses fenêtres]}). Les vitres d'un volet tournées du même côté comptent pour
    une seule. Un volet maintenu fermé par l'absence ne laisse passer que sa part résiduelle, sur tout l'horizon."""
    fenetres, par_volet = [], {}
    for entite, v in cfg["volets"].items():
        if v["piece"] != piece:
            continue
        pilote = bool(v.get("pilote"))
        maintenu = bool(absence) and pilote and not v.get("ouvert_absence")
        if pilote:                      # sans pilotage réel : l'état qu'auraient produit nos ordres
            etat = vp.etat_reference(entite, vp.as_dict(vp.as_dict(memoire.get("volets")).get(entite)), ent)[0]
        else:
            etat = vp.etat_volet(ent, entite)[0]
        groupes = {}
        for vitrage in v["vitrages"]:
            transmission = coeur.nombre(vitrage[2]) if len(vitrage) > 2 else None
            cle = (vitrage[1], vp.TRANSMISSION_DEFAUT if transmission is None else transmission)
            groupes[cle] = groupes.get(cle, 0.0) + vitrage[0]
        for (orientation, transmission), surface in groupes.items():
            if surface <= 0:
                continue
            ident = "%s#%d" % (entite, len(par_volet.setdefault(entite, [])))
            par_volet[entite].append(ident)
            fenetres.append({"id": ident, "surface": surface * transmission if maintenu else surface,
                             "orientation": orientation, "transmission": transmission,
                             "pilotable": pilote and entite not in delegues and not maintenu,
                             "ferme": etat == "closed" and not maintenu})
    for rang, (surface, orientation) in enumerate(vp.as_dict(cfg.get("vitrages_sans_volet")).get(piece) or []):
        if surface > 0:
            fenetres.append({"id": "sans_volet#%d" % rang, "surface": surface, "orientation": orientation,
                             "pilotable": False, "ferme": False})
    return fenetres, par_volet


def a_l_heure(moment):
    """Moment arrondi à l'heure la plus proche (une prévision n'est pas à la minute près) ; None reste None."""
    return None if moment is None else (moment + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)


def serie_sans_protection(plan, fenetres, temperature, modele, meteo):
    """Températures prévues sans protection, pas à pas. Le cœur n'en rend que le maximum (`plan["sans"]`) : même calcul que
    `planifier`, volets pilotés ouverts, autres volets fermés jusqu'au lever du soleil."""
    recu = [0.0] * coeur.ETAPES
    for f in fenetres:
        jusqu = plan["soleil"][coeur.LEVER] if f["ferme"] and not f["pilotable"] else 0
        for e, p in enumerate(plan["soleil"][f["id"]]["puissance"]):
            recu[e] += p * (f.get("transmission", coeur.TRANSMISSION_FERME) if e < jusqu else 1.0)
    return coeur.simuler(temperature, modele, [m[0] for m in meteo], recu)


def quand(moment, maintenant):
    """« vers 17 h », « demain vers 17 h », « après-demain vers 17 h »."""
    jours = (moment.date() - maintenant.date()).days
    return {0: "", 1: "demain "}.get(jours, "après-demain ") + "vers " + vp.heure_texte(moment)


def texte_limite(limite, precision):
    """« 25 °C » ou « 25 °C (relevée tant que la pièce a besoin de chaleur) »."""
    return "%s °C%s" % (vp.texte_degres(limite), " (%s)" % precision if precision else "")


def expliquer(plan, temperature, origine, heure, fermer, prochaine, maintenant, precision=None):
    """Raison en langage courant, pour un volet de la pièce. `prochaine` : heure de sa prochaine fermeture prévue, ou None.
    `precision` : pourquoi la limite n'est pas celle du réglage."""
    limite = texte_limite(plan["limite"], precision)
    if fermer and temperature > plan["limite"]:
        texte = "déjà %s °C pour une limite de %s" % (vp.nombre(temperature), limite)
    elif fermer:
        texte = "%s °C prévus %s, au-dessus de la limite de %s" % (vp.nombre(plan["sans"]), quand(heure, maintenant), limite)
    elif plan["raison"] == "froid":
        texte = "temps froid : chaque rayon de soleil est utile"
    elif plan["raison"] == "sous_limite":
        texte = "%s °C prévus au plus, sous la limite de %s" % (vp.nombre(plan["sans"]), limite)
    elif prochaine is not None:
        texte = "fermeture prévue %s" % quand(prochaine, maintenant)
    elif plan["avec"] <= plan["limite"]:
        texte = "les autres volets suffisent à tenir la limite de %s" % limite
    else:
        texte = "fermer ce volet ne rafraîchirait presque pas la pièce"
    return texte if origine is None else texte + " (température de la pièce : %s)" % origine


def calculer(cfg, ent, memoire):
    """Protection de toute la maison, ou None sans prévisions exploitables (l'ancienne détection de période prend alors le
    relais). {pieces: {clé: {nom, temperature, sans, avec, heure, limite, protege, raison}},
    volets: {entité: {fermer, bientot, en_face, reste_h, raison}}}. Chaque pièce rend aussi `k_froid`, que `volets_pur.cycle` garde en
    mémoire. Ne modifie rien : le calcul (un tiers de
    seconde pour dix pièces sur un Raspberry Pi 4) se fait hors de la boucle de Home Assistant."""
    maintenant = ent["maintenant"]
    meteo = coeur.serie_meteo(ent.get("points_meteo") or [], maintenant, coeur.nombre(ent.get("exterieur")),
                              coeur.nombre(ent.get("nuages")))
    if meteo is None:
        return None
    delegues = vp.volets_delegues(ent)[0]
    absence = (ent.get("absence") or []) if vp.fonctions_effectives(cfg.get("fonctions"))["absence"] else []
    noms = vp.noms_des_pieces(cfg)
    limite = vp.plafond_chaud(cfg)
    # Forte chaleur des jours que le plan couvre (aujourd'hui et les deux suivants) : une canicule dans dix jours attend.
    jours = [j for j in vp.jours_prevus(ent.get("previsions_jour"), maintenant)
             if (j["jour"] - maintenant.date()).days <= JOURS_FORTE_CHALEUR]
    forte_chaleur = vp.critere_previsions(jours, maintenant)[0]
    soleils = soleil_du_jour(maintenant, cfg["latitude"], cfg["longitude"], meteo)
    resultat = {"pieces": {}, "volets": {}}
    for piece in vp.pieces_pilotees(cfg):
        fenetres, par_volet = fenetres_piece(piece, cfg, ent, memoire, delegues, absence)
        if not [e for e in par_volet if cfg["volets"][e].get("pilote") and e not in delegues]:
            continue
        temperature, origine = temperature_piece(piece, ent, memoire, meteo, maintenant)
        infos = vp.as_dict(vp.as_dict(ent.get("pieces")).get(piece))
        k, k_froid = pertes_retenues(infos.get("k"), vp.as_dict(memoire.get("k_froid")).get(piece), meteo)
        modele = modele_piece(dict(infos, k=k), vitrages_piece(piece, cfg), soleils)
        propre, precision = limite_piece(limite, cfg.get("confort"), temperature, modele, meteo, forte_chaleur, cfg.get("limite_clim"))
        plan = coeur.planifier({"temperature": temperature, "limite": propre, "modele": modele}, fenetres, maintenant,
                               cfg["latitude"], cfg["longitude"], meteo, "fraicheur" if forte_chaleur else "equilibre")
        serie = serie_sans_protection(plan, fenetres, temperature, modele, meteo)
        heure = a_l_heure(maintenant + timedelta(hours=(serie.index(max(serie)) + 1) * coeur.PAS_H))
        resultat["pieces"][piece] = {"nom": noms[piece], "temperature": temperature, "sans": round(plan["sans"], 2),
                                     "avec": round(plan["avec"], 2), "heure": heure, "limite": plan["limite"],
                                     "precision": precision, "k_froid": k_froid,
                                     "protege": bool(plan["fermer"]), "raison": plan["raison"]}
        for entite, idents in par_volet.items():
            fermer = any([coeur.a_fermer_maintenant(plan, i)[0] for i in idents])
            debuts = [d for i in idents for d, _f in plan["fermer"].get(i, [])]
            fins = [f * coeur.PAS_H for i in idents for d, f in plan["soleil"][i]["blocs"]
                    if d * coeur.PAS_H <= coeur.AVANCE_FERMETURE_H]
            prochaine = maintenant + timedelta(hours=min(debuts) - coeur.AVANCE_FERMETURE_H) if debuts and not fermer else None
            resultat["volets"][entite] = {
                "fermer": fermer, "bientot": bool(debuts) and min(debuts) <= HORIZON_BIENTOT_H,
                "en_face": bool(fins), "reste_h": max(fins) if fins else 0.0,
                "raison": expliquer(plan, temperature, origine, heure, fermer, a_l_heure(prochaine), maintenant, precision)}
    return resultat
