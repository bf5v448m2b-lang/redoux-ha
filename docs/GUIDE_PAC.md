# Guide de la pompe à chaleur air/air

Des unités murales ou des consoles (« splits »), en chauffage l'hiver et en climatisation l'été, si vous le voulez. Autres chauffages : [GUIDE_EAU.md](GUIDE_EAU.md), [GUIDE_ELECTRIQUE.md](GUIDE_ELECTRIQUE.md).

> Ce type de chauffage a été testé en simulation, jamais sur un vrai appareil. Relisez les décisions de Redoux avant de lui confier vos unités, et gardez une télécommande à portée de main.

## 1. Ce qu'il vous faut

Home Assistant 2026.12 ou plus récent, avec vos appareils rangés par pièce.

![Pour tous, une clé Zigbee et un thermomètre par pièce ; pour la pompe à chaleur, des unités reliées à Home Assistant](../custom_components/chauffage_predictif/schemas/prerequis_pac.svg)

- Des unités visibles dans Home Assistant comme des thermostats. Toute marque convient si son intégration permet de les allumer, de les éteindre et de les régler.
- Un thermomètre par pièce, vers 1,5 m de haut, loin du soleil direct et du souffle de l'unité. Celui de l'unité mesure l'air près du plafond : Redoux apprend l'écart et corrige la consigne.

### Sécurité

Redoux agit comme une télécommande. Les protections de la pompe à chaleur restent dans l'appareil et fonctionnent sans Home Assistant.

- Si Home Assistant ou Internet s'arrête, chaque unité garde son dernier réglage. Rien ne l'éteint à votre place.
- L'entretien, le branchement et le fluide sont l'affaire d'un professionnel.

Vous installez et utilisez cette intégration sous votre responsabilité, sans garantie.

## 2. Relier les unités à Home Assistant

### Unités Daikin récentes : par Onecta

C'est le cas normal pour les unités FTXA-C (Stylish). Leur wifi intégré, dans les versions connues à ce jour (jusqu'à 2.6.3), ne permet aucune commande directe par votre réseau. Les ordres passent par Internet.

![Les ordres vont de Redoux à Home Assistant, aux serveurs de Daikin, puis aux unités ; l'état revient par le même chemin](images/pac_liaison.svg)

1. Dans l'application Onecta, ajoutez chaque unité. Prenez le wifi 2,4 GHz et un mot de passe sans caractère spécial.
2. Créez un compte sur `developer.cloud.daikineurope.com`, avec la même adresse et la même façon de vous connecter que dans Onecta.
3. Sur ce site, créez une application. Adresse de retour : `https://my.home-assistant.io/redirect/oauth`. Notez l'identifiant et le secret, sans les donner à personne.
4. Dans le Marketplace de Home Assistant, installez « Daikin Onecta », version 6 ou plus récente, puis redémarrez Home Assistant.
5. **Paramètres, Appareils et services, Ajouter une intégration**, « Daikin Onecta » : saisissez l'identifiant et le secret, puis acceptez l'accès.

C'est bon quand chaque unité apparaît et change de température depuis Home Assistant.

Daikin permet 200 échanges par jour. Lire l'état des unités en prend environ la moitié, avec les réglages d'origine de l'intégration. Redoux s'arrête à 60 pour ses ordres et en garde 10 pour les fenêtres ouvertes et le gel. Un réglage fait à la télécommande peut mettre 10 à 30 minutes à apparaître.

### Autres unités

Certaines unités Daikin plus anciennes et d'autres marques se commandent directement par votre réseau. C'est plus rapide et cela fonctionne sans Internet. Essayez l'intégration de votre marque dans Home Assistant.

La version du wifi, ou « firmware », se lit dans les informations de l'unité dans Onecta et, une fois l'unité reliée, sur la page de l'appareil dans Home Assistant.

## 3. Éteindre les autres programmations

1. Éteignez les programmations horaires dans l'application du fabricant et les minuteries de chaque télécommande (voyant orange). Redoux ne voit pas ces minuteries.
2. Éteignez l'œil intelligent (détecteur de mouvement) sur chaque unité Daikin : après 20 minutes sans mouvement, il décale la température de 2 °C en chauffage et de 1 ou 2 °C en climatisation, sans le dire à Home Assistant.
3. Éteignez le mode vacances d'Onecta. Pour vos absences, utilisez **Absent** dans votre programme.
4. Demandez à votre installateur de laisser éteinte la fonction « local prioritaire ». Allumée, elle donne à une seule unité le choix du mode.

Les unités d'un même groupe extérieur chauffent ou rafraîchissent ensemble. La première allumée impose son mode. Redoux arrête donc toutes les unités avant de changer de mode.

![Pour passer du froid au chaud, toutes les unités s'arrêtent, puis celles qu'il faut repartent en chaud](images/pac_un_mode.svg)

Un voyant clignotant sur une unité allumée dans l'autre mode n'est pas une panne : elle attend.

## 4. Installer et répondre à l'assistant

Installez « Warm Spell (Redoux) » comme au [chapitre 2 du guide électrique](GUIDE_ELECTRIQUE.md#2-installer). Puis **Paramètres, Appareils et services, Ajouter une intégration**, « Warm Spell (Redoux) » : 15 minutes.

1. « Bienvenue » : laissez cochée **Commencer en observation (recommandé)**.
2. « Ce que vous voulez » : **Pompe à chaleur air/air (splits)**.
3. « Sécurité : à lire avant de continuer » : lisez, puis cochez la case.
4. « Pièce 1 sur N », puis les suivantes : nom, thermomètre, **Unités de cette pièce**, fenêtres.
5. « Groupe extérieur » : laissez la case décochée si toutes vos unités sont sur le même appareil extérieur.
6. Aux autres écrans, gardez les choix proposés.

Ouvrez ensuite **Redoux** dans la barre latérale, page **Programme**. Touchez les demi-heures de Confort, puis **Enregistrer**. Sans cela, la maison reste en hors-gel. La première fois, utilisez un compte administrateur de Home Assistant.

## 5. Simuler, essayer, piloter

1. **Configurer**, **Mode de marche**, cochez **Passer à la simulation**. Pendant 3 jours, Redoux note ce qu'il aurait fait. Vous continuez à régler vos unités.
2. Lisez la page **Pompe à chaleur** : le mode, une ligne par unité avec sa raison, les ordres du jour et le journal.
3. **Configurer**, **Essai des unités**, par moins de 24 °C dehors et sans unité en climatisation. Restez à côté pour sentir l'air chaud.
4. **Configurer**, **Mise en service** : cochez les programmations éteintes si c'est vrai.
5. Page **Réglages** : allumez **Pilotage réel**.

![On demande à l'unité de chauffer, elle montre l'ordre reçu, puis retrouve son état d'avant](../custom_components/chauffage_predictif/schemas/essai_pac.svg)

Éteignez **Pilotage réel** pour revenir en arrière : les unités gardent leur dernier réglage, à vous de les changer.

### La télécommande reste la vôtre

| Vous changez | Ce que fait Redoux |
|---|---|
| Arrêt | L'unité reste arrêtée jusqu'au prochain Confort, ou jusqu'à ce que vous la rallumiez. |
| Mode | Il le garde et ne règle que la température. Il reprend la main au début d'une absence, ou après 2 heures si ce mode prive des pièces de chauffage ou de fraîcheur. |
| Mode automatique | Après 3 minutes, il met le chauffage ou la climatisation : l'automatique du fabricant changerait de mode tout seul. |
| Température, 1 °C d'écart au plus | Il la garde jusqu'au changement de période. |
| Température, plus de 1 °C d'écart | Il remet sa consigne après 3 minutes. |
| Ventilation | Il la garde. |
| Puissance maximale (Powerful) | Il attend la fin. |

- Par Onecta, Redoux voit votre réglage avec 10 minutes de retard au plus en journée, 30 la nuit. Les 3 minutes commencent quand il le voit. S'il envoie un ordre au même moment, refaites votre réglage.
- L'écart se compte avec la température envoyée à l'unité, visible dans Home Assistant. Elle est souvent plus haute que celle de la pièce : l'unité mesure l'air près du plafond.
- À chaque appui, une télécommande peut renvoyer tous ses réglages. Regardez son écran avant.
- **Rendre la main à Redoux**, dans la page **Pompe à chaleur**, efface tous vos choix.
- **Reprise au Confort** est allumée au départ. Éteinte, l'unité attend que vous la rallumiez, avec un rappel après 24 heures si la pièce a besoin de chauffage.
- **Unités pilotées** : éteignez l'interrupteur d'une unité et Redoux ne lui envoie plus rien, même par grand froid.
- **Ventilation discrète** choisit la vitesse la plus silencieuse de 22 h à 7 h. Elle ne touche pas une vitesse que vous avez choisie.
- Sous 8 °C dans une pièce, une unité pilotée repart en chauffage quoi qu'il arrive.

## 6. L'hiver, l'été

### L'hiver

Chaque unité chauffe avant l'heure voulue, puis tient sa consigne en réduisant sa puissance. Elle s'arrête si la pièce dépasse la cible de 1 °C. Le dégivrage coupe l'air chaud quelques minutes : c'est normal.

### L'été

La climatisation est éteinte au départ. Activez-la dans la page **Fonctions**, puis réglez Confort et Éco dans la page **Pompe à chaleur** (26 et 28 °C au départ). La même grille sert toute l'année : Confort veut dire frais l'été. En cas d'absence prévue au calendrier, rien ne tourne.

Vous préférez la lancer vous-même ? Éteignez **Départ automatique** : Redoux tient alors la température des unités allumées à la télécommande.

N'aérez pas pendant qu'elle tourne. Les FTXA-C ne détectent pas une fenêtre ouverte. Avec un contact de fenêtre indiqué dans la pièce, l'unité s'arrête après 2 minutes, puis repart à la fermeture. Sinon, Redoux prévient si la pièce ne fraîchit plus.

Si Redoux pilote aussi vos [volets](VOLETS.md), il les ferme avant de climatiser.

Vous laissez la fonction éteinte ? La climatisation est entièrement à vous, température comprise. Redoux ne l'arrête que si une pièce a besoin de chauffage par temps frais.

### Entre les deux

Redoux attend 6 heures entre le chauffage et la climatisation. Après une matinée chauffée, la fraîcheur peut donc attendre le soir : fermez les volets ou aérez. Si la moyenne prévue sur 24 heures est sous 10 °C, il ne climatise pas, même dans une pièce au soleil, et le chauffage n'attend pas.

## 7. Les limites

- Aucun essai sur un vrai appareil à ce jour. Le modèle de maison des tests est simple.
- Par Onecta, un ordre dépend d'Internet et des serveurs de Daikin. Une fenêtre ouverte n'arrête pas l'unité aussitôt.
- Un groupe à plusieurs unités ne descend pas à une très petite puissance. En mi-saison, il peut faire des marches courtes. Redoux n'allume que les pièces qui le demandent.
- Le capteur thermique des FTXA, qui repère les zones chaudes et froides de la pièce, sert à l'unité pour diriger l'air. Onecta ne transmet pas cette carte, et Redoux ne touche pas au souffle.
- Une pièce sans mesure de température n'est pas climatisée. L'hiver, son unité règle seule.

| Signe | Cause probable | Quoi faire |
|---|---|---|
| Voyant clignotant, pas d'air | Une autre unité tourne dans l'autre mode | Mettez-les dans le même mode. |
| « Une unité ne suit pas les ordres » | Liaison ou programmation du fabricant | Essayez la télécommande, puis vérifiez la liaison et les programmations. |
| « Une unité est injoignable depuis plus d'une heure » | Wifi, courant ou serveurs du fabricant | Vérifiez Onecta, puis le wifi. |
| « Nombre d'ordres du jour atteint » | Un autre programme change les réglages | Éteignez-le. Tout reprend à minuit. |

Suite : [UTILISATION.md](UTILISATION.md).
