"""Saison affichée (module PUR) : chauffage ou protection contre la chaleur. Elle choisit les pages et l'icône, jamais la régulation.

En automatique : protection quand plus rien n'a chauffé depuis CINQ_JOURS et que la chaleur menace ; chauffage dès qu'une pièce
chauffe. Entre les deux, rien ne change : pas de va-et-vient au printemps ni à l'automne."""

CHAUFFAGE, PROTECTION = "chauffage", "protection"
CHOIX = ("auto", CHAUFFAGE, PROTECTION)
CINQ_JOURS = 5 * 86400.0
ICONES = {CHAUFFAGE: "mdi:fire", PROTECTION: "mdi:sun-thermometer-outline"}


def suivre(memoire, h, chauffe, chaleur):
    """Met `memoire` à jour ({valeur, chauffe}) et rend la saison automatique. `chauffe` : une pièce chauffe ; `chaleur` : une
    protection solaire ou une aération est prévue."""
    if chauffe:
        memoire["chauffe"], memoire["valeur"] = h, CHAUFFAGE
    elif chaleur and (memoire.get("chauffe") is None or h - memoire["chauffe"] >= CINQ_JOURS):
        memoire["valeur"] = PROTECTION
    return memoire.setdefault("valeur", CHAUFFAGE)
