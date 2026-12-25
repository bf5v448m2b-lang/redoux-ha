"""Mise en service (module PUR) : ce qu'il faut avoir fait avant le pilotage réel.

Stockée dans `options["mise_en_service"]` : `{"relais_pose", "securite_plancher", "tetes_acceptees", "valide_le"}`
(ce que la personne déclare) ; le reste est MESURÉ, jamais déclaré :
- têtes : calculées depuis les résultats de l'essai (`options["essai_tetes"]`) et les têtes ACTUELLES de la
  configuration. Une tête ajoutée depuis l'essai est « non essayée ». Une tête échouée ne bloque pas (décision D4) : la personne doit la confirmer par son nom (`tetes_acceptees`) ; un nouvel essai efface la confirmation ;
- simulation : `options["actif_depuis"]` (posé par `config_flow.py` au passage en mode actif, effacé au retour en
  observation) ; validée après `SIMULATION_MIN_H` heures de simulation (3 jours, décision de la spécification).
  Sans date de départ, la durée est inconnue : on ne la suppose pas ;
- sécurité du plancher (D5) : case déclarée, seulement pour un plancher commandé par relais.

`etat(options, maintenant, tetes)` donne l'étape et la liste « reste à faire » (phrases courtes, avec quoi faire).
`liste_validee(...)` est lue par l'interrupteur « pilotage réel » (disponible seulement si vrai, en mode actif).
`problemes(options, tetes)` : une réparation d'avertissement par tête échouée non confirmée."""
import datetime as dt
import re

from . import config_modele, essai_tetes, pac, radiateurs_electriques, schemas
from .const import CLE_MODE, MODE_ACTIF
from .controles import AVERTISSEMENT

CLE_MISE_EN_SERVICE = "mise_en_service"
CLE_ACTIF_DEPUIS = "actif_depuis"
CLE_ESSAI_TETES = "essai_tetes"
# Cases DÉCLARÉES par la personne (les têtes et la simulation sont mesurées).
CASES = ("relais_pose", "securite_plancher", "relais_radiateurs", "programmations_eteintes")
# Durée minimale de la simulation (3 jours), mesurée depuis le passage en mode actif.
SIMULATION_MIN_H = 72.0
PREFIXE_REPARATION_TETE = "tete_echouee_"

# Étapes
OBSERVATION = "observation"
SIMULATION = "simulation"
A_COMPLETER = "a_completer"
PRET = "pret"
REEL = "reel"
ETAPES = (OBSERVATION, SIMULATION, A_COMPLETER, PRET, REEL)
# États d'une tête
T_REUSSI = "reussi"
T_ECHOUE = "echoue"
T_NON_ESSAYEE = "non_essayee"
T_ACCEPTEE = "acceptee"


def _dict(valeur):
    return valeur if isinstance(valeur, dict) or hasattr(valeur, "get") else {}


def chaudiere_avec_relais(options):
    chaudiere = (options or {}).get("chaudiere")
    return isinstance(chaudiere, dict) and bool(chaudiere.get("relais"))


def plancher_avec_relais(options):
    """Plancher commandé par un relais : la sécurité du plancher est alors obligatoire (D5)."""
    return (options or {}).get("emetteur") == "plancher" and chaudiere_avec_relais(options)


def cases_requises(options):
    """Cases déclarées : « relais posé » seulement avec un relais de chaudière ; « sécurité plancher » seulement pour un
    plancher commandé par relais ; « relais des radiateurs » seulement pour des radiateurs électriques ; « programmations
    éteintes » seulement pour une pompe à chaleur."""
    res = []
    for c in CASES:
        if c == "relais_pose" and not chaudiere_avec_relais(options):
            continue
        if c == "securite_plancher" and not plancher_avec_relais(options):
            continue
        if c == "relais_radiateurs" and not radiateurs_electriques.est_electrique(options):
            continue
        if c == "programmations_eteintes" and not pac.est_pac(options):
            continue
        res.append(c)
    return res


def _brut(options):
    brut = (options or {}).get(CLE_MISE_EN_SERVICE)
    return brut if isinstance(brut, dict) else {}


def etat_cases(options):
    brut = _brut(options)
    res = {}
    for c in CASES:
        res[c] = brut.get(c) is True
    return res


def tetes_acceptees(options):
    liste = _brut(options).get("tetes_acceptees")
    res = []
    if isinstance(liste, list):
        for e in liste:
            if isinstance(e, str) and e:
                res.append(e)
    return res


def libelle_tete(tete):
    """« Chambre » ou « Chambre (tête 2) » : nom d'usage d'une tête (jamais d'identifiant)."""
    nom = str(tete.get("nom") or tete.get("piece") or "tête")
    if nom.startswith("radiateur "):
        nom = nom[len("radiateur "):]
    return nom


def tetes_de_entree(entry):
    """Têtes ACTUELLES d'une entrée de HA (options + sous-entrées), au format de `essai_tetes.tetes_de_fiche`."""
    sous = []
    for s in entry.subentries.values():
        sous.append({"subentry_type": s.subentry_type, "title": s.title, "unique_id": s.unique_id,
                     "data": dict(s.data)})
    return essai_tetes.tetes_de_fiche(config_modele.entree_vers_fiche({}, dict(entry.options), sous),
                                      radiateurs_electriques.sans_eau(entry.options))


def _resultats(options):
    res = _dict(options).get(CLE_ESSAI_TETES)
    res = res.get("resultats") if isinstance(res, dict) else None
    return res if isinstance(res, dict) else {}


def _tetes_connues(options, tetes):
    """Têtes à juger : celles de la configuration actuelle si on les connaît ; sinon, faute de mieux, celles qui ont
    déjà un résultat d'essai (on ne peut pas deviner les autres)."""
    if tetes is not None:
        return tetes
    res = []
    resultats = _resultats(options)
    for entite in resultats:
        r = resultats[entite]
        nom = r.get("nom") if isinstance(r, dict) else None
        res.append({"entite": entite, "nom": nom or "tête", "piece": nom or "tête"})
    return res


def etat_tetes(options, tetes=None):
    """`{entité: reussi | echoue | non_essayee | acceptee}` pour les têtes actuelles."""
    resultats = _resultats(options)
    acceptees = tetes_acceptees(options)
    res = {}
    for t in _tetes_connues(options, tetes):
        r = resultats.get(t["entite"])
        if not isinstance(r, dict):
            res[t["entite"]] = T_NON_ESSAYEE
        elif r.get("etat") == essai_tetes.REUSSI:
            res[t["entite"]] = T_REUSSI
        elif t["entite"] in acceptees:
            res[t["entite"]] = T_ACCEPTEE
        else:
            res[t["entite"]] = T_ECHOUE
    return res


def _lire_date(texte):
    try:
        d = dt.datetime.fromisoformat(str(texte))
    except (TypeError, ValueError):
        return None
    if d.tzinfo is None:
        return None
    return d


def heures_simulation(options, maintenant=None):
    """Heures écoulées depuis le passage en mode actif, ou None si on ne le sait pas (jamais supposé)."""
    debut = _lire_date((options or {}).get(CLE_ACTIF_DEPUIS))
    if debut is None:
        return None
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    return max(0.0, (maintenant - debut).total_seconds() / 3600.0)


def _noms(tetes, statuts, voulus):
    res = []
    for t in tetes:
        if statuts.get(t["entite"]) in voulus:
            res.append("« " + libelle_tete(t) + " »")
    return ", ".join(res)


def _manques(options, maintenant, tetes):
    """Liste de `(code, phrase)` de ce qui manque (hors mode de marche). Chaque phrase dit quoi faire."""
    options = options or {}
    res = []
    electrique, est_pac = radiateurs_electriques.est_electrique(options), pac.est_pac(options)
    tetes_liste = _tetes_connues(options, tetes)
    statuts = etat_tetes(options, tetes)
    non_essayees = _noms(tetes_liste, statuts, (T_NON_ESSAYEE,))
    if non_essayees:
        if est_pac:
            res.append(("tetes_non_essayees", "Essayez les unités (menu « Essai des unités ») : %s." % non_essayees))
        elif electrique:
            res.append(("tetes_non_essayees", "Essayez les radiateurs (menu « Essai des radiateurs ») : %s." % non_essayees))
        else:
            res.append(("tetes_non_essayees", "Essayez les têtes (menu « Essai des têtes ») : %s." % non_essayees))
    echouees = _noms(tetes_liste, statuts, (T_ECHOUE,))
    if echouees:
        res.append(("tetes_echouees", "%s à l'essai : refaites l'essai, ou confirmez que vous continuez "
                                      "quand même (case de cet écran) : %s." % (
                                          "Unités qui ont échoué" if est_pac else "Radiateurs échoués" if electrique else "Têtes échoués", echouees)))
    declare = etat_cases(options)
    if "relais_pose" in cases_requises(options) and not declare["relais_pose"]:
        res.append(("relais_pose", "Cochez « relais posé » une fois le relais posé et essayé par une personne "
                                   "compétente."))
    if "relais_radiateurs" in cases_requises(options) and not declare["relais_radiateurs"]:
        res.append(("relais_radiateurs", "Cochez « relais des radiateurs » une fois les relais posés et essayés par une "
                                         "personne compétente (essais de la page Sécurité)."))
    if "programmations_eteintes" in cases_requises(options) and not declare["programmations_eteintes"]:
        res.append(("programmations_eteintes", "Éteignez les programmations de l'application et des télécommandes, puis cochez la case."))
    if "securite_plancher" in cases_requises(options) and not declare["securite_plancher"]:
        res.append(("securite_plancher", "Plancher : cochez la sécurité (départ limité et thermostat de sécurité) "
                                         "une fois vérifiée par une personne compétente."))
    heures = heures_simulation(options, maintenant)
    if heures is None:
        res.append(("simulation_inconnue", "Simulation : on ne sait pas depuis quand elle tourne. Repassez en "
                                           "observation puis à la simulation (« Mode de marche »)."))
    elif heures < SIMULATION_MIN_H:
        reste = SIMULATION_MIN_H - heures
        res.append(("simulation", "Simulation : encore %d h sur %d h. Relisez les décisions du chauffage pendant ce "
                                  "temps." % (int(reste + 0.999), int(SIMULATION_MIN_H))))
    return res


PHRASE_AUTRE_MOTEUR = "Arrêtez l'autre chauffage avant le pilotage réel."


def etat(options, maintenant=None, tetes=None, pilotage_reel=False, zones_sans_grille=None, autre_moteur=False):
    """`{etape, reste_a_faire: [phrases], tetes: {entité: statut}}`.

    `tetes` : têtes actuelles (`tetes_de_entree`) ; `pilotage_reel` : le pilotage réel est en marche (connu du moteur,
    pas des options) ; `zones_sans_grille` : noms des zones dont la semaine n'est pas encore enregistrée (une ligne en plus
    dans « reste à faire », sans rien bloquer) ; `autre_moteur` : un autre moteur de chauffage est en service (la
    simulation reste permise, le pilotage réel non)."""
    options = options or {}
    manques = _manques(options, maintenant, tetes)
    phrases = []
    codes = []
    for code, phrase in manques:
        codes.append(code)
        phrases.append(phrase)
    if zones_sans_grille:
        noms = [str(n) for n in zones_sans_grille]
        phrases.append("Enregistrez la semaine %s dans l'onglet Programme." % (
            "de %s" % noms[0] if len(noms) == 1 else "de %s et %s" % (", ".join(noms[:-1]), noms[-1])))
    if autre_moteur:
        phrases.append(PHRASE_AUTRE_MOTEUR)
    mode_actif = options.get(CLE_MODE) == MODE_ACTIF
    if not mode_actif:
        etape = OBSERVATION
        phrases.insert(0, "Passez à la simulation (« Mode de marche ») : le compte des 3 jours démarre alors.")
    elif not manques and autre_moteur:
        etape = A_COMPLETER                    # tout est prêt, sauf l'arrêt de l'autre moteur
    elif not manques:
        etape = REEL if pilotage_reel else PRET
    elif "simulation" in codes or "simulation_inconnue" in codes:
        etape = SIMULATION
    else:
        etape = A_COMPLETER
    return {"etape": etape, "reste_a_faire": phrases, "tetes": etat_tetes(options, tetes)}


def liste_validee(options, maintenant=None, tetes=None):
    """Vrai si plus rien ne manque (le mode de marche est jugé à part par l'interrupteur)."""
    return not _manques(options, maintenant, tetes)


def appliquer(options, reponses, maintenant=None, tetes=None):
    """Nouvelles options (copie) avec les réponses de la personne : cases déclarées et têtes échouées confirmées.
    `valide_le` est posé seulement si plus rien ne manque."""
    nouvelles = dict(options or {})
    mem = {}
    for c in CASES:
        mem[c] = reponses.get(c) is True
    voulues = reponses.get("tetes_acceptees")
    if voulues is None:
        voulues = tetes_acceptees(options)
    acceptees = []
    for e in voulues:
        if isinstance(e, str) and e and e not in acceptees:
            acceptees.append(e)
    mem["tetes_acceptees"] = acceptees
    nouvelles[CLE_MISE_EN_SERVICE] = mem
    if liste_validee(nouvelles, maintenant, tetes):
        mem["valide_le"] = (maintenant or dt.datetime.now(dt.timezone.utc)).isoformat()
    return nouvelles


def effacer_acceptations(options, entites):
    """Options (copie) sans la confirmation des têtes données (un nouvel essai efface la confirmation)."""
    nouvelles = dict(options or {})
    brut = dict(_brut(options))
    if "tetes_acceptees" in brut:
        gardees = []
        for e in tetes_acceptees(options):
            if e not in entites:
                gardees.append(e)
        brut["tetes_acceptees"] = gardees
        nouvelles[CLE_MISE_EN_SERVICE] = brut
    return nouvelles


def _slug(texte):
    return re.sub(r"[^a-z0-9]+", "_", str(texte).lower()).strip("_") or "tete"


def problemes(options, tetes=None):
    """Réparations « tête échouée à l'essai » (avertissement), une par tête échouée non confirmée.
    Seulement en mode actif (l'essai n'existe qu'en actif). Format de `controles.py`."""
    options = options or {}
    if options.get(CLE_MODE) != MODE_ACTIF:
        return []
    resultats = _resultats(options)
    statuts = etat_tetes(options, tetes)
    res = []
    for t in _tetes_connues(options, tetes):
        if statuts.get(t["entite"]) != T_ECHOUE:
            continue
        r = resultats.get(t["entite"]) or {}
        raison = str(r.get("raison") or "raison inconnue")
        type_ = radiateurs_electriques.type_chauffage(options)
        res.append({"id": PREFIXE_REPARATION_TETE + _slug(t["entite"]),
                    "cle": {"electrique": "tete_echouee_electrique", "pac": "tete_echouee_pac"}.get(type_, "tete_echouee"), "corrigeable": False,
                    "gravite": AVERTISSEMENT, "data": {},
                    "marqueurs": {"schema": schemas.image(schemas.pour_type("essai_tetes", type_)),
                                  "tete": libelle_tete(t), "raison": raison}})
    return res
