"""Standalone CV/OCR Figure Worker Blueprint (PaddleOCR + OpenCV inpainting).

Deploy this worker outside Vercel (Docker/Cloud Run/Fly/GPU box) to handle heavy
shaded artwork and thin leader-line removal while reusing the exact 2+2N JSON contract.
"""

from __future__ import annotations

import base64
import io
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engines.figure_engine import classify_ocr_items


def process_image_bytes(image_bytes: bytes, filename: str = "figure.png") -> Dict[str, Any]:
    """Run PaddleOCR + OpenCV inpainting when installed; otherwise raise clear setup hint."""
    try:
        import cv2
        import numpy as np
        from paddleocr import PaddleOCR
    except ImportError as exc:
        raise RuntimeError(
            "Install worker dependencies: pip install paddleocr opencv-python-headless numpy"
        ) from exc

    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not decode image bytes.")

    h, w = img.shape[:2]
    ocr = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
    raw = ocr.ocr(img, cls=True) or []

    ocr_lines: List[Dict[str, Any]] = []
    mask = np.zeros((h, w), dtype=np.uint8)

    for block in raw:
        if not block:
            continue
        for entry in block:
            quad, (text, conf) = entry
            xs = [p[0] for p in quad]
            ys = [p[1] for p in quad]
            x1, y1, x2, y2 = int(max(0, min(xs) - 3)), int(max(0, min(ys) - 3)), int(min(w, max(xs) + 3)), int(min(h, max(ys) + 3))
            ocr_lines.append({"text": text, "box": [x1, y1, x2, y2], "confidence": float(conf)})

    pkg = classify_ocr_items(ocr_lines, image_name=filename, size=[w, h])
    for item in pkg["figure"]["items"]:
        if item["action"] == "remove":
            x1, y1, x2, y2 = item["box"]
            cv2.rectangle(mask, (x1, y1), (x2, y2), 255, -1)

    cleaned = cv2.inpaint(img, mask, inpaintRadius=3, flags=cv2.INPAINT_TELEA)
    outside = mask == 0
    changed_outside = int(np.any(img[outside] != cleaned[outside], axis=-1).sum())
    _, png_buf = cv2.imencode(".png", cleaned)

    pkg["proof"]["outside_mask_changed_pixels"] = changed_outside
    pkg["proof"]["inpainting_method"] = "opencv-telea"
    pkg["clean_png_base64"] = base64.b64encode(png_buf.tobytes()).decode("ascii")
    return pkg
