# A grocery drive

| | |
|---|---|
| **What it does** | Searches a shop's catalogue and fills your cart (adds products, changes quantities, picks the store), each change on your yes. Never an order or a payment: you check out yourself. |
| **What you need** | A shop it supports: Leclerc Drive (France) so far. A computer of yours (a Mac, set up by a script; another, by hand) on the same tailnet as the agent ([Tailscale](setup.md), step 4), running the shop's MCP server. Optionally the [remote browser](browser.md) to fall back on. |
| **Settings** | `GROCERY_PROVIDER`, `GROCERY_MCP_URL`, `GROCERY_MCP_TOKEN`; `HOME_PROXY_URL` or `HA_PROXY_URL` for the way there; the wizard's `groceries` item. |
| **Check it works** | `grocery_search` is in the startup log's tools; ask "what does semi-skimmed milk cost at the drive?". |
| **Verified** | Leclerc Drive through a Mac was used for real before this code came to this repository. Here: the tools and the bridge against fakes, and `scripts/mcp_bridge_mac.sh` with stand-ins for macOS's commands; the LaunchAgent it writes was never loaded on a real Mac. |

"Add milk, eggs and coffee to the drive", "do the shopping list", "what's in the cart?":
the agent searches each product once, picks good ones without going for the dearest, and
proposes the whole basket; you tick what you want under its reply, and only then does the
cart change. You check out in the shop's site or app.

```bash
GROCERY_PROVIDER=leclerc_drive
GROCERY_MCP_URL=http://100.64.0.2:8931/mcp   # your computer's tailnet address
GROCERY_MCP_TOKEN=...                        # the bridge's token
```

All empty (the default): no tool, and nothing in the prompt. `scripts/setup.py` asks for
them when you pick `groceries` in its menu.

## Which shop

The tools are the same whatever the shop: `grocery_search`, `grocery_cart`,
`grocery_add_to_cart`, `grocery_set_quantity`, `grocery_store` and `grocery_choose_store`.
A shop is a class in `tools/` beside `leclerc_drive.py`, with one method per call
(`GroceryDrive` in `tools/groceries.py`), and a line in `providers()`.

| | `leclerc_drive` |
|---|---|
| How | [mcp-leclerc-drive](https://github.com/skunkobi/mcp-leclerc-drive) (MIT, pinned at 0.3.0), which drives a Chrome of its own on your computer and calls the site's API inside its page |
| Why on your computer | the site's bot protection (DataDome) lets your own computer through and tends to block a server's browser, whatever its exit |
| Needs there | Google Chrome, Node.js (`npx`), Python 3 |

Leclerc publishes no API: this one is unofficial, may change or stop without notice, and
using it may not be allowed by the shop's terms. Read them before turning it on.

## Setting it up

```
agent ──► tailnet proxy (HOME_PROXY_URL) ──► your computer :8931 (scripts/mcp_bridge.py) ──► the shop's MCP server ──► the shop
```

`scripts/mcp_bridge.py` runs a stdio MCP server and serves it as MCP over HTTP on one
address only (your computer's tailnet address) and to a bearer token only. Standard
library only: it runs with the computer's own `python3`.

**On a Mac**, with Tailscale connected (no exit node) and Node.js (`brew install node`),
from a checkout of this repository:

```bash
sh scripts/mcp_bridge_mac.sh grocery --env LECLERC_CHROME_PORT=9333 \
  --env LECLERC_MAX_RETRIES=0 -- npx -y mcp-leclerc-drive@0.3.0
```

It writes a token to `~/.config/intelligent-home-agent/grocery-token` (mode 600) and a
LaunchAgent that keeps the bridge running while you are logged in (logs in
`~/Library/Logs/mcp-grocery.log`), then prints the address. `LECLERC_CHROME_PORT` keeps
the server's Chrome off the usual debugging port 9222, and `LECLERC_MAX_RETRIES=0` makes
it stop at the first block instead of retrying. If macOS asks whether python3 may accept
incoming connections, allow it. `sh scripts/mcp_bridge_mac.sh grocery remove` stops it.

**On another computer**, write a token of 24 characters or more to
`~/.config/intelligent-home-agent/grocery-token` (or set `MCP_BRIDGE_TOKEN`) and keep this
running (systemd, Task Scheduler):

```bash
python3 scripts/mcp_bridge.py --host <its tailnet address> --port 8931 --name grocery \
  -- npx -y mcp-leclerc-drive@0.3.0
```

**On the server**, set `GROCERY_PROVIDER`, `GROCERY_MCP_URL` (the printed address) and
`GROCERY_MCP_TOKEN` (the token file's content). With `compose/tailscale.yml` the agent
reaches the tailnet through its proxy (`HA_PROXY_URL`, or `HOME_PROXY_URL` when set).

The first call opens the server's Chrome on your computer: log into the shop there once,
on your store (`grocery_store` with a postal code lists them, `grocery_choose_store` picks
one).

## What the agent may and may not do

- **Never an order or a payment.** The tools search, read the cart and change it; you
  check out yourself.
- **Every change waits for your go.** Adding a product, changing a quantity or switching
  the store is listed under the reply, with the product's name and id, and runs only when
  you tick it (or say yes) in a later message. After a page that looked hostile it isn't
  even proposed.
- **The shop's words.** What the shop returns is read as its site's pages: after it, the
  rules of the [remote browser](browser.md#guards) apply, and a search never repeats
  what the request holds.
- **The shop's pace** (`tools/site_pace.py`), shared with the remote browser on the same
  site: one request at a time, 3 to 6 seconds (drawn at random) after the previous one; at
  most 6 searches a minute; a search asked again within 10 minutes is answered from
  memory. At the first block (an HTTP 403) nothing goes to the site for 15 minutes and the
  agent tells you instead of trying again; passing the site's check yourself through a
  login link of the remote browser (`request_login`) lifts it.
- **Your computer asleep, off or away**: the tools say so; with the remote browser, the
  agent goes on there (a tab you left open on the site is taken as it is).
- **The bridge** answers only on the address it was given and only to its token; it
  refuses to listen on every interface.
