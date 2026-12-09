# Private bridge: a browser on your own computer, for sites that block servers

| | |
|---|---|
| **What it does** | Lets the agent use a browser running on your own computer, for the few sites whose bot protection refuses the server whatever it does. Only the sites you list. |
| **What you need** | A computer of yours (macOS, Linux or Windows) on the same tailnet as the agent ([setup, step 4](setup.md#4-reaching-the-agent), Tailscale), with Python 3 and Node.js; the agent's `compose/tailscale.yml`, or the agent's host on the tailnet. |
| **Settings** | On the computer: the sites, given to `scripts/private_bridge_setup.sh`. On the server: one `MCP_SERVERS` entry with the bridge's address, its token and `proxy` ([connectors.md](connectors.md)). The wizard does not ask for it. |
| **Check it works** | `bridge_help` and `bridge_read` are in the startup log's tools; ask the agent to look something up on one of the listed sites. |
| **Verified** | Not run from this repository: the bridge and the connector's proxy are tested against a fake MCP server only. The same transport ran for real with a site-specific MCP server in an earlier form of this code. |

## Why

Some sites put a bot check in front of everything (DataDome, Cloudflare's managed
challenge, Akamai...). They often judge the address a visit comes from more than the
browser: a data centre's address is refused, whatever the browser shows. The remote browser
([browser.md](browser.md)) runs on the server; it can send such a site through a VPN or
through your home connection ([Sites that refuse a server](browser.md#sites-that-refuse-a-server)),
which is lighter when you have a machine at home always on. Use the bridge for the sites
that block even that, or when the server runs no browser: the same site often opens at once
from your laptop at home.

The private bridge turns that around: the browser runs on your computer, on your home
connection, with a profile of its own, and the agent drives it from the server over your
tailnet.

```
agent (server) ──► tailscale sidecar :1055 ──► your computer :8931 (scripts/private_bridge.py)
                                               ──► an MCP server over stdio ──► a browser there ──► the site
```

## What is in it

- **`scripts/private_bridge.py`**, on your computer (Python's standard library only). It
  runs an MCP server that speaks over stdio and serves it as MCP over HTTP to the agent:
  - on one address only, the computer's tailnet address, never on the home network or the
    internet;
  - to a bearer token only (the setup script writes one, 64 hex characters, mode 600);
  - for the sites you list only, held in three layers (below).
  By default the MCP server is [Playwright's](https://github.com/microsoft/playwright-mcp),
  which drives a browser on the computer with a profile of its own
  (`~/.config/intelligent-home-agent/private-bridge-browser`): its tools open a page,
  read it, click and type. Any other stdio MCP server can take its place after `--`, for
  example one made for a single site that calls the site's own API from inside its page;
  `--tools` then names the tools it may pass on:
  `python3 scripts/private_bridge.py --host 100.64.0.10 --sites shop.example --tools search,cart -- npx -y <server>`.
  With a server of your own, only the bridge's call checks hold: it can't tell that server
  to keep its browser to the sites.

## How it keeps to the listed sites

The computer is on your home network, next to your router and your devices, and its
browser is yours. So the bridge assumes the agent may be misled by what it read, and
holds it to the sites you listed in four independent layers:

1. **The browser itself.** Playwright's server is started with `--allowed-origins` set to
   each listed site and its `www.` name, over https: the browser requests nothing else, so a
   page's own script or a redirect can't reach another origin through it. The price: a
   site that loads its pictures or scripts from another domain (a CDN) shows broken until
   you add that domain to the sites; a subdomain other than `www.` must be listed too.
   Playwright says its origin filter is not a security boundary on its own: the two layers
   below don't rely on it.
2. **The tools passed on.** Only the browser tools whose arguments the bridge can check
   whole reach the server, and only they are listed to the agent: open an address, back and
   forward, read the page, click, type, pick an option, press a key, wait, a screenshot.
   Running a script in the page (`evaluate`, code), uploading or saving a file, new tabs,
   and every other tool are refused, as is anything but tools (resources, prompts). An
   argument that would name a file on the computer (`filename`, `path`) is refused.
3. **Every address in a call**, parsed strictly before the browser sees it. An address to
   open must be plain `http` or `https`; one with credentials before the host
   (`https://shop.example@evil.example/`), a backslash (`https:\\evil.example`), a space,
   a tab or a line break, a malformed host or port is refused outright, since a browser
   could read it differently from the check. The host, lower-cased and without its final
   dot, must be a listed site or one of its subdomains. An IP address, `localhost` and
   private names (`.local`, `.lan`, `.internal`, `.home.arpa`) pass only when a site names
   them exactly. Text typed into a page is scanned too: anything that looks like an address
   off the sites is refused.
4. **The page each call ended on.** A redirect, a click, a key press or the page's own
   script may land elsewhere, and the origin filter may not hold every redirect hop. So
   after every call the bridge reads the address of the page the browser is on and checks
   it the same strict way. It takes that address only from the page-state header
   Playwright's server writes before the page's content (the one `- Page URL:` line before
   the snapshot), else from a snapshot it takes itself; a page could print such a line of
   its own, so an answer holding more than one, or one outside the header, tells nothing.
   Off the sites, or when it can't be told: nothing of that page goes back to the agent (no
   text, no snapshot, no screenshot), the browser is sent to a blank page, and the agent
   gets a one-line refusal naming the host at most, never the path or the query. This layer works with Playwright's server only; with a
   server of your own it is off.

**What is still open.** The requests a listed page makes by itself as it loads (pictures,
scripts, calls to other domains) are held by the browser's origin filter alone; the bridge
sees calls and pages, not each request. A filtering proxy for the browser on the computer
(only the listed sites go out) would close it. The proxy itself is not built here (one more
service to run and keep up on the computer); if you run one, `--browser-proxy
http://127.0.0.1:3128` sends the browser through it (Playwright's `--proxy-server`), the
four layers above staying on.
- **`scripts/private_bridge_setup.sh`**, on your computer (macOS and Linux): the token, and
  a service that keeps the bridge running while you are logged in (a LaunchAgent on macOS,
  a systemd user unit on Linux), on the tailnet address it finds. It prints the line to add
  on the server.
- **On the server**, nothing new: the bridge is a [connector](connectors.md). The `proxy`
  field lets the agent reach it through the Tailscale sidecar (`compose/tailscale.yml`
  runs Tailscale in userspace, so the agent's own container can't reach the tailnet
  directly). With Tailscale on the agent's host instead, leave `proxy` out.

## Set it up

On your computer, with Tailscale connected (no exit node), Python 3 and Node.js:

```bash
sh scripts/private_bridge_setup.sh shop.example,example.org
```

The sites are domain names, comma separated; each covers its subdomains. Run it again to
change them; `sh scripts/private_bridge_setup.sh remove` stops it. On Windows, run
`python scripts/private_bridge.py --host <tailnet address> --sites ...` from a Task Scheduler
task started at logon, with the token in `%USERPROFILE%\.config\intelligent-home-agent\private-bridge-token`
or in `PRIVATE_BRIDGE_TOKEN`.

On the server, add the line the script printed to `MCP_SERVERS` in `.env`, with the token
from the file, and restart the agent:

```
MCP_SERVERS=[{"name":"bridge","label":"my computer's browser","url":"http://100.64.0.10:8931/mcp","token":"<64 hex characters>","proxy":"http://tailscale:1055","writes":"confirm"}]
```

The first call opens the browser on your computer. When the site asks you to log in or to
pass a check, do it there, once: the profile keeps the session.

## What the agent may and may not do

The connector's rules hold ([connectors.md](connectors.md#what-the-agent-may-do)):

- what the bridge returns is the site's content, written by others: reading it taints the
  request, so nothing acts on the home or leaves it afterwards without your go;
- what the server doesn't flag read-only (opening a page, a click, typing) waits for your
  yes, one by one, shown whole; with `"writes": "off"` the agent can only use the server's
  read tools;
- the bridge itself keeps the browser to the listed sites, whatever the agent was told
  ([above](#how-it-keeps-to-the-listed-sites)).

Watches ([watches.md](watches.md#sites-that-refuse-servers)) use the bridge on their own when
`WATCHES_COMPUTER` names its `MCP_SERVERS` entry: the code opens a listed site's search page
there (`browser_navigate`, nothing else: no click, no typing) and reads what it shows as
data, with no model tool and no request around it.

What it does not cover yet:

- **A listed page's own requests.** See "What is still open" above: list sites you trust.
- **One call at a time, one browser.** The browser is yours to watch while it works; the
  agent and you share it.
- **Your computer must be on, awake and on the tailnet.** When it isn't, the connector says
  the server is unavailable; the agent can then try the remote browser.
- **No dedicated tools yet.** Through the connector, each page opened and each click waits
  for your yes. The next step is tools of their own with the remote browser's rules
  (`browser_open` routed to the bridge for the listed sites, clicks and typing in a row as
  long as the request read nothing but that site, a login link when the site asks) and a
  setting that names the sites on the server too; they are not written.

## If it doesn't work

- `private-bridge: can't listen`: Tailscale isn't connected on the computer; the service
  starts it again every 30 seconds.
- The agent says the server refused the connection (`401`): the token in `MCP_SERVERS` is
  not the one in the computer's token file.
- The agent can't reach it at all: check from the server's sidecar,
  `scripts/dc exec tailscale tailscale ping <computer>`, and that `proxy` is set.
- Logs: `~/Library/Logs/intelligent-home-agent-private-bridge.log` on macOS,
  `journalctl --user -u intelligent-home-agent-private-bridge` on Linux.
