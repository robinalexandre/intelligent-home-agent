# Updates: your server updates itself, when you say so

| | |
|---|---|
| **What it does** | When a new release of Lineup is out, your assistant tells you in your main chat what is new, in a few plain lines in your language, with an **Install** button. Once you tap it, the server installs the release, checks that the assistant answers, and goes back to the version before if it does not; then it tells you how it went. |
| **What you need** | A server installed by `deploy/install.sh` ([install.md](install.md)) or from the "Deploy on Hostinger" link. A server installed by hand ([setup.md](setup.md)) is only told about a release, with how to update it. |
| **Settings** | `SELF_UPDATE` (`ask`, `auto`, `never`), then the app's Settings. All of them: [settings.md](settings.md#updates-of-the-server). |
| **Check it works** | In the web app, Settings › Updates shows the version running and the newest release found. When a release is out, the proposal arrives in your main chat within a day, between 9:00 and 20:00. |
| **Verified** | Not run on a real server yet: the test suite only, with a simulated GitHub, a simulated clone and stack (`deploy/self_update.py`) and a simulated Docker API (`deploy/updater.py`). The first real release after this one is the first real test. |

## How it goes

1. Once a day, between 9:00 and 20:00 in your time zone, the assistant looks at the
   project's releases on GitHub (the public releases page: no account, no token). It only
   follows **releases**: the project batches its changes into a release every so often, and
   a change merged in between never reaches your server by itself.
2. A newer release of the same major version (1.x for a server on 1.3) is proposed **once**,
   in every main chat: what is new in three to six lines, in your language, and two
   buttons, **Install** and **Not now**. The first answer in any chat counts. Not now is
   kept: it is not asked again, and you can still install it from the app's Settings.
3. Install: the server installs it. The assistant is away for a few minutes, then says
   "Done: I'm now running Lineup 1.4.0", or that it went back to the version before, and why.
   Nothing you keep (conversations, memory, settings, the app's pairing) is touched.

A new major version (2.0) is never installed by itself: it is for a change your setup must
follow by hand, which its release says.

## Ask, automatic or never

In the web app, **Settings › Updates** (also `PUT /hub/v1/updates`,
[hub-api.md §24](hub-api.md#24-updates-of-the-server)):

- **Ask each time** (the default, `SELF_UPDATE=ask`): the proposal and its buttons.
- **Automatic** (`auto`): what is new is said in the chat and the release is installed at
  once, between 9:00 and 20:00. A release that had to be rolled back is not tried again by
  itself; it is proposed instead.
- **Never** (`never`): nothing is looked for.

**Check now**: the Settings button "Check for updates" (`POST /hub/v1/updates/check`) looks at
the published releases at once instead of waiting for the daily look, whatever the mode. The
server looks at most once every 15 minutes; in between it returns what it already knows.
Nothing is proposed in the chats by it. An older server has no such route: the app then reads
what the server knows.

## Asking in the chat

You can also ask your assistant at any time: "which version are you running?", "are you up to
date?", "update yourself". It reads the version it really runs (the code answering you, not a
setting) and looks for the newest release now, with what is new (`server_version`). Asked to
update, it offers to install that release (`install_server_update`) and waits for your go,
like any other action; on your yes it leaves the same request as the **Install** button,
says it is restarting, and tells you how it went once it is back. It never starts this from
something it read, and a server updated by hand only gets the link to this page. Whatever
the mode above, this works as long as the server can install updates.

## What the server does

The assistant itself installs nothing: it has no access to Docker or to the host. It leaves
a request holding the release's version and nothing else, which the server's own side takes:

- **A server installed by `deploy/install.sh`**: root's `lineup self-update` (started by
  `lineup-update.path` when the request appears) reads the request as hostile (a plain file
  of the assistant's user, a few bytes, `v` and a version), checks the version against the
  project's published releases itself, later than the one running and of its major version,
  three tries a day at most. It checks out that release's tag in `/opt/lineup`, builds and
  starts it (`scripts/dc up -d --build`), and waits up to five minutes for the assistant to
  answer as that release. If it does not, it checks out the commit that ran before and
  starts it again. `sudo lineup update` does the same by hand, with the newest release.
- **The Hostinger path**: the warden checks the request the same way, then hands it to the
  **updater**, a small container that pulls that release's image and recreates the
  assistant, the warden and the files from it, keeping the old containers aside until the
  assistant is healthy, and putting them back if it is not. See below why it has the
  Docker socket.

How it went is written in a status file the assistant reads after its restart
(`/var/lib/lineup/update/status/update.json`, or `update.json` next to its settings on
Hostinger), and told to you once.

### A server installed before updates existed

A server on 1.3.0 or before has none of this yet. Update it once by hand:

- installed by `deploy/install.sh`: `sudo lineup update && sudo lineup start` (the start
  installs the updates' units);
- on Hostinger: in Docker Manager, open the project and redeploy it from the "Deploy on
  Hostinger" link, so that its Compose file has the updater.

From then on, it proposes each release by itself.

## A private overlay

A server that runs Lineup through its own Compose files (a private repository that builds the
agent from a pinned commit of this one, with its own services next to it) has no clone of this
repository to check out. It can still take the releases the same way: run the root side
(`deploy/self_update.py`) in **overlay mode**, with a command of yours that applies a release.

```sh
python3 deploy/self_update.py take --requests /var/lib/lineup/update/request \
  --status /var/lib/lineup/update/status --dir /path/to/overlay \
  --apply-command '/path/to/overlay/scripts/apply-release'
```

`--apply-command` (or `LINEUP_APPLY_COMMAND` in the unit's environment) is split like a shell
line, never run through a shell. The agent's request is read and checked exactly as above.
Then, instead of a checkout and `lineup start`:

1. the release's tag is resolved to its commit on the public repository
   (`git ls-remote`, the peeled commit of the tag; `--repo` names another one);
2. `<command> <version> <commit>` runs in `--dir` and must rebuild and restart everything that
   comes from this repository at that commit, exiting non-zero if it cannot;
3. the same health check follows: the agent in `scripts/dc exec -T agent` (so `--dir` needs a
   `scripts/dc` that reaches the `agent` service) answers and says it is that version;
4. if not, the command runs again with the previous version and commit, and the outcome is
   `rolled_back` (or `broken` if that fails too), written to the same status file.

What is current is kept in `current` (`<version> <commit>`, root's, readable by all) in the
state folder, `--state` (default: the folder above `--status`), once a release is confirmed.
Your Compose files can read it to pick the commit to build; the command may write it too
before building. It is the only baseline for "later than the one running" and for the rollback,
and the agent is never asked (it is the side that is not trusted): you seed it once, as root,
with the version and commit you run (`echo '1.5.4 <commit>' > /var/lib/lineup/update/current`).
Missing or invalid, every request is refused (`failed`, reason `refused`). It is left at the
last known-good release when an update is rolled back or broken.

The agent needs the same two things as on a server installed by `deploy/install.sh`: the
requests folder (writable by it) and the status folder (read-only), mounted as in
`compose/deploy.yml`, and `SELF_UPDATE_REQUESTS` / `SELF_UPDATE_STATUS` set. Install
`deploy/lineup-update.path` as it is, and `deploy/lineup-update.service` with its `ExecStart`
set to the command above (under `Environment=LINEUP_APPLY_COMMAND=...` if you prefer).

## The Hostinger path: why the updater has the Docker socket

Hostinger's Docker Manager runs a Compose file and nothing else, and no component of
Lineup there could change a container so far (the optional services turn on and off
without it, [the design](design/one-click-deploy.md#optional-services-without-the-docker-socket)).
An update must pull a new image and recreate containers, which only Docker can do. Two
ways were weighed:

1. **Hostinger's own API**, with a token you would paste at setup. Its Docker Manager has
   `POST /api/vps/v1/virtual-machines/{id}/docker/{project}/update`, which "updates a Docker
   Compose project by pulling the latest image versions and recreating containers", and
   `POST /api/vps/v1/virtual-machines/{id}/docker`, which replaces a project from its Compose
   file and environment ([Hostinger API reference](https://developers.hostinger.com/),
   OpenAPI at `https://developers.hostinger.com/openapi/openapi.json`, read 2026-12-08). But
   a Hostinger API token "will have same permissions as the owning user": it cannot be
   limited to one server or to Docker. Kept on the server, it would let anyone who took the
   server over manage your whole Hostinger account (other servers, domains, billing).
   "Update" also only pulls the newest images: it cannot install one chosen release or go
   back to the one before.
2. **An updater container with the Docker socket** (chosen). The socket is root on the
   server, so this container is the most powerful one, and it is said plainly in
   `deploy/hostinger.yml`. What keeps it to updates:
   - no network at all (`network_mode: none`): nothing can reach it, and it reaches only
     the socket;
   - one input: a file of root's, written by the warden after its own checks, holding
     `v` and a version;
   - every Docker call is checked against a short list in `deploy/updater.py`: pull
     `ghcr.io/robinalexandre/lineup` and `ghcr.io/robinalexandre/lineup-kb` at a release's
     tag and nothing else; read this project's containers; stop, rename, create, start and
     remove the containers of four services (`files`, `warden`, `agent` from the first
     image, `kb` from the second), each created only from its own image at that tag, never
     privileged, never with the socket; tag the images with their major version. No exec,
     no build, no volume, no other image, no other project; the tests freeze the list;
   - read-only, every capability dropped, `no-new-privileges`.

| Who is hostile | What it can do | What it cannot |
|---|---|---|
| The assistant, taken over | Ask for a published later release of its major version, three times a day; refuse to ask | Ask for another image, an older release, a command, a path; reach the updater |
| The warden, taken over | Hand the updater a version | Hand it anything else than `v` and a version; reach Docker |
| A release, bad | Fail its health check: the old containers come back | Stay: it must be healthy within five minutes |
| The updater, taken over | Anything root can on the server: this is why its input and its calls are kept so narrow | Be reached: it has no network and no port |

The updater itself is not recreated by an update: it changes when the project is deployed
again from Docker Manager.

## Release notes

Each release carries its notes in `release-notes/<version>.json`: three to six short lines
for the people who use Lineup, in English, French, Spanish and Simplified Chinese. A tag
without them, or with words for developers, is refused before its images are published
([compat.md](compat.md#making-a-release)). The assistant shows the lines in your language,
else in English.
