# Diagnostic du premier mois

Pendant les 30 premiers jours, un contrôle quotidien (Claude Code, **en lecture seule**) collecte les mesures de
l'installation et les range dans `local/` : rapports (`local/rapports/`), cycles (`local/cycles.md`), bilans
(`local/quotidien/`, `local/quotidien.csv`) et données brutes (`local/donnees/`). Le dernier jour, il écrit
`local/DIAGNOSTIC.md` en suivant la grille ci-dessous. La critique finale se fait ensuite en session interactive
(voir `METHODE.md`) : c'est là, et seulement là, que le code, la configuration ou les réglages peuvent changer.

Principe : on compare des **mesures** à des **repères**. Une valeur non mesurée est notée « non mesurée » ; on ne
l'estime jamais. Les valeurs de départ de l'émetteur viennent de la configuration de l'intégration (émetteur et réglages avancés) ; le
rapport de collecte les affiche à côté des valeurs apprises.

## Forme de `local/DIAGNOSTIC.md`

1. **Résumé** (10 lignes au plus) : ce qui fonctionne, ce qui ne fonctionne pas, les trois propositions principales.
2. **Une section par point de la grille** (ci-dessous), chacune avec : les chiffres du mois (par pièce), le repère,
   la lecture (conforme / à surveiller / à corriger) et, si utile, la proposition.
3. **Propositions de réglages** : tableau `réglage avancé | valeur actuelle | valeur proposée | mesure qui la
   justifie | effet attendu`. Seuls les réglages de la liste fermée des « réglages avancés » (Configurer) sont proposés ; tout autre
   changement est décrit comme une correction de code à traiter en session interactive.
4. **Questions** pour l'utilisateur (confort ressenti, usages, pièces à traiter différemment).

## Grille de critique

### 1. Valeurs apprises par pièce et leur dispersion
- Donnée : l'état interne « modele » (`lire_etat` : vitesse de montée, retard de réponse, dérive après l'arrêt, nombre de
  mesures, confiance, erreur de prévision à 1 h), relevée chaque jour dans `local/donnees/`.
- Lecture : une valeur apprise stable d'un jour à l'autre avec un nombre de mesures croissant est fiable ; une valeur
  qui oscille ou une pièce sans mesures suffisantes est signalée. Comparer chaque valeur à celle de départ de
  l'émetteur : un écart important signale un mauvais point de départ (proposition de réglage) ou une pièce atypique.
- Conclure par pièce : appris et stable / en cours d'apprentissage / bloqué (avec la raison publiée).

### 2. Erreur de prévision à 1 h
- Donnée : `erreur_1h` par pièce, évolution sur le mois.
- Réserve : la confiance affichée est mesurée sur les périodes calmes, hors chauffe (95 % peut correspondre à 0,3-0,4 °C d'erreur à 3 h). Juger aussi l'erreur à 3 h du modèle air + dalle.
- Lecture : doit diminuer puis se stabiliser. Une erreur qui reste élevée dans une pièce désigne une influence mal
  prise en compte (soleil, humidité, pièce ouverte sur une autre, tête qui se referme).

### 3. Préchauffes : prévu et réalisé
- Donnée : pour chaque cycle de `local/cycles.md`, démarrage calculé, début réel, arrivée à la cible, début de
  l'événement.
- Lecture : **avance** = gaz perdu (la pièce est à la cible avant l'heure et le reste en chauffant ou en dérivant) ;
  **retard** = confort manqué (la pièce n'a pas atteint la cible au début de l'événement). Donner pour chaque pièce la
  moyenne, la dispersion, le pire cas et la tendance sur le mois. Une tendance qui se resserre prouve
  l'apprentissage ; une avance systématique ou un retard systématique appelle une correction du retard ou de la
  vitesse de départ.

### 4. Retard de réponse et vitesse de montée
- Donnée : valeurs mesurées par pièce (cycles, état interne « modele ») et valeurs de départ de l'émetteur.
- Lecture : pour des radiateurs, le retard est court et la montée rapide ; pour un plancher, long et lente. Si les
  mesures s'écartent nettement des valeurs de départ, proposer les valeurs mesurées en réglages avancés (retard,
  vitesse, durée maximale de préchauffe, durées de dérive).

### 5. Arrêts anticipés, pics et dérive
- Donnée : heure et température de l'arrêt, pic atteint, dérive après l'arrêt, dépassement de la cible.
- Lecture : un pic au-dessus de la cible = chaleur (donc gaz) en trop, l'arrêt est trop tardif ; une pièce qui retombe
  sous la cible avant la fin de l'événement = arrêt trop précoce. Chiffrer le dépassement maximal et la durée passée
  au-dessus de la cible.

### 6. Modèle air + dalle : précision et prise de main
- Donnée : l'état interne « modele_dalle » (cycles appris, écarts moyens, comparaisons, pièces prêtes à prendre la
  main, durée de passage).
- Lecture : comparer, cycle par cycle, la prévision d'arrivée et d'évolution du modèle air + dalle à celle du modèle
  actuel et à la mesure ; dire lequel est le plus juste, pièce par pièce. Dire pour chaque pièce si le critère de
  prise de main est atteint (7 jours d'apprentissage, erreur médiane d'arrivée de 45 min au plus et meilleure que le modèle simple) et depuis quand. Vérifier que la durée de passage reste faible pour l'ordinateur hôte.

### 7. Sécurités
- Donnée : défauts de chauffe, verrou, pauses, coupures de têtes refermées, alertes du garde-fou, erreurs du journal
  de HA, thermomètres muets.
- Lecture : pour chaque déclenchement, dire s'il était justifié (cause réelle constatée) ou à tort (cause absente) ;
  un déclenchement à tort est la priorité de correction, car il prive la maison de chauffage ou masque un vrai
  défaut. Vérifier aussi les sécurités qui **auraient dû** se déclencher et ne l'ont pas fait (relais en marche
  sans demande, marche continue trop longue).

### 8. Têtes et relais (matériel)
- Donnée : `hvac_action` publié ou non par chaque tête, concordance entre l'ouverture demandée et la chauffe
  constatée, démarrages du relais par jour.
- Lecture : une tête qui ne publie pas `hvac_action` impose `confirmation: aucune` (risque signalé) ; une tête qui se
  referme seule alors que son radiateur chauffe doit être décrite (pièce, heures, température) pour décider d'un
  décalage ou d'un autre réglage. Chercher en particulier les têtes qui se referment radiateur chaud pendant les
  premiers jours de pilotage réel (30 min de chauffe sans fermeture spontanée).

### 9. Consommation
- Donnée : heures de marche du relais par jour, démarrages, et, si l'option de gaz est active, kWh par jour, base
  hors chauffage et coût horaire mesurés, écart à l'attendu (`local/quotidien.csv`).
- Lecture : consommation par jour en regard de la température extérieure moyenne ; part de chauffe « inutile »
  (pièce déjà à la cible, dépassement, avance de préchauffe, mode Absent) et son poids estimé **à partir de mesures
  seulement**. Sans option de gaz : se limiter aux heures de marche.

### 10. Confort
- Donnée : température de chaque pièce principale au début de chaque Confort et une heure après (bilans
  quotidiens), pièces ouvertes sur une autre.
- Lecture : part des débuts de Confort où la pièce est dans la tolérance du bilan ; pièces systématiquement en
  retard ; confort ressenti à demander à l'utilisateur.

## Propositions de réglages : règles

- Une proposition = une valeur chiffrée + la mesure qui la justifie + l'effet attendu ; jamais « à ajuster ».
- Toujours donner le nombre de cycles de la pièce et leur dispersion ; si la dispersion est du même ordre que
  l'écart proposé, écrire « à reprendre plus tard » plutôt que de proposer.
- Les valeurs sont celles de la liste fermée des réglages avancés de l'intégration ; les autres cas sont des
  corrections de code, traitées en session interactive avec le bilan de ce diagnostic.
