"""Exécution dans la boucle de Home Assistant : une écriture d'état ne se fait jamais depuis un autre fil."""
import threading


def dans_la_boucle(hass):
    """Vrai si l'on est dans le fil de la boucle de HA (ou si la boucle est inconnue : on exécute sur place)."""
    fil = getattr(hass, "loop_thread_id", None)
    return fil is None or fil == threading.get_ident()


def sur_la_boucle(hass, fonction, *arguments):
    """Exécute `fonction(*arguments)` tout de suite si l'on est dans la boucle, sinon la fait exécuter par la boucle.
    Ne lève jamais si la boucle est fermée (arrêt de HA)."""
    if dans_la_boucle(hass):
        fonction(*arguments)
        return
    try:
        hass.loop.call_soon_threadsafe(fonction, *arguments)
    except RuntimeError:
        pass
