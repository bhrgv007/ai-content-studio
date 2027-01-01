"""Procedural Synthetic Multilingual Diagram Generator (Plan 1 §3.2 & Plan 2 §6).

Generates paired ground-truth assets in pure Python 3 stdlib (zero GPU required):
  - input_labeled.svg   (Labeled diagram with leader lines + multilingual callouts)
  - gt_clean.svg        (Version 1: Clean subject, zero text/lines)
  - gt_worksheet.svg    (Version 2: Preserved leader lines + style-matched empty boxes)
  - graph.json          (Exact anchor/terminus coordinates, script, and class metadata)

Usage:
  python3 ml/synthetic_diagram_generator.py --count 20 --out ml/generated_diagrams
"""

from __future__ import annotations

import argparse
import html
import json
import random
from pathlib import Path
from typing import Dict, List

MULTILINGUAL_TERMS: Dict[str, List[str]] = {
    "en": ["Aorta", "Left Atrium", "Right Ventricle", "Pulmonary Vein", "Mitral Valve", "Septum", "Vena Cava", "Apex"],
    "es": ["Aorta", "Aurícula izquierda", "Ventrículo derecho", "Vena pulmonar", "Válvula mitral", "Tabique", "Vena cava", "Ápice"],
    "de": ["Aorta", "Linker Vorhof", "Rechter Ventrikel", "Lungenvene", "Mitralklappe", "Septum", "Hohlvene", "Herzspitze"],
    "hi": ["महाधमनी", "बायां अलिंद", "दायां निलय", "फुफ्फुस शिरा", "माइट्रल वाल्व", "सेप्टम"],
    "ar": ["الأبهر", "الأذين الأيسر", "البطين الأيمن", "الوريد الرئوي", "الصمام التاجي", "الحاجز"],
    "zh": ["主动脉", "左心房", "右心室", "肺静脉", "二尖瓣", "间隔"],
    "ru": ["Аорта", "Левое предсердие", "Правый желудочек", "Легочная вена", "Митральный клапан"],
}

BACKGROUNDS = ["#FFFFFF", "#FAF6EE", "#F4F6F8"]
INKS = ["#1A1A1A", "#2C2420", "#1F2937"]


def generate_sample(idx: int, rng: random.Random) -> Dict[str, object]:
    lang = rng.choice(list(MULTILINGUAL_TERMS.keys()))
    terms = rng.sample(MULTILINGUAL_TERMS[lang], k=min(4, len(MULTILINGUAL_TERMS[lang])))
    bg = rng.choice(BACKGROUNDS)
    ink = rng.choice(INKS)
    w, h = 800, 520
    cx, cy = w // 2, h // 2 + 12
    rx, ry = rng.randint(105, 130), rng.randint(115, 140)

    clean_body = (
        f'<rect width="{w}" height="{h}" fill="{bg}"/>'
        f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="#D9E2EC" stroke="{ink}" stroke-width="2.5"/>'
        f'<ellipse cx="{cx - 28}" cy="{cy - 22}" rx="34" ry="28" fill="#BCCCDC" stroke="{ink}" stroke-width="1.5"/>'
        f'<ellipse cx="{cx + 32}" cy="{cy + 26}" rx="38" ry="30" fill="#9FB3C8" stroke="{ink}" stroke-width="1.5"/>'
    )

    lines_svg, labels_svg, boxes_svg, graph_labels = [], [], [], []
    ys = [120, 210, 310, 400]
    for i, term in enumerate(terms):
        left = i % 2 == 0
        ly = ys[i] + rng.randint(-12, 12)
        ax = cx - rng.randint(30, 85) if left else cx + rng.randint(30, 85)
        ay = cy + rng.randint(-75, 75)
        tx = 185 if left else w - 185
        lines_svg.append(f'<line id="line_{i+1:02d}" x1="{ax}" y1="{ay}" x2="{tx}" y2="{ly}" stroke="{ink}" stroke-width="1.6"/>')
        lines_svg.append(f'<circle cx="{ax}" cy="{ay}" r="3" fill="{ink}"/>')
        anchor = "end" if left else "start"
        lx = tx - 8 if left else tx + 8
        labels_svg.append(f'<text id="txt_{i+1:02d}" x="{lx}" y="{ly + 5}" font-family="sans-serif" font-size="16" fill="{ink}" text-anchor="{anchor}">{html.escape(term)}</text>')
        bx = 28 if left else w - 178
        boxes_svg.append(f'<rect x="{bx}" y="{ly - 15}" width="150" height="30" fill="{bg}" stroke="{ink}" stroke-width="1.6"/>')
        graph_labels.append({"id": f"txt_{i+1:02d}", "line_id": f"line_{i+1:02d}", "lang": lang, "text": term, "anchor_xy": [ax, ay], "terminus_xy": [tx, ly]})

    wrap = lambda inner: f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">{inner}</svg>'
    return {
        "id": f"syn_{idx:04d}",
        "lang": lang,
        "input_labeled.svg": wrap(clean_body + "".join(lines_svg) + "".join(labels_svg)),
        "gt_clean.svg": wrap(clean_body),
        "gt_worksheet.svg": wrap(clean_body + "".join(lines_svg) + "".join(boxes_svg)),
        "graph.json": json.dumps({"id": f"syn_{idx:04d}", "lang": lang, "resolution": [w, h], "labels": graph_labels}, ensure_ascii=False, indent=2),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=10)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", type=str, default="ml/generated_diagrams")
    args = ap.parse_args()
    rng = random.Random(args.seed)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for i in range(1, args.count + 1):
        sample = generate_sample(i, rng)
        sub = out_dir / str(sample["id"])
        sub.mkdir(exist_ok=True)
        for fn in ("input_labeled.svg", "gt_clean.svg", "gt_worksheet.svg", "graph.json"):
            (sub / fn).write_text(str(sample[fn]), encoding="utf-8")
    print(f"Generated {args.count} multilingual synthetic diagram bundles in {out_dir}")


if __name__ == "__main__":
    main()
