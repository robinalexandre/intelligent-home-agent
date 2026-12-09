# The push relay: pushes for hubs without an APNs key

| | |
|---|---|
| **What it does** | Takes the pushes of hubs that run without an APNs key of their own (`HUB_PUSH=relay`, the default) and sends them to Apple with the published app's key, the only one Apple accepts for that app. Only for whoever publishes the app; a hub only names it (`HUB_PUSH_RELAY_URL`). |
| **What you need** | The app's APNs key (`.p8`), a domain, and a server with Docker and a Traefik that runs with the Docker provider. No agent: the relay is a service of its own. |
| **Settings** | `relay/relay.env` (copied from `relay/relay.env.example`): `RELAY_DOMAIN`, `RELAY_APNS_KEY`, `RELAY_APNS_KEY_ID`, `RELAY_APNS_TEAM_ID`, `RELAY_APNS_BUNDLE_ID`, `FORWARDED_ALLOW_IPS`; optionally the limits and the Traefik names. |
| **Check it works** | `curl -X POST https://<domain>/relay/v1/hubs` answers `422` (a hub needs a name); `docker compose -f relay/compose.yml exec relay python -m lineup_agent.push_relay list` lists the hubs. |
| **Verified** | The routes, limits and store are tested against a simulated Apple. The same code served the published app's hubs inside a private deployment before it became a service of its own; the stack in `relay/compose.yml` was not run from this repository yet. |

## What it keeps

`relay.sqlite` in its volume, and nothing about a push:

- each hub: an id, the name it gave, a SHA-256 of its secret, when it registered and the
  day of its last push;
- each device token a hub registered, as a SHA-256, with the hub that holds it.

Device tokens appear in its log only as the first 12 characters of their hash. A token's
claim lapses once its hub had no push taken by Apple for 30 days (another hub may then
claim it); when hubs are deleted is under "Routes".

## Routes

Under `/relay/v1` ([hub-api.md](hub-api.md#11-push-notifications)):

| Route | What it does |
|---|---|
| `POST /hubs` | Registers a hub (`{"name"}`) and answers its id and secret, once. |
| `DELETE /hubs/me` | The hub deletes itself; its secret stops working. |
| `POST /devices`, `DELETE /devices` | Claims or releases a device token (`{"device_token"}`); a token belongs to the first hub that claims it. |
| `POST /push` | Sends one push (`{"device_token", "environment", "payload"}`) to a token the hub claimed; the payload is a small fixed set (an alert's title and body of 200 characters at most, a badge, a category the app knows, an opaque `ref`). The relay adds `relay_hub`, so the app drops a push from a hub it is not paired with. |

The limits, all settings: 1000 hubs; 5 registrations a day per address, 10 per network
(an IPv4 /24, an IPv6 /32), 100 for every address together; 60 pushes a minute and 2000 a
day per hub. A limit reached answers `429` with `Retry-After`. Callers are counted by
their address, so the proxy in front must be in `FORWARDED_ALLOW_IPS` (see below).

A hub that holds no device is deleted 7 days after it registered if it never pushed, and
30 days after its last push Apple took otherwise; a push Apple refused does not count. A
hub that holds a device is never deleted by itself (`revoke` does it).

## Running it

```bash
cp relay/relay.env.example relay/relay.env      # then fill it in
docker compose -f relay/compose.yml --env-file relay/relay.env up -d
```

`FORWARDED_ALLOW_IPS` is required, and Compose refuses to start without it: it is the
address of the proxy in front (Traefik), the only one whose `X-Forwarded-For` the relay
believes. Without it every caller would look like the proxy, and one caller could spend
everyone's registrations; with a wrong one, anyone could pick their own address. For a
Traefik on the host network it is the gateway of the stack's network (`docker network
inspect lineup-relay_default -f '{{(index .IPAM.Config 0).Gateway}}'`); for a Traefik in
a container, that container's address on the network it reaches the relay through.

The stack (`lineup-relay`) runs the agent's published image with another command; it reads
only its own `RELAY_*` settings and keeps its file in the `relay_data` volume. Traefik
sends it `/relay/v1/` of `RELAY_DOMAIN` only, so the same host can serve the site
([site.md](site.md)).

The operator's commands:

```bash
docker compose -f relay/compose.yml exec relay python -m lineup_agent.push_relay list
docker compose -f relay/compose.yml exec relay python -m lineup_agent.push_relay revoke h_…
```

## Moving a relay that ran inside an agent

A relay that ran in an agent kept the same file, with the same schema, in that agent's
`HUB_DIR/relay.sqlite`: copy it into the new volume as it is, and every hub keeps its
secret and its devices.

1. Copy it while it may be written to, with SQLite's own backup:
   `sqlite3 HUB_DIR/relay.sqlite ".backup /tmp/relay.sqlite"`.
2. Create the stack's volume and put the copy in it, owned by the image's user (10001):

   ```bash
   docker compose -f relay/compose.yml --env-file relay/relay.env create
   docker run --rm -v lineup-relay_relay_data:/d -v /tmp:/s alpine \
     sh -c 'cp /s/relay.sqlite /d/ && chown 10001 /d/relay.sqlite'
   ```

3. Start the stack, then move the Traefik route from the agent to it: hubs retry a push
   that found no relay once, and register again only when their secret is refused.

## Hubs that register

A hub registers when the first phone asks it for pushes (`PUT /hub/v1/devices/me/push`),
never at its start: a test run, a demo or a server no phone uses never reaches the relay.
A hub whose phones already have pushes and that lost its registration registers again at
its next start.
