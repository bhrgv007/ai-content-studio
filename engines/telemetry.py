"""Measured telemetry ledger for AI Content Studio (pure counts, zero invented savings).

Note: stored in memory per serverless instance. Back with Postgres/Redis for durable multi-instance totals.
"""

from __future__ import annotations

import threading
from typing import Any, Dict, List

_LOCK = threading.Lock()
_MAX_EVENTS = 500
_EVENTS: List[Dict[str, Any]] = []


def record_llm_telemetry(engine: str, telemetry: Dict[str, Any] | None) -> None:
    if not telemetry:
        return
    entry = {
        "engine": str(engine or "unknown")[:40],
        "model": str(telemetry.get("model") or "")[:120],
        "latency_ms": max(0, int(telemetry.get("latency_ms") or 0)),
        "prompt_tokens": max(0, int(telemetry.get("prompt_tokens") or 0)),
        "completion_tokens": max(0, int(telemetry.get("completion_tokens") or 0)),
        "total_tokens": max(0, int(telemetry.get("total_tokens") or 0)),
    }
    with _LOCK:
        _EVENTS.append(entry)
        if len(_EVENTS) > _MAX_EVENTS:
            del _EVENTS[:-_MAX_EVENTS]


def get_telemetry_summary() -> Dict[str, Any]:
    with _LOCK:
        snapshot = list(_EVENTS)
    calls = len(snapshot)
    total_prompt = sum(e["prompt_tokens"] for e in snapshot)
    total_comp = sum(e["completion_tokens"] for e in snapshot)
    total_tok = sum(e["total_tokens"] for e in snapshot)
    avg_lat = round(sum(e["latency_ms"] for e in snapshot) / calls) if calls else 0
    by_engine: Dict[str, int] = {}
    for e in snapshot:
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
