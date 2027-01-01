# Deploying the Full `lama.onnx` + `leader_net.onnx` Worker

Vercel serverless cannot bundle `lama.onnx` (`201 MB`) + OpenCV + RapidOCR + Ghostscript.
Run Claude's `image-bank-engine` as an external Docker worker and point Vercel at it:

## 1. Optional: Shrink `lama.onnx` ~4× with INT8 Quantization
```bash
pip install onnxruntime
python3 ../ml/quantize_lama_int8.py models/lama.onnx models/lama.int8.onnx
```

## 2. Build & Run Locally or on Fly.io / Cloud Run / Render
```bash
unzip image-bank-engine.zip -d image-bank-engine
cd image-bank-engine
docker build -t image-bank-worker .
docker run -d -p 8080:8080 -e IMAGEBANK_API_KEY=your-secret image-bank-worker
```

## 3. Connect to Vercel Production
Set these two environment variables in Vercel Project Settings and redeploy:
- `WORKER_BASE_URL=https://<your-worker-host>`
- `WORKER_API_TOKEN=your-secret`

Verify the live connection:
```bash
curl https://ai-content-studio-two-woad.vercel.app/api/imagebank/worker-info
```
