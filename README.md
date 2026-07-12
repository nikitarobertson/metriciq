# MetricIQ

**A Slack-native RAG analytics assistant for governed metric intelligence.**

MetricIQ answers natural-language questions about business metrics, KPIs, data tables, and SQL — returning source-cited, confidence-scored answers directly in Slack. Built on a retrieval-augmented generation (RAG) pipeline with ChromaDB for vector search, FastAPI for the backend, and Claude as the reasoning layer.

---

## Architecture

```
Slack (mention / slash command)
        │
        ▼
  Slack Bolt App          ← socket mode, event handlers
        │
        ▼ HTTP POST /query
  FastAPI Backend         ← api/main.py
        │
   ┌────┴─────┐
   │          │
   ▼          ▼
ChromaDB     Claude
Retriever    (claude-opus-4-8)
(rag/)       (llm/)
   │
   ▼
Vector Store
(metric catalog + table docs + SQL examples + metric tree)
built from CSVs via ingest pipeline
```

**Request flow:**
1. User mentions `@MetricIQ` or runs `/metriciq` in Slack
2. Bolt handler strips the mention and sends the question to the FastAPI `/query` endpoint
3. `MetricIQRetriever` runs semantic search over ChromaDB (cosine similarity, top-k=5)
4. Retrieved chunks are formatted as context and passed to Claude with a strict system prompt
5. Claude returns a governed answer with inline citations and a confidence level
6. Slack Bolt formats the response as Block Kit blocks and posts back to the thread

---

## Key Design Decisions

### Why RAG over fine-tuning?
The metric catalog changes frequently (new metrics, updated SQL, schema changes). RAG makes the knowledge base hot-swappable — re-run the ingest pipeline and the bot immediately reflects changes without retraining.

### Why ChromaDB?
Persistent, file-based vector store with no infrastructure overhead. For a team-scale deployment, this can be swapped to Pinecone or Weaviate by replacing the `MetricIQRetriever` class.

### Governed answers, not hallucinations
The system prompt hard-constrains Claude to answer only from retrieved context. If retrieval confidence is low, Claude is instructed to flag it explicitly rather than guess. Confidence thresholds are derived from cosine similarity (High ≥ 0.75, Medium ≥ 0.55, Low < 0.55).

### Document taxonomy
The knowledge base contains four document types, each with distinct retrieval behavior:
- `metric_catalog` — rich per-metric definitions, business context, SQL, and metric tree position
- `table_docs` — table grain, columns, join patterns, and use cases
- `sql_example` — trusted, pre-validated SQL queries for common questions
- `metric_tree` — structural overview of the full MRR metric tree for root cause navigation

---

## Tech Stack

| Layer | Technology |
|---|---|
| LLM | Anthropic Claude (`claude-opus-4-8`) |
| Vector Store | ChromaDB (cosine similarity, HNSW index) |
| Backend API | FastAPI + Uvicorn |
| Slack Integration | Slack Bolt (Python), Socket Mode |
| Data Layer | Pandas (CSV ingest), 8 fact/dim tables |
| Embeddings | ChromaDB default (sentence-transformers) |
| Config | python-dotenv |

---

## Project Structure

```
metriciq/
├── data/                      ← source CSVs (metric tree + 7 fact/dim tables)
│   ├── metric_tree_nodes.csv
│   ├── dim_customers.csv
│   ├── fact_subscriptions.csv
│   ├── fact_retention.csv
│   ├── fact_engagement.csv
│   ├── fact_utilization.csv
│   ├── fact_funnel.csv
│   ├── fact_budget.csv
│   └── fact_forecast_inputs.csv
├── ingest/
│   ├── build_catalog.py       ← generates structured metric docs from CSVs
│   └── run_ingest.py          ← builds + loads the ChromaDB vector store
├── rag/
│   └── retriever.py           ← semantic search + confidence scoring
├── llm/
│   └── answer.py              ← Claude prompt construction + response parsing
├── api/
│   └── main.py                ← FastAPI app (/query, /health, /metrics endpoints)
├── slack/
│   └── handlers.py            ← Slack Bolt event handlers + Block Kit formatting
├── catalog/                   ← generated docs (auto-created by ingest)
├── test_query.py              ← end-to-end test (no Slack required)
├── requirements.txt
├── .env.example
└── SETUP.md
```

---

## Data Model

MetricIQ is built around a **metric tree** rooted at MRR, with 12 interconnected metric nodes spanning 4 levels:

```
MRR  (Level 0)
├── Active Subscribers  (Level 1)
│   ├── New Subscribers  (Level 2)
│   │   └── Activation Rate  (Level 3)
│   └── Retained Subscribers  (Level 2)
│       ├── Retention Rate  (Level 3)
│       ├── Product Engagement  (Level 3)
│       └── Feature Utilization  (Level 3)
└── Revenue Per Subscriber  (Level 1)
    ├── Subscription Revenue  (Level 2)
    ├── Add-On Revenue  (Level 2)
    └── Premium Adoption  (Level 2)
```

Each node is indexed with its definition, SQL, table lineage, and business context — enabling structured root cause navigation ("MRR is down → which driver is off?").

---

## Setup

### 1. Install dependencies

```bash
cd metriciq
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Fill in `.env`:
```
ANTHROPIC_API_KEY=sk-ant-...
SLACK_BOT_TOKEN=xoxb-...
SLACK_SIGNING_SECRET=...
SLACK_APP_TOKEN=xapp-...
```

### 3. Build the vector index

```bash
python ingest/run_ingest.py
```

Expected output:
```
Building catalog from CSVs...
  27 documents generated
✓ Indexed 27 documents into ChromaDB
```

### 4. Test retrieval (no Slack needed)

```bash
python test_query.py
```

### 5. Start the API

```bash
uvicorn api.main:app --reload --port 8000
```

Test endpoints:
```bash
curl http://localhost:8000/health
curl -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{"question": "What does activation rate mean?"}'
```

### 6. Start the Slack bot

```bash
python slack/handlers.py
```

```
⚡ MetricIQ Slack bot is running...
```

---

## API Reference

### `POST /query`

```json
{
  "question": "Why is MRR down this month?",
  "top_k": 5
}
```

**Response:**
```json
{
  "question": "Why is MRR down this month?",
  "answer": "MRR is driven by two components: Active Subscribers and Revenue Per Subscriber...",
  "sources": ["Metric Catalog → MRR", "Metric Tree → Full Structure", "SQL Examples → How is MRR tracking vs budget?"],
  "confidence": "High",
  "chunks_used": 5
}
```

### `GET /health`

Returns index status and document count.

### `GET /metrics`

Lists all indexed metric IDs — useful for debugging retrieval coverage.

---

## Example Queries

```
@MetricIQ what does activation rate mean?
@MetricIQ why is MRR down this month?
@MetricIQ which table has retention data?
@MetricIQ what is the SQL for premium adoption?
/metriciq what drives revenue per subscriber?
```

---

## Re-indexing

When CSVs or metric definitions change, rebuild the index:

```bash
python ingest/run_ingest.py
```

This clears and recreates the ChromaDB collection — fully idempotent.

---

## Extending MetricIQ

**Add a new metric:** Add a row to `metric_tree_nodes.csv` and a new entry to `METRIC_TABLE_MAP` in `build_catalog.py`, then re-ingest.

**Swap the vector store:** Replace `MetricIQRetriever` in `rag/retriever.py` with a Pinecone or Weaviate client — the rest of the pipeline is store-agnostic.

**Add a new doc type:** Define a new `build_*_docs()` function in `build_catalog.py`, assign a unique `doc_type`, and call it from `build_all_docs()`.

**Switch LLM:** Update `MODEL` in `llm/answer.py`. The prompt is model-agnostic.

---

## License

MIT
