"""
build_catalog.py
Generates structured metric documentation for MetricIQ's ChromaDB knowledge base.

Source priority:
  1. dbt artifacts  — reads metric definitions from metric_catalog.csv (seed) and
                      model descriptions from manifest.json / catalog.json when available
  2. CSV fallback   — reads from metriciq/data/ CSVs if dbt artifacts not found

Set DBT_PROJECT_PATH in .env to point at your dbt project root (the folder containing
dbt_project.yml). If not set, falls back to the local data/ CSVs.

Usage:
    python ingest/build_catalog.py   # preview docs
    python ingest/run_ingest.py      # full ingest into ChromaDB
"""

import pandas as pd
import json
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

DATA_DIR    = Path(__file__).parent.parent / "data"
CATALOG_DIR = Path(__file__).parent.parent / "catalog"
CATALOG_DIR.mkdir(exist_ok=True)

# ── dbt project path (set in .env as DBT_PROJECT_PATH) ────────────────────────
_dbt_raw = os.getenv("DBT_PROJECT_PATH", "")
DBT_PROJECT_PATH = Path(_dbt_raw) if _dbt_raw else None


# ══════════════════════════════════════════════════════════════════════════════
# HELPERS — dbt artifact loaders
# ══════════════════════════════════════════════════════════════════════════════

def _load_dbt_manifest():
    """Load manifest.json from dbt target/ if DBT_PROJECT_PATH is set."""
    if not DBT_PROJECT_PATH:
        return None
    p = DBT_PROJECT_PATH / "target" / "manifest.json"
    if not p.exists():
        print(f"  [dbt] manifest.json not found at {p}")
        return None
    with open(p) as f:
        return json.load(f)


def _load_dbt_catalog():
    """Load catalog.json from dbt target/ (requires `dbt docs generate`)."""
    if not DBT_PROJECT_PATH:
        return None
    p = DBT_PROJECT_PATH / "target" / "catalog.json"
    if not p.exists():
        print(f"  [dbt] catalog.json not found — run `dbt docs generate` to enable enriched table docs")
        return None
    with open(p) as f:
        return json.load(f)


def _load_metric_catalog_seed():
    """
    Load the metric_catalog seed from the dbt project seeds/ folder.
    Falls back to the local data/metric_catalog equivalent built into METRIC_TABLE_MAP.
    """
    if DBT_PROJECT_PATH:
        seed_path = DBT_PROJECT_PATH / "seeds" / "metric_catalog.csv"
        if seed_path.exists():
            print(f"  [dbt] Loading metric_catalog from seed: {seed_path}")
            return pd.read_csv(seed_path)
    # Fallback: build from local data
    nodes_path = DATA_DIR / "metric_tree_nodes.csv"
    if nodes_path.exists():
        df = pd.read_csv(nodes_path)
        # Add stub columns if they don't exist
        for col in ["metric_category", "metric_definition", "business_question"]:
            if col not in df.columns:
                df[col] = ""
        return df
    return None


def _get_manifest_node(manifest, model_name):
    """Find a model node in the manifest by name."""
    if not manifest:
        return None
    for key, node in manifest.get("nodes", {}).items():
        if node.get("name") == model_name and node.get("resource_type") in ("model", "seed"):
            return node
    return None


def _get_catalog_node(catalog, schema, model_name):
    """Find a node in catalog.json by schema + name."""
    if not catalog:
        return None
    for section in ("nodes", "sources"):
        for key, node in catalog.get(section, {}).items():
            meta = node.get("metadata", {})
            if meta.get("name", "").lower() == model_name.lower():
                return node
    return None


# ══════════════════════════════════════════════════════════════════════════════
# MART MODEL → MetricIQ TABLE DOC MAPPING
# ══════════════════════════════════════════════════════════════════════════════

MART_TABLE_MAP = {
    "mart_executive_kpis_monthly": {
        "use_for": "Executive scorecards, MoM trend headlines, top-level KPI monitoring",
        "grain":   "One row per month. No dimensional breakdown.",
        "key_metrics": [
            "mrr", "active_subscribers", "new_subscribers", "retained_subscribers",
            "churned_subscribers", "revenue_per_subscriber", "retention_rate",
            "activation_rate", "mrr_growth_pct", "avg_sessions_per_subscriber",
            "feature_utilization_rate",
        ],
        "joins": "Stand-alone monthly summary. Join dim_date on date_month for calendar attributes.",
        "sql_example": (
            "SELECT date_month, mrr, active_subscribers, retention_rate, mrr_growth_pct\n"
            "FROM mart_executive_kpis_monthly\n"
            "ORDER BY date_month DESC\n"
            "LIMIT 12"
        ),
    },
    "mart_metric_tree_monthly": {
        "use_for": (
            "Drill-down and root-cause analysis across all 23 metric nodes. "
            "Slice any metric by subscription_tier, acquisition_channel, customer_segment, or state. "
            "Powers BI dashboards and MetricIQ RAG pipeline."
        ),
        "grain":   "One row per metric × month × dimension slice (tier / channel / segment / state).",
        "key_metrics": [
            "metric_name", "metric_value", "metric_mom_change", "metric_mom_pct_change",
            "metric_definition", "business_question", "parent_metric", "metric_level",
        ],
        "joins": "Self-contained. Includes dim_date calendar fields and metric_catalog definitions.",
        "sql_example": (
            "-- All Level 1 metrics for 2025, no dimensional breakdown\n"
            "SELECT date_month, metric_name, metric_value, metric_mom_pct_change\n"
            "FROM mart_metric_tree_monthly\n"
            "WHERE metric_level = 1\n"
            "  AND subscription_tier IS NULL\n"
            "  AND acquisition_channel IS NULL\n"
            "  AND customer_segment IS NULL\n"
            "  AND state IS NULL\n"
            "  AND date_month BETWEEN '2025-01-01' AND '2025-12-01'\n"
            "ORDER BY date_month, metric_name"
        ),
    },
    "mart_budget_vs_actual_monthly": {
        "use_for": "Budget vs. actual (BVA) reporting. Variance analysis for MRR, subscribers, add-on revenue, and tier mix.",
        "grain":   "One row per month. No dimensional breakdown.",
        "key_metrics": [
            "actual_mrr", "budget_mrr", "mrr_variance", "mrr_variance_pct",
            "actual_active_subscribers", "budget_active_subscribers", "subscriber_variance",
            "actual_addon_revenue", "budget_addon_revenue",
            "actual_mix_essential", "actual_mix_plus", "actual_mix_premium",
        ],
        "joins": "Join to dim_date on date_month for calendar context.",
        "sql_example": (
            "SELECT date_month, actual_mrr, budget_mrr, mrr_variance_pct\n"
            "FROM mart_budget_vs_actual_monthly\n"
            "ORDER BY date_month DESC"
        ),
    },
    "mart_subscription_mix_monthly": {
        "use_for": "Revenue and subscriber breakdown by tier, channel, segment, and geography.",
        "grain":   "One row per month × subscription_tier × acquisition_channel × customer_segment × state.",
        "key_metrics": [
            "active_subscribers", "total_mrr", "subscription_revenue",
            "addon_revenue", "revenue_per_subscriber",
        ],
        "joins": "Join dim_date on date_month. Filter by subscription_tier, acquisition_channel, customer_segment, or state.",
        "sql_example": (
            "SELECT date_month, subscription_tier, SUM(active_subscribers) AS subs, SUM(total_mrr) AS mrr\n"
            "FROM mart_subscription_mix_monthly\n"
            "WHERE acquisition_channel IS NOT NULL\n"
            "GROUP BY 1, 2\n"
            "ORDER BY 1, 2"
        ),
    },
    "mart_funnel_monthly": {
        "use_for": "Acquisition funnel conversion analysis. Identify drop-off by channel, state, or segment.",
        "grain":   "One row per month of first visit × acquisition_channel × state × customer_segment.",
        "key_metrics": [
            "visitors", "signups", "trial_starts", "paid_conversions", "activations",
            "signup_rate", "trial_conversion_rate", "paid_conversion_rate", "activation_rate",
        ],
        "joins": "Stand-alone. Filter by acquisition_channel for channel-specific funnel analysis.",
        "sql_example": (
            "SELECT date_month, acquisition_channel,\n"
            "       visitors, paid_conversions, activation_rate\n"
            "FROM mart_funnel_monthly\n"
            "WHERE state IS NULL AND customer_segment IS NULL\n"
            "ORDER BY date_month DESC, visitors DESC"
        ),
    },
    "mart_retention_monthly": {
        "use_for": "Churn and retention analysis by cohort. Identify at-risk segments before they churn.",
        "grain":   "One row per month × subscription_tier × acquisition_channel × customer_segment × state.",
        "key_metrics": [
            "active_subscribers", "retained_subscribers", "reactivated_subscribers",
            "churned_subscribers", "prior_month_active", "retention_rate",
        ],
        "joins": "Join dim_date on date_month for calendar context.",
        "sql_example": (
            "SELECT date_month, subscription_tier, retention_rate, churned_subscribers\n"
            "FROM mart_retention_monthly\n"
            "WHERE acquisition_channel IS NULL AND customer_segment IS NULL AND state IS NULL\n"
            "ORDER BY date_month DESC, subscription_tier"
        ),
    },
    "mart_engagement_monthly": {
        "use_for": "Product engagement depth analysis. High engagement → lower churn. Low engagement → churn risk.",
        "grain":   "One row per month × subscription_tier × acquisition_channel × customer_segment × state.",
        "key_metrics": [
            "active_subscribers", "engaged_subscribers", "avg_sessions_per_subscriber",
            "avg_days_active_per_subscriber", "avg_features_used_per_subscriber",
        ],
        "joins": "Join dim_date on date_month.",
        "sql_example": (
            "SELECT date_month, customer_segment, avg_sessions_per_subscriber\n"
            "FROM mart_engagement_monthly\n"
            "WHERE subscription_tier IS NULL AND acquisition_channel IS NULL AND state IS NULL\n"
            "ORDER BY date_month DESC, avg_sessions_per_subscriber"
        ),
    },
    "mart_utilization_monthly": {
        "use_for": "Feature adoption rates. Multi-feature users churn significantly less — target single-feature users for activation campaigns.",
        "grain":   "One row per month × subscription_tier × acquisition_channel × customer_segment × state.",
        "key_metrics": [
            "investment_tool_rate", "tax_planning_rate", "credit_monitoring_rate",
            "feature_utilization_rate", "investment_tool_users", "tax_planning_users",
            "credit_monitoring_users",
        ],
        "joins": "Join dim_date on date_month.",
        "sql_example": (
            "SELECT date_month,\n"
            "       investment_tool_rate, tax_planning_rate, credit_monitoring_rate\n"
            "FROM mart_utilization_monthly\n"
            "WHERE subscription_tier IS NULL AND acquisition_channel IS NULL\n"
            "  AND customer_segment IS NULL AND state IS NULL\n"
            "ORDER BY date_month DESC"
        ),
    },
}

# ── SQL examples using mart models ────────────────────────────────────────────
SQL_EXAMPLES = [
    {
        "id":       "sql_mrr_vs_budget",
        "question": "How is MRR tracking vs budget this year?",
        "sql": (
            "SELECT date_month, actual_mrr, budget_mrr,\n"
            "       mrr_variance, mrr_variance_pct\n"
            "FROM mart_budget_vs_actual_monthly\n"
            "WHERE date_month >= DATE_TRUNC('year', CURRENT_DATE)\n"
            "ORDER BY date_month"
        ),
        "table": "mart_budget_vs_actual_monthly",
        "notes": "Use mrr_variance_pct to quickly flag months where actuals diverged from plan.",
    },
    {
        "id":       "sql_retention_by_segment",
        "question": "What is the retention rate by customer segment?",
        "sql": (
            "SELECT date_month, customer_segment, retention_rate, churned_subscribers\n"
            "FROM mart_retention_monthly\n"
            "WHERE subscription_tier IS NULL AND acquisition_channel IS NULL AND state IS NULL\n"
            "ORDER BY date_month DESC, retention_rate ASC"
        ),
        "table": "mart_retention_monthly",
        "notes": "Filter out NULLs on other dimensions to get segment-only breakdown. Sort ASC to surface worst-performing segments first.",
    },
    {
        "id":       "sql_activation_by_channel",
        "question": "What is the activation rate by acquisition channel?",
        "sql": (
            "SELECT date_month, acquisition_channel,\n"
            "       paid_conversions, activations, activation_rate\n"
            "FROM mart_funnel_monthly\n"
            "WHERE state IS NULL AND customer_segment IS NULL\n"
            "ORDER BY date_month DESC, activation_rate ASC"
        ),
        "table": "mart_funnel_monthly",
        "notes": "activation_rate = activations / paid_conversions. Channels with low activation despite high conversion volume are high-priority for onboarding improvement.",
    },
    {
        "id":       "sql_feature_utilization",
        "question": "What percentage of users use each feature?",
        "sql": (
            "SELECT date_month,\n"
            "       ROUND(investment_tool_rate * 100, 1)   AS pct_investment_tool,\n"
            "       ROUND(tax_planning_rate * 100, 1)      AS pct_tax_planning,\n"
            "       ROUND(credit_monitoring_rate * 100, 1) AS pct_credit_monitoring\n"
            "FROM mart_utilization_monthly\n"
            "WHERE subscription_tier IS NULL AND acquisition_channel IS NULL\n"
            "  AND customer_segment IS NULL AND state IS NULL\n"
            "ORDER BY date_month DESC"
        ),
        "table": "mart_utilization_monthly",
        "notes": "Multiply rates by 100 for percent display. Use subscription_tier filter to see feature adoption by plan.",
    },
    {
        "id":       "sql_premium_adoption",
        "question": "How has Premium tier adoption trended over time?",
        "sql": (
            "SELECT date_month,\n"
            "       metric_value                AS premium_adoption_rate,\n"
            "       metric_mom_pct_change       AS mom_change_pct\n"
            "FROM mart_metric_tree_monthly\n"
            "WHERE metric_name = 'Premium Adoption'\n"
            "  AND subscription_tier IS NULL AND acquisition_channel IS NULL\n"
            "  AND customer_segment IS NULL AND state IS NULL\n"
            "ORDER BY date_month"
        ),
        "table": "mart_metric_tree_monthly",
        "notes": "Pull directly from the metric cube for any single metric trend. Includes MoM change.",
    },
    {
        "id":       "sql_executive_kpis",
        "question": "What are the key executive metrics for the last 12 months?",
        "sql": (
            "SELECT date_month, mrr, active_subscribers, revenue_per_subscriber,\n"
            "       retention_rate, activation_rate, mrr_growth_pct\n"
            "FROM mart_executive_kpis_monthly\n"
            "ORDER BY date_month DESC\n"
            "LIMIT 12"
        ),
        "table": "mart_executive_kpis_monthly",
        "notes": "Start here for any executive scorecard or board-level metric review.",
    },
    {
        "id":       "sql_mrr_root_cause",
        "question": "How do I diagnose an MRR miss? (root cause analysis)",
        "sql": (
            "-- Step 1: Confirm which Level 1 driver is off\n"
            "SELECT date_month, metric_name, metric_value, metric_mom_pct_change\n"
            "FROM mart_metric_tree_monthly\n"
            "WHERE metric_level = 1\n"
            "  AND subscription_tier IS NULL AND acquisition_channel IS NULL\n"
            "  AND customer_segment IS NULL AND state IS NULL\n"
            "ORDER BY date_month DESC, metric_name;\n\n"
            "-- Step 2: If Active Subscribers is down, check Level 2 drivers\n"
            "SELECT date_month, metric_name, metric_value, metric_mom_pct_change\n"
            "FROM mart_metric_tree_monthly\n"
            "WHERE parent_metric = 'Active Subscribers'\n"
            "  AND subscription_tier IS NULL AND acquisition_channel IS NULL\n"
            "  AND customer_segment IS NULL AND state IS NULL\n"
            "ORDER BY date_month DESC, metric_name;"
        ),
        "table": "mart_metric_tree_monthly",
        "notes": "Use parent_metric filter to walk down the tree layer by layer. metric_level tells you how deep you are.",
    },
]


# ══════════════════════════════════════════════════════════════════════════════
# BUILDERS
# ══════════════════════════════════════════════════════════════════════════════

def build_metric_docs():
    """
    Generate one rich markdown doc per metric node.
    Reads from: metric_catalog seed (dbt) or metric_tree_nodes.csv (fallback).
    Enriches with manifest.json model descriptions when available.
    """
    catalog_df = _load_metric_catalog_seed()
    if catalog_df is None:
        print("  [warn] No metric catalog found — skipping metric docs")
        return []

    manifest = _load_dbt_manifest()
    tree_model_node = _get_manifest_node(manifest, "mart_metric_tree_monthly") if manifest else None

    docs = []
    for _, row in catalog_df.iterrows():
        name        = row["metric_name"]
        parent      = row.get("parent_metric", "") or ""
        level       = int(row.get("metric_level", row.get("level", 0)))
        category    = row.get("metric_category", "")
        definition  = row.get("metric_definition", "") or ""
        biz_q       = row.get("business_question", "") or ""

        # Find children
        children = catalog_df[catalog_df["parent_metric"] == name]["metric_name"].tolist()

        # Build path
        ancestors = _get_ancestors(catalog_df, name)
        tree_path = " → ".join(ancestors + [name])

        doc = f"""# Metric: {name}

## Position in Metric Tree
- **Level:** {level} {'(Root KPI)' if level == 0 else ''}
- **Category:** {category or 'N/A'}
- **Parent metric:** {parent if parent else 'None — this is the top-level KPI (MRR)'}
- **Child metrics:** {', '.join(children) if children else 'None — this is a leaf metric'}
- **Full path:** {tree_path}

## Definition
{definition or f'{name} is a key metric in the SaintFin analytics framework.'}

## Business Question
{biz_q or f'How is {name} performing?'}

## Where to Find the Data
- **Primary mart:** mart_metric_tree_monthly — filter `WHERE metric_name = '{name}'`
- **Grain:** One row per metric × month × dimension slice (tier / channel / segment / state)

## MoM Change
Available directly in mart_metric_tree_monthly as `metric_mom_change` and `metric_mom_pct_change`.

## Root Cause Navigation
- **To drill down from {name}:** filter `WHERE parent_metric = '{name}'` in mart_metric_tree_monthly
- **To see this metric's context:** filter `WHERE metric_name = '{parent}'` to view the parent driver
"""
        docs.append({
            "id":       f"metric_{name.lower().replace(' ', '_').replace('-', '_')}",
            "content":  doc,
            "doc_type": "metric_catalog",
            "source":   f"Metric Catalog → {name}",
        })

    return docs


def _get_ancestors(df, metric_name):
    ancestors = []
    current = metric_name
    while True:
        row = df[df["metric_name"] == current]
        if row.empty:
            break
        parent = row.iloc[0].get("parent_metric", "")
        if not parent or pd.isna(parent):
            break
        ancestors.insert(0, str(parent))
        current = str(parent)
    return ancestors


def build_table_docs():
    """
    Generate one doc per mart table.
    Enriches with manifest.json descriptions when available.
    """
    manifest = _load_dbt_manifest()
    docs = []

    for table_name, meta in MART_TABLE_MAP.items():
        # Try to pull the description from the manifest
        node = _get_manifest_node(manifest, table_name) if manifest else None
        description = (node or {}).get("description", "") or meta.get("use_for", "")

        # Pull column descriptions from manifest if available
        manifest_cols = {}
        if node:
            for col_name, col_data in node.get("columns", {}).items():
                if col_data.get("description"):
                    manifest_cols[col_name] = col_data["description"]

        # Build column section
        col_lines = []
        for col in meta["key_metrics"]:
            col_desc = manifest_cols.get(col, "")
            col_lines.append(f"- `{col}`{': ' + col_desc if col_desc else ''}")

        doc = f"""# Table: {table_name}

## Description
{description}

## Grain
{meta['grain']}

## Key Columns / Metrics
{chr(10).join(col_lines)}

## How to Join
{meta['joins']}

## Use This Table For
{meta['use_for']}

## Quick SQL
```sql
{meta['sql_example']}
```
"""
        docs.append({
            "id":       f"table_{table_name}",
            "content":  doc,
            "doc_type": "table_docs",
            "source":   f"dbt Mart → {table_name}",
        })

    return docs


def build_metric_tree_doc():
    """Generate a single doc explaining the full metric tree."""
    catalog_df = _load_metric_catalog_seed()

    # Build tree text from the catalog if available
    if catalog_df is not None:
        levels = {}
        for _, row in catalog_df.iterrows():
            lvl = int(row.get("metric_level", row.get("level", 0)))
            levels.setdefault(lvl, []).append(row["metric_name"])
        level_lines = []
        for lvl in sorted(levels):
            level_lines.append(f"Level {lvl}: {', '.join(levels[lvl])}")
        level_summary = "\n".join(level_lines)
    else:
        level_summary = "See metric_catalog seed for full hierarchy."

    tree_doc = f"""# Metric Tree Overview — SaintFin

## Top-Level KPI
**MRR (Monthly Recurring Revenue)** — the root metric. Everything else is a driver of MRR.

## Full Metric Tree

```
MRR  (Level 0 — Root KPI)
├── Active Subscribers  (Level 1)
│   ├── New Subscribers  (Level 2)
│   │   ├── Website Visitors  (Level 3)
│   │   ├── Signup Rate  (Level 3)
│   │   ├── Trial Conversion Rate  (Level 3)
│   │   └── Activation Rate  (Level 3)
│   ├── Retained Subscribers  (Level 2)
│   │   ├── Retention Rate  (Level 3)
│   │   ├── Product Engagement  (Level 3)
│   │   └── Feature Utilization  (Level 3)
│   │       ├── Investment Tools  (Level 4)
│   │       ├── Tax Planning  (Level 4)
│   │       └── Credit Monitoring  (Level 4)
│   └── Reactivated Subscribers  (Level 2)
└── Revenue Per Subscriber  (Level 1)
    ├── Subscription Revenue  (Level 2)
    │   ├── Essential Subscribers  (Level 2)
    │   ├── Plus Subscribers  (Level 2)
    │   └── Premium Subscribers  (Level 2)
    ├── Add-On Revenue  (Level 2)
    └── Premium Adoption  (Level 2)
```

## Level Summary
{level_summary}

## How to Use the Metric Tree for Root Cause Analysis

When MRR misses budget:
1. Split into **Active Subscribers** vs **Revenue Per Subscriber** (Level 1)
2. If **Active Subscribers** is down → split into New vs. Retained vs. Reactivated (Level 2)
   - New Subscribers down → check **Signup Rate**, **Trial Conversion Rate**, **Activation Rate**
   - Retained Subscribers down → check **Retention Rate**, **Product Engagement**, **Feature Utilization**
3. If **Revenue Per Subscriber** is down → check **Premium Adoption**, **Add-On Revenue**, tier mix

## SQL: Walk the Tree
```sql
-- Step 1: Which Level 1 driver is off?
SELECT date_month, metric_name, metric_value, metric_mom_pct_change
FROM mart_metric_tree_monthly
WHERE metric_level = 1
  AND subscription_tier IS NULL AND acquisition_channel IS NULL
  AND customer_segment IS NULL AND state IS NULL
ORDER BY date_month DESC;

-- Step 2: Drill into children of a specific metric
SELECT date_month, metric_name, metric_value, metric_mom_pct_change
FROM mart_metric_tree_monthly
WHERE parent_metric = 'Active Subscribers'   -- change to any metric
  AND subscription_tier IS NULL AND acquisition_channel IS NULL
  AND customer_segment IS NULL AND state IS NULL
ORDER BY date_month DESC;
```

## Subscription Tiers
- **Essential** — entry-level plan (~$10/month)
- **Plus** — mid-tier plan (~$20/month)
- **Premium** — highest-value plan (~$40/month, 3× Essential revenue per subscriber)

## Customer Segments
- **Budget Builder** — price-sensitive, primarily Essential tier
- **Investor** — higher engagement, skews Plus/Premium
- **Family Planner** — household finance management
- **Credit Improver** — credit-focused, often single-feature users

## Acquisition Channels
- Organic, Referral, Paid Search, Social, Partner
"""
    return [{
        "id":       "metric_tree_overview",
        "content":  tree_doc,
        "doc_type": "metric_tree",
        "source":   "Metric Tree → Full Structure",
    }]


def build_sql_examples():
    """Trusted SQL examples using mart models."""
    docs = []
    for ex in SQL_EXAMPLES:
        doc = f"""# SQL Example: {ex['question']}

## Question
{ex['question']}

## Primary Table
`{ex['table']}`

## Trusted SQL
```sql
{ex['sql']}
```

## Notes
{ex.get('notes', '')}
"""
        docs.append({
            "id":       ex["id"],
            "content":  doc,
            "doc_type": "sql_example",
            "source":   f"SQL Examples → {ex['question']}",
        })
    return docs


def build_all_docs():
    print("  Loading dbt artifacts...")
    if DBT_PROJECT_PATH:
        print(f"  DBT_PROJECT_PATH: {DBT_PROJECT_PATH}")
    else:
        print("  DBT_PROJECT_PATH not set — using local CSV fallback")

    all_docs = []
    metric_docs = build_metric_docs()
    table_docs  = build_table_docs()
    tree_docs   = build_metric_tree_doc()
    sql_docs    = build_sql_examples()

    all_docs.extend(metric_docs)
    all_docs.extend(table_docs)
    all_docs.extend(tree_docs)
    all_docs.extend(sql_docs)
    return all_docs


if __name__ == "__main__":
    docs = build_all_docs()
    out_path = CATALOG_DIR / "all_docs.json"
    with open(out_path, "w") as f:
        json.dump(docs, f, indent=2)
    print(f"\nGenerated {len(docs)} catalog documents → {out_path}")
    for d in docs:
        print(f"  [{d['doc_type']}] {d['id']}")
