---
source: docs/updates.md
source-sha256: 6de1163cc0a0762c84f7dda267cf1be25ed70878627e5c68a2b218421b45ea47
---

# Mises à jour : votre serveur se met à jour, quand vous le dites

| | |
|---|---|
| **Ce que ça fait** | Quand une nouvelle version de Lineup sort, votre assistant vous dit dans votre discussion principale ce qui change, en quelques lignes simples dans votre langue, avec un bouton **Installer**. Une fois que vous l'avez touché, le serveur installe la version, vérifie que l'assistant répond, et revient à la version d'avant s'il ne répond pas ; puis il vous dit comment ça s'est passé. |
| **Ce qu'il faut** | Un serveur installé par `deploy/install.sh` ([install.md](install.md)) ou par le lien « Deploy on Hostinger ». Un serveur installé à la main ([setup.md](setup.md)) est seulement prévenu d'une nouvelle version, avec la façon de le mettre à jour. |
| **Réglages** | `SELF_UPDATE` (`ask`, `auto`, `never`), puis les Réglages de l'app. Tous : [settings.md](../settings.md#updates-of-the-server). |
| **Vérifier que ça marche** | Dans l'app web, Réglages › Mises à jour montre la version qui tourne et la dernière version trouvée. Quand une version sort, la proposition arrive dans votre discussion principale dans la journée, entre 9 h et 20 h. |
| **Vérifié** | Pas encore lancé sur un vrai serveur : seulement les tests, avec un GitHub simulé, un clone et une pile simulés (`deploy/self_update.py`) et une API Docker simulée (`deploy/updater.py`). La première vraie version après celle-ci est le premier vrai test. |

## Comment ça se passe

1. Une fois par jour, entre 9 h et 20 h dans votre fuseau horaire, l'assistant regarde les
   versions publiées du projet sur GitHub (la page publique des versions : ni compte, ni
   jeton). Il ne suit que les **versions publiées** : le projet regroupe ses changements
   dans une version de temps en temps, et un changement fusionné entre deux n'arrive jamais
   seul sur votre serveur.
2. Une version plus récente de la même version majeure (1.x pour un serveur en 1.3) est
   proposée **une seule fois**, dans chaque discussion principale : ce qui change en trois à
   six lignes, dans votre langue, et deux boutons, **Installer** et **Pas maintenant**. La
   première réponse, dans n'importe quelle discussion, compte. Pas maintenant est retenu :
   la question n'est pas reposée, et vous pouvez toujours l'installer depuis les Réglages
   de l'app.
3. Installer : le serveur l'installe. L'assistant s'absente quelques minutes, puis dit
   « C'est fait : je tourne maintenant avec Lineup 1.4.0 », ou qu'il est revenu à la version
   d'avant, et pourquoi. Rien de ce que vous gardez (discussions, mémoire, réglages,
   association de l'app) n'est touché.

Une nouvelle version majeure (2.0) ne s'installe jamais toute seule : elle sert à un
changement que votre installation doit suivre à la main, que sa version publiée explique.

## Demander, automatique ou jamais

Dans l'app web, **Réglages › Mises à jour** (aussi `PUT /hub/v1/updates`,
[hub-api.md §24](../hub-api.md#24-updates-of-the-server)) :

- **Demander à chaque fois** (par défaut, `SELF_UPDATE=ask`) : la proposition et ses
  boutons.
- **Automatique** (`auto`) : ce qui change est dit dans la discussion et la version
  s'installe aussitôt, entre 9 h et 20 h. Une version qui a dû être annulée n'est pas
  réessayée toute seule ; elle vous est proposée à la place.
- **Jamais** (`never`) : rien n'est cherché.

**Chercher une version maintenant** : le bouton « Chercher une mise à jour » des Réglages (et
`POST /hub/v1/updates/check`) regarde les versions publiées tout de suite, sans attendre la
recherche quotidienne, quel que soit le mode. Le serveur ne regarde qu'une fois toutes les 15
minutes : entre-temps, il redonne ce qu'il sait déjà. Rien n'est proposé dans les discussions
pour autant. Un serveur plus ancien n'a pas ce bouton : l'app lit alors l'état connu.

## Demander dans la discussion

Vous pouvez aussi le demander à votre assistant à tout moment : « quelle version tournes-tu ? »,
« es-tu à jour ? », « mets-toi à jour ». Il lit la version qu'il fait vraiment tourner (le code
qui vous répond, pas un réglage) et cherche tout de suite la dernière version publiée, avec ses
nouveautés (`server_version`). Si vous lui demandez de se mettre à jour, il propose d'installer
cette version (`install_server_update`) et attend votre feu vert, comme pour toute autre
action ; sur votre oui, il dépose la même demande que le bouton **Installer**, vous prévient
qu'il redémarre, et vous dit comment ça s'est passé une fois revenu. Il ne le lance jamais à
partir de quelque chose qu'il a lu, et un serveur mis à jour à la main reçoit seulement le lien
vers cette page. Quel que soit le mode ci-dessus, cela marche dès que le serveur sait installer
les mises à jour.

## Ce que fait le serveur

L'assistant lui-même n'installe rien : il n'a accès ni à Docker ni à la machine. Il laisse
une demande qui contient le numéro de la version et rien d'autre, que la partie du serveur
qui a les droits prend en charge :

- **Un serveur installé par `deploy/install.sh`** : le `lineup self-update` de root (lancé
  par `lineup-update.path` quand la demande apparaît) lit la demande comme hostile (un
  simple fichier de l'utilisateur de l'assistant, quelques octets, `v` et un numéro), vérifie
  lui-même le numéro sur la liste des versions publiées du projet, plus récent que celui qui
  tourne et de la même version majeure, trois essais par jour au plus. Il prend le tag de
  cette version dans `/opt/lineup`, la démarre avec ses images, et attend jusqu'à cinq
  minutes que l'assistant réponde en tant que cette version. Sinon, il reprend le commit
  d'avant et le redémarre. `sudo lineup update` fait la même chose à la main, avec la
  version la plus récente.
- **Le chemin Hostinger** : le warden vérifie la demande de la même façon, puis la confie à
  l'**updater**, un petit conteneur qui télécharge l'image de cette version et recrée
  l'assistant, le warden et les fichiers à partir d'elle, en gardant les anciens conteneurs
  de côté jusqu'à ce que l'assistant soit en bonne santé, et en les remettant s'il ne l'est
  pas. Plus bas : pourquoi il a le socket Docker.

Le résultat est écrit dans un fichier d'état que l'assistant lit après son redémarrage
(`/var/lib/lineup/update/status/update.json`, ou `update.json` à côté de ses réglages chez
Hostinger), et vous est dit une fois.

### Un serveur installé avant les mises à jour

Un serveur en 1.3.0 ou avant n'a encore rien de tout cela. Mettez-le à jour une fois à la
main :

- installé par `deploy/install.sh` : `sudo lineup update && sudo lineup start` (le
  démarrage installe les unités des mises à jour) ;
- chez Hostinger : dans Docker Manager, ouvrez le projet et redéployez-le depuis le lien
  « Deploy on Hostinger », pour que son fichier Compose ait l'updater.

Ensuite, il propose chaque version tout seul.

## Un overlay privé

Un serveur qui fait tourner Lineup avec ses propres fichiers Compose (un dépôt privé qui
construit l'agent depuis un commit figé de celui-ci, avec ses propres services à côté) n'a
pas de clone de ce dépôt à mettre sur un tag. Il peut pourtant prendre les versions de la même
façon : il lance la partie root (`deploy/self_update.py`) en **mode overlay**, avec une
commande à vous qui applique une version.

```sh
python3 deploy/self_update.py take --requests /var/lib/lineup/update/request \
  --status /var/lib/lineup/update/status --dir /path/to/overlay \
  --apply-command '/path/to/overlay/scripts/apply-release'
```

`--apply-command` (ou `LINEUP_APPLY_COMMAND` dans l'environnement de l'unité) est découpé
comme une ligne de shell, jamais passé à un shell. La demande de l'agent est lue et vérifiée
exactement comme plus haut. Ensuite, au lieu d'un checkout et de `lineup start` :

1. le tag de la version est résolu en son commit sur le dépôt public
   (`git ls-remote`, le commit pointé par le tag ; `--repo` en nomme un autre) ;
2. `<commande> <version> <commit>` s'exécute dans `--dir` et doit reconstruire et redémarrer
   tout ce qui vient de ce dépôt à ce commit, en sortant avec un code non nul s'il ne peut pas ;
3. la même vérification suit : l'agent dans `scripts/dc exec -T agent` (donc `--dir` a besoin
   d'un `scripts/dc` qui atteint le service `agent`) répond et dit qu'il est cette version ;
4. sinon, la commande se relance avec la version et le commit d'avant, et le résultat est
   `rolled_back` (ou `broken` si cela échoue aussi), écrit dans le même fichier d'état.

Ce qui tourne est gardé dans `current` (`<version> <commit>`, à root, lisible par tous) dans
le dossier d'état, `--state` (par défaut : le dossier au-dessus de `--status`), une fois une
version confirmée. Vos fichiers Compose peuvent le lire pour choisir le commit à construire ;
la commande peut aussi l'écrire avant de construire. C'est la seule base pour « plus récente
que celle qui tourne » et pour le retour en arrière, et l'agent n'est jamais interrogé (c'est le
côté qui n'est pas de confiance) : vous l'écrivez une fois, en root, avec la version et le
commit que vous faites tourner (`echo '1.5.4 <commit>' > /var/lib/lineup/update/current`).
Absent ou invalide, toute demande est refusée (`failed`, raison `refused`). Il reste sur la
dernière version qui marchait quand une mise à jour est annulée ou cassée.

L'agent a besoin des deux mêmes choses que sur un serveur installé par `deploy/install.sh` :
le dossier des demandes (qu'il peut écrire) et celui de l'état (en lecture seule), montés
comme dans `compose/deploy.yml`, avec `SELF_UPDATE_REQUESTS` et `SELF_UPDATE_STATUS`.
Installez `deploy/lineup-update.path` tel quel, et `deploy/lineup-update.service` avec son
`ExecStart` réglé sur la commande ci-dessus (sous `Environment=LINEUP_APPLY_COMMAND=...` si
vous préférez).

## Le chemin Hostinger : pourquoi l'updater a le socket Docker

Le Docker Manager d'Hostinger lance un fichier Compose et rien d'autre, et aucun élément
de Lineup n'y changeait jusqu'ici un conteneur (les services optionnels s'allument et
s'éteignent sans cela, [la conception](../design/one-click-deploy.md#optional-services-without-the-docker-socket)).
Une mise à jour doit télécharger une nouvelle image et recréer des conteneurs, ce que seul
Docker sait faire. Deux façons ont été pesées :

1. **L'API d'Hostinger**, avec un jeton que vous colleriez à l'installation. Son Docker
   Manager a `POST /api/vps/v1/virtual-machines/{id}/docker/{project}/update`, qui met à
   jour un projet en téléchargeant les dernières images et en recréant les conteneurs, et
   `POST /api/vps/v1/virtual-machines/{id}/docker`, qui remplace un projet à partir de son
   fichier Compose et de son environnement ([référence de l'API Hostinger](https://developers.hostinger.com/),
   OpenAPI sur `https://developers.hostinger.com/openapi/openapi.json`, lue le 2026-12-08).
   Mais un jeton de l'API Hostinger a les mêmes droits que son propriétaire : il ne peut pas
   être limité à un serveur ni à Docker. Gardé sur le serveur, il laisserait qui prendrait
   le serveur gérer tout votre compte Hostinger (autres serveurs, domaines, facturation).
   « Update » ne fait aussi que télécharger les images les plus récentes : il ne peut ni
   installer une version choisie, ni revenir à celle d'avant.
2. **Un conteneur updater avec le socket Docker** (retenu). Le socket donne root sur le
   serveur : ce conteneur est donc le plus puissant, et `deploy/hostinger.yml` le dit
   clairement. Ce qui le limite aux mises à jour :
   - aucun réseau (`network_mode: none`) : rien ne peut l'atteindre, et il n'atteint que le
     socket ;
   - une seule entrée : un fichier de root, écrit par le warden après ses propres
     vérifications, qui contient `v` et un numéro ;
   - chaque appel à Docker est vérifié sur une courte liste dans `deploy/updater.py` :
     télécharger `ghcr.io/robinalexandre/lineup` et `ghcr.io/robinalexandre/lineup-kb` au tag
     d'une version et rien d'autre ; lire les conteneurs de ce projet ; arrêter, renommer,
     créer, démarrer et supprimer les conteneurs de quatre services (`files`, `warden`,
     `agent` depuis la première image, `kb` depuis la seconde), chacun créé seulement à partir
     de sa propre image à ce tag, jamais privilégiés, jamais avec le socket ; étiqueter les
     images avec leur version majeure. Pas d'exec, pas de build, pas de volume, pas d'autre image, pas
     d'autre projet ; les tests figent la liste ;
   - en lecture seule, toutes les capacités retirées, `no-new-privileges`.

| Qui est hostile | Ce qu'il peut faire | Ce qu'il ne peut pas faire |
|---|---|---|
| L'assistant, piraté | Demander une version publiée plus récente de sa version majeure, trois fois par jour ; ne rien demander | Demander une autre image, une version plus ancienne, une commande, un chemin ; atteindre l'updater |
| Le warden, piraté | Donner un numéro de version à l'updater | Lui donner autre chose que `v` et un numéro ; atteindre Docker |
| Une version défaillante | Échouer à sa vérification : les anciens conteneurs reviennent | Rester : elle doit être en bonne santé dans les cinq minutes |
| L'updater, piraté | Tout ce que root peut faire sur le serveur : c'est pourquoi son entrée et ses appels sont si étroits | Être atteint : il n'a ni réseau ni port |

L'updater lui-même n'est pas recréé par une mise à jour : il change quand le projet est
redéployé depuis Docker Manager.

## Les notes de version

Chaque version porte ses notes dans `release-notes/<version>.json` : trois à six lignes
courtes pour les personnes qui utilisent Lineup, en anglais, français, espagnol et chinois
simplifié. Un tag sans elles, ou avec des mots de développeur, est refusé avant que ses
images soient publiées ([compat.md](../compat.md#making-a-release)). L'assistant montre les
lignes dans votre langue, sinon en anglais.
