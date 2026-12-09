# Home control: your devices directly, or through Home Assistant

| | |
|---|---|
| **What it does** | Controls the home two ways, alone or together. Directly, with no extra box: Philips Hue lights, a Devialet speaker, a Google TV / Android TV device, an Apple TV and HomePods, a Nuki lock, Netatmo cameras and sensors, a picture now from the home's cameras (Netatmo, any RTSP camera, an Aqara woken and turned), a PetKit feeder and litter box, a connected car (an Audi so far), and who is home from the router (an Orange Livebox so far). Through Home Assistant: every device it knows. On top: what is still on or unlocked when you leave home, and the sentinel's alerts (a new device on the network, motion while you are away, low batteries, devices offline). |
| **What you need** | Directly: per device, its cloud account, or its address on the home network (with a Tailscale subnet router at home when the agent runs elsewhere); three rest on an optional library (`EXTRAS=documents,devices`). Home Assistant: its address and a long-lived token. |
| **Settings** | Per device in the [direct table](#1-direct-integrations); `HA_URL`, `HA_TOKEN` and the `HA_*` filters for [Home Assistant](#2-home-assistant). The wizard's home step asks which way. All of them: settings.md, [the home](settings.md#the-home) and [home devices](settings.md#home-devices). |
| **Check it works** | The startup log lists the device's tools (`list_hue_lights`, `get_lock_state`, Home Assistant's `list_entities`...); ask "which lights are on?". A device whose library is missing is named in the log; `GET /health/ha` says whether Home Assistant answers. |
| **Verified** | Run against the real service, in a private deployment that controls its home without Home Assistant: `navigate_tv` on one Google TV projector with Claude; the car's code on one Audi and one account ([below](#audi-myaudi-an-unofficial-api)); the Livebox reader on one Livebox, and the cameras' pictures on one Netatmo camera and one Aqara camera (woken and turned, EU account); the devices reached from a server through a Tailscale subnet router at home. Not run: the other devices and the sentinel (the test suite only, against simulated ones), `navigate_tv` with other models, other cars and markets, other Livebox models and firmwares; Home Assistant's tools from this repository (against a simulated Home Assistant only). |

## Two ways, side by side

| | Direct integrations | Home Assistant |
|---|---|---|
| Good when | your devices are among the brands below; you want nothing more to run | you already run Home Assistant, or have devices the agent doesn't know (another lock, a thermostat, Zigbee or Matter devices) |
| What runs | the agent alone: it speaks to each device, or to its maker's cloud | Home Assistant, and the agent calls it |
| From a server elsewhere | a Tailscale subnet router at home for the devices on the home network ([below](#reaching-the-home-network)); clouds need nothing | Home Assistant reached across a VPN or its cloud address ([setup.md, step 3](setup.md#3-the-home)) |
| Who is home | the router (`who_is_home`), or Lineup on your phone | a `person` or `device_tracker` entity |

They add up: the agent gets the tools of both, and [both together](#3-both-together) says
how to keep one device under one of them. With neither, the agent still answers, gives the
weather and the briefing, and does everything else on this site.

## 1. Direct integrations

Each device is on when its settings are filled in. Nothing to install at home but, for a
server away from home, one always-on device acting as a subnet router.

| Device | Reached | Needs | Settings | Tools |
|---|---|---|---|---|
| Philips Hue (bridge) | home network | a fixed address; an app key from the bridge's button | `HUE_BRIDGE_URL`, `HUE_APP_KEY` | `list_hue_lights`, `set_hue_lights`, `activate_hue_scene` |
| Devialet Phantom speaker | home network | a fixed address; no login | `DEVIALET_URL`, `DEVIALET_MAX_VOLUME` | `get_speaker_state`, `get_speaker_track`, `control_speaker` |
| Google TV / Android TV (TV, projector, box) | home network | a fixed address; pairing once from home (`scripts/android_tv_pair.py`); the `android-tv` extra | `ANDROID_TV_HOST`, `ANDROID_TV_CLIENT_CERT`, `ANDROID_TV_CLIENT_KEY`; `ANDROID_TV_NAVIGATOR` | `get_tv_state`, `control_tv`; `navigate_tv` |
| Apple TV, HomePods | home network | fixed addresses; a profile and pairing once from home (`scripts/apple_devices.py`); the `apple` extra | `APPLE_DEVICES`, `APPLE_TV_COMPANION_CREDENTIALS`, `APPLE_TV_AIRPLAY_CREDENTIALS` | `get_apple_media_state`, `control_apple_media` |
| Nuki smart lock | Nuki's cloud | a Nuki Bridge or a lock with Wi-Fi or Thread; a Nuki Web API token | `NUKI_API_TOKEN` | `get_lock_state`, `get_lock_activity`, `lock_door`, `unlock_door` |
| Netatmo cameras, weather station, thermostat | Netatmo's cloud | a developer app at dev.netatmo.com; a login once (`scripts/netatmo_login.py`) | `NETATMO_CLIENT_ID`, `NETATMO_CLIENT_SECRET`, `NETATMO_REFRESH_TOKEN` | `get_home_security_status`, `get_camera_events`, `get_netatmo_measures`, `set_camera_monitoring` |
| A connected car (Audi so far) | the maker's cloud, unofficial API | the myAudi account; a login once (`scripts/audi_login.py`) | `CAR_PROVIDER`, `CAR_VIN`, `CAR_REFRESH_TOKEN`, `CAR_CLIENT_ID`, `CAR_PIN`, `CAR_NAME` | `get_car_state`, `get_car_location`, `lock_car`, `unlock_car`, `start_car_heating`, `stop_car_heating` |
| Cameras with an RTSP stream; an Aqara woken and turned | home network; Aqara's cloud, unofficial API | fixed addresses and the stream's login; the `video` extra; for Aqara, a login once (`scripts/aqara_login.py`) | `CAMERAS_RTSP`; `AQARA_TOKEN`, `AQARA_PHONE_ID`, `AQARA_CAMERA_DID`, `AQARA_REGION`, `AQARA_CAMERA` | `take_camera_snapshot` (Netatmo's too), `save_camera_event_media`; `turn_camera` |
| PetKit feeder, litter box | PetKit's cloud | a second PetKit account the devices are shared with; the `petkit` extra | `PETKIT_USERNAME`, `PETKIT_PASSWORD`, `PETKIT_REGION` | `get_pet_devices_status`, `feed_pet_now`, `clean_litter_box_now` |
| The home's router (an Orange Livebox so far), read-only: who is home | home network, unofficial API | its admin password | `ROUTER_PROVIDER`, `ROUTER_URL`, `ROUTER_USERNAME`, `ROUTER_PASSWORD`, `ROUTER_PRESENCE_DEVICES` | `who_is_home`, `list_home_network_devices` |

A brand that is not in this table has no code here: it goes through
[Home Assistant](#2-home-assistant), or a module of its own (each device's section below
says how one is added).

`python3 scripts/setup.py` asks at its home step (and in its menu, `devices`, when run
again): it takes what it can (the Hue bridge, the lock's token, the PetKit account, the
cameras, the router) and names the script to run for the others.

**Who is home, without Home Assistant.** The router says which phones are on the home Wi-Fi
(`who_is_home`, `ROUTER_PRESENCE_DEVICES`), and a phone leaving it can start the
[departure check](#leaving-home) (`DEPARTURE_WIFI_MINUTES`); Lineup on your phone can do the
same from the home zone ([location.md](location.md)). The sentinel's motion-while-away rule
reads the same: the Wi-Fi, Lineup, and a Home Assistant entity when you have one
([the sentinel](#the-sentinel)).

### Optional libraries

Three devices rest on unofficial libraries, pinned to a version known to work and kept
out of the default install:

| Extra | For | Install |
|---|---|---|
| `android-tv` | Google TV / Android TV | `pip install ".[android-tv]"` |
| `apple` | Apple TV and HomePods | `pip install ".[apple]"` |
| `petkit` | PetKit | `pip install ".[petkit]"` |

`devices` is the three together. With Docker, set `EXTRAS=documents,devices` (or
`EXTRAS=documents,petkit,apple`; `documents` is the image's default, see
[documents.md](documents.md)) in `.env` and run `scripts/dc build`. When a device's settings
are filled in but its library is missing, the device stays off and the log says which
extra to install; everything else works as before. These libraries follow what the
vendors' own apps do, which can change without notice: a device may stop answering until
the pinned version is raised.

### Reaching the home network

Devices marked with a cloud are reached over the internet from wherever the agent runs:
nothing to do. Devices marked "home network" are spoken to by their local address, so:

1. **Give each one a fixed address** in your router (a DHCP reservation, or "static lease"),
   since the agent finds a device by its address, not by discovery. Do it again for each
   device you add.
2. **The agent runs at home**: that is all.
3. **The agent runs elsewhere** (a VPS): it needs a way into the home network. With
   Tailscale:
   - Make one always-on device at home a
     [subnet router](https://tailscale.com/kb/1019/subnets) for the home network: an
     Apple TV (the Tailscale app, its subnet router setting), a Raspberry Pi or a Linux
     box (`sudo tailscale up --advertise-routes=192.168.1.0/24`, with IP forwarding on),
     a NAS with Tailscale, a computer that stays on. Use your home network's range
     (the router's address with `.0/24`).
   - Approve the route in Tailscale's admin console (Machines > the device > Edit route
     settings).
   - On the server, add `compose/tailscale.yml` to `COMPOSE_FILE` with `TS_AUTHKEY`, and
     set `TS_EXTRA_ARGS=--accept-routes` in `.env`. The wizard writes these lines when you
     say the home is out of the server's reach.
   - The agent then goes through the sidecar's proxy (`HOME_PROXY_URL`, which defaults
     to `HA_PROXY_URL`, set by `compose/tailscale.yml`). Any other VPN works the same way
     as long as it offers an HTTP proxy that accepts `CONNECT` (WireGuard with a small
     proxy next to it, for instance): put its address in `HOME_PROXY_URL`.

Only TCP goes through such a proxy: discovery (mDNS), Bluetooth and Thread stay at home.
That is why the pairing scripts below run once on a computer **at home**, and why the
Apple devices are described by a profile instead of being discovered.

## 2. Home Assistant

When you already run [Home Assistant](https://www.home-assistant.io/), or have devices the
agent doesn't know, the agent reads and acts through it: `list_entities`,
`get_entity_state`, `call_service`. Its address and a long-lived token
(`HA_URL`, `HA_TOKEN`), and how it is reached from a server elsewhere:
[setup.md, step 3](setup.md#3-the-home).

- The agent only sees the domains in `HA_EXPOSED_DOMAINS` (lights, switches, covers,
  climate, media players, locks...), never an entity of `HA_ENTITY_DENYLIST`.
- Actions on `HA_SENSITIVE_DOMAINS` (locks, alarms, covers) need your yes in a later
  message.
- Who is home comes from a `person` or `device_tracker` entity, which the sentinel's
  motion rule can read beside the Wi-Fi and Lineup (`SENTINEL_PRESENCE_ENTITY`).

## 3. Both together

Set up both and the agent has both sets of tools; each device should be driven by one of
them only, so that "turn off the living room" can't go twice, or half one way:

- **A device the agent drives directly stays out of Home Assistant's view**: list its
  entities in `HA_ENTITY_DENYLIST` (`light.living_room,media_player.tv`), or leave a whole
  domain out of `HA_EXPOSED_DOMAINS` when the direct side covers it (all the lights on a
  Hue bridge, say). The direct device then answers alone.
- **Home Assistant keeps what the agent doesn't know**: the thermostat, the Zigbee
  sensors, a second lock brand.
- **Leaving home** already splits them: the direct devices are checked first, and Home
  Assistant only for the kinds no direct device covers ([leaving home](#leaving-home)).
- **Presence**: the router and Lineup work without Home Assistant; the sentinel's motion
  rule reads them, and Home Assistant's entity too when set.

The sections below are the direct devices, one by one, then what works on top of either
way: leaving home, leaving the car, the sentinel.

## Philips Hue

`HUE_BRIDGE_URL` is the bridge's address (e.g. `http://192.168.1.20`; the Hue app shows
it under Settings > My Hue system). To get `HUE_APP_KEY`, press the round button on the
bridge, then within 30 seconds, from a computer at home:

```bash
curl -s -X POST -d '{"devicetype":"home-agent#server"}' http://<bridge address>/api
```

The answer holds `"username"`: that is the key.

Rooms, lights and scenes are found by the name you say, accents and case aside; a name
shared by a room and a light means the room. On/off, brightness, white temperature and
colour work for a room, a light or the whole home.

## Devialet Phantom

`DEVIALET_URL` is the speaker's address (e.g. `http://192.168.1.51`): its IP Control API
has no login. `DEVIALET_MAX_VOLUME` (70 by default) caps every volume the agent sets, so a
misheard request can't blast the room. Volume, play, pause, mute, next, a physical input
and standby; streaming (AirPlay, Spotify Connect) starts from your phone.

## Google TV / Android TV

Any device that Google's own TV remote app can drive: a television, a projector, a
streaming box or stick. The agent speaks the same protocol (Android TV Remote v2, TLS on
port 6466). Pair it once, from a computer at home:

```bash
pip install -e ".[android-tv]"
python scripts/android_tv_pair.py 192.168.1.60
```

The device shows a code; type it. The script writes `ANDROID_TV_HOST`,
`ANDROID_TV_CLIENT_CERT` and `ANDROID_TV_CLIENT_KEY` to a file: add its lines to `.env`,
restart the agent, delete the file. The device lists "Home agent" among its paired remotes
(Settings > Remotes & accessories), where you can remove it.

- `ANDROID_TV_NAME` is what you call it (`TV`, `projector`): the agent uses that word.
- `ANDROID_TV_MAX_VOLUME` (70) caps every volume the agent sets.
- **Apps**: Netflix, YouTube, Prime Video and Disney+ are known. Add yours, or drop one,
  with `ANDROID_TV_APPS`, a JSON object:

  ```
  ANDROID_TV_APPS={"my tv app": {"package": "com.example.tv", "link": "mytv://"}, "disney+": null}
  ```

  `package` is the app's id (the end of its Play Store address), `link` a deep link that
  opens it. Google TV no longer opens an app from its id alone, so an app without a deep
  link (`"link": null`) is opened from its Play Store page, whose "Open" button has focus.
  Only list such an app when it is installed: on a missing app that button installs it.
- **Live TV**: when one of the apps takes a channel number typed on the remote, name it
  in `ANDROID_TV_CHANNEL_APP` and the agent can put a channel on by number. Give the
  numbers names with `ANDROID_TV_CHANNELS={"news one": 1, "sports two": 12}`. Left empty,
  there is no channel control.
- **Waking from standby**: in standby the remote port closes on many devices, while Google
  Cast keeps listening if the device's energy settings let the network stay on (often
  called "increased" or "optimised" energy mode). The agent then wakes it by launching
  Cast's default receiver, as a phone casting to it would. A device with the network off
  in standby can't be turned on from here.

What works: on/off, opening an app, a live channel, volume, mute, play/pause/stop,
next/previous, home, back. Reaching something *inside* an app (a film, an episode) is
the navigator's job, below; it is off until you set it up.

### Finding and starting something inside an app (`navigate_tv`)

"Put on the latest episode of that series", "start the replay of last night's match":
the remote protocol alone can't do that, since it presses keys without seeing anything.
With `ANDROID_TV_NAVIGATOR=true` the agent gets `navigate_tv`: it hands the goal to a
helper model that looks at the screen (a screenshot and the names the app gives its
elements, both read over ADB), presses the remote's keys, types in search fields, and
stops when the goal is reached or can't be. It takes a minute or two, and at most
`ANDROID_TV_NAVIGATOR_ACTIONS` (25) actions.

Setting it up, once:

1. **The `adb` program where the agent runs.** With Docker: `SYSTEM_PACKAGES=adb` in
   `.env`, then `scripts/dc build`. Without: your system's package (`adb` or
   `android-tools-adb`).
2. **ADB on the device.** Settings > System > About, press *Build* seven times; then
   Developer options > Wireless debugging on. Then, from where the agent runs:

   ```bash
   python scripts/android_tv_adb.py pair <pairing port> <code>   # "Pair device with pairing code"
   python scripts/android_tv_adb.py tcpip <port>                  # the port under "IP address & Port"
   python scripts/android_tv_adb.py check                         # prints the app in front
   ```

   In Docker: `scripts/dc exec -T agent python - check < scripts/android_tv_adb.py`.
   The key stays in `DATA_DIR/android`. Android closes the port when the device
   *restarts* (standby is not a restart): run `tcpip` again then; the pairing stays.
3. `ANDROID_TV_NAVIGATOR=true`, and restart the agent.

Which model drives it:

- With a Claude subscription (`ENGINE=subscription`, [subscription.md](subscription.md))
  it runs on the plan, and on the API only when the plan can't take it (a usage limit).
- Otherwise it runs on your provider's API, whichever it is: the screenshots go through
  the same client as the rest, so an OpenAI-compatible server works as long as the
  model **reads pictures and calls tools**. A text-only model would press keys blind.
- `ANDROID_TV_NAVIGATOR_MODEL` picks the model. Empty, it is a small Claude model with
  Anthropic (fast and cheap is what this job wants: one request per key press or so),
  and `LLM_MODEL` with any other provider.
- If `adb` is missing, or there is neither a subscription nor an API, `navigate_tv`
  stays off and the log says why at startup.

What it may and may not do: the helper only has the remote's keys, text entry, opening
one of the device's apps, and looking. It is told never to buy, rent or sign in, and to
stop when a screen asks for that; that is an instruction to a model, not a lock, so keep
purchases behind a PIN on the device, as you would for a child. What apps show is text
written by others: the helper's report taints the request like a web page would, and
`navigate_tv` itself is an action, so after a read it waits for your yes. A blank
screenshot in a video app means a protected video is playing, which the helper takes
as success when playing was the goal.

What was run for real: this helper was used on one Google TV projector, on the Claude
subscription with the Anthropic API as fallback, before it was published here. Other
providers' models go through the same loop but were not tried on a real screen.

## Apple TV and HomePods

`get_apple_media_state` says whether the Apple TV and each HomePod is on, what plays and
the Apple TV's app in front; `control_apple_media` pauses or plays, or turns the Apple TV
off (sleep). A HomePod can't be turned off, only paused, and one used as the Apple TV's
speakers shows the TV's state. It goes through [pyatv](https://pyatv.dev).

On a computer at home (on macOS the terminal needs Local Network access):

```bash
pip install -e ".[apple]"
python scripts/apple_devices.py profile 192.168.1.61 192.168.1.62   # every device's address
python scripts/apple_devices.py pair 192.168.1.61 Companion         # the Apple TV only
python scripts/apple_devices.py pair 192.168.1.61 AirPlay
```

`profile` prints the value of `APPLE_DEVICES` (one line of JSON: put it in `.env` between
single quotes); each `pair` shows a PIN on the TV, typed at the prompt, and prints the
value of `APPLE_TV_COMPANION_CREDENTIALS`, then `APPLE_TV_AIRPLAY_CREDENTIALS`. HomePods
need no pairing. Run `profile` again after a device changes address.

## Nuki smart lock

The agent drives the lock through the Nuki Web API, so the lock must be reachable from
Nuki's cloud (a Nuki Bridge, or a lock with Wi-Fi or Thread built in) with Nuki Web turned
on in the Nuki app. Sign in at web.nuki.io, open API, generate a token with the smartlock,
action and log permissions, and put it in `NUKI_API_TOKEN`. Some accounts need Nuki's paid
plan for the Web API; the agent says so when Nuki refuses.

- `get_lock_state`: locked or not, the door sensor, the battery.
- `get_lock_activity`: who came and went, and how.
- `lock_door`: locks, and waits up to 15 seconds for the lock to confirm.
- `unlock_door`: never opens on the model's word alone. Without unlock codes it appears
  as a numbered line under the reply and runs on your yes in your next message. With
  them (below), it asks for one.

Only smart locks are driven; an Opener or a Box is listed but never acted on.

### Unlock codes

So that opening the door, or the [car](#car), asks for proof only you have, and no
injected message can open it: either the 6-digit code of an authenticator app, or the letters of a secret phrase at
3 positions the agent draws at random (valid 5 minutes, once).

```bash
pip install "qrcode[pil]"
python scripts/unlock_codes_setup.py --totp --phrase
```

It opens a QR code to scan with the authenticator app, checks a code, asks the phrase
twice without showing it (12 letters or more; positions count letters and digits only, no
spaces, accents or punctuation), and writes `UNLOCK_TOTP_SECRET` and `UNLOCK_PHRASE` to a
file to add to `.env`. Either one alone is fine (`--totp` or `--phrase`). Each code works
once; 5 wrong answers in a row block opening for 15 minutes. With a phrase, every answer
shows 3 of its letters in the conversation: change it now and then (`--phrase` alone).

## Car

`CAR_PROVIDER` names the make of your connected car; the agent then reads it and, when you
allow it, acts on it through the maker's cloud. The tools are the same whatever the make:

- `get_car_state`: locked or not, open doors and windows, range, fuel or battery level,
  mileage, whether it is in use, and what else the maker reports, with when the car last
  reported. A report older than an hour comes flagged as the car's last known state (a car
  underground has no network, so it may say "unlocked" long after you locked it). Where
  the maker allows it, `refresh` first wakes the car and waits up to 90 seconds for a new
  report, at most once per 15 minutes since each wake-up draws on the car's battery; a car
  out of network stays silent, and the last report is given, said as such.
- `get_car_location`: where it is parked, with a map link. Nothing while it is driven.
- `lock_car`, `start_car_heating` (10 to 60 minutes on an Audi, 30 by default) and
  `stop_car_heating`: with the maker's PIN (`CAR_PIN`). They wait up to a minute for the
  car to confirm, and the agent says "done" only once the maker confirms the car carried
  it out; otherwise it says the command was sent and not confirmed yet.
- `unlock_car`: only with [unlock codes](#unlock-codes) set, and only on your code or the
  letters of your phrase, every time. Without unlock codes the tool does not exist. It
  is never left waiting for a yes: after the agent read anything written by others, it is
  refused.

`CAR_NAME` is how you call the car ("the Audi"); empty, it is "the car".

### Audi (myAudi): an unofficial API

Audi is the only make so far. **Audi publishes no API for this.** The agent uses the
private one the myAudi app talks to (CARIAD's), as community projects such as the
`audi_connect_ha` integration worked it out. That means:

- it is unofficial and unsupported: Audi can change it or close it at any update of its
  app, and the car's tools then stop working until the code follows;
- using it may not be allowed by the terms of your myAudi account: read them, and turn
  this on only if you accept that. It is off by default;
- it ran on one car and one account; nothing here was run against other models or
  markets.

To connect, on a computer with a browser (not the server):

```bash
python scripts/audi_login.py --country GB    # the country of your myAudi account
```

It opens Audi's web login (two-factor included), catches the answer on
`http://localhost:8080` (the address the myAudi client is registered with, so the port is
fixed), reads the car once, and writes `CAR_PROVIDER=audi`, `CAR_REFRESH_TOKEN`,
`CAR_CLIENT_ID` and `CAR_VIN` to `car-credentials.env` without showing them. Add those
lines to `.env`, delete the file, and restart the agent. Audi rotates the refresh token on
each use: the live one is kept in `DATA_DIR/car.json`, and a new login replaces it. When
Audi refuses the saved login, the tools say to run the script again.

- `CAR_PIN` is the myAudi S-PIN (the security PIN you chose in the app). Without it the
  agent only reads; with it, it can lock and drive the auxiliary heater, which burns fuel
  and exists only on cars whose myAudi services list it (`services` in `get_car_state`).
- Sign in with the myAudi account the car is on (the app shows it under Profile): a
  browser that remembers another account signs into it silently, and Audi then refuses
  every read of the car.
- The account's list of cars can come back empty even on the right account: the script
  then asks for the VIN, which is all the agent needs.

### Another make

There is no second provider yet: none was written, rather than ship one that was never
run against a car. A maker that publishes a documented API for owners or developers (some
do; check yours) is the better base for the next one, as nothing then rests on an app's
private API. Two ways to add yours:

- If your car is in Home Assistant (many makes have an integration there), the agent
  already reaches it through Home Assistant, with the same rules for what acts.
- Otherwise a make is one module beside `tools/audi.py`: a class that subclasses `Car`
  (`tools/car.py`), sets `vendor`, says in `can()` which of `location`, `refresh`, `lock`,
  `unlock` and `heating` this car and account allow, and writes `state()` (with the keys `Car`
  documents: `locked`, `open_doors`, `range_km`, `battery_percent`...), and the methods
  it can serve. A command returns `SUCCEEDED` only when the maker confirmed the car did
  it, `PENDING` or `SENT` otherwise. Add it to `providers()` in `tools/car.py`, to the
  `CAR_PROVIDER` values in `config.py`, and a login script if it needs one. The tools,
  their rules (what waits for your go, the proof before unlocking, the location kept
  from the web) and their wording come by themselves; `tests/test_car.py` shows a fake
  make in a few lines.

## Router

`ROUTER_PROVIDER` names the home's router; the agent then reads, and only reads, which
devices are on the home network. Nothing changes a setting of the router.

- `who_is_home`: whether given phones are on the home network now, connected since when,
  or when last seen (`ROUTER_PRESENCE_DEVICES` are looked for when none is named). Only the
  name asked for comes back, never the names the router holds. A sleeping phone may drop
  Wi-Fi for a while: "not connected" is a hint, not proof. Who is home is your own data:
  after it, no new site of the agent's own choosing opens in that request.
- `list_home_network_devices`: every device connected now (name, address, MAC, Wi-Fi band
  or guest Wi-Fi, or Ethernet, since when). Device names are written by their owners,
  guests included, so this counts as reading others' text: a write after it waits for
  your go.
- The [sentinel](#the-sentinel)'s new-device rule reads the same router.

The router sits on the home network: from elsewhere the agent reaches it through
`HOME_PROXY_URL`, like the other devices at home ([above](#reaching-the-home-network)).

### Orange Livebox: an unofficial API

The Livebox is the only router so far. **Orange publishes no API for this**: the agent makes
the same JSON calls the Livebox's own web interface makes (at `/ws`), as the Home Assistant
Livebox integration does. It may change with a firmware update, and the tools then say the
box refused until the code follows. Set `ROUTER_PROVIDER=livebox` and `ROUTER_PASSWORD` (the
admin password printed under the box, unless you changed it); `ROUTER_URL` defaults to
`http://192.168.1.1` and `ROUTER_USERNAME` to `admin`. After a few wrong passwords the box
makes you wait before the next try. It ran on one Livebox; other models and firmwares were
not tried.

### Another router

A router is one module beside `tools/livebox.py`: a class with an `admin_url` (where the
user blocks a device, "" when unknown) and `async devices(active_only)` returning
`NetworkDevice`s (`tools/router.py`: MAC address, name, address, `connection` "wifi",
"guest_wifi" or "ethernet", band, whether it is connected now and since when), and a
`connect(http, account)` building it from `RouterAccount` (URL, username, password). Add it to
`providers()` in `tools/router.py` and to the `ROUTER_PROVIDER` values in `config.py`. The
tools, their rules (names kept from the model, presence kept from the web) and the
sentinel's rule come by themselves; `FakeRouter` in `tests/test_router.py` shows one in a
few lines. Many routers (FRITZ!Box, OpenWrt, UniFi) publish a documented API or have a
Home Assistant integration, which is the better base: nothing then rests on a web
interface's private calls.

## Netatmo (cameras, weather station, thermostat)

On dev.netatmo.com, sign in with your Netatmo account, open My apps > Create, and set the
redirect URI to `http://localhost:8586` (the script prints it; `--port` changes it). On a
computer with a browser, run `python scripts/netatmo_login.py` with the app's client id
and secret, sign in on the page it opens and accept. It writes three lines to add to
`.env`. Netatmo may renew the refresh token; the agent keeps the current one in
`DATA_DIR/netatmo.json`.

- `get_home_security_status`: the cameras, on or off, and the people they recognise, at
  home or away.
- `get_camera_events`: who was seen, movement, a camera going offline, with each event's
  id and whether Netatmo kept a picture or a video of it.
- `get_netatmo_measures`: the weather station's modules and each room's thermostat.
- `set_camera_monitoring`: turns a camera's monitoring on or off, always after your yes.

Pictures now and an event's picture or video are the [cameras](#cameras)' tools. They need
the live access (`access_camera`), which the login script asks for since this version: a
login made before it gives events only, and the tools then say to run the script again.

## Cameras

`take_camera_snapshot` takes a picture now from the home's cameras: every Netatmo camera,
by its name in Netatmo, and every camera of `CAMERAS_RTSP`, a camera on the home network
that gives an RTSP stream (most do: check its app for "RTSP" and set a login there). Ask
"is the cat in the lounge?": the agent takes the picture, looks at it (`read_saved_file`)
before saying what it shows, and sends it in the chat unless asked not to;
`send_saved_file` sends one kept earlier. `save_camera_event_media` keeps the picture or
the video (two minutes at most) Netatmo recorded of an event.

```
CAMERAS_RTSP=Lounge=rtsp://user:password@192.168.1.60:554/ch1; Garden=rtsp://...
```

- A stream is read with PyAV: the `video` extra (`EXTRAS=documents,video` with Docker).
  Without it, the RTSP cameras stay off and the log says so.
- From elsewhere the stream goes through `HOME_PROXY_URL`, through a local tunnel the
  agent opens for each picture ([above](#reaching-the-home-network)).
- An RTSP address carries the camera's login and Netatmo's live address opens its camera
  without one: neither is ever shown, written in an error or logged.
- A picture is the user's own data: after it, no new site of the agent's own choosing opens
  in that request.
- A near-black, flat picture is a camera in a privacy mode (lens closed), and is said so
  rather than described; a flat gray one (a lens still opening) is taken again twice, then
  given with a warning.

### An Aqara camera: woken and turned (unofficial)

Some Aqara cameras close their lens in a privacy mode, often while someone is home, and
then give no picture. Through Aqara's cloud the agent can wake such a camera for the
picture and put it back to sleep after, and turn it (`turn_camera`: left, right, up or
down, for up to 8 seconds, then a picture of the new view). **Aqara publishes no API for
this**: the calls are those of Aqara's phone app, as community projects worked them out.
They may change or stop without notice, and using them may not be allowed by Aqara's
terms: read them before turning this on. It ran on one camera and one account (EU); the
US and CN servers were not tried.

On a computer with Python (not necessarily the server):

```bash
python scripts/aqara_login.py --region EU    # EU, US or CN: your Aqara account's region
```

It asks for the account's email and password (an account made with "Sign in with Apple"
needs a password set in the Aqara app first), lists the account's cameras, and writes
`AQARA_TOKEN`, `AQARA_PHONE_ID`, `AQARA_CAMERA_DID` and `AQARA_REGION` to
`aqara-credentials.env` without showing them. Add them to `.env`, with `AQARA_CAMERA` (the camera's name
in `CAMERAS_RTSP`; not needed when it is the only one there), then delete the file. The
password goes to Aqara only and is kept nowhere; signing out of every device in the Aqara
app ends the session, and the tools then say to run the script again.

Waking or turning the camera acts on the home:

- never in a task the agent runs by itself (a picture of an awake camera is fine);
- after the request read others' content, or in a reply quoting a message, it waits for
  your go; `turn_camera` is listed as "Turn the camera "Lounge" left for 3 s";
- the camera is put back to sleep after the picture, even when it fails; it is given
  `CAMERA_WAKE_SECONDS` (5) after waking and `CAMERA_TURN_SECONDS` (3) after a turn to get
  its lens and exposure ready.

## PetKit (feeder and litter box)

The agent reads the feeder and the litter box through PetKit's cloud with the unofficial
`pypetkitapi` library: food level, today's meals and the next one, litter level, waste
bin, the pet's visits and the last cleaning. It can give a meal of 1 to 3 portions or
start a cleaning cycle.

PetKit allows one session per account, so logging in from the agent logs your phone out:
create a second PetKit account, share the feeder and litter box with it from the app, and
put it in `PETKIT_USERNAME` / `PETKIT_PASSWORD`. `PETKIT_REGION` is the account's country
code (`US`, `DE`, `FR`...; `HOME_COUNTRY` when empty). An account created with an emailed
code has no password: set one in the app first.

With a chat channel or `NTFY_URL` set, the supplies are looked at in the daytime every
`PETKIT_CHECK_MINUTES` (180) and a message is sent only when something needs doing: the
litter under `PETKIT_LITTER_ALERT_PERCENT` (50) and the food under
`PETKIT_FOOD_ALERT_PERCENT` (45, or the feeder's own low flag when it gives no level),
once each, again only after the level came back up; the waste bin full at once and then
every `PETKIT_BIN_REMIND_MINUTES` (120) until the box says it is empty, or until you tap
"✅ Emptied" under a reminder in a main chat (each reminder comes there as a one-tap
choice; a push takes no answer). Nothing is read or
sent between `PETKIT_QUIET_START` and `PETKIT_QUIET_END` (22 to 8 h).
`PETKIT_ALERTS=false` turns the watch off.

## Leaving home

`POST /v1/departure` tells the agent you just left. It reads the devices that are set up,
whichever they are, and answers with what it found, every word written by the code:

```
🏠 You left, but:
🔓 "Front door" is not locked.
💡 2 light(s) on: Kitchen, Hall.

Waiting for your go ("yes", or "yes except 2"):
1. Lock "Front door"
2. Turn off the lights
```

`reply` is empty when everything is locked and off. Nothing is locked or turned off by
the check itself: each fix waits, like any other write, for your yes in the same
conversation (`conversation_id`, `default` unless you send one), kept for
`CHAT_CONVERSATION_TTL_SECONDS` (12 hours).
`"push": true` also sends the message through ntfy, `"deliver": "chat"` in your chat
([chat.md](chat.md)).

What is checked:

- directly driven devices: a Nuki lock (not locked; a door left open is said but not
  offered, as the bolt would close on nothing; a lock that can't be read is always said),
  Hue lights on, the Devialet speaker playing, the Android TV device on, an Apple TV on, a
  HomePod playing. A Hue light you had the agent turn on in the last 12 hours (in your own
  request, not a task's) is on on purpose, for a pet or to look lived in: it is neither
  listed nor turned off, and the other lights are then offered one by one;
- Home Assistant, for each kind no direct device covers: lights on (`light`), media
  players playing (`media_player`), locks unlocked (`lock`). A Home Assistant lock is said
  but not offered: locks are a sensitive domain there, so ask for it in your own words
  and confirm.

Who calls it is up to you:

- an iPhone: `python scripts/build_shortcuts.py ... --departure` builds a **Leaving home**
  Shortcut, run by a personal automation when you leave
  ([siri-shortcut.md](siri-shortcut.md#leaving-home));
- Home Assistant: an automation on your `person` or `zone` entity calling the endpoint
  with a `rest_command`, with `"push": true`;
- any geofencing app that can send an HTTP request.

`DEPARTURE_CHECK=false` turns the endpoint off.

The agent can also notice by itself that you left, two ways, both off by default:

- **Lineup leaving the home zone** (`DEPARTURE_ON_LEAVING_HOME=true`, with
  [location sharing](location.md)): the phone crossing out of the home zone is a departure.
  A crossing the phone could only send over 30 minutes late starts nothing.
- **Your phone off the home Wi-Fi** (`DEPARTURE_WIFI_MINUTES`, e.g. `20`, with the
  [router](#router)): the phone named `DEPARTURE_WIFI_DEVICE` (else the first of
  `ROUTER_PRESENCE_DEVICES`) gone from the router that long is a departure, a fallback
  for when nothing else called. It is looked at every `DEPARTURE_WIFI_POLL_SECONDS` (2
  minutes), only between `DEPARTURE_WIFI_FROM_HOUR` and `DEPARTURE_WIFI_TO_HOUR` (8 to 22
  h), since a sleeping phone drops the Wi-Fi too, and only once the phone was seen on the
  Wi-Fi since the agent started. A phone whose Wi-Fi you turned off at home drops off the
  router too, so with [Lineup sharing its position](location.md) the agent then looks at
  Lineup's last word: a position or home-zone crossing from after the phone left the Wi-Fi
  (or from the last 15 minutes) that places it at home holds the departure back. Away, or
  too vague, and the Wi-Fi decides as above. Too old or none at all: the agent first asks
  Lineup on the phone for a fresh position, with a silent push (no banner, no sound; it needs
  [pushes](hub.md) on), once per time off the Wi-Fi, and waits up to
  `DEPARTURE_LOCATE_SECONDS` (60) for the answer. At home, nothing is said; away, or no
  answer in time (a Lineup too old to answer, the phone off, location allowed only "While
  Using"), and the Wi-Fi decides as above. Find My is not asked: its
  login lapses too often to be counted on. A Livebox that does not answer is asked once more a
  second later; out of reach for 30 minutes in those hours, the agent tells you once that
  this fallback is paused, and once more when the router answers again.

The check is then said in your chat, else through ntfy (it needs one of them), each fix
waiting for your yes there as above. With either on, one departure gives one check,
whichever sees it first (the automation, Lineup or the Wi-Fi): the next one waits until the
phone is back on the Wi-Fi for 10 minutes or, without the Wi-Fi watch, for 30 minutes.
Lineup's places then show the check as a task of home, "Check the home", whose switch turns
every departure check off (the endpoint's too) until you turn it on again; it cannot be
changed or deleted. The departure under way and that switch are kept in
`DATA_DIR/departure.json`. Both ways are in Lineup's Settings > Features too
(`leaving_home`, `leaving_home_wifi`), applied at the server's next start. Checked by the
test suite only, against simulated devices, router and app; ported from a private
deployment where both run daily with one router brand. The silent push asking for a
position was not yet run against a real iPhone.

### Leaving the car

With a [car](#car) set up, `POST /v1/car-left` does the same for the car, called when your
phone lets go of it (CarPlay or the car's Bluetooth disconnecting;
[siri-shortcut.md](siri-shortcut.md#leaving-the-car) shows the automations). It answers
`202` at once and checks in the background:

- it waits `CAR_LEFT_WAIT_SECONDS` (3 minutes), the time for the car to report that it is
  parked and locked; a report older than the moment the phone let go is never trusted, so
  the car is woken once for a fresh one where the maker allows it;
- nothing is said when the car is locked and shut, when it is still in use (a passenger
  kept it on), or when it has no parked position (it is being driven: the phone only
  dropped its link);
- otherwise one message: unlocked comes with the lock waiting for your yes (not offered
  with a door open, nor without `CAR_PIN`); a door, the trunk or a window left open is
  said, since nothing closes them remotely; a car that sent nothing since (no network
  underground) is said too.

Getting in, a phone may drop Bluetooth for a moment as CarPlay takes over, which would look
like leaving. `POST /v1/car-connected` (the "connects" automations) says a link is up: a
link still or again up when the wait ends stops the check. Both `?link=carplay` and
`?link=bluetooth` are accepted on both endpoints; the two calls of one stop give one check.

The message goes where you send it, as for leaving home (`"deliver": "chat"`, or
`"push": true` with a `conversation_id`); with neither, in your chat, else through ntfy.
With no chat and no ntfy the endpoint answers `503`, as nobody could hear it. What is
waiting (the stop being checked, the links up) is kept in memory: a restart during the
wait loses that one check.

## The sentinel

`SENTINEL=true` starts a watch that runs by itself, in code, and alerts you: in your chat
([chat.md](chat.md)), else through ntfy. It never acts on a device: it reads, and says.
Each rule has its own switch: ask "turn off the sentinel's battery watch" (the
`set_sentinel_rule` tool, which waits for your go after a read) or "what does the
sentinel watch?" (`get_sentinel_status`).

| Rule | Needs | What you get |
|---|---|---|
| Motion while you are away | Netatmo cameras, and one way to know you are away: [Lineup sharing its position](location.md) with a home zone, the [Wi-Fi departure watch](#leaving-home) or `SENTINEL_PRESENCE_ENTITY` | Every 2 minutes while you are away: a human, a movement or a face nobody named on the cameras (animals, vehicles and known faces left out), with the event's picture and one line describing it. One alert per camera per 10 minutes; the events in between are counted in the next one. |
| Batteries and devices offline | a Nuki lock or Netatmo | Every 15 minutes: a lock's, keypad's or door sensor's critical battery; a Netatmo camera or module offline for over an hour; a module's low battery. Once per issue, again only after it cleared. |
| New device on the network | a [router](#router) | Every 5 minutes: the router's list of connected devices. The first look records every device it knows, silently; then a choice under each new MAC address, "I know it" or "Unknown". Phones use a private address per network: each address is alerted once. "Unknown" says how to block it from the router's own interface (`ROUTER_URL`), and the sentinel blocks nothing. |

Whether you are away comes from the same places as [leaving home](#leaving-home), and any
of them saying away is enough:

- **Lineup**: its latest word, a position or a home-zone crossing, places your phone away
  (it needs the location shared and a home zone, [location.md](location.md)).
- **The Wi-Fi**: the departure watch saw your phone leave the home Wi-Fi
  (`DEPARTURE_WIFI_MINUTES`), until it is back on it, or Lineup has you home since.
- **Home Assistant**, when you have it: `SENTINEL_PRESENCE_ENTITY` names an entity that is
  `home` while you are in (a `person.*` or a `device_tracker.*`); anything else is away,
  from the time it changed. An `unknown` or `unavailable` state counts as home, so a Home
  Assistant restart sends no alert.

The phone often rejoins the Wi-Fi late, so each motion gets Lineup's word first: an entry
into the home zone in the 15 minutes before it, or a position inside the zone from the 30
minutes before it or sent since, is you coming home, and nothing is said (nor later). With
no fresh position at all, Lineup on the phone is asked for one with a silent push, as the
departure watch does (it needs [pushes](hub.md) on, `DEPARTURE_LOCATE_SECONDS`), at most
once per 10 minutes; at home, nothing is said; away or no answer, the alert goes. With none
of the three, the motion rule stays off and says it lacks a presence.

The picture's line comes from `SENTINEL_DESCRIBE_MODEL` (empty: `DRIVE_OCR_MODEL`'s), so
the picture goes to that model's provider, or to Claude Code with a subscription. It must
see images. A description that fails or takes over 20 seconds gives way to Netatmo's own
text.

What the sentinel keeps (`sentinel.json` in `DATA_DIR`): the rules' switches, the last
event seen per home, the devices known and the latest 20 alerts.

Safety: a device's name is written by whoever owns the device. It reaches you as quoted
plain text (one line, no invisible characters, 60 characters at most) and never the model:
`get_sentinel_status` gives counts, rules and times, no name and no picture description.

## Safety

- Like Home Assistant control, the tools that act (lights, speaker, TV, lock, camera
  monitoring, feeding, cleaning) don't run for the rest of a request once it has read
  emails, the calendar or other content written by someone else: they wait for your go
  instead, so a message can't switch your lights or lock you out.
- Opening a door needs your code or your yes, every time (see Nuki above). Turning a
  camera's monitoring off always needs your yes.
- Unlocking the car needs your code, every time, and is never left waiting; locking
  it and its heating wait for your go after a read. Where it is parked is your own
  data, kept from the web like the rest.
- What these accounts report (who came in, what the cameras saw, the pet's day) is your
  own data: after reading it, a web search in the same request waits for your go.
- The track a speaker plays is written by whoever streams: reading it counts as reading
  someone else's text.
