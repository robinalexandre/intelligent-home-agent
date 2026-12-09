# Security policy

## Reporting a vulnerability

Please report it privately, through GitHub's form:
**[Report a vulnerability](https://github.com/robinalexandre/lineup/security/advisories/new)**.
Only the maintainer sees the report, and you can follow and discuss it there. Please don't
open a public issue, pull request or discussion for it before a fix is out.

A good report says which version (the commit), which settings and model, what you did, and
what happened that the rules below should have prevented. A prompt that worked, the email
or page that carried it, and the log lines are the most useful proof.

## What to expect

Lineup is maintained by one person, in their own time, with no paid support. A report is
read and answered as soon as possible, on a best-effort basis; a confirmed issue is fixed in
the open repository first, then disclosed in a GitHub advisory that credits you, unless you
prefer not to be named. There is no bug bounty and no fixed deadline.

Only the latest `main` is supported: fixes are not backported.

## The security model, in short

1. Once a request has read content written by others (an email, a web page, a file), every
   tool that acts or writes is held back for the rest of that request.
2. A held-back action is parked with its exact arguments and runs only on your next,
   clean message that agrees, never on the model's say-so.
3. Some actions always wait for your go (a connector's write, a deployment, a plan), and
   locks and alarms need a yes in a later message; what deletes needs your own message.
4. Text that leaves (a search, an address opened) is checked against what the request read,
   and only public addresses are ever opened.
5. These rules are flags on each tool, enforced in code (`tools/base.py`), not in the prompt.
6. The agent never holds the Docker socket. What changes the server's containers (an update,
   a part added from the app) is done by root's side from a closed list, on a paired app's
   confirmed tap, signed, and rolled back when the agent does not answer after
   ([docs/install.md](docs/install.md#adding-a-part-from-the-app),
   [docs/updates.md](docs/updates.md)).

The details are in the README's [Security model](README.md#security-model), with a table
of each feature's own rules and links to their pages; the tool flags behind them are in
[AGENTS.md](AGENTS.md#tool-flags), and what leaves the server is in
[docs/deployment.md](docs/deployment.md#data-that-leaves-the-server).

## In scope

- A way for content the agent reads (mail, calendar, a page, a file, a chat message from
  someone else, a connector's answer) to make it act, write, send or delete without your
  go, or to change what a parked action does.
- A way to get private data out: through a search query, an address opened, a link, a
  file, a message, a log or a push.
- A guard of the table that does not hold: a write that runs after a read, a sensitive Home
  Assistant domain confirmed in the same request, a door opened without proof, a standing
  approval used beyond its folder or list.
- Authentication and pairing: the API without its token, a device token used after it was
  revoked, a pairing code that works twice or after it expired, a hub route reachable
  without the right token.
- The web app's passkey lock on the position history ([docs/hub-api.md
  §2.7](docs/hub-api.md#27-passkeys-of-the-web-app)): a browser's token reading it without
  a passkey check, a passkey enrolled outside the minutes after pairing, a step-up token
  used by another device or after it expired, or a code a browser minted pairing a device
  that reads it.
- A secret (an API key, a token, a password) written to a log, the journal, a note or a
  push, or a file the agent keeps readable by other users.
- Root's supervisor (`deploy/supervisor.py`) doing anything outside its list (another
  image, a command, a mount, a value it did not make), taking a request without the agent's
  signature or twice, being reached by another container or by a tool of the assistant, or
  leaving a part that the agent does not answer with.
- A connector's sign-in from the app ([docs/hub-api.md
  §2.10](docs/hub-api.md#210-a-connector-signed-in-from-the-app)): a `state` that works twice,
  after it expired or from another device; a code exchanged without the PKCE verifier the
  server holds; a token, code or state in an answer, a log or an address; a token sent to
  another address than the one it was given for; the server calling a private or metadata
  address that a service's metadata names; a callback other than the app's two.
- Self-running handoffs ([docs/hub.md](docs/hub.md#handoffs-that-run-by-themselves)): a
  phone or the server alone making a computer run what the hub signs, or making the app show
  a computer's approval that computer's own key did not sign.
- Logins filled in the remote browser ([docs/browser.md](docs/browser.md#what-each-way-protects-against)):
  a value typed on another origin than the one the user was shown, on a page that is not
  https, or into a frame; a
  login's value reaching the model, a tool result, the journal or a log, including by the
  assistant showing a filled password and capturing the page; a fill started by anything
  but the user's tap in a trusted app or a browser past its passkey check or, for a vault,
  a plan the user approved for that site; a vault login given to another host than its
  item's (a subdomain, a look-alike) when the item's own match rule does not allow it.
- The site (`site/`) and the shared-link page sending a visitor somewhere it should not.

## Out of scope

- A wrong or made-up answer from the model, with no action and no leak: models make
  mistakes, and the rules are about what it can do, not what it says.
- Anything that needs control of the server, the `.env`, the Home Assistant account or a
  paired device already.
- What you allowed: an action you said yes to, a site you listed as trusted, a standing
  approval you set, a feature you turned on whose page says what it sends.
- The services Lineup talks to (Home Assistant, a mail server, a model provider, WAHA,
  Telegram): report those to their projects, unless Lineup uses them unsafely.
- Missing rate limiting (on the [roadmap](README.md#roadmap)): put the agent behind
  Tailscale, a tunnel or a login page, as [docs/setup.md](docs/setup.md#4-reaching-the-agent)
  describes.
- Denial of service by flooding, and reports from automated scanners with no working proof.
