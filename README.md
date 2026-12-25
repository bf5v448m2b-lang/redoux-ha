# Redoux pour Home Assistant

<img src="custom_components/chauffage_predictif/brand/icon.png" width="160" alt="Une maison : volet fermé au soleil côté été, neige qui fond et fenêtre éclairée côté hiver">

**La bonne température à l'heure voulue en hiver, une maison protégée de la surchauffe en été.**

Un redoux, c'est la température qui remonte en plein hiver. Chez vous, il arrive à l'heure voulue.

Vous dites quand vous voulez avoir chaud. Redoux apprend comment chaque pièce chauffe et refroidit, suit la météo, puis allume juste au bon moment. Il évite de chauffer plus tôt qu'il ne faut, pour la planète comme pour la facture.

- **Anticipation.** La chauffe démarre plus tôt par grand froid, plus tard quand le soleil va aider. Elle s'arrête avant la fin quand la chaleur déjà stockée suffit.
- **Apprentissage.** Pour chaque pièce, l'intégration mesure la vitesse de montée, le temps de réaction du chauffage, les pertes selon la température extérieure et le soleil reçu. Elle part de valeurs moyennes, puis s'affine au fil des semaines.
- **Calendrier.** Vous réglez la semaine de chaque zone (Confort ou Éco) dans une grille horaire, et les exceptions, comme les vacances, dans un calendrier de Home Assistant.
- **Volets (facultatif).** L'intégration lit leur position pour savoir combien de soleil entre. Elle peut aussi les piloter : ouverture le matin, fermeture le soir. Quand une pièce aurait trop chaud, elle ferme ses volets avant l'arrivée du soleil, puis les rouvre quand il est passé.
- **Surveillance.** Chaque chauffe doit faire monter la température. Sinon, l'intégration s'arrête et vous prévient.

Au départ, rien n'est commandé : l'intégration observe et note ce qu'elle aurait fait. Vous activerez le pilotage réel plus tard, quand ses décisions vous paraîtront justes.

**Nouveau en 0.4.0**

- **Présence (facultatif).** Quelqu'un est là en dehors des heures prévues : sa zone passe en Confort.
- **Pompe à chaleur.** Vos splits chauffent et, si vous le voulez, rafraîchissent. La télécommande reste à vous. Testé en simulation seulement.

**Version bêta.** Relisez ses décisions en simulation avant de lui confier votre chauffage.

![Du matériel au pilotage réel, en sept étapes](docs/images/parcours.svg)

## Quel guide lire

Il faut Home Assistant 2026.12 ou plus récent, une clé Zigbee et un thermomètre par pièce. L'intégration s'installe depuis le Marketplace de Home Assistant et se règle depuis l'interface, sans fichier à éditer.

| Votre chauffage | Guide |
|---|---|
| Plancher chauffant ou radiateurs à eau, avec chaudière | [GUIDE_EAU.md](docs/GUIDE_EAU.md) |
| Radiateurs électriques | [GUIDE_ELECTRIQUE.md](docs/GUIDE_ELECTRIQUE.md) |
| Pompe à chaleur air/air (splits), testée en simulation seulement | [GUIDE_PAC.md](docs/GUIDE_PAC.md) |

Ensuite : [UTILISATION.md](docs/UTILISATION.md) au quotidien, [VOLETS.md](docs/VOLETS.md) pour les volets, [PRESENCE.md](docs/PRESENCE.md) pour la présence et le délestage, [MATERIEL_EAU.md](docs/MATERIEL_EAU.md) pour les détails du matériel à eau, [FONCTIONNEMENT.md](docs/FONCTIONNEMENT.md) et [POURQUOI.md](docs/POURQUOI.md) pour comprendre.

## Sécurité

L'intégration commande votre chauffage. Un ordinateur peut planter, un relais peut rester collé, une liaison radio peut tomber : les sécurités de votre installation doivent rester en place et fonctionner sans Home Assistant.

Avant le pilotage réel, lisez la partie « Sécurité » de votre guide et faites les essais : [chauffage à eau](docs/GUIDE_EAU.md#sécurité), [radiateurs électriques](docs/GUIDE_ELECTRIQUE.md#sécurité) ou [pompe à chaleur](docs/GUIDE_PAC.md#sécurité). Vous installez et utilisez cette intégration sous votre responsabilité, sans garantie.

## Aide de Claude (facultative)

Avec un compte Claude, vous pouvez ajouter une aide au dépannage et un suivi de 30 jours, en lecture seule : [VOLET_CLAUDE.md](docs/VOLET_CLAUDE.md), [DIAGNOSTIC_1ER_MOIS.md](docs/DIAGNOSTIC_1ER_MOIS.md). Le compte Claude n'est jamais nécessaire au chauffage.

## Dépôt

`custom_components/chauffage_predictif/` : l'intégration. `suivi/` et `outils/` : l'aide de Claude et les outils. `tests/`, `tests_ha/` : les tests. `docs/` : la documentation, dont [la méthode de travail](docs/METHODE.md).

## Licence

[MIT](LICENSE) : libre de l'utiliser, de le modifier et de le partager.
