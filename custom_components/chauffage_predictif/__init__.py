"""Redoux : régulateur de chauffage prédictif (moteur calculé, mise en service depuis l'interface)."""
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import aeration_ha, carte_grille, delestage_ha, descriptions, file_radio_ha, langues, messages_ha, moteur_ha, pac_ha, presence_ha, programme, radiateurs_electriques, reparations, schemas, services_ha, signal_ha, tableau, version_code, volets_ha
from .const import (ANCIEN_TITRE, CLE_CHANGEMENT_FONCTION, CLE_RECHARGEMENT, CLE_SANS_RECHARGEMENT, DOMAIN, PLATEFORMES,
                    TITRE)
from .moteur_ha import MoteurConfigEntry, MoteurHA
from .entite import appareils_piles, associer_pieces_ha, nettoyer_registre

_LOGGER = logging.getLogger(__name__)

# Réglée seulement depuis l'interface : rien n'est lu dans configuration.yaml.
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# `CLE_RECHARGEMENT` (const.py) : entrées dont un rechargement est déjà programmé (clé de `hass.data`, séparée de `hass.data[DOMAIN]`).


def plateformes_de(entry):
    """Plateformes de l'entrée : « climate » (têtes virtuelles) seulement pour des radiateurs électriques ou une pompe à
    chaleur, « calendar » (consommation de gaz) seulement avec l'option gaz, pour ne pas charger les plateformes inutiles des
    autres installations."""
    plateformes = list(PLATEFORMES)
    if not radiateurs_electriques.sans_eau(entry.options):
        plateformes.remove("climate")
    if not descriptions.option_active(descriptions.OPTION_GAZ, dict(entry.options)):
        plateformes.remove("calendar")
    return plateformes


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Services du domaine (déclarés une seule fois ; ils s'adressent à l'entrée chargée)."""
    await langues.preparer(hass, DOMAIN)              # textes composés par le code, dans la langue de Home Assistant
    services_ha.enregistrer(hass)
    # S2 : les schémas illustrés (fichiers SVG) sont servis par le serveur web de HA ; sans serveur, rien à faire.
    await schemas.async_enregistrer(hass)
    await carte_grille.async_enregistrer(hass)     # carte « Programme » (grille horaire) du tableau de bord
    # Instantané du code au démarrage de HA (E2, P13) : comparé au disque à chaque (re)chargement de l'entrée.
    donnees = hass.data.setdefault(DOMAIN, {})
    if moteur_ha.CLE_CODE_DEMARRAGE not in donnees:
        donnees[moteur_ha.CLE_CODE_DEMARRAGE] = await hass.async_add_executor_job(
            version_code.lire_fichiers, version_code.DOSSIER_PAQUET)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: MoteurConfigEntry) -> bool:
    if entry.title == ANCIEN_TITRE:                   # installé avant le nouveau nom ; aucune écoute posée : pas de rechargement
        hass.config_entries.async_update_entry(entry, title=TITRE)
    await langues.preparer(hass, DOMAIN)
    hass.data.get(CLE_RECHARGEMENT, set()).discard(entry.entry_id)     # un rechargement non déchargé ne bloque pas le suivant
    hass.data.pop(CLE_CHANGEMENT_FONCTION, None)      # le changement de fonction demandé depuis le panneau est pris en compte
    moteur = MoteurHA(hass, entry)
    await programme.async_charger(hass)           # grilles du programme (stockage indépendant de la mémoire apprise)
    try:
        resultat = await _installer(hass, entry, moteur)
        hass.data.get(moteur_ha.CLE_RELAIS_RENDUS, set()).discard(entry.entry_id)
        return resultat
    except Exception:
        # P11 : une entrée qui pilotait et ne démarre plus ne laisse pas la chaudière allumée sans pilote.
        try:
            await moteur.async_decharger()
        except Exception:
            _LOGGER.exception("arrêt du moteur après un démarrage en échec")
        await moteur_ha.async_couper_relais(hass, entry)
        raise


async def _installer(hass: HomeAssistant, entry: MoteurConfigEntry, moteur: MoteurHA) -> bool:
    moteur.presence = presence_ha.PilotePresence(hass, entry, moteur)      # Confort temporaire : complète le programme lu par le moteur
    await moteur.presence.async_charger()
    moteur.messages = messages_ha.PiloteMessages(hass, entry)             # avant le démarrage : le moteur peut prévenir dès son premier passage
    await moteur.messages.async_charger()
    await moteur.async_demarrer()
    entry.runtime_data = moteur
    await moteur.presence.async_demarrer()
    moteur.volets = volets_ha.creer(hass, entry, moteur)     # pilotage des volets (entités créées si l'option est cochée)
    await moteur.volets.async_demarrer()                     # mémoire lue avant les entités ; déclencheurs si actif
    moteur.aeration = aeration_ha.PiloteAeration(hass, entry, moteur)         # fenêtres à ouvrir, et saison affichée
    await moteur.aeration.async_demarrer()
    moteur.pac = pac_ha.creer(hass, entry, moteur)           # pilote de la pompe à chaleur air/air (None pour les autres types)
    if moteur.pac is not None:
        await moteur.pac.async_demarrer()
    moteur.delestage = delestage_ha.creer(hass, entry, moteur)      # avant les têtes virtuelles, qui s'y inscrivent
    moteur.file_radio = file_radio_ha.obtenir(hass)          # file des ordres radio : compteur et réparations
    moteur.file_radio.brancher(entry, lambda: [e for a in appareils_piles(moteur).values() for e in a["entites"]])
    moteur.signal = signal_ha.creer(hass, entry, moteur)     # suivi du signal Zigbee (avec le suivi des piles)
    await moteur.signal.async_demarrer()
    associer_pieces_ha(hass, entry)                   # appareils des pièces rangés dans la pièce de HA du même nom
    moteur.plateformes_chargees = plateformes_de(entry)      # le déchargement retire ces plateformes, même si les options ont changé
    await hass.config_entries.async_forward_entry_setups(entry, moteur.plateformes_chargees)
    if "calendar" not in moteur.plateformes_chargees:        # option gaz retirée : le calendrier de consommation disparaît
        nettoyer_registre(hass, entry, "calendar", set())
    if moteur.delestage is not None:
        moteur.delestage.brancher()
    await tableau.async_inscrire(hass, entry)         # panneau « Chauffage » (échec = réparation, entités intactes)
    # Tout changement d'options ou de sous-entrées (pièces, zones) recharge l'entrée : le moteur est relu.
    entry.async_on_unload(entry.add_update_listener(_recharger))
    # Réparations : contrôle de la configuration (lot 6).
    entry.async_on_unload(reparations.brancher(hass, entry))
    moteur.appliquer_reparations_cycle_vie()          # après le contrôle des réparations (qui efface ce qu'il ne gère pas)
    return True


async def _recharger(hass: HomeAssistant, entry: ConfigEntry) -> None:
    # Mise à jour d'options lue à chaque appel (calendrier du programme, fonctions des volets) : le marqueur est un compteur,
    # une écriture sans rechargement en pose un et chaque écoute en consomme un.
    restant = int(hass.data.get(CLE_SANS_RECHARGEMENT) or 0)
    if restant > 0:
        if restant > 1:
            hass.data[CLE_SANS_RECHARGEMENT] = restant - 1
        else:
            hass.data.pop(CLE_SANS_RECHARGEMENT, None)
        return
    # Plusieurs mises à jour d'affilée (ex. une pièce changée de zone : deux zones modifiées) : un seul rechargement.
    # La marque est levée au début du chargement suivant (`async_setup_entry`) : un rechargement en cours la garde posée.
    en_attente = hass.data.setdefault(CLE_RECHARGEMENT, set())
    if entry.entry_id in en_attente:
        return
    en_attente.add(entry.entry_id)
    hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: MoteurConfigEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(
            entry, getattr(entry.runtime_data, "plateformes_chargees", None) or plateformes_de(entry)):
        return False
    if getattr(entry.runtime_data, "pac", None) is not None:      # plus aucun ordre avant l'arrêt du moteur ; les unités restent comme elles sont
        await entry.runtime_data.pac.async_arreter()
    await entry.runtime_data.async_decharger()
    if entry.disabled_by is not None:                 # désactivation (et non rechargement) : relais coupé (P11)
        # Le tableau de bord n'est retiré qu'ici et à la suppression : lors d'un rechargement il reste en place
        # (il ne se ferme pas sous les yeux de l'utilisateur), le chargement suivant le met à jour sur place.
        await tableau.async_retirer(hass, entry)
        await moteur_ha.async_couper_relais(hass, entry)
    else:
        await moteur_ha.async_couper_relais_abandonnes(hass, entry)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Suppression de l'entrée : la mémoire apprise est archivée (jamais effacée)."""
    from .memoire import Memoire, TemoinPilotage
    reparations.effacer_tout(hass)
    await tableau.async_retirer(hass, entry)           # suppression : le tableau de bord disparaît avec l'entrée
    if entry.disabled_by is None:                      # déjà désactivée : relais coupé à ce moment-là, un autre chauffage peut s'en servir
        await moteur_ha.async_couper_relais(hass, entry)   # après l'effacement des réparations : la sienne reste affichée
    await TemoinPilotage(hass).async_remettre_a_zero()
    cle = await Memoire(hass).async_archiver()
    if cle is not None:
        _LOGGER.info("mémoire archivée dans %s", cle)
