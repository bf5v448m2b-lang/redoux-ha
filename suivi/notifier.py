#!/usr/bin/env python3
"""Envoie une notification : services `notifications.services` de la fiche, sinon notification persistante de HA.

Usage : python3 suivi/notifier.py "titre" "message"
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import contexte  # noqa: E402


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    try:
        envoyes = contexte.notifier(sys.argv[1], sys.argv[2])
    except (contexte.ErreurSuivi, contexte.ha_api.ErreurHA) as e:
        print("Notification impossible : %s" % e)
        return 1
    print("notification envoyée (%d)" % envoyes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
