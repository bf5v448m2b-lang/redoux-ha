"""Modes du calendrier dans la langue de l'utilisateur (module PUR).

Le moteur lit « Confort », « Éco », « Absent » et « Hors gel ». Dans une autre langue, le programme écrit « Z1 - Komfort » et les
exceptions se notent de même : les titres sont remis en français juste avant que le moteur les lise. Les mots français et anglais
restent compris partout. En français, rien ne change."""
import re
import unicodedata

CONFORT, ECO, ABSENT, HORS_GEL = "Confort", "Éco", "Absent", "Hors-gel"
MODES = (CONFORT, ECO, ABSENT, HORS_GEL)
# Premier mot : celui que Redoux écrit et affiche ; les suivants sont compris aussi.
MOTS = {
    "en": (("Comfort",), ("Eco",), ("Away", "Absence"), ("Frost protection", "Frost")),
    "de": (("Komfort",), ("Eco", "Öko"), ("Abwesend", "Abwesenheit"), ("Frostschutz",)),
    "nl": (("Comfort",), ("Eco",), ("Afwezig", "Afwezigheid"), ("Vorstbeveiliging", "Vorst")),
    "it": (("Comfort",), ("Eco",), ("Assente", "Assenza"), ("Antigelo",)),
    "es": (("Confort",), ("Eco",), ("Ausente", "Ausencia"), ("Antihielo",)),
    "pl": (("Komfort",), ("Eko", "Eco"), ("Nieobecność", "Nieobecny", "Nieobecna"), ("Ochrona przed mrozem", "Przeciwmrozowy")),
}
_TIRET = re.compile(r"\s*[-–—−]\s*")


def _compact(texte):
    lettres = unicodedata.normalize("NFKD", str(texte or "").lower().replace("ł", "l"))
    return "".join([x for x in lettres if x.isalnum()])


def _index(langue):
    res = {}
    for code in (langue, "en"):
        for mode, mots in zip(MODES, MOTS.get(code, ())):
            for mot in mots:
                res.setdefault(_compact(mot), mode)
    return res


def ecrire(titre, langue):
    """« Z1 - Confort » ou « Confort » -> « Z1 - Komfort » : titre écrit ou affiché dans la langue choisie."""
    if langue not in MOTS or not isinstance(titre, str):
        return titre
    debut, sep, mode = titre.rpartition(" - ")
    francais = {_compact(m): mots[0] for m, mots in zip(MODES, MOTS[langue])}
    traduit = francais.get(_compact(mode))
    return titre if traduit is None else debut + sep + traduit


def lire(titre, langue):
    """« Z1 - Komfort » ou « Abwesend » -> « Z1 - Confort » ou « Absent » : titre que lit le moteur. Tout autre titre reste tel quel."""
    if langue not in MOTS or not isinstance(titre, str):
        return titre
    index = _index(langue)
    seul = index.get(_compact(titre))
    if seul is not None:
        return seul
    morceaux = _TIRET.split(titre, maxsplit=1)
    mode = index.get(_compact(morceaux[1])) if len(morceaux) == 2 else None
    return titre if mode is None else "%s - %s" % (morceaux[0].strip(), mode)


def lire_reponse(reponse, langue):
    """Copie d'une réponse de `calendar.get_events` aux titres remis en français ; la même réponse s'il n'y a rien à changer."""
    if langue not in MOTS or not isinstance(reponse, dict):
        return reponse
    return {entite: dict(bloc, events=[
        dict(e, summary=lire(e["summary"], langue)) if isinstance(e, dict) and isinstance(e.get("summary"), str) else e
        for e in bloc["events"]]) if isinstance(bloc, dict) and isinstance(bloc.get("events"), list) else bloc
        for entite, bloc in reponse.items()}
