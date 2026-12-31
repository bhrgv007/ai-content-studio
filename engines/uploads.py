"""Large-file upload & external worker readiness metadata.

Supports switching seamlessly from the 4 MB serverless JSON ceiling to:
  - Vercel Blob / S3 presigned uploads (set BLOB_READ_WRITE_TOKEN)
  - External Docker processing worker (set WORKER_BASE_URL)
"""

from __future__ import annotations

import os
from typing import Any, Dict


def upload_status() -> Dict[str, Any]:
    blob_token = bool(os.environ.get("BLOB_READ_WRITE_TOKEN", "").strip())
    s3_bucket = os.environ.get("S3_UPLOAD_BUCKET", "").strip()
    if blob_token:
        mode = "vercel-blob"
        max_mb = 500
    elif s3_bucket:
        mode = "s3-presigned"
        max_mb = 500
    else:
        mode = "serverless-json"
        max_mb = 4
    return {"mode": mode, "max_upload_mb": max_mb, "configured": mode != "serverless-json"}


def worker_status() -> Dict[str, Any]:
    base_url = os.environ.get("WORKER_BASE_URL", "").strip().rstrip("/")
    return {
        "configured": bool(base_url),
        "mode": "external-worker" if base_url else "in-process-stdlib",
        "capabilities": [
            "docling-pdf-layout",
            "paddleocr-lama-inpaint",
            "lxml-niso-jats-xsd",
            "epubcheck",
            "ace-by-daisy",
        ],
    }
