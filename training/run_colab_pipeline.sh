#!/usr/bin/env bash
set -euo pipefail

export HF_HUB_ENABLE_HF_TRANSFER=1
export PYTHONUNBUFFERED=1
export TOKENIZERS_PARALLELISM=false

mkdir -p /content/data /content/results /content/runs /content/exports

echo "=== [$(date -u)] COLAB PIPELINE START ==="
nvidia-smi --query-gpu=name,memory.total,compute_cap --format=csv,noheader

# --- STAGE A2: Teacher Synthesis + Base Model Bake-Off ---
if [ ! -f /content/results/STAGE_A2_DONE ]; then
  echo "=== [$(date -u)] STAGE A2: Teacher synthesis ==="
  if [ ! -f /content/data/sources.jsonl ]; then
    python3 -u /content/training/prepare_sources.py --out /content/data/sources.jsonl
  fi
  python3 -u /content/training/synthesize_targets.py \
    --sources /content/data/sources.jsonl \
    --teacher Qwen/Qwen2.5-7B-Instruct-AWQ \
    --max-sources 1400 \
    --max-ask 800 \
    --out-train /content/data/train.jsonl \
    --out-val /content/data/val.jsonl

  echo "=== [$(date -u)] STAGE A2: Base model bake-off (vLLM) ==="
  python3 -u /content/training/eval_base_models.py \
    --models base_qwen25_3b=Qwen/Qwen2.5-3B-Instruct base_qwen3_17b=Qwen/Qwen3-1.7B base_qwen35_2b=Qwen/Qwen3.5-2B \
    --eval-file /content/eval/golden_eval.jsonl \
    --out-dir /content/results \
    --backend vllm

  touch /content/results/STAGE_A2_DONE
  echo "=== [$(date -u)] STAGE A2 DONE ==="
fi

# --- STAGE B: Unsloth QLoRA Fine-Tuning + Merged FP16 Eval ---
if [ ! -f /content/results/STAGE_B_DONE ]; then
  echo "=== [$(date -u)] STAGE B: Installing Unsloth stack ==="
  pip install -q sentencepiece protobuf gguf
  pip install -q --no-deps unsloth unsloth_zoo bitsandbytes peft trl accelerate
  python3 -c 'import unsloth, trl, peft, bitsandbytes; print("UNSLOTH_STACK_OK", unsloth.__version__, trl.__version__)' || \
    pip install -q unsloth trl peft accelerate bitsandbytes

  echo "=== [$(date -u)] STAGE B: Fine-tuning Qwen2.5-3B-Instruct ==="
  python3 -u /content/training/train_unsloth.py \
    --model Qwen/Qwen2.5-3B-Instruct \
    --train-file /content/data/train.jsonl \
    --val-file /content/data/val.jsonl \
    --out-dir /content/runs/qwen25-3b \
    --epochs 2 --rank 32

  echo "=== [$(date -u)] STAGE B: Fine-tuning Qwen3-1.7B ==="
  python3 -u /content/training/train_unsloth.py \
    --model Qwen/Qwen3-1.7B \
    --train-file /content/data/train.jsonl \
    --val-file /content/data/val.jsonl \
    --out-dir /content/runs/qwen3-17b \
    --epochs 2 --rank 32

  echo "=== [$(date -u)] STAGE B: Evaluating merged checkpoints (HF backend) ==="
  python3 -u /content/training/eval_base_models.py \
    --models ft_qwen25_3b=/content/runs/qwen25-3b/merged_bf16 ft_qwen3_17b=/content/runs/qwen3-17b/merged_bf16 \
    --eval-file /content/eval/golden_eval.jsonl \
    --out-dir /content/results \
    --backend hf --batch-size 4

  touch /content/results/STAGE_B_DONE
  echo "=== [$(date -u)] STAGE B DONE ==="
fi

# --- STAGE C: imatrix-Calibrated GGUF Export ---
if [ ! -f /content/exports/STAGE_C_DONE ]; then
  echo "=== [$(date -u)] STAGE C: Exporting Qwen3-1.7B GGUFs (winner first) ==="
  python3 -u /content/training/export_gguf.py \
    --merged-dir /content/runs/qwen3-17b/merged_bf16 \
    --name kerkenez-sum-qwen3-1.7b \
    --val-file /content/data/val.jsonl \
    --out-dir /content/exports \
    --quants Q4_K_M IQ4_XS Q5_K_M

  echo "=== [$(date -u)] STAGE C: Exporting Qwen2.5-3B GGUFs (runner-up) ==="
  python3 -u /content/training/export_gguf.py \
    --merged-dir /content/runs/qwen25-3b/merged_bf16 \
    --name kerkenez-sum-qwen2.5-3b \
    --val-file /content/data/val.jsonl \
    --out-dir /content/exports \
    --quants Q4_K_M

  touch /content/exports/STAGE_C_DONE
  echo "=== [$(date -u)] STAGE C DONE ==="
fi

echo "=== [$(date -u)] ALL PIPELINE STAGES COMPLETE ==="
ls -lh /content/exports /content/results /content/data
