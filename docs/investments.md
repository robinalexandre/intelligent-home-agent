# Investments at a broker, read-only

| | |
|---|---|
| **What it does** | Reads your investments account: positions with their unrealized gains, cash, the value's history and the transactions. Never an order, a payout or any change. |
| **What you need** | An account at a supported broker: Trade Republic so far, through [pytr](https://github.com/pytr-org/pytr) (unofficial, the `trade-republic` extra). Your phone at hand for each login. |
| **Settings** | `INVESTMENTS_PROVIDER`, `INVESTMENTS_LOGIN`, `INVESTMENTS_PIN`, `INVESTMENTS_SESSION_KEY`, `INVESTMENTS_WAF`; the wizard's `investments` item. |
| **Check it works** | `get_investments_portfolio` is in the startup log's tools; say "connect Trade Republic", confirm in its app, then ask "how are my investments doing?". |
| **Verified** | The Trade Republic code was used against a real account before it came to this repository (portfolio, history, transactions, a login confirmed in the app). In this repository: the test suite only, against a fake pytr client. Never run for real: the authenticator-code login and `INVESTMENTS_WAF=awswaf`. |

"How are my investments doing?", "how much did I make on Apple?", "what did I buy this
month?": the agent reads your account at the broker and answers with a few rounded
figures and the trend.

```bash
INVESTMENTS_PROVIDER=trade_republic
INVESTMENTS_LOGIN=+491701234567     # Trade Republic: the phone number of the account
INVESTMENTS_PIN=...
INVESTMENTS_SESSION_KEY=...         # optional, see below
EXTRAS=documents,trade-republic     # the Docker image's optional parts
```

All empty (the default): no tool, and nothing in the prompt. `scripts/setup.py` asks for
them when you pick `investments` in its menu.

## Which broker

The tools are the same whatever the broker: `get_investments_portfolio`,
`get_investments_history`, `get_investments_transactions` and `investments_login`. A
broker is a class in `tools/` beside `trade_republic.py`, with one method per read
(`Brokerage` in `tools/investments.py`), and a line in `providers()`.

| | `trade_republic` |
|---|---|
| How | Trade Republic's private web API (the one its web app uses), through pytr 0.4.10, pinned and reviewed |
| Login | Phone number and PIN, then a confirmation in the Trade Republic app (or an authenticator code) |
| History periods | 1d, 5d, 1m, 6m, 1y, max (the ones its chart serves) |
| Currency | Euros |

Trade Republic publishes no API: this one is unofficial, may change or stop without
notice, and using it may not be allowed by Trade Republic's terms. Read them before
turning it on.

## Logging in

Each login is confirmed on your phone, so it never starts from a scheduled task.

- **From a chat**: when a tool says the connection must be redone, the agent tells you;
  say "connect Trade Republic" and confirm the request in the Trade Republic app (or give
  the authenticator code if it asks for one).
- **On the server**, with `INVESTMENTS_SESSION_KEY` set:

  ```bash
  docker compose exec agent python -m intelligent_home_agent.tools.investments
  ```

  It starts the login, waits for your confirmation in the app (or asks for the code) and
  keeps the session where the agent finds it at its next read.

`INVESTMENTS_SESSION_KEY` keeps the session across restarts, encrypted in
`DATA_DIR/investments.session` (mode 600). Make one with
`python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
Without it the session lives in memory only and each restart needs a new login.

The web session is renewed every few minutes on its own. When Trade Republic stops
renewing it, the tools answer that the login must be redone, and the agent says so. If
the login answers HTTP 405 (Trade Republic's AWS firewall), set `INVESTMENTS_WAF=awswaf`:
pytr then solves the firewall's challenge itself (a browser fingerprint and a proof of
work, sent to `*.token.awswaf.com` only).

## What the agent may and may not do

- **Read only, enforced in code.** pytr's client can also place orders, pay out cash and
  change savings plans; `tools/trade_republic.py` lets through only the WebSocket reads it
  needs (portfolio, cash, instruments, prices, transactions) and, over HTTP, only GETs to
  Trade Republic's own API plus the login. Everything else is refused before it leaves,
  and the tests try each write pytr has.
- **Secrets.** The phone number and the PIN only go to Trade Republic's login. pytr's own
  logger is silenced (it logs tokens and raw answers in debug), and the error messages
  never repeat the credentials nor Trade Republic's answers.
- **Your own data.** After the portfolio or the history was read, the request opens no new
  site of its own choosing, so a figure can't leave in an address. The transactions carry
  names others wrote (a card payment's shop, a transfer's sender): reading them taints the
  request like an email, and writes after it wait for your go.
- **Never unasked.** The agent doesn't bring your investments up in the briefing or
  without being asked.
