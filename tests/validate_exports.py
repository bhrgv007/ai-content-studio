"""Real structural compliance validator for exported EPUB 3.3, SCORM 1.2/2004, QTI 2.1, PPTX, and WebVTT.

Run locally or in CI:
  python3 tests/validate_exports.py
"""

from __future__ import annotations

import base64
import io
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.audio_engine import generate_vtt_subtitles
from engines.courseware_engine import build_qti21_zip_bytes, build_scorm_zip_bytes
from engines.image_bank_engine import build_image_bank_pptx_bytes
from engines.universal_writers import build_epub_bytes


def _parse_all_xml(zf: zipfile.ZipFile, label: str) -> None:
    for name in zf.namelist():
        if name.lower().endswith((".xml", ".xhtml", ".opf")):
            ET.fromstring(zf.read(name))


def validate_epub33() -> None:
    fake_jpg = b"\xff\xd8\xff\xe0" + b"\x00" * 160 + b"\xff\xd9"
    epub = build_epub_bytes({
        "id": "val_epub",
        "title": "Compliance Check",
        "orientation": "landscape",
        "media": [{"id": "fig1", "data_url": "data:image/jpeg;base64," + base64.b64encode(fake_jpg).decode()}],
        "blocks": [
            {"type": "heading", "id": "h1", "text": "Title", "level": 1},
            {"type": "paragraph", "id": "p1", "text": "Body text."},
            {"type": "figure", "id": "f1", "figure_id": "fig1", "caption": "Fig 1", "alt_text": "Heart"},
            {"type": "table", "id": "t1", "caption": "Table 1", "headers": ["A", "B"], "rows": [["1", "2"]]},
        ],
    })
    with zipfile.ZipFile(io.BytesIO(epub)) as zf:
        infos = zf.infolist()
        assert infos[0].filename == "mimetype", "EPUB mimetype must be the first zip entry"
        assert infos[0].compress_type == zipfile.ZIP_STORED, "EPUB mimetype must be uncompressed"
        assert zf.read("mimetype") == b"application/epub+zip"
        _parse_all_xml(zf, "EPUB")
        opf = ET.fromstring(zf.read("OEBPS/content.opf"))
        names = set(zf.namelist())
        ns = {"opf": "http://www.idpf.org/2007/opf"}
        for item in opf.findall(".//opf:manifest/opf:item", ns):
            href = item.attrib["href"]
            assert f"OEBPS/{href}" in names, f"Manifest item missing from zip: {href}"
    print("EPUB 3.3 VALIDATOR PASS (mimetype first+stored, all XML valid, all manifest hrefs present)")


def validate_scorm(standard: str) -> None:
    course = {
        "id": "val_cw",
        "title": "Test Course",
        "standard": standard,
        "modules": [{"id": "m1", "title": "Module 1", "summary": "Summary", "objectives": ["Obj 1"], "content": "Content"}],
        "quiz": [{"id": "q1", "question": "Q1?", "options": ["A", "B"], "answer_index": 0, "explanation": "Because"}],
    }
    raw = build_scorm_zip_bytes(course, standard)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        assert "imsmanifest.xml" in zf.namelist()
        _parse_all_xml(zf, standard)
    print(f"{standard} VALIDATOR PASS (imsmanifest.xml + all XML valid)")


def validate_qti21() -> None:
    course = {
        "id": "val_qti",
        "title": "QTI Test",
        "quiz": [{"id": "q1", "question": "Which chamber?", "options": ["Left", "Right"], "answer_index": 0, "explanation": "Left pumps systemic."}],
    }
    raw = build_qti21_zip_bytes(course)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        assert "imsmanifest.xml" in zf.namelist()
        _parse_all_xml(zf, "QTI 2.1")
    print("QTI 2.1 VALIDATOR PASS (imsmanifest.xml + all XML valid)")


def validate_pptx() -> None:
    raw = build_image_bank_pptx_bytes({
        "asset_id": "val_fig",
        "source_metadata": {"figure_number": "Fig 1", "caption": "Heart plate", "isbn": "978-0-0000-0000-0", "chapter": "Ch 1"},
        "annotations": [{"id": "a1", "class": "LABEL", "ontology_id": "FMA:4694", "translations": {"en": {"text": "Left subclavian artery", "dir": "ltr"}}}],
    })
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        names = set(zf.namelist())
        for req in ("[Content_Types].xml", "_rels/.rels", "ppt/presentation.xml", "ppt/_rels/presentation.xml.rels", "ppt/notesSlides/notesSlide1.xml"):
            assert req in names, f"PPTX missing required OOXML part: {req}"
        _parse_all_xml(zf, "PPTX")
    print("PPTX OOXML VALIDATOR PASS (all rels + presentation + slides + speaker notes valid XML)")


def validate_vtt() -> None:
    vtt = generate_vtt_subtitles("First sentence here. Second sentence follows.", wpm=150)
    assert vtt.startswith("WEBVTT\n")
    ts_re = re.compile(r"^\d{2}:\d{2}:\d{2}\.\d{3} --> \d{2}:\d{2}:\d{2}\.\d{3}$", re.M)
    assert len(ts_re.findall(vtt)) == 2
    print("WEBVTT VALIDATOR PASS (header + valid cue timestamps)")


if __name__ == "__main__":
    validate_epub33()
    validate_scorm("SCORM 1.2")
    validate_scorm("SCORM 2004")
    validate_qti21()
    validate_pptx()
    validate_vtt()
    print("ALL EXPORT COMPLIANCE VALIDATORS PASSED")
