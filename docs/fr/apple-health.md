---
source: docs/apple-health.md
source-sha256: c58c2d2f40ff9671be58635afcc5e24739328b559b4657b3de3c7d14edb15b70
---

# Apple Santé

| | |
|---|---|
| **Ce que ça fait** | L'app Lineup sur un iPhone ou un iPad lit dans Apple Santé ce que vous autorisez (pas, séances, sommeil, fréquence cardiaque, fréquence cardiaque au repos, variabilité de la fréquence cardiaque, poids, énergie active) et l'envoie à ce serveur, en arrière-plan. L'assistant s'en sert dans chaque réponse et chaque bilan où cela aide : les outils de santé, les objectifs, le bilan du dimanche, le conseil du jour du journal alimentaire. |
| **Ce qu'il vous faut** | Le hub pour l'app Lineup ([hub.md](hub.md)) : `HUB_ENABLED=true`. Un iPhone ou un iPad avec l'app Lineup ; Santé n'existe ni sur le Mac ni sur le web. |
| **Réglages** | `APPLE_HEALTH_ENABLED=true`. Tous : [settings.md](../settings.md#apple-health). |
| **Vérifier que ça marche** | Dans l'app Lineup, Réglages > Santé, cochez Pas : un premier envoi part, et `GET /hub/v1/health` liste `steps` sous `held`. Dans le chat, « combien de pas aujourd'hui ? ». |
| **Vérifié** | La suite de tests seulement, contre une app simulée. Le côté HealthKit de l'app n'a pas été lancé sur un appareil depuis ce dépôt. |

## Ce qui reste où

- **Sur ce serveur seulement.** L'app envoie les échantillons au serveur avec lequel elle est
  jumelée et à rien d'autre : pas au relais de Lineup, pas à iCloud, pas à un fournisseur de
  modèle pour l'entraînement.
- **Opt-in, type par type, sur le téléphone.** L'app demande à iOS chaque type séparément et
  n'envoie que ceux cochés dans ses réglages Santé. Décochez un type, ou quittez Santé : l'app
  demande au serveur d'oublier ce qu'elle lui a envoyé (`DELETE /hub/v1/health`).
- **Gardé dans `HUB_DIR/apple-health.sqlite`** (mode 600, avec les autres bases du hub et dans
  sa sauvegarde). Seulement des chiffres : pas de nom d'appareil, pas d'app source, pas de lieu,
  pas de dossier médical. Aucune valeur n'est écrite dans le journal.
- **Rien à régler côté téléphone.** Un serveur qui active `APPLE_HEALTH_ENABLED` le dit à
  l'app dans `GET /about` ; une app qui n'y trouve pas `apple_health` n'affiche aucun réglage
  Santé. Une app plus ancienne marche avec ce serveur, et cette app avec un serveur plus ancien.

## La fusion avec Withings

Les deux peuvent être connectés ([health.md](health.md)). Rien n'est compté deux fois :
pas et énergie active, le plus grand chiffre du jour reste, jamais la somme ; séances, un seul
enregistrement quand deux se chevauchent de plus de moitié (Withings garde son sport et ses
chiffres, Apple Santé comble ce qui manque) ; poids, un poids Apple Santé à moins de 30 minutes
et 0,3 kg d'une pesée Withings est cette pesée ; sommeil, la nuit d'un tracker Withings l'emporte,
Apple Santé comble les jours sans ; fréquence cardiaque, au repos et VFC viennent d'Apple Santé
seule, sous leurs propres noms.

Sans Withings, les mêmes outils (`get_daily_activity`, `get_sleep`, `get_health_measures`,
`get_body_measurements`, `get_workouts`) répondent depuis Apple Santé seule. Les objectifs
([goals.md](goals.md)) mesurent pas et poids sur les deux, et le conseil du jour du journal
alimentaire ([meals.md](meals.md)) connaît les pas et les séances du jour. Un bilan programmé
comme celui du dimanche en profite en utilisant ces outils, sans changer la tâche.

Ce qu'envoie Apple Santé est aussi récent que le dernier envoi de l'app, qui part en arrière-plan
quand iOS la réveille : parfois des heures plus tard.

## L'API

[hub-api.md §32](../hub-api.md#32-apple-health) : `GET /health`, `POST /health/samples`,
`POST /health/deleted`, `DELETE /health`. Les échantillons portent l'UUID de HealthKit : un envoi
répété, ou depuis deux appareils, ne change rien.
