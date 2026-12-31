# Figure Engine SLM & Model Research

## 1. GitHub & Hugging Face Analysis

### Small Vision-Language Models (SLMs) for Diagram Labels & OCR
| Model | Size | Strengths | Best Use |
| --- | --- | --- | --- |
| `microsoft/Florence-2-base` / `large` | 0.23B / 0.77B | Prompted `<OCR>`, `<OD>`, phrase grounding | Fast bounding-box label detection |
| `Qwen/Qwen2.5-VL-3B-Instruct` | ~3B | Dense OCR, spatial coordinates, JSON output | Best end-to-end keep/remove + leader tip reasoning |
| `HuggingFaceTB/SmolVLM-Instruct` | Compact (~5GB RAM) | On-device friendly doc/diagram QA | Edge / lightweight verification |

### Inpainting & Automated Label Removal Pipelines (GitHub)
- **[Sanster/IOPaint](https://github.com/Sanster/IOPaint)** — Self-hostable inpainting toolkit bundling **LaMa**, **MAT**, and **MI-GAN**.
- **[liawifelix/auto-text-removal](https://github.com/liawifelix/auto-text-removal)** — Chains OCR text detection with LaMa iterative inpainting.
- **[Picsart-AI-Research/MI-GAN](https://github.com/Picsart-AI-Research/MI-GAN)** — Mobile/CPU-friendly fast inpainting baseline (ICCV).

### Open Datasets (Hugging Face)
- **`abhayzala/AI2D-Caption`** — Science diagrams with structured entity blocks, relationship triples, and bounding boxes.
- **`lmms-lab-encoder/ai2d`** — Formatted AI2D diagram QA benchmark.
- **`derek-thomas/ScienceQA`** — Multimodal science dataset with diagrams and step-by-step explanations.

## 2. What Runs Right Now (Zero GPU Required)
- **`ml/train_label_classifier.py`** trains a real L2-regularized Logistic Regression classifier (`figure-label-slm-logreg-v1`) on **`ml/figure_label_dataset.jsonl`** using lexical, structural, and geometric OCR-box features.
- Exports learned weights to **`engines/label_model.json`**, loaded live inside **`engines/figure_engine.py`**.

Run training:
```bash
python3 ml/train_label_classifier.py
```

## 3. GPU Vision-Language SLM Fine-Tuning
Run on a CUDA GPU (Colab / Kaggle / HF Spaces) to generate the LoRA training script:
```bash
python3 ml/train_vlm_lora.py --model Qwen/Qwen2.5-VL-3B-Instruct --dataset abhayzala/AI2D-Caption
```
