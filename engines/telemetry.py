"""Measured telemetry ledger for AI Content Studio (pure counts, zero invented savings).

Note: stored in memory per serverless instance. Back with Postgres/Redis for durable multi-instance totals.
"""

from __future__ import annotations

from typing import Any, Dict, List

from .storage import list_get_json, list_push_capped, storage_mode

_TELEMETRY_KEY = "studio:telemetry:events"
_MAX_EVENTS = 500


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
    list_push_capped(_TELEMETRY_KEY, entry, max_len=_MAX_EVENTS)


def get_telemetry_summary() -> Dict[str, Any]:
    snapshot = list_get_json(_TELEMETRY_KEY, limit=_MAX_EVENTS)
    calls = len(snapshot)
    total_prompt = sum(int(e.get("prompt_tokens") or 0) for e in snapshot)
    total_comp = sum(int(e.get("completion_tokens") or 0) for e in snapshot)
    total_tok = sum(int(e.get("total_tokens") or 0) for e in snapshot)
    avg_lat = round(sum(int(e.get("latency_ms") or 0) for e in snapshot) / calls) if calls else 0
    by_engine: Dict[str, int] = {}
    for e in snapshot:
        eng = str(e.get("engine") or "unknown")
        by_engine[eng] = by_engine.get(eng, 0) + 1
    mode = storage_mode()
    return {
        "llm_calls": calls,
        "prompt_tokens": total_prompt,
        "completion_tokens": total_comp,
        "total_tokens": total_tok,
        "avg_latency_ms": avg_lat,
        "by_engine": by_engine,
        "storage_mode": mode,
        "storage_note": (
            "Persisted via Upstash Redis REST." if mode == "upstash-redis"
            else "In-memory per serverless instance (set UPSTASH_REDIS_REST_URL/TOKEN for durable persistence)."
        ),
    }
