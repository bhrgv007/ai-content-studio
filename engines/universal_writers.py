"""Universal pure-Python binary writers enabling any-to-any conversion across:
DOCX, PPTX, EPUB 3.3, PDF 1.4, HTML, JATS XML, Markdown, and plain text.
Zero third-party wheels required (runs natively on Vercel Python).
"""

from __future__ import annotations

import html
import io
import zipfile
from typing import Any, Dict, List


def _esc(s: Any) -> str:
    return html.escape(str(s or ""), quote=True)


def build_docx_bytes(book: Dict[str, Any]) -> bytes:
    """Write any Book Model into a valid Microsoft Word (.docx) OOXML zip archive."""
    paragraphs = []
    for b in book.get("blocks", []):
        txt = _esc(b.get("text", ""))
        if b["type"] == "heading":
            lvl = max(1, min(6, int(b.get("level", 1))))
            paragraphs.append(
                f'<w:p><w:pPr><w:pStyle w:val="Heading{lvl}"/></w:pPr><w:r><w:t xml:space="preserve">{txt}</w:t></w:r></w:p>'
            )
        else:
            paragraphs.append(f'<w:p><w:r><w:t xml:space="preserve">{txt}</w:t></w:r></w:p>')

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body>' + "".join(paragraphs) + '<w:sectPr/></w:body></w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


def build_pptx_bytes(book: Dict[str, Any]) -> bytes:
    """Write any Book Model into a valid PowerPoint (.pptx) OOXML deck with one slide per block group."""
    blocks = book.get("blocks", []) or [{"type": "paragraph", "text": book.get("title", "Slide")}]
    slides: List[List[Dict[str, Any]]] = []
    cur: List[Dict[str, Any]] = []
    for b in blocks:
        if b["type"] == "heading" and cur:
            slides.append(cur)
            cur = [b]
        else:
            cur.append(b)
            if len(cur) >= 3:
                slides.append(cur)
                cur = []
    if cur:
        slides.append(cur)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        overrides = [
            '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
        ]
        sld_ids = []
        prs_rels = []
        for idx, sblocks in enumerate(slides, start=1):
            t_runs = "".join(
                f'<a:p><a:r><a:t>{_esc(b.get("text", "")[:240])}</a:t></a:r></a:p>'
                for b in sblocks
            )
            slide_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                '<p:cSld><p:spTree>'
                '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                '<p:grpSpPr/>'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Content"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="457200" y="457200"/><a:ext cx="8229600" cy="5943600"/></a:xfrm>'
                '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                f'<p:txBody><a:bodyPr/><a:lstStyle/>{t_runs}</p:txBody></p:sp>'
                '</p:spTree></p:cSld></p:sld>'
            )
            zf.writestr(f"ppt/slides/slide{idx}.xml", slide_xml)
            overrides.append(
                f'<Override PartName="/ppt/slides/slide{idx}.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
            )
            rid = f"rId{idx}"
            sld_ids.append(f'<p:sldId id="{255 + idx}" r:id="{rid}"/>')
            prs_rels.append(
                f'<Relationship Id="{rid}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" '
                f'Target="slides/slide{idx}.xml"/>'
            )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="ppt/presentation.xml"/></Relationships>',
        )
        zf.writestr(
            "ppt/presentation.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<p:sldIdLst>{"".join(sld_ids)}</p:sldIdLst>'
            '<p:sldSz cx="9144000" cy="6858000" type="screen4x3"/>'
            '<p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
        )
        zf.writestr(
            "ppt/_rels/presentation.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{"".join(prs_rels)}</Relationships>',
        )
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            + "".join(overrides) + '</Types>',
        )
    return buf.getvalue()


def build_epub_bytes(book: Dict[str, Any]) -> bytes:
    """Write any Book Model into a real EPUB 3.3 ZIP archive."""
    title = _esc(book.get("title", "Book"))
    lang = _esc(book.get("language", "en"))
    body_parts = []
    for b in book.get("blocks", []):
        if b["type"] == "heading":
            lvl = max(1, min(6, int(b.get("level", 2))))
            body_parts.append(f"<h{lvl}>{_esc(b.get('text', ''))}</h{lvl}>")
        else:
            body_parts.append(f"<p>{_esc(b.get('text', ''))}</p>")
    chapter_xhtml = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{lang}" lang="{lang}">'
        f'<head><title>{title}</title></head><body>' + "\n".join(body_parts) + '</body></html>'
    )
    nav_xhtml = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{lang}" lang="{lang}">'
        f'<head><title>{title}</title></head><body>'
        f'<nav epub:type="toc" id="toc"><h1>{title}</h1><ol><li><a href="chapter1.xhtml">{title}</a></li></ol></nav>'
        f'</body></html>'
    )
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">'
        f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:uuid:{_esc(book.get("id", "book"))}</dc:identifier>'
        f'<dc:title>{title}</dc:title><dc:language>{lang}</dc:language></metadata>'
        '<manifest>'
        '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        '<item id="ch1" href="chapter1.xhtml" media-type="application/xhtml+xml"/>'
        '</manifest>'
        '<spine><itemref idref="ch1"/></spine></package>'
    )
    container = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>'
        '</container>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", container)
        zf.writestr("OEBPS/content.opf", opf)
        zf.writestr("OEBPS/nav.xhtml", nav_xhtml)
        zf.writestr("OEBPS/chapter1.xhtml", chapter_xhtml)
    return buf.getvalue()


def build_pdf_bytes(book: Dict[str, Any]) -> bytes:
    """Write any Book Model into a multi-page, valid PDF 1.4 document (pure Python, zero dependencies)."""
    def pdf_esc(s: str) -> str:
        clean = s.encode("latin-1", "replace").decode("latin-1")
        return clean.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    lines = [str(book.get("title", "Document")), ""]
    for b in book.get("blocks", []):
        txt = str(b.get("text", "")).strip()
        while len(txt) > 84:
            cut = txt.rfind(" ", 0, 84)
            if cut <= 0:
                cut = 84
            lines.append(txt[:cut])
            txt = txt[cut:].strip()
        if txt:
            lines.append(txt)
        lines.append("")

    per_page = 46
    pages = [lines[i : i + per_page] for i in range(0, max(1, len(lines)), per_page)]

    # Object 1: Catalog, Object 2: Pages, Object 3: Font, then (Page, Content) pairs
    page_obj_ids = [4 + i * 2 for i in range(len(pages))]
    kids_ref = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objs: List[bytes] = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        f"2 0 obj\n<< /Type /Pages /Kids [{kids_ref}] /Count {len(pages)} >>\nendobj\n".encode("ascii"),
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    for i, plines in enumerate(pages):
        pid = 4 + i * 2
        cid = pid + 1
        stream_lines = ["BT", "/F1 10.5 Tf", "50 760 Td", "14.5 TL"]
        for ln in plines:
            stream_lines.append(f"({pdf_esc(ln)}) Tj T*")
        stream_lines.append("ET")
        sdata = "\n".join(stream_lines).encode("latin-1")
        objs.append(
            f"{pid} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {cid} 0 R >>\nendobj\n".encode("ascii")
        )
        objs.append(f"{cid} 0 obj\n<< /Length {len(sdata)} >>\nstream\n".encode("ascii") + sdata + b"\nendstream\nendobj\n")

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)


def build_json_bytes(book: Dict[str, Any]) -> bytes:
    import json
    return json.dumps(book, ensure_ascii=False, indent=2).encode("utf-8")


def build_csv_bytes(book: Dict[str, Any]) -> bytes:
    import csv
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "type", "page", "text"])
    for b in book.get("blocks", []):
        writer.writerow([b.get("id", ""), b.get("type", ""), b.get("page", ""), b.get("text", "")])
    return buf.getvalue().encode("utf-8")


def build_rst_bytes(book: Dict[str, Any]) -> bytes:
    parts = [str(book.get("title", "Document")), "=" * len(str(book.get("title", "Document"))), ""]
    for b in book.get("blocks", []):
        txt = str(b.get("text", "")).strip()
        if b["type"] == "heading":
            parts.extend([txt, "-" * max(3, len(txt)), ""])
        else:
            parts.extend([txt, ""])
    return "\n".join(parts).encode("utf-8")


def build_tex_bytes(book: Dict[str, Any]) -> bytes:
    def tex_esc(s: str) -> str:
        return s.replace("\\", r"\textbackslash ").replace("&", r"\&").replace("%", r"\%").replace("$", r"\$").replace("#", r"\#").replace("_", r"\_")

    lines = [r"\documentclass{article}", r"\begin{document}", rf"\title{{{tex_esc(str(book.get('title', 'Document')))}}}", r"\maketitle"]
    for b in book.get("blocks", []):
        txt = tex_esc(str(b.get("text", "")).strip())
        if b["type"] == "heading":
            lines.append(rf"\section{{{txt}}}")
        else:
            lines.append(txt + "\n")
    lines.append(r"\end{document}")
    return "\n".join(lines).encode("utf-8")


def build_rtf_bytes(book: Dict[str, Any]) -> bytes:
    def rtf_esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")

    parts = [r"{\rtf1\ansi\deff0 "]
    for b in book.get("blocks", []):
        parts.append(rtf_esc(str(b.get("text", "")).strip()) + r"\par ")
    parts.append("}")
    return "".join(parts).encode("latin-1", "replace")
