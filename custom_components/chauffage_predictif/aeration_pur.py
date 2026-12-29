"""Ce qui attend chaque pièce dans les deux jours, volets et fenêtres (module PUR) : même calcul que la protection solaire, étendu à
toutes les pièces, puis la meilleure plage pour ouvrir les fenêtres (`aeration`, copie de l'intégration « À la fraîche »).

La prévision se fait fenêtres fermées : une aération n'est jamais supposée faite."""
from datetime import timedelta

from . import aeration
from . import protection_coeur as coeur
from . import protection_solaire as ps
from . import volets_pur as vp

MESURE_FIGEE_S = 6 * 3600.0
VIDE = {"etat": "rien", "debut": None, "fin": None, "gain": None, "piece": None, "explication": "", "anticipation": "", "intemperie": "", "dehors": None, "dehors_meteo": False, "pieces": []}


def points_relatifs(points, h):
    return [((p[0] - h) / 3600.0, p[1], p[2]) for p in points if p[0] > h - 3600]


def volets_en_mots(blocs, maintenant, tz):
    """« Ouverts », « Fermés de 11 h à 17 h 30 » ou « Fermés demain de… ». `blocs` : [(début, fin)] en heures."""
    blocs = sorted(blocs)
    if not blocs:
        return "Ouverts"
    debut, fin = blocs[0]
    for d, f in blocs[1:]:
        if d <= fin:                                 # plusieurs volets, une seule plage
            fin = max(fin, f)
    demain = (maintenant + timedelta(hours=debut)).date() > maintenant.date()
    h = maintenant.timestamp()
    return "Fermés %sde %s à %s" % ("demain " if demain else "", aeration.dire_heure(h + debut * 3600, tz), aeration.dire_heure(h + fin * 3600, tz))


def calculer(cfg, ent, memoire_volets, pieces, coucher_h, matin_h):
    """{maison (`aeration.calculer` ou None), dehors, pieces: {clé: {mesure, limite, sans, avec, volets (blocs) ou None}}}.
    `pieces` : {clé: {mesure: (°C, instant) ou None, k, ouverte, aeree}} ; `cfg`, `ent` : ceux des volets ; `ent["loin"]` : prévisions des jours
    suivants, ou None."""
    maintenant = ent["maintenant"]
    h = maintenant.timestamp()
    meteo = coeur.serie_meteo(ent["points_meteo"], maintenant, coeur.nombre(ent.get("dehors_sur")), coeur.nombre(ent.get("nuages")))
    if meteo is None:
        return {"maison": None, "dehors": None, "pieces": {}}
    limite, soleils = vp.plafond_chaud(cfg), ps.soleil_du_jour(maintenant, cfg["latitude"], cfg["longitude"], meteo)
    suite = aeration.suite_meteo(ent.get("loin"), maintenant, cfg["latitude"], cfg["longitude"])
    a_aerer, resultats = {}, {}
    for cle, p in pieces.items():
        infos = vp.as_dict(vp.as_dict(ent.get("pieces")).get(cle))
        mesure = p["mesure"][0] if p["mesure"] and h - p["mesure"][1] <= MESURE_FIGEE_S else None
        temperature = mesure if mesure is not None else ps.temperature_piece(cle, ent, memoire_volets, meteo, maintenant)[0]
        k = ps.pertes_retenues(infos.get("k"), vp.as_dict(memoire_volets.get("k_froid")).get(cle), meteo)[0]
        modele = ps.modele_piece(dict(infos, k=k), ps.vitrages_piece(cle, cfg), soleils)
        fenetres, par_volet = ps.fenetres_piece(cle, cfg, ent, memoire_volets, set(), [])
        plan = coeur.planifier({"temperature": temperature, "limite": limite, "modele": modele}, fenetres, maintenant,
                               cfg["latitude"], cfg["longitude"], meteo, "equilibre")
        a_aerer[cle] = {"temperature": mesure, "serie": plan["serie"], "modele": modele, "limite": limite, "k": p["k"],
                        "ouverte": p["ouverte"], "froid": plan["froid"], "aeree": p["aeree"],
                        "loin": aeration.chaleur_lointaine(plan["serie"][-1], modele, limite, fenetres, suite)}
        pilotes = [e for e in par_volet if cfg["volets"][e].get("pilote")]
        resultats[cle] = {"mesure": mesure, "limite": limite, "sans": plan["sans"], "avec": plan["avec"], "modele": modele,
                          "volets": [tuple(b) for e in pilotes for i in par_volet[e] for b in plan["fermer"].get(i, [])] if pilotes else None}
    return {"maison": aeration.calculer(a_aerer, [m[0] for m in meteo], coucher_h, matin_h) if a_aerer else None,
            "dehors": meteo[0][0], "pieces": resultats}


def publier(mem, vue, resultats, noms, tz, maintenant, protege):
    """Ce que montre la page d'accueil. `protege` : la protection solaire commande vraiment les volets."""
    creneau, maison = mem["creneau"], vue["maison"] or {}
    if creneau is not None and (creneau["finie"] or creneau["debut"] is None):
        creneau = None
    p = dict(VIDE, explication=aeration.explication(mem, vue, tz, noms), dehors=None if vue["dehors_affiche"] is None else round(vue["dehors_affiche"], 1),
             dehors_meteo=bool(vue.get("dehors_meteo")))
    if creneau is not None:
        p.update(anticipation=aeration.anticipation(creneau, vue["h"], tz), etat="maintenant" if creneau["ouvert"] is not None else "prevue", debut=aeration.dire_heure(creneau["debut"], tz),
                 fin=aeration.dire_heure(creneau["fin"], tz), intemperie=aeration.intemperie(vue["points"], creneau["debut"], creneau["fin"], tz))
        if maison.get("debut") is not None:
            p.update(gain=round(maison["gain"], 1), piece=noms.get(maison["piece"]))
    plans, lignes = maison.get("plans") or {}, []
    for cle, r in resultats.items():
        plan, aerer = plans.get(cle), "?"
        if plan is not None:
            aerer = aeration.RAISONS_PIECE.get(plan["raison"], "").split(",")[0] if plan["debut"] is None else "de %s à %s" % (
                aeration.dire_heure(vue["h"] + plan["debut"] * 3600, tz), aeration.dire_heure(vue["h"] + plan["fin"] * 3600, tz))
        lignes.append({"nom": noms[cle], "temperature": None if r["mesure"] is None else round(r["mesure"], 1),
                       "maximum": round(r["avec" if protege else "sans"], 1),
                       "volets": "Non pilotés" if r["volets"] is None else volets_en_mots(r["volets"], maintenant, tz), "aerer": aerer})
    p["pieces"] = lignes
    return p
