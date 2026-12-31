"""Out-of-distribution (unseen figures) acceptance test for figure-label-slm-v3.

Goal:
  - >= 90% correct lines
  - <  10% wrong lines
on completely unseen textbook figures not present in ml/figure_label_dataset.jsonl.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engines.figure_engine import classify_ocr_items

# 20 completely unseen OCR lines from Ear, Nephron, Volcano, and Leaf diagrams
UNSEEN_FIGURES = [
    {"text": "Cochlea", "box": [490, 170, 575, 196], "confidence": 94, "expected": "remove"},
    {"text": "Tympanic membrane", "box": [60, 210, 225, 236], "confidence": 92, "expected": "remove"},
    {"text": "Eustachian tube", "box": [470, 310, 610, 336], "confidence": 91, "expected": "remove"},
    {"text": "Glomerulus", "box": [70, 160, 175, 186], "confidence": 95, "expected": "remove"},
    {"text": "Bowman capsule", "box": [480, 150, 620, 176], "confidence": 93, "expected": "remove"},
    {"text": "Loop of Henle", "box": [495, 305, 620, 331], "confidence": 90, "expected": "remove"},
    {"text": "Magma chamber", "box": [485, 340, 620, 366], "confidence": 96, "expected": "remove"},
    {"text": "Crater", "box": [460, 88, 525, 114], "confidence": 97, "expected": "remove"},
    {"text": "Stomata", "box": [60, 270, 145, 296], "confidence": 93, "expected": "remove"},
    {"text": "Xylem vessel", "box": [500, 230, 610, 256], "confidence": 94, "expected": "remove"},
    {"text": "Figure 14.3 Anatomy of the human ear", "box": [24, 424, 370, 448], "confidence": 98, "expected": "keep"},
    {"text": "Coronal view", "box": [24, 24, 150, 48], "confidence": 97, "expected": "keep"},
    {"text": "SUPERIOR", "box": [324, 18, 400, 40], "confidence": 99, "expected": "keep"},
    {"text": "INFERIOR", "box": [324, 440, 400, 462], "confidence": 99, "expected": "keep"},
    {"text": "Key: Solid arrow = water flow", "box": [24, 434, 310, 460], "confidence": 92, "expected": "keep"},
    {"text": "Source: OpenStax Earth Science", "box": [430, 440, 700, 464], "confidence": 96, "expected": "keep"},
    {"text": "Copyright 2026 BioLearn Press", "box": [430, 442, 700, 466], "confidence": 98, "expected": "keep"},
    {"text": "Panel (c)", "box": [22, 56, 102, 80], "confidence": 96, "expected": "keep"},
    {"text": "Note: Magnified 400x", "box": [24, 396, 230, 420], "confidence": 93, "expected": "keep"},
    {"text": "CC BY 4.0", "box": [560, 440, 660, 462], "confidence": 99, "expected": "keep"},
]


def main() -> None:
    pkg = classify_ocr_items(UNSEEN_FIGURES, image_name="unseen-eval.png", size=[720, 480])
    preds = {i["text"]: i for i in pkg["figure"]["items"]}

    correct = 0
    wrong = 0
    for row in UNSEEN_FIGURES:
        pred = preds.get(row["text"])
        got = pred["action"] if pred else "missing"
        ok = got == row["expected"]
        if ok:
            correct += 1
        else:
            wrong += 1
            print(f"WRONG: {row['text']} -> got {got}, expected {row['expected']} (p={pred.get('remove_probability') if pred else None})")

    total = len(UNSEEN_FIGURES)
    correct_pct = (correct / total) * 100.0
    wrong_pct = (wrong / total) * 100.0
    passed = correct_pct >= 90.0 and wrong_pct < 10.0

    print(f"UNSEEN FIGURES EVAL: {correct}/{total} correct ({correct_pct:.1f}%), {wrong}/{total} wrong ({wrong_pct:.1f}%)")
    print(f"GOAL (>=90% correct, <10% wrong): {'PASS' if passed else 'FAIL'}")
    if not passed:
        sys.exit(1)


if __name__ == "__main__":
    main()
