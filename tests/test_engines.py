"""End-to-end verification tests for all six AI Content Studio engines."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engines.ask_engine import ask_book, get_insights
from engines.audio_engine import check_claims_against_source, get_audio_overview
from engines.conversion_engine import convert_book, demo_epub_find_and_fix, preflight, repair_xhtml
from engines.core import SAMPLE_BOOK, make_defect, parse_text_to_book_model
from engines.courseware_engine import build_qti21_zip_bytes, build_scorm_zip_bytes, create_course, get_courseware_overview, run_courseware_robot
from engines.figure_engine import build_figure_package, classify_ocr_items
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
    assert res["detected"] == 20, f"Expected 20/20 detected, got {res['detected']}"
    assert res["false_alarms"] == 0, f"Expected 0 false alarms, got {res['false_alarms']}"
    assert res["health_score_on_clean"] == 100

    # Verify word-level diff evidence + defect grouping + markdown pipe table parser
    from engines.core import compute_word_diff
    wd = compute_word_diff("Left ventricle wall is 12 mm thick", "Left ventricle wall is 15 mm thick")
    assert wd["removed_snippets"] == ["12"] and wd["added_snippets"] == ["15"]
    md_book = parse_text_to_book_model(
        text="# Tables\n\n| Chamber | mm |\n| --- | --- |\n| Left | 12 |\n| Right | 4 |",
        title="MD Tables",
        filename="t.md",
    )
    tbls = [b for b in md_book["blocks"] if b["type"] == "table"]
    assert len(tbls) == 1 and len(tbls[0]["rows"]) == 2
    print(f"QA self-test PASS: {res['detected']}/{res['planted_total']} caught, {res['false_alarms']} false alarms + word diff & MD table parser")


def test_figure_engine():
    pkg = build_figure_package("fig-9-1")
    assert pkg["counts"]["versions_total"] == 2 + 2 * pkg["counts"]["removable_labels"]
    assert pkg["proof"]["outside_mask_changed_pixels"] == 0
    assert pkg["proof"]["artwork_redrawn"] is False
    assert len(pkg["answer_leaks"]) >= 1
    assert len(pkg["quiz"]) == pkg["counts"]["removable_labels"]

    pkg2 = build_figure_package("fig-9-2")
    assert pkg2["counts"]["removable_labels"] == 5
    assert pkg2["counts"]["versions_total"] == 12

    ocr_pkg = classify_ocr_items([
        {"text": "Left atrium", "box": [100, 120, 220, 148], "confidence": 94},
        {"text": "Anterior view", "box": [20, 20, 140, 42], "confidence": 98},
        {"text": "SUPERIOR", "box": [310, 16, 390, 36], "confidence": 96},
        {"text": "Key: Red = Left atrium", "box": [20, 430, 280, 456], "confidence": 91},
        {"text": "CC BY 4.0", "box": [500, 430, 620, 456], "confidence": 99},
    ], image_name="sample-heart.png")
    assert ocr_pkg["counts"]["removable_labels"] == 1
    assert ocr_pkg["counts"]["kept_items"] == 4
    assert len(ocr_pkg["answer_leaks"]) == 1
    print(f"Figure engine PASS: Heart ({pkg['counts']['versions_total']}), Lungs ({pkg2['counts']['versions_total']}), OCR classifier ({ocr_pkg['counts']['removable_labels']} removed, {ocr_pkg['counts']['kept_items']} kept, leak caught)")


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

    dyn = repair_xhtml("<html><body><h1>Title</h1><h3>Jump</h3><img src='a.png' /><a href='#bad'>Link</a></body></html>")
    assert dyn["errors_before"] >= 4
    assert dyn["text_unchanged_proof"]["identical"] is True
    print("Conversion & EPUB fix PASS: demo + dynamic XHTML repair, SHA-256 prose identical")


def test_courseware():
    import base64, io, zipfile

    cw = get_courseware_overview()
    assert len(cw["courses"]) == 3
    for std in ("SCORM 1.2", "SCORM 2004"):
        r = run_courseware_robot(std)
        assert r["paths_passed"] == r["paths_tested"]

    # Prompt-based course creation MUST require an LLM API key (zero hardcoded domain curricula)
    import unittest.mock as mock
    try:
        create_course(mode="prompt", prompt="computer beginners course", standard="SCORM 1.2", modules_count=3)
        raise AssertionError("Prompt mode must fail honestly when no LLM API key is configured")
    except ValueError as exc:
        assert "API key" in str(exc)

    fake_llm = {
        "model": "openai/gpt-4o-mini",
        "base_url": "https://openrouter.ai/api/v1",
        "data": {
            "title": "Dynamic LLM Course",
            "objectives": ["Learn A", "Apply B"],
            "modules": [
                {"title": "Intro", "duration_min": 10, "summary": "Dynamic summary 1.", "key_points": ["Key 1"]},
                {"title": "Practice", "duration_min": 12, "summary": "Dynamic summary 2.", "key_points": ["Key 2"]},
            ],
            "quiz": [
                {"question": "What is A?", "options": ["Alpha", "Beta", "Gamma"], "answer": "Alpha", "rationale": "A is Alpha."},
            ],
        },
    }
    with mock.patch("engines.courseware_engine.chat_json", return_value=fake_llm):
        p_course = create_course(
            mode="prompt",
            prompt="Any arbitrary topic generated live by LLM",
            standard="SCORM 1.2",
            modules_count=2,
            llm_config={"api_key": "test-key", "model": "openai/gpt-4o-mini"},
        )
    assert p_course["title"] == "Dynamic LLM Course"
    assert len(p_course["modules"]) == 2
    assert p_course["robot"]["paths_passed"] == 3
    assert "<manifest" in p_course["manifest_xml"]

    # Document-based course creation (HTML)
    h_course = create_course(
        mode="file",
        filename="heart-basics.html",
        content_text="<h1>Heart Valves</h1><p>Blood flows in one direction through the heart because valves prevent backflow during contraction.</p><p>The left ventricle has a thick wall of 12 mm to pump oxygenated blood through the aorta.</p>",
        standard="SCORM 2004",
        modules_count=2,
    )
    assert h_course["extraction"]["format"] == "HTML"
    assert h_course["robot"]["paths_passed"] == 3

    # Real EPUB zip extraction
    epub_buf = io.BytesIO()
    with zipfile.ZipFile(epub_buf, "w") as zf:
        zf.writestr("OEBPS/ch01.xhtml", "<html><body><h1>Circulation</h1><p>Deoxygenated blood enters the right atrium from the superior vena cava and moves to the lungs for gas exchange.</p></body></html>")
    epub_b64 = base64.b64encode(epub_buf.getvalue()).decode("ascii")
    e_course = create_course(mode="file", filename="sample.epub", content_base64=epub_b64, standard="SCORM 1.2", modules_count=2)
    assert e_course["extraction"]["method"] == "epub-zip-xhtml"
    assert e_course["extraction"]["char_count"] > 40

    # Real downloadable SCORM .zip & QTI 2.1 .zip verification
    zbytes = build_scorm_zip_bytes(p_course, "SCORM 1.2")
    with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
        names = set(zf.namelist())
        assert {"imsmanifest.xml", "index.html", "course.json"} <= names
    qbytes = build_qti21_zip_bytes(p_course)
    with zipfile.ZipFile(io.BytesIO(qbytes)) as zf:
        qnames = set(zf.namelist())
        assert "imsmanifest.xml" in qnames and "item_1.xml" in qnames
    print("Courseware engine PASS: prompt + HTML + EPUB creator, SCORM 1.2/2004 + QTI 2.1 zip & robot verified")


def test_audio():
    a = get_audio_overview()
    assert a["tracks_count"] == 6
    assert a["unsupported_claims_total"] == 0
    bad_claim = check_claims_against_source("The left ventricle wall is 99 mm thick.", "The left ventricle wall is 12 mm thick.")
    assert bad_claim["unsupported"] == 1 and "99" in bad_claim["unsupported_numbers"]
    print("Audio engine PASS: 6 tracks, 0 unsupported claims + live claim checker caught wrong number")
    from engines.audio_engine import generate_vtt_subtitles
    vtt = generate_vtt_subtitles("The heart pumps blood. It has four chambers.", wpm=150)
    assert vtt.startswith("WEBVTT") and "-->" in vtt and "00:00:00.000" in vtt
    print("AUDIO WEBVTT EXPORT PASS")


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

    custom_book = parse_text_to_book_model(
        text="# Solar Energy\n\nSolar panels convert photons directly into direct current electricity using silicon cells.",
        title="Physics Notes",
        filename="solar.md",
    )
    dyn_ans = ask_book("How do solar panels produce electricity?", book=custom_book)
    assert dyn_ans["answered"] is True and "silicon" in dyn_ans["answer"].lower()
    print("Ask-the-book PASS: grounded citation + honest refusal + safety refusal + dynamic book RAG")


if __name__ == "__main__":
    test_evidence_rule()
    test_qa_selftest()
    test_figure_engine()
    test_conversion_and_epub_fix()
    test_courseware()
    test_audio()
    test_ask_the_book()

    # Advanced core checks across all 6 engines
    from engines.qa_engine import align_moved_blocks, suggest_standing_rules
    assert len(suggest_standing_rules(["missing-alt-text"] * 3)) == 1
    aligned = align_moved_blocks(
        [{"id": "p-1", "text": "The left ventricle pumps blood into the aorta."}],
        [{"id": "p-99", "text": "The left ventricle pumps blood into the aorta."}],
    )
    assert len(aligned) == 1 and aligned[0]["similarity_percent"] == 100.0

    from engines.conversion_engine import compute_conversion_fidelity, table_block_to_csv
    assert compute_conversion_fidelity(SAMPLE_BOOK, " ".join(b["text"] for b in SAMPLE_BOOK["blocks"]))["fidelity_percent"] == 100.0
    csv_out = table_block_to_csv({"headers": ["A", "B"], "rows": [["1", "2"]]})
    assert "A,B" in csv_out and "1,2" in csv_out

    xapi_robot = run_courseware_robot("xAPI")
    assert xapi_robot["paths_passed"] == 3 and "verb" in xapi_robot["results"][0]["lms_packet"]

    from engines.audio_engine import generate_sentence_timings
    timings = generate_sentence_timings("First sentence here. Second sentence follows.")
    assert len(timings) == 2 and timings[1]["start"] >= timings[0]["end"]

    from engines.ask_engine import generate_quiz_me
    qm = generate_quiz_me(SAMPLE_BOOK, count=2)
    assert len(qm) == 2 and "______" in qm[0]["prompt"]

    # Courseware-to-Interactive Simulator Converter (.pptx extraction + branching SCORM/xAPI zip)
    import base64, io, zipfile, unittest.mock as mock
    from engines.core import extract_raw_text
    from engines.courseware_engine import build_simulator_zip_bytes, create_simulator_from_source

    pptx_buf = io.BytesIO()
    with zipfile.ZipFile(pptx_buf, "w") as zf:
        zf.writestr("ppt/slides/slide1.xml", "<p:sld><a:t>Triage Protocol</a:t><a:t>Check airway first.</a:t></p:sld>")
        zf.writestr("ppt/slides/slide2.xml", "<p:sld><a:t>Administer oxygen if SpO2 is below 94%.</a:t></p:sld>")
    pptx_b64 = base64.b64encode(pptx_buf.getvalue()).decode("ascii")
    ex = extract_raw_text(filename="triage.pptx", content_base64=pptx_b64)
    assert ex["extraction_method"] == "pptx-zip-slides" and "SpO2" in ex["text"]

    fake_sim_llm = {
        "model": "openai/gpt-4o-mini",
        "base_url": "https://openrouter.ai/api/v1",
        "telemetry": {"latency_ms": 120, "total_tokens": 300},
        "data": {
            "title": "Emergency Triage Simulator",
            "scenario_premise": "You are the on-call nurse triaging a patient.",
            "micro_lessons": [{"id": "ml1", "title": "Airway first", "duration_min": 3, "takeaway": "Assess airway before other steps."}],
            "start_node_id": "n1",
            "nodes": [
                {"id": "n1", "prompt": "Patient arrives breathless. First step?", "is_terminal": False, "choices": [
                    {"label": "Check airway and SpO2", "next_node_id": "n2", "score_delta": 100, "feedback": "Correct priority."},
                    {"label": "Delay assessment", "next_node_id": "n2", "score_delta": 20, "feedback": "Unsafe delay."},
                ]},
                {"id": "n2", "prompt": "Case complete.", "is_terminal": True, "outcome": "mastery", "choices": []},
            ],
        },
    }
    with mock.patch("engines.courseware_engine.chat_json", return_value=fake_sim_llm):
        sim = create_simulator_from_source(filename="triage.pptx", content_base64=pptx_b64, standard="SCORM 2004", llm_config={"api_key": "test"})
    assert sim["source"]["format"] == "PPTX" and len(sim["nodes"]) == 2
    sz = build_simulator_zip_bytes(sim, "xAPI")
    with zipfile.ZipFile(io.BytesIO(sz)) as zf:
        assert {"imsmanifest.xml", "index.html", "simulator.json", "xapi-statement-sample.json"} <= set(zf.namelist())
        assert "Emergency Triage Simulator" in zf.read("index.html").decode("utf-8")

    print("SIMULATOR CONVERTER PASS (PPTX zip extraction + LLM branching tree + SCORM/xAPI zip)")

    # DOCX -> JATS XML tagger & deterministic validator
    from engines.jats_engine import assemble_jats_xml, tag_manuscript_to_jats, validate_jats_xml
    docx_buf = io.BytesIO()
    with zipfile.ZipFile(docx_buf, "w") as zf:
        zf.writestr("word/document.xml", "<w:document><w:body><w:p><w:r><w:t>Climate Effects on Coral</w:t></w:r></w:p><w:p><w:r><w:t>Jane Doe, Marine Lab</w:t></w:r></w:p></w:body></w:document>")
    docx_b64 = base64.b64encode(docx_buf.getvalue()).decode("ascii")
    dx = extract_raw_text(filename="paper.docx", content_base64=docx_b64)
    assert dx["extraction_method"] == "docx-zip-xml" and "Coral" in dx["text"]

    fake_jats_llm = {
        "model": "openai/gpt-4o-mini",
        "base_url": "https://openrouter.ai/api/v1",
        "telemetry": {"latency_ms": 110, "total_tokens": 250},
        "data": {
            "title": "Climate Effects on Coral",
            "abstract": "Study of reef warming.",
            "authors": [{"given_names": "Jane", "surname": "Doe", "aff_id": "aff1", "confidence": 0.94}],
            "affiliations": [{"id": "aff1", "text": "Marine Lab, University", "confidence": 0.68}],
            "sections": [{"title": "Introduction", "body": "Coral bleaching increases with temperature.", "confidence": 0.92}],
            "tables": [{"caption": "Temp summary", "headers": ["Year", "C"], "rows": [["2025", "29.1"]], "confidence": 0.70}],
            "references": [{"id": "ref1", "text": "Smith et al., 2024.", "confidence": 0.89}],
        },
    }
    with mock.patch("engines.jats_engine.chat_json", return_value=fake_jats_llm):
        jats_res = tag_manuscript_to_jats(filename="paper.docx", content_base64=docx_b64, llm_config={"api_key": "test"})
    assert jats_res["validation"]["valid"] is True
    assert jats_res["low_confidence_count"] == 2
    bad_v = validate_jats_xml('<article><front><article-meta><title-group><article-title>T</article-title></title-group><contrib-group><contrib><xref rid="missing"/></contrib></contrib-group></article-meta></front><body></body></article>')
    assert bad_v["valid"] is False and any(e["code"] == "dangling-rid" for e in bad_v["errors"])
    print("JATS ENGINE PASS (DOCX extraction + XML validation + dangling-rid catch + low-conf flagging)")

    # Universal bidirectional binary round-trips: DOCX, PPTX, EPUB, PDF, JSON, CSV, RST, TEX, RTF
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
    for ext, writer in [
        ("docx", build_docx_bytes),
        ("pptx", build_pptx_bytes),
        ("epub", build_epub_bytes),
        ("pdf", build_pdf_bytes),
        ("json", build_json_bytes),
        ("csv", build_csv_bytes),
        ("rst", build_rst_bytes),
        ("tex", build_tex_bytes),
        ("rtf", build_rtf_bytes),
    ]:
        blob = writer(SAMPLE_BOOK)
        b64 = base64.b64encode(blob).decode("ascii")
        rt = extract_raw_text(filename=f"roundtrip.{ext}", content_base64=b64)
        assert rt["char_count"] > 100 and "mitral" in rt["text"].lower(), f"Round-trip failed for {ext}: {rt['char_count']}"
    print("UNIVERSAL 13-FORMAT ROUND-TRIP PASS (DOCX/PPTX/EPUB/PDF/JSON/CSV/RST/TEX/RTF + HTML/XML/MD/TXT)")

    # Web & publishing content QA audit
    from engines.qa_engine import audit_web_content_qa
    web_res = audit_web_content_qa(
        '<html><body><h1>One</h1><h1>Two</h1><h3>Skip</h3>'
        '<div id="x"></div><div id="x"></div>'
        '<a href="">Empty</a><a href="http://insecure.example">HTTP</a>'
        '<img src="a.png" /><img src="b.png" alt="image" />'
        '<table><tr><td>no header</td></tr></table>'
        '<p>Lorem ipsum â€™ TODO: fix</p></body></html>'
    )
    found_checks = {d["check"] for d in web_res["defects"]}
    for must in ("missing-lang", "missing-title", "duplicate-id", "empty-link", "insecure-http-link", "missing-alt-text", "placeholder-alt-text", "multiple-h1", "heading-order-skip", "table-missing-header", "encoding-mojibake", "draft-placeholder"):
        assert must in found_checks, f"Web QA missed check: {must}"
    print(f"WEB QA AUDIT PASS ({len(found_checks)} distinct issue types caught)")

    # Canon Knowledge Graph & Continuity Contradiction Checker
    from engines.canon_engine import build_canon_graph, check_draft_continuity
    fake_graph_llm = {
        "model": "openai/gpt-4o-mini",
        "base_url": "https://openrouter.ai/api/v1",
        "telemetry": {"latency_ms": 95, "total_tokens": 210},
        "data": {
            "series_title": "Test Saga",
            "entities": [{"id": "e1", "name": "Mara", "type": "character", "traits": ["green eyes", "left-handed"], "source_file": "book1.txt", "citation": "Mara's green eyes narrowed."}],
            "timelines": [{"event": "Bridge fell", "when": "Year 412", "source_file": "book1.txt", "citation": "The bridge fell in Year 412."}],
            "locations": [{"name": "Ironhold", "description": "walled port city", "source_file": "book2.txt", "citation": "Ironhold stood by the sea."}],
            "relations": [],
        },
    }
    fake_check_llm = {
        "model": "openai/gpt-4o-mini",
        "base_url": "https://openrouter.ai/api/v1",
        "telemetry": {"latency_ms": 90, "total_tokens": 180},
        "data": {
            "contradictions": [{
                "severity": "critical",
                "category": "trait",
                "entity": "Mara",
                "draft_excerpt": "Mara blinked her brown eyes.",
                "canon_source_file": "book1.txt",
                "canon_citation": "Mara's green eyes narrowed.",
                "explanation": "Eye color changed from green to brown.",
            }]
        },
    }
    with mock.patch("engines.canon_engine.chat_json", return_value=fake_graph_llm):
        cg = build_canon_graph(sources=[{"filename": "book1.txt", "content_text": "Mara's green eyes narrowed. The bridge fell in Year 412."}], llm_config={"api_key": "test"})
    assert cg["counts"]["entities"] == 1 and cg["counts"]["timelines"] == 1
    with mock.patch("engines.canon_engine.chat_json", return_value=fake_check_llm):
        cc = check_draft_continuity(canon_graph=cg, draft_filename="ch3.txt", draft_text="Mara blinked her brown eyes.", llm_config={"api_key": "test"})
    assert cc["count"] == 1 and cc["verdict"] == "contradictions_found"
    print("CANON GRAPH & CONTINUITY PASS (graph built + contradiction flagged with citation)")

    print("ADVANCED CORE CHECKS PASSED (QA align/rules, Conversion fidelity/CSV, xAPI, Audio timings, Ask Quiz-Me)")

    # Hardening regression checks
    import io as _io, zipfile as _zf
    from engines.llm_adapter import validate_base_url
    from engines.jats_engine import validate_jats_xml
    from engines.core import extract_text_from_docx_bytes, MAX_ZIP_ENTRY_BYTES
    from engines.telemetry import record_llm_telemetry, get_telemetry_summary
    import api.index as api_mod

    for bad_url in [
        "http://openrouter.ai/api/v1",
        "https://user:pass@openrouter.ai/api/v1",
        "https://openrouter.ai:8443/api/v1",
        "https://169.254.169.254/latest/meta-data",
        "https://evil.example.com/v1",
    ]:
        try:
            validate_base_url(bad_url)
            raise AssertionError(f"Expected validate_base_url to reject {bad_url}")
        except ValueError:
            pass
    assert validate_base_url("https://openrouter.ai/api/v1/") == "https://openrouter.ai/api/v1"

    xxe = '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]><article/>'
    xxe_res = validate_jats_xml(xxe)
    assert not xxe_res["valid"] and xxe_res["errors"][0]["code"] == "xml-dtd-blocked"

    zb = _io.BytesIO()
    with _zf.ZipFile(zb, "w", compression=_zf.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", "A" * (MAX_ZIP_ENTRY_BYTES + 1024))
    try:
        extract_text_from_docx_bytes(zb.getvalue())
        raise AssertionError("Expected zip-bomb protection to reject oversized docx entry")
    except ValueError:
        pass

    assert api_mod._sanitize_filename('../evil"name\r\n.zip') == "evil_name_.zip"
    for _ in range(520):
        record_llm_telemetry("qa", {"model": "m", "latency_ms": 10, "prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2})
    assert get_telemetry_summary()["llm_calls"] == 500
    print("HARDENING CHECKS PASSED (SSRF/URL, XXE, zip-bomb, filename sanitization, telemetry cap)")

    # Infra adapter checks (storage, auth RBAC, upload/worker status)
    import os as _os
    from engines.auth import authenticate_header, has_role, auth_status
    from engines.storage import storage_mode, list_push_capped, list_get_json, set_add, set_members, set_remove
    from engines.uploads import upload_status, worker_status

    assert storage_mode() == "in-memory"
    list_push_capped("test:list", {"k": 1}, max_len=2)
    list_push_capped("test:list", {"k": 2}, max_len=2)
    list_push_capped("test:list", {"k": 3}, max_len=2)
    assert [x["k"] for x in list_get_json("test:list", 10)] == [3, 2]
    set_add("test:set", "fp1")
    assert "fp1" in set_members("test:set")
    assert set_remove("test:set", "fp1") is True

    with mock.patch.dict(_os.environ, {"STUDIO_AUTH_REQUIRED": "true", "STUDIO_API_TOKENS": "adm:admin:ws1,vw:viewer:ws1"}):
        assert auth_status()["mode"] == "bearer-rbac"
        assert not authenticate_header("")["authenticated"]
        assert not authenticate_header("Bearer wrong")["authenticated"]
        id_vw = authenticate_header("Bearer vw")
        id_adm = authenticate_header("Bearer adm")
        assert id_vw["authenticated"] and not has_role(id_vw, "editor")
        assert id_adm["authenticated"] and has_role(id_adm, "admin")
    assert upload_status()["max_upload_mb"] == 4
    assert worker_status()["mode"] == "in-process-stdlib"
    print("INFRA ADAPTER CHECKS PASSED (storage fallback, Bearer RBAC, upload/worker status)")

    # New Plan 1 & Plan 2 engines: Multilingual Diagram Pipeline + 4-Layer Interactive Image Bank
    import random as _rnd, zipfile as _ibzf
    from engines.diagram_pipeline_engine import detect_script_and_dir, run_diagram_pipeline
    from engines.image_bank_engine import strip_svg_to_iab_bundle, build_image_bank_pptx_bytes, translate_iab_labels
    from ml.synthetic_diagram_generator import generate_sample

    assert detect_script_and_dir("الأبهر")["script"] == "Arabic" and detect_script_and_dir("الأبهر")["dir"] == "rtl"
    assert detect_script_and_dir("महाधमनी")["script"] == "Devanagari"
    assert detect_script_and_dir("主动脉")["script"] == "CJK"
    assert detect_script_and_dir("Аорта")["script"] == "Cyrillic"

    # Dense overlapping labels must relax to 0.0% collision rate
    dense_texts = [{"id": f"t{i}", "text": f"Structure {i}", "bbox": [40, 100 + i * 6, 150, 118 + i * 6]} for i in range(6)]
    dense_lines = [{"id": f"l{i}", "anchor_xy": [420, 200 + i * 25], "terminus_xy": [160, 109 + i * 6]} for i in range(6)]
    dp = run_diagram_pipeline(image_id="dense_test", resolution=(1000, 700), text_elements=dense_texts, leader_lines=dense_lines)
    assert dp["metrics"]["box_collision_rate_percent"] == 0.0
    assert dp["qa_gates"]["graph_integrity_gate"]["passed"] is True
    assert dp["qa_gates"]["zero_text_gate"]["passed"] is True

    # Zero-text gate catches residual OCR text and produces dilated retry box
    dp_res = run_diagram_pipeline(
        image_id="res_test",
        resolution=(1000, 700),
        text_elements=dense_texts[:1],
        leader_lines=dense_lines[:1],
        residual_ocr_texts=[{"text": "Aorta", "bbox": [50, 50, 90, 68]}],
    )
    assert dp_res["qa_gates"]["zero_text_gate"]["passed"] is False
    assert dp_res["qa_gates"]["zero_text_gate"]["residual_char_count"] == 5

    # Lossless SVG -> 4-layer .iab bundle round-trip using synthetic generator
    syn = generate_sample(1, _rnd.Random(7))
    bundle = strip_svg_to_iab_bundle(syn["input_labeled.svg"], asset_id=syn["id"])
    assert bundle["pathway"] == "vector-first-lossless"
    assert "<text" not in bundle["layers"]["layer_0_clean_svg"].lower()
    assert len(bundle["annotations"]) == 4
    assert bundle["state"]["metrics"]["box_collision_rate_percent"] == 0.0
    assert "<rect" in bundle["layers"]["worksheet_svg"]

    # PPTX export produces a valid OOXML zip archive with full rels + presentation + speaker notes
    pptx_bytes = build_image_bank_pptx_bytes(bundle, lang_code="en")
    with _ibzf.ZipFile(_io.BytesIO(pptx_bytes)) as zf:
        names = set(zf.namelist())
        assert "_rels/.rels" in names
        assert "ppt/presentation.xml" in names
        assert "ppt/_rels/presentation.xml.rels" in names
        assert any(n.startswith("ppt/slides/slide") for n in names)
        assert "ppt/notesSlides/notesSlide1.xml" in names

    # EPUB 3.3 export includes required nav.xhtml + orientation + figures + tables + embedded images
    from engines.universal_writers import build_epub_bytes
    from engines.core import inspect_pdf_pages_and_images
    fake_jpg = b"\xff\xd8\xff\xe0" + b"\x00" * 160 + b"\xff\xd9"
    fake_pdf = (
        b"%PDF-1.4\n"
        b"<< /Type /Page /MediaBox [0 0 792 612] /Rotate 0 >>\n"
        b"<< /Type /Page /MediaBox [0 0 612 792] /Rotate 90 >>\n"
        b"<< /Type /XObject /Subtype /Image /Filter /DCTDecode >>\nstream\n" + fake_jpg + b"\nendstream\n%%EOF"
    )
    pm = inspect_pdf_pages_and_images(fake_pdf)
    assert pm["orientation"] == "landscape" and len(pm["pages"]) == 2 and len(pm["images"]) == 1

    import base64 as _b64t
    epub_bytes = build_epub_bytes({
        "id": "ep_test",
        "title": "Landscape Atlas",
        "orientation": "landscape",
        "media": [{"id": "fig1", "data_url": "data:image/jpeg;base64," + _b64t.b64encode(fake_jpg).decode()}],
        "blocks": [
            {"type": "heading", "id": "h1", "text": "Atlas", "level": 1},
            {"type": "figure", "id": "f1", "figure_id": "fig1", "caption": "Heart diagram", "alt_text": "Heart"},
            {"type": "table", "id": "t1", "caption": "Values", "headers": ["Metric", "Value"], "rows": [["HR", "72"]]},
        ],
    })
    with _ibzf.ZipFile(_io.BytesIO(epub_bytes)) as zf:
        ep_names = set(zf.namelist())
        assert "OEBPS/nav.xhtml" in ep_names
        assert "OEBPS/images/img_01.jpg" in ep_names
        opf = zf.read("OEBPS/content.opf")
        assert b'properties="nav"' in opf
        assert b"<meta property=\"rendition:orientation\">landscape</meta>" in opf
        ch = zf.read("OEBPS/chapter1.xhtml")
        assert b"<img src=\"images/img_01.jpg\"" in ch and b"<table" in ch
    print("PDF/EPUB ORIENTATION & MEDIA PRESERVATION PASS (portrait/landscape/rotate + embedded images + tables + nav.xhtml)")

    # Multi-content-type batch router
    from engines.batch_pipeline import process_multi_content_batch
    batch_res = process_multi_content_batch([
        {"filename": "heart.svg", "content_text": syn["input_labeled.svg"]},
        {"filename": "chapter.md", "content_text": "# Intro\n\nHeart pumps blood."},
        {"filename": "page.html", "content_text": "<html><body><img src='a.png'></body></html>"},
        {"filename": "scan.png", "content_base64": "data:image/png;base64,iVBORw0KGgo="},
    ])
    assert batch_res["total_files"] == 4 and batch_res["succeeded"] == 4 and batch_res["failed"] == 0
    engines_seen = {r["routed_engine"] for r in batch_res["results"]}
    assert engines_seen == {"imagebank-vector", "conversion", "qa+conversion", "imagebank-raster"}
    print("MULTI-CONTENT-TYPE BATCH ROUTER PASS (4/4 mixed files routed cleanly)")

    # End-to-end Agentic Orchestrator linking all engines
    from engines.orchestrator import run_orchestrator, ORCHESTRATOR_TOOLS
    assert len(ORCHESTRATOR_TOOLS) >= 6
    orch = run_orchestrator(
        goal="Run full pipeline with qa, diagrams, epub, vtt, and quiz",
        files=[
            {"filename": "heart.svg", "content_text": syn["input_labeled.svg"]},
            {"filename": "notes.md", "content_text": "# Cardiovascular System\n\nThe heart pumps oxygenated blood through the aorta to the entire body."},
            {"filename": "page.html", "content_text": "<html><body><img src='fig.png'></body></html>"},
        ],
    )
    assert orch["summary"]["errors"] == 0 and orch["summary"]["done"] >= 5
    assert "epub_base64" in orch["deliverables"] and "vtt_subtitles" in orch["deliverables"]
    print("AGENTIC ORCHESTRATOR PASS (6-tool DAG executed end-to-end with EPUB, WebVTT, QA, Image Bank, Quiz)")

    # Multilingual translation with automatic RTL direction assignment (offline termbase + LLM fallback)
    from engines.image_bank_engine import lookup_termbase
    assert lookup_termbase("Aorta", "Arabic") == "الأبهر"
    assert lookup_termbase("Heart", "Hindi") == "हृदय"
    assert lookup_termbase("Right Atrium", "Spanish") == "aurícula derecha"

    tb_only = translate_iab_labels(
        [{"id": "t1", "translations": {"en": {"text": "Aorta", "dir": "ltr"}}}],
        "Arabic",
        llm_config=None,  # zero API key required!
    )
    assert tb_only["model"] == "offline-termbase-132"
    assert tb_only["annotations"][0]["translations"]["ar"]["text"] == "الأبهر"
    assert tb_only["annotations"][0]["translations"]["ar"]["dir"] == "rtl"

    fake_tr = {
        "model": "openai/gpt-4o-mini",
        "base_url": "https://openrouter.ai/api/v1",
        "telemetry": {"latency_ms": 80, "total_tokens": 90},
        "data": {"translations": [{"id": "u1", "text": "الأبهر"}]},
    }
    with mock.patch("engines.image_bank_engine.chat_json", return_value=fake_tr):
        tr_res = translate_iab_labels([{"id": "u1", "translations": {"en": {"text": "CustomOrganX", "dir": "ltr"}}}], "Arabic", llm_config={"api_key": "test"})
    assert tr_res["annotations"][0]["translations"]["ar"]["dir"] == "rtl"

    # Real Uberon SQLite ontology lookup (Claude resources/ontology.sqlite)
    from engines.ontology import lookup_ontology
    from engines.diagram_pipeline_engine import spread_pav
    ont_lsa = lookup_ontology("Left subclavian artery")
    assert ont_lsa and ont_lsa.get("fma") == "FMA:4694" and ont_lsa.get("uberon")
    assert lookup_ontology("NotARealAnatomicalTermXYZ") is None

    # Exact PAV isotonic regression spacing guarantee (zero overlap, order preserved)
    sp = spread_pav([100.0, 102.0, 104.0, 200.0], [24.0, 24.0, 24.0, 24.0], 10.0)
    assert all(sp[i + 1] - sp[i] >= 33.99 for i in range(len(sp) - 1))
    assert len(dp["qa_gates"]["checks"]) == 8 and dp["qa_gates"]["passed"] is True
    assert dp_res["qa_gates"]["passed"] is False
    print("DIAGRAM PIPELINE & INTERACTIVE IMAGE BANK PASS (PAV layout, 8 QA gates, lossless SVG, PPTX, offline termbase + RTL, Uberon ontology)")

    print("ALL ENGINE TESTS PASSED")
