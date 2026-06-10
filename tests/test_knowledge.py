"""
Knowledge-base retrieval sanity.

Building the KB downloads the sentence-transformers model on first run; skip cleanly
when that isn't possible (offline CI) so the core suite stays green.
"""

import pytest


@pytest.fixture(scope="module")
def kb():
    try:
        from rag.knowledge import get_kb
        return get_kb()
    except Exception as exc:  # model download / chroma init unavailable
        pytest.skip(f"knowledge base unavailable: {exc}")


def test_lookup_returns_relevant(kb):
    hits = kb.lookup("how is implementation shortfall defined", n_results=3)
    assert hits
    titles = " ".join(h["title"].lower() for h in hits)
    assert "implementation shortfall" in titles


def test_lookup_venue_glossary(kb):
    hits = kb.lookup("what does the venue code XNYS mean", n_results=3)
    assert any(h["kind"] == "glossary" for h in hits)
