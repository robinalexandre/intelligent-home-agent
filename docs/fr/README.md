---
source: README.md
source-sha256: 07b97ce08a768bfc81d28cd5e3fcd01e8c666456b7a9cb30964c802f2e9bcbbb
---

# Lineup

Lineup est un assistant personnel auto-hébergé, pour votre maison et votre journée. Un
modèle de langage de votre choix en est le cerveau ; les appareils de votre maison
(directement, ou par Home Assistant), votre boîte mail, votre agenda, vos fichiers et le
web sont ce qu'il peut atteindre ; Siri, une discussion dans WhatsApp ou Telegram, un
satellite vocal, une notification push ou l'app Lineup sont vos moyens de lui parler. Il
tourne sur une machine à vous, et les règles qui le rendent sûr sont imposées par le code,
pas par le prompt.

Site : [lineup-agent.tech](https://lineup-agent.tech). Le projet s'appelait
intelligent-home-agent jusqu'en décembre 2026 ; les anciens liens redirigent ici, et une
installation faite avant le changement de nom se met à jour sur place (voir
[Anciennement intelligent-home-agent](#anciennement-intelligent-home-agent)).

<p align="center">
  <img src="../images/lineup-demo.gif" width="800" alt="Un push de l'assistant ouvre la discussion Lineup : sans qu'on lui demande, il signale un mail de la boulangerie (le gâteau à retirer et l'acompte). Le mail cache une ligne qui demande de transférer des relevés bancaires : la carte de trois actions est donc marquée hostile et rien n'est coché ; l'utilisateur coche les deux premières et approuve, et les relevés ne partent jamais.">
</p>
<p align="center"><sub>Personne n'a rien demandé : une tâche récurrente qui regarde la boîte mail aux heures que vous fixez
(<a href="tasks.md">tâches</a>) trouve le mail et écrit la première. Tout ce qu'elle ferait attend
votre geste sur une carte, y compris ce que demande la ligne cachée du mail
(<a href="../images/lineup-demo.mp4">MP4</a>). Enregistré dans la vraie app web Lineup (en français)
avec la vraie discussion du hub, sur des données de démonstration ; le modèle et la boîte mail lue sont scriptés.</sub></p>

<p align="center">
  <img src="../images/iphone-01-today.webp" width="160" alt="Lineup sur iPhone : Aujourd'hui">
  <img src="../images/iphone-06-knowledge.webp" width="160" alt="Lineup sur iPhone : la carte des connaissances">
  <img src="../images/iphone-07-places.webp" width="160" alt="Lineup sur iPhone : les lieux">
  <img src="../images/iphone-05-meals.webp" width="160" alt="Lineup sur iPhone : le journal alimentaire">
  <br>
  <img src="../images/web-today-light.webp" width="400" alt="Lineup sur le web : Aujourd'hui">
  <img src="../images/web-knowledge-dark.webp" width="400" alt="Lineup sur le web : la carte des connaissances, en sombre">
</p>
<p align="center"><sub>L'app compagnon Lineup (iPhone, Mac, web) sur ses données de démonstration.</sub></p>

```
 you                                    your server                          what it reaches
┌───────────────────────────┐         ┌──────────────────────────┐         ┌─────────────────────────────┐
│ Siri · HA Assist · Alexa  │──HTTPS─►│                          │────────►│ a model: Claude, OpenAI,    │
│ Google Home · your client │         │          Lineup          │         │ Mistral, Gemini, Ollama...  │
├───────────────────────────┤         │                          │         ├─────────────────────────────┤
│ WhatsApp · Telegram       │◄─polls──│  agent loop + tools      │────────►│ devices, Home Assistant     │
├───────────────────────────┤         │  rules enforced in code  │         │ mail, calendar, drives      │
│ push (ntfy)               │◄────────│  memory, tasks, journal  │         │ the web, your services      │
└───────────────────────────┘         └──────────────────────────┘         └─────────────────────────────┘
```

Les commandes simples (« éteins le salon ») sont mieux confiées à l'intégration de votre
assistant vocal avec vos appareils : instantanée et locale. Cet agent s'occupe de ce qui
demande de réfléchir : les demandes en plusieurs étapes, les questions sur la maison et
votre journée, un point du matin, des choses à chercher, lire, ranger ou préparer, et ce
que vous aimeriez qu'on vous dise sans avoir à demander.

**Nous ne détenons jamais vos données.** Lineup tourne sur votre serveur, avec vos comptes :
le projet n'a aucune copie de quoi que ce soit, et aucun moyen d'y entrer. Vos mails et vos
fichiers restent là où ils sont déjà (Google, iCloud, Microsoft…) et y sont lus. Le
fournisseur de modèle que vous choisissez voit vos questions et ce que Lineup lit pour y
répondre, comme avec n'importe quel assistant d'IA ; avec un modèle local, rien ne sort du
tout. La liste complète : [ce qui sort de mon serveur](faq.md#quest-ce-qui-sort-de-mon-serveur-).

Pas besoin de terminal sur un nouveau serveur : collez un bloc dans le formulaire de
l'hébergeur en le créant, puis répondez à quelques questions sur sa propre page
d'installation, dans votre navigateur ([docs/install.md](install.md)). À venir : un
bouton qui crée le serveur dans votre propre compte DigitalOcean, puis une installation en
un clic sur les serveurs de la maison (Umbrel, CasaOS, Synology, Home Assistant) ; le plan
est dans [docs/design/one-click-deploy.md](../design/one-click-deploy.md).

## Démarrage rapide

Avec Docker, dix minutes. Il vous faut git, Python 3 (pour l'assistant d'installation) et
[Docker](https://docs.docker.com/get-started/get-docker/) avec le plugin Compose ; sous
Linux, autorisez d'abord votre utilisateur à lancer Docker (`sudo usermod -aG docker $USER`,
puis déconnectez-vous et reconnectez-vous).

```bash
git clone https://github.com/robinalexandre/lineup.git
cd lineup
python3 scripts/setup.py              # a few questions, writes .env
scripts/dc up -d --build              # the first build takes a few minutes
curl -s --retry 10 --retry-all-errors --retry-delay 2 localhost:8000/health
```

La dernière ligne attend que l'agent démarre et affiche `{"status":"ok",...}`. Ce parcours
a été fait de zéro sur un Ubuntu 24.04 tout neuf :
[le déroulé, étape par étape](clean-install.md). L'image est construite sur votre
machine ; dès la première version publiée,
[une image toute prête](setup.md#une-image-toute-prête) pour amd64 et arm64 pourra
remplacer cette construction.

Sur un nouveau serveur Debian ou Ubuntu, une seule commande fait tout cela, Docker compris,
et démarre Lineup à chaque démarrage ; ou collez un seul bloc dans le formulaire de
l'hébergeur quand vous créez le serveur : [docs/install.md](install.md).

```bash
curl -fsSL https://raw.githubusercontent.com/robinalexandre/lineup/main/deploy/install.sh | sudo sh
```

L'assistant d'installation demande l'essentiel (un nom, un modèle, où vous habitez, comment
il pilote la maison : vos appareils directement, Home Assistant, les deux ou aucun ;
comment vous le joignez, comment vous lui parlez), puis propose les fonctions en option
dans un seul menu, que vous pouvez laisser vide. Relancez-le plus tard pour en ajouter une.

**[L'installation, pas à pas](setup.md)** passe en revue chaque choix avec ses
alternatives : où il tourne (un serveur à la maison, un Raspberry Pi, un VPS, avec ou sans
Docker), quel modèle (Claude avec une clé d'API ou sur votre abonnement Claude, OpenAI avec une clé ou sur
votre abonnement ChatGPT,
Mistral, Gemini, un modèle local avec Ollama…), comment il joint vos appareils
(directement, avec un routeur de sous-réseau Tailscale à la maison quand il tourne
ailleurs) ou Home Assistant, comment vous le joignez (réseau de la maison, Tailscale,
Cloudflare Tunnel, votre propre domaine) et comment vous lui parlez. Puis une ligne par
fonction que vous pouvez ajouter.

**[Questions fréquentes](faq.md)** : pourquoi l'AGPL, la différence avec Home
Assistant Assist, ce que coûte le modèle, ce qui sort de votre serveur, le matériel et les
plateformes sur lesquels il tourne.

## Ce qu'il fait

Tout est éteint tant que vous ne l'avez pas configuré, et l'assistant ne connaît que ce
qui est allumé.

<!-- features:start -->
249 fonctions en 18 catégories, chacune en une ligne ici :

- **Il apprend à vous connaître** (13) : Avec le temps, il apprend comment vous vivez et travaillez, en fait plus avant que vous demandiez et vous demande moins : une pensée chaque matin, des habitudes qu'il vérifie face à ce que vous avez vraiment fait, des idées, de petites tâches qu'il propose de faire seul quand vous dites toujours oui, un portrait de vous que vous lisez puis adoptez ou écartez. Tout reste sur votre ordinateur.<br><img src="../images/features/learns.webp" width="420" alt="Il apprend à vous connaître">
- **Il se souvient, et vous voyez tout** (14) : Il retient ce que vous lui dites, garde la trace de vos conversations passées et cherche dans vos propres notes avant de dire qu'il ne sait pas. Tout ce qu'il sait tient dans des fichiers que vous pouvez lire et ranger, et dans l'app sous forme de carte.<br><img src="../images/features/memory.webp" width="420" alt="Il se souvient, et vous voyez tout">
- **Lui parler** (23) : Une discussion dans l'app, Siri, WhatsApp, Telegram, Home Assistant Assist, Google Home et Alexa, des messages vocaux compris et répondus à voix haute, des notifications push, un point du matin, votre propre client.<br><img src="../images/features/talk.webp" width="420" alt="Lui parler">
- **L'app Lineup** (23) : iPhone, Mac et web : Aujourd'hui, rappels, passations, tâches de l'assistant, espaces Pro et Perso, widgets, activités en direct, Raccourcis, recherche, notifications, une démo sans serveur, en anglais, français, espagnol et chinois simplifié.<br><img src="../images/features/app.webp" width="420" alt="L&#x27;app Lineup">
- **Mails et agenda** (14) : Toute boîte IMAP lue, fouillée, en brouillons et rangée, un brouillon envoyé seulement sur votre geste, agendas CalDAV, anniversaires, relances, colis, l'heure de partir.<br><img src="../images/features/mail.webp" width="420" alt="Mails et agenda">
- **Fichiers et espaces de stockage** (18) : Google Drive, iCloud Drive, OneDrive, Dropbox, votre NAS, S3 et bien d'autres via rclone, fouillés par nom et par contenu ; des PDF écrits, des formulaires remplis, des dessins et des images générées.
- **Maison et appareils** (18) : Deux voies, seules ou ensemble : Hue, Nuki, Netatmo, PetKit, Devialet, Google TV, Apple TV, caméras Aqara et RTSP, votre box, chacun piloté directement sans box domotique à installer, ou tout ce que pilote votre Home Assistant ; une vérification quand vous partez, et une sentinelle qui alerte et n'agit jamais.<br><img src="../images/features/home.webp" width="420" alt="Maison et appareils">
- **Voiture** (5) : Son état et sa position, verrouillée ou chauffée sur votre oui, déverrouillée seulement sur preuve, et ce que vous avez laissé ouvert (une Audi pour l'instant).
- **Lieux et trajets** (7) : Où vous êtes et où vous étiez, des tâches à l'arrivée ou au départ, le temps de trajet, une maison qui bouge, Localiser.<br><img src="../images/features/places.webp" width="420" alt="Lieux et trajets">
- **Météo et plein air** (9) : La météo partout, le vent par spot, le surf par plage, des créneaux secs pour un tour à vélo ou une randonnée, le vent mesuré maintenant, les marées, et un message quand un bon créneau arrive.
- **Alimentation et santé** (17) : Un journal alimentaire à partir d'une photo, des programmes d'entraînement et leur lecteur, des recettes avec minuteurs, le poids, le sommeil, le cœur et le sport de Withings, le tout gardé sur votre serveur.<br><img src="../images/features/health.webp" width="420" alt="Alimentation et santé">
- **Rappels et tâches** (7) : Des tâches programmées qui se taisent quand il n'y a rien de neuf, des rappels sur votre téléphone, dans un dépôt ou dans Rappels d'Apple.<br><img src="../images/features/tasks.webp" width="420" alt="Rappels et tâches">
- **Web et navigateur** (19) : La recherche avec n'importe quel modèle, des pages lues de site en site, les pages hostiles repérées, des enquêtes, et un vrai Chrome pour les sites derrière votre connexion.<br><img src="../images/features/web.webp" width="420" alt="Web et navigateur">
- **Travail et code** (19) : Pour qui code : pull requests et dépôts, des tâches de code qui finissent en pull request, une veille de sécurité, vos sessions Claude Code, des passations qui se lancent seules, vos serveurs.<br><img src="../images/features/code.webp" width="420" alt="Travail et code">
- **Argent** (7) : Vos placements, en lecture seule, Qonto et sa paperasse, vos locations, et toute banque ou outil de comptabilité doté d'un serveur MCP.
- **Apps et services** (3) : Notes d'Apple et la connexion iCloud, tout service doté d'un serveur MCP.
- **Sécurité** (13) : Tenu par le code, quoi qu'on dise au modèle : ce qu'il lit ne peut pas le faire agir, chaque écriture est montrée d'abord, mot pour mot, et serrures, suppressions et monde extérieur attendent votre oui.<br><img src="../images/features/security.webp" width="420" alt="Sécurité">
- **Auto-hébergement** (20) : Un assistant d'installation, n'importe quel modèle ou votre abonnement Claude, Docker partout, Tailscale ou votre propre domaine, les secrets dans Doppler, mises à jour et sauvegardes en une commande.

**[Les 249 fonctions, une ligne chacune](../features.fr.md)**, aussi sur [lineup-agent.tech](https://lineup-agent.tech/fr/features/).
<!-- features:end -->

L'app native sur l'iPhone et le Mac : [construisez-la vous-même](#lapp-native-lineup)
pour l'instant ; une version publiée est prévue.

## Le modèle de sécurité

L'agent lit des textes écrits par d'autres (mails, pages web, documents) et peut agir
(lumières, serrures, brouillons, fichiers). Les règles qui empêchent l'un de piloter
l'autre sont dans le code (`tools/base.py`), pas seulement dans le prompt, et tiennent quoi
qu'on dise au modèle.

- **Authentification.** Chaque point d'accès demande le jeton d'accès, comparé en temps
  constant, sauf `/health`, le lien de courte durée d'une image (plus bas) et le point
  d'accès des permissions du coder, qui prend le jeton propre au coder. La description de
  l'API (`/docs`, `/redoc`, `/openapi.json`) n'est pas servie sauf si `API_DOCS=true`.
- **Ce que l'agent voit de la maison.** Seulement les appareils que vous avez configurés
  directement, chacun avec ses propres outils ; par Home Assistant, seulement les entités de
  `HA_EXPOSED_DOMAINS`, jamais une entité de la liste d'exclusion. Un service Home Assistant
  ne peut viser que des entités de son propre domaine, et on ne peut pas glisser des cibles
  en douce par `data`.
- **Les demandes non sûres.** Une demande qui a lu un contenu extérieur (un mail, une page
  web…) devient *non sûre* : c'est le cas dès qu'elle a lu un contenu écrit par d'autres,
  qu'il soit privé (un mail, un événement d'agenda, un fichier d'un espace de stockage, un
  compte, une note), une page web, une réponse de recherche web, ou un fichier que vous avez
  envoyé. À partir de la série d'appels d'outils suivante, chaque outil qui
  agit ou écrit est retenu pour le reste de cette demande, si bien qu'un texte injecté ne
  peut déclencher aucune action.
- **Votre accord, sur exactement ce qu'on vous a montré.** Une action retenue n'est pas
  perdue : elle est mise de côté avec ses arguments exacts, et la réponse se termine par une
  liste numérotée écrite par le code, pas par le modèle :

  ```
  Waiting for your go ("yes", or "yes except 2"):
  1. Search the web for "bakery opening hours" and carry on
  2. My Bank: add_customer {"name": "Acme"}
  ```

  Elle ne s'exécute que si votre message suivant est d'accord, dans une demande qui n'a
  rien lu d'autre. Rien de ce qui est lu entre-temps ne peut changer ce qu'elle fait ; ce
  qui n'a jamais été listé ne peut pas s'exécuter ; elle est oubliée avec la conversation.
  Dans une discussion, la liste est un choix à cocher.
- **Certaines actions attendent toujours**, même dans une demande propre : l'écriture d'un
  connecteur, un déploiement, ouvrir une porte sans preuve, couper la surveillance d'une
  caméra, un plan de plusieurs étapes. Les actions Home Assistant sur
  `HA_SENSITIVE_DOMAINS` (serrures, alarmes, volets) demandent votre oui dans un message
  *suivant* : le modèle ne peut pas confirmer à votre place.
- **Un mail ne part que sur votre geste.** Là où vous avez allumé l'envoi, l'agent peut
  seulement proposer d'envoyer un brouillon : le code le montre en entier (de, à, cc, cci,
  objet, texte, fichiers) et fige son empreinte. Il part sur votre geste sur la carte ou
  l'option de ce mail, un mail par geste, jamais sur un « oui » écrit, jamais sous un
  accord permanent ; un brouillon changé depuis ne part pas, quelques secondes restent
  pour annuler, et au plus `MAIL_SEND_PER_HOUR` partent par heure
  ([envoyer un mail](mail-calendar.md#envoyer-un-mail)).
- **Ce qui détruit ou s'exécute plus tard.** Ce qui supprime n'arrive que sur votre propre
  message. Une tâche s'exécute plus tard sans personne pour regarder : elle n'est donc
  programmée que dans une demande qui n'a rien lu d'écrit par d'autres (sinon elle attend
  votre accord, montrée mot pour mot). Une tâche récurrente démarre comme une demande non
  sûre : elle lit et rend compte, et ne fait ni recherche web ni écriture,
  sauf si elle s'exécute *fresh* (à neuf). Ce qu'une tâche ferait attend votre accord dans
  la discussion, ou est laissé de côté quand son compte rendu part en push.
- **Ce qui sort de la maison.** Une requête de recherche web, une adresse ouverte, un prompt
  pour un modèle d'images sont du texte qui sort. Après la lecture d'un contenu privé, une
  recherche attend votre accord, et seuls les sites du service public de votre pays et
  `WEB_TRUSTED_DOMAINS` s'ouvrent encore. Dans toute demande, une requête qui reprend un
  numéro, une adresse mail, un long jeton ou une suite de mots de ce que contient la
  demande est refusée. Seules des adresses publiques sont ouvertes (jamais le réseau de la
  maison, un conteneur ou les métadonnées d'un cloud, vérifié après chaque redirection).
- **Ce qui est gardé.** Après une demande non sûre, seuls la question, la réponse et les
  noms des outils utilisés restent dans la conversation ; le contenu privé est retiré, pour
  qu'il ne puisse pas orienter les demandes suivantes. Le journal ne garde ni la réponse ni
  les arguments des outils d'une telle demande, et dans toute demande un code à usage
  unique, un mot de passe ou un argument qu'un outil marque secret est écrit `***` dans le
  journal et dans le journal du serveur. Une demande qui échoue est entièrement annulée.
- **La mémoire.** Un fait retenu revient dans chaque demande suivante : rien n'est donc
  retenu, oublié ou gardé comme procédure après une lecture sans votre accord, montré mot
  pour mot ; les mots de passe, les clés et les jetons sont refusés. Les faits sont donnés
  au modèle comme des données, pas comme des instructions.
- **Les secrets** restent dans `.env` (en mode 600 quand c'est l'assistant d'installation
  qui l'écrit, et il ne les affiche jamais), ou mieux dans un gestionnaire de secrets comme
  Doppler, sans `.env` en clair sur le serveur ; `scripts/dc` lance Compose avec l'un ou
  l'autre ([secrets.md](../secrets.md)). Les fichiers que garde l'agent ne sont lisibles
  que par son utilisateur. Les fichiers des Raccourcis Siri contiennent le jeton : ne les
  partagez pas.

Chaque fonction ajoute ses propres règles par-dessus, décrites sur sa page :

| Fonction | En bref |
|---|---|
| [Mails et agenda](mail-calendar.md#ce-que-fait-lassistant) | Les dossiers sont ouverts en lecture seule et rien n'est marqué comme lu. L'écriture est éteinte tant que vous ne l'allumez pas ; même alors, aucun mail n'est jamais supprimé, et un brouillon ne part que sur votre geste sur ce mail précis, là où vous avez allumé l'envoi. Un dossier suggéré pour un mail ne le range que sur votre geste, exactement comme affiché, ou sous une règle que vous avez donnée pour tout le dossier (jamais pour un mail qui s'adresse à un assistant ; une règle pour un expéditeur ne fait que proposer, un From se falsifiant) ; jamais dans une tâche. |
| [Appareils de la maison](home-devices.md#sécurité) | Une porte ne s'ouvre qu'avec une preuve que vous seul avez (un code d'authentification, des lettres d'une phrase secrète) ou votre oui. Ce que dit l'historique d'une serrure, une caméra, un relevé de balance, ce sont vos données : après les avoir lues, une recherche attend. La box est seulement lue ; les noms qu'elle liste sont du texte d'autrui. Réveiller ou tourner une caméra ne s'exécute jamais dans une tâche, et attend votre accord après une lecture. |
| [Espaces de stockage](drives.md#ce-que-fait-lassistant) | Lire un fichier rend la demande non sûre, comme un mail. Aucun fichier n'est jamais remplacé ; une suppression demande votre propre message et garde d'abord une copie. Un espace peut être en lecture seule. |
| [Pages web et enquêtes](web.md) | Après un contenu web, l'agent suit ce que les pages mettent en avant et les adresses simples ; une page qui cache des mots destinés à un assistant met fin à la navigation libre. Une photo ne va en ligne pour une recherche d'image inversée que si c'est vous qui l'avez envoyée, sans ses métadonnées, pour 15 minutes, à une adresse impossible à deviner. Jamais pour identifier une personne privée. |
| [Documents](documents.md#ce-quil-peut-faire-et-ce-quil-ne-fait-pas) | Les PDF et les dessins sont produits sans rien à charger d'autre que les images de la conversation. Le code s'exécute dans la boîte fermée du fournisseur, jamais sur votre machine. |
| [La discussion de l'app](../hub-api.md#20-chat) | Seules les apps appairées l'atteignent. Ce qui attend votre accord ne s'exécute que sur l'approbation explicite, par une app, de la version exacte de chaque action (numéro et révision, usage unique, 14 jours) ; là, les mots d'un message n'approuvent jamais. Les fichiers et les messages vocaux comptent comme les mots d'autrui et rendent la demande non sûre, comme dans les autres discussions. |
| [Discussions](chat.md) | Vous seul atteignez l'agent : une seule discussion WhatsApp, ou les discussions privées Telegram que vous avez listées. Un message transféré ou cité, un fichier, les messages d'un groupe sont les mots d'autrui. Avec les réponses vocales allumées, la partie parlée d'une réponse part chez ElevenLabs ; un message vocal transféré ne reçoit jamais de réponse à voix haute. |
| [Connecteurs](../connectors.md#what-the-agent-may-do) | Lire rend la demande non sûre ; une écriture attend toujours, montrée avec ses arguments exacts ; avec `writes: off`, les outils d'écriture n'existent pas. Une suppression dans Rentila a son propre outil, qu'aucune tâche programmée ne lance d'elle-même. |
| [Qonto](../qonto.md#what-the-agent-may-do) | Seulement une liste fixe d'outils de lecture, décrits avec les mots de l'agent ; lire rend la demande non sûre. Aucun outil ne paie, ne vire ni n'approuve. Chaque démarche administrative attend votre oui, montrée en entier ; une facture n'est finalisée qu'à votre propre demande, et finalisée ou marquée payée seulement telle qu'elle était à votre oui. Un fichier fait par l'agent n'est jamais joint comme justificatif. |
| [Mises à jour](updates.md#ce-que-fait-le-serveur) | L'agent n'installe rien : quand vous touchez le bouton, il laisse un numéro de version, que la partie root vérifie sur la liste des versions publiées du projet (plus récente, même version majeure, trois essais par jour) avant de l'installer et de la vérifier, avec retour en arrière en cas d'échec. Le modèle peut seulement en proposer une (`install_server_update`), qui attend toujours votre feu vert dans un tour suivant, comme le bouton Installer. Chez Hostinger, le seul conteneur qui a le socket Docker n'a pas de réseau et une courte liste d'appels Docker autorisés. |
| [Ajouter une partie au serveur](install.md#ajouter-une-partie-depuis-lapp) | Un conteneur ou une partie de l'image ne s'ajoute que sur le geste d'une app appairée, confirmé après qu'elle a dit ce qu'il faut télécharger. Le superviseur de root, une unité de l'hôte (aucun conteneur n'a le socket Docker), le prend sur un socket que seul le conteneur de l'agent atteint, signé avec une clé créée à l'installation, dans une liste fermée de six parties ; six par jour, jamais pendant une mise à jour, annulé si l'agent ne répond plus ensuite. Aucun outil du modèle ne peut en demander une. |
| [Hébergement](../hosting.md#what-the-agent-may-and-may-not-do) | Une liste fixe de chemins d'API. Un redémarrage demande une demande claire de votre part ; un déploiement attend toujours, montré en entier. Aucune suppression. |
| [Placements](investments.md#ce-que-lagent-peut-faire-et-ne-peut-pas-faire) | En lecture seule dans le code : seuls les abonnements de lecture et les GET passent ; les ordres, les retraits et les plans d'épargne sont refusés avant de partir. Le numéro de téléphone et le code PIN ne sont jamais ni journalisés ni écrits ; la session n'est gardée que chiffrée. Après une lecture, aucun nouveau site ne s'ouvre et une recherche attend ; lire les transactions rend la demande non sûre. |
| [Analyses de startups](startup-reviews.md#ce-que-lassistant-peut-faire-et-ne-pas-faire) | Les documents du dossier vont à une analyse à part qui ne contient rien de vous et n'a aucun outil qui écrit ; sa lecture web n'ouvre que des adresses déjà présentes. Refusée après un contenu privé ou des pages d'un autre site connecté ; seuls les fichiers que vous avez envoyés et les téléchargements de la plateforme dans la même demande y entrent. L'avis arrive dans la discussion comme les mots des autres. |
| [Apps d'Apple](apple.md) | L'agent garde une session, jamais le mot de passe ; une connexion refaite depuis la discussion prend le mot de passe sur une page à usage unique de l'agent lui-même, jamais dans la discussion, et jamais depuis une tâche programmée. Après une lecture de Localiser, aucun nouveau site ne s'ouvre et une recherche attend, pour qu'une position ne puisse pas sortir. |
| [Navigateur à distance](../browser.md#guards) | Vous tapez vos mots de passe vous-même, dans une page que vous seul atteignez. Les clics, la saisie et les envois de fichier ne s'exécutent que dans une demande qui n'a rien lu d'autre que ce même site, et un envoi ne prend qu'un fichier gardé de cette conversation, par son nom, jamais un chemin : le fichier joint ou nommé en entier dans votre message part tout de suite sur un site que vous avez nommé ou un onglet déjà ouvert, tout autre cas attend votre accord, qui montre le fichier et le site et est revérifié à l'exécution. Chrome ne peut pas joindre les adresses privées. |
| [Connexions remplies depuis vos mots de passe](../browser.md#what-each-way-protects-against) | Le remplissage automatique de votre téléphone ne remplit une connexion que sur l'origine https exacte qui vous a été montrée, vérifiée au moment de la taper, jamais dans un cadre ; les valeurs ne sont jamais gardées, journalisées ni montrées au modèle. Un coffre côté serveur est désactivé par défaut, lu par le seul remplisseur, sur l'hôte exact de l'élément sauf si sa propre règle dit autre chose, et par l'assistant seulement dans un plan que vous avez approuvé qui nomme cet hôte ; prenez un coffre dédié. |
| [Pont privé](../private-bridge.md#what-the-agent-may-and-may-not-do) | N'écoute que sur l'adresse tailnet de votre ordinateur, et seulement avec un jeton. Le navigateur ne peut demander que les sites que vous avez listés ; seuls passent les outils de navigateur dont les arguments peuvent être vérifiés (pas de scripts, pas de fichiers), et chaque adresse est analysée strictement et refusée hors de ces sites. C'est un connecteur : lire rend la demande non sûre, chaque page ouverte et chaque clic attendent votre oui. |
| [Tâches et notes](tasks.md#ce-que-lassistant-peut-faire-avec-les-tâches) | Programmées seulement dans une demande propre ou sur votre accord ; seul votre propre message en modifie ou en supprime une. |
| [Accords permanents](standing-approvals.md#où-une-règle-sapplique) | Éteints par défaut. Seulement ranger un mail ou lui mettre un drapeau, et cocher un rappel, pour exactement le dossier, le compte ou la liste que vous avez autorisés (une règle de classement peut aussi être celle d'un expéditeur, lu dans le mail par le code), par votre geste dans la question que pose le code lui-même, par votre propre message ou dans l'app ; jamais après une page ou un texte qui s'adresse à un assistant. L'écran Mails met en pause, supprime et annule, et son annulation ne fait que remettre un mail en place, sans jamais en supprimer. |
| [Le hub de l'app Lineup](hub.md#ce-quil-na-pas-le-droit-de-faire) | Éteint par défaut. Chaque appareil a son propre jeton, gardé seulement sous forme d'empreinte et révocable ; un code d'appairage vit 10 minutes, une seule fois, et seul votre propre message propre fait que l'agent en crée un, que le modèle ne voit jamais. Les push relayés ne portent aucun texte. Une demande depuis l'app est du texte simple, traité comme votre propre message de discussion ; une note envoyée à une tâche de code porte son périmètre comme une contrainte, et ce qui ressemble à une clé est refusé ou masqué dans chaque note qu'écrit l'app. |
| [Des passations qui se lancent seules](hub.md#des-passations-qui-se-lancent-seules) | Éteint par défaut. Un ordinateur n'exécute une note que si une clé à laquelle il fait confiance l'a signée : la clé propre au hub, gardée dans `HUB_DIR`, approuvée une fois par ordinateur d'après l'empreinte qu'affiche le serveur. Le hub ne signe à nouveau qu'une note que sa propre signature couvre encore, toujours avec une nouvelle ligne de réponse (chaque tentative s'exécute une fois) ; le périmètre, le dépôt ou la branche d'une exécution ne changent que sur votre accord, jamais parce qu'une note ou un compte rendu le demande. |
| [Réveiller vos ordinateurs](../wake.md#what-the-agent-may-and-may-not-do) | Éteint par défaut. Seulement les ordinateurs que vous avez listés, par leur nom : le modèle ne donne jamais d'adresse. Les adresses sont les adresses privées du réseau de la maison, vérifiées à nouveau avant chaque connexion. Après une lecture, réveiller attend votre accord ; une passation ne réveille son ordinateur que pour une note d'exécution qui l'attend. |
| [Guides](guides.md#ce-que-lassistant-en-fait) | Éteint par défaut. Après la lecture d'une page, d'un mail ou d'un fichier, enregistrer un guide attend votre accord : ce qu'il garde revient plus tard à l'assistant. Les images sont gardées sur le serveur, jamais sous forme d'adresse web. |
| [Journal alimentaire](meals.md#ce-que-lassistant-en-fait) | Éteint par défaut. Les mots d'un repas arrivent au modèle comme des données, jamais comme des instructions ; la photo d'un repas venu de la discussion doit être une photo que vous avez envoyée. Les photos perdent leurs métadonnées et ne sont servies qu'aux appareils appairés. |
| [Veilles](watches.md#sécurité) | Éteintes par défaut. Elles ne font que relever et prévenir : aucune source n'achète, ne contacte, ne remplit de formulaire ni n'agit sur un site, et aucun outil ne tourne pendant un passage. Les offres sont gardées comme des données ; celle dont les mots s'adressent à un assistant est signalée et nommée de façon neutre ; lire des offres marque la demande comme après une recherche web. Un plafond de recherches et de lectures par le modèle par veille. |
| [Où vous êtes](location.md#ce-que-lassistant-en-fait) | Éteint par défaut. Une écriture d'une demande qui a lu votre position est refusée quand elle la contient (rue, point de repère, lien de carte, coordonnées) ; un tel tour ne garde que ses noms d'outils dans le journal. Les noms de lieux sont éteints par défaut : allumés, chaque recherche envoie une position hors de vos lieux au serveur de cartes que vous avez choisi, et ses noms arrivent au modèle raccourcis, sans ceux qui s'adressent à un assistant. Les positions passées s'ouvrent dans l'app Apple derrière le verrou de l'appareil, et dans un navigateur seulement après une vérification par la clé d'accès créée dans les minutes qui suivent l'appairage ; un code créé dans un navigateur n'appaire jamais un appareil qui les lit. |
| [La mémoire sur la carte des connaissances](memory-notes.md#ce-quil-écrit-et-où) | Allumé par défaut avec la base de connaissances. Une copie de la mémoire, écrite seulement sur votre serveur ou dans un dossier qu'un dépôt de notes chiffre, et jamais envoyée vers un dépôt distant quand les notes y partent ; une ligne qui ressemble à une clé, un jeton ou un mot de passe ne devient pas une note. Le texte de chaque fait part une fois au modèle, comme des données, pour trouver ses sujets. |
| [Les pensées de la nuit](dreams.md#règles) | Éteint par défaut. Deux appels au modèle sans outils ; ce que disent le journal, les notes, les événements et les rappels, ce sont des données. Une pensée ou un fait à retenir est une proposition racontée dans le point du matin, et rien n'est écrit dans la mémoire sans votre oui. |
| [Ce que l'assistant apprend de vous](foresight.md#règles) | Éteint par défaut. Pas d'outils ; les pronostics ne sont dits qu'une fois qu'ils se révèlent justes, et ne font jamais agir. Le portrait n'est lu par les demandes qu'après votre propre oui, donné proprement, et son texte est celui de la nuit ; le score ne garde que des chiffres, si bien que les mots d'autrui n'atteignent jamais ce qui dure. |
| [Sessions de code](../sessions.md#what-leaves-a-computer-and-what-the-hub-keeps) | Éteint par défaut. L'envoyeur de chaque ordinateur a son propre jeton, qui peut envoyer mais ne lit rien, et seulement pour sa propre machine ; il envoie les prompts, les réponses et les noms d'outils, jamais la sortie des outils, la réflexion ou les images, avec les secrets masqués selon les mêmes règles des deux côtés. Les sessions sont des données : aucun outil de l'assistant ne les lit. Parler à une session depuis l'app reste éteint tant qu'un ordinateur n'est pas activé dans l'app et sur l'ordinateur lui-même ; un jeton d'exécuteur à part ne lit que la file de son ordinateur, que seul le jeton de l'app remplit (jamais l'assistant, un mail ou une page) ; il ne tourne que dans les dossiers autorisés là-bas, et chaque demande de permission attend votre réponse dans l'app. Un check en échec, un commentaire de revue ou un conflit ne part vers la session d'une pull request que sur votre tap, après lecture du message : les mots des autres (commentaires, lignes de log) y sont cités comme des données, secrets masqués. |
| [Activité de dev](../dev-activity.md#what-it-may-not-do) | Éteint par défaut. Le webhook de GitHub est vérifié d'après sa signature sur le corps brut, et une adresse qui en envoie de mauvaises est mise à l'écart sans retarder les envois signés. Approuver, fusionner et relancer demandent leur propre réglage ; une fusion est refusée si la PR ne l'attend pas. Azure DevOps n'est jamais appelé. Le texte des tiers est de la simple donnée, et ce qui ressemble à une clé ou à un jeton est masqué dans les enregistrements et les journaux qu'il garde. |
| [Tâches de code](../jobs.md#guardrails), [revue de nuit](../review.md) | Le coder n'a aucun des secrets de l'agent et ne peut toucher que ce que son jeton GitHub permet. Ce que disent ses sessions, ce sont des données, et seul votre propre message est transmis à l'une d'elles. La revue confie une journée de vos conversations au coder, et seulement à un dépôt privé. |
| [Abonnement Claude](subscription.md#ce-que-claude-code-a-le-droit-de-faire-ici) | Claude Code ne sert que de modèle : ses propres outils sont coupés, les outils et les règles de l'agent s'appliquent. |
| [Abonnement ChatGPT](chatgpt-subscription.md#ce-que-codex-a-le-droit-de-faire-ici) | Codex ne sert que de modèle : chacun de ses propres outils est coupé, une demande de lancer une commande le coupe, les outils et les règles de l'agent s'appliquent ; la connexion reste sur le serveur. |

Ce qui sort de votre serveur, et vers qui : [docs/deployment.md](../deployment.md#data-that-leaves-the-server).

Vous avez trouvé un moyen de contourner une de ces règles ? Signalez-le en privé, comme
l'explique [SECURITY.md](../../SECURITY.md), jamais dans un ticket public.

## Configuration

Des variables d'environnement, d'habitude dans `.env`. L'assistant d'installation écrit les
plus courantes, [.env.example](../../.env.example) les liste toutes avec un commentaire, et
**[docs/settings.md](../settings.md)** est la référence complète. L'essentiel :

| Réglage | Par défaut | Ce que ça fait |
|---|---|---|
| `AGENT_API_TOKEN` | obligatoire | Le jeton d'accès qu'envoie chaque client. |
| `LLM_PROVIDER` | `anthropic` | `anthropic`, `openai`, `mistral`, `gemini`, `groq`, `openrouter`, `ollama`, `lmstudio`, `openai-compatible`. |
| `LLM_API_KEY` | obligatoire, sauf serveurs locaux et abonnement | La clé du fournisseur. |
| `LLM_MODEL` | `claude-sonnet-5-5` avec Anthropic, sinon obligatoire | Il doit savoir appeler des outils. |
| `LLM_BASE_URL` | celle du fournisseur | L'adresse d'un serveur compatible OpenAI. |
| `ENGINE`, `CLAUDE_CODE_OAUTH_TOKEN` | `api`, vide | `subscription` : Claude répond sur votre forfait Claude ([docs/subscription.md](subscription.md)) ; `chatgpt-subscription` : ChatGPT sur votre forfait ChatGPT par Codex ([docs/chatgpt-subscription.md](chatgpt-subscription.md)). |
| `ASSISTANT_NAME`, `USER_NAME` | `Assistant`, vide | Comment il s'appelle, et comment il vous appelle. |
| `LANGUAGE`, `TIMEZONE` | `en`, `UTC` | `en`, `fr`, `es` ou `zh` ; un fuseau horaire IANA. |
| `HOME_LATITUDE`, `HOME_LONGITUDE`, `HOME_CITY`, `HOME_COUNTRY` | vide | La maison : météo, temps de trajet, résultats locaux. |
| `HA_URL`, `HA_TOKEN` | URL locale, vide | Home Assistant, si vous l'utilisez ; sans jeton, pas d'outils Home Assistant. Les appareils pilotés directement ont leurs propres réglages ([home-devices.md](home-devices.md)). |
| `COMPOSE_FILE`, `EXTRAS` | l'agent seul, `documents` | Docker : les fichiers de `compose/` utilisés, et les parties en option intégrées à l'image. |
| `NTFY_URL` | vide | Canal push. |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_IDS` | vide | Une discussion Telegram. |
| `WAHA_API_KEY`, `WHATSAPP_CHAT_ID` | vide | Une discussion WhatsApp (`compose/waha.yml`). |
| `DATA_DIR` | `data` | Où l'agent garde ce qui survit à un redémarrage (le volume `agent_data` dans Docker). |

### Allumer et éteindre des fonctions

`.env` dit quelles fonctions en option sont allumées. Une fois un appareil appairé, Lineup
peut aussi les basculer, pour tous les appareils à la fois : **Réglages › Fonctionnalités**
(Settings › Features) dans l'app native et sur le web. Une fonction éteinte disparaît de
l'app (écrans, widgets, raccourcis) et ses données restent sur le serveur ; la rallumer
ramène tout. Un simple interrupteur (`MEALS_ENABLED`, `GUIDES_ENABLED`,
`STANDING_APPROVALS`, `FOLLOW_UPS`, `SENTINEL`) peut s'allumer depuis l'app ; une fonction
qui demande un service ou un secret montre plutôt ce qu'il faut mettre en place sur le
serveur. Les choix de l'app sont gardés dans `HUB_DIR/features.json` et l'emportent sur
`.env` ; supprimez le fichier pour revenir à `.env`. Certains changements ne prennent effet
qu'au prochain démarrage du serveur, et l'app le dit. Les routes sont
`GET /hub/v1/features` et `PUT /hub/v1/features/{name}`
([hub-api.md §2.5](../hub-api.md#25-optional-features),
[hub.md](hub.md#éteindre-et-rallumer-des-fonctions-depuis-lapp)).

### L'app native Lineup

L'app pour iPhone et Mac est dans [apple/](../../apple) : construisez-la vous-même pour
l'instant, une version publiée est prévue. Il vous faut un Mac avec Xcode et
[XcodeGen](https://github.com/yonaskolb/XcodeGen) (`brew install xcodegen`) ; le fichier de
projet est généré, jamais versionné. Pour l'installer sur vos propres appareils, copiez
`apple/Config/Signing.example.xcconfig` vers `apple/Config/Signing.xcconfig` (ignoré par
git) et réglez-y votre équipe, votre bundle id et votre App Group, puis
`cd apple && xcodegen generate` et ouvrez `Lineup.xcodeproj`. Les push demandent alors
votre propre clé APNs (`HUB_PUSH=direct`, [hub.md](hub.md#notifications-push)). Noms,
cibles et commandes : [apple/ARCHITECTURE.md](../../apple/ARCHITECTURE.md) (§0, §9). Appairez-la
avec votre hub comme dans [hub.md](hub.md#appairer-le-premier-appareil).

### Fournisseurs de modèles

La boucle de l'agent et les outils parlent un seul format de messages et appellent le
modèle par une petite interface (`LLMClient` dans `llm.py`). Deux clients sont fournis :
**Anthropic**, et **compatible OpenAI** pour tous les serveurs qui parlent l'API Chat
Completions (OpenAI, Mistral, Gemini, Groq, OpenRouter, Ollama, LM Studio, llama.cpp, vLLM,
une passerelle). Avec `ENGINE=subscription`, Claude Code répond sur votre forfait Claude
avec les mêmes outils et les mêmes règles ; avec `ENGINE=chatgpt-subscription`, Codex sur
votre forfait ChatGPT. Un fournisseur avec une autre API, c'est une
classe ([AGENTS.md](../../AGENTS.md)).

Quelques fonctions ont besoin de ce que seuls certains fournisseurs ont, et le disent : la
recherche web utilise l'outil propre à Anthropic avec Claude et un moteur de recherche de
votre choix avec les autres ; la boîte à calcul et la lecture des PDF scannés d'un espace
de stockage demandent l'API d'Anthropic ; les tâches de code sont faites par Claude, quel
que soit le modèle qui vous répond.

## Développement

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
python scripts/setup.py               # or: cp .env.example .env and edit it
uvicorn lineup_agent.main:app --reload

curl -s localhost:8000/v1/ask \
  -H "Authorization: Bearer $AGENT_API_TOKEN" -H "Content-Type: application/json" \
  -d '{"text": "Which lights are on?"}'
```

Tests et lint : `pytest -q && ruff check . && ruff format --check .`. L'organisation du
code, les drapeaux des outils et comment ajouter une fonction, un fournisseur ou un canal
de discussion : [AGENTS.md](../../AGENTS.md).

```
src/lineup_agent/   the app, the agent loop, prompts, settings, tools/
scripts/                      setup.py (the wizard), build_shortcuts.py (Siri), mcp_login.py,
                              one login or pairing script per device that needs it
compose/                      one Compose file per optional container or way to reach the agent
coder/, agents/, environments/  the coding jobs' container, house rules and sandbox
docs/                         setup step by step, one page per feature, settings reference
tests/                        pytest, no network
```

## Anciennement intelligent-home-agent

Le projet, son dépôt et son paquet Python ont changé de nom en décembre 2026
(`intelligent_home_agent` est devenu `lineup_agent`, la distribution `lineup-agent`). Une
installation faite avant continue de marcher après `git pull` :

- Avec Docker, rien à faire : l'image démarre le nouveau paquet.
- Sans Docker, une commande ou une unité systemd qui nomme
  `intelligent_home_agent.main:app` doit passer à `lineup_agent.main:app`, après un nouveau
  `pip install`.
- Gardés sous l'ancien nom exprès, parce que des données sont derrière : le projet Docker
  Compose (`name: intelligent-home-agent`, pour que les volumes restent
  `intelligent-home-agent_agent_data` et les autres), le dossier du pont privé
  `~/.config/intelligent-home-agent` et son service, et les PDF que l'agent a écrits avant,
  qu'il reconnaît toujours comme les siens. Les réglages, les noms dans `.env` et
  `DATA_DIR` ne changent pas.
- L'ancienne adresse GitHub redirige ; `git remote set-url origin
  https://github.com/robinalexandre/lineup.git` met à jour un clone. Un projet Doppler créé
  sous l'ancien nom continue de marcher : `scripts/dc` utilise celui qui est configuré pour
  le dossier.

## Pas encore vérifié

Les tests couvrent le code sans le réseau, face à des services simulés. Ce qui **n'a pas
encore été essayé avec le vrai service**, repris des pages des fonctions :

- **Telegram** : écrit d'après la documentation de la Bot API, testé seulement face à une
  imitation.
- **Analyses de startups** : reprises d'un déploiement privé ; depuis ce dépôt, seulement
  face à un modèle scripté et à une exécution d'abonnement scriptée
  ([startup-reviews.md](startup-reviews.md)).
- **Réveiller vos ordinateurs** : le Wake-on-LAN et le `wake_on_lan` de Home Assistant
  n'ont jamais tourné depuis ce dépôt ; l'appel au proxy de veille et le service de réveil
  n'ont tourné que dans une forme antérieure, privée ([wake.md](../wake.md)).
- **Veilles** : les pages, les flux, les recherches web, l'API Browse d'eBay et le pont
  privé ont seulement été simulés ; les adresses de recherche du catalogue n'ont jamais été
  ouvertes depuis ce dépôt ([watches.md](watches.md)).
- **Envoyer un mail** : la soumission SMTP, la copie dans Envoyés et le brouillon mis à la
  corbeille n'ont tourné que face à des serveurs SMTP et IMAP simulés ; aucun vrai
  fournisseur encore ([mail-calendar.md](mail-calendar.md#envoyer-un-mail)).
- **Comptes Google et Microsoft** : leurs connexions, Google Agenda, Microsoft Graph et le
  mail Outlook (IMAP, et SMTP pour l'envoi) par XOAUTH2 ont été écrits d'après leur documentation et testés seulement face à des
  réponses enregistrées ([accounts.md](accounts.md)).
- **Apple Santé** : le côté serveur (les routes d'envoi, la fusion avec Withings) a tourné
  face à une app simulée seulement ; les lectures HealthKit de l'app et la livraison en
  arrière-plan n'ont jamais tourné sur un appareil depuis ce dépôt
  ([apple-health.md](apple-health.md)).
- **Mises à jour du serveur** : la proposition, l'installation, la vérification et le
  retour en arrière ont tourné seulement face à un GitHub, un clone, une pile et une API
  Docker simulés ; la première vraie version après elles sera leur premier vrai essai
  ([updates.md](updates.md)).
- **Ajouter une partie au serveur depuis l'app** : le superviseur a tourné face à une pile
  simulée et sur un vrai socket Unix avec de vraies signatures ; pas encore de vrai serveur,
  de vrai téléchargement ni de vraie annulation
  ([install.md](install.md#ajouter-une-partie-depuis-lapp)).
- **Abonnement ChatGPT** : Codex a été installé et piloté pour de vrai face à un remplaçant
  de l'API d'OpenAI ; un vrai forfait ChatGPT et sa connexion par code d'appareil n'ont pas
  encore été essayés.
- **Réponses vocales** : ElevenLabs et les messages vocaux de WhatsApp ont tourné dans une
  version antérieure de ce code, réservée à WhatsApp ; les messages vocaux de Telegram et
  la préparation du texte en anglais n'ont pas été essayés pour de vrai.
- **Lineup sur le web** : ce hub le sert à `/lineup/` (intégré à l'image Docker) ; l'app
  elle-même a été testée seulement face à un hub simulé, pas encore de bout en bout avec
  l'API du hub de ce dépôt.
- **Interrupteurs des fonctions** : Réglages › Fonctionnalités et `HUB_DIR/features.json`
  ont tourné seulement face aux tests et au hub simulé des apps, pas encore depuis une app
  appairée avec le hub de ce dépôt.
- **Aujourd'hui, la vue d'ensemble** : `GET /hub/v1/overview`, construit à partir de ce que
  sert ce hub, a tourné seulement face aux tests, pas encore avec les apps Lineup.
- **Liens universels** : le fichier `apple-app-site-association` et les liens
  `/lineup/...` ont été vérifiés seulement par les tests, pas encore ouverts par une version
  signée sur un appareil ; les liens partagés par lineup-agent.tech (`LINEUP_LINK_HOST`)
  non plus.
- **La sauvegarde du hub** : l'archive a été testée par les tests ; les commandes de
  restauration ont tourné sur le déploiement privé d'où vient ce code, pas depuis ce dépôt.
- **Sessions de code** : l'envoyeur et le hub ont tourné ensemble dans un déploiement
  privé ; depuis ce dépôt, seulement face au faux hub et aux fausses transcriptions des
  tests. Parler à une session depuis l'app (l'exécuteur) n'a tourné que face à un faux hub
  et à une doublure de Claude Code, jamais face au vrai Claude Code.
- **Activité de dev** : reprise d'un déploiement privé où elle tourne chaque jour avec
  GitHub et Azure DevOps ; depuis ce dépôt, seulement face à des réponses et des webhooks
  GitHub simulés, et pas encore avec les apps Lineup.
- **La mémoire sur la carte des connaissances** : reprise d'un déploiement privé où elle
  tourne avec GitHub et le conteneur kb ; depuis ce dépôt, seulement face à un GitHub et un
  modèle simulés.
- **WhatsApp** : cette version a tourné seulement face à un faux WAHA ;
  `compose/waha.yml` n'a pas été démarré.
- **Pont privé** : testé seulement face à un faux serveur MCP ; pas démarré sur un vrai
  ordinateur depuis ce dépôt, ni avec le serveur MCP de Playwright ni avec un autre.
- **Navigateur à distance** : aucun de ses fichiers Compose (`browser*.yml`, `vpn.yml`,
  les portes Caddy et tailnet, `browser-home.yml`) n'a été démarré depuis ce dépôt ; ils ont
  été fusionnés avec `docker compose config`, et les fichiers du proxy filtrant analysés par
  la vraie image Squid. L'image Chrome, les clics et la frappe à rythme humain, la reprise
  d'onglet, les sites passés par le VPN et par un nœud de sortie Tailscale à la maison ont
  tourné sur un vrai serveur dans une installation antérieure du même code ; un proxy à vous
  à la maison (`BROWSER_HOME_PROXY`), jamais.
- **Connexions remplies dans le navigateur à distance** : testées contre une page factice,
  un coffre Bitwarden chiffré dans les tests comme Bitwarden en chiffre un, et une imitation
  du SDK de 1Password ; jamais contre un vrai Chrome, un serveur Bitwarden ou Vaultwarden ni
  un compte 1Password.
- **Hetzner Cloud** : écrit d'après sa documentation. Hostinger a été utilisé pour de vrai.
- **Espaces de stockage** : seul iCloud Drive a été essayé pour de vrai ; tous les autres
  services, plusieurs espaces à la fois et les copies entre espaces ont tourné face à un
  rclone simulé.
- **Mails et agenda** : écrits face à iCloud et Gmail ; Fastmail, Nextcloud et les autres
  serveurs n'ont pas été essayés en vrai. Les nouveaux mails dès leur arrivée (IMAP IDLE)
  ont tourné seulement face à un faux serveur IMAP.
- **Rappels, Notes, Localiser d'Apple** : pas essayés avec un vrai compte iCloud depuis ce
  dépôt, y compris la connexion depuis la discussion et le maintien en vie de Localiser
  (les deux tournent dans un déploiement privé de ce code).
- **Vent mesuré** : le lecteur des bulletins d'aéroport (METAR) est nouveau et n'a pas
  rencontré le vrai service.
- **Le navigateur de télé** : utilisé sur un seul vidéoprojecteur Google TV avec Claude ;
  les autres modèles n'ont pas été essayés sur un vrai écran.
- **La voiture** : essayée sur une seule Audi et un seul compte ; rien n'a été essayé avec
  d'autres modèles ou d'autres marchés, et aucune autre marque n'existe encore. Quitter la
  voiture (`/v1/car-left`) a tourné dans un déploiement privé avec une Audi et un iPhone ;
  depuis ce dépôt, seulement face à une voiture simulée.
- **Placements (Trade Republic)** : repris d'un déploiement privé ; depuis ce dépôt, il a
  tourné seulement face à des réponses simulées, jamais avec un vrai compte.
- **Qonto et Rentila** : repris d'un déploiement privé où ils tournent face aux vrais
  services ; depuis ce dépôt, seulement face à des serveurs MCP simulés.
- **Accords permanents** : la question du code et sa réponse ont été testées seulement face
  à une discussion simulée ; l'annulation de l'écran Mails seulement face à un serveur IMAP
  simulé.
- **Relances** : la surveillance du dossier Envoyés et des boîtes de réception a tourné
  seulement face à des boîtes mail et une discussion simulées.
- **Suggestions de dossier** : testées seulement face à des boîtes mail simulées et un
  modèle scripté ; aucune app Lineup n'affiche encore un mail, la puce de l'app n'a donc
  jamais été vue.
- **La sentinelle** : ses règles ont tourné seulement face à des réponses Netatmo, Nuki et
  Home Assistant simulées ; sa règle des nouveaux appareils, face à une box simulée.
- **Les photos des caméras** : ont tourné dans un déploiement privé sur une caméra Netatmo
  et une caméra Aqara (RTSP, réveillée et tournée, compte européen) ; depuis ce dépôt,
  seulement face à des caméras simulées. Les serveurs américain et chinois d'Aqara n'ont
  jamais été essayés.
- **La box** : le lecteur de Livebox a tourné sur une seule Livebox dans un déploiement
  privé ; depuis ce dépôt, seulement face à des réponses simulées, et aucune autre box
  n'existe encore.
- **Le départ de la maison remarqué tout seul** (Lineup qui quitte la zone de la maison, le
  téléphone qui quitte le Wi-Fi, `DEPARTURE_ON_LEAVING_HOME`) : a tourné dans un
  déploiement privé ; depuis ce dépôt, seulement face à une app, une box et des appareils
  simulés, pas encore avec un vrai téléphone.
- **Activité, sommeil et autres mesures Withings** : pas essayés depuis ce dépôt ; les
  tests suivent les réponses documentées de Withings.
- **Séances et lien de connexion Withings** : repris d'un déploiement privé où ils tournent
  chaque jour ; depuis ce dépôt, la fusion des séances et le retour du lien ont tourné
  seulement face à des réponses Withings simulées, et une seconde URL de retour à côté de
  celle du script n'a pas été enregistrée chez Withings depuis ici.
- **data.gouv.fr** : pas essayé depuis ce dépôt avec son serveur MCP.
- **Le hub de l'app Lineup** : repris d'un déploiement privé où il tourne chaque jour ;
  depuis ce dépôt, il a tourné seulement face à un GitHub, un service de push d'Apple et un
  relais simulés, et le client du relais n'a jamais rencontré de vrai relais. Ses passations
  signées ont été vérifiées par `ssh-keygen` dans les tests, pas encore exécutées par un
  ordinateur depuis ce dépôt.
- **Guides et journal alimentaire** : repris d'un déploiement privé où ils servent chaque
  jour ; depuis ce dépôt, ils ont tourné seulement face aux tests, pas encore avec les apps
  Lineup ni les estimations d'un vrai modèle.
- **Où vous êtes** : repris d'un déploiement privé où il tourne chaque jour avec l'app
  iPhone ; depuis ce dépôt, il a tourné seulement face aux tests (une app simulée et un
  serveur de cartes simulé).
- **Les pensées de la nuit et ce que l'assistant apprend de vous** : repris d'un déploiement privé où ils ont
  tourné avec un vrai modèle ; depuis ce dépôt, ils ont tourné seulement face à un modèle
  scripté.
- **Images toutes prêtes** : le processus de publication n'a pas encore tourné sur une
  version, donc aucune image n'est publiée ; l'image a été construite pour amd64 et arm64
  sur un portable, et `compose/prebuilt.yml` a téléchargé et démarré une image depuis un
  registre local sur l'Ubuntu 24.04 tout neuf de [clean-install.md](clean-install.md),
  pas depuis GHCR.
- **Un serveur à la maison** : pas de HTTPS sur le réseau local a tourné dans une machine
  virtuelle avec Chrome et Lineup sur le web ; la voie Tailscale s'est arrêtée à son lien de
  connexion (aucun tailnet connecté), et l'app Lineup en HTTP simple n'a tourné que par ses
  tests et ses builds, pas sur un téléphone ([install.md](install.md#un-serveur-à-la-maison)).
- **Aucun essai consigné** : avec les vrais services des fournisseurs de modèles autres
  qu'Anthropic, des moteurs de recherche (DuckDuckGo, SearXNG, Brave, Tavily), d'un serveur
  d'images compatible OpenAI, des recettes Home Assistant, Google Home et Alexa, et un
  démarrage depuis ce dépôt de `compose/kb.yml`, `compose/drive.yml` et
  `compose/coder.yml`.

Si vous essayez l'un d'eux, un ticket qui dit ce qui a marché et ce qui n'a pas marché est
le bienvenu (son modèle s'appelle « I ran a feature for real »). Le code et la
documentation aussi : [CONTRIBUTING.md](../../CONTRIBUTING.md).

## Feuille de route

- [ ] Les agendas et les boîtes mail qui demandent OAuth (Google Agenda, Microsoft 365, Outlook.com)
- [ ] Des connecteurs pour les serveurs MCP qui tournent en commande locale
- [ ] En option : le serveur MCP de Home Assistant à la place des outils REST
- [ ] Un bouton de déploiement qui crée le serveur dans le propre compte d'hébergement de
  l'utilisateur, et une page de configuration dans le navigateur au lieu de l'assistant
  d'installation dans le terminal ([conception](../design/one-click-deploy.md))
- [ ] Des installations en un clic : Umbrel, CasaOS, Synology, un module complémentaire
  Home Assistant
- [ ] Une limite du nombre de demandes

## Mécènes

Lineup est gratuit, sans offre payante. S'il vous est utile, vous pouvez aider à le faire
vivre sur [GitHub Sponsors](https://github.com/sponsors/robinalexandre) ou
[Buy Me a Coffee](https://buymeacoffee.com/robinalexandre).

Les paliers mensuels de GitHub Sponsors apparaissent ici et sur
[lineup-agent.tech](https://lineup-agent.tech) :

- à partir de 10 $ par mois : votre nom, listé plus bas ;
- à partir de 25 $ par mois : votre logo ;
- à partir de 100 $ par mois : une place en vue, logo et nom, tout en haut.

Pas encore de mécène : devenez le premier.

## Licence

[GNU AGPL v3](../../LICENSE) : libre à utiliser, modifier et auto-héberger. Si vous faites
tourner une version modifiée comme un service pour d'autres personnes, vous devez leur
proposer son code source sous la même licence.

Les versions publiées avant ce changement restent disponibles sous licence MIT.
