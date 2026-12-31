"""Durable state persistence adapter (Upstash Redis REST API with thread-safe in-memory fallback).

Activate durable cross-instance persistence on Vercel by setting:
  UPSTASH_REDIS_REST_URL=https://<your-db>.upstash.io
  UPSTASH_REDIS_REST_TOKEN=<your-token>
"""

from __future__ import annotations

import json
import os
import threading
import urllib.request
from typing import Any, List, Optional

_MEM_LOCK = threading.Lock()
_MEM_LISTS: dict[str, List[str]] = {}
_MEM_SETS: dict[str, set[str]] = {}


def _redis_cfg() -> tuple[str, str]:
    url = os.environ.get("UPSTASH_REDIS_REST_URL", "").strip().rstrip("/")
    tok = os.environ.get("UPSTASH_REDIS_REST_TOKEN", "").strip()
    return url, tok


def storage_mode() -> str:
    url, tok = _redis_cfg()
    return "upstash-redis" if (url and tok) else "in-memory"


def _redis_cmd(*args: Any) -> Optional[Any]:
    url, tok = _redis_cfg()
    if not (url and tok):
        return None
    req = urllib.request.Request(
        url,
        data=json.dumps(list(args)).encode("utf-8"),
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=4) as resp:
            return json.loads(resp.read().decode("utf-8")).get("result")
    except Exception:
        return None


def list_push_capped(key: str, item: dict[str, Any], max_len: int = 200) -> None:
    raw = json.dumps(item, ensure_ascii=False)
    if storage_mode() == "upstash-redis":
        _redis_cmd("LPUSH", key, raw)
        _redis_cmd("LTRIM", key, 0, max_len - 1)
        return
    with _MEM_LOCK:
        buf = _MEM_LISTS.setdefault(key, [])
        buf.insert(0, raw)
        if len(buf) > max_len:
            del buf[max_len:]


def list_get_json(key: str, limit: int = 50) -> List[dict[str, Any]]:
    raws: List[str] = []
    if storage_mode() == "upstash-redis":
        res = _redis_cmd("LRANGE", key, 0, max(0, limit - 1))
        if isinstance(res, list):
            raws = [str(x) for x in res]
    else:
        with _MEM_LOCK:
            raws = list(_MEM_LISTS.get(key, [])[:limit])
    out: List[dict[str, Any]] = []
    for r in raws:
        try:
            obj = json.loads(r)
            if isinstance(obj, dict):
                out.append(obj)
        except Exception:
            continue
    return out


def set_add(key: str, member: str, max_size: int = 1000) -> None:
    if storage_mode() == "upstash-redis":
        _redis_cmd("SADD", key, member)
        return
    with _MEM_LOCK:
        s = _MEM_SETS.setdefault(key, set())
        if len(s) >= max_size and member not in s:
            s.pop()
        s.add(member)


def set_remove(key: str, member: str) -> bool:
    if storage_mode() == "upstash-redis":
        res = _redis_cmd("SREM", key, member)
        return bool(res)
    with _MEM_LOCK:
        s = _MEM_SETS.setdefault(key, set())
        if member in s:
            s.remove(member)
            return True
        return False


def set_members(key: str) -> List[str]:
    if storage_mode() == "upstash-redis":
        res = _redis_cmd("SMEMBERS", key)
        return sorted(str(x) for x in res) if isinstance(res, list) else []
    with _MEM_LOCK:
        return sorted(_MEM_SETS.get(key, set()))
