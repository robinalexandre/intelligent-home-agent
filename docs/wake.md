# Waking your computers

| | |
|---|---|
| **What it does** | Wakes one of your computers at home when a [handoff that runs by itself](hub.md#handoffs-that-run-by-themselves) is due on it, when a connector that runs on it (the [private bridge](private-bridge.md)) can't reach it, or when you ask. Off by default: nothing is ever woken. |
| **What you need** | The computer at home, on mains power, plugged in by cable for Wake-on-LAN (most laptops don't wake over Wi-Fi) or a Mac with a Bonjour Sleep Proxy on the network (an Apple TV, a HomePod, an AirPort base station). One way to reach the home network: this server on it, [Home Assistant](setup.md#home-assistant), or `HOME_PROXY_URL` ([home-devices.md](home-devices.md)). Optional: the wake service on the computer (`scripts/wake_service_setup.sh`). |
| **Settings** | `WAKE_DEVICES` ([settings.md](settings.md#the-hub-for-the-lineup-app)); asked with the wizard's `wake` item, or in the app: Settings > Features > Wake your computers > Configure. |
| **Check it works** | `wake_device` is in the startup log's tools and `what_i_can_do` lists "Waking for handoffs" as on (with the hub and a notes repository). Put the computer to sleep and ask "wake the desktop": the agent says whether it answered. |
| **Verified** | Not run from this repository: the magic packet, the knock and the wake service's exchange are tested against fakes only (no real socket). The sleep-proxy knock and the wake service ran for real with a Mac in an earlier, private form of this code. Wake-on-LAN and Home Assistant's `wake_on_lan` were never run from here. |

## How a computer is woken

Each computer in `WAKE_DEVICES` says how:

| `method` | Sent by | Works when |
|---|---|---|
| `wol` | this server: a Wake-on-LAN magic packet, a UDP broadcast to port 9 | the server is on the home network. A broadcast never leaves the network it is sent on: a server in the cloud, or reached through a VPN or a proxy, wakes nothing this way. |
| `home_assistant` | Home Assistant, through its [`wake_on_lan`](https://www.home-assistant.io/integrations/wake_on_lan/) integration (add `wake_on_lan:` to its `configuration.yaml`) | Home Assistant is at home and `HA_URL` and `HA_TOKEN` are set: the way for a server elsewhere. |
| `sleep_proxy` | this server: a connection to the computer's `port`, which the network's Bonjour Sleep Proxy answers by waking the Mac | the Mac sleeps on mains power with "Wake for network access" on, a sleep proxy is on the network, and the server reaches the home network (on it, or through `HOME_PROXY_URL`). On battery a Mac ignores the network. |

The computer must allow it: Wake-on-LAN on in its firmware and on its network card (`ethtool -s <card> wol g` on Linux; Energy Saver's "Wake for network access" on a Mac).

**Telling it woke.** With `host` (its fixed address at home: give it a static lease on your router) the agent tries `port` (22, SSH, by default) for up to 90 seconds, sending the packet again every few seconds, and says whether the computer answered. Without `host` it sends the packet once and can't tell.

**The wake service** keeps it awake. A computer woken by the network may go back to sleep within a minute, before anything ran. On the computer, once:

```bash
sh scripts/wake_service_setup.sh --then '<the command that syncs your notes>'
```

(macOS: a LaunchAgent; Linux: a systemd user socket; both run `scripts/wake_service.py` with Python 3.9 or later; Windows is not covered.) It listens on port 8932 (`WAKE_PORT` to change it) while you are logged in, on one address only: the computer's address on the home network by default, or the one `--address` gives (its tailnet address, to reach it over Tailscale). It writes a token to `~/.config/intelligent-home-agent/wake-token` and prints what to add to the computer's entry: `host`, `wake_port` and `wake_token`.

On each connection the service sends a fresh random nonce; the agent answers with HMAC-SHA256 of the nonce and the minutes, keyed by the token, and the service checks it in constant time. The token itself never crosses the network, and an answer someone recorded is worth nothing against the next nonce. A good answer keeps the computer awake the minutes asked (`caffeinate` on macOS, `systemd-inhibit` on Linux, 240 at most), then runs the `--then` command: the sync of your notes, which starts the handoff runs due there. Anything else gets `denied` and the agent says so.

**Updating from the first wake service.** A service set up before the challenge (`wake-service.sh`) waited for the token in clear; the agent no longer sends it, and says "the wake service sends no challenge". Run `sh scripts/wake_service_setup.sh` once more on that computer: it keeps the token, replaces the service and binds it to one address.

## Settings

```
WAKE_DEVICES=[{"name":"desktop","label":"the desktop","machine":"desktop","method":"wol","mac":"00:00:5e:00:53:01","broadcast":"192.168.1.255","host":"192.168.1.50","port":22,"wake_port":8932,"wake_token":"<64 hex characters>"}]
```

- `name`: the short name `wake_device` takes; `label`: what you call it.
- `machine`: its name in the handoff notes' `for:` (its file in the notes repository's `machines/` folder); `name` when empty.
- `mac` (for `wol` and `home_assistant`), `broadcast` (the home network's broadcast address; `255.255.255.255` when empty).
- `host` and `port`: needed for `sleep_proxy`, optional otherwise.
- `connector`: the `MCP_SERVERS` name of a connector that runs on this computer (the private bridge): a call that could not connect wakes the computer and is tried once more. Only a call that provably never left is tried again (the connection or the proxy refused, no answer to connect): one that may have reached the server (it timed out while waiting, the server failed) is never sent twice, as it may have been a write, and the error is said as it is. Watches that read sites on your computer (`WATCHES_COMPUTER`) go through it too.

Addresses only, never names, and only the home network's: `host` and `broadcast` must be private addresses (RFC 1918, unique local); a public, loopback, link-local (the cloud's metadata address) or reserved one is refused when the settings load, and again before each connection.

## What the agent may and may not do

- **It wakes only the computers you listed**, by their name: the model never gives an address, a MAC address or a port, so nothing it read can point it at another device.
- **`wake_device` acts on the home**: after the request read anything written by others (an email, a page, a file) it waits for your go, shown in one line.
- **A handoff wakes its computer by itself** only once it is a run note the hub signed or a computer queued ([hub.md](hub.md#handoffs-that-run-by-themselves)): due now or at its time, for that computer, waiting (`status` empty or `queued`), less than a day old. Each version of a note wakes it once; a reply that queues it again wakes it again.
- Waking does nothing else: what runs once the computer is awake is what you set up there (the handoff runner, the bridge).

What it does not do:

- **Wake a computer away from home, off, or a Mac on battery.**
- **Windows' own wake service.** A Windows computer can be woken (`wol`, `home_assistant`), but `wake_service_setup.sh` does not set it up: run your own task at wake if it needs to stay up.
- **Turn a computer off or put it to sleep.**

## If it doesn't work

- The agent says the computer didn't answer: check it sleeps on mains power, that Wake-on-LAN (or "Wake for network access") is on, and that `host` is its address now.
- `wol` from a server in the cloud: it can't work (see the table); use `home_assistant` or `sleep_proxy`.
- `home_assistant`: Home Assistant answers an error when its `wake_on_lan` integration is not set up.
- The wake service: its log is `~/Library/Logs/intelligent-home-agent-wake.log` on macOS, `~/.config/intelligent-home-agent/wake.log` on Linux; `sh scripts/wake_service_setup.sh remove` stops it.
