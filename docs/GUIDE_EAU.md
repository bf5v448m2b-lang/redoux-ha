# Guide du chauffage à eau

Du plancher chauffant ou des radiateurs à eau, de l'achat au pilotage réel. Radiateurs électriques : [GUIDE_ELECTRIQUE.md](GUIDE_ELECTRIQUE.md).

## 1. Ce qu'il vous faut

Il faut Home Assistant 2026.12 ou plus récent. Vos appareils y sont déjà, rangés dans leur pièce.

![Le principe : les thermomètres et les têtes renseignent l'intégration, qui commande les têtes et le relais](../custom_components/chauffage_predictif/schemas/principe.svg)

- Une clé Zigbee, par exemple SONOFF ZBDongle-E.
- Un thermomètre par pièce, vers 1,5 m de haut, loin du soleil direct, des fenêtres et du chauffage. Préférez les piles AA ou AAA, qui existent en version rechargeable : SONOFF SNZB-02B ou SNZB-02DR2 (AAA).
- Une tête thermostatique Zigbee par radiateur ou par boucle de plancher, par exemple SONOFF TRVZB (3 piles AA).
- Un relais, branché à la place du thermostat d'ambiance. La notice de la chaudière dit lequel choisir :

| Entrée thermostat de la chaudière | Relais |
|---|---|
| Contact sec, sans tension (le plus courant) | SONOFF MINI-ZBD |
| 230 V | SONOFF ZBMINIR2 (avec neutre) |

Dans le doute, demandez à un chauffagiste : un relais 230 V sur une entrée basse tension détruit la carte de la chaudière.

Détails, suivi du gaz et pièges : [MATERIEL_EAU.md](MATERIEL_EAU.md).

### Sécurité

Redoux commande votre chauffage. Il ne remplace pas les sécurités de votre installation : elles doivent rester en place et fonctionner sans Home Assistant (sécurité de surchauffe de la chaudière, thermostat de sécurité du plancher, soupape). Un ordinateur peut planter, un relais peut rester collé, une liaison radio peut tomber.

Vous installez et utilisez cette intégration sous votre responsabilité, sans garantie. En cas de doute sur votre chaudière, demandez conseil à un chauffagiste.

- Branchez le relais à la place du thermostat d'ambiance, sur l'entrée prévue par le fabricant (contact sec). Jamais sur l'alimentation électrique de la chaudière.
- Choisissez un relais qui reste éteint (contact ouvert) au retour du courant.
- Plancher chauffant : eau de départ limitée vers 35 °C, sur la chaudière ou par une vanne de mélange. Remettez le thermostat de sécurité du plancher en série avec le relais.
- Laissez la chaudière régler sa température d'eau et ses sécurités. Pas de marche forcée manuelle pendant le pilotage.
- Un circulateur qui pompe contre des vannes toutes fermées s'use et peut chauffer. Il faut une soupape de dérivation (by-pass) ou un radiateur sans tête, sauf si la chaudière arrête sa pompe d'elle-même.

![La chaudière garde sa sécurité interne ; le thermostat du plancher est en série avec le relais](../custom_components/chauffage_predictif/schemas/securite.svg)

## 2. Installer

Dans **Paramètres, Marketplace**, ajoutez le dépôt depuis un lien : `https://github.com/bf5v448m2b-lang/redoux-ha`. Le Marketplace peut vous demander de connecter un compte GitHub. Installez « Redoux », puis redémarrez Home Assistant s'il le demande.

## 3. Répondre à l'assistant

**Paramètres, Appareils et services, Ajouter une intégration**, « Warm Spell (Redoux) » : 15 minutes. Chaque écran permet de revenir en arrière sans rien perdre de votre saisie.

Certains écrans expliquent : lisez, puis validez. Sur ceux-ci, vous avez un choix à faire :

1. « Bienvenue » : laissez cochée **Commencer en observation (recommandé)**.
2. « Ce que vous voulez » : plancher ou radiateurs à eau. Pour les volets : [VOLETS.md](VOLETS.md).
3. « Sécurité : à lire avant de continuer » : lisez, puis cochez la case.
4. « Chaudière » : choisissez son relais, ou **La chaudière fonctionne seule**. Si le relais a une minuterie interne, cochez **Activer la coupure de secours**.
5. « Têtes thermostatiques » : gardez les valeurs trouvées.
6. « Météo » : choisissez les prévisions.
7. « Températures de départ » : Confort, Éco, Absent, Hors-gel.
8. « Pièces trouvées » : décochez celles à ajouter plus tard.
9. « Pièce 1 sur N », puis les suivantes : nom, thermomètre, têtes, fenêtres.
10. « Vos zones de chauffage » : prenez **Une zone pour toutes les pièces** si l'horaire est le même partout.
11. « Calendrier des exceptions » : **Créer un calendrier « Chauffage » pour vos exceptions (recommandé)**.
12. « Options » : gardez les choix proposés. Tout se change ensuite dans la page **Fonctions**.

![Le relais allumé ferme son contact et la chaudière se met en marche](../custom_components/chauffage_predictif/schemas/chaudiere.svg)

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

Sur place, dans une maison chauffée.

1. Relais éteint (contact ouvert), une tête ouverte : la chaudière ne chauffe pas.
2. Relais allumé (contact fermé), une tête ouverte : la chaudière démarre en quelques minutes et le tuyau de la pièce devient chaud.
3. Juste après une chauffe, relais éteint et toutes les têtes fermées : si le circulateur tourne encore au bout de quelques minutes, vérifiez que l'eau peut passer (by-pass ou radiateur sans tête).
4. Coupez le courant du relais puis remettez-le : le relais doit rester éteint.
5. Plancher : pendant une chauffe, l'eau de départ ne dépasse pas la limite réglée.
6. Si votre relais a une minuterie interne, activez la coupure de secours du relais (Configurer, Chaudière), puis arrêtez Home Assistant pendant une chauffe : le relais doit s'éteindre seul dans le délai réglé.

L'essai des têtes se fait ensuite depuis Configurer, Essai des têtes. Cochez **Je suis près des radiateurs et je peux les toucher**, choisissez les têtes, validez. Chacune doit chauffer en moins de 3 minutes, puis se refermer.

![On ouvre la tête, elle doit chauffer en moins de 3 minutes, puis on la remet dans son état d'origine](../custom_components/chauffage_predictif/schemas/essai_tetes.svg)

Puis, pendant 30 minutes, vérifiez qu'aucune tête ne se referme seule quand le radiateur est chaud. Ne faites pas cet essai dans une maison froide : avec un décalage de température de −6 °C, une tête à 11 °C croit être à 5 °C et ne se ferme plus.

## 7. Passer en pilotage réel

Arrêtez d'abord votre ancien système.

1. **Configurer**, **Mise en service** : l'essai et les 3 jours sont vérifiés automatiquement. Cochez le reste seulement si c'est vrai.
2. Page **Réglages** : allumez **Pilotage réel**.

![Quatre conditions avant le pilotage réel](../custom_components/chauffage_predictif/schemas/mise_en_service.svg)

C'est bon quand « Où en êtes-vous ? » annonce « Étape 3 sur 3 : piloter ». Éteignez **Pilotage réel** pour revenir en arrière. Redoux éteint alors la chaudière, puis n'envoie plus rien : remettez votre ancien chauffage en route.

## 8. Et si ça ne va pas

| Signe | Cause probable | Quoi faire |
|---|---|---|
| « Pas de mesure de température » | Pile du thermomètre faible | Changez la pile. |
| Zone en hors-gel | Semaine non enregistrée | **Programme**, **Enregistrer**. |
| « Une tête a échoué à l'essai » | Tête hors de portée | Refaites l'essai de près, sinon confirmez dans **Mise en service**. |
| Circulateur actif après la chauffe | L'eau ne passe plus | Ajoutez un by-pass ou un radiateur sans tête. |
| « Le chauffage est bloqué par sécurité » | Chauffes sans hausse de température | Vérifiez chaudière, vannes, thermomètres, puis **Réarmer**. |
| Maison froide : les têtes ne se ferment plus | Décalage négatif trop fort | Montez la température Absent ou réduisez le décalage. |

Suite : [UTILISATION.md](UTILISATION.md).
