"""GPU LoRA fine-tuning recipe for a true Vision-Language SLM (Florence-2-large or Qwen2.5-VL-3B).

Not executed on phone CPU — run this on a CUDA GPU (Colab, Kaggle, Lambda, HF Spaces)
to train end-to-end multimodal figure label detection, keep/remove classification, and leader tips.
"""

from __future__ import annotations

import argparse
from pathlib import Path


def build_training_command(base_model: str, dataset_repo: str, output_dir: str) -> str:
    return f"""
# 1. Install dependencies on GPU host:
pip install -U torch transformers peft datasets accelerate bitsandbytes qwen-vl-utils pillow

# 2. Recommended open-weights models & datasets discovered on Hugging Face:
#    - Vision-Language SLM (0.77B): microsoft/Florence-2-large   (fast <OD> + <OCR> grounding)
#    - Vision-Language SLM (3B):    Qwen/Qwen2.5-VL-3B-Instruct  (best JSON bboxes + reasoning)
#    - Edge VLM (compact):          HuggingFaceTB/SmolVLM-Instruct
#    - Datasets:                    abhayzala/AI2D-Caption, lmms-lab-encoder/ai2d, derek-thomas/ScienceQA
#    - Inpainting backends:         Sanster/IOPaint (LaMa), Picsart-AI-Research/MI-GAN

# 3. Run LoRA fine-tuning for {base_model} on {dataset_repo} -> {output_dir}
python3 - <<'PY'
import torch
from datasets import load_dataset
from peft import LoraConfig, get_peft_model
from transformers import AutoProcessor, AutoModelForVision2Seq

model_id = "{base_model}"
ds = load_dataset("{dataset_repo}", split="train[:500]")
processor = AutoProcessor.from_pretrained(model_id)
model = AutoModelForVision2Seq.from_pretrained(model_id, torch_dtype=torch.bfloat16, device_map="auto")

lora_cfg = LoraConfig(
    r=16,
    lora_alpha=32,
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
    lora_dropout=0.05,
    task_type="CAUSAL_LM",
)
model = get_peft_model(model, lora_cfg)
model.print_trainable_parameters()

# Export adapter weights after Trainer/SFT loop:
# model.save_pretrained("{output_dir}")
# processor.save_pretrained("{output_dir}")
print("LoRA skeleton ready. Feed custom textbook figure JSONL (image, box, kind, action, reason, tips).")
PY
""".strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="Print GPU LoRA fine-tuning recipe for Figure Studio VLM/SLM.")
    parser.add_argument("--model", default="Qwen/Qwen2.5-VL-3B-Instruct")
    parser.add_argument("--dataset", default="abhayzala/AI2D-Caption")
    parser.add_argument("--output", default="./outputs/figure-slm-lora")
    args = parser.parse_args()
    print(build_training_command(args.model, args.dataset, args.output))


if __name__ == "__main__":
    main()
