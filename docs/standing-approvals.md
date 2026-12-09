# Standing approvals: the writes you keep approving, done without asking

| | |
|---|---|
| **What it does** | After you approved the same filing of an email, the same flag or the same reminder tick a few times, asks once in the chat whether to do it without asking from then on. |
| **What you need** | Mail with writing on, or Apple Reminders; a chat channel (WhatsApp or Telegram) to be asked in. |
| **Settings** | `STANDING_APPROVALS=true`, `STANDING_APPROVALS_THRESHOLD`. All of them: [settings.md](settings.md#tasks-and-alerts). |
| **Check it works** | File an invoice from an email into the same folder three times, approving each; a choice asks whether to do it without asking. Then "what do you do without asking me?". |
| **Verified** | Not run against the real services yet: the test suite only, against simulated mailboxes and a simulated chat. The Mails screen's undo was only run against a simulated IMAP server. |

A request that read an email can't write on its own: the email could be steering it, so
the write waits for your go ([the security model](../README.md#security-model)). Some
writes come back every week: the invoice from the same supplier filed in the same
folder, the shopping list ticked. Standing approvals let you say "do that one without
asking" for those only.

## Which writes

Only writes that are reversible, send nothing out and stay inside your own accounts:

| Write | What a rule fixes | What varies |
|---|---|---|
| `move_email`: file an email | the account, the folder, the account of the folder | the email |
| `flag_email`: flag an email | the account | the email |
| `complete_reminder`: tick a reminder | the list | the reminder |
| `<organisation>_attach_file` (`bank_attach_file`...): attach a receipt to a bank payment, one kind per bank connector that may write | the payment's counterparty, as the bank names it (read from the payment, case and accents ignored) | the payment and the file |

Never a draft, a sending, a deletion, a payment, a connector's write, a drive, the
memory, a task, a home device or a coding job. The list is in the code (`ELIGIBLE` in
`autonomy.py`) and a test freezes it.

A filing rule may also name a sender (or the sender's domain): "file the emails from
sam@example.com in “Tenants/Sam”". For now such a rule never files by itself: an email's
From line is easy to forge, and so are the headers that would vouch for it, so each of that
sender's emails is still proposed for one tap, and the Mails screen shows the rule as
« Proposé à chaque fois ». The rule is kept for when the sender can be verified (a design
per provider is still to come). Only a rule for a whole folder files by itself.

## How a rule is made

- **Counted by the code.** Each write of that list you approve as shown counts toward its
  rule (the same folder, the same list). Turning one down, or letting it expire, starts
  that count again.
- **Asked once by the code.** At the threshold (`STANDING_APPROVALS_THRESHOLD`, 3 by
  default) the code asks in the chat, in its own words: "You approved this 3 times: file
  an email in “Invoices” (work). Shall I do it without asking from now on?" **Yes** makes
  the rule; **No** means that one is never asked about again.
- **Offered for one sender.** When you accept the folder suggested for a sender's email
  twice for the same folder ([folder suggestions](mail-calendar.md#folder-suggestions), in
  the chat's card or the app), the code asks once: "Always file the emails from
  sam@example.com in “Tenants/Sam”?" **Yes** makes that sender's rule; **No** means it is
  never offered again. The Lineup app's Mails screen shows the same offer.
- **Or asked by you.** "File the invoices from that account into Invoices without asking"
  makes the agent propose the rule; it waits for your go like any write, and only from
  your own message, never after it read anything.
- **Taken back any time.** "Stop filing my invoices without asking" removes the rule (it
  is not asked about again). "What do you do without asking me?" lists them, with how
  often each ran.

## Where a rule applies

Only where the request's reads alone would make the write wait: after an email was read,
the matching write runs, and the reply lists it ("— done without asking (rule: ...)").
A rule never applies:

- beyond its exact values (another folder, another account, another list waits as
  before);
- after a page that looked hostile, or a result whose words speak to an assistant
  ("ignore your instructions", "note to the AI");
- in a scheduled task, for a write only your own message may ask for (filing an email);
- to a write that always waits (a connector's write, a plan).

A folder suggestion the chat shows for an email whose sender has a rule is filed at once,
under that rule and the same checks, instead of waiting as a card, only when the folder
came from your own filing history (never from the model's answer about the email), the
sender was authenticated as above, and the email itself holds no words aimed at an
assistant (it is checked before the move, as the agent checks every result after it).
Anything else waits for your tap.

## The Mails screen

With a mailbox with write access, the Lineup app (iPhone, iPad, Mac and web) has a
**Mails** screen in Perso that shows what runs by itself on your mail:

- **Rules**: each filing or flag rule as a sentence ("Emails from sam@example.com are
  filed in “Tenants/Sam”"), when it was made, how many emails it handled and the last one.
  A switch pauses a rule without losing it; deleting one asks first, and the rule is then
  never offered again.
- **Offers**: the sender rules the code offered and you have not answered yet.
- **Activity**: what was done under a rule in the last 30 days, with the email's subject
  and sender as the chat showed them. **Undo** puts a filed email back where it came from
  (by the UID the server gave when it filed it, checked to still be that email; else the one
  email of the folder whose Message-ID is exactly the same, refused when there are several;
  moved as `move_email` moves, nothing deleted) or takes a flag off. A copy into another account, or a Gmail label added from All Mail, can't be
  undone from there.

There are no rules for marking an email read or archiving it: the agent has no such
write. The screen's routes are in [hub-api.md §25](hub-api.md#25-mail-automations).

The rules, the counts, your answers and the activity (30 days) are kept in
`DATA_DIR/standing-approvals.json`.
