---
source: docs/home-devices.md
source-sha256: cbc9337ed84d3030fc17806cb01eb3d254d44a51463e34d43d142abd8eef252c
---

# La maison : vos appareils en direct, ou par Home Assistant

| | |
|---|---|
| **Ce que ça fait** | Pilote la maison de deux façons, seules ou ensemble. En direct, sans box en plus : les lumières Philips Hue, une enceinte Devialet, un appareil Google TV / Android TV, une Apple TV et des HomePod, une serrure Nuki, les caméras et capteurs Netatmo, une photo prise à l'instant par les caméras de la maison (Netatmo, toute caméra RTSP, une Aqara réveillée et tournée), un distributeur et une litière PetKit, une voiture connectée (une Audi pour l'instant), et qui est à la maison d'après la box (une Livebox d'Orange pour l'instant). Par Home Assistant : tous les appareils qu'il connaît. En plus : ce qui reste allumé ou déverrouillé quand vous partez, et les alertes de la sentinelle (un nouvel appareil sur le réseau, du mouvement pendant votre absence, des piles faibles, des appareils hors ligne). |
| **Ce qu'il vous faut** | En direct : pour chaque appareil, son compte en ligne, ou son adresse sur le réseau de la maison (avec un routeur de sous-réseau Tailscale chez vous quand l'agent tourne ailleurs) ; trois d'entre eux reposent sur une bibliothèque en option (`EXTRAS=documents,devices`). Home Assistant : son adresse et un jeton longue durée. |
| **Réglages** | Pour chaque appareil, dans le [tableau des appareils en direct](#1-appareils-en-direct) ; `HA_URL`, `HA_TOKEN` et les filtres `HA_*` pour [Home Assistant](#2-home-assistant). L'étape « maison » de l'assistant d'installation demande quelle voie choisir. Tous les réglages : settings.md, [la maison](../settings.md#the-home) et [les appareils de la maison](../settings.md#home-devices). |
| **Vérifier que ça marche** | Le journal de démarrage liste les outils de l'appareil (`list_hue_lights`, `get_lock_state`, `list_entities` de Home Assistant...) ; demandez « quelles lumières sont allumées ? ». Un appareil dont la bibliothèque manque est nommé dans le journal ; `GET /health/ha` dit si Home Assistant répond. |
| **Vérifié** | Essayé sur le vrai service, dans une installation privée qui pilote sa maison sans Home Assistant : `navigate_tv` sur un vidéoprojecteur Google TV avec Claude ; le code de la voiture sur une Audi et un compte ([plus bas](#audi-myaudi--une-api-non-officielle)) ; la lecture de la Livebox sur une Livebox, et les photos des caméras sur une caméra Netatmo et une caméra Aqara (réveillée et tournée, compte européen) ; les appareils joints depuis un serveur par un routeur de sous-réseau Tailscale à la maison. Pas essayés : les autres appareils et la sentinelle (seulement la suite de tests, contre des appareils simulés), `navigate_tv` avec d'autres modèles, d'autres voitures et d'autres pays, d'autres modèles et versions de Livebox ; les outils Home Assistant de ce dépôt (seulement contre un Home Assistant simulé). |

## Deux voies, côte à côte

| | En direct | Home Assistant |
|---|---|---|
| Bien quand | vos appareils sont parmi les marques ci-dessous ; vous ne voulez rien faire tourner de plus | vous avez déjà Home Assistant, ou des appareils que l'agent ne connaît pas (une autre serrure, un thermostat, des appareils Zigbee ou Matter) |
| Ce qui tourne | l'agent seul : il parle à chaque appareil, ou au service en ligne de sa marque | Home Assistant, que l'agent appelle |
| Depuis un serveur ailleurs | un routeur de sous-réseau Tailscale à la maison pour les appareils du réseau de la maison ([plus bas](#joindre-le-réseau-de-la-maison)) ; rien pour les services en ligne | Home Assistant joint par un VPN ou par son adresse en ligne ([setup.md, étape 3](setup.md#3-la-maison)) |
| Qui est à la maison | la box (`who_is_home`), ou Lineup sur votre téléphone | une entité `person` ou `device_tracker` |

Les deux s'additionnent : l'agent a les outils des deux, et [les deux ensemble](#3-les-deux-ensemble)
explique comment confier chaque appareil à une seule des deux voies. Sans aucune des deux,
l'assistant répond quand même, donne la météo et le point du matin, et fait tout le reste
de ce site.

## 1. Appareils en direct

Chaque appareil s'allume dès que ses réglages sont remplis. Rien à installer à la maison,
sauf, pour un serveur loin de chez vous, un appareil toujours allumé qui sert de routeur de
sous-réseau.

| Appareil | Joint par | Il faut | Réglages | Outils |
|---|---|---|---|---|
| Philips Hue (pont) | réseau de la maison | une adresse fixe ; une clé d'app obtenue avec le bouton du pont | `HUE_BRIDGE_URL`, `HUE_APP_KEY` | `list_hue_lights`, `set_hue_lights`, `activate_hue_scene` |
| Enceinte Devialet Phantom | réseau de la maison | une adresse fixe ; pas de connexion | `DEVIALET_URL`, `DEVIALET_MAX_VOLUME` | `get_speaker_state`, `get_speaker_track`, `control_speaker` |
| Google TV / Android TV (téléviseur, vidéoprojecteur, boîtier) | réseau de la maison | une adresse fixe ; un appairage une fois depuis la maison (`scripts/android_tv_pair.py`) ; l'extra `android-tv` | `ANDROID_TV_HOST`, `ANDROID_TV_CLIENT_CERT`, `ANDROID_TV_CLIENT_KEY` ; `ANDROID_TV_NAVIGATOR` | `get_tv_state`, `control_tv` ; `navigate_tv` |
| Apple TV, HomePod | réseau de la maison | des adresses fixes ; un profil et un appairage une fois depuis la maison (`scripts/apple_devices.py`) ; l'extra `apple` | `APPLE_DEVICES`, `APPLE_TV_COMPANION_CREDENTIALS`, `APPLE_TV_AIRPLAY_CREDENTIALS` | `get_apple_media_state`, `control_apple_media` |
| Serrure connectée Nuki | service en ligne de Nuki | un Nuki Bridge ou une serrure avec Wi-Fi ou Thread ; un jeton de l'API Nuki Web | `NUKI_API_TOKEN` | `get_lock_state`, `get_lock_activity`, `lock_door`, `unlock_door` |
| Caméras, station météo, thermostat Netatmo | service en ligne de Netatmo | une app de développeur sur dev.netatmo.com ; une connexion une fois (`scripts/netatmo_login.py`) | `NETATMO_CLIENT_ID`, `NETATMO_CLIENT_SECRET`, `NETATMO_REFRESH_TOKEN` | `get_home_security_status`, `get_camera_events`, `get_netatmo_measures`, `set_camera_monitoring` |
| Une voiture connectée (Audi pour l'instant) | service en ligne de la marque, API non officielle | le compte myAudi ; une connexion une fois (`scripts/audi_login.py`) | `CAR_PROVIDER`, `CAR_VIN`, `CAR_REFRESH_TOKEN`, `CAR_CLIENT_ID`, `CAR_PIN`, `CAR_NAME` | `get_car_state`, `get_car_location`, `lock_car`, `unlock_car`, `start_car_heating`, `stop_car_heating` |
| Caméras avec un flux RTSP ; une Aqara réveillée et tournée | réseau de la maison ; service en ligne d'Aqara, API non officielle | des adresses fixes et l'identifiant du flux ; l'extra `video` ; pour Aqara, une connexion une fois (`scripts/aqara_login.py`) | `CAMERAS_RTSP` ; `AQARA_TOKEN`, `AQARA_PHONE_ID`, `AQARA_CAMERA_DID`, `AQARA_REGION`, `AQARA_CAMERA` | `take_camera_snapshot` (celles de Netatmo aussi), `save_camera_event_media` ; `turn_camera` |
| Distributeur, litière PetKit | service en ligne de PetKit | un second compte PetKit avec lequel les appareils sont partagés ; l'extra `petkit` | `PETKIT_USERNAME`, `PETKIT_PASSWORD`, `PETKIT_REGION` | `get_pet_devices_status`, `feed_pet_now`, `clean_litter_box_now` |
| La box de la maison (une Livebox d'Orange pour l'instant), en lecture seule : qui est à la maison | réseau de la maison, API non officielle | son mot de passe d'administration | `ROUTER_PROVIDER`, `ROUTER_URL`, `ROUTER_USERNAME`, `ROUTER_PASSWORD`, `ROUTER_PRESENCE_DEVICES` | `who_is_home`, `list_home_network_devices` |

Une marque absente de ce tableau n'a pas de code ici : elle passe par
[Home Assistant](#2-home-assistant), ou par un module à elle (la partie de chaque appareil,
plus bas, explique comment en ajouter un).

`python3 scripts/setup.py` pose la question à son étape « maison » (et dans son menu,
`devices`, quand vous le relancez) : il prend ce qu'il peut (le pont Hue, le jeton de la
serrure, le compte PetKit, les caméras, la box) et nomme le script à lancer pour les autres.

**Qui est à la maison, sans Home Assistant.** La box dit quels téléphones sont sur le Wi-Fi
de la maison (`who_is_home`, `ROUTER_PRESENCE_DEVICES`), et un téléphone qui le quitte peut
lancer la [vérification au départ](#en-partant-de-la-maison) (`DEPARTURE_WIFI_MINUTES`) ; Lineup sur
votre téléphone peut faire de même à partir de la zone de la maison
([location.md](location.md)). La règle de la sentinelle sur le mouvement pendant votre
absence lit la même chose : le Wi-Fi, Lineup, et une entité Home Assistant si vous en avez
une ([la sentinelle](#la-sentinelle)).

### Bibliothèques en option

Trois appareils reposent sur des bibliothèques non officielles, figées sur une version qui
marche et laissées hors de l'installation par défaut :

| Extra | Pour | Installation |
|---|---|---|
| `android-tv` | Google TV / Android TV | `pip install ".[android-tv]"` |
| `apple` | Apple TV et HomePod | `pip install ".[apple]"` |
| `petkit` | PetKit | `pip install ".[petkit]"` |

`devices` regroupe les trois. Avec Docker, mettez `EXTRAS=documents,devices` (ou
`EXTRAS=documents,petkit,apple` ; `documents` est la valeur par défaut de l'image, voir
[documents.md](documents.md)) dans `.env` et lancez `scripts/dc build`. Quand les réglages
d'un appareil sont remplis mais que sa bibliothèque manque, l'appareil reste éteint et le
journal dit quel extra installer ; tout le reste marche comme avant. Ces bibliothèques
imitent ce que font les apps des fabricants, qui peut changer sans prévenir : un appareil
peut cesser de répondre jusqu'à ce que la version figée soit relevée.

### Joindre le réseau de la maison

Les appareils joints par un service en ligne le sont par internet, où que tourne l'agent :
rien à faire. Les appareils marqués « réseau de la maison » sont joints par leur adresse
locale, donc :

1. **Donnez à chacun une adresse fixe** dans votre box (une réservation DHCP, ou « bail
   statique »), car l'agent trouve un appareil par son adresse, sans le découvrir tout seul.
   Recommencez pour chaque appareil ajouté.
2. **L'agent tourne à la maison** : c'est tout.
3. **L'agent tourne ailleurs** (un VPS) : il lui faut un chemin vers le réseau de la maison.
   Avec Tailscale :
   - Faites d'un appareil toujours allumé à la maison un
     [routeur de sous-réseau](https://tailscale.com/kb/1019/subnets) pour le réseau de la
     maison : une Apple TV (l'app Tailscale, son réglage de routeur de sous-réseau), un
     Raspberry Pi ou une machine Linux
     (`sudo tailscale up --advertise-routes=192.168.1.0/24`, avec le transfert IP activé),
     un NAS avec Tailscale, un ordinateur qui reste allumé. Prenez la plage de votre réseau
     (l'adresse de la box avec `.0/24`).
   - Approuvez la route dans la console d'administration de Tailscale (Machines > l'appareil >
     Edit route settings).
   - Sur le serveur, ajoutez `compose/tailscale.yml` à `COMPOSE_FILE` avec `TS_AUTHKEY`, et
     mettez `TS_EXTRA_ARGS=--accept-routes` dans `.env`. L'assistant d'installation écrit ces
     lignes quand vous dites que la maison est hors de portée du serveur.
   - L'agent passe alors par le proxy du conteneur Tailscale (`HOME_PROXY_URL`, qui vaut par
     défaut `HA_PROXY_URL`, réglé par `compose/tailscale.yml`). Tout autre VPN marche de la
     même façon s'il offre un proxy HTTP qui accepte `CONNECT` (WireGuard avec un petit proxy
     à côté, par exemple) : mettez son adresse dans `HOME_PROXY_URL`.

Seul le TCP passe par un tel proxy : la découverte (mDNS), le Bluetooth et Thread restent à
la maison. C'est pourquoi les scripts d'appairage ci-dessous se lancent une fois sur un
ordinateur **à la maison**, et pourquoi les appareils Apple sont décrits par un profil au
lieu d'être découverts.

## 2. Home Assistant

Quand vous avez déjà [Home Assistant](https://www.home-assistant.io/), ou des appareils que
l'agent ne connaît pas, l'agent lit et agit par lui : `list_entities`, `get_entity_state`,
`call_service`. Son adresse et un jeton longue durée (`HA_URL`, `HA_TOKEN`), et comment le
joindre depuis un serveur ailleurs : [setup.md, étape 3](setup.md#3-la-maison).

- L'assistant ne voit que les domaines de `HA_EXPOSED_DOMAINS` (lumières, interrupteurs,
  volets, chauffage, lecteurs multimédias, serrures...), jamais une entité de
  `HA_ENTITY_DENYLIST`.
- Les actions sur `HA_SENSITIVE_DOMAINS` (serrures, alarmes, volets) demandent votre oui
  dans un message suivant.
- Qui est à la maison vient d'une entité `person` ou `device_tracker`, que la règle de
  mouvement de la sentinelle peut lire en plus du Wi-Fi et de Lineup
  (`SENTINEL_PRESENCE_ENTITY`).

## 3. Les deux ensemble

Configurez les deux et l'assistant a les deux jeux d'outils ; chaque appareil devrait être
piloté par une seule des deux voies, pour que « éteins le salon » ne parte pas deux fois, ou
à moitié d'un côté :

- **Un appareil que l'agent pilote en direct reste hors de vue de Home Assistant** : listez
  ses entités dans `HA_ENTITY_DENYLIST` (`light.living_room,media_player.tv`), ou laissez
  tout un domaine hors de `HA_EXPOSED_DOMAINS` quand le côté direct le couvre (toutes les
  lumières d'un pont Hue, par exemple). L'appareil en direct répond alors seul.
- **Home Assistant garde ce que l'agent ne connaît pas** : le thermostat, les capteurs
  Zigbee, une serrure d'une autre marque.
- **Le départ de la maison** les répartit déjà : les appareils en direct sont vérifiés
  d'abord, et Home Assistant seulement pour les types qu'aucun appareil en direct ne couvre
  ([en partant de la maison](#en-partant-de-la-maison)).
- **La présence** : la box et Lineup marchent sans Home Assistant ; la règle de mouvement de
  la sentinelle les lit, et l'entité de Home Assistant aussi quand elle est réglée.

Les parties qui suivent présentent les appareils en direct, un par un, puis ce qui marche
par-dessus l'une ou l'autre voie : le départ de la maison, le départ de la voiture, la
sentinelle.

## Philips Hue

`HUE_BRIDGE_URL` est l'adresse du pont (par exemple `http://192.168.1.20` ; l'app Hue
l'affiche sous Settings > My Hue system). Pour obtenir `HUE_APP_KEY`, appuyez sur le bouton
rond du pont, puis dans les 30 secondes, depuis un ordinateur à la maison :

```bash
curl -s -X POST -d '{"devicetype":"home-agent#server"}' http://<bridge address>/api
```

La réponse contient `"username"` : c'est la clé.

Les pièces, les lumières et les scènes sont trouvées par le nom que vous dites, sans tenir
compte des accents ni des majuscules ; un nom porté à la fois par une pièce et une lumière
désigne la pièce. Allumer, éteindre, la luminosité, la température du blanc et la couleur
marchent pour une pièce, une lumière ou toute la maison.

## Devialet Phantom

`DEVIALET_URL` est l'adresse de l'enceinte (par exemple `http://192.168.1.51`) : son API IP
Control n'a pas de connexion. `DEVIALET_MAX_VOLUME` (70 par défaut) plafonne chaque volume
que règle l'assistant, pour qu'une demande mal comprise ne fasse pas trembler la pièce.
Volume, lecture, pause, muet, suivant, une entrée physique et la veille ; la diffusion
(AirPlay, Spotify Connect) se lance depuis votre téléphone.

## Google TV / Android TV

Tout appareil que l'app télécommande de Google sait piloter : un téléviseur, un
vidéoprojecteur, un boîtier ou une clé de streaming. L'agent parle le même protocole
(Android TV Remote v2, TLS sur le port 6466). Appairez-le une fois, depuis un ordinateur à
la maison :

```bash
pip install -e ".[android-tv]"
python scripts/android_tv_pair.py 192.168.1.60
```

L'appareil affiche un code ; tapez-le. Le script écrit `ANDROID_TV_HOST`,
`ANDROID_TV_CLIENT_CERT` et `ANDROID_TV_CLIENT_KEY` dans un fichier : ajoutez ses lignes à
`.env`, redémarrez l'agent, supprimez le fichier. L'appareil liste « Home agent » parmi ses
télécommandes appairées (Settings > Remotes & accessories), où vous pouvez la retirer.

- `ANDROID_TV_NAME` est le nom que vous lui donnez (`TV`, `projector`) : l'assistant
  emploie ce mot.
- `ANDROID_TV_MAX_VOLUME` (70) plafonne chaque volume que règle l'assistant.
- **Les apps** : Netflix, YouTube, Prime Video et Disney+ sont connues. Ajoutez les vôtres,
  ou retirez-en une, avec `ANDROID_TV_APPS`, un objet JSON :

  ```
  ANDROID_TV_APPS={"my tv app": {"package": "com.example.tv", "link": "mytv://"}, "disney+": null}
  ```

  `package` est l'identifiant de l'app (la fin de son adresse sur le Play Store), `link` un
  lien profond qui l'ouvre. Google TV n'ouvre plus une app à partir de son seul identifiant :
  une app sans lien profond (`"link": null`) s'ouvre donc depuis sa page du Play Store, dont
  le bouton « Ouvrir » a le focus. Ne listez une telle app que si elle est installée : sur
  une app absente, ce bouton l'installe.
- **La télé en direct** : quand une des apps accepte un numéro de chaîne tapé sur la
  télécommande, nommez-la dans `ANDROID_TV_CHANNEL_APP` et l'assistant peut mettre une
  chaîne par son numéro. Donnez des noms aux numéros avec
  `ANDROID_TV_CHANNELS={"news one": 1, "sports two": 12}`. Laissé vide, il n'y a pas de
  choix de chaîne.
- **Sortir de veille** : en veille, le port de la télécommande se ferme sur beaucoup
  d'appareils, alors que Google Cast reste à l'écoute si les réglages d'énergie de
  l'appareil gardent le réseau allumé (souvent appelé mode d'énergie « accru » ou
  « optimisé »). L'agent le réveille alors en lançant le récepteur par défaut de Cast, comme
  le ferait un téléphone qui diffuse vers lui. Un appareil dont le réseau est coupé en veille
  ne peut pas être allumé d'ici.

Ce qui marche : allumer et éteindre, ouvrir une app, une chaîne en direct, le volume, le
muet, lecture/pause/arrêt, suivant/précédent, accueil, retour. Atteindre quelque chose *dans*
une app (un film, un épisode) est le travail du navigateur à l'écran, ci-dessous ; il reste
éteint tant que vous ne l'avez pas configuré.

### Trouver et lancer quelque chose dans une app (`navigate_tv`)

« Mets le dernier épisode de cette série », « lance le replay du match d'hier soir » : le
protocole de la télécommande seul ne sait pas le faire, car il appuie sur des touches sans
rien voir. Avec `ANDROID_TV_NAVIGATOR=true`, l'assistant a `navigate_tv` : il confie le but
à un modèle d'appoint qui regarde l'écran (une capture et les noms que l'app donne à ses
éléments, tous deux lus par ADB), appuie sur les touches de la télécommande, tape dans les
champs de recherche, et s'arrête quand le but est atteint ou ne peut pas l'être. Cela prend
une minute ou deux, et au plus `ANDROID_TV_NAVIGATOR_ACTIONS` (25) actions.

Pour le configurer, une fois :

1. **Le programme `adb` là où tourne l'agent.** Avec Docker : `SYSTEM_PACKAGES=adb` dans
   `.env`, puis `scripts/dc build`. Sans Docker : le paquet de votre système (`adb` ou
   `android-tools-adb`).
2. **ADB sur l'appareil.** Settings > System > About, appuyez sept fois sur *Build* ; puis
   Developer options > Wireless debugging activé. Ensuite, depuis là où tourne l'agent :

   ```bash
   python scripts/android_tv_adb.py pair <pairing port> <code>   # "Pair device with pairing code"
   python scripts/android_tv_adb.py tcpip <port>                  # the port under "IP address & Port"
   python scripts/android_tv_adb.py check                         # prints the app in front
   ```

   Dans Docker : `scripts/dc exec -T agent python - check < scripts/android_tv_adb.py`.
   La clé reste dans `DATA_DIR/android`. Android ferme le port quand l'appareil
   *redémarre* (la veille n'est pas un redémarrage) : relancez alors `tcpip` ; l'appairage
   reste.
3. `ANDROID_TV_NAVIGATOR=true`, et redémarrez l'agent.

Quel modèle le pilote :

- Avec un abonnement Claude (`ENGINE=subscription`, [subscription.md](subscription.md)), il
  tourne sur l'abonnement, et sur l'API seulement quand l'abonnement ne peut pas le prendre
  (une limite d'usage).
- Sinon, il tourne sur l'API de votre fournisseur, quel qu'il soit : les captures passent
  par le même client que le reste, donc un serveur compatible OpenAI marche, pourvu que le
  modèle **lise les images et appelle des outils**. Un modèle qui ne lit que du texte
  appuierait sur les touches à l'aveugle.
- `ANDROID_TV_NAVIGATOR_MODEL` choisit le modèle. Vide, c'est un petit modèle Claude avec
  Anthropic (rapide et bon marché, c'est ce qu'il faut ici : environ une requête par
  touche), et `LLM_MODEL` avec tout autre fournisseur.
- Si `adb` manque, ou s'il n'y a ni abonnement ni API, `navigate_tv` reste éteint et le
  journal dit pourquoi au démarrage.

Ce qu'il peut faire et ne pas faire : le modèle d'appoint n'a que les touches de la
télécommande, la saisie de texte, l'ouverture d'une des apps de l'appareil et le regard. Il
a pour consigne de ne jamais acheter, louer ou se connecter, et de s'arrêter quand un écran
le demande ; c'est une consigne donnée à un modèle, pas un verrou : gardez donc les achats
derrière un code sur l'appareil, comme vous le feriez pour un enfant. Ce que montrent les
apps est du texte écrit par d'autres : le compte rendu du modèle d'appoint fait de la demande,
comme le ferait une page web, une demande qui a lu un contenu extérieur (un mail, une page
web…), dite *non sûre*, et `navigate_tv` est lui-même une action : après une lecture,
il attend donc votre oui. Une capture vide dans une app vidéo signifie qu'une vidéo protégée
est en lecture, ce que le modèle d'appoint prend pour une réussite quand le but était de
lancer la lecture.

Ce qui a été essayé pour de vrai : ce modèle d'appoint a servi sur un vidéoprojecteur
Google TV, sur l'abonnement Claude avec l'API d'Anthropic en secours, avant d'être publié
ici. Les modèles des autres fournisseurs passent par la même boucle mais n'ont pas été
essayés sur un vrai écran.

## Apple TV et HomePod

`get_apple_media_state` dit si l'Apple TV et chaque HomePod sont allumés, ce qui joue et
l'app au premier plan sur l'Apple TV ; `control_apple_media` met en pause ou relance, ou
éteint l'Apple TV (veille). Un HomePod ne s'éteint pas, il se met seulement en pause, et
celui qui sert d'enceinte à l'Apple TV montre l'état de la télé. Tout passe par
[pyatv](https://pyatv.dev).

Sur un ordinateur à la maison (sur macOS, le terminal a besoin de l'accès au réseau local) :

```bash
pip install -e ".[apple]"
python scripts/apple_devices.py profile 192.168.1.61 192.168.1.62   # every device's address
python scripts/apple_devices.py pair 192.168.1.61 Companion         # the Apple TV only
python scripts/apple_devices.py pair 192.168.1.61 AirPlay
```

`profile` affiche la valeur de `APPLE_DEVICES` (une ligne de JSON : mettez-la dans `.env`
entre apostrophes simples) ; chaque `pair` affiche un code sur la télé, à taper à l'invite,
puis affiche la valeur de `APPLE_TV_COMPANION_CREDENTIALS`, puis de
`APPLE_TV_AIRPLAY_CREDENTIALS`. Les HomePod n'ont pas besoin d'appairage. Relancez `profile`
quand un appareil change d'adresse.

## Serrure connectée Nuki

L'agent pilote la serrure par l'API Nuki Web : la serrure doit donc être joignable depuis le
service en ligne de Nuki (un Nuki Bridge, ou une serrure avec Wi-Fi ou Thread intégré), avec
Nuki Web activé dans l'app Nuki. Connectez-vous sur web.nuki.io, ouvrez API, créez un jeton
avec les droits smartlock, action et log, et mettez-le dans `NUKI_API_TOKEN`. Certains
comptes ont besoin de l'offre payante de Nuki pour l'API Web ; l'assistant le dit quand Nuki
refuse.

- `get_lock_state` : verrouillée ou non, le capteur de porte, la pile.
- `get_lock_activity` : qui est entré et sorti, et comment.
- `lock_door` : verrouille, et attend jusqu'à 15 secondes que la serrure confirme.
- `unlock_door` : n'ouvre jamais sur la seule parole du modèle. Sans codes d'ouverture,
  l'ouverture apparaît comme une ligne numérotée sous la réponse et se fait sur votre oui
  dans votre message suivant. Avec eux (ci-dessous), elle en demande un.

Seules les serrures sont pilotées ; un Opener ou une Box est listé mais jamais actionné.

### Codes d'ouverture

Pour qu'ouvrir la porte, ou la [voiture](#voiture), demande une preuve que vous seul avez, et
qu'aucun message glissé ne puisse l'ouvrir : soit le code à 6 chiffres d'une app
d'authentification, soit les lettres d'une phrase secrète à 3 positions que l'agent tire au
hasard (valable 5 minutes, une fois).

```bash
pip install "qrcode[pil]"
python scripts/unlock_codes_setup.py --totp --phrase
```

Le script ouvre un QR code à scanner avec l'app d'authentification, vérifie un code, demande
la phrase deux fois sans l'afficher (12 lettres ou plus ; les positions ne comptent que les
lettres et les chiffres, sans espaces, accents ni ponctuation), et écrit
`UNLOCK_TOTP_SECRET` et `UNLOCK_PHRASE` dans un fichier à ajouter à `.env`. L'un des deux
seul suffit (`--totp` ou `--phrase`). Chaque code ne sert qu'une fois ; 5 mauvaises réponses
de suite bloquent l'ouverture pendant 15 minutes. Avec une phrase, chaque réponse montre 3 de
ses lettres dans la conversation : changez-la de temps en temps (`--phrase` seul).

## Voiture

`CAR_PROVIDER` nomme la marque de votre voiture connectée ; l'agent la lit alors et, quand
vous l'y autorisez, agit sur elle par le service en ligne de la marque. Les outils sont les
mêmes quelle que soit la marque :

- `get_car_state` : verrouillée ou non, portes et fenêtres ouvertes, autonomie, niveau de
  carburant ou de batterie, kilométrage, si elle est en marche, et ce que la marque donne
  d'autre, avec l'heure du dernier relevé de la voiture. Un relevé de plus d'une heure est
  signalé comme le dernier état connu de la voiture (une voiture en sous-sol n'a pas de
  réseau : elle peut dire « déverrouillée » longtemps après que vous l'avez verrouillée).
  Quand la marque le permet, `refresh` réveille d'abord la voiture et attend jusqu'à 90
  secondes un nouveau relevé, au plus une fois par quart d'heure, car chaque réveil puise
  dans la batterie de la voiture ; une voiture sans réseau ne répond pas, et le dernier
  relevé est donné, présenté comme tel.
- `get_car_location` : où elle est garée, avec un lien vers la carte. Rien pendant qu'elle
  roule.
- `lock_car`, `start_car_heating` (10 à 60 minutes sur une Audi, 30 par défaut) et
  `stop_car_heating` : avec le code de la marque (`CAR_PIN`). Ils attendent jusqu'à une
  minute que la voiture confirme, et l'assistant ne dit « c'est fait » qu'une fois que la
  marque confirme que la voiture l'a exécuté ; sinon, il dit que l'ordre est parti et n'est
  pas encore confirmé.
- `unlock_car` : seulement avec des [codes d'ouverture](#codes-douverture) configurés, et
  seulement sur votre code ou les lettres de votre phrase, à chaque fois. Sans codes
  d'ouverture, l'outil n'existe pas. Il n'est jamais mis en attente d'un oui : après que
  l'assistant a lu quoi que ce soit écrit par d'autres, il est refusé.

`CAR_NAME` est le nom que vous donnez à la voiture (« l'Audi ») ; vide, c'est « la
voiture ».

### Audi (myAudi) : une API non officielle

Audi est la seule marque pour l'instant. **Audi ne publie aucune API pour cela.** L'agent
utilise l'API privée avec laquelle parle l'app myAudi (celle de CARIAD), telle que des
projets communautaires comme l'intégration `audi_connect_ha` l'ont décryptée. Cela veut
dire :

- elle est non officielle et sans support : Audi peut la changer ou la fermer à n'importe
  quelle mise à jour de son app, et les outils de la voiture cessent alors de marcher
  jusqu'à ce que le code suive ;
- l'utiliser n'est peut-être pas permis par les conditions de votre compte myAudi :
  lisez-les, et n'activez cela que si vous l'acceptez. C'est éteint par défaut ;
- elle a tourné sur une voiture et un compte ; rien ici n'a été essayé sur d'autres modèles
  ou d'autres pays.

Pour la connecter, sur un ordinateur avec un navigateur (pas le serveur) :

```bash
python scripts/audi_login.py --country GB    # the country of your myAudi account
```

Le script ouvre la page de connexion d'Audi (double authentification comprise), récupère la
réponse sur `http://localhost:8080` (l'adresse sous laquelle le client myAudi est
enregistré, d'où le port fixe), lit la voiture une fois, et écrit `CAR_PROVIDER=audi`,
`CAR_REFRESH_TOKEN`, `CAR_CLIENT_ID` et `CAR_VIN` dans `car-credentials.env` sans les
afficher. Ajoutez ces lignes à `.env`, supprimez le fichier, et redémarrez l'agent. Audi
renouvelle le jeton de rafraîchissement à chaque usage : celui en cours est gardé dans
`DATA_DIR/car.json`, et une nouvelle connexion le remplace. Quand Audi refuse la connexion
enregistrée, les outils disent de relancer le script.

- `CAR_PIN` est le S-PIN myAudi (le code de sécurité choisi dans l'app). Sans lui,
  l'assistant ne fait que lire ; avec lui, il peut verrouiller et piloter le chauffage
  d'appoint, qui consomme du carburant et n'existe que sur les voitures dont les services
  myAudi le listent (`services` dans `get_car_state`).
- Connectez-vous avec le compte myAudi auquel la voiture est rattachée (l'app l'affiche sous
  Profil) : un navigateur qui se souvient d'un autre compte s'y connecte sans rien dire, et
  Audi refuse alors toute lecture de la voiture.
- La liste des voitures du compte peut revenir vide, même sur le bon compte : le script
  demande alors le VIN, qui est tout ce dont l'agent a besoin.

### Une autre marque

Il n'y a pas encore de deuxième marque : aucune n'a été écrite, plutôt que d'en livrer une
jamais essayée sur une voiture. Une marque qui publie une API documentée pour les
propriétaires ou les développeurs (certaines le font ; vérifiez la vôtre) est la meilleure
base pour la suivante, car rien ne repose alors sur l'API privée d'une app. Deux façons
d'ajouter la vôtre :

- Si votre voiture est dans Home Assistant (beaucoup de marques y ont une intégration),
  l'agent la joint déjà par Home Assistant, avec les mêmes règles pour ce qui agit.
- Sinon, une marque est un module à côté de `tools/audi.py` : une classe qui hérite de `Car`
  (`tools/car.py`), fixe `vendor`, dit dans `can()` lesquels de `location`, `refresh`,
  `lock`, `unlock` et `heating` cette voiture et ce compte permettent, écrit `state()` (avec
  les clés que `Car` documente : `locked`, `open_doors`, `range_km`, `battery_percent`...),
  et les méthodes qu'elle sait servir. Un ordre ne renvoie `SUCCEEDED` que si la marque a
  confirmé que la voiture l'a exécuté, `PENDING` ou `SENT` sinon. Ajoutez-la à `providers()`
  dans `tools/car.py`, aux valeurs de `CAR_PROVIDER` dans `config.py`, et un script de
  connexion s'il en faut un. Les outils, leurs règles (ce qui attend votre accord, la preuve
  avant d'ouvrir, la position tenue à l'écart du web) et leurs formulations viennent
  d'eux-mêmes ; `tests/test_car.py` montre une fausse marque en quelques lignes.

## Box

`ROUTER_PROVIDER` nomme la box de la maison ; l'agent lit alors, et ne fait que lire, quels
appareils sont sur le réseau de la maison. Rien ne change un réglage de la box.

- `who_is_home` : si des téléphones donnés sont sur le réseau de la maison maintenant,
  connectés depuis quand, ou quand ils ont été vus pour la dernière fois (ceux de
  `ROUTER_PRESENCE_DEVICES` sont cherchés quand aucun n'est nommé). Seul le nom demandé
  revient, jamais les noms que la box connaît. Un téléphone en veille peut lâcher le Wi-Fi
  un moment : « non connecté » est un indice, pas une preuve. Qui est à la maison fait
  partie de vos données : après cela, aucun nouveau site choisi par l'agent lui-même ne
  s'ouvre dans cette demande.
- `list_home_network_devices` : chaque appareil connecté maintenant (nom, adresse, MAC,
  bande Wi-Fi ou Wi-Fi invité, ou Ethernet, depuis quand). Les noms des appareils sont
  écrits par leurs propriétaires, invités compris : cela compte donc comme lire le texte
  d'autrui, et une écriture qui suit attend votre accord.
- La règle « nouvel appareil » de la [sentinelle](#la-sentinelle) lit la même box.

La box est sur le réseau de la maison : depuis ailleurs, l'agent la joint par
`HOME_PROXY_URL`, comme les autres appareils de la maison
([plus haut](#joindre-le-réseau-de-la-maison)).

### Livebox d'Orange : une API non officielle

La Livebox est la seule box pour l'instant. **Orange ne publie aucune API pour cela** :
l'agent fait les mêmes appels JSON que l'interface web de la Livebox (sur `/ws`), comme le
fait l'intégration Livebox de Home Assistant. Cela peut changer à une mise à jour du
logiciel de la box, et les outils disent alors que la box a refusé jusqu'à ce que le code
suive. Mettez `ROUTER_PROVIDER=livebox` et `ROUTER_PASSWORD` (le mot de passe
d'administration imprimé sous la box, sauf si vous l'avez changé) ; `ROUTER_URL` vaut par
défaut `http://192.168.1.1` et `ROUTER_USERNAME` vaut `admin`. Après quelques mauvais mots
de passe, la box vous fait attendre avant l'essai suivant. Elle a tourné sur une Livebox ;
d'autres modèles et versions n'ont pas été essayés.

### Une autre box

Une box est un module à côté de `tools/livebox.py` : une classe avec un `admin_url` (là où
l'utilisateur bloque un appareil, "" si inconnu) et `async devices(active_only)` qui renvoie
des `NetworkDevice` (`tools/router.py` : adresse MAC, nom, adresse, `connection` "wifi",
"guest_wifi" ou "ethernet", bande, s'il est connecté maintenant et depuis quand), et un
`connect(http, account)` qui la construit à partir de `RouterAccount` (URL, identifiant, mot
de passe). Ajoutez-la à `providers()` dans `tools/router.py` et aux valeurs de
`ROUTER_PROVIDER` dans `config.py`. Les outils, leurs règles (les noms tenus à l'écart du
modèle, la présence tenue à l'écart du web) et la règle de la sentinelle viennent
d'eux-mêmes ; `FakeRouter` dans `tests/test_router.py` en montre une en quelques lignes.
Beaucoup de box et de routeurs (FRITZ!Box, OpenWrt, UniFi) publient une API documentée ou
ont une intégration Home Assistant, ce qui est une meilleure base : rien ne repose alors sur
les appels privés d'une interface web.

## Netatmo (caméras, station météo, thermostat)

Sur dev.netatmo.com, connectez-vous avec votre compte Netatmo, ouvrez My apps > Create, et
mettez l'URI de redirection à `http://localhost:8586` (le script l'affiche ; `--port` la
change). Sur un ordinateur avec un navigateur, lancez `python scripts/netatmo_login.py` avec
l'identifiant client et le secret de l'app, connectez-vous sur la page qu'il ouvre et
acceptez. Il écrit trois lignes à ajouter à `.env`. Netatmo peut renouveler le jeton de
rafraîchissement ; l'agent garde celui en cours dans `DATA_DIR/netatmo.json`.

- `get_home_security_status` : les caméras, allumées ou éteintes, et les personnes qu'elles
  reconnaissent, à la maison ou absentes.
- `get_camera_events` : qui a été vu, un mouvement, une caméra hors ligne, avec
  l'identifiant de chaque événement et si Netatmo en a gardé une photo ou une vidéo.
- `get_netatmo_measures` : les modules de la station météo et le thermostat de chaque pièce.
- `set_camera_monitoring` : active ou coupe la surveillance d'une caméra, toujours après
  votre oui.

Les photos prises à l'instant et la photo ou la vidéo d'un événement sont les outils des
[caméras](#caméras). Ils ont besoin de l'accès en direct (`access_camera`), que le script de
connexion demande depuis cette version : une connexion faite avant ne donne que les
événements, et les outils disent alors de relancer le script.

## Caméras

`take_camera_snapshot` prend une photo à l'instant depuis les caméras de la maison : chaque
caméra Netatmo, par son nom dans Netatmo, et chaque caméra de `CAMERAS_RTSP`, une caméra du
réseau de la maison qui fournit un flux RTSP (la plupart le font : cherchez « RTSP » dans son
app et créez-y un identifiant). Demandez « le chat est dans le salon ? » : l'assistant prend
la photo, la regarde (`read_saved_file`) avant de dire ce qu'elle montre, et l'envoie dans la
discussion sauf si vous demandez le contraire ; `send_saved_file` en renvoie une gardée plus
tôt. `save_camera_event_media` garde la photo ou la vidéo (deux minutes au plus) que Netatmo
a enregistrée d'un événement.

```
CAMERAS_RTSP=Lounge=rtsp://user:password@192.168.1.60:554/ch1; Garden=rtsp://...
```

- Un flux est lu avec PyAV : l'extra `video` (`EXTRAS=documents,video` avec Docker). Sans
  lui, les caméras RTSP restent éteintes et le journal le dit.
- Depuis ailleurs, le flux passe par `HOME_PROXY_URL`, par un tunnel local que l'agent ouvre
  pour chaque photo ([plus haut](#joindre-le-réseau-de-la-maison)).
- Une adresse RTSP contient l'identifiant de la caméra, et l'adresse en direct de Netatmo
  ouvre sa caméra sans identifiant : ni l'une ni l'autre n'est jamais affichée, écrite dans
  une erreur ou notée dans le journal.
- Une photo fait partie de vos données : après elle, aucun nouveau site choisi par l'agent
  lui-même ne s'ouvre dans cette demande.
- Une photo presque noire et uniforme vient d'une caméra en mode confidentialité (objectif
  fermé), et elle est présentée comme telle plutôt que décrite ; une photo grise et uniforme
  (un objectif qui s'ouvre encore) est reprise deux fois, puis donnée avec un avertissement.

### Une caméra Aqara : réveillée et tournée (non officiel)

Certaines caméras Aqara ferment leur objectif en mode confidentialité, souvent quand
quelqu'un est à la maison, et ne donnent alors aucune photo. Par le service en ligne
d'Aqara, l'agent peut réveiller une telle caméra pour la photo puis la rendormir, et la
tourner (`turn_camera` : à gauche, à droite, vers le haut ou vers le bas, jusqu'à 8
secondes, puis une photo de la nouvelle vue). **Aqara ne publie aucune API pour cela** : les
appels sont ceux de l'app Aqara pour téléphone, tels que des projets communautaires les ont
décryptés. Ils peuvent changer ou cesser sans prévenir, et les utiliser n'est peut-être pas
permis par les conditions d'Aqara : lisez-les avant d'activer cela. Cela a tourné sur une
caméra et un compte (Europe) ; les serveurs US et CN n'ont pas été essayés.

Sur un ordinateur avec Python (pas forcément le serveur) :

```bash
python scripts/aqara_login.py --region EU    # EU, US or CN: your Aqara account's region
```

Le script demande l'adresse mail et le mot de passe du compte (un compte créé avec « Se
connecter avec Apple » doit d'abord avoir un mot de passe défini dans l'app Aqara), liste
les caméras du compte, et écrit `AQARA_TOKEN`, `AQARA_PHONE_ID`, `AQARA_CAMERA_DID` et
`AQARA_REGION` dans `aqara-credentials.env` sans les afficher. Ajoutez-les à `.env`, avec
`AQARA_CAMERA` (le nom de la caméra dans `CAMERAS_RTSP` ; inutile quand c'est la seule),
puis supprimez le fichier. Le mot de passe ne va qu'à Aqara et n'est gardé nulle part ; se
déconnecter de tous les appareils dans l'app Aqara met fin à la session, et les outils
disent alors de relancer le script.

Réveiller ou tourner la caméra agit sur la maison :

- jamais dans une tâche que l'assistant fait tout seul (la photo d'une caméra déjà éveillée
  va bien) ;
- quand la demande a lu le contenu d'autrui, ou dans une réponse qui cite un message, cela
  attend votre accord ; `turn_camera` est présenté ainsi : « Tourner la caméra « Lounge »
  vers la gauche pendant 3 s » ;
- la caméra est rendormie après la photo, même en cas d'échec ; elle a
  `CAMERA_WAKE_SECONDS` (5) après le réveil et `CAMERA_TURN_SECONDS` (3) après un mouvement
  pour préparer son objectif et son exposition.

## PetKit (distributeur et litière)

L'agent lit le distributeur et la litière par le service en ligne de PetKit avec la
bibliothèque non officielle `pypetkitapi` : le niveau de croquettes, les repas du jour et le
prochain, le niveau de litière, le bac à déchets, les passages de l'animal et le dernier
nettoyage. Il peut donner un repas de 1 à 3 portions ou lancer un cycle de nettoyage.

PetKit n'accepte qu'une session par compte : se connecter depuis l'agent déconnecte donc
votre téléphone. Créez un second compte PetKit, partagez-lui le distributeur et la litière
depuis l'app, et mettez-le dans `PETKIT_USERNAME` / `PETKIT_PASSWORD`. `PETKIT_REGION` est
le code pays du compte (`US`, `DE`, `FR`... ; `HOME_COUNTRY` s'il est vide). Un compte créé
avec un code reçu par mail n'a pas de mot de passe : définissez-en un dans l'app d'abord.

Avec une discussion ou `NTFY_URL` configuré, les réserves sont regardées en journée toutes
les `PETKIT_CHECK_MINUTES` (180) et un message part seulement quand il y a quelque chose à
faire : la litière sous `PETKIT_LITTER_ALERT_PERCENT` (50) et les croquettes sous
`PETKIT_FOOD_ALERT_PERCENT` (45, ou le signal « bas » du distributeur quand il ne donne pas
de niveau), une fois chacune, puis de nouveau seulement après que le niveau est remonté ; le
bac à déchets plein tout de suite, puis toutes les `PETKIT_BIN_REMIND_MINUTES` (120) jusqu'à
ce que la litière le dise vide, ou jusqu'à ce que vous touchiez « ✅ C'est vidé » sous un
rappel dans une discussion principale (chaque rappel y arrive comme un choix à toucher ; un
push ne prend pas de réponse). Rien n'est lu ni envoyé entre `PETKIT_QUIET_START` et
`PETKIT_QUIET_END` (de 22 h à 8 h). `PETKIT_ALERTS=false` coupe la surveillance.

## En partant de la maison

`POST /v1/departure` dit à l'agent que vous venez de partir. Il lit les appareils
configurés, quels qu'ils soient, et répond avec ce qu'il a trouvé, chaque mot écrit par le
code :

```
🏠 You left, but:
🔓 "Front door" is not locked.
💡 2 light(s) on: Kitchen, Hall.

Waiting for your go ("yes", or "yes except 2"):
1. Lock "Front door"
2. Turn off the lights
```

`reply` est vide quand tout est verrouillé et éteint. La vérification elle-même ne
verrouille ni n'éteint rien : chaque correction attend, comme toute autre écriture, votre
oui dans la même conversation (`conversation_id`, `default` si vous n'en envoyez pas), gardé
pendant `CHAT_CONVERSATION_TTL_SECONDS` (12 heures). `"push": true` envoie aussi le message
par ntfy, `"deliver": "chat"` dans votre discussion ([chat.md](chat.md)).

Ce qui est vérifié :

- les appareils pilotés en direct : une serrure Nuki (non verrouillée ; une porte restée
  ouverte est signalée mais pas proposée, car le pêne se fermerait dans le vide ; une
  serrure illisible est toujours signalée), les lumières Hue allumées, l'enceinte Devialet
  en lecture, l'appareil Android TV allumé, une Apple TV allumée, un HomePod en lecture. Une
  lumière Hue que vous avez fait allumer par l'assistant dans les 12 dernières heures (dans
  votre propre demande, pas dans une tâche) est allumée exprès, pour un animal ou pour faire
  croire à une présence : elle n'est ni listée ni éteinte, et les autres lumières sont alors
  proposées une par une ;
- Home Assistant, pour chaque type qu'aucun appareil en direct ne couvre : les lumières
  allumées (`light`), les lecteurs multimédias en lecture (`media_player`), les serrures
  déverrouillées (`lock`). Une serrure Home Assistant est signalée mais pas proposée : les
  serrures y sont un domaine sensible, donc demandez-le avec vos propres mots et confirmez.

Qui l'appelle, c'est à vous de choisir :

- un iPhone : `python scripts/build_shortcuts.py ... --departure` construit un Raccourci
  **Leaving home**, lancé par une automatisation personnelle quand vous partez
  ([siri-shortcut.md](siri-shortcut.md#en-partant-de-la-maison)) ;
- Home Assistant : une automatisation sur votre entité `person` ou `zone` qui appelle
  l'adresse avec une `rest_command`, avec `"push": true` ;
- toute app de géolocalisation qui sait envoyer une requête HTTP.

`DEPARTURE_CHECK=false` coupe cette adresse.

L'agent peut aussi remarquer tout seul que vous êtes parti, de deux façons, toutes deux
éteintes par défaut :

- **Lineup qui quitte la zone de la maison** (`DEPARTURE_ON_LEAVING_HOME=true`, avec le
  [partage de position](location.md)) : le téléphone qui sort de la zone de la maison
  compte comme un départ. Un passage que le téléphone n'a pu envoyer qu'avec plus de 30
  minutes de retard ne lance rien.
- **Votre téléphone hors du Wi-Fi de la maison** (`DEPARTURE_WIFI_MINUTES`, par exemple
  `20`, avec la [box](#box)) : le téléphone nommé `DEPARTURE_WIFI_DEVICE` (sinon le
  premier de `ROUTER_PRESENCE_DEVICES`) absent de la box aussi longtemps compte comme un
  départ, en secours quand rien d'autre n'a appelé. C'est regardé toutes les
  `DEPARTURE_WIFI_POLL_SECONDS` (2 minutes), seulement entre `DEPARTURE_WIFI_FROM_HOUR` et
  `DEPARTURE_WIFI_TO_HOUR` (de 8 h à 22 h), car un téléphone en veille lâche aussi le Wi-Fi,
  et seulement une fois que le téléphone a été vu sur le Wi-Fi depuis le démarrage de
  l'agent. Un téléphone dont vous avez coupé le Wi-Fi à la maison disparaît aussi de la
  box : avec [Lineup qui partage sa position](location.md), l'agent regarde alors le dernier
  mot de Lineup. Une position ou un passage de la zone de la maison pris après la sortie du
  Wi-Fi (ou dans les 15 dernières minutes) qui place le téléphone à la maison retient le
  départ. À l'extérieur, ou trop vague : le Wi-Fi décide comme ci-dessus. Trop ancien ou
  rien du tout : l'agent demande d'abord une position fraîche à Lineup sur le téléphone, par
  une notification silencieuse (ni bannière ni son ; il faut les [notifications](hub.md)),
  une fois par sortie du Wi-Fi, et attend la réponse jusqu'à `DEPARTURE_LOCATE_SECONDS` (60).
  À la maison, rien n'est dit ; à l'extérieur, ou sans réponse à temps (un Lineup trop
  ancien pour répondre, le téléphone éteint, la localisation permise seulement « Lorsque
  l'app est active »), le Wi-Fi décide comme ci-dessus. Localiser n'est pas interrogé : sa
  connexion expire trop souvent pour qu'on compte dessus. Une Livebox qui ne répond pas est interrogée une fois de
  plus une seconde après ;
  injoignable pendant 30 minutes dans ces heures-là, l'agent vous dit une fois que ce
  secours est en pause, et une fois encore quand la box répond de nouveau.

La vérification est alors dite dans votre discussion, sinon par ntfy (il faut l'un des
deux), chaque correction attendant votre oui là-bas comme plus haut. Avec l'une ou l'autre
façon allumée, un départ donne une seule vérification, quel que soit celui qui le voit en
premier (l'automatisation, Lineup ou le Wi-Fi) : la suivante attend que le téléphone soit
revenu sur le Wi-Fi depuis 10 minutes ou, sans la surveillance du Wi-Fi, 30 minutes. Les
lieux de Lineup montrent alors la vérification comme une tâche de la maison, « Vérifier la
maison », dont l'interrupteur coupe toutes les vérifications au départ (celle de l'adresse
aussi) jusqu'à ce que vous le rallumiez ; elle ne peut être ni modifiée ni supprimée. Le
départ en cours et cet interrupteur sont gardés dans `DATA_DIR/departure.json`. Les deux
façons sont aussi dans Réglages › Fonctionnalités de Lineup (`leaving_home`,
`leaving_home_wifi`), appliquées au prochain démarrage du serveur. Vérifié seulement par la
suite de tests, contre des appareils, une box et une app simulés ; repris d'une installation
privée où les deux tournent chaque jour avec une marque de box. La notification silencieuse
qui demande une position n'a pas encore été essayée sur un vrai iPhone.

### En quittant la voiture

Avec une [voiture](#voiture) configurée, `POST /v1/car-left` fait de même pour la voiture,
appelé quand votre téléphone s'en détache (CarPlay ou le Bluetooth de la voiture qui se
déconnecte ; [siri-shortcut.md](siri-shortcut.md#en-quittant-la-voiture) montre les
automatisations). Il répond `202` tout de suite et vérifie en arrière-plan :

- il attend `CAR_LEFT_WAIT_SECONDS` (3 minutes), le temps que la voiture signale qu'elle est
  garée et verrouillée ; un relevé plus ancien que le moment où le téléphone s'est détaché
  n'est jamais cru, et la voiture est donc réveillée une fois pour un relevé frais quand la
  marque le permet ;
- rien n'est dit quand la voiture est verrouillée et fermée, quand elle est encore en marche
  (un passager l'a laissée allumée), ou quand elle n'a pas de position de stationnement
  (elle roule : le téléphone a seulement perdu sa liaison) ;
- sinon, un seul message : une voiture déverrouillée vient avec le verrouillage qui attend
  votre oui (pas proposé avec une porte ouverte, ni sans `CAR_PIN`) ; une porte, le coffre
  ou une fenêtre resté ouvert est signalé, car rien ne les ferme à distance ; une voiture qui
  n'a rien envoyé depuis (pas de réseau en sous-sol) est signalée aussi.

En montant en voiture, un téléphone peut lâcher le Bluetooth un instant pendant que CarPlay
prend le relais, ce qui ressemblerait à un départ. `POST /v1/car-connected` (les
automatisations « se connecte ») dit qu'une liaison est active : une liaison toujours ou à
nouveau active à la fin de l'attente arrête la vérification. `?link=carplay` et
`?link=bluetooth` sont acceptés sur les deux adresses ; les deux appels d'un même arrêt
donnent une seule vérification.

Le message va là où vous l'envoyez, comme pour le départ de la maison
(`"deliver": "chat"`, ou `"push": true` avec un `conversation_id`) ; sans l'un ni l'autre,
dans votre discussion, sinon par ntfy. Sans discussion ni ntfy, l'adresse répond `503`, car
personne ne pourrait l'entendre. Ce qui attend (l'arrêt en cours de vérification, les
liaisons actives) est gardé en mémoire : un redémarrage pendant l'attente perd cette
vérification-là.

## La sentinelle

`SENTINEL=true` lance une surveillance qui tourne toute seule, dans le code, et vous
alerte : dans votre discussion ([chat.md](chat.md)), sinon par ntfy. Elle n'agit jamais sur
un appareil : elle lit, et elle dit. Chaque règle a son propre interrupteur : demandez
« coupe la surveillance des piles de la sentinelle » (l'outil `set_sentinel_rule`, qui
attend votre accord après une lecture) ou « que surveille la sentinelle ? »
(`get_sentinel_status`).

| Règle | Il faut | Ce que vous recevez |
|---|---|---|
| Mouvement pendant votre absence | des caméras Netatmo, et une façon de savoir que vous êtes absent : [Lineup qui partage sa position](location.md) avec une zone de la maison, la [surveillance du Wi-Fi au départ](#en-partant-de-la-maison) ou `SENTINEL_PRESENCE_ENTITY` | Toutes les 2 minutes pendant votre absence : une personne, un mouvement ou un visage que personne n'a nommé sur les caméras (animaux, véhicules et visages connus exclus), avec la photo de l'événement et une ligne qui la décrit. Une alerte par caméra toutes les 10 minutes ; les événements entre-temps sont comptés dans la suivante. |
| Piles et appareils hors ligne | une serrure Nuki ou Netatmo | Tous les quarts d'heure : la pile critique d'une serrure, d'un clavier ou d'un capteur de porte ; une caméra ou un module Netatmo hors ligne depuis plus d'une heure ; la pile faible d'un module. Une fois par problème, puis de nouveau seulement après qu'il a disparu. |
| Nouvel appareil sur le réseau | une [box](#box) | Toutes les 5 minutes : la liste des appareils connectés de la box. Le premier passage note sans rien dire chaque appareil qu'elle connaît ; ensuite, un choix sous chaque nouvelle adresse MAC, « Je le connais » ou « Inconnu ». Les téléphones utilisent une adresse privée par réseau : chaque adresse est signalée une fois. « Inconnu » explique comment le bloquer depuis l'interface de la box elle-même (`ROUTER_URL`), et la sentinelle ne bloque rien. |

Votre absence vient des mêmes sources que [le départ de la maison](#en-partant-de-la-maison),
et il suffit que l'une d'elles dise absent :

- **Lineup** : son dernier mot, une position ou un passage de la zone de la maison, place
  votre téléphone dehors (il faut la position partagée et une zone de la maison,
  [location.md](location.md)).
- **Le Wi-Fi** : la surveillance du départ a vu votre téléphone quitter le Wi-Fi de la maison
  (`DEPARTURE_WIFI_MINUTES`), jusqu'à ce qu'il le retrouve, ou que Lineup vous place à la
  maison depuis.
- **Home Assistant**, si vous l'avez : `SENTINEL_PRESENCE_ENTITY` nomme une entité qui vaut
  `home` quand vous êtes là (un `person.*` ou un `device_tracker.*`) ; toute autre valeur
  compte comme absent, à partir du moment où elle a changé. Un état `unknown` ou
  `unavailable` compte comme présent, pour qu'un redémarrage de Home Assistant n'envoie pas
  d'alerte.

Le téléphone retrouve souvent le Wi-Fi en retard, alors chaque mouvement passe d'abord par
Lineup : une entrée dans la zone de la maison dans les 15 minutes d'avant, ou une position
dans la zone des 30 minutes d'avant ou envoyée depuis, c'est vous qui rentrez, et rien
n'est dit (ni plus tard). Sans aucune position récente, Lineup sur le téléphone est
interrogé par un push silencieux, comme le fait la surveillance du départ (il faut les
[push](hub.md) activés, `DEPARTURE_LOCATE_SECONDS`), au plus une fois toutes les
10 minutes ; à la maison, rien n'est dit ; dehors ou sans réponse, l'alerte part. Sans
aucune des trois, la règle de mouvement reste éteinte et dit qu'il lui manque une présence.

La ligne qui décrit la photo vient de `SENTINEL_DESCRIBE_MODEL` (vide : celui de
`DRIVE_OCR_MODEL`) : la photo va donc au fournisseur de ce modèle, ou à Claude Code avec un
abonnement. Le modèle doit savoir lire les images. Une description qui échoue ou prend plus
de 20 secondes laisse la place au texte de Netatmo.

Ce que garde la sentinelle (`sentinel.json` dans `DATA_DIR`) : les interrupteurs des règles,
le dernier événement vu par maison, les appareils connus et les 20 dernières alertes.

Sécurité : le nom d'un appareil est écrit par son propriétaire, quel qu'il soit. Il vous
arrive en texte brut cité (une ligne, sans caractère invisible, 60 caractères au plus) et ne
va jamais au modèle : `get_sentinel_status` donne des nombres, des règles et des heures, ni
nom ni description de photo.

## Sécurité

- Comme pour Home Assistant, les outils qui agissent (lumières, enceinte, télé, serrure,
  surveillance des caméras, repas, nettoyage) ne s'exécutent plus pour le reste d'une
  demande une fois qu'elle a lu des mails, l'agenda ou un autre contenu écrit par quelqu'un
  d'autre : ils attendent votre accord, pour qu'un message ne puisse pas allumer vos
  lumières ni vous enfermer dehors.
- Ouvrir une porte demande votre code ou votre oui, à chaque fois (voir Nuki plus haut).
  Couper la surveillance d'une caméra demande toujours votre oui.
- Déverrouiller la voiture demande votre code, à chaque fois, et n'est jamais mis en
  attente ; la verrouiller et la chauffer attendent votre accord après une lecture. L'endroit
  où elle est garée fait partie de vos données, tenu à l'écart du web comme le reste.
- Ce que ces comptes rapportent (qui est entré, ce qu'ont vu les caméras, la journée de
  l'animal) fait partie de vos données : après les avoir lues, une recherche sur le web dans
  la même demande attend votre accord.
- Le morceau que joue une enceinte est écrit par la personne qui diffuse : le lire compte
  comme lire le texte d'autrui.
