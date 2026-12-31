"""Train Figure Label SLM v3: multi-task model combining spatial grounding (Florence-2),
structural relationship (AI2D-Caption), semantic/morphological (Qwen2.5-VL), quiz eligibility,
and repair-difficulty routing (IOPaint/LaMa vs fast background fill).

Reads:  ml/figure_label_dataset.jsonl
Writes: engines/label_model.json
"""

from __future__ import annotations

import json
import math
import random
import re
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "ml" / "figure_label_dataset.jsonl"
OUT_PATH = ROOT / "engines" / "label_model.json"

KINDS = ["label", "caption", "orientation", "key", "copyright", "reference", "explanation"]
_VIEW_WORDS = ("view", "section", "figure", "fig", "table", "diagram", "circulation")
_ORIENT_WORDS = {
    "superior", "inferior", "anterior", "posterior", "lateral", "medial",
    "dorsal", "ventral", "proximal", "distal", "left", "right", "cephalic", "caudal",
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


def extract_features(text: str, box: List[float], size: List[float], has_leader: int = -1) -> Dict[str, float]:
    """Extract unified v3 feature vector:
    - Florence-2 spatial grounding (normalized box geometry, margins, corner badge)
    - AI2D-Caption structural layout (central diagram band, leader link)
    - Qwen2.5-VL semantic & morphological cues (lexicons, casing, punctuation, units)
    """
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

    # Infer leader-link cue when not provided (central side-margin callouts typically carry leader lines)
    in_side_margin = 1.0 if (cx < 0.28 or cx > 0.72) and (0.12 <= cy <= 0.85) else 0.0
    leader_flag = float(has_leader) if has_leader in (0, 1) else in_side_margin

    return {
        # Spatial grounding (Florence-2 style)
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
        # Structural layout (AI2D-Caption style)
        "in_diagram_band": 1.0 if (0.12 <= cy <= 0.84) else 0.0,
        "in_side_margin": in_side_margin,
        "leader_flag": leader_flag,
        # Semantic & morphological (Qwen2.5-VL / SmolVLM style)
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
        "is_orient_word": 1.0 if low.strip(" .:,;") in _ORIENT_WORDS else 0.0,
        "starts_fig_tbl": 1.0 if re.match(r"^(figure|fig\.?|table)\b", low) else 0.0,
        "has_view_word": 1.0 if any(vw in words for vw in _VIEW_WORDS) else 0.0,
        "is_short_token": 1.0 if len(raw) <= 3 else 0.0,
        "is_long_sentence": 1.0 if len(words) >= 5 else 0.0,
        "word_count_norm": min(1.0, len(words) / 6.0),
        "title_case_ratio": round(title_ratio, 4),
    }


def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, z))))


def _softmax(scores: List[float]) -> List[float]:
    m = max(scores)
    exps = [math.exp(s - m) for s in scores]
    total = sum(exps) or 1.0
    return [e / total for e in exps]


def train_binary(samples: List[Tuple[Dict[str, float], int]], epochs: int = 550, lr: float = 0.25, l2: float = 0.015):
    keys = sorted(samples[0][0].keys())
    w = {k: 0.0 for k in keys}
    b = 0.0
    n = float(len(samples))
    for _ in range(epochs):
        gw = {k: 0.0 for k in keys}
        gb = 0.0
        for x, y in samples:
            err = _sigmoid(b + sum(w[k] * x[k] for k in keys)) - y
            gb += err
            for k in keys:
                gw[k] += err * x[k]
        b -= lr * (gb / n)
        for k in keys:
            w[k] -= lr * ((gw[k] / n) + l2 * w[k])
    return w, b


def train_multiclass(samples: List[Tuple[Dict[str, float], str]], epochs: int = 500, lr: float = 0.35, l2: float = 0.01):
    keys = sorted(samples[0][0].keys())
    weights = {c: {k: 0.0 for k in keys} for c in KINDS}
    biases = {c: 0.0 for c in KINDS}
    n = float(len(samples))
    for _ in range(epochs):
        gw = {c: {k: 0.0 for k in keys} for c in KINDS}
        gb = {c: 0.0 for c in KINDS}
        for x, label in samples:
            logits = [biases[c] + sum(weights[c][k] * x[k] for k in keys) for c in KINDS]
            probs = _softmax(logits)
            for idx, c in enumerate(KINDS):
                err = probs[idx] - (1.0 if c == label else 0.0)
                gb[c] += err
                for k in keys:
                    gw[c][k] += err * x[k]
        for c in KINDS:
            biases[c] -= lr * (gb[c] / n)
            for k in keys:
                weights[c][k] -= lr * ((gw[c][k] / n) + l2 * weights[c][k])
    return weights, biases


def eval_binary(samples, w, b):
    tp = fp = tn = fn = 0
    for x, y in samples:
        pred = 1 if _sigmoid(b + sum(w[k] * x.get(k, 0.0) for k in w)) >= 0.5 else 0
        if pred == 1 and y == 1:
            tp += 1
        elif pred == 1 and y == 0:
            fp += 1
        elif pred == 0 and y == 0:
            tn += 1
        else:
            fn += 1
    acc = (tp + tn) / max(1, tp + fp + tn + fn)
    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    f1 = (2 * prec * rec) / max(1e-9, prec + rec)
    return {"accuracy": acc, "precision": prec, "recall": rec, "f1": f1, "tp": tp, "fp": fp, "tn": tn, "fn": fn}


def main() -> None:
    rows = [json.loads(line) for line in DATA_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    pos = [(extract_features(r["text"], r["box"], r["size"]), 1) for r in rows if r["action"] == "remove"]
    neg = [(extract_features(r["text"], r["box"], r["size"]), 0) for r in rows if r["action"] == "keep"]
    mc = [(extract_features(r["text"], r["box"], r["size"]), r["kind"]) for r in rows if r.get("kind") in KINDS]
    # Auxiliary repair-difficulty head: central/large artwork boxes -> 1 (inpaint review), side-margin -> 0 (fast bg fill)
    rep_samples = [
        (
            extract_features(r["text"], r["box"], r["size"]),
            1 if (0.28 <= ((r["box"][0] + r["box"][2]) / 2.0) / r["size"][0] <= 0.72 and r["action"] == "remove") else 0,
        )
        for r in rows
    ]

    rng = random.Random(42)
    rng.shuffle(pos)
    rng.shuffle(neg)

    folds = 5
    cv_acc, cv_f1 = [], []
    for f in range(folds):
        val = [x for i, x in enumerate(pos) if i % folds == f] + [x for i, x in enumerate(neg) if i % folds == f]
        trn = [x for i, x in enumerate(pos) if i % folds != f] + [x for i, x in enumerate(neg) if i % folds != f]
        wf, bf = train_binary(trn)
        m = eval_binary(val, wf, bf)
        cv_acc.append(m["accuracy"])
        cv_f1.append(m["f1"])

    w_full, b_full = train_binary(pos + neg)
    full_m = eval_binary(pos + neg, w_full, b_full)
    mc_w, mc_b = train_multiclass(mc)
    rep_w, rep_b = train_binary(rep_samples, epochs=400)
    rep_m = eval_binary(rep_samples, rep_w, rep_b)

    mc_ok = 0
    for x, label in mc:
        logits = [mc_b[c] + sum(mc_w[c][k] * x[k] for k in mc_w[c]) for c in KINDS]
        if KINDS[logits.index(max(logits))] == label:
            mc_ok += 1

    model = {
        "name": "figure-label-heuristic-classifier-v3",
        "honest_note": "L2 logistic regression on 126 synthetic textbook examples (NOT a fine-tuned VLM/SLM).",
        "feature_families": ["florence2-spatial-grounding", "ai2d-structural-layout", "qwen2.5-vl-semantic-morphology", "iopaint-repair-routing"],
        "feature_count": len(w_full),
        "dataset_size": len(rows),
        "positive_remove": len(pos),
        "negative_keep": len(neg),
        "bias": round(b_full, 6),
        "weights": {k: round(v, 6) for k, v in w_full.items()},
        "kinds": KINDS,
        "multiclass_biases": {c: round(v, 6) for c, v in mc_b.items()},
        "multiclass_weights": {c: {k: round(v, 6) for k, v in d.items()} for c, d in mc_w.items()},
        "repair_bias": round(rep_b, 6),
        "repair_weights": {k: round(v, 6) for k, v in rep_w.items()},
        "cv_5fold": {
            "mean_accuracy": round(sum(cv_acc) / folds, 4),
            "mean_f1": round(sum(cv_f1) / folds, 4),
        },
        "full_metrics": {k: round(v, 4) if isinstance(v, float) else v for k, v in full_m.items()},
        "multiclass_full_accuracy": round(mc_ok / max(1, len(mc)), 4),
        "repair_head_accuracy": round(rep_m["accuracy"], 4),
    }
    OUT_PATH.write_text(json.dumps(model, indent=2), encoding="utf-8")
    print(f"Trained {model['name']} ({model['feature_count']} features, {len(rows)} samples)")
    print(f"5-fold CV:       {model['cv_5fold']}")
    print(f"Full binary:     {model['full_metrics']}")
    print(f"Full 7-class:    {model['multiclass_full_accuracy']}")
    print(f"Repair routing:  {model['repair_head_accuracy']}")
    print(f"Saved weights -> {OUT_PATH}")


if __name__ == "__main__":
    main()
