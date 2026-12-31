"""Canon Knowledge Graph & Continuity Contradiction Checker.

Ingests Books 1-2 (or a series wiki) in any supported format to build a structured
Knowledge Graph of Canon (entities, physical traits, timelines, locations, relations),
then checks any new draft chapter for continuity contradictions with exact canon citations.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .core import extract_raw_text, now_iso, sha256_text
from .llm_adapter import chat_json


def build_canon_graph(
    *,
    sources: List[Dict[str, Any]],
    llm_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a structured Knowledge Graph of Canon from 1+ uploaded/pasted source documents."""
    extracted_docs: List[Dict[str, Any]] = []
    combined_chunks: List[str] = []

    for src in sources:
        fname = str(src.get("filename") or "canon.txt")
        ex = extract_raw_text(
            filename=fname,
            content_text=str(src.get("content_text") or ""),
            content_base64=str(src.get("content_base64") or ""),
        )
        if ex["text"]:
            extracted_docs.append({"filename": fname, "format": ex["format"], "chars": ex["char_count"], "fingerprint": sha256_text(ex["text"])})
            combined_chunks.append(f"[SOURCE: {fname}]\n{ex['text'][:4500]}")

    if not combined_chunks:
        raise ValueError("Provide at least one canon document or pasted text (Books 1-2 / series wiki).")

    full_input = "\n\n---\n\n".join(combined_chunks)[:9000]
    sys_prompt = (
        "You are a publishing continuity editor building a structured Knowledge Graph of Canon. "
        "Extract ONLY facts explicitly stated in the provided canon sources. Always include exact source citations. "
        "Respond strictly with valid JSON matching this schema:\n"
        "{\n"
        '  "series_title": "Title inferred from sources",\n'
        '  "entities": [{"id": "e1", "name": "Entity name", "type": "character|object|org|concept", "traits": ["eye color", "role", "status"], "source_file": "book1.txt", "citation": "Exact short quote"}],\n'
        '  "timelines": [{"event": "What happened", "when": "Date/year/chapter marker", "source_file": "book1.txt", "citation": "Exact short quote"}],\n'
        '  "locations": [{"name": "Place name", "description": "Key physical traits", "source_file": "book1.txt", "citation": "Exact short quote"}],\n'
        '  "relations": [{"from": "Entity A", "relation": "relation verb", "to": "Entity B", "source_file": "book1.txt", "citation": "Exact short quote"}]\n'
        "}"
    )

    llm_res = chat_json(system_prompt=sys_prompt, user_prompt=full_input, user_cfg=llm_config, timeout=50)
    data = llm_res["data"]

    return {
        "id": f"canon-{sha256_text(full_input)[:8]}",
        "series_title": str(data.get("series_title") or "Series Canon").strip(),
        "created_at": now_iso(),
        "model": llm_res["model"],
        "telemetry": llm_res.get("telemetry"),
        "sources": extracted_docs,
        "entities": data.get("entities") or [],
        "timelines": data.get("timelines") or [],
        "locations": data.get("locations") or [],
        "relations": data.get("relations") or [],
        "counts": {
            "entities": len(data.get("entities") or []),
            "timelines": len(data.get("timelines") or []),
            "locations": len(data.get("locations") or []),
            "relations": len(data.get("relations") or []),
        },
    }


def check_draft_continuity(
    *,
    canon_graph: Dict[str, Any],
    draft_filename: str = "draft_chapter.txt",
    draft_text: str = "",
    draft_base64: str = "",
    llm_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Compare a new draft chapter against the Canon Knowledge Graph and cite exact contradictions."""
    if not isinstance(canon_graph, dict) or not (canon_graph.get("entities") or canon_graph.get("timelines") or canon_graph.get("locations")):
        raise ValueError("Build a Canon Knowledge Graph first before checking a draft chapter.")

    ex = extract_raw_text(
        filename=draft_filename,
        content_text=draft_text,
        content_base64=draft_base64,
    )
    if not ex["text"]:
        raise ValueError(f"No extractable text found in {draft_filename}.")

    canon_compact = {
        "entities": canon_graph.get("entities", [])[:40],
        "timelines": canon_graph.get("timelines", [])[:30],
        "locations": canon_graph.get("locations", [])[:25],
        "relations": canon_graph.get("relations", [])[:35],
    }

    sys_prompt = (
        "You are a strict continuity checker comparing a NEW DRAFT CHAPTER against an established CANON KNOWLEDGE GRAPH. "
        "Flag ONLY genuine contradictions (physical trait change, timeline paradox, impossible location, dead/missing character appearing alive, broken relationship). "
        "Every contradiction MUST cite the exact canon source_file and citation quote. If there are no contradictions, return an empty list. "
        "Respond strictly with valid JSON:\n"
        "{\n"
        '  "contradictions": [\n'
        '    {"severity": "critical|major|minor", "category": "trait|timeline|location|status|relation", "entity": "Name", "draft_excerpt": "Quote from draft", "canon_source_file": "book1.txt", "canon_citation": "Exact canon quote", "explanation": "Why this contradicts canon"}\n'
        "  ]\n"
        "}"
    )

    import json as _json
    user_payload = f"CANON GRAPH:\n{_json.dumps(canon_compact, ensure_ascii=False)}\n\nNEW DRAFT ({draft_filename}):\n{ex['text'][:5500]}"
    llm_res = chat_json(system_prompt=sys_prompt, user_prompt=user_payload, user_cfg=llm_config, timeout=50)
    contradictions = llm_res["data"].get("contradictions") or []

    return {
        "canon_id": canon_graph.get("id"),
        "draft": {"filename": draft_filename, "format": ex["format"], "fingerprint": sha256_text(ex["text"])},
        "model": llm_res["model"],
        "telemetry": llm_res.get("telemetry"),
        "contradictions": contradictions,
        "count": len(contradictions),
        "verdict": "pass" if len(contradictions) == 0 else "contradictions_found",
    }
