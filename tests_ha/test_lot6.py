"""Lot 6 dans HA : réparations, corrections depuis l'écran, diagnostics, import/export de la mémoire."""
import json

from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

from custom_components.chauffage_predictif import reparations, repairs
from custom_components.chauffage_predictif.const import DOMAIN
from custom_components.chauffage_predictif.diagnostics import async_get_config_entry_diagnostics
from custom_components.chauffage_predictif.flux_options_memoire import remplacer_memoire
from custom_components.chauffage_predictif import transfert_memoire as tm

from .conftest import creer_entree
from .test_integration import installer


def ids(hass):
    return sorted(i for (d, i) in ir.async_get(hass).issues if d == DOMAIN)


async def test_reparations_creees_puis_effacees(hass, services_simules):
    entree, moteur = await installer(hass)
    reparations.async_controler(hass, entree, avec_entites=True)
    avant = ids(hass)
    assert any(i.startswith("entite_disparue_") for i in avant) or "calendrier_absent" in avant   # entités fictives absentes
    # le calendrier de la fiche n'existe pas dans HA : la réparation est corrigeable
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "calendrier_absent")
    assert issue is not None and issue.is_fixable and issue.translation_key == "calendrier_disparu"
    hass.states.async_set(entree.options["calendrier"]["entite"], "off")
    reparations.async_controler(hass, entree, avec_entites=True)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "calendrier_absent") is None      # effacée quand le problème disparaît
    # réparations de tiers : intactes
    reparations.signaler(hass, "tableau_indisponible", "tableau_indisponible")
    reparations.async_controler(hass, entree, avec_entites=True)
    assert "tableau_indisponible" in ids(hass)
    await hass.config_entries.async_unload(entree.entry_id)


async def test_flux_calendrier_corrige(hass, services_simules):
    entree, moteur = await installer(hass)
    reparations.async_controler(hass, entree, avec_entites=True)
    flux = await repairs.async_create_fix_flow(hass, "calendrier_absent", {"type": "calendrier", "entry_id": entree.entry_id})
    flux.hass = hass
    await flux.appliquer({"calendrier": "calendar.exemple_nouveau"})
    assert entree.options["calendrier"]["entite"] == "calendar.exemple_nouveau"
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entree.entry_id)


async def test_diagnostics_et_aller_retour(hass, services_simules):
    entree, moteur = await installer(hass)
    diag = await async_get_config_entry_diagnostics(hass, entree)
    texte = json.dumps(diag, default=str)
    assert diag["format"] == "chauffage_predictif.diagnostic" and diag["memoire"]["cles"]
    memoire = tm.valider_memoire(tm.extraire_memoire(tm.lire_texte(texte)))
    assert memoire == diag["memoire"]
    cle = await remplacer_memoire(hass, entree, memoire)         # restauration : archive puis remplacement, rechargement
    await hass.async_block_till_done()
    assert cle is None or cle.startswith("chauffage_predictif.memoire_archive_")
    assert entree.runtime_data.memoire.protegee is False
    await hass.config_entries.async_unload(entree.entry_id)


class FauxFlux:
    """Simule l'OptionsFlow du lot 5 : enregistre le dernier résultat."""
    def __init__(self, hass, entree):
        self.hass, self.config_entry = hass, entree

    def async_show_form(self, **kw):
        return {"type": "form", **kw}

    def async_create_entry(self, **kw):
        return {"type": "create_entry", **kw}

    def async_abort(self, **kw):
        return {"type": "abort", **kw}

    async def async_step_init(self):
        return {"type": "menu_principal"}


async def test_etapes_options_memoire_et_mise_en_service(hass, services_simules):
    from custom_components.chauffage_predictif import flux_options_memoire as fm
    entree, moteur = await installer(hass, mode="actif")
    flux = FauxFlux(hass, entree)
    r = await fm.etape_memoire(flux, None)
    assert r["type"] == "form" and r["step_id"] == "memoire"
    r = await fm.etape_memoire(flux, {"action": "telecharger"})
    assert r["type"] == "form" and r["data_schema"].schema == {}
    r = await fm.etape_memoire(flux, {})
    assert "action" in [str(k) for k in r["data_schema"].schema]
    r = await fm.etape_memoire(flux, {"action": "veille"})
    assert r["errors"] == {"base": "pas_de_copie_veille"}          # pas encore de veille : message, rien d'écrasé
    r = await fm.etape_memoire(flux, {"action": "retour"})
    assert r["type"] == "menu_principal"
    r = await fm.etape_mise_en_service(flux, None)
    assert r["type"] == "form"
    assert "{schema}" not in str(r["description_placeholders"]) and r["description_placeholders"]["reste"]
    # Têtes et simulation sont mesurées : on pose leurs mesures, puis on valide les cases déclarées.
    from homeassistant.util import dt as dt_util
    import datetime as dt
    from custom_components.chauffage_predictif import mise_en_service
    opts = dict(entree.options)
    opts["actif_depuis"] = (dt_util.utcnow() - dt.timedelta(days=4)).isoformat()
    opts["essai_tetes"] = {"resultats": {t["entite"]: {"etat": "reussi", "raison": "ok"}
                                         for t in mise_en_service.tetes_de_entree(entree)}}
    hass.config_entries.async_update_entry(entree, options=opts)
    r = await fm.etape_mise_en_service(flux, {"relais_pose": True, "securite_plancher": True})
    assert r["type"] == "create_entry" and r["data"]["mise_en_service"]["valide_le"]
    await hass.async_block_till_done(wait_background_tasks=True)
    await hass.config_entries.async_unload(entree.entry_id)


async def test_rapprochement_des_pieces_a_la_reprise(hass, services_simules):
    """Mémoire dont une clé de pièce diffère de la configuration : écran « Pièces à faire correspondre », puis renommage."""
    from custom_components.chauffage_predictif import flux_options_memoire as fm
    entree, moteur = await installer(hass, mode="actif")
    diag = await async_get_config_entry_diagnostics(hass, entree)
    memoire = tm.valider_memoire(tm.extraire_memoire(tm.lire_texte(json.dumps(diag, default=str))))
    salon = tm.pieces_de_la_memoire(memoire)[0]
    avant = json.dumps(memoire["cles"])
    ancienne = tm.renommer_pieces(memoire, {salon: "ancienne_piece"})              # mémoire d'un ancien moteur : autre clé
    assert "ancienne_piece" in tm.pieces_de_la_memoire(ancienne) and salon not in tm.pieces_de_la_memoire(ancienne)
    flux = FauxFlux(hass, entree)
    etat = fm._etat(flux)
    etat["phase"] = "rapprocher"
    r = await fm._proposer(flux, etat, ancienne, "de l'ancien moteur")
    assert r["description_placeholders"]["titre"] == "Pièces à faire correspondre" and "ancienne_piece" in r["description_placeholders"]["texte"]
    assert "correspond" in [str(k) for k in r["data_schema"].schema]
    r = await fm.etape_memoire(flux, {"correspond": salon})
    assert "Confirmer" in r["description_placeholders"]["titre"]
    assert "Mémoire de « ancienne_piece » reprise pour" in r["description_placeholders"]["texte"]
    assert tm.pieces_de_la_memoire(flux._memoire_etat["memoire"]) == tm.pieces_de_la_memoire(memoire)
    assert json.dumps(flux._memoire_etat["memoire"]["cles"]) == avant               # la mémoire de la pièce est reprise telle quelle
    r = await fm.etape_memoire(flux, {"confirmer": True})
    assert r["type"] == "create_entry"
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entree.entry_id)


async def test_rapprochement_ne_pas_reprendre(hass, services_simules):
    from custom_components.chauffage_predictif import flux_options_memoire as fm
    entree, moteur = await installer(hass, mode="actif")
    diag = await async_get_config_entry_diagnostics(hass, entree)
    memoire = tm.valider_memoire(tm.extraire_memoire(tm.lire_texte(json.dumps(diag, default=str))))
    cle = tm.pieces_de_la_memoire(memoire)[0]
    ancienne = tm.renommer_pieces(memoire, {cle: "ancienne_piece"})
    flux = FauxFlux(hass, entree)
    etat = fm._etat(flux)
    r = await fm._proposer(flux, etat, ancienne, "du fichier")
    r = await fm.etape_memoire(flux, {"correspond": tm.AUCUNE})
    assert "non reprise" in r["description_placeholders"]["texte"]
    assert "ancienne_piece" in tm.pieces_de_la_memoire(flux._memoire_etat["memoire"])      # laissée telle quelle
    await hass.config_entries.async_unload(entree.entry_id)
