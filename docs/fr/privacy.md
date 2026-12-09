---
source: docs/privacy.md
source-sha256: e82f389ceac01e7b2d90740c519cf0ed406d709e9864e1da0912d4df484f86d8
---

# Politique de confidentialité de l'app Lineup

*Cette politique couvre l'app Lineup pour iPhone et Mac telle que publiée sur l'App Store,
et ce site. Son éditeur est le vendeur indiqué sur la page App Store de l'app. Dernière
modification : 9 décembre 2026 (le relais de notifications, l'écran Comptes).*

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
  code que votre hub affiche.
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

Pour toute question sur cette politique, ouvrez une issue sur le dépôt du projet :
[github.com/robinalexandre/lineup/issues](https://github.com/robinalexandre/lineup/issues).
Pour ce que vous préférez ne pas écrire en public, utilisez le formulaire privé de
[SECURITY.md](../../SECURITY.md) ; seul le mainteneur le lit. Si vous vivez dans l'Union
européenne, vous pouvez aussi saisir votre autorité de protection des données (la CNIL en
France).

## Modifications

Quand cette politique change, la nouvelle version est publiée à cette adresse avec sa date,
et l'historique du dépôt garde chacune des précédentes.
