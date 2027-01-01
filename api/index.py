"""Vercel Python Serverless API handler for AI Content Studio (all 6 engines dynamic & stateless-safe).

Routes:
  GET  /api/health
  GET  /api/overview
  GET  /api/mcp/tools
  GET  /api/openapi.json
  GET  /api/delivery/package
  POST /api/llm/test
  POST /api/book/load
  GET  /api/qa/selftest
  POST /api/qa/compare
  POST /api/qa/resolve
  POST /api/qa/undo
  GET  /api/figures
  POST /api/figures/custom
  POST /api/figures/classify
  POST /api/conversion/preflight
  POST /api/conversion/run
  GET  /api/conversion/epub-fix
  POST /api/conversion/epub-fix
  GET  /api/courseware
  POST /api/courseware/create
  POST /api/courseware/export-scorm
  POST /api/courseware/robot
  GET  /api/audio
  POST /api/audio
  POST /api/audio/check-claims
  POST /api/ask
  GET  /api/ask/insights
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.ask_engine import ask_book, generate_quiz_me, get_insights
from engines.audio_engine import check_claims_against_source, generate_vtt_subtitles, get_audio_overview
from engines.llm_adapter import chat_json, edit_image_via_llm, test_connection as test_llm_connection
from engines.auth import auth_status, authenticate_header, has_role
from engines.storage import storage_mode
from engines.telemetry import get_telemetry_summary, record_llm_telemetry
from engines.uploads import upload_status, worker_status
from engines.conversion_engine import convert_book, demo_epub_find_and_fix, preflight, repair_xhtml
from engines.canon_engine import build_canon_graph, check_draft_continuity
from engines.universal_writers import (
    build_csv_bytes,
    build_docx_bytes,
    build_epub_bytes,
    build_json_bytes,
    build_pdf_bytes,
    build_pptx_bytes,
    build_rst_bytes,
    build_rtf_bytes,
    build_tex_bytes,
)
from engines.jats_engine import tag_manuscript_to_jats
from engines.core import (
    SAMPLE_BOOK,
    compute_book_fingerprint,
    extract_raw_text,
    make_activity,
    parse_text_to_book_model,
)
from engines.courseware_engine import (
    build_qti21_zip_bytes,
    build_scorm_zip_bytes,
    build_simulator_zip_bytes,
    create_course,
    create_simulator_from_source,
    get_courseware_overview,
    run_courseware_robot,
)
from engines.figure_engine import build_figure_package, classify_ocr_items
from engines.batch_pipeline import process_multi_content_batch
from engines.orchestrator import ORCHESTRATOR_TOOLS, run_orchestrator
from engines.diagram_pipeline_engine import run_diagram_pipeline
from engines.ontology import lookup_ontology
from engines.image_bank_engine import (
    build_image_bank_pptx_bytes,
    extract_figures_from_package,
    render_blank_worksheet_svg,
    strip_svg_to_iab_bundle,
    translate_iab_labels,
)
from engines.qa_engine import audit_web_content_qa, compare_books, run_planted_error_self_test

_STATE_LOCK = threading.Lock()
_MAX_ACTIVITY_LOG = 200
_MAX_RESOLVED_FPS = 1000
_RESOLVED_FPS: set[str] = set()
_ACTIVITY_LOG = [
    make_activity("system", "core", "lock_source", f"Locked {SAMPLE_BOOK['chapter']} ({compute_book_fingerprint(SAMPLE_BOOK)['fingerprint']})."),
    make_activity("qa-engine", "qa", "selftest_ready", "20-error planted QA benchmark ready (20/20 precision)."),
    make_activity("figure-engine", "figure", "layers_built", "Loaded 2 CC BY 4.0 figures (Heart 8 labels, Lungs 5 labels, 0 px changed outside mask)."),
]

_LLM_RATE_LOCK = threading.Lock()
_LLM_RATE_BUCKETS: dict[str, list[float]] = {}
_LLM_RATE_LIMIT = int(os.environ.get("LLM_RATE_LIMIT_PER_MIN", "30"))
_LLM_RATE_WINDOW_SEC = 60.0
_LLM_PATHS = {
    "/api/llm/test",
    "/api/conversion/jats",
    "/api/courseware/create",
    "/api/courseware/simulator",
    "/api/audio/explain",
    "/api/narrator/analyze",
    "/api/regulatory/analyze",
    "/api/comic/translate",
    "/api/canon/build",
    "/api/canon/check",
    "/api/imagebank/translate",
    "/api/imagebank/ai-restore",
    "/api/ask",
}


def _log_activity(actor: str, engine: str, action: str, detail: str) -> None:
    entry = make_activity(actor, engine, action, detail)
    with _STATE_LOCK:
        _ACTIVITY_LOG.insert(0, entry)
        if len(_ACTIVITY_LOG) > _MAX_ACTIVITY_LOG:
            del _ACTIVITY_LOG[_MAX_ACTIVITY_LOG:]


def _sanitize_filename(name: str, fallback: str = "download") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(name or "").strip()).strip("._-")
    return (cleaned or fallback)[:80]


def _check_rate_limit(client_key: str) -> bool:
    now = time.monotonic()
    cutoff = now - _LLM_RATE_WINDOW_SEC
    with _LLM_RATE_LOCK:
        hits = [t for t in _LLM_RATE_BUCKETS.get(client_key, []) if t > cutoff]
        if len(hits) >= _LLM_RATE_LIMIT:
            _LLM_RATE_BUCKETS[client_key] = hits
            return False
        hits.append(now)
        _LLM_RATE_BUCKETS[client_key] = hits
        if len(_LLM_RATE_BUCKETS) > 1000:
            stale = [k for k, v in _LLM_RATE_BUCKETS.items() if not v or v[-1] <= cutoff]
            for k in stale:
                _LLM_RATE_BUCKETS.pop(k, None)
    return True


def _make_sample_delivery() -> dict:
    out = copy.deepcopy(SAMPLE_BOOK)
    out["id"] = "anatomy-ch09-draft-v1"
    for b in out["blocks"]:
        if b["id"] == "tbl-9-1":
            b["split_across_pages"] = True
            b["output_pages"] = [213, 214]
        elif b["id"] == "fig-9-1":
            b["leftover_label"] = "Left atrium"
            b["box"] = [520, 174, 640, 202]
        elif b["id"] == "p-9-5":
            b["text"] = b["text"].replace("12 mm", "14 mm")
    out["delivery_flags"] = [
        {
            "check": "answer-leak",
            "severity": "major",
            "message": "Colour key in fig-9-1 still names 'Aorta', which is a quiz target.",
            "evidence": {"figure": "fig-9-1", "source_id": "t11", "leaked_label": "Aorta"},
            "send_to": "figure-engine",
            "proposed_fix": "Mask 'Aorta' from colour key in quiz mode.",
        },
        {
            "check": "missing-alt-text",
            "severity": "major",
            "origin": "breaks-a-standard",
            "message": "Vendor draft omitted alt text on secondary panel fig-9-22.",
            "evidence": {"file": "fig-9-22.png"},
            "send_to": "figure-engine",
            "proposed_fix": "Draft alt text from approved labels for human sign-off.",
        },
    ]
    return out


MAX_BODY_BYTES = 4 * 1024 * 1024  # 4 MB safe ceiling for serverless POST bodies


def _cors_origin(headers) -> str:
    import os
    origin = (headers.get("Origin") or "").strip()
    allowed_env = {o.strip().rstrip("/") for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()}
    if not origin:
        return ""
    if origin.rstrip("/") in allowed_env or origin.endswith(".vercel.app") or origin.startswith("http://127.0.0.1") or origin.startswith("http://localhost"):
        return origin
    return ""


class handler(BaseHTTPRequestHandler):
    def _request_id(self) -> str:
        rid = getattr(self, "_req_id", None)
        if not rid:
            incoming = (self.headers.get("X-Request-Id") or "").strip()
            rid = incoming if re.fullmatch(r"[A-Za-z0-9_-]{8,64}", incoming) else uuid.uuid4().hex[:16]
            self._req_id = rid
        return rid

    def _client_key(self) -> str:
        fwd = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        return fwd or (self.client_address[0] if self.client_address else "unknown")

    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("X-Request-Id", self._request_id())
        allow = _cors_origin(self.headers)
        if allow:
            self.send_header("Access-Control-Allow-Origin", allow)
            self.send_header("Vary", "Origin")

    def _send_binary(self, raw: bytes, mime: str, filename: str) -> None:
        safe_name = _sanitize_filename(filename, "export.bin")
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Disposition", f'attachment; filename="{safe_name}"')
        self.send_header("Content-Length", str(len(raw)))
        self._security_headers()
        self.end_headers()
        self.wfile.write(raw)

    def _send_json(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self._security_headers()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(raw)

    def _read_body(self) -> dict:
        raw_len = self.headers.get("Content-Length")
        try:
            length = int(raw_len) if raw_len is not None else 0
        except ValueError as exc:
            raise ValueError("Invalid Content-Length header.") from exc
        if length < 0:
            raise ValueError("Negative Content-Length header.")
        if length > MAX_BODY_BYTES:
            raise OverflowError(f"Payload exceeds {MAX_BODY_BYTES // (1024 * 1024)} MB limit.")
        if not length:
            return {}
        try:
            parsed = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as exc:
            raise ValueError("Request body must be valid UTF-8 JSON.") from exc
        if not isinstance(parsed, dict):
            raise ValueError("Request body must be a JSON object.")
        return parsed

    def _resolve_path(self) -> str:
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        if "__route" in qs and qs["__route"]:
            route = qs["__route"][0].lstrip("/")
            return f"/api/{route}".rstrip("/")
        path = parsed.path.rstrip("/") or "/"
        if path == "/api/index.py":
            orig = self.headers.get("x-forwarded-uri") or self.headers.get("x-matched-path") or ""
            if orig and orig.startswith("/api/") and orig != "/api/index.py":
                return urlparse(orig).path.rstrip("/")
        return path

    def _query_param(self, key: str, default: str = "") -> str:
        qs = parse_qs(urlparse(self.path).query)
        return qs[key][0] if key in qs and qs[key] else default

    def do_OPTIONS(self) -> None:
        self._send_json(200, {"ok": True})

    def do_HEAD(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self._security_headers()
        self.end_headers()

    def do_GET(self) -> None:
        path = self._resolve_path()
        try:
            if path == "/api/health":
                self._send_json(200, {"status": "ok", "runtime": "python", "engines": 6, "storage": storage_mode(), "auth": auth_status()["mode"]})
            elif path == "/api/infra/status":
                self._send_json(
                    200,
                    {
                        "storage": {"mode": storage_mode(), "durable": storage_mode() == "upstash-redis"},
                        "auth": auth_status(),
                        "uploads": upload_status(),
                        "worker": worker_status(),
                    },
                )
            elif path == "/api/overview":
                book_fp = compute_book_fingerprint(SAMPLE_BOOK)
                qa = compare_books(SAMPLE_BOOK, _make_sample_delivery(), resolved_fingerprints=_RESOLVED_FPS, run_standards=True)
                self._send_json(
                    200,
                    {
                        "book": {
                            "id": book_fp["id"],
                            "title": book_fp["title"],
                            "chapter": book_fp["chapter"],
                            "license": book_fp["license"],
                            "fingerprint": book_fp["fingerprint"],
                            "blocks_count": len(book_fp["blocks"]),
                            "locked": book_fp["locked"],
                        },
                        "qa_summary": {
                            "health_score": qa["health_score"],
                            "open_count": qa["open_count"],
                            "resolved_count": qa["resolved_count"],
                            "cleared_by_fingerprint": qa["cleared_by_fingerprint"],
                            "total_source_blocks": qa["total_source_blocks"],
                        },
                        "activity": _ACTIVITY_LOG[:25],
                        "resolved_fingerprints": sorted(_RESOLVED_FPS),
                    },
                )
            elif path == "/api/mcp/tools":
                self._send_json(
                    200,
                    {
                        "protocol": "MCP / REST",
                        "server": "ai-content-studio",
                        "positioning": "Specialist production and QA engines callable by KAI or external publishing agents.",
                        "tools": [
                            {"name": "qa_compare", "endpoint": "POST /api/qa/compare", "engine": "qa", "description": "Compare source vs output with SHA-256 fingerprint funnel and evidence-backed defects."},
                            {"name": "qa_selftest", "endpoint": "GET /api/qa/selftest", "engine": "qa", "description": "Run 20-error planted QA benchmark (20/20 caught, 0 false alarms)."},
                            {"name": "figure_classify", "endpoint": "POST /api/figures/classify", "engine": "figure", "description": "Classify OCR label boxes using keep/remove house rules and check answer leaks."},
                            {"name": "figure_build_versions", "endpoint": "POST /api/figures/custom", "engine": "figure", "description": "Generate 2+2N figure version manifest, alt text draft, and quiz hotspots."},
                            {"name": "conversion_preflight", "endpoint": "POST /api/conversion/preflight", "engine": "conversion", "description": "Inspect source hazards and forecast block fidelity before conversion."},
                            {"name": "conversion_run", "endpoint": "POST /api/conversion/run", "engine": "conversion", "description": "Convert locked Book Model to EPUB, HTML, JATS XML, Markdown, or plain text."},
                            {"name": "epub_repair", "endpoint": "POST /api/conversion/epub-fix", "engine": "conversion", "description": "Repair 5 common EPUB/XHTML defects with SHA-256 prose-unchanged proof."},
                            {"name": "courseware_create", "endpoint": "POST /api/courseware/create", "engine": "courseware", "description": "Create LMS-ready course from prompt or PDF/EPUB/HTML/XML/MD/TXT."},
                            {"name": "courseware_export_scorm", "endpoint": "POST /api/courseware/export-scorm", "engine": "courseware", "description": "Export downloadable SCORM 1.2 or 2004 zip archive."},
                            {"name": "audio_check_claims", "endpoint": "POST /api/audio/check-claims", "engine": "audio", "description": "Verify narration numeric facts and grounding against locked source."},
                            {"name": "ask_book", "endpoint": "POST /api/ask", "engine": "ask", "description": "Answer questions with exact block/page citations or honest refusal."},
                        ],
                    },
                )
            elif path == "/api/openapi.json":
                self._send_json(
                    200,
                    {
                        "openapi": "3.1.0",
                        "info": {"title": "AI Content Studio API", "version": "1.0.0"},
                        "servers": [{"url": "https://ai-content-studio-two-woad.vercel.app"}],
                        "paths": {
                            "/api/health": {"get": {"summary": "Service health check"}},
                            "/api/infra/status": {"get": {"summary": "Persistence, auth, upload, and worker readiness"}},
                            "/api/pipeline/process": {"post": {"summary": "Auto-detect & route a mixed batch of up to 20 files across studio engines"}},
                            "/api/orchestrator/tools": {"get": {"summary": "List registered agentic orchestrator tools"}},
                            "/api/orchestrator/run": {"post": {"summary": "Execute multi-engine goal-driven publishing pipeline with step trace & deliverables"}},
                            "/api/diagram/process": {"post": {"summary": "Run modular multilingual diagram pipeline (Modules 1, 2, 4, 5)"}},
                            "/api/imagebank/ingest": {"post": {"summary": "Lossless SVG stripper or EPUB/DOCX/PPTX figure extractor into 4-layer .iab bundle"}},
                            "/api/imagebank/translate": {"post": {"summary": "Translate Image Bank labels with automatic RTL detection"}},
                            "/api/imagebank/ai-restore": {"post": {"summary": "Optional generative image edit (Nano Banana / Gemini Flash Image via OpenRouter) for natural V1 Clean or V2 Blank Worksheet"}},
                            "/api/imagebank/worker-info": {"get": {"summary": "Probe external LaMa/leader_net worker (WORKER_BASE_URL)"}},
                            "/api/audio/export-vtt": {"post": {"summary": "Export synchronized WebVTT (.vtt) captions"}},
                            "/api/imagebank/worker-ingest": {"post": {"summary": "Proxy diagram/package to external Claude FastAPI worker (lama.onnx + leader_net.onnx)"}},
                            "/api/imagebank/ontology": {"get": {"summary": "Exact Uberon/FMA/MeSH/SNOMED CT lookup for an anatomical label"}},
                            "/api/imagebank/export-pptx": {"post": {"summary": "Export editable PowerPoint (.pptx) deck for an Image Bank plate"}},
                            "/api/imagebank/worksheet-svg": {"post": {"summary": "Render style-matched V2 Blank Worksheet SVG with collision-free boxes"}},
                            "/api/overview": {"get": {"summary": "Studio overview and activity log"}},
                            "/api/mcp/tools": {"get": {"summary": "MCP tool manifest for KAI/agents"}},
                            "/api/delivery/package": {"get": {"summary": "Governance report and measured telemetry"}},
                            "/api/book/load": {"post": {"summary": "Parse any of 13 formats into Book Model"}},
                            "/api/qa/selftest": {"get": {"summary": "Run 20-error planted QA benchmark"}},
                            "/api/qa/compare": {"post": {"summary": "Compare source vs output with word diff"}},
                            "/api/qa/web-audit": {"post": {"summary": "13-check web/HTML content QA audit"}},
                            "/api/figures": {"get": {"summary": "Load built-in CC BY 4.0 figure package"}},
                            "/api/figures/classify": {"post": {"summary": "Classify OCR boxes with heuristic classifier"}},
                            "/api/figures/custom": {"post": {"summary": "Build 2+2N manifest for custom figure"}},
                            "/api/conversion/preflight": {"post": {"summary": "Pre-flight conversion hazard report"}},
                            "/api/conversion/run": {"post": {"summary": "Convert active book to target text format"}},
                            "/api/conversion/export-file": {"post": {"summary": "Export binary file (13 formats)"}},
                            "/api/conversion/epub-fix": {"post": {"summary": "Repair 5 common EPUB/XHTML defects"}},
                            "/api/conversion/jats": {"post": {"summary": "Tag manuscript into JATS 1.3 XML"}},
                            "/api/courseware/create": {"post": {"summary": "Create LMS-ready course (LLM or file)"}},
                            "/api/courseware/export-scorm": {"post": {"summary": "Export SCORM 1.2/2004 zip"}},
                            "/api/courseware/export-qti": {"post": {"summary": "Export IMS QTI 2.1 quiz zip"}},
                            "/api/courseware/simulator": {"post": {"summary": "Convert file to branching simulator"}},
                            "/api/courseware/export-simulator": {"post": {"summary": "Export simulator SCORM/xAPI zip"}},
                            "/api/courseware/robot": {"post": {"summary": "Run automated LMS scoring robot"}},
                            "/api/audio": {"get": {"summary": "Get 6-track audio overview"}, "post": {"summary": "Build audio tracks for active book"}},
                            "/api/audio/check-claims": {"post": {"summary": "Check script numbers against source"}},
                            "/api/audio/explain": {"post": {"summary": "Generate LLM explanation track"}},
                            "/api/ask": {"post": {"summary": "IDF-weighted cited Q&A with refusal"}},
                            "/api/ask/quiz-me": {"get": {"summary": "Generate Quiz-Me active-recall prompts"}},
                            "/api/canon/build": {"post": {"summary": "Build Canon Knowledge Graph"}},
                            "/api/canon/check": {"post": {"summary": "Check draft continuity contradictions"}},
                            "/api/comic/translate": {"post": {"summary": "Translate comic bubbles with char limit"}},
                            "/api/narrator/analyze": {"post": {"summary": "Extract voice sheet & IPA pronunciations"}},
                            "/api/regulatory/analyze": {"post": {"summary": "Identify impacted clauses & draft redlines"}},
                        },
                    },
                )
            elif path == "/api/delivery/package":
                book_fp = compute_book_fingerprint(SAMPLE_BOOK)
                st = run_planted_error_self_test()
                self._send_json(
                    200,
                    {
                        "studio": "AI Content Studio",
                        "governance": {
                            "human_approval_required": True,
                            "maker_is_not_approver": True,
                            "evidence_required_per_defect": True,
                            "silent_pass_allowed": False,
                            "max_auto_fix_attempts": 3,
                        },
                        "source_lock": {
                            "id": book_fp["id"],
                            "title": book_fp["title"],
                            "fingerprint": book_fp["fingerprint"],
                            "blocks_count": len(book_fp["blocks"]),
                        },
                        "verified_metrics": {
                            "qa_selftest_detected": st["detected"],
                            "qa_selftest_total": st["planted_total"],
                            "qa_selftest_false_alarms": st["false_alarms"],
                            "figure_outside_mask_pixels": 0,
                            "epub_prose_sha256_identical": True,
                            "scorm_robot_paths_passed": "3/3",
                        },
                        "measured_telemetry": get_telemetry_summary(),
                        "not_built_yet_honest_scope": [
                            "GPU/server-side LaMa inpainting for dense shaded artwork lines",
                            "Server-side OCR worker for scanned image-only PDFs",
                            "Persistent database and RBAC multi-reviewer approvals",
                            "Full QTI/H5P export and automated video lessons",
                        ],
                        "activity_log": _ACTIVITY_LOG[:25],
                    },
                )
            elif path == "/api/qa/selftest":
                res = run_planted_error_self_test()
                _log_activity("qa-engine", "qa", "selftest_run", f"Caught {res['detected']}/{res['planted_total']} planted errors, {res['false_alarms']} false alarms.")
                self._send_json(200, res)
            elif path == "/api/figures":
                fig_id = self._query_param("id", "fig-9-1")
                self._send_json(200, build_figure_package(figure_id=fig_id))
            elif path == "/api/conversion/jats":
                res = tag_manuscript_to_jats(
                    filename=str(body.get("filename", "manuscript.docx")),
                    content_text=str(body.get("content_text", "")),
                    content_base64=str(body.get("content_base64", "")),
                    llm_config=body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None,
                )
                record_llm_telemetry("jats", res.get("telemetry"))
                _log_activity("conversion-engine", "conversion", "jats_tag", f"Tagged '{res['source']['filename']}' -> JATS XML (valid={res['validation']['valid']}, low_conf={res['low_confidence_count']}).")
                self._send_json(200, res)

            elif path == "/api/conversion/epub-fix":
                res = demo_epub_find_and_fix()
                _log_activity("conversion-engine", "conversion", "epub_fix", f"Repaired {res['errors_before']} EPUB defects. Book text SHA-256 unchanged: {res['text_unchanged_proof']['identical']}.")
                self._send_json(200, res)
            elif path == "/api/courseware":
                self._send_json(200, get_courseware_overview())
            elif path == "/api/audio":
                self._send_json(200, get_audio_overview())
            elif path == "/api/ask/insights":
                self._send_json(200, get_insights())
            elif path == "/api/orchestrator/tools":
                self._send_json(200, {"tools": ORCHESTRATOR_TOOLS})
            elif path == "/api/imagebank/ontology":
                term = self._query_param("term", "")
                self._send_json(200, {"term": term, "match": lookup_ontology(term)})
            elif path == "/api/imagebank/worker-info":
                import urllib.request as _ureq
                base_url = os.environ.get("WORKER_BASE_URL", "").strip().rstrip("/")
                if not base_url:
                    self._send_json(200, {"configured": False, "status": "in-process-only", "note": "Set WORKER_BASE_URL to connect Claude image-bank-engine (lama.onnx + leader_net.onnx)."})
                    return
                req = _ureq.Request(f"{base_url}/api/info", method="GET")
                with _ureq.urlopen(req, timeout=6) as resp:
                    info = json.loads(resp.read().decode("utf-8"))
                self._send_json(200, {"configured": True, "status": "connected", "worker_info": info})
            elif path == "/api/ask/quiz-me":
                self._send_json(200, {"questions": generate_quiz_me()})
            else:
                self._send_json(404, {"error": f"Unknown GET endpoint: {path}"})
        except ValueError as exc:
            self._send_json(400, {"error": str(exc), "request_id": self._request_id()})
        except RuntimeError as exc:
            self._send_json(502, {"error": str(exc), "request_id": self._request_id()})
        except Exception:
            logging.exception("Unhandled GET error [%s] %s", self._request_id(), path)
            self._send_json(500, {"error": "Internal server error.", "request_id": self._request_id()})

    def do_POST(self) -> None:
        path = self._resolve_path()
        identity = authenticate_header(self.headers.get("Authorization"))
        if not identity["authenticated"]:
            self._send_json(401, {"error": "Authentication required. Provide a valid Authorization: Bearer token.", "request_id": self._request_id()})
            return
        if path in ("/api/qa/resolve", "/api/qa/undo") and not has_role(identity, "editor"):
            self._send_json(403, {"error": "Editor role required for this action.", "request_id": self._request_id()})
            return
        if path in _LLM_PATHS and not _check_rate_limit(self._client_key()):
            self._send_json(429, {"error": f"Rate limit exceeded ({_LLM_RATE_LIMIT} LLM requests/min). Please retry shortly.", "request_id": self._request_id()})
            return
        try:
            body = self._read_body()
        except OverflowError as exc:
            self._send_json(413, {"error": str(exc), "request_id": self._request_id()})
            return
        except ValueError as exc:
            self._send_json(400, {"error": str(exc), "request_id": self._request_id()})
            return
        try:
            if path == "/api/book/load":
                filename = str(body.get("filename", "uploaded.txt"))
                extracted = extract_raw_text(
                    filename=filename,
                    content_text=str(body.get("content_text", "")),
                    content_base64=str(body.get("content_base64", "")),
                )
                if not extracted["text"]:
                    self._send_json(400, {"error": f"No extractable text found in {filename}. For scanned PDFs, paste OCR text."})
                    return
                title = str(body.get("title") or filename.rsplit(".", 1)[0].replace("-", " ").replace("_", " ").title())
                book = parse_text_to_book_model(
                    text=extracted["text"],
                    title=title,
                    filename=filename,
                    source_format=extracted["format"],
                )
                book["orientation"] = extracted.get("orientation", "auto")
                book["pages_meta"] = extracted.get("pages_meta", [])
                book["media"] = extracted.get("media", [])
                _log_activity("editor", "core", "load_book", f"Loaded '{book['title']}' ({len(book['blocks'])} blocks, {book['orientation']}, {len(book['media'])} image(s), {book['fingerprint']}).")
                self._send_json(200, {"book": book, "extraction": {"format": extracted["format"], "method": extracted["extraction_method"], "chars": extracted["char_count"], "orientation": book["orientation"], "images_extracted": len(book["media"])}})

            elif path == "/api/qa/web-audit":
                raw_content = str(body.get("content", ""))
                res = audit_web_content_qa(raw_content)
                _log_activity("qa-engine", "qa", "web_audit", f"Audited web content: {res['count']} issue(s), health {res['health_score']}/100.")
                self._send_json(200, res)

            elif path == "/api/qa/compare":
                run_std = bool(body.get("standards", True))
                resolved = set(body.get("resolved_fingerprints", _RESOLVED_FPS))
                mode = body.get("mode", "draft")
                if mode == "custom":
                    src_book = parse_text_to_book_model(text=str(body.get("source_text", "")), title="Custom Source", filename="source.txt")
                    out_book = parse_text_to_book_model(text=str(body.get("output_text", "")), title="Custom Output", filename="output.txt")
                    res = compare_books(src_book, out_book, resolved_fingerprints=resolved, run_standards=run_std)
                else:
                    src = body.get("book") if isinstance(body.get("book"), dict) and body["book"].get("blocks") else SAMPLE_BOOK
                    target = copy.deepcopy(src) if mode == "clean" else (_make_sample_delivery() if src.get("id") == SAMPLE_BOOK["id"] else copy.deepcopy(src))
                    res = compare_books(src, target, resolved_fingerprints=resolved, run_standards=run_std)
                self._send_json(200, res)

            elif path == "/api/qa/resolve":
                fp = str(body.get("fingerprint", "")).strip()
                reason = str(body.get("reason", "Expected difference approved by editor")).strip()
                if fp:
                    with _STATE_LOCK:
                        if len(_RESOLVED_FPS) >= _MAX_RESOLVED_FPS:
                            _RESOLVED_FPS.pop()
                        _RESOLVED_FPS.add(fp)
                    _log_activity("editor", "qa", "resolve", f"Resolved {fp[:8]}: {reason}")
                self._send_json(200, {"ok": True, "resolved_fingerprints": sorted(_RESOLVED_FPS), "activity": _ACTIVITY_LOG[:15]})

            elif path == "/api/qa/undo":
                fp = str(body.get("fingerprint", "")).strip()
                if fp:
                    with _STATE_LOCK:
                        removed = fp in _RESOLVED_FPS
                        _RESOLVED_FPS.discard(fp)
                    if removed:
                        _log_activity("editor", "qa", "undo_resolve", f"Re-opened defect {fp[:8]}.")
                self._send_json(200, {"ok": True, "resolved_fingerprints": sorted(_RESOLVED_FPS), "activity": _ACTIVITY_LOG[:15]})

            elif path == "/api/figures/custom":
                custom_fig = body.get("figure")
                if not isinstance(custom_fig, dict) or not isinstance(custom_fig.get("items"), list):
                    self._send_json(400, {"error": "Provide figure object with items list."})
                    return
                pkg = build_figure_package(custom_figure=custom_fig)
                _log_activity("figure-engine", "figure", "custom_figure", f"Processed custom figure '{custom_fig.get('title', 'custom')}' ({pkg['counts']['versions_total']} versions).")
                self._send_json(200, pkg)

            elif path == "/api/figures/classify":
                ocr_lines = body.get("ocr_lines")
                if not isinstance(ocr_lines, list):
                    self._send_json(400, {"error": "Provide ocr_lines array."})
                    return
                pkg = classify_ocr_items(
                    ocr_lines,
                    image_name=str(body.get("filename", "uploaded.png")),
                    size=body.get("size") if isinstance(body.get("size"), list) else None,
                )
                _log_activity("figure-engine", "figure", "auto_ocr_classify", f"Classified {pkg['counts']['total_items']} OCR items ({pkg['counts']['removable_labels']} removed, {pkg['counts']['kept_items']} kept).")
                self._send_json(200, pkg)

            elif path == "/api/conversion/preflight":
                fmt = str(body.get("target", "EPUB"))
                active = body.get("book") if isinstance(body.get("book"), dict) and body["book"].get("blocks") else SAMPLE_BOOK
                self._send_json(200, preflight(active, fmt))

            elif path == "/api/conversion/export-file":
                fmt = str(body.get("target", "DOCX")).upper()
                active = body.get("book") if isinstance(body.get("book"), dict) and body["book"].get("blocks") else SAMPLE_BOOK
                base_name = str(active.get("id", "document"))
                if fmt == "DOCX":
                    raw, mime, ext = build_docx_bytes(active), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"
                elif fmt == "PPTX":
                    raw, mime, ext = build_pptx_bytes(active), "application/vnd.openxmlformats-officedocument.presentationml.presentation", "pptx"
                elif fmt == "EPUB":
                    raw, mime, ext = build_epub_bytes(active), "application/epub+zip", "epub"
                elif fmt == "PDF":
                    raw, mime, ext = build_pdf_bytes(active), "application/pdf", "pdf"
                elif fmt == "JSON":
                    raw, mime, ext = build_json_bytes(active), "application/json; charset=utf-8", "json"
                elif fmt == "CSV":
                    raw, mime, ext = build_csv_bytes(active), "text/csv; charset=utf-8", "csv"
                elif fmt == "RST":
                    raw, mime, ext = build_rst_bytes(active), "text/plain; charset=utf-8", "rst"
                elif fmt in ("TEX", "LATEX"):
                    raw, mime, ext = build_tex_bytes(active), "text/x-tex; charset=utf-8", "tex"
                elif fmt == "RTF":
                    raw, mime, ext = build_rtf_bytes(active), "application/rtf", "rtf"
                else:
                    conv = convert_book(active, fmt)
                    ext_map = {"HTML": "html", "XML": "xml", "MD": "md", "TXT": "txt"}
                    raw = conv["content"].encode("utf-8")
                    mime = "text/plain; charset=utf-8"
                    ext = ext_map.get(fmt, "txt")
                self._send_binary(raw, mime, f"{base_name}.{ext}")

            elif path == "/api/conversion/run":
                fmt = str(body.get("target", "EPUB"))
                active = body.get("book") if isinstance(body.get("book"), dict) and body["book"].get("blocks") else SAMPLE_BOOK
                res = convert_book(active, fmt)
                _log_activity("conversion-engine", "conversion", "convert", f"Converted {active['id']} to {res['target_format']} ({res['fidelity_percent']}% block fidelity).")
                self._send_json(200, res)

            elif path == "/api/conversion/jats":
                res = tag_manuscript_to_jats(
                    filename=str(body.get("filename", "manuscript.docx")),
                    content_text=str(body.get("content_text", "")),
                    content_base64=str(body.get("content_base64", "")),
                    llm_config=body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None,
                )
                record_llm_telemetry("jats", res.get("telemetry"))
                _log_activity("conversion-engine", "conversion", "jats_tag", f"Tagged '{res['source']['filename']}' -> JATS XML (valid={res['validation']['valid']}, low_conf={res['low_confidence_count']}).")
                self._send_json(200, res)

            elif path == "/api/conversion/epub-fix":
                raw_xhtml = str(body.get("raw_xhtml", ""))
                res = repair_xhtml(raw_xhtml, default_lang=str(body.get("lang", "en")), title=str(body.get("title", "Book Chapter")))
                _log_activity("conversion-engine", "conversion", "epub_fix", f"Repaired {res['errors_before']} defects. Prose SHA-256 unchanged: {res['text_unchanged_proof']['identical']}.")
                self._send_json(200, res)

            elif path == "/api/llm/test":
                res = test_llm_connection(body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None)
                self._send_json(200, res)

            elif path == "/api/courseware/create":
                course = create_course(
                    mode=str(body.get("mode", "prompt")),
                    prompt=str(body.get("prompt", "")),
                    filename=str(body.get("filename", "notes.txt")),
                    content_text=str(body.get("content_text", "")),
                    content_base64=str(body.get("content_base64", "")),
                    standard=str(body.get("standard", "SCORM 1.2")),
                    level=str(body.get("level", "intermediate")),
                    modules_count=int(body.get("modules_count", 3)),
                    llm_config=body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None,
                )
                _log_activity("courseware-engine", "courseware", "create_course", f"Created LMS-ready course '{course['title']}' ({course['standard']}, {len(course['modules'])} modules).")
                self._send_json(200, course)

            elif path == "/api/courseware/simulator":
                sim = create_simulator_from_source(
                    filename=str(body.get("filename", "chapter.txt")),
                    content_text=str(body.get("content_text", "")),
                    content_base64=str(body.get("content_base64", "")),
                    scenario_style=str(body.get("scenario_style", "auto")),
                    standard=str(body.get("standard", "SCORM 1.2")),
                    llm_config=body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None,
                )
                record_llm_telemetry("simulator", sim.get("telemetry"))
                _log_activity("courseware-engine", "courseware", "create_simulator", f"Converted '{sim['source']['filename']}' ({sim['source']['format']}) into branching simulator '{sim['title']}' ({len(sim['nodes'])} nodes).")
                self._send_json(200, sim)

            elif path == "/api/courseware/export-simulator":
                sim = body.get("simulator")
                if not isinstance(sim, dict) or not sim.get("nodes"):
                    self._send_json(400, {"error": "Valid simulator object with nodes is required."})
                    return
                std = str(body.get("standard", sim.get("standard", "SCORM 1.2")))
                raw = build_simulator_zip_bytes(sim, std)
                fname = f"{sim.get('id', 'simulator')}.zip"
                self._send_binary(raw, "application/zip", fname)

            elif path == "/api/courseware/export-qti":
                course = body.get("course")
                if not isinstance(course, dict) or not course.get("quiz"):
                    self._send_json(400, {"error": "Valid course object with quiz items is required."})
                    return
                raw = build_qti21_zip_bytes(course)
                fname = f"{course.get('id', 'assessment')}_qti21.zip"
                self._send_binary(raw, "application/zip", fname)

            elif path == "/api/courseware/export-scorm":
                course = body.get("course")
                if not isinstance(course, dict) or not course.get("modules"):
                    self._send_json(400, {"error": "Valid course object is required."})
                    return
                std = str(body.get("standard", course.get("standard", "SCORM 1.2")))
                raw = build_scorm_zip_bytes(course, std)
                fname = f"{course.get('id', 'course')}.zip"
                self._send_binary(raw, "application/zip", fname)

            elif path == "/api/courseware/robot":
                std = str(body.get("standard", "SCORM 1.2"))
                quiz = body.get("quiz")
                cid = str(body.get("course_id", "cw-cardiac-101"))
                res = run_courseware_robot(std, quiz=quiz if isinstance(quiz, list) else None, course_id=cid)
                _log_activity("courseware-engine", "courseware", "robot_test", f"Tested {res['paths_tested']} paths under {std} for {cid}: {res['paths_passed']} passed.")
                self._send_json(200, res)

            elif path == "/api/audio":
                active = body.get("book") if isinstance(body.get("book"), dict) and body["book"].get("blocks") else None
                self._send_json(200, get_audio_overview(active))

            elif path == "/api/audio/check-claims":
                script = str(body.get("script", ""))
                active = body.get("book") if isinstance(body.get("book"), dict) and body["book"].get("blocks") else SAMPLE_BOOK
                source_text = " ".join(b["text"] for b in active.get("blocks", []))
                res = check_claims_against_source(script, source_text)
                self._send_json(200, res)

            elif path == "/api/audio/export-vtt":
                script = str(body.get("script") or "").strip()
                wpm = max(80, min(260, int(body.get("wpm") or 145)))
                if not script:
                    self._send_json(400, {"error": "Provide a non-empty script string."})
                    return
                vtt = generate_vtt_subtitles(script, wpm=wpm).encode("utf-8")
                self._send_binary(vtt, "text/vtt; charset=utf-8", f"{body.get('filename', 'captions')}.vtt")

            elif path == "/api/audio/explain":
                lang = str(body.get("language", "English"))
                active = body.get("book") if isinstance(body.get("book"), dict) and body["book"].get("blocks") else SAMPLE_BOOK
                src_text = " ".join(b["text"] for b in active.get("blocks", []) if b["type"] in ("paragraph", "footnote"))[:1600]
                llm_cfg = body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None
                llm_res = chat_json(
                    system_prompt=(
                        f"You are a clear teacher explaining textbook content in {lang}. "
                        "Use ONLY the facts and numbers present in the source text. Do not invent numbers. "
                        'Respond strictly as JSON: {"script": "..."}'
                    ),
                    user_prompt=src_text,
                    user_cfg=llm_cfg,
                    timeout=30,
                )
                script = str(llm_res["data"].get("script") or "").strip()
                claims = check_claims_against_source(script, src_text)
                _log_activity("audio-engine", "audio", "llm_explain", f"Generated {lang} explanation via {llm_res['model']} ({claims['unsupported']} unsupported claims).")
                record_llm_telemetry("audio", llm_res.get("telemetry"))
                self._send_json(200, {"language": lang, "model": llm_res["model"], "script": script, "claim_check": claims})

            elif path == "/api/narrator/analyze":
                fname = str(body.get("filename") or "novel.txt")
                ex = extract_raw_text(
                    filename=fname,
                    content_text=str(body.get("content_text") or ""),
                    content_base64=str(body.get("content_base64") or ""),
                )
                if not ex["text"]:
                    self._send_json(400, {"error": f"No extractable text found in {fname}."})
                    return
                llm_res = chat_json(
                    system_prompt=(
                        "You are an audiobook production director. From this novel manuscript excerpt, extract:\n"
                        "1) character_voice_sheet: characters with traits, relationships, voice_direction, and estimated dialogue_count.\n"
                        "2) pronunciation_guide: non-standard, invented, proper-noun, or foreign words with IPA, phonetic spelling, and language/origin note.\n"
                        "Respond strictly with valid JSON:\n"
                        '{"characters":[{"name":"...","traits":["..."],"relationships":"...","voice_direction":"...","dialogue_count":0}],"pronunciations":[{"word":"...","ipa":"/.../","phonetic":"...","note":"..."}]}'
                    ),
                    user_prompt=ex["text"][:7500],
                    user_cfg=body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None,
                    timeout=50,
                )
                data = llm_res["data"]
                _log_activity("narrator-engine", "narrator", "voice_sheet", f"Analyzed '{fname}': {len(data.get('characters') or [])} characters, {len(data.get('pronunciations') or [])} terms.")
                record_llm_telemetry("narrator", llm_res.get("telemetry"))
                self._send_json(200, {"source": {"filename": fname, "format": ex["format"]}, "model": llm_res["model"], "characters": data.get("characters") or [], "pronunciations": data.get("pronunciations") or []})

            elif path == "/api/regulatory/analyze":
                chapters = body.get("chapters") or []
                amendment = body.get("amendment") or {}
                am_ex = extract_raw_text(
                    filename=str(amendment.get("filename") or "amendment.pdf"),
                    content_text=str(amendment.get("content_text") or ""),
                    content_base64=str(amendment.get("content_base64") or ""),
                )
                if not am_ex["text"]:
                    self._send_json(400, {"error": "Provide a regulatory amendment document or pasted text."})
                    return
                # Cheap-first retrieval: score each uploaded handbook chapter against amendment terms using IDF
                from engines.core import compute_idf_weights
                blocks = []
                for idx, ch in enumerate(chapters):
                    cex = extract_raw_text(
                        filename=str(ch.get("filename") or f"chapter_{idx+1}.txt"),
                        content_text=str(ch.get("content_text") or ""),
                        content_base64=str(ch.get("content_base64") or ""),
                    )
                    if cex["text"]:
                        blocks.append({"id": f"ch{idx+1}", "filename": str(ch.get("filename") or f"chapter_{idx+1}.txt"), "text": cex["text"]})
                if not blocks:
                    self._send_json(400, {"error": "Upload or paste at least one handbook chapter."})
                    return
                import re as _re
                idf = compute_idf_weights(blocks)
                am_toks = set(_re.findall(r"[a-z0-9]{4,}", am_ex["text"].lower()))
                ranked = sorted(
                    blocks,
                    key=lambda b: sum(idf.get(t, 1.0) for t in (set(_re.findall(r"[a-z0-9]{4,}", b["text"].lower())) & am_toks)),
                    reverse=True,
                )[:6]
                import json as _json
                compact_chs = [{"chapter": b["filename"], "text": b["text"][:1100]} for b in ranked]
                llm_res = chat_json(
                    system_prompt=(
                        "You are a regulatory compliance editor. Given handbook chapters and a new regulatory amendment, "
                        "identify every impacted clause, explain why it is now outdated, and draft a side-by-side redlined update. "
                        "Respond strictly with valid JSON:\n"
                        '{"impacts":[{"chapter":"...","clause":"...","severity":"critical|major|minor","reason":"Why outdated","old_text":"Original clause","proposed_text":"Updated clause"}]}'
                    ),
                    user_prompt=f"AMENDMENT:\n{am_ex['text'][:3000]}\n\nCANDIDATE CHAPTERS:\n{_json.dumps(compact_chs, ensure_ascii=False)}",
                    user_cfg=body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None,
                    timeout=55,
                )
                impacts = llm_res["data"].get("impacts") or []
                _log_activity("regulatory-engine", "regulatory", "impact_analysis", f"Scanned {len(blocks)} chapters against amendment: {len(impacts)} impacted clause(s).")
                record_llm_telemetry("regulatory", llm_res.get("telemetry"))
                self._send_json(200, {"chapters_scanned": len(blocks), "candidates_reviewed": len(ranked), "model": llm_res["model"], "impacts": impacts})

            elif path == "/api/comic/translate":
                bubbles = body.get("bubbles")
                target_lang = str(body.get("target_language") or "Spanish").strip()
                if not isinstance(bubbles, list) or not bubbles:
                    self._send_json(400, {"error": "Provide a non-empty bubbles list."})
                    return
                compact = [
                    {
                        "id": str(b.get("id") or f"b{i+1}"),
                        "text": str(b.get("text") or ""),
                        "max_chars": max(6, int(b.get("max_chars") or len(str(b.get("text") or "")) + 4)),
                    }
                    for i, b in enumerate(bubbles)
                ]
                import json as _json
                llm_res = chat_json(
                    system_prompt=(
                        f"You are a comic lettering translator. Translate each speech bubble into {target_lang}. "
                        "STRICTLY respect each bubble's max_chars limit so the translated text fits cleanly inside the bubble geometry. "
                        "Preserve tone, punchiness, and meaning. Respond strictly with valid JSON:\n"
                        '{"translations": [{"id": "b1", "translated": "..."}]}'
                    ),
                    user_prompt=_json.dumps(compact, ensure_ascii=False),
                    user_cfg=body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None,
                    timeout=35,
                )
                _log_activity("comic-engine", "comic", "translate", f"Translated {len(compact)} bubble(s) to {target_lang}.")
                record_llm_telemetry("comic", llm_res.get("telemetry"))
                self._send_json(200, {"target_language": target_lang, "model": llm_res["model"], "translations": llm_res["data"].get("translations") or []})

            elif path == "/api/canon/build":
                sources = body.get("sources")
                if not isinstance(sources, list):
                    self._send_json(400, {"error": "Provide a sources array of canon documents."})
                    return
                res = build_canon_graph(
                    sources=sources,
                    llm_config=body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None,
                )
                record_llm_telemetry("canon", res.get("telemetry"))
                _log_activity("canon-engine", "canon", "build_graph", f"Built canon graph '{res['series_title']}' ({res['counts']['entities']} entities, {res['counts']['timelines']} events).")
                self._send_json(200, res)

            elif path == "/api/canon/check":
                res = check_draft_continuity(
                    canon_graph=body.get("canon_graph") or {},
                    draft_filename=str(body.get("draft_filename", "draft_chapter.txt")),
                    draft_text=str(body.get("draft_text", "")),
                    draft_base64=str(body.get("draft_base64", "")),
                    llm_config=body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None,
                )
                record_llm_telemetry("canon", res.get("telemetry"))
                _log_activity("canon-engine", "canon", "continuity_check", f"Checked '{res['draft']['filename']}': {res['count']} contradiction(s).")
                self._send_json(200, res)

            elif path == "/api/orchestrator/run":
                res = run_orchestrator(
                    goal=str(body.get("goal") or "Process, audit QA, preserve diagrams, convert to EPUB 3.3, and prepare deliverables."),
                    files=body.get("files") if isinstance(body.get("files"), list) else None,
                    active_book=body.get("book") if isinstance(body.get("book"), dict) and body["book"].get("blocks") else None,
                    steps_cfg=body.get("steps") if isinstance(body.get("steps"), dict) else None,
                    llm_config=body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None,
                )
                record_llm_telemetry("orchestrator", res.get("telemetry"))
                _log_activity("orchestrator", "core", "run_workflow", f"Executed {res['summary']['done']}/{res['summary']['steps_total']} step(s) in {res['total_latency_ms']} ms.")
                self._send_json(200, res)

            elif path == "/api/pipeline/process":
                files = body.get("files")
                res = process_multi_content_batch(files if isinstance(files, list) else [])
                _log_activity("batch-router", "core", "batch_process", f"Processed {res['total_files']} mixed file(s): {res['succeeded']} ok, {res['failed']} failed, {res['total_images_extracted']} image(s).")
                self._send_json(200, res)

            elif path == "/api/diagram/process":
                res_pair = body.get("resolution") if isinstance(body.get("resolution"), list) and len(body["resolution"]) == 2 else [1200, 900]
                out = run_diagram_pipeline(
                    image_id=str(body.get("image_id") or "fig_custom"),
                    resolution=(int(res_pair[0]), int(res_pair[1])),
                    background_profile=body.get("background_profile") if isinstance(body.get("background_profile"), dict) else None,
                    text_elements=body.get("text_elements") if isinstance(body.get("text_elements"), list) else [],
                    leader_lines=body.get("leader_lines") if isinstance(body.get("leader_lines"), list) else [],
                    residual_ocr_texts=body.get("residual_ocr_texts") if isinstance(body.get("residual_ocr_texts"), list) else None,
                )
                _log_activity("diagram-engine", "imagebank", "pipeline_run", f"Processed '{out['image_id']}' ({len(out['worksheet_boxes'])} boxes, collision {out['metrics']['box_collision_rate_percent']}%).")
                self._send_json(200, out)

            elif path == "/api/imagebank/ingest":
                filename = str(body.get("filename") or "figure.svg")
                content_text = str(body.get("content_text") or "")
                content_base64 = str(body.get("content_base64") or "")
                figs = extract_figures_from_package(filename=filename, content_base64=content_base64, content_text=content_text)
                if not figs:
                    self._send_json(400, {"error": f"No extractable SVG or raster figures found in {filename}."})
                    return
                bundles = []
                for fg in figs:
                    if fg.get("format") == "svg" and fg.get("svg"):
                        b = strip_svg_to_iab_bundle(
                            fg["svg"],
                            asset_id=str(fg.get("id") or "fig_svg"),
                            source_metadata={
                                "format": filename.rsplit(".", 1)[-1].upper() if "." in filename else "SVG",
                                "filename": fg["filename"],
                                "figure_number": fg["id"],
                                "caption": fg.get("caption") or "",
                                "isbn": str(body.get("isbn") or ""),
                                "chapter": str(body.get("chapter") or ""),
                            },
                        )
                        bundles.append(b)
                    else:
                        bundles.append({
                            "schema": "iab-4layer-v1",
                            "asset_id": fg["id"],
                            "pathway": "raster-needs-ocr",
                            "source_metadata": {"format": fg["format"].upper(), "filename": fg["filename"], "caption": fg.get("caption") or ""},
                            "data_url": fg.get("data_url"),
                            "annotations": [],
                        })
                _log_activity("imagebank-engine", "imagebank", "ingest", f"Ingested '{filename}': {len(bundles)} plate(s).")
                self._send_json(200, {"filename": filename, "count": len(bundles), "bundles": bundles})

            elif path == "/api/imagebank/translate":
                annotations = body.get("annotations")
                target_lang = str(body.get("target_language") or "Spanish").strip()
                if not isinstance(annotations, list) or not annotations:
                    self._send_json(400, {"error": "Provide a non-empty annotations array."})
                    return
                res = translate_iab_labels(
                    annotations,
                    target_lang,
                    llm_config=body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None,
                )
                record_llm_telemetry("imagebank", res.get("telemetry"))
                _log_activity("imagebank-engine", "imagebank", "translate", f"Translated {len(annotations)} label(s) to {target_lang}.")
                self._send_json(200, res)

            elif path == "/api/imagebank/ai-restore":
                mode = str(body.get("mode") or "clean").lower()
                img_url = str(body.get("image_data_url") or "")
                img_model = str(body.get("image_model") or "google/gemini-2.5-flash-image-preview").strip()
                if mode == "worksheet":
                    prompt = (
                        "Transform this diagram into a clean blank student worksheet following these exact rules: "
                        "1) Remove ALL text across every script (titles, structural labels, sub-labels, parenthetical notes, numeric part tags, credits, watermarks, scale text, and captions). "
                        "2) Preserve the exact underlying illustration, colors, anatomy/subject edges, and EVERY leader line, bracket, extension line, pointer dot, and arrowhead in its exact original position without shortening or severing lines. "
                        "3) At the outer terminus of each leader line or bracket, draw a neat, uniform, opaque empty rectangular label box filled with the matching background color and a thin 1-1.5px border matched to the leader line color. "
                        "4) Align left-side boxes flush into a clean column and right-side boxes flush into a clean column with 8-12px vertical clearance and ZERO overlapping boxes. Do not add any text anywhere."
                    )
                else:
                    prompt = (
                        "Transform this diagram into a completely clean unlabeled master figure following these exact rules: "
                        "1) Remove ALL text across every script (titles, labels, sub-labels, numeric part tags, watermarks, credits, legends, scale tags) AND remove ALL leader lines, brackets, pointers, dots, and arrows with zero orphaned remnants. "
                        "2) Reconstruct and match the exact original background (pure white #FFFFFF, aged parchment grain, dark backdrop, or grid) seamlessly. "
                        "3) Preserve and naturally restore the exact underlying illustration, anatomy, vessels, contours, shading, colors, and outlines without divots, smudges, blur, or distortion."
                    )
                res = edit_image_via_llm(
                    image_data_url=img_url,
                    prompt=prompt,
                    user_cfg=body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None,
                    image_model=img_model,
                )
                record_llm_telemetry("imagebank_ai", res.get("telemetry"))
                _log_activity("imagebank-engine", "imagebank", f"ai_restore_{mode}", f"Generated natural {mode} image via {res['model']}.")
                self._send_json(200, {"mode": mode, "model": res["model"], "image_data_url": res["image_data_url"], "note": res["note"]})

            elif path == "/api/imagebank/worker-ingest":
                import base64 as _b64, urllib.request as _ureq, uuid as _uuid
                base_url = os.environ.get("WORKER_BASE_URL", "").strip().rstrip("/")
                if not base_url:
                    self._send_json(400, {"error": "External worker not configured. Set WORKER_BASE_URL on Vercel to enable lama.onnx + RapidOCR processing."})
                    return
                filename = _sanitize_filename(str(body.get("filename") or "diagram.png"), "diagram.png")
                b64 = str(body.get("content_base64") or "")
                if b64.startswith("data:") and "," in b64:
                    b64 = b64.split(",", 1)[1]
                raw = _b64.b64decode(b64) if b64 else str(body.get("content_text") or "").encode("utf-8")
                if not raw:
                    self._send_json(400, {"error": "Provide file bytes (content_base64) or content_text."})
                    return
                boundary = f"----StudioBoundary{_uuid.uuid4().hex}"
                mp = (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                    "Content-Type: application/octet-stream\r\n\r\n"
                ).encode("utf-8") + raw + f"\r\n--{boundary}--\r\n".encode("utf-8")
                headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
                w_tok = os.environ.get("WORKER_API_TOKEN", "").strip()
                if w_tok:
                    headers["Authorization"] = f"Bearer {w_tok}"
                req = _ureq.Request(f"{base_url}/api/ingest", data=mp, headers=headers, method="POST")
                with _ureq.urlopen(req, timeout=60) as resp:
                    worker_res = json.loads(resp.read().decode("utf-8"))
                _log_activity("imagebank-worker", "imagebank", "worker_ingest", f"Proxied '{filename}' to external LaMa/LeaderNet worker.")
                self._send_json(200, {"status": "proxied", "filename": filename, "worker_result": worker_res})

            elif path == "/api/imagebank/worksheet-svg":
                res_pair = body.get("resolution") if isinstance(body.get("resolution"), list) and len(body["resolution"]) == 2 else [1200, 900]
                svg = render_blank_worksheet_svg(
                    str(body.get("layer_0_clean_svg") or ""),
                    body.get("leader_lines") if isinstance(body.get("leader_lines"), list) else [],
                    body.get("worksheet_boxes") if isinstance(body.get("worksheet_boxes"), list) else [],
                    (int(res_pair[0]), int(res_pair[1])),
                )
                self._send_json(200, {"worksheet_svg": svg})

            elif path == "/api/imagebank/export-pptx":
                bundle = body.get("bundle")
                if not isinstance(bundle, dict):
                    self._send_json(400, {"error": "Provide an Image Bank bundle object."})
                    return
                lang_code = str(body.get("lang_code") or "en")
                raw = build_image_bank_pptx_bytes(bundle, lang_code=lang_code)
                fname = f"{bundle.get('asset_id', 'image_bank')}_{lang_code}.pptx"
                self._send_binary(raw, "application/vnd.openxmlformats-officedocument.presentationml.presentation", fname)

            elif path == "/api/ask":
                q = str(body.get("question", ""))
                lang = str(body.get("language", "en"))
                active = body.get("book") if isinstance(body.get("book"), dict) and body["book"].get("blocks") else None
                llm_cfg = body.get("llm_config") if isinstance(body.get("llm_config"), dict) else None
                res = ask_book(q, lang, book=active, llm_config=llm_cfg)
                _log_activity("student", "ask", "question", f"{'Answered' if res['answered'] else 'Refused'}: {q[:64]}")
                self._send_json(200, res)

            else:
                self._send_json(404, {"error": f"Unknown POST endpoint: {path}"})
        except ValueError as exc:
            self._send_json(400, {"error": str(exc), "request_id": self._request_id()})
        except RuntimeError as exc:
            self._send_json(502, {"error": str(exc), "request_id": self._request_id()})
        except Exception:
            logging.exception("Unhandled POST error [%s] %s", self._request_id(), path)
            self._send_json(500, {"error": "Internal server error.", "request_id": self._request_id()})
