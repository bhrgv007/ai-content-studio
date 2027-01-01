"""Open-Source Diagram Dataset Fetcher & Training Manifest Builder.

Combines open-license scientific/medical/botanical plates from Wikimedia Commons (CC0 / CC-BY)
with procedural multilingual synthetic pairs (ml/synthetic_diagram_generator.py) and writes
a unified dataset_manifest.jsonl ready for training:
  - Module 1: DBNet++ / CRAFT multilingual text detector (with ICDAR-MLT-19 + AI2D)
  - Module 2: SegFormer-B3 / Mask2Former leader-line segmenter (clDice loss)
  - Module 3: big-LaMa inpainting fine-tuning (thin-line + text masks)
  - Pathway B: FLUX / SDXL ControlNet-Inpaint or Gemini Flash Image LoRA

Usage:
  python3 ml/fetch_open_datasets.py --synthetic 50 --wikimedia 12 --out ml/datasets
"""

from __future__ import annotations

import argparse
import json
import random
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

from synthetic_diagram_generator import generate_sample

WIKIMEDIA_QUERIES = [
    "File:Circulatory system",
    "human heart anatomy diagram svg",
    "respiratory system diagram labeled svg",
    "plant cell diagram labeled svg",
    "human skeleton diagram svg",
    "brain anatomy labeled diagram svg",
    "neuron structure diagram svg",
    "digestive system diagram svg",
]

OPEN_DATASET_REGISTRY: List[Dict[str, str]] = [
    {"name": "AI2D", "url": "https://allenai.org/data/diagrams", "module": "m1_text,m2_lines", "license": "Research/Open"},
    {"name": "ICDAR 2019 MLT", "url": "https://rrc.cvc.uab.es/?ch=15", "module": "m1_text_multilingual", "license": "Research/Open"},
    {"name": "Total-Text", "url": "https://github.com/cs-chan/Total-Text-Dataset", "module": "m1_text_curved", "license": "Open"},
    {"name": "DocLayNet", "url": "https://github.com/DS4SD/DocLayNet", "module": "dla_figures", "license": "CDLA-Permissive-1.0"},
    {"name": "PubLayNet", "url": "https://github.com/ibm-aur-nlp/PubLayNet", "module": "dla_figures", "license": "CDLA-Permissive-1.0"},
    {"name": "Places2 / big-LaMa", "url": "https://github.com/advimman/lama", "module": "m3_inpaint", "license": "Apache-2.0"},
    {"name": "OpenStax Biology/Anatomy SVGs", "url": "https://openstax.org", "module": "vector_pairs", "license": "CC-BY-4.0"},
    {"name": "Wikimedia Commons Medical SVG", "url": "https://commons.wikimedia.org", "module": "vector_pairs", "license": "CC0 / CC-BY"},
]


def query_wikimedia_svgs(query: str, limit: int = 3) -> List[Dict[str, Any]]:
    params = urllib.parse.urlencode({
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrnamespace": "6",
        "gsrlimit": str(limit),
        "gsrsearch": f"{query} filetype:svg",
        "prop": "imageinfo",
        "iiprop": "url|size|extmetadata",
    })
    url = f"https://commons.wikimedia.org/w/api.php?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "AIContentStudioDatasetBuilder/1.0 (educational research)"})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return []
    pages = (data.get("query") or {}).get("pages") or {}
    out: List[Dict[str, Any]] = []
    for p in pages.values():
        ii = (p.get("imageinfo") or [{}])[0]
        img_url = ii.get("url")
        if not img_url:
            continue
        meta = ii.get("extmetadata") or {}
        lic = (meta.get("LicenseShortName") or {}).get("value") or "check-license"
        out.append({
            "source": "wikimedia-commons",
            "title": p.get("title"),
            "url": img_url,
            "width": ii.get("width"),
            "height": ii.get("height"),
            "license": lic,
            "query": query,
        })
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", type=int, default=20)
    ap.add_argument("--wikimedia", type=int, default=12)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", type=str, default="ml/datasets")
    ap.add_argument("--offline", action="store_true", help="Skip Wikimedia API calls")
    args = ap.parse_args()

    out_dir = Path(args.out)
    syn_dir = out_dir / "synthetic"
    syn_dir.mkdir(parents=True, exist_ok=True)
    manifest: List[Dict[str, Any]] = []

    rng = random.Random(args.seed)
    for i in range(1, args.synthetic + 1):
        sample = generate_sample(i, rng)
        sub = syn_dir / str(sample["id"])
        sub.mkdir(exist_ok=True)
        for fn in ("input_labeled.svg", "gt_clean.svg", "gt_worksheet.svg", "graph.json"):
            (sub / fn).write_text(str(sample[fn]), encoding="utf-8")
        manifest.append({
            "id": sample["id"],
            "source": "synthetic-multilingual",
            "lang": sample["lang"],
            "input": str(sub / "input_labeled.svg"),
            "gt_clean": str(sub / "gt_clean.svg"),
            "gt_worksheet": str(sub / "gt_worksheet.svg"),
            "graph": str(sub / "graph.json"),
        })

    wm_found = 0
    if not args.offline and args.wikimedia > 0:
        per_q = max(1, (args.wikimedia + len(WIKIMEDIA_QUERIES) - 1) // len(WIKIMEDIA_QUERIES))
        for q in WIKIMEDIA_QUERIES:
            if wm_found >= args.wikimedia:
                break
            for item in query_wikimedia_svgs(q, limit=per_q):
                if wm_found >= args.wikimedia:
                    break
                manifest.append(item)
                wm_found += 1

    (out_dir / "registry.json").write_text(json.dumps(OPEN_DATASET_REGISTRY, indent=2), encoding="utf-8")
    with (out_dir / "dataset_manifest.jsonl").open("w", encoding="utf-8") as fh:
        for row in manifest:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"Wrote {len(manifest)} entries ({args.synthetic} synthetic + {wm_found} Wikimedia SVGs) to {out_dir / 'dataset_manifest.jsonl'}")
    print(f"Wrote {len(OPEN_DATASET_REGISTRY)} open dataset sources to {out_dir / 'registry.json'}")


if __name__ == "__main__":
    main()
