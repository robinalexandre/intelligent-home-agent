---
source: docs/health.md
source-sha256: c7060c1e60a7de50f6f19e16543aeea03199f4418d3b3832b1ad6c229c463072
---

# Santé : pesées, activité, sommeil, séances de sport et autres mesures de Withings

| | |
|---|---|
| **Ce que ça fait** | Répond à « combien je pèse ? », « combien de pas aujourd'hui ? », « comment j'ai dormi ? », « quel sport j'ai fait cette semaine ? » et à leur évolution, d'après les appareils Withings. En lecture seule. |
| **Ce qu'il vous faut** | Un compte Withings avec une balance, une montre, un capteur de sommeil ou un tensiomètre, et une application gratuite sur developer.withings.com. |
| **Réglages** | `WITHINGS_CLIENT_ID`, `WITHINGS_CLIENT_SECRET`, `WITHINGS_REFRESH_TOKEN`, écrits par `scripts/withings_login.py` ; `WITHINGS_LOGIN_LINK` (éteint) pour un lien de connexion depuis le téléphone. L'élément `health` de l'assistant d'installation nomme le script et propose le lien quand l'agent a une adresse publique. |
| **Vérifier que ça marche** | `get_body_measurements`, `get_daily_activity` et `get_workouts` figurent parmi les outils du journal de démarrage (`withings_login` aussi quand le lien est allumé) ; demandez « combien je pèse ? » ou « quel sport j'ai fait cette semaine ? ». |
| **Vérifié** | Pas encore essayé sur le vrai service depuis ce dépôt : seulement la suite de tests, contre des services simulés. |

Avec un compte Withings connecté, l'assistant peut répondre à « combien je pèse ? »,
« combien j'ai perdu ce mois-ci ? », « combien de pas j'ai fait cette semaine ? » ou
« comment j'ai dormi cette nuit ? ». Il ne fait que lire ; il n'écrit jamais rien chez
Withings.

`get_body_measurements` donne :

- la dernière pesée, avec ce que la balance a mesuré : poids, taux et masse de graisse,
  masse maigre et masse musculaire, eau, masse osseuse, indice de graisse viscérale,
  fréquence cardiaque (ce que vous obtenez dépend de la balance) ;
- l'évolution de chacune sur les 7 et 30 derniers jours ;
- chaque pesée de la période demandée (30 jours par défaut, jusqu'à un an).

Une pesée que la balance n'a pas pu distinguer de celle d'une autre personne est laissée de
côté.

Trois autres outils lisent ce que mesurent les autres appareils, et seulement ce qu'ils
mesurent (un type qu'aucun appareil n'a relevé est laissé de côté, jamais une erreur) :

- `get_daily_activity` : aujourd'hui jusqu'ici (pas, distance, étages, calories actives, et
  l'heure de la dernière synchronisation de la montre), les totaux de la période, les
  moyennes par jour sur les 7 et 30 derniers jours complets, la tendance des pas, et chaque
  jour passé. Quand deux appareils comptent la même marche, le plus grand nombre est gardé,
  jamais la somme.
- `get_sleep` : la nuit dernière (coucher, réveil, temps de sommeil, temps
  d'endormissement, réveils, sommeil léger, profond et paradoxal, score, fréquence cardiaque
  et respiratoire, ronflements et apnées quand ils sont mesurés), et les moyennes sur 7 et
  30 jours. Seules les nuits enregistrées par une montre ou un capteur de sommeil Withings
  passent par l'API de Withings : les nuits que Health Mate importe d'Apple Health n'y
  passent pas.
- `get_health_measures` : fréquence cardiaque, tension artérielle, SpO2, température,
  VO2 max, intervalles de l'ECG, résultats de fibrillation auriculaire et âge vasculaire,
  chacun avec sa dernière valeur, ses moyennes sur 7 et 30 jours et sa fourchette ; plus
  les enregistrements d'ECG. Un résultat est donné tel que Withings l'énonce, jamais comme
  un diagnostic.

L'activité, le sommeil et les séances ont besoin de l'accès `user.activity`. Une connexion
faite avant l'arrivée de ces outils n'a que `user.metrics` : les outils le disent alors, et
refaire la connexion (`scripts/withings_login.py`, ou le
[lien depuis le téléphone](#reconnecter-depuis-le-téléphone)) l'ajoute.

Apple Santé, depuis l'app Lineup sur un iPhone ou un iPad, alimente les mêmes outils
([apple-health.md](apple-health.md)) : avec les deux connectés, rien n'est compté deux fois,
et sans compte Withings les outils répondent depuis Apple Santé seule.

Les autres marques ne sont pas lues. Un service qui propose un serveur MCP peut être ajouté
comme [connecteur](../connectors.md) à la place.

## Séances de sport

`get_workouts` donne les séances de sport de la semaine (ou des N derniers jours, jusqu'à
90) : des totaux par jour et par sport (séances, minutes, distance, calories, et vitesse
maximale et sauts quand une source les mesure), puis chaque séance avec son jour, son
heure de début, son sport, sa durée et les chiffres connus. Il lit chaque source
configurée et les réunit en une seule liste :

- **Withings** : les séances de Health Mate, y compris celles qu'il importe d'une autre app
  (Apple Health, par exemple), avec leurs calories, leur fréquence cardiaque moyenne et
  leur distance. Les noms de sport de Health Mate sont repris tels quels : un sport pour
  lequel il n'a pas de catégorie arrive sous un sport proche, ou comme `other`.
- **Les séances des guides**, avec `GUIDES_ENABLED` : les séances d'un programme
  d'entraînement chronométrées ou notées dans Lineup, ou racontées dans la discussion
  ([guides.md](guides.md)), comme `workout` avec le nom du programme.

Une séance que deux sources contiennent (un programme suivi dans Lineup pendant que la
montre l'enregistrait) est donnée une seule fois, quand elles se chevauchent sur plus de la
moitié de la plus courte : le sport et les chiffres de la première source restent (Withings
d'abord), l'autre complète ce qui manque (le nom du programme). Une séance que Health Mate
contient deux fois, la sienne et une copie importée, ne compte qu'une fois aussi. Quand une
source ne peut pas être lue, les autres répondent quand même et la réponse dit laquelle
manque. Sans aucune source, l'outil n'est pas là.

Une autre source (une app de sport avec une API) est une classe avec un `name`, une
`description` et `async sessions(since, until)` qui renvoie des `Workout`
(`tools/workouts.py`), ajoutée à la liste que `main.build_registry` donne à
`build_workout_tools`.

## La connecter

1. Sur [developer.withings.com](https://developer.withings.com), connectez-vous avec votre
   compte Withings et créez une application (*Public API integration*). Son URL de rappel
   est celle qu'affiche le script, `http://localhost:8585` sauf si vous passez `--port`.
2. Sur un ordinateur avec un navigateur :

   ```bash
   python scripts/withings_login.py
   ```

   Donnez-lui l'identifiant client et le secret de l'application, connectez-vous sur la page
   qu'il ouvre et acceptez la lecture de vos mesures et de votre activité. Il vérifie que les
   pesées peuvent être lues et écrit `WITHINGS_CLIENT_ID`, `WITHINGS_CLIENT_SECRET` et
   `WITHINGS_REFRESH_TOKEN` dans `withings-credentials.env`.
3. Ajoutez ces trois lignes au `.env` que lit l'agent, redémarrez l'agent, et supprimez le
   fichier.

Withings renouvelle le jeton de rafraîchissement à chaque usage. L'agent garde celui en
cours dans `DATA_DIR/withings.json` (le volume de données avec Docker) : la valeur dans
`.env` n'est donc que la première. Si ce fichier est perdu, relancez le script (ou utilisez
le lien ci-dessous). N'utilisez pas le même jeton depuis deux endroits.

Pour déconnecter, retirez les trois réglages, et révoquez l'accès dans l'app Withings
(Settings > Partner apps).

## Reconnecter depuis le téléphone

Quand la connexion doit être refaite (le jeton de rafraîchissement a été perdu, ou il lui
manque un accès), l'agent peut envoyer un lien au lieu que vous lanciez le script sur un
ordinateur :

1. Donnez à l'agent une adresse https publique (`PUBLIC_URL`,
   [étape 4 de l'installation](setup.md)).
2. Dans votre application sur developer.withings.com, ajoutez
   `<PUBLIC_URL>/v1/withings/callback` à ses URL de rappel, à côté de celle du script.
3. Mettez `WITHINGS_LOGIN_LINK=true` et redémarrez l'agent.

Demandez « reconnecte Withings » (ou l'assistant le propose quand un outil dit que la
connexion doit être refaite) : `withings_login` donne un lien vers la page de connexion de
Withings elle-même. Connectez-vous et acceptez ; Withings vous ramène vers l'agent, qui
prend le nouveau jeton et le garde dans `DATA_DIR/withings.json`. Chaque lien ne sert
qu'une fois, pendant 10 minutes, et seulement depuis une conversation, jamais depuis une
tâche programmée. La page répond à quiconque l'ouvre, mais seul l'état propre à un lien,
utilisé une fois, laisse passer un code ; le journal d'accès garde le chemin, pas le code.
Un nouveau `WITHINGS_REFRESH_TOKEN` écrit plus tard dans `.env` prend le pas sur celui
qu'a apporté le lien.

## Vie privée

- Les pesées, l'activité, le sommeil, les séances et les autres mesures ne sont dits que si
  vous les demandez. L'assistant a pour consigne de ne jamais en parler de lui-même, ni dans
  le point du matin ni dans le bilan du soir, et de donner quelques chiffres arrondis et la
  tendance plutôt que toute la liste. C'est une consigne donnée au modèle, pas une règle que
  le code peut imposer : sur une enceinte partagée, pensez à qui entend la réponse.
- Ce sont vos données, pas des données publiques : après les avoir lues, une recherche sur
  le web dans la même demande attend votre accord, pour qu'aucune requête ne puisse les
  faire sortir.
- Elles vont au modèle de langage que vous avez choisi, comme tout ce que lit l'agent. Avec
  un modèle hébergé, cela veut dire les serveurs du fournisseur ; un modèle local les garde
  à la maison.
- Avec le journal allumé (`JOURNAL_KEEP_DAYS`), la réponse à une telle question est gardée
  dans `DATA_DIR/journal` comme toute autre réponse.
