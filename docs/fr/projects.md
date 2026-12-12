---
source: docs/projects.md
source-sha256: 152d6cd8f675c7b221fde372e389083afee507a98c56d95b50bf9b31c72df22d
---

# Projets

| | |
|---|---|
| **Ce que ça fait** | Planifiez toute longue tâche dans Lineup : des vacances, un itinéraire, des hôtels, des activités, un déménagement. Vous dites à l'assistant ce que vous voulez ; il propose des étapes datées, vous les validez, et chaque étape validée devient un rappel. Quand une étape arrive, l'assistant vous aide (options, comparaisons, une liste de contrôle). Vos objectifs à long terme ([goals.md](goals.md)) apparaissent dans la même liste comme des projets mesurés. L'assistant ne réserve ni ne paie jamais rien : une réservation ou un paiement est une étape que vous faites vous-même. |
| **Ce qu'il faut** | Le hub pour l'app Lineup ([hub.md](hub.md)) : `HUB_ENABLED=true` et `PUBLIC_URL`. Un dépôt de notes ([tasks.md](tasks.md)) pour les rappels : sans lui vous pouvez proposer et lire des plans, mais une étape ne peut pas devenir un rappel. |
| **Réglages** | `PROJECTS_ENABLED=true`, `PROJECTS_DIR`. Tous : [settings.md](../settings.md#projects). |
| **Vérifier que ça marche** | Dans la discussion, « planifie une semaine à Lisbonne en mai » : l'assistant demande ce qu'il lui faut et propose des étapes sans créer de rappel. Dans Lineup, ouvrez Projets, relisez les étapes et validez : chacune apparaît dans Rappels à sa date. |
| **Vérifié** | La suite de tests seulement, face à un dépôt de notes et une app simulés. |

Les plans vivent sur le serveur (`DATA_DIR/projects`, ou `PROJECTS_DIR`, dans `projects.json`) ;
Lineup les lit par l'API du hub ([hub-api.md](../hub-api.md#33-projects)).

## Les types

- **Mesuré** : un objectif, comme dans [goals.md](goals.md). Il reste stocké comme un objectif,
  donc une ancienne app continue de le montrer sous Activité ; la liste des Projets le montre
  comme un projet de type `measured` et les routes des objectifs continuent de marcher. Il
  faut `GOALS_ENABLED`.
- **Plan** : un titre, de courtes notes et des étapes datées. Une étape a un jour (et
  éventuellement une heure), un titre et des détails. Elle est un `draft` jusqu'à votre
  validation, puis `validated` (un rappel existe), puis `done`.

## Ce que fait l'assistant

- `draft_project` écrit ou change un brouillon. Rien n'arrive dans vos rappels avant votre
  validation, dans l'app ou en disant oui dans la discussion (`validate_project_steps`
  attend votre feu vert comme toute écriture). Changer un plan remplace ses brouillons ; les
  étapes validées restent.
- Votre feu vert est lié à ce qu'on vous a montré. Dans la discussion, la confirmation liste
  chaque étape avec sa date, son titre et ses détails, en entier, avec le titre, les notes et l'espace du plan, et un
  lien vers le plan dans Lineup. Si une étape, ou le titre, les notes ou l'espace du plan (qui entrent dans chaque rappel), a été modifié ou ajouté ensuite, le feu vert
  est refusé et l'assistant redemande. Dans Lineup, la page du plan liste chaque brouillon en
  entier, permet de cocher ceux à valider, et envoie l'empreinte de ce qu'elle a affiché : une
  étape modifiée depuis est refusée de la même façon.
- `get_projects` liste les plans et, dans `due`, les étapes validées dont le jour est venu :
  l'assistant le dit et vous aide pour cette étape. `finish_project_step` la marque faite
  quand vous le dites ; le rappel reste à vous de le fermer dans Rappels.
- Il ne réserve, n'achète et ne paie jamais, et ne dit jamais l'avoir fait.

## Les rappels

Une étape validée est écrite comme un rappel dans le dépôt de notes, la même note que celle
de l'écran Rappels : le titre de l'étape, son jour, ses détails et les notes du plan,
regroupés sous le titre du plan. Un plan peut être marqué Pro ou Perso, et les rappels le
suivent.
