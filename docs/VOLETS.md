# Les volets roulants

L'intégration lit la position de vos volets. Si vous le demandez, elle les pilote : ouverture le matin, fermeture le soir, protection contre la chaleur.

![Période chaude : le volet se ferme avant le soleil puis se rouvre. Période froide : le soleil entre](../custom_components/chauffage_predictif/schemas/volets.svg)

## Ce qu'il vous faut

- **Vos volets doivent apparaître dans Home Assistant comme des entités de type « Volet »**, que vous pouvez ouvrir et fermer depuis Home Assistant.
- **Ils doivent indiquer leur position.**
- Sans la position, l'intégration ne voit pas quand vous bougez un volet à la main et ne peut pas respecter votre choix.
- Somfy : box TaHoma, intégration Overkiz de Home Assistant. Les moteurs io-homecontrol indiquent leur position. Les moteurs RTS ne l'indiquent pas.
- Bubendorff ou Legrand : box iDiamant with Netatmo, intégration Netatmo de Home Assistant.
- Volets filaires : un module de volet roulant Zigbee posé derrière l'interrupteur.

## Mettre en route

1. Dans l'écran de chaque pièce, déclarez le volet de chaque fenêtre. Sur la page de l'intégration, utilisez **Reconfigurer** sur la pièce.
2. Ouvrez **Configurer**, **Volets roulants**. Cochez **Piloter les volets** et choisissez les volets concernés. Les autres restent à vous.
3. Laissez l'intégration noter ce qu'elle ferait, pendant quelques jours. Le journal du capteur « Volets » donne les 40 dernières décisions. Exemple : « Aurait fermé Baie du séjour : soleil sur la vitre ».
4. Si les décisions vous conviennent, allumez **Pilotage réel des volets** (page **Volets**), éteint au départ.

Les ordres partent seulement si la case est cochée, l'interrupteur allumé, l'observation terminée et si aucun autre système ne pilote vos volets. Le chauffage peut rester en simulation.

## La protection solaire

En période **Automatique**, l'intégration prévoit la température de chaque pièce sur deux jours, volets ouverts.

- Elle reste sous sa limite : le soleil entre.
- Elle la dépasserait : les volets utiles se ferment avant l'arrivée du soleil, puis se rouvrent quand il est passé.
- Moins de 12 °C dehors en moyenne sur ces deux jours : aucun volet ne se ferme pour le soleil.

La limite est le réglage « Température maximale ». Montez-la si une pièce est trop sombre. Trois exceptions :

- Sans le soleil, la pièce aurait besoin de chauffage : la limite monte à 25 °C.
- Une forte chaleur est annoncée : la limite baisse d'un degré.
- Redoux climatise ([pompe à chaleur](GUIDE_PAC.md)) : la limite reste 1 °C sous le Confort de la climatisation.

La page **Volets** affiche **Période chaude** si une protection est prévue, **Période froide** sinon, et dit pourquoi. Exemple : « Séjour atteindrait 26,4 °C au soleil, pour une limite de 25 °C ».

Vous pouvez aussi imposer la période :

- **Toujours chaude** : les volets au soleil se ferment.
- **Toujours froide** : aucun volet ne se ferme pour le soleil.

La prévision utilise ce que l'intégration a appris de chaque pièce, sinon une estimation d'après ses vitres. Elle ne compte jamais sur une aération. Sans prévisions horaires, seules les fortes chaleurs comptent.

Redoux dit aussi quand ouvrir et refermer les fenêtres : voir [Ouvrir les fenêtres au bon moment](UTILISATION.md#ouvrir-les-fenêtres-au-bon-moment). N'installez pas l'intégration « À la fraîche » en plus : elle fait la même chose, pour les maisons que Redoux ne chauffe pas.

## Les réglages

Dans la page **Volets** ou dans **Configurer**, **Volets roulants** : mêmes valeurs.

- **Ouverture des pièces de vie** et **Ouverture des chambres** : heures d'ouverture au plus tôt, 07:30 et 09:00 au départ. Un volet ne s'ouvre jamais avant le lever du soleil.
- « Fermeture du soir : minutes avant le coucher du soleil » : 30 au départ.
- « Température maximale » : la limite de chaque pièce en été, 20 °C au départ et toujours au moins Confort + 2 °C.
- **Capteur de présence** (facultatif) : la fermeture du soir n'a lieu que si personne n'a été détecté de la journée.

## Les fonctions, une par une

Chaque fonction a un interrupteur dans la carte « Fonctions des volets ». Elles n'agissent que si **Piloter les volets** est coché.

| Fonction | Ce qu'elle fait | Au départ |
|---|---|---|
| Ouverture du matin | Ouvre après le lever du soleil, jamais avant l'heure réglée | active |
| Fermeture du soir | Ferme avant le coucher du soleil si personne n'est passé de la journée | active |
| Protection solaire | Ferme avant le soleil si la pièce aurait trop chaud, puis rouvre | active |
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

Quand une zone est en Absent, les volets pilotés restent fermés. Seuls ceux cochés **Ouverts aussi pendant une absence** continuent de s'ouvrir et de se fermer. Un volet que vous ouvrez à la main reste ouvert 2 heures, puis se referme.

## Garde-fous

- Un volet bouge au plus 12 fois par jour, avec 20 minutes au moins entre deux mouvements.
- Un volet s'ouvre ou se ferme en entier. Excluez stores bannes et brise-soleil : ils craignent le vent.
- Si un autre système pilote déjà vos volets, **Pilotage réel des volets** refuse de s'allumer.
- Une alerte signale les automatisations qui commandent aussi un volet piloté. Elles ne sont jamais modifiées. Pour qu'elles ignorent les mouvements de l'intégration, testez l'état « Volet en mouvement ».
