"""Multi-Content-Type Batch Processing Pipeline.

Accepts a heterogeneous batch of files (PDF, EPUB, DOCX, PPTX, SVG, PNG/JPG/WebP,
HTML, XML, MD, TXT, JSON, CSV, RST, LaTeX, RTF), auto-detects each file's type,
routes it to the appropriate specialist engine, and returns a unified manifest.
"""

from __future__ import annotations

from typing import Any, Dict, List

from .core import extract_raw_text, now_iso, parse_text_to_book_model, sha256_text
from .image_bank_engine import strip_svg_to_iab_bundle
from .qa_engine import audit_web_content_qa

MAX_BATCH_FILES = 20

_RASTER_EXTS = {"png", "jpg", "jpeg", "webp"}
_VECTOR_EXTS = {"svg"}
_MARKUP_EXTS = {"html", "htm", "xml"}


def _ext(filename: str) -> str:
    return (filename.rsplit(".", 1)[-1] if "." in filename else "txt").lower()


def process_multi_content_batch(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Process up to 20 mixed-type files in a single unified batch pass."""
    if not isinstance(items, list) or not items:
        raise ValueError("Provide a non-empty 'files' array.")
    if len(items) > MAX_BATCH_FILES:
        raise ValueError(f"Batch exceeds max limit of {MAX_BATCH_FILES} files.")

    results: List[Dict[str, Any]] = []
    succeeded = 0
    failed = 0
    total_blocks = 0
    total_images = 0
    engines_used: Dict[str, int] = {}

    for idx, item in enumerate(items, start=1):
        fname = str(item.get("filename") or f"item_{idx}.txt")
        ext = _ext(fname)
        ctext = str(item.get("content_text") or "")
        cb64 = str(item.get("content_base64") or "")

        try:
            if ext in _VECTOR_EXTS:
                import base64 as _b64
                svg_str = ctext
                if not svg_str and cb64:
                    raw_b = cb64.split(",", 1)[1] if cb64.startswith("data:") and "," in cb64 else cb64
                    svg_str = _b64.b64decode(raw_b).decode("utf-8", errors="ignore")
                bundle = strip_svg_to_iab_bundle(svg_str, asset_id=fname.rsplit(".", 1)[0])
                passed_q = sum(1 for c in bundle["qa_gates"]["checks"] if c["ok"])
                total_q = len(bundle["qa_gates"]["checks"])
                eng = "imagebank-vector"
                engines_used[eng] = engines_used.get(eng, 0) + 1
                succeeded += 1
                results.append({
                    "filename": fname,
                    "content_type": "SVG_DIAGRAM",
                    "routed_engine": eng,
                    "open_page": "/imagebank.html",
                    "status": "ok",
                    "fingerprint": bundle["fingerprint"],
                    "metrics": {
                        "labels": len(bundle["annotations"]),
                        "qa_gates": f"{passed_q}/{total_q}",
                        "collision_percent": bundle["state"]["metrics"]["box_collision_rate_percent"],
                    },
                })
            elif ext in _RASTER_EXTS:
                eng = "imagebank-raster"
                engines_used[eng] = engines_used.get(eng, 0) + 1
                succeeded += 1
                total_images += 1
                results.append({
                    "filename": fname,
                    "content_type": f"RASTER_{ext.upper()}",
                    "routed_engine": eng,
                    "open_page": "/imagebank.html",
                    "status": "ready_for_ocr",
                    "fingerprint": sha256_text(cb64[:512] or fname),
                    "metrics": {"next_step": "Run LeaderNet ONNX / AI Clean in Image Bank"},
                })
            else:
                ex = extract_raw_text(filename=fname, content_text=ctext, content_base64=cb64)
                if not ex["text"] and ext not in _MARKUP_EXTS:
                    raise ValueError(f"No extractable text found in {fname}.")
                book = parse_text_to_book_model(
                    text=ex["text"] or ctext or fname,
                    title=fname.rsplit(".", 1)[0].replace("-", " ").replace("_", " ").title(),
                    filename=fname,
                    source_format=ex["format"],
                )
                n_blocks = len(book["blocks"])
                n_imgs = len(ex.get("media") or [])
                total_blocks += n_blocks
                total_images += n_imgs
                metrics: Dict[str, Any] = {
                    "blocks": n_blocks,
                    "orientation": ex.get("orientation", "auto"),
                    "images_extracted": n_imgs,
                }
                if ext in _MARKUP_EXTS:
                    qa = audit_web_content_qa(ctext or ex["text"])
                    metrics["qa_health"] = qa["health_score"]
                    metrics["qa_issues"] = qa["count"]
                    eng = "qa+conversion"
                    open_page = "/qa.html"
                elif ext == "docx":
                    eng = "jats+conversion"
                    open_page = "/jats.html"
                else:
                    eng = "conversion"
                    open_page = "/convert.html"
                engines_used[eng] = engines_used.get(eng, 0) + 1
                succeeded += 1
                results.append({
                    "filename": fname,
                    "content_type": f"DOC_{ext.upper()}",
                    "routed_engine": eng,
                    "open_page": open_page,
                    "status": "ok",
                    "fingerprint": book["fingerprint"],
                    "metrics": metrics,
                })
        except Exception as exc:
            failed += 1
            results.append({
                "filename": fname,
                "content_type": f"UNKNOWN_{ext.upper()}",
                "routed_engine": "none",
                "open_page": "/",
                "status": "error",
                "error": str(exc),
                "metrics": {},
            })

    return {
        "processed_at": now_iso(),
        "total_files": len(items),
        "succeeded": succeeded,
        "failed": failed,
        "total_blocks": total_blocks,
        "total_images_extracted": total_images,
        "engines_used": engines_used,
        "results": results,
    }
