---
source: docs/privacy.md
source-sha256: b3f7aa6dab9f1c3fea93b200c9300e2e73a47df17911c882c7dda71a49af6730
---

# Politique de confidentialité de l'app Lineup

*Cette politique couvre l'app Lineup pour iPhone et Mac telle que publiée sur l'App Store,
ses connexions Google et Microsoft, et ce site. Son éditeur est le vendeur indiqué sur la
page App Store de l'app. Dernière modification : 12 décembre 2026 (Apple Santé).*

## En bref

- Lineup n'a pas de compte chez nous, pas de mesure d'audience, pas de publicité, aucun
  suivi et aucun code tiers qui collecte quoi que ce soit.
- Lineup parle à un seul serveur : votre hub, le serveur que vous hébergez vous-même et
  avec lequel vous appairez l'app. Nous, l'éditeur, n'avons aucun accès à votre hub ni à ce
  qu'il contient.
- Votre hub peut transmettre ce que vous lui demandez aux services que vous y avez
  configurés, comme le fournisseur de modèle d'IA que vous avez choisi. Cela se passe sur
  votre serveur, avec vos comptes.
- Pour livrer les notifications, votre hub passe par notre relais de notifications, sauf
  s'il a sa propre clé de notifications Apple. Le relais ne reçoit jamais le texte d'une
  notification, et ne garde qu'une empreinte du jeton de notifications de votre appareil
  ([Notifications](#notifications)).
- Un compte Google ou Microsoft que vous ajoutez se connecte sur la page de Google ou de
  Microsoft, et ce que Lineup y lit ne va qu'à votre hub : nous ne le recevons jamais, ne
  le vendons jamais et ne nous en servons jamais pour de la publicité
  ([Données utilisateur Google](#données-utilisateur-google),
  [Données Microsoft](#données-microsoft)).
- Sur un iPhone ou un iPad, vous pouvez laisser l'app lire des types de données d'Apple
  Santé, un par un. Elles ne vont qu'à votre hub, jamais à iCloud ni à nous, et votre hub
  les oublie quand vous désactivez le type ([Apple Santé](#apple-santé)).
- La démo (« Essayer la démo » sur le premier écran) tourne sur des données d'exemple
  intégrées à l'app et n'envoie rien nulle part.

## Ce que l'app envoie, et où

Tout ce que Lineup affiche et tout ce que vous y écrivez circule uniquement entre l'app et
votre hub : rappels, notes, pull requests et leurs vérifications, sessions de code, séances,
recettes, repas et leurs photos, messages vocaux, discussions avec votre assistant, les
lieux que vous choisissez et, seulement si vous l'activez, votre position près de ces lieux.

- **Appairage** : votre hub donne à l'app un jeton, gardé dans le trousseau de votre
  appareil. Désappairer (Réglages › À propos › Désappairer cet appareil) efface le jeton, la
  copie hors ligne de l'app et tout ce qui attendait d'être envoyé.
- **Copie hors ligne** : l'app garde sur votre appareil les dernières données reçues, pour
  les afficher sans connexion.
- **Comptes** (Réglages › Comptes) : le mot de passe d'une boîte mail ou d'un agenda que
  vous ajoutez part une fois vers votre hub, qui le garde ; l'app ne le garde pas. Ajouter un
  compte Google ouvre la page de connexion de Google dans une fenêtre de navigation
  sécurisée : ce que vous y tapez ne va qu'à Google, et le code à usage unique que Google
  renvoie va à votre hub. Un compte Microsoft se connecte sur la page de Microsoft avec un
  code que votre hub affiche. À quoi chacun donne accès, et comment le reprendre :
  [Données utilisateur Google](#données-utilisateur-google),
  [Données Microsoft](#données-microsoft).
- **Rien d'autre** : en dehors de ces pages de connexion, l'app n'a aucun autre serveur à
  appeler. Sa seule bibliothèque hors des
  frameworks d'Apple est l'analyseur Markdown open source d'Apple, qui tourne sur l'appareil.
  Les rapports de plantage n'arrivent à l'éditeur que si vous avez choisi de les partager
  avec les développeurs dans les réglages de votre appareil, et passent par Apple.

## Ce que votre hub en fait

Votre hub est un logiciel que vous faites tourner et que vous configurez. Ce qu'il garde,
combien de temps, et quels services il appelle dépendent de vous :

- **Le modèle d'IA** : votre hub envoie vos questions, et le contenu dont elles ont besoin,
  au fournisseur de modèle avec lequel vous l'avez configuré (par exemple Anthropic, OpenAI
  ou Mistral), ou à un modèle qui tourne sur votre propre machine. Lineup ne parle jamais
  elle-même à un fournisseur de modèle.
- **Les services que vous connectez** : GitHub, votre messagerie et votre agenda, vos
  appareils de la maison et d'autres reçoivent ce qu'il faut pour faire ce que vous demandez.
- **Les noms de lieux** : si votre hub est réglé pour nommer les lieux, il envoie une position
  hors de vos lieux enregistrés au service de cartes qu'il utilise.

La documentation du projet dit ce que chaque fonction envoie et où
([settings.md](../settings.md) liste chaque réglage).

## Données utilisateur Google

Cette partie couvre les données que Lineup reçoit des API Google quand vous ajoutez un
compte Google pour vos agendas dans Réglages › Comptes (« Se connecter avec Google »).

**Ce à quoi Lineup accède**, seulement après votre accord sur la page de consentement de
Google, et seulement ce dont vos choix ont besoin :

- **votre adresse e-mail** (`openid`, `userinfo.email`) : pour nommer le compte dans l'écran
  Comptes et distinguer vos comptes Google ;
- **la liste de vos agendas** (`calendar.calendarlist.readonly`) : pour que vous choisissiez
  quels agendas s'affichent et dans lequel vont les nouveaux événements ;
- **vos événements** (`calendar.events`) : pour afficher votre agenda dans l'app et à votre
  assistant, vérifier si quelque chose y est déjà, et créer ou modifier un événement une
  fois que vous l'avez accepté. Lineup vous demande avant de créer ou de modifier un
  événement, et attend votre oui.

Ces deux champs d'application sont toujours demandés ensemble, toujours les mêmes. Les
événements sont demandés avec le droit de les modifier même si vous choisissez la lecture
seule : Lineup n'écrit alors jamais dans votre agenda, c'est un choix de Lineup et non une
limite imposée par Google.

Lineup ne demande pas votre Gmail, vos contacts, votre Drive ni aucune autre donnée Google
avec cette connexion. Gmail, si vous l'ajoutez, passe par un mot de passe d'application en
IMAP, pas par cette connexion.

**Où elles vont et où elles sont gardées.** L'app ouvre la page de connexion de Google dans
une fenêtre de navigation sécurisée : ce que vous y tapez ne va qu'à Google. Google remet à
l'app un code à usage unique, que l'app transmet directement à votre propre serveur Lineup
(votre hub) et ne garde pas. Votre hub échange ce code auprès de Google, garde la connexion
obtenue (un jeton d'actualisation) dans son dossier de données (`accounts.json`, lisible
seulement par le propriétaire du serveur), et lit vos agendas directement chez Google. Vos
données Google restent sur votre serveur et sur vos appareils. Nous, le développeur,
n'avons aucun serveur qui les reçoit : elles ne nous parviennent jamais, et ne passent
jamais par notre relais de notifications, qui ne transporte qu'un texte générique
([Notifications](#notifications)).

**Comment elles sont utilisées et partagées.** Seulement pour fournir les fonctions
ci-dessus, que vous voyez et utilisez. Vos données Google ne sont jamais vendues, jamais
utilisées pour de la publicité, jamais pour établir un profil de vous, et personne ne les
lit, à part vous et qui gère votre serveur. Quand vous demandez à votre assistant quelque
chose qui a besoin de votre agenda, votre hub envoie les événements nécessaires au
fournisseur de modèle d'IA avec lequel vous l'avez configuré (ou à un modèle qui tourne sur
votre propre machine), seulement pour rédiger cette réponse, avec votre propre compte chez
ce fournisseur. Lineup n'utilise pas les données utilisateur Google pour développer,
améliorer ou entraîner des modèles d'IA ou d'apprentissage automatique, et le développeur
ne les a jamais pour le faire.

**Combien de temps elles sont gardées, et les effacer.** Votre hub garde la connexion Google
jusqu'à ce que vous retiriez le compte. Il lit les événements chez Google quand il en a
besoin et ne garde pas de copie à part de votre agenda ; il reste la copie hors ligne de
l'app sur votre appareil et ce que votre hub garde de vos propres conversations avec votre
assistant, les deux sous votre contrôle. Retirer le compte (Réglages › Comptes, le compte,
**Retirer le compte**) efface tout de suite la connexion de votre hub et la révoque chez Google.
Désappairer l'app efface sa copie hors ligne.

**Reprendre l'accès.** Retirez le compte dans Lineup (ci-dessus), ou à tout moment sur
[myaccount.google.com/permissions](https://myaccount.google.com/permissions) : choisissez
Lineup, puis supprimez son accès. Votre hub arrête alors de lire votre agenda, et la carte
du compte affiche **Reconnecte-toi**.

**Usage limité (Limited Use).** Google demande cette déclaration en anglais :

> Lineup's use and transfer to any other app of information received from Google APIs will
> adhere to the
> [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy),
> including the Limited Use requirements.

En français : l'utilisation et le transfert à toute autre app, par Lineup, des informations
reçues des API Google respecteront le
[règlement sur les données utilisateur des services d'API Google](https://developers.google.com/terms/api-services-user-data-policy),
y compris les exigences d'usage limité.

## Données Microsoft

Quand vous ajoutez un compte Outlook.com, Hotmail ou Microsoft 365, vous vous connectez sur
la page de Microsoft (microsoft.com/devicelogin) avec un code que votre hub affiche. Selon
ce que vous choisissez d'utiliser, Lineup demande :

- **votre nom et votre adresse e-mail** (`openid`, `profile`, `email`) : pour nommer le
  compte ;
- **vos agendas** (`Calendars.Read`, ou `Calendars.ReadWrite` quand vous laissez Lineup
  ajouter des événements) : pour afficher votre agenda et créer les événements que vous
  acceptez ;
- **vos mails** (`IMAP.AccessAsUser.All`) : pour les lire et, si vous autorisez l'écriture,
  rédiger des brouillons, marquer et classer. Lineup ne supprime jamais un mail, et n'en
  envoie jamais un de lui-même ;
- **rester connecté** (`offline_access`).

Les mêmes règles que pour Google s'appliquent : votre hub garde la connexion (un jeton
d'actualisation) dans son dossier de données et parle directement à Microsoft ; rien ne
nous en parvient, ni à notre relais de notifications ; ces données ne sont jamais vendues,
jamais utilisées pour de la publicité, et jamais pour entraîner des modèles d'IA ; votre hub
envoie ce dont une demande a besoin au fournisseur de modèle d'IA que vous avez choisi,
seulement pour vous répondre. Pour reprendre l'accès, retirez le compte dans Réglages ›
Comptes, ce qui efface la connexion de votre hub, et supprimez l'accès de Lineup dans votre
compte Microsoft ([account.live.com/consent/Manage](https://account.live.com/consent/Manage)
pour un compte personnel ; [myapps.microsoft.com](https://myapps.microsoft.com) ou votre
administrateur pour un compte professionnel ou scolaire).

## Apple Santé

Seulement sur un iPhone ou un iPad (Santé n'existe pas sur le Mac), seulement si vous
l'activez, et seulement pour ce que vous choisissez. Dans Réglages › Santé, vous cochez les
types un par un : pas, séances, sommeil, fréquence cardiaque, fréquence cardiaque au repos,
variabilité de la fréquence cardiaque, poids et énergie active. Rien n'est lu dans Santé
avant que vous cochiez un type, et iOS demande votre accord pour chacun, que vous pouvez
retirer à tout moment dans Réglages › Santé › Accès aux données et appareils.

- **Où cela va.** Vers votre hub, le serveur que vous hébergez et avec lequel vous avez
  appairé l'app, et nulle part ailleurs : pas vers iCloud, pas vers nous (l'éditeur), pas
  vers notre relais de notifications, pas vers une mesure d'audience ou de la publicité, et
  l'app ne s'en sert jamais pour de la publicité ni du marketing. Votre hub le garde avec vos
  autres données, dans un fichier à part que seul le hub lit, et s'en sert pour vous
  répondre : votre assistant le lit quand vous l'interrogez sur votre semaine, votre
  sommeil, votre entraînement ou votre poids, et quand il écrit un bilan que vous avez
  demandé. Si vous connectez un compte Withings à votre hub, les deux sont fusionnés sur
  votre hub.
- **Ce qui est envoyé.** Les chiffres et leurs instants : par exemple les pas d'une heure,
  les phases d'une nuit, le sport, la durée, l'énergie, la distance et la fréquence
  cardiaque moyenne d'une séance, un poids. Jamais votre nom, le nom de votre appareil,
  l'app d'où vient un chiffre, un lieu ni un dossier médical.
- **En arrière-plan.** Une fois un type coché, iOS réveille l'app quand de nouvelles
  données de ce type arrivent, et l'app les envoie à votre hub sans que vous l'ouvriez.
- **Votre hub et le modèle d'IA.** Ce que lit votre hub, y compris ces données, peut être
  transmis au fournisseur de modèle d'IA que vous y avez configuré quand vous posez une
  question qui en a besoin ([Ce que votre hub en fait](#ce-que-votre-hub-en-fait)).
  Lineup lui-même ne l'envoie jamais à un fournisseur de modèle.
- **Désactiver.** Décocher un type arrête de le lire et demande à votre hub d'effacer ce
  qu'il en garde ; « Tout désactiver et l'effacer du hub » le fait pour tous, et désappairer
  l'appareil demande aussi au hub de les oublier. Ce qui est dans l'app Santé elle-même
  n'est jamais modifié ni supprimé : Lineup lit seulement, et n'écrit jamais dans Santé. Si
  votre hub est injoignable à ce moment, vous pouvez effacer les données sur le hub vous-même
  ([Vos droits et contact](#vos-droits-et-contact)).

## Notifications

Apple ne livre des notifications à l'app de l'App Store que si elles sont signées avec la
clé de notifications de l'éditeur, que votre hub n'a pas. Votre hub confie donc chaque
notification au relais de notifications de l'éditeur (`lineup-agent.tech/relay/v1`),
gratuit pour l'instant, qui la signe et la transmet à Apple. L'app elle-même ne parle
jamais au relais : c'est votre hub. Qui gère votre hub peut couper cela (`HUB_PUSH=off`) ;
l'app se met alors à jour quand vous l'ouvrez, et en arrière-plan quand le système le
permet.

**Ce qui passe par le relais, pour chaque notification**, et n'est pas gardé une fois
remis à Apple :

- le jeton de notifications de votre appareil (l'adresse qu'Apple donne à l'app pour ses
  notifications) et s'il s'agit d'une version de développement ou de l'App Store ;
- un texte générique, le même pour toutes les notifications (« Lineup » / « Du nouveau
  pour toi ») ;
- le genre d'événement, comme « un rappel arrive à échéance » ou « une pull request vous
  attend », pour afficher les bons boutons ; le nombre de la pastille ; s'il faut jouer un
  son ;
- une référence opaque, que l'app renvoie à votre hub pour y chercher le vrai titre et le
  vrai texte, qu'elle affiche à la place du texte générique. Si cela échoue, le texte
  générique reste.

Jamais un titre, un texte, un nom ni rien d'autre de vos données. Le secret de votre hub
auprès du relais accompagne chaque requête, et le relais voit l'adresse internet de votre
hub (celle de votre serveur, pas de votre téléphone).

**Ce que le relais garde :**

- pour votre hub : un identifiant aléatoire, le nom « Home hub » (le même pour tous les
  hubs), une empreinte (hash) de son secret, la date de son enregistrement et le jour de sa
  dernière notification. Un hub qui n'a envoyé aucune notification 7 jours après son
  enregistrement est supprimé ;
- pour chaque appareil que votre hub enregistre : une empreinte (SHA-256) de son jeton de
  notifications, jamais le jeton lui-même, avec l'identifiant de votre hub et la date. Elle
  est supprimée quand l'appareil arrête les notifications de votre hub, quand Apple signale
  que le jeton n'est plus valable (il change quand l'app est réinstallée), ou avec
  l'enregistrement de votre hub ; après 30 jours sans aucune notification de votre hub, un
  autre hub peut la reprendre ;
- dans son journal : l'identifiant et l'adresse internet de votre hub quand il
  s'enregistre et, pour une notification refusée par Apple, l'identifiant de votre hub, les
  premiers caractères de l'empreinte du jeton et la réponse d'Apple. Le journal tourne par
  taille (30 Mo au plus) et est effacé à chaque redéploiement du relais. Les comptes
  d'enregistrements par adresse restent en mémoire 24 heures.

Rien ne relie cela à vous : il n'y a pas de compte, et le relais n'apprend jamais qui
utilise le hub. Pour faire supprimer tout de suite l'enregistrement de votre hub,
écrivez-nous (plus bas) avec son identifiant (`push-relay.json` dans le dossier de données
de votre hub). Les détails techniques sont dans [hub.md](hub.md#notifications-push).

## Autorisations que l'app peut demander

Toutes sont facultatives, demandées seulement quand vous utilisez la fonction, et
modifiables à tout moment dans les réglages de votre appareil.

- **Notifications et alarmes** : pour afficher ce que votre hub envoie et faire sonner vos
  minuteurs.
- **Appareil photo** : pour photographier un repas et scanner un QR code d'appairage.
- **Photos** : pour joindre une photo à un repas.
- **Micro** : pour enregistrer un message vocal pour votre assistant. L'enregistrement ne
  va qu'à votre hub.
- **Face ID ou Touch ID** : pour verrouiller des parties de l'app. La vérification se fait
  sur votre appareil.
- **Position** : désactivée par défaut. Une fois activée, l'app prévient votre hub quand
  vous arrivez à un des lieux choisis ou le quittez, quand vous arrivez quelque part et en
  repartez, et à peu près où vous êtes. Elle ne suit votre trajet que si vous activez aussi
  le « Suivi régulier », un second interrupteur, désactivé par défaut : elle envoie alors une
  position tous les 100 m environ en arrière-plan, avec le niveau de batterie, pour que votre
  historique montre les trajets courts et que votre hub sache où votre téléphone était en
  dernier. Les positions ne vont qu'à votre hub. Si votre téléphone se tait avec le suivi
  régulier activé, votre hub vous le dit dans vos propres discussions, avec cette dernière
  position.
- **Santé** (iPhone et iPad) : pour lire, type par type, les données que vous cochez dans
  Réglages › Santé, et les envoyer à votre hub seulement ([Apple Santé](#apple-santé)).
- **Réseau local** : pour joindre votre hub quand il tourne chez vous, sur votre réseau.

## La démo

« Essayer la démo » sur le premier écran ouvre l'app sur des données d'exemple intégrées :
des noms, des lieux et des éléments fictifs. Rien de ce que vous faites dans la démo n'est
envoyé. Quitter la démo l'efface.

## Ce site

Ce site ne pose aucun cookie et ne charge rien depuis ailleurs. Son serveur web tient un
journal d'accès ordinaire (adresse, heure, page demandée, réponse) pour faire tourner le
site ; les pages dont le chemin contient l'adresse d'un hub ne sont pas journalisées. Les
adresses sous `/relay/v1` sont le relais de notifications ([Notifications](#notifications)),
pas ce site.

## Enfants

Lineup ne s'adresse pas aux enfants de moins de 13 ans.

## Vos droits et contact

Nous ne détenons aucune donnée sur vous en tant qu'utilisateur de l'app, hormis ce que
garde le relais de notifications ([Notifications](#notifications)) : une empreinte du jeton
de notifications de votre appareil et l'enregistrement de votre hub, que nous ne pouvons
pas relier à vous. Vos données sont sur vos appareils et sur votre hub, où vous pouvez les lire, les exporter et les effacer.

Pour toute question sur cette politique ou sur vos données, écrivez à
[contact@lineup-agent.tech](mailto:contact@lineup-agent.tech), ou ouvrez une issue sur le
dépôt du projet :
[github.com/robinalexandre/lineup/issues](https://github.com/robinalexandre/lineup/issues).
Pour signaler une faille de sécurité, utilisez le formulaire privé de
[SECURITY.md](../../SECURITY.md) ; seul le mainteneur le lit. Si vous vivez dans l'Union
européenne, vous pouvez aussi saisir votre autorité de protection des données (la CNIL en
France).

## Modifications

Quand cette politique change, la nouvelle version est publiée à cette adresse avec sa date,
et l'historique du dépôt garde chacune des précédentes. Les
[conditions d'utilisation](terms.md) l'accompagnent.
