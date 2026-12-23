# Méthode de travail : architecte et codeur

Le projet se fait en deux rôles, sur deux modèles de Claude, pour tirer le meilleur du quota.

## Les rôles

- **Architecte (Opus)** : étudie, critique, décide, et écrit une **spécification autosuffisante** : le codeur n'a
  pas d'autre contexte que ce texte. Il relit ensuite le travail du codeur et **met à jour** l'installation de test (copie du dossier de l'intégration, rechargement de l'entrée ; les mises à jour des utilisateurs passent par le Marketplace de Home Assistant).
- **Codeur (Sonnet)** : code, écrit les tests, fait passer tous les bancs et rend un compte rendu. Il **ne déploie
  jamais** et ne touche ni aux réglages de la personne ni aux données apprises. Il est défini dans
  `.claude/agents/codeur.md`.
- **Contrôles quotidiens (Sonnet)** : le suivi des 30 premiers jours est en lecture seule et ne corrige rien.

## Boucle de travail

1. Opus lit l'état (journal, rapports du suivi, états publiés), formule le problème et la décision attendue.
2. Opus écrit la spécification : fichiers concernés, comportement voulu cas par cas, valeurs attendues des tests,
   contraintes du moteur (modules purs, pas d'entrée-sortie), interdits, forme du compte rendu.
3. Le codeur implémente par petits changements : un test qui échoue d'abord, puis le code, puis **tous** les bancs.
4. Opus relit le diff, relance les bancs, puis déploie : sauvegarde, copie, empreintes, rechargement, vérification
   qu'un champ propre à la nouvelle version est bien publié.
5. Le résultat est noté dans `local/JOURNAL.md`.

## Économie de quota

- Les sessions et les contrôles automatiques partagent **un seul quota** d'utilisation. Chaque contrôle quotidien
  en consomme une part : ne pas multiplier les contrôles ni les agents sans raison.
- Réserver le modèle le plus fort à ce qui demande du jugement : étude, critique, spécification, relecture.
- Confier à Sonnet ce qui se décrit précisément : implémentation, tests, tâches mécaniques.
- Une spécification précise coûte moins cher qu'un aller-retour : fichiers, comportement, tests attendus.
- Lire les fichiers par morceaux utiles ; ne pas relire ce qui a déjà été lu dans la session.
- Questions d'abord : toutes d'un coup en début de chantier, puis travail autonome et compte rendu.

## Critique du 1er mois

À la fin du suivi, la critique se fait en session interactive avec le modèle fort, à partir de
`local/DIAGNOSTIC.md` et de la grille de `docs/DIAGNOSTIC_1ER_MOIS.md` : elle aboutit à des propositions chiffrées
(ajustements des réglages avancés, corrections de code) que la personne accepte ou non avant tout codage.
