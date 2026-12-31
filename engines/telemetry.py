"""Measured telemetry ledger for AI Content Studio (pure counts, zero invented savings).

Note: stored in memory per serverless instance. Back with Postgres/Redis for durable multi-instance totals.
"""

from __future__ import annotations

from typing import Any, Dict, List

_EVENTS: List[Dict[str, Any]] = []


def record_llm_telemetry(engine: str, telemetry: Dict[str, Any] | None) -> None:
    if not telemetry:
        return
    _EVENTS.append({
        "engine": engine,
        "model": telemetry.get("model"),
        "latency_ms": telemetry.get("latency_ms") or 0,
        "prompt_tokens": telemetry.get("prompt_tokens") or 0,
        "completion_tokens": telemetry.get("completion_tokens") or 0,
        "total_tokens": telemetry.get("total_tokens") or 0,
    })
    if len(_EVENTS) > 500:
        del _EVENTS[:-500]


def get_telemetry_summary() -> Dict[str, Any]:
    calls = len(_EVENTS)
    total_prompt = sum(e["prompt_tokens"] for e in _EVENTS)
    total_comp = sum(e["completion_tokens"] for e in _EVENTS)
    total_tok = sum(e["total_tokens"] for e in _EVENTS)
    avg_lat = round(sum(e["latency_ms"] for e in _EVENTS) / calls) if calls else 0
    by_engine: Dict[str, int] = {}
    for e in _EVENTS:
        by_engine[e["engine"]] = by_engine.get(e["engine"], 0) + 1
    return {
        "llm_calls": calls,
        "prompt_tokens": total_prompt,
        "completion_tokens": total_comp,
        "total_tokens": total_tok,
        "avg_latency_ms": avg_lat,
        "by_engine": by_engine,
        "storage_note": "In-memory per serverless instance (connect Postgres for durable billing/ROI totals).",
    }
