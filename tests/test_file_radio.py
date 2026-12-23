"""Banc de la file des ordres radio (module pur `file_radio`) : écart minimal, priorité de la coupure, doublons, compteur,
seuils."""
import importlib.util
import os

DOSSIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "custom_components", "chauffage_predictif")
spec = importlib.util.spec_from_file_location("file_radio_teste", os.path.join(DOSSIER, "file_radio.py"))
fr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fr)

ECHECS = []


def verifier(nom, condition):
    if not condition:
        ECHECS.append(nom)
        print("ECHEC", nom)


def presque(a, b):
    return abs(a - b) < 1e-9


# --- domaines et coupure -----------------------------------------------------------------------------------------------
for dom in ("climate", "switch", "number", "cover", "light", "zha", "select"):
    verifier("appareil " + dom, fr.est_appareil(dom))
for dom in ("calendar", "weather", "notify", "persistent_notification"):
    verifier("hors file " + dom, not fr.est_appareil(dom))
verifier("coupure", fr.est_coupure("switch", "turn_off"))
verifier("pas coupure turn_on", not fr.est_coupure("switch", "turn_on"))
verifier("pas coupure cover", not fr.est_coupure("cover", "close_cover"))

# --- espacement --------------------------------------------------------------------------------------------------------
o = fr.Ordonnanceur()
verifier("premier ordre sans attente", o.reserver(100.0) == 0)
verifier("rafale : 0,5 s", presque(o.reserver(100.0), 0.5))
verifier("rafale : 1 s", presque(o.reserver(100.0), 1.0))
verifier("après une pause : libre", o.reserver(110.0) == 0)
v = fr.Ordonnanceur()
v.reserver(0.0, fr.ECART_VOLETS_S)
attentes = [v.reserver(0.0, fr.ECART_VOLETS_S) for _ in range(6)]
verifier("sept volets : 1 s d'écart", all(presque(a, i + 1.0) for i, a in enumerate(attentes)))
# Coupure : jamais d'attente, même au milieu d'une rafale ; les suivants se rangent après.
o = fr.Ordonnanceur()
for _ in range(5):
    o.reserver(50.0)
verifier("coupure sans attente", o.reserver(50.0, urgent=True) == 0)
verifier("coupure après une file vide", fr.Ordonnanceur().reserver(5.0, urgent=True) == 0)
o = fr.Ordonnanceur()
o.reserver(10.0, urgent=True)
verifier("ordre après une coupure : écart gardé", presque(o.reserver(10.0), 0.5))

# --- cibles et empreinte -----------------------------------------------------------------------------------------------
verifier("cible simple", fr.cibles("switch", {"entity_id": "switch.a"}) == ["switch.a"])
verifier("cibles liste", fr.cibles("cover", {"entity_id": ["cover.a", "cover.b"]}) == ["cover.a", "cover.b"])
verifier("cible zha", fr.cibles("zha", {"ieee": "00:11"}) == ["zha:00:11"])
verifier("sans cible", fr.cibles("climate", {}) == [] and fr.cibles("climate", None) == [])
verifier("empreinte stable", fr.empreinte("climate", "x", {"a": 1, "b": 2}) == fr.empreinte("climate", "x", {"b": 2, "a": 1}))
verifier("empreinte différente", fr.empreinte("climate", "x", {"a": 1}) != fr.empreinte("climate", "x", {"a": 2}))

# --- doublons ----------------------------------------------------------------------------------------------------------
d = fr.Doublons()
t = fr.empreinte("climate", "set_temperature", {"entity_id": "climate.a", "temperature": 21})
verifier("jamais vu : pas doublon", not d.est_doublon(0.0, "climate.a", t))
d.noter(0.0, "climate.a", t)
verifier("identique à 10 s : doublon", d.est_doublon(10.0, "climate.a", t))
verifier("identique à 29 s : doublon", d.est_doublon(29.0, "climate.a", t))
verifier("identique à 30 s : pas doublon", not d.est_doublon(30.0, "climate.a", t))
verifier("autre appareil : pas doublon", not d.est_doublon(5.0, "climate.b", t))
t2 = fr.empreinte("climate", "set_temperature", {"entity_id": "climate.a", "temperature": 5})
verifier("autre valeur : pas doublon", not d.est_doublon(5.0, "climate.a", t2))
d.noter(6.0, "climate.a", t2)
verifier("ouvrir, fermer, ouvrir : le dernier ordre fait foi", not d.est_doublon(8.0, "climate.a", t))
avant = d.noter(40.0, "climate.a", t)
d.oublier("climate.a", avant, 40.0)
verifier("échec d'envoi : ordre précédent rétabli", d.derniers["climate.a"][1] == t2)
d2 = fr.Doublons()
av = d2.noter(1.0, "x", "t")
d2.oublier("x", av, 1.0)
verifier("échec d'envoi : rien à rétablir", "x" not in d2.derniers)

# --- compteur ----------------------------------------------------------------------------------------------------------
c = fr.Compteur()
for i in range(10):
    c.noter(1000.0 + i, "tete", "jour1")
c.noter(1011.0, "relais", "jour1")
total, par = c.derniere_heure(1100.0)
verifier("total heure", total == 11 and par == {"tete": 10, "relais": 1})
total, par = c.derniere_heure(1000.0 + 3600.0 + 5.0)
verifier("fenêtre glissante : les plus anciens sortent", total == 6 and par == {"tete": 5, "relais": 1})
total, par = c.derniere_heure(1000.0 + 3600.0 + 20.0)
verifier("fenêtre glissante : tout est sorti", total == 0 and par == {})
verifier("total du jour gardé", c.aujourd_hui("jour1") == (11, {"tete": 10, "relais": 1}))
verifier("autre jour : vide", c.aujourd_hui("jour2") == (0, {}))
c.noter(2000.0, "tete", "jour2")
verifier("changement de jour : remise à zéro", c.aujourd_hui("jour2") == (1, {"tete": 1}))
top = fr.plus_sollicites({"a": 3, "b": 9, "c": 1, "d": 9, "e": 4, "f": 7, "g": 2})
verifier("5 plus sollicités", [k for k, _ in top] == ["b", "d", "f", "e", "a"])

# --- seuils ------------------------------------------------------------------------------------------------------------
verifier("120 ordres : rien", fr.depassements(120, {}, set())["total"] is None)
verifier("121 ordres : signalé", fr.depassements(121, {}, set())["total"] == 121)
verifier("30 à un appareil à pile : rien", fr.depassements(30, {"tete": 30}, {"tete"})["appareils"] == {})
verifier("31 à un appareil à pile : signalé", fr.depassements(31, {"tete": 31}, {"tete"})["appareils"] == {"tete": 31})
verifier("31 à un relais sur secteur : rien", fr.depassements(31, {"relais": 31}, {"tete"})["appareils"] == {})

if ECHECS:
    raise SystemExit("%d échec(s)" % len(ECHECS))
print("OK test_file_radio")
