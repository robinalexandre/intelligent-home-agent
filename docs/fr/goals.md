---
source: docs/goals.md
source-sha256: b9ceb0ec54727f4cf67679570244f2f1938ba32aafc90a723b5b460e3da438ee
---

# Objectifs et activité

| | |
|---|---|
| **Ce que ça fait** | Vous fixez quelques objectifs à long terme (séances de sport, pas par jour, minutes actives, jours avec des repas notés, un poids ou une masse grasse à atteindre), chacun sur une semaine, un mois ou une année. La vue Activité montre la semaine d'un coup d'œil (séances, pas et minutes actives par jour) avec un anneau de progression par objectif ; l'assistant n'en parle dans le briefing que si un objectif est nettement en retard ou vient d'être atteint. |
| **Ce qu'il faut** | Le hub pour l'app Lineup ([hub.md](hub.md)) : `HUB_ENABLED=true` et `PUBLIC_URL`. Des données à mesurer : des séances de sport ([guides.md](guides.md) ou [health.md](health.md)), Withings pour les pas, les minutes actives et les mesures du corps, le journal alimentaire ([meals.md](meals.md)) pour les jours de repas. |
| **Réglages** | `GOALS_ENABLED=true`, `GOALS_DIR`. Tous : [settings.md](../settings.md#goals-and-activity). |
| **Vérifier que ça marche** | Dans Lineup, ouvrez Activité (Perso), ajoutez « 3 séances de sport par semaine » : l'anneau se remplit à mesure que des séances sont notées. Dans la discussion, « quels sont mes objectifs ? » les liste avec l'avancement de chacun. |
| **Vérifié** | La suite de tests seulement, face à des sources et une app simulées. |

Les objectifs vivent sur le serveur (`DATA_DIR/goals`, ou `GOALS_DIR`, dans `goals.json`) et
Lineup les montre par l'API du hub ([hub-api.md](../hub-api.md#30-goals-and-activity)). La
progression est calculée à la demande à partir de ce que le serveur lit déjà ; rien de
nouveau n'est connecté.

## Les objectifs

| Mesure | Compte | Demande |
|---|---|---|
| `sessions` | les séances de sport de la période, une séance vue par plusieurs sources comptée une fois | une séance notée (Lineup, la discussion) ou Withings |
| `steps` | la moyenne par jour des jours avec des données | Withings |
| `active_minutes` | le plus grand des minutes actives de la montre et des minutes de séances, par jour, additionnés | Withings ou des séances |
| `meal_days` | les jours avec au moins un repas noté | le journal alimentaire |
| `weight_kg`, `fat_percent` | une cible à atteindre, depuis la dernière mesure au moment où l'objectif a été fixé ; pas de période | Withings |

Une semaine commence le lundi, un mois et une année sont ceux du calendrier. Un objectif dont
la source n'est pas en place est `unknown` : pas d'anneau, et l'assistant ne dit jamais qu'il
est en retard. Un objectif de poids ou de masse grasse n'existe que si vous le fixez.

Les états : `done` (la cible est atteinte), `on_track`, `behind` (un compte sous 60 % du
rythme une fois 40 % de la période écoulée ; une moyenne par jour sous 70 % de la cible) et
`unknown`.

## L'allumer

Les objectifs sont en option, dans Fonctionnalités. Un serveur qui a déjà des données de sport
les allume une fois, et une seule : quand Withings est connecté, ou qu'une séance a été notée
ces 30 derniers jours. Sinon ils restent éteints jusqu'à ce que vous les allumiez.
`GOALS_ENABLED=true` dans `.env` les allume pour de bon ; un choix fait dans l'app n'est jamais
écrasé. Éteints, les routes répondent `404` et l'app cache la vue.

## Ce que fait l'assistant

- `get_goals` lit les objectifs avec leur progression, et avec `week` les jours de cette
  semaine. Son `to_mention` liste ceux qui valent d'être dits sans qu'on le demande : un en
  retard, ou tout juste atteint. Le briefing en dit une courte ligne, jamais quand il n'y en a
  pas, jamais d'un objectif `unknown`, et jamais d'un objectif de poids ou de masse grasse non
  atteint.
- `set_goal` et `delete_goal` n'écrivent que si vous le demandez, et attendent votre feu vert
  comme les autres écritures : le code montre d'abord l'objectif en mots ; une suppression
  demande aussi un message de vous.
