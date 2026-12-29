# Matériel du chauffage à eau

Aucune marque n'est imposée : ce qui compte, ce sont les fonctions. Pour les radiateurs électriques, voir [GUIDE_ELECTRIQUE.md](GUIDE_ELECTRIQUE.md).

## Ce qu'il faut

Home Assistant 2026.12 ou plus récent, avec une passerelle Zigbee : **ZHA** ou **Zigbee2MQTT**. Les appareils doivent déjà être ajoutés et rangés dans leur pièce.

### Pour tous

- **Home Assistant** avec une clé Zigbee (par exemple SONOFF ZBDongle-E).
- **Un thermomètre par pièce**, placé vers 1,5 m de haut, loin du soleil direct, des fenêtres et du chauffage.
- **Piles** : choisissez autant que possible des appareils à piles AA ou AAA.
- Exemples à piles AAA : SONOFF SNZB-02B, SONOFF SNZB-02DR2.
- Vous pourrez y mettre des piles rechargeables NiMH. Les piles bouton (CR2032, CR2450, CR2477) ne se rechargent pas. Avec des rechargeables, certains appareils annoncent une pile faible trop tôt : l'option Suivi des piles le sait et en tient compte.

### Chauffage à eau

- **Une tête thermostatique Zigbee par radiateur à eau ou par boucle de plancher.**
- **Un relais pour la chaudière**, branché à la place du thermostat d'ambiance.
- Plancher chauffant : une limite de température de départ (vers 35 °C) et un thermostat de sécurité du plancher.
- Exemple de tête : SONOFF TRVZB (3 piles AA).
- Si l'entrée thermostat de votre chaudière attend un contact sec (sans tension, le plus courant) : SONOFF MINI-ZBD (contact sec, 12 à 48 V, 1 A).
- Si elle est en 230 V : SONOFF ZBMINIR2 (10 A, avec neutre).
- La notice de la chaudière le dit. Dans le doute, demandez à un chauffagiste : un relais 230 V sur une entrée basse tension détruit la carte de la chaudière.

### Suivi du gaz

- **Un compteur de gaz communicant Gazpar**, de GRDF.
- **L'intégration « GrDF Gazpar »**, à installer depuis le Marketplace de Home Assistant, avec votre compte GRDF.
- Les relevés arrivent 2 à 3 jours après la consommation : les derniers jours apparaissent plus tard.
- Indiquez le prix du kWh dans Configurer, Options et notifications. Les montants sont hors abonnement.
- Sans ce suivi, le chauffage fonctionne de la même façon.

## Autres éléments

- **Thermomètre** : au moins un relevé tous les quarts d'heure, précis à 0,1 °C ou mieux. Un capteur de présence convient mal : relevés espacés et pile vite vide.
- **Météo** : une intégration de prévisions horaires, par exemple Météo-France. Sans thermomètre extérieur, la température extérieure vient d'elle.
- **Thermomètre extérieur** (facultatif) : l'ajout le plus utile. Placez-le à l'ombre, ni contre du métal, ni dans un sachet fermé, ni derrière un volet roulant. Un volet fermé gêne la radio : si le signal baisse la nuit, c'est à cause du volet, pas du froid. Un thermomètre mal placé est pire que pas de thermomètre.
- **Piles rechargeables** : le suivi des piles apprend leur autonomie réelle. Il reconnaît une pile rechargeable à sa tension.
- **Relais à minuterie interne** (facultatif, ZHA) : le relais s'éteint seul si Home Assistant s'arrête. Il faut un micrologiciel récent. Un relais trop ancien refuse la minuterie : une alerte le signale et propose de la désactiver. Zigbee2MQTT ne pilote pas cette minuterie.

## Pièges

- **Têtes qui se ferment seules.** Une tête posée près d'un radiateur chaud peut se croire arrivée à température. Un décalage de température réglé dans la tête (par exemple −6 °C) corrige cette erreur. L'essai des têtes vérifie l'ouverture en moins de 3 minutes. Observez ensuite 30 minutes : la tête ne doit pas se refermer seule quand le radiateur est chaud.
- **Décalage négatif et maison froide.** Avec −6 °C, une tête qui mesure 11 °C croit être à 5 °C : la consigne de fermeture de 5 °C ne la ferme plus. Dans une maison en absence, vers 11 à 12 °C, les pièces ne se règlent plus une par une. Gardez une température Absent plus haute ou un décalage plus faible, et faites l'essai dans une maison chauffée.
- **Têtes en tout ou rien.** L'assistant propose une température d'ouverture de 30 °C et de fermeture de 5 °C. La température mesurée par une tête est ignorée : le tuyau la fausse.
- **Plancher : départ limité.** Limitez l'eau de départ vers 35 °C, sur la chaudière ou par une vanne de mélange. Sinon la dalle peut être abîmée. N'activez pas le pilotage réel avant. Gardez un thermostat de sécurité du plancher, en série avec le relais : le relais ne le remplace pas. Un plancher neuf doit d'abord sécher avec la chaudière seule, sans pilotage, selon les consignes du fabricant.
- **Radiateurs.** Aucun réglage de départ particulier.
- **Relais de la chaudière.** Il remplace le thermostat d'ambiance. Les sécurités internes de la chaudière restent en place et doivent fonctionner sans Home Assistant. Après une coupure de courant, vérifiez que le relais est resté éteint.
- **Circulateur.** Contre des vannes toutes fermées, il s'use. Prévoyez un by-pass ou un radiateur sans tête.
- **Réseau Zigbee.** Ajoutez au moins un appareil sur secteur qui relaie le Zigbee, par exemple une prise. Si le relais de la chaudière est le seul, les capteurs qui passent par lui se taisent quand il tombe en panne. Les indicateurs de signal de ZHA sont désactivés par défaut. Les activer recharge ZHA (environ 1 minute) et aide à placer les appareils.
- **Piles.** Une pile faible rend un thermomètre irrégulier. Le suivi des piles est conseillé pour les têtes et les thermomètres.

## Têtes qui dosent, chaudière qui démarre seule

Deux choix de l'assistant, tous deux facultatifs.

- **Têtes à consigne.** La tête règle elle-même son ouverture. Elle doit indiquer si elle chauffe. Une sonde externe est facultative : si la tête l'accepte, l'intégration lui envoie la température de la pièce. Sans elle, l'intégration apprend l'écart entre la tête et la pièce et le compense. Sur plancher, c'est déconseillé : la dalle est trop lente pour une tête qui dose.
- **Chaudière qui démarre seule.** L'intégration ne commande que les têtes. Sans capteur de marche, elle ne sait pas si la chaudière a chauffé : l'apprentissage peut se tromper et les heures de gaz sont estimées. Un capteur déjà présent dans Home Assistant règle ce point. La chaudière peut pomper contre des têtes fermées : prévoyez un by-pass.
