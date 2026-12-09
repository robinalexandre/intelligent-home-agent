# Startup reviews

| | |
|---|---|
| **What it does** | Reviews a startup you may invest in: an analyst run reads the deal's documents (deck, business plan, financial model, terms, captures of the deal's page), checks the claims, the market, the competitors and the state of the technology on the web, and sends a verdict (invest, dig deeper, pass) with a PDF memo in the chat a few minutes later. Compares deals reviewed earlier and splits a budget between them. An analysis for you: it never invests, signs or pays. |
| **What you need** | The `documents` extra (the memo is a PDF; the Docker image has it), and the Claude subscription (`ENGINE=subscription`) or Anthropic's API (`LLM_PROVIDER=anthropic`): the analyst needs web search and web fetch. A chat, or `NTFY_URL` for the verdict alone. Optional: the [remote browser](browser.md), to read a deal on the platform you invest through. |
| **Settings** | `STARTUP_REVIEWS_ENABLED`, `STARTUP_REVIEW_MODEL`, `STARTUP_REVIEW_PLATFORM`, `STARTUP_REVIEW_SITES`, `STARTUP_REVIEW_MAX_SEARCHES`, `STARTUP_REVIEW_MAX_FETCHES`; the wizard's `startups` item, or the app's switch and Configure sheet. |
| **Check it works** | The startup log says `startup reviews: on`; `review_startup` and `compare_startups` are in its tools. Send a deck and ask "should I invest in this startup?": the agent says it started, and a 📈 line with the memo comes a few minutes later. |
| **Verified** | Ported from a private deployment, where it ran on real deals through the subscription and the API. From this repository it ran only against a scripted model and a scripted subscription run, never against the real services. |

"Should I invest in this startup?", "compare these three deals and split 5 000 between
them": the agent hands the documents to a separate analyst run and goes on with the
conversation. The verdict, its headline and the memo come in the chat by themselves;
the memo is kept in the conversation, so you can ask about it afterwards.

```bash
STARTUP_REVIEWS_ENABLED=true
STARTUP_REVIEW_PLATFORM="Example Club"       # optional: where you invest, as you call it
STARTUP_REVIEW_SITES=club.example.com        # optional: its sites
```

## How a review runs

1. The documents: the files you send in the chat, and, with the remote browser, the deal's
   data room downloaded from the platform's sites (`STARTUP_REVIEW_SITES`) in the same
   request. PDFs and images go to the analyst as they are (a whole-page capture cut into
   screens), Word, Excel, PowerPoint and OpenDocument files as their text.
2. What the deal's page says (round, valuation, minimum ticket, the platform's own
   analysis) goes with them, as the agent copied it.
3. The analyst runs in the background, on the Claude subscription first, else on
   Anthropic's API, with web search and web fetch: the company register, the founders'
   past, press, customers, patents, competitors and their funding, market size from other
   sources than the deck. It scores an eight-part grid (team, problem, technology, market,
   competition, traction and financials, deal, risks), says for each key claim whether it
   is confirmed, contradicted or unverifiable, and ends with a verdict and the questions to
   ask the founders.
4. The memo is laid out as a PDF and sent with a 📈 line; its text is kept in
   `DATA_DIR/startup-memos.json` (the latest per startup, fifty at most, mode 600).

At most two runs go at once. A review you wait for says how long it should take, from how
long the last ones took, and the chat hears where it stands along the way.

`compare_startups` hands the memos kept to one more run, without any tool: it ranks the
deals, splits your budget (a minimum ticket or nothing for each, what to keep aside) and
sends a ⚖️ line with a PDF. Asked in the same message as the reviews, it waits up to 45
minutes for them.

## What the agent may and may not do

- **A separate run that holds nothing of yours.** The analyst sees the deal's documents,
  the page's notes and the web, never your memory, mail, files, accounts or a tool that
  writes. Its web fetch opens only addresses already in the run (the documents, the
  search results); on the subscription, Claude Code's own WebFetch and Read are held to
  that and to the run's files. A hostile deck can only steer searches about itself.
- **Refused after private content.** A request that read your mail, files or calendar, or
  pages of a site you are logged into other than the platform's sites, cannot start a
  review: the agent's notes could repeat some of it. A deal you heard of by email becomes a
  plan you approve, which then runs in a clean request. A page that spoke to an assistant
  stops it too.
- **Only the deal's files.** A review takes the files you sent and those downloaded from
  the platform's sites in the same request, nothing else the conversation holds (a file
  from a drive or an email). With no `STARTUP_REVIEW_SITES`, only the files you sent, and
  any logged-in site read in the request refuses the review. A file you sent goes in only
  once you chose it: named in your message, in the plan you approved, or in the review
  shown to you for your go; otherwise the review waits for that go, listing its files.
- **Nothing held earlier leaves.** The startup's name and the deal's notes may repeat what
  the request read of the deal's page, never your memory nor what earlier turns held; the
  website you name is left out when it would repeat it.
- **Steered requests wait.** A review asked in a reply quoting someone else's message, or
  after a result spoke to an assistant, waits for your go.
- **Others' words.** The verdict and the memo rest on the startup's documents and the web:
  they reach the chat marked as such, so a write asked right after them still waits for
  your go. The conversation's history keeps only what the code wrote (the verdict, the
  memo's file name); the analyst's words are read back with `read_startup_review`, which
  counts as reading others' content, and the memo is kept as their file, not the agent's.
- **An analysis, never advice that acts.** Nothing is invested, signed or paid. Most early
  stage startups fail, and the analyst is told that a pass is a fine answer.

## Costs

On the API a review is one long request with up to `STARTUP_REVIEW_MAX_SEARCHES` searches
and `STARTUP_REVIEW_MAX_FETCHES` pages, billed by Anthropic; on the subscription it counts
against your plan's usage. A comparison is one short request.
