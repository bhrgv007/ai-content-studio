"""Shared core for AI Content Studio: Book Model, fingerprinting, defects, approvals, activity log."""

from __future__ import annotations

import hashlib
import time
import uuid
from typing import Any, Dict, List, Optional


def sha256_text(text: str) -> str:
    """Compute a short deterministic fingerprint for content."""
    normalized = " ".join((text or "").split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def make_defect(
    *,
    engine: str,
    check: str,
    severity: str,
    found_by: str,
    message: str,
    evidence: Dict[str, Any],
    origin: str = "differs-from-source",
    send_to: Optional[str] = None,
    proposed_fix: Optional[str] = None,
    attempt: int = 1,
    status: str = "open",
    defect_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a defect record following the shared contract.

    Rule: Evidence or nothing. Never a silent pass.
    """
    if not evidence:
        raise ValueError(f"Defect {check} rejected: evidence is required.")
    if severity not in ("critical", "major", "minor"):
        raise ValueError(f"Invalid severity: {severity}")
    if status not in ("open", "resolved", "fixed", "needs_human", "uncertain", "not_checked"):
        raise ValueError(f"Invalid status: {status}")

    fp = sha256_text(f"{engine}|{check}|{evidence}|{message}")
    return {
        "id": defect_id or f"D-{uuid.uuid4().hex[:6].upper()}",
        "engine": engine,
        "check": check,
        "origin": origin,
        "severity": severity,
        "found_by": found_by,
        "message": message,
        "evidence": evidence,
        "send_to": send_to or f"{engine}-engine",
        "proposed_fix": proposed_fix,
        "attempt": attempt,
        "max_attempts": 3,
        "status": status,
        "fingerprint": fp,
    }


def make_activity(actor: str, engine: str, action: str, detail: str, scope: str = "book") -> Dict[str, Any]:
    return {
        "id": f"A-{uuid.uuid4().hex[:6].upper()}",
        "ts": now_iso(),
        "actor": actor,
        "engine": engine,
        "action": action,
        "detail": detail,
        "scope": scope,
    }


# Openly authored, self-contained demo textbook chapter (no client/copyrighted material).
SAMPLE_BOOK: Dict[str, Any] = {
    "id": "anatomy-ch09",
    "title": "Human Anatomy — Open Demo Edition",
    "chapter": "Chapter 9 · The Human Heart & Great Vessels",
    "license": "CC BY 4.0 (self-authored demo content)",
    "language": "en",
    "source_format": "PDF",
    "locked": True,
    "blocks": [
        {
            "id": "h-9-0",
            "type": "heading",
            "level": 1,
            "page": 211,
            "text": "Chapter 9: The Human Heart and Great Vessels",
        },
        {
            "id": "p-9-1",
            "type": "paragraph",
            "page": 211,
            "text": (
                "The human heart is a muscular four-chambered pump located in the middle mediastinum. "
                "It drives blood through two continuous circuits: the pulmonary circuit to the lungs "
                "and the systemic circuit to the rest of the body."
            ),
        },
        {
            "id": "h-9-1",
            "type": "heading",
            "level": 2,
            "page": 211,
            "text": "9.1 Chambers and Great Vessels",
        },
        {
            "id": "p-9-2",
            "type": "paragraph",
            "page": 211,
            "text": (
                "Deoxygenated blood returns from the upper body through the superior vena cava "
                "and enters the right atrium. From the right atrium, blood passes into the right "
                "ventricle, which pumps it via the pulmonary trunk to the lungs for gas exchange."
            ),
        },
        {
            "id": "p-9-3",
            "type": "paragraph",
            "page": 212,
            "text": (
                "Oxygen-rich blood returns from the lungs to the left atrium, moves through the "
                "mitral valve into the thick-walled left ventricle, and is ejected into the aorta "
                "for systemic distribution."
            ),
        },
        {
            "id": "fig-9-1",
            "type": "figure",
            "page": 212,
            "figure_id": "fig-9-1",
            "caption": "Figure 9.1 Anterior view of the human heart showing chambers, mitral valve, and great vessels.",
            "alt_text": "Diagram of the human heart with labels for aorta, superior vena cava, right atrium, left atrium, right ventricle, left ventricle, pulmonary trunk, and mitral valve.",
            "labels_count": 8,
            "text": "Figure 9.1 Anterior view of the human heart showing chambers, mitral valve, and great vessels.",
        },
        {
            "id": "h-9-2",
            "type": "heading",
            "level": 2,
            "page": 212,
            "text": "9.2 One-Way Flow and Heart Valves",
        },
        {
            "id": "p-9-4",
            "type": "paragraph",
            "page": 212,
            "text": (
                "Blood flows in only one direction through the heart because four valves open when "
                "upstream pressure rises and snap shut when downstream pressure exceeds it. The "
                "mitral valve (bicuspid valve) sits between the left atrium and left ventricle and "
                "prevents backflow into the left atrium during ventricular contraction."
            ),
        },
        {
            "id": "tbl-9-1",
            "type": "table",
            "page": 213,
            "keep_together": True,
            "caption": "Table 9.1 Summary of heart chambers, typical wall thickness, and primary vessel.",
            "headers": ["Chamber", "Wall thickness (mm)", "Primary vessel", "Oxygen level"],
            "rows": [
                ["Right atrium", "2", "Superior vena cava", "Deoxygenated"],
                ["Right ventricle", "4", "Pulmonary trunk", "Deoxygenated"],
                ["Left atrium", "2", "Pulmonary veins", "Oxygenated"],
                ["Left ventricle", "12", "Aorta", "Oxygenated"],
            ],
            "text": (
                "Right atrium 2 Superior vena cava Deoxygenated | "
                "Right ventricle 4 Pulmonary trunk Deoxygenated | "
                "Left atrium 2 Pulmonary veins Oxygenated | "
                "Left ventricle 12 Aorta Oxygenated"
            ),
        },
        {
            "id": "p-9-5",
            "type": "paragraph",
            "page": 213,
            "text": (
                "The left ventricle wall is approximately 12 mm thick — three times thicker than "
                "the right ventricle wall (4 mm) — because it must generate enough pressure to pump "
                "blood through the entire systemic circulation."
            ),
        },
        {
            "id": "fn-9-1",
            "type": "footnote",
            "page": 213,
            "text": "Typical adult resting heart rate ranges from 60 to 100 beats per minute.",
        },
    ],
}


def compute_book_fingerprint(book: Dict[str, Any]) -> Dict[str, Any]:
    """Attach deterministic fingerprints to every block and to the full book."""
    enriched_blocks = []
    combined = []
    for block in book["blocks"]:
        bfp = sha256_text(f"{block['type']}|{block.get('level', '')}|{block['text']}")
        b = dict(block)
        b["fingerprint"] = bfp
        enriched_blocks.append(b)
        combined.append(f"{block['id']}:{bfp}")
    root_fp = sha256_text("|".join(combined))
    out = dict(book)
    out["blocks"] = enriched_blocks
    out["fingerprint"] = root_fp
    return out
