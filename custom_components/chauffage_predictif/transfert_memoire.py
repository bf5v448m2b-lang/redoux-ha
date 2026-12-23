"""Import / export de la mémoire (module PUR : aucune importation de HA, aucune entrée-sortie).

Format d'un diagnostic téléchargé : `{"format", "version_diagnostic", "memoire", ...}` (voir `diagnostics.py`) ;
HA l'enveloppe dans `{"home_assistant", "integration_manifest", "data": {...}}` : les deux formes sont acceptées.
Toute validation lève `ErreurImport` avec un message en français, lisible tel quel par la personne."""
import copy
import json
import re

from .moteur import correspondance, runtime

FORMAT_DIAGNOSTIC = "chauffage_predictif.diagnostic"
VERSION_DIAGNOSTIC = 1
NOM_MODELE = correspondance.PREFIXE_INTERNE + "modele"
# Taille maximale acceptée pour un fichier téléversé (octets) : la mémoire réelle pèse quelques centaines de Ko.
TAILLE_MAX_FICHIER = 20 * 1024 * 1024


class ErreurImport(Exception):
    """Le fichier ou la mémoire proposés ne peuvent pas être repris."""


def lire_texte(texte):
    """Texte JSON d'un fichier téléversé -> dictionnaire ; fichier vide, tronqué ou autre chose -> ErreurImport."""
    if not isinstance(texte, str) or texte.strip() == "":
        raise ErreurImport("Le fichier est vide.")
    try:
        contenu = json.loads(texte)
    except ValueError:
        raise ErreurImport("Le fichier est illisible ou incomplet (peut-être tronqué). Téléchargez de nouveau le "
                           "diagnostic et recommencez.")
    if not isinstance(contenu, dict):
        raise ErreurImport("Ce fichier n'est pas un diagnostic du chauffage prédictif.")
    return contenu


def extraire_memoire(contenu):
    """Mémoire contenue dans un diagnostic (enveloppé ou non) ; vérifie le format et la version du diagnostic."""
    donnees = contenu.get("data") if isinstance(contenu.get("data"), dict) else contenu
    if donnees.get("format") != FORMAT_DIAGNOSTIC:
        raise ErreurImport("Ce fichier n'est pas un diagnostic du chauffage prédictif.")
    if donnees.get("version_diagnostic") != VERSION_DIAGNOSTIC:
        raise ErreurImport("Ce diagnostic vient d'une autre version de l'intégration (format %s, attendu %s) : "
                           "il ne peut pas être repris." % (donnees.get("version_diagnostic"), VERSION_DIAGNOSTIC))
    memoire = donnees.get("memoire")
    if not isinstance(memoire, dict) or len(memoire.get("cles") or {}) + len(memoire.get("reglages") or {}) == 0:
        raise ErreurImport("Ce diagnostic ne contient pas de mémoire à reprendre.")
    return copy.deepcopy(memoire)


def valider_memoire(memoire):
    """Contrôle de structure : le runtime la recharge dans un bus jetable (version, noms connus, dates)."""
    if not isinstance(memoire, dict) or not isinstance(memoire.get("cles"), dict) \
            or not isinstance(memoire.get("reglages"), dict):
        raise ErreurImport("La mémoire du fichier n'a pas le format attendu.")
    try:
        runtime.Bus().restaurer(memoire)
    except (ValueError, KeyError, TypeError, NameError, correspondance.NomInconnu) as erreur:
        raise ErreurImport("La mémoire du fichier est incompatible avec cette version (%s)." % erreur)
    return memoire


def pieces_de_la_memoire(memoire):
    modele = (memoire.get("cles") or {}).get(NOM_MODELE)
    zones = ((modele or {}).get("a") or {}).get("zones")
    return sorted(zones.keys()) if isinstance(zones, dict) else []


AUCUNE = "__aucune__"        # choix « Ne pas reprendre » d'une pièce de la mémoire
_ENTITE = re.compile(r"^[a-z_]+\.[A-Za-z0-9_]+$")


def pieces_a_rapprocher(memoire, pieces_connues):
    """(inconnues, libres) : pièces de la mémoire sans équivalent dans la configuration (clé différente), et pièces
    configurées sans mémoire (clé absente de la mémoire). Les clés identiques s'associent d'elles-mêmes."""
    dans_memoire = pieces_de_la_memoire(memoire)
    inconnues = []
    for cle in dans_memoire:
        if cle not in pieces_connues:
            inconnues.append(cle)
    libres = []
    for cle in sorted(pieces_connues):
        if cle not in dans_memoire:
            libres.append(cle)
    return inconnues, libres


def renommer_pieces(memoire, correspondances):
    """Copie de la mémoire où la clé de pièce `ancienne` devient `nouvelle` (`correspondances` : {ancienne: nouvelle}).

    La clé est remplacée partout où elle apparaît : clés de dictionnaires (zones, vannes, bilans, `tolerance_<clé>`,
    `avance_<clé>_<date>`…), valeurs qui sont la clé (`"zone": ...`), textes du journal (`<clé> : cycle appris`) et
    boutons de piles (`input_button.piles_<clé>`). Jamais dans un nom d'entité (`cover.exemple`) ni un horodatage. La clé
    n'est reconnue qu'entière (ni lettre ni chiffre autour) et la plus longue d'abord (`chambre_1` avant `chambre`).
    Une pièce configurée ne reçoit qu'une mémoire, et jamais une qui en a déjà : sinon ErreurImport."""
    anciennes = pieces_de_la_memoire(memoire)
    cibles = {}
    for ancienne, nouvelle in correspondances.items():
        if not nouvelle or nouvelle == ancienne:
            continue
        if nouvelle in cibles.values():
            raise ErreurImport("Une pièce ne peut recevoir que la mémoire d'une seule pièce.")
        if nouvelle in anciennes:
            raise ErreurImport("La pièce « %s » a déjà sa propre mémoire." % nouvelle)
        cibles[ancienne] = nouvelle
    if not cibles:
        return copy.deepcopy(memoire)
    connues = sorted(set(anciennes) | set(cibles), key=len, reverse=True)
    motif = re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(re.escape(c) for c in connues) + r")(?![A-Za-z0-9])")

    def texte(valeur):
        return motif.sub(lambda m: cibles.get(m.group(0), m.group(0)), valeur)

    def nom(valeur):
        if valeur.startswith(correspondance.PREFIXE_BOUTON_PILE):
            tete = correspondance.PREFIXE_BOUTON_PILE
            return tete + texte(valeur[len(tete):])
        if _ENTITE.match(valeur):
            return valeur
        return texte(valeur)

    def parcourir(noeud):
        if isinstance(noeud, dict):
            sortie = {}
            for cle, valeur in noeud.items():
                nouvelle = nom(cle) if isinstance(cle, str) else cle
                if nouvelle != cle and nouvelle in noeud:
                    nouvelle = cle           # la clé renommée existe déjà dans ce dictionnaire : aucune donnée n'est écrasée
                sortie[nouvelle] = parcourir(valeur)
            return sortie
        if isinstance(noeud, list):
            res = []
            for element in noeud:
                res.append(parcourir(element))
            return res
        if isinstance(noeud, str):
            return nom(noeud)
        return noeud
    resultat = {}
    for cle, valeur in memoire.items():
        if cle in ("cles", "reglages") and isinstance(valeur, dict):
            final = {}
            for nom_etat, etat in valeur.items():           # noms d'états du moteur intacts ; boutons de piles renommés
                final[nom(nom_etat)] = parcourir(etat)
            resultat[cle] = final
        else:
            resultat[cle] = copy.deepcopy(valeur)
    return resultat


# ------------------------------------------------------------------ appareils du suivi des piles
#
# L'ancien moteur et l'intégration n'écrivent pas les clés d'appareils de la même façon : `tete_salon`, `tete_sdb`,
# `thermometre_sejour` d'un côté ; `tete_<pièce>_<rang>` et `thermometre_<pièce>` de l'autre. La mémoire du suivi des piles
# ne garde que ces clés et des libellés : jamais l'identifiant d'entité de l'appareil.
# Le rapprochement se fait donc par pièce et par rang, puis par nom ; la personne le confirme à l'écran de reprise.
NOM_PILES = correspondance.PREFIXE_INTERNE + "piles_memoire"
_SANS_VALEUR = ("tete", "thermometre", "thermostat", "capteur", "de", "du", "la", "le", "des")


def _memoire_piles(memoire):
    etat = (memoire.get("cles") or {}).get(NOM_PILES)
    attributs = (etat or {}).get("a") if isinstance(etat, dict) else None
    return attributs if isinstance(attributs, dict) else {}


def appareils_de_la_memoire(memoire):
    """Clés des appareils suivis dans la mémoire des piles (triées)."""
    appareils = _memoire_piles(memoire).get("appareils")
    return sorted(appareils.keys()) if isinstance(appareils, dict) else []


def libelles_appareils(memoire):
    """{clé d'appareil: libellé} lus dans les vies de pile de la mémoire (« Tête séjour ») ; vide si aucun."""
    res = {}
    for vie in _memoire_piles(memoire).get("vies") or []:
        if isinstance(vie, dict) and vie.get("appareil") and vie.get("libelle"):
            res[vie["appareil"]] = str(vie["libelle"])
    return res


def appareils_a_rapprocher(memoire, appareils_connus):
    """(inconnus, libres) : appareils de la mémoire sans équivalent dans la configuration, et appareils configurés sans
    mémoire. `appareils_connus` : {clé: libellé} de la fiche. Les clés identiques s'associent d'elles-mêmes."""
    anciens = appareils_de_la_memoire(memoire)
    inconnus = [c for c in anciens if c not in appareils_connus]
    libres = [c for c in sorted(appareils_connus) if c not in anciens]
    return inconnus, libres


def _mots(texte):
    import unicodedata
    decompose = unicodedata.normalize("NFKD", str(texte or ""))
    simple = "".join(c for c in decompose if not unicodedata.combining(c)).lower()
    return [m for m in re.split(r"[^a-z0-9]+", simple) if m]


def _mots_de_piece(cle_ou_libelle):
    """Mots qui désignent la pièce dans une clé d'appareil ou un libellé (sans « tête », « thermomètre », ni rang)."""
    mots = [m for m in _mots(cle_ou_libelle) if m not in _SANS_VALEUR]
    while mots and mots[-1].isdigit():
        mots.pop()
    return mots


def _rang(cle):
    m = re.search(r"_(\d+)$", cle)
    return int(m.group(1)) if m else 1


def _score(ancien, libelle_ancien, nouveau, libelle_nouveau):
    """Proximité de deux appareils de même genre : 3 = même pièce, 2 = l'un contient l'autre ou abréviation, 1 = les
    libellés se recoupent, 0 = rien en commun."""
    a, n = _mots_de_piece(ancien), _mots_de_piece(nouveau)
    if a and a == n:
        return 3
    if a and n and (set(a) <= set(n) or set(n) <= set(a) or "".join(m[0] for m in n) in a or "".join(m[0] for m in a) in n):
        return 2
    la, ln = set(_mots_de_piece(libelle_ancien)), set(_mots_de_piece(libelle_nouveau))
    if la and ln and (la <= ln or ln <= la):
        return 1
    return 0


def proposer_appareils(memoire, appareils_connus, inconnus=None, libres=None):
    """{ancienne clé: clé configurée ou None} proposé pour chaque appareil de la mémoire sans équivalent.

    Un appareil de la mémoire ne reçoit qu'un appareil configuré et inversement ; un thermomètre ne va qu'à un thermomètre,
    une tête qu'à une tête. À proximité égale, le rang (ordre de la configuration) départage. Sans proximité : None."""
    if inconnus is None or libres is None:
        inconnus, libres = appareils_a_rapprocher(memoire, appareils_connus)
    libelles = libelles_appareils(memoire)
    paires = []
    for i, ancien in enumerate(inconnus):
        for j, nouveau in enumerate(libres):
            if ancien.split("_")[0] != nouveau.split("_")[0]:
                continue
            score = _score(ancien, libelles.get(ancien), nouveau, appareils_connus.get(nouveau))
            if score > 0:
                paires.append((-score, _rang(nouveau), i, j, ancien, nouveau))
    paires.sort()
    res = dict((ancien, None) for ancien in inconnus)
    pris = set()
    for _s, _r, _i, _j, ancien, nouveau in paires:
        if res[ancien] is None and nouveau not in pris:
            res[ancien] = nouveau
            pris.add(nouveau)
    return res


def phrases_appareils(choix, libelles_anciens, appareils_connus):
    """Une phrase par appareil rapproché (`choix` : {ancienne clé: clé configurée ou None}) pour le résumé."""
    res = []
    for ancien in sorted(choix):
        nom_ancien = libelles_anciens.get(ancien) or ancien.replace("_", " ")
        nouveau = choix[ancien]
        if nouveau:
            res.append("Suivi des piles de « %s » repris pour : %s" % (nom_ancien, appareils_connus.get(nouveau) or nouveau))
        else:
            res.append("Suivi des piles de « %s » : non repris" % nom_ancien)
    return res


def renommer_appareils(memoire, correspondances):
    """Copie de la mémoire où la clé d'appareil `ancienne` du suivi des piles devient `nouvelle`
    (`correspondances` : {ancienne: nouvelle}). Sont repris sous la nouvelle clé : le suivi de l'appareil (pose, signal de
    référence, compteurs), ses vies de pile passées (durées de vie apprises), son bouton « pile changée » et les
    mentions dans l'annulation et la dernière remise à zéro. Rien n'est inventé ni supprimé.
    Une clé configurée ne reçoit qu'un appareil, et jamais un qui a déjà sa mémoire : sinon ErreurImport."""
    anciens = appareils_de_la_memoire(memoire)
    cibles = {}
    for ancienne, nouvelle in correspondances.items():
        if not nouvelle or nouvelle == ancienne or ancienne not in anciens:
            continue
        if nouvelle in cibles.values():
            raise ErreurImport("Un appareil ne peut recevoir que la mémoire d'un seul appareil.")
        if nouvelle in anciens:
            raise ErreurImport("L'appareil « %s » a déjà sa propre mémoire." % nouvelle)
        cibles[ancienne] = nouvelle
    resultat = copy.deepcopy(memoire)
    if not cibles:
        return resultat
    etat = resultat["cles"][NOM_PILES]
    attributs = etat["a"]
    attributs["appareils"] = dict((cibles.get(k, k), v) for k, v in attributs["appareils"].items())
    for vie in attributs.get("vies") or []:
        if not isinstance(vie, dict) or vie.get("appareil") not in cibles:
            continue
        ancienne = vie["appareil"]
        nouvelle = cibles[ancienne]
        vie["appareil"] = nouvelle
        if isinstance(vie.get("id"), str) and vie["id"].startswith(ancienne + "_"):
            vie["id"] = nouvelle + vie["id"][len(ancienne):]
    for cle in ("annulation", "derniere_reinitialisation"):
        bloc = attributs.get(cle)
        if isinstance(bloc, dict) and bloc.get("appareil") in cibles:
            bloc["appareil"] = cibles[bloc["appareil"]]
    if attributs.get("alerte_active") in cibles:
        attributs["alerte_active"] = cibles[attributs["alerte_active"]]
    boutons = resultat.get("reglages")
    if isinstance(boutons, dict):
        resultat["reglages"] = dict(
            (correspondance.PREFIXE_BOUTON_PILE + cibles[k[len(correspondance.PREFIXE_BOUTON_PILE):]]
             if k.startswith(correspondance.PREFIXE_BOUTON_PILE)
             and k[len(correspondance.PREFIXE_BOUTON_PILE):] in cibles else k, v) for k, v in boutons.items())
    return resultat


def resume(memoire, pieces_connues, rapprochements=None, lignes_appareils=None):
    """Résumé affiché avant confirmation. `pieces_connues` : {clé de pièce: nom} de la configuration.
    `rapprochements` : {clé dans l'ancienne mémoire: clé configurée ou None} choisis à l'écran « Pièces à rapprocher »
    (la mémoire est alors déjà renommée) ; listés dans le texte. `lignes_appareils` : phrases du rapprochement des appareils
    du suivi des piles (voir `phrases_appareils`), ajoutées telles quelles.

    Renvoie `{"texte", "bloquant"}` ; `bloquant` (message) si la mémoire ne correspond à aucune pièce configurée."""
    dans_memoire = pieces_de_la_memoire(memoire)
    communes = []
    absentes = []
    for cle in dans_memoire:
        if cle in pieces_connues:
            communes.append(pieces_connues[cle])
        elif cle in (rapprochements or {}):
            continue                                          # déjà dit par la ligne du rapprochement
        else:
            absentes.append(str(cle))
    lignes = ["Enregistrée le : %s" % (memoire.get("enregistre_le") or "date inconnue"),
              "Pièces apprises reconnues : %s" % (", ".join(communes) if communes else "aucune"),
              "Éléments repris : %d états, %d réglages" % (len(memoire.get("cles") or {}),
                                                           len(memoire.get("reglages") or {}))]
    for ancienne, nouvelle in sorted((rapprochements or {}).items()):
        if nouvelle:
            lignes.append("Mémoire de « %s » reprise pour : %s" % (ancienne, pieces_connues.get(nouvelle, nouvelle)))
        else:
            lignes.append("Mémoire de « %s » : non reprise" % ancienne)
    lignes += list(lignes_appareils or [])
    if absentes:
        lignes.append("Pièces de la mémoire absentes de votre configuration (ignorées) : %s" % ", ".join(absentes))
    bloquant = None
    if dans_memoire and not communes:
        bloquant = ("Aucune pièce de cette mémoire ne correspond à votre configuration : ce fichier vient "
                    "probablement d'une autre maison.")
    return {"texte": "\n".join(lignes), "bloquant": bloquant}


NOM_DALLE_MEMOIRE = correspondance.PREFIXE_INTERNE + "modele_dalle_memoire"


def repartir_compte_jours(memoire):
    """Copie de la mémoire reprise de l'ancien moteur où le compte des jours d'apprentissage du modèle air + émetteur repart
    de zéro : la prise de main (7 jours d'apprentissage) ne doit pas devenir possible dès la reprise.

    L'ancien moteur comptait des jours d'absence ; l'intégration compte les jours d'apprentissage, et, si la liste manque,
    la calcule depuis la date de mise en route du module (très ancienne dans une mémoire reprise). Une liste vide est donc
    posée ; le moteur y ajoute le jour de la reprise puis chaque jour sans mesure perturbée. Le reste de la mémoire de
    l'émetteur (dont cette date de mise en route, qui sert à autre chose) est repris tel quel."""
    resultat = copy.deepcopy(memoire)
    etat = (resultat.get("cles") or {}).get(NOM_DALLE_MEMOIRE)
    if isinstance(etat, dict):
        if not isinstance(etat.get("a"), dict):
            etat["a"] = {}
        etat["a"]["jours_apprentissage"] = []
    return resultat


def memoire_depuis_etats(etats, persistees, maintenant_iso):
    """Mémoire (format du Store) construite en LECTURE SEULE depuis les états d'un moteur pyscript présent.

    `etats` : {nom: {"etat": texte, "attributs": dict, "maj": iso ou None}} (états lus dans HA) ;
    `persistees` : noms internes que le moteur de l'intégration persiste. Les états absents, « unavailable » ou
    « unknown » sont laissés de côté, sans rien inventer."""
    cles = {}
    reglages = {}
    for nom in sorted(etats):
        e = etats[nom]
        if e.get("etat") in (None, "unavailable", "unknown"):
            continue
        entree = {"v": str(e["etat"]), "a": copy.deepcopy(e.get("attributs") or {}), "maj": e.get("maj") or maintenant_iso}
        genre = correspondance.cible(nom)[0]
        if genre == correspondance.INTERNE and nom in persistees:
            cles[nom] = entree
        elif genre == correspondance.PROPRE:
            reglages[nom] = entree
    return {"version_moteur": runtime.VERSION_PERSISTANCE, "cles": cles, "reglages": reglages,
            "enregistre_le": maintenant_iso}


def noms_a_lire_pyscript(persistees, noms_boutons_piles):
    """Noms des états à lire dans HA pour la reprise : états persistés, réglages, boutons de piles."""
    noms = list(persistees)
    for nom in correspondance.PROPRES:
        noms.append(nom)
    for nom in noms_boutons_piles:
        noms.append(nom)
    return noms
