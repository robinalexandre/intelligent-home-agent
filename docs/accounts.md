# Accounts: your mailboxes, calendars and contacts in one list

| | |
|---|---|
| **What it does** | Lists every personal account the assistant reads (iCloud, Google, Outlook / Microsoft 365, Fastmail, Hostinger, OVHcloud or any IMAP host) in the Lineup app, where you add one, tick what to use from it (mail, sending, calendars, contacts' birthdays), pause or remove it, with no restart. Google Calendar and Microsoft accounts sign in with OAuth; Gmail and the others take an app password. |
| **What you need** | The hub and the Lineup app (Apple or web). Google Calendar and Microsoft sign in with Lineup's shared clients by default; a server owner may register their own ([below](#what-the-server-owner-sets-up)). Without them, Gmail and the app-password providers still work. |
| **Settings** | `ACCOUNTS_IN_APP` (on), `GOOGLE_IOS_CLIENT_ID`, `GOOGLE_WEB_CLIENT_ID`, `GOOGLE_WEB_CLIENT_SECRET`, `GOOGLE_MAIL_OAUTH` (advanced, off), `MICROSOFT_CLIENT_ID`, `MICROSOFT_TENANT`. All of them: [settings.md](settings.md#mail-and-calendar). |
| **Check it works** | Lineup > Settings > Accounts lists the accounts of your `.env`. Add one, tick its mail: "any email from my bank today?" reads it at once. Pause it: the assistant stops reading it at once. |
| **Verified** | Not run against Google or Microsoft yet: the sign-ins, Google Calendar, Microsoft Graph and XOAUTH2 (IMAP, and SMTP for sending) were tested against their documented answers, recorded in `tests/fixtures/accounts/`. The list, the `.env` migration, pausing, removing and the send switch were tested against simulated servers. |

## In plain words

Lineup > Settings > **Accounts** shows one card per account. Each card says what the
assistant uses from it:

- **Mail**: read it, or read and write (drafts, flags, filing into your folders). It never
  deletes an email, and never sends one by itself.
- **Send after your tap**: shown while your server sends mail (`MAIL_SEND`). The same
  switch as Settings > Sending emails: a draft of that mailbox leaves only when you tap
  Send on it ([mail-calendar.md](mail-calendar.md#sending-an-email)). A mailbox that can't
  send says why (it is read only, has no SMTP server, or its Microsoft sign-in was made
  read only).
- **Calendar**: which calendars show in your agenda, which ones new events may go to,
  and the one they go to when you name none (one for all your accounts).
- **Contacts**: your contacts' birthdays in the agenda.

**Add an account** asks the provider, what to use, then the sign-in:

| Provider | Sign-in | Mail | Calendar | Contacts |
|---|---|---|---|---|
| iCloud | An app-specific password ([account.apple.com](https://account.apple.com)) | yes | yes | yes |
| Google Calendar | Google's own sign-in page, from the iPhone or Mac app (the web app too when the server has its own web client) | no | yes | no |
| Gmail | An app password ([myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords)) | yes | no | no |
| Outlook.com, Hotmail, Microsoft 365 | A code you type at microsoft.com/devicelogin | yes | yes | no |
| Fastmail | An app password | yes | yes | yes |
| Hostinger, OVHcloud | The mailbox's password | yes | no | no |
| Another host | Its password, and its IMAP, SMTP, CalDAV or CardDAV addresses | yes | yes | yes |

A server you type yourself is called only on its usual ports (IMAP 993 or 143; SMTP 465,
587, 25 or 2525; CalDAV and CardDAV 443 or 8443) and only when every address its name
resolves to is public: a name that leads to your server's own network (loopback, a private
or link-local address, the cloud's metadata address) is refused when the account is added,
so a mail server on your home network cannot be added this way. The same check runs again
at every connection (reading mail, the mail watch, sending, the calendars, the address
books): the server connects to an address it just checked while TLS still checks the name
you typed, follows no redirect, and refuses an address the CalDAV or CardDAV server answers
with that is not `https` on 443 or 8443. The providers' own addresses are not checked, nor
the servers of `.env`, where a server on your home network is the server owner's choice.

A Google account you use for both is two cards: its calendar signed in with Google, its
Gmail with an app password. Gmail over Google's sign-in needs Google's restricted mail
scope, which a client shared by many people may only ask for after a paid yearly security
assessment; a server owner with their own Google client can turn it on
([below](#gmail-with-the-google-sign-in-advanced)).

The password, or Google's or Microsoft's sign-in, goes to your server once and stays
there: no app keeps it, and no answer of the server ever holds it again.

A switch pauses the whole account or one service: the assistant stops reading it at once,
and nothing is sent to that provider while it is paused. **Remove** takes it out of the
list at once (for Google, the sign-in is also revoked); you can add it again later.

## What changes for the assistant

Nothing in what it may do: the same tools, the same rules ([mail-calendar.md](mail-calendar.md)).
What it reads is the list as it stands: an account added, paused or removed applies to the
next request, with no restart.

- **Mail** of every account goes through IMAP. Microsoft accounts log in with XOAUTH2 (their
  access token, renewed from the sign-in), as Microsoft removed app passwords; Gmail with
  its app password. Sending goes through the account's SMTP server (the provider's, or the
  one you typed), with the same password. A Microsoft mailbox sends over
  `smtp.office365.com` (587, STARTTLS) with XOAUTH2 and its access token, once TLS is up;
  its sign-in asks for `SMTP.Send` only when you tick mail in read and write, so a mailbox
  signed in read only asks you to sign in again before it can send.
- **Calendars**: iCloud, Fastmail and other hosts over CalDAV; Google through the Google
  Calendar API; Outlook and Microsoft 365 through Microsoft Graph. Recurring events come
  as each of their occurrences. New events go to the calendar you named, else to the
  default one, after your go as before; "already in your calendar?" looks at every
  calendar of every account, the hidden ones too.
- **Birthdays** come from CardDAV contacts (iCloud, Fastmail, other hosts). Google and
  Microsoft contacts are not read.
- **New mail as it arrives** (IMAP IDLE) starts and stops with each mailbox. Follow-ups,
  folder suggestions and the Mails screen use the mailboxes of the list too; they start with
  the first mailbox with writing added in the app, and stop with the last one removed, with
  no restart.

## The accounts of `.env`

The accounts already in `.env` (`MAIL_ACCOUNTS`, `CALDAV_*`, `CARDDAV_*`) show in the list,
marked as set on the server, one card per login (an iCloud mailbox, calendar and contacts
with the same Apple ID make one card). Their passwords stay in `.env` and are never written
to the list's file.

- Pausing, the services, the calendars shown and removing work on them too, and are kept
  at the next start. When you change one of their settings in `.env` (`"write"`,
  `CALDAV_WRITE`, `CALDAV_CALENDARS`), `.env` wins for that setting.
- One removed in the app stays out at the next start, until its password changes in `.env`.
- Both ways: an older server reads `.env` alone, so going back to one keeps the `.env`
  accounts and leaves out those added in the app; an older app shows no Accounts screen
  and changes nothing ([compat.md](compat.md)).

A mailbox of `.env` may also sign in with the app's sign-in instead of a password:
`{"name":"Work","host":"outlook.office365.com","username":"me@example.com","oauth":"microsoft"}`
uses the Microsoft sign-in made in Accounts for that address (`"oauth":"google"` only with
`GOOGLE_MAIL_OAUTH`). Their sending settings (`send`, `smtp_host`, `smtp_port`,
`smtp_username`, `smtp_password`, `sent_copy`) carry over; once you used the switch in the
app, the app's choice wins, as on the sending screen.

## What is kept

`DATA_DIR/accounts.json`, mode 600: each account's provider, address, hosts, choices,
and its secret (an app password, or a Google or Microsoft refresh token), plus the `.env`
accounts you removed (as a hash). Access tokens stay in memory. Back it up with the rest
of `DATA_DIR`; anyone who reads it can read your mail, as with `.env`.

## What the server owner sets up

**Google.** Lineup's shared Google client is used by default: the default
`GOOGLE_IOS_CLIENT_ID` (`814447775749-d7k68jif2mbhdg60u50nn4e2v303j8qp.apps.googleusercontent.com`).
It is an **iOS client** (PKCE, no secret, public by design): the iPhone and Mac apps sign in
with it, and the web app asks to connect Google Calendar from one of them. It asks for the
calendar scopes only. The app is in Google's **Testing** mode until Google verifies it:
until then only the Google accounts added as its test users can sign in, and Google ends
each sign-in after 7 days. Your own client (below) replaces it: set `GOOGLE_IOS_CLIENT_ID`
to its id (empty turns Google sign-in off), and for your own build of the Apple app
`LINEUP_GOOGLE_IOS_CLIENT_ID` and `LINEUP_GOOGLE_URL_SCHEME` in `Config/Signing.xcconfig`.
A server with its own web client (`GOOGLE_WEB_CLIENT_ID`) signs in from the web app too.

**Microsoft.** Lineup's shared Microsoft app is used by default: the default
`MICROSOFT_CLIENT_ID` (`15b86e82-737d-44ae-9341-7222832c11a3`), with
`MICROSOFT_TENANT=common`. It is a **public client** (the device code sign-in, no secret)
for work, school and personal accounts, with the delegated permissions `Calendars.Read`,
`Calendars.ReadWrite`, `IMAP.AccessAsUser.All`, `SMTP.Send`, `offline_access` and
`User.Read`; `openid`, `profile` and `email` are asked at sign-in. Each sign-in asks only
for what you ticked: the calendar to read or to write, mail, and `SMTP.Send` with mail in
read and write. Self-hosters can register their own app (below), once and for free, and set
`MICROSOFT_CLIENT_ID` to its id; empty turns Microsoft sign-in off. Some work or school
organizations let only their administrator consent to an outside app, or turn IMAP or SMTP
sign-in (SMTP AUTH) off for their mailboxes: their administrator decides.

### Google

In the [Google Cloud console](https://console.cloud.google.com/):

1. **Create a project** (any name, e.g. "Lineup").
2. **APIs & Services > Library**: enable the **Google Calendar API**. Gmail (IMAP and SMTP
   with an app password) needs no API.
3. **Google Auth Platform > Branding** (the consent screen): the app's name, a support
   email, the home page, the privacy policy and terms links; under **Authorized domains**,
   the domain of those pages and of your server's `PUBLIC_URL`.
4. **Audience**: **External**. While it is in **Testing**, add your Google accounts as test
   users; Google then expires the sign-in after 7 days, so press **Publish app** (In
   production) once it works. Unverified, users see "Google hasn't verified this app"
   and continue through **Advanced**; at most 100 users may sign in.
5. **Data access**: add the scopes `openid`, `.../auth/userinfo.email`,
   `https://www.googleapis.com/auth/calendar.events`,
   `https://www.googleapis.com/auth/calendar.calendarlist.readonly` (both *sensitive*).
   Google matches the scopes a sign-in requests against this list as exact strings, so
   Lineup always asks for these same two, even for a read-only calendar (it then never
   writes), and never for `calendar.readonly`. Not `https://mail.google.com/`: Gmail stays
   on app passwords.
6. **Clients > Create client > iOS**: the Lineup app's bundle id (`LINEUP_BUNDLE_ID` of your
   build, or the App Store app's). Its client id (`….apps.googleusercontent.com`) is
   `GOOGLE_IOS_CLIENT_ID`; there is no secret. The app reads it from your server and comes
   back on `com.googleusercontent.apps.…:/oauth2redirect`.
7. Optional, for the web app: **Clients > Create client > Web application**, under
   **Authorized redirect URIs** `https://<your server>/v1/accounts/google/callback` (your
   `PUBLIC_URL` and that path). Its id and secret are `GOOGLE_WEB_CLIENT_ID` and
   `GOOGLE_WEB_CLIENT_SECRET`. Without it, the web app asks to connect Google Calendar from
   the iPhone or Mac app.
8. **Verification**, to lift the warning and the 100-user cap (needed for a client shared
   by many, like Lineup's own): **Verification center > Prepare for verification**. Google
   asks for the home page's domain verified in Search Console, a privacy policy saying what
   Google data is used for and that the use follows the Google API Services User Data
   Policy's Limited Use rules, one line per scope on why it is needed, and an unlisted
   video of the sign-in and of the data in use. The calendar's sensitive scopes take a few
   days to weeks; no security assessment.

#### Gmail with the Google sign-in (advanced)

`GOOGLE_MAIL_OAUTH=true` lets Gmail log in over IMAP with the Google sign-in (XOAUTH2)
instead of an app password, for a server owner with their own Google client. It adds
`https://mail.google.com/` to the sign-in: a *restricted* scope, which Google lets a client
used by others ask for only after verification and a yearly security assessment (CASA) by
an approved lab, paid. For your own accounts in **Testing** or unverified (at most 100
users), add the scope under **Data access**. That scope covers SMTP too: such a mailbox
sends with the same sign-in (XOAUTH2 on `smtp.gmail.com`).

### Microsoft

Only for your own app instead of Lineup's shared one. In the
[Microsoft Entra admin center](https://entra.microsoft.com/) (or the Azure portal), with any
Microsoft account (a free Azure account works):

1. **Applications > App registrations > New registration**: any name; **Supported account
   types**: *Accounts in any organizational directory (any Microsoft Entra ID tenant,
   multitenant) and personal Microsoft accounts*. No redirect URI.
2. Copy the **Application (client) ID**: it is `MICROSOFT_CLIENT_ID`. Leave
   `MICROSOFT_TENANT=common` (work, school and personal accounts).
3. **Authentication > Advanced settings > Allow public client flows: Yes**, then Save:
   this turns on the device code sign-in. Create no secret and no certificate.
4. **API permissions > Add a permission > Microsoft Graph > Delegated**: `Calendars.Read`,
   `Calendars.ReadWrite`, `offline_access`, `openid`, `profile`, `email` (`User.Read` is
   there already). Then **Add a permission > APIs my organization uses > Office 365
   Exchange Online > Delegated**: `IMAP.AccessAsUser.All` and `SMTP.Send` (sending).
5. **Branding & properties > Publisher verification**, to let people of other work or school
   organizations sign in: Microsoft asks for a Microsoft Partner Network (Cloud Partner
   Program) id and a verified domain. Personal accounts and your own organization work
   without it. Some organizations also need their administrator to consent, and to leave
   IMAP on for the mailbox (Exchange admin center).

## When a sign-in lapses

Google or Microsoft may refuse a sign-in later (the password changed, the access was
removed, Google's 7 days in Testing). The card then says **Sign in again**; the account's
mail and calendar stop until you do, and signing in again with the same account keeps its
choices. The same goes for asking a calendar to take new events, or a Microsoft mailbox to
send, after a read-only sign-in.
