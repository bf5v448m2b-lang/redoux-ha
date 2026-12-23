"""Contexte commun du suivi automatique : chemins, paramètres du suivi, fiche, accès à HA, notification.

Tous les chemins sont relatifs au dépôt (dossier parent de `suivi/`). Le suivi ne commande jamais le chauffage : les
seules écritures vers HA sont la notification et le signe de vie (service `chauffage_predictif.signaler_suivi`).
Lecture de l'intégration : service `chauffage_predictif.lire_etat` (états internes complets) et capteur
`sensor.chauffage_predictif_etat` (historique) ; la configuration (pièces, appareils) vient des diagnostics de
l'intégration, jamais d'un fichier à éditer à la main.

Paramètres (fichiers du dossier `local/`, écrits par `python3 suivi/contexte.py initialiser`) :
- `local/installation.json` : {"date": "AAAAMMJJ"}  date d'installation (début de la période suivie) ;
- `local/suivi.json`        : {"heure": 20, "fin": "AAAAMMJJ"}  heure du contrôle quotidien et dernier jour du suivi
                              (installation + 30 jours).

Usage en ligne de commande (utilisé par les scripts shell) :
    python3 suivi/contexte.py prochain           secondes avant le prochain contrôle
    python3 suivi/contexte.py termine            code 0 si le suivi est terminé, 1 sinon
    python3 suivi/contexte.py battement ETAT     signale l'état du suivi à l'intégration (en_cours, ok, erreur, termine)
    python3 suivi/contexte.py initialiser        écrit les deux fichiers s'ils n'existent pas
    python3 suivi/contexte.py parametres         affiche les paramètres lus
"""
import datetime as dt
import json
import os
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RACINE, "outils"))
sys.path.insert(0, os.path.join(RACINE, "custom_components", "chauffage_predictif", "moteur"))
import ha_api  # noqa: E402

LOCAL = os.environ.get("SUIVI_LOCAL") or os.path.join(RACINE, "local")   # SUIVI_LOCAL : dossier de substitution (bancs)
FICHIER_INSTALLATION = os.path.join(LOCAL, "installation.json")
FICHIER_SUIVI = os.path.join(LOCAL, "suivi.json")
FICHIER_DIAGNOSTIC = os.path.join(LOCAL, "DIAGNOSTIC.md")

HEURE_DEFAUT = 20            # heure du contrôle quotidien (0-23)
DUREE_SUIVI_JOURS = 30       # durée du suivi à partir de l'installation
ENTITE_ETAT = "sensor.chauffage_predictif_etat"     # historique du régulateur (attributs complets)
ID_NOTIFICATION = "chauffage_suivi"


class ErreurSuivi(Exception):
    """Erreur du suivi (message en français, sans jeton)."""


# ------------------------------------------------------------------ paramètres

def lire_json(chemin):
    """Dictionnaire du fichier JSON, ou {} s'il est absent ou illisible."""
    try:
        with open(chemin, encoding="utf-8") as f:
            brut = json.load(f)
    except (OSError, ValueError):
        return {}
    return brut if isinstance(brut, dict) else {}


def lire_date(texte):
    """Date d'un texte « AAAAMMJJ », ou None."""
    chiffres = "".join(c for c in str(texte or "") if c.isdigit())
    if len(chiffres) != 8:
        return None
    try:
        return dt.date(int(chiffres[:4]), int(chiffres[4:6]), int(chiffres[6:]))
    except ValueError:
        return None


def parametres(dossier_local=None):
    """{"heure": int, "fin": date ou None, "installation": date ou None}.

    La fin vient de `suivi.json` ; à défaut, installation + 30 jours ; à défaut, None (suivi sans fin connue)."""
    dossier = LOCAL if dossier_local is None else dossier_local
    install = lire_date(lire_json(os.path.join(dossier, "installation.json")).get("date"))
    suivi = lire_json(os.path.join(dossier, "suivi.json"))
    heure = suivi.get("heure")
    if not isinstance(heure, int) or isinstance(heure, bool) or not 0 <= heure <= 23:
        heure = HEURE_DEFAUT
    fin = lire_date(suivi.get("fin"))
    if fin is None and install is not None:
        fin = install + dt.timedelta(days=DUREE_SUIVI_JOURS)
    return {"heure": heure, "fin": fin, "installation": install}


def initialiser(aujourdhui=None, heure=HEURE_DEFAUT, dossier_local=None):
    """Écrit `installation.json` et `suivi.json` s'ils n'existent pas. Renvoie la liste des fichiers écrits."""
    dossier = LOCAL if dossier_local is None else dossier_local
    aujourdhui = aujourdhui or dt.date.today()
    os.makedirs(dossier, exist_ok=True)
    ecrits = []
    f_install = os.path.join(dossier, "installation.json")
    if not os.path.exists(f_install):
        with open(f_install, "w", encoding="utf-8") as f:
            json.dump({"date": aujourdhui.strftime("%Y%m%d")}, f)
        ecrits.append(f_install)
    f_suivi = os.path.join(dossier, "suivi.json")
    if not os.path.exists(f_suivi):
        install = lire_date(lire_json(f_install).get("date")) or aujourdhui
        fin = install + dt.timedelta(days=DUREE_SUIVI_JOURS)
        with open(f_suivi, "w", encoding="utf-8") as f:
            json.dump({"heure": heure, "fin": fin.strftime("%Y%m%d")}, f)
        ecrits.append(f_suivi)
    return ecrits


def secondes_avant_prochain(maintenant, heure):
    """Secondes jusqu'à la prochaine échéance (heure pile strictement après `maintenant`)."""
    echeance = maintenant.replace(hour=heure, minute=0, second=0, microsecond=0)
    if echeance <= maintenant:
        echeance = echeance + dt.timedelta(days=1)
    return int((echeance - maintenant).total_seconds())


def est_dernier_controle(maintenant, fin):
    """Vrai si le contrôle d'aujourd'hui est le dernier (jour de fin atteint) : il écrit le diagnostic."""
    return fin is not None and maintenant.date() >= fin


def suivi_termine(maintenant, fin, diagnostic_ecrit):
    """Vrai si le jour de fin est atteint ET le diagnostic écrit (sinon le contrôle suivant rattrape un jour manqué)."""
    return fin is not None and maintenant.date() >= fin and bool(diagnostic_ecrit)


# ------------------------------------------------------------------ fiche et accès à HA

MASQUE = "**REDACTED**"      # valeur des champs masqués dans les diagnostics de l'intégration


def _config_modele():
    """Module pur `config_modele` chargé par son fichier (sans exécuter l'initialisation de l'intégration, qui exige HA)."""
    import importlib.util
    chemin = os.path.join(RACINE, "custom_components", "chauffage_predictif", "config_modele.py")
    spec = importlib.util.spec_from_file_location("suivi_config_modele", chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fiche_brute_depuis_diagnostic(diag):
    """Fiche brute (format de la fiche de l'intégration) reconstruite depuis un diagnostic de l'intégration.

    Accepte la réponse complète de HA (le diagnostic est sous `data`) ou le diagnostic seul. Les champs masqués par
    les diagnostics sont neutralisés : services de notification (liste vide, voir `SUIVI_NOTIFY`) et adresse de la
    minuterie du relais (texte neutre, le suivi n'en fait aucun usage). Lève ErreurSuivi si le diagnostic est inutilisable."""
    import copy
    config_modele = _config_modele()
    if isinstance(diag, dict) and isinstance(diag.get("data"), dict) and "configuration" in diag["data"]:
        diag = diag["data"]
    conf = diag.get("configuration") if isinstance(diag, dict) else None
    if not isinstance(conf, dict):
        raise ErreurSuivi("Diagnostic de l'intégration illisible (section « configuration » absente).")
    sous = []
    for s in conf.get("sous_entrees") or []:
        sous.append({"subentry_type": s.get("type"), "title": s.get("titre"), "data": copy.deepcopy(s.get("data") or {})})
    brut = config_modele.entree_vers_fiche(conf.get("data") or {}, copy.deepcopy(conf.get("options") or {}), sous)
    notif = brut.get("notifications")
    if isinstance(notif, dict) and notif.get("services") == MASQUE:
        notif["services"] = []
    minuterie = (brut.get("chaudiere") or {}).get("minuterie_interne") if isinstance(brut.get("chaudiere"), dict) else None
    if isinstance(minuterie, dict) and minuterie.get("ieee") == MASQUE:
        minuterie["ieee"] = "masque"
    return brut


def diagnostic_depuis_ha(client):
    """Diagnostic de l'intégration lu par l'API de HA (lecture seule, droits d'administrateur)."""
    entrees = client.get("/api/config/config_entries/entry?domain=chauffage_predictif")
    if not isinstance(entrees, list) or not entrees:
        raise ErreurSuivi("L'intégration « Chauffage prédictif » n'est pas installée ou pas configurée dans cette maison.")
    return client.get("/api/diagnostics/config_entry/" + str(entrees[0].get("entry_id")))


def charger_fiche(chemin=None, client=None):
    """Fiche validée de la maison ; lève ErreurSuivi (message clair) si indisponible ou invalide.

    Source, dans l'ordre : `chemin` (ou variable `SUIVI_FICHE`) = fichier de diagnostic téléchargé (JSON) ou fiche
    exportée (YAML), pour un usage hors ligne ou les bancs ; sinon les diagnostics de l'intégration lus dans HA."""
    import chauffage_fiche
    chemin = chemin or os.environ.get("SUIVI_FICHE")
    if chemin:
        try:
            with open(chemin, encoding="utf-8") as f:
                texte = f.read()
        except OSError:
            raise ErreurSuivi("Fichier de configuration introuvable : %s" % chemin)
        try:
            if chemin.lower().endswith(".json"):
                brut = json.loads(texte)
            else:
                import yaml
                brut = yaml.safe_load(texte)
        except Exception:
            raise ErreurSuivi("Le fichier %s n'est pas lisible (JSON ou YAML attendu)." % chemin)
    else:
        try:
            brut = diagnostic_depuis_ha(client or client_ha())
        except ha_api.ErreurHA as e:
            raise ErreurSuivi("Configuration de l'intégration illisible : %s" % e)
    if isinstance(brut, dict) and ("configuration" in brut or isinstance(brut.get("data"), dict) and "configuration" in brut["data"]):
        brut = fiche_brute_depuis_diagnostic(brut)
    fiche, erreurs = chauffage_fiche.charger(brut)
    if erreurs:
        raise ErreurSuivi("Configuration invalide : " + " ".join(erreurs))
    return fiche


def client_ha(delai=None):
    """Client HA (HA_URL + HA_TOKEN, sinon SUPERVISOR_TOKEN) ; ErreurHA si aucun accès. `delai` : secondes par requête."""
    url, jeton, _mode = ha_api._lire_environnement(os.environ)
    if delai is None:
        return ha_api.ClientHA(url, jeton)
    return ha_api.ClientHA(url, jeton, delai=delai)


def services_notification(fiche):
    """Services de notification : variable `SUIVI_NOTIFY` (noms séparés par des virgules, sans « notify. »), sinon
    ceux de la configuration (masqués par les diagnostics : liste vide dans ce cas)."""
    import chauffage_fiche
    voulus = []
    for nom in (os.environ.get("SUIVI_NOTIFY") or "").split(","):
        nom = nom.strip()
        if nom.startswith("notify."):
            nom = nom[len("notify."):]
        if nom:
            voulus.append(nom)
    if voulus or fiche is None:
        return voulus
    return chauffage_fiche.services_notification(fiche)


def notifier(titre, message, client=None, fiche=None):
    """Envoie une notification à chaque service voulu ; sans service (ou en cas d'échec), notification
    persistante de HA (identifiant fixe : la dernière remplace la précédente). Renvoie le nombre d'envois réussis."""
    client = client or client_ha()
    if fiche is None and not os.environ.get("SUIVI_NOTIFY"):
        try:
            fiche = charger_fiche(client=client)
        except ErreurSuivi:
            fiche = None
    envoyes = 0
    for service in services_notification(fiche):
        try:
            client.post("/api/services/notify/" + service, {"title": titre, "message": message})
            envoyes += 1
        except ha_api.ErreurHA:
            pass
    if envoyes == 0:
        client.post("/api/services/persistent_notification/create",
                    {"title": titre, "message": message, "notification_id": ID_NOTIFICATION})
        envoyes = 1
    return envoyes


def battement(etat, client=None, maintenant=None):
    """Signale l'état du suivi à l'intégration (en_cours, ok, erreur, termine ; lu par le garde-fou). Ne lève jamais."""
    try:
        client = client or client_ha()
        client.post("/api/services/chauffage_predictif/signaler_suivi", {"etat": etat})
        return True
    except Exception:
        return False


_CACHE_MOTEUR = {}


def etat_moteur(client=None, rafraichir=False):
    """Réponse complète de `chauffage_predictif.lire_etat` (une lecture par processus, sauf `rafraichir`)."""
    client = client or client_ha()
    if rafraichir or "reponse" not in _CACHE_MOTEUR:
        _CACHE_MOTEUR["reponse"] = client.etat_moteur()
    return _CACHE_MOTEUR["reponse"]


def etat_interne(nom, client=None):
    """{"state", "attributes"} d'un état interne du moteur (nom court : « regulateur », « gaz », « modele »…), ou None."""
    try:
        return ha_api.etat_interne(etat_moteur(client), nom)
    except ha_api.ErreurHA:
        return None


def reglage(nom, client=None):
    """Valeur (texte) d'un réglage de l'utilisateur lu par `lire_etat` (nom du moteur, ex. « input_number.chauffage_confort »)."""
    try:
        return (etat_moteur(client).get("reglages") or {}).get(nom)
    except ha_api.ErreurHA:
        return None


# ------------------------------------------------------------------ ligne de commande

def main(argv):
    commande = argv[1] if len(argv) > 1 else ""
    maintenant = dt.datetime.now().astimezone()
    p = parametres()
    if commande == "prochain":
        print(secondes_avant_prochain(maintenant, p["heure"]))
        return 0
    if commande == "termine":
        return 0 if suivi_termine(maintenant, p["fin"], os.path.exists(FICHIER_DIAGNOSTIC)) else 1
    if commande == "battement":
        return 0 if battement(argv[2] if len(argv) > 2 else "ok") else 1
    if commande == "initialiser":
        heure = HEURE_DEFAUT
        if len(argv) > 2 and argv[2].isdigit() and 0 <= int(argv[2]) <= 23:
            heure = int(argv[2])
        ecrits = initialiser(heure=heure)
        print("écrits : " + (", ".join(ecrits) if ecrits else "rien (les fichiers existent déjà)"))
        return 0
    if commande == "parametres":
        print("heure du contrôle : %s h | fin : %s | installation : %s" % (p["heure"], p["fin"], p["installation"]))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
