# Guide des radiateurs électriques

Un relais par radiateur, de l'achat au pilotage réel. Chauffage à eau (plancher, chaudière) : [GUIDE_EAU.md](GUIDE_EAU.md). Pompe à chaleur air/air : [GUIDE_PAC.md](GUIDE_PAC.md).

## 1. Ce qu'il vous faut

Home Assistant 2026.12 ou plus récent, avec vos appareils rangés par pièce.

![Pour tous, une clé Zigbee et un thermomètre par pièce ; pour les radiateurs, un relais Zigbee par radiateur](../custom_components/chauffage_predictif/schemas/prerequis_electrique.svg)

- Une clé Zigbee, par exemple SONOFF ZBDongle-E.
- Un thermomètre par pièce, vers 1,5 m de haut, loin du soleil direct, des fenêtres et du radiateur. Préférez les piles AA ou AAA, qui existent en version rechargeable : SONOFF SNZB-02B ou SNZB-02DR2 (AAA).
- Un relais Zigbee par radiateur, choisi selon sa puissance :

| Radiateur | Relais |
|---|---|
| Jusqu'à 1500 W | SONOFF ZBMINIR2 (10 A, avec neutre) |
| Jusqu'à 2500 W | SONOFF MINI-ZB1GS (16 A) |
| Branché sur une prise | prise SONOFF S60ZBTPF (16 A, prise française) |

Un radiateur chauffe des heures sans s'arrêter : prenez de la marge. Un modèle de 2000 W tire 8,7 A. N'utilisez ni multiprise ni rallonge.

### Sécurité

Redoux commande votre chauffage. Il ne remplace pas les sécurités de votre installation : elles doivent rester en place et fonctionner sans Home Assistant (sécurité de surchauffe du radiateur). Un ordinateur peut planter, un relais peut rester collé, une liaison radio peut tomber.

Vous installez et utilisez cette intégration sous votre responsabilité, sans garantie. En cas de doute sur votre installation, demandez conseil à un électricien.

- Réglez le thermostat de chaque radiateur sur une température fixe, au-dessus de votre température Confort : par exemple 23 °C. Le relais fait la régulation ; le thermostat du radiateur coupe à 23 °C si le relais restait collé.
- Le relais doit supporter le courant du radiateur, avec de la marge : ne dépassez pas 80 % du courant indiqué sur le relais. Courant = puissance ÷ 230.
- Au retour du courant, le relais doit rester éteint. Réglez-le ainsi dans Home Assistant (comportement à la mise sous tension : éteint).
- Le branchement en 230 V doit respecter la norme NF C 15-100. Faites-le faire par un électricien si vous n'êtes pas qualifié.

![Le relais allume ou coupe le radiateur ; son thermostat, réglé sur une température fixe, reste la sécurité](../custom_components/chauffage_predictif/schemas/securite_electrique.svg)

## 2. Installer

Dans **Paramètres, Marketplace**, ajoutez le dépôt depuis un lien : `https://github.com/bf5v448m2b-lang/redoux-ha`. Le Marketplace peut vous demander de connecter un compte GitHub. Installez « Redoux », puis redémarrez Home Assistant s'il le demande.

## 3. Répondre à l'assistant

**Paramètres, Appareils et services, Ajouter une intégration**, « Warm Spell (Redoux) » : 15 minutes. Chaque écran permet de revenir en arrière sans rien perdre de votre saisie.

![Les thermomètres renseignent l'intégration, qui commande les relais des radiateurs](../custom_components/chauffage_predictif/schemas/principe_electrique.svg)

Certains écrans expliquent : lisez, puis validez. Sur ceux-ci, vous avez un choix à faire :

1. « Bienvenue » : laissez cochée **Commencer en observation (recommandé)**.
2. « Ce que vous voulez » : radiateurs électriques. Pour les volets : [VOLETS.md](VOLETS.md).
3. « Sécurité : à lire avant de continuer » : lisez, puis cochez la case.
4. « Météo » : choisissez les prévisions.
5. « Températures de départ » : Confort, Éco, Absent, Hors-gel.
6. « Pièces trouvées » : décochez celles à ajouter plus tard.
7. « Pièce 1 sur N », puis les suivantes : nom, thermomètre, **Relais des radiateurs de cette pièce**, fenêtres.
8. « Vos zones de chauffage » : prenez **Une zone pour toutes les pièces** si l'horaire est le même partout.
9. « Calendrier des exceptions » : **Créer un calendrier « Chauffage » pour vos exceptions (recommandé)**.
10. « Options » : gardez les choix proposés. Tout se change ensuite dans la page **Fonctions**.

C'est bon quand **Redoux** apparaît dans la barre latérale.

## 4. Régler la semaine

1. Ouvrez **Redoux** dans la barre latérale, page **Programme**. Une semaine est déjà proposée.
2. Touchez les demi-heures où vous voulez avoir chaud, ou glissez dessus. Orange : Confort. Le reste : Éco.
3. Appuyez sur **Enregistrer**. Sans cela, la maison reste en hors-gel. La première fois, utilisez un compte administrateur de Home Assistant.

C'est bon quand « Où en êtes-vous ? », dans la page **Accueil**, ne vous demande plus d'enregistrer la semaine.

## 5. Laissez simuler 3 jours

L'intégration calcule tout, mais n'allume et n'éteint rien. Votre chauffage actuel continue de fonctionner.

Sur la page de l'intégration, ouvrez **Configurer**, puis **Mode de marche**, et cochez **Passer à la simulation**.

![Étape 2 sur 3 : simuler](../custom_components/chauffage_predictif/schemas/trois_temps_simulation.svg)

« Où en êtes-vous ? » affiche le temps restant. Dans **Pièces**, « Pourquoi ? » explique chaque décision : si elle semble absurde, vérifiez d'abord le thermomètre.

## 6. Faire les essais

1. Relais éteint : le radiateur reste froid.
2. Relais allumé : le radiateur chauffe en quelques minutes.
3. Coupez le courant du relais puis remettez-le : le relais doit rester éteint.
4. Après une heure de chauffe, touchez le relais ou sa prise : ils doivent rester tièdes. S'ils sont chauds, coupez tout et prenez un relais plus puissant.

L'essai des radiateurs se fait ensuite depuis Configurer, Essai des radiateurs. Cochez **Je suis près des radiateurs et je peux les toucher**, choisissez les radiateurs, validez. Chacun doit chauffer en moins de 3 minutes, puis s'éteindre.

![On allume le radiateur : le relais doit répondre en moins de 3 minutes, puis on le remet dans son état d'origine](../custom_components/chauffage_predictif/schemas/essai_radiateurs.svg)

## 7. Passer en pilotage réel

Arrêtez d'abord votre ancien système.

1. **Configurer**, **Mise en service** : l'essai et les 3 jours sont vérifiés automatiquement. Cochez la case des relais seulement s'ils sont posés et essayés.
2. Page **Réglages** : allumez **Pilotage réel**.

![Trois conditions avant le pilotage réel](../custom_components/chauffage_predictif/schemas/mise_en_service_electrique.svg)

C'est bon quand « Où en êtes-vous ? » annonce « Étape 3 sur 3 : piloter ». Éteignez **Pilotage réel** pour revenir en arrière. Redoux éteint alors vos radiateurs, puis n'envoie plus rien : remettez votre ancien chauffage en route, sinon la maison n'est plus chauffée.

## 8. Et si ça ne va pas

| Signe | Cause probable | Quoi faire |
|---|---|---|
| « Pas de mesure de température » | Pile du thermomètre faible | Changez la pile. |
| Zone en hors-gel | Semaine non enregistrée | **Programme**, **Enregistrer**. |
| « Un radiateur a échoué à l'essai » | Relais injoignable | Refaites l'essai, sinon confirmez dans **Mise en service**. |
| « Les radiateurs ont été coupés par sécurité » | L'intégration est désactivée | Réactivez-la dans **Paramètres, Appareils et services**. |

Le disjoncteur saute souvent ? Voir le délestage dans [PRESENCE.md](PRESENCE.md).

Suite : [UTILISATION.md](UTILISATION.md).
