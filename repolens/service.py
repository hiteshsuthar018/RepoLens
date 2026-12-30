"""Return evidence rather than an unsupported answer."""

from __future__ import annotations

import json
from typing import Any

from .index import Citation, SourceIndex


def make_answer(index: SourceIndex, citations: list[Citation], mode: str = "offline") -> dict:
    if not citations or not all(index.validate(c) for c in citations):
        return {
            "mode": mode,
            "status": "insufficient_evidence",
            "answer": "I could not find enough verified repository evidence for this question.",
            "citations": [],
        }
    return {
        "mode": mode,
        "status": "evidence_found",
        "answer": "These source excerpts matched the question. Inspect them before drawing conclusions.",
        "citations": [c.as_dict() for c in citations],
    }


def ask(index: SourceIndex, question: str) -> dict:
    return make_answer(index, index.search(question))


def select_agent_evidence(index: SourceIndex, question: str, raw: Any) -> dict:
    """Accept only exact JSON source spans within a deterministic retrieval shortlist.

    An LLM can rank/select evidence, never publish arbitrary prose or invent a quote.
    This verifies identity and scope, not semantic entailment.
    """
    try:
        data = json.loads(raw)
        if not isinstance(data, list) or len(data) > 5:
            raise ValueError("Expected a bounded list")
        allowed = {(c.path, c.start_line, c.end_line) for c in index.search(question, 5)}
        citations = []
        for item in data:
            if not isinstance(item, dict) or set(item) != {"path", "start_line", "end_line", "quote", "sha256"}:
                raise ValueError("Unexpected citation format")
            if type(item["start_line"]) is not int or type(item["end_line"]) is not int:
                raise ValueError("Invalid span")
            c = Citation(**item)
            if (c.path, c.start_line, c.end_line) not in allowed or not index.validate(c):
                raise ValueError("Citation failed verification")
            if c not in citations:
                citations.append(c)
        return make_answer(index, citations, "strands_mcp")
    except (ValueError, KeyError, TypeError):
        return make_answer(index, [], "strands_mcp")
