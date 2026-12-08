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

A level is never lowered. Each new level adds a row here and a line in hub-api.md where its
routes are described.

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
  (`.github/workflows/images.yml`) and refuses a tag whose version the code does not name, or
  whose API snapshot is missing.

## Making a release

Merges are batched into releases; a server that updates itself only ever follows a release
tag, never a merge.

1. A pull request named `chore(release): x.y.z` raises `__version__` in
   `src/lineup_agent/__init__.py` and `version` in `pyproject.toml`, and adds the API snapshot:
   `python scripts/api_snapshot.py --version x.y.z`.
2. Once it is merged, tag that commit `vx.y.z` and push the tag. The images workflow checks
   it (`scripts/release_check.py`), then publishes the images.
3. A major version (2.0.0) is for a change an older app or an older setup cannot follow
   (a setting that must be added by hand): say what to do in the release.
