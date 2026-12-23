"""Bilan quotidien du chauffage, sans modèle de langage. Lecture seule de HA.

Usage : python3 suivi/bilan_quotidien.py [--sans-notification]
Écrit local/quotidien/AAAA-MM-JJ.md, ajoute une ligne à local/quotidien.csv, envoie UNE notification.
Pièces et entités viennent de la configuration de l'intégration (diagnostics), l'état du moteur de `lire_etat` ;
l'accès à HA de `outils/ha_api.py`.
Le « gaz attendu » n'est calculé que si le module de gaz publie une base hors chauffage ET un coût horaire mesurés.
Les fonctions de calcul sont pures : tests/test_bilan_quotidien.py les importe sans réseau.
"""
import json
import os
import sys
import datetime as dt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import contexte  # noqa: E402  (met aussi `outils/` et le moteur dans le chemin)
import journaux  # noqa: E402

# Repères de départ du bilan (pas des mesures) : le diagnostic du 1er mois les juge et les ajuste.
TOLERANCE_ARRIVEE_C = 0.3     # tolérance d'arrivée par défaut de l'intégration (réglage « TOLERANCE_ARRIVEE »), pièces principales
MARGE_CONFORT_C = 0.2         # marge supplémentaire avant de signaler (repère = consigne - tolérance réglée - 0,2)
ECART_JOUR_RELATIF = 0.30     # écart de gaz d'un jour, en part de l'attendu, au-delà duquel on signale
ECART_3JOURS_RELATIF = 0.20   # idem sur la somme de 3 jours
ECART_MIN_KWH = 3.0           # en dessous de cet écart absolu (kWh), le bruit de mesure masque tout
RELAIS_JOUR_ALERTE_H = 14.0   # heures de marche du relais sur une journée gazière
PETITES_SEULES_ALERTE_H = 1.0 # heures où seules les petites pièces demandent la chaudière
SILENCE_ALERTE_H = 3.0        # un thermomètre sans relevé plus longtemps qu'ainsi est signalé

PROJET = contexte.RACINE
DOSSIER_LOCAL = contexte.LOCAL


# ------------------------------------------------------------------ calculs purs

def gaz_attendu(base_eau_chaude, kwh_par_heure, heures_marche):
    """kWh attendus pour une journée gazière : base hors chauffage + coût horaire mesuré × heures de marche du relais.
    Renvoie None si l'une des trois valeurs n'est pas mesurée (aucune valeur supposée)."""
    if base_eau_chaude is None or kwh_par_heure is None or heures_marche is None:
        return None
    return base_eau_chaude + kwh_par_heure * heures_marche


def anomalies_gaz(ecarts):
    """`ecarts` : paires (écart réel - attendu, attendu) en kWh, du plus ancien au plus récent.
    Anomalie si le dernier écart dépasse ECART_JOUR_RELATIF de l'attendu (et ECART_MIN_KWH), ou si la somme des
    trois derniers dépasse ECART_3JOURS_RELATIF de la somme des attendus."""
    resultat = []
    if ecarts:
        ecart, attendu = ecarts[-1]
        if ecart > ECART_MIN_KWH and ecart > ECART_JOUR_RELATIF * attendu:
            resultat.append("gaz : %+.1f kWh au-dessus de l'attendu sur le dernier jour (attendu %.1f)" % (ecart, attendu))
    if len(ecarts) >= 3:
        somme_ecarts = 0.0
        somme_attendus = 0.0
        for ecart, attendu in ecarts[-3:]:
            somme_ecarts += ecart
            somme_attendus += attendu
        if somme_ecarts > ECART_MIN_KWH and somme_ecarts > ECART_3JOURS_RELATIF * somme_attendus:
            resultat.append("gaz : %+.1f kWh au-dessus de l'attendu sur 3 jours" % somme_ecarts)
    return resultat


def heures_marche(relais, tetes, debut, fin, pas_min=1, petites=()):
    """Heures de relais, nombre de démarrages et heures « petites pièces seules » entre debut et fin.
    relais : liste d'intervalles (a, b) où le relais est en marche. tetes : {pièce: [intervalles « heating »]}.
    petites : pièces dont le chauffage seul est à limiter (option `chaudiere_seule_limitee` de la configuration)."""
    def dans(intervalles, t):
        for a, b in intervalles:
            if a <= t < b:
                return True
        return False
    total = seules = 0
    demarrages = 0
    precedent = False
    t = debut
    while t < fin:
        marche = dans(relais, t)
        if marche:
            total += 1
            ouvertes = [p for p, iv in tetes.items() if dans(iv, t)]
            if ouvertes and all(p in petites for p in ouvertes):
                seules += 1
            if not precedent:
                demarrages += 1
        precedent = marche
        t += dt.timedelta(minutes=pas_min)
    return total * pas_min / 60.0, demarrages, seules * pas_min / 60.0


def tolerance_reglee(fiche):
    """Tolérance d'arrivée réglée dans l'intégration (réglage avancé lu dans les diagnostics, fiche["reglages"]),
    sinon la valeur par défaut. Jamais supposée plus large que celle réellement réglée."""
    valeur = ((fiche or {}).get("reglages") or {}).get("TOLERANCE_ARRIVEE")
    return float(valeur) if isinstance(valeur, (int, float)) and not isinstance(valeur, bool) else TOLERANCE_ARRIVEE_C


def anomalie_confort(piece, temperature, consigne, tolerance=None):
    """Température d'une pièce principale au début d'un Confort sous (consigne - tolérance réglée - marge) ?"""
    if temperature is None:
        return None
    seuil = consigne - (TOLERANCE_ARRIVEE_C if tolerance is None else tolerance) - MARGE_CONFORT_C
    if temperature < seuil:
        return "Confort : %s à %.1f °C au début (repère %.1f)" % (piece, temperature, seuil)
    return None


def plus_long_silence_h(instants, debut, fin):
    """Plus long intervalle sans relevé (heures) dans [debut, fin]."""
    pts = [debut] + sorted(t for t in instants if debut <= t <= fin) + [fin]
    return max((b - a).total_seconds() for a, b in zip(pts, pts[1:])) / 3600.0


def anomalie_silence(piece, heures):
    if heures > SILENCE_ALERTE_H:
        return "thermomètre %s : %.1f h sans relevé (repère %.0f h)" % (piece, heures, SILENCE_ALERTE_H)
    return None


def anomalies_chaudiere(heures, petites_seules):
    resultat = []
    if petites_seules > PETITES_SEULES_ALERTE_H:
        resultat.append("chaudière : %.1f h pour les petites pièces seules (repère %.0f h)" % (petites_seules, PETITES_SEULES_ALERTE_H))
    if heures > RELAIS_JOUR_ALERTE_H:
        resultat.append("chaudière : %.1f h de marche dans la journée (repère %.0f h)" % (heures, RELAIS_JOUR_ALERTE_H))
    return resultat


def anomalie_securite(regulateur, maintenant):
    """Verrou ou pause de la sécurité « chauffe sans effet » dans l'état du régulateur : un bilan
    qui dirait « Rien d'anormal » alors que le chauffage est verrouillé serait faux."""
    if not isinstance(regulateur, dict):
        return None
    depuis = regulateur.get("pause_chauffe_depuis")
    quand = "une date inconnue"
    ecoule_min = None
    try:
        instant = dt.datetime.fromisoformat(str(depuis).replace("Z", "+00:00"))
        quand = instant.astimezone().strftime("%d/%m à %H:%M")
        ecoule_min = (maintenant - instant).total_seconds() / 60.0
    except (TypeError, ValueError):
        pass
    if regulateur.get("verrou_chauffe"):
        return ("Chauffe bloquée par la sécurité depuis %s (%d échecs) : chauffage général OFF puis ON pour réarmer"
                % (quand, int(regulateur.get("defauts_chauffe") or 0)))
    if ecoule_min is not None and 0 <= ecoule_min < 60.0:
        return "pause de sécurité en cours (chauffe sans effet constatée à %s)" % quand
    return None


def texte_heures(h):
    minutes = int(round(h * 60))
    return "%d h %02d" % (minutes // 60, minutes % 60)


# ------------------------------------------------------------------ accès à HA (lecture seule)

CLIENT = None


def client():
    """Client HA créé à la première utilisation (les bancs importent le module sans accès à HA)."""
    global CLIENT
    if CLIENT is None:
        CLIENT = contexte.client_ha(60)
    return CLIENT


def _requete(chemin):
    return client().get("/api/" + chemin)


def etat(entite):
    return _requete("states/" + entite)


def interne(nom):
    """État interne du moteur (nom court) lu par `lire_etat`, jamais None (attributs vides si absent)."""
    return contexte.etat_interne(nom, client()) or {"state": None, "attributes": {}}


def _instant(texte):
    return dt.datetime.fromisoformat(texte.replace("Z", "+00:00")).astimezone()


def historique(entites, debut, fin, attributs=False):
    """{entité: [(instant, état)]} ; heures UTC dans l'URL, end_time toujours passé."""
    a = debut.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    b = fin.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    q = "filter_entity_id=%s&end_time=%s&minimal_response=1&significant_changes_only=0" % (",".join(entites), b)
    if not attributs:
        q += "&no_attributes=1"
    sortie = {}
    for liste in _requete("history/period/" + a + "?" + q) or []:
        if liste:
            sortie[liste[0]["entity_id"]] = [(_instant(s.get("last_updated") or s["last_changed"]), s["state"]) for s in liste]
    return sortie


def intervalles(points, valeur, fin):
    sortie, debut = [], None
    for t, v in points:
        if v == valeur and debut is None:
            debut = t
        elif v != valeur and debut is not None:
            sortie.append((debut, t))
            debut = None
    if debut is not None:
        sortie.append((debut, fin))
    return sortie


def valeur_a(points, t):
    v = None
    for instant, x in points:
        if instant <= t:
            try:
                v = float(x)
            except (TypeError, ValueError):
                pass
        else:
            break
    return v


def erreurs_integration():
    """Nombre d'erreurs du journal de HA liées à l'intégration (hors fuite de session client connue)."""
    n = 0
    for entree in journaux.entrees(client(), "chauffage_predictif"):
        texte = " | ".join(entree.get("message", []))
        if entree.get("level") in ["ERROR", "CRITICAL"] and "Unclosed client session" not in texte:
            n += 1
    return n


# ------------------------------------------------------------------ principal

def main():
    envoyer = "--sans-notification" not in sys.argv
    maintenant = dt.datetime.now().astimezone()
    try:
        fiche = contexte.charger_fiche(client=client())
    except (contexte.ErreurSuivi, contexte.ha_api.ErreurHA) as e:
        print("Bilan impossible : %s" % e)
        return 1
    pieces = fiche["pieces"]
    tolerance = tolerance_reglee(fiche)
    noms = {}
    sondes = {}
    tetes_de = {}
    for cle in pieces:
        noms[cle] = pieces[cle]["nom"]
        sondes[cle] = pieces[cle]["sonde"]
        tetes_de[cle] = []
        for t in pieces[cle]["tetes"]:
            tetes_de[cle].append(t["entite"])
    petites = chauffage_fiche_petites(fiche)
    principales = [cle for cle in pieces if cle not in petites]
    # Commande « aucune » : pas de relais ; le capteur de marche (s'il est déclaré) tient lieu de relais, sinon la
    # marche de la chaudière n'est pas mesurée (aucune valeur supposée).
    relais_entite = fiche["chaudiere"]["relais"] or fiche["chaudiere"].get("marche")
    option_gaz = fiche["options"].get("gaz")
    debut_gaz_h = option_gaz["debut_journee_h"] if option_gaz else 6

    fichier_etat = os.path.join(DOSSIER_LOCAL, "etat_bilan.json")
    memoire = contexte.lire_json(fichier_etat)
    anomalies = []
    lignes = []

    # 1. Gaz : dernier jour gazier publié (option `options.gaz`)
    ecarts = memoire.get("ecarts_gaz", {})
    resume_gaz = "gaz : option non activée dans la configuration"
    kwh = attendu = ecart = None
    if option_gaz:
        gaz = interne("gaz")["attributes"]
        jours = [j for j in gaz.get("jours", []) if j.get("kwh") is not None]
        resume_gaz = "aucun jour de gaz nouveau"
        for j in jours[-4:]:
            cle = j["jour"]
            if cle in ecarts:
                continue
            att = gaz_attendu(gaz.get("base_eau_chaude_kwh_jour"), gaz.get("kwh_par_heure_marche"), j.get("heures_marche"))
            if att is None:
                resume_gaz = "gaz du %s : %.0f kWh (attendu non mesuré : base ou coût horaire pas encore publié)" % (cle[8:] + "/" + cle[5:7], j["kwh"])
                continue
            ecarts[cle] = [round(j["kwh"] - att, 1), round(att, 1)]
            kwh, attendu, ecart = j["kwh"], att, ecarts[cle][0]
            resume_gaz = "gaz du %s : %.0f kWh (attendu %.0f, écart %+.0f)" % (cle[8:] + "/" + cle[5:7], kwh, att, ecart)
        memoire["ecarts_gaz"] = dict(sorted(ecarts.items())[-30:])
        anomalies += anomalies_gaz([v for _, v in sorted(ecarts.items())])
    lignes.append("## Gaz\n" + resume_gaz)

    # 2. Chaudière, journée gazière de la veille (début de journée de la configuration, 24 h)
    fin_j = dt.datetime.combine(maintenant.date(), dt.time(debut_gaz_h)).astimezone()
    if fin_j > maintenant:
        fin_j -= dt.timedelta(days=1)
    debut_j = fin_j - dt.timedelta(days=1)
    if relais_entite is not None:
        hist = historique([relais_entite], debut_j - dt.timedelta(hours=1), fin_j)
        relais = intervalles(hist.get(relais_entite, []), "on", fin_j)
    else:
        relais = []
    tetes = {}
    for cle in pieces:
        tetes[cle] = []
    entite_vers_piece = {}
    for cle in pieces:
        for e in tetes_de[cle]:
            entite_vers_piece[e] = cle
    brut = _requete("history/period/" + debut_j.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + "?" +
                    "filter_entity_id=%s&end_time=%s&significant_changes_only=0" % (
                        ",".join(entite_vers_piece), fin_j.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")))
    for liste in brut or []:
        if not liste:
            continue
        cle = entite_vers_piece[liste[0]["entity_id"]]
        pts = [(_instant(s.get("last_updated") or s["last_changed"]), (s.get("attributes") or {}).get("hvac_action")) for s in liste]
        tetes[cle] += intervalles(pts, "heating", fin_j)
    h = demarrages = seules = None      # None : marche non mesurée (commande « aucune » sans capteur de marche)
    if relais_entite is not None:
        h, demarrages, seules = heures_marche(relais, tetes, debut_j, fin_j, 1, petites)
        anomalies += anomalies_chaudiere(h, seules)
        lignes.append("## Chaudière (veille, journée de %d h à %d h)\n%s de marche, %d démarrage(s), %s pour les petites pièces seules."
                      % (debut_gaz_h, debut_gaz_h, texte_heures(h), demarrages, texte_heures(seules)))
    else:
        lignes.append("## Chaudière (veille)\nchaudière autonome sans capteur de marche : marche non mesurée, aucun contrôle.")

    # 3. Confort : températures au début des périodes Confort des zones de calendrier des pièces principales
    consigne = float(contexte.reglage("input_number.chauffage_confort", client()))
    a_evaluer = {e: 1 for e in memoire.get("a_evaluer", [])}
    zones_cal = interne("calendar_state")["attributes"].get("zones", {})
    zones_principales = {}
    for cle in principales:
        zones_principales.setdefault(pieces[cle]["calendrier"], []).append(cle)
    for zone in zones_principales:
        for ev in zones_cal.get(zone, {}).get("events", []):
            if ev.get("mode") == "CONFORT":
                a_evaluer[zone + "|" + ev["start"]] = 1
    restantes, resume_confort = [], []
    for item in sorted(a_evaluer, key=lambda x: x.split("|", 1)[-1]):
        zone, debut = item.split("|", 1)
        t = dt.datetime.fromisoformat(debut)
        if t > maintenant:
            restantes.append(item)
            continue
        if maintenant - t > dt.timedelta(days=2) or item in memoire.get("evalues", []):
            continue
        cles = zones_principales.get(zone, [])
        h2 = historique([sondes[c] for c in cles], t - dt.timedelta(hours=1), t + dt.timedelta(minutes=5))
        valeurs = []
        for c in cles:
            v = valeur_a(h2.get(sondes[c], []), t)
            valeurs.append("%s %.1f" % (noms[c], v) if v is not None else "%s ?" % noms[c])
            m = anomalie_confort(noms[c], v, consigne, tolerance)
            if m:
                anomalies.append(m + " (%s)" % t.strftime("%d/%m %H:%M"))
        resume_confort.append("%s : %s" % (t.strftime("%d/%m %H:%M"), ", ".join(valeurs)))
        memoire.setdefault("evalues", []).append(item)
    memoire["a_evaluer"] = restantes
    memoire["evalues"] = memoire.get("evalues", [])[-20:]
    lignes.append("## Confort (repère %.1f °C au début)\n%s" % (consigne - tolerance - MARGE_CONFORT_C,
                  "\n".join(resume_confort) or "aucune période commencée depuis le dernier bilan"))

    # 4. Thermomètres, silence le plus long sur 24 h
    fin_s, debut_s = maintenant, maintenant - dt.timedelta(hours=24)
    hs = historique(list(sondes.values()), debut_s, fin_s)
    silences = []
    for cle in pieces:
        h3 = plus_long_silence_h([t for t, _ in hs.get(sondes[cle], [])], debut_s, fin_s)
        silences.append("%s %.1f h" % (noms[cle], h3))
        m = anomalie_silence(noms[cle], h3)
        if m:
            anomalies.append(m)
    lignes.append("## Thermomètres (plus long silence sur 24 h)\n" + ", ".join(silences))

    # 4 bis. Sécurité « chauffe sans effet » : verrou ou pause du régulateur
    regulateur = interne("regulateur")["attributes"]
    m = anomalie_securite(regulateur, maintenant)
    if m:
        anomalies.append(m)
    lignes.append("## Sécurité\n" + (m if m else "aucun verrou, aucune pause"))

    # 5-6. Apprentissage et erreurs
    pause = contexte.reglage("input_boolean.chauffage_apprentissage_perturbe", client())
    if pause == "on":
        anomalies.append("apprentissage en pause")
    try:
        n_err = erreurs_integration()
    except Exception:
        n_err = 0
        lignes.append("## Journal de HA\nillisible (websocket indisponible)")
    if n_err:
        anomalies.append("%d erreur(s) dans le journal du chauffage" % n_err)
    lignes.append("## Divers\nApprentissage %s ; erreurs du journal : %d." % ("en pause" if pause == "on" else "actif", n_err))

    # Sorties
    jour = maintenant.date().isoformat()
    dossier = os.path.join(DOSSIER_LOCAL, "quotidien")
    os.makedirs(dossier, exist_ok=True)
    texte = "# Bilan du %s\n\n%s\n\n## Anomalies\n%s\n" % (jour, "\n\n".join(lignes), "\n".join("- " + a for a in anomalies) or "Rien d'anormal.")
    with open(os.path.join(dossier, jour + ".md"), "w", encoding="utf-8") as f:
        f.write(texte)
    csv = os.path.join(DOSSIER_LOCAL, "quotidien.csv")
    nouveau = not os.path.exists(csv)
    with open(csv, "a", encoding="utf-8") as f:
        if nouveau:
            f.write("date;kwh;attendu;ecart;heures_relais;petites_seules_h;anomalies\n")
        f.write("%s;%s;%s;%s;%s;%s;%d\n" % (jour, kwh if kwh is not None else "", "%.1f" % attendu if attendu is not None else "",
                                              ecart if ecart is not None else "", "%.2f" % h if h is not None else "",
                                              "%.2f" % seules if seules is not None else "", len(anomalies)))
    with open(fichier_etat, "w", encoding="utf-8") as f:
        json.dump(memoire, f)
    if h is None:
        texte_chaudiere = "marche non mesurée (chaudière autonome)"
    else:
        texte_chaudiere = "%s, %d démarrage(s)%s" % (texte_heures(h), demarrages,
                                                      (", %s pour les petites pièces seules" % texte_heures(seules)) if petites else "")
    message = "%s. Chaudière hier : %s. %s %s" % (
        resume_gaz[0].upper() + resume_gaz[1:], texte_chaudiere,
        ("Confort : " + " ; ".join(resume_confort) + ".") if resume_confort else "",
        ("À surveiller : " + " ; ".join(anomalies) + ".") if anomalies else "Rien d'anormal.")
    print(texte)
    if envoyer:
        contexte.notifier("Chauffage, bilan du %s" % jour, message.strip(), client(), fiche)
    return 0


def chauffage_fiche_petites(fiche):
    """Pièces dont la chaudière seule est limitée (option de pièce `chaudiere_seule_limitee`)."""
    import chauffage_fiche
    return chauffage_fiche.petites_pieces(fiche)


if __name__ == "__main__":
    sys.exit(main())
