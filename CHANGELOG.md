# Journal des versions

## 0.4.1 (bêta)

- L'intégration des volets et de l'aération, auparavant « Protection thermique », s'appelle maintenant [« À la fraîche »](https://github.com/bf5v448m2b-lang/a-la-fraiche-ha). Redoux emploie ce nom dans les raisons affichées pour les volets.
- Documentation complétée : pompe à chaleur, présence, bilan sur 24 heures.
- Le chauffage et vos réglages ne changent pas.

## 0.4.0 (bêta)

Nouveau type de chauffage, la pompe à chaleur air/air (splits). Elle a été testée en simulation, jamais sur un vrai appareil : voir [GUIDE_PAC.md](docs/GUIDE_PAC.md).

- Redoux allume, règle et arrête les unités de chaque pièce, à l'avance comme pour les autres chauffages.
- Les unités d'un même groupe extérieur travaillent toutes en chaud ou toutes en froid. Redoux les arrête avant de changer de mode.
- La télécommande reste à vous : arrêt, mode et ventilation sont gardés, la température aussi à 1 °C près. Au-delà, la consigne revient après 3 minutes.
- Les programmations et le mode vacances d'Onecta restés allumés sont signalés. Les contacts de fenêtre, facultatifs, arrêtent l'unité de la pièce.
- Une unité arrêtée à la télécommande repart au prochain Confort. Chaque unité a aussi son interrupteur pour ne plus être pilotée.
- Une ventilation discrète la nuit, si vous l'activez.
- La climatisation est facultative et éteinte au départ. Elle suit la même grille que le chauffage, et les volets pilotés se ferment avant elle.

Pour tous les chauffages :

- **Confort temporaire** : un interrupteur par zone, pour la durée de votre choix.
- **Présence**, facultative : un volet manœuvré sur place ou un capteur passe la zone en Confort jusqu'à 14 h, ou jusqu'au soir. Voir [PRESENCE.md](docs/PRESENCE.md).
- **Bilan sur 24 heures** dans l'onglet Pièces : écart habituel et plus grand dépassement pendant le Confort.
- **Délestage**, facultatif, pour les radiateurs électriques : les moins utiles attendent quand la maison consomme trop. Testé en simulation seulement.

Protection solaire des volets, avec la période « Automatique » :

- Chaque pièce est prévue sur deux jours. Seuls les volets utiles se ferment, y compris en mi-saison.
- La « Température d'activation » est maintenant la limite de chaque pièce. Auparavant, en période chaude, tous les volets au soleil se fermaient, quel que soit ce réglage.
- Tant qu'une pièce aurait besoin de chauffage sans le soleil, il entre jusqu'à 25 °C. Quand une forte chaleur est annoncée, la limite est abaissée d'un degré pour garder la maison fraîche.
- Une pièce dont le thermomètre ne répond pas est protégée aussi, avec une température estimée.
- Les prévisions sans nébulosité, comme celles de Météo-France, sont prises en compte grâce au temps annoncé.
- La « Période en cours » affiche la pièce concernée et la température prévue.
- La protection solaire ne compte jamais sur l'aération. Les pertes de chaleur apprises l'été, fenêtres ouvertes, ne servent plus à la prévision : celles de l'hiver les remplacent.
- Redoux laisse le soleil à l'intégration « À la fraîche » pour les volets qu'elle pilote.

« Toujours chaude », « Toujours froide », l'ouverture du matin, la fermeture du soir, l'absence et les chaînes ne changent pas. Vos réglages sont conservés.

Correction : le résumé du soir sur la chaudière n'est plus envoyé aux installations sans chaudière suivie, comme les radiateurs électriques.

## 0.3.1 (bêta)

- L'intégration s'appelle maintenant **Redoux**, avec un nouveau logo.
- Rien d'autre ne change : vos réglages, ce que l'intégration a appris et vos automatisations restent en place.

## 0.3.0 (bêta)

Première version publique.

- Chauffage à eau (plancher ou radiateurs) et radiateurs électriques.
- Le chauffage démarre à l'avance, selon ce que l'intégration a appris de chaque pièce.
- La semaine se règle dans une grille, les vacances et jours fériés dans un calendrier.
- Fonctions facultatives : volets, gaz, piles et signal, humidité, essais pendant une absence.
- L'intégration simule 3 jours avant de pouvoir piloter votre chauffage.

Version bêta : elle n'a pas encore passé un hiver complet en pilotage réel. Relisez ses décisions avant de lui confier votre chauffage.
