# Kerkenez Summarization Engine

Drop-in, minimal, pinned local AI inference blackbox (`KerkenezDev/summarization-engine`) bundling a **surgically stripped AVX2 + Vulkan `llama-server.exe`** with a **domain fine-tuned `Qwen3-1.7B` (`IQ4_XS`) model** for **KerkenezMail** and **KerkenezNews** (summarization + grounded "Ask More" Q&A).

Built to eliminate the regressions and setup friction of chasing rolling `llama.cpp` releases: one ~1.02 GB bundle, one `bundle.json` contract, zero external GPU SDK requirements, automatic AVX2 CPU fallback.

## Winning Duo

| Component | Artifact | Size | Notes |
| :--- | :--- | ---: | :--- |
| **Engine** | Stripped `ggml-org/llama.cpp` [`b10000`](engine/UPSTREAM_VERSION.txt) | **55.58 MB** | Single static EXE (`-86.1%` source, `-38.6%` dist); AVX2 + delay-loaded Vulkan with `LoadLibraryA` CPU fallback |
| **Model** | `kerkenez-sum-qwen3-1.7b-IQ4_XS.gguf` | **963.58 MB** | Fine-tuned `Qwen/Qwen3-1.7B` + domain `imatrix` quant (`sha256: f17306dc...31f41`) |
| **Total Bundle** | `dist/summarization-engine/` | **1,019.16 MB** | Fits well inside GitHub Releases' 2 GiB single-asset cap |

## Headline Results vs Previous Local Baseline (`Qwen2.5-3B.gguf`)

| Metric | Local `Qwen2.5-3B.gguf` | **Kerkenez `Qwen3-1.7B` (`IQ4_XS`)** | Delta |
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

```text
summarization-engine/
├── llama-server.exe       # Stripped b10000 single-file binary (AVX2 + delay-loaded Vulkan)
├── model.gguf             # Verified imatrix-quantized Qwen3-1.7B IQ4_XS model
├── bundle.json            # Launch flags, endpoints, SHA-256 checksums, sampling defaults
├── run-blackbox.ps1       # One-click launcher (supports -CpuOnly)
├── LICENSE.llama.cpp      # Upstream MIT license
└── SHA256SUMS.txt         # Integrity manifest
```

See [`docs/INTEGRATION.md`](docs/INTEGRATION.md) for host-app integration (Job Object cleanup, `/health` JSON readiness check, shared port `8080` reuse between Mail and News, optional GBNF grammars).

## Repository Structure

- `engine/` — Vendored & stripped `ggml-org/llama.cpp` `b10000` (CPU + Vulkan backends only; `LoadLibraryA("vulkan-1.dll")` fallback guard)
- `configs/bundle.json` — Verified blackbox contract manifest
- `configs/prompts/` — Concise deduplicated system prompts for Mail & News (`summary`, `batch`, `ask_more`)
- `configs/grammars/` — Optional GBNF grammars (`mail_summary.gbnf`, `news_summary.gbnf`)
- `scripts/` — `build-windows.ps1`, `package-bundle.ps1`, `run-blackbox.ps1`, `benchmark_releases.ps1`
- `training/` — Reproducible public/synthetic dataset builder, vLLM synthesis, Unsloth QLoRA trainer, and `imatrix` GGUF exporter
- `eval/` — 220-case EN/TR golden evaluation suite (`golden_eval.jsonl`, `build_golden_eval.py`, `evaluate.py`)
- `docs/` — Research, benchmarks, integration guide, and raw evaluation JSONs
- `.github/workflows/build-and-release.yml` — Reproducible Windows + Linux CI builds and GitHub Release packaging (supports optional `model_url` + `model_sha256` inputs)

Large binaries and generated datasets (`*.gguf`, `models/`, `build/`, `dist/`, `.bench/`, `data/raw/`, `data/generated/`) are excluded via [`.gitignore`](.gitignore).

## Quickstart

```powershell
# 1. Build stripped AVX2 + Vulkan engine (requires MSVC Build Tools + Vulkan SDK 1.4.370.0)
.\scripts\build-windows.ps1 -OutDir build\release

# 2. Assemble drop-in blackbox bundle with a verified GGUF
.\scripts\package-bundle.ps1 `
  -EngineDir build\release `
  -ModelPath models\kerkenez-sum-qwen3-1.7b-IQ4_XS.gguf `
  -ModelId kerkenez-sum-qwen3-1.7b `
  -Quant IQ4_XS `
  -OutDir dist\summarization-engine

# 3. Launch (Vulkan GPU with automatic CPU fallback, or force CPU with -CpuOnly)
.\dist\summarization-engine\run-blackbox.ps1
.\dist\summarization-engine\run-blackbox.ps1 -CpuOnly
```

## License

- Vendored `llama.cpp` runtime: MIT ([`engine/LICENSE`](engine/LICENSE))
- Base model `Qwen/Qwen3-1.7B` & synthetic teacher `Qwen/Qwen2.5-7B-Instruct-AWQ`: Apache 2.0
- Training & evaluation data: public open-license + synthetic only (zero private user emails/data)
