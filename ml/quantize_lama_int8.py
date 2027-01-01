"""Dynamic INT8 quantization script for Claude's lama.onnx (~201 MB -> ~52 MB).

Run on any machine with `onnxruntime` installed (not needed on Vercel serverless):
  pip install onnxruntime
  python3 ml/quantize_lama_int8.py models/lama.onnx models/lama.int8.onnx
"""

from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", help="Path to fp32 lama.onnx")
    ap.add_argument("dst", help="Output path for quantized lama.int8.onnx")
    args = ap.parse_args()

    src = Path(args.src)
    dst = Path(args.dst)
    if not src.is_file():
        raise SystemExit(f"Source model not found: {src}")

    from onnxruntime.quantization import QuantType, quantize_dynamic  # type: ignore

    quantize_dynamic(
        model_input=str(src),
        model_output=str(dst),
        weight_type=QuantType.QInt8,
    )
    s_mb = src.stat().st_size / (1024 * 1024)
    d_mb = dst.stat().st_size / (1024 * 1024)
    print(f"Quantized {src.name}: {s_mb:.1f} MB -> {d_mb:.1f} MB ({(1 - d_mb / max(s_mb, 0.01)) * 100:.1f}% smaller)")


if __name__ == "__main__":
    main()
