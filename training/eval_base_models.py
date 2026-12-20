#!/usr/bin/env python3
"""Evaluate HF / merged models on eval/golden_eval.jsonl using vLLM (default) or HF backend."""

from __future__ import annotations

import argparse
import gc
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
from evaluate import (
    aggregate,
    score_ask_more,
    score_mail,
    score_news_batch,
    score_news_single,
)


def _score_and_write(cases, outputs_by_idx, total_ms, model_id, out_path, label, enable_thinking):
    avg_ms = total_ms / max(1, len(cases))
    records = []
    for i, c in enumerate(cases):
        text, ntok = outputs_by_idx[i]
        task = c["task"]
        if task == "mail_summary":
            sc = score_mail(text, c["expected"], c["lang"])
        elif task == "news_summary":
            sc = score_news_single(text)
        elif task == "news_batch":
            sc = score_news_batch(text, c["expected"])
        elif task == "sensitive_news":
            sc = score_news_single(text)
        elif task == "sensitive_mail":
            sc = score_mail(text, c["expected"], c["lang"])
        elif task in ("ask_more_mail", "ask_more_news"):
            sc = score_ask_more(text, c["expected"])
        else:
            sc = {}
        records.append({
            "id": c["id"],
            "task": task,
            "subtype": c.get("subtype", ""),
            "lang": c["lang"],
            "output": text,
            "latency_ms": round(avg_ms, 1),
            "completion_tokens": ntok,
            "score": sc,
        })

    metrics = aggregate(records)
    metrics["wall_total_sec"] = round(total_ms / 1000.0, 2)
    report = {
        "label": label,
        "model": model_id,
        "enable_thinking": enable_thinking,
        "metrics": metrics,
        "records": records,
    }
    op = Path(out_path)
    op.parent.mkdir(parents=True, exist_ok=True)
    op.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"=== {label} ===", flush=True)
    print(json.dumps(metrics, indent=2), flush=True)
    return metrics


def _build_prompts(tokenizer, cases, enable_thinking: bool):
    prompts, max_tokens_list, temps = [], [], []
    for c in cases:
        msgs = [{"role": "system", "content": c["system"]}] + c["messages"]
        try:
            p = tokenizer.apply_chat_template(
                msgs, tokenize=False, add_generation_prompt=True, enable_thinking=enable_thinking
            )
        except TypeError:
            p = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        prompts.append(p)
        task = c["task"]
        max_tokens_list.append(768 if task == "news_batch" else (512 if task.startswith("ask_more") else 320))
        temps.append(0.0 if task.startswith("ask_more") else 0.2)
    return prompts, max_tokens_list, temps


def eval_one_vllm(model_id: str, eval_file: str, out_path: str, label: str, enable_thinking: bool = False) -> dict:
    import torch
    from vllm import LLM, SamplingParams

    cases = [json.loads(l) for l in Path(eval_file).read_text(encoding="utf-8").splitlines() if l.strip()]
    cap = torch.cuda.get_device_capability(0) if torch.cuda.is_available() else (8, 0)
    is_turing = cap[0] < 8
    dtype = "half" if is_turing else "bfloat16"
    max_len = 3072 if is_turing else 4096

    print(f"\n[eval-vllm] Loading {model_id} (dtype={dtype}, max_len={max_len}, label={label})...", flush=True)
    llm = LLM(
        model=model_id,
        dtype=dtype,
        max_model_len=max_len,
        gpu_memory_utilization=0.88,
        enforce_eager=is_turing,
        trust_remote_code=True,
    )
    tokenizer = llm.get_tokenizer()
    prompts, max_tokens_list, temps = _build_prompts(tokenizer, cases, enable_thinking)

    outputs_by_idx = {}
    t_start = time.perf_counter()
    for mt in sorted(set(max_tokens_list)):
        for tp in sorted(set(temps)):
            idxs = [i for i in range(len(cases)) if max_tokens_list[i] == mt and temps[i] == tp]
            if not idxs:
                continue
            sp = SamplingParams(temperature=tp, max_tokens=mt, top_p=0.95 if tp > 0 else 1.0)
            res = llm.generate([prompts[i] for i in idxs], sp)
            for i, r in zip(idxs, res):
                outputs_by_idx[i] = (r.outputs[0].text.strip(), len(r.outputs[0].token_ids))
    total_ms = (time.perf_counter() - t_start) * 1000.0
    metrics = _score_and_write(cases, outputs_by_idx, total_ms, model_id, out_path, label, enable_thinking)

    del llm
    gc.collect()
    torch.cuda.empty_cache()
    return metrics


def eval_one_hf(model_id: str, eval_file: str, out_path: str, label: str, enable_thinking: bool = False, batch_size: int = 8) -> dict:
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    cases = [json.loads(l) for l in Path(eval_file).read_text(encoding="utf-8").splitlines() if l.strip()]
    use_bf16 = torch.cuda.is_bf16_supported()
    dtype = torch.bfloat16 if use_bf16 else torch.float16

    print(f"\n[eval-hf] Loading {model_id} (dtype={dtype}, label={label})...", flush=True)
    tok = AutoTokenizer.from_pretrained(model_id, trust_remote_code=True)
    tok.padding_side = "left"
    if tok.pad_token_id is None:
        tok.pad_token_id = tok.eos_token_id
    model = AutoModelForCausalLM.from_pretrained(model_id, torch_dtype=dtype, device_map="auto", trust_remote_code=True)
    model.eval()

    prompts, max_tokens_list, temps = _build_prompts(tok, cases, enable_thinking)
    outputs_by_idx = {}
    t_start = time.perf_counter()
    for mt in sorted(set(max_tokens_list)):
        idxs = [i for i in range(len(cases)) if max_tokens_list[i] == mt]
        for start in range(0, len(idxs), batch_size):
            chunk = idxs[start:start + batch_size]
            enc = tok([prompts[i] for i in chunk], return_tensors="pt", padding=True, truncation=True, max_length=2560).to(model.device)
            in_len = enc["input_ids"].shape[1]
            with torch.inference_mode():
                gen = model.generate(
                    **enc,
                    max_new_tokens=mt,
                    do_sample=False,
                    pad_token_id=tok.pad_token_id,
                    eos_token_id=tok.eos_token_id,
                )
            for row_idx, ci in enumerate(chunk):
                new_ids = gen[row_idx, in_len:]
                txt = tok.decode(new_ids, skip_special_tokens=True).strip()
                outputs_by_idx[ci] = (txt, int(new_ids.shape[0]))
            print(f"  [{label}] batch mt={mt} {start + len(chunk)}/{len(idxs)}", flush=True)

    total_ms = (time.perf_counter() - t_start) * 1000.0
    metrics = _score_and_write(cases, outputs_by_idx, total_ms, model_id, out_path, label, enable_thinking)

    del model
    gc.collect()
    torch.cuda.empty_cache()
    return metrics


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", required=True, help="Pairs of label=hf_id_or_path")
    ap.add_argument("--eval-file", default="/content/eval/golden_eval.jsonl")
    ap.add_argument("--out-dir", default="/content/results")
    ap.add_argument("--backend", choices=["vllm", "hf"], default="vllm")
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--enable-thinking", action="store_true")
    args = ap.parse_args()

    summary_table = {}
    for spec in args.models:
        if "=" in spec:
            label, model_id = spec.split("=", 1)
        else:
            model_id = spec
            label = spec.replace("/", "_")
        out_path = str(Path(args.out_dir) / f"{label}.json")
        try:
            if args.backend == "hf":
                summary_table[label] = eval_one_hf(model_id, args.eval_file, out_path, label, args.enable_thinking, args.batch_size)
            else:
                summary_table[label] = eval_one_vllm(model_id, args.eval_file, out_path, label, args.enable_thinking)
        except Exception as e:
            print(f"[eval] SKIPPED {label} ({model_id}) due to error: {e}", flush=True)
            summary_table[label] = {"error": str(e)}

    print("\n=== BAKE-OFF COMPARISON ===", flush=True)
    for k, m in summary_table.items():
        if "error" in m:
            print(f"{k:28s} | ERROR: {m['error'][:120]}", flush=True)
            continue
        print(
            f"{k:28s} | comp={m['composite_score']:5.2f} | mail_fmt={m['mail_format_pass_rate']:.2f} "
            f"| pri_f1={m['mail_priority_macro_f1']:.2f} | news={m['news_format_pass_rate']:.2f} "
            f"| batch={m['news_batch_pass_rate']:.2f} | ref={m['sensitive_refusal_rate']:.2f} "
            f"| url={m['ask_more_required_url_rate']:.2f} | abs={m['ask_more_abstention_rate']:.2f}",
            flush=True,
        )


if __name__ == "__main__":
    main()
