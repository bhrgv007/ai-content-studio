"""Modular Multilingual Diagram Label Removal & Blank Worksheet Engine (Plan 1).

Decoupled modules communicating via the standardized `state.json` contract:
  - Module 1: Zero-prior multilingual script detector & functional classifier (TITLE/LABEL/SUB_LABEL/METADATA)
  - Module 2: Leader line & anchor association (Euclidean distance + directional ray-casting)
  - Module 4: Deterministic 1D vertical force-directed collision-free box layout solver
  - Module 5: Automated QA gates (Zero-Text Gate + Graph Integrity Gate + Box Collision Rate)

Zero external dependencies (pure Python 3 stdlib).
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple


# Unicode script ranges for zero-prior global script detection
_SCRIPT_RANGES: List[Tuple[str, int, int, str]] = [
    ("Arabic", 0x0600, 0x06FF, "rtl"),
    ("Arabic", 0x0750, 0x077F, "rtl"),
    ("Hebrew", 0x0590, 0x05FF, "rtl"),
    ("Armenian", 0x0530, 0x058F, "ltr"),
    ("Georgian", 0x10A0, 0x10FF, "ltr"),
    ("Devanagari", 0x0900, 0x097F, "ltr"),
    ("Bengali", 0x0980, 0x09FF, "ltr"),
    ("Thai", 0x0E00, 0x0E7F, "ltr"),
    ("Cyrillic", 0x0400, 0x04FF, "ltr"),
    ("Greek", 0x0370, 0x03FF, "ltr"),
    ("Hangul", 0xAC00, 0xD7AF, "ltr"),
    ("Hiragana", 0x3040, 0x309F, "ltr"),
    ("Katakana", 0x30A0, 0x30FF, "ltr"),
    ("CJK", 0x4E00, 0x9FFF, "ltr"),
    ("Latin", 0x0041, 0x024F, "ltr"),
]

_METADATA_PATTERNS = re.compile(
    r"^(?:fig(?:ure)?\.?\s*\d+|plate\s*\d+|page\s*\d+|p\.\s*\d+|©|copyright|cc\s*by|watermark|"
    r"scale\s*[:=]|all\s+rights\s+reserved|\d+\s*(?:mm|cm|µm|um|nm|px|m|km)|www\.|http)",
    re.I,
)


def detect_script_and_dir(text: str) -> Dict[str, str]:
    """Detect dominant Unicode script and text direction (ltr/rtl) with zero language prior."""
    counts: Dict[str, int] = {}
    dir_map: Dict[str, str] = {}
    for ch in text or "":
        cp = ord(ch)
        for name, lo, hi, direction in _SCRIPT_RANGES:
            if lo <= cp <= hi:
                counts[name] = counts.get(name, 0) + 1
                dir_map[name] = direction
                break
    if not counts:
        return {"script": "Latin", "dir": "ltr"}
    dominant = max(counts.items(), key=lambda kv: kv[1])[0]
    return {"script": dominant, "dir": dir_map[dominant]}


def _bbox_from_item(item: Dict[str, Any]) -> Tuple[float, float, float, float]:
    if "bbox" in item and isinstance(item["bbox"], (list, tuple)) and len(item["bbox"]) == 4:
        x0, y0, x1, y1 = (float(v) for v in item["bbox"])
        return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    poly = item.get("polygon") or []
    if poly:
        xs = [float(p[0]) for p in poly]
        ys = [float(p[1]) for p in poly]
        return (min(xs), min(ys), max(xs), max(ys))
    return (0.0, 0.0, 80.0, 24.0)


def classify_multilingual_text(
    items: List[Dict[str, Any]],
    resolution: Tuple[int, int] = (1200, 900),
) -> List[Dict[str, Any]]:
    """Module 1: Classify detected text elements into TITLE, LABEL, SUB_LABEL, or METADATA."""
    w, h = max(1, int(resolution[0])), max(1, int(resolution[1]))
    heights = [max(1.0, _bbox_from_item(it)[3] - _bbox_from_item(it)[1]) for it in items] or [20.0]
    sorted_h = sorted(heights)
    median_h = sorted_h[len(sorted_h) // 2]

    out: List[Dict[str, Any]] = []
    for idx, it in enumerate(items, start=1):
        txt = str(it.get("text") or "").strip()
        x0, y0, x1, y1 = _bbox_from_item(it)
        bh = max(1.0, y1 - y0)
        bw = max(1.0, x1 - x0)
        sd = detect_script_and_dir(txt)
        is_vertical = (sd["script"] in ("CJK", "Hiragana", "Katakana", "Hangul")) and (bh > bw * 1.8)

        # Functional role classification
        if _METADATA_PATTERNS.search(txt) or (y0 > h * 0.92 and len(txt) <= 28):
            cls = "METADATA"
        elif (y0 < h * 0.14 and bh >= median_h * 1.25) or (txt.isupper() and len(txt.split()) >= 2 and y0 < h * 0.2):
            cls = "TITLE"
        elif txt.startswith("(") and txt.endswith(")") or bh < median_h * 0.78:
            cls = "SUB_LABEL"
        else:
            cls = "LABEL"

        poly = it.get("polygon") or [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
        out.append({
            "id": str(it.get("id") or f"txt_{idx:02d}"),
            "text": txt,
            "class": str(it.get("class") or cls).upper(),
            "script": str(it.get("script") or sd["script"]),
            "dir": str(it.get("dir") or sd["dir"]),
            "vertical": bool(it.get("vertical", is_vertical)),
            "polygon": poly,
            "bbox": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)],
            "confidence": round(float(it.get("confidence", 0.95)), 4),
        })
    return out


def bind_leader_lines(
    text_elements: List[Dict[str, Any]],
    leader_lines: List[Dict[str, Any]],
    max_dist_px: float = 220.0,
) -> List[Dict[str, Any]]:
    """Module 2: 1-to-1 leader line terminus to nearest LABEL polygon (never sever anchors)."""
    candidates = [t for t in text_elements if t["class"] in ("LABEL", "SUB_LABEL")] or text_elements
    used_text_ids: set[str] = {str(ln["associated_text_id"]) for ln in leader_lines if ln.get("associated_text_id")}
    bound: List[Dict[str, Any]] = []
    for idx, line in enumerate(leader_lines, start=1):
        ax, ay = float(line["anchor_xy"][0]), float(line["anchor_xy"][1])
        tx, ty = float(line["terminus_xy"][0]), float(line["terminus_xy"][1])
        assoc = line.get("associated_text_id")
        if not assoc and candidates:
            scored = []
            for t in candidates:
                x0, y0, x1, y1 = t["bbox"]
                nx = max(x0, min(tx, x1))
                ny = max(y0, min(ty, y1))
                d = math.hypot(tx - nx, ty - ny)
                if d <= max_dist_px:
                    scored.append((t["id"] in used_text_ids, d, t["id"]))
            if scored:
                scored.sort()
                assoc = scored[0][2]
                used_text_ids.add(assoc)
        bound.append({
            "id": str(line.get("id") or f"line_{idx:02d}"),
            "anchor_xy": [round(ax, 1), round(ay, 1)],
            "terminus_xy": [round(tx, 1), round(ty, 1)],
            "waypoints": line.get("waypoints") or [],
            "associated_text_id": assoc,
            "stroke_color": str(line.get("stroke_color") or "#1A1A1A"),
            "stroke_width_px": round(float(line.get("stroke_width_px") or 1.5), 2),
        })
    return bound


def spread_pav(centres: List[float], sizes: List[float], gap: float) -> List[float]:
    """Exact 1D Pool Adjacent Violators (isotonic regression) solver.

    Minimizes total squared displacement from wanted centres while keeping order
    and guaranteeing at least `gap` clearance between adjacent boxes.
    """
    n = len(centres)
    if n == 0:
        return []
    order = sorted(range(n), key=lambda i: (centres[i], i))
    c = [float(centres[i]) for i in order]
    s = [float(sizes[i]) for i in order]
    off = [0.0]
    for i in range(n - 1):
        off.append(off[-1] + (s[i] + s[i + 1]) / 2.0 + gap)
    blocks: List[List[float]] = []
    for i in range(n):
        blocks.append([c[i] - off[i], 1.0])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            b = blocks.pop()
            a = blocks.pop()
            wsum = a[1] + b[1]
            blocks.append([(a[0] * a[1] + b[0] * b[1]) / wsum, wsum])
    y: List[float] = []
    pos = 0
    for val, cnt in blocks:
        for _ in range(int(cnt)):
            y.append(val + off[pos])
            pos += 1
    out = [0.0] * n
    for idx, orig_i in enumerate(order):
        out[orig_i] = y[idx]
    return out


def _boxes_overlap(a: List[float], b: List[float], gap: float = 0.0) -> bool:
    """a, b are [x, y, w, h]. Returns True if closer than `gap` on both axes."""
    ax0, ay0, ax1, ay1 = a[0], a[1], a[0] + a[2], a[1] + a[3]
    bx0, by0, bx1, by1 = b[0], b[1], b[0] + b[2], b[1] + b[3]
    return (min(ax1, bx1) - max(ax0, bx0) > -gap + 1e-6) and (min(ay1, by1) - max(ay0, by0) > -gap + 1e-6)


def solve_collision_free_boxes(
    text_elements: List[Dict[str, Any]],
    leader_lines: List[Dict[str, Any]],
    resolution: Tuple[int, int] = (1200, 900),
    padding_px: float = 10.0,
    edge_margin_px: float = 20.0,
) -> Tuple[List[Dict[str, Any]], float]:
    """Module 4: Exact PAV isotonic-regression solver for flush, collision-free empty label boxes.

    Matches Claude's `s3_layout_and_bundler/layout.py` behavior (pure Python 3 stdlib).
    Returns (boxes, collision_rate_percent).
    """
    w, h = max(100.0, float(resolution[0])), max(100.0, float(resolution[1]))
    txt_by_id = {t["id"]: t for t in text_elements}
    heights = [max(10.0, t["bbox"][3] - t["bbox"][1]) for t in text_elements if t["class"] == "LABEL"] or [20.0]
    median_h = sorted(heights)[len(heights) // 2]
    box_h = max(24.0, min(38.0, round(median_h * 1.5, 1)))
    box_w = max(92.0, min(round(w * 0.22, 1), round(box_h * 4.0, 1)))

    left_group: List[Dict[str, Any]] = []
    right_group: List[Dict[str, Any]] = []
    mid_x = w / 2.0

    for ln in leader_lines:
        tx, ty = float(ln["terminus_xy"][0]), float(ln["terminus_xy"][1])
        ax = float(ln["anchor_xy"][0])
        side = "left" if tx < mid_x else "right"
        t = txt_by_id.get(ln.get("associated_text_id") or "")
        entry = {
            "line_id": ln["id"],
            "text_id": ln.get("associated_text_id"),
            "side": side,
            "target_cy": max(edge_margin_px + box_h / 2, min(h - edge_margin_px - box_h / 2, ty)),
            "anchor_xy": [ax, float(ln["anchor_xy"][1])],
            "terminus_xy": [tx, ty],
            "stroke_color": ln.get("stroke_color", "#1A1A1A"),
            "stroke_width_px": ln.get("stroke_width_px", 1.5),
            "label_text": t["text"] if t else "",
        }
        (left_group if side == "left" else right_group).append(entry)

    def _relax_column(col: List[Dict[str, Any]], col_x: float) -> List[Dict[str, Any]]:
        if not col:
            return []
        col.sort(key=lambda e: e["target_cy"])
        want = [e["target_cy"] for e in col]
        solved = spread_pav(want, [box_h] * len(col), padding_px)
        # Keep strictly inside [edge_margin_px, h - edge_margin_px]
        min_cy = edge_margin_px + box_h / 2
        max_cy = h - edge_margin_px - box_h / 2
        if solved[0] < min_cy:
            shift = min_cy - solved[0]
            solved = [v + shift for v in solved]
        if solved[-1] > max_cy:
            shift = solved[-1] - max_cy
            solved = [max(min_cy, v - shift) for v in solved]
        # Guarantee monotonic clearance after clamp
        for i in range(1, len(solved)):
            if solved[i] < solved[i - 1] + box_h + padding_px:
                solved[i] = solved[i - 1] + box_h + padding_px

        boxes: List[Dict[str, Any]] = []
        for e, cy in zip(col, solved):
            by = round(cy - box_h / 2, 1)
            connect_x = round(col_x + box_w, 1) if e["side"] == "left" else round(col_x, 1)
            boxes.append({
                "line_id": e["line_id"],
                "text_id": e["text_id"],
                "side": e["side"],
                "rect": [round(col_x, 1), by, round(box_w, 1), round(box_h, 1)],
                "connector_end_xy": [connect_x, round(cy, 1)],
                "anchor_xy": e["anchor_xy"],
                "stroke_color": e["stroke_color"],
                "stroke_width_px": e["stroke_width_px"],
            })
        return boxes

    boxes = _relax_column(left_group, edge_margin_px) + _relax_column(right_group, w - edge_margin_px - box_w)

    overlaps = 0
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if _boxes_overlap(boxes[i]["rect"], boxes[j]["rect"], 0.0):
                overlaps += 1
    collision_rate = round((overlaps / len(boxes)) * 100.0, 2) if boxes else 0.0
    return boxes, collision_rate


def run_qa_gates(
    *,
    boxes: List[Dict[str, Any]],
    leader_lines: List[Dict[str, Any]],
    text_elements: Optional[List[Dict[str, Any]]] = None,
    resolution: Tuple[int, int] = (1200, 900),
    residual_ocr_texts: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Module 5: 8 strict publishing QA gates (matching Claude s4_qa_and_hitl/qa.py)."""
    residuals = residual_ocr_texts or []
    texts = text_elements or []
    w, h = float(resolution[0]), float(resolution[1])

    residual_chars = sum(len(str(r.get("text") or "").strip()) for r in residuals)
    box_by_line = {b["line_id"]: b for b in boxes}
    unmatched_lines = [ln["id"] for ln in leader_lines if ln["id"] not in box_by_line]
    integrity_pct = round(((len(leader_lines) - len(unmatched_lines)) / len(leader_lines)) * 100.0, 1) if leader_lines else 100.0

    # Gate 3: boxes_apart (zero overlap)
    overlap_pairs = sum(
        1 for i in range(len(boxes)) for j in range(i + 1, len(boxes))
        if _boxes_overlap(boxes[i]["rect"], boxes[j]["rect"], 0.0)
    )
    # Gate 4: boxes_on_canvas
    out_of_canvas = sum(
        1 for b in boxes
        if b["rect"][0] < 0 or b["rect"][1] < 0 or (b["rect"][0] + b["rect"][2]) > w + 1.0 or (b["rect"][1] + b["rect"][3]) > h + 1.0
    )
    # Gate 5: labels_linked
    label_items = [t for t in texts if t.get("class") == "LABEL"]
    linked_ids = {ln.get("associated_text_id") for ln in leader_lines if ln.get("associated_text_id")}
    linked_labels = sum(1 for t in label_items if t["id"] in linked_ids)
    # Gate 6: no_orphan_leaders
    orphan_leaders = [ln["id"] for ln in leader_lines if not ln.get("associated_text_id")]
    # Gate 7: text_confidence (>= 0.80)
    low_conf = [t["id"] for t in texts if float(t.get("confidence", 1.0)) < 0.8]

    retry_masks = []
    for r in residuals:
        x0, y0, x1, y1 = _bbox_from_item(r)
        retry_masks.append([round(max(0, x0 - 5), 1), round(max(0, y0 - 5), 1), round(x1 + 5, 1), round(y1 + 5, 1)])

    checks = [
        {"name": "zero_text", "ok": residual_chars == 0, "detail": f"{residual_chars} characters left on the clean plate"},
        {"name": "leaders_reach_boxes", "ok": len(unmatched_lines) == 0, "detail": f"{len(unmatched_lines)} leader(s) do not end at their box"},
        {"name": "boxes_apart", "ok": overlap_pairs == 0, "detail": f"{overlap_pairs} overlapping box pair(s)"},
        {"name": "boxes_on_canvas", "ok": out_of_canvas == 0, "detail": f"{out_of_canvas} box(es) outside the canvas"},
        {"name": "labels_linked", "ok": (not label_items) or (linked_labels == len(label_items)), "detail": f"{linked_labels} of {len(label_items)} labels have a leader"},
        {"name": "no_orphan_leaders", "ok": len(orphan_leaders) == 0, "detail": f"{len(orphan_leaders)} leader(s) without a label"},
        {"name": "leaders_complete", "ok": len(unmatched_lines) == 0, "detail": f"{len(leader_lines) - len(unmatched_lines)} of {len(leader_lines)} leaders connected"},
        {"name": "text_confidence", "ok": len(low_conf) == 0, "detail": f"{len(low_conf)} label(s) read with low confidence (<0.80)"},
    ]

    return {
        "passed": all(c["ok"] for c in checks),
        "checks": checks,
        "zero_text_gate": {
            "passed": residual_chars == 0,
            "residual_char_count": residual_chars,
            "retry_dilated_boxes": retry_masks,
        },
        "graph_integrity_gate": {
            "passed": len(unmatched_lines) == 0,
            "lines_total": len(leader_lines),
            "lines_connected": len(leader_lines) - len(unmatched_lines),
            "integrity_percent": integrity_pct,
            "floating_lines": unmatched_lines,
        },
        "all_passed": (residual_chars == 0) and (len(unmatched_lines) == 0) and (overlap_pairs == 0),
    }


def run_diagram_pipeline(
    *,
    image_id: str = "fig_custom",
    resolution: Tuple[int, int] = (1200, 900),
    background_profile: Optional[Dict[str, Any]] = None,
    text_elements: Optional[List[Dict[str, Any]]] = None,
    leader_lines: Optional[List[Dict[str, Any]]] = None,
    residual_ocr_texts: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Execute Modules 1 -> 2 -> 4 -> 5 and return the standardized state.json contract."""
    raw_texts = text_elements or []
    raw_lines = leader_lines or []

    # Synthesize leader lines from LABEL bboxes when caller supplies OCR boxes without explicit lines
    classified = classify_multilingual_text(raw_texts, resolution=resolution)
    if not raw_lines:
        w, h = float(resolution[0]), float(resolution[1])
        mid_x = w / 2.0
        for idx, t in enumerate(classified, start=1):
            if t["class"] != "LABEL":
                continue
            x0, y0, x1, y1 = t["bbox"]
            cy = round((y0 + y1) / 2, 1)
            if (x0 + x1) / 2 < mid_x:
                term_x, anch_x = x1 + 6, min(mid_x - 10, x1 + 90)
            else:
                term_x, anch_x = x0 - 6, max(mid_x + 10, x0 - 90)
            raw_lines.append({
                "id": f"line_{idx:02d}",
                "anchor_xy": [round(anch_x, 1), cy],
                "terminus_xy": [round(term_x, 1), cy],
                "associated_text_id": t["id"],
                "stroke_color": "#1A1A1A",
                "stroke_width_px": 1.5,
            })

    bound_lines = bind_leader_lines(classified, raw_lines)
    boxes, collision_rate = solve_collision_free_boxes(classified, bound_lines, resolution=resolution)
    qa = run_qa_gates(
        boxes=boxes,
        leader_lines=bound_lines,
        text_elements=classified,
        resolution=resolution,
        residual_ocr_texts=residual_ocr_texts,
    )

    scripts = sorted({t["script"] for t in classified})
    by_class: Dict[str, int] = {}
    for t in classified:
        by_class[t["class"]] = by_class.get(t["class"], 0) + 1

    return {
        "image_id": image_id,
        "resolution": [int(resolution[0]), int(resolution[1])],
        "background_profile": background_profile or {"type": "solid", "hex": "#FFFFFF", "grain_level": 0.0},
        "scripts_detected": scripts,
        "class_counts": by_class,
        "text_elements": classified,
        "leader_lines": bound_lines,
        "worksheet_boxes": boxes,
        "metrics": {
            "box_collision_rate_percent": collision_rate,
            "zero_text_passed": qa["zero_text_gate"]["passed"],
            "graph_integrity_percent": qa["graph_integrity_gate"]["integrity_percent"],
        },
        "qa_gates": qa,
    }
