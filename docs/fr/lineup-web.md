---
source: docs/lineup-web.md
source-sha256: f9029e15a430bc4e7eaf216e7da9aa9f6b3aba3c2dd4da3e1ec11ac93a195e1b
---

# Lineup sur le web

| | |
|---|---|
| **Ce que ça fait** | Lineup, l'app du hub, sous forme d'app web installable (PWA) à `https://<your domain>/lineup/` : la vue d'ensemble du jour, les rappels, les passations, les pull requests et les exécutions, les sessions, la carte des connaissances, les programmes, les recettes, les repas, les objectifs à long terme et l'activité de la semaine, les minuteurs, les tâches de l'assistant, ce qu'il fait seul sur vos mails et vos veilles (recherches et prix suivis sur plusieurs sites), dans les espaces Pro et Perso. |
| **Ce qu'il vous faut** | L'API du hub sur le même serveur (`/hub/v1`), l'agent joignable en HTTPS (étape 4 de [setup.md](setup.md)), et un appareil appairé. L'image Docker construit l'app elle-même. |
| **Réglages** | `LINEUP_WEB_DIR` (le dossier de la compilation, déjà bon dans l'image). |
| **Vérifier que ça marche** | Ouvrez `https://<your domain>/lineup/` : l'écran d'appairage s'affiche. Sans compilation, `/lineup/` répond 404. |
| **Vérifié** | La suite de tests de l'app elle-même (Vitest, contre une imitation du hub) et sa compilation. Pas encore essayé avec l'API du hub de ce dépôt : l'app a été écrite d'après le contrat du hub. |

## Comment elle est servie

L'image construit `web/lineup` dans une étape Node (`npm ci`, `npm run build`) et ne copie
que son `dist/` dans l'image de l'agent, où `lineup_web.py` la sert à `/lineup/` :

- les fichiers à empreinte sont mis en cache pour un an ; `index.html`, le service worker
  et le manifeste sont rechargés à chaque démarrage, donc un déploiement atteint une app
  installée à son démarrage suivant ;
- un chemin qui n'est pas un fichier de la compilation est une route de l'app
  (`/lineup/pr/<id>`) et reçoit `index.html` ; un fichier manquant reste un 404 ;
- chaque réponse porte une Content-Security-Policy stricte (`script-src 'self'`, pas de
  script en ligne, pas de tiers), `X-Frame-Options: DENY` et `noindex`.

L'app ne parle qu'à `/hub/v1` sur la même origine, donc elle n'a pas besoin de CORS. Le
jeton de l'appareil est gardé dans le `localStorage` du navigateur pour cette origine ;
« Déconnecter » révoque l'appareil sur le serveur et efface le jeton et toutes les copies
des données.

Juste après l'appairage, l'app propose de créer la clé d'accès de ce navigateur, le verrou de
« Mes positions » dans Lieux : c'est le seul moment où l'on peut en créer une, et il faut
ouvrir l'app par un nom de domaine, pas une adresse IP
([location.md](location.md#vos-positions-dans-un-navigateur)).

Pour travailler sur l'app elle-même, voir [web/lineup/README.md](../../web/lineup/README.md).

## Ce que l'app demande au serveur

L'API du hub est décrite dans `docs/hub-api.md`. En plus, l'app lit une petite route :

`GET /hub/v1/about` (un jeton `app`) :

```json
{
  "assistant_name": "Sam",
  "languages": ["en", "fr"],
  "features": ["dev", "reminders", "handoffs", "sessions", "knowledge", "tasks", "guides", "meals", "requests", "followups", "sentinel", "autonomy", "chat"]
}
```

- `assistant_name` est le réglage `ASSISTANT_NAME`. Chaque phrase de l'app qui nomme
  l'assistant l'utilise (« Tâches de Sam », « Demander à Sam » ; "Sam's tasks", "Ask Sam"
  en anglais). L'app garde la dernière réponse sur l'appareil ; avant la première, elle
  dit « Assistant ».
- `languages` : les langues que parle le serveur, la sienne en premier (le réglage
  `LANGUAGE` qu'écrit l'installation). L'app parle la première, français, anglais,
  espagnol ou chinois simplifié (voir [Langue](#langue)).
- `features` : les parties du hub que ce serveur propose. Chacune, quand elle est absente,
  cache une partie de l'app : `dev` (pull requests, demandes de relecture, pipelines,
  tickets), `reminders`, `handoffs`, `sessions`, `knowledge`, `tasks` (les tâches de
  l'assistant), `guides` (programmes, recettes, guides), `meals`, `goals` (Activité : objectifs et semaine en un coup d'œil, depuis la ligne Sport et activité), `projects` (plans en étapes datées, en Perso et en Pro), `watches` (Veilles), `requests` (« Envoyer
  à… », « Demander à… »), `jobs` (une passation envoyée à une tâche de code), `followups`,
  `sentinel` et `autonomy` (les trois écrans de Réglages), `chat` (Discussion), et
  `main_channels` (Réglages › Discussion principale : les discussions où l'assistant écrit
  de lui-même et pose ses questions, `GET`/`PUT /main-channels`, affiché seulement avec au
  moins deux discussions configurées). Sans ce champ, toutes les parties s'affichent. Une fonction que l'utilisateur a éteinte dans
  Réglages › Fonctionnalités n'est pas listée non plus
  ([hub-api.md](../hub-api.md#25-optional-features)) : ses entrées dans la barre latérale,
  ses lignes dans Aujourd’hui, ses verbes dans la palette et ses résultats de recherche
  disparaissent, et un lien vers un de ses écrans dit qu'elle est éteinte, avec un bouton
  pour la rallumer quand le hub le permet. Un espace qui n'a plus aucune entrée (Pro sans
  `dev`, `reminders`, `handoffs` ni `sessions`, par exemple) quitte la barre latérale et le
  sélecteur Tout | Pro | Perso, et un espace mémorisé qui disparaît revient à Tout.
- Un serveur sans cette route répond `404` : l'app garde « Assistant » et affiche toutes
  les parties.

L'app utilise ces noms dans ses échanges avec le serveur, sans aucun nom d'assistant
dedans :

| Quoi | Chemin ou champ |
|---|---|
| Une demande à l'assistant (§9.5) | `POST /assistant/requests`, `GET /assistant/requests/{id}` |
| Une passation envoyée à l'assistant comme tâche de code (§6.2) | `POST /handoffs/{id}/assistant`, le champ `assistant_job` |
| Un repas estimé par l'assistant (§9.2) | `"by": "assistant"` |
| Les propres notes de l'assistant dans la carte des connaissances (§14) | `"root": "assistant"` |

Les pull requests Azure DevOps (`host: "ado"`, la source `ado`) ne s'affichent que si le
serveur les envoie : Azure DevOps est lu par un ordinateur qui y a accès, jamais par le
serveur.

## Langue

L'app parle français, anglais, espagnol et chinois simplifié, chaque écran dans les quatre :

1. la langue choisie sur l'appareil, dans Réglages › Cet appareil › Langue (Settings › This
   device › Language), gardée dans ce navigateur seulement ;
2. sinon la langue du hub, la première de `languages` dans `GET /about` : un hub installé
   en anglais montre l'anglais partout ;
3. avant que le hub ait répondu (l'écran d'appairage), ou s'il n'en parle aucune, la
   langue du navigateur, l'anglais quand ce n'est aucune des quatre.

Les dates, heures, nombres et listes suivent la langue et la région du navigateur
(« 26 nov. », "7:30 PM" en `en-US`, "19:30" en `en-GB`). Les libellés de Réglages ›
Fonctionnalités et de Discussion principale sont demandés dans la même langue
(`GET /features?lang=`, `GET /main-channels?lang=`). Ce que le hub et
l'utilisateur ont écrit (rappels, notes, sessions, recettes, réponses de l'assistant)
s'affiche tel quel.

## Discussion

`/lineup/chat` est la discussion avec l'assistant ([hub-api.md §20](../hub-api.md#20-chat)),
le fil que partagent l'iPhone et le Mac. La réponse arrive par le flux d'événements, lu
avec `fetch` pour que le jeton reste dans un en-tête ; quand le flux ne peut pas être
obtenu deux fois de suite, l'app interroge le serveur toutes les quelques secondes et le
dit. Les fichiers passent par le trombone, un collage ou un glisser-déposer (une photo par
le bouton appareil photo sur un téléphone) ; le micro enregistre sur un appui (Envoyer ou
la corbeille), ou tant qu'on le maintient, et envoie au relâchement, avec un chronomètre
et une forme d'onde ; un micro refusé, un navigateur qui ne sait pas enregistrer ou un hub
sans transcription ont chacun leur phrase. Ce qui attend l'accord de l'utilisateur est une
carte : une case par action, cochée par défaut, sauf si la demande a lu une page qui
s'adressait à un assistant (alors rien n'est coché, l'avertissement est en rouge, et Tout
accepter demande un second clic). Entrée envoie, Maj + Entrée passe à la ligne, Échap
arrête l'assistant, Ctrl Entrée dans une carte accepte la sélection, `/` va à la zone de
saisie. Un lien `hub://chat` n'a pas encore de chemin ici : les liens profonds de l'app
native ne le listent pas.

## Pas dans cette version

- Les langues autres que ces quatre : l'app passe à l'anglais. Le manifeste d'installation
  (la description de l'app et ses deux raccourcis) est en français seulement.
- Les liens profonds de l'app Apple (`hub://…`) ouvrent ici les mêmes chemins ; la
  vérification que les deux listent les mêmes types ne tourne que là où les sources de
  l'app Apple sont à côté de celles-ci.
