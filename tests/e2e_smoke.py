"""End-to-end HTTP smoke test against a live URL or local server.

Usage:
  python3 tests/e2e_smoke.py https://ai-content-studio-two-woad.vercel.app
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

PAGES = [
    "/", "/orchestrator.html", "/qa.html", "/figure.html", "/imagebank.html", "/convert.html", "/jats.html",
    "/courseware.html", "/simulator.html", "/audio.html", "/ask.html",
    "/canon.html", "/widget.html", "/comic.html", "/narrator.html", "/regulatory.html",
]


def main() -> None:
    base = (sys.argv[1] if len(sys.argv) > 1 else "https://ai-content-studio-two-woad.vercel.app").rstrip("/")
    for p in PAGES:
        with urllib.request.urlopen(base + p, timeout=15) as r:
            assert r.status == 200, f"{p} -> HTTP {r.status}"
    print(f"PAGES PASS: {len(PAGES)}/{len(PAGES)} returned HTTP 200")

    # HEAD security headers
    req = urllib.request.Request(base + "/api/health", method="HEAD")
    with urllib.request.urlopen(req, timeout=15) as r:
        assert r.headers.get("X-Content-Type-Options") == "nosniff"
        assert r.headers.get("X-Frame-Options") == "DENY"
    print("HEADERS PASS: nosniff + X-Frame-Options DENY on HEAD")

    # SSRF block
    req = urllib.request.Request(
        base + "/api/llm/test",
        data=json.dumps({"llm_config": {"api_key": "x", "base_url": "https://169.254.169.254/latest"}}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        urllib.request.urlopen(req, timeout=15)
        raise AssertionError("SSRF URL should have been blocked!")
    except urllib.error.HTTPError as e:
        assert e.code == 400
    print("SSRF PASS: blocked metadata IP literal with HTTP 400")

    # Core APIs
    with urllib.request.urlopen(base + "/api/qa/selftest", timeout=15) as r:
        d = json.loads(r.read().decode("utf-8"))
        assert d["detected"] == 20 and d["false_alarms"] == 0
    with urllib.request.urlopen(base + "/api/delivery/package", timeout=15) as r:
        d = json.loads(r.read().decode("utf-8"))
        assert "measured_telemetry" in d
    with urllib.request.urlopen(base + "/api/ask/quiz-me", timeout=15) as r:
        d = json.loads(r.read().decode("utf-8"))
        assert len(d["questions"][0]["answer"]) >= 5 and "______" in d["questions"][0]["prompt"]
    print("API PASS: QA 20/20, delivery telemetry present, Quiz-Me quality verified")


if __name__ == "__main__":
    main()
