"""Vercel Python Serverless API handler for AI Content Studio.

Routes:
  GET  /api/health
  GET  /api/overview
  GET  /api/qa/selftest
  POST /api/qa/compare
  POST /api/qa/resolve
  POST /api/qa/undo
  GET  /api/figures
  POST /api/conversion/preflight
  POST /api/conversion/run
  GET  /api/conversion/epub-fix
  GET  /api/courseware
  POST /api/courseware/create
  POST /api/courseware/export-scorm
  POST /api/courseware/robot
  GET  /api/audio
  POST /api/ask
  GET  /api/ask/insights
"""

from __future__ import annotations

import copy
import json
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.ask_engine import ask_book, get_insights
from engines.audio_engine import get_audio_overview
from engines.conversion_engine import convert_book, demo_epub_find_and_fix, preflight
from engines.core import SAMPLE_BOOK, compute_book_fingerprint, make_activity
from engines.courseware_engine import build_scorm_zip_bytes, create_course, get_courseware_overview, run_courseware_robot
from engines.figure_engine import build_figure_package
from engines.qa_engine import compare_books, run_planted_error_self_test

# In-memory session state (ephemeral on serverless cold start; persisted in client URL/state too)
_RESOLVED_FPS: set[str] = set()
_ACTIVITY_LOG = [
    make_activity("system", "core", "lock_source", f"Locked {SAMPLE_BOOK['chapter']} ({compute_book_fingerprint(SAMPLE_BOOK)['fingerprint']})."),
    make_activity("qa-engine", "qa", "selftest_ready", "20-error planted QA benchmark ready."),
    make_activity("figure-engine", "figure", "layers_built", "Prepared Figure 9.1 (8 labels, 2+2N=18 versions, 0 pixels changed outside mask)."),
]


def _make_sample_delivery() -> dict:
    """Create a realistic draft output with 4 illustrative differences (inspired by plan findings)."""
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


class handler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(raw)

    def _read_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return {}

    def do_OPTIONS(self) -> None:
        self._send_json(200, {"ok": True})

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

    def do_GET(self) -> None:
        path = self._resolve_path()
        try:
            if path == "/api/health":
                self._send_json(200, {"status": "ok", "runtime": "python", "engines": 6})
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
            elif path == "/api/qa/selftest":
                res = run_planted_error_self_test()
                _ACTIVITY_LOG.insert(0, make_activity("qa-engine", "qa", "selftest_run", f"Caught {res['detected']}/{res['planted_total']} planted errors, {res['false_alarms']} false alarms."))
                self._send_json(200, res)
            elif path == "/api/figures":
                self._send_json(200, build_figure_package())
            elif path == "/api/conversion/epub-fix":
                res = demo_epub_find_and_fix()
                _ACTIVITY_LOG.insert(0, make_activity("conversion-engine", "conversion", "epub_fix", f"Repaired {res['errors_before']} EPUB defects. Book text SHA-256 unchanged: {res['text_unchanged_proof']['identical']}."))
                self._send_json(200, res)
            elif path == "/api/courseware":
                self._send_json(200, get_courseware_overview())
            elif path == "/api/audio":
                self._send_json(200, get_audio_overview())
            elif path == "/api/ask/insights":
                self._send_json(200, get_insights())
            else:
                self._send_json(404, {"error": f"Unknown GET endpoint: {path}"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})

    def do_POST(self) -> None:
        path = self._resolve_path()
        body = self._read_body()
        try:
            if path == "/api/qa/compare":
                run_std = bool(body.get("standards", True))
                resolved = set(body.get("resolved_fingerprints", _RESOLVED_FPS))
                mode = body.get("mode", "draft")
                target = copy.deepcopy(SAMPLE_BOOK) if mode == "clean" else _make_sample_delivery()
                res = compare_books(SAMPLE_BOOK, target, resolved_fingerprints=resolved, run_standards=run_std)
                self._send_json(200, res)
            elif path == "/api/qa/resolve":
                fp = str(body.get("fingerprint", "")).strip()
                reason = str(body.get("reason", "Expected difference approved by editor")).strip()
                if fp:
                    _RESOLVED_FPS.add(fp)
                    _ACTIVITY_LOG.insert(0, make_activity("editor", "qa", "resolve", f"Resolved {fp[:8]}: {reason}"))
                self._send_json(200, {"ok": True, "resolved_fingerprints": sorted(_RESOLVED_FPS), "activity": _ACTIVITY_LOG[:15]})
            elif path == "/api/qa/undo":
                fp = str(body.get("fingerprint", "")).strip()
                if fp and fp in _RESOLVED_FPS:
                    _RESOLVED_FPS.remove(fp)
                    _ACTIVITY_LOG.insert(0, make_activity("editor", "qa", "undo_resolve", f"Re-opened defect {fp[:8]}."))
                self._send_json(200, {"ok": True, "resolved_fingerprints": sorted(_RESOLVED_FPS), "activity": _ACTIVITY_LOG[:15]})
            elif path == "/api/conversion/preflight":
                fmt = str(body.get("target", "EPUB"))
                self._send_json(200, preflight(SAMPLE_BOOK, fmt))
            elif path == "/api/conversion/run":
                fmt = str(body.get("target", "EPUB"))
                res = convert_book(SAMPLE_BOOK, fmt)
                _ACTIVITY_LOG.insert(0, make_activity("conversion-engine", "conversion", "convert", f"Converted {SAMPLE_BOOK['id']} to {res['target_format']} ({res['fidelity_percent']}% block fidelity)."))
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
                )
                _ACTIVITY_LOG.insert(0, make_activity("courseware-engine", "courseware", "create_course", f"Created LMS-ready course '{course['title']}' ({course['standard']}, {len(course['modules'])} modules)."))
                self._send_json(200, course)
            elif path == "/api/courseware/export-scorm":
                course = body.get("course")
                if not isinstance(course, dict) or not course.get("modules"):
                    self._send_json(400, {"error": "Valid course object is required."})
                    return
                std = str(body.get("standard", course.get("standard", "SCORM 1.2")))
                raw = build_scorm_zip_bytes(course, std)
                fname = f"{course.get('id', 'course')}.zip"
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(raw)
            elif path == "/api/courseware/robot":
                std = str(body.get("standard", "SCORM 1.2"))
                quiz = body.get("quiz")
                cid = str(body.get("course_id", "cw-cardiac-101"))
                res = run_courseware_robot(std, quiz=quiz if isinstance(quiz, list) else None, course_id=cid)
                _ACTIVITY_LOG.insert(0, make_activity("courseware-engine", "courseware", "robot_test", f"Tested {res['paths_tested']} paths under {std} for {cid}: {res['paths_passed']} passed."))
                self._send_json(200, res)
            elif path == "/api/ask":
                q = str(body.get("question", ""))
                lang = str(body.get("language", "en"))
                res = ask_book(q, lang)
                _ACTIVITY_LOG.insert(0, make_activity("student", "ask", "question", f"{'Answered' if res['answered'] else 'Refused'}: {q[:64]}"))
                self._send_json(200, res)
            else:
                self._send_json(404, {"error": f"Unknown POST endpoint: {path}"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})
