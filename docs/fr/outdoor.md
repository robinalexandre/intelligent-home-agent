---
source: docs/outdoor.md
source-sha256: 647654ceceab2cad9facc676b98addb9bf1073f867e111884784a673e92e8ad0
---

# Activités de plein air

| | |
|---|---|
| **Ce que ça fait** | Lit les prévisions comme chacune de vos activités en a besoin (le vent par spot, les vagues par plage, un créneau sec pour un tour à vélo ou une randonnée), lit le vent mesuré en ce moment près de vos spots, et vous prévient quand un bon créneau arrive. |
| **Ce qu'il vous faut** | L'emplacement de votre maison ; des spots pour les sports de vent et le surf. Aucun compte : Open-Meteo. Un identifiant gratuit pour les stations de Météo-France ; un canal de discussion ou `NTFY_URL` pour les alertes. |
| **Réglages** | `OUTDOOR_ACTIVITIES`, `WIND_SPOTS`, `SURF_SPOTS`, `LIVE_WIND_SOURCES`, `ACTIVITY_ALERTS`, en option `RIDEXP_ENABLED` ; l'élément `outdoor` de l'assistant de configuration. Tous les réglages : [settings.md](../settings.md#outdoor). |
| **Vérifier que ça marche** | `get_outdoor_forecast` (ou `get_wind_forecast`, `get_surf_forecast`) figure parmi les outils dans le journal de démarrage ; demandez « c'est un bon jour pour un tour à vélo ? ». |
| **Vérifié** | A tourné face aux vrais services : les prévisions (Open-Meteo), les balises (OpenWindMap) et les stations de Météo-France, ainsi que RideXP, dans une version antérieure de ce code. N'a pas tourné : le lecteur des bulletins d'aéroport, qui est nouveau ([plus bas](#ce-qui-na-pas-pu-être-vérifié)). |

L'agent sait ce que vous faites dehors et lit les prévisions comme cette activité en a
besoin : le vent par spot pour un sport de vent, les vagues par plage pour le surf, un
créneau sec et doux pour un tour à vélo, une course ou une randonnée. Rien ici ne suppose un
sport en particulier : tout suit les activités que vous listez. Les prévisions viennent
d'[Open-Meteo](https://open-meteo.com), dans le monde entier, sans compte ni clé.

## Activités

`OUTDOOR_ACTIVITIES` est une liste séparée par des virgules ; le script de configuration la
remplit à partir de texte libre (« je fais du vélo et je sors beaucoup » donne
`cycling,outdoors`).

| Activité | Jugée | Sur | Outil |
|---|---|---|---|
| surf (`surf`) | par plage (`SURF_SPOTS`) | une hauteur de vagues dans la fourchette de la plage, une période de 8 s ou plus, un vent qui ne souffle pas de la mer ; les heures de marée données | `get_surf_forecast` |
| wingfoil (`wingfoil`), kitesurf (`kitesurf`), planche à voile (`windsurf`), voile (`sailing`) | par spot (`WIND_SPOTS`) | un vent au moins égal au minimum du spot, venant d'une de ses directions ; les rafales données | `get_wind_forecast` |
| vélo (`cycling`), course à pied (`running`), randonnée (`hiking`), ski (`skiing`), escalade (`climbing`), golf (`golf`), sorties en plein air (`outdoors`) | à la maison ou dans un lieu nommé | les limites propres à l'activité pour la pluie, le vent, la température et la visibilité ; les UV et les chutes de neige quand elles comptent | `get_outdoor_forecast` |

Seules les heures de jour comptent. Un sport de vent sans spot se rabat sur la météo
générale. Les limites de chaque activité sont dans `activities.py` ; en ajouter une tient en
quelques lignes là-dedans (voir [AGENTS.md](../../AGENTS.md)).

## Spots

Un spot est à vous : un nom, son emplacement, et ce qui le fait marcher. En JSON, sur une
seule ligne dans `.env` :

```
WIND_SPOTS=[{"name":"North Beach","latitude":0.0,"longitude":0.0,"directions":["W","SW","NW"],"min_knots":13}]
SURF_SPOTS=[{"name":"South Bay","latitude":0.0,"longitude":0.0,"facing":"W","min_wave_m":0.5,"max_wave_m":2.5}]
```

- `directions` : les points cardinaux avec lesquels le spot marche (`N`, `NNE`, `NE`... 16
  points) ; vide ou absent, c'est toutes les directions. `min_knots` : le vent minimum qui vaut le déplacement (12 par défaut).
- `facing` : le point cardinal vers lequel regarde la plage, côté mer ; un vent qui vient de
  derrière est un vent de terre (offshore). `min_wave_m`, `max_wave_m` : les vagues que vous
  voulez.
- `active_from`, `active_until` (des dates, `2027-06-01`) : un spot dont vous n'êtes proche
  qu'une partie de l'année, ou à partir du jour où vous déménagez. En dehors de ces jours, il
  est laissé de côté pour « ça donne quoi ce week-end ? », et répond quand même si vous le
  nommez.
- Un spot se trouve par une partie de son nom (« la jetée » pour « La Jetée, North Beach »)
  quand un seul spot contient ces mots.

`WIND_MODEL` choisit le modèle d'Open-Meteo pour le vent : `best_match` marche partout, un
modèle régional peut être plus fin près d'une côte (`icon_seamless`, `gfs_seamless`,
`meteofrance_seamless`...).

**Les marées** sont une estimation tirée du modèle de niveau de la mer d'Open-Meteo, juste à
une demi-heure près environ : assez pour savoir si la marée monte pour une session, pas un
annuaire des marées d'un port. Aucun annuaire des marées n'est intégré : ils sont publiés
pays par pays, chacun avec ses propres conditions. Avec RideXP allumé (ci-dessous), un spot
proche d'un port que RideXP connaît reçoit l'annuaire de ce port.

## RideXP (en option)

[RideXP](https://ridexp.net) est un site de prévisions pour les sports nautiques. Son API
publique (sans compte ni clé) sert, pour chacun de ses spots, les prévisions heure par heure
de plusieurs modèles de météo et de vagues (AROME à 1 km, ARPEGE, ICON, GFS ; S-WW3,
MF-WAM...) et une série qui garde le meilleur pour chaque heure, ainsi que les annuaires des
marées des ports, avec hauteurs et coefficients. Éteint par défaut ; pour l'utiliser pour vos
spots de vent et de surf :

```
RIDEXP_ENABLED=true
WIND_SPOTS=[{"name":"North Beach","latitude":0.0,"longitude":0.0,"directions":["W"],"ridexp_id":"123456789"}]
```

- Chaque spot lit le spot RideXP le plus proche, ou celui de son `ridexp_id` (l'identifiant
  à la fin de l'adresse de la page du spot sur ridexp.net). Les spots de RideXP sont là où
  ses utilisateurs naviguent : vérifiez sur sa carte qu'il y en a un près du vôtre, et
  renseignez `ridexp_id` quand le plus proche n'est pas le bon. L'agent ne vérifie pas la
  distance.
- `get_wind_forecast` et `get_surf_forecast` donnent alors à chaque spot sa source : RideXP,
  ses modèles et la page du spot, ou Open-Meteo. Un spot de surf dit aussi d'où viennent ses
  marées : l'annuaire des marées du port, ou l'estimation du modèle.
- Open-Meteo prend le relais, spot par spot, chaque fois que RideXP ne répond pas, envoie
  quelque chose de bizarre, sert une prévision ancienne, ou n'a pas de vagues pour ce spot
  (un lac) : la prévision ne s'arrête jamais à cause de lui. Le lever et le coucher du soleil
  viennent toujours d'Open-Meteo.
- Les alertes d'activité lisent la même source que les outils.
- Ce qui sort : les coordonnées de chaque spot (pour trouver le spot le plus proche) ou son
  identifiant RideXP. Seuls des nombres, des points cardinaux, des noms de modèles et le nom
  du spot (raccourci, en texte brut) parviennent au modèle.

**Une maison qui bouge.** `HOME_LATITUDE` et `HOME_LONGITUDE` disent où est la maison. Quand
vous déménagez, ou passez une saison ailleurs, ajoutez les prochaines maisons plutôt que de
les modifier le jour même :

```
HOME_MOVES=[{"active_from":"2027-03-01","latitude":0.0,"longitude":0.0}]
```

La météo « à la maison », les activités à créneau météo et leurs alertes suivent à partir de
ce jour-là.

## Le vent mesuré maintenant

Une prévision dit ce qui devrait souffler ; un anémomètre dit ce qui souffle. Avec une source
définie, `get_live_wind` donne le vent moyen, les rafales et la direction mesurés près de
chaque spot (spots de vent et de surf ; près de la maison quand vous n'avez aucun spot), avec
la station, sa distance et l'heure du relevé. Rien n'est allumé par défaut :

```
LIVE_WIND_SOURCES=openwindmap,metar
LIVE_WIND_RADIUS_KM=20
```

| Source | Quoi | Couverture | Il faut |
|---|---|---|---|
| `openwindmap` | [OpenWindMap](https://www.openwindmap.org), les balises communautaires Pioupiou, en données ouvertes, un relevé toutes les quelques minutes | N'importe quel pays, mais seulement là où quelqu'un a installé une balise : dense en France et autour des Alpes, clairsemé ailleurs. Regardez la carte pour vos spots. | rien |
| `metar` | Les bulletins météo réguliers des aéroports, depuis [aviationweather.gov](https://aviationweather.gov/data/api/) | Le monde entier, partout où un aéroport ou un aérodrome publie ses bulletins. Un relevé toutes les 30 à 60 minutes, et l'aéroport peut être dans les terres. | rien |
| `meteofrance` | Les stations officielles de Météo-France, un relevé toutes les 6 minutes | La France seulement | `METEOFRANCE_APPLICATION_ID` : un compte gratuit sur [portail-api.meteofrance.fr](https://portail-api.meteofrance.fr), abonné aux paquets d'observations (DPPaquetObs) ; l'identifiant d'application est ce que le portail donne pour demander des jetons |

Chaque source donne sa station la plus proche avec un relevé récent dans un rayon de
`LIVE_WIND_RADIUS_KM` autour du spot (45 minutes d'âge au plus, 90 pour un aéroport). Une
source qui n'a rien près d'un spot le dit, et les autres répondent quand même. Seuls des
nombres, des points cardinaux et des identifiants de stations parviennent au modèle : le nom
d'une balise, écrit par son propriétaire, jamais.

Ce qui n'y est pas, et pourquoi :

- **Les sites qui ne montrent leurs relevés qu'à leurs abonnés** (c'est le cas de plusieurs
  sites nationaux de sports de vent). Ils couvrent un seul pays, demandent votre propre
  compte payant et une session de navigateur connectée, et leurs pages ne sont pas une
  interface que quelqu'un a promis de garder. Pas inclus.
- **Les autres services météo nationaux.** Beaucoup publient les observations de leurs
  stations (certains gratuitement avec une clé, d'autres pas du tout). Chacun représente une
  classe d'une centaine de lignes à côté de `MeteoFrance` dans `tools/live_wind.py`, nommée
  dans `LIVE_WIND_SOURCES` ; en attendant, les bulletins d'aéroport couvrent déjà tous les
  pays.

## Alertes

« Préviens-moi quand c'est bon pour le wingfoil à North Beach. » « Préviens-moi la veille
d'un créneau sec pour un tour à vélo. » Une alerte porte sur une activité, jugée exactement
comme son outil de prévision la juge :

- un sport de vent, à l'un de vos spots ou à n'importe lequel en saison : un créneau de jour
  avec assez de vent venant d'une bonne direction (vous pouvez donner à l'alerte son propre
  minimum en nœuds) ;
- le surf, à l'une de vos plages ou à n'importe laquelle : un créneau noté correct ou bon (ou
  bon seulement) ;
- toute autre activité, à la maison ou dans un lieu que vous nommez : un créneau qui reste
  dans les limites de l'activité.

C'est le code qui surveille, pas le modèle : toutes les heures, il lit les prévisions et,
quand un créneau d'au moins deux heures (`min_hours`) commence dans le délai de prévenance de
l'alerte, il envoie **un message par alerte et par bonne journée**, écrit par le code à
partir des chiffres :

```
🌬️ Wingfoil · North Beach, tomorrow 14:00–18:00: 16 kn W, gusts 22 kn. (alert n°1)
```

Quand rien ne convient, rien n'est envoyé. Rien n'est envoyé non plus pendant les heures
calmes (de 22 h à 8 h par défaut) ; un créneau trouvé la nuit est annoncé le matin. Une
alerte peut avoir ses propres heures (« seulement entre 8 h et 20 h ») : elle ne parle alors
que dans ces heures-là.

Pour un sport de vent, une alerte peut plutôt surveiller **le vent mesuré au spot** (« dis-moi
quand ça souffle vraiment à North Beach ») : il faut une source de vent mesuré (ci-dessus), le
vent est regardé toutes les dix minutes, et l'alerte parle une fois par jour au plus. Par
défaut, seul un vent venant d'une bonne direction du spot compte ; « de n'importe quelle
direction » lève cette condition.

**Où elles arrivent.** Dans vos discussions principales quand il y en a (WhatsApp, Telegram
ou l'app Lineup, [chat.md](chat.md)), sous forme de choix à toucher : 👍 Merci, 🔕 Plus
aujourd'hui (en pause jusqu'à demain) ou 🚫 Ne plus m'alerter (coupée pour de bon) ; le geste
agit tout de suite, sans tour de l'assistant. Sinon en push via ntfy (`NTFY_URL`), qui ne
prend pas de réponse. Sans l'un ni l'autre, il n'y a pas d'alertes, et l'agent n'en propose
pas.

**Les régler.**

- Demandez : « préviens-moi quand c'est bon pour surfer », « préviens-moi 48 heures avant une
  bonne journée pour randonner à Hilltown ». Après une demande qui a lu un mail ou une page
  web, l'alerte attend votre oui, comme toute écriture.
- Ou dans `.env` (le script de configuration pose la question quand une discussion ou un push
  est configuré) :

  ```
  ACTIVITY_ALERTS=wingfoil,cycling     # one alert per activity, at any spot / at home
  ACTIVITY_ALERTS_LEAD_HOURS=24        # how early you are told, at most (1 to 72)
  ACTIVITY_ALERTS_QUIET_START=22
  ACTIVITY_ALERTS_QUIET_END=8
  ```

  Une activité qui ne peut pas être jugée (le surf sans plage, un sport de vent sans spot)
  n'a pas d'alerte, et le journal dit pourquoi.

**En refuser une.** Dites-le, dans la discussion ou dans votre prochaine demande : « pas
aujourd'hui » met l'alerte en pause jusqu'à demain, « arrête les alertes surf » la coupe pour
de bon (une alerte venue de `.env` reste coupée elle aussi, jusqu'à ce que vous la
redemandiez). « Quelles alertes j'ai ? » les liste. Refuser une alerte marche dans n'importe
quelle demande ; en rétablir une attend votre oui après une lecture.

Les alertes sont gardées dans `DATA_DIR/activity-alerts.json`.

Une activité peu exigeante se déclenche souvent : `outdoors` se contente de n'importe quel
après-midi doux et sec, si bien que son alerte devient presque un message quotidien en été.
Préférez des alertes pour ce qui est rare là où vous vivez.

## Ce qui n'a pas pu être vérifié

Les tests rejouent des formes enregistrées des réponses de chaque service ; aucun d'eux
n'était joignable depuis l'endroit où ce code a été écrit. Open-Meteo est utilisé comme
avant. Les lecteurs d'OpenWindMap, de Météo-France et de RideXP ont tourné face aux vrais
services dans une version antérieure de ce code ; le lecteur des bulletins d'aéroport est
nouveau, écrit d'après ce que l'on sait de l'interface du service, et n'a pas encore
rencontré le vrai service : vérifiez-le lors de votre premier `get_live_wind`.
