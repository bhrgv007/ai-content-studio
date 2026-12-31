"""Shared core for AI Content Studio: dynamic Book Model, parser, fingerprinting, defects, activity log."""

from __future__ import annotations

import base64
import difflib
import hashlib
import html
import io
import math
import re
import time
import uuid
import zipfile
import zlib
from collections import Counter
from typing import Any, Dict, List, Optional


def sha256_text(text: str) -> str:
    """Compute a short deterministic fingerprint for content."""
    normalized = " ".join((text or "").split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def compute_word_diff(source_text: str, output_text: str, max_items: int = 12) -> Dict[str, Any]:
    """Compute deterministic word-level diff and similarity ratio using SequenceMatcher."""
    src_words = (source_text or "").split()
    out_words = (output_text or "").split()
    matcher = difflib.SequenceMatcher(None, src_words, out_words)
    ratio = round(matcher.ratio() * 100.0, 1)
    removed: List[str] = []
    added: List[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            removed.append(" ".join(src_words[i1:i2]))
        if tag in ("replace", "insert"):
            added.append(" ".join(out_words[j1:j2]))
    return {
        "similarity_percent": ratio,
        "removed_snippets": [r for r in removed if r][:max_items],
        "added_snippets": [a for a in added if a][:max_items],
    }


def compute_idf_weights(blocks: List[Dict[str, Any]]) -> Dict[str, float]:
    """Compute smoothed IDF weights across book blocks so rare domain terms outrank common words."""
    n = max(1, len(blocks))
    df: Counter[str] = Counter()
    for b in blocks:
        toks = set(re.findall(r"[a-z0-9]{3,}", (b.get("text") or "").lower()))
        for t in toks:
            df[t] += 1
    return {t: math.log((n + 1) / (c + 1)) + 1.0 for t, c in df.items()}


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


def strip_markup(raw: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", " ", raw, flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "\n", text)
    text = html.unescape(text)
    lines = [" ".join(ln.split()) for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def extract_text_from_epub_bytes(data: bytes) -> str:
    chunks: List[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = [n for n in sorted(zf.namelist()) if n.lower().endswith((".xhtml", ".html", ".htm"))]
        for name in names[:40]:
            try:
                raw = zf.read(name).decode("utf-8", errors="ignore")
                cleaned = strip_markup(raw)
                if len(cleaned) > 20:
                    chunks.append(cleaned)
            except Exception:
                continue
    return "\n\n".join(chunks)


def extract_text_from_pdf_bytes(data: bytes) -> str:
    """Lightweight pure-Python PDF text extractor (FlateDecode + Tj/TJ string operators)."""
    texts: List[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, flags=re.S):
        stream = match.group(1)
        try:
            decoded = zlib.decompress(stream)
        except Exception:
            decoded = stream
        for lit in re.finditer(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", decoded):
            chunk = lit.group(1)
            try:
                s = chunk.decode("latin-1", errors="ignore")
            except Exception:
                continue
            s = re.sub(r"\\([()\\])", r"\1", s)
            s = " ".join(s.split())
            if len(s) >= 2 and any(c.isalpha() for c in s):
                texts.append(s)
    return " ".join(" ".join(texts).split())


def extract_text_from_docx_bytes(data: bytes) -> str:
    """Extract ordered paragraphs from a .docx manuscript (pure Python zip + word/document.xml)."""
    paragraphs: List[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        if "word/document.xml" not in zf.namelist():
            return ""
        raw = zf.read("word/document.xml").decode("utf-8", errors="ignore")
        for p_match in re.finditer(r"<w:p\b[^>]*>([\s\S]*?)</w:p>", raw):
            runs = [html.unescape(t) for t in re.findall(r"<w:t[^>]*>([\s\S]*?)</w:t>", p_match.group(1))]
            line = " ".join("".join(runs).split()).strip()
            if line:
                paragraphs.append(line)
    return "\n\n".join(paragraphs)


def extract_text_from_pptx_bytes(data: bytes) -> str:
    """Extract ordered slide text from a .pptx deck (pure Python zip + XML <a:t> runs)."""
    slides: List[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        slide_names = [n for n in zf.namelist() if re.match(r"^ppt/slides/slide\d+\.xml$", n)]
        slide_names.sort(key=lambda n: int(re.findall(r"slide(\d+)\.xml", n)[0]))
        for idx, name in enumerate(slide_names, start=1):
            try:
                raw = zf.read(name).decode("utf-8", errors="ignore")
                runs = [html.unescape(m).strip() for m in re.findall(r"<a:t[^>]*>([\s\S]*?)</a:t>", raw)]
                runs = [r for r in runs if r]
                if runs:
                    slides.append(f"Slide {idx}: " + " ".join(runs))
            except Exception:
                continue
    return "\n\n".join(slides)


def extract_raw_text(
    *,
    filename: str = "document.txt",
    content_text: str = "",
    content_base64: str = "",
) -> Dict[str, Any]:
    """Extract readable text from TXT, MD, HTML, XML, EPUB, PPTX, or PDF."""
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "txt").lower()
    raw_bytes = b""
    if content_base64:
        b64 = content_base64.split(",", 1)[1] if content_base64.startswith("data:") and "," in content_base64 else content_base64
        try:
            raw_bytes = base64.b64decode(b64)
        except Exception:
            raw_bytes = b""

    if ext == "epub" and raw_bytes:
        text = extract_text_from_epub_bytes(raw_bytes)
        method = "epub-zip-xhtml"
    elif ext == "docx" and raw_bytes:
        text = extract_text_from_docx_bytes(raw_bytes)
        method = "docx-zip-xml"
    elif ext == "pptx" and raw_bytes:
        text = extract_text_from_pptx_bytes(raw_bytes)
        method = "pptx-zip-slides"
    elif ext == "pdf" and raw_bytes:
        text = extract_text_from_pdf_bytes(raw_bytes)
        method = "pdf-flatedecode-text"
    elif ext == "json":
        import json as _json
        raw = raw_bytes.decode("utf-8", errors="ignore") if raw_bytes else content_text
        try:
            obj = _json.loads(raw)
            if isinstance(obj, dict) and isinstance(obj.get("blocks"), list):
                text = "\n\n".join(str(b.get("text", "")) for b in obj["blocks"] if b.get("text"))
            else:
                text = _json.dumps(obj, ensure_ascii=False, indent=2)
        except Exception:
            text = raw
        method = "json-parse"
    elif ext == "csv":
        import csv as _csv
        raw = raw_bytes.decode("utf-8", errors="ignore") if raw_bytes else content_text
        rows = list(_csv.reader(io.StringIO(raw)))
        text = "\n".join(" | ".join(r) for r in rows if any(c.strip() for c in r))
        method = "csv-rows"
    elif ext in ("tex", "latex"):
        raw = raw_bytes.decode("utf-8", errors="ignore") if raw_bytes else content_text
        cleaned = re.sub(r"%.*", " ", raw)
        cleaned = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", cleaned)
        cleaned = cleaned.replace("{", " ").replace("}", " ")
        text = "\n".join(" ".join(ln.split()) for ln in cleaned.splitlines() if ln.strip())
        method = "latex-strip"
    elif ext == "rst":
        raw = raw_bytes.decode("utf-8", errors="ignore") if raw_bytes else content_text
        cleaned = re.sub(r"^[=\-~^\"`#*+]{3,}\s*$", "", raw, flags=re.M)
        text = "\n".join(ln.strip() for ln in cleaned.splitlines() if ln.strip())
        method = "rst-strip"
    elif ext == "rtf":
        raw = raw_bytes.decode("latin-1", errors="ignore") if raw_bytes else content_text
        cleaned = re.sub(r"\\[a-z]+\d*\s?|[{}\\]", " ", raw)
        text = " ".join(cleaned.split())
        method = "rtf-strip"
    elif ext in ("html", "htm", "xml"):
        raw = raw_bytes.decode("utf-8", errors="ignore") if raw_bytes else content_text
        text = strip_markup(raw)
        method = f"{ext}-markup-strip"
    else:
        text = content_text or (raw_bytes.decode("utf-8", errors="ignore") if raw_bytes else "")
        method = f"{ext}-direct"

    text = text.strip()
    return {
        "filename": filename,
        "format": ext.upper(),
        "extraction_method": method,
        "char_count": len(text),
        "text": text,
    }


def parse_text_to_book_model(
    *,
    text: str,
    title: str = "Uploaded Document",
    filename: str = "document.txt",
    language: str = "en",
    source_format: str = "TXT",
) -> Dict[str, Any]:
    """Parse any plain/markdown text into a structured, fingerprinted shared Book Model."""
    raw_lines = [ln.strip() for ln in (text or "").splitlines()]
    blocks: List[Dict[str, Any]] = []
    para_buf: List[str] = []
    page = 1
    p_idx = 0
    h_idx = 0

    def flush_para() -> None:
        nonlocal p_idx, page
        if not para_buf:
            return
        body = " ".join(para_buf).strip()
        para_buf.clear()
        if not body:
            return
        p_idx += 1
        blocks.append({"id": f"p-{p_idx}", "type": "paragraph", "page": page, "text": body})
        if p_idx % 4 == 0:
            page += 1

    for ln in raw_lines:
        if not ln:
            flush_para()
            continue
        md_h = re.match(r"^(#{1,4})\s+(.+)$", ln)
        if md_h:
            flush_para()
            h_idx += 1
            blocks.append(
                {
                    "id": f"h-{h_idx}",
                    "type": "heading",
                    "level": len(md_h.group(1)),
                    "page": page,
                    "text": md_h.group(2).strip(),
                }
            )
        elif re.match(r"^(?:figure|fig\.)\s+\d+", ln, flags=re.I):
            flush_para()
            blocks.append(
                {
                    "id": f"fig-{len(blocks) + 1}",
                    "type": "figure",
                    "page": page,
                    "figure_id": f"fig-{len(blocks) + 1}",
                    "caption": ln,
                    "alt_text": ln,
                    "labels_count": 0,
                    "text": ln,
                }
            )
        elif ln.startswith("|") and ln.endswith("|"):
            # Parse simple Markdown pipe table rows into a structured table block
            cells = [c.strip() for c in ln.strip("|").split("|")]
            if all(re.match(r"^:?-{2,}:?$", c) for c in cells if c):
                continue
            flush_para()
            if blocks and blocks[-1]["type"] == "table" and blocks[-1].get("_open_md_table"):
                blocks[-1]["rows"].append(cells)
                blocks[-1]["text"] += " | " + " ".join(cells)
            else:
                blocks.append({
                    "id": f"tbl-{len(blocks) + 1}",
                    "type": "table",
                    "page": page,
                    "keep_together": True,
                    "caption": f"Table {len(blocks) + 1}",
                    "headers": cells,
                    "rows": [],
                    "text": " ".join(cells),
                    "_open_md_table": True,
                })
        else:
            if blocks and blocks[-1].get("_open_md_table"):
                blocks[-1].pop("_open_md_table", None)
            para_buf.append(ln)
    flush_para()
    for b in blocks:
        b.pop("_open_md_table", None)

    if not blocks and text.strip():
        blocks.append({"id": "p-1", "type": "paragraph", "page": 1, "text": text.strip()})

    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:32] or "doc"
    book = {
        "id": f"{slug}-{sha256_text(text)[:6]}",
        "title": title,
        "chapter": filename,
        "license": "User-supplied content",
        "language": language,
        "source_format": source_format,
        "locked": True,
        "blocks": blocks,
    }
    return compute_book_fingerprint(book)


# Openly authored, self-contained demo textbook chapter (no client/copyrighted material).
SAMPLE_BOOK: Dict[str, Any] = {
    "id": "anatomy-ch09",
    "title": "Human Anatomy: Open Demo Edition",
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
