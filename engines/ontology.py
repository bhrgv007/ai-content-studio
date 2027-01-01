"""Read-only anatomical ontology lookup powered by Uberon SQLite (CC BY 3.0).

Pure Python 3 stdlib (sqlite3) — zero external dependencies, 4.47 MB DB.
Maps diagram labels to exact UBERON, FMA, MeSH, and SNOMED CT identifiers.
"""

from __future__ import annotations

import re
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Dict, Optional

_DB_PATH = Path(__file__).resolve().parent / "ontology.sqlite"


def _norm(s: str) -> str:
    return re.sub(r"[^\w]+", " ", (s or "").lower()).strip()


@lru_cache(maxsize=4096)
def lookup_ontology(label: str) -> Optional[Dict[str, str]]:
    """Exact ontology match only (a wrong ontology ID is worse than none)."""
    if not _DB_PATH.is_file():
        return None
    cleaned = _norm(re.sub(r"\(.*?\)", "", label or ""))
    if not cleaned:
        return None
    forms = [cleaned]
    if cleaned.endswith("s") and len(cleaned) > 4:
        forms.append(cleaned[:-1])
    forms.append(f"{cleaned} of heart")

    conn = sqlite3.connect(f"file:{_DB_PATH}?mode=ro", uri=True)
    try:
        for form in forms:
            rows = conn.execute(
                "SELECT id, name, fma, mesh, snomed FROM term WHERE key=? ORDER BY rank LIMIT 1",
                (form,),
            ).fetchall()
            if rows:
                uid, name, fma, mesh, sct = rows[0]
                out: Dict[str, str] = {"uberon": uid, "name": name}
                if fma:
                    out["fma"] = fma
                if mesh:
                    out["mesh"] = mesh
                if sct:
                    out["snomed"] = f"SCTID:{sct}"
                return out
    finally:
        conn.close()
    return None
