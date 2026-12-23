"""Banc du rejeu piloté par l'horloge (tests/rejouer_declencheurs.py).

1. Pour chacune des 4 fiches : 48 h sans exception, appels de service et attributs publiés conformes aux références
   `tests/references_declencheurs/` (clés nouvelles tolérées).
2. Maintiens `state_hold` : à chaque arrêt du relais d'au moins 2 min 5 s, le régulateur est relancé exactement 125 s
   après (fermeture des vannes) ; pour chaque marche d'au moins 5 min 5 s, exactement 305 s après (reprise du relais).
3. Fermeture des vannes : jamais avant 2 min, exactement à 2 min + 5 s (têtes à 5 °C).
4. Relais forcé à la main : repris par le régulateur à 5 min + 5 s (et notification retirée au même instant).
5. Ordre fixe : les fonctions « startup » partent dans l'ordre des modules.
6. Observation : aucune commande n'atteint le monde (seules les lectures passent), les commandes sont retenues.
"""
import json
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import rejouer_declencheurs as rd

ok = True


def check(cond, msg):
    global ok
    print(("  OK   " if cond else "  ÉCHEC ") + msg)
    ok = ok and cond


def ecarts(ref, cou, chemin, sortie):
    """Différences (clés de `ref` seulement) ; s'arrête à 10 écarts."""
    if len(sortie) >= 10:
        return
    if isinstance(ref, dict):
        if not isinstance(cou, dict):
            sortie.append(chemin + " : dictionnaire attendu")
            return
        for cle in ref:
            if cle not in cou:
                sortie.append(chemin + "/" + cle + " : clé disparue")
            else:
                ecarts(ref[cle], cou[cle], chemin + "/" + cle, sortie)
    elif isinstance(ref, list):
        if not isinstance(cou, list) or len(ref) != len(cou):
            sortie.append(chemin + " : liste différente (longueur)")
            return
        for i in range(len(ref)):
            ecarts(ref[i], cou[i], chemin + "[" + str(i) + "]", sortie)
    elif ref != cou:
        sortie.append(chemin + " : " + repr(ref)[:60] + " devient " + repr(cou)[:60])


def periodes(changements, valeur, fin_du_rejeu):
    """[(début, durée)] des périodes où le relais vaut `valeur` (durée en secondes, jusqu'à `fin_du_rejeu` pour la dernière)."""
    sortie = []
    for i in range(len(changements)):
        t, v = changements[i]
        if v != valeur:
            continue
        fin = changements[i + 1][0] if i + 1 < len(changements) else fin_du_rejeu
        sortie.append((t, fin - t))
    return sortie


FIN_S = rd.HEURES * 3600
delais = {}
for nom in rd.FICHES:
    print("--- " + nom + " ---")
    resultat, rejeu = rd.enregistrer(nom)
    with open(rd.chemin_reference(nom), encoding="utf-8") as f:
        reference = json.load(f)
    courant = rd.masquer(resultat)
    check(not resultat["exceptions"], "48 h sans exception %s" % resultat["exceptions"][:2])
    check(len(reference["appels"]) > 50, "référence non vide (%d appels)" % len(reference["appels"]))
    diff = []
    ecarts(reference["appels"], courant["appels"], "appels", diff)
    check(not diff, "appels de service identiques à la référence " + "; ".join(diff[:3]))
    diff = []
    ecarts(reference["attributs"], courant["attributs"], "attributs", diff)
    check(not diff, "attributs publiés conformes à la référence " + "; ".join(diff[:3]))
    diff = []
    ecarts(reference["executions"], courant["executions"], "executions", diff)
    check(not diff, "mêmes déclenchements (nombre par fonction) " + "; ".join(diff[:3]))
    check(not resultat["retenues"], "pilotage direct : rien de retenu")
    # Maintiens : instants exacts.
    arrets = []
    reprises = []
    for s, module, fonction in rejeu.executions:
        if fonction == "regulateur_apres_arret_relais":
            arrets.append(s)
        if fonction == "regulateur_reprise_relais":
            reprises.append(s)
    attendus_arret = [t + 125 for t, d in periodes(rejeu.relais_changements, "off", FIN_S) if d >= 125]
    attendus_reprise = [t + 305 for t, d in periodes(rejeu.relais_changements, "on", FIN_S) if d >= 305]
    if rejeu.relais_changements:
        check(arrets == attendus_arret and len(arrets) > 0, "arrêt du relais : relance à +125 s exactement (%d fois)" % len(arrets))
        check(reprises == attendus_reprise and len(reprises) > 0, "marche du relais : relance à +305 s exactement (%d fois)" % len(reprises))
    else:
        # Sans relais, le déclencheur est l'interrupteur général : coupé (+125 s) puis remis (+305 s) par le scénario.
        check(arrets == [rd.PASSAGE_GENERAL_OFF[0] * 300 + 125] and reprises == [rd.PASSAGE_GENERAL_OFF[1] * 300 + 305],
              "fiche sans relais : maintiens de l'interrupteur général %s %s" % (arrets, reprises))
    delais[nom] = rejeu
    # Ordre fixe au démarrage.
    n = len(rejeu.contexte.declencheurs.demarrage)
    rangs = []
    for s, module, fonction in rejeu.executions[:n]:
        rangs.append(rd.runtime.ORDRE.index(module))
    check(rangs == sorted(rangs) and n >= 8, "les %d fonctions « startup » partent dans l'ordre fixe des modules" % n)
    check(sum(1 for e in rejeu.executions if e[0] == 0) < 200, "démarrage borné (pas de boucle de déclenchements)")

print("--- Fermeture des vannes 2 min + 5 s après l'arrêt du relais (radiateurs, vannes) ---")
r = delais["radiateurs_3_pieces"]
fermetures = 0
trop_tot = 0
for t, duree in periodes(r.relais_changements, "off", FIN_S):
    if duree < 125:
        continue
    avant = [a for a in r.appels if t < a[0] < t + 125 and a[1] == "climate" and a[3].get("temperature") == 5.0]
    exact = [a for a in r.appels if a[0] == t + 125 and a[1] == "climate" and a[3].get("temperature") == 5.0]
    trop_tot += len(avant)
    if exact:
        fermetures += 1
# Tolérance d'arrivée de 0,3 par défaut (correctif M5) : la visée de préchauffe est plus haute, la maison simulée compte 3 arrêts de 2 min et plus (4 avant).
check(fermetures >= 3, "têtes refermées exactement à +125 s après l'arrêt du relais (%d arrêts)" % fermetures)
check(trop_tot == 0, "aucune fermeture entre l'arrêt et +125 s")

print("--- Relais forcé à la main : repris à 5 min + 5 s ---")
T_MAIN = 21720            # 06:02 : le relais est arrêté par le régulateur depuis 05:45 ; la période de 5 min tombe à 06:05
rejeu = rd.Rejeu("radiateurs_3_pieces", heures=8, extras={T_MAIN: [lambda w: w.poser(w.relais, "on")]})
rejeu.rejouer()
check(not rejeu.exceptions, "sans exception")
coupures = [a for a in rejeu.appels if a[1] == "switch" and a[2] == "turn_off" and T_MAIN < a[0] < T_MAIN + 1000]
check(len(coupures) == 1 and coupures[0][0] == T_MAIN + 305, "relais repris à +305 s exactement %s" % [c[0] - T_MAIN for c in coupures])
retrait = [a for a in rejeu.appels if a[1] == "persistent_notification" and a[2] == "dismiss" and a[0] == T_MAIN + 305]
check(len(retrait) >= 1, "notification « relais fermé à la main » retirée au même instant")
check([e for e in rejeu.executions if e[2] == "regulateur_reprise_relais" and e[0] == T_MAIN + 305] != [], "déclenchement par maintien")

print("--- Observation : aucune commande n'atteint le monde ---")
rejeu = rd.Rejeu("radiateurs_3_pieces", mode="observation", heures=24)
rejeu.rejouer()
check(not rejeu.exceptions, "sans exception %s" % rejeu.exceptions[:2])
check(rejeu.appels == [], "aucun appel de service hors lectures (%d)" % len(rejeu.appels))
check(len(rejeu.retenues) > 20, "commandes retenues et journalisées (%d)" % len(rejeu.retenues))
domaines = set()
for a in rejeu.retenues:
    domaines.add(a[1])
check("climate" in domaines and "switch" in domaines and "persistent_notification" in domaines, "retenues : " + ", ".join(sorted(domaines)))
temps_relais = sorted(set([c[0] for c in rejeu.relais_changements]))
check(temps_relais == [rd.PASSAGE_RELAIS_MAIN[0] * 300, rd.PASSAGE_RELAIS_MAIN[1] * 300] or
      temps_relais == [rd.PASSAGE_RELAIS_MAIN[1] * 300], "le relais ne bouge que par le scénario %s" % temps_relais)
check(set(rejeu.lectures.keys()) == {"calendar.get_events", "weather.get_forecasts"}, "lectures permises : %s" % dict(rejeu.lectures))

print("RESULTAT:", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
