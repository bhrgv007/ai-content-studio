# Open-Weight Image Editors & Training Guide (Nano Banana Alternatives)

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/bhrgv007/ai-content-studio/blob/main/ml/train_image_bank_colab.ipynb)

Because this studio runs on a serverless Python backend (no GPU), **training and self-hosting** multi-billion-parameter diffusion models must run on a cloud GPU (e.g., Google Colab T4/L4/A100, RunPod, or Modal).

## Best Open-Weight Models Comparable to Nano Banana

| Model | License | Strengths for Publishing Diagrams | How to Use |
| :--- | :--- | :--- | :--- |
| **Qwen-Image-Edit** | Apache 2.0 | Strongest open instruction-based text removal & badge editing on busy infographics | OpenRouter (`qwen/qwen-image-edit`) or self-host via Diffusers |
| **FLUX.1 Kontext [dev]** | Open weights (non-comm.) / `[pro]` API | Natural anatomical/photographic reconstruction, zero ghosting | OpenRouter (`black-forest-labs/flux.1-kontext-pro`) or LoRA fine-tune |
| **Step1X-Edit** | Apache 2.0 | Instruction image editing competitive with closed APIs | Self-host GPU worker |
| **big-LaMa + DBNet++ + SegFormer-B3** | Apache 2.0 / MIT | **Zero-hallucination** deterministic textbook pipeline (exact anatomy preserved) | Self-host in `worker/docker-compose.yml` |

## Preparing Training Data

```bash
# Fetch open-license Wikimedia SVGs + generate multilingual synthetic pairs
python3 ml/fetch_open_datasets.py --synthetic 500 --wikimedia 50 --out ml/datasets
```

Output files:
- `ml/datasets/dataset_manifest.jsonl` — paired `(input_labeled.svg, gt_clean.svg, gt_worksheet.svg, graph.json)` + Wikimedia metadata
- `ml/datasets/registry.json` — registry of 8 open datasets (`AI2D`, `ICDAR 2019 MLT`, `Total-Text`, `DocLayNet`, `PubLayNet`, `Places2 / big-LaMa`, `OpenStax`, `Wikimedia Commons`)

## Recommended Training Hyperparameters (Cloud GPU)
- **FLUX.1 Kontext / Qwen-Image-Edit LoRA**: Rank `64`, Alpha `64`, `lr=1e-4`, cosine schedule, `1024x1024`, 2 separate adapters (`lora_clean_figure` and `lora_blank_worksheet`).
- **Module 1 (DBNet++ text detector)**: `1024–1536px`, recall target `>= 99.2%`.
- **Module 2 (SegFormer-B3 leader lines)**: Focal + Lovász-Softmax + **clDice** loss, connectivity target `>= 97%`.
- **Module 3 (big-LaMa inpaint)**: Thin-line + text mask augmentations, Masked SSIM target `>= 0.985`.
