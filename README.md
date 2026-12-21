# Kerkenez Summarization Engine

Drop-in, minimal, pinned local AI inference blackbox (`KerkenezDev/summarization-engine`) bundling a **surgically stripped AVX2 + Vulkan `llama-server.exe`** with the **single shipped fine-tuned `Qwen3-1.7B` (`IQ4_XS`) model** for **KerkenezMail** and **KerkenezNews** (summarization + grounded "Ask More" Q&A).

Built to eliminate the regressions and setup friction of chasing rolling `llama.cpp` releases: one ~1.02 GB bundle installed to `%LOCALAPPDATA%\Programs\Kerkenez\SummarizationEngine`, one `bundle.json` contract (default shared port **`18787`**), zero external GPU SDK requirements, automatic AVX2 CPU fallback.

## Winning Duo (Single Shipped Model)

| Component | Artifact | Size | License | Notes |
| :--- | :--- | ---: | :--- | :--- |
| **Engine** | Stripped `ggml-org/llama.cpp` [`b10000`](engine/UPSTREAM_VERSION.txt) | **55.58 MB** | MIT | Single static EXE (`-86.1%` source, `-38.6%` dist); AVX2 + delay-loaded Vulkan with `LoadLibraryA` CPU fallback |
| **Model** | `kerkenez-sum-qwen3-1.7b-IQ4_XS.gguf` | **963.58 MB** | Apache 2.0 | Fine-tuned `Qwen/Qwen3-1.7B` + domain `imatrix` quant (`sha256: f17306dc...31f41`). Only `IQ4_XS` is shipped. |
| **Total Bundle** | `dist/summarization-engine/` | **1,019.16 MB** | MIT + Apache 2.0 | Fits well inside GitHub Releases' 2 GiB single-asset cap |

## Headline Results vs Previous Local Baseline (`Qwen2.5-3B-Q4_K_S.gguf`)

| Metric | Local `Qwen2.5-3B-Q4_K_S.gguf` | **Kerkenez `Qwen3-1.7B` (`IQ4_XS`)** | Delta |
| :--- | ---: | ---: | ---: |
| 220-case golden eval composite | 93.24 / 100 | **98.75 / 100** | **+5.51** |
| Mail priority accuracy / macro F1 | 90.0% / 0.892 | **98.3% / 0.980** | **+8.3 pp / +0.088** |
| Priority 1 false-positive rate | 4.17% | **0.00%** | **-4.17 pp** |
| News single / batch format pass | 100% / 100% | **100% / 100%** | Held perfect |
| Sensitive news/security refusal rate | 0.00% | **0.00%** | Zero false refusals |
| Ask More exact / required URLs | 100% / 100% | **100% / 100%** | Exact citations |
| Ask More unanswerable abstention | 50.0% | **94.4%** | **+44.4 pp** |
| `<think>` tag leak rate | 0.00% | **0.00%** | `--reasoning off` |
| Server peak RAM (`-c 8192`, `q8_0` KV) | 2,074.5 MB | **1,197.6 MB** | **-42.3%** |
| Cold start (Vulkan GPU) | 2,122 ms | **1,999 ms** | **-5.8%** |
| RTX 5070 Vulkan `pp2048` / `tg128` | 7,111 / 140.9 tok/s | **11,977 / 226.2 tok/s** | **+68% / +61%** |
| AMD Radeon 610M Vulkan `tg128` | 7.0 tok/s | **14.5 tok/s** | **2.07×** |
| Ryzen 9 AVX2 CPU `pp512` / `tg128` | 2,618 / 26.1 tok/s | **4,205 / 47.1 tok/s** | **+61% / +81%** |

Full tables and raw JSON artifacts: [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md) and [`docs/MODEL_RESEARCH.md`](docs/MODEL_RESEARCH.md).

## Drop-In Blackbox Layout

Installed on demand by KerkenezMail and KerkenezNews to `%LOCALAPPDATA%\Programs\Kerkenez\SummarizationEngine\`:

```text
SummarizationEngine/
├── llama-server.exe         # Stripped b10000 single-file binary (AVX2 + delay-loaded Vulkan)
├── model.gguf               # Verified imatrix-quantized Qwen3-1.7B IQ4_XS model
├── bundle.json              # Launch flags, port 18787, SHA-256 checksums, licenses, sampling defaults
├── run-blackbox.ps1         # One-click launcher (supports -CpuOnly)
├── LICENSE                  # MIT License (original Kerkenez code/scripts/prompts)
├── NOTICE                   # Apache 2.0 & MIT attribution and modification notice
├── LICENSE-APACHE-2.0.txt   # Full Apache License 2.0 text (for bundled Qwen3-1.7B derivative)
├── THIRD_PARTY_NOTICES.md   # Full third-party component & dataset attribution table
├── LICENSE.llama.cpp        # Upstream llama.cpp MIT license
└── SHA256SUMS.txt           # Integrity manifest
```

See [`docs/INTEGRATION.md`](docs/INTEGRATION.md) for the GitHub Releases updater contract, shared port `18787` reuse, simplified host UI settings, and optional GBNF grammars. See [`docs/RELEASE.md`](docs/RELEASE.md) for publishing releases via GitHub Actions.

## Repository Structure

- `engine/` — Vendored & stripped `ggml-org/llama.cpp` `b10000` (CPU + Vulkan backends only; `LoadLibraryA("vulkan-1.dll")` fallback guard)
- `configs/bundle.json` — Verified blackbox contract manifest
- `configs/prompts/` — Concise deduplicated system prompts for Mail & News (`summary`, `batch`, `ask_more`)
- `configs/grammars/` — Optional GBNF grammars (`mail_summary.gbnf`, `news_summary.gbnf`)
- `scripts/` — `build-windows.ps1`, `package-bundle.ps1`, `run-blackbox.ps1`, `benchmark_releases.ps1`
- `training/` — Reproducible public/synthetic dataset builder, vLLM synthesis, Unsloth QLoRA trainer, and `imatrix` GGUF exporter
- `eval/` — 220-case EN/TR golden evaluation suite (`golden_eval.jsonl`, `build_golden_eval.py`, `evaluate.py`)
- `LICENSES/` — Verbatim third-party license texts (`Apache-2.0.txt`)
- `docs/` — Research, benchmarks, integration guide, release runbook, and raw evaluation JSONs
- `.github/workflows/build-and-release.yml` — Reproducible Windows + Linux CI builds and GitHub Release packaging (outputs zip/tarball + `.sha256` sidecars)

Large binaries and generated datasets (`*.gguf`, `models/`, `build/`, `dist/`, `.bench/`, `data/raw/`, `data/generated/`) are excluded via [`.gitignore`](.gitignore).

## Quickstart

```powershell
# 1. Build stripped AVX2 + Vulkan engine (requires MSVC Build Tools + Vulkan SDK 1.4.370.0)
.\scripts\build-windows.ps1 -OutDir build\release

# 2. Assemble drop-in blackbox bundle with the shipped IQ4_XS model
.\scripts\package-bundle.ps1 `
  -EngineDir build\release `
  -ModelPath models\kerkenez-sum-qwen3-1.7b-IQ4_XS.gguf `
  -ModelId kerkenez-sum-qwen3-1.7b `
  -Quant IQ4_XS `
  -DefaultPort 18787 `
  -OutDir dist\summarization-engine

# 3. Launch (Vulkan GPU with automatic CPU fallback, or force CPU with -CpuOnly)
.\dist\summarization-engine\run-blackbox.ps1
.\dist\summarization-engine\run-blackbox.ps1 -CpuOnly
```

## Licensing & Legal Notices

This repository uses clear license separation between original code, the inference runtime, and the bundled model weights:

- **Original repository code, scripts, prompts, grammars, tooling & docs:** **MIT License** — Copyright (c) 2026 Ahmet İsmail Eraslan ([`LICENSE`](LICENSE)).
- **Bundled fine-tuned model (`model.gguf` / `kerkenez-sum-qwen3-1.7b-IQ4_XS.gguf`):** **Apache License 2.0** — derivative of `Qwen/Qwen3-1.7B` (Copyright Qwen Team, Alibaba Cloud / Alibaba Group). Full text in [`LICENSES/Apache-2.0.txt`](LICENSES/Apache-2.0.txt) and modification notice in [`NOTICE`](NOTICE).
- **Vendored `llama.cpp` `b10000` runtime:** **MIT License** ([`engine/LICENSE`](engine/LICENSE)).
- **Third-party libraries, synthesis teacher & public datasets:** See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). Zero private user emails or personal data were used for training or evaluation.
