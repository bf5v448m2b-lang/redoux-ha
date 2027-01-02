# Journal des versions

## 0.5.5 (bêta)

- **Passage de la simulation au pilotage réel** : quand votre autre système de chauffage passe en simulation ou s'arrête, l'interrupteur « Pilotage réel » devient disponible de lui-même, en moins d'une minute. Avant, il restait grisé jusqu'au redémarrage de Home Assistant, et une bascule prévue pouvait échouer.
- Rien d'autre ne change.

## 0.5.4 (bêta)

- **Radiateurs électriques, retour en simulation** : quand vous éteignez « Pilotage réel », Redoux éteint vos radiateurs, puis ne les commande plus. Avant, il les tenait à la température Éco sans limite de temps, et éteignait un radiateur allumé par votre autre chauffage. Une notification vous rappelle de remettre un chauffage en route : sans cela, le logement n'est plus chauffé.
- **Radiateurs électriques, « Chauffage général » éteint** : les radiateurs sont maintenant éteints, comme une chaudière. Avant, ils restaient à la température Éco.
- **Thermostats des radiateurs électriques** : en simulation, ils refusent les ordres et montrent seulement l'état du relais. L'essai des radiateurs marche toujours, et rallume ensuite un radiateur que votre autre chauffage avait allumé.
- **Mise à jour** : si Redoux tenait encore vos radiateurs en Éco, il les éteint une fois et vous prévient.
- **Documentation** : les guides disent ce que fait Redoux en simulation, au retour en simulation, et qui peut changer les réglages.
- Chaudière et pompe à chaleur : rien ne change.

## 0.5.3 (bêta)

- **Simulation** : quand le pilotage réel est éteint, désactiver ou supprimer Redoux, ou un démarrage en échec, ne coupe plus la chaudière ni les radiateurs électriques. Ils appartiennent à votre autre chauffage. En pilotage réel, ou juste après l'avoir quitté, ils sont toujours coupés par sécurité.
- **Délestage des radiateurs électriques** : en simulation, il ne coupe plus un radiateur allumé par un autre chauffage.
- **Configuration invalide** : en simulation, le relais de la chaudière n'est plus coupé.
- **Passage en observation, ou relais remplacé** : si la chaudière ou un radiateur était allumé en pilotage réel, il est maintenant éteint. Avant, il restait allumé sans que rien ne le commande.
- **Mémoire perdue** : si le fichier de ce que Redoux a appris est perdu ou illisible alors qu'il pilotait, la chaudière est éteinte au lieu de rester allumée.
- **Langues** : les derniers mots restés en français sont traduits, comme « Garde-fou » et « Hors-gel ». L'état d'une pièce a maintenant un nom clair, comme « Température atteinte », au lieu d'un code. Si une de vos automatisations lit cet état, sa valeur est maintenant en minuscules (`cible_atteinte`).
- La régulation ne change pas.

## 0.5.2 (bêta)

- **Installation, retour en arrière** : « Revenir » ne perd plus ce que vous avez saisi. Thermomètres, têtes, fenêtres et volets sont toujours là quand vous revenez sur un écran, et un champ vidé reste vide. Avec des zones personnalisées, la bonne zone s'affiche. Le retour marche aussi dans toutes les langues quand un champ obligatoire est vide.
- **Installation, thermomètres** : une prévision d'« À la fraîche » n'est plus proposée comme thermomètre d'une pièce. Une température mesurée passe toujours en premier.
- **Installation, relais de la chaudière** : la liste ne montre que de vrais interrupteurs, sans les réglages de vos appareils. Si un seul nom parle de la chaudière, il est déjà choisi.
- **Décalage des têtes** : il est maintenant reconnu quand Home Assistant n'est pas en anglais.
- **Humidité** : un message clair dit ce qui manque quand une pièce avec douche, ou occupée la nuit, n'a pas de capteur d'humidité.
- La régulation et vos réglages ne changent pas.

## 0.5.1 (bêta)

- **Simulation** : quand le pilotage réel est éteint, Redoux n'envoie plus aucune commande au relais ni aux têtes. Avant, il éteignait au bout de 5 minutes un relais allumé par un autre chauffage. Il le signale seulement. Quand vous quittez le pilotage réel, il éteint encore le relais, pour ne pas laisser la chaudière allumée.
- **Droits** : seul un administrateur de Home Assistant peut activer ou désactiver une fonction, ou enregistrer le programme la première fois (le calendrier est alors créé). Ensuite, chacun peut modifier la semaine.
- Italien et espagnol : un relais « allumé » n'est plus appelé « fermé ».

## 0.5.0 (bêta)

- **Sept langues** : français, anglais, allemand, néerlandais, italien, espagnol et polonais, pour l'interface, les messages et la documentation. Si Home Assistant est dans une autre langue que le français, le calendrier comprend les modes dans cette langue.
- La page de la barre latérale s'appelle **Redoux**. Son icône et ses pages suivent la saison : chauffage, ou protection contre la chaleur. La saison est automatique, ou choisie dans **Réglages**. La régulation ne change pas.
- Moins de pages : Gaz, Piles, Essais et Modèle s'ouvrent depuis **Suivi**, Fonctions et Aide depuis **Réglages**.
- **Aération** : en protection, l'Accueil dit quand ouvrir et refermer les fenêtres. Une prévision le soir et des notifications au bon moment sont envoyées au téléphone.
- **Anticiper les fortes chaleurs** : l'aération regarde 7 jours devant. Elle est conseillée dès les nuits qui précèdent la chaleur, si la maison garde cette fraîcheur. Éteinte, la fonction regarde 48 heures.
- **Notifications** : chacune est désactivée, standard ou urgente, et vous choisissez les heures où les désactiver.
- **Présence** : un volet lancé par une scène, un groupe de groupes ou le bouton « position favorite » de Home Assistant n'est plus pris pour un geste sur place. La fin d'une course lente non plus.
- **Textes plus clairs** : un relais est « allumé » ou « éteint », et chaque réglage a un seul nom. « Température d'activation de la protection solaire » s'appelle maintenant « Température maximale ».
- N'installez pas « À la fraîche » en plus de Redoux.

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
