# MetricIQ — Setup Guide

## What this is
A Slack-native RAG analytics assistant. Ask it anything about your metrics,
dbt models, or data tables in Slack — it returns a governed, source-cited answer.

---

## Step 1 — Install dependencies

```bash
cd metriciq
pip install -r requirements.txt
```

---

## Step 2 — Add your API keys

```bash
cp .env.example .env
```

Open `.env` and fill in:
- `ANTHROPIC_API_KEY` — from https://console.anthropic.com
- `SLACK_BOT_TOKEN` — from your Slack app (starts with `xoxb-`)
- `SLACK_SIGNING_SECRET` — from your Slack app settings
- `SLACK_APP_TOKEN` — from your Slack app (starts with `xapp-`) — needed for Socket Mode

---

## Step 3 — Build the ChromaDB index

This reads your CSVs and embeds all metric/table/SQL docs into the vector store.

```bash
python ingest/run_ingest.py
```

Expected output:
```
Building catalog from CSVs...
  27 documents generated
Connecting to ChromaDB...
Embedding and indexing documents...
✓ Indexed 27 documents into ChromaDB
```

---

## Step 4 — Test retrieval (no Slack required)

```bash
python test_query.py
```

This runs 5 test questions and shows you what gets retrieved and what Claude returns.
Verify the answers look correct before wiring Slack.

---

## Step 5 — Start the FastAPI backend

```bash
uvicorn api.main:app --reload --port 8000
```

Test it's running:
```bash
curl http://localhost:8000/health
curl -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{"question": "What does activation rate mean?"}'
```

---

## Step 6 — Create your Slack App

1. Go to https://api.slack.com/apps → **Create New App** → **From scratch**
2. Name it `MetricIQ`
3. In **OAuth & Permissions** → **Bot Token Scopes**, add:
   - `app_mentions:read`
   - `chat:write`
   - `im:history`
   - `im:read`
   - `commands`
4. In **Slash Commands**, create `/metriciq`
5. In **Socket Mode**, enable it and generate an App Token (`xapp-...`)
6. In **Event Subscriptions**, enable and subscribe to `app_mention`
7. Install the app to your workspace and copy the Bot Token

---

## Step 7 — Start the Slack bot

```bash
python slack/handlers.py
```

You should see:
```
⚡ MetricIQ Slack bot is running...
```

---

## Try it in Slack

In any channel:
```
@MetricIQ what does activation rate mean?
@MetricIQ why is MRR down?
@MetricIQ which table has retention data?
/metriciq what is the SQL for premium adoption?
```

---

## Re-indexing after data changes

Whenever you update your CSVs or add new metrics:
```bash
python ingest/run_ingest.py
```
This clears and rebuilds the ChromaDB index automatically.

---

## Project structure

```
metriciq/
├── data/               ← your CSVs (metric_tree_nodes, fact_*, dim_*)
├── catalog/            ← generated docs (auto-created by ingestor)
├── chroma_db/          ← persisted vector store (auto-created)
├── ingest/
│   ├── build_catalog.py   ← generates metric docs from CSVs
│   └── run_ingest.py      ← runs the full ingest pipeline
├── rag/
│   └── retriever.py       ← ChromaDB semantic search
├── llm/
│   └── answer.py          ← Claude answer generation
├── api/
│   └── main.py            ← FastAPI app (port 8000)
├── slack/
│   └── handlers.py        ← Slack Bolt bot
├── test_query.py          ← test without Slack
├── requirements.txt
└── .env.example
```
