# Public open data

| | |
|---|---|
| **What it does** | Reads a country's public open data (statistics, prices, property sales, companies, elections, local figures) from its official open-data platform, through the platform's own MCP server. Read-only. |
| **What you need** | Nothing but the setting: the servers are public and need no key. France's data.gouv.fr is the only source so far. |
| **Settings** | `OPEN_DATA_SOURCES`; the wizard's `open_data` item. |
| **Check it works** | `open_data` is in the startup log's tools; ask "what is the average price of diesel this week?" (data.gouv.fr). |
| **Verified** | data.gouv.fr's server was used for real before this code came to this repository. Here: the test suite only, against a simulated server. |

"How many houses were sold in my town last year?", "what does diesel cost around here?",
"who runs this association?": when a platform publishes the figures, the agent finds the
dataset, reads the rows it needs, and gives the answer with the dataset and its date.

```bash
OPEN_DATA_SOURCES=data.gouv.fr
```

Empty (the default): no tool, and nothing in the prompt. `scripts/setup.py` asks for it
when you pick `open_data` in its menu.

## Sources

| Source | Covers | Server |
|---|---|---|
| `data.gouv.fr` | France: statistics, fuel prices, property sales (DVF), companies and associations, elections, transport, health, education | [datagouv-mcp](https://github.com/datagouv/datagouv-mcp), `https://mcp.data.gouv.fr/mcp` |

The agent gets one tool, `open_data`, for the read tools of every source turned on (for
data.gouv.fr: searching datasets, organisations and APIs, listing a dataset's files and
reading the rows of a CSV with a filter). A new source is a platform with an official,
public, read-only MCP server: an `OpenDataSource` in `SOURCES` (`tools/open_data.py`) and
its name in `OPEN_DATA_SOURCES` (`config.py`). A server that needs a login, or can write,
is a [connector](connectors.md) instead.

## What the agent may and may not do

- **Reads only.** Only the tools listed for the source can be named, and the server itself
  must flag each one read-only (its MCP annotations) before it runs.
- **Its answers are others' words.** They count as web content: after them a write waits
  for your go, their links may be opened, and an answer that speaks to an assistant is
  flagged hostile and followed no further.
- **What goes out.** An argument that repeats something the request holds (your memory,
  an earlier reply, what was read) is refused, except the ids and names the source itself
  gave. After private content (an email, an account) the call waits for your go, shown
  with its arguments.
- **Unavailable.** A dropped connection is tried once more; a server that doesn't answer
  is said in one sentence, and the agent doesn't look for the figures elsewhere unasked.
