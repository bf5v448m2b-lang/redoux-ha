# Utiliser Redoux

## Les pages de Redoux

Ouvrez **Redoux** dans la barre latérale. L'icône et les pages suivent la saison : le chauffage, ou la protection contre la chaleur.

![Les pages de Redoux en saison de chauffage et en saison de protection, avec ce qu'on y fait](images/panneau.svg)

La saison change seule. Redoux passe en protection après 5 jours sans chauffage, si la chaleur menace. Il revient au chauffage dès qu'une pièce chauffe. Vous pouvez aussi la choisir dans **Réglages**. Le chauffage et les volets fonctionnent de la même façon dans les deux cas.

Avec une pompe à chaleur, la page **Pompe à chaleur** est toujours là.

## Ouvrir les fenêtres au bon moment

En protection, l'**Accueil** donne la prochaine plage où ouvrir rafraîchit la maison. Si vous avez choisi un téléphone, Redoux envoie :

- la prévision du soir, à 21 h au départ. S'il faut ouvrir plus tôt, elle part 30 minutes avant l'ouverture ;
- une notification au bon moment, pour ouvrir puis pour refermer.

Jusqu'à 7 jours avant une forte chaleur, il conseille d'aérer si la maison garde cette fraîcheur. Désactivable dans **Réglages**.

## La semaine habituelle

Page **Programme** : choisissez la zone avec les boutons du haut. Touchez ou glissez sur les demi-heures où vous voulez avoir chaud, puis appuyez sur **Enregistrer**. Une case orange est en Confort, le reste en Éco. **Annuler** abandonne vos changements. La première fois, utilisez un compte administrateur de Home Assistant.

Au départ, une semaine type est proposée. Du mardi au vendredi, les jours suivent le lundi ; dimanche suit samedi. Un jour modifié affiche « modifié » et un lien « suivre lundi » (ou « suivre samedi »). Ce lien lui rend le programme du lundi (ou du samedi).

Une zone sans semaine enregistrée reste en hors-gel, avec une alerte.

## Les exceptions

Sous la grille, le calendrier note ce qui sort de l'ordinaire. L'intégration le lit et n'y écrit jamais.

![En haut la grille, au milieu le calendrier des exceptions, en bas le résultat](../custom_components/chauffage_predictif/schemas/semaine.svg)

Créez un événement dont le titre est un mode : Confort, Éco, Absent ou Hors-gel.

- **Vacances** : un événement Absent sur toute la durée.
- **Jour férié** : un événement Confort aux heures voulues. Indiquez l'heure où vous voulez avoir chaud, pas l'heure d'allumage.
- Plusieurs zones : le titre commence par le repère de la zone, par exemple « Jour - Absent ».

Absent et Hors-gel passent avant la grille. Entre les deux, la consigne la plus basse gagne. Un titre non reconnu est ignoré et signalé une fois.

Avec un calendrier en ligne (iCloud, Google, CalDAV), ajoutez ou modifiez l'événement dans l'application Calendrier de votre téléphone.

## Régler les températures

Page **Programme**, en bas : Confort, Éco, Absent, Hors-gel. La page **Réglages** porte **Chauffage général** (tout couper), **Pilotage réel** et **Apprentissage**, puis les réglages fins : **Durée minimale d'un cycle**, **Baisse fenêtre ouverte**, **Durée fenêtre ouverte** et **Attente du soleil**.

Avec une pompe à chaleur, les températures de la climatisation se règlent dans la page **Pompe à chaleur**.

## Les fonctions facultatives

Page **Réglages**, bouton **Fonctions** : une carte par fonction, avec son utilité et ce qu'il faut. Appuyez sur **Activer**, **Enregistrer les choix** ou **Désactiver**. L'intégration se recharge en quelques secondes, sans redémarrer Home Assistant. Désactiver une fonction garde ce qu'elle a appris. Seul un administrateur peut changer ces fonctions.

- **Climatisation** (pompe à chaleur) : voir [GUIDE_PAC.md](GUIDE_PAC.md).
- **Volets roulants** : voir [VOLETS.md](VOLETS.md).
- **Présence**, et **Délestage** des radiateurs électriques : voir [PRESENCE.md](PRESENCE.md), avec le Confort temporaire.
- **Humidité** : repère douches et nuits dans les pièces avec un capteur d'humidité.
- **Suivi des piles et du signal** : prévient avant une panne. Après un changement de pile, appuyez sur le bouton de l'appareil dans la page **Piles et signal**.
- **Essais pendant l'absence** : de courts essais de chauffe quand la maison est vide, dans la limite d'un budget d'heures.
- **Thermomètre extérieur** et **Notifications**.

> **Chauffage à eau**
>
> **Suivi du gaz** : consommation et coût par jour, semaine et mois, hors abonnement. Les relevés de GRDF arrivent 2 à 3 jours après.

## Alertes et que faire

La carte **Notifications** de la page **Réglages** règle les messages du téléphone. Chacun est désactivé, standard ou urgent. Une notification urgente s'affiche même en mode Concentration (iPhone). Chaque genre est « Activées » (à toute heure) ou « Limitées » (désactivées aux heures affichées). Les urgentes peuvent alors arriver en standard. Une panne signalée pendant ces heures part ensuite.

Les alertes apparaissent dans **Paramètres, Réparations**.

| Alerte | Que faire |
|---|---|
| Aucun calendrier choisi, ou le calendrier n'existe plus | Choisissez-en un dans l'alerte. |
| Votre calendrier ne répond plus | Rien : elle disparaît quand il répond. Le chauffage suit la grille seule. |
| Une pièce n'est dans aucune zone | Rangez-la dans une zone. |
| Un réglage est plus bas que conseillé | Remontez-le dans la page **Réglages**, ou ignorez : ce n'est pas bloquant. |
| L'apprentissage est en pause depuis trop longtemps | Appuyez sur **Reprendre** quand l'alerte le propose. |
| Beaucoup d'ordres radio | Vérifiez piles et signal dans la page **Piles et signal**. |
| Le calcul ne tourne plus | Rechargez l'intégration depuis sa page. |
| Redémarrage nécessaire | Redémarrez Home Assistant. |

> **Chauffage à eau**
>
> | Alerte | Que faire |
> |---|---|
> | Le chauffage est bloqué par sécurité | Vérifiez chaudière, vannes et thermomètres, puis **Réarmer**. |
> | Le chauffage est en pause par précaution | Attendez : il reprend seul. Après trois échecs de suite, il se bloque. |
> | Une tête a échoué à l'essai | Refaites l'essai, ou confirmez dans **Mise en service**. |
> | Le relais refuse la coupure de secours | **Désactiver** la coupure, ou mettez le relais à jour. |
> | Une automatisation touche à la chaudière ou aux têtes | Désactivez-la : elle contredit l'intégration. |

> **Radiateurs électriques**
>
> | Alerte | Que faire |
> |---|---|
> | Un radiateur a échoué à l'essai | Refaites l'essai, ou confirmez dans **Mise en service**. |
> | L'intégration ne tourne plus | Réactivez-la dans **Paramètres, Appareils et services**. |
> | Redoux éteint vos radiateurs et ne les commande plus | **Pilotage réel** vient de s'éteindre : remettez un chauffage en route. |
> | Une automatisation touche à un relais de radiateur | Désactivez-la : elle contredit l'intégration. |

> **Pompe à chaleur**
>
> | Alerte | Que faire |
> |---|---|
> | Une unité a échoué à l'essai | Refaites l'essai, ou confirmez dans **Mise en service**. |
> | Une unité ne suit pas les ordres, ou est injoignable | Essayez la télécommande, puis vérifiez le wifi et la liaison. |
> | Une programmation ou le mode vacances du fabricant est allumé | Éteignez-le dans l'application du fabricant. |
> | Une automatisation touche à une unité | Désactivez-la : elle contredit l'intégration. |
> | Deux unités sont réglées dans des modes opposés | Mettez-les dans le même mode, ou éteignez l'une des deux. |
> | La climatisation tourne sans rafraîchir | Fermez fenêtres et portes, éteignez Econo et l'œil intelligent. |
> | Une unité tenue à la main laisse une pièce froide | **Rendre la main à Redoux**, page **Pompe à chaleur**. |
> | Nombre d'ordres du jour atteint | Rien : tout reprend à minuit. |
> | Redoux ne pilote plus vos unités | Réactivez l'intégration : les unités gardent leur dernier réglage. |

## Questions fréquentes

### La pièce tient-elle sa température ?

Page **Pièces**, **Dernières 24 heures** : l'écart habituel et le plus grand dépassement pendant le Confort. La première heure de chaque Confort ne compte pas.

### Pourquoi une pièce ne chauffe pas ?

Page **Pièces** : la ligne « Pourquoi ? » donne la raison.

### Une panne ou un essai à la main fausse l'apprentissage

Allumez **Mesures perturbées** (page **Réglages**). Éteignez-le seulement quand rien ne chauffe et qu'aucune chauffe n'est prévue dans les 2 heures.

### Comment mesurer l'orientation d'une fenêtre ?

Placez la boussole du téléphone face à la vitre et relevez l'angle.

![Une rose des vents pour choisir l'orientation de la vitre](../custom_components/chauffage_predictif/schemas/orientation.svg)

### Comment ajouter une pièce ou une fenêtre ?

Depuis la page de l'intégration : ajoutez la pièce, ou **Reconfigurer** l'existante.

### Comment revenir à la simulation ?

Éteignez **Pilotage réel**. Redoux arrête le chauffage, puis n'envoie plus aucun ordre : remettez votre ancien chauffage en route, sinon la maison n'est plus chauffée. Avec une pompe à chaleur, les unités gardent leur dernier réglage.

### Combien de temps pour apprendre ?

L'intégration part de valeurs moyennes et s'affine pièce par pièce, au fil des semaines. Le modèle précis ne sert qu'après 7 jours d'apprentissage.

### Puis-je garder la mémoire d'un ancien système de chauffage ?

Oui : **Configurer**, **Mémoire apprise**. Rien n'est effacé, l'ancienne mémoire est archivée.

### Un compte Claude est-il nécessaire ?

Non. Une aide facultative existe : [VOLET_CLAUDE.md](VOLET_CLAUDE.md).

Pour comprendre les décisions : [FONCTIONNEMENT.md](FONCTIONNEMENT.md).
