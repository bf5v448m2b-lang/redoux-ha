"""Accès à Home Assistant depuis l'extérieur (suivi, diagnostic, aide au dépannage ; volet Claude facultatif).

Un seul module pour tous les outils. Choix de l'accès, dans l'ordre :
1. `HA_URL` et `HA_TOKEN` définis : ce serveur et ce jeton (PC, HA Container/Core, jeton longue durée créé dans le
   profil de l'utilisateur de HA) ;
2. sinon `SUPERVISOR_TOKEN` défini : HAOS avec un module complémentaire (adresse `http://supervisor/core`) ;
3. sinon erreur claire.
Le jeton n'est jamais affiché ni écrit : il n'apparaît ni dans les messages d'erreur ni dans `repr(client)`.
Lecture de l'intégration : `etat_moteur()` (service `chauffage_predictif.lire_etat`) et `etat_interne(reponse, nom)`.
"""
import asyncio
import json
import os
import urllib.error
import urllib.request

ADRESSE_SUPERVISEUR = "http://supervisor/core"
DELAI_DEFAUT_S = 30
SERVICE_LIRE_ETAT = "/api/services/chauffage_predictif/lire_etat?return_response"


class ErreurHA(Exception):
    """Erreur d'accès à HA (message en français, sans jeton)."""


def _lire_environnement(env):
    """Renvoie (adresse, jeton, mode) selon l'environnement ; lève ErreurHA si rien n'est défini."""
    url = (env.get("HA_URL") or "").strip()
    jeton = (env.get("HA_TOKEN") or "").strip()
    if url and jeton:
        return url.rstrip("/"), jeton, "url"
    if url or jeton:
        raise ErreurHA("HA_URL et HA_TOKEN doivent être définis ensemble (il en manque un).")
    jeton = (env.get("SUPERVISOR_TOKEN") or "").strip()
    if jeton:
        return ADRESSE_SUPERVISEUR, jeton, "haos"
    raise ErreurHA("Aucun accès à Home Assistant : définir HA_URL et HA_TOKEN (jeton longue durée), "
                   "ou lancer l'outil depuis un module complémentaire de HAOS (SUPERVISOR_TOKEN).")


class ClientHA:
    """Client minimal de l'API REST et du websocket de HA."""

    def __init__(self, url, jeton, delai=DELAI_DEFAUT_S):
        self._url = url.rstrip("/")
        self._jeton = jeton
        self._delai = delai

    def __repr__(self):
        return "ClientHA(url=%r, jeton=<masqué>)" % self._url

    @classmethod
    def depuis_environnement(cls, env=None):
        url, jeton, _mode = _lire_environnement(os.environ if env is None else env)
        return cls(url, jeton)

    def _requete(self, methode, chemin, donnees=None):
        if not chemin.startswith("/"):
            chemin = "/" + chemin
        corps = None
        entetes = {"Authorization": "Bearer " + self._jeton}
        if donnees is not None:
            corps = json.dumps(donnees).encode("utf-8")
            entetes["Content-Type"] = "application/json"
        req = urllib.request.Request(self._url + chemin, data=corps, headers=entetes, method=methode)
        try:
            with urllib.request.urlopen(req, timeout=self._delai) as rep:
                brut = rep.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            raise ErreurHA("HA a répondu %s à %s %s." % (e.code, methode, chemin))
        except (urllib.error.URLError, OSError) as e:
            raise ErreurHA("HA est injoignable (%s %s) : %s" % (methode, chemin, type(e).__name__))
        if not brut:
            return None
        try:
            return json.loads(brut)
        except ValueError:
            return brut

    def get(self, chemin):
        """GET d'un chemin de l'API (ex. « /api/states »)."""
        return self._requete("GET", chemin)

    def post(self, chemin, donnees=None):
        """POST d'un chemin de l'API (ex. « /api/services/chauffage_predictif/signaler_suivi »)."""
        return self._requete("POST", chemin, donnees if donnees is not None else {})

    def etats(self):
        """Liste de tous les états (`/api/states`)."""
        return self.get("/api/states") or []

    def etat(self, entite):
        """État d'une entité, ou None si elle n'existe pas."""
        try:
            return self.get("/api/states/" + entite)
        except ErreurHA as e:
            if "404" in str(e):
                return None
            raise

    def services(self):
        """Liste des services (`/api/services`) : [{domain, services: {nom: ...}}]."""
        return self.get("/api/services") or []

    def appeler_service(self, domaine, service, donnees=None):
        """Appelle un service (écriture : le suivi ne s'en sert que pour la notification et le signe de vie)."""
        return self.post("/api/services/%s/%s" % (domaine, service), donnees)

    def etat_moteur(self, nom=None):
        """Réponse du service `chauffage_predictif.lire_etat` (lecture seule : états internes et réglages, clé par clé).

        Sans `nom` : la réponse complète (`mode`, `cles`, `reglages`…). Avec un nom court (« regulateur »,
        « gaz »…) : {"state", "attributes"} de cet état interne, ou None s'il n'existe pas."""
        rep = self.post(SERVICE_LIRE_ETAT, {})
        rep = rep.get("service_response") if isinstance(rep, dict) and "service_response" in rep else rep
        if not isinstance(rep, dict):
            raise ErreurHA("L'intégration « Chauffage prédictif » n'a pas répondu à la lecture de son état.")
        return rep if nom is None else etat_interne(rep, nom)

    def ws(self, commande):
        """Envoie une commande websocket (dict avec `type`) et renvoie son résultat."""
        try:
            import websockets  # noqa: F401
        except ImportError:
            raise ErreurHA("La bibliothèque « websockets » manque : pip install -r requirements-outils.txt")
        return asyncio.run(self._ws(commande))

    async def _ws(self, commande):
        import websockets
        adresse = "ws" + self._url[4:] + "/api/websocket"
        try:
            async with websockets.connect(adresse) as sock:
                json.loads(await sock.recv())            # auth_required
                await sock.send(json.dumps({"type": "auth", "access_token": self._jeton}))
                rep = json.loads(await sock.recv())
                if rep.get("type") != "auth_ok":
                    raise ErreurHA("Le websocket de HA a refusé le jeton.")
                msg = dict(commande)
                msg["id"] = 1
                await sock.send(json.dumps(msg))
                while True:
                    rep = json.loads(await sock.recv())
                    if rep.get("id") == 1:
                        break
        except ErreurHA:
            raise
        except Exception as e:
            raise ErreurHA("Échec du websocket de HA : %s" % type(e).__name__)
        if not rep.get("success", False):
            raise ErreurHA("HA a refusé la commande %s." % commande.get("type"))
        return rep.get("result")


def etat_interne(reponse, nom):
    """{"state", "attributes"} de l'état interne `nom` (nom court, sans préfixe) dans une réponse de `lire_etat`.

    La clé est reconnue par sa fin « chauffage_<nom> » : `regulateur` ne confond pas `regulateur_memoire`."""
    cles = (reponse or {}).get("cles") or {}
    fin = "chauffage_" + nom
    for cle in cles:
        if cle.split(".", 1)[-1] == fin:
            valeur = cles[cle] or {}
            return {"state": valeur.get("etat"), "attributes": valeur.get("attributs") or {}}
    return None


def client(env=None):
    """Client construit depuis l'environnement (HA_URL/HA_TOKEN, sinon SUPERVISOR_TOKEN)."""
    return ClientHA.depuis_environnement(env)


def get(chemin):
    return client().get(chemin)


def post(chemin, donnees=None):
    return client().post(chemin, donnees)


def ws(commande):
    return client().ws(commande)


def etats():
    return client().etats()
