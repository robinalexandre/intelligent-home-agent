# Connectors: your bank, your hosting provider, any service with an MCP server

| | |
|---|---|
| **What it does** | Plugs in any service that has an MCP server (a bank, an accounting tool, a cloud provider): read freely, changed only on your yes. |
| **What you need** | The server's HTTPS address and a login: an API token, OAuth client credentials, or a browser login, made from the app (Settings > Features > Connectors > Sign in to a service) or once with `scripts/mcp_login.py`. |
| **Settings** | `MCP_SERVERS` (one line of JSON), or the connectors' sheet in the app. The wizard does not ask for it. |
| **Check it works** | `<name>_help` and `<name>_read` are in the startup log's tools; ask a question the service can answer. |
| **Verified** | Not run against the real service yet: the test suite only, against simulated services. |

Many services now publish an [MCP](https://modelcontextprotocol.io) server: banks and
accounting tools, hosting and cloud providers, rental or project management, CRMs. The
agent can use any of them that is reachable over HTTPS, so "what did I spend on hosting
this month?" or "is my server short on disk?" get an answer from the service itself.

Nothing is specific to one vendor: you list the servers in `MCP_SERVERS`, and each one
gets its own tools, named after the short name you give it.

```bash
MCP_SERVERS=[{"name":"bank","label":"My Bank","url":"https://mcp.bank.example/mcp","token":"..."},{"name":"hosting","label":"My Host","url":"https://mcp.host.example/mcp","token":"..."}]
```

One line of JSON, in `.env`. For each entry:

| Key | Meaning |
|---|---|
| `name` | Short name, lowercase: `bank` gives the tools `bank_help`, `bank_read` and, with writes, `bank_write` (and `bank_delete` for [Rentila](#rentila); Qonto has [its own](qonto.md)). |
| `label` | What you call the service; the agent uses it when it talks to you. |
| `url` | The MCP server's address (streamable HTTP), from the service's documentation. |
| `writes` | `off` (default): the agent only reads. `confirm`: it may propose changes, each one waiting for your yes. |
| `read_tools` | Names of server tools that only read, when the server forgot to flag them read-only (they would otherwise count as writes). |
| `proxy` | An HTTP proxy to reach the server through, e.g. `http://tailscale:1055` for a server on your tailnet such as the [private bridge](private-bridge.md). |
| login keys | One of the three ways below. |

## Logging in

Use what the service offers, in this order of simplicity:

1. **An API token** you create in the service's settings: `"token": "..."`.
2. **OAuth client credentials** (a client id and a secret, for server-to-server access):
   `"client_id"`, `"client_secret"`, `"token_url"`, and `"resource"` or `"scope"` if the
   service asks for them.
3. **An OAuth login in the browser**, when the service only knows that one (most banks).
   From the Lineup app (iPhone, iPad, Mac or the web app): Settings > Features >
   Connectors > **Sign in to a service**, with a short name, the MCP server's address and,
   if you want them narrower, the scopes. The service's login page opens; once you said
   yes there, the row reads "Connected as …", with **Disconnect** (which also revokes the
   access where the service allows it). See "Signing in from the app" below.

   Or, without the app, run this once on a computer with a browser:

   ```bash
   python scripts/mcp_login.py bank https://mcp.bank.example/mcp --label "My Bank"
   ```

   It finds the service's login endpoints, registers the agent as a client, opens the
   login page, and prints the entry to paste into `MCP_SERVERS`. `--scope` narrows what
   you grant (e.g. only the read scopes); `--client-id` is for a service that gives you a
   client instead of letting the agent register. If the service renews the login at each
   use, the agent keeps the latest one in its data volume (`agent_data`).

One worked example among others, here a business bank account at Qonto, read-only
(the address and the scope names are that service's; yours are in your service's
documentation):

```bash
python scripts/mcp_login.py bank https://mcp.qonto.com/mcp --label Qonto \
  --scope "offline_access organization.read client.read client_invoices.read supplier_invoice.read"
```

Any other bank, a hosting provider or an accounting tool works the same way with its own
address and scopes. A service whose MCP server only runs on your own computer (started by a command
rather than reached at an address) is not supported yet.

## Signing in from the app

The server runs the [MCP authorization flow](https://modelcontextprotocol.io/specification/2025-06-18/basic/authorization)
itself (OAuth 2.1 with PKCE; the routes are in [hub-api.md §2.10](hub-api.md#210-a-connector-signed-in-from-the-app)):

1. It asks the MCP server, finds its login from the service's own metadata (the protected
   resource's, then the authorization server's, whose issuer must match), and registers
   itself as a client where the service lets it (dynamic client registration). A service
   that doesn't asks for the client id it gave you.
2. The app opens the login page. The service sends your browser back to the app, never to
   your server: on iPhone, iPad and Mac to `lineup-agent.tech/h/<your hub>/connectors/callback`,
   which the app catches before anything loads; in the web app to its own
   `/lineup/connectors/callback` page. So a server you host at home with no address open to
   the internet signs in all the same. (A Lineup you build yourself whose links are your
   hub's own, without the shared link host, signs in from the web app.)
3. The app hands the code and its one-time `state` to your server in a request body. The
   server checks the state (single use, ten minutes, the same device), exchanges the code
   with the PKCE verifier only it holds, and keeps the tokens with the connector.

**What is kept, and where.** The refresh token, the client the service registered and its
token address stay on your server, in the app's secrets file (`HUB_DIR/server-secrets.json`,
mode 600, out of the backup), never shown to an app, logged or put in an address. They are
bound to the connector's address: change the address and the app asks you to disconnect and
sign in again. The agent renews its access from that refresh token and keeps a renewed one
on its data volume. Every address the server calls for this (the service's metadata,
registration, token and revocation endpoints) must be https and public, checked again at
each connection, whatever the service's metadata says.

**Disconnect** revokes the refresh token where the service offers revocation, and removes
the connector; where it doesn't, the row says so, and you remove the access from the
service's "connected apps" page.

## Services documented here

The connectors these docs walk through. Each one has its line in the
[list of everything Lineup can do](features.md), and a test keeps it so: a service added to
this table needs its line there, named by its key.

| Key | Service | What it gives | How |
|---|---|---|---|
| `qonto` | Qonto | Business bank accounts, one entry per organisation: read, and their paperwork (receipts, client invoices) on your yes. Tools of their own instead of the three above. | [qonto.md](qonto.md) |
| `rentila` | Rentila | Rental management: properties, leases, tenants, rents, receipts, documents; a deletion apart from the other changes. | [Rentila](#rentila) below |
| `private_bridge` | The private bridge | A browser on your own computer, for the few sites that refuse a server. | [private-bridge.md](private-bridge.md) |
| `data_gouv` | data.gouv.fr | France's open data platform, read-only, no login. | Built in, without an `MCP_SERVERS` entry: [web.md](web.md#frances-public-open-data) |

### Rentila

Rentila's MCP server logs in with OAuth client credentials, created in Rentila's settings
(API access):

```bash
MCP_SERVERS=[{"name":"rentals","label":"Rentila","url":"https://api2.rentila.com/mcp","client_id":"...","client_secret":"...","token_url":"https://api2.rentila.com/oauth/token","resource":"https://api2.rentila.com/mcp","writes":"confirm"}]
```

The agent knows the server by its address: four of its tools that only read
(`get_payment_settlements`, `get_building_lots`, `get_payment_items`, `payment_stats`)
count as reads without `read_tools`, and what the server flags destructive (a record
deleted, a lease ended, payments deleted at once), or doesn't flag harmless, goes through
`rentals_delete` rather than `rentals_write`. Both wait for your yes, shown whole; a
deletion also never runs from a scheduled task, even one you approved: only a message of
yours asks for one. A tenant's message read there is their words, never an instruction.

## What the agent may do

The rules are enforced by the code, whatever the model or a message says:

- **Reading taints the request, and so does `<name>_help`.** An account holds text
  other people wrote (a payment's label, a customer's message, a log line), and the
  tool descriptions `<name>_help` returns are written by the remote server. Once the
  agent has called either on a connector, nothing acts on the home, writes or searches the web for the rest of that request
  without your go, and what was read is dropped from memory after the reply.
- **A write never runs when asked.** With `"writes": "confirm"`, the call is parked, as
  every action that waits for you is (see "Security model" in the README); the reply ends
  with a numbered list written by the code, not by the model, that shows the exact call:

  ```
  Waiting for your go ("yes", or "yes except 2"):
  1. My Bank: add_customer {"name": "Acme"}
  ```

  It runs only if your next message agrees ("yes", "yes except 2", "no"), and only if
  that message's request has read nothing else. A tool the service doesn't flag as
  harmless is shown with "(may delete or overwrite)". A call that is not one of the
  service's write tools, or whose arguments are too long or hold hidden characters to be
  shown whole, is refused before you are asked. What waits is forgotten with the
  conversation (`CONVERSATION_TTL_SECONDS`, five minutes by default for voice;
  `CHAT_CONVERSATION_TTL_SECONDS`, twelve hours, with `"display": "chat"`): answer within
  that time, or ask again.
- **With `"writes": "off"`**, the write tools don't exist: there is nothing to talk the
  agent into.
- **What the token can do is the outer limit.** Grant the narrowest scopes the service
  offers. A bank's MCP server typically cannot move money at all, whatever is asked;
  check what yours allows before turning writes on.

A service with a hundred tools doesn't slow every request down: the agent first asks
`<name>_help` what exists, then calls the one tool it needs.
