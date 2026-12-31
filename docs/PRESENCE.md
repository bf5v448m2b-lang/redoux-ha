# Présence, Confort temporaire et délestage

## Confort temporaire

Page **Accueil**, carte « Confort temporaire » : un interrupteur par zone. Il met la zone en Confort pour la **Durée demandée**, même pendant une absence. Éteignez-le pour revenir au programme.

Si un Confort prévu commence moins d'une heure après, la zone reste en Confort entre les deux.

Avec un plancher chauffant, la durée proposée est de 4 heures : la chaleur met plusieurs heures à arriver. Pour les autres chauffages, 2 heures.

Rien n'est écrit dans vos calendriers.

## Présence

Fonction facultative. Quand quelqu'un est là en dehors des heures de Confort, sa zone passe en Confort :

- **le matin**, jusqu'à 14 h ;
- **l'après-midi**, jusqu'au Confort du soir, sans arrêt entre les deux. Sans Confort prévu le soir, jusqu'à 22 h.

Une présence vue entre 13 h et 14 h compte pour l'après-midi : une heure de chauffage ne servirait à rien. Si quelqu'un était déjà là le matin, c'est ce qui se passe après 14 h qui décide de la suite. Cette heure, 14 h au départ, est le réglage **Début de l'après-midi** dans **Configurer**, **Présence**.

### Ce qui montre une présence

- **Un volet manœuvré sur place.** Les volets déclarés dans vos fenêtres sont suivis sans rien régler.
- **Un autre appareil actionné sur place**, si vous l'ajoutez : interrupteur, lumière, bouton, ouverture.
- **Un capteur de présence**, actif 5 minutes, ou deux fois en une demi-heure. Un passage bref ne compte pas.

Chaque appareil compte pour la zone de sa pièce. S'il n'est pas dans une fenêtre déclarée, rangez-le dans la bonne pièce de Home Assistant.

### Ce qui ne compte pas

- Un ordre passé par Home Assistant : écran, application Home Assistant, assistant vocal, automatisation, scène, autre intégration. La personne est peut-être ailleurs.
- Un appareil qui agit à la même minute presque chaque jour. C'est une horloge.
- Ce qui se passe la nuit, après le Confort du soir, pendant la demi-heure qui suit un Confort (vous partez) et pendant l'heure qui en précède un (il se prépare déjà).
- Ce qui se passe pendant une absence prévue, sauf si vous cochez **Détecter aussi pendant une absence prévue**.
- Une maison vide, si vous indiquez les **Personnes de la maison** : le programme reprend un quart d'heure après le dernier départ.

Éteindre le Confort temporaire d'une zone arrête aussi la présence, jusqu'à la demi-journée suivante.

### Les limites

Un volet ouvert au moment de partir, plus d'une demi-heure après la fin du Confort, chauffe la zone pour rien jusqu'à 14 h. Allongez **Attente après un Confort**, ou indiquez les personnes de la maison.

Un ordre donné dans l'application du fabricant du volet, ou par ses propres programmations, ne passe pas par Home Assistant. Redoux le prend pour un geste sur place. Commandez plutôt ces volets depuis Home Assistant. Une minuterie intégrée à un volet est prise pour une personne les trois premiers jours.

> **Radiateurs électriques**
>
> ## Délestage
>
> Quand la maison dépasse la puissance choisie, Redoux met des radiateurs en attente, en commençant par les pièces les moins froides. Il les rallume un par un, après 3 minutes au moins. Si la maison consomme beaucoup pendant longtemps, chaque pièce chauffe à son tour.
>
> Il faut un compteur qui donne la puissance de toute la maison à Home Assistant, au moins une fois par minute. Choisissez-le dans **Configurer**, **Délestage**, avec une limite un peu plus basse que votre abonnement.
>
> Si le compteur ne répond plus pendant 10 minutes, le délestage s'arrête et une alerte le dit. Le disjoncteur reste la seule protection de votre installation. En simulation, le délestage ne touche à aucun radiateur.

Ces fonctions ont été testées en simulation. Suivez leur journal les premiers jours.
