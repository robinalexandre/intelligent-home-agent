---
source: docs/hub.md
source-sha256: 985e84da47b4801ad934b157c7889e825c4e6bafb549103dd289fed1fbd68d2f
---

# Le hub : l'API de l'app Lineup

| | |
|---|---|
| **Ce que ça fait** | Sert l'app Lineup (iPhone, Mac) sous `PUBLIC_URL/hub/v1` : des appareils appairés depuis un lien que l'agent envoie, vos règles Pro/Perso, les rappels et les passations de votre dépôt de notes, les notifications push. |
| **Ce qu'il vous faut** | `PUBLIC_URL` (l'agent joignable en HTTPS, [setup.md](setup.md#4-joindre-lagent)) ; un dépôt de notes pour les notes ([tasks.md](tasks.md#le-dépôt-de-notes)) ; rien de plus pour les push (le relais de l'app publiée par défaut), ou votre propre clé APNs. |
| **Réglages** | `HUB_ENABLED=true`, `HUB_PUSH`, et le reste du bloc : [settings.md](../settings.md#the-hub-for-the-lineup-app). |
| **Vérifier que ça marche** | Demandez à l'assistant « envoie-moi un lien pour appairer l'app Lineup » ; ouvrez-le sur l'iPhone. `curl <PUBLIC_URL>/hub/v1/devices/me` répond `401` (allumé, en attente d'un jeton) plutôt que `404` (éteint). |
| **Vérifié** | Par la suite de tests seulement, face à un GitHub simulé, un service de push d'Apple simulé et un relais simulé. Repris d'une installation privée où l'appairage, les notes et les push directs servent chaque jour. Le client du relais n'a pas encore tourné face au relais de l'éditeur (lineup-agent.tech) depuis un hub auto-hébergé. |

Le hub fait partie de l'agent, ce n'est pas un autre conteneur : le même processus, la même
adresse, sous `/hub/v1`. Son contrat avec l'app est [hub-api.md](../hub-api.md). Avec
`HUB_ENABLED=false` (par défaut), chaque route `/hub/v1` répond `404`.

## Appairer le premier appareil

Chaque appareil a son propre jeton ; le serveur n'en garde que l'empreinte (le hash). Un
appareil s'appaire avec un code valable 10 minutes, une seule fois :

- **Depuis la discussion.** « Envoie-moi un lien pour appairer l'app Lineup » : l'outil
  `send_hub_pairing_link` de l'agent crée un code, et c'est le code (pas le modèle) qui
  écrit le lien `hub://pair` sous la réponse. Le modèle ne voit jamais ni le lien ni le
  code, et la discussion les retire de ce qu'elle cite quand vous répondez à ce message.
  Seul votre propre message peut en demander un : jamais une tâche programmée, jamais une
  demande qui a lu les mots de quelqu'un d'autre. Il faut `PUBLIC_URL`.
- **Depuis un ordinateur**, avec le jeton d'API de l'agent :

  ```bash
  curl -X POST -H "Authorization: Bearer $AGENT_API_TOKEN" -H "Content-Type: application/json" \
    -d '{"kind": "app"}' https://agent.example.com/hub/v1/pairing-codes
  ```

  Le `pair_url` de la réponse ouvre l'app, ou bien l'écran d'appairage de l'app prend le
  code.

Les appareils suivants s'appairent depuis un appareil déjà appairé, dans la liste des
appareils de l'app. Cette liste montre aussi quel appareil a appairé lequel, et révoque d'un
coup un appareil (et ceux qu'il a appairés).

Les tentatives d'appairage sont limitées à 5 codes par minute et par adresse. Derrière un
proxy inverse (Caddy, Traefik, `compose/caddy.yml`...), l'agent voit l'adresse du proxy, sauf
si uvicorn lui fait confiance : mettez l'adresse du proxy dans `FORWARDED_ALLOW_IPS` du
`.env` (uvicorn la lit ; l'agent écrit un avertissement dans son journal quand une adresse
transmise est ignorée). Sinon, tous les appelants partagent le même quota : l'appairage est
plus lent, mais rien n'est affaibli.

## Pro et Perso

L'app montre deux espaces. Les règles sont les vôtres : par défaut, seuls les rappels du
groupe `work` sont Pro et tout le reste est Perso, jusqu'à ce que vous changiez cela dans
les réglages de l'app, ou à l'avance dans `.env` :

- `HUB_PRO_KINDS` : les types toujours Pro, par exemple `handoff,session` quand vos notes
  de code concernent le travail ;
- `HUB_PRO_GROUPS` : les groupes de rappels qui sont Pro (la ligne `group:` d'un rappel),
  par exemple le nom d'un client ;
- `HUB_KB_PRO_TOPICS`, `HUB_KB_PERSO_TOPICS` : les sujets qui rangent les notes d'une base
  de connaissances.
- `HUB_PRO_HOSTS`, `HUB_PRO_REPOS`, `HUB_PRO_MACHINES` : le travail confidentiel. Une PR,
  une exécution, une note ou un message de la discussion qui nomme l'un de ces hôtes
  (`git.example.com`, ses sous-domaines aussi), dépôts (`example-corp/billing`) ou
  ordinateurs (`work-laptop`) est Pro : son texte n'apparaît jamais dans une notification,
  l'écran verrouillé reçoit le texte générique.

L'app modifie les trois listes : Réglages › Espaces › Travail confidentiel sur iPhone, iPad
et Mac, Réglages › Travail confidentiel sur le web (ajouter ou retirer un nom ; le hub
l'écrit sous la forme qu'il compare).

La ligne `space: pro` ou `space: perso` d'une note l'emporte toujours. Une fois qu'une liste
a été changée dans l'app, elle est gardée dans `HUB_DIR/settings.json` et le réglage ne
s'applique plus à elle.

Deux autres règles ne vivent que dans `.env`, toutes deux coupées par défaut :
`HUB_PRO_REMINDER_FIELDS=true` range en Pro un rappel qui nomme le dossier de dépôt où il a
été écrit ou l'ordinateur qu'il attend (`where:`, `machine:`), et `HUB_KB_PRO_ROOTS` liste
les racines de la base de connaissances dont toutes les notes sont Pro, par exemple
`memory-repos,memory-folders` pour ce que votre outil de code retient de vos dépôts.

## Les notes

Avec `NOTES_REPO` et `GITHUB_TOKEN`, le hub garde une copie des dossiers de rappels et de
passations du dépôt (et des dossiers de tâches des assistants listés dans `agents.json`),
rafraîchie toutes les 10 minutes et aussitôt après les propres écritures de l'agent : l'app
n'attend donc jamais GitHub. Tirer pour rafraîchir dans l'app la relit.

L'app les écrit aussi, avec le même jeton, dans les formats que les notes utilisent déjà
([hub-api.md](../hub-api.md#6-reminders-handoffs-assistant-tasks)) : elle ajoute, modifie,
reporte, clôt, restaure et supprime des rappels ; elle ajoute, modifie, répond à, clôt,
restaure et supprime des passations ; elle saute, annule et fait passer les tâches de
l'assistant de Pro à Perso et inversement. Chaque écriture se fait sur le fichier tel que
GitHub l'a à ce moment-là : un changement fait entre-temps sur un ordinateur n'est donc
jamais écrasé, et l'app reçoit la note telle qu'elle est maintenant. Le jeton doit pouvoir
écrire dans le dépôt (`NOTES_WRITE` concerne les propres outils de l'agent, pas les
écritures de l'app).

Une passation qui se lance seule sur un ordinateur est signée par une clé à laquelle cet
ordinateur fait confiance. Par défaut, le hub n'a pas de telle clé : il montre une note
d'exécution, peut la clore ou la supprimer, et peut ajouter une réponse une fois son
exécution revenue (ce qui retire la signature que la réponse a cassée : l'exécution ne
repart qu'une fois qu'un ordinateur de confiance la signe) ; il n'écrit jamais une note qui
se lance seule. Avec `HUB_SIGNING`, il a sa propre clé, et l'app lance des notes sur vos
ordinateurs : voir la section suivante.

## Des passations qui se lancent seules

| | |
|---|---|
| **Ce que ça fait** | Une note écrite dans l'app (« lance-la sur le Mac maintenant », ou à une heure choisie), ou par l'assistant sur votre propre message, tourne toute seule sur un de vos ordinateurs, sans personne devant, et rend compte sous la note. Une exécution revenue avec une question reçoit sa réponse, repart avec un autre périmètre, dépôt ou branche, ou est copiée pour un autre dépôt, depuis l'app. |
| **Ce qu'il vous faut** | Le hub, avec un dépôt de notes où le jeton peut écrire ; sur chaque ordinateur, l'exécuteur de passations de [claude-code-kit](https://github.com/robinalexandre/claude-code-kit) (son skill `handoff` et sa synchro de configuration), dont le dépôt de synchro est votre `NOTES_REPO`. |
| **Réglages** | `HUB_SIGNING=true` ([settings.md](../settings.md#the-hub-for-the-lineup-app)). |
| **Vérifier que ça marche** | `scripts/dc exec agent python -m lineup_agent.hub_signing` affiche l'empreinte de la clé et la commande pour lui faire confiance ; une fois qu'un ordinateur l'a lancée, une note envoyée à cet ordinateur avec « lancer maintenant » affiche `status: running`, puis `done`. |
| **Vérifié** | Par la suite de tests seulement : les signatures sont vérifiées par `ssh-keygen -Y verify` dans les tests, comme le fait l'exécuteur, et les routes du hub tournent face à un GitHub simulé. Repris d'une installation privée où les notes de Lineup tournent chaque jour sur un Mac et un PC. |

**Comment un ordinateur décide.** L'exécuteur (`skills/handoff/handoff.sh` dans
claude-code-kit) ne lance seul une note que si elle est pour cet ordinateur, porte un `run`
et est signée par une clé à laquelle cet ordinateur fait confiance : la clé d'un de vos
ordinateurs, ou un signataire que vous y avez déclaré de confiance à la main. Une ligne
`from:` ne prouve rien, puisque tout ce qui peut pousser dans le dépôt (un assistant qui lit
des mails ou le web) peut en écrire une. Avec `HUB_SIGNING`, le hub signe les notes
d'exécution qu'il écrit en tant que signataire `lineup`, avec une clé ed25519 qu'il crée la
première fois dans `HUB_DIR/handoff-key` (mode 600, jamais écrite dans le dépôt). Sa moitié
publique est publiée sous `machines/lineup.pub`, à côté des clés des ordinateurs (le dossier
`machines` voisin de `HANDOFFS_PATH`), là où l'exécuteur la cherche.

**Faire confiance à la clé du hub, une fois par ordinateur.** La copie dans le dépôt n'est
qu'une affirmation : quiconque peut y pousser pourrait la remplacer. Lisez l'empreinte sur le
serveur lui-même :

```bash
scripts/dc exec agent python -m lineup_agent.hub_signing
# Fingerprint: SHA256:…
# On each computer that runs the notes, once: bash ~/.claude/skills/handoff/handoff.sh trust lineup SHA256:…
```

(elle figure aussi dans le journal de l'agent au démarrage, et `GET /hub/v1/handoff-key` la
donne à un appareil appairé). Puis, sur chaque ordinateur qui doit lancer les notes, après
qu'une synchro a amené `machines/lineup.pub`, lancez cette commande `trust` : l'exécuteur
vérifie que la clé publiée a bien cette empreinte et l'épingle dans
`~/.claude/handoff-runs/trusted`, un fichier qu'il ne synchronise jamais. `handoff.sh trust`
seul liste les clés publiées et celles auxquelles l'ordinateur fait confiance. La
documentation de l'exécuteur lui-même est le `SKILL.md` du skill dans claude-code-kit ; ce
projet ne modifie pas l'exécuteur.

**Demander depuis l'app.** Réglages › Fonctionnalités › Passations qui se lancent seules
liste vos ordinateurs (chacun dont la clé est dans `machines/`) et si chacun lance ce que le
hub signe. L'app ne peut que demander : « Demander à mac » écrit une passation simple pour
cet ordinateur (jamais une exécution, donc rien ne la lance), que son skill handoff liste à
la session suivante, et l'app affiche « En attente de validation sur mac ». Sur le Mac, la
note donne la ligne à y lancer :

```bash
bash ~/.claude/skills/handoff/handoff.sh trust lineup 'SHA256:…' && bash ~/.claude/skills/handoff/handoff.sh sign '<id>' && bash ~/.claude/skills/handoff/handoff.sh done '<id>'
```

Elle fait confiance à la clé du hub, signe la demande avec la clé propre au Mac et la ferme ;
l'app affiche alors « Validé sur mac ». `handoff.sh cancel '<id>'` refuse. L'app propose la
même ligne à copier, construite par l'app elle-même à partir de l'identifiant de la demande
et de l'empreinte une fois les deux vérifiés, jamais une ligne envoyée par le serveur :
comparez son empreinte avec celle qu'affiche `python -m lineup_agent.hub_signing` sur le
serveur. L'app ne lit
« validé » que dans cette signature, vérifiée avec la clé que le Mac a publiée, sur une
demande qui nomme l'empreinte actuelle du hub : ni un téléphone ni le serveur ne peuvent la
produire, et la confiance elle-même est l'épingle dans `~/.claude/handoff-runs/trusted`, sur
le Mac seulement. Les routes des passations refusent de répondre à une demande, de la
modifier, de la lancer ou de la fermer (`409 trust_request`) ; l'app retire une demande qui
attend encore. Une nouvelle clé du hub rend un oui antérieur `outdated` : redemandez. Côté
ordinateur, c'est l'exécuteur de claude-code-kit tel qu'il est (`trust`, `sign`, `done`,
`cancel`) : il n'y a pas encore de volet pour valider, seulement cette ligne.

**Ce que le hub signe, et ce qu'il ne fait jamais.**

- Une note écrite dans l'app avec `run` (`now`, ou une heure à venir) et l'ordinateur auquel
  elle est destinée ; « lancer » sur une note simple ouverte, ou sur une note prévue pour
  plus tard qui n'a pas encore démarré.
- Une réponse depuis l'app à une exécution qu'il a signée et qui est revenue : la note est
  signée à nouveau avec la réponse, et remise dans la file quand elle attendait une réponse
  ou avait échoué.
- « Relancer avec d'autres réglages » sur une exécution qu'il a signée, revenue avec une
  question (`needs-you`) ou en échec : un autre `scope`, `repo` ou `branch`, avec une ligne
  sous les réponses (Replies) de la note. Une réponse seule n'élargit jamais ce qu'une
  exécution a le droit de faire.
- « Copier pour un autre dépôt » d'une exécution qu'il a signée : la copie repart de zéro
  sur le même ordinateur.
- Il ne signe à nouveau une note que si sa propre signature tient toujours sur la note telle
  qu'elle est maintenant : une note signée par un ordinateur, ou modifiée par quelqu'un après
  que le hub l'a signée, n'est jamais cautionnée (`409`). Il ne signe jamais une note sur
  laquelle travaille une tâche de code.
- Le périmètre est ce que l'exécution a le droit d'y faire : `read` (un compte rendu
  seulement, par défaut), `review` (une relecture publiée sur une pull request), `edit` (des
  commits, sans push), `push` (pousse une branche), `ops` (des actions de production que la
  note nomme, avec seulement les commandes que cet ordinateur autorise dans
  `~/.claude/handoff-runs/allowed-ops` ; jamais dans une tâche de code). C'est l'exécuteur qui
  le fait respecter ; le hub se contente de l'écrire dans ce qu'il signe.

**Une relecture terminée se ferme d'elle-même.** Une relecture signée par le hub (périmètre
`review`, ou `read` quand l'assistant l'a écrite comme une relecture) passe dans les handoffs
terminés dès que son exécution finit en `done` : son compte rendu y reste, 60 jours dans
l'app. Une exécution en échec ou qui vous demande quelque chose reste ouverte, comme une
relecture que vous restaurez.

**Pas de rejeu.** L'exécuteur compte les lignes sous le `## Replies` d'une note comme autant
de tentatives, et lance chaque tentative une seule fois par ordinateur, d'après un registre
qu'il tient en local. Chaque nouvelle signature que le hub pose sur une note déjà exécutée
s'accompagne d'une nouvelle ligne de réponse : une note signée poussée à nouveau, ou une
ancienne version ramenée par une fusion, ne tourne donc jamais deux fois.

**Changer de clé.** Supprimez `HUB_DIR/handoff-key` et redémarrez : le hub crée une nouvelle
clé et la publie à sa prochaine signature (ou via `GET /hub/v1/handoff-key`). Chaque
ordinateur lui fait alors confiance à nouveau avec la nouvelle empreinte (`trust` remplace la
clé épinglée sous `lineup`) ; d'ici là, les notes signées avec la nouvelle clé ne sont pas
lancées, et l'ordinateur le dit une fois. Un `HUB_DIR` perdu (un nouveau volume) crée une
nouvelle clé de la même façon. Couper `HUB_SIGNING` arrête les nouvelles signatures ; pour
empêcher un ordinateur de lancer ce que le hub a déjà signé, retirez la ligne `lineup` de son
`~/.claude/handoff-runs/trusted`.

**Seulement sur le serveur.** La signature s'allume et s'éteint dans `.env` seulement. L'app
la liste parmi les fonctions en option (`handoff_signing`, Réglages › Fonctionnalités) pour
que vous voyiez si elle est allumée, mais ne peut pas la changer
(`PUT /features/handoff_signing` répond `400`), et un `features.json` qui la nomme ne change
rien : un téléphone appairé n'obtient jamais de faire signer au hub des notes qui tournent
sur vos ordinateurs, ni qu'un ordinateur les lance (voir « Demander depuis l'app »).

**Depuis la discussion.** Avec `HUB_SIGNING` et `NOTES_WRITE`, l'outil `create_handoff` de
l'assistant prend `machine` et `run_now` (« lance-la sur le Mac maintenant »), signé avec la
même clé en tant que `from: <assistant>`, et son outil `change_handoff_scope` fait ce que fait
« Relancer avec d'autres réglages », au nom de l'assistant (un dépôt seulement parmi vos
dépôts GitHub quand `GITHUB_REPOSITORIES` est allumé). `run_now` seulement sur votre propre
message : après qu'il a lu quelque chose écrit par d'autres, ou depuis une tâche programmée,
il est refusé ; dans une réponse à son propre message, il attend votre oui.
`change_handoff_scope` attend toujours votre oui et ne tourne jamais depuis une tâche
programmée ([tasks.md](tasks.md#le-dépôt-de-notes)).

## La base de connaissances

Avec le conteneur `kb` (`compose/kb.yml`, `KB_URL` et `KB_TOKEN`, [knowledge.md](knowledge.md)),
l'app montre la base de connaissances sous forme de carte en 3D, ouvre une note avec ses
liens et les notes qui lui ressemblent, et permet d'y chercher
([hub-api.md](../hub-api.md#14-knowledge-base)). Le hub ne fait que relayer : kb calcule la
carte, et le hub garde sa dernière copie dans `HUB_DIR/kb-graph.json` pour que la carte
s'ouvre même quand kb est arrêté. Un ordinateur qui demande un espace ne reçoit jamais une
note de l'autre. La carte demande la version de kb que fixe `compose/kb.yml` ; reconstruisez
le service `kb` quand cette version change (`scripts/dc build kb`). Avec `MEMORY_NOTES`, ce
que l'assistant retient de vous y apparaît aussi, sous le dossier `assistant`, ses faits
regroupés avec vos notes sur les mêmes sujets ([memory-notes.md](memory-notes.md)).

Quand vous confiez un élément à une session de code depuis l'app (un rappel, une session de
code et, là où l'activité de dev est servie, une pull request, une demande de relecture ou
un pipeline en échec), le hub rédige pour vous la note, que vous modifiez : de quoi il
s'agit, quoi faire selon le périmètre que vous choisissez (diagnostiquer une CI en échec et
pousser le correctif, relire et publier, simple compte rendu...), et chaque texte écrit par
quelqu'un d'autre cité comme une donnée, jamais comme une instruction
([hub-api.md](../hub-api.md#62-handoffs), « Drafts »). Rien n'est écrit tant que vous ne l'avez
pas envoyé.

## Aujourd'hui : la vue d'ensemble

`GET /hub/v1/overview` donne en un seul appel l'écran Aujourd'hui de l'app, ses widgets et
la barre des menus ([hub-api.md](../hub-api.md#5-overview)) : ce qui vous attend (passations en
attente, rappels arrivés à échéance et, avec l'activité de dev allumée, pull requests,
exécutions en échec et demandes de relecture), ce qui tourne, ce qui est nouveau, les rappels
et tâches encore à venir aujourd'hui, les repas du jour, la dernière séance de sport, les
séances prévues et les dernières sessions de code. La prochaine séance n'apparaît sur
Aujourd'hui qu'autour d'une séance prévue dans Sport (de deux heures avant jusqu'à la fin de
ce jour-là, [guides.md](guides.md#séances-prévues)) ; sans rien de prévu, elle se lance depuis
Sport. Elle est construite à partir de ce que sert ce hub : une fonction
éteinte laisse sa partie vide, le reste s'affiche. Une fonction ajoutée plus tard apporte ses
propres éléments en ajoutant une fonction à `app.state.hub_overview_extras`
(`hub_overview.OverviewExtra`).

## Sessions de code

Avec `HUB_SESSIONS=true`, l'app liste, lit et fouille les sessions Claude Code qu'envoie
l'envoyeur de chaque ordinateur, et marque celles qui sont ouvertes
([sessions.md](../sessions.md)). Un envoyeur est un appareil de type `uploader`, appairé comme
l'app avec `{"kind": "uploader"}`.

## Activité de dev

Avec `HUB_DEV=true`, l'app montre vos pull requests, demandes de relecture, pipelines et
tickets suivis, à partir du dossier `pr-watch/` que le skill pr-watch synchronise dans le
dépôt de notes ([dev-activity.md](../dev-activity.md)). Le serveur interroge GitHub lui-même (et
écoute ses webhooks avec `HUB_WEBHOOK_SECRET`) ; approuver, fusionner et relancer sur GitHub
demandent `HUB_GITHUB_ACTIONS=true`. Azure DevOps est affiché d'après ce qu'ont écrit les
ordinateurs qui y ont accès, jamais appelé.

## Confier des choses à l'assistant

- **Une demande tapée dans l'app** (« Demander à l'assistant ») reçoit sa réponse dans votre
  discussion, comme si vous l'aviez tapée là, sous une copie de la demande (« 📱 Depuis
  Lineup »). Il faut un canal de discussion ([chat.md](chat.md)) ; seul du texte passe, au
  plus 3 demandes par minute et par appareil.
- **Une passation envoyée à une tâche de code** lance une tâche sur le dépôt de la note,
  comme le fait `start_job` dans la discussion ([jobs.md](../jobs.md)) ; le `scope` de la note
  est une contrainte de la tâche (read, review, edit, push). Ce que dit la tâche revient sous
  la note, et votre réponse dans l'app va à la tâche. Il faut les tâches de code allumées et
  une note qui nomme un dépôt `owner/name` ; une note de périmètre `ops` ne tourne que sur un
  ordinateur.

## Les réglages propres à l'agent

L'app montre et change aussi ce que l'agent fait déjà tourner, chaque chose seulement quand
elle est allumée : les accords permanents (`STANDING_APPROVALS`), les relances
(`FOLLOW_UPS`) et la sentinelle de la maison (`SENTINEL`). Leurs réglages faits depuis l'app
(éteint, un seuil, le nombre de jours d'attente par défaut) sont gardés avec le fichier
propre à chacun dans `DATA_DIR` et l'emportent sur les réglages du serveur.
`GET /hub/v1/about` liste ceux que sert ce serveur, pour que l'app ne montre que ces
écrans-là.

## Éteindre et rallumer des fonctions depuis l'app

Réglages › Fonctionnalités, dans l'app, liste toutes les fonctions en option, et tout ce que
propose l'installation (Telegram, les espaces de stockage, les connecteurs, Home
Assistant…), rangées dans les dix groupes de l'installation, chacune avec une ligne sur ce
qu'elle fait et un état : activée, désactivée, à connecter (avec ce qui manque et son guide)
ou, pour les notifications, réglée sur chaque appareil. Les groupes sont repliés au départ,
chacun avec son nombre de fonctions et combien sont activées ; l'appareil retient ceux que
vous avez ouverts. Une recherche en haut trouve une fonction par son nom, sa ligne ou son
groupe, avec ou sans accents, et ouvre les groupes où elle se trouve. Ce que vous avez choisi à l'installation sans
l'avoir encore connecté vient en premier (« 3 choses à connecter »). En éteindre une la
cache partout dans l'app (écrans, cartes, widgets, raccourcis) et sur tous les appareils ;
ses données restent, et la rallumer ramène tout. Une fonction qui est un simple interrupteur
dans `.env` (`MEALS_ENABLED`, `GUIDES_ENABLED`, `STANDING_APPROVALS`, `FOLLOW_UPS`,
`SENTINEL`) peut aussi être allumée depuis l'app quand rien d'autre ne manque.

Le **Journal alimentaire** est à activer : éteint sauf si l'installation l'a choisi ou si
vous l'allumez ici. Tant qu'il est éteint, Perso et Aujourd'hui n'affichent aucune carte de
repas, aucun conseil du jour n'est envoyé, et l'assistant n'a pas les outils des repas (dès
son prochain démarrage). Un serveur qui avait le journal avant qu'il soit à activer le garde
allumé si un repas a été noté ces 30 derniers jours, dans l'app ou dit à l'assistant ; sinon,
le premier démarrage de cette version l'éteint une fois, comme le ferait l'interrupteur ici,
et le rallumer ramène tous les repas.

### Configurer une fonction depuis l'app

Tout ce que propose l'installation se configure depuis ce même écran, sans assistant ni
`.env` : chaque fonction qui a des réglages a une action **Configurer**, et allumer une
fonction pas encore configurée l'ouvre. La feuille demande ce dont la fonction a besoin, avec
une ligne qui le dit : un jeton de bot et votre identifiant de discussion pour Telegram, une
adresse et un jeton pour Home Assistant, une clé d'API pour les images ou ElevenLabs, un dépôt
et un jeton pour les rappels et les passations, l'adresse et le jeton des connecteurs, les
espaces de stockage, vos activités en extérieur… Une fonction des mails renvoie à l'écran
Comptes, où s'ajoutent les boîtes mail. Un bouton **Tester la connexion** vérifie une clé
avant de l'enregistrer.

- **Les secrets** (clés, jetons, mots de passe) partent une fois vers le serveur et y
  restent : l'app affiche seulement « •••• enregistrée », avec Remplacer et Retirer. Un secret
  reste lié à son adresse : changez celle de Home Assistant, d'un connecteur ou de ntfy, et le
  serveur redemande la clé avant de l'envoyer où que ce soit.
- **Les adresses** sont vérifiées par le serveur : ce qu'il appelle sur internet doit être
  public (`https`), ce qui est sur votre réseau local (Home Assistant, un pont Hue, la box)
  peut être privé ; l'adresse du serveur lui-même et celle des métadonnées du cloud, jamais.
  La vérification se refait à chaque connexion, pas seulement à l'enregistrement.
- **Où ils sont gardés** : `HUB_DIR/server-settings.json` et `HUB_DIR/server-secrets.json`
  (lisibles par l'utilisateur de l'agent seulement ; le fichier des secrets reste hors de la
  sauvegarde). Ils l'emportent sur `.env`, qui reste la valeur par défaut : une installation
  Docker, dont `.env` est l'environnement, ou dont `.env` vient d'un coffre à secrets,
  continue de marcher pareil. Supprimez les deux fichiers pour revenir à `.env` seul.
- **Quand ça s'applique** : les images et vos serveurs tout de suite, de même que les
  interrupteurs des pages web et des enquêtes ; le reste au prochain démarrage du serveur.
  L'écran dit alors que des changements attendent un redémarrage et, sur une installation
  Docker, propose un bouton **Redémarrer** (Docker relance l'agent en quelques secondes).
  Ailleurs, redémarrez-le vous-même.
- **Ce qui reste sur le serveur** : ce que seul le serveur peut décider (les passations qui se
  lancent seules : un téléphone perdu ne doit jamais pouvoir les allumer) et ce qui est un
  conteneur à côté de l'agent (la base de connaissances, les tâches de code, le navigateur à
  distance et WhatsApp hors de l'installation en un clic). Leur ligne dit pourquoi ;
  l'assistant de configuration les installe toujours.

### Ajouter une partie au serveur depuis l'app

Sur un serveur installé par `deploy/install.sh`, une ligne qui a besoin d'un conteneur à côté
de l'agent (la base de connaissances, la passerelle WhatsApp) ou d'une partie de l'image de
l'agent (la reconnaissance vocale des messages vocaux, la vidéo des caméras, iCloud, Trade
Republic) a **Ajouter au serveur**. L'app dit d'abord ce qui est ajouté, à peu près combien
il faut télécharger, et que le serveur redémarre ; rien ne se passe avant que vous
confirmiez. Puis la ligne montre chaque étape (téléchargement, démarrage, vérification qu'il
répond) jusqu'à ce que le serveur réponde de nouveau, une minute ou quelques-unes. S'il ne
répond pas, tout est remis comme avant, et la ligne dit pourquoi, dans votre langue.

L'agent lui-même n'installe rien : c'est le superviseur de root, sur le serveur, qui le
fait, à partir d'une courte liste dans le code, six fois par jour au plus, jamais pendant une
mise à jour, et seulement quand une app Lineup appairée l'a demandé et que vous avez confirmé ;
les outils de l'assistant ne peuvent jamais le lui demander
([install.md](install.md#ajouter-une-partie-depuis-lapp),
[hub-api.md §2.9](../hub-api.md#29-adding-a-part-to-the-server)). Ailleurs, la ligne continue
de dire quoi faire sur le serveur : une installation à la main, le déploiement en un clic
chez Hostinger (où WhatsApp et le navigateur à distance ont déjà leur interrupteur), ou un
serveur qui ne tourne pas dans Docker, dont la ligne dit que cela se fait à la main.

Les interrupteurs de l'app sont gardés dans `HUB_DIR/features.json` et l'emportent sur
`.env`, qui reste la valeur par défaut ; supprimez le fichier pour revenir à `.env`. Le même
écran règle aussi ce que fait l'assistant sans écran à lui (les rêves de la nuit, la voiture,
les caméras, les réponses à voix haute, le navigateur à distance...) : ces changements
s'appliquent au prochain démarrage du serveur. Certains changements ne se terminent qu'au
prochain démarrage du serveur (les propres outils de l'assistant pour les repas ou les
guides) : l'app le dit ([hub-api.md](../hub-api.md#25-optional-features),
[§2.8](../hub-api.md#28-a-features-settings)).

Sur la ligne du navigateur à distance, **Remplir depuis mes mots de passe** tape une connexion
dans la page que vous y voyez : touchez d'abord le champ de connexion du site dans le
navigateur, puis laissez le remplissage automatique de votre téléphone remplir la feuille,
qui nomme le site. Le serveur ne la tape que si la page est toujours sur ce site, jamais dans
un cadre, et ne garde rien ; un coffre Bitwarden ou 1Password activé dans le même écran
ajoute un bouton **Remplir depuis** qui ne fait passer aucun mot de passe par le téléphone
([browser.md](../browser.md#logins-from-your-phones-passwords),
[hub-api.md §2.11](../hub-api.md#211-logins-filled-in-the-remote-browser)).

## Notifications push

`HUB_PUSH` choisit par où partent les push. Non renseigné (par défaut), le hub prend votre
propre clé APNs si `HUB_APNS_KEY` est là, sinon le relais de l'app publiée :

- **`relay`**, pour l'app Lineup publiée. Sa clé APNs appartient à son éditeur : les push
  passent donc par le relais de l'éditeur, gratuit pour l'instant, à `HUB_PUSH_RELAY_URL`
  (par défaut `https://lineup-agent.tech/relay/v1`). Le hub s'enregistre quand le premier
  téléphone lui demande des push, jamais avant (`Hub push relay: registered as h_…` dans le
  journal), et garde le secret du relais dans `HUB_DIR/push-relay.json`. Le relais ne reçoit jamais qu'un jeton d'appareil,
  un texte générique (« Du nouveau pour toi »), le genre d'événement (`reminder.due`,
  `pr.attention`…), un nombre pour la pastille et une référence opaque ; l'app va chercher
  le vrai texte sur votre hub (`GET /hub/v1/notifications/{n}`), si bien que le relais ne
  voit jamais ni titre, ni corps, ni élément. Il ne garde aucun push : seulement
  l'identifiant de votre hub, une empreinte de son secret, le jour de son dernier push, et
  une empreinte de chaque jeton d'appareil que votre hub a enregistré. C'est l'adresse de
  votre serveur qui lui parvient, jamais celle de votre téléphone : l'app ne parle jamais
  au relais. Faire tourner le relais lui-même ne concerne que l'éditeur de l'app
  ([relay.md](../relay.md)).
- **`direct`**, quand vous compilez et signez Lineup vous-même : votre propre clé APNs. Dans
  le compte développeur Apple, Keys › + › Apple Push Notifications service ; téléchargez le
  `.p8`, une seule fois. Renseignez `HUB_APNS_KEY` (`base64 -i AuthKey_XXXX.p8 | tr -d '\n'`),
  `HUB_APNS_KEY_ID` (l'identifiant de la clé), `HUB_APNS_TEAM_ID` (l'identifiant de votre
  équipe) et `HUB_APNS_BUNDLE_ID` (l'identifiant de bundle de votre version). Les push portent
  alors leur texte, sauf celui d'un élément Pro, dont l'app va chercher le texte sur le hub
  (à moins que l'appareil ne masque les titres de travail), et sauf si un appareil a choisi
  de masquer les titres.
- **`off`** : pas de push ; l'app se rafraîchit quand elle s'ouvre.
  `HUB_PUSH_RELAY_URL=off` fait de même pour un hub sans clé à lui. Un `.env` écrit avant
  que le relais ne soit le choix par défaut dit `HUB_PUSH=off` : supprimez cette ligne (ou
  mettez `relay`) pour recevoir les push.

Ce qui déclenche un push : une nouvelle passation venue d'un autre ordinateur, une note
d'exécution qui vous attend, en échec ou terminée, un rappel à son heure et, avec `HUB_DEV`,
une PR qui vous attend, reçoit un commentaire, est prête à fusionner ou se termine, une
relecture qu'on vous demande, une exécution en échec et un ticket qui a bougé, et, pour un
appareil qui l'a allumé, les estimations des repas d'une journée qui arrivent
([hub-api.md](../hub-api.md#113-what-triggers-a-push)). Chaque appareil choisit ses catégories,
et si son icône compte tout, seulement le Pro ou rien.

## Liens universels

Les liens que l'assistant envoie vers un écran de Lineup (un guide, une journée de repas)
sont les jumeaux des liens `hub://<kind>/<rest>` de l'app. Un iPhone ou un Mac n'ouvre un tel
lien dans l'app que si l'app est associée au domaine du lien ; il y a donc deux façons de
faire, choisies par `LINEUP_LINK_HOST` :

| | Votre propre domaine (par défaut) | Hôte de liens partagé |
|---|---|---|
| Pour | un Lineup que vous compilez et signez vous-même | l'app publiée (App Store) |
| `LINEUP_LINK_HOST` sur le serveur | non défini | `lineup-agent.tech` |
| Un lien | `https://<your host>/lineup/<kind>/<rest>` | `https://lineup-agent.tech/h/<your host>/<kind>/<rest>` |
| Sans l'app | l'app web l'ouvre | une page sur lineup-agent.tech demande « Ouvrir <kind>/<rest> sur votre hub <your host> ? » et renvoie vers `https://<your host>/lineup/<kind>/<rest>` |

**Votre propre domaine.** Votre version met dans `LINEUP_LINK_HOST` l'adresse de ce serveur
(`apple/Config/Signing.example.xcconfig`, [apple/ARCHITECTURE.md](../../apple/ARCHITECTURE.md)
§7.1), et le serveur sert `/.well-known/apple-app-site-association` (et
`/apple-app-site-association`), sans jeton, en nommant l'app
`<HUB_APNS_TEAM_ID>.<HUB_APNS_BUNDLE_ID>` : renseignez les deux avec l'identifiant d'équipe et
l'identifiant de bundle de votre version, même avec `HUB_PUSH=off`. Sans les deux, ces chemins
répondent `404`. Le fichier confie à l'app tous les chemins `/lineup`, sauf les propres
fichiers de l'app web et sa page d'appairage. Le CDN d'Apple va chercher le fichier à votre
adresse publique : elle doit donc être joignable depuis Internet.

**Hôte de liens partagé.** L'app publiée ne peut pas être associée à votre domaine : elle est
donc associée à `lineup-agent.tech`, qui sert le fichier pour tous les chemins `/h/…`
([site.md](../site.md)). L'app n'ouvre `https://lineup-agent.tech/h/<host>/<kind>/<rest>` comme
`hub://<kind>/<rest>` que si `<host>` est le hub avec lequel elle est appairée ; tout autre
hôte, et tout ce qu'elle ne sait pas lire, est ignoré. Sans l'app, la page ne vous envoie
jamais nulle part d'elle-même : elle montre l'hôte du hub et un bouton, et refuse (pas de
bouton) un hôte qui n'est pas un simple nom DNS (pas d'adresse IP, de port, d'utilisateur ni
de mot de passe), un type qui n'est pas fait de simples lettres, et tout segment de chemin que
les constructeurs de liens du hub n'écriraient pas. La requête ne garde que `m` (un message
d'une session) et `new` (un repas à ajouter) ; le bouton passe toujours par `https`. Un lien
que la forme partagée ne peut pas porter (un `PUBLIC_URL` avec un port ou un chemin avant
`/lineup`) reste sur votre propre domaine. L'hôte de votre hub atteint bien lineup-agent.tech,
dans le chemin d'un tel lien, quand l'app n'est pas installée ; son serveur ne tient aucun
journal d'accès pour `/h/`.

Dans les deux cas, un lien universel n'appaire jamais : l'appairage reste un lien
`hub://pair` (ou `lineup://pair`) avec son écran de confirmation. Vérifié par la suite de
tests seulement ; la page de l'hôte partagé par ses propres tests (`site/`).

## Ce qu'il garde

Tout est sous `HUB_DIR` (`DATA_DIR/hub` par défaut), un dossier que l'agent rend lisible par
son seul utilisateur : `hub.sqlite` (les appareils et les empreintes de leurs jetons, les
inscriptions aux push, les textes des notifications des 7 derniers jours, les clés
d'idempotence), `settings.json`, `features.json` (les fonctions éteintes ou allumées dans
l'app), `cache.json` (la copie du dépôt de notes, déchiffrée quand il est chiffré),
`kb-graph.json` (la dernière carte de la base de connaissances, sans le texte d'aucune note),
`push-relay.json`, avec `HUB_SIGNING`, `handoff-key` (la clé de signature privée du hub), avec
`HUB_SESSIONS`, `sessions.sqlite` (les sessions de code) et, avec `HUB_DEV`,
`pr-snapshot.json` (l'instantané partagé de pr-watch), `github.json` et `github-sync.json` (ce
que la synchro GitHub a trouvé en dernier), `dev-repos.json` (les dépôts suivis),
`dev-tokens.json` (les jetons de leurs connexions) et `dev-provider-sync.json` (ce que les
lectures de GitLab et Azure DevOps ont trouvé en dernier). Le perdre désappaire tous les appareils, et une
nouvelle clé de signature doit à nouveau être déclarée de confiance sur chaque ordinateur.

## Le sauvegarder

`python -m lineup_agent.hub_backup` écrit sur sa sortie une archive tar compressée (gzip) de
`HUB_DIR`, prise pendant que l'agent tourne : chaque base de données est copiée via l'API de
sauvegarde de SQLite, si bien qu'une écriture en cours ne laisse jamais une copie cassée.
Avec les notes de la base de connaissances gardées sur le serveur
([knowledge.md](knowledge.md#où-sont-les-notes), `KB_STORE_DIR`), leur dépôt git vient
aussi, historique compris, ses références copiées avant ses objets, si bien qu'un commit
fait entre-temps ne laisse jamais une référence sans ses objets.

| Dans l'archive | Laissé de côté, et pourquoi |
|---|---|
| `hub.sqlite`, `sessions.sqlite` (sauf avec `--no-sessions`), `chat.sqlite`, `settings.json`, `features.json`, `github.json`, `push-relay.json`, `location.json`, `places.json`, `location-settings.json`, `dev-repos.json`, `dev-provider-sync.json`, `server-settings.json` ; `kb-store/notes.git` (les notes de la base de connaissances sur le serveur, du volume `kb_store`) | `cache.json`, `pr-snapshot.json`, `kb-graph.json`, `github-sync.json` : reconstruits par le serveur (depuis le dépôt de notes, kb ou GitHub), certains déchiffrés. `location-history.sqlite` : une sauvegarde garderait vos positions plus longtemps que les jours que vous avez choisis. `handoff-key` : quiconque détient l'archive pourrait signer des notes qui tournent sur vos ordinateurs ; une clé perdue est recréée et déclarée de confiance une nouvelle fois. `chat-files/` : les fichiers et messages vocaux de la discussion, gardés seulement `FILES_KEEP_DAYS`. `dev-tokens.json` : les jetons des hébergeurs de code ; se reconnecter est plus sûr qu'une archive qui lit vos dépôts. `server-secrets.json` : les clés et jetons saisis dans les feuilles Configurer de l'app ; à ressaisir, pour la même raison. `kb-token` : recréé ; le volume de kb (`kb_data`) : son index et son modèle, reconstruits. |

```bash
out=$HOME/backups/hub-$(date +%F).tar.gz
( umask 077 && mkdir -p "$HOME/backups" \
  && scripts/dc exec -T agent python -m lineup_agent.hub_backup > "$out" ) \
  || { rm -f "$out"; echo "Hub backup failed" >&2; false; }
```

L'archive contient les fiches des appareils et les transcriptions : écrivez-la hors du dépôt
cloné, lisible par vous seul (le `umask` ci-dessus), et supprimez-la quand la commande échoue,
comme ci-dessus, pour ne jamais laisser traîner une archive tronquée ; vérifiez le code de
sortie dans un script ou une ligne de crontab. La commande refuse d'écrire dans un terminal.
`--no-sessions` laisse de côté les transcriptions, la plus grosse partie. Les bases de données
sont envoyées en flux, si bien que la mémoire utilisée ne grandit pas avec elles ; le disque,
si : chaque base est d'abord copiée en entier dans le `/tmp` du conteneur, une à la fois, et
il faut donc autant d'espace libre que la plus grosse (`sessions.sqlite`).
`scripts/dc exec -T -e TMPDIR=<folder> agent ...` met cette copie dans un autre dossier du
conteneur.

Pour restaurer, agent arrêté. Les fichiers WAL (`-wal`, `-shm`) des bases que l'archive
remplace sont supprimés, car un WAL périmé serait rejoué par-dessus le fichier restauré ; ceux
d'une base que l'archive ne contient pas (`sessions.sqlite` d'une archive faite avec
`--no-sessions`) sont gardés :

```bash
archive=$HOME/backups/hub-2026-01-31.tar.gz
scripts/dc stop agent
docker run --rm -i -v intelligent-home-agent_agent_data:/data alpine:3.21 sh -c '
  set -e
  mkdir /restore && tar -xzf - -C /restore
  for db in /restore/hub/*.sqlite; do
    [ -e "$db" ] && rm -f "/data/hub/${db##*/}-wal" "/data/hub/${db##*/}-shm"
  done
  cp -a /restore/hub /data/' < "$archive"
scripts/dc start agent
```

Les notes de la base de connaissances, quand l'archive les contient, retournent dans le
volume `kb_store`, puis kb les clone à nouveau (sa copie peut être en avance sur
l'historique restauré) :

```bash
scripts/dc stop agent kb
docker run --rm -i -v intelligent-home-agent_kb_store:/store alpine:3.21 sh -c '
  set -e
  mkdir /restore && tar -xzf - -C /restore
  rm -rf /store/notes.git && cp -a /restore/kb-store/notes.git /store/' < "$archive"
scripts/dc run --rm --no-deps --entrypoint rm kb -rf /data/.claude-sync
scripts/dc start agent kb
```

`python -m lineup_agent.kb_store export` écrit plutôt les notes en simples fichiers
([knowledge.md](knowledge.md#sauvegardes-et-export)).

Cela suppose le `HUB_DIR` par défaut (`/app/data/hub` dans le volume `agent_data`). Les
fichiers gardent l'utilisateur de l'agent (uid 10001) d'après l'archive ; ses en-têtes sont
ceux de GNU tar, que le `tar` de busybox lit aussi pour une base de 8 Gio ou plus. Un
`hub.sqlite` restauré, ce sont les appareils tels qu'ils étaient au moment de la sauvegarde :
un appareil révoqué depuis (un téléphone perdu) fonctionne à nouveau, et un appareil appairé
depuis doit être appairé à nouveau. Ouvrez donc la liste des appareils de l'app juste après,
et révoquez à nouveau ce qui a été révoqué depuis. Testé par la suite de tests (copies de
bases WAL actives, les en-têtes de l'archive, la commande) ; les commandes de restauration ont
été lancées sur l'installation privée d'où vient ce code.

## Ce qu'il n'a pas le droit de faire

- Aucune route n'agit sur la maison, ne lit les mails ni ne parle au modèle : le hub sert
  l'app.
- Sans `HUB_SIGNING`, il ne signe rien ; avec, il ne signe que ce qu'une app appairée a
  demandé (ou l'assistant sur votre propre message), et jamais une note qu'il n'a pas signée
  telle qu'elle est.
- Un jeton de type `uploader` ne lit rien.
- Le jeton d'API de l'agent ne sert ici qu'à créer des codes d'appairage, rien d'autre.
