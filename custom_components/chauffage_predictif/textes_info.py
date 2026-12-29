"""Textes des pages d'information (module PUR) : présentation, données demandées, sécurité.

Une seule source pour les trois endroits qui les affichent : les écrans de l'assistant (`translations/fr.json`,
protégés pour ICU par `icu`), la vue « Aide » du tableau de bord (`tableau.py`) et le `README.md`. Un banc
(`tests/test_textes_info.py`) vérifie que `fr.json` et le `README.md` reprennent ces textes à l'identique.

Le gras sert de repère de lecture sur téléphone : il est accepté pour les libellés des listes de ces pages seulement."""

TITRE_PRESENTATION = "Ce que fait Redoux"
TITRE_DONNEES = "Ce qui vous sera demandé, et pourquoi"
TITRE_SECURITE = "Sécurité : à lire avant de continuer"
TITRE_REGLAGES = "Réglages conseillés de la chaudière"
TITRE_ESSAIS = "Essais à faire avant le pilotage réel"

PRESENTATION = """Vous dites quand vous voulez avoir chaud. Redoux apprend comment chaque pièce chauffe et refroidit, suit la météo, puis allume juste au bon moment. Il évite de chauffer plus tôt qu'il ne faut, pour la planète comme pour la facture.

- **Anticipation.** La chauffe démarre plus tôt par grand froid, plus tard quand le soleil va aider. Elle s'arrête avant la fin quand la chaleur déjà stockée suffit.
- **Apprentissage.** Pour chaque pièce, l'intégration mesure la vitesse de montée, le temps de réaction du chauffage, les pertes selon la température extérieure et le soleil reçu. Elle part de valeurs moyennes, puis s'affine au fil des semaines.
- **Calendrier.** Vous réglez la semaine de chaque zone (Confort ou Éco) dans une grille horaire, et les exceptions, comme les vacances, dans un calendrier de Home Assistant.
- **Volets (facultatif).** L'intégration lit leur position pour savoir combien de soleil entre. Elle peut aussi les piloter : ouverture le matin, fermeture le soir. Quand une pièce aurait trop chaud, elle ferme ses volets avant l'arrivée du soleil, puis les rouvre quand il est passé.
- **Surveillance.** Chaque chauffe doit faire monter la température. Sinon, Redoux arrête le chauffage et vous prévient.

Au départ, rien n'est commandé : l'intégration observe et note ce qu'elle aurait fait. Vous activerez le pilotage réel plus tard, quand ses décisions vous paraîtront justes."""

LIGNE_TYPE = "- **Type de chauffage.** Un plancher chauffant réagit en plusieurs heures, un radiateur en moins d'une heure. Une erreur ici décale toutes les heures d'allumage."
LIGNE_TYPE_ELEC = "- **Type de chauffage.** Un radiateur électrique réagit en moins d'une heure. Une erreur ici décale toutes les heures d'allumage."
LIGNE_TYPE_PAC = "- **Type de chauffage.** Une unité de pompe à chaleur réchauffe l'air en moins d'une heure. Une erreur ici décale toutes les heures d'allumage."
LIGNE_THERMOMETRE = "- **Thermomètre de chaque pièce.** Toutes les décisions partent de cette mesure. Placez-le vers 1,5 m de haut, loin du soleil direct, des fenêtres et du radiateur."
LIGNE_TETES = "- **Têtes thermostatiques.** Elles ouvrent et ferment l'eau pièce par pièce. Une tête oubliée laisse une pièce chauffer sans contrôle."
LIGNE_GAZ = "- **Suivi du gaz (facultatif).** Avec l'intégration GrDF Gazpar et le prix du kWh, vous suivez votre consommation et son coût, hors abonnement."
LIGNE_RELAIS_CHAUDIERE = "- **Relais de la chaudière.** C'est lui qui allume et éteint le chauffage."
LIGNE_RELAIS_RADIATEURS = "- **Relais des radiateurs.** Un par radiateur : c'est lui qui allume et éteint le chauffage de la pièce. Un radiateur sans relais n'est pas commandé."
LIGNE_UNITES = "- **Unités de la pompe à chaleur.** Celles de chaque pièce. Une unité oubliée n'est pas commandée et peut imposer son mode aux autres."
LIGNES_SUITE = """- **Météo.** Température extérieure et prévisions à l'heure : elles servent à prévoir les pertes et le soleil des heures qui viennent.
- **Températures voulues.** Confort, Éco, Absent et Hors-gel : ce sont les cibles que le chauffage vise selon le calendrier.
- **Zones.** Les pièces chauffées aux mêmes heures. Une zone a une seule semaine à régler.
- **Calendrier.** Il dit quand avoir chaud. Après l'installation, vous réglez la semaine dans une grille (page Programme de Redoux) et les exceptions dans un calendrier.
- **Fenêtres et volets.** Largeur, hauteur, orientation. Une baie plein sud peut réchauffer nettement une pièce : sans ces mesures, l'intégration ne peut pas l'anticiper.
- **Pièces qui se suivent.** Une cuisine ouverte sur le séjour chauffe avec lui. Le dire évite d'allumer la chaudière pour un petit écart dans la cuisine."""
INTRO_DONNEES = "Des réponses exactes donnent des heures d'allumage justes."
LIGNE_PIECES_SUIVENT_ELEC = "- **Pièces qui se suivent.** Une cuisine ouverte sur le séjour chauffe avec lui. Le dire évite de chauffer la cuisine pour un petit écart."


def donnees(type_chauffage=None):
    """Texte de la page « Ce qui vous sera demandé » : les lignes de la chaudière et des têtes sont remplacées par celles
    des relais de radiateurs pour un chauffage électrique."""
    if type_chauffage in ("electrique", "pac"):
        suite = LIGNES_SUITE.replace(LIGNES_SUITE.split("\n")[-1], LIGNE_PIECES_SUIVENT_ELEC)
        lignes = [LIGNE_TYPE_ELEC, LIGNE_THERMOMETRE, LIGNE_RELAIS_RADIATEURS, suite]
        if type_chauffage == "pac":
            lignes = [LIGNE_TYPE_PAC, LIGNE_THERMOMETRE.replace("fenêtres et du radiateur", "fenêtres et du souffle de l'unité"), LIGNE_UNITES, suite]
    else:
        lignes = [LIGNE_TYPE, LIGNE_THERMOMETRE, LIGNE_TETES, LIGNE_RELAIS_CHAUDIERE, LIGNES_SUITE, LIGNE_GAZ]
    return INTRO_DONNEES + "\n\n" + "\n".join(lignes)


DONNEES = donnees()

SECURITE_TEXTE = """Redoux commande votre chauffage. Il ne remplace pas les sécurités de votre installation : elles doivent rester en place et fonctionner sans Home Assistant (sécurité de surchauffe de la chaudière, thermostat de sécurité du plancher, soupape). Un ordinateur peut planter, un relais peut rester collé, une liaison radio peut tomber.

Vous installez et utilisez cette intégration sous votre responsabilité, sans garantie. En cas de doute sur votre chaudière, demandez conseil à un chauffagiste."""

SECURITE_REGLAGES = """- Branchez le relais à la place du thermostat d'ambiance, sur l'entrée prévue par le fabricant (contact sec). Jamais sur l'alimentation électrique de la chaudière.
- Choisissez un relais qui reste éteint (contact ouvert) au retour du courant.
- Plancher chauffant : eau de départ limitée vers 35 °C, sur la chaudière ou par une vanne de mélange. Remettez le thermostat de sécurité du plancher en série avec le relais.
- Laissez la chaudière régler sa température d'eau et ses sécurités. Pas de marche forcée manuelle pendant le pilotage.
- Un circulateur qui pompe contre des vannes toutes fermées s'use et peut chauffer. Il faut une soupape de dérivation (by-pass) ou un radiateur sans tête, sauf si la chaudière arrête sa pompe d'elle-même."""

SECURITE_ESSAIS = """1. Relais éteint (contact ouvert), une tête ouverte : la chaudière ne chauffe pas.
2. Relais allumé (contact fermé), une tête ouverte : la chaudière démarre en quelques minutes et le tuyau de la pièce devient chaud.
3. Juste après une chauffe, relais éteint et toutes les têtes fermées : si le circulateur tourne encore au bout de quelques minutes, vérifiez que l'eau peut passer (by-pass ou radiateur sans tête).
4. Coupez le courant du relais puis remettez-le : le relais doit rester éteint.
5. Plancher : pendant une chauffe, l'eau de départ ne dépasse pas la limite réglée.
6. Si votre relais a une minuterie interne, activez la coupure de secours du relais (Configurer, Chaudière), puis arrêtez Home Assistant pendant une chauffe : le relais doit s'éteindre seul dans le délai réglé."""

SECURITE_ESSAIS_SUITE = "L'essai des têtes se fait ensuite depuis Configurer, Essai des têtes."
SECURITE_ESSAIS_SUITE_ELEC = "L'essai des radiateurs se fait ensuite depuis Configurer, Essai des radiateurs."

CASE_SECURITE = "J'ai lu ces consignes et je garde les sécurités de mon installation"
ERREUR_SECURITE = "Cochez la case pour continuer."


def replie(titre, contenu, protege=False):
    """Bloc replié `<details>` (titre, contenu). `protege` : balises entourées d'apostrophes pour formatjs (ICU)."""
    if protege:
        return "'<details><summary>'%s'</summary>'\n\n%s\n\n'</details>'" % (titre, contenu)
    return "<details><summary>%s</summary>\n\n%s\n\n</details>" % (titre, contenu)


TITRE_REGLAGES_ELEC = "Réglages conseillés des radiateurs"
TITRE_ESSAIS_ELEC = "Essais à faire avant le pilotage réel"

SECURITE_TEXTE_ELEC = """Redoux commande votre chauffage. Il ne remplace pas les sécurités de votre installation : elles doivent rester en place et fonctionner sans Home Assistant (sécurité de surchauffe du radiateur). Un ordinateur peut planter, un relais peut rester collé, une liaison radio peut tomber.

Vous installez et utilisez cette intégration sous votre responsabilité, sans garantie. En cas de doute sur votre installation, demandez conseil à un électricien."""

SECURITE_REGLAGES_ELEC = """- Réglez le thermostat de chaque radiateur sur une température fixe, au-dessus de votre température Confort : par exemple 23 °C. Le relais fait la régulation ; le thermostat du radiateur coupe à 23 °C si le relais restait collé.
- Le relais doit supporter le courant du radiateur, avec de la marge : ne dépassez pas 80 % du courant indiqué sur le relais. Courant = puissance ÷ 230.
- Au retour du courant, le relais doit rester éteint. Réglez-le ainsi dans Home Assistant (comportement à la mise sous tension : éteint).
- Le branchement en 230 V doit respecter la norme NF C 15-100. Faites-le faire par un électricien si vous n'êtes pas qualifié."""

SECURITE_ESSAIS_ELEC = """1. Relais éteint : le radiateur reste froid.
2. Relais allumé : le radiateur chauffe en quelques minutes.
3. Coupez le courant du relais puis remettez-le : le relais doit rester éteint.
4. Après une heure de chauffe, touchez le relais ou sa prise : ils doivent rester tièdes. S'ils sont chauds, coupez tout et prenez un relais plus puissant."""


TITRE_REGLAGES_PAC = "Réglages conseillés de la pompe à chaleur"

SECURITE_TEXTE_PAC = """Redoux envoie des ordres à vos unités par Home Assistant, comme le ferait une télécommande. Il ne remplace aucune sécurité de la pompe à chaleur : elles restent dans l'appareil et fonctionnent sans Home Assistant.

**Si Home Assistant s'arrête, chaque unité garde son dernier réglage.** Gardez une télécommande à portée de main : elle fonctionne toujours, et Redoux garde ce que vous réglez avec elle, la température à 1 °C près.

Ce type de chauffage a été testé en simulation, pas encore sur un vrai appareil. Commencez par l'observation, puis la simulation. Vous installez et utilisez cette intégration sous votre responsabilité, sans garantie. En cas de doute sur votre installation, demandez conseil à votre installateur."""

SECURITE_REGLAGES_PAC = """- Éteignez toutes les programmations horaires : dans l'application du fabricant et sur chaque télécommande. Sinon elles contrediraient Redoux.
- Éteignez l'œil intelligent (détecteur de mouvement) et le mode vacances des unités Daikin : ils changent la température ou arrêtent l'unité sans que Redoux le décide.
- Les unités d'un même groupe extérieur travaillent toutes dans le même mode. La première allumée l'impose ; une unité allumée dans l'autre mode attend, voyant clignotant : ce n'est pas une panne.
- Demandez à votre installateur de laisser éteinte la fonction « local prioritaire » : elle donnerait à une seule unité le choix du mode.
- Pendant le dégivrage, une unité ne souffle plus d'air chaud quelques minutes. C'est normal.
- Après un arrêt, une unité attend 3 minutes avant de repartir. C'est normal.
- Dans une maison sans autre chauffage, gardez un moyen de chauffer en cas de panne."""

SECURITE_ESSAIS_PAC = """1. Réglez chaque unité à la télécommande : le changement doit apparaître dans Home Assistant (en une demi-heure au plus si la liaison passe par Internet).
2. Réglez chaque unité depuis Home Assistant : elle doit obéir.
3. Vérifiez que chaque télécommande fonctionne : elle vous servira si Home Assistant tombe en panne, ou Internet quand la liaison en dépend."""
SECURITE_ESSAIS_SUITE_PAC = "L'essai des unités se fait ensuite depuis Configurer, Essai des unités."


def securite(protege=False, type_chauffage=None):
    """Texte complet de la page « Sécurité » : consignes, puis les deux blocs repliés (versions propres aux radiateurs
    électriques et à la pompe à chaleur)."""
    if type_chauffage == "pac":
        return "\n\n".join([SECURITE_TEXTE_PAC,
                            replie(TITRE_REGLAGES_PAC, SECURITE_REGLAGES_PAC, protege),
                            replie(TITRE_ESSAIS, SECURITE_ESSAIS_PAC + "\n\n" + SECURITE_ESSAIS_SUITE_PAC, protege)])
    if type_chauffage == "electrique":
        return "\n\n".join([SECURITE_TEXTE_ELEC,
                            replie(TITRE_REGLAGES_ELEC, SECURITE_REGLAGES_ELEC, protege),
                            replie(TITRE_ESSAIS_ELEC, SECURITE_ESSAIS_ELEC + "\n\n" + SECURITE_ESSAIS_SUITE_ELEC, protege)])
    return "\n\n".join([SECURITE_TEXTE,
                        replie(TITRE_REGLAGES, SECURITE_REGLAGES, protege),
                        replie(TITRE_ESSAIS, SECURITE_ESSAIS + "\n\n" + SECURITE_ESSAIS_SUITE, protege)])


# ------------------------------------------------------------ « Ce que vous voulez » et « Ce qu'il vous faut »

TITRE_BESOINS = "Ce que vous voulez"
BESOINS = "Deux questions pour adapter la suite. Le pilotage des volets se change plus tard dans Configurer ; pour changer de type de chauffage, il faudra réinstaller l'intégration."
TITRE_PREREQUIS = "Ce qu'il vous faut"
TITRE_DETAILS = "Modèles et conseils"
PIED_PREREQUIS = "Il vous manque quelque chose ? Vous pouvez arrêter ici et reprendre l'installation plus tard."
LIGNE_VOLETS_LUS = "Vos volets seront seulement lus pour calculer le soleil."

# Chaque bloc : (titre, lignes toujours visibles, détails repliés). Les modèles cités ont été vérifiés sur les fiches des
# fabricants : n'en ajouter aucun sans source.
BLOC_COMMUN = (
    "Pour tous",
    """- **Home Assistant** avec une clé Zigbee (par exemple SONOFF ZBDongle-E).
- **Un thermomètre par pièce**, placé vers 1,5 m de haut, loin du soleil direct, des fenêtres et du chauffage.
- **Piles** : choisissez autant que possible des appareils à piles AA ou AAA.""",
    """- Exemples à piles AAA : SONOFF SNZB-02B, SONOFF SNZB-02DR2.
- Vous pourrez y mettre des piles rechargeables NiMH. Les piles bouton (CR2032, CR2450, CR2477) ne se rechargent pas. Avec des rechargeables, certains appareils annoncent une pile faible trop tôt : l'option Suivi des piles le sait et en tient compte.""")

BLOC_EAU = (
    "Chauffage à eau (plancher ou radiateurs à eau)",
    """- **Une tête thermostatique Zigbee par radiateur à eau ou par boucle de plancher.**
- **Un relais pour la chaudière**, branché à la place du thermostat d'ambiance.""",
    """- Exemple de tête : SONOFF TRVZB (3 piles AA).
- Si l'entrée thermostat de votre chaudière attend un contact sec (sans tension, le plus courant) : SONOFF MINI-ZBD (contact sec, 12 à 48 V, 1 A).
- Si elle est en 230 V : SONOFF ZBMINIR2 (10 A, avec neutre).
- La notice de la chaudière le dit. Dans le doute, demandez à un chauffagiste : un relais 230 V sur une entrée basse tension détruit la carte de la chaudière.""")
LIGNE_PLANCHER = "- Plancher chauffant : une limite de température de départ (vers 35 °C) et un thermostat de sécurité du plancher."

BLOC_GAZ = (
    "Suivi du gaz (facultatif)",
    """- **Un compteur de gaz communicant Gazpar**, de GRDF.
- **L'intégration « GrDF Gazpar »**, à installer depuis le Marketplace de Home Assistant, avec votre compte GRDF.""",
    """- Les relevés arrivent 2 à 3 jours après la consommation : les derniers jours apparaissent plus tard.
- Indiquez le prix du kWh dans Configurer, Options et notifications. Les montants sont hors abonnement.
- Sans ce suivi, le chauffage fonctionne de la même façon.""")

BLOC_ELECTRIQUE = (
    "Radiateurs électriques",
    """- **Un relais Zigbee par radiateur**, posé dans la boîte de connexion du radiateur ou sur sa prise.
- **Le relais doit supporter le courant du radiateur, avec de la marge.**
- **Au retour du courant, le relais doit rester éteint.**
- Le branchement en 230 V doit respecter la norme NF C 15-100. Faites-le faire par un électricien si vous n'êtes pas qualifié.""",
    """- Un radiateur chauffe des heures sans s'arrêter : ne dépassez pas 80 % du courant indiqué sur le relais. Courant = puissance ÷ 230. Un radiateur de 2000 W tire 8,7 A.
- Jusqu'à 1500 W : SONOFF ZBMINIR2 (10 A, avec neutre).
- Jusqu'à 2500 W : SONOFF MINI-ZB1GS (16 A).
- Radiateur sur prise : prise SONOFF S60ZBTPF (16 A, prise française).
- Pas de multiprise, pas de rallonge.
- Réglez le relais dans Home Assistant : comportement à la mise sous tension, éteint.""")

BLOC_PAC = (
    "Pompe à chaleur air/air",
    """- **Vos unités doivent apparaître dans Home Assistant comme des thermostats** que vous pouvez allumer, éteindre et régler depuis Home Assistant.
- **La liaison** dépend de la marque : par votre réseau, ou par Internet et les serveurs du fabricant. Dans ce second cas, il faut un compte et le nombre d'échanges par jour est limité.
- **Un thermomètre dans la pièce, en plus de celui de l'unité** : l'unité mesure l'air près du plafond.""",
    """- Daikin récent : la liaison passe en général par l'application Onecta. Il faut l'intégration communautaire Daikin Onecta et un compte développeur Daikin. Daikin permet 200 échanges par jour, lecture comprise ; Redoux en utilise 60 au plus pour ses ordres.
- Daikin plus ancien : l'intégration Daikin de Home Assistant fonctionne par votre réseau si le wifi de l'unité le permet. La version du wifi se lit dans l'application Onecta, dans les informations de l'unité.
- Pour relier une unité au wifi : réseau 2,4 GHz, mot de passe sans caractère spécial.
- Une autre marque convient si son intégration fournit des thermostats qui savent chauffer.""")

BLOC_VOLETS = (
    "Volets",
    """- **Vos volets doivent apparaître dans Home Assistant comme des entités de type « Volet »**, que vous pouvez ouvrir et fermer depuis Home Assistant.
- **Ils doivent indiquer leur position.**""",
    """- Sans la position, l'intégration ne voit pas quand vous bougez un volet à la main et ne peut pas respecter votre choix.
- Somfy : box TaHoma, intégration Overkiz de Home Assistant. Les moteurs io-homecontrol indiquent leur position. Les moteurs RTS ne l'indiquent pas.
- Bubendorff ou Legrand : box iDiamant with Netatmo, intégration Netatmo de Home Assistant.
- Volets filaires : un module de volet roulant Zigbee posé derrière l'interrupteur.""")


def bloc_texte(bloc, replier=True, protege=False, plancher=True):
    """Texte d'un bloc : son titre en tête, ses lignes visibles, puis ses détails (repliés ou à plat). `plancher` : la
    ligne propre au plancher chauffant est ajoutée au bloc de l'eau."""
    titre, visibles, details = bloc
    if bloc is BLOC_EAU and plancher:
        visibles = visibles + "\n" + LIGNE_PLANCHER
    if replier:
        corps = visibles + "\n\n" + replie(TITRE_DETAILS, details, protege)
    else:
        corps = visibles + "\n" + details
    return titre + "\n\n" + corps


def prerequis(type_chauffage=None, volets_pilotes=False, volets_detectes=False, protege=False, replier=True, pied=True):
    """Page « Ce qu'il vous faut », construite selon les choix : le bloc commun, celui du chauffage choisi (les deux
    quand le type est inconnu), celui des volets si leur pilotage est voulu. `volets_detectes` sans pilotage : une ligne
    dit que les volets seront seulement lus. `pied` : ajoute la phrase finale « Vous pouvez arrêter ici… » (assistant seulement)."""
    blocs = [BLOC_COMMUN]
    if type_chauffage in ("plancher", "radiateurs", None):
        blocs.append(BLOC_EAU)
    if type_chauffage in ("electrique", None):
        blocs.append(BLOC_ELECTRIQUE)
    if type_chauffage in ("pac", None):
        blocs.append(BLOC_PAC)
    if type_chauffage not in ("electrique", "pac"):
        blocs.append(BLOC_GAZ)                       # suivi du gaz : chauffage à eau seulement
    if volets_pilotes:
        blocs.append(BLOC_VOLETS)
    textes = [bloc_texte(b, replier, protege, type_chauffage in ("plancher", None)) for b in blocs]
    if volets_detectes and not volets_pilotes:
        textes.append(LIGNE_VOLETS_LUS)
    if pied:
        textes.append(PIED_PREREQUIS)
    return "\n\n".join(textes)


# ------------------------------------------------------------ « Ce qu'il faut » de chaque fonction facultative

# Page « Fonctions » du panneau : une fonction = (phrase d'usage, lignes visibles, détails). Les blocs du gaz et des
# volets sont repris des pages de l'assistant (une seule source) ; les autres fonctions n'ont pas de bloc propre ailleurs.
FONCTION_GAZ = "gaz"
FONCTION_VOLETS = "volets"
FONCTION_HUMIDITE = "humidite"
FONCTION_PILES = "piles"
FONCTION_ESSAIS = "essais"
FONCTION_EXTERIEUR = "exterieur"
FONCTION_NOTIFICATIONS = "notifications"
FONCTION_CLIM = "clim"
FONCTION_PRESENCE = "presence"
FONCTION_DELESTAGE = "delestage"

LIGNES_PREREQUIS_HUMIDITE = """- **Un capteur d'humidité** dans au moins une pièce, par exemple la salle de bain.
- Vous indiquez ensuite, pièce par pièce, si l'on y prend des douches ou si l'on y dort : l'humidité sert alors à repérer une douche ou une nuit."""
LIGNES_PREREQUIS_PILES = """- **Rien à installer.** L'intégration suit l'usure des piles des thermomètres et des têtes de vos pièces.
- Après un changement de pile, appuyez sur le bouton de l'appareil dans la page Piles et signal."""
LIGNES_PREREQUIS_PILES_PAC = """- **Rien à installer.** L'intégration suit l'usure des piles des thermomètres de vos pièces.
- Après un changement de pile, appuyez sur le bouton de l'appareil dans la page Piles et signal."""
LIGNES_PREREQUIS_ESSAIS = """- **Rien à installer.** Quand la maison est vide, l'intégration peut faire de courts essais de chauffe pour mieux connaître vos pièces.
- Un budget d'heures limite ces essais. Vous le réglez dans la page Essais."""
LIGNES_PREREQUIS_CLIM = """- **Des unités qui savent refroidir.** Rien d'autre à installer.
- La climatisation suit la même semaine que le chauffage. Pendant une absence, elle reste éteinte.
- Le chauffage et la climatisation ne se suivent jamais de près : Redoux attend 6 heures entre les deux."""
LIGNES_PREREQUIS_PRESENCE = """- **Un volet déclaré dans une fenêtre suffit** : le manœuvrer sur place montre que quelqu'un est là. Vous pouvez ajouter des capteurs de présence et d'autres appareils dans Configurer, Présence.
- Le matin, la zone passe en Confort jusqu'à 14 h. L'après-midi, jusqu'au Confort du soir. Rien ne se déclenche la nuit, ni dans la demi-heure qui suit un Confort.
- Un ordre donné depuis un écran, une application ou une automatisation ne compte pas."""
LIGNES_PREREQUIS_DELESTAGE = """- **Un compteur qui donne la puissance de toute la maison** à Home Assistant, en watts, au moins une fois par minute.
- Choisissez-le dans Configurer, Délestage, avec la puissance à ne pas dépasser : un peu moins que celle de votre abonnement.
- Le disjoncteur reste la seule protection de votre installation."""
LIGNES_PREREQUIS_EXTERIEUR = """- **Un thermomètre placé dehors**, à l'ombre et à l'abri du vent, qui ne fait partie d'aucune pièce.
- Sans lui, la température extérieure vient de la météo."""
LIGNES_PREREQUIS_NOTIFICATIONS = """- **L'application Home Assistant** sur votre téléphone, ou un autre service de messages déjà réglé dans Home Assistant.
- Les alertes du chauffage y arrivent : panne, pile faible, chauffage arrêté."""


def _lignes_bloc(bloc, details=None):
    """Lignes visibles d'un bloc, puis les lignes de détail demandées (indices ; tous si `details` est None)."""
    _titre, visibles, repliees = bloc
    sup = repliees.split("\n")
    if details is not None:
        sup = [sup[i] for i in details]
    return visibles + "\n" + "\n".join(sup)


def prerequis_fonction(cle, type_chauffage=None):
    """Texte markdown court de ce qu'il faut pour une fonction facultative (page « Fonctions » du panneau). Gaz : les
    relevés arrivent 2 à 3 jours après la consommation ; le prix du kWh se saisit à l'activation."""
    if cle == FONCTION_PILES and type_chauffage == "pac":
        return LIGNES_PREREQUIS_PILES_PAC
    if cle == FONCTION_GAZ:
        return (_lignes_bloc(BLOC_GAZ, [0, 2])
                + "\n- Le prix du kWh, hors abonnement, vous est demandé à l'activation.")
    if cle == FONCTION_VOLETS:
        return _lignes_bloc(BLOC_VOLETS) + "\n- **Au moins un volet déclaré** avec sa fenêtre, dans une pièce de l'intégration."
    return {FONCTION_HUMIDITE: LIGNES_PREREQUIS_HUMIDITE, FONCTION_PILES: LIGNES_PREREQUIS_PILES, FONCTION_CLIM: LIGNES_PREREQUIS_CLIM,
            FONCTION_PRESENCE: LIGNES_PREREQUIS_PRESENCE, FONCTION_DELESTAGE: LIGNES_PREREQUIS_DELESTAGE,
            FONCTION_ESSAIS: LIGNES_PREREQUIS_ESSAIS, FONCTION_EXTERIEUR: LIGNES_PREREQUIS_EXTERIEUR,
            FONCTION_NOTIFICATIONS: LIGNES_PREREQUIS_NOTIFICATIONS}.get(cle, "")


PHRASE_FONCTIONS_PLUS_TARD = "Vous pourrez activer ces fonctions plus tard dans Redoux, page Réglages, bouton Fonctions."
AIDE_CHALEUR = ("""- **Fenêtres.** Redoux compare la température dehors et dans chaque pièce. L'Accueil donne la prochaine plage où ouvrir rafraîchit la maison.
- **Volets.** Si une pièce risque d'avoir trop chaud, ses volets se ferment avant l'arrivée du soleil, puis se rouvrent. Pour cela, activez **Piloter les volets** dans la page Volets.
- **Température.** La limite est « Température maximale », dans la page Volets.

Pour décider des volets, Redoux ne compte jamais sur l'aération : il ne peut pas savoir si vous ouvrirez les fenêtres.""")


def icu(texte):
    """Texte markdown pour une traduction de HA : rien à protéger hors balises (aucune accolade, aucune balise). Les
    textes de cette page n'en contiennent pas ; la fonction le vérifie."""
    if "{" in texte or "}" in texte or "<" in texte:
        raise ValueError("texte à protéger pour ICU")
    return texte
