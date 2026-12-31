# Comment les décisions sont prises

Cette page est pour les curieux. Rien n'y est à régler.

L'intégration décide quand allumer pour atteindre la température demandée à l'heure demandée, en dépensant le moins d'énergie possible. Tout ce qui dépend de la maison vient de la configuration saisie dans l'assistant. Une entrée mal formée est refusée avec un message clair, ou signalée dans les alertes de Home Assistant.

> **Chauffage à eau**
>
> L'intégration commande un relais pour la chaudière et des têtes thermostatiques, utilisées comme des vannes. Le gaz, la chaudière et les têtes ne concernent que ce type.

> **Radiateurs électriques**
>
> L'intégration commande un relais par radiateur. Il n'y a ni chaudière ni tête. Elle crée un thermostat par relais : une consigne haute l'allume, une consigne basse l'éteint. Avec une consigne intermédiaire, le relais suit le thermomètre de la pièce ; sans mesure, il reste éteint. Ces thermostats n'obéissent que si **Pilotage réel** et **Chauffage général** sont allumés, et pendant l'essai des radiateurs. Sinon, ils refusent les ordres et montrent l'état du relais.

> **Pompe à chaleur air/air**
>
> Le calcul décide quand et à combien chauffer chaque pièce, puis traduit cela en ordres aux unités, qui règlent elles-mêmes leur puissance. Les unités d'un même groupe extérieur sont toutes en chaud ou toutes en froid. La télécommande garde la priorité ([GUIDE_PAC.md](GUIDE_PAC.md)). Testé en simulation seulement.

## Les quatre rôles

| Rôle | Ce qu'il fait |
|---|---|
| Calendrier | Lit la grille et les exceptions, publie le planning des 48 prochaines heures par zone |
| Collecte | Rassemble toutes les 5 minutes les prévisions, le soleil, l'humidité |
| Apprentissage | Ajuste le modèle thermique de chaque pièce |
| Régulateur | Décide à chaque passage : démarrer, arrêter, préchauffer |

Un garde-fou alerte sans piloter. Les calculs s'exécutent un à la fois, dans un ordre fixe, sans jamais bloquer Home Assistant.

## Le type de chauffage

L'assistant demande le type de chauffage. Le choix règle les valeurs de départ, pas la logique. Le modèle les remplace par des mesures dès les premières chauffes.

- **Plancher chauffant** : très inerte. La montée est de 0,3 à 0,5 °C par heure et la dalle chauffe encore après l'arrêt. Les préchauffes durent des heures.
- **Radiateurs** : réponse rapide, retard de quelques minutes à une heure, montée de 1 à 2 °C par heure. Les radiateurs électriques sont traités comme des radiateurs.

![Un plancher réagit en plusieurs heures, un radiateur en moins d'une heure](../custom_components/chauffage_predictif/schemas/emetteurs.svg)

## Consignes et calendrier

La semaine habituelle se règle dans la grille de la page **Programme**. L'intégration l'écrit dans son propre calendrier local, créé au premier enregistrement. Le calendrier de vos exceptions est lu, jamais écrit.

Chaque zone suit la grille et les exceptions, lues ensemble. Confort l'emporte sur Éco. Absent et Hors-gel passent par-dessus ; entre les deux, la consigne la plus basse gagne. Les événements non reconnus sont ignorés. Si la lecture d'un calendrier échoue, le planning précédent est gardé 24 heures au plus. Si un seul des deux répond, il reste lu et une alerte signale que l'autre manque.

Un instant sans aucune consigne, par exemple une grille jamais enregistrée, donne un hors-gel et une alerte.

![La grille, le calendrier des exceptions et le résultat](../custom_components/chauffage_predictif/schemas/semaine.svg)

## La préchauffe

Pour être à la température Confort à l'heure dite, l'intégration calcule :

    durée = écart / (vitesse de montée + soleil attendu) + retard de réponse

Elle cherche la durée la plus courte qui arrive à l'heure. Il n'y a ni départ tardif ni départ inutilement tôt. Une chauffe lancée dure au moins le retard appris : sa première heure ne produit pas encore d'effet visible.

La préchauffe vise la consigne moins une tolérance de 0,5 °C par défaut. Une tolérance plus large économise de l'énergie, au prix d'un début de Confort un peu plus frais. Elle se règle dans les réglages avancés de **Configurer**.

La chauffe s'arrête avant la fin du Confort, avec une avance égale au retard appris : la chaleur stockée tient la consigne jusqu'au bout. Rien n'est chauffé pour la période suivante.

![Le chauffage démarre avant l'heure Confort et s'arrête avant la fin](../custom_components/chauffage_predictif/schemas/prechauffe.svg)

## Le soleil

Pour chaque pièce, l'intégration estime le soleil attendu sur 24 heures. Elle part des prévisions, des nuages, des fenêtres et de la position des volets. Le soleil attendu raccourcit la montée, donc retarde le départ. Si le soleil seul amène la pièce à la consigne dans la demi-heure, rien ne s'allume. L'attente est limitée : si la pièce ne se réchauffe pas comme prévu, la chauffe démarre.

## Petites pièces et pièces ouvertes

Une pièce ouverte sur une autre accepte un écart plus grand tant que l'autre est à bonne température. Le relais ne s'allume que si au moins une pièce demande de la chaleur.

> **Chauffage à eau**
>
> Avec l'option « Petite pièce : ne jamais allumer la chaudière pour elle seule », une cuisine, par exemple, chauffe en même temps qu'une autre pièce, ou juste avant son départ calculé.

## L'apprentissage

L'apprentissage ajuste des paramètres par pièce, jamais le code. Il mesure les pertes, les apports internes, le gain solaire des vitres, la vitesse de montée, le retard de réponse.

- Il oublie lentement : une mesure compte moitié moins après un mois environ.
- Il écarte les mesures faussées : fenêtre ouverte, chaleur résiduelle, écart intérieur-extérieur faible, humidité qui monte vite, saut après un changement de pile.
- Il utilise l'inertie dès la première mesure, mélangée aux valeurs de départ.
- Il ne devine rien : une position de volet inconnue est écartée.

Pour une panne ou un essai à la main, l'interrupteur **Mesures perturbées** met l'apprentissage en pause. Une alerte vous rappelle de le reprendre au bon moment.

![On met l'apprentissage en pause en cas de panne ou d'essai manuel](../custom_components/chauffage_predictif/schemas/pause_apprentissage.svg)

### Le modèle à deux réservoirs

Chaque pièce dispose aussi d'un modèle précis qui sépare l'air, qui réagit vite, et l'émetteur (le plancher ou le radiateur), qui réagit lentement. Il simule des centaines de combinaisons de puissance, de constante de temps et de retard. Il note chacune sur sa capacité à prédire la température suivante.

Il prend la main sur le modèle simple seulement si :

- 7 jours d'apprentissage se sont écoulés (réglable de 1 à 60) ;
- sur les trois dernières arrivées, l'erreur médiane est de 45 minutes au plus (20 pour des radiateurs) et inférieure à celle du modèle simple.

Il rend la main s'il se dégrade, et une notification prévient dans les deux cas. Il décide seulement de l'heure de démarrage, à 2 heures près au plus du modèle simple (1 heure pour des radiateurs). L'arrêt et les sécurités restent ceux du modèle simple.

> **Chauffage à eau**
>
> Si les têtes ont un réglage de décalage de température locale, l'intégration peut apprendre ce décalage. Après chaque période Confort, elle compare la température lue par la tête à celle du thermomètre. Les conditions sont strictes : pièce chauffée 2 des 3 derniers jours, mesures récentes, pièce proche de sa consigne, fenêtres fermées. Dès 3 mesures, le décalage appris remplace le décalage fixe. En observation et en simulation, rien n'est envoyé : la page **Pièces** affiche la valeur.

## Valeurs de départ

Les réglages chiffrés prennent une valeur conseillée à leur création. Exemples : durée minimale d'un cycle 15 minutes, attente du soleil 45 minutes, budget des essais 6 heures. Une valeur plus basse reste permise, mais la page **Accueil** et une alerte non bloquante le signalent.

## Les sécurités

- **Chauffe sans effet** : si une zone chauffe longtemps sans gagner de température, un défaut est compté. Au bout de trois défauts, le chauffage est bloqué et une notification l'indique. Un gain suffisant efface les défauts.
- **Thermomètre muet** : sans relevé depuis 120 minutes, il est traité comme muet. Un thermomètre extérieur défaillant est remplacé par la météo.
- **Autre système de chauffage** : s'il pilote pour de vrai, l'observation et la simulation restent possibles, mais le pilotage réel est refusé. S'il réapparaît en pilotage réel, celui-ci est coupé et une alerte l'explique.
- **Arrêt de l'intégration** : désactivée, supprimée ou incapable de démarrer en pilotage réel, elle coupe les relais et le signale. Un simple rechargement ne coupe rien. En simulation, elle ne coupe rien : les relais appartiennent à votre autre chauffage.
- **Ordres radio** : espacés pour ménager le réseau Zigbee, sauf une coupure de relais, toujours immédiate.
- **Mise en service** : le pilotage réel n'est possible qu'une fois la liste complète. L'essai et les 3 jours de simulation sont vérifiés automatiquement. Le reste est à cocher.

![Après plusieurs chauffes sans effet, le chauffage se bloque jusqu'à Réarmer](../custom_components/chauffage_predictif/schemas/chauffe_sans_effet.svg)

> **Chauffage à eau**
>
> Le relais ne s'allume jamais sans qu'une tête ait confirmé son ouverture. L'intégration lit l'état réel de la tête, la consigne affichée ne suffit pas. À l'arrêt, le relais s'éteint d'abord, puis les têtes se ferment, pour ne pas faire tourner le circulateur contre des vannes fermées. En pilotage réel, un relais allumé à la main sans demande de chauffe est éteint après 5 minutes ; en simulation, vous êtes seulement prévenu. Quand vous quittez le pilotage réel, le relais est éteint. Si la chaudière fonctionne seule, chaque tête reçoit une fois la température Éco. Avec la coupure de secours (facultative), le relais s'éteint seul si Home Assistant s'arrête.

> **Pompe à chaleur air/air**
>
> Sous 8 °C dans une pièce, une unité pilotée repart en chauffage. Les ordres du jour sont limités. Si Home Assistant s'arrête, chaque unité garde son dernier réglage.

> **Radiateurs électriques**
>
> Au démarrage, rien n'est commandé : la consigne s'aligne sur l'état réel du relais. Si l'intégration est désactivée pendant le pilotage réel, les relais allumés sont éteints. Quand vous éteignez **Pilotage réel** ou **Chauffage général**, les relais sont éteints, puis ne sont plus commandés : un autre chauffage peut s'en servir.

## Les fonctions facultatives

Chacune s'active depuis la page **Fonctions**. Désactiver une fonction retire seulement son option : mémoire, relevés et historique sont gardés.

- **Présence** : une personne sur place passe sa zone en Confort jusqu'à 14 h, ou jusqu'au soir ([PRESENCE.md](PRESENCE.md)). Le **Confort temporaire** le fait à la demande.
- **Délestage** (radiateurs électriques) : quand la maison consomme trop, les pièces les moins froides attendent.
- **Climatisation** (pompe à chaleur) : suit la même grille ; Confort veut dire frais l'été.
- **Humidité** : repère cuisson, douche, aération et occupation, pour écarter des mesures et ne pas chauffer pour rien.
- **Volets** : lus pour le soleil, pilotés si vous le demandez ([VOLETS.md](VOLETS.md)).
- **Piles et signal** : suit la tension, reconnaît le type de pile, apprend l'autonomie réelle et prévient avant l'arrêt. Il note aussi la qualité du signal Zigbee de chaque appareil. RSSI : bon à −65 dBm ou plus, correct à −75, faible à −85. Sans RSSI, LQI : bon à 150 ou plus, correct à 100, faible à 50.
- **Essais pendant l'absence** : de courts essais en Confort ou en Éco, là où le calendrier laisse la zone en Absent, Hors-gel ou sans événement. Jamais pendant un Confort ou un Éco programmé. Au plus 6 heures par essai et 2 essais par zone et par jour, dans la limite d'un budget d'heures.

> **Chauffage à eau**
>
> **Gaz** : lit le capteur de consommation pour calculer le coût. La journée gazière commence à l'heure du relevé du fournisseur. Une base d'eau chaude est retranchée pour isoler le chauffage.

![Pendant une absence, de courts essais Confort ou Éco dans la limite d'un budget](../custom_components/chauffage_predictif/schemas/essais_absence.svg)
