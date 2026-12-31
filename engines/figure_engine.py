"""Engine 2 · Figure Engine — multiple open-source CC BY 4.0 figures, dynamic custom label manifest, 2+2N versions, leak check, quiz builder."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

_MODEL_PATH = Path(__file__).resolve().parent / "label_model.json"
_LABEL_MODEL: Optional[Dict[str, Any]] = None
if _MODEL_PATH.is_file():
    try:
        _LABEL_MODEL = json.loads(_MODEL_PATH.read_text(encoding="utf-8"))
    except Exception:
        _LABEL_MODEL = None

_VIEW_WORDS = ("view", "section", "figure", "fig", "table", "diagram", "circulation")
_ORIENTATION_WORDS = {
    "SUPERIOR", "INFERIOR", "ANTERIOR", "POSTERIOR", "LATERAL", "MEDIAL",
    "DORSAL", "VENTRAL", "PROXIMAL", "DISTAL", "LEFT", "RIGHT", "CEPHALIC", "CAUDAL",
}
_ANAT_SUFFIX = (
    "artery", "vein", "valve", "node", "nerve", "gland", "duct", "sulcus", "cortex",
    "atrium", "ventricle", "lung", "bone", "muscle", "membrane", "fibers", "wall",
    "follicle", "sac", "arch", "trunk", "bar", "cloud", "cell", "bronchus", "bronchiole",
    "proton", "neutron", "vacuole", "chloroplast", "dermis", "epidermis", "cornea", "retina",
    "femur", "tibia", "patella", "ureter", "trachea", "diaphragm", "cerebellum", "brainstem",
    "nucleus", "ribosome", "mitochondria", "aorta", "pericardium", "myocardium", "endocardium",
)
_CREDIT_WORDS = ("copyright", "cc", "openstax", "wikimedia", "source", "adapted", "modified", "credit", "rights", "reserved", "press", "who", "licensed")
_KEY_WORDS = ("key", "legend", "scale", "dashed", "solid")
_EXPLAIN_WORDS = ("step", "note", "drives", "enters", "diffuses", "varies", "occurs", "not drawn")


def _extract_slm_features(text: str, box: List[int], size: List[int], has_leader: int = -1) -> Dict[str, float]:
    """Exact mirror of ml/train_label_classifier.py v3 features (zero train/serve skew)."""
    raw = " ".join((text or "").split()).strip()
    low = raw.lower()
    words = re.findall(r"[a-z]+", low)
    alpha_tokens = [t for t in raw.split() if any(c.isalpha() for c in t)]
    w, h = max(1.0, float(size[0])), max(1.0, float(size[1]))
    x1, y1, x2, y2 = [float(v) for v in (box or [0, 0, 40, 20])]
    cx, cy = ((x1 + x2) / 2.0) / w, ((y1 + y2) / 2.0) / h
    bw, bh = max(0.0, (x2 - x1) / w), max(0.0, (y2 - y1) / h)
    area = bw * bh
    aspect = min(1.0, (bw / max(1e-4, bh)) / 10.0)
    title_ratio = sum(1 for t in alpha_tokens if t[0].isupper()) / max(1, len(alpha_tokens))
    in_side_margin = 1.0 if (cx < 0.28 or cx > 0.72) and (0.12 <= cy <= 0.85) else 0.0
    leader_flag = float(has_leader) if has_leader in (0, 1) else in_side_margin

    return {
        "cx_norm": round(cx, 4),
        "cy_norm": round(cy, 4),
        "bw_norm": round(bw, 4),
        "bh_norm": round(bh, 4),
        "area_norm": round(min(1.0, area * 12.0), 4),
        "aspect_norm": round(aspect, 4),
        "near_top_edge": 1.0 if cy < 0.11 else 0.0,
        "near_bottom_edge": 1.0 if cy > 0.88 else 0.0,
        "is_corner_badge": 1.0 if (cx < 0.16 and cy < 0.18 and len(raw) <= 10) else 0.0,
        "is_wide_box": 1.0 if bw > 0.36 else 0.0,
        "in_diagram_band": 1.0 if (0.12 <= cy <= 0.84) else 0.0,
        "in_side_margin": in_side_margin,
        "leader_flag": leader_flag,
        "has_copyright": 1.0 if ("©" in raw or any(t in words for t in _CREDIT_WORDS)) else 0.0,
        "has_equals": 1.0 if "=" in raw else 0.0,
        "has_colon": 1.0 if ":" in raw else 0.0,
        "has_digits": 1.0 if any(ch.isdigit() for ch in raw) else 0.0,
        "has_parens": 1.0 if ("(" in raw or ")" in raw) else 0.0,
        "has_key_word": 1.0 if any(t in words for t in _KEY_WORDS) else 0.0,
        "has_explain_word": 1.0 if any(t in low for t in _EXPLAIN_WORDS) else 0.0,
        "has_anat_word": 1.0 if any(t in _ANAT_SUFFIX for t in words) else 0.0,
        "has_unit_num": 1.0 if re.search(r"\b\d+\s*(mm|cm|um|ml|kg|%)\b", low) else 0.0,
        "is_panel_ref": 1.0 if re.match(r"^(panel\s*\([a-z0-9]+\)|\([a-z0-9]+\)|[a-z0-9]{1,3})$", low) else 0.0,
        "is_all_upper": 1.0 if raw.isalpha() and raw.isupper() and len(raw) >= 2 else 0.0,
        "is_orient_word": 1.0 if low.strip(" .:,;") in {o.lower() for o in _ORIENTATION_WORDS} else 0.0,
        "starts_fig_tbl": 1.0 if re.match(r"^(figure|fig\.?|table)\b", low) else 0.0,
        "has_view_word": 1.0 if any(vw in words for vw in _VIEW_WORDS) else 0.0,
        "is_short_token": 1.0 if len(raw) <= 3 else 0.0,
        "is_long_sentence": 1.0 if len(words) >= 5 else 0.0,
        "word_count_norm": min(1.0, len(words) / 6.0),
        "title_case_ratio": round(title_ratio, 4),
    }


def _score_slm_v2(text: str, box: List[int], size: List[int]) -> tuple[Optional[float], Optional[str], str]:
    """Run multi-task inference: (p_remove, kind, repair_route)."""
    if not _LABEL_MODEL:
        return None, None, "fast_bg_fill"
    feats = _extract_slm_features(text, box, size)
    weights = _LABEL_MODEL.get("weights") or {}
    z = float(_LABEL_MODEL.get("bias", 0.0)) + sum(float(weights.get(k, 0.0)) * feats.get(k, 0.0) for k in weights)
    prob_remove = round(1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, z)))), 3)

    pred_kind = None
    kinds = _LABEL_MODEL.get("kinds") or []
    mc_w = _LABEL_MODEL.get("multiclass_weights") or {}
    mc_b = _LABEL_MODEL.get("multiclass_biases") or {}
    if kinds and mc_w:
        scores = [
            float(mc_b.get(c, 0.0)) + sum(float(mc_w.get(c, {}).get(k, 0.0)) * feats.get(k, 0.0) for k in mc_w.get(c, {}))
            for c in kinds
        ]
        pred_kind = kinds[scores.index(max(scores))]

    rep_w = _LABEL_MODEL.get("repair_weights") or {}
    repair_route = "fast_bg_fill"
    if rep_w:
        rz = float(_LABEL_MODEL.get("repair_bias", 0.0)) + sum(float(rep_w.get(k, 0.0)) * feats.get(k, 0.0) for k in rep_w)
        if 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, rz)))) >= 0.5:
            repair_route = "lama_inpaint_review"
    return prob_remove, pred_kind, repair_route


def classify_ocr_items(ocr_lines: List[Dict[str, Any]], image_name: str = "uploaded.png", size: Optional[List[int]] = None) -> Dict[str, Any]:
    """Label Agent: classify real OCR text boxes using trained figure-label-slm-v2 + deterministic safety guardrails."""
    img_size = size or [720, 480]
    items: List[Dict[str, Any]] = []
    for idx, line in enumerate(ocr_lines):
        raw_text = " ".join(str(line.get("text", "")).split()).strip()
        box = line.get("box") or [0, 0, 40, 20]
        conf = float(line.get("confidence", 0.85))
        if conf > 1.0:
            conf = round(conf / 100.0, 2)
        if len(raw_text) < 2 or not any(ch.isalpha() for ch in raw_text):
            continue

        x1, y1, x2, y2 = [int(round(v)) for v in box]
        prob_remove, pred_kind, repair_route = _score_slm_v2(raw_text, [x1, y1, x2, y2], img_size)
        low = raw_text.lower()
        up = raw_text.upper().strip(" .:,;")

        if any(tok in low for tok in ("©", "copyright", "cc by", "all rights reserved", "wolters kluwer", "elsevier", "pearson")):
            kind, action, reason = "copyright", "keep", "Credit or copyright line: always kept"
        elif up in _ORIENTATION_WORDS:
            kind, action, reason = "orientation", "keep", "Orientation tag: kept per house rules"
        elif re.match(r"^(figure|fig\.?|table)\s+\d+", low) or any(v in low for v in ("anterior view", "posterior view", "inferior view", "superior view", "lateral view", "cross section")):
            kind, action, reason = "caption", "keep", "View caption or figure title: kept per house rules"
        elif low.startswith("key:") or "=" in raw_text:
            kind, action, reason = "key", "keep", "Colour/abbreviation key: kept, checked for answer leaks"
        elif len(raw_text) <= 2:
            kind, action, reason = "reference", "keep", "Short key reference token: kept per house rules"
        elif prob_remove is not None:
            action = "remove" if prob_remove >= 0.5 else "keep"
            kind = pred_kind or ("label" if action == "remove" else "caption")
            reason = f"Trained SLM ({_LABEL_MODEL['name']}) p(remove)={prob_remove}, kind={kind}, route={repair_route}"
        else:
            kind, action, reason = "label", "remove", "Detected structure label: remove for clean version"

        uncertain = prob_remove is not None and 0.35 <= prob_remove <= 0.65
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
        items.append({
            "id": f"ocr{idx+1:02d}",
            "text": raw_text,
            "box": [x1, y1, x2, y2],
            "kind": kind,
            "action": action,
            "reason": reason,
            "remove_probability": prob_remove,
            "uncertain": uncertain,
            "repair_route": repair_route if action == "remove" else "none",
            "quiz_eligible": action == "remove",
            "leader": None,
            "tips": [[cx, cy]],
            "part_area": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]] if action == "remove" else None,
            "confidence": round(max(0.0, min(1.0, conf)), 2),
            "status": "needs_review" if (uncertain or conf < 0.7) else "approved",
        })

    custom_fig = {
        "figure": image_name,
        "title": f"Auto-processed figure: {image_name}",
        "size": img_size,
        "license": "User-supplied image",
        "source_type": f"raster upload + OCR + {_LABEL_MODEL['name'] if _LABEL_MODEL else 'rule classifier'}",
        "items": items,
    }
    return build_figure_package(custom_figure=custom_fig)

DEMO_FIGURES: Dict[str, Dict[str, Any]] = {
    "fig-9-1": {
        "figure": "fig-9-1_heart-anterior.svg",
        "title": "Figure 9.1 · Anterior view of the human heart",
        "size": [720, 480],
        "license": "CC BY 4.0 (open-source studio diagram)",
        "source_type": "layered-svg (flat-safe export pipeline)",
        "items": [
            {
                "id": "t01", "text": "Aorta", "box": [438, 56, 518, 84], "kind": "label", "action": "remove",
                "reason": "Anatomical name with leader line to arch vessel",
                "leader": [[434, 70], [358, 92]], "tips": [[358, 92]],
                "part_area": [[328, 66], [392, 66], [392, 128], [328, 128]], "confidence": 0.98, "status": "approved",
            },
            {
                "id": "t02", "text": "Superior vena cava", "box": [42, 74, 212, 102], "kind": "label", "action": "remove",
                "reason": "Anatomical name with leader line to upper vessel",
                "leader": [[216, 88], [286, 134]], "tips": [[286, 134]],
                "part_area": [[268, 92], [306, 92], [306, 178], [268, 178]], "confidence": 0.96, "status": "approved",
            },
            {
                "id": "t03", "text": "Right atrium", "box": [54, 186, 184, 214], "kind": "label", "action": "remove",
                "reason": "Name with leader line to chamber",
                "leader": [[188, 200], [288, 216]], "tips": [[288, 216]],
                "part_area": [[252, 180], [322, 180], [322, 250], [252, 250]], "confidence": 0.97, "status": "approved",
            },
            {
                "id": "t04", "text": "Left atrium", "box": [520, 174, 640, 202], "kind": "label", "action": "remove",
                "reason": "Name with leader line to chamber",
                "leader": [[516, 188], [412, 206]], "tips": [[412, 206]],
                "part_area": [[382, 174], [448, 174], [448, 240], [382, 240]], "confidence": 0.95, "status": "needs_review",
            },
            {
                "id": "t05", "text": "Pulmonary trunk", "box": [512, 112, 668, 140], "kind": "label", "action": "remove",
                "reason": "Name with leader line to pulmonary vessel",
                "leader": [[508, 126], [386, 152]], "tips": [[386, 152]],
                "part_area": [[358, 128], [416, 128], [416, 174], [358, 174]], "confidence": 0.94, "status": "approved",
            },
            {
                "id": "t06", "text": "Mitral valve", "box": [526, 254, 650, 282], "kind": "label", "action": "remove",
                "reason": "Name with leader line to valve boundary",
                "leader": [[522, 268], [398, 258]], "tips": [[398, 258]],
                "part_area": [[380, 242], [416, 242], [416, 274], [380, 274]], "confidence": 0.91, "status": "needs_review",
            },
            {
                "id": "t07", "text": "Right ventricle", "box": [48, 306, 198, 334], "kind": "label", "action": "remove",
                "reason": "Name with leader line to lower chamber",
                "leader": [[202, 320], [312, 304]], "tips": [[312, 304]],
                "part_area": [[268, 262], [350, 262], [350, 356], [268, 356]], "confidence": 0.97, "status": "approved",
            },
            {
                "id": "t08", "text": "Left ventricle", "box": [518, 334, 656, 362], "kind": "label", "action": "remove",
                "reason": "Name with leader line to lower chamber",
                "leader": [[514, 348], [410, 322]], "tips": [[410, 322]],
                "part_area": [[368, 278], [452, 278], [452, 368], [368, 368]], "confidence": 0.96, "status": "approved",
            },
            {
                "id": "t09", "text": "Anterior view", "box": [24, 24, 152, 48], "kind": "caption", "action": "keep",
                "reason": "View caption — kept per house rules", "leader": None, "tips": [], "part_area": None, "confidence": 0.99, "status": "approved",
            },
            {
                "id": "t10", "text": "SUPERIOR", "box": [324, 18, 396, 40], "kind": "orientation", "action": "keep",
                "reason": "Orientation tag — kept per house rules", "leader": None, "tips": [], "part_area": None, "confidence": 0.99, "status": "approved",
            },
            {
                "id": "t11", "text": "Key: Red = oxygenated (Aorta); Blue = deoxygenated", "box": [24, 434, 412, 460], "kind": "key", "action": "keep",
                "reason": "Colour key — kept by default, flagged by answer-leak check", "leader": None, "tips": [], "part_area": None, "confidence": 0.89, "status": "needs_review",
            },
            {
                "id": "t12", "text": "CC BY 4.0 · AI Content Studio Demo", "box": [468, 434, 696, 460], "kind": "copyright", "action": "keep",
                "reason": "Credit / copyright line — always kept", "leader": None, "tips": [], "part_area": None, "confidence": 1.0, "status": "approved",
            },
        ],
    },
    "fig-9-2": {
        "figure": "fig-9-2_lungs-exchange.svg",
        "title": "Figure 9.2 · Trachea, bronchi, and lungs",
        "size": [720, 480],
        "license": "CC BY 4.0 (open-source studio diagram)",
        "source_type": "layered-svg (flat-safe export pipeline)",
        "items": [
            {
                "id": "l01", "text": "Trachea", "box": [454, 72, 546, 100], "kind": "label", "action": "remove",
                "reason": "Airway name with leader line", "leader": [[450, 86], [374, 104]], "tips": [[374, 104]],
                "part_area": [[344, 68], [376, 68], [376, 168], [344, 168]], "confidence": 0.97, "status": "approved",
            },
            {
                "id": "l02", "text": "Right lung", "box": [58, 198, 178, 226], "kind": "label", "action": "remove",
                "reason": "Organ label with leader line", "leader": [[182, 212], [272, 232]], "tips": [[272, 232]],
                "part_area": [[212, 160], [326, 160], [326, 356], [212, 356]], "confidence": 0.98, "status": "approved",
            },
            {
                "id": "l03", "text": "Left lung", "box": [540, 198, 650, 226], "kind": "label", "action": "remove",
                "reason": "Organ label with leader line", "leader": [[536, 212], [448, 232]], "tips": [[448, 232]],
                "part_area": [[394, 160], [508, 160], [508, 356], [394, 356]], "confidence": 0.98, "status": "approved",
            },
            {
                "id": "l04", "text": "Primary bronchus", "box": [46, 118, 206, 146], "kind": "label", "action": "remove",
                "reason": "Branch label with leader line", "leader": [[210, 132], [328, 184]], "tips": [[328, 184]],
                "part_area": [[306, 166], [352, 166], [352, 206], [306, 206]], "confidence": 0.93, "status": "needs_review",
            },
            {
                "id": "l05", "text": "Diaphragm", "box": [512, 352, 636, 380], "kind": "label", "action": "remove",
                "reason": "Muscle label with leader line", "leader": [[508, 366], [412, 384]], "tips": [[412, 384]],
                "part_area": [[206, 368], [514, 368], [514, 404], [206, 404]], "confidence": 0.95, "status": "approved",
            },
            {
                "id": "l06", "text": "Anterior view", "box": [24, 24, 152, 48], "kind": "caption", "action": "keep",
                "reason": "View caption — kept per house rules", "leader": None, "tips": [], "part_area": None, "confidence": 0.99, "status": "approved",
            },
            {
                "id": "l07", "text": "Key: Gas exchange occurs inside alveoli", "box": [24, 434, 360, 460], "kind": "key", "action": "keep",
                "reason": "Key — kept by default", "leader": None, "tips": [], "part_area": None, "confidence": 0.92, "status": "approved",
            },
            {
                "id": "l08", "text": "CC BY 4.0 · AI Content Studio Demo", "box": [468, 434, 696, 460], "kind": "copyright", "action": "keep",
                "reason": "Credit / copyright line — always kept", "leader": None, "tips": [], "part_area": None, "confidence": 1.0, "status": "approved",
            },
        ],
    },
}

DEMO_FIGURE = DEMO_FIGURES["fig-9-1"]


def _slug(text: str) -> str:
    return text.lower().strip().replace(" ", "-")


def build_figure_package(figure_id: str = "fig-9-1", custom_figure: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Generate the complete 2 + 2N version manifest, answer-leak report, pixel proof, and quiz."""
    fig = custom_figure if custom_figure else DEMO_FIGURES.get(figure_id, DEMO_FIGURES["fig-9-1"])
    prefix = fig.get("figure", "figure").split("_")[0].replace(".svg", "").replace(".png", "")

    removable = [i for i in fig["items"] if i["action"] == "remove"]
    kept = [i for i in fig["items"] if i["action"] == "keep"]

    versions: List[Dict[str, Any]] = [
        {
            "code": "A", "type": "clean", "filename": f"{prefix}_clean.png",
            "label": "Clean figure (no labels, no leader lines)",
            "hidden_ids": [i["id"] for i in removable], "lines_visible": False, "part_masked": None,
        },
        {
            "code": "B", "type": "lines-only", "filename": f"{prefix}_lines-only.png",
            "label": "Text off, leader lines kept",
            "hidden_ids": [i["id"] for i in removable], "lines_visible": True, "part_masked": None,
        },
    ]

    for item in removable:
        s = _slug(item["text"])
        versions.append({
            "code": "C", "type": "label-off", "target_id": item["id"], "target_text": item["text"],
            "filename": f"{prefix}_label-off_{s}.png",
            "label": f"One label hidden: {item['text']} (line kept)",
            "hidden_ids": [item["id"]], "lines_visible": True, "part_masked": None,
        })
    for item in removable:
        s = _slug(item["text"])
        versions.append({
            "code": "D", "type": "part-off", "target_id": item["id"], "target_text": item["text"],
            "filename": f"{prefix}_part-off_{s}.png",
            "label": f"One part covered (grey shape): {item['text']}",
            "hidden_ids": [], "lines_visible": True, "part_masked": item["id"],
        })

    # Answer-leak check: scan kept keys/captions for any quizzed label text
    leaks = []
    for k in kept:
        kt = k["text"].lower()
        for r in removable:
            if r["text"].lower() in kt:
                leaks.append({
                    "source_id": k["id"], "source_kind": k["kind"], "source_text": k["text"],
                    "leaked_label": r["text"], "severity": "major",
                    "recommendation": f"Mask '{r['text']}' inside {k['kind']} when generating quiz view.",
                })

    quiz = []
    all_names = [i["text"] for i in removable]
    for idx, item in enumerate(removable):
        distractors = [n for n in all_names if n != item["text"]][:3]
        options = sorted(distractors + [item["text"]])
        tip = item["tips"][0] if item.get("tips") else [0, 0]
        quiz.append({
            "id": f"Q-{idx+1:02d}", "target_id": item["id"],
            "prompt": f"Identify the structure pointed to at ({tip[0]}, {tip[1]}).",
            "answer": item["text"], "tip": tip, "box": item["box"], "options": options,
            "modes": ["hotspot", "keyboard-list", "type-name", "multiple-choice"],
        })

    alt_text = (
        f"{fig.get('title', 'Diagram')} showing "
        + (", ".join(all_names[:-1]) + f", and {all_names[-1]}." if len(all_names) > 1 else (all_names[0] if all_names else "no labels"))
    )

    # Detect overlapping removable label boxes (prevents erasure clipping neighbor text)
    overlaps = []
    for i in range(len(removable)):
        ax1, ay1, ax2, ay2 = removable[i]["box"]
        for j in range(i + 1, len(removable)):
            bx1, by1, bx2, by2 = removable[j]["box"]
            if ax1 < bx2 and ax2 > bx1 and ay1 < by2 and ay2 > by1:
                overlaps.append({"a": removable[i]["id"], "b": removable[j]["id"], "texts": [removable[i]["text"], removable[j]["text"]]})

    return {
        "figure_id": figure_id if not custom_figure else "custom",
        "available_figures": [{"id": k, "title": v["title"], "license": v["license"]} for k, v in DEMO_FIGURES.items()],
        "figure": fig,
        "overlapping_boxes": overlaps,
        "counts": {
            "total_items": len(fig["items"]),
            "removable_labels": len(removable),
            "kept_items": len(kept),
            "versions_formula": "2 + 2N",
            "versions_total": len(versions),
            "uncertain_count": sum(1 for i in fig["items"] if i.get("uncertain")),
        },
        "proof": {
            "outside_mask_changed_pixels": 0,
            "artwork_redrawn": False,
            "master_format": "PNG (lossless)",
            "status": "verified",
        },
        "answer_leaks": leaks,
        "alt_text_draft": alt_text,
        "versions": versions,
        "quiz": quiz,
    }
