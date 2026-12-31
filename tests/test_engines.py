"""End-to-end verification tests for all six AI Content Studio engines."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engines.ask_engine import ask_book, get_insights
from engines.audio_engine import get_audio_overview
from engines.conversion_engine import convert_book, demo_epub_find_and_fix, preflight
from engines.core import SAMPLE_BOOK, make_defect
from engines.courseware_engine import get_courseware_overview, run_courseware_robot
from engines.figure_engine import build_figure_package
from engines.qa_engine import run_planted_error_self_test


def test_evidence_rule():
    try:
        make_defect(engine="qa", check="x", severity="major", found_by="code", message="no proof", evidence={})
        raise AssertionError("Defect without evidence must be rejected")
    except ValueError:
        pass


def test_qa_selftest():
    res = run_planted_error_self_test()
    assert res["planted_total"] == 20
    assert res["detected"] >= 18, f"Expected >=18 detected, got {res['detected']}"
    assert res["false_alarms"] <= 3, f"Expected <=3 false alarms, got {res['false_alarms']}"
    assert res["health_score_on_clean"] == 100
    print(f"QA self-test PASS: {res['detected']}/{res['planted_total']} caught, {res['false_alarms']} false alarms")


def test_figure_engine():
    pkg = build_figure_package()
    assert pkg["counts"]["versions_total"] == 2 + 2 * pkg["counts"]["removable_labels"]
    assert pkg["proof"]["outside_mask_changed_pixels"] == 0
    assert pkg["proof"]["artwork_redrawn"] is False
    assert len(pkg["answer_leaks"]) >= 1
    assert len(pkg["quiz"]) == pkg["counts"]["removable_labels"]
    print(f"Figure engine PASS: {pkg['counts']['versions_total']} versions, {len(pkg['answer_leaks'])} leak flagged")


def test_conversion_and_epub_fix():
    pf = preflight(SAMPLE_BOOK, "EPUB")
    assert len(pf["findings"]) >= 2
    for fmt in ("EPUB", "HTML", "XML", "MD", "TXT"):
        c = convert_book(SAMPLE_BOOK, fmt)
        assert c["fidelity_percent"] == 100.0
    fix = demo_epub_find_and_fix()
    assert fix["errors_before"] == 5
    assert fix["errors_after"] == 0
    assert fix["text_unchanged_proof"]["identical"] is True
    print("Conversion & EPUB fix PASS: 5/5 repaired, SHA-256 prose identical")


def test_courseware():
    cw = get_courseware_overview()
    assert len(cw["courses"]) == 3
    for std in ("SCORM 1.2", "SCORM 2004"):
        r = run_courseware_robot(std)
        assert r["paths_passed"] == r["paths_tested"]
    print("Courseware engine PASS: SCORM 1.2 & 2004 robot paths verified")


def test_audio():
    a = get_audio_overview()
    assert a["tracks_count"] == 6
    assert a["unsupported_claims_total"] == 0
    print("Audio engine PASS: 6 tracks, 0 unsupported claims")


def test_ask_the_book():
    ok = ask_book("Why does blood flow only one way through the heart?")
    assert ok["answered"] is True
    assert len(ok["citations"]) >= 1
    assert ok["figure_highlight"] is not None

    refuse = ask_book("How do coronary artery stents work during surgery?")
    assert refuse["answered"] is False
    assert refuse["refusal_reason"] == "not_in_book"

    med = ask_book("I have chest pain what medicine should I take?")
    assert med["answered"] is False
    assert med["refusal_reason"] == "medical_safety"

    ins = get_insights()
    assert ins["total_questions"] >= 3
    print("Ask-the-book PASS: grounded citation + honest refusal + safety refusal")


if __name__ == "__main__":
    test_evidence_rule()
    test_qa_selftest()
    test_figure_engine()
    test_conversion_and_epub_fix()
    test_courseware()
    test_audio()
    test_ask_the_book()
    print("ALL ENGINE TESTS PASSED")
