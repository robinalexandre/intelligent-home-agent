---
source: docs/setup.md
source-sha256: 392c1cb2607a844a25d7f8118e3336a9b8291bf184de3f2d40d931ea8e476b52
---

# L'installation, pas à pas

Dix minutes pour un assistant qui marche, puis une fonction à la fois. Chaque étape se fait
de plusieurs façons : prenez celle qui correspond à ce que vous avez déjà. Tout peut se
changer plus tard.

La version courte, sur une machine avec Docker, git et Python 3 (l'étape 1 dit comment les
obtenir) :

```bash
git clone https://github.com/robinalexandre/lineup.git
cd lineup
git checkout "$(git tag -l 'v*' --sort=-v:refname | head -n 1)"   # the latest release
python3 scripts/setup.py        # asks steps 2 to 5, writes .env
scripts/dc up -d --build        # the first build takes a few minutes
curl -s --retry 10 --retry-all-errors --retry-delay 2 localhost:8000/health
```

La dernière ligne attend que l'agent démarre, puis affiche `{"status":"ok",...}`. La
troisième prend la dernière version publiée, que suivent les images publiées et les mises à
jour ([updates.md](updates.md)) ; sans elle, vous avez le code le plus récent de `main`,
pour qui développe.
[clean-install.md](clean-install.md) montre ce parcours fait de zéro sur un Ubuntu 24.04
tout neuf, avec ce qu'il a affiché.

Sur un nouveau serveur Debian ou Ubuntu, [install.md](install.md) fait tout cela en une
commande, Docker compris, et démarre Lineup à chaque démarrage ; ou d'un seul bloc collé
dans le formulaire de l'hébergeur à la création du serveur.

L'assistant d'installation (`scripts/setup.py`) n'a besoin que de Python 3. Il pose une
courte série de questions (les étapes 2 à 5 ci-dessous), puis affiche un seul menu,
« What else do you want to set up now? » (que voulez-vous configurer d'autre
maintenant ?), dans les dix groupes de la page d'installation
([install.md](install.md#la-page-dinstallation)) : ce qu'il apprend de vous, où lui parler, mails
et agenda, fichiers, maison et voiture, santé et dehors, lieux, travail et code, argent,
web, puis le serveur. Le nom d'un groupe le choisit en entier, `none` ne choisit rien.
Relancez-le plus tard et choisissez **add** : il garde votre `.env` et ne pose de questions
que sur ce que vous choisissez ; les discussions, les messages vocaux et la façon de
joindre l'agent sont alors aussi dans le menu, et ce que la page d'installation a marqué
« à connecter ensuite » y est choisi d'avance. Tout ce qu'il fait peut aussi se faire à la main dans `.env` : chaque étape ci-dessous
donne les lignes exactes, [.env.example](../../.env.example) liste chaque réglage dans le même
ordre que cette page, et [settings.md](../settings.md) en est le tableau de référence.

| Étape | Choix |
|---|---|
| [1. Où il tourne](#1-où-il-tourne) | un ordinateur ou un serveur à la maison, un Raspberry Pi ou un NAS, un VPS ; avec Docker ou en Python seul |
| [2. Le modèle](#2-le-modèle) | Claude (clé d'API, ou votre abonnement Claude), OpenAI (clé d'API, ou votre abonnement ChatGPT), Mistral, Gemini, Groq, OpenRouter, un modèle local (Ollama, LM Studio), tout serveur compatible OpenAI |
| [3. La maison](#3-la-maison) | où vous habitez ; la maison pilotée par les appareils directement (sans box en plus), par Home Assistant, les deux, ou aucun |
| [4. Joindre l'agent](#4-joindre-lagent) | cette machine seulement, le réseau de la maison, Tailscale, Tailscale Funnel, Cloudflare Tunnel, votre propre domaine (Caddy, Traefik, un autre proxy) |
| [5. Lui parler](#5-lui-parler) | Siri, Home Assistant Assist, Google Home, Alexa, la discussion de l'app Lineup, WhatsApp, Telegram, les notifications push, un planificateur, votre propre client |
| [6. Vérifier, mettre à jour, sauvegarder](#6-vérifier-mettre-à-jour-sauvegarder) | |
| [Ensuite, ajoutez ce que vous voulez](#ensuite-ajoutez-ce-que-vous-voulez) | appareils de la maison, mails et agenda, fichiers, le web, mémoire, tâches, connecteurs, et plus encore : une ligne chacun |

## 1. Où il tourne

L'agent est un seul processus Python, léger ; le modèle tourne chez le fournisseur, ou sur
une machine à vous (étape 2).

| Où | Bien quand | Attention |
|---|---|---|
| Un ordinateur ou un serveur à la maison, toujours allumé | Home Assistant est sur le même réseau | Le joindre depuis l'extérieur de la maison, c'est l'étape 4. |
| Un Raspberry Pi (4 ou 5) ou un NAS avec Docker | Vous en avez déjà un qui tourne | Système 64 bits ; un Pi qui fait déjà tourner Home Assistant peut manquer de mémoire pour les deux. |
| Un VPS | Vous voulez le joindre de partout, sans rien d'ouvert à la maison | Il joint Home Assistant par un VPN (étape 3). |
| Votre ordinateur portable | Pour l'essayer | Il ne répond que tant que le portable n'est pas en veille. |

Dans tous les cas, il vous faut git, pour récupérer le code, et Python 3, pour l'assistant
d'installation. Un Mac et la plupart des serveurs Linux ont les deux ; sinon,
`sudo apt install git python3` sur Debian ou Ubuntu, ou
[git](https://git-scm.com/downloads) et [Python](https://www.python.org/downloads/) sur
Windows.

**Avec Docker** (recommandé) : installez [Docker](https://docs.docker.com/get-started/get-docker/)
avec le plugin Compose (sur un serveur Linux, le
[script de commodité](https://docs.docker.com/engine/install/ubuntu/#install-using-the-convenience-script)
de Docker est le plus rapide). Sous Linux, autorisez votre propre utilisateur à le lancer,
puis déconnectez-vous et reconnectez-vous ; sinon chaque commande `scripts/dc` s'arrête sur
« permission denied while trying to connect to the docker API » :

```bash
sudo usermod -aG docker $USER
```

Chaque choix suivant qui demande un conteneur est un petit fichier dans
[`compose/`](../../compose), ajouté par `COMPOSE_FILE` dans `.env` ; l'assistant
d'installation écrit cette ligne, si bien que la commande est toujours
`scripts/dc up -d --build`. L'image de l'agent est construite ici, à partir du code que
vous avez cloné ; [une image toute prête](#une-image-toute-prête) peut remplacer cette
construction.

**Sans Docker** : Python 3.12 ou plus récent. Sur Debian et Ubuntu, le `venv` de Python et
la bibliothèque Pango qui écrit les PDF s'installent à part :
`sudo apt install python3-venv libpango-1.0-0 libpangoft2-1.0-0`
(sans Pango, l'agent tourne, mais sans PDF).

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install ".[documents]"
python scripts/setup.py                # answer "n" to the Docker question
uvicorn lineup_agent.main:app --host 127.0.0.1 --port 8000
```

L'étape 4 est alors à vous de la mettre en place (un reverse proxy, `tailscale serve 8000`,
`cloudflared`), et les fonctions qui sont des conteneurs (base de connaissances, espaces de
stockage, navigateur à distance, tâches de code) sont à vous de les faire tourner.
[deployment.md](../deployment.md#without-docker) donne une unité systemd.

### Une image toute prête

Par défaut, l'image de l'agent est construite sur votre machine à partir du code que vous
avez cloné : vous faites tourner exactement ce que vous avez lu, avec les parties en option
que vous avez choisies (`EXTRAS`, `SYSTEM_PACKAGES`). Chaque version publiée (une étiquette
`v1.2.3`) la publie aussi, pour `linux/amd64` et `linux/arm64` (un Raspberry Pi 4 ou 5 avec
un système 64 bits), à `ghcr.io/robinalexandre/lineup`, avec la preuve de sa construction
et la liste des logiciels qu'elle contient. Elle vous épargne la construction, quelques
minutes et un peu de mémoire sur une petite machine. Dans `.env` (Docker Compose 2.24 ou
plus récent), ajoutez `compose/prebuilt.yml` juste après `docker-compose.yml`, avant les
autres fichiers que vous utilisez, et nommez la version que vous avez récupérée :

```bash
COMPOSE_PATH_SEPARATOR=:
COMPOSE_FILE=docker-compose.yml:compose/prebuilt.yml
LINEUP_IMAGE_TAG=1.2.3
```

La commande devient `scripts/dc up -d` : l'agent est téléchargé au lieu d'être construit.
Attention :

- L'image a les documents, Claude sur votre abonnement et le pilote du navigateur distant
  (`EXTRAS=documents,subscription,browser`, pas de `SYSTEM_PACKAGES`). Pour les messages vocaux,
  les bibliothèques des appareils de la maison, iCloud, les placements ou `adb`, la
  variante `full` a toutes les parties : `AGENT_VARIANT=full` (l'assistant d'installation
  le règle). Avec des parties à vous, construisez-la ici ; l'assistant d'installation le
  dit quand il voit les deux.
- Gardez le code récupéré et les images sur la même version (`git checkout v1.2.3` et
  `LINEUP_IMAGE_TAG=1.2.3`) : les fichiers Compose et les scripts viennent du code
  récupéré. `latest` suit la version la plus récente, à chaque `up`.
- Les autres images que Lineup fabrique (le coder des tâches de code, le proxy maison du
  navigateur à distance) sont téléchargées aussi, avec ou sans ce fichier ; `--build` les
  construit ici ([deployment.md](../deployment.md#the-images)).

## 2. Le modèle

Le modèle doit savoir **appeler des outils** (tool calling, ou function calling) : c'est
ainsi que l'agent lit un agenda ou allume une lumière.

| Choix | `.env` | Notes |
|---|---|---|
| Claude, clé d'API | `LLM_PROVIDER=anthropic`, `LLM_API_KEY=` (console.anthropic.com) | Par défaut. `LLM_MODEL` vaut `claude-sonnet-5-5` par défaut. |
| Claude, votre abonnement Claude | `LLM_PROVIDER=anthropic`, `ENGINE=subscription`, `CLAUDE_CODE_OAUTH_TOKEN=`, `EXTRAS=documents,subscription` | Pas de facture d'API ; quelques secondes de plus par réponse. Voir plus bas. |
| OpenAI | `LLM_PROVIDER=openai`, `LLM_API_KEY=`, `LLM_MODEL=` | |
| OpenAI, votre abonnement ChatGPT | `LLM_PROVIDER=openai`, `ENGINE=chatgpt-subscription` | Pas de facture d'API ; quelques secondes de plus par réponse ; vous vous connectez depuis la discussion. [chatgpt-subscription.md](chatgpt-subscription.md). |
| Mistral | `LLM_PROVIDER=mistral`, `LLM_API_KEY=`, `LLM_MODEL=` | |
| Google Gemini | `LLM_PROVIDER=gemini`, `LLM_API_KEY=`, `LLM_MODEL=` | Par le point d'accès de Google compatible OpenAI. |
| Groq | `LLM_PROVIDER=groq`, `LLM_API_KEY=`, `LLM_MODEL=` | |
| OpenRouter | `LLM_PROVIDER=openrouter`, `LLM_API_KEY=`, `LLM_MODEL=vendor/model` | Beaucoup de modèles derrière une seule clé. |
| Ollama (local) | `LLM_PROVIDER=ollama`, `LLM_MODEL=` | Pas de clé, rien ne quitte la machine. Voir plus bas. |
| LM Studio (local) | `LLM_PROVIDER=lmstudio`, `LLM_MODEL=` | Lancez d'abord le serveur de LM Studio. |
| Tout autre serveur | `LLM_PROVIDER=openai-compatible`, `LLM_BASE_URL=http://.../v1`, `LLM_MODEL=` | llama.cpp, vLLM, LocalAI, la passerelle d'une entreprise. Une clé seulement s'il en demande une. |

Les noms des modèles changent souvent, donc seul Anthropic a une valeur par défaut :
copiez le nom depuis la liste des modèles de votre fournisseur. Les petits modèles locaux
appellent les outils moins sûrement que les grands modèles hébergés ; si l'agent répond
sans rien aller chercher, essayez un modèle plus gros.

**Claude sur votre abonnement Claude** (Pro, Max…) : Claude Code tourne dans l'agent,
connecté à votre forfait, et répond avec les outils et les règles de l'agent. Sur un
ordinateur avec un navigateur, lancez `claude setup-token` et collez le jeton (le choix
« claude-subscription » de l'assistant d'installation). Chaque réponse lance un processus
Claude Code : très bien dans une discussion ou pour un point du matin, lent pour un
assistant vocal. Il ne sait pas lire un fichier que vous envoyez ; si vous avez aussi une
clé d'API, l'API prend ces tours-là et les réponses parlées (`SUBSCRIPTION_DISPLAYS`).
C'est votre propre forfait pour votre propre usage : lisez ses conditions.
[subscription.md](subscription.md) donne les détails.

**Un modèle local avec Ollama** :

- *Dans Docker, à côté de l'agent* : ajoutez `compose/ollama.yml` à `COMPOSE_FILE`
  (l'assistant d'installation le propose), démarrez, puis téléchargez le modèle une fois :
  `scripts/dc exec ollama ollama pull <model>`.
- *Ollama déjà sur la même machine* : `LLM_BASE_URL=http://host.docker.internal:11434/v1`
  quand l'agent tourne dans Docker (Ollama doit écouter sur toutes les interfaces :
  `OLLAMA_HOST=0.0.0.0`) ; rien à régler sans Docker.
- *Ollama sur une autre machine* : `LLM_BASE_URL=http://<its address>:11434/v1`.

La recherche web marche avec tous les modèles, sans rien à régler : voir
[le web](#le-web) plus bas.

## 3. La maison

**L'endroit où vous habitez** donne la météo, les temps de trajet et des résultats de
recherche locaux. L'assistant d'installation trouve les coordonnées à partir du nom d'une
ville (il envoie ce nom à Open-Meteo), ou tapez-les :

```bash
HOME_CITY=Springfield
HOME_COUNTRY=US
HOME_LATITUDE=0.0
HOME_LONGITUDE=0.0
TIMEZONE=America/New_York
```

**Le pilotage de la maison** passe par deux voies, seules ou ensemble ; l'assistant
d'installation demande laquelle. Sans aucune des deux, sautez cette partie : l'agent répond
quand même aux questions, donne la météo et le point du matin.

| | Intégrations directes | Home Assistant |
|---|---|---|
| Bien quand | vos appareils font partie des marques ci-dessous | vous faites déjà tourner Home Assistant, ou avez des appareils que l'agent ne connaît pas |
| Ce qui tourne à la maison | rien de plus ; pour un serveur ailleurs, un appareil toujours allumé comme routeur de sous-réseau Tailscale | Home Assistant |
| Mise en place | les réglages de chaque appareil ([home-devices.md](home-devices.md)) | `HA_URL`, `HA_TOKEN` (plus bas) |

Les deux ensemble marchent aussi : gardez chaque appareil sous une seule des deux voies
([home-devices.md, les deux ensemble](home-devices.md#3-les-deux-ensemble)).

### Intégrations directes

L'agent parle lui-même à chaque appareil, ou au cloud de son fabricant : pas de box en plus.

| Appareil | Joint par | Ce qu'il faut |
|---|---|---|
| Lumières Philips Hue | le réseau de la maison | l'adresse du pont et une clé d'app |
| Enceinte Devialet Phantom | le réseau de la maison | son adresse |
| Google TV / Android TV (téléviseur, vidéoprojecteur, boîtier) | le réseau de la maison | son adresse, appairé une fois depuis la maison |
| Apple TV, HomePod | le réseau de la maison | leurs adresses, appairés une fois depuis la maison |
| Caméras avec un flux RTSP | le réseau de la maison | l'adresse et l'identifiant de chaque flux |
| La box (une Livebox d'Orange pour l'instant) : qui est à la maison | le réseau de la maison | son mot de passe d'administration |
| Serrure connectée Nuki | le cloud de Nuki | un jeton de la Nuki Web API |
| Caméras, station météo et thermostat Netatmo | le cloud de Netatmo | une app de développeur, une connexion une fois |
| Une caméra Aqara, réveillée et tournée | le cloud d'Aqara (non officiel) | une connexion une fois |
| Distributeur et litière PetKit | le cloud de PetKit (non officiel) | un second compte PetKit |
| Une voiture connectée (une Audi pour l'instant) | le cloud du constructeur (non officiel) | une connexion une fois |

Donnez à chaque appareil du réseau de la maison une adresse fixe dans votre box (une
réservation DHCP). Quand l'agent tourne ailleurs (un VPS), il les joint par un
[routeur de sous-réseau Tailscale](home-devices.md#joindre-le-réseau-de-la-maison) à la maison :
n'importe quel appareil toujours allumé (une Apple TV, un Raspberry Pi, un NAS),
`compose/tailscale.yml` et `TS_EXTRA_ARGS=--accept-routes`. Les clouds n'ont besoin de rien.
Réglages, appairage et ce que chaque outil a le droit de faire :
[home-devices.md](home-devices.md).

### Home Assistant

[Home Assistant](https://www.home-assistant.io/) connaît presque tous les appareils. Créez
un jeton dans Home Assistant : votre profil (en bas à gauche) > **Security** (Sécurité) >
**Long-lived access tokens** (Jetons d'accès longue durée) > Create (Créer). Mieux : créez
un utilisateur dédié à l'agent, sans droits d'administration, et faites le jeton depuis cet
utilisateur.

| L'agent est… | `HA_URL` | Aussi |
|---|---|---|
| sur le même réseau que Home Assistant | `http://homeassistant.local:8123`, ou `http://<its IP>:8123` si ce nom ne se résout pas depuis Docker | |
| sur la machine de Home Assistant elle-même | `http://host.docker.internal:8123` | |
| ailleurs (un VPS), les deux sur Tailscale | `http://<HA's tailnet name or 100.x address>:8123` | Ajoutez `compose/tailscale.yml` et `TS_AUTHKEY` : l'agent joint Home Assistant par ce conteneur d'appoint (`HA_PROXY_URL` est réglé pour vous). Côté Home Assistant, installez le module complémentaire Tailscale. |
| ailleurs, un autre VPN (WireGuard, ZeroTier) | l'adresse de Home Assistant sur ce VPN | Installez le VPN sur la machine hôte ; rien à ajouter dans `.env`. |
| ailleurs, Home Assistant Cloud (Nabu Casa) ou votre propre adresse HTTPS | `https://<your remote address>` | Votre Home Assistant est alors joignable depuis internet : gardez sa connexion protégée par la double authentification. |

```bash
HA_URL=http://homeassistant.local:8123
HA_TOKEN=<the long-lived token>
```

L'agent ne voit que les types d'appareils courants (`HA_EXPOSED_DOMAINS`) et demande un oui
dans un message suivant avant d'agir sur les serrures, les alarmes et les volets
(`HA_SENSITIVE_DOMAINS`). Cachez tout le reste avec `HA_ENTITY_DENYLIST`. Le
[modèle de sécurité](README.md#le-modèle-de-sécurité) dit ce que le code impose.

## 4. Joindre l'agent

Les clients (votre téléphone, une enceinte, Home Assistant) envoient des requêtes HTTP à
l'agent avec le jeton de `.env`. Choisissez selon l'endroit où sont ces clients. Une
discussion dans WhatsApp ou Telegram n'a besoin de rien de tout ça : c'est l'agent qui
appelle vers l'extérieur, donc « cette machine seulement » suffit.

| Choix | Adresse utilisée par les clients | Ce qu'il vous faut | Dans `.env` |
|---|---|---|---|
| **Cette machine seulement** (par défaut) | `http://127.0.0.1:8000` | rien | rien |
| **Le réseau de la maison** | `http://<machine's IP>:8000` | des clients à la maison, sur le même réseau | `AGENT_BIND=0.0.0.0` |
| **Tailscale** | `https://<name>.<tailnet>.ts.net` | un compte Tailscale gratuit, son app sur votre téléphone | `compose/tailscale.yml`, `TS_AUTHKEY` |
| **Tailscale Funnel** | la même adresse, publique | Funnel autorisé pour le nœud dans la politique de votre tailnet | comme ci-dessus, plus `TS_SERVE=funnel` |
| **Cloudflare Tunnel** | `https://<hostname you choose>` | un domaine géré par Cloudflare | `compose/cloudflared.yml`, `TUNNEL_TOKEN` |
| **Votre propre domaine, Caddy** | `https://<your domain>` | un enregistrement DNS vers cette machine, les ports 80 et 443 ouverts vers elle | `compose/caddy.yml`, `AGENT_DOMAIN` |
| **Votre propre domaine, Traefik** | `https://<your domain>` | un Traefik que vous faites déjà tourner avec le fournisseur Docker | `compose/traefik.yml`, `AGENT_DOMAIN` |

Comment choisir :

- Seuls des satellites vocaux ou Home Assistant à la maison lui parlent : **le réseau de
  la maison** suffit. C'est du HTTP simple, donc ne l'utilisez jamais sur une machine qui a
  une adresse publique.
- Votre téléphone doit le joindre hors de la maison, et vous êtes le seul utilisateur :
  **Tailscale** le garde hors de l'internet public. Le téléphone doit avoir l'app Tailscale
  connectée.
- Il doit marcher depuis un appareil que vous ne pouvez pas mettre sur un VPN (un HomePod
  hors de la maison, un planificateur hébergé) : une adresse publique, avec **Funnel** ou
  **Cloudflare Tunnel** quand vous ne pouvez pas ou ne voulez pas ouvrir de ports à la
  maison, **Caddy** sur un VPS ou là où vous le pouvez.
- Vous faites déjà tourner un reverse proxy (nginx, celui intégré à un NAS) : gardez le
  réglage par défaut et faites pointer le proxy vers `127.0.0.1:8000`.

Sur un serveur installé par [install.md](install.md), son propre Caddy le joint ; sur une
adresse privée, l'installation demande à la place entre Tailscale (recommandé, un vrai
certificat sur un nom `.ts.net`) et pas de HTTPS sur le réseau local, un choix explicite
avec son risque ([un serveur à la maison](install.md#un-serveur-à-la-maison)). L'app
Lineup n'accepte le HTTP simple que pour une adresse de réseau local (`192.168.x.x`,
`10.x.x.x`, `172.16.x.x` à `172.31.x.x`) et affiche **Non chiffré** dans les Réglages tant
qu'elle est appairée ainsi.

Avec une adresse publique, le jeton d'accès est la seule chose entre internet et votre
maison : gardez celui qui a été généré (43 caractères aléatoires), et ne partagez pas les
fichiers des Raccourcis Siri, qui le contiennent.

Les lignes de `.env` pour chaque choix (l'assistant d'installation les écrit) :

```bash
# Tailscale: enable MagicDNS and HTTPS certificates in the admin console (DNS page) first.
COMPOSE_PATH_SEPARATOR=:
COMPOSE_FILE=docker-compose.yml:compose/tailscale.yml
TS_AUTHKEY=tskey-auth-...        # admin console > Settings > Keys
TS_HOSTNAME=home-agent           # the <name> in the address
# TS_SERVE=funnel                # public instead of tailnet-only

# Cloudflare Tunnel: Zero Trust > Networks > Tunnels > create one, add a public hostname
# whose service is http://agent:8000, copy the token.
COMPOSE_PATH_SEPARATOR=:
COMPOSE_FILE=docker-compose.yml:compose/cloudflared.yml
TUNNEL_TOKEN=...

# Caddy
COMPOSE_PATH_SEPARATOR=:
COMPOSE_FILE=docker-compose.yml:compose/caddy.yml
AGENT_DOMAIN=agent.example.com

# Traefik: TRAEFIK_NETWORK is the Docker network it shares with its services.
COMPOSE_PATH_SEPARATOR=:
COMPOSE_FILE=docker-compose.yml:compose/traefik.yml
AGENT_DOMAIN=agent.example.com
TRAEFIK_NETWORK=proxy
TRAEFIK_CERTRESOLVER=letsencrypt
```

Plusieurs fichiers se combinent, séparés par `:`, par exemple
`COMPOSE_FILE=docker-compose.yml:compose/caddy.yml:compose/ollama.yml`.

## 5. Lui parler

Choisissez-en un ou plusieurs ; chacun est indépendant.

| Canal | Questions libres | Point du matin | Ce qu'il faut |
|---|---|---|---|
| Siri (iPhone, HomePod, Mac, CarPlay) | oui | dit à voix haute ou en notification | [siri-shortcut.md](siri-shortcut.md) ; un Mac construit les Raccourcis pour vous. Demande l'étape 4 au-delà de « cette machine seulement ». |
| Home Assistant Assist (satellites vocaux, l'app compagnon sur Android et les montres) | oui | oui | [integrations.md](../integrations.md#home-assistant-assist) |
| Google Home, Alexa | par une routine Home Assistant | oui | [integrations.md](../integrations.md#google-home--google-assistant) |
| La discussion de l'app Lineup (iPhone, Mac, web) | oui, par écrit, avec fichiers et messages vocaux | oui, et vous pouvez y répondre | Le hub (`HUB_ENABLED`, `HUB_CHAT` allumé par défaut) et une app appairée ; pas de messagerie : [chat.md](chat.md#lapp-lineup) |
| WhatsApp | oui, par écrit, avec fichiers et messages vocaux | oui, et vous pouvez y répondre | Une passerelle WAHA que vous faites tourner (`compose/waha.yml` ; un client WhatsApp non officiel) et `WHATSAPP_CHAT_ID` : [chat.md](chat.md#whatsapp) |
| Telegram | oui, pareil | oui, pareil | Un bot à vous, rien d'autre à faire tourner : `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_IDS` : [chat.md](chat.md#telegram) |
| Notifications push (ntfy, n'importe quel téléphone ou ordinateur) | non | oui | `NTFY_URL=https://ntfy.sh/<a long random topic>`, puis l'app ntfy : [integrations.md](../integrations.md#phone-and-desktop-notifications-ntfy) |
| Un planificateur (cron, Home Assistant, un service hébergé) | sans objet | oui | `POST /v1/briefing` : [integrations.md](../integrations.md#scheduled-tasks-cron-a-chat-or-coding-assistant-app) |
| Votre propre client | oui | oui | `POST /v1/ask` avec `Authorization: Bearer <AGENT_API_TOKEN>` : [integrations.md](../integrations.md) |

Une discussion ou un canal push, c'est aussi ce qui permet à l'agent de parler le premier :
le point du matin à heure fixe, les rappels, les alertes
([tâches et alertes](#tâches-et-alertes) plus bas).

Le plus court chemin vers une première conversation, sans rien exposer : Telegram.

```bash
TELEGRAM_BOT_TOKEN=123456:AA...     # from @BotFather, /newbot
TELEGRAM_CHAT_IDS=4242              # your chat's id; the wizard reads it for you
```

## 6. Vérifier, mettre à jour, sauvegarder

```bash
scripts/dc ps                             # every service "running" or "healthy"
scripts/dc logs agent | grep tools:       # the tools that are on, from what you configured
curl -s <address>/health                  # {"status":"ok",...}
TOKEN=$(grep '^AGENT_API_TOKEN=' .env | cut -d= -f2)
curl -s <address>/health/ha -H "Authorization: Bearer $TOKEN"     # {"home_assistant":true}
curl -s <address>/v1/ask -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"text": "What can you do?"}'
```

`scripts/dc`, c'est `docker compose` avec les réglages de `.env`, ou d'un gestionnaire de
secrets quand il n'y a pas de `.env` ([secrets.md](../secrets.md)) ; un simple
`docker compose` marche pareil avec un `.env`.

Si quelque chose ne va pas :

| Symptôme | Où regarder |
|---|---|
| `permission denied while trying to connect to the docker API` | Votre utilisateur ne peut pas encore lancer Docker : `sudo usermod -aG docker $USER`, puis déconnectez-vous et reconnectez-vous (étape 1). |
| `curl` n'affiche rien juste après `up -d` | L'agent est encore en train de démarrer : attendez quelques secondes, ou gardez `--retry` comme dans la version courte. |
| Le conteneur de l'agent redémarre en boucle | `scripts/dc logs agent` : un réglage manque ou est faux, et les dernières lignes le nomment. |
| `home_assistant: false` | `HA_URL` vu depuis l'intérieur du conteneur (`homeassistant.local` ne s'y résout souvent pas : utilisez l'IP), le jeton, ou les journaux du conteneur VPN d'appoint. |
| Un outil attendu manque dans `tools:` | Ses réglages : chaque outil n'est allumé que s'il est configuré ; le journal dit pourquoi une fonction est éteinte. |
| Le modèle répond mais n'utilise jamais d'outil | Le modèle ne sait pas appeler d'outils, ou il est trop petit : essayez-en un autre. |
| `The model server answered 404` | `LLM_MODEL` n'est pas un modèle de ce fournisseur, ou il manque le `/v1` à `LLM_BASE_URL`. |
| L'adresse Tailscale n'a pas de certificat | Activez les certificats HTTPS dans les réglages DNS du tailnet, puis redémarrez le conteneur d'appoint. |

**Mettre à jour** : sur une version publiée, `git fetch --tags`, `git checkout` du tag `v`
le plus récent comme plus haut, puis `scripts/dc up -d --build` ; l'assistant vous prévient
dans la discussion quand une version sort ([updates.md](updates.md)). Sur `main` :
`git pull && scripts/dc up -d --build`, ou `scripts/update.sh`, qui fait les deux et laisse
tourner le conteneur coder des tâches de code s'il n'a pas changé
([jobs.md](../jobs.md#updating-without-ending-its-sessions)) (sans Docker : `git pull`,
`pip install ".[documents]"` avec les extras que vous utilisez, puis redémarrez).

**Sauvegardez** deux choses :

- `.env` : chaque secret et chaque choix. Mieux : gardez-les dans un gestionnaire de
  secrets, sans `.env` en clair sur le serveur ([secrets.md](../secrets.md)) ; `scripts/dc`,
  qu'utilise ce guide, les lit alors depuis là.
- Le volume `agent_data` (`DATA_DIR`, `./data` sans Docker) : la mémoire, le journal, les
  tâches, les discussions et leurs fichiers, les connexions renouvelées
  ([ce qu'il contient](../settings.md#what-the-agent-keeps-on-disk)).

Certaines fonctions gardent une connexion dans un volume à elles, qu'il faudrait sinon
refaire : `waha_sessions` (WhatsApp), `drive_config` (espaces de stockage),
`browser_profile` et `browser_auth` (navigateur à distance), `tailscale_state` et
`browser_home_state` (le nœud de la connexion de la maison), `coder_work` (tâches de code).
Les autres (`caddy_data`, `ollama_models`, `kb_data`) ne contiennent que ce qui peut être
récupéré à nouveau.

Ce qui sort de votre serveur, et vers qui : [deployment.md](../deployment.md#data-that-leaves-the-server).

## Ensuite, ajoutez ce que vous voulez

Tout ce qui suit reste éteint tant que ses réglages ne sont pas remplis, et rien n'en est
nécessaire au reste. Pour en ajouter un : relancez `python3 scripts/setup.py` et choisissez
**add**, ou mettez les lignes dans `.env` à la main ; puis `scripts/dc up -d --build`.
Chaque page commence de la même façon : ce que ça fait, ce qu'il vous faut, les réglages,
comment vérifier que ça marche, et ce qui a été vérifié ou non avec le vrai service.

### Appareils de la maison

| Fonction | Ce que ça vous donne | Ce qu'il faut | Page |
|---|---|---|---|
| Appareils pilotés directement | lumières Philips Hue, une enceinte Devialet, un appareil Google TV / Android TV, une Apple TV et des HomePod, une serrure Nuki, caméras et capteurs Netatmo, une photo tout de suite depuis n'importe quelle caméra RTSP (une Aqara réveillée et tournée), un distributeur et une litière PetKit, une voiture connectée (une Audi pour l'instant), qui est à la maison d'après la box (une Livebox pour l'instant) ; pas de box en plus | l'adresse ou le compte de chaque appareil ; depuis un serveur ailleurs, un routeur de sous-réseau Tailscale à la maison ; pour trois d'entre eux, une bibliothèque en option | [home-devices.md](home-devices.md#1-appareils-en-direct) |
| Home Assistant | tous les appareils qu'il connaît, à côté des appareils directs ou à leur place | son adresse et un jeton (étape 3) | [home-devices.md](home-devices.md#2-home-assistant) |
| En partant de la maison | ce qui reste déverrouillé, allumé ou en lecture quand vous partez, réglé sur votre oui | un appareil ci-dessus ou Home Assistant, et une automatisation du téléphone qui appelle `POST /v1/departure`, Lineup qui quitte la zone de la maison ou votre téléphone qui quitte le Wi-Fi | [home-devices.md](home-devices.md#en-partant-de-la-maison) |
| En quittant la voiture | ce qui reste déverrouillé ou ouvert sur la voiture quand votre téléphone s'en détache | la voiture ci-dessus, et des automatisations du téléphone qui appellent `POST /v1/car-left` | [home-devices.md](home-devices.md#en-quittant-la-voiture) |
| La sentinelle | des alertes pour un nouvel appareil sur le réseau, du mouvement pendant votre absence (avec la photo), des piles faibles, des appareils hors ligne ; elle n'agit jamais | `SENTINEL=true`, une box, Netatmo ou Nuki, une entité de présence Home Assistant pour le mouvement, une discussion ou ntfy | [home-devices.md](home-devices.md#la-sentinelle) |
| Santé | « combien je pèse ? », les pas, le sommeil, les séances de la semaine, d'autres mesures, la tendance ; en lecture seule | des appareils Withings et une application de développeur gratuite | [health.md](health.md) |

### Mails et agenda

| Fonction | Ce que ça vous donne | Ce qu'il faut | Page |
|---|---|---|---|
| Mails | les mails récents et cherchés ; quand vous l'autorisez, brouillons, drapeaux et classement (jamais de suppression ; un brouillon envoyé seulement sur votre geste, là où vous avez allumé l'envoi) ; les colis notés depuis les mails d'expédition | IMAP avec un mot de passe d'application : Gmail, iCloud, Fastmail, la plupart des hébergeurs. Outlook.com / Microsoft 365 avec leur connexion, depuis l'écran Comptes de Lineup ([accounts.md](accounts.md)) | [mail-calendar.md](mail-calendar.md#mail) |
| Relances | une question dans la discussion quand personne n'a répondu à un mail que vous avez envoyé, et la relance rédigée d'un geste | un compte avec `"write":true`, une discussion | [mail-calendar.md](mail-calendar.md#relances) |
| Agenda | votre journée, l'heure de partir pour un rendez-vous ; quand vous l'autorisez, de nouveaux événements | CalDAV avec un mot de passe : iCloud, Fastmail, Nextcloud… ; Google Agenda et Microsoft 365 avec leur connexion, depuis l'écran Comptes de Lineup | [mail-calendar.md](mail-calendar.md#agenda) |
| Anniversaires des contacts | les anniversaires dans l'agenda | CardDAV, même connexion | [mail-calendar.md](mail-calendar.md#anniversaires-des-contacts) |

### Fichiers et documents

| Fonction | Ce que ça vous donne | Ce qu'il faut | Page |
|---|---|---|---|
| Espaces de stockage | parcourir, chercher (par nom et par contenu), lire et ranger vos documents | un conteneur rclone d'appoint (`compose/drive.yml`) et une connexion par espace : Google Drive, iCloud Drive, OneDrive, Dropbox, un NAS, S3… | [drives.md](drives.md) |
| Documents et images | des PDF écrits, des formulaires remplis, des pages extraites, des dessins ; allumé par défaut avec Docker | rien ; une clé Google ou OpenAI pour les images générées ; l'API d'Anthropic pour la boîte à calcul | [documents.md](documents.md) |

### Le web

| Fonction | Ce que ça vous donne | Ce qu'il faut | Page |
|---|---|---|---|
| Recherche sur le web | des réponses du web, allumé par défaut | rien : l'outil propre à Claude avec Anthropic, DuckDuckGo avec les autres ; ou votre SearXNG (`compose/searxng.yml`), une clé Brave ou Tavily | [web.md](web.md#recherche) |
| Pages web | pages et documents publics lus ; allumé par défaut | rien | [web.md](web.md#lire-les-pages) |
| Enquêtes | les métadonnées d'une photo, l'âge d'un domaine, les archives, des lieux ; éteint par défaut | `INVESTIGATIONS_ENABLED=true` ; une adresse publique pour la recherche d'image inversée | [web.md](web.md#enquêtes) |

### Mémoire et connaissances

| Fonction | Ce que ça vous donne | Ce qu'il faut | Page |
|---|---|---|---|
| Mémoire | les faits que vous lui demandez de retenir, les procédures qui ont marché, une recherche dans les conversations passées ; allumé par défaut | rien (des fichiers dans `DATA_DIR`), ou un dépôt GitHub à vous | [memory.md](memory.md) |
| Base de connaissances | vos propres notes Markdown cherchées avant qu'il dise ne pas savoir ; allumée par défaut | `compose/kb.yml` : les notes sont gardées sur votre serveur, un dépôt GitHub est facultatif | [knowledge.md](knowledge.md) |
| La mémoire sur la carte des connaissances | chaque fait qu'il retient et chaque procédure en note de la base de connaissances, rangés par sujet ; allumée par défaut | la base de connaissances ; avec un dépôt de notes, `NOTES_REPO` et un dossier qu'il chiffre avec git-crypt | [memory-notes.md](memory-notes.md) |
| Les pensées de la nuit | la nuit, il repasse la journée, et le point du matin peut raconter une pensée, un lien avec des jours plus anciens ou un fait qui vaut d'être retenu ; éteint par défaut | le journal, une discussion ou `NTFY_URL` ; deux appels au modèle par nuit | [dreams.md](dreams.md) |
| Ce que l'assistant apprend de vous (écrans Portrait et Rêves de l'app) | des pronostics sur votre lendemain, vérifiés la nuit suivante et dits une fois qu'ils se révèlent justes, une idée certains matins, un portrait de vous chaque semaine qu'il lit une fois que vous l'adoptez ; éteint par défaut | les pensées de la nuit ; jusqu'à trois appels au modèle de plus par nuit | [foresight.md](foresight.md) |

### Tâches et alertes

| Fonction | Ce que ça vous donne | Ce qu'il faut | Page |
|---|---|---|---|
| Tâches | « rappelle-moi demain à dix heures », « chaque lundi dis-moi… », le point du matin tout seul chaque matin | une discussion ou `NTFY_URL` (étape 5) | [tasks.md](tasks.md) |
| Des notes pour vos sessions de code | des rappels et des notes de passation dans un dépôt, les pull requests qui vous attendent, vos dépôts lus | un jeton GitHub, un dépôt de notes | [tasks.md](tasks.md#le-dépôt-de-notes) |
| Accords permanents | le mail que vous rangez dans le même dossier chaque mois, ou la liste de rappels que vous cochez, faits sans demander une fois que vous l'avez dit ; éteint par défaut | des mails ou les Rappels Apple, une discussion | [standing-approvals.md](standing-approvals.md) |
| Mises à jour | chaque nouvelle version proposée dans votre discussion principale, avec ses nouveautés et un bouton Installer, installée, vérifiée et annulée d'elle-même si elle échoue ; allumé par défaut (`SELF_UPDATE=ask`) | un serveur de `deploy/install.sh` ou du lien Hostinger ; une discussion | [updates.md](updates.md) |

### Discussions

| Fonction | Ce que ça vous donne | Ce qu'il faut | Page |
|---|---|---|---|
| WhatsApp, Telegram | une conversation écrite avec fichiers, messages vocaux et validation d'un geste ; là où arrivent les messages que l'agent envoie de lui-même | l'étape 5 ci-dessus | [chat.md](chat.md) |
| Assistants vocaux, push, planificateurs | Siri, Home Assistant Assist, Google Home, Alexa, ntfy, cron | l'étape 5 ci-dessus | [integrations.md](../integrations.md), [siri-shortcut.md](siri-shortcut.md) |
| L'app Lineup | vos rappels et vos notes de passation sur l'iPhone et le Mac, appairés depuis un lien que l'agent envoie, avec des notifications push | `PUBLIC_URL` (étape 4) ; un dépôt de notes pour les notes | [hub.md](hub.md), son API dans [hub-api.md](../hub-api.md) |
| Des passations qui se lancent seules | une note écrite dans Lineup tourne sur un de vos ordinateurs sans personne devant, signée par la clé du hub à laquelle cet ordinateur fait confiance | `HUB_SIGNING=true`, le hub, l'exécuteur de passations de claude-code-kit sur les ordinateurs | [hub.md](hub.md#des-passations-qui-se-lancent-seules) |
| Réveiller vos ordinateurs | un ordinateur à la maison réveillé quand une passation l'attend ou que son navigateur (le pont privé) sert, ou sur votre demande | `WAKE_DEVICES` : Wake-on-LAN depuis un serveur à la maison, Home Assistant, ou le proxy de veille d'un Mac | [wake.md](../wake.md) |

### Lineup, l'app

| Fonction | Ce que ça vous donne | Ce qu'il faut | Page |
|---|---|---|---|
| Lineup sur le web | l'app du hub dans un navigateur, installable : aujourd'hui, rappels, passations, pull requests, recettes, repas, minuteurs | l'API du hub, HTTPS (étape 4) ; intégré à l'image | [lineup-web.md](lineup-web.md) |
| Le site du projet | lineup-agent.tech : la page d'accueil et l'hôte des liens partagés qui ouvre l'app publiée pour n'importe quel hub. Seulement pour qui publie l'app ; un hub ne fait que le nommer (`LINEUP_LINK_HOST`) | un domaine et un Traefik sur un serveur | [site.md](../site.md) |
| Le relais de push | envoie les push des hubs qui n'ont pas de clé APNs à eux, avec la clé de l'app publiée. Seulement pour qui publie l'app ; un hub ne fait que le nommer (`HUB_PUSH_RELAY_URL`) | la clé APNs de l'app, un domaine et un Traefik sur un serveur | [relay.md](../relay.md) |
| Guides | des programmes d'entraînement, des recettes et des guides pas à pas que l'assistant écrit, suivis dans Lineup avec des minuteurs ; les séances que vous notez, relues pour faire progresser les suivantes | `GUIDES_ENABLED=true`, le hub (`HUB_ENABLED`) | [guides.md](guides.md) |
| Apple Santé | pas, séances, sommeil, fréquence cardiaque, poids et plus depuis votre iPhone ou iPad, type par type selon votre choix, gardés sur votre serveur et fusionnés avec Withings | `APPLE_HEALTH_ENABLED=true`, le hub (`HUB_ENABLED`), Lineup sur un iPhone ou un iPad | [apple-health.md](apple-health.md) |
| Objectifs et activité | quelques objectifs à long terme avec des anneaux de progression, et l'activité de la semaine d'un coup d'œil, dans Lineup | `GOALS_ENABLED=true`, le hub (`HUB_ENABLED`) ; des séances, Withings ou le journal alimentaire pour mesurer | [goals.md](goals.md) |
| Projets | de longues tâches (vacances, un itinéraire, un déménagement) planifiées en étapes datées dans Lineup : l'assistant propose, vous validez, chaque étape devient un rappel ; il ne réserve ni ne paie | `PROJECTS_ENABLED=true`, le hub (`HUB_ENABLED`), un dépôt de notes (`NOTES_REPO`) pour les rappels | [projects.md](projects.md) |
| Journal alimentaire | des repas notés dans Lineup ou dits dans la discussion, estimés par le modèle, avec les totaux du jour face à vos objectifs et un mot sur son équilibre | `MEALS_ENABLED=true`, le hub (`HUB_ENABLED`), un modèle qui lit les images | [meals.md](meals.md) |
| Veilles | une recherche ou un prix suivi sur plusieurs sites (un appartement, un objet, une voiture, un voyage, un hôtel), dit seulement quand quelque chose change ; chaque offre dans Lineup | `WATCHES_ENABLED=true` ; une recherche web pour « n'importe quel site » ; le hub pour l'écran | [watches.md](watches.md) |
| Où vous êtes | « où suis-je ? », « où est mon téléphone ? », où vous étiez, en séjours ; des tâches qui tournent quand vous arrivez quelque part ou en partez | `LOCATION_ENABLED=true`, le hub (`HUB_ENABLED`), Lineup sur votre téléphone | [location.md](location.md) |
| Sessions de code | vos sessions Claude Code de chaque ordinateur listées, lues et cherchées dans Lineup, avec celles qui sont ouvertes | `HUB_SESSIONS=true`, le hub (`HUB_ENABLED`), l'envoyeur appairé sur chaque ordinateur | [sessions.md](../sessions.md) |
| Activité de dev | vos pull requests, demandes de relecture, pipelines et tickets suivis dans Lineup, avec un push quand l'un d'eux vous attend ; approuver et fusionner sur GitHub si vous l'autorisez | `HUB_DEV=true`, le hub (`HUB_ENABLED`), un dépôt de notes que le skill pr-watch synchronise | [dev-activity.md](../dev-activity.md) |

### Connecteurs et hébergement

| Fonction | Ce que ça vous donne | Ce qu'il faut | Page |
|---|---|---|---|
| Connecteurs | n'importe quel service avec un serveur MCP (une banque, un outil de comptabilité, un fournisseur cloud) : lu librement, modifié seulement sur votre oui | l'adresse du serveur et une connexion | [connectors.md](../connectors.md) |
| Plugins | du code Python à vous : des outils, des boucles, des routes, des mots pour ses instructions, et un fichier de persona, sans fork. Pour les personnes qui codent | un module avec un `setup(ctx)`, `PLUGINS` ou `PLUGINS_DIR` | [plugins.md](../plugins.md) |
| Qonto | un ou plusieurs comptes pro Qonto lus, et leur paperasse (justificatifs, factures clients) sur votre oui ; jamais un paiement | le serveur MCP de Qonto, connecté une fois par organisation | [qonto.md](../qonto.md) |
| Vos serveurs | état, mesures, sauvegardes, projets Docker ; un redémarrage ou un instantané sur votre oui | un jeton d'API chez Hostinger ou Hetzner Cloud (les autres : un connecteur) | [hosting.md](../hosting.md) |
| Placements | votre portefeuille, les plus-values, l'historique de sa valeur et les transactions, en lecture seule ; Trade Republic d'abord | un compte Trade Republic, l'extra `investments` (une API non officielle) | [investments.md](investments.md) |
| Analyses de startups | les documents d'un dossier vérifiés sur le web, un avis et un mémo PDF ; des dossiers comparés et un budget réparti | `STARTUP_REVIEWS_ENABLED`, l'abonnement Claude ou l'API d'Anthropic | [startup-reviews.md](startup-reviews.md) |

### Apps d'Apple

| Fonction | Ce que ça vous donne | Ce qu'il faut | Page |
|---|---|---|---|
| Rappels, Notes, Localiser | rappels lus et écrits, notes lues, appareils retrouvés | une connexion iCloud tapée une fois dans le conteneur de l'agent, l'extra `icloud` | [apple.md](apple.md) |

L'agenda, les contacts et les mails d'iCloud sont sous [mails et agenda](#mails-et-agenda),
iCloud Drive sous [espaces de stockage](#fichiers-et-documents), une Apple TV et les HomePod
sous [appareils de la maison](#appareils-de-la-maison), Siri sous l'étape 5.

### Navigateur à distance

| Fonction | Ce que ça vous donne | Ce qu'il faut | Page |
|---|---|---|---|
| Les sites derrière votre connexion | un vrai Chrome où vous vous connectez depuis un lien ; l'agent y ouvre ensuite des pages, clique et télécharge (un relevé, une facture) | Docker, environ 700 Mo de mémoire, et l'étape 4 avec Caddy, Traefik ou Tailscale | [browser.md](../browser.md) |
| Vu depuis un autre pays | des prix tels qu'un visiteur d'ailleurs les voit | le navigateur à distance et un abonnement VPN | [browser.md](../browser.md#seen-from-another-country-optional) |
| Les sites qui bloquent les serveurs | le navigateur à distance envoie les sites que vous listez par votre VPN, ou par votre connexion de la maison | le VPN ci-dessus, ou une machine Linux à la maison sur votre tailnet (ou un proxy que vous faites tourner à la maison) | [browser.md](../browser.md#sites-that-refuse-a-server) |
| Les sites qui bloquent même ça | un navigateur sur votre propre ordinateur, pour les rares sites dont la protection anti-robot refuse le serveur | un ordinateur à vous sur le même tailnet, Node.js, Python 3 | [private-bridge.md](../private-bridge.md) |

### Tâches de code et revue de nuit

Pour qui code ; éteint par défaut.

| Fonction | Ce que ça vous donne | Ce qu'il faut | Page |
|---|---|---|---|
| Tâches de code | un correctif ou une fonction sur un de vos dépôts GitHub, fait par Claude Code, qui finit en pull request | une discussion ou un canal push, un jeton GitHub limité, un forfait Claude (`compose/coder.yml`) ou l'API d'Anthropic | [jobs.md](../jobs.md) |
| Revue de nuit | une pull request qui corrige ce qui a fait échouer l'agent la veille | les tâches de code et votre propre copie privée de ce dépôt ; lisez la page d'abord | [review.md](../review.md) |

### Plein air

| Fonction | Ce que ça vous donne | Ce qu'il faut | Page |
|---|---|---|---|
| Activités | les prévisions comme chaque activité en a besoin : le vent par spot, le surf par plage, un créneau sec pour un tour à vélo, une course, une randonnée | l'emplacement de votre maison ; des spots pour les sports de vent et le surf | [outdoor.md](outdoor.md) |
| Le vent mesuré maintenant | les relevés des balises, des aéroports ou des stations officielles près de vos spots | un spot ; un identifiant gratuit pour Météo-France | [outdoor.md](outdoor.md#le-vent-mesuré-maintenant) |
| Alertes | un message quand un bon créneau arrive | une discussion ou `NTFY_URL` | [outdoor.md](outdoor.md#alertes) |

### Référence

[settings.md](../settings.md) (chaque réglage), [deployment.md](../deployment.md) (le faire
tourner, ce qui sort du serveur), [secrets.md](../secrets.md) (les secrets dans un
gestionnaire de secrets plutôt que dans `.env`), [subscription.md](subscription.md) (Claude
sur votre forfait), [le modèle de sécurité](README.md#le-modèle-de-sécurité).
