"""DOCX -> JATS XML Manuscript Tagger with deterministic XML/schema validation and low-confidence review."""

from __future__ import annotations

import html
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

from .core import extract_raw_text, sha256_text
from .llm_adapter import chat_json


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def validate_jats_xml(xml_str: str) -> Dict[str, Any]:
    """Deterministic JATS 1.3 structural & well-formedness validator using stdlib ElementTree."""
    errors: List[Dict[str, str]] = []
    warnings: List[Dict[str, str]] = []
    checks_passed: List[str] = []

    # Block DTD / external entity declarations (XXE / billion-laughs protection)
    upper_xml = (xml_str or "").upper()
    if "<!DOCTYPE" in upper_xml or "<!ENTITY" in upper_xml:
        return {
            "valid": False,
            "well_formed": False,
            "errors": [{"code": "xml-dtd-blocked", "message": "DTD and ENTITY declarations are blocked for security."}],
            "warnings": [],
            "checks_passed": [],
        }

    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError as exc:
        return {
            "valid": False,
            "well_formed": False,
            "errors": [{"code": "xml-parse-error", "message": str(exc)}],
            "warnings": [],
            "checks_passed": [],
        }

    checks_passed.append("well-formed-xml")
    tag_name = root.tag.split("}")[-1]
    if tag_name != "article":
        errors.append({"code": "missing-root-article", "message": f"Expected <article> root, got <{tag_name}>."})
    else:
        checks_passed.append("root-article")

    required_paths = [
        ("front/article-meta/title-group/article-title", "article-title"),
        ("front/article-meta/contrib-group", "contrib-group"),
        ("body", "body"),
    ]
    for path, label in required_paths:
        el = root.find(path)
        if el is None:
            errors.append({"code": f"missing-{label}", "message": f"Required JATS element <{path}> is missing."})
        else:
            checks_passed.append(f"has-{label}")

    if root.find("front/article-meta/aff") is None:
        warnings.append({"code": "missing-affiliation", "message": "No <aff> affiliation element found."})
    if root.find("body/sec") is None:
        warnings.append({"code": "missing-section", "message": "No <sec> section elements found inside <body>."})
    if root.find("back/ref-list/ref") is None:
        warnings.append({"code": "missing-references", "message": "No <ref> entries found inside <back>/<ref-list>."})

    # ID uniqueness and cross-reference rid integrity
    ids: set[str] = set()
    dup_ids: List[str] = []
    rids: List[str] = []
    for elem in root.iter():
        eid = elem.attrib.get("id")
        if eid:
            if eid in ids:
                dup_ids.append(eid)
            ids.add(eid)
        rid = elem.attrib.get("rid")
        if rid:
            rids.append(rid)

    if dup_ids:
        errors.append({"code": "duplicate-id", "message": f"Duplicate IDs detected: {dup_ids}."})
    else:
        checks_passed.append("unique-ids")

    dangling = [r for r in rids if r not in ids]
    if dangling:
        errors.append({"code": "dangling-rid", "message": f"Cross-reference rid(s) have no matching target id: {dangling}."})
    else:
        checks_passed.append("valid-xrefs")

    return {
        "valid": len(errors) == 0,
        "well_formed": True,
        "errors": errors,
        "warnings": warnings,
        "checks_passed": checks_passed,
    }


def assemble_jats_xml(data: Dict[str, Any]) -> str:
    """Build deterministic JATS 1.3 XML from structured manuscript tagging JSON."""
    title = _esc(data.get("title") or "Untitled Manuscript")
    abstract = _esc(data.get("abstract") or "")
    authors = data.get("authors") or []
    affiliations = data.get("affiliations") or []
    sections = data.get("sections") or []
    tables = data.get("tables") or []
    references = data.get("references") or []

    contrib_xml = []
    for idx, a in enumerate(authors, start=1):
        surname = _esc(a.get("surname") or a.get("name") or f"Author{idx}")
        given = _esc(a.get("given_names") or "")
        aff_id = _esc(a.get("aff_id") or "")
        xref = f'<xref ref-type="aff" rid="{aff_id}">*</xref>' if aff_id else ""
        contrib_xml.append(
            f'        <contrib contrib-type="author"><name><surname>{surname}</surname><given-names>{given}</given-names></name>{xref}</contrib>'
        )

    aff_xml = [
        f'      <aff id="{_esc(af.get("id") or f"aff{i}")}">{_esc(af.get("text") or "")}</aff>'
        for i, af in enumerate(affiliations, start=1)
    ]

    sec_xml = []
    for i, s in enumerate(sections, start=1):
        stitle = _esc(s.get("title") or f"Section {i}")
        sbody = _esc(s.get("body") or "")
        sec_xml.append(f'    <sec id="sec{i}"><title>{stitle}</title><p>{sbody}</p></sec>')

    tbl_xml = []
    for i, t in enumerate(tables, start=1):
        caption = _esc(t.get("caption") or f"Table {i}")
        headers = t.get("headers") or []
        rows = t.get("rows") or []
        thead = "".join(f"<th>{_esc(h)}</th>" for h in headers)
        tbody = "".join("<tr>" + "".join(f"<td>{_esc(c)}</td>" for c in r) + "</tr>" for r in rows)
        tbl_xml.append(
            f'    <table-wrap id="tbl{i}"><label>Table {i}</label><caption><p>{caption}</p></caption>'
            f"<table><thead><tr>{thead}</tr></thead><tbody>{tbody}</tbody></table></table-wrap>"
        )

    ref_xml = [
        f'      <ref id="{_esc(r.get("id") or f"ref{i}")}"><mixed-citation>{_esc(r.get("text") or "")}</mixed-citation></ref>'
        for i, r in enumerate(references, start=1)
    ]

    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<article article-type="research-article" dtd-version="1.3">',
        "  <front>",
        "    <article-meta>",
        f"      <title-group><article-title>{title}</article-title></title-group>",
        "      <contrib-group>",
        "\n".join(contrib_xml),
        "      </contrib-group>",
        "\n".join(aff_xml),
        f"      <abstract><p>{abstract}</p></abstract>" if abstract else "",
        "    </article-meta>",
        "  </front>",
        "  <body>",
        "\n".join(sec_xml),
        "\n".join(tbl_xml),
        "  </body>",
        "  <back>",
        "    <ref-list>",
        "\n".join(ref_xml),
        "    </ref-list>",
        "  </back>",
        "</article>",
    ]
    return "\n".join(p for p in parts if p)


def tag_manuscript_to_jats(
    *,
    filename: str = "manuscript.docx",
    content_text: str = "",
    content_base64: str = "",
    llm_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Ingest a .docx (or text/md/pdf/html) manuscript, tag via LLM, validate JATS XML deterministically,
    and flag low-confidence tags (< 0.75) for human-in-the-loop review.
    """
    ext_meta = extract_raw_text(
        filename=filename,
        content_text=content_text,
        content_base64=content_base64,
    )
    source_text = ext_meta["text"]
    if not source_text:
        raise ValueError(f"No extractable text found in {filename}. Upload a valid .docx or paste manuscript text.")

    sys_prompt = (
        "You are a scholarly publishing XML tagger converting a raw manuscript into structured JATS 1.3 XML fields. "
        "Extract ONLY facts present in the manuscript. Assign an honest confidence score (0.0 to 1.0) to every item. "
        "Respond strictly with valid JSON matching this schema:\n"
        "{\n"
        '  "title": "Manuscript title",\n'
        '  "abstract": "Abstract text",\n'
        '  "authors": [{"given_names": "Jane", "surname": "Doe", "aff_id": "aff1", "confidence": 0.92}],\n'
        '  "affiliations": [{"id": "aff1", "text": "Department, University", "confidence": 0.88}],\n'
        '  "sections": [{"title": "Introduction", "body": "Section prose", "confidence": 0.95}],\n'
        '  "tables": [{"caption": "Table caption", "headers": ["A", "B"], "rows": [["1", "2"]], "confidence": 0.72}],\n'
        '  "references": [{"id": "ref1", "text": "Full citation text", "confidence": 0.90}]\n'
        "}"
    )
    llm_res = chat_json(system_prompt=sys_prompt, user_prompt=source_text[:7000], user_cfg=llm_config, timeout=50)
    data = llm_res["data"]
    xml_str = assemble_jats_xml(data)
    validation = validate_jats_xml(xml_str)

    # Flatten review items & highlight low-confidence tags (< 0.75)
    review_items: List[Dict[str, Any]] = []
    for a in data.get("authors") or []:
        c = float(a.get("confidence", 0.7))
        review_items.append({"tag": "contrib", "label": f"{a.get('given_names', '')} {a.get('surname', '')}".strip(), "confidence": round(c, 2), "needs_review": c < 0.75})
    for af in data.get("affiliations") or []:
        c = float(af.get("confidence", 0.7))
        review_items.append({"tag": "aff", "label": str(af.get("text", ""))[:80], "confidence": round(c, 2), "needs_review": c < 0.75})
    for s in data.get("sections") or []:
        c = float(s.get("confidence", 0.8))
        review_items.append({"tag": "sec", "label": str(s.get("title", "")), "confidence": round(c, 2), "needs_review": c < 0.75})
    for t in data.get("tables") or []:
        c = float(t.get("confidence", 0.65))
        review_items.append({"tag": "table-wrap", "label": str(t.get("caption", "")), "confidence": round(c, 2), "needs_review": c < 0.75})
    for r in data.get("references") or []:
        c = float(r.get("confidence", 0.8))
        review_items.append({"tag": "ref", "label": str(r.get("text", ""))[:80], "confidence": round(c, 2), "needs_review": c < 0.75})

    return {
        "source": {
            "filename": ext_meta["filename"],
            "format": ext_meta["format"],
            "method": ext_meta["extraction_method"],
            "fingerprint": sha256_text(source_text),
        },
        "model": llm_res["model"],
        "telemetry": llm_res.get("telemetry"),
        "jats_xml": xml_str,
        "validation": validation,
        "review_items": review_items,
        "low_confidence_count": sum(1 for r in review_items if r["needs_review"]),
    }
