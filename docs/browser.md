# Remote browser: sites behind your login

| | |
|---|---|
| **What it does** | A real Chrome next to the agent: you log into a site in it from a link, the agent then opens pages, clicks and downloads there. Optionally, pages as seen from another country through a VPN subscription, and sites that refuse a server reached through that VPN or your home connection. |
| **What you need** | Docker, some 700 MB of memory, and a way to reach the browser's page: Caddy or Traefik on your own domain (behind a login page), or Tailscale. A VPN subscription for the other-country part; a Linux machine at home on your tailnet, or a proxy you run at home, for the home connection. |
| **Settings** | `BROWSER_PUBLIC_URL`, `BROWSER_GATE`, `BROWSER_DOMAIN`, the `AUTH_` settings, `VPN_SERVICE_PROVIDER`, `BROWSER_VPN_SITES`, `BROWSER_HOME_SITES`, `BROWSER_PASSWORD_FILL`, the `BITWARDEN_` and `ONEPASSWORD_` settings; the wizard's `browser` item. All of them: [settings.md](settings.md#remote-browser). |
| **Check it works** | `scripts/browser-check.sh` says Chrome answers the agent, and where the home sites go out; `browser_open` is in the startup log's tools (the log says why not otherwise); ask it to open a page that needs JavaScript, then to log you into a site. |
| **Verified** | Run against the real service: the agent's code (Google Chrome stable driven through Patchright, the human-paced clicks and typing, the tab take-over, the robot-check handling, sites through the VPN and through a Tailscale exit node at home, the relay, profile and home scripts), behind Traefik on the host network, in an earlier setup. Here: the Compose files merged with `docker compose config`, the filtering proxy's files parsed by the real Squid image; none was started ([below](#if-it-doesnt-start)). A proxy of your own at home (`BROWSER_HOME_PROXY`) was never run. Uploads (`browser_upload`) were run against real headless Google Chrome over its control port on a local test page (a visible field, a hidden one behind a button, a drop zone): a PDF and a PNG arrived byte for byte; never against a real site's form or through the container's proxy. Filling logins was tested against a stand-in page and recorded vault answers (a Bitwarden vault encrypted here the way Bitwarden encrypts one, 1Password's SDK replaced by a fake): never against real Chrome, a real Bitwarden or Vaultwarden server or a real 1Password account; nor the session restore policy against the Chrome image. |

Optional, Docker only. A real Chrome runs next to the agent. You log into a site in it from
a link (your password never goes through the agent), the session stays in Chrome's profile,
and the agent can then open pages, click and download on that site: fetch a certificate from
a tax office or an insurer, a statement from a bank, an invoice from a shop account, and
keep the file or attach it to an email draft. It also opens public pages that need
JavaScript, which the plain page reader ([web.md](web.md)) shows empty.

```
you: the link the agent sent  ─►  HTTPS (Caddy, Traefik, Tailscale)  ─►  browser-gate ─► Chrome's page
                                                                          └─ asks the login page first
agent ──control port, internal network only──►  browser-cdp relay ──►  the same Chrome
Chrome ──►  browser-proxy (refuses private addresses)  ──►  websites
```

**None of the Compose files of this page could be started while they were written**: no
Docker was available. The agent's code ran behind Traefik on the host network; the
Compose files were then reshaped into this repository's `compose/` overlays (a gate container, Caddy, a tailnet-only variant, a VPN
provider as a setting) and only checked as valid YAML. Expect to adjust something on first
start, and see "If it doesn't start" at the end.

## What the agent does with it

- `browser_open` opens a page and returns its text and numbered elements (links, buttons,
  fields), or downloads it if it is a document. Chrome's PDF viewer is turned off by a
  managed policy, so a PDF is always saved as a file rather than shown.
- When a page asks to log in, `request_login` opens it in Chrome and returns the link the
  agent sends you. You log in there, say it's done, and the agent carries on. Each site is
  asked once: the session lasts as long as the site keeps it (months for some, hours for
  banks and administrations).
- `browser_click` (with `download` to keep the file) and `browser_type` act inside your
  accounts. Each comes back to the model with a capture of the screen, to check what
  happened. A click on an entry of a drop-down list chooses it in its list, and a link or
  button kept hidden or moving (a menu's `javascript:void(0)` entry) gets its click event
  from a script once a mouse click can't reach it.
- `browser_upload` puts a file the conversation kept (`list_saved_files`) into an upload
  field of the open page, as a person picks it in the file dialog: an `<input type=file>`,
  also a hidden one behind a button or a drop zone (give the number of the field, or of the
  button or zone beside it; with none, the page's only upload field), or, for a drop zone
  with no field behind it, a drop of the file on it. The file is named, never a path: only
  a saved file of this conversation goes, and its bytes travel over Chrome's control
  connection, so nothing is copied into the browser's container and no folder is shared
  with it. Up to 30 MB, from the shared window only (not from a country). Same fences as a
  click (only on your request, in a request that read only that site), a capture comes
  back, and the page's own send button is then clicked by the agent. **Your own message
  is the go, for a site you pointed at:** a file you attached to it, or whose whole saved
  name you wrote in it (not a part of a longer name), goes without asking again when the
  site is one you named in your message (its subdomains count; a file's name such as
  `report.zip` is never taken for a site) or a tab that was already open before the
  request (the tabs are noted before the request drives the browser, never after); a file you attached does not count as content read for this
  tool (anything else read still does). In every other case (a site the attachment's own
  text led the agent to, an older file, one an email or a page handed over) the upload
  waits for your go: the reply lists the file's name and the site's host, read once when
  it waits, and on your agreement the code checks the open page is still on that host and
  the file is the same (name and content) before it sends, else nothing goes. A task, a
  plan the agent wrote or a forwarded message never counts as your message.
- The snapshot numbers a dialog's and the page's main area's elements first, the side
  bars' last, and says how many it left unnumbered. An element keeps its number while the
  page lives, so ticking a box renumbers nothing. A bare icon is named by its label, its
  title or its icon, and by its row (`download icon in row «July 2026 6,00 €»`).
  `browser_click` with `row` (text the row shows) and `text` (part of the control's name,
  e.g. `download`) clicks a button or link inside that row, never its check box: for
  lists whose rows hold only icons, like many invoice lists.
- **A tab you left open is taken as it is.** When `browser_open` asks for a site and a tab
  of that site is already open in the browser (you passed a robot check there, or moved
  to the page you want), the request's first `browser_open` takes that tab without
  reloading it, under the same rules as opening the page it shows, and clicks and typing
  act on it. Later pages of the site load in that same tab; `reload: true` loads the
  address instead.
- `browser_screenshot` keeps a PNG of the page the request opened (a product and its
  price, a confirmation), which can then be attached to a draft.
- A page that timed out comes back saying not to guess the site's other addresses, and
  Chrome's own error page, left in the tab by a page that didn't open, is never acted on.

## From a phone

The browser's page is Selkies' own, with a helper added at the container's start
(`compose/browser/browser-viewer.sh` puts `compose/browser/viewer/phone-helper.js` first
in it):

- On an iPhone or iPad, the picture is drawn on a canvas (`?offscreen_worker=false`)
  rather than played in a `<video>`, which iOS, an app's in-app browser above all, won't
  start without a tap (a black screen with a play button). A stream still waiting starts
  on the first tap anyway. There is no sound, and the stream stays on WebSocket: WebRTC
  plays the picture with its sound, which iOS blocks.
- "⌨︎ Type / paste", at the top, opens a native field: paste, type, or let the phone fill
  the login or password from its keychain ("Hide" makes it a password field). Tap the
  site's field in the picture first, then "Send" (or the keyboard's send key): the text is
  typed there as keystrokes, never through the remote clipboard, and the field empties at
  once. Nothing typed there is stored or logged by the page. Tab, Enter and Backspace have
  their buttons, and A− / A+ zoom the site itself, as the page can't be pinched. The
  helper speaks English or French, as the phone's browser does.

## Logins from your phone's passwords

On by default (`BROWSER_PASSWORD_FILL`). You don't type a password into the remote page.

**From the chat**, without opening the browser: when the assistant needs you to log in
on a site, it opens the site's login page itself and its reply in Lineup's chat ends with
**🔑 Fill my login on <site> from my passwords**, a line the code writes (the model can't).
Tap it: the sheet below opens over the chat, for the tab the assistant opened. If that
page has no login form (a ticket page, a home page), the server first clicks the page's own
**Log in** / **Se connecter** / **My account** link or button for you (never a log out or a
sign up) and waits a few seconds for the form. Your phone's AutoFill gives the email and password; the server fills the email, and on a login
in two steps (the email first, the password on the next screen) sends that step and fills
the password once its field shows, on the same origin or on another `https` host of the
same site (a login subdomain); then it sends the form. The chat
then tells the assistant it's done, and it goes on with the site.

**From anywhere else**: **Fill from my passwords** in Lineup (Settings > Features > Remote
browser, or the button of the browser opened inside the app on an iPhone, iPad or Mac)
fills the page you see in the remote browser. Tap its login field first if it has
several forms; otherwise the page's own login form is the one filled.

1. The app asks the server which field the page you see has focused
   (`GET /hub/v1/browser/login-field`), and opens a sheet that says **You're signing in to
   leclerc.fr**, with the page's full origin under it.
2. The sheet has a real login field and a real password field, marked as such for the
   system. Your phone's AutoFill offers the logins it holds, from Apple Passwords,
   1Password, Bitwarden or any AutoFill provider, behind Face ID or Touch ID; a browser and
   its password manager extension do the same in Lineup on the web. Neither iOS nor a
   browser lets an app say which site the login is for: the AutoFill bar suggests the
   logins saved for Lineup itself, and its key icon lets you search for the site's. The
   sheet names the site so you pick the right one.
3. **Fill** sends the two values once, over the app's own authenticated connection to your
   server (`POST /hub/v1/browser/fill`), with the origin the sheet showed. The app empties
   its fields at once, whatever the answer.
4. On the server, the filler (`src/lineup_agent/password_fill.py`), not the model, checks
   **at that moment** that the tab you see is still on exactly that origin, and that the
   focused field is in the page itself, not in a frame. Then it sets the two values on the
   form's login and password fields of the page, as values of those elements (not as
   keystrokes a page could send elsewhere), and overwrites its copy. You press the site's
   own button to sign in.

A site that asks a two-factor code after the password: once a fill from the chat put the
password in, the app looks for a code field for up to eight seconds and the same sheet turns
into **Enter the code** (site and origin shown again). The code is typed once, on exactly that
origin, and the form is sent; if the site still asks for one a few seconds later the sheet says
so and lets you retry, and cancelling tells the chat the site is waiting for a code. Checked by
automated tests only, not yet against a real site.

Refused, with nothing typed: the page moved to another origin between the sheet and the
fill (`origin_changed`), the page is served over plain `http` (`insecure`: anyone on the
way could read the login, or swap the page for one that sends it elsewhere), the focused
field sits in a frame (`in_frame`: a login form inside another site's frame is the classic
way to catch one), or the page has no login field (`no_field`).

What it never does: keep the values (no file, no log line, not even on an error; the
request's bytes are overwritten once read), show them in an answer, or let the model ask
for a fill. Only a paired app reaches these routes, on your tap, with the bar of past
positions: a trusted native app, or a browser that passed its passkey check in the last
minutes; the agent has no tool for them, so a page or a mail it read can't trigger one.

Once a login was filled on a tab, the server holds that tab, in its own memory (never a
mark the page could remove), and the assistant reads **nothing** of it: no snapshot,
capture, text, address or title, no click by text or row, no typing. It may only click a
numbered element it had before the fill (the form's submit button) and wait. Hiding the
password wherever a page might show it is an open-ended list; refusing every read is
complete. The hold ends when the main frame navigates (a new page, or an address change in
the same page), the page has finished loading, and the raw page then holds the password
nowhere: text, every attribute, fields' values, open shadow roots, and the address split
into its path, each query value and its fragment, each decoded (`+` as a space), all
compared in lower case too, recognised by salted fingerprints, never the value, in every
frame of the page. If it is still there, the address won't decode, or the page has a frame
from another origin or a closed shadow root that no check can read, the tab stays held and the assistant asks you to
continue in the browser's page; a check that can't be made keeps the hold. Past the hold,
for as long as the tab is open, a second layer still blanks a filled login in snapshots and
masks it in captures (a read whose check can't run is refused), and a "show password"
control is never clicked. The assistant's
browser tools run no script of their own choosing.

Apple Passwords has no server API: the phone's AutoFill is the way to use it here, and
the recommended one for every password manager, since your vault never leaves your phone.

## Logins from a password vault

Off by default, for logins the assistant fills by itself in a plan you approved. Turn one on
in Settings > Features (**Bitwarden vault for logins**, **1Password vault for logins**) and
fill its sheet, or set it in `.env`.

**Use a dedicated vault that holds only the logins Lineup may use.** Never point it at your
everyday vault: whoever takes over the server could read every login in it.

| | Bitwarden or Vaultwarden | 1Password |
|---|---|---|
| What to create | a dedicated account (a second free account, or a member of your organization) that sees only one collection with those logins | a vault with those logins, and a [service account](https://developer.1password.com/docs/service-accounts/) that may read that vault only |
| What the server keeps | the account's personal API key (Account settings > Security > Keys > View API key) and its master password | the service account's token and the vault's ID |
| Settings | `BITWARDEN_ENABLED`, `BITWARDEN_URL` (`https://vault.bitwarden.com`, `https://vault.bitwarden.eu` or your Vaultwarden's address), `BITWARDEN_EMAIL`, `BITWARDEN_CLIENT_ID`, `BITWARDEN_CLIENT_SECRET`, `BITWARDEN_PASSWORD`, optionally `BITWARDEN_COLLECTION` | `ONEPASSWORD_ENABLED`, `ONEPASSWORD_TOKEN`, `ONEPASSWORD_VAULT` |
| Image | `EXTRAS` with `bitwarden` | `EXTRAS` with `onepassword` (1Password's official SDK) |

How a login is found and filled:

- Only by the filler, from the page's top-level address at the moment it fills, and only on
  an `https` page. By default a login goes to the **exact host** its item holds: an item
  for `www.leclerc.fr` fills `www.leclerc.fr`, never `leclerc.fr`, a subdomain under it
  (`user-content.www.leclerc.fr`, where others' pages can live) or a look-alike
  (`leclerc-fr.com`). An item's own Bitwarden rule is followed when it has one: base domain
  (the same registrable domain, from the public suffix list, so two shops on
  `myshopify.com` are two sites), host, starts with, exact; a regular expression and
  "never" never match here. On 1Password, a website set to never fill is skipped. Addresses
  are parsed, never compared as text: scheme, host and port must be the same before a path
  is looked at (`/account` covers `/account/login`, not `/accountevil`), an item without a
  port fills only the usual one, and a page address carrying a user name
  (`https://leclerc.fr@evil.example/`) gets nothing.
- Bitwarden: the server signs in with the API key and decrypts the vault itself with the
  account's password, as Bitwarden's own apps do (its key derivation, the account key, the
  organization's key); it keeps nothing decrypted after the fill. 1Password: read-only calls
  of the SDK (list the vault's items, read one).
- Several logins for the site: nothing is filled (`several_logins`); keep one, or fill it
  from your phone.
- On your tap: **Fill from Bitwarden** (or 1Password) in the same sheet sends only the
  origin (`POST /hub/v1/browser/vault-fill`); the values never reach your phone.
- By the assistant: `browser_sign_in`, only in a plan you approved that names the exact
  host the page is on (`www.leclerc.fr`, not only `leclerc.fr`), and only while the
  request read nothing but that site's pages (the same rule as clicking).
  It learns `filled` or `no_login_for_this_site`, never the login. The login name may then
  show in a capture of the page, as the site prints it; the password never does.

## What each way protects against

| Threat | Fill from the phone | A vault on the server |
|---|---|---|
| A page or a mail asking the assistant to reveal or send a password (prompt injection) | The model has no way to ask for a fill and never sees a value | The model only gets `filled` or `no login`; values never enter its context, a tool result or the journal |
| A look-alike site (`leclerc-fr.com`) | You see its name in the sheet; your password manager doesn't offer the real site's login there | The item's exact host only: a look-alike has no login |
| A page on a subdomain others can publish on (`user-content.example.com`) | You see the full origin in the sheet | Not the item's host: no login, unless the item itself says base domain |
| A page served over `http` (read or rewritten on the way) | Refused (`insecure`) | The same |
| A page moving to another site after the sheet opened | Origin checked at fill time: refused | The same |
| A login form in a frame of another site | Refused (`in_frame`); values only go into the page's own fields | The same |
| A stolen app token | A browser's token fills nothing without its passkey check, nor does an app paired with a browser's code (the bar of past positions); a trusted app's token can type text into the remote page and reads nothing back | The same bar before the vault fills anything |
| The assistant revealing a filled password (a "show password" toggle, then a capture) | While held (by the server, not the page), nothing of the tab is read at all; the hold ends only on a navigation after which the raw page no longer holds the password, else you continue in the viewer | The same |
| A compromised server | Holds no password (Chrome's own password manager is off): only the session cookies already in the profile | Holds the vault's key and password: **only the dedicated vault is exposed**, hence a vault with nothing else |

## Sessions that last

A login is typed once per site, then kept as long as the site keeps it:

- Chrome's profile, cookies and all, lives in the `browser_profile` volume
  (`/config/chrome-profile`), so it survives Chrome closing (the image's watchdog starts it
  again), a restart of the container, `scripts/update.sh` and a new image.
- Chrome restores its last session at start (`RestoreOnStartup` in
  `compose/browser/chrome-policies.json`), which also keeps the cookies a site sets without
  an end date, those of a login where you didn't tick "remember me"; nothing is cleared on
  exit.
- What still ends a session: the site's own limit (hours for banks and administrations),
  logging out in the browser's page, or deleting the volume (`docker compose down -v`,
  never needed for an update).

Chrome's own password manager is off on the server, for everyone
(`PasswordManagerEnabled`, `PasswordLeakDetectionEnabled`, `AutofillCreditCardEnabled` and
`AutofillAddressEnabled` set to false in `compose/browser/chrome-policies.json`): passwords
go through your phone's AutoFill or an opt-in vault, never Chrome's own store on the
server, and no card or address is kept there either.

## Robot checks, and what a check sees

The agent never solves a robot check. A page that shows one (DataDome's, Cloudflare's or
hCaptcha's frame) comes back with `robot_check`: the agent sends you the login link, you
pass the check yourself in the browser's page, its cookie stays in the profile with your
session, and the agent opens the page again (or takes over the tab you left on it).
DataDome's device check, which reads the browser for a few seconds and then lets the page
load by itself, is waited for, up to 30 seconds, before the page is read. A page saying
the site blocked the browser ("Access is temporarily restricted") comes back with
`blocked`: nothing to pass, the agent stops acting on the site in that request and tells
you; the block lifts by itself after a while.

What such a check sees of the browser:

- **Google Chrome stable**, not Chromium (`lscr.io/linuxserver/chrome`): its client hints
  say `Google Chrome`, like most real visitors', where a Chromium build says `Chromium`.
  Google builds it for amd64 only: on an arm64 machine (a Raspberry Pi, a Mac with Apple
  silicon) set `BROWSER_IMAGE` to a Chromium image such as
  `lscr.io/linuxserver/chromium:latest`, which works the same, seen as Chromium. A
  profile from the Chromium image of earlier versions is copied once into Chrome's
  (`compose/browser/browser-profile.sh`, sessions and saved passwords included) and left
  as it was beside it, to go back to.
- **Driven, not automated.** Chrome is a real, visible browser driven over its debugging
  port, not launched by an automation flag, so `navigator.webdriver` is false
  (`--disable-blink-features=AutomationControlled` keeps it so). The agent drives it with
  [Patchright](https://github.com/Kaliiiiiiiiii-Vinyzu/patchright-python), Playwright with
  its automation leaks patched: it never sends `Runtime.enable` to the pages (the command
  bot checks detect through the console and error stacks; stock Playwright sends it to
  every tab, the ones you browse by hand included), and its own scripts, the snapshot
  included, run in a world of their own that the page's scripts can't see.
- **A hand, not a robot.** The mouse reaches an element in a few strokes with pauses,
  presses for a moment somewhere off its exact centre; a field is clicked first, its text
  taken out, then the words typed key by key at an uneven pace (stock Playwright jumps to
  the centre, presses and releases in the same millisecond, and sets a field's text in one
  go, without a key event).
- **Your language and time zone**: Chrome runs with `TIMEZONE` and `--lang=LANGUAGE`, as
  your own browser would.
- What remains visible: a software renderer in WebGL (no GPU in the container), the PDF
  viewer turned off by the policy (no plugins, as in headless Chrome), a Linux desktop
  user agent on a phone-sized screen when you look from your phone, and the address the
  pages come from: a data center's.

`scripts/browser-signals.sh` prints all of this as a check sees it (below). If a site
still blocks the browser after you passed its check, it is judging the address: see
[Sites that refuse a server](#sites-that-refuse-a-server).

## Guards

- **Your passwords stay yours.** The agent never types into a password field and is told
  never to ask for one. You log in yourself, in the browser's page, typing the login or
  letting Lineup fill it from your phone's passwords or, if you turn one on, from a
  dedicated vault ([below](#logins-from-your-phones-passwords)). A page snapshot never shows
  a password field's value, nor a value filled that way.
- **Acting needs a clean request.** On any site, clicking, typing and uploading a file work as long as the
  request read nothing but pages of that same site (a site you logged into groups its
  subdomains). After reading an email, a file, a search answer or another site, they are
  refused: the agent says what it would do and acts on your next message, or proposes the
  whole job as a plan you approve once. A malicious email can't steer it inside your
  accounts. A hostile page can only steer clicks on its own site, in a request you started
  about that site; a page whose text speaks to an assistant ends navigation and actions
  for the request.
- **Where it may go once something was read.** A URL can carry data out, so after private
  content (mail, files, an account) the browser only opens your country's public-service
  sites, `WEB_TRUSTED_DOMAINS`, and the sites you logged into. After public pages only,
  it also follows the links those pages listed and plain addresses, like the page reader.
  This applies to every top-level navigation Chrome makes, redirects included.
- **An address carries nothing out.** An address the agent writes may not repeat a number,
  an email address or a long token the request holds (the memory, an earlier reply, what
  its tools read), so a page can't make it send them out (`leaks.py`). One exception: the
  exact address an earlier navigation of the same request ended at (where a site
  redirected the tab, a shop's page with your store's number in it) opens again, since it
  tells that site nothing it doesn't have. Only that very text is spared (a fragment or a
  parameter added is checked), never an address a page's script moved the tab to, and
  nothing once the request read private content.
- **The list of your sites** widens that, so a site joins it only on your own request: you
  ask for the login, you approve a plan that names the site, or you ask for the site again
  after its login link. A site you logged into by yourself in the browser's page joins when
  a request of yours opens it and Chrome already holds a session there.
- **No way inside your networks.** Chrome sits on internal Docker networks. Its only way
  out is `browser-proxy` (Squid, `compose/browser/squid.conf`), which resolves every name
  itself and refuses private destinations, so neither a redirect, a page's own requests
  nor DNS rebinding reach this machine's services or your home. The agent checks the same
  on its side for clear errors.
- **The home connection refuses them too**, on its own side (with `compose/browser-home.yml`):
  `browser-home-proxy` looks the names up again itself, and the agent reaches it directly
  (its check that home answers), so Squid's check isn't enough there. As it starts, it sets
  firewall rules in `browser-home`'s network (iptables and ip6tables, hence its
  `NET_ADMIN`) that refuse every new connection of tinyproxy's user to a private, local or
  shared address (`0.0.0.0/8`, `10.0.0.0/8` with the stack's own `10.89.x` networks,
  `100.64.0.0/10`, `127.0.0.0/8`, `169.254.0.0/16`, `172.16.0.0/12`, `192.168.0.0/16`,
  multicast, `::1`, `fc00::/7`, `fe80::/10`), checked on the address it connects to, after
  its own lookup: your home network and your other Tailscale devices stay out of reach.
  Only Docker's DNS (`127.0.0.11`) stays open to it. tinyproxy itself then runs as its own
  user, without `NET_ADMIN`, and without the rules the proxy doesn't start
  (`compose/browser/home-proxy/start.sh`).
- **Clicks land where the snapshot said.** Elements are numbered in an attribute whose
  name is drawn for each browser session (`data-agent-<random>`), and which element got
  which number is kept in the scripts' own world, out of the page's reach: a number the
  page put on an element itself comes off. A click or typing by number resolves the
  element once, from that record, and acts on that element itself, so the page can't swap
  another in under the number afterwards; when it left the page, or another element
  carries its number too, the agent is told the page changed and takes a new snapshot.
- **The control port** listens on Chrome's localhost; `browser-cdp` relays it on an
  internal network to the agent's address alone.
- **The page you log in through** is the sensitive part: whoever reaches it uses Chrome
  with your sessions. It is never published as such; see the next section.
- The profile (`browser_profile` volume) holds your sessions: treat the machine like your
  own computer. To log out of a site, or of everything, open the page and use Chrome
  itself.

## Reaching the browser's page: two ways

| | Behind a login page | Tailscale only |
|---|---|---|
| Who can open it | anyone who passes the login, from anywhere | devices signed in to your tailnet |
| Login | Authelia: a passkey alone, or password + one-time code | none of its own: the tailnet is the login |
| You need | your own domain (two more names), Caddy or Traefik | `compose/tailscale.yml`, the Tailscale app on the phone |
| Files | `browser.yml`, `browser-login.yml`, `browser-caddy.yml` or `browser-traefik.yml` | `browser.yml` |

The second is simpler and exposes nothing to the internet. Take the first when you want to
log in from a device that is not on your tailnet.

`python3 scripts/setup.py` offers `browser` in its menu when the agent is reached through
Caddy, Traefik or Tailscale, and writes the lines below.

### With Caddy or Traefik, behind a login page

1. DNS: two more names pointing to this machine, under one parent domain, e.g.
   `browser.example.com` and `auth.example.com`.
2. In `.env` (Traefik: replace `caddy` twice):
   ```bash
   COMPOSE_PATH_SEPARATOR=:
   COMPOSE_FILE=docker-compose.yml:compose/caddy.yml:compose/browser.yml:compose/browser-login.yml:compose/browser-caddy.yml
   EXTRAS=documents,browser                  # add "browser" to what EXTRAS already holds
   BROWSER_PUBLIC_URL=https://browser.example.com
   BROWSER_DOMAIN=browser.example.com
   AUTH_DOMAIN=auth.example.com
   AUTH_COOKIE_DOMAIN=example.com            # the parent both names are under
   AUTH_SESSION_SECRET=<openssl rand -hex 32>
   AUTH_STORAGE_KEY=<openssl rand -hex 32>   # encrypts the passkeys and one-time-code secrets
   AUTH_JWT_SECRET=<openssl rand -hex 32>
   ```
3. Set the password: `scripts/browser-auth.sh user` (asked there, never echoed, at least
   12 characters; stored as an argon2 hash in the `browser_auth` volume).
4. `scripts/dc up -d --build`, then `scripts/browser-check.sh` (Chrome answers the
   agent). Chrome takes about 600 MB of memory, the login page about 30 MB.
5. Open `https://browser.example.com`, log in with the password, and add in the login
   page's settings an authenticator app (one-time codes) and a passkey on each device.
   Each asks for a one-time code that would normally come by email: there is no mail here,
   `scripts/browser-auth.sh code` shows it. A passkey that checks a fingerprint or a face
   then logs in alone.

How it holds together: `browser-gate` (a small Caddy, `compose/browser/gate-login.Caddyfile`)
is the only door to Chrome's page and shows every request to Authelia first; without
Authelia running it serves nothing. The session lasts four weeks (one without a visit), and
a few wrong tries lock the login for a while. The cookie is set on `AUTH_COOKIE_DOMAIN`, so
other sites you serve under that domain receive it too (HttpOnly, Secure). With Caddy,
`compose/browser/Caddyfile` replaces the one-line command of `compose/caddy.yml`.

### With Tailscale only

1. In `.env`:
   ```bash
   COMPOSE_PATH_SEPARATOR=:
   COMPOSE_FILE=docker-compose.yml:compose/tailscale.yml:compose/browser.yml
   EXTRAS=documents,browser
   BROWSER_GATE=tailnet
   TS_SERVE=serve-browser
   BROWSER_PUBLIC_URL=https://home-agent.<your tailnet>.ts.net:8443
   ```
2. `scripts/dc up -d --build` and `scripts/browser-check.sh`, then open that address
   from a device on your tailnet.

`compose/tailscale-serve-browser.json` serves the agent on port 443 and the browser's page
on 8443, to the tailnet only. Don't combine `BROWSER_GATE=tailnet` with Funnel or any
public address: that gate asks nothing. If you share your tailnet with other people, limit
who reaches this node in the tailnet's access rules, or use the login page instead.

### The agent as the door (the one-click Hostinger deploy)

[deploy/hostinger.yml](../deploy/hostinger.yml) runs the browser with nothing to set up
([install.md](install.md#whatsapp-and-the-remote-browser)): its page is on the server's
own address, port 8443, and has no login of its own. `browser-gate` asks the agent about
every request (`compose/browser/gate-door.Caddyfile`), and the agent lets through only a
browser that opened a link it gave, once, within ten minutes (`BROWSER_DOOR`), for twelve
hours. Only the paired app gets such a link (**Open the browser** in its Settings >
Features, `POST /hub/v1/browser/door`): when a site needs a login, the assistant tells
you to open the browser there and never sees or sends a link, so a page or a mail it
read cannot make it leak one.

### Cloudflare Tunnel, another proxy, no Docker

- **Cloudflare Tunnel**: use `browser.yml` and `browser-login.yml`, and give the tunnel two
  more public hostnames: the browser's name to `http://browser-gate:8080`, the login's to
  `http://browser-auth:9091`. (Cloudflare Access in front of `browser-gate` with
  `BROWSER_GATE=tailnet` would be another login; not tried.)
- **Another reverse proxy** (nginx, a NAS): the same two routes; publish the two ports to
  the host's loopback yourself. It must pass `Host` and `X-Forwarded-Proto` on.
- **Tailscale Funnel**: not offered; Authelia needs two names under one domain.
- **Without Docker**: not supported; the isolation above is made of Docker networks.

## Seen from another country (optional)

Flights, hotels, car rentals, subscriptions and some shops price by where the visitor is.
With a VPN subscription, `browser_open` takes a `country` (its English name, e.g. `Spain`)
and shows the page as seen from there:

```
agent ──► Chrome, a window of its own ──► browser-proxy :3129 ──► vpn (gluetun) ──► site
```

- The window has none of your sessions or cookies, asks pages in the country's language
  and keeps its time zone, so your accounts never see a login from abroad. Downloads only
  work in the normal window.
- The VPN runs only while a request browses abroad: the agent picks the country through
  gluetun's control server, waits until the internet sees that country, and stops the
  tunnel when the request ends, even when it fails. A window left unused for 10 minutes
  closes too, and a watch stops the tunnel every minute when nothing browses abroad. One
  request at a time browses abroad.
- The abroad port of `browser-proxy` makes the same checks as the normal one, then hands
  the page to gluetun only, never directly.
- The agent never pays: it gives the price and says whether a card and an address from
  your country can buy there.

[gluetun](https://github.com/qdm12/gluetun) speaks to most VPN providers, so the provider
is a setting. Add `compose/vpn.yml` at the end of `COMPOSE_FILE` (after `browser.yml`) and
in `.env`:

```bash
VPN_SERVICE_PROVIDER=mullvad        # gluetun's name for your provider
VPN_TYPE=wireguard                  # or openvpn
VPN_CONTROL_KEY=<openssl rand -hex 32>
# then what your provider uses, for example:
WIREGUARD_PRIVATE_KEY=...           # WireGuard (Mullvad, NordVPN, Surfshark, IVPN, AirVPN...)
WIREGUARD_ADDRESSES=...             # some providers give one with the key (Mullvad, IVPN...)
# OPENVPN_USER=... and OPENVPN_PASSWORD=...     # OpenVPN (ExpressVPN, PIA, ProtonVPN...)
```

gluetun's wiki has one page per provider saying which of these it needs and where to find
them in your account; a setting it needs that `compose/vpn.yml` doesn't pass can be added
to that file's `environment`. Country names are gluetun's for that provider (`Spain`,
`United States`); when the provider doesn't serve one, the agent says so. Only a provider
whose servers gluetun can choose by country works here, not a single fixed server
(`custom`).

## Sites that refuse a server

Some sites judge the address more than the browser: their bot protection refuses any data
center, and the check comes back even once you passed it. Three ways, from the lightest:

| | Through the VPN | Through your home connection | The private bridge |
|---|---|---|---|
| For | sites that refuse data centers but take a VPN | sites that refuse VPNs too | sites that refuse any browser not driven by a person on a personal computer |
| Browser | this one, your sessions | this one, your sessions | Chrome on your own computer, its own profile |
| Needs | a VPN subscription (`compose/vpn.yml`) | a Linux machine at home always on (a Raspberry Pi is enough), on your tailnet; or an HTTP proxy you run at home | your computer on, awake and on your tailnet |
| Settings | `BROWSER_VPN_SITES`, `BROWSER_VPN_COUNTRY` | `BROWSER_HOME_SITES`, then `compose/browser-home.yml` or `BROWSER_HOME_PROXY` | [private-bridge.md](private-bridge.md) |
| The agent | opens, clicks, types as on any site | opens, clicks, types as on any site | every page and click waits for your yes |

Try the VPN first; move a site to the home connection when its check still comes back
there. Keep the private bridge for sites that block even that, or when the server has no
browser at all. A site listed for both the VPN and home goes out at home.

### Through the VPN, from the normal window

The sites in `BROWSER_VPN_SITES` (comma-separated, each with its subdomains) go through the
VPN of [Seen from another country](#seen-from-another-country-optional) from the browser's
normal window, the one with your sessions, in `BROWSER_VPN_COUNTRY` (gluetun's English
name, e.g. `Germany`; the country you live in, usually):

```
Chrome (normal window) ──► browser-proxy ──► vpn (gluetun) ──► the listed sites
                                       └──► other sites, directly
```

- `browser-proxy` (Squid) decides by destination: the listed sites are handed to gluetun
  and never go out directly. Their list is written at each start from `BROWSER_VPN_SITES`
  by `compose/browser/browser-proxy-sites.sh` (the `browser-proxy-sites` one-shot service,
  `Exited (0)` in `scripts/dc ps`); the agent reads the same setting. Change it, then
  `scripts/dc up -d`: the proxy is recreated.
- `request_login` on such a site brings the tunnel up and keeps it 30 minutes: you open
  the link, pass the robot check and log in, as on any site. The session and the check's
  cookie stay in the profile.
- `browser_open`, `browser_click` and `browser_type` on that site bring the tunnel up when
  needed and keep it 10 minutes after each use; the pages say where they were seen from
  (`seen_from`). A window abroad in another country waits until the site's hold ends.
- DataDome's own domains (`captcha-delivery.com`, `datadome.co`) go out the same way,
  added to each list that isn't empty: a check seen from another address than the site's
  blocks the browser outright.

### Through your home connection

The sites in `BROWSER_HOME_SITES` go out through your home connection, with a residential
address, from the same normal window. The filtering proxy hands them to an HTTP proxy whose
connections leave from home (`BROWSER_HOME_PROXY`), never directly nor through the VPN:
with home off, they fail ("unable to forward") rather than go out from the server.

**A Tailscale exit node at home** (`compose/browser-home.yml`):

```
Chrome ──► browser-proxy ──► browser-home-proxy ──► browser-home (Tailscale, kernel mode) ──► Linux exit node at home ──► site
```

- `browser-home` is a Tailscale node of its own in your tailnet, in kernel mode, whose
  traffic leaves through the exit node `BROWSER_HOME_EXIT_NODE`. Its proxy
  (`browser-home-proxy`, tinyproxy) listens on the internal `browser_home` network only,
  for the filtering proxy and the agent; nothing is published, and its connections leave
  from the node's Tailscale address only.
- Why kernel mode and a Linux exit node: through userspace Tailscale (whose own TCP stack
  opens the connections) or an exit node that opens them again (an Apple TV, a Mac, a
  phone), a DataDome check asked for a captcha; with Linux's TCP stack and a Linux exit
  node, which forwards the packets, the page came straight up.
- Setup:
  1. On the Linux machine at home: install Tailscale
     (`curl -fsSL https://tailscale.com/install.sh | sudo sh`), turn on IPv4 forwarding only
     (`echo 'net.ipv4.ip_forward = 1' | sudo tee /etc/sysctl.d/99-tailscale.conf`, then
     `sudo sysctl -p /etc/sysctl.d/99-tailscale.conf`; IPv6 forwarding would make it ignore
     its router's announcements), then `sudo tailscale up --advertise-exit-node`.
  2. In the Tailscale admin console, Machines, on its row: **Edit route settings**, tick
     **Use as exit node**, and **Disable key expiry**. Note its `100.x.y.z` address (not
     its name: Tailscale can't resolve an exit node's name as the node starts).
  3. Settings > Keys: generate an auth key, reusable. With access rules of your own, the
     key's user or tag needs `autogroup:internet` through exit nodes.
  4. In `.env`: `BROWSER_HOME_SITES`, `BROWSER_HOME_EXIT_NODE=100.x.y.z`,
     `BROWSER_HOME_TS_AUTHKEY=tskey-auth-...`, and `compose/browser-home.yml` at the end of
     `COMPOSE_FILE`. `scripts/dc up -d --build`; the new node (`agent-browser`, or
     `BROWSER_HOME_TS_HOSTNAME`) appears in Machines: approve it if device approval is on,
     and disable its key expiry.
- Without `BROWSER_HOME_EXIT_NODE`, or without an auth key before its first login,
  `browser-home` stays idle and says why in its log; the rest of the stack runs as before.

**Or a proxy you run at home**: any HTTP proxy whose connections leave from your home
(tinyproxy or Squid on a machine there) and that this machine reaches directly, e.g. over
a tailnet the host itself is on: `BROWSER_HOME_PROXY=http://100.x.y.z:8888` in `.env`,
without `compose/browser-home.yml`. Let it accept this machine only, and ports 80 and 443.

Either way:

- Nothing to bring up: before `request_login`, `browser_open`, `browser_click` or
  `browser_type` on such a site, the agent asks a page (`ipinfo.io`) through that proxy. When
  it answers, the page says where it was seen from (`seen_from`); when it doesn't, the
  agent tells you plainly (the proxy refuses: not set up; no answer: the machine at home
  is off or offline). A check that passed holds a minute.
- A country asked for such a site is ignored: it opens in the normal window, at home.
- Squid marks its home parent dead when it started before the home proxy listened, and
  tries it again only on a request for a home site. After each check that passed, the
  agent sends it that request (a CONNECT to the site, the only thing the proxy lets the
  agent do), so your next page finds the parent up.
- Once a bot protection has flagged the profile's cookies for the site, it may refuse the
  browser at the first request, whatever the address (`blocked`): clear the site's cookies
  in the browser's page, then log in again there.

### The private bridge

A browser on your own computer, reached over your tailnet, for the sites you list only:
[private-bridge.md](private-bridge.md). It is the remote browser's opposite: your
computer's own address and a person's machine, but only while it is on, and every page
the agent opens there waits for your yes.

## Exits set from the app

Each site leaves the server one way: directly (the default), through the VPN in a country,
or through your home connection and a Tailscale exit node. In the Lineup web app it is the
browser's row under Settings, Features ("Browser exits"), listing every exit node with its
type (a userspace node can trip a bot check); the row shows nothing on a server that does not
serve the routes. The app's settings
(`GET`/`PUT /hub/v1/browser/exits`, [hub-api.md §31](hub-api.md#31-browser-exits)) list the
exits and give each site a rule; the server stores them and writes the filtering proxy's two
site lists from them at every change. The variables above (`BROWSER_VPN_SITES`,
`BROWSER_HOME_SITES`, `BROWSER_VPN_COUNTRY`, `BROWSER_HOME_EXIT_NODE`) are the first values:
until a change is saved, they rule, so an install that never opens the screen is unchanged;
after it, the stored settings do (a `managed` file, written with each save and each time the
agent writes the lists from stored settings, tells `browser-proxy-sites` to leave the lists
alone; the agent starts after `browser-proxy-sites` has run).

- **The lists have a volume of their own** (`browser_proxy_lists`): read-write for the
  agent's user, read-only for Squid and the reload watcher. The home peer and the source
  addresses stay in `browser_proxy_sites`, out of the agent's reach.
- **It fails closed.** A site whose rule points at an exit this server doesn't have (a VPN
  rule with no VPN) stays listed, marked `unavailable`, and goes to a third list
  (`blocked-sites.txt`) that Squid refuses, never out directly. Stored settings that no
  longer validate are not replaced by the environment's seed: the lists are left as they
  are and the log says so, until a save writes them again.

- **Squid reads the new lists by itself**: `browser-proxy-reload` shares Squid's process
  namespace and sends it a HUP (its reconfigure) within seconds of a change; nothing restarts.
  A change of the home peer or of the source addresses still needs `browser-proxy`
  restarted.
- **The home connection's exit node** is chosen among your tailnet's exit nodes, all
  listed with their system and a type: `kernel` (a Linux node that forwards packets) or
  `userspace` (an Apple TV, a Mac, a phone), which opens the connections again and can trip
  a bot check, as above. `browser-home-control`, beside `browser-home`, does the listing and
  the switch (`tailscale set --exit-node`, no restart): it answers two calls only, from
  the agent's address alone and with `BROWSER_HOME_CONTROL_KEY` (`openssl rand -hex 32`;
  without it the server stays off and the exit node stays the variable's), checks the node
  against Tailscale's own list before it uses it, and keeps the choice in the node's state
  volume so a restart keeps it. The agent has no access to Docker.
- **The VPN** keeps its provider in the compose file (`VPN_SERVICE_PROVIDER`); the app sets
  its country.

## If it doesn't start

- `scripts/browser-check.sh` first: it asks Chrome's version from the agent's container,
  through the relay, as the agent does, waits up to 3 minutes after a start, and when
  Chrome doesn't answer prints the services' state, the browser's health log (the Chrome
  processes found) and the last log lines of the browser, its relay and its proxy.
  `scripts/update.sh` runs it after each update when the stack has a browser, and fails
  when Chrome doesn't answer. `scripts/dc ps` shows the browser's health too.
- The relay (`browser-cdp`) runs in the browser's network: when the browser restarts,
  the relay waits for it, then exits so that Docker starts it again in the new network
  (`compose/browser/browser-cdp.sh`). When `scripts/dc up` recreated the browser and
  left the relay in the old one, `scripts/update.sh` recreates it; by hand,
  `scripts/dc up -d --force-recreate browser-cdp`.
- Closing Chrome's window from the browser's page is harmless: the image's watchdog
  (`RESTART_APP=true`) starts Chrome again within seconds, with the same profile.
- "no matching manifest for linux/arm64": Google builds Chrome for amd64 only; set
  `BROWSER_IMAGE` to a Chromium image.
- `scripts/dc config`: it shows the merged file. The agent must be on the
  `browser` network at `10.89.42.20` and still on `default`. If your Compose version
  refuses to merge the agent's `networks` between files, write them out in one overlay.
- "Pool overlaps": the range `10.89.42.0/24` is taken on your machine. Change it in
  `compose/browser.yml`, `compose/vpn.yml`, `compose/browser-home.yml`,
  `compose/browser/browser-cdp.sh` and the two `compose/browser/squid*.conf`; for
  `10.89.44.0/24`, in `compose/browser-home.yml` and `compose/browser/home-proxy/start.sh`.
- The sites of `BROWSER_VPN_SITES` or `BROWSER_HOME_SITES` don't open: `scripts/dc
  logs browser-proxy-sites` (a `BROWSER_HOME_PROXY` without a port stops it, and the proxy
  with it), `scripts/dc logs browser-home browser-home-proxy` (the node says why it
  stays idle), and `scripts/browser-check.sh`, which shows where the home sites go out.
- The agent says "The remote browser is not running": `scripts/dc logs browser
  browser-cdp`. The Chrome image and Patchright are pinned together (`pyproject.toml`
  says why); a newer image may need a newer Patchright.
- The login page loops or answers 401/403: the gate must see the original `Host` and
  `X-Forwarded-Proto: https` (`scripts/dc logs browser-auth browser-gate`), and the
  three names must fit `AUTH_COOKIE_DOMAIN`.
- Pages don't load in Chrome: `scripts/dc logs browser-proxy`; Squid must have
  started with the mounted configuration.
- No tools at all: the agent logs why at start (`BROWSER_PUBLIC_URL` empty, or the
  `browser` extra missing from the image: rebuild after changing `EXTRAS`).
- A site shows a bot check every time: `scripts/browser-signals.sh` prints what such a
  check sees of the browser, through the agent's own connection (`navigator.webdriver`,
  the browser's brand, its language and time zone against `LANGUAGE` and `TIMEZONE`, its
  platform against its user agent, its WebGL renderer, the debugging session showing in
  the console), each with a note when it gives the browser away. With an address
  (`scripts/browser-signals.sh https://bot.sannysoft.com/`) it also opens that detection
  page in a tab of its own and prints its text; the tab stays open in the browser's page.
- A site's bot check refuses the browser every time, after you passed it: see
  [Sites that refuse a server](#sites-that-refuse-a-server).
