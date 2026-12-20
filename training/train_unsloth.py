#!/usr/bin/env python3
"""Fine-tune candidate models on Kerkenez Mail+News+Sensitive+AskMore using Unsloth BF16 LoRA."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, help="HF model ID, e.g. Qwen/Qwen2.5-3B-Instruct")
    ap.add_argument("--train-file", default="/content/data/train.jsonl")
    ap.add_argument("--val-file", default="/content/data/val.jsonl")
    ap.add_argument("--out-dir", required=True, help="Directory for LoRA + merged BF16 export")
    ap.add_argument("--epochs", type=float, default=2.0)
    ap.add_argument("--lr", type=float, default=1.5e-4)
    ap.add_argument("--rank", type=int, default=32)
    ap.add_argument("--max-seq-len", type=int, default=4096)
    ap.add_argument("--batch-size", type=int, default=4)
    ap.add_argument("--grad-accum", type=int, default=4)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    import torch
    from datasets import Dataset
    from unsloth import FastLanguageModel
    from unsloth.chat_templates import train_on_responses_only
    from trl import SFTConfig, SFTTrainer

    use_bf16 = torch.cuda.is_bf16_supported()
    load_4bit = not use_bf16
    max_seq = min(args.max_seq_len, 2560) if load_4bit else args.max_seq_len
    bs = 2 if load_4bit else args.batch_size
    ga = 8 if load_4bit else args.grad_accum
    lr = 2e-4 if load_4bit else args.lr
    optim_name = "adamw_8bit" if load_4bit else "adamw_torch_fused"
    print(f"[train] Loading {args.model} (bf16={use_bf16}, 4bit={load_4bit}, max_seq={max_seq}, bs={bs}x{ga}, lr={lr})...")
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=args.model,
        max_seq_length=max_seq,
        dtype=torch.bfloat16 if use_bf16 else None,
        load_in_4bit=load_4bit,
    )

    model = FastLanguageModel.get_peft_model(
        model,
        r=args.rank,
        lora_alpha=args.rank * 2,
        lora_dropout=0.0,
        bias="none",
        target_modules=[
            "q_proj", "k_proj", "v_proj", "o_proj",
            "gate_proj", "up_proj", "down_proj",
        ],
        use_gradient_checkpointing="unsloth",
        random_state=args.seed,
    )

    def load_jsonl(path: str) -> Dataset:
        rows = [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
        texts = []
        for r in rows:
            msgs = r["messages"]
            try:
                txt = tokenizer.apply_chat_template(
                    msgs, tokenize=False, add_generation_prompt=False, enable_thinking=False
                )
            except TypeError:
                txt = tokenizer.apply_chat_template(
                    msgs, tokenize=False, add_generation_prompt=False
                )
            texts.append(txt)
        return Dataset.from_dict({"text": texts})

    train_ds = load_jsonl(args.train_file)
    val_ds = load_jsonl(args.val_file)
    print(f"[train] train={len(train_ds)}, val={len(val_ds)}")

    out_dir = Path(args.out_dir)
    ckpt_dir = out_dir / "checkpoints"
    merged_dir = out_dir / "merged_bf16"
    out_dir.mkdir(parents=True, exist_ok=True)

    sft_args = SFTConfig(
        output_dir=str(ckpt_dir),
        dataset_text_field="text",
        max_length=max_seq,
        packing=False,
        per_device_train_batch_size=bs,
        per_device_eval_batch_size=1 if load_4bit else 2,
        gradient_accumulation_steps=ga,
        num_train_epochs=args.epochs,
        learning_rate=lr,
        lr_scheduler_type="cosine",
        warmup_ratio=0.05,
        weight_decay=0.01,
        fp16=not use_bf16,
        bf16=use_bf16,
        logging_steps=20,
        eval_strategy="steps",
        eval_steps=150,
        save_strategy="steps",
        save_steps=250,
        save_total_limit=2,
        optim=optim_name,
        seed=args.seed,
        report_to="none",
    )

    trainer = SFTTrainer(
        model=model,
        processing_class=tokenizer,
        train_dataset=train_ds,
        eval_dataset=val_ds,
        args=sft_args,
    )

    # Assistant-only loss masking for Qwen ChatML format
    sample_txt = train_ds[0]["text"]
    if "<|im_start|>assistant\n" in sample_txt:
        trainer = train_on_responses_only(
            trainer,
            instruction_part="<|im_start|>user\n",
            response_part="<|im_start|>assistant\n",
        )
        print("[train] Enabled assistant-only loss masking (<|im_start|>assistant\\n)")

    stats = trainer.train()
    print(f"[train] Finished in {stats.metrics.get('train_runtime', 0):.1f}s | loss={stats.metrics.get('train_loss')}")

    lora_dir = out_dir / "lora_adapter"
    model.save_pretrained(str(lora_dir))
    tokenizer.save_pretrained(str(lora_dir))

    print(f"[train] Merging LoRA -> BF16 at {merged_dir}...")
    model.save_pretrained_merged(str(merged_dir), tokenizer, save_method="merged_16bit")
    print(f"[train] Saved merged BF16 model to {merged_dir}")


if __name__ == "__main__":
    main()
