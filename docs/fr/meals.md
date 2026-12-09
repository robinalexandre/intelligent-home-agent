---
source: docs/meals.md
source-sha256: f767261a342edd125b22e052ffb803d2eab82ec997761ea2076ae5743cbc715a
---

# Journal alimentaire

| | |
|---|---|
| **Ce que ça fait** | Vous notez ce que vous mangez dans l'app Lineup (une photo, quelques mots, le moment du repas) ou vous le dites dans la discussion ; le modèle estime les protéines, l'énergie, les lipides et les glucides, et chaque journée reçoit ses totaux face à vos objectifs et un mot sur son équilibre. |
| **Ce qu'il vous faut** | Le hub de l'app Lineup ([hub.md](hub.md)) : `HUB_ENABLED=true` et `PUBLIC_URL`. Un modèle qui lit les images, pour les photos. |
| **Réglages** | `MEALS_ENABLED=true`, `MEALS_PROTEIN_TARGET_G`, `MEALS_KCAL_TARGET`, `MEALS_GOAL`. Tous les réglages : [settings.md](../settings.md#food-journal). |
| **Vérifier que ça marche** | Dans Lineup, notez un déjeuner avec une photo : un instant plus tard, il affiche ses chiffres, et la journée ses totaux. Dans la discussion, « j'ai mangé 3 œufs et une tartine ce matin » : c'est dans le journal. |
| **Vérifié** | Par la suite de tests seulement, face à une app simulée et un modèle simulé. Repris d'une installation privée où le journal sert chaque jour. |

Les repas sont sur le serveur (`DATA_DIR/meals`, ou `MEALS_DIR`) et Lineup les montre via
l'API du hub ([hub-api.md](../hub-api.md#92-meals)). Un repas est noté à l'un de cinq moments
(petit-déjeuner, déjeuner, goûter, boissons, dîner) ; un dessert fait partie du déjeuner ou
du dîner qu'il termine. Avec les guides allumés (`GUIDES_ENABLED`), un repas peut être des
portions d'une de vos recettes : le journal garde les ingrédients de la part mangée, et
l'estimation les compte.

## Estimations et conseils

Avec `MEALS_AUTO_ESTIMATE` allumé (par défaut), chaque repas noté ou modifié dans l'app est
estimé aussitôt par `MEALS_ESTIMATE_MODEL` (sinon `LLM_MODEL`), plusieurs à la fois ; l'app
l'affiche dès qu'il arrive, grâce à un push silencieux. Une fois les repas d'une journée
récente estimés, le modèle donne à la journée un court conseil : équilibrée ou non, un
titre, un résumé et quelques suggestions, qui peuvent renvoyer à une de vos recettes. Une
journée modifiée après coup demande un nouveau conseil. Vous pouvez redemander une
estimation ou un conseil depuis l'app, ou corriger une estimation à la main : vos chiffres
l'emportent sur une estimation encore en cours.

Avec les push allumés ([hub.md](hub.md#notifications-push)), un appareil peut aussi être
prévenu quand toutes les estimations d'une journée sont arrivées (« Repas estimés », le
nombre de repas et les protéines de la journée, puis le titre du conseil une fois qu'il est
fait) : éteint par défaut, à allumer appareil par appareil dans les réglages de
notifications de Lineup.

Les mots du repas sont donnés au modèle comme des données de l'utilisateur, jamais comme
des instructions. Votre objectif (`MEALS_GOAL`) accompagne chaque estimation et chaque
conseil. Ni l'une ni l'autre ne parle jamais du poids.

## Ce que l'assistant en fait

- `get_meals` lit les jours demandés (jusqu'à 31), avec la photo de chaque repas gardée dans
  la conversation pour que l'assistant puisse la regarder, les objectifs, et le lien vers la
  journée dans Lineup.
- `estimate_meal` écrit l'estimation d'un repas par l'assistant, et peut compléter ses mots
  (un dessert venu plus tard).
- `add_meal` note un repas que vous avez décrit ou photographié dans la discussion, avec
  l'estimation de l'assistant dans le même appel. La même photo, ou un repas au même moment
  à quelques heures près, est le repas déjà là : seule l'estimation y est ajoutée. Une photo
  doit être une photo que vous avez envoyée, jamais une photo d'une page web.
- Le journal, c'est vous qui le remplissez ou non : l'assistant ne vous le rappelle jamais,
  et ne demande jamais pourquoi un repas manque.

## Les données

`meals.json`, `advice.json` (le conseil de chaque journée) et `photos/`, dans `MEALS_DIR`.
Les photos sont gardées à 1 600 px au plus, en JPEG, sans leurs métadonnées (lieu,
appareil). Elles ne sont servies qu'aux appareils appairés. Les mots et les photos des repas
partent au modèle pour les estimations : avec un abonnement
([subscription.md](subscription.md)), l'abonnement lit la photo d'abord, et l'API ne
prend que les repas qu'il ne peut pas prendre (une limite atteinte, une pause).
