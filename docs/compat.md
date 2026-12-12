# Compatibility between versions

The Lineup app from the App Store updates itself; a server updates when its owner says so,
or later. So at any time some apps are newer than their server and some servers are newer
than their apps. Both must keep working: **an older app with a newer server, and a newer app
with an older server.** This page is the rule, how the code keeps it, and how it is checked.

## The rule for the server

- **Add, never take away in one go.** A route, a field of an answer, a value of a field, an
  error code: once a release served it, the next releases serve it too.
- **Deprecate before removing, for two releases at least.** A route or field on its way out
  is listed in `tests/compat/deprecated.json` with the release that deprecated it, marked
  "deprecated since x.y.z" in [hub-api.md](hub-api.md), and still served. It may go once two
  releases served it deprecated: the compat test counts them.
- **Never change what a field means or its type.** A new meaning is a new field; the old one
  stays, filled as before, until it is deprecated and removed as above.
- **A new request field is optional.** Without it, the route does what it did before.
- **A new feature an app may look for raises the API level** (`API_LEVEL` in
  `src/lineup_agent/hub.py`, below), or is a name in `features` of `GET /about` (a feature the
  user can turn off, [hub-api.md §2.5](hub-api.md#25-optional-features)).

## The rule for the apps

- **Feature-detect, never assume a route exists.** Before a screen calls something a level
  brought, it checks `api_level` (`apiLevel()` in the web app, `HubAbout.level` in the native
  one) or `features`. A route answering `404 not_found` means "not on this server": the app
  hides what needs it, says nothing alarming, and never retries in a loop.
- **Ignore what you do not know.** An unknown field is skipped; a field of a shape the app
  does not expect is left out, never a failure of the whole answer; an unknown value of a
  field falls back to a neutral display; an unknown error `code` shows the generic error.
- **Keep the old path while servers may still need it.** An app that moves to a new route
  falls back to the old one on a server below the level that brought the new one.

## API levels

`GET /hub/v1/about` says `api_level` to anyone, and the server's release (`version`) to a
paired app only, so a stranger cannot tell which release runs there
([hub-api.md §2.4](hub-api.md#24-about-the-hub)).

| Level | First release | What an app may rely on |
|---|---|---|
| 0 (no `api_level`) | 1.0.0 to 1.3.0 | What `features` lists; anything else may answer `404` |
| 1 | 1.4.0 | `api_level` and, to a paired app, `version` in `GET /about` |
| 2 | 1.4.0 | The server's updates: `GET`/`PUT /updates`, `POST /updates/install` ([hub-api.md §24](hub-api.md#24-updates-of-the-server)) |
| 3 | 1.5.0 | With `location`: `GET /location`, the `continuous` and `visit` sources (`sources` in `GET /location/zones`), `tracking` and `battery` on a position, moves in the history and `lost_phone_hours` in the location settings ([hub-api.md §15](hub-api.md#15-where-the-user-is)) |
| 4 | 1.5.0 | With `dev`: the followed repositories, `/dev/accounts` and `/dev/repos`, and `gitlab` as a dev item's `host` ([hub-api.md §29](hub-api.md#29-followed-repositories)) |
| 5 | 1.5.0 | Each feature's settings set from the app: `configure` and `not_in_app` in `GET /features`, `GET`/`PUT /features/{name}/settings`, `POST /features/{name}/test`, `POST /restart`, and error `detail` in the caller's language ([hub-api.md §2.8](hub-api.md#28-a-features-settings)) |
| 6 | 1.5.0 | With `server_bricks`: `server_add` in `GET /features`, `GET`/`POST /server/bricks` and `POST /server/restart`, a part added to the server by root's supervisor ([hub-api.md §2.9](hub-api.md#29-adding-a-part-to-the-server)) |
| 7 | 1.5.0 | A connector signed in from the app (`/features/connectors/sign-in`, [hub-api.md §2.10](hub-api.md#210-a-connector-signed-in-from-the-app)), and asking a computer to allow self-running handoffs (`/handoff-trust`, [§6.2](hub-api.md#62-handoffs)) |

A level is never lowered. Each new level adds a row here and a line in hub-api.md where its
routes are described.

A feature the user can turn off needs no level: an app finds it by its name in `features`,
which an older server simply does not list. The Watches screen is one (`watches`,
[hub-api.md §26](hub-api.md#26-watches)): its routes are new, so an older app never calls
them, and a newer app shows no Watches screen on a server without the name. Talking to a
session from the app is another (`sessions_remote`, listed with `sessions`,
[hub-api.md §8.4](hub-api.md#84-talking-to-a-session-from-the-app)): without the name the
app shows the sessions read-only, as before. Its token kind `runner` is new too: an older
app lists such a device as it lists an uploader, and an older uploader never sees a
command, since only a `runner` token reads the queue. Sending a pull request's failed CI,
review comment or conflict to its session (`dev_to_session`, listed with `sessions`,
[hub-api.md §8.5](hub-api.md#85-a-pull-requests-or-a-runs-news-sent-to-its-session)) adds
one read-only route; the send itself is §8.4's, so an app without the name shows the Pull
requests and Pipelines screens as before. A GitHub PR's files (`dev_pr_files`, listed with
`dev`, [hub-api.md §7.1](hub-api.md#71-read)) add one more read-only route, and the draft's
topic `hunk` and its optional `permission_mode` answer field: an older server lists no such
name, so the app shows no files and no question; an older app never asks. A GitHub PR's
conversation and its actions (`dev_pr_actions`, listed with `dev`,
[hub-api.md §7.4](hub-api.md#74-a-pull-requests-conversation-and-its-actions-github-only))
are new routes only: an app shows them where the name is listed, and an older app never calls
them. So are the deployments waiting for a review (`dev_deployments`,
[hub-api.md §7.5](hub-api.md#75-deployments-waiting-for-a-review-github-only)); their push
kind `deploy.waiting` is a new category, on by default: an older app shows it as a plain
notification, and a relay older than this release refuses it (the server logs it, nothing
else is affected).

Settings that an app can now change keep working from `.env` both ways too. The accounts
(feature `accounts`, [accounts.md](accounts.md)) are the first: `.env`'s mailboxes,
calendars and contacts are copied into `DATA_DIR/accounts.json` at each start and never
rewritten in `.env`, so an older server started on the same folder still reads `.env` alone
(the accounts added in the app are then left out, not lost), and an app that does not find
`accounts` in `GET /about` shows no Accounts screen. A mailbox's send switch in Accounts is
the one of the sending screen (`mail_send`, `DATA_DIR/mail-send.json`): an app with only
one of the two screens sets the same switch.

## How it is checked

- **The server against every past release:** each release leaves the API it served in
  `tests/compat/api-<version>.json` (`scripts/api_snapshot.py`: every route under `/hub/v1`
  and `/v1`, and the fields of the answers it read with a paired app). `tests/test_api_compat.py`
  replays every snapshot against the code as it is now and fails for a route or a field gone
  without its two releases of deprecation.
- **The apps against an older server:** the web app reads a 1.3.0 server's `/about`
  (`web/lineup/src/test/responses/about-1.3.0.json`) in `src/shared/compat.test.tsx`, and a
  newer one with fields it does not know; the native app does the same in
  `HubFeatureTests` (HubKit).
- **A release tag:** `scripts/release_check.py` runs before the images are published
  (`.github/workflows/images.yml`) and refuses a tag whose version the code does not name,
  whose API snapshot is missing, or whose notes for users are missing or not ready.

## Making a release

Merges are batched into releases; a server that updates itself only ever follows a release
tag, never a merge ([updates.md](updates.md)). So a release is worth the restart it asks of
every server: a few features or fixes together, not each merge.

1. A pull request named `chore(release): x.y.z` raises `__version__` in
   `src/lineup_agent/__init__.py` and `version` in `pyproject.toml`, adds the API snapshot
   (`python scripts/api_snapshot.py --version x.y.z`) and the notes users read
   (`python3 scripts/release_notes.py draft x.y.z`, then rewritten by a person: three to six
   plain lines in English, French, Spanish and Simplified Chinese, the `"draft"` mark
   removed; `python3 scripts/release_notes.py check` says what is still wrong).
2. Once it is merged, tag that commit `vx.y.z` and push the tag. The images workflow checks
   it (`scripts/release_check.py`), publishes the images, then the GitHub release with its
   notes: servers see the release only once its images are there.
3. A major version (2.0.0) is for a change an older app or an older setup cannot follow
   (a setting that must be added by hand): say what to do in the release.
