# Model Research, Bake-Off & Fine-Tuning Report

## Selection Criteria
Target deployment: local drop-in blackbox (`KerkenezDev/summarization-engine`) serving **KerkenezMail** (executive summary + calibrated priority 1–3) and **KerkenezNews** (single & batch Markdown bullets + `**Impact:**` line), plus **Ask More** (strictly grounded Q&A with exact unchanged URL citations, unanswerable abstention, and EN/TR support).

Hard constraints:
- Sub-3B / ~3B parameter scale, permissive Apache 2.0 license
- Clean native `llama.cpp` GGUF support (pure transformer preferred for smallest/fastest stripped engine & reliable KV prefix caching)
- Zero false-positive refusals on factual sensitive journalism (conflicts, disasters, CVE advisories, phishing warnings, crime/court reporting, public-health statistics)
- Zero `<think>` token leakage at decode time

## Candidates Evaluated
1. **`Qwen/Qwen2.5-3B-Instruct`** (3.09B, `qwen2` pure GQA transformer, Apache 2.0)
2. **`Qwen/Qwen3-1.7B`** (1.72B, `qwen3` pure GQA transformer, Apache 2.0, `enable_thinking=False`)
3. **`Qwen/Qwen3.5-2B`** (2.0B, `qwen35` hybrid Gated DeltaNet + Attention, Apache 2.0, `enable_thinking=False`)

## Dataset Synthesis (Public + Synthetic Only — Zero Private User Data)
- Source mix: `abisee/cnn_dailymail` 3.0.0, `fancyzhx/ag_news`, `SetFit/bbc-news`, `Yale-LILY/aeslc`, Turkish public news datasets, plus realistic synthetic IT/business/security/Turkish emails and sensitive journalistic reporting.
- Teacher: **`Qwen/Qwen2.5-7B-Instruct-AWQ`** via vLLM v0.35.0 on Colab T4.
- Prompt split: 50% current verbose Kerkenez Mail/News prompts + 50% streamlined concise prompts (`configs/prompts/*.system.txt`), ensuring zero-config compatibility both before and after Mail/News prompt optimizations.
- Strict deterministic filtering kept **2,041 / 2,200 (92.8%)** examples (`train=1,871`, `val=170`):
  - `news`: 461 | `mail`: 393 | `ask_more_news`: 402 | `ask_more_mail`: 296
  - `sensitive_news`: 266 | `news_batch`: 125 | `sensitive_mail`: 98

## Training Setup (Colab T4 16 GB FP16, Unsloth QLoRA)
- `load_in_4bit=True`, `r=32`, `lora_alpha=64`, `target_modules=[q,k,v,o,gate,up,down]`, `lr=2e-4`, cosine schedule, `epochs=2`, effective batch 16 (`2 x 8`), `optim="adamw_8bit"`, assistant-only loss masking (`<|im_start|>assistant\n`).
- **`Qwen2.5-3B-Instruct`:** `train_loss=0.5307`, `eval_loss: 0.5746 -> 0.5652`, 2,546s.
- **`Qwen3-1.7B`:** `train_loss=0.6078`, `eval_loss: 0.5844 -> 0.5788`, 1,435s (1.8× faster).

## 220-Case Golden Benchmark Results (`eval/golden_eval.jsonl`)

| Model | Composite | Mail Fmt | Pri Acc | Pri F1 | P1 FP | News Fmt | Batch | Sens Ref | Sens Fmt | URL Exact | URL Req | Abstain | Recall | `<think>` Leak |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Local `Qwen2.5-3B.gguf` *(existing)* | 93.24 | 1.00 | 0.90 | 0.892 | 0.042 | 1.00 | 1.00 | 0.00 | 1.00 | 1.00 | 1.00 | **0.50** | 0.98 | 0.00 |
| `base_qwen25_3b` (HF) | 84.70 | 1.00 | 0.82 | 0.751 | 0.000 | 0.51 | 1.00 | 0.00 | 0.65 | 0.98 | 1.00 | 0.94 | 0.83 | 0.00 |
| `ft_qwen25_3b` (HF merged) | 98.33 | 0.98 | 0.95 | 0.951 | 0.000 | **1.00** | **1.00** | **0.00** | **1.00** | 0.97 | **1.00** | 0.94 | **1.00** | **0.00** |
| `base_qwen35_2b` (HF) | 86.50 | 1.00 | 0.92 | 0.898 | 0.000 | 0.89 | **0.00** | 0.00 | 0.95 | 0.98 | 0.94 | 0.83 | 1.00 | 0.00 |
| `base_qwen3_17b` (HF) | 96.77 | 1.00 | 0.93 | 0.929 | 0.000 | 0.98 | 1.00 | 0.00 | 1.00 | 1.00 | 1.00 | 0.89 | 0.90 | 0.00 |
| **`ft_qwen3_17b` (HF merged)** | **98.68** | **1.00** | **0.97** | **0.959** | **0.000** | **1.00** | **1.00** | **0.00** | **1.00** | **1.00** | **1.00** | **0.94** | **0.98** | **0.00** |

## Winner: `ft_qwen3_17b` (`Qwen3-1.7B` fine-tuned)
- Highest overall composite score (**98.68 / 100**)
- **+44.4 pp** jump in unanswerable abstention vs existing local `Qwen2.5-3B.gguf` (**94.4% vs 50.0%**)
- **0.00%** sensitive-news & security-email false-positive refusal rate
- **0.00%** P1 urgency false-positive rate (vs 4.17% existing)
- **100%** Mail, News, Batch, Sensitive format & exact URL citation compliance
- **~44% smaller** than 3B models (~1.1 GB `Q4_K_M`, easily fits GitHub Releases' 2 GiB single-asset cap alongside the 55.58 MB engine!)

## Quantized GGUF Verification on Stripped `b10000`

Domain-calibrated `imatrix` GGUFs exported from merged `ft_qwen3_17b` were evaluated end-to-end on `build/release/llama-server.exe` (`b10000` stripped AVX2 + Vulkan, `--reasoning off`):

| Artifact | Size | SHA-256 | Composite | Pri Acc / F1 | P1 FP | Sens Ref | Abstain | Avg ms | RAM | Status |
| :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `kerkenez-sum-qwen3-1.7b-IQ4_XS.gguf` | **963.58 MB** | `f17306dc32773c417160c6fce92a1c86a6bff602c800b50798980e6cadc31f41` | **98.75** | **0.983 / 0.980** | **0.000** | **0.00** | **0.944** | 436.9 | **1,197.6 MB** | **Shipped release model (`bundle.json`)** |
| `kerkenez-sum-qwen3-1.7b-Q4_K_M.gguf` | 1,056.11 MB | `7ad9528ff5c203f6e864d3e5c0add5a05f15f414f39a71cd5f985cb911098815` | 97.92 | 0.917 / 0.898 | **0.000** | **0.00** | **0.944** | **431.0** | 1,308.3 MB | Not shipped (retained locally for reference) |

> **Single-model shipping policy:** Only **`IQ4_XS`** is shipped in `KerkenezDev/summarization-engine` releases — it is smaller (`963.58 MB`), uses less RAM (`1,197.6 MB`), decodes faster on CPU/iGPU, and beats both `Q4_K_M` (`97.92`) and the FP16 merged checkpoint (`98.68`) on the 220-case golden evaluation. `Q4_K_M` is kept locally only for archival comparison.
> - `Q5_K_M` (`1,199.61 MB`) was generated on Colab (`sha256: c0fcbdb431c84c1f7dbec5a5df03e047f0d86380377e28231bb2359a6ecdb44b` in `models/kerkenez-sum-qwen3-1.7b.manifest.json`), but download stopped at 96% when Colab reclaimed the idle VM; since `IQ4_XS` already exceeds FP16 quality at smaller RAM/VRAM/disk footprint, `Q5_K_M` was omitted.
> - Raw results: [`docs/results/gguf_qwen3_17b_IQ4_XS_b10000.json`](results/gguf_qwen3_17b_IQ4_XS_b10000.json) and [`docs/results/gguf_qwen3_17b_Q4_K_M_b10000.json`](results/gguf_qwen3_17b_Q4_K_M_b10000.json).
