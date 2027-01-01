"""Multilingual Interactive Image Bank & Asset Processing Engine (Plan 2).

Supports:
  - Lossless Vector-First SVG stripping -> 4-Layer Interactive Asset Bundle (.iab JSON)
  - Multi-format package figure extraction (EPUB, DOCX, PPTX, HTML, JATS XML)
  - Style-matched V2 Blank Worksheet SVG renderer (leaders + collision-free empty boxes)
  - Multilingual label translation with automatic RTL detection (via user LLM key)
  - Editable PowerPoint (.pptx) export containing figure plate metadata & label legend

Zero external dependencies (pure Python 3 stdlib).
"""

from __future__ import annotations

import base64
import copy
import csv
import html
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .core import MAX_BASE64_DECODED_BYTES, MAX_ZIP_ENTRIES, _read_zip_entry_safe, now_iso, sha256_text
from .diagram_pipeline_engine import detect_script_and_dir, run_diagram_pipeline
from .llm_adapter import chat_json
from .ontology import lookup_ontology


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _parse_svg_dims(root: ET.Element) -> Tuple[int, int]:
    vb = root.attrib.get("viewBox") or root.attrib.get("viewbox")
    if vb:
        parts = [p for p in re.split(r"[\s,]+", vb.strip()) if p]
        if len(parts) == 4:
            try:
                return (max(100, int(round(float(parts[2])))), max(100, int(round(float(parts[3])))))
            except Exception:
                pass
    def _num(v: Optional[str], fallback: int) -> int:
        if not v:
            return fallback
        m = re.match(r"^\s*([0-9.]+)", v)
        return max(100, int(round(float(m.group(1))))) if m else fallback
    return (_num(root.attrib.get("width"), 1000), _num(root.attrib.get("height"), 700))


def _is_leader_element(el: ET.Element) -> bool:
    tag = _strip_ns(el.tag).lower()
    if tag not in ("line", "polyline"):
        return False
    cls = (el.attrib.get("class") or "").lower()
    eid = (el.attrib.get("id") or "").lower()
    if any(k in cls or k in eid for k in ("leader", "pointer", "callout", "arrow")):
        return True
    if tag == "line":
        return True
    return False


def strip_svg_to_iab_bundle(
    svg_text: str,
    *,
    asset_id: str = "fig_svg_01",
    source_metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Lossless Path A: Strip SVG into Layer 0 (clean artwork), Layer 1 (leader lines), and Layer 2 (JSON labels)."""
    upper = (svg_text or "").upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ValueError("SVG DTD/ENTITY declarations are blocked for security.")
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid SVG XML: {exc}") from exc

    w, h = _parse_svg_dims(root)
    clean_root = copy.deepcopy(root)
    leaders_root = ET.Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "viewBox": root.attrib.get("viewBox") or f"0 0 {w} {h}",
            "width": str(w),
            "height": str(h),
        },
    )

    text_elements: List[Dict[str, Any]] = []
    leader_lines: List[Dict[str, Any]] = []

    def _walk_strip(node: ET.Element) -> None:
        to_remove = []
        for child in list(node):
            tag = _strip_ns(child.tag).lower()
            if tag == "text":
                txt = "".join(child.itertext()).strip()
                if txt:
                    tx = float(re.match(r"^-?[0-9.]+", str(child.attrib.get("x") or "0")).group(0))
                    ty = float(re.match(r"^-?[0-9.]+", str(child.attrib.get("y") or "0")).group(0))
                    fs_m = re.match(r"^[0-9.]+", str(child.attrib.get("font-size") or "16"))
                    fs = float(fs_m.group(0)) if fs_m else 16.0
                    est_w = max(30.0, len(txt) * fs * 0.56)
                    anchor = (child.attrib.get("text-anchor") or "start").lower()
                    x0 = tx - est_w if anchor == "end" else (tx - est_w / 2 if anchor == "middle" else tx)
                    text_elements.append({
                        "id": child.attrib.get("id") or f"txt_{len(text_elements)+1:02d}",
                        "text": txt,
                        "bbox": [round(x0, 1), round(ty - fs, 1), round(x0 + est_w, 1), round(ty + 4, 1)],
                        "confidence": 1.0,
                    })
                to_remove.append(child)
            elif _is_leader_element(child):
                lid = child.attrib.get("id") or f"line_{len(leader_lines)+1:02d}"
                cloned = copy.deepcopy(child)
                cloned.attrib["data-line-id"] = lid
                leaders_root.append(cloned)
                if tag == "line":
                    x1 = float(child.attrib.get("x1") or 0)
                    y1 = float(child.attrib.get("y1") or 0)
                    x2 = float(child.attrib.get("x2") or 0)
                    y2 = float(child.attrib.get("y2") or 0)
                    # Outer terminus is closer to canvas left/right edge
                    d1 = min(x1, w - x1)
                    d2 = min(x2, w - x2)
                    ax, ay, tx, ty = (x2, y2, x1, y1) if d1 < d2 else (x1, y1, x2, y2)
                    leader_lines.append({
                        "id": lid,
                        "anchor_xy": [ax, ay],
                        "terminus_xy": [tx, ty],
                        "stroke_color": child.attrib.get("stroke") or "#1A1A1A",
                        "stroke_width_px": float(re.match(r"^[0-9.]+", str(child.attrib.get("stroke-width") or "1.5")).group(0)),
                    })
                to_remove.append(child)
            else:
                _walk_strip(child)
        for child in to_remove:
            node.remove(child)

    _walk_strip(clean_root)

    # Run modular diagram pipeline for classification, binding, collision-free boxes & QA gates
    state = run_diagram_pipeline(
        image_id=asset_id,
        resolution=(w, h),
        text_elements=text_elements,
        leader_lines=leader_lines,
        residual_ocr_texts=[],
    )
    box_by_line = {b["line_id"]: b for b in state["worksheet_boxes"]}
    line_by_txt = {ln["associated_text_id"]: ln for ln in state["leader_lines"] if ln.get("associated_text_id")}

    annotations: List[Dict[str, Any]] = []
    for t in state["text_elements"]:
        ln = line_by_txt.get(t["id"])
        bx = box_by_line.get(ln["id"]) if ln else None
        ont = lookup_ontology(t["text"])
        pre_tr = {"en": {"text": t["text"], "dir": t["dir"]}}
        for lc in ("es", "de", "fr", "hi", "ar", "zh", "ja"):
            hit = lookup_termbase(t["text"], lc)
            if hit:
                sd = detect_script_and_dir(hit)
                pre_tr[lc] = {"text": hit, "dir": sd["dir"], "source": "termbase"}
        annotations.append({
            "id": t["id"],
            "line_id": ln["id"] if ln else None,
            "class": t["class"],
            "script": t["script"],
            "dir": t["dir"],
            "ontology_id": (ont or {}).get("fma") or (ont or {}).get("uberon") or "",
            "ontology": ont or {},
            "bbox": t["bbox"],
            "anchor_xy": ln["anchor_xy"] if ln else None,
            "terminus_xy": ln["terminus_xy"] if ln else None,
            "box_rect": bx["rect"] if bx else None,
            "visible": True,
            "translations": pre_tr,
        })

    ET.register_namespace("", "http://www.w3.org/2000/svg")
    layer0_svg = ET.tostring(clean_root, encoding="unicode")
    layer1_svg = ET.tostring(leaders_root, encoding="unicode")
    worksheet_svg = render_blank_worksheet_svg(layer0_svg, state["leader_lines"], state["worksheet_boxes"], (w, h))

    return {
        "schema": "iab-4layer-v1",
        "asset_id": asset_id,
        "pathway": "vector-first-lossless",
        "created_at": now_iso(),
        "fingerprint": sha256_text(svg_text),
        "resolution": [w, h],
        "source_metadata": source_metadata or {"format": "SVG", "isbn": "", "chapter": "", "figure_number": asset_id, "caption": ""},
        "layers": {
            "layer_0_clean_svg": layer0_svg,
            "layer_1_leaders_svg": layer1_svg,
            "worksheet_svg": worksheet_svg,
        },
        "annotations": annotations,
        "state": state,
        "qa_gates": state["qa_gates"],
    }


def render_blank_worksheet_svg(
    layer0_clean_svg: str,
    leader_lines: List[Dict[str, Any]],
    boxes: List[Dict[str, Any]],
    resolution: Tuple[int, int] = (1200, 900),
) -> str:
    """Render V2 Blank Worksheet SVG: clean base + preserved leader lines + style-matched collision-free empty boxes."""
    w, h = int(resolution[0]), int(resolution[1])
    inner = re.sub(r"^<svg\b[^>]*>|</svg>\s*$", "", (layer0_clean_svg or "").strip(), flags=re.I | re.S)
    box_map = {b["line_id"]: b for b in boxes}

    elems = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
        f'  <rect width="{w}" height="{h}" fill="#FFFFFF" />',
        f"  <g id=\"layer-0-clean\">{inner}</g>",
        '  <g id="layer-1-leaders">',
    ]
    for ln in leader_lines:
        ax, ay = ln["anchor_xy"]
        tx, ty = ln["terminus_xy"]
        col = html.escape(str(ln.get("stroke_color") or "#1A1A1A"), quote=True)
        sw = float(ln.get("stroke_width_px") or 1.5)
        bx = box_map.get(ln["id"])
        if bx:
            cx, cy = bx["connector_end_xy"]
            elems.append(f'    <polyline points="{ax},{ay} {tx},{ty} {cx},{cy}" fill="none" stroke="{col}" stroke-width="{sw}" />')
        else:
            elems.append(f'    <line x1="{ax}" y1="{ay}" x2="{tx}" y2="{ty}" stroke="{col}" stroke-width="{sw}" />')
        elems.append(f'    <circle cx="{ax}" cy="{ay}" r="{max(2.2, sw + 0.8):.1f}" fill="{col}" />')
    elems.append("  </g>")
    elems.append('  <g id="layer-2-blank-boxes">')
    for bx in boxes:
        x, y, bw, bh = bx["rect"]
        col = html.escape(str(bx.get("stroke_color") or "#1A1A1A"), quote=True)
        sw = float(bx.get("stroke_width_px") or 1.5)
        lid = html.escape(str(bx["line_id"]), quote=True)
        elems.append(f'    <rect data-box-for="{lid}" x="{x}" y="{y}" width="{bw}" height="{bh}" fill="#FFFFFF" stroke="{col}" stroke-width="{sw}" />')
    elems.append("  </g>")
    elems.append("</svg>")
    return "\n".join(elems)


def extract_figures_from_package(
    *,
    filename: str,
    content_base64: str = "",
    content_text: str = "",
) -> List[Dict[str, Any]]:
    """Extract embedded figures (SVG/PNG/JPG/WebP) and captions from EPUB, DOCX, PPTX, HTML, or JATS XML."""
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "svg").lower()
    raw_bytes = b""
    if content_base64:
        b64 = content_base64.split(",", 1)[1] if content_base64.startswith("data:") and "," in content_base64 else content_base64
        try:
            raw_bytes = base64.b64decode(b64)
        except Exception:
            raw_bytes = b""
        if len(raw_bytes) > MAX_BASE64_DECODED_BYTES:
            raise ValueError(f"Decoded package exceeds {MAX_BASE64_DECODED_BYTES // (1024 * 1024)} MB safety limit.")

    figures: List[Dict[str, Any]] = []
    if ext == "svg":
        svg_str = raw_bytes.decode("utf-8", errors="ignore") if raw_bytes else content_text
        if "<svg" in svg_str.lower():
            figures.append({"id": filename.rsplit(".", 1)[0], "filename": filename, "format": "svg", "svg": svg_str, "caption": ""})
        return figures

    if ext in ("html", "htm", "xml"):
        markup = raw_bytes.decode("utf-8", errors="ignore") if raw_bytes else content_text
        for idx, m in enumerate(re.finditer(r"<svg\b[\s\S]*?</svg>", markup, flags=re.I), start=1):
            figures.append({"id": f"svg_fig_{idx}", "filename": f"{filename}_fig{idx}.svg", "format": "svg", "svg": m.group(0), "caption": ""})
        return figures

    if ext in ("epub", "docx", "pptx") and raw_bytes:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            if len(zf.infolist()) > MAX_ZIP_ENTRIES:
                raise ValueError(f"Package contains too many entries ({len(zf.infolist())} > {MAX_ZIP_ENTRIES}).")
            for info in zf.infolist():
                low = info.filename.lower()
                if low.endswith(".svg"):
                    svg_str = _read_zip_entry_safe(zf, info).decode("utf-8", errors="ignore")
                    figures.append({
                        "id": f"fig_{len(figures)+1:02d}",
                        "filename": info.filename.rsplit("/", 1)[-1],
                        "format": "svg",
                        "svg": svg_str,
                        "caption": "",
                    })
                elif low.endswith((".png", ".jpg", ".jpeg", ".webp")) and len(figures) < 20:
                    img_b = _read_zip_entry_safe(zf, info)
                    mime = "image/png" if low.endswith(".png") else ("image/webp" if low.endswith(".webp") else "image/jpeg")
                    figures.append({
                        "id": f"fig_{len(figures)+1:02d}",
                        "filename": info.filename.rsplit("/", 1)[-1],
                        "format": low.rsplit(".", 1)[-1],
                        "data_url": f"data:{mime};base64,{base64.b64encode(img_b).decode('ascii')}",
                        "caption": "",
                    })
        return figures
    return figures


_LANG_ALIAS = {
    "english": "en", "en": "en",
    "spanish": "es", "español": "es", "es": "es",
    "german": "de", "deutsch": "de", "de": "de",
    "french": "fr", "français": "fr", "fr": "fr",
    "hindi": "hi", "हिन्दी": "hi", "hi": "hi",
    "arabic": "ar", "العربية": "ar", "ar": "ar",
    "chinese": "zh", "中文": "zh", "zh": "zh",
    "japanese": "ja", "日本語": "ja", "ja": "ja",
}

_TERMBASE_CACHE: Optional[Dict[str, Dict[str, str]]] = None


def _load_termbase() -> Dict[str, Dict[str, str]]:
    global _TERMBASE_CACHE
    if _TERMBASE_CACHE is not None:
        return _TERMBASE_CACHE
    tb_path = Path(__file__).resolve().parent / "termbase.tsv"
    table: Dict[str, Dict[str, str]] = {}
    if tb_path.is_file():
        with tb_path.open("r", encoding="utf-8") as fh:
            reader = csv.DictReader(fh, delimiter="\t")
            for row in reader:
                en_key = " ".join((row.get("en") or "").lower().split())
                if en_key:
                    table[en_key] = {k: (v or "").strip() for k, v in row.items() if k and v}
    _TERMBASE_CACHE = table
    return table


def lookup_termbase(term: str, target_lang: str) -> Optional[str]:
    """Instant offline lookup across the 132-term, 8-language anatomical termbase."""
    code = _LANG_ALIAS.get(str(target_lang or "").strip().lower(), "")
    if not code:
        return None
    norm = " ".join(str(term or "").lower().split())
    row = _load_termbase().get(norm)
    if not row:
        return None
    return row.get(code) or None


def translate_iab_labels(
    annotations: List[Dict[str, Any]],
    target_lang: str,
    llm_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Translate structured Image Bank labels using offline 8-language termbase first,
    then falling back to LLM only for terms not present in the termbase.
    """
    import json as _json
    lang_code = _LANG_ALIAS.get(target_lang.strip().lower()) or re.sub(r"[^a-z0-9-]", "", target_lang.lower())[:8] or "tr"
    out_annotations = copy.deepcopy(annotations)
    missing: List[Dict[str, str]] = []
    tb_hits = 0

    for a in out_annotations:
        src_txt = (a.get("translations", {}).get("en") or {}).get("text", "").strip()
        if not src_txt:
            continue
        hit = lookup_termbase(src_txt, target_lang)
        if hit:
            sd = detect_script_and_dir(hit)
            a.setdefault("translations", {})[lang_code] = {"text": hit, "dir": sd["dir"], "source": "termbase"}
            tb_hits += 1
        else:
            missing.append({"id": a["id"], "text": src_txt})

    # If every label matched the offline termbase, return instantaneously (0 API cost!)
    if not missing:
        return {
            "language": target_lang,
            "lang_code": lang_code,
            "model": "offline-termbase-132",
            "termbase_hits": tb_hits,
            "llm_translated": 0,
            "unmatched_count": 0,
            "telemetry": None,
            "annotations": out_annotations,
        }

    # Try LLM for remaining unmatched labels; if no key configured, return partial termbase hits honestly
    try:
        res = chat_json(
            system_prompt=(
                f"You are a scientific/medical terminology translator. Translate each diagram label accurately into '{target_lang}'. "
                "Keep anatomical/technical terms concise so they fit diagram boxes. Respond strictly with valid JSON:\n"
                '{"translations": [{"id": "txt_01", "text": "..."}]}'
            ),
            user_prompt=_json.dumps(missing, ensure_ascii=False),
            user_cfg=llm_config,
            timeout=35,
        )
        translated_map = {str(t.get("id")): str(t.get("text") or "").strip() for t in (res["data"].get("translations") or [])}
        for a in out_annotations:
            new_txt = translated_map.get(a["id"])
            if new_txt:
                sd = detect_script_and_dir(new_txt)
                a.setdefault("translations", {})[lang_code] = {"text": new_txt, "dir": sd["dir"], "source": "llm"}
        return {
            "language": target_lang,
            "lang_code": lang_code,
            "model": res["model"],
            "termbase_hits": tb_hits,
            "llm_translated": len(translated_map),
            "unmatched_count": max(0, len(missing) - len(translated_map)),
            "telemetry": res.get("telemetry"),
            "annotations": out_annotations,
        }
    except ValueError:
        if tb_hits > 0:
            return {
                "language": target_lang,
                "lang_code": lang_code,
                "model": "offline-termbase-partial",
                "termbase_hits": tb_hits,
                "llm_translated": 0,
                "unmatched_count": len(missing),
                "telemetry": None,
                "annotations": out_annotations,
            }
        raise


def build_image_bank_pptx_bytes(bundle: Dict[str, Any], lang_code: str = "en") -> bytes:
    """Export an editable PowerPoint (.pptx) deck with figure title/caption, structured label legend,
    RTL metadata note, and speaker notes matching Claude's s5_dam_and_exporter/pptx_export.py.
    """
    from .universal_writers import build_pptx_bytes
    meta = bundle.get("source_metadata") or {}
    title = meta.get("figure_number") or bundle.get("asset_id") or "Diagram Plate"
    caption = meta.get("caption") or "Interactive Image Bank export"
    blocks = [
        {"id": "b1", "type": "heading", "text": f"{title} ({lang_code.upper()})"},
        {"id": "b2", "type": "paragraph", "text": caption},
    ]
    notes_lines = [f"Figure: {title}"]
    if meta.get("isbn"):
        notes_lines.append(f"ISBN: {meta['isbn']}")
    if meta.get("chapter"):
        notes_lines.append(f"Chapter: {meta['chapter']}")
    if caption:
        notes_lines.append(f"Caption: {caption}")
    for idx, a in enumerate(bundle.get("annotations") or [], start=1):
        tr = (a.get("translations") or {}).get(lang_code) or (a.get("translations") or {}).get("en") or {}
        txt = tr.get("text") or ""
        ont = a.get("ontology_id") or ""
        if txt:
            dir_tag = " [RTL]" if tr.get("dir") == "rtl" else ""
            ont_tag = f" ({ont})" if ont else ""
            blocks.append({"id": f"l{idx}", "type": "paragraph", "text": f"{idx}. [{a.get('class', 'LABEL')}]{dir_tag} {txt}{ont_tag}"})
            notes_lines.append(f"{idx}. {txt}{ont_tag}")
    raw = build_pptx_bytes({"id": bundle.get("asset_id", "image_bank"), "title": title, "blocks": blocks})
    # Inject native ppt/notesSlides/notesSlide1.xml for speaker notes
    notes_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:notes xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        '<p:cSld><p:spTree><p:sp><p:txBody><a:bodyPr/><a:lstStyle/>'
        + "".join(f"<a:p><a:r><a:t>{html.escape(ln)}</a:t></a:r></a:p>" for ln in notes_lines)
        + "</p:txBody></p:sp></p:spTree></p:cSld></p:notes>"
    ).encode("utf-8")
    out_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zin, zipfile.ZipFile(out_buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("ppt/notesSlides/notesSlide1.xml", notes_xml)
    return out_buf.getvalue()
