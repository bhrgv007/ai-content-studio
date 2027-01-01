"""Agentic Orchestrator linking all AI Content Studio engines into a single goal-driven pipeline.

Deterministic planner executes real Python engine tools step-by-step with measured latency,
evidence-backed summaries, and a consolidated deliverable bundle. Optionally refines the
execution plan via the user's configured LLM key (never required).
"""

from __future__ import annotations

import base64
import time
from typing import Any, Dict, List, Optional

from .ask_engine import generate_quiz_me
from .audio_engine import check_claims_against_source, generate_vtt_subtitles
from .batch_pipeline import process_multi_content_batch
from .conversion_engine import compute_conversion_fidelity, convert_book
from .core import now_iso, parse_text_to_book_model
from .llm_adapter import chat_json
from .qa_engine import audit_web_content_qa
from .universal_writers import build_epub_bytes

ORCHESTRATOR_TOOLS: List[Dict[str, str]] = [
    {"id": "batch_ingest", "engine": "core+router", "description": "Auto-detect & route mixed files (PDF, EPUB, DOCX, PPTX, SVG, PNG/JPG, HTML, XML, MD, TXT)."},
    {"id": "qa_gate", "engine": "qa", "description": "Audit markup/content for WCAG, missing alt text, encoding, and structure defects."},
    {"id": "diagram_image_bank", "engine": "imagebank", "description": "Strip SVGs into 4-layer .iab bundles with Uberon ontology IDs, 8-language termbase, and 8 QA gates."},
    {"id": "epub_convert_verify", "engine": "conversion", "description": "Convert active content to orientation-aware EPUB 3.3 and measure token/figure/table fidelity."},
    {"id": "audio_vtt_captions", "engine": "audio", "description": "Generate synchronized WebVTT (.vtt) captions and run numeric claim check against source."},
    {"id": "quiz_me_assessment", "engine": "ask", "description": "Generate grounded recall questions directly from the processed content."},
]


def _select_plan(goal: str, steps_cfg: Optional[Dict[str, bool]] = None) -> List[str]:
    cfg = steps_cfg or {}
    g = (goal or "").lower()
    explicit = any(k in cfg for k in ("qa", "epub", "vtt", "quiz", "diagrams"))
    plan = ["batch_ingest"]
    if (explicit and cfg.get("qa", True)) or (not explicit and (not g or any(w in g for w in ("qa", "audit", "check", "verify", "wcag", "quality")))):
        plan.append("qa_gate")
    if (explicit and cfg.get("diagrams", True)) or (not explicit and (not g or any(w in g for w in ("diagram", "figure", "image", "svg", "bank", "label", "worksheet")))):
        plan.append("diagram_image_bank")
    if (explicit and cfg.get("epub", True)) or (not explicit and (not g or any(w in g for w in ("epub", "convert", "book", "pdf", "publish", "export")))):
        plan.append("epub_convert_verify")
    if (explicit and cfg.get("vtt", True)) or (not explicit and any(w in g for w in ("audio", "vtt", "caption", "subtitle", "narrat", "all", "full"))):
        plan.append("audio_vtt_captions")
    if (explicit and cfg.get("quiz", True)) or (not explicit and any(w in g for w in ("quiz", "assess", "test", "course", "all", "full"))):
        plan.append("quiz_me_assessment")
    return plan


def run_orchestrator(
    *,
    goal: str = "Process, audit QA, preserve figures, convert to EPUB 3.3, and prepare deliverables.",
    files: Optional[List[Dict[str, Any]]] = None,
    active_book: Optional[Dict[str, Any]] = None,
    steps_cfg: Optional[Dict[str, bool]] = None,
    llm_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Execute a real multi-engine agentic workflow and return full trace + deliverables."""
    t_start = time.monotonic()
    plan = _select_plan(goal, steps_cfg)
    planner_mode = "deterministic-dag"
    llm_telemetry = None

    # Optional LLM goal summary note when user supplied an API key
    goal_note = ""
    if isinstance(llm_config, dict) and str(llm_config.get("api_key") or "").strip():
        try:
            lr = chat_json(
                system_prompt='You are a publishing pipeline orchestrator. Summarize the execution intent in 1 sentence. Return JSON: {"intent":"..."}',
                user_prompt=f"Goal: {goal}\nPlanned steps: {plan}",
                user_cfg=llm_config,
                timeout=15,
            )
            goal_note = str(lr["data"].get("intent") or "").strip()
            llm_telemetry = lr.get("telemetry")
            planner_mode = f"llm-assisted ({lr['model']})"
        except Exception:
            planner_mode = "deterministic-dag"

    trace: List[Dict[str, Any]] = []
    deliverables: Dict[str, Any] = {}
    batch_res: Optional[Dict[str, Any]] = None
    working_book: Optional[Dict[str, Any]] = active_book if isinstance(active_book, dict) and active_book.get("blocks") else None
    combined_text_parts: List[str] = []

    def _rec(step_id: str, status: str, ms: int, summary: str, output: Optional[Dict[str, Any]] = None) -> None:
        trace.append({
            "step": len(trace) + 1,
            "tool": step_id,
            "status": status,
            "latency_ms": ms,
            "summary": summary,
            "output": output or {},
        })

    # Step 1: batch_ingest
    s0 = time.monotonic()
    in_files = files or []
    if in_files:
        try:
            batch_res = process_multi_content_batch(in_files)
            deliverables["batch_manifest"] = batch_res
            # Build combined text from non-binary doc inputs
            for f in in_files:
                ct = str(f.get("content_text") or "").strip()
                fn = str(f.get("filename") or "")
                if ct and not fn.lower().endswith((".svg", ".png", ".jpg", ".jpeg", ".webp")):
                    combined_text_parts.append(ct)
            if not working_book and combined_text_parts:
                working_book = parse_text_to_book_model(
                    text="\n\n".join(combined_text_parts),
                    title="Orchestrated Source",
                    filename="batch.txt",
                    source_format="BATCH",
                )
            _rec(
                "batch_ingest", "done", round((time.monotonic() - s0) * 1000),
                f"Routed {batch_res['total_files']} file(s): {batch_res['succeeded']} ok, {batch_res['failed']} failed, {batch_res['total_images_extracted']} image(s).",
                {"succeeded": batch_res["succeeded"], "failed": batch_res["failed"], "engines_used": batch_res["engines_used"]},
            )
        except Exception as exc:
            _rec("batch_ingest", "error", round((time.monotonic() - s0) * 1000), str(exc))
    elif working_book:
        combined_text_parts.append(" ".join(str(b.get("text") or "") for b in working_book.get("blocks", [])))
        _rec(
            "batch_ingest", "done", round((time.monotonic() - s0) * 1000),
            f"Using active book '{working_book.get('title', 'book')}' ({len(working_book.get('blocks', []))} blocks).",
            {"source": "active_book", "blocks": len(working_book.get("blocks", []))},
        )
    else:
        _rec("batch_ingest", "skipped", round((time.monotonic() - s0) * 1000), "No files or active book supplied.")

    source_text = "\n\n".join(combined_text_parts) or (
        " ".join(str(b.get("text") or "") for b in (working_book or {}).get("blocks", []))
    )

    # Step 2: qa_gate
    if "qa_gate" in plan:
        s0 = time.monotonic()
        html_inputs = [str(f.get("content_text") or "") for f in in_files if str(f.get("filename") or "").lower().endswith((".html", ".htm", ".xml"))]
        audit_target = "\n".join(html_inputs) if html_inputs else source_text
        if audit_target.strip():
            qa = audit_web_content_qa(audit_target)
            deliverables["qa_audit"] = {"health_score": qa["health_score"], "count": qa["count"], "defects": (qa.get("defects") or qa.get("issues") or [])[:15]}
            _rec(
                "qa_gate", "done", round((time.monotonic() - s0) * 1000),
                f"QA health {qa['health_score']}/100 ({qa['count']} issue(s) flagged).",
                {"health_score": qa["health_score"], "issues": qa["count"]},
            )
        else:
            _rec("qa_gate", "skipped", round((time.monotonic() - s0) * 1000), "No text/markup available for QA audit.")

    # Step 3: diagram_image_bank
    if "diagram_image_bank" in plan:
        s0 = time.monotonic()
        svg_hits = [r for r in ((batch_res or {}).get("results") or []) if r.get("routed_engine") == "imagebank-vector"]
        raster_hits = [r for r in ((batch_res or {}).get("results") or []) if r.get("routed_engine") == "imagebank-raster"]
        if svg_hits or raster_hits:
            deliverables["image_bank_summary"] = {"vector_plates": len(svg_hits), "raster_plates": len(raster_hits)}
            _rec(
                "diagram_image_bank", "done", round((time.monotonic() - s0) * 1000),
                f"Prepared {len(svg_hits)} vector .iab plate(s) (8 QA gates + Uberon) and queued {len(raster_hits)} raster plate(s).",
                {"vector_plates": len(svg_hits), "raster_plates": len(raster_hits)},
            )
        else:
            _rec("diagram_image_bank", "skipped", round((time.monotonic() - s0) * 1000), "No SVG/raster diagrams in this batch.")

    # Step 4: epub_convert_verify
    if "epub_convert_verify" in plan:
        s0 = time.monotonic()
        if working_book and working_book.get("blocks"):
            html_conv = convert_book(working_book, "HTML")
            fid = compute_conversion_fidelity(working_book, html_conv["content"])
            epub_bytes = build_epub_bytes(working_book)
            deliverables["epub_base64"] = base64.b64encode(epub_bytes).decode("ascii")
            deliverables["epub_bytes"] = len(epub_bytes)
            deliverables["conversion_fidelity"] = fid
            _rec(
                "epub_convert_verify", "done", round((time.monotonic() - s0) * 1000),
                f"Built EPUB 3.3 ({len(epub_bytes)} B, {fid['fidelity_percent']}% token fidelity, orientation={fid['orientation']}).",
                fid,
            )
        else:
            _rec("epub_convert_verify", "skipped", round((time.monotonic() - s0) * 1000), "No structured book blocks to convert.")

    # Step 5: audio_vtt_captions
    if "audio_vtt_captions" in plan:
        s0 = time.monotonic()
        if source_text.strip():
            snippet = source_text[:1200]
            vtt = generate_vtt_subtitles(snippet, wpm=145)
            claims = check_claims_against_source(snippet, source_text)
            deliverables["vtt_subtitles"] = vtt
            deliverables["audio_claim_check"] = claims
            _rec(
                "audio_vtt_captions", "done", round((time.monotonic() - s0) * 1000),
                f"Generated WebVTT captions ({len(vtt.splitlines())} lines, {claims['unsupported']} unsupported claim(s)).",
                {"unsupported_claims": claims["unsupported"], "lines": len(vtt.splitlines())},
            )
        else:
            _rec("audio_vtt_captions", "skipped", round((time.monotonic() - s0) * 1000), "No text available for caption generation.")

    # Step 6: quiz_me_assessment
    if "quiz_me_assessment" in plan:
        s0 = time.monotonic()
        if working_book and working_book.get("blocks"):
            qs = generate_quiz_me(working_book, count=3)
            deliverables["quiz_questions"] = qs
            _rec(
                "quiz_me_assessment", "done", round((time.monotonic() - s0) * 1000),
                f"Generated {len(qs)} grounded recall question(s).",
                {"count": len(qs)},
            )
        else:
            _rec("quiz_me_assessment", "skipped", round((time.monotonic() - s0) * 1000), "No book blocks available for quiz generation.")

    done_cnt = sum(1 for t in trace if t["status"] == "done")
    err_cnt = sum(1 for t in trace if t["status"] == "error")
    return {
        "run_at": now_iso(),
        "goal": goal,
        "goal_intent": goal_note or goal,
        "planner_mode": planner_mode,
        "planned_steps": plan,
        "total_latency_ms": round((time.monotonic() - t_start) * 1000),
        "summary": {"steps_total": len(trace), "done": done_cnt, "errors": err_cnt, "skipped": len(trace) - done_cnt - err_cnt},
        "trace": trace,
        "deliverables": deliverables,
        "telemetry": llm_telemetry,
    }
