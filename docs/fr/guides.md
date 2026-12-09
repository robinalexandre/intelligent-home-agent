---
source: docs/guides.md
source-sha256: b61755a9028d8d1cc192748b58f2fc49b7f11c1a222fe5769a5d21b7604689ca
---

# Guides : séances de sport, recettes et guides pas à pas

| | |
|---|---|
| **Ce que ça fait** | L'assistant écrit des programmes d'entraînement, des recettes et d'autres guides pas à pas que vous suivez dans l'app Lineup, avec des minuteurs ; vous y notez vos séances (ou vous les racontez dans la discussion), et il les relit pour faire progresser les suivantes. |
| **Ce qu'il vous faut** | Le hub de l'app Lineup ([hub.md](hub.md)) : `HUB_ENABLED=true` et `PUBLIC_URL`. |
| **Réglages** | `GUIDES_ENABLED=true`, `GUIDES_DIR`. Tous les réglages : [settings.md](../settings.md#guides). |
| **Vérifier que ça marche** | Demandez « écris-moi un circuit au poids du corps de 20 minutes, trois jours par semaine » : l'assistant répond avec un lien qui l'ouvre dans Lineup. Puis « j'ai fait la séance A ce matin à 7 h, tous les tours » : elle apparaît dans Sport, dans Lineup. |
| **Vérifié** | Par la suite de tests seulement, face à une app simulée. Repris d'une installation privée où les guides, les séances et les écrans de Lineup servent chaque jour. |

Les guides sont sur le serveur (`DATA_DIR/guides`, ou `GUIDES_DIR`) et Lineup les montre :
l'app native sur l'iPhone et le Mac, l'app web à `<PUBLIC_URL>/lineup/` ailleurs, toutes
deux via l'API du hub ([hub-api.md](../hub-api.md#9-guides-workouts-meals)). Les minuteurs
tournent sur chaque appareil ; le serveur n'en garde aucun.

## Les sortes de guides

- **Séance de sport** : des séances > des circuits > des exercices, avec des tours, des
  temps de repos en secondes et, pour chaque exercice, un nombre de répétitions ou une
  durée, une charge, des consignes et une image.
- **Recette** : un nombre de parts, des ingrédients cochés au fur et à mesure, puis les
  étapes une à une ; une étape qui dépend du temps a un minuteur, et plusieurs tournent en
  même temps quand vous cuisinez en grande quantité.
- **Guide** : tout autre guide pas à pas, présenté comme une recette.

Les recettes et les guides se modifient dans l'app ; un guide supprimé là-bas attend 30
jours dans une corbeille, d'où l'assistant peut le ressortir. Les images sont gardées sur le
serveur : un dessin de l'assistant, une photo de la banque d'exercices gratuite
(`EXERCISE_PHOTOS_ENABLED`), une photo que vous avez envoyée. Jamais une adresse web : l'app
n'affiche rien qui vienne d'ailleurs.

## L'historique des séances

Le jour et l'heure d'une séance sont ceux du téléphone quand il les envoie (son fuseau, son
jour et son heure), sinon ceux de son début lus dans `TIMEZONE`. Les séances sont notées par
le lecteur de séance de l'app, ajoutées après coup dans l'app, ou notées par l'assistant
depuis la discussion. Pour chaque exercice, l'app peut vous demander, tour par tour, quel
effort vous avez ressenti (RPE de 1 à 10), avec une courte note.

## Séances prévues

Sport liste les jours et heures où vous prévoyez de vous entraîner, par exemple tous les
mardis à 14 h et tous les vendredis à 7 h 30, dans le fuseau du téléphone. L'écran
Aujourd'hui de Lineup ne propose la prochaine séance de votre programme qu'autour de l'une
d'elles : de deux heures avant jusqu'à la fin de ce jour-là, ou jusqu'à ce qu'une séance
soit notée pour elle (une séance du matin laisse celle du soir à faire). Sans rien de prévu,
Aujourd'hui ne la propose jamais : vous lancez la séance depuis Sport quand vous voulez. Un
serveur plus ancien continue de la proposer chaque jour, comme avant.

## Ce que l'assistant en fait

- `save_guide` crée ou remplace un guide à partir de données structurées, et répond avec
  son lien dans Lineup. Après une demande qui a lu une page web, un mail ou un fichier que
  vous avez envoyé, l'enregistrement attend votre accord : ce qu'il garde apparaît dans
  l'app et revient plus tard à l'assistant.
- `list_guides` et `get_guide` trouvent un guide et le lisent en entier pour le modifier ;
  `restore_guide` ressort un guide supprimé dans l'app.
- `get_guide_history` lit les séances notées (tours, répétitions et charges faites, effort
  ressenti tour par tour, ressenti général, notes) avant d'écrire ou d'ajuster un
  programme : un tour facile appelle plus de charge ou de répétitions, un tour très dur
  moins, une note de douleur un exercice allégé ou remplacé.
- `add_workout_session` note une séance que vous avez racontée dans la discussion : le
  programme et la séance, le jour, l'heure de début, la durée, les tours faits de chaque
  circuit que vous nommez, et les répétitions, charges, efforts, ressenti et notes
  seulement tels que vous les avez dits. Une séance du même programme déjà là à moins de
  deux heures d'écart n'est pas ajoutée une seconde fois. Son lien ouvre la séance dans
  Lineup, où vous ajoutez votre ressenti.
- `get_workouts` compte ces séances avec les autres sports de la semaine, une séance que la
  montre a aussi enregistrée n'étant comptée qu'une fois ([health.md](health.md#séances-de-sport)).

## Les données

`guides.json`, `logs.json` (les 2 000 dernières séances), `schedule.json` (les séances
prévues), `trash.json` et `images/`, dans `GUIDES_DIR`. Rien ne quitte le serveur ; les images ne sont servies qu'aux appareils
appairés.
