"""Optional Bearer-token Auth & RBAC adapter for AI Content Studio.

By default, auth is disabled so the public demo works frictionlessly.
Enable enforcement in production/enterprise deployments via env vars:
  STUDIO_AUTH_REQUIRED=true
  STUDIO_API_TOKENS="tok_admin:admin:default,tok_editor:editor:default,tok_viewer:viewer:default"
"""

from __future__ import annotations

import hmac
import os
from typing import Any, Dict, Optional

ROLE_RANK = {"viewer": 1, "editor": 2, "admin": 3}


def auth_required() -> bool:
    return os.environ.get("STUDIO_AUTH_REQUIRED", "").strip().lower() in ("1", "true", "yes", "on")


def _configured_tokens() -> list[tuple[str, str, str]]:
    raw = os.environ.get("STUDIO_API_TOKENS", "").strip()
    out: list[tuple[str, str, str]] = []
    for entry in raw.split(","):
        parts = [p.strip() for p in entry.split(":")]
        if not parts or not parts[0]:
            continue
        tok = parts[0]
        role = parts[1].lower() if len(parts) > 1 and parts[1].lower() in ROLE_RANK else "viewer"
        workspace = parts[2] if len(parts) > 2 and parts[2] else "default"
        out.append((tok, role, workspace))
    return out


def authenticate_header(auth_header: Optional[str]) -> Dict[str, Any]:
    """Authenticate an Authorization: Bearer <token> header.

    Returns {"authenticated": bool, "role": str, "workspace": str, "mode": str}.
    """
    if not auth_required():
        return {"authenticated": True, "role": "admin", "workspace": "default", "mode": "open-demo"}
    header = (auth_header or "").strip()
    if not header.lower().startswith("bearer "):
        return {"authenticated": False, "role": "none", "workspace": "", "mode": "enforced"}
    supplied = header[7:].strip()
    if not supplied:
        return {"authenticated": False, "role": "none", "workspace": "", "mode": "enforced"}
    for tok, role, workspace in _configured_tokens():
        if hmac.compare_digest(supplied, tok):
            return {"authenticated": True, "role": role, "workspace": workspace, "mode": "enforced"}
    return {"authenticated": False, "role": "none", "workspace": "", "mode": "enforced"}


def has_role(identity: Dict[str, Any], required_role: str) -> bool:
    if not identity.get("authenticated"):
        return False
    return ROLE_RANK.get(str(identity.get("role", "")), 0) >= ROLE_RANK.get(required_role, 99)


def auth_status() -> Dict[str, Any]:
    return {
        "required": auth_required(),
        "mode": "bearer-rbac" if auth_required() else "open-demo",
        "configured_tokens": len(_configured_tokens()),
    }
