---
source: docs/chat.md
source-sha256: 20e45dee11814912be588d6d6aa4b86583c8df83aa463d39d41ac118d92d144b
---

# Les messageries

| | |
|---|---|
| **Ce que ça fait** | Une conversation écrite avec l'assistant dans WhatsApp ou Telegram : des questions, des fichiers, des messages vocaux, des validations d'un geste ; ses points du matin, ses tâches et ses alertes y arrivent. |
| **Ce qu'il vous faut** | Telegram : un bot que vous créez avec @BotFather, rien d'autre. WhatsApp : une passerelle WAHA que vous faites tourner (`compose/waha.yml`), un client non officiel que les conditions de WhatsApp n'autorisent pas. |
| **Réglages** | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_IDS` ; `WAHA_API_KEY`, `WHATSAPP_CHAT_ID` ; `WHISPER_MODEL` pour les messages vocaux, `ELEVENLABS_API_KEY` pour y répondre à voix haute ; la question de l'assistant d'installation sur la façon de lui parler. Tous : [plus bas](#réglages). |
| **Vérifier que ça marche** | Écrivez « bonjour » dans la discussion ; l'agent répond en quelques secondes. Le journal de démarrage dit pourquoi une messagerie est éteinte. |
| **Vérifié** | Essayé avec le vrai service : WhatsApp, dans une version antérieure de ce code (WAHA, moteur `GOWS`). Pas essayé : cette version du code WhatsApp (un faux WAHA seulement), `compose/waha.yml`, et Telegram (réponses vocales comprises), écrit d'après la documentation de la Bot API ([plus bas](#pas-essayé-avec-telegram)). |

Parlez à l'assistant par écrit depuis une messagerie : posez-lui des questions,
envoyez-lui des fichiers et des messages vocaux, validez ce qu'il propose d'un geste, et
recevez-y ses points du matin et les tâches qu'il fait de lui-même. L'app Lineup a sa
propre discussion ([plus bas](#lapp-lineup)), qui n'a besoin d'aucune messagerie. Deux
messageries sont prises en charge, éteintes tant qu'elles ne sont pas configurées, et les
deux peuvent tourner en même temps :

| | WhatsApp | Telegram |
|---|---|---|
| Passe par | [WAHA](https://github.com/devlikeapro/waha), une passerelle que vous faites tourner, reliée à un numéro comme WhatsApp Web | un bot que vous créez avec @BotFather ; l'agent appelle la Bot API de Telegram |
| À faire tourner en plus de l'agent | le conteneur WAHA (`compose/waha.yml`) | rien |
| Officiel ? | non : un client non officiel, que les conditions de WhatsApp n'autorisent pas ; un compte peut être banni | oui, l'API documentée pour les bots |
| Qui joint l'agent | seulement la discussion qu'il surveille (la vôtre) | seulement les discussions privées listées dans `TELEGRAM_CHAT_IDS` |
| Ses messages sonnent | non dans votre propre discussion ; oui avec un numéro à lui | oui |
| Ce qui attend votre accord | un sondage : cochez, puis « Valider » | des boutons sous un message : cochez, puis « Valider » |
| Fichiers reçus et envoyés | oui, 10 Mo à l'arrivée | oui, 20 Mo à l'arrivée (la limite de la Bot API) |
| Messages vocaux | transcrits sur le serveur, si c'est configuré | pareil |
| Réponses vocales | un message vocal (`sendVoice` de WAHA), si c'est configuré | un message vocal (`sendVoice`), si c'est configuré |
| Lire vos autres discussions | les groupes que vous listez, à la demande | non |
| Essayé avec le vrai service | une version antérieure de ce code, oui ; cette version, pas encore (plus bas) | **non** (plus bas) |

`python3 scripts/setup.py` demande laquelle vous voulez (« comment allez-vous lui
parler ? ») et écrit les réglages.

## Ce qui marche pareil dans les deux

- Chaque message que vous écrivez est une demande ; l'agent répond dans la même
  discussion. Pendant qu'il travaille, la discussion montre qu'il écrit ; une longue
  demande reçoit une petite ligne de temps en temps, et une demande qui tourne encore après
  cinq minutes le dit.
- **Réponses et transferts.** Un message qui répond à un autre apporte celui-ci, cité
  comme une donnée. Répondre à une réponse de l'agent qui n'avait rien lu venant d'autres
  personnes, c'est votre propre demande, tout comme répondre à un texte que vous avez
  tapé vous-même dans cette discussion (WhatsApp le vérifie : le vôtre, non transféré,
  sans fichier). Une réponse à autre chose, ou un message
  transféré, peut contenir les mots de quelqu'un d'autre : ce qui écrirait ou agirait
  attend alors votre accord.
- **Ce qui attend votre accord** (un mail à ranger après l'avoir lu, un plan en plusieurs
  étapes) est listé par le code sous forme de choix, juste sous la réponse. Cochez ce que
  vous voulez, puis « ✅ Valider » : exactement ces actions-là s'exécutent, telles
  qu'affichées ; « ❌ Annuler » abandonne la liste. Cocher seul ne fait rien. Vous pouvez
  aussi répondre par écrit (« oui », « oui sauf 2 »). Une ligne trop longue pour une option
  est écrite en entier dans le message, et l'option y renvoie. Quand l'agent liste à
  nouveau ce qui attend, cocher dans le choix précédent compte toujours, et ce qui vous a
  été montré attend 14 jours, même une fois la conversation elle-même terminée.
- **Les questions à quelques réponses** arrivent aussi sous forme de choix
  (`ask_in_poll`) : un geste suffit pour répondre, avec `CHAT_VOTE_GRACE_SECONDS` (5 s)
  pour changer d'avis avant que l'agent agisse.
- **Une réaction** sur un message de l'agent y répond : 👍 est un oui à ce qu'il a demandé.
  Un merci ou une émotion (🙏, ❤️, 👏...) sur un message qui ne demandait rien ne reçoit
  pas de réponse.
- **Un lien d'appairage** (`hub://pair?...`) arrive dans un message à lui seul : un appui
  long le copie en entier pour l'app Lineup, car une messagerie ne l'ouvre pas.
- **Les fichiers** que vous envoyez (PDF, images, texte, Word, Excel, PowerPoint,
  OpenDocument) sont lus avec leur légende. Un fichier est un contenu écrit par d'autres,
  comme un mail : pas de commande de la maison ni de recherche sur le web dans cette
  réponse, et les écritures attendent votre accord. Les fichiers que l'agent fabrique (un
  PDF, un graphique) sont envoyés dans la discussion.
- **Les messages vocaux** sont transcrits sur votre machine par
  [faster-whisper](https://github.com/SYSTRAN/faster-whisper) quand `WHISPER_MODEL` est
  défini (`small` est un bon début ; le modèle, environ 500 Mo, est téléchargé une fois
  dans le dossier de données) et que l'extra `voice` est installé (`EXTRAS=documents,voice`
  dans `.env` avec Docker, puis reconstruire ; `pip install ".[voice]"` sans Docker).
  Seules les cinq premières minutes sont transcrites. Sans cela, un message vocal reçoit
  une ligne qui vous demande d'écrire plutôt. Un message vocal transféré, ce sont les mots
  de quelqu'un d'autre : une donnée, jamais une demande.
- **Les réponses vocales** (en option) : avec `ELEVENLABS_API_KEY` en plus, votre message
  vocal reçoit un message vocal en retour. [Plus bas](#réponses-vocales).
- **La conversation** est gardée `CHAT_CONVERSATION_TTL_SECONDS` (12 h), y compris après un
  redémarrage, avec ses fichiers et ce qui attend. Les mails et les pages lus pendant un
  échange ne sont pas gardés. Chaque messagerie a sa propre conversation (`chat-whatsapp`,
  `chat-telegram` ; `POST /v1/reset?conversation_id=chat-whatsapp` en oublie une).
- **Les messages écrits pendant que l'agent était arrêté** ne reçoivent pas de réponse
  ensuite ; celui auquel il répondait au moment de s'arrêter reçoit une ligne qui vous
  demande de le renvoyer.
- **Ce que l'agent dit de lui-même** va dans les discussions principales : les tâches qu'il
  fait ([tasks.md](tasks.md)), le point du matin et le bilan du soir à leurs heures, les
  alertes sur les fournitures des animaux et sur les activités, les comptes rendus des
  tâches de code. Vous pouvez y répondre à un compte rendu et approuver ce qu'une tâche
  propose. Avec plusieurs messageries et sans choix, WhatsApp passe en premier, puis
  Telegram, puis la discussion de l'app Lineup, puis ntfy si la discussion est injoignable.
  [Discussions principales](#discussions-principales) permet d'en choisir plusieurs.
- **D'ailleurs vers la discussion** : `POST /v1/ask`, `/v1/briefing` et `/v1/departure`
  acceptent `"deliver": "chat"` (la première discussion principale) ou le nom d'une messagerie
  (`"whatsapp"`, `"telegram"`) : la réponse est aussi envoyée dans la discussion, et la
  conversation continue là. C'est ainsi qu'on peut répondre plus tard par écrit au point
  du matin d'un Raccourci vocal.
- **Le navigateur à distance** ([browser.md](../browser.md)) : quand un site vous demande de
  vous connecter, le lien vers la page du navigateur arrive dans la réponse de l'agent, ici
  à portée de doigt ; dites dans la discussion que c'est fait, et il reprend. Une capture
  qu'il prend d'une page (`browser_screenshot`) est gardée sous son nom pour un brouillon,
  pas envoyée d'elle-même dans la discussion.
- Les rappels du téléphone ne peuvent pas être créés depuis une discussion (seul un client
  sur le téléphone le peut) : l'agent programme une tâche à la place quand les tâches sont
  allumées, et le code le dit sinon.

## L'app Lineup

Avec le hub allumé (`HUB_ENABLED`, [hub.md](hub.md)), l'app Lineup (iPhone, Mac et l'app
web) a sa propre discussion, `HUB_CHAT` (allumée par défaut) : le même assistant, les
mêmes règles, les mêmes messages vocaux et réponses vocales, et aucune messagerie à faire
tourner. C'est une messagerie comme les deux autres, nommée `lineup`, partagée par toutes
les apps appairées : un message envoyé depuis l'iPhone s'affiche sur le Mac. Son contrat
est dans [hub-api.md §20](../hub-api.md#20-chat).

- **Ce qui attend votre accord** arrive en carte sous la réponse : une ligne par action,
  cochée par défaut, avec *Accepter la sélection*, *Tout accepter* et *Refuser*. Seul ce
  geste les exécute, et seulement dans la version exacte affichée : un « oui » tapé ne le
  fait jamais ici (un texte collé ou une dictée pourrait dire n'importe quoi). Quand la
  demande a lu le contenu de quelqu'un d'autre, la carte le dit ; quand ce contenu
  s'adressait à un assistant (du texte caché dans une page), elle avertit en rouge.
- **Ses mots vont avec une carte** : la ligne sous la réponse vous demande de cocher ce que
  vous voulez faire faire, jamais de « choisir ci-dessous » ni de répondre « oui », et
  l'assistant n'y parle jamais de sondage. WhatsApp et Telegram gardent leurs propres mots.
- **Les dates** se lisent comme on les dit, dans votre langue et votre fuseau horaire
  (« tomorrow at 9:00 », « samedi 28 nov. à 9 h »), dans toutes les discussions : dans les
  réponses, dans ce qui attend votre accord et dans ce que le code écrit ; le JSON de l'API
  garde l'ISO 8601.
- **Ce qui attend dans WhatsApp ou Telegram** peut être listé dans l'app et approuvé là
  aussi, seulement quand vous ouvrez la liste de cette discussion : le résultat part dans
  cette discussion, comme si vous aviez coché son sondage. Tant que l'app est une
  discussion principale à côté d'elles, une nouvelle liste là-bas met aussi à jour son
  compte dans l'app tout de suite, avec un push (« 2 actions attendent ton accord dans
  WhatsApp ») quand aucune app n'a la discussion ouverte.
- **Une question que l'assistant pose dans WhatsApp ou Telegram** (`ask_in_poll`)
  apparaît aussi dans la discussion de l'app tant que les deux sont des discussions
  principales, en boutons à toucher, en disant où elle a été posée : un geste y répond
  exactement comme un geste dans ce sondage, et la réponse arrive dans cette discussion. La
  première réponse, d'un côté ou de l'autre, ferme l'autre. La copie n'envoie pas de push.
  Seule une question posée avant que l'agent ait lu quoi que ce soit venant d'autres
  personnes est copiée, et aucune tant que des actions attendent votre accord dans cette
  discussion ; le geste ne les approuve jamais.
- **Un geste sur un choix est gardé** : un geste fait juste avant un redémarrage
  s'exécute quand même après (dans les dix minutes ; un geste arrêté, jamais).
- **Les réponses** arrivent en messages entiers par un flux d'événements, avec un
  indicateur de travail et les lignes d'avancement en attendant ; vous pouvez arrêter une
  réponse en cours.
- **Les notifications push** (`chat.reply`, `chat.proposal`) n'arrivent que quand aucune
  app n'a la discussion ouverte ; leur texte reste masqué pour une discussion Pro ou via le
  relais, comme pour toute notification.
- Si WhatsApp ou Telegram sont aussi configurés, ils restent en premier pour ce que
  l'assistant dit de lui-même, sauf si vous choisissez autrement
  ([Discussions principales](#discussions-principales)) ; avec l'app seule, tout arrive
  dans l'app.
- **La fiche de l'assistant** : son nom en haut de la discussion l'ouvre, comme la fiche
  d'un contact dans une messagerie : ce qu'il sait de vous (Portrait), ses nuits (Rêves),
  les relances, ce qu'il surveille (la sentinelle) et ce qu'il fait seul (les autorisations
  permanentes), chacun avec une ligne sur ce qu'il y a maintenant, et lui parler avec Siri
  sur Apple. Seul ce que le hub propose est listé ; un point sur le nom dit que quelque
  chose vous attend (un portrait à relire, les pensées de la nuit dernière, une relance à
  décider, un nouvel appareil). La fiche lit les pages que ces écrans chargent déjà : rien
  de nouveau n'est demandé au hub.

Essayé avec le vrai service : rien encore ; les routes, les échanges et la validation de
bout en bout ont été testés avec un faux modèle (`tests/test_hub_chat.py`).

## Discussions principales

Les discussions principales sont celles où l'assistant vous écrit de lui-même et pose ses
propres questions : comptes rendus des tâches, point du matin, alertes, nouvelles des
tâches de code, et les questions que pose le code (une autorisation permanente, une
relance, un nouvel appareil sur le réseau). Choisissez-les dans l'app (Réglages ›
Discussion principale, affiché dès que deux discussions au moins sont configurées), ou
réglez `MAIN_CHANNELS` (`lineup`, `whatsapp`, `telegram`, séparés par des virgules, ou
`both` pour WhatsApp et l'app, ou `all`) ; le choix fait dans l'app l'emporte sur le réglage
et s'applique tout de suite.

- **Chaque discussion principale reçoit le message.** Une discussion injoignable n'empêche
  jamais les autres ; ntfy ne le prend que quand aucune n'a pu.
- **Une question n'a qu'une réponse.** Elle est posée dans chaque discussion principale, et
  la première réponse, où que vous la donniez, est celle qui compte : les autres copies
  sont fermées (marquées faites, le choix de l'app montre la réponse), et une réponse donnée
  plus tard dans une autre discussion ne change rien et le dit.
- **Ce qui attend votre accord** reste dans la conversation où il a été mis en attente : une
  tâche tourne dans la première discussion principale (WhatsApp, puis Telegram, puis l'app,
  parmi celles choisies), et l'app liste ce qui attend dans chaque discussion.
- **Vos propres messages** reçoivent leur réponse dans la discussion où vous les avez
  écrits, nulle part ailleurs.
- Une discussion principale au moins reste allumée, et seules les discussions configurées
  sur le serveur peuvent être choisies. Seuls les appareils appairés de l'app peuvent changer
  ce choix, jamais l'assistant.

Essayé avec le vrai service : rien encore ; testé avec de fausses discussions
(`tests/test_main_channels.py`).

## Réponses vocales

Avec `WHISPER_MODEL` et `ELEVENLABS_API_KEY` définis, un message vocal de votre part
reçoit un message vocal en retour, dans WhatsApp, dans Telegram comme dans l'app Lineup. L'agent dit à voix
haute la courte partie parlée grâce à l'API REST de synthèse vocale
d'[ElevenLabs](https://elevenlabs.io) (Ogg Opus, ce que les deux messageries lisent comme
un message vocal ; MP3 dans l'app Lineup, dont le lecteur d'Apple coupe la fin de l'Ogg
Opus), et ce qui se lit mieux que ça ne s'écoute (une liste, un lien, un choix,
des chiffres ou un code à copier, une commande) suit par écrit. Les messages tapés et
transférés reçoivent toujours une réponse écrite.

- Avant d'être dit, le texte perd sa mise en forme, ses emojis, ses liens et ses puces, et
  les unités sont écrites comme on les dit (« 12 km/h » devient « 12 kilometers per
  hour »). Avec `LANGUAGE=fr`, les heures, les dates et les montants aussi (« 18h30 »
  devient « 18 heures 30 », « 22/08 » « 22 août », « 1 240 € » « 1240 euros »).
- **La clé** : sur elevenlabs.io, Developers → API Keys, avec la permission Text to
  Speech. L'offre gratuite suffit.
- **La voix** est `ELEVENLABS_VOICE_ID`, une voix toute faite par défaut (Sarah). Les voix
  toutes faites sont anglaises et gardent leur accent dans les autres langues. Avec l'offre
  gratuite, les voix de la Voice Library ne sont pas utilisables par l'API, mais une voix à
  vous créée avec Voice Design l'est : Voices → My Voices → Add a new voice → Voice Design,
  décrivez-la (la langue et l'accent d'abord : « Native Spanish from Spain, neutral accent,
  female, 30–35, calm and friendly, short clear sentences »), écrivez le texte d'aperçu dans
  votre langue, gardez celle qui sonne juste, puis copiez son identifiant (More actions →
  Copy voice ID) dans `ELEVENLABS_VOICE_ID` et redémarrez l'agent. Chaque aperçu consomme
  des crédits : gardez son texte court.
- **Le modèle** est `ELEVENLABS_MODEL`, `eleven_flash_v2_5` par défaut : multilingue, et
  deux fois moins de crédits par caractère que `eleven_multilingual_v2`, dont la voix
  sonne plus naturelle (et pour lequel les voix de Voice Design sont faites).
- **Le quota** : l'offre gratuite donne environ 10 000 caractères par mois. Les parties
  parlées tiennent en deux ou trois phrases, et une partie plus longue que
  `ELEVENLABS_MAX_CHARS` (400) une fois préparée est envoyée par écrit à la place. Le
  journal montre combien de caractères chaque message vocal a coûté.
- Sans clé, quand ElevenLabs ou la messagerie échoue, ou une fois le quota du mois épuisé,
  toute la réponse arrive par écrit, sans erreur. Après un refus pour quota, aucun message
  vocal n'est demandé pendant six heures.
- La partie parlée est ce que le modèle a écrit : elle quitte votre machine pour
  ElevenLabs, comme la réponse elle-même la quitte pour la messagerie. La clé n'est jamais
  écrite dans le journal.

Essayé avec le vrai service : ElevenLabs et `sendVoice` de WhatsApp, dans une version
antérieure de ce code, limitée à WhatsApp. Pas essayé : `sendVoice` de Telegram (une
fausse Bot API seulement).

## WhatsApp

```
your WhatsApp chat  ←→  WAHA (linked device)  ←→  the agent polls that one chat
```

WAHA fait tourner WhatsApp comme un appareil lié à un numéro, à la manière de WhatsApp
Web. Ce n'est pas une API officielle : WhatsApp peut bannir un compte qui en utilise une,
et le cas le plus probable est un nouveau numéro utilisé seulement par un client comme
celui-ci. Décidez en le sachant ; Telegram n'a pas ce risque.

Deux façons de le relier :

- **Votre propre numéro.** La conversation est votre discussion « Message à vous-même ».
  Rien n'y sonne (chaque message vient de votre propre compte), et les messages de l'agent
  commencent par un repère (`WHATSAPP_MARKER`, 🤖 par défaut) qui les distingue des vôtres.
- **Un numéro rien qu'à l'agent.** C'est alors un contact comme un autre, et ses messages
  vous notifient. N'importe quel numéro capable de recevoir le code de WhatsApp convient.
  Utilisez-le comme le ferait une personne pendant quelques jours avant de le relier.
  Réglez `AGENT_WAHA_SESSION` sur la session reliée à ce numéro : l'agent ne répond alors
  qu'à ce qui vient de `WHATSAPP_CHAT_ID`, votre numéro ; les votes et réactions de toute
  autre personne qui lui écrit sont ignorés. Ses messages n'ont pas de repère dans ce cas :
  le compte suffit à les distinguer des vôtres. Un message que vous citez et que l'agent ne
  se souvient plus d'avoir envoyé (avant un redémarrage) est cherché dans WAHA ; seul un
  message écrit par le compte de l'agent compte comme le sien, tout le reste comme le vôtre.

### Installation

1. `python scripts/setup.py`, choisissez WhatsApp. Avec Docker, il ajoute
   `compose/waha.yml` et génère `WAHA_API_KEY` et `WAHA_DASHBOARD_PASSWORD`. À la main :

   ```
   COMPOSE_FILE=docker-compose.yml:compose/waha.yml
   WAHA_API_KEY=<a long random value>
   WAHA_DASHBOARD_PASSWORD=<another one>
   WHATSAPP_CHAT_ID=15550100@c.us      # your number: country code and number, digits only
   ```

2. `scripts/dc up -d`, puis ouvrez `http://127.0.0.1:3000/dashboard` sur cette machine
   (par un tunnel SSH depuis une autre : le port n'est pas publié). Connectez-vous en tant
   qu'`admin` avec `WAHA_DASHBOARD_PASSWORD`, donnez la clé d'API, démarrez la session
   `default` et scannez son QR code avec le téléphone (WhatsApp > Appareils connectés).
3. Écrivez dans la discussion. L'agent répond en `WHATSAPP_POLL_SECONDS` (5 s).

Dans le déploiement en un clic chez Hostinger, rien à écrire : allumez WhatsApp (page
d'installation ou Réglages › Fonctionnalités de l'app), puis scannez le code QR que montre
le même écran de Lineup sur le web ; l'agent parle alors dans votre discussion « Message à
vous-même » ([install.md](install.md#whatsapp-et-le-navigateur-à-distance)).

Sans Docker, ou avec un WAHA que vous faites déjà tourner, réglez vous-même `WAHA_URL` et
`WAHA_API_KEY`, et `WAHA_SESSION` quand la session ne s'appelle pas `default`. WAHA doit
garder les médias des messages reçus pour l'API (`WHATSAPP_DOWNLOAD_MEDIA=True`, comme le
règle `compose/waha.yml`), et son moteur doit transmettre les votes des sondages : le code
a tourné avec le moteur `GOWS`.

Essayé avec le vrai service : une version antérieure du code WhatsApp (WAHA, moteur
`GOWS`), retravaillée depuis pour convenir à toute installation. Pas essayé : cette
version, qui n'a connu qu'un faux WAHA (`tests/test_whatsapp.py`), et `compose/waha.yml`,
écrit d'après la documentation de WAHA et jamais démarré. Si le tableau de bord ou une
variable diffère dans votre version de WAHA, c'est sa propre documentation qui fait foi.

### Ce que l'agent lit

Seulement la discussion `WHATSAPP_CHAT_ID`, depuis le stockage local de WAHA. Rien d'autre
du compte ne sort de WAHA, sauf si vous listez des groupes à résumer :

- `WHATSAPP_READABLE_CHATS` : les identifiants de groupes (`...@g.us`, donnés par
  `/api/<session>/groups` de WAHA), séparés par des virgules ; l'identifiant d'une
  communauté apporte ses groupes, y compris ceux ajoutés plus tard. « Résume le groupe du
  club depuis hier » les lit alors (`read_whatsapp_chats`) : 24 heures en arrière par
  défaut, une semaine au plus, 200 messages par groupe, les dix messages vocaux les plus
  récents transcrits.
- Ce que les gens y ont écrit leur appartient : le lire ferme la demande à la commande de
  la maison, à la recherche sur le web et aux écritures, comme le fait un mail. Un message
  dans un groupe ne peut pas faire agir l'agent.
- « …et marque-les comme lus » (`mark_whatsapp_chats_read`) envoie les coches bleues au
  groupe, seulement quand vous le demandez et, après un résumé, seulement avec votre
  accord. Les messages arrivés entre le résumé et votre accord vous sont signalés, pour
  qu'aucun ne soit marqué lu sans avoir été vu.
- Avec un numéro rien qu'à l'agent, ces groupes sont toujours lus sur votre compte
  (`WAHA_*`), la discussion passant par `AGENT_WAHA_*` : deux sessions, donc deux
  instances de WAHA ou une édition de WAHA qui en fait tourner plusieurs.

Le volume `waha_sessions` est le lien avec le compte : qui peut le lire peut agir comme ce
compte WhatsApp. Protégez la machine et ses sauvegardes en conséquence.

## Telegram

```
your chat with the bot  ←→  Telegram  ←→  the agent asks for news (getUpdates)
```

L'agent appelle Telegram ; Telegram n'appelle jamais l'agent. Pas d'adresse publique, pas
de webhook, rien d'autre à faire tourner.

### Installation

1. Dans Telegram, parlez à **@BotFather**, envoyez `/newbot` et suivez les étapes. Il vous
   donne le jeton du bot : `TELEGRAM_BOT_TOKEN`.
2. Ouvrez votre bot et envoyez-lui un message, n'importe lequel.
   `python scripts/setup.py` lit alors l'identifiant de votre discussion auprès de Telegram
   et vous demande de le confirmer. À la main : démarrez l'agent avec le jeton et
   `TELEGRAM_CHAT_IDS=0`, écrivez au bot, et lisez l'identifiant dans le journal de l'agent
   (« Ignored a Telegram update from chat 4242 (not in TELEGRAM_CHAT_IDS) »).

   ```
   TELEGRAM_BOT_TOKEN=123456:AA...
   TELEGRAM_CHAT_IDS=4242
   ```

3. Redémarrez l'agent et écrivez au bot.

### Qui peut lui parler

N'importe qui peut trouver un bot par son nom et lui écrire. L'agent écarte, avant de le
lire, tout ce qui n'est pas une **discussion privée listée dans `TELEGRAM_CHAT_IDS`, écrite
par l'utilisateur de cette discussion** : messages, appuis sur les boutons, réactions. Un
groupe où le bot est ajouté n'atteint rien, même si vous en faites partie. Le bot ne
répond jamais à un inconnu, pas même pour refuser. Plusieurs identifiants (séparés par des
virgules), ce sont plusieurs personnes, chacune avec sa propre conversation
(`chat-telegram`, puis `chat-telegram-<id>`), mais un seul agent, une seule mémoire et une
seule maison : ne listez que des personnes à qui vous donneriez le jeton de l'agent. Ce
que l'agent dit de lui-même va au premier identifiant.

Le jeton suffit pour lire ce qui est envoyé au bot et pour écrire en son nom : il reste
dans `.env`, et le code le tient à l'écart du journal et des messages d'erreur.

### Ce qui change par rapport à WhatsApp

- Les choix sont des boutons. Un appui coche un bouton (☑), un autre le décoche ; ce qui
  est coché est gardé dans le message lui-même, donc les boutons marchent encore après un
  redémarrage de l'agent.
- `*bold*` dans une réponse est envoyé en vrai gras ; aucune autre mise en forme n'est
  interprétée, donc aucun caractère d'une réponse ne peut casser un message. Les longues
  réponses sont découpées.
- L'agent marque d'un 🤷 un message sur lequel il a échoué, et d'un 👍 un choix qu'il a
  exécuté (Telegram n'autorise aux bots qu'une liste fixe de réactions).
- `/start`, que Telegram envoie quand vous ouvrez un bot, n'est pas une demande et ne
  reçoit pas de réponse.
- Un bot qui a déjà un webhook réglé ailleurs ne peut pas être interrogé (Telegram répond
  409) : utilisez un bot créé pour l'agent.
- `TELEGRAM_API_URL` pointe vers un autre serveur qui parle la Bot API (un
  `telegram-bot-api` hébergé chez vous), si vous en avez un.

### Pas essayé avec Telegram

La messagerie Telegram a été **écrite d'après la documentation de la Bot API et testée
seulement contre une imitation de cette API** (`tests/test_telegram.py`). Personne ne l'a
encore essayée avec Telegram lui-même. Les appels qu'elle fait sont `getUpdates`,
`sendMessage`, `sendPhoto`, `sendVideo`, `sendDocument`, `sendVoice`, `getFile`,
`sendChatAction`, `answerCallbackQuery`, `editMessageReplyMarkup` et `setMessageReaction`.
Attendez-vous à de petites surprises à la première utilisation (un champ nommé autrement,
une limite), et signalez-les s'il vous plaît. La règle de sécurité ci-dessus (qui peut lui
parler) ne dépend de rien de tout cela : elle est vérifiée à chaque message reçu, avant
que quoi que ce soit d'autre ne le regarde.

## Réglages

| Variable | Par défaut | Rôle |
|---|---|---|
| `WAHA_URL`, `WAHA_API_KEY`, `WAHA_SESSION` | non défini, non défini, `default` | La passerelle WAHA reliée à votre numéro (`compose/waha.yml` règle l'adresse). |
| `WHATSAPP_CHAT_ID` | non défini | Votre numéro sous la forme `<digits>@c.us` : la seule discussion où l'agent parle. WhatsApp est allumé avec ce réglage et WAHA. |
| `AGENT_WAHA_SESSION`, `AGENT_WAHA_URL`, `AGENT_WAHA_API_KEY` | non défini | Une session reliée à un numéro rien qu'à l'agent ; l'adresse et la clé reprennent par défaut celles de `WAHA_*`. |
| `WHATSAPP_MARKER` | `🤖` | Ce par quoi commencent les messages WhatsApp de l'agent. |
| `WHATSAPP_POLL_SECONDS` | `5` | La fréquence de lecture de la discussion. |
| `WHATSAPP_READABLE_CHATS` | vide | Les groupes et communautés que l'agent peut résumer à la demande. |
| `TELEGRAM_BOT_TOKEN` | non défini | Le jeton du bot donné par @BotFather. |
| `TELEGRAM_CHAT_IDS` | vide | Les discussions privées qui peuvent parler au bot. Telegram est allumé avec les deux. |
| `TELEGRAM_API_URL` | `https://api.telegram.org` | Un autre serveur de Bot API. |
| `CHAT_VOTE_GRACE_SECONDS` | `5` | Le temps pendant lequel une réponse d'un geste peut encore être changée. |
| `MAIN_CHANNELS` | vide | Les [discussions principales](#discussions-principales) ; vide : la première discussion configurée. Le choix de l'app l'emporte. |
| `WHISPER_MODEL`, `WHISPER_LANGUAGES` | vide, `LANGUAGE` | Les messages vocaux transcrits sur cette machine (extra `voice`) ; les langues que vous y parlez. |
| `ELEVENLABS_API_KEY` | non défini | Les messages vocaux reçoivent un message vocal en retour (ElevenLabs) ; demande `WHISPER_MODEL`. |
| `ELEVENLABS_VOICE_ID`, `ELEVENLABS_MODEL` | Sarah (`EXAVITQu4vr4xnSDxMaL`), `eleven_flash_v2_5` | La voix et le modèle. |
| `ELEVENLABS_MAX_CHARS` | `400` | Une partie parlée plus longue part par écrit à la place. |

## Ajouter une autre messagerie

Une messagerie est une classe avec les méthodes de `ChatChannel`
(`src/lineup_agent/chat.py`) : recevoir les messages de l'utilisateur avec leurs fichiers
et le message auquel ils répondent, envoyer du texte et des fichiers, envoyer un choix et
indiquer ce qui est coché, et, si possible, montrer qu'il écrit et poser des marques.
`chat_session.py` fait le reste pour toutes les messageries (l'agent, ce qui attend un
accord, les votes, les plans). Construisez la vôtre dans `main.build_channels` ;
`whatsapp.py` et `telegram.py` sont les deux exemples, et `tests/test_chat_session.py`
montre une messagerie en vingt lignes. La seule règle qu'une messagerie doit respecter :
seul l'utilisateur atteint le gestionnaire.
