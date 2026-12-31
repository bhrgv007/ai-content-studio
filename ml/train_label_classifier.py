"""Train a lightweight, CPU-friendly Figure Label Keep-vs-Remove SLM/Classifier in pure Python.

Reads:  ml/figure_label_dataset.jsonl
Writes: engines/label_model.json (weights loaded directly by engines/figure_engine.py)
Prints: accuracy, precision, recall, F1, and confusion matrix on a stratified holdout split.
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

_VIEW_WORDS = ("view", "section", "figure", "fig", "table", "diagram")
_ORIENT_WORDS = {
    "superior", "inferior", "anterior", "posterior", "lateral", "medial",
    "dorsal", "ventral", "proximal", "distal", "left", "right",
}


def extract_features(text: str, box: List[float], size: List[float]) -> Dict[str, float]:
    """Extract lexical + structural + geometric features from an OCR text box."""
    raw = " ".join((text or "").split()).strip()
    low = raw.lower()
    words = re.findall(r"[a-z]+", low)
    w, h = max(1.0, float(size[0])), max(1.0, float(size[1]))
    x1, y1, x2, y2 = [float(v) for v in (box or [0, 0, 40, 20])]
    cx, cy = ((x1 + x2) / 2.0) / w, ((y1 + y2) / 2.0) / h
    bw = (x2 - x1) / w

    feats: Dict[str, float] = {
        "has_copyright": 1.0 if any(t in low for t in ("©", "copyright", "cc by", "all rights reserved", "press")) else 0.0,
        "has_equals": 1.0 if "=" in raw else 0.0,
        "has_colon": 1.0 if ":" in raw else 0.0,
        "is_all_upper": 1.0 if raw.isalpha() and raw.isupper() and len(raw) >= 3 else 0.0,
        "is_orient_word": 1.0 if low.strip(" .:,;") in _ORIENT_WORDS else 0.0,
        "starts_fig_tbl": 1.0 if re.match(r"^(figure|fig\.?|table|step|note|key|legend)\b", low) else 0.0,
        "has_view_word": 1.0 if any(vw in words for vw in _VIEW_WORDS) else 0.0,
        "is_short_token": 1.0 if len(raw) <= 2 else 0.0,
        "is_long_sentence": 1.0 if len(words) >= 5 else 0.0,
        "near_top_or_bottom_edge": 1.0 if (cy < 0.11 or cy > 0.88) else 0.0,
        "is_wide_box": 1.0 if bw > 0.36 else 0.0,
        "word_count_norm": min(1.0, len(words) / 6.0),
    }
    return feats


def _sigmoid(z: float) -> float:
    z = max(-20.0, min(20.0, z))
    return 1.0 / (1.0 + math.exp(-z))


def train_logistic_regression(
    samples: List[Tuple[Dict[str, float], int]],
    *,
    epochs: int = 400,
    lr: float = 0.25,
    l2: float = 0.02,
) -> Tuple[Dict[str, float], float]:
    keys = sorted(samples[0][0].keys())
    w = {k: 0.0 for k in keys}
    b = 0.0
    n = float(len(samples))

    for _ in range(epochs):
        gw = {k: 0.0 for k in keys}
        gb = 0.0
        for x, y in samples:
            z = b + sum(w[k] * x[k] for k in keys)
            err = _sigmoid(z) - y
            gb += err
            for k in keys:
                gw[k] += err * x[k]
        b -= lr * (gb / n)
        for k in keys:
            w[k] -= lr * ((gw[k] / n) + l2 * w[k])

    return w, b


def evaluate(samples: List[Tuple[Dict[str, float], int]], w: Dict[str, float], b: float) -> Dict[str, float]:
    tp = fp = tn = fn = 0
    for x, y in samples:
        p = _sigmoid(b + sum(w[k] * x.get(k, 0.0) for k in w))
        pred = 1 if p >= 0.5 else 0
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
    return {
        "accuracy": round(acc, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
    }


def main() -> None:
    rows = [json.loads(line) for line in DATA_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    pos = [(extract_features(r["text"], r["box"], r["size"]), 1) for r in rows if r["action"] == "remove"]
    neg = [(extract_features(r["text"], r["box"], r["size"]), 0) for r in rows if r["action"] == "keep"]

    rng = random.Random(42)
    rng.shuffle(pos)
    rng.shuffle(neg)

    p_cut = int(len(pos) * 0.75)
    n_cut = int(len(neg) * 0.75)
    train_set = pos[:p_cut] + neg[:n_cut]
    val_set = pos[p_cut:] + neg[n_cut:]

    w, b = train_logistic_regression(train_set)
    val_metrics = evaluate(val_set, w, b)

    # Refit on full dataset for exported production weights
    w_full, b_full = train_logistic_regression(pos + neg)
    full_metrics = evaluate(pos + neg, w_full, b_full)

    model = {
        "name": "figure-label-slm-logreg-v1",
        "task": "binary classify OCR figure text as remove (1) vs keep (0)",
        "dataset_size": len(rows),
        "positive_remove": len(pos),
        "negative_keep": len(neg),
        "bias": round(b_full, 6),
        "weights": {k: round(v, 6) for k, v in w_full.items()},
        "holdout_metrics": val_metrics,
        "full_metrics": full_metrics,
    }
    OUT_PATH.write_text(json.dumps(model, indent=2), encoding="utf-8")
    print(f"Trained {model['name']} on {len(rows)} samples ({len(pos)} remove / {len(neg)} keep)")
    print(f"Holdout metrics: {val_metrics}")
    print(f"Full metrics:    {full_metrics}")
    print(f"Saved weights -> {OUT_PATH}")


if __name__ == "__main__":
    main()
