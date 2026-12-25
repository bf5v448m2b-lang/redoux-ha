# Pourquoi ces choix

Chaque choix en une ou deux phrases : ce que fait l'intégration, et pourquoi.

## Matériel et pilotage

Les quatre premiers points concernent le chauffage à eau.

- **Thermomètres de pièce séparés, jamais la mesure des têtes.** Posée sur un tuyau chaud, une tête mesure sa chaleur, pas celle de la pièce.
- **Têtes en tout ou rien (30 °C ouvert, 5 °C fermé).** Un seul régulateur module. La régulation interne d'une tête entrerait en conflit avec lui.
- **Un relais plutôt que la régulation de la chaudière.** Un seul chef d'orchestre, qui connaît la maison, évite deux régulations qui se contredisent.
- **Jamais de relais sans tête confirmée ouverte.** Un circulateur qui tourne contre des vannes fermées s'use. À l'arrêt, le relais s'ouvre d'abord.
- **État confirmé, pas consigne affichée.** Une commande perdue ne se voit que par l'état réel de l'appareil.
- **Minuterie interne du relais (facultative).** Si Home Assistant plante, le relais se coupe seul au lieu de laisser le chauffage allumé.
- **Simulation par défaut.** On lit les décisions pendant plusieurs jours avant de laisser l'intégration commander.

## Calendrier et préchauffe

- **La grille pour la semaine, le calendrier pour les exceptions.** La semaine se règle d'un doigt sur le téléphone. Les exceptions restent dans un calendrier que vous utilisez déjà, et que l'intégration ne modifie jamais.
- **Priorités.** Confort l'emporte sur Éco. Absent et Hors-gel passent par-dessus, la consigne la plus basse gagnant : c'est la lecture la plus économe et la moins surprenante.
- **Préchauffe = écart / (vitesse + soleil) + retard.** Chaque terme se mesure. Le soleil attendu retarde le départ au lieu de chauffer pour rien.
- **Tolérance d'arrivée.** Un degré de moins ou une heure de retard au début du Confort coûte moins qu'une préchauffe très en avance.
- **Préchauffe maintenue.** La première heure d'une chauffe ne produit pas d'effet visible : la couper la rendrait inutile.
- **Arrêt avant la fin.** La chaleur stockée finit le travail. Rien n'est chauffé pour l'après.

## Apprentissage

- **Mesurer ou écarter.** Une position de volet supposée introduit un biais invisible. Mieux vaut ne pas parier.
- **Oubli lent et exclusions.** Les saisons changent, la maison aussi. Une fenêtre ouverte ou une cuisson fausserait les pertes.
- **Inertie utilisée dès la première mesure.** Attendre dix cycles gâche les premiers jours. Le mélange avec les valeurs de départ donne un résultat utile tout de suite.
- **Le modèle apprend, le code reste stable.** L'inertie selon la météo, le soleil et les volets se déduit des mesures.
- **Mesures mises de côté.** Un changement de pile ou une perturbation radio produit un saut qui n'est pas thermique.
- **Deux réservoirs.** L'air réagit vite, l'émetteur lentement. Un seul réservoir se trompe après l'arrêt.
- **Prise de main seulement si le modèle est plus précis.** Il doit prouver sur des arrivées passées qu'il fait mieux. Il rend la main s'il se dégrade.

## Soleil et météo

- **Attente du soleil bornée.** Sans limite, un ciel qui se couvre laisserait la pièce froide.
- **Volets lus, pas supposés.** Un volet fermé retient l'essentiel de l'apport.
- **Seconde source de nébulosité.** Les prévisions de soleil seules sont trop optimistes.

## Pannes et sécurité

- **Panne partielle, jamais d'aveuglement.** Thermomètre muet, extérieur remplacé par la météo, calendrier précédent gardé. Le chauffage ne doit ni se bloquer ni tourner à l'aveugle.
- **Chauffe sans effet comptée depuis le minimum.** Une pièce qui descend d'abord un peu ne doit pas être punie.
- **Un garde-fou qui alerte sans piloter.** Un second régulateur créerait un second chef.

## Pompe à chaleur

- **La télécommande décide.** La personne dans la pièce sait ce qu'elle ressent : un écart d'un degré est accepté, au-delà la consigne revient après 3 minutes.
- **Un seul mode par groupe extérieur.** Deux unités en chaud et en froid ne peuvent pas tourner ensemble.
- **L'aération n'est jamais supposée.** Personne n'aère à coup sûr, ni pendant que la climatisation tourne.

## Pièces et logiciel

- **Pièces ouvertes sur une autre.** Chauffer une chaudière pour une petite pièce coûte plus qu'il ne rapporte.
- **Journée gazière.** Le fournisseur relève sur sa propre journée : comparer sur minuit-minuit donne des écarts artificiels.
- **Intégration native plutôt que scripts.** Une personne sans connaissance technique peut l'installer sans éditer de fichier. Le moteur est le même code que la version d'origine : des scénarios rejoués le prouvent.
- **Constantes par type de chauffage.** Un plancher et un radiateur diffèrent d'un facteur 5 à 10. Des valeurs de départ de la bonne échelle évitent de mauvais premiers jours.
