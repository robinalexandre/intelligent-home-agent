---
source: docs/tasks.md
source-sha256: d7285fbb9b054971185b35cf1b854996084aaed17572f0bf53de50fbfbd9ea67
---

# Les tâches programmées et le dépôt de notes

| | |
|---|---|
| **Ce que ça fait** | Fait des choses tout seul et vous tient au courant : un rappel à une heure donnée, une vérification chaque semaine, le point du matin chaque jour. Et, dans un dépôt GitHub à vous, des notes pour vos sessions de code. |
| **Ce qu'il vous faut** | Un canal de discussion ou `NTFY_URL`, pour qu'il puisse vous joindre. Pour les notes : un jeton GitHub et un dépôt. |
| **Réglages** | `TASKS_STORE`, `MORNING_BRIEFING_AT`, `EVENING_RECAP_AT` ; `GITHUB_TOKEN`, `NOTES_REPO`, `NOTES_WRITE` ; les éléments `briefing` et `github` de l'assistant d'installation. Tous les réglages : [settings.md](../settings.md#tasks-and-alerts). |
| **Vérifier que ça marche** | Les outils de tâches figurent parmi les outils du journal de démarrage ; demandez « rappelle-moi dans deux minutes de m'étirer » et attendez le message. |
| **Vérifié** | Pas encore essayé avec le vrai service : seulement la suite de tests, avec des services simulés. |

Deux choses qui vont ensemble mais marchent chacune de leur côté :

- Les **tâches** que l'assistant lance de lui-même : un rappel à une heure donnée, une
  vérification chaque matin, le point du matin à 07:30. Aucun compte nécessaire.
- Un **dépôt de notes** sur GitHub : des rappels et des notes de passation pour vos
  sessions de code, que l'assistant lit et, si vous le lui permettez, écrit. En option.

## Les tâches

Demandez « rappelle-moi demain à dix heures d'appeler le plombier », « chaque lundi,
dis-moi quelles factures sont impayées » ou « vérifie deux fois par jour si mon colis a
bougé ». L'assistant écrit une tâche ; chaque minute, l'agent passe les tâches en revue et
lance celles dont l'heure est venue, comme si vous veniez d'envoyer la demande. La réponse
arrive dans votre discussion, ou en notification push.

### Ce qu'il lui faut

Un moyen de vous joindre quand vous n'avez rien demandé : un **canal de discussion**
(WhatsApp ou Telegram, [chat.md](chat.md)) ou **`NTFY_URL`** ([ntfy](../integrations.md), une
app de notifications push gratuite). Sans l'un ou l'autre, il n'y a ni tâches ni outils de
tâches. Rien d'autre à configurer.

Chaque compte rendu est aussi gardé (les 50 derniers) et servi par
`GET /v1/tasks/reports`, avec `?since=<the "at" of the last one you have>` pour n'avoir que
les plus récents. Un client qui préfère aller chercher plutôt que recevoir un push, comme
une automatisation Home Assistant qui lit le compte rendu à voix haute, peut s'en servir.

Quand un canal de discussion est configuré, c'est lui qui reçoit les comptes rendus en
premier (ntfy n'en reçoit un que si la discussion n'a pas pu le prendre). Une tâche tourne
alors dans la conversation de la discussion : vous pouvez répondre à son compte rendu, ce
qu'elle propose attend votre accord sous forme de choix à cocher en dessous, et les
fichiers qu'elle a créés sont envoyés avec. On ne peut pas répondre à un push : une tâche
qui passe par ntfy se contente donc de lire et de rendre compte, et ce qui demanderait
votre accord est laissé de côté.

### Le point du matin et le bilan du soir, tout seuls

```bash
MORNING_BRIEFING_AT=07:30
EVENING_RECAP_AT=19:00
```

Chacun devient une tâche qui tourne tous les jours à cette heure (dans `TIMEZONE`). Ils
suivent les mêmes rubriques que quand vous les demandez (`BRIEF_SECTIONS`). Les autres
tâches récurrentes prévues à la même minute sont glissées dans le point du matin au lieu
d'être envoyées une par une. Cela remplace une tâche cron qui appelle `POST /v1/briefing` ;
cette adresse marche toujours.

### Où les tâches sont gardées : `TASKS_STORE`

| `TASKS_STORE` | Où | Il faut |
|---|---|---|
| `local` (par défaut) | `DATA_DIR/tasks`, un fichier Markdown par tâche | rien |
| `github` | un dossier du dépôt de notes, `<assistant>/tasks` | `NOTES_REPO`, un `GITHUB_TOKEN` autorisé à écrire son contenu |
| `off` | nulle part : pas de tâches | |

`TASKS_PATH` change le dossier. `<assistant>` est `ASSISTANT_NAME` en minuscules (« Nova »
donne `nova/tasks`).

Avec `local`, ce sont les outils de l'assistant qui créent, listent, modifient et
suppriment les tâches ; vous pouvez aussi modifier les fichiers
(`scripts/dc exec agent ls /app/data/tasks`). Avec `github`, vous et votre assistant de
code pouvez déposer un fichier de tâche dans le dossier depuis n'importe quel ordinateur,
et git garde l'historique.

### Un fichier de tâche

```markdown
---
title: Unpaid invoices
on: 2026-11-16 08:30
every: monday
until: 2027-01-31
---

List the invoices still unpaid and who to chase first.
```

| Champ | Sens |
|---|---|
| `title` | Une ligne ; c'est le titre de la notification. |
| `on` | Quand elle commence : `YYYY-MM-DD HH:MM` ou `YYYY-MM-DD`. Pour une tâche récurrente, son heure dans la journée (09:00 si aucune). |
| `until` | Le dernier jour où elle peut tourner (facultatif). |
| `every` | La répétition : `day`, `weekday`, des jours de la semaine (`monday, thursday`), `3 days` (comptés depuis `on`), `month` (le jour de `on`). Sans ce champ, la tâche ne tourne qu'une fois. |
| `times` | Une tâche récurrente plusieurs fois par jour : `08:00, 14:00`. |
| `digest` | `yes` : réunit dans son message unique les autres tâches récurrentes prévues en même temps (le point du matin). `no` : jamais glissée dans un autre message. |
| `fresh` | `yes` : voir plus bas. |
| `jobs` | Les dépôts sur lesquels elle peut lancer d'elle-même des tâches de code, `owner/name` séparés par des virgules, ou `own` pour tous les vôtres (voir [jobs.md](../jobs.md#tasks-allowed-to-start-jobs)). Vous seul le réglez : dans le fichier, ou en le demandant avec vos propres mots (`allow_task_jobs`, qui attend votre accord). |
| `done`, `closed` | Écrits par l'agent. `done: 2026-11-16` clôt une tâche récurrente pour ce jour-là ; réglez-le vous-même pour sauter aujourd'hui. |

Le corps est la demande, écrite comme vous la diriez. Seules les lignes simples
`key: value` sont lues.

Ce qui se passe quand elle tourne :

- Une tâche qui ne tourne **qu'une fois** part dans `past/` avec une ligne `closed:`.
- Une tâche **récurrente** reste, et peut rester silencieuse : elle n'envoie rien quand il
  n'y a rien de neuf. Elle reçoit ses comptes rendus précédents, pour ne dire que ce qui a
  changé.
- Une tâche qui échoue est notée dans le journal et on vous dit qu'elle a échoué ; elle
  n'est jamais lancée deux fois.
- Une heure manquée pendant que l'agent était arrêté : une tâche unique tourne au
  démarrage suivant (jusqu'à `until`) ; une tâche récurrente tourne une fois si c'est
  encore le même jour.

### Les tâches récurrentes et le web : `fresh`

Une exécution récurrente emporte son dernier compte rendu, qui vient de ce qu'une
exécution précédente a lu (des mails, une page web). Elle est donc traitée comme une
demande qui a lu un contenu écrit par d'autres : elle peut lire et rendre compte, mais les
recherches sur le web et les écritures n'y tournent pas. C'est voulu : une tâche qui tourne
sans surveillance tous les jours est l'endroit où une consigne glissée en douce ferait le
plus de dégâts.

Une tâche qui a besoin d'une recherche sur le web à chaque fois (une veille techno,
« des nouvelles de X ? ») tourne plutôt *à neuf* : propre, sans son dernier compte rendu,
en sachant seulement quand elle a tourné la dernière fois. L'agent passe de lui-même une
tâche en exécutions à neuf la première fois qu'une recherche lui est refusée ; écrivez
`fresh: yes` pour commencer ainsi, ou `fresh: no` pour l'interdire.

### Les tâches à l'arrivée ou au départ : `on_zone`

Avec le [partage de position](location.md) allumé, une tâche peut attendre le téléphone au
lieu de l'heure : `on_zone: enter Beach` ou `on_zone: exit Home` (plusieurs lieux séparés
par des virgules), et pas de `on`. Elle tourne à neuf chaque fois que le téléphone franchit
la limite de ce lieu, jusqu'à `until` ; `paused: yes` la garde sans la faire tourner.

### Ce que l'assistant peut faire avec les tâches

- `schedule_task` ne tourne que dans une demande qui n'a rien lu d'écrit par d'autres.
  Une fois que la demande a lu un mail ou une page, la tâche attend votre oui, affichée mot
  pour mot : un mail ne peut pas glisser une tâche.
- Modifier ou supprimer une tâche demande votre propre message, jamais une tâche ou un
  plan.
- Autoriser une tâche à lancer des tâches de code (sa ligne `jobs:`) demande votre propre
  message, dans une demande qui n'a rien lu, et votre accord ; `schedule_task` et
  `update_scheduled_task` n'écrivent jamais cette ligne.
- Les clés et les jetons sont refusés dans une tâche.
- Une tâche ne peut pas faire plus que ce que vous pouvez demander : les mêmes règles
  s'appliquent à ce qu'elle lit et écrit.

## Le dépôt de notes

Un dépôt GitHub privé qui contient des notes pour vos sessions de code :

```bash
GITHUB_TOKEN=github_pat_...   # Contents: read (and write, for NOTES_WRITE or TASKS_STORE=github)
NOTES_REPO=you/your-notes
NOTES_WRITE=true              # optional
```

| Dossier | Quoi | L'assistant |
|---|---|---|
| `reminders/` (`ASSISTANT_REMINDERS_PATH`) | Des rappels pour vos sessions de code, un fichier chacun, au même format qu'un fichier de tâche, plus `where`, `machine`, `group` | lit ceux qui arrivent à échéance (`get_assistant_reminders`, aussi dans le point du matin) ; avec `NOTES_WRITE` : en laisse un, en marque un comme fait, en supprime un |
| `handoffs/` (`HANDOFFS_PATH`) | Des notes de passation : le but, où en est un travail, les étapes suivantes ; l'ordinateur auquel elle est destinée (`machine`, un nom du dossier `machines/` à côté) et ce qu'elle peut y faire (`scope`) | avec `NOTES_WRITE` : en écrit une, en supprime une ; avec le `HUB_SIGNING` du hub, aussi une qui se lance d'elle-même sur un ordinateur (`run_now`), et en relance une avec un autre périmètre, dépôt ou branche (`change_handoff_scope`) |
| `<assistant>/tasks/` | Les tâches, avec `TASKS_STORE=github` | voir plus haut |

Vous pouvez donc dire « laisse une note pour ma prochaine session de code : finir la page de
paiement, le formulaire de paiement plante toujours sur Safari », et la retrouver sur votre
ordinateur.

Une façon d'obtenir un tel dépôt, avec de quoi le lire : la synchronisation de
configuration de [claude-code-kit](https://github.com/robinalexandre/claude-code-kit) tient
un dépôt privé de réglages et de notes d'assistant de code entre vos ordinateurs, et ses
skills de rappels et de passation affichent ces fichiers au début d'une session. Les
formats sont ici ceux du kit, si bien que les deux marchent ensemble sans aucun réglage. Ce
n'est pas obligatoire : les fichiers sont du simple Markdown, et n'importe quel outil,
script ou personne peut les lire et les écrire. `ASSISTANT_REMINDERS_REPO` est l'ancien nom
de `NOTES_REPO` et marche toujours.

Les règles :

- Marquer un rappel comme fait, en supprimer un, supprimer une note de passation : c'est
  toujours montré d'abord, et fait sur votre oui.
- Laisser un rappel ou une note de passation après que la demande a lu un contenu écrit par
  d'autres attend aussi votre oui, chaque mot affiché.
- Une passation qui se lance d'elle-même sur l'un de vos ordinateurs (`run_now`) ne suit
  que votre propre message : après une lecture, ou depuis une tâche programmée, elle est
  refusée, jamais proposée ; en réponse à un message de l'assistant lui-même, elle attend
  votre oui. En relancer une avec un autre périmètre, dépôt ou branche
  (`change_handoff_scope`) attend toujours votre oui et ne vient jamais d'une tâche
  programmée ([hub.md](hub.md#des-passations-qui-se-lancent-seules)).
- Un rappel clos part dans `reminders/past/` avec une ligne `closed:` ; un rappel récurrent
  reçoit `done: <today>` et revient à son prochain jour.
- Chaque note est un nouveau fichier et un commit (`chore(sync): add reminders/... from nova`) ;
  l'agent n'écrase jamais une note.

### Lire vos dépôts

```bash
GITHUB_REPOSITORIES=true
```

Des outils en lecture seule sur ce que le jeton peut voir : `list_repositories`,
`browse_repository` (un dossier ou un fichier texte), `search_repository`, et
`check_dependencies`, qui lit les fichiers de verrouillage d'un dépôt (npm, pnpm,
Composer, Poetry, uv, Pipfile, requirements épinglés) et demande à
[OSV.dev](https://osv.dev) quelles versions exactes ont une faille connue ou sont
malveillantes. Seuls vos propres dépôts sont vérifiés. Les noms et les versions des
paquets sont envoyés à OSV.dev ; rien d'autre ne sort. Avec un dépôt de notes, c'est là
que l'assistant regarde en premier pour tout ce qui touche à vos projets.

Un jeton classique avec la portée `repo` voit tous vos dépôts. Un jeton à accès précis
(fine-grained) limité au dépôt de notes cantonne l'assistant à celui-là.

### Un dépôt chiffré avec git-crypt

Comme pour [la mémoire](memory.md#en-option--un-dépôt-chiffré-avec-git-crypt) : donnez
la clé exportée du dépôt, et l'agent lit et écrit les rappels, les notes de passation et
les tâches dans le format propre à git-crypt.

```bash
NOTES_CRYPT_KEY=<git-crypt export-key, base64, one line>
```

- Inutile quand la mémoire est dans le même dépôt et que `MEMORY_CRYPT_KEY` est réglé.
- Les dossiers chiffrés sont ceux qu'indique le `.gitattributes` du dépôt. S'il ne peut
  pas être lu, chaque dossier où l'agent écrit compte comme chiffré. Un fichier trouvé
  chiffré est réécrit chiffré.
- Sans clé, un fichier chiffré est laissé de côté, jamais affiché comme du bruit. Avec une
  clé inutilisable, les outils de notes et les tâches du dépôt sont éteints, et le journal
  le dit.

## Le dossier de notes

Les mêmes notes peuvent être un dossier du serveur plutôt qu'un dépôt sur GitHub : le
dossier de la synchro de config de claude-code-kit en mode Syncthing (son mode par défaut),
que [Syncthing](https://syncthing.net) garde identique sur vos ordinateurs et sur le
serveur, en quelques secondes et sans hébergeur git. L'agent y lit et écrit de simples
fichiers.

```bash
COMPOSE_FILE=docker-compose.yml:compose/kb.yml:compose/syncthing.yml
# donne NOTES_DIR=/notes à l'agent ; NOTES_WRITE et TASKS_STORE=github marchent comme plus haut
```

`compose/syncthing.yml` ajoute un conteneur Syncthing, sous l'utilisateur de l'agent, dont
la page reste sur la boucle locale du serveur (`ssh -L 8384:127.0.0.1:8384 <serveur>`, puis
`http://127.0.0.1:8384`) : appairez-y vos ordinateurs et partagez leur `~/.claude-sync`
avec l'identifiant de dossier `claude-sync`. La base de connaissances indexe ses dossiers
`knowledge/` et `assistant/facts/`, de nouveau tous les `KB_PULL_SECONDS`.

- Dossiers, fichiers et règles du tableau plus haut restent les mêmes, sans les commits :
  une note est un fichier écrit d'un coup (jamais à moitié), et une écriture faite sur une
  version d'un fichier (un rappel fait, un handoff déplacé, une fiche pr-watch) est refusée
  quand le fichier a changé entre-temps, comme GitHub la refuse.
- Le hub cherche ce que Syncthing a apporté toutes les `NOTES_DIR_POLL_SECONDS` (5) : un
  regard sur la taille et la date de chaque fichier, une lecture seulement de ce qui a
  changé. L'app voit le changement d'un de vos ordinateurs en quelques secondes.
- Les fichiers sont en clair sur le serveur, comme sur vos ordinateurs. Les notes de la
  mémoire ne vont que dans un dossier qui reste privé : un dossier que le `.gitattributes`
  du dossier chiffre pour sa copie git, ou n'importe lequel avec `NOTES_DIR_PRIVATE=true`
  quand il ne va jamais chez un hébergeur git (jamais avec le pont ci-dessous, qui y pousse
  le dossier).
- `NOTES_REPO` et `GITHUB_TOKEN`, s'ils sont aussi réglés, servent encore ce qui ne vit que
  sur GitHub : l'instantané partagé de pr-watch, sur sa propre branche.
- Un ordinateur qui ne peut pas faire tourner Syncthing (un poste de travail dont la DSI
  l'interdit) peut rester sur git : `COMPOSE_PROFILES=bridge` lance le pont de la synchro,
  qui clone `NOTES_REPO` dans le dossier (déverrouillé avec `NOTES_CRYPT_KEY` s'il chiffre
  des dossiers), puis chaque minute committe ce que Syncthing a apporté, fusionne ce que les
  ordinateurs git ont poussé et pousse le résultat. `GITHUB_TOKEN` doit pouvoir écrire ce
  dépôt. Lancez-le avant d'ajouter le dossier dans Syncthing, pour que le dossier parte de
  la copie du dépôt.

## Ce qui n'existe pas

- Pas de tâche sans canal de discussion ni canal push (`NTFY_URL`), et pas de réponse à un
  push : ce qui demande votre oui n'est pas mis en attente par une tâche envoyée par ntfy.
- Un fichier que l'assistant a créé pendant une tâche est envoyé dans une discussion, pas
  joint à une notification push.
- Les secondes : les tâches sont vérifiées une fois par minute (`TASKS_POLL_SECONDS`).
- Une seule liste de tâches par agent : il n'y a pas d'utilisateurs séparés.
