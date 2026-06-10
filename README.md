# TCA-RAG-APP

A working prototype of a **conversational Transaction Cost Analysis (TCA) assistant**
for the algo-trading desk of an investment bank.

Analysts normally hand-write q queries in KDB Studio to pull execution-quality
metrics — implementation shortfall, participation rate, VWAP slippage, reversion —
for a client over a date range, then pivot by month / algo / venue. This app lets
them ask for the same thing in plain English. It collects the required filters,
runs the analytics against KDB+, returns a formatted TCA report, and can email it.

```
You: implementation shortfall and participation rate for client BLUEJAY,
     low touch, May 2026, broken down by venue

TCA-bot: [runs parameterized q on ANALYTICS_ALGO → exact rows → report]
```

---

## Architecture choices

There are three reasonable ways to wire an LLM to TCA data. This project deliberately
chose **Option 1 (hybrid text-to-q)**. The trade-offs:

### Option 1 — Hybrid text-to-q agent  ✅ (chosen)
The LLM translates the request into a **parameterized q query** that runs **live on
KDB+** and returns *exact* rows. A vector store (ChromaDB) sits alongside it, but only
to retrieve **metric definitions, schema/column docs, the venue/algo glossary, and
few-shot NL→q examples** that ground the model so it builds the right query. Numbers
come from KDB+; semantics come from embeddings.

- **Pros:** Numbers are exact and auditable (real aggregations, correct group-bys).
  Genuine, extensible RAG layer — add a metric or example by dropping a doc in the
  knowledge base. Scales to a large metric/venue/algo vocabulary without bloating the
  prompt. Same code path works against a live KDB+ by flipping `SIMULATION_MODE` off.
- **Cons:** Two moving parts (query tool + vector store). Slightly more to build than
  a prompt-only agent.

### Option 2 — Pure vector RAG
Embed the `ANALYTICS_ALGO` rows into a vector DB, retrieve the "most similar" rows for
a question, and let the LLM read them.

- **Pros:** Classic, simple RAG; one mechanism for everything.
- **Cons:** **Wrong tool for TCA.** Similarity search is lossy and approximate — it
  cannot reliably produce "IS = 12.4 bps for client X in May, by venue." Aggregations
  and pivots are not what nearest-neighbour retrieval does. Unacceptable risk of
  plausible-but-wrong numbers on a trading desk.

### Option 3 — Tool-calling only, no vector store
The LLM calls the same live q query tool, but all metric definitions and schema docs
are hard-coded in the system prompt instead of being retrieved.

- **Pros:** Leanest build; still exact numbers from KDB+; no embeddings.
- **Cons:** Doesn't scale — every metric/venue/algo definition rides in the prompt on
  every call (token cost, eventually unwieldy). Less extensible (edit the prompt to add
  knowledge). Not really "RAG": retrieval of *data* but no retrieval of *knowledge*.

### Why we chose Option 1
TCA answers are **exact numeric aggregations and pivots**, so the numbers must come from
a real q query on KDB+ — not from lossy similarity search (rules out Option 2). At the
same time, a vector store still adds real value: it retrieves metric definitions, schema
docs, and few-shot NL→q examples so the model picks the right columns and grouping
(which Option 3 cannot scale to). The hybrid gives a **true, extensible RAG layer
without ever sacrificing numeric correctness** — the right balance for a desk tool.

---

## How it works

```
User (natural language)
   │
   ▼
Orchestrator  (Claude claude-opus-4-8, manual tool-calling loop)
   │   • collects required filters; asks for any that are missing
   │   • grounds metric/column choices via the knowledge base
   ├─► lookup_schema_and_metrics(query)   → ChromaDB (defs, schema, few-shot q)
   ├─► run_tca_query(filters, pivot)       → q on ANALYTICS_ALGO → exact rows
   └─► email_report(recipient, …)          → SMTP (mock by default)
   │
   ▼
Formatted TCA report (markdown table + narrative) → optional email
```

**The model never invents numbers** — it only narrates and pivots data returned by
`run_tca_query`. Metric *definitions* come from the vector store; metric *values* come
from KDB+.

## Metrics

| Metric | Definition |
|---|---|
| Implementation shortfall (bps) | side-signed `(avgExec − arrival) / arrival × 1e4` |
| VWAP slippage (bps) | side-signed `(avgExec − intervalVWAP) / vwap × 1e4` |
| Participation rate (%) | `Σ execQty / Σ marketVolume × 100` |
| Reversion (bps) | side-signed `(close − avgExec) / avgExec × 1e4` (post-trade) |
| Executed notional | `Σ notional` |

bps metrics are **notional-weighted** across a group. Pivots: `month`, `algo`, `venue`.

## Project layout

```
tca-rag-app/
├── app.py                 # Streamlit chat UI
├── agent/
│   ├── orchestrator.py    # Claude tool-calling loop + system prompt
│   ├── tools.py           # tool schemas + dispatch (lookup / query / email)
│   └── report.py          # rows → markdown TCA report
├── rag/
│   └── knowledge.py       # ChromaDB knowledge base (defs, schema, few-shot q)
├── data/
│   ├── analytics_algo.q   # real parameterized q (schema + runTCA function)
│   └── seed_analytics.py  # synthetic ANALYTICS_ALGO for SIMULATION_MODE
├── utils/
│   ├── kdb_client.py      # PyKX QConnection + SIMULATION_MODE + aggregation
│   └── emailer.py         # SMTP send (mock by default)
└── tests/                 # pytest (runs offline in SIMULATION_MODE)
```

## Running the app

### Prerequisites
- [`uv`](https://docs.astral.sh/uv/) (manages the venv + Python ≥ 3.10)
- An `ANTHROPIC_API_KEY` (only the chat/generation step needs it; data + tests are offline)

### 1. Install
```bash
cd tca-rag-app
cp .env.example .env          # then edit .env and set ANTHROPIC_API_KEY
uv sync --extra dev           # create the venv + install deps (incl. pytest)
```

### 2. Run the tests (optional, fully offline)
```bash
uv run pytest                 # 23 tests against synthetic data — no API key needed
```
The first run downloads the local embedding model (~90 MB) for the knowledge base;
later runs are cached. If there's no network, the knowledge-base test skips cleanly.

### 3. Launch the chat app
```bash
uv run streamlit run app.py   # opens http://localhost:8501
```
Then ask, e.g. *“Implementation shortfall and participation rate for BLUEJAY, low
touch, May 2026, by venue.”* Use the sidebar to compose a request from dropdowns or to
email the last report. Synthetic clients: `BLUEJAY`, `REDFOX`, `GREYWOLF`, `KESTREL`;
dates span 2026-03-02 → 2026-06-09.

## Running without an API key (offline demo)

Everything except the conversational chat layer runs fully offline — the TCA
computation, RAG retrieval, report formatting, and mock email need no key.

| Capability | Works without a key? |
|---|---|
| Synthetic `ANALYTICS_ALGO` data (stand-in for KDB+) | ✅ |
| TCA metrics — IS, VWAP slip, participation, reversion, pivots | ✅ exact numbers |
| RAG knowledge retrieval (local embeddings) | ✅ |
| Report formatting + mock email | ✅ |
| Natural-language chat (the Claude layer) | ❌ needs `ANTHROPIC_API_KEY` |

After `uv sync --extra dev`:

```bash
# 1. Full test suite (23 tests, synthetic data)
SIMULATION_MODE=true uv run pytest

# 2. Generate a real TCA report + mock email — no key
SIMULATION_MODE=true EMAIL_MOCK=true uv run python -c "
from agent import tools
out = tools.dispatch('run_tca_query', {'start_date':'2026-05-01','end_date':'2026-05-31','client_id':'BLUEJAY','flow_type':'low touch','pivot':'venue'})
print(out['artifact']['report_md'])
em = tools.dispatch('email_report', {'recipient':'analyst@bank.com'}, last_report=out['artifact']['report_md'])
print('\nEmail:', em['artifact']['status']['status'], '->', em['artifact']['status']['recipient'])
"

# 3. Peek at the synthetic ANALYTICS_ALGO rows
uv run python -m data.seed_analytics
```

Vary the filters to explore: clients `BLUEJAY` / `REDFOX` / `GREYWOLF` / `KESTREL`,
`flow_type` `low touch` / `high touch`, dates in 2026-03-02 → 2026-06-09, `pivot`
`none` / `month` / `algo` / `venue`, plus optional `algo` / `venue` / `side`.

## Configuration toggles (`.env`)

| Setting | Default | Effect |
|---|---|---|
| `SIMULATION_MODE` | `true` | `true` = synthetic data, no KDB+. `false` = live KDB+ via PyKX (`KDB_HOST`/`KDB_PORT`); the same `runTCA` in `data/analytics_algo.q` executes there. |
| `EMAIL_MOCK` | `true` | `true` = render an email preview, don't send. `false` = send via SMTP using `SMTP_HOST`/`SMTP_PORT`/`SMTP_USER`/`SMTP_PASSWORD`. |
| `CHROMA_DIR` | `.chroma` | Where the knowledge-base vector store persists. |

Everything defaults to **SIMULATION_MODE** + **EMAIL_MOCK**, so it runs end-to-end with
only an `ANTHROPIC_API_KEY` and no external services.

## Troubleshooting

- **“ANTHROPIC_API_KEY is not set”** — add it to `.env` (the app stops early without it).
- **First test/app run is slow** — one-time embedding-model download; subsequent runs
  use the cache.
- **Live KDB+ refused** — confirm the q process is up and `ANALYTICS_ALGO` + `runTCA`
  (from `data/analytics_algo.q`) are loaded, and `KDB_HOST`/`KDB_PORT` match.
