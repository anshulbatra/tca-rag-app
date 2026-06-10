"""
TCA knowledge base — the *semantic* half of the hybrid RAG design.

This vector store does NOT hold trade rows or metric *values* (those come from
KDB+ via utils.kdb_client). It holds the knowledge the LLM needs to build the right
query: metric definitions, ANALYTICS_ALGO column docs, the venue/algo glossary, and
few-shot natural-language → q examples.

Embeddings are local (sentence-transformers, no API key); storage is ChromaDB.
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Any

import chromadb
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

CHROMA_DIR = os.getenv("CHROMA_DIR", ".chroma")
COLLECTION = "tca_knowledge"

# ── knowledge documents ───────────────────────────────────────────────────────
# kind ∈ {metric, column, glossary, example} — used for optional filtering.

KNOWLEDGE: list[dict[str, Any]] = [
    # ---- metric definitions ----
    {"id": "metric_is", "kind": "metric", "title": "Implementation shortfall",
     "text": "Implementation shortfall (IS), also called arrival slippage, measures "
             "execution cost versus the decision/arrival price. Per order it is "
             "side-signed (avgExecPrice - arrivalPrice) / arrivalPrice * 1e4, in basis "
             "points. Positive = adverse (cost), negative = favourable. Aggregated "
             "notional-weighted across orders."},
    {"id": "metric_participation", "kind": "metric", "title": "Participation rate",
     "text": "Participation rate is the share of market volume the order represented: "
             "sum(execQty) / sum(marketVolume) * 100, as a percent. Higher participation "
             "usually means more market impact."},
    {"id": "metric_vwap", "kind": "metric", "title": "VWAP slippage",
     "text": "VWAP slippage compares the average execution price to the interval VWAP "
             "over the order's life: side-signed (avgExecPrice - vwapPrice) / vwapPrice "
             "* 1e4, in basis points. Measures performance against a volume benchmark."},
    {"id": "metric_reversion", "kind": "metric", "title": "Reversion",
     "text": "Reversion is a post-trade metric: side-signed (closePrice - avgExecPrice) "
             "/ avgExecPrice * 1e4, in basis points. It captures whether the price moved "
             "back (reverted) after the order finished — a sign of temporary impact."},
    {"id": "metric_notional", "kind": "metric", "title": "Executed notional",
     "text": "Executed notional is sum(notional) = sum(execQty * avgExecPrice), the "
             "traded value. Used to notional-weight the bps metrics."},

    # ---- column docs (ANALYTICS_ALGO schema) ----
    {"id": "col_core", "kind": "column", "title": "ANALYTICS_ALGO key columns",
     "text": "ANALYTICS_ALGO is one row per parent order. Filter columns: date (trade "
             "date), clientId (symbol), flowType (lowTouch/highTouch), algo, venue, side "
             "(buy/sell), sym. Price columns: arrivalPrice, avgExecPrice, vwapPrice, "
             "closePrice. Quantity columns: orderQty, execQty, marketVolume, notional."},
    {"id": "col_flow", "kind": "glossary", "title": "Flow type",
     "text": "flowType is lowTouch (fully electronic/algo, no sales-trader handling) or "
             "highTouch (worked by a sales/desk trader). Clients ask for TCA split by "
             "flow type to compare electronic vs high-touch execution quality."},

    # ---- venue / algo glossary ----
    {"id": "gloss_venues", "kind": "glossary", "title": "Execution venues",
     "text": "Venues are MICs: XNYS = NYSE, XNAS = Nasdaq, BATS = Cboe BZX, ARCX = NYSE "
             "Arca, EDGX = Cboe EDGX. DARK = aggregated dark-pool/midpoint liquidity. "
             "Pivoting by venue shows where fills happened and venue-level cost."},
    {"id": "gloss_algos", "kind": "glossary", "title": "Execution algos",
     "text": "Algos: VWAP tracks the volume curve; TWAP spreads evenly over time; POV "
             "(percent-of-volume) targets a participation rate; IS (implementation "
             "shortfall) front-loads to minimise arrival slippage; DARK seeks dark "
             "liquidity. Pivot by algo to compare strategy performance."},

    # ---- few-shot NL -> q examples ----
    {"id": "ex_venue", "kind": "example", "title": "IS by venue example",
     "text": "Q: implementation shortfall for client BLUEJAY, low touch, May 2026, by "
             "venue. → filters: start=2026.05.01 end=2026.05.31 clientId=`BLUEJAY "
             "flowType=`lowTouch pivot=venue. q: select isBps:(sum isBps*notional)%sum "
             "notional by venue from addMetrics select from ANALYTICS_ALGO where date "
             "within (2026.05.01;2026.05.31), clientId=`BLUEJAY, flowType=`lowTouch."},
    {"id": "ex_month", "kind": "example", "title": "Participation by month example",
     "text": "Q: monthly participation rate for REDFOX high touch this year. → filters: "
             "client REDFOX, flowType=`highTouch, pivot=month, over the requested date "
             "range. participation = 100 * sum(execQty) % sum(marketVolume) by "
             "`month$date."},
    {"id": "ex_algo", "kind": "example", "title": "VWAP slippage by algo example",
     "text": "Q: compare VWAP slippage across algos for GREYWOLF low touch in Q2. → "
             "filters: client GREYWOLF, flowType=`lowTouch, date range Apr–Jun, "
             "pivot=algo. vwapBps notional-weighted by algo."},
]


class KnowledgeBase:
    """Loads/queries the persistent ChromaDB TCA knowledge collection."""

    def __init__(self, persist_dir: str = CHROMA_DIR) -> None:
        self._embed = SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
        self._client = chromadb.PersistentClient(path=persist_dir)
        self._collection = self._client.get_or_create_collection(
            name=COLLECTION, embedding_function=self._embed,
            metadata={"hnsw:space": "cosine"},
        )
        self._ensure_indexed()

    def _ensure_indexed(self) -> None:
        # Upsert is idempotent on fixed ids — cheap to call on every startup.
        self._collection.upsert(
            ids=[d["id"] for d in KNOWLEDGE],
            documents=[d["text"] for d in KNOWLEDGE],
            metadatas=[{"kind": d["kind"], "title": d["title"]} for d in KNOWLEDGE],
        )

    def lookup(self, query: str, n_results: int = 4) -> list[dict[str, Any]]:
        """Return the most relevant knowledge chunks for *query*."""
        n = max(1, min(n_results, self._collection.count()))
        res = self._collection.query(
            query_texts=[query], n_results=n,
            include=["documents", "metadatas", "distances"],
        )
        out = []
        for text, meta, dist in zip(
            res["documents"][0], res["metadatas"][0], res["distances"][0]
        ):
            out.append({
                "title": meta.get("title", ""),
                "kind": meta.get("kind", ""),
                "text": text,
                "score": round(1 - dist, 3),
            })
        return out


@lru_cache(maxsize=1)
def get_kb() -> KnowledgeBase:
    """Process-wide singleton (building the embedding model is expensive)."""
    return KnowledgeBase()
