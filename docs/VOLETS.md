# Les volets roulants

L'intégration lit la position des volets pour calculer le soleil reçu. Si vous le demandez, elle les pilote : ouverture le matin, fermeture le soir, protection contre la chaleur.

![Période chaude : le volet se ferme avant le soleil puis se rouvre. Période froide : le soleil entre toujours](../custom_components/chauffage_predictif/schemas/volets.svg)

## Ce qu'il vous faut

- **Vos volets doivent apparaître dans Home Assistant comme des entités de type « Volet »**, que vous pouvez ouvrir et fermer depuis Home Assistant.
- **Ils doivent indiquer leur position.**
- Sans la position, l'intégration ne voit pas quand vous bougez un volet à la main et ne peut pas respecter votre choix.
- Somfy : box TaHoma, intégration Overkiz de Home Assistant. Les moteurs io-homecontrol indiquent leur position. Les moteurs RTS ne l'indiquent pas.
- Bubendorff ou Legrand : box iDiamant with Netatmo, intégration Netatmo de Home Assistant.
- Volets filaires : un module de volet roulant Zigbee posé derrière l'interrupteur.

## Mettre en route

1. Dans l'écran de chaque pièce, déclarez le volet de chaque fenêtre. Sur la page de l'intégration, utilisez **Reconfigurer** sur la pièce.
2. Ouvrez **Configurer**, **Volets roulants**. Cochez **Piloter les volets** et choisissez les volets concernés. Un volet non choisi n'est jamais touché.
3. Laissez l'intégration noter ce qu'elle ferait, pendant quelques jours. Elle ne commande rien. Le journal du capteur « Volets » donne les 40 dernières décisions. Exemple : « Fermeture de Baie du séjour : soleil sur la vitre ».
4. Si les décisions vous conviennent, allumez **Pilotage réel des volets** (onglet **Volets**). Il est éteint au départ.

Les ordres partent seulement si la case est cochée, l'interrupteur allumé, l'intégration sortie de l'observation, et si aucun autre système ne pilote vos volets. Les volets peuvent être pilotés alors que le chauffage est encore en simulation.

## Période chaude et période froide

Ce ne sont pas des saisons du calendrier. La période froide est la période habituelle.

- **Période froide** : le soleil entre toujours. Aucun volet ne se ferme pour lui.
- **Période chaude** : les fenêtres exposées se ferment avant l'arrivée du soleil et se rouvrent quand il est passé. La protection joue quand la température prévue de la pièce dépasse le seuil d'activation.

Le choix **Automatique** suit les prévisions et les mesures. L'onglet **Volets** affiche la période retenue et sa raison. Vous pouvez imposer **Toujours chaude** ou **Toujours froide**.

## Les réglages

Ils sont dans l'onglet **Volets** et dans **Configurer**, **Volets roulants** : ce sont les mêmes valeurs.

- **Ouverture des pièces de vie** et **Ouverture des chambres** : heures d'ouverture au plus tôt, 07:30 et 09:00 au départ. Un volet ne s'ouvre jamais avant le lever du soleil.
- **Fermeture avant coucher du soleil en cas d'absence** : 30 minutes par défaut. La fermeture n'a lieu qu'une fois par soir.
- **Température d'activation de la protection solaire** : 20 °C par défaut. Elle reste au moins 2 °C au-dessus de la température Confort.
- **Ouverts aussi pendant une absence** : voir « Absence ».
- **Capteur de présence** (facultatif) : la fermeture du soir n'a lieu que si personne n'a été détecté de la journée.

## Les fonctions, une par une

Chaque fonction a un interrupteur dans la carte « Fonctions des volets ». Elles n'agissent que si **Piloter les volets** est coché.

| Fonction | Ce qu'elle fait | Au départ |
|---|---|---|
| Ouverture du matin | Ouvre après le lever du soleil, jamais avant l'heure réglée | active |
| Fermeture du soir | Ferme une fois par soir, avant le coucher du soleil | active |
| Protection solaire | Ferme et rouvre les fenêtres au soleil en période chaude | active |
| Respect du geste humain | Laisse un volet tranquille 2 heures après votre geste | active |
| Mode absence | Garde fermés les volets non cochés quand une zone est en Absent | active |
| Capteur de présence | Évite la fermeture du soir si quelqu'un est passé | active |
| Ouvrir tous les volets | Voir ci-dessous | éteinte |
| Fermer le dernier volet | Voir ci-dessous | éteinte |

Éteindre **Protection solaire** rouvre les volets que l'intégration avait fermés pour le soleil.

## Deux ouvertures, deux fermetures

« Ouverture du matin » ouvre toute seule, à l'heure réglée. « Ouvrir tous les volets » attend votre geste : le matin, quand vous ouvrez un volet à la main, les autres s'ouvrent aussi. Les chambres ne bougent pas, sauf si vous les avez choisies.

De même, « Fermeture du soir » ferme toute seule. « Fermer le dernier volet » attend que tous les autres soient fermés, puis ferme le dernier.

Choisissez les volets, les jours et les heures dans **Configurer**, **Volets roulants** : jusqu'à 4 règles d'ouverture et une de fermeture. Seul un geste d'une personne les déclenche, jamais un ordre de l'intégration.

## Absence

Quand une zone est en Absent, les volets pilotés restent fermés. Seuls ceux cochés **Ouverts aussi pendant une absence** vivent normalement. Un geste à la main est respecté 2 heures, puis le volet est refermé.

## Garde-fous

- Un volet bouge au plus 12 fois par jour, avec 20 minutes au moins entre deux mouvements.
- Un volet touché à la main n'est pas déplacé pendant 2 heures.
- Si un autre système pilote déjà vos volets, **Pilotage réel des volets** refuse de s'allumer. L'intégration observe seulement.
- Une alerte signale les automatisations qui commandent aussi un volet piloté. Elles ne sont jamais modifiées. Pour qu'elles ignorent les mouvements de l'intégration, testez l'état « Volet en mouvement ».
