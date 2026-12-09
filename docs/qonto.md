# Qonto: your business accounts and their paperwork

| | |
|---|---|
| **What it does** | Reads one or several Qonto business accounts (balances, transactions, invoices, quotes, clients) and, if you allow it, does their paperwork on your yes: a receipt attached to a payment, a client invoice drafted, changed, finalized or marked paid. It never pays, transfers or approves anything. |
| **What you need** | A Qonto account and Qonto's own MCP server, signed in once per organisation from the app (Settings > Features > Connectors > Sign in to a service) or with `scripts/mcp_login.py`. |
| **Settings** | One `MCP_SERVERS` entry per organisation, at `https://mcp.qonto.com/mcp`; `"writes": "confirm"` for the paperwork. See [connectors.md](connectors.md). |
| **Check it works** | `<name>_read` and `<name>_invoice_pdf` are in the startup log's tools (and the paperwork tools with writes); ask "what is the balance of my Qonto account?". |
| **Verified** | Not run against the real service in this repository yet: the test suite only, against a simulated Qonto server. |

An entry of `MCP_SERVERS` whose address is Qonto's gets tools of its own instead of the
three every [connector](connectors.md) has. They are named after the entry's short name,
so each organisation you sign in has its own, and its label tells the agent whose account
it is:

```bash
MCP_SERVERS=[{"name":"shop","label":"Jo's shop","url":"https://mcp.qonto.com/mcp","writes":"confirm",...},{"name":"holding","label":"Jo Holding","url":"https://mcp.qonto.com/mcp",...}]
```

(the login keys, written by the sign-in, are left out here). With these two, the agent has
`shop_read`, `shop_attach_file`, `shop_finalize_invoice`... and `holding_read`,
`holding_invoice_pdf`, the second one read-only.

## Signing in

Sign in from the app, or run once on a computer with a browser:

```bash
python scripts/mcp_login.py shop https://mcp.qonto.com/mcp --label "Jo's shop" \
  --scope "offline_access organization.read client.read client_invoices.read supplier_invoice.read cash_flow_category.read attachment.read attachment.write client_invoice.write"
```

The last three scopes are for the paperwork; leave them out, and `"writes"` off, for an
account the agent only reads. An action the sign-in has no scope for is refused with
"sign in again with the write scopes": disconnect the connector and sign in again. Qonto
grants no scope that moves money to this server.

## What the agent may do

- **Read** (`<name>_read`, `<name>_help`): only a fixed list of Qonto's read tools
  (organization, bank accounts, transactions, client and supplier invoices, quotes, credit
  notes, clients, labels, a transaction's files, cash-flow categories), described in the
  agent's own words: what Qonto's server says of its tools never reaches the prompt, only
  the names and types of their arguments. Card, transfer and approval tools are not on the
  list. A transactions search without an account goes through every account, each under
  its name. Reading taints the request, as a payment's label or a client's name is others'
  text: nothing writes, acts on the home or leaves it for the rest of the request without
  your go.
- **An invoice's PDF** (`<name>_invoice_pdf`): kept in the conversation, to share, save on
  a drive (`save_file_to_drive`, on your go) or attach to a payment.

With `"writes": "confirm"`, the paperwork. Each call is parked, as every write that waits
for you is: the code writes what it will do under the reply, and only your next message
runs it.

- **A receipt attached to a payment** (`<name>_attach_file`): a PDF, JPEG or PNG of up to
  15 MB that you sent or the agent kept (an email's attachment). Shown as "attach
  `F1.pdf` to the payment Example Hosting −12.99 EUR on Tuesday 20 Oct 2026". A file the
  agent made itself (a PDF from `create_pdf`, a drawing, pages copied, a script's output)
  is refused before you are asked: a receipt is only what the vendor issued.
- **A client invoice drafted or changed** (`<name>_create_invoice_draft`,
  `<name>_update_invoice_draft`): every field and line is shown, and a change names the
  draft by its number, client and total; the account's IBAN is added by itself. A 0 % line
  sent again without its VAT exemption code keeps the one it had, and the summary shows it.
- **An invoice finalized** (`<name>_finalize_invoice`): numbered, and it can't change
  after, so only on a request of yours: a scheduled task never finalizes one, even with an
  earlier yes. Qonto doesn't send it to the client; the agent shares its PDF with you once
  Qonto has rendered it (a few seconds).
- **An invoice marked paid** (`<name>_mark_invoice_paid`), on the day it was paid.

Finalizing and marking paid can't be undone, so the summary shows the whole invoice
(number, client, status, dates, the IBAN it is paid to, lines, total) and the digest of
the whole record (payment details, client, header, footer and terms, performance dates
too; only signed links and its update time left out) is pinned in what you approve: if
the invoice changed in Qonto between the summary and your yes, nothing is done and the
agent shows it to you again.

What it can't do: pay, transfer, approve a request, create or change a card, write a note
or a label on a transaction (Qonto's server has no tool for those; the agent gives you the
text to paste in the Qonto app instead). Standing approvals never cover these writes: each
one waits for your yes.
