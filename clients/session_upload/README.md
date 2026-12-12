# Session uploader

`session_upload.py` sends each computer's Claude Code transcripts to the hub, so the
Lineup app can list, read and search every session (`docs/hub-api.md` §8,
[docs/sessions.md](../../docs/sessions.md)).

It is one Python 3 file, standard library only, running with Python 3.9 or later on macOS,
Linux and Windows (Git Bash). This repository is its source of truth. Installing it as a
hook (below) changes the Claude Code setup of a computer: do it one computer at a time.

## What leaves the computer

For every transcript that changed (`~/.claude/projects/<dir>/<session>.jsonl` and the
sub-agents' `<session>/subagents/**/agent-<id>.jsonl`), the lines after the stored offset
become messages, as in API §8.1. Only sessions named by a lower-case UUID, as Claude Code
names them, are read: the Hub refuses any other session id.

| Sent | Never sent |
|---|---|
| Typed prompts, slash commands (`/name args`), `!` shell commands | Tool output, of any kind (a tool result is only `ok: true/false`) |
| Claude's text replies | Thinking blocks |
| Tool calls as name plus a short label, 120 characters at most: the description, else the file, notebook or folder path, the search pattern, the URL (scheme, host and path: no user part, query or fragment), the skill name, else the first command line | Tool inputs beyond that label (file contents, edits, full commands, URL queries) |
| Questions (`AskUserQuestion`) and plans (`ExitPlanMode`) | Images (only their count) |
| Compaction, turn duration and away-summary markers | Claude Code's own framing: caveats, reminders, task notifications, `!` and local command output (`<bash-stdout>`, `<local-command-stdout>`), IDE context (`<ide_opened_file>`, `<ide_selection>`), and any other element named with a hyphen or an underscore that opens as Claude Code's wrappers do, with no attribute at the start of a line (a wrapper it may add later; `<app-nav [items]="x">` or a `<router-outlet>` mid-sentence is typed markup and stays), `isMeta` lines, interrupts. Framing is dropped block by block, whatever its length: the typed text next to it is kept. A command output left open takes the rest of the text with it, and so does any tag past the first MiB of a line |
| | Compaction summaries (`isCompactSummary`): written by the model, the compaction marker stands for them |
| Title, last prompt, PR links, cwd, branch, version, entry point | |

Every text is redacted here before it is sent, then cut at 20 000 characters; the server
redacts again. Both run the same rules: they live in `src/lineup_agent/redaction.py`, and
this script carries a byte-for-byte copy of them between its two `shared redaction` lines
(it runs alone, so it cannot import them). Change the rules there, then run
`python3 scripts/vendor_redaction.py`; `tests/test_redaction.py` fails while the copies
differ, and tests both on the corpus in `tests/fixtures/redaction/`.

The rules fail closed: a value is masked unless it is known to be harmless, and an error
while redacting masks the whole text. Redaction replaces the value with `[secret]` and
keeps the name around it (`GITHUB_TOKEN=[secret]`, `Authorization: Bearer [secret]`):

- Private key blocks (PEM, OpenSSH, PGP, encrypted), whole: up to their END line; without
  one, the header and the key lines right after it (base64, PEM's `Proc-Type` and
  `DEK-Info`, written out or as `\n` in JSON), so a text that only names the header keeps
  the rest; the base64 before an END line left alone; PuTTY's private lines.
- Known token shapes: Anthropic, OpenAI, GitHub (from 8 characters; the config sync
  refuses them from 30, and its shapes are masked wherever they start, `\nghp_…` or
  `TOKEN_ghp_…` too), GitLab, Azure DevOps PATs, Slack tokens, app tokens (`xapp-…`) and
  webhook URLs, AWS access keys, Google API keys, OAuth tokens (`ya29.…`, `1//0…`) and
  client secrets (`GOCSPX-…`), Stripe (keys and `whsec_…`), Paddle
  (`pdl_live_apikey_…`), Doppler (`dp.st.…`, `dp.pt.…`, `dp.sa.…`), Hub tokens
  (`hub_…`), npm, PyPI, Hugging Face, DigitalOcean (`dop_v1_…`), Tailscale (`tskey-…`),
  Telegram bot tokens, Brevo (`xkeysib-…`), SendGrid (`SG.…`), age keys
  (`AGE-SECRET-KEY-1…`), JWTs, Discord and Office webhook URLs.
- `Authorization` and `Proxy-Authorization` whatever their scheme (`Bearer`, `ApiKey`,
  `Bot`, `SSWS`, `$(echo … | base64)`): everything after the scheme, to the closing quote
  or the end of the line. `X-Api-Key`, `Private-Token` and the other token headers,
  `Bearer` / `Basic` values; `Cookie` and `Set-Cookie` headers whole; signatures and
  tokens in URL queries (`sig=`, `X-Amz-Signature=`, `access_token=`).
- Passwords in URLs, with or without a user, an `@` in the password included
  (`postgres://app:[secret]@db`, `redis://:[secret]@cache`), and a generated-looking user
  part alone (`https://[secret]@dev.azure.com/…`).
- Assignments whose name, of any length, holds a secret word anywhere (`token`, `secret`,
  `password`, `passphrase`, `credential`, `apikey`, `dsn`: `GITHUB_TOKEN_2`,
  `DB_PASSWORD_PROD`, `SECRET_KEY_BASE`, `accessToken`) or ends in `pass` or `pwd`, in
  shell, `.env`, JSON (escaped `\"` JSON too), YAML, Markdown (`**Password:** …`,
  `` `DB_PASSWORD`: `…` ``), Python, JavaScript, R, Perl or PHP form, typed or not
  (`password: str = …`), keyed too (`os.environ["DB_PASSWORD"] = …`,
  `$_ENV['DB_PASSWORD'] = …`, `headers['X-Api-Key'] = …`). A quoted value (`$'…'` too) is
  masked to its closing quote, or to the end of its line when it has none, with what is
  glued after it (`'it'\''s…'`); a literal further in the statement (`"abc" + "…"`,
  `args.password or "…"`, `x if prod else "…"`) masks the statement, over a trailing
  backslash too. A bare value starts on anything but a space or a quote
  (`PASSWORD=;Zx9…`), takes what is glued after a comma, a quote or a bracket
  (`Zx9,hunter2`), and when its name starts the line (after `export` or a list mark), the
  rest of the line, less a trailing `# comment`. A name ending in `key`, `pat`,
  `auth`, `pw` or `cred` (`OPENAI_KEY`, `AZURE_DEVOPS_EXT_PAT`, `ICLOUD_PW`) has its
  value masked when the value looks generated. An unquoted `name: value` counts when the
  value looks generated, stands alone on its line or its name starts the line
  (`password: hunter2`). So do XML elements (`<password>…</password>`), name and value
  pairs (`<add key="ApiKey" value="…"/>`, Kubernetes `env`), `SetEnv`, `setenv`, `setx`,
  the Dockerfile's `ENV` and `aws configure set`, and a connection string's `Pwd=` (`PWD`
  holding a path is the working directory). A setting about a secret is no secret
  (`TOKEN_TTL`, `PASSWORD_MIN_LENGTH`, `SECRET_NAME`), nor is a number under 6 digits
  after a weak name or `pass` (`tests pass: 4025`); a strong name's PIN is masked.
- Any flag named like a secret, given with `=` or a space (`--db-password`,
  `-storepass`; not `--password-stdin` nor `--ask-pass`), `-passin pass:…`, `-u` /
  `-U` / `--user` / `--proxy-user name:value` on any command, an empty user, an email
  user, joined flags (`-sSu`), a quoted value with spaces, a quoted user or password
  (`jane:'…'`, `"jane":"…"`) and a quote or `\ ` inside the password included (but `sort -u`,
  `id -u`, `date -u`, `rsync -u`, the container tool's own `-u` (not a `curl -u` run
  inside a container), and `uid:gid` digits), `-p` of `docker login`, `az login`,
  `mongosh` and `sshpass`, `mysql -p<password>`, `redis-cli -a`, `gh secret set --body`,
  `security add-generic-password -w`, `.netrc` passwords.
- `doppler secrets set NAME=value` and `doppler secrets set NAME value`: the values, every
  name kept (the first bare word is the name, the next ones are values).
- "mot de passe : …", "mdp : …".

Left alone: real references to a value kept elsewhere (`$GITHUB_TOKEN`, `${DB_PASSWORD}`,
`${{ secrets.X }}`, `<your key>`, `$(cat file)`, `process.env.API_KEY`,
`os.environ["X"]`, `env("X")`) with nothing after them but the end of their statement (a
fallback such as `|| "…"`, `or "…"` or `?? '…'`, or a conditional's `else "…"`, masks the
statement; a `$(…)` that runs `echo`, `printf` or a `<<<` here-string is no reference),
placeholders (`none`, `changeme`, `***`), and code such as `max_tokens=4096`,
`token = self.token` or `fetch(token=token)` when nothing in it looks generated and no
literal comes after it in the statement. A text a mask was written into is read again
(three times at most), so what comes back is one the rules leave as it is. The shapes
still known to leak are listed in `tests/fixtures/redaction/README.md`. A complete call is left alone only after a name that may be a key
(`*_KEY`): `password = input(…)` is masked. A password written as prose ("the password is
…") is not recognised. Line conversion and redaction take time linear in the line,
whatever its shape (tests time the worst shapes found). Lone surrogates (half an emoji, as
a writer cutting a string leaves them) become `�`. To see exactly what a transcript would
send:

```sh
python3 session_upload.py preview ~/.claude/projects/<dir>/<session>.jsonl --limit 50
```

## Files

All local to each computer, never synced. The folder is kept at mode 700 and every file
in it at mode 600 (where the system has modes): the state names every session's folder,
branch, title and last prompt.

| Path | What |
|---|---|
| `~/.claude/session-upload/token` | The uploader token (`hub_…`) and, on the next line, the Hub origin it was paired with |
| `~/.claude/session-upload/config.json` | Hub URL, machine name, device id |
| `~/.claude/session-upload/state.json` | Per transcript: lines and bytes sent, a hash of its first line, the session facts seen so far, a smaller batch size after a timeout, failures; the last run, the last error, a pause |
| `~/.claude/session-upload/running.json` | The transcript a hook run is working on, while it works on it |
| `~/.claude/session-upload/upload.log` | Errors, one line each, rotated at 256 KiB |

`CLAUDE_CONFIG_DIR` moves `~/.claude`. `SESSION_UPLOAD_HOME` moves the uploader's folder
for the commands run by hand; the hooks ignore it, so the hook's environment cannot point
them at another token. `SESSION_UPLOAD_HUB_URL` overrides the paired URL (a name of its
own, so a project's `HUB_URL` never redirects the token), within the origin the token was
paired with: the token is never sent to another origin, whatever the environment or the
config say. A token file from before origins were kept gets the configured URL's origin
written next to it the first time the Hub takes the token there; until then, with no
config URL either, the override is refused and the uploader asks to pair again. A Hub URL with a user part, a query or a fragment is refused. The machine
name is `~/.claude-sync/.machine` (`mac`, `windows`), else `--machine` at pairing, else
the platform. (`~/.claude-sync/.machine` is where the config sync of
[claude-code-kit](https://github.com/robinalexandre/claude-code-kit) names a computer.)

## Install on a computer

1. Mint an `uploader` pairing code on the hub (`POST /hub/v1/pairing-codes` with
   `{"kind": "uploader"}`, from the app's list of devices or with `AGENT_API_TOKEN`).
2. Copy the script next to the other hooks and pair (your agent's `PUBLIC_URL`):

   ```sh
   cp clients/session_upload/session_upload.py ~/.claude/hooks/session_upload.py
   python3 -I ~/.claude/hooks/session_upload.py pair --url https://agent.example.com/hub/v1 --code <CODE>
   ```

3. Add the hooks to `~/.claude/settings.json`. `-I` keeps Python from importing modules
   out of `~/.claude/hooks` or `PYTHONPATH`. On Windows, use a native Windows Python
   (`py -3 -I` in place of `python3 -I`): under an MSYS or Cygwin Python, the open
   sessions and the lock read Windows process ids as their own.

   ```json
   {
     "hooks": {
       "Stop": [{"hooks": [{"type": "command", "command": "python3 -I ~/.claude/hooks/session_upload.py upload --hook", "timeout": 10}]}],
       "SessionStart": [{"hooks": [{"type": "command", "command": "python3 -I ~/.claude/hooks/session_upload.py open --hook", "timeout": 10}]}],
       "SessionEnd": [{"hooks": [{"type": "command", "command": "python3 -I ~/.claude/hooks/session_upload.py open --hook", "timeout": 10}]}]
     }
   }
   ```

4. Send the recent history once, then check:

   ```sh
   python3 -I ~/.claude/hooks/session_upload.py backfill --days 30
   python3 -I ~/.claude/hooks/session_upload.py status --check
   ```

## Commands

| Command | Used by | Does |
|---|---|---|
| `upload --hook` | Stop hook | Sends what every changed transcript gained since the last run, the hook's own session first. A transcript never seen is taken when it changed after the first run; older history is for `backfill` |
| `open --hook` | SessionStart, SessionEnd | `PUT /sessions/open` with the sessions running now (Claude Code's `~/.claude/sessions/<pid>.json` whose process is alive), minus the one ending. `send_open(…, states)` adds where each session stands; the coder calls it every minute (`coder/hub_report.py`) |
| `backfill --days N` | By hand | Sends every transcript changed in the last N days, without a time budget |
| `status [--check] [--json]` | By hand | Last send, last run, last error, sessions sent and waiting; `--check` asks the Hub who the token is (`GET /devices/me`) |
| `pair --url URL --code CODE [--name] [--machine]` | By hand, once | `POST /devices/pair`, stores the token (mode 600) and the config |
| `preview TRANSCRIPT [--limit N]` | By hand | Prints the messages a transcript would send, one JSON per line; sends nothing |

## How it behaves

- **Never in the way.** `upload` and `open` always exit 0 and print nothing. They work for
  5 seconds (`--budget`, checked between requests and every 200 lines read), and a
  watchdog ends the process one second after the budget whatever it is doing (a Hub that
  trickles its answer, a slow name lookup). They log errors to `upload.log` and pick up
  where they stopped at the next run.
- **One run at a time.** A lock file holds the running process's id. A second run while
  one is working leaves at once. The lock is taken over when its process has ended (a run
  stopped by the watchdog), or when it was not refreshed for two minutes: it is first
  moved aside in one step, so of two runs that both find it stale only one takes it. A
  long `backfill` refreshes it after every request, and a run only removes a lock that
  still holds its own id.
- **Incremental.** Each transcript keeps its line and byte offset. A request carries
  `from_line` (lines the Hub has) and `to_line` (complete lines read); a last line still
  being written waits. Requests are gzipped and hold at most 2000 messages; a `413` halves
  the batch for that transcript, for the rest of the run.
- **Slow uplink.** A request that times out halves that transcript's batch for the next
  runs (it grows back with each answer that comes within a second), and the transcript
  goes after the others next time, so it never holds them back. After two runs in a row
  that could not reach the Hub at all, the hooks pause for a minute, then two, up to five,
  so each Stop does not wait its whole budget while the Hub is away; `backfill` does not
  wait out that pause.
- **Gap.** A `409 gap` answer names the line the Hub expects: the uploader rebuilds its
  state up to that line from the file and sends again from there.
- **Rewritten transcript.** A file shorter than its offset, or whose first line changed, is
  sent again from line 0 with `"reset": true`. The reset stays in the state until a
  request carrying it succeeds.
- **Quiet transcripts.** A transcript with no message yet (only snapshots or titles) is not
  sent until it has one.
- **Only the Hub's answer counts.** Redirects are refused (the token never follows one),
  and a `2xx` answer without an integer `next_line` at least `to_line` stores nothing.
- **Token refused** (`401`, `403`), Hub unreachable, redirecting or failing (`429`, `5xx`):
  the run stops, offsets stay, the error shows in `status`. A `Retry-After` pauses the
  next runs until then.
- **A transcript that fails** (the Hub refuses it with a `422` or another `4xx`, a line
  the uploader cannot convert, a file it cannot read, or the watchdog ending a hook while
  it was on that transcript): the others go on, and it goes after them next time; after
  three failures in a row it waits a day before it is tried again (`status` counts them).
- **State.** `state.json` is written every two seconds of work and at the end of a run,
  and drops the records of transcripts Claude Code has deleted. A record of the wrong
  shape is dropped and rebuilt from its transcript (the Hub upserts what it already has).

## The runner

`session_remote.py`, beside the uploader, runs on this computer what the Lineup app sends
to its sessions: a message to a session, or a new session ([docs/sessions.md](../../docs/sessions.md#from-the-app),
API §8.4). Standard library only, Python 3.9 or later, macOS, Linux and Windows (Git Bash
with a native Windows Python). It loads `session_upload.py` from its own folder (for the
hub client, the files and the redaction), so the two are installed together.

| Command | Does |
|---|---|
| `pair --url URL --code CODE [--machine] [--name]` | Pairs with a `runner` code (never an uploader's), stores `runner-token` (mode 600). Still off here afterwards |
| `on` / `off` | This computer's own switch (`remote.json`); says it to the hub once. Off, `run` asks the hub for nothing |
| `allow FOLDER [--name ID] [--default]` / `disallow ID` | The folders the app may start a session in, by name (`[A-Za-z0-9._-]`); a message goes only to a session that started inside one. The first is the default |
| `status` | The switch, the hub, the folders |
| `run [--once]` | Long-polls the hub and runs what comes. Keep it running (launchd, systemd user unit, a scheduled task at logon); not paired or off, it looks again every minute |
| `permission --command ID --run ID [--live KEY] --home DIR` | The `PermissionRequest` hook the runner writes into each process's settings; not for you to call |

What it runs, and nothing else: `claude -p --input-format stream-json --output-format
stream-json --verbose --replay-user-messages --include-partial-messages
--permission-prompt-tool stdio --permission-mode <default|acceptEdits|plan>
--settings <the run's file> --resume <id>` (a message) or `--session-id <id>` (a new
session). Each message goes on standard input as one stream-json user message under the
uuid the hub gave it, with its images (checked again here on their bytes); the stdin stays
open while the process runs, so a later message to the same session goes into the same
process (after an interrupt request for "send now"), and the process stays
`keep_alive_seconds` (180) after its last turn. After a restart, a message the hub queues
again is looked for in the session's transcript by its uuid before it is sent again. While
a run lasts, it tells the hub what Claude is doing (`activity` events, at most once a
second: a line per tool call, the reply's text up to its last whole word, each turn's
end), redacted. The
`claude` found on `PATH`, or `remote.json`'s `claude`. With a branch: `git check-ref-format
--branch`, then `git worktree add` under `<folder>/.claude/worktrees/lineup-<branch>` when
the branch has no worktree yet. Each command it gets is checked again here (ids, mode,
folder, branch) whatever the hub said. As a run starts, it tells the hub the rights the
session gets in that folder (the permission rules, the default mode and the hooks of
`.claude/settings.json` and `.claude/settings.local.json`, and its own hook), each with
its file, redacted, for the app's page about them. The run carries `LINEUP_RUNNER=1`, so
the coder's own permission hook leaves its prompts to the runner; Claude Code starts in a
process group of its own (`claude.exe` before `claude.cmd` on Windows) and a stop ends its
whole tree.

| Path (in `~/.claude/session-upload/`) | What |
|---|---|
| `runner-token` | The runner token and the hub origin it was paired with |
| `remote.json` | `url`, `machine`, `enabled`, `repos` (name to folder), `default`; optional `claude`, `max_runs` (2, processes at once), `max_minutes` (120, per turn), `keep_alive_seconds` (180) |
| `remote-runs/` | A process's settings file, its error output and the command its turn is on (for the hook), while it runs only |
| `remote-session-rules/` | Per session, the allow rules the user chose "always for this session" in the app; read for that session's next processes only |
| `remote.log` | Errors, one line each |

`tests/test_session_remote.py` runs it against a fake hub, with a stand-in for Claude Code
that calls its permission hook as Claude Code would.

## Tests

`tests/test_session_upload.py` runs the script against a fake Hub on localhost: line
conversion and its time on the worst shapes found, redaction and its time on text without
spaces, odd lines (lone surrogates, numbers out of range, wrong types), offsets, partial
lines, the gap answer, resets, batching, timeouts and pauses, the lock, the time budget
and the watchdog (a Hub that trickles), redirects and answers that are not the Hub's,
failing and refusing Hubs, transcripts that fail, a state of the wrong shape, file modes,
the token's origin, open sessions, pairing, status and Windows paths and line endings.
`tests/test_redaction.py` runs the shared redaction corpus on this script's copy of the
rules and on the server's, checks the two copies are the same and that the script still
parses as Python 3.9.

```sh
ruff check . && ruff format --check . && pytest -q tests/test_session_upload.py tests/test_redaction.py
```
