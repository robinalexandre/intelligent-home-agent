---
source: docs/install.md
source-sha256: 4c073f4f9465cd987a3b09ef2f9a052a9e28771a3b727892095cfa21350afd00
---

# Installer sur un serveur, en une commande

Pour un nouveau serveur loué chez un hébergeur, ou tout ordinateur sous Debian ou Ubuntu :
une commande, ou un bloc collé à la création du serveur, installe Docker et Lineup, ouvre
une page d'installation dans votre navigateur pour les questions, et démarre Lineup à
chaque démarrage. Les questions sont celles de [setup.md](setup.md) ; tout ce que cela
fait peut se faire à la main à partir de là.

## Ce qu'il vous faut

- Un serveur sous **Ubuntu 24.04 ou 22.04, ou Debian 12**, et son accès root (ou un
  utilisateur avec `sudo`). N'importe quel hébergeur convient : Hetzner, DigitalOcean,
  Hostinger, OVHcloud, Scaleway, Linode, ou un ordinateur à la maison.
- **La mémoire et le disque selon ce que vous voulez lui faire faire** :
  [quelle taille de serveur](#quelle-taille-de-serveur), ci-dessous. Avec moins de 3,5 Go
  de mémoire et sans swap, l'installation ajoute un fichier de swap de 2 Go. Rien n'est
  construit sur le serveur : les images de Lineup sont téléchargées, toutes prêtes.
- **Les ports 80 et 443** ouverts vers le serveur (dans le pare-feu de l'hébergeur, si
  vous en utilisez un), pour son certificat HTTPS et la page ; et le 22 pour SSH. Un
  serveur à la maison n'en a besoin d'aucun : [un serveur à la maison](#un-serveur-à-la-maison).
- Une clé d'API pour le modèle que vous choisissez (étape 2 de
  [setup.md](setup.md#2-le-modèle)), ou le jeton de votre abonnement Claude, ou un modèle
  local.

## Quelle taille de serveur

Choisissez la taille selon ce que vous voulez que Lineup fasse ; vous pourrez passer à une
offre plus grande ensuite, les données restent. Mesuré sur un serveur avec tout activé, au
repos : l'agent environ 1,2 Go de mémoire, la base de connaissances environ 0,85 Go, le
navigateur distant environ 1 Go, le pont WhatsApp 0,3 à 0,5 Go, l'agent de code environ
2,2 Go ; quelque 6 Go utilisés en tout.

| Ce que vous voulez | Mémoire | Processeurs | Disque | Chez Hostinger |
|---|---|---|---|---|
| **L'essentiel** : discussion, mails, agenda, mémoire, vos notes (la base de connaissances), rêves ; l'IA par clé d'API ou votre abonnement Claude | 4 Go | 1 à 2 vCPU | 20 Go | KVM 1 |
| **Complet** (conseillé) : l'essentiel, plus WhatsApp, le navigateur distant, plusieurs boîtes mail | 8 Go | 2 vCPU | 40 Go | KVM 2 |
| **Avec l'agent de code** : des tâches de code sur vos dépôts, en plus de tout le reste | 16 Go | 4 vCPU | 80 Go | KVM 4 |

- **Le disque** : l'image de l'agent prend environ 0,8 Go sur le disque (0,3 Go à
  télécharger), Claude Code pour l'abonnement Claude compris. Le navigateur distant et le
  pont WhatsApp font environ 1 Go chacun à télécharger, davantage une fois décompressés ;
  l'agent de code garde des copies de vos dépôts et un cache de 5 Go au plus
  (`CODER_CACHE_MAX_GB`). Laissez de la place pour ce que l'agent garde (mails, documents,
  mémoire) et pour les mises à jour du système.
- **Une IA locale (Ollama)** n'est pas conseillée sur un serveur loué : sans carte
  graphique, un modèle répond lentement, et il lui faut 16 Go de mémoire ou plus en plus du
  reste. Une clé d'API ou votre abonnement Claude répondent plus vite pour moins cher.
- Les offres de Hostinger ([sa page VPS](https://www.hostinger.com/fr/vps), vérifiée le
  2026-12-08) : KVM 1, c'est 1 vCPU, 4 Go, 50 Go de disque ; KVM 2, 2 vCPU, 8 Go, 100 Go ;
  KVM 4, 4 vCPU, 16 Go, 200 Go. N'importe quel hébergeur convient avec les mêmes chiffres.

## Avec un terminal

Connectez-vous au serveur (`ssh root@<son adresse>`, ou la console web de l'hébergeur) et
lancez :

```bash
curl -fsSL https://raw.githubusercontent.com/robinalexandre/lineup/main/deploy/install.sh | sudo sh
```

Il installe ce qui manque, puis ouvre la page d'installation et dit où, avec son code :

```
lineup: installing Docker, from Docker's own script (get.docker.com)
lineup: fetching the code (main) into /opt/lineup
lineup: installed. One step is left, the questions: a name, the AI model, where you live, how
lineup: you talk to it. They write /opt/lineup/.env, readable by root only.
lineup: the setup page is open for an hour:  https://203.0.113.5/setup
lineup: its setup code (typed on the page; also in  sudo lineup setup-code):  7KQ4M-XH2PT-9WRCA
lineup: the browser may say the connection failed for a minute or two, while the address
lineup: gets its certificate: reload then.
lineup: or answer them in this terminal instead:  sudo lineup setup --terminal
```

Vous préférez lire le script avant de le lancer ? Téléchargez-le, lisez-le, puis lancez-le :

```bash
curl -fsSLO https://raw.githubusercontent.com/robinalexandre/lineup/main/deploy/install.sh
less install.sh
sudo sh install.sh
```

## Sans terminal : une cloud config

La plupart des hébergeurs acceptent une *cloud config* (aussi appelée *user data* ou
*cloud-init*) à la création d'un serveur : Hetzner appelle le champ **Cloud config**,
DigitalOcean **User data**. Collez-y tout
[deploy/cloud-init.yaml](../../deploy/cloud-init.yaml) :

```yaml
#cloud-config
write_files:
  - path: /etc/lineup/install.env
    permissions: "0644"
    content: |
      # LINEUP_REF=main
runcmd:
  - [sh, -c, "curl -fsSL https://raw.githubusercontent.com/robinalexandre/lineup/main/deploy/install.sh | sh"]
```

Le serveur installe tout seul tout ce qu'il faut en quelques minutes après son premier
démarrage (son journal : `/var/log/cloud-init-output.log`), puis ouvre sa page
d'installation. Son code est sur la console du serveur (le panneau de l'hébergeur a une
vue console), ou avec `sudo lineup setup-code`.

La cloud config ne contient aucun secret, et ne doit pas en contenir : tout ce qui tourne
sur le serveur peut la relire, et l'hébergeur la garde. Elle peut contenir
`LINEUP_SETUP_HASH`, l'empreinte SHA-256 d'un secret d'installation créé dans votre
navigateur : inutile à qui la lit. Le navigateur qui l'a créé ouvre alors
`https://<le serveur>/setup#<le secret>` et vous ne tapez rien ; ce qui suit `#` n'est
jamais envoyé à un serveur, et la page le retire de la barre d'adresse.

## En un clic chez Hostinger

Le bouton **Déployer chez Hostinger** du site du projet crée un VPS dans votre propre compte
Hostinger et lance [deploy/hostinger.yml](../../deploy/hostinger.yml) avec le Docker
Manager de Hostinger. Le bouton est le lien de Hostinger lui-même
([son format](https://www.hostinger.com/support/deploy-on-hostinger-button)) :
`https://www.hostinger.com/docker-hosting?compose_url=<le fichier Compose>&REFERRALCODE=<code>` ;
le site ne l'affiche qu'avec le code de parrainage du projet, et le dit juste dessous.

Le Docker Manager lance ce seul fichier Compose et rien d'autre : pas de script
d'installation, pas de systemd, pas de commande `lineup`. Chaque partie du parcours
ci-dessus y est un conteneur, avec les mêmes règles :

- **Le code d'installation** est dans le journal du conteneur `setup` (Docker Manager, le
  projet, ses journaux), que seul votre compte Hostinger voit. Ce parcours n'a pas de
  secret créé dans le navigateur : le lien ne porte pas de cloud config.
- **Fermée ?** Après une heure sans usage, redémarrez le conteneur `setup` depuis le Docker
  Manager : un nouveau code est dans son journal. Une fois vos réponses prises, un
  redémarrage n'ouvre plus rien.
- **La part de root** est le conteneur `warden` : root à l'intérieur, sans les capacités
  dangereuses, sans aucun chemin de la machine ni socket Docker. Comme sur un serveur, il lit
  ce que la page écrit comme hostile, prend vos réponses une fois, écrit les réglages de
  l'agent avec un jeton d'API qu'il crée, crée les codes d'association (pendant 30 minutes,
  dix au plus), puis ferme l'installation pour de bon. La page tourne sous un utilisateur à
  elle et ne voit jamais les réglages de l'agent. Le `warden` reste ensuite, pour les
  services en option (ci-dessous).
- **HTTPS** par Caddy, pour l'adresse IP du serveur, comme ci-dessus.
- **La base de connaissances** est le conteneur `kb`, toujours allumé, depuis son image
  publiée (`ghcr.io/robinalexandre/lineup-kb`) : vos notes gardées sur le serveur
  ([knowledge.md](knowledge.md)), environ 0,6 Go de mémoire au repos. « Synchroniser avec
  un dépôt Git » n'est pas proposé sur la page ici : réglez plutôt `KB_REPO` et
  `KB_GITHUB_TOKEN` dans l'environnement du projet de Docker Manager.
- **Mises à jour** : les images sont la dernière version publiée de la version majeure
  (`:1`). Une nouvelle version vous est proposée dans la discussion ; une fois que vous dites
  oui, le conteneur `updater`, le seul qui a le socket Docker, l'installe et revient en
  arrière si l'agent ne répond pas
  ([updates.md](updates.md#le-chemin-hostinger--pourquoi-lupdater-a-le-socket-docker)).

### WhatsApp et le navigateur à distance

Les deux sont dans le fichier Compose : le Docker Manager les télécharge et les crée avec le
reste, et les deux attendent, au repos, que vous les allumiez : sur la page d'installation
(WhatsApp dans *Où lui parler*, le navigateur à distance dans *Le web*), ou plus tard dans
l'app, **Réglages › Fonctionnalités**. Coupés là, ils s'arrêtent en quelques secondes ;
rallumés, ils reviennent avec ce qu'ils gardaient (le numéro lié, les sites où vous êtes
connecté). Pas de terminal, rien à modifier.

- **WhatsApp** : une fois allumé, le même écran de Lineup sur le web montre un code QR ;
  scannez-le depuis WhatsApp › Appareils connectés sur votre téléphone. L'assistant vous
  écrit alors dans votre discussion « Message à vous-même » ([chat.md](chat.md#whatsapp)
  dit ce que cela implique pour votre compte).
- **Le navigateur à distance** : **Ouvrir le navigateur**, dans le même écran, ouvre sa
  page, à l'adresse de votre serveur sur le port 8443, par un lien qui ne sert qu'une fois,
  dans les dix minutes, pour le navigateur qui l'ouvre (douze heures, puis redemandez).
  Quand un site vous demande de vous connecter, l'assistant vous dit de l'ouvrir de là :
  il n'envoie jamais de lien dans la discussion, pour que rien de ce qu'il lit ne puisse
  lui en faire donner un.
  Personne d'autre n'atteint la page : elle n'a pas de mot de passe à elle, l'agent est
  sa porte.
- **Comment ça marche** : chacun de ces conteneurs démarre sur une petite barrière qui ne
  fait rien (un shell et `sleep`, moins de 3 Mo de mémoire) jusqu'à ce que le `warden`
  pose une marque dans le volume propre à ce conteneur ; il lance alors le programme pour
  lequel l'image est faite, et l'arrête quand la marque disparaît. L'app le demande au
  `warden` par un fichier ; le `warden` n'accepte que « on » ou « off » pour ces deux noms,
  crée lui-même leurs secrets, écrit les réglages de l'agent, et l'agent redémarre de
  lui-même avec eux. Aucun conteneur n'obtient le socket Docker
  ([la conception](../design/one-click-deploy.md#optional-services-without-the-docker-socket)).
- **Ce que ça coûte** : environ 2,3 Go de plus à télécharger au premier déploiement (la
  passerelle WhatsApp 1,1 Go, Chrome 1,1 Go, son proxy 0,08 Go ; tout l'ensemble environ
  2,7 Go), quelque 5 Go de plus sur le disque, que vous vous en serviez ou non. Allumé,
  WhatsApp prend 0,4 à 0,6 Go de mémoire et le navigateur environ 0,7 Go : l'essentiel
  tient sur un serveur de 4 Go (KVM 1) avec les deux allumés, pour un usage léger ; avec
  beaucoup de sites ou un WhatsApp chargé, prenez 8 Go.
- **Sur un serveur ARM** (ceux de Hostinger sont en amd64), mettez
  `WAHA_IMAGE=devlikeapro/waha:arm` et `BROWSER_IMAGE=lscr.io/linuxserver/chromium:latest`
  dans l'environnement du projet du Docker Manager.
- **Pas encore dans ce parcours** : la base de connaissances et l'agent de code (leurs
  images se construisent depuis les sources, aucune n'est publiée), Tailscale (il faut
  taper une clé quelque part), les espaces de stockage (leurs connexions se font dans un
  terminal), votre propre moteur de recherche. Il leur faut pour l'instant un serveur
  installé par `install.sh`.

Ce qui change par rapport à un serveur installé par `install.sh` :

- **Tous les modèles sauf Ollama.** Une clé d'API, tout serveur compatible OpenAI, ou votre
  **abonnement Claude** : l'image publiée contient Claude Code, et la page demande le jeton
  de `claude setup-token` exactement comme sur un serveur installé ci-dessus (la même
  vérification, gardé seulement dans le fichier de réglages de l'agent, jamais affiché ni
  journalisé). Ollama n'est pas proposé : rien d'autre ne tourne à côté de l'image, et un
  petit serveur sans carte graphique ne ferait de toute façon pas bien tourner un modèle
  ([quelle taille de serveur](#quelle-taille-de-serveur)).
- **Le fichier de réglages** est en `root:10001` mode 640 (l'agent tourne en 10001 et le
  lit, en lecture seule), là où un serveur installé ci-dessus l'a en mode 600 pour root
  seul.
- **La page s'arrête d'elle-même.** À la fin de l'installation, le `warden` cesse de lire ce
  que la page écrit et vide son dossier, mais il ne peut pas supprimer son conteneur (il
  faudrait le socket Docker, que rien n'obtient ici). Une page prise en main pourrait
  continuer de répondre à `/setup` ; elle ne détiendrait aucun secret et rien ne lirait ce
  qu'elle écrit. Arrêtez le conteneur `setup` dans le Docker Manager pour en être sûr.
- **Les mises à jour et les réglages** passent par le Docker Manager : une version d'image
  plus récente dans le fichier Compose, les journaux des conteneurs pour voir ce qui se
  passe. WhatsApp et le navigateur à distance s'allument depuis l'app (ci-dessus) ; les
  autres fonctions ajoutées plus tard demandent le fichier de réglages du volume
  `agent_config`, modifié depuis le terminal dans le navigateur de Hostinger.
- **Il faut l'image publiée** `ghcr.io/robinalexandre/lineup:1`, dès la première version
  (1.0.0) ; le navigateur à distance demande une version qui a ses fichiers et son pilote
  dans l'image (celle d'après le 2026-12-08) : avec une plus ancienne, l'app ne le propose
  pas.

**Testé le 2026-12-08** sans Hostinger : le même fichier lancé par `docker compose up` sur
un Ubuntu 24.04 tout neuf avec Docker seulement, l'image construite sur place sous son nom
publié, Pebble à la place de Let's Encrypt (une ligne ajoutée aux règles de Caddy pour lui
faire confiance). Le code n'est apparu que dans le journal de `setup`, un certificat pour
l'adresse IP est venu, un redémarrage a donné un nouveau code, Chromium a passé chaque
étape (la page ne proposait ni l'abonnement ni Ollama), l'agent a démarré avec le jeton
créé par le `warden` (`.env` en `root:10001` 640), et **J'ai fini** a laissé `/setup`
répondre 404 avec le volume de la page vide ; après un redémarrage, l'agent a répondu et
les conteneurs d'installation sont restés arrêtés. Pas fait : le Docker Manager de
Hostinger lui-même.

**WhatsApp et le navigateur à distance dans ce parcours, 2026-12-08**, dans une VM Ubuntu
24.04 toute neuve (arm64, 4 Go) avec Docker seulement, le fichier lancé par
`docker compose up` (les images ARM réglées comme ci-dessus, l'image de l'agent construite
sur place sous son nom publié) : chaque conteneur en option attendait à sa barrière (0,6 à
2,6 Mo chacun) ; WhatsApp et le navigateur choisis sur la page d'installation (par son API,
comme la page l'envoie) ont démarré avec l'agent, WAHA répondant au lien de l'app par un
vrai code QR et la page de Chromium servie seulement à un navigateur venu par un lien de la
porte (401 sans lui, avec un cookie forgé, ou avec le même lien deux fois) ; chacun coupé
puis rallumé par `PUT /hub/v1/features/…` s'est arrêté ou a démarré en quelques secondes,
l'agent redémarrant de lui-même ; après un redémarrage de la machine, les deux sont restés
comme ils étaient. Le `warden` n'avait ni socket ni chemin de la machine (`CapEff` 0xb,
racine en lecture seule) et a refusé toute autre demande (un autre nom, un lien, un
dossier, « on; reboot »), `.env` inchangé. Pas fait : le Docker Manager de Hostinger,
amd64 (Google Chrome, `devlikeapro/waha:latest`), le port 8443 de Caddy avec un vrai
certificat (pas d'adresse publique dans la VM), un téléphone qui scanne le code.

**L'abonnement dans ce parcours, 2026-12-08** : l'image construite avec Claude Code pour
arm64 (0,8 Go, 0,3 Go compressée) a démarré l'agent depuis un fichier de réglages en lecture
seule avec `ENGINE=subscription` et affiché `engine: Claude subscription (...)` ; les
réponses de la page passant par le `warden` jusqu'aux réglages de l'agent, le jeton dans
aucun journal ni aucun autre fichier, par `tests/test_hostinger.py`. Pas fait : un vrai
abonnement Claude qui répond dans ce parcours, amd64.

## La page d'installation

À `https://<l'adresse du serveur>/setup`, en français, anglais, espagnol ou chinois simplifié
(la langue du navigateur), sur téléphone ou ordinateur :

1. **Vous** : le nom de l'assistant, votre prénom, sa langue, votre fuseau horaire.
2. **L'IA** : une clé d'API (Anthropic, OpenAI, Mistral, Gemini, Groq, OpenRouter, avec un
   lien vers l'endroit où chacune se crée), votre **abonnement Claude** (lancez
   `claude setup-token` sur un ordinateur avec un navigateur et collez le jeton, comme dans
   le terminal), un modèle sur le serveur avec Ollama (pas dans le parcours Hostinger), ou
   tout serveur compatible OpenAI.
3. **La maison** : votre ville, cherchée avec Open-Meteo pour la météo et les temps de
   trajet.
4. **Ce qu'il fait** : tout ce que fait Lineup, en dix groupes (ce qu'il apprend de vous,
   où lui parler, mails et agenda, fichiers, maison et voiture, santé et dehors, lieux,
   travail et code, argent, web), chacun avec un interrupteur **Tout activer** et son
   détail replié dessous. Ce qui n'a besoin de rien d'autre s'allume tout de suite ; ce
   qui demande un compte, une clé ou une connexion (une boîte mail, un agenda, un espace
   de stockage, la voiture...) est marqué **à connecter ensuite** et ne bloque jamais
   l'installation. **Suivant** garde les valeurs par défaut, un assistant qui marche : ce
   qu'il apprend de vous (sa mémoire, les rêves de la nuit et vos habitudes, les accords
   permanents), l'app Lineup, les guides, le point avant de partir et les pages web. Le
   jeton du bot Telegram peut se donner ici, ou plus tard.
5. **Associer** : une fois l'agent démarré et prêt à répondre, un QR code à scanner avec
   l'app Lineup (un code d'association valable dix minutes, une fois), et un bouton pour
   Lineup sur le web.

Les réponses passent par les étapes de l'assistant d'installation du terminal
(`scripts/setup.py`), donc `.env` est le même que si vous aviez répondu dans un terminal :
écrit en mode 600, lisible par root seulement, jamais réaffiché. Ce qui est à connecter
ensuite est gardé dans `WANTED_FEATURES` ; l'app le liste tant qu'il n'est pas connecté
([hub-api.md](../hub-api.md#26-still-to-connect)). Pour en connecter un : `sudo lineup setup
--terminal`, choisissez **add** : le menu a les mêmes groupes, et ce qui reste à connecter
y est choisi d'avance ([setup.md](setup.md#ensuite-ajoutez-ce-que-vous-voulez)). Dans le
déploiement en un clic chez Hostinger, WhatsApp et le navigateur à distance choisis ici
démarrent avec l'agent, rien à connecter dans un terminal
([plus haut](#whatsapp-et-le-navigateur-à-distance)).

**Comment elle reste à vous** ([la conception](../design/one-click-deploy.md#the-setup-page)) :

- **Un code d'installation la verrouille.** Le serveur ne garde que l'empreinte SHA-256 du
  code et compare en temps constant. Les mauvais essais ralentissent une adresse (cinq par
  minute, puis une attente qui grandit, vingt en tout), et beaucoup d'essais venus de
  partout font attendre les mauvais essais dix minutes ; le bon code passe toujours et
  n'est jamais effacé par de mauvais essais, donc personne ne peut gâcher votre
  installation en devinant. Il est créé sur le serveur à son premier démarrage
  (15 caractères, environ 73 bits) et affiché là seulement : la sortie de l'installation,
  la console, `sudo lineup setup-code` (un fichier lisible par root seulement). Ou il est
  créé dans votre navigateur, comme ci-dessus.
- **Une heure**, à partir du premier démarrage de la page, pour la déverrouiller.
- **Une session, une fois.** Le bon code ouvre une session, dans le navigateur qui l'a
  tapé, et il est effacé : il n'ouvre rien d'autre, pas même un second onglet ailleurs (un
  rechargement dans le même navigateur continue). La session dure une heure ; une fois vos
  réponses envoyées, vous avez 30 minutes pour associer l'app, puis la page se ferme. Quand
  vous appuyez sur **J'ai fini** (ou à la fin de l'un ou l'autre délai), `/setup`
  disparaît pour de bon et son conteneur est supprimé.
- **Root ne lui fait pas confiance.** La page tourne sous son propre utilisateur, sans
  privilèges, et écrit dans un seul dossier ; root y prend ses réponses une fois, seulement
  sous forme d'un simple fichier de cet utilisateur, vérifie chaque clé et chaque valeur
  dans une courte liste, et écrit `.env` lui-même, avec le jeton d'API de l'agent qu'il
  crée. Root crée aussi le code d'association de l'app et ne donne à la page que son lien :
  la page n'a jamais le jeton. Rien de ce qu'elle écrit ne peut changer quels conteneurs
  tournent ni comment, ni changer les réponses une fois prises
  ([pourquoi](../design/one-click-deploy.md#root-does-not-trust-the-page)).
- **HTTPS dès le premier démarrage**, par Caddy
  ([compose/deploy.yml](../../compose/deploy.yml), [deploy/Caddyfile](../../deploy/Caddyfile)) :
  sans nom de domaine, Let's Encrypt donne à l'adresse IP du serveur un certificat de six
  jours, renouvelé par Caddy. Le premier prend une minute ou deux : d'ici là, le navigateur
  ne peut pas se connecter. À la maison, le certificat de Tailscale, ou aucun sur le réseau
  local si vous l'avez choisi ([un serveur à la maison](#un-serveur-à-la-maison)).
- **Ses propres règles** : elle ne charge rien d'ailleurs, n'exécute aucun script en ligne,
  ne peut pas être mise dans un cadre, n'accepte d'écritures que d'elle-même (un cookie de
  session et un jeton CSRF à chaque fois), et ne journalise aucune requête. Rien de ce qui
  est tapé dessus n'apparaît jamais dans un journal ; la seule ligne qui contient un secret
  est le code d'installation créé sur le serveur, exprès, pour qui contrôle le serveur.

**Fermée ?** Après l'heure : `sudo lineup setup --new-code`, ou redémarrez le serveur
depuis le panneau de l'hébergeur et lisez le nouveau code sur sa console.

**Un nom plutôt qu'une adresse IP** : faites pointer un enregistrement DNS vers le serveur,
et mettez `LINEUP_ADDRESS=<le nom>` dans la cloud config (ou dans
`/etc/lineup/lineup.conf`, puis `sudo lineup setup`).

**Un serveur à la maison** : [plus bas](#un-serveur-à-la-maison).

## Un serveur à la maison

Un ordinateur à la maison, derrière votre box, a une adresse privée (`192.168.x.x`,
`10.x.x.x`, `172.16.x.x` à `172.31.x.x`, ou une adresse partagée d'opérateur
`100.64.x.x`). Aucun certificat public ne peut la nommer, et les navigateurs comme l'app
Lineup refusent une connexion sans certificat. L'installation repère une telle adresse,
qu'elle l'ait trouvée ou que vous l'ayez donnée dans `LINEUP_ADDRESS`, et vous demande
laquelle des deux voies vous voulez :

```
lineup: this server's address, 192.168.1.20, is private (a home network): no public
lineup: certificate can name it, and browsers and the Lineup app refuse a connection
lineup: without one. Two ways:
lineup:   1. Tailscale (recommended): ...
lineup:   2. No HTTPS, on the home network only: ...
lineup: your choice, 1 or 2 [1]:
```

**1. Tailscale (recommandé).** [Tailscale](https://tailscale.com) est un réseau privé entre
vos propres appareils, gratuit pour un usage personnel. Le serveur rejoint le vôtre et
reçoit un nom comme `lineup.<votre tailnet>.ts.net`, avec un vrai certificat HTTPS que les
navigateurs et l'app Lineup acceptent ; votre téléphone et vos ordinateurs le joignent où
qu'ils soient, avec l'app Tailscale connectée au même compte. Rien n'est ouvert sur votre
box.

- Avant : dans la console d'administration de Tailscale, **DNS**, activez **MagicDNS** et
  **HTTPS Certificates** (une fois par tailnet).
- L'installation demande une **clé d'authentification** (console d'administration,
  **Settings**, **Keys** ; tapée masquée, gardée dans un fichier que seul root lit, supprimée
  une fois le serveur connecté), ou, sans clé, affiche un **lien de connexion** sur la
  console : ouvrez-le sur un appareil connecté à Tailscale. La page et la clé ne passent
  jamais en clair sur le réseau.
- La page d'installation est alors à `https://lineup.<votre tailnet>.ts.net/setup`, l'adresse
  avec laquelle l'app s'appaire aussi. Tailscale prend la place de Caddy devant la page et
  l'agent ([compose/deploy-tailscale.yml](../../compose/deploy-tailscale.yml)), sur le nom
  Tailscale du serveur seulement, jamais sur internet (pas de Funnel).

**2. Pas de HTTPS, sur le réseau local seulement.** Lineup répond en HTTP simple sur
l'adresse locale du serveur, et nulle part ailleurs. **Sur votre réseau local, la connexion
n'est pas chiffrée : quelqu'un sur le même Wi-Fi pourrait voir vos échanges, dont le code
d'appairage. À éviter sur un Wi-Fi partagé.** L'installation vous demande de taper `yes`
pour l'accepter. Ensuite :

- Caddy écoute sur le port 80 de cette adresse seulement, sans certificat
  ([compose/deploy-http.yml](../../compose/deploy-http.yml),
  [deploy/Caddyfile.http](../../deploy/Caddyfile.http)) ; la page d'installation est à
  `http://192.168.1.20/setup` et dit qu'elle n'est pas chiffrée.
- L'app Lineup n'accepte le HTTP simple que pour une adresse de réseau local, et affiche
  **Non chiffré** dans les Réglages tant qu'elle est appairée ainsi ; Lineup sur le web
  l'affiche sous la barre latérale.
- Jamais pour une adresse publique : l'installation, la vérification par root des réponses
  de la page ([deploy/setup_drop.py](../../deploy/setup_drop.py)) et l'app le refusent
  chacune.

Sans terminal (une cloud config), l'installation prend Tailscale et affiche son lien de
connexion sur la console du serveur ; mettez `LINEUP_HTTPS=lan-http` et
`LINEUP_ACCEPT_HTTP=yes` pour la deuxième voie. Ou donnez au serveur un nom public dont
votre box redirige les ports 80 et 443 vers lui, dans `LINEUP_ADDRESS`. Le choix est gardé
dans `/etc/lineup/lineup.conf` (`LINEUP_HTTPS`) ; pour en changer, relancez l'installation
avec l'autre et `sudo lineup setup --reopen`.

## Ce qu'elle fait

[deploy/install.sh](../../deploy/install.sh), dans l'ordre ; relancé, il ne change rien de
ce qui est déjà là :

1. S'arrête s'il ne tourne pas en root sur Debian ou Ubuntu.
2. Installe `curl`, `git`, `python3` et les certificats s'il en manque un.
3. Installe Docker avec le script de Docker lui-même ([get.docker.com](https://get.docker.com)),
   si `docker compose` n'est pas encore là, depuis un dossier temporaire à lui.
4. Ajoute un fichier de swap de 2 Go sur un serveur avec moins de 3,5 Go de mémoire et
   sans swap.
5. Clone le code dans `/opt/lineup` : la dernière version publiée (lue sur la page des
   versions de GitHub), ou la version ou la branche que vous indiquez.
6. Trouve l'adresse du serveur (celle avec laquelle il sort), sauf si vous en avez donné
   une ; pour une adresse privée, demande d'où vient le HTTPS
   ([un serveur à la maison](#un-serveur-à-la-maison)).
7. Installe la commande `lineup` (`/usr/local/bin/lineup`), un message à la connexion tant
   que l'installation n'est pas finie, `lineup.service`, qui démarre Lineup à chaque
   démarrage, `lineup-apply.path`, qui prend les réponses de la page d'installation,
   `lineup-update.path`, qui installe une version une fois que vous avez dit oui
   ([updates.md](updates.md)), et `lineup-supervisor.service`, qui ajoute une partie
   demandée depuis l'app ([plus bas](#ajouter-une-partie-depuis-lapp)), avec la clé dont
   l'agent signe ces demandes (`/etc/lineup/supervisor.key`, à root seul).
8. Ouvre la page d'installation : Caddy et la page, dans un simple conteneur Python avec le
   code monté en lecture seule, pour qu'elle s'ouvre en quelques secondes pendant que
   l'image de l'agent est téléchargée plus tard.

Quand la page a les réponses, `lineup apply` les met dans `/opt/lineup/.env`, télécharge
l'image publiée de l'agent (la version récupérée, `latest` sur `main` ; avec les messages
vocaux, la variante qui les a) et le démarre derrière le même Caddy ; quand l'installation
est finie, il supprime la page. Toutes les images sont téléchargées, aucune construite
([deployment.md](../deployment.md#the-images)) ; `LINEUP_BUILD=yes` les construit à partir
du code à la place, pour les développeurs.

Rien d'autre n'est changé : aucun utilisateur ajouté, aucune règle de pare-feu, aucun
réglage SSH.

Les réglages, dans l'environnement ou dans `/etc/lineup/install.env` :

| Réglage | Par défaut | |
|---|---|---|
| `LINEUP_DIR` | `/opt/lineup` | Où vont le code et `.env`. |
| `LINEUP_REF` | la dernière version | Une version (`v1.2.3`) ou une branche. Vide : la dernière version publiée, lue sur GitHub (`main` si GitHub ne répond pas) ; ses images sont publiées, et les [mises à jour](updates.md) du serveur suivent les versions. `main`, pour qui développe : le code le plus récent, mis à jour à la main avec `lineup update`. |
| `LINEUP_REPO` | celui du projet | Votre propre copie du dépôt. |
| `LINEUP_SWAP` | `2G` | La taille du fichier de swap ; `0` pour aucun. |
| `LINEUP_ADDRESS` | son IPv4 | Le nom ou l'adresse IP pour lesquels sont le certificat et la page. |
| `LINEUP_SETUP_HASH` | aucun | L'empreinte SHA-256 d'un secret d'installation créé ailleurs ; aucun : un code créé sur le serveur. |
| `ACME_CA` | Let's Encrypt | Un autre annuaire ACME (une autorité de test). |
| `LINEUP_HTTPS` | demandé pour une adresse privée | `tailscale` ou `lan-http` ([un serveur à la maison](#un-serveur-à-la-maison)). |
| `LINEUP_ACCEPT_HTTP` | aucun | `yes` : vous acceptez de ne pas avoir HTTPS sur le réseau local (`lan-http` en a besoin). |
| `LINEUP_TAILSCALE_AUTHKEY` | demandé | Une clé d'authentification Tailscale ; dans l'environnement seulement, jamais dans `install.env`. |
| `LINEUP_BUILD` | aucun | `yes` : les images sont construites sur le serveur à partir du code, jamais téléchargées (gardé dans `/etc/lineup/lineup.conf`). Une construction prend des minutes et de la mémoire. |

## La commande lineup

En root (`sudo lineup ...`) :

| Commande | Fait |
|---|---|
| `lineup setup` | Ouvre la page d'installation pour une heure (ou dit que c'est déjà installé). |
| `lineup setup --new-code` | La même chose avec un nouveau code : l'ancien ne marche plus, ses essais et son heure sont oubliés. |
| `lineup setup-code` | Le code créé sur ce serveur, tant que la page est ouverte. |
| `lineup setup-close` | Ferme la page d'installation tout de suite ; fait tout seul 30 minutes après l'envoi de vos réponses. |
| `lineup setup --reopen` | Sur un serveur déjà installé : la page à nouveau, depuis le début, avec un nouveau code ; le `.env` actuel est mis de côté sous `.env.before-reopen-<date>`. La seule façon de faire prendre les réponses de la page une seconde fois. |
| `lineup setup --terminal` | Les questions de [setup.md](setup.md) ici à la place (`scripts/setup.py`), puis télécharge les images et démarre l'agent. Relancé : ajouter des fonctions, ou tout recommencer. |
| `lineup status` | Ce qui tourne, et si l'agent répond. |
| `lineup logs` | Le journal de l'agent, au fil de l'eau (Ctrl-C pour arrêter). |
| `lineup diagnose` | Un fichier à transmettre en cas de blocage (ci-dessous), dans `/root`, lisible par root seulement. |
| `lineup start`, `lineup stop` | Le démarrer ou l'arrêter. |
| `lineup update` | Sur une version (par défaut) : la dernière version de sa version majeure, vérifiée sur la liste des versions du projet, démarrée avec ses images, et annulée si l'agent ne répond pas en tant que cette version dans les cinq minutes ([updates.md](updates.md)). Sur une branche : son code et ses images les plus récents, redémarrés. |
| `lineup self-update` | Lancée par `lineup-update.path` quand vous avez touché Installer dans la discussion ou l'app : la même chose que `lineup update` sur une version, pour la version que vous avez acceptée. |
| `lineup supervisor` | Lancée par `lineup-supervisor.service` : ajoute ou retire une partie demandée depuis l'app ([plus bas](#ajouter-une-partie-depuis-lapp)). `lineup stack <mots de Compose>` est son chemin vers la pile : `docker compose` exactement comme `lineup start` le lance. |
| `--build` | Après `start`, `update` ou `setup --terminal` : construit les images ici à partir du code au lieu de les télécharger, cette fois-ci (`LINEUP_BUILD=yes` : toujours). |

Tout le reste marche comme dans [setup.md](setup.md) : `cd /opt/lineup` puis
`scripts/dc`, `python3 scripts/setup.py`, les commandes de la documentation.

**Au démarrage**, `lineup.service` lance `lineup start --boot` dès que Docker tourne : les
conteneurs reviennent ; un serveur pas encore installé rouvre sa page, avec un nouveau code
sur sa console.

**En cas de blocage**, `sudo lineup diagnose` écrit un diagnostic à envoyer à qui vous aide
([scripts/diagnose.py](../../scripts/diagnose.py)) ; quand le démarrage échoue pendant
l'installation, la page d'installation propose le même fichier en téléchargement. Il dit ce
qui tourne (la machine, les versions, les conteneurs), le nom de chaque réglage avec une
valeur seulement pour les choix (le fournisseur, le modèle, activé ou non), les fonctions
(ce que l'agent sert maintenant, et pour chacune si c'est l'interrupteur de l'app dans
`features.json` ou `.env` qui décide), et les lignes du journal qui disent comment il
tourne : erreurs, avertissements, ce qui est activé ou non, et les lignes de Caddy sur son
certificat (ce qui a échoué, auprès de quelle autorité, quand il réessaie). Aucun secret,
par construction : aucune valeur de `.env` n'est montrée, les journaux ne gardent aucune
ligne sur ce que l'assistant a lu ou ce qu'on lui a dit, et ce qui reste perd tout ce qui
ressemble à une clé ou un jeton, les adresses e-mail, IP et matérielles (MAC), les
paramètres des URL et tout ce qui est entre guillemets (sauf dans les erreurs de
certificat de Caddy, qui ne contiennent les mots de personne) ; l'heure des lignes du
journal reste. C'est du texte brut : lisez-le avant de l'envoyer.

**Pour le retirer** : `sudo lineup stop`, `sudo systemctl disable lineup.service
lineup-apply.path lineup-update.path lineup-supervisor.service`, puis supprimez `/opt/lineup`, `/etc/lineup`, `/var/lib/lineup`,
`/usr/local/bin/lineup`, `/etc/systemd/system/lineup*` et `/etc/update-motd.d/99-lineup`.
Les données restent dans les volumes de Docker (`docker volume ls`) jusqu'à ce que vous
les supprimiez.

**`intelligent-home-agent` dans les listes de Docker** (conteneurs, volumes, image) : c'est
le nom du projet Compose d'avant que le projet s'appelle Lineup
([docker-compose.yml](../../docker-compose.yml)). Il reste, car le renommer laisserait les
données de chaque serveur existant dans des volumes sous l'ancien nom.

## Ajouter une partie depuis l'app

Certaines fonctions demandent plus que des réglages : un conteneur à côté de l'agent ou une
partie de l'image de l'agent. Sur un serveur installé par ce script, leur ligne dans
**Réglages > Fonctionnalités** a **Ajouter au serveur** : l'app dit ce qui est ajouté, à peu
près combien il faut télécharger, que le serveur redémarre, et attend votre oui ; puis elle
montre chaque étape jusqu'à ce que le serveur réponde de nouveau
([hub.md](hub.md#ajouter-une-partie-au-serveur-depuis-lapp)).

| Quoi | Pour | Téléchargement, environ |
|---|---|---|
| La base de connaissances (`compose/kb.yml`) | vos notes, cherchées et dessinées en carte | 0,9 Go (son image et son modèle) |
| La passerelle WhatsApp (`compose/waha.yml`) | parler à l'assistant sur WhatsApp ; la ligne montre ensuite le QR code qui relie votre numéro | 1,1 Go |
| La reconnaissance vocale (la partie `voice`) | les messages vocaux compris sur le serveur | 0,3 Go pour l'image avec toutes les parties, puis 0,5 Go de modèle de transcription |
| La vidéo (`video`), iCloud (`icloud`), Trade Republic (`investments`) | les caméras, Rappels, Notes et Localiser d'Apple, votre portefeuille | 0,3 Go pour l'image avec toutes les parties, une fois |

Les parties de l'image viennent de l'image publiée qui a toutes les parties optionnelles
(`AGENT_VARIANT=full`) : en ajouter une les ajoute toutes, et les suivantes ne téléchargent
rien. Un serveur qui construit ses propres images (`LINEUP_BUILD=yes`) reconstruit l'agent
avec la partie à la place. Les tailles sont des estimations, jamais mesurées sur un vrai
téléchargement.

Pas dans la liste, et toujours installés sur le serveur : l'agent de code (il lui faut un
jeton de votre compte Claude ou ChatGPT et un pour GitHub), le navigateur à distance (sa page
demande une porte à elle sur ce chemin), les espaces de stockage, Ollama, votre propre moteur
de recherche.

### Comment c'est fait, et pourquoi c'est sûr

L'agent n'installe rien : il n'a ni le socket de Docker ni accès à l'hôte, et un modèle qui
a lu une page web hostile ne doit jamais pouvoir démarrer un conteneur. C'est le
**superviseur** de root qui fait le travail (`deploy/supervisor.py`, lancé par
`lineup-supervisor.service`) :

- **Une unité de l'hôte, pas un conteneur.** Le côté root de ce serveur tourne déjà sur
  l'hôte (la commande `lineup`, les unités de l'installation et des mises à jour), et
  `docker compose` avec les fichiers de la pile est le seul moyen d'ajouter une partie qui
  garde la pile telle que `lineup start` la ferait. En unité de root, aucun conteneur
  n'a le socket de Docker ; un conteneur qui l'aurait serait root sur le serveur aussi, et
  une chose de plus à atteindre.
- **Atteint par l'agent seul.** Il répond sur un socket Unix dans
  `/var/lib/lineup/supervisor/agent/`, un dossier de root et du groupe de l'agent (750),
  monté en lecture seule dans le conteneur de l'agent et aucun autre (`compose/deploy.yml`) ;
  jamais sur un réseau, jamais publié.
- **Signé.** L'installation crée une clé (`/etc/lineup/supervisor.key`, 64 caractères
  hexadécimaux, à root, mode 600) ; `lineup start` en donne à l'agent une copie en lecture
  seule à côté du socket. Chaque demande porte un HMAC-SHA256 de sa méthode, son chemin, son
  heure, un nonce et son contenu ; le superviseur la prend dans la minute de son heure, chaque
  nonce une fois. Une demande sans la clé est refusée avant d'être lue.
- **Une liste fermée.** Une demande nomme une des six parties et dit allumé ou éteint, rien
  d'autre ; un nom, un type ou une clé inconnus font refuser toute la demande. Il ne prend
  jamais un nom d'image, une commande, un montage, un chemin ou une valeur : le fichier
  Compose, l'image, les secrets (la clé et le mot de passe du tableau de bord de WhatsApp,
  créés là avec `secrets`) et chaque ligne qu'il écrit dans `.env` sont les siens.
- **Seulement votre geste confirmé.** L'agent ne demande que depuis
  `POST /hub/v1/server/bricks`, qui prend le jeton d'une app Lineup appairée (jamais le jeton
  de l'agent lui-même ni celui d'un envoyeur) et une confirmation explicite, trois fois en
  dix minutes par appareil. Aucun outil de l'assistant n'atteint le superviseur : son client
  est dans `server_bricks.py`, qu'aucun outil n'importe, et un test y veille.
- **Peu, un à la fois, et jamais pendant une mise à jour.** Six travaux par jour ; un à la
  fois ; sous le même verrou que les mises à jour (`/var/lib/lineup/stack.lock`) : une mise
  à jour attend la fin d'une partie en cours d'ajout, et une partie est refusée pendant une
  mise à jour.
- **Annulé au besoin.** `.env` est gardé tel quel ; les images de la partie sont téléchargées
  (ou construites), la pile démarrée, et l'agent doit répondre, avoir la partie (sa
  bibliothèque s'importe) et les conteneurs de la partie tourner, dans les cinq minutes.
  Sinon ses conteneurs partent, `.env` revient à l'octet près, et la pile redémarre comme
  avant : l'app dit « remis comme avant » et pourquoi. Un téléchargement raté ne change rien.
  Si la pile ne revient pas non plus, l'app dit qu'il faut regarder sur le serveur :
  `sudo lineup status`, `sudo lineup logs`.
- **Le numéro WhatsApp.** Une fois le QR code scanné, le superviseur demande à la passerelle,
  sur son port de cette machine seulement, à quel numéro elle est reliée, et le donne à
  l'agent comme sa discussion (comme le fait le gardien chez Hostinger) ; seul un numéro est
  pris.

| Qui est hostile | Ce qu'il peut faire | Ce qu'il ne peut pas |
|---|---|---|
| Une page web ou un mail que lit l'assistant | Rien ici : aucun outil n'atteint le superviseur | Ajouter ou retirer une partie, lire la clé |
| Une app appairée, volée | Demander une des six parties, allumée ou éteinte, six fois par jour | Nommer une image, une commande, un montage ou une valeur ; sauter l'annulation |
| L'agent, pris | La même chose, avec la clé qu'il a | Quoi que ce soit hors de la liste ; atteindre Docker ou l'hôte |
| Un autre conteneur de la pile | Rien : le socket n'y est pas monté, et il n'a pas la clé | Atteindre le superviseur |
| Une partie défaillante | Rater sa vérification : elle est annulée | Rester en mauvaise santé |

**Les serveurs plus anciens** : un serveur installé avant reçoit l'unité, ses dossiers et sa
clé à son prochain `sudo lineup start` (une mise à jour le fait). Jusque-là, et sur toute
autre installation, la ligne continue de dire quoi faire sur le serveur :

- **Installé à la main** ([setup.md](setup.md)) : rien sur l'hôte ne répond à l'agent.
  Ajoutez le fichier à `COMPOSE_FILE` (ou la partie à `EXTRAS`) dans `.env` et redémarrez,
  comme le dit la ligne. Vous pouvez lancer le superviseur vous-même
  (`deploy/supervisor.py serve`, avec le dossier, la clé et le montage de
  `compose/deploy.yml`), à vos risques.
- **Le déploiement en un clic chez Hostinger** : WhatsApp et le navigateur à distance y ont
  déjà leur interrupteur, et la base de connaissances est allumée ; les parties de l'image
  ne s'ajoutent pas depuis l'app sur ce chemin (l'updater, son seul conteneur avec le socket
  de Docker, ne prend que les versions).
- **Hors de Docker** (l'agent lancé directement avec `uvicorn`) : la ligne dit que cela se
  fait à la main.

## Testé

**Ajouter une partie depuis l'app, le 2026-12-09** : par la suite de tests seulement. Le
superviseur (`tests/test_supervisor.py`) face à une fausse pile qui répond comme Compose, et
sur un vrai socket Unix avec de vraies signatures ; les routes de l'agent
(`tests/test_server_bricks.py`) face à ce même superviseur ; la confirmation et la
progression de l'app web (`ServerAdd.test.tsx`), celles des apps Apple dans leur test
d'interface. Pas lancé : un vrai serveur, un vrai téléchargement, une vraie annulation.

**Le 2026-12-08**, dans un Ubuntu 24.04 (arm64) tout neuf avec systemd comme premier
processus, un conteneur privilégié sur un Mac jouant le rôle d'un nouveau serveur :

- L'installation lancée comme une cloud config la lance (sans terminal), puis
  `lineup setup --terminal` rempli (un faux serveur de modèle sur la machine, aucun
  fournisseur de modèle appelé) : l'agent construit, démarré, répondant à `/health` et à
  un `/v1/ask` ; après un redémarrage, il est revenu tout seul.
- L'installation avec `LINEUP_SETUP_HASH` et `ACME_CA` pointant vers
  [Pebble](https://github.com/letsencrypt/pebble), l'autorité de test de Let's Encrypt,
  sur le même réseau : Caddy a obtenu un certificat de six jours pour l'adresse IP nue du
  serveur (le profil `shortlived`) et a servi la page avec. Chromium, par un proxy sur ce
  réseau, a ouvert `/setup#<secret>` et passé chaque étape ; l'agent a été construit et
  démarré par `lineup-apply.path`, le QR code a montré un lien d'association créé par root,
  et **J'ai fini** a supprimé la page. Puis, en root sur le serveur : `.env` en mode 600
  avec le jeton créé par root, `status/` en `root:10001` 750 ; un second `apply.env` déposé
  sous l'utilisateur de la page a été refusé et journalisé, `.env` inchangé ; la minuterie
  de fermeture était posée ; un code d'association demandé après la fenêtre a été refusé ;
  `lineup setup-close` n'a laissé aucun `drop/` ; `/setup` a répondu 404. Puis un
  redémarrage, et l'agent a de nouveau répondu.
- Les règles de la page (le code, les essais, l'heure, CSRF, l'usage unique, rien laissé
  ouvert, rien de tapé dans un journal) par `tests/test_setup_web.py`, et ses QR codes
  comparés à la bibliothèque `qrcode`.

**Un serveur à la maison, le 2026-12-08**, dans une machine virtuelle Ubuntu 24.04 (arm64)
sur un Mac, d'adresse `192.168.5.15` (un faux serveur de modèle sur la machine) :

- Sans terminal, l'installation a pris Tailscale, démarré son conteneur et affiché le lien
  de connexion sur la console. Pas connecté à un tailnet : le certificat `.ts.net`, la page
  et l'app par ce chemin ne sont pas encore vérifiés.
- Dans un terminal, elle a demandé ; une mauvaise réponse puis un « no » ont redemandé,
  « 2 » puis « yes » ont choisi pas de HTTPS. Le HTTP simple a été refusé sans
  `LINEUP_ACCEPT_HTTP=yes`, pour une adresse publique et pour une adresse `100.x.x.x`.
- Chrome, à travers la machine, a ouvert `http://192.168.5.15/setup` : l'avertissement
  au-dessus du code, chaque étape, l'agent construit et démarré, le QR code d'appairage ;
  Lineup sur le web s'est appairé en HTTP et a affiché **Non chiffré** ; **J'ai fini** a
  fermé `/setup` (404). Caddy n'écoutait que sur `192.168.5.15:80` (rien sur
  `127.0.0.1:80` ni sur 443), `.env` avait `PUBLIC_URL=http://192.168.5.15`, mode 600, et
  les liens d'appairage de l'agent portaient `scheme=http`. L'app Lineup en HTTP : par ses
  tests et ses builds, pas encore sur un téléphone.

Pas fait : la vraie cloud-init d'un hébergeur, Let's Encrypt lui-même (Pebble le remplace ;
faire confiance au HTTPS de Pebble a été la seule ligne ajoutée au Caddyfile pour le test),
Debian, une machine de moins de 3,5 Go, `lineup update`, un téléphone scannant le QR code
dans l'app Lineup.
