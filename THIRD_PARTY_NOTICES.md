# Third-Party Notices & Attributions

This document lists the third-party software, models, and public datasets used by or bundled with **Kerkenez Summarization Engine** (`KerkenezDev/summarization-engine`).

## License Boundary Summary

| Scope | License | Full Text |
| :--- | :--- | :--- |
| Original repository code, scripts, prompts, grammars, eval & training pipelines, CI workflows, docs | **MIT License** | [`LICENSE`](LICENSE) |
| Bundled fine-tuned model weights (`model.gguf` / `kerkenez-sum-qwen3-1.7b-IQ4_XS.gguf`) | **Apache License 2.0** | [`LICENSES/Apache-2.0.txt`](LICENSES/Apache-2.0.txt) (`LICENSE-APACHE-2.0.txt` in bundle) |
| Vendored & stripped `llama-server.exe` runtime (`ggml-org/llama.cpp` `b10000`) | **MIT License** | [`engine/LICENSE`](engine/LICENSE) (`LICENSE.llama.cpp` in bundle) |
| Attribution & modification summary | Notice | [`NOTICE`](NOTICE) |

---

## Bundled Runtime & Vendored Libraries

| Component | Version / Commit | Copyright / Author | License | Source / Path |
| :--- | :--- | :--- | :--- | :--- |
| [`ggml-org/llama.cpp`](https://github.com/ggml-org/llama.cpp) | `b10000` (`47a39665e7081dc482feec169961acc09750a5c4`) | (c) 2023-2026 The ggml authors | MIT License | [`engine/LICENSE`](engine/LICENSE) |
| [`nlohmann/json`](https://github.com/nlohmann/json) | Vendored in `engine/` | (c) 2013-2025 Niels Lohmann | MIT License | [`engine/licenses/LICENSE-jsonhpp`](engine/licenses/LICENSE-jsonhpp) |
| [`yhirose/cpp-httplib`](https://github.com/yhirose/cpp-httplib) | Vendored in `engine/` | (c) 2017 yhirose | MIT License | [`engine/vendor/cpp-httplib/LICENSE`](engine/vendor/cpp-httplib/LICENSE) |
| [`mackron/miniaudio`](https://github.com/mackron/miniaudio) | `v0.11.25` (vendored header) | David Reid (`mackron@gmail.com`) | Public Domain / MIT-0 | [`engine/vendor/miniaudio/miniaudio.h`](engine/vendor/miniaudio/miniaudio.h) |
| [`nothings/stb`](https://github.com/nothings/stb) (`stb_image.h`) | Vendored header | Sean Barrett & contributors | MIT / Public Domain (Unlicense) | [`engine/vendor/stb/stb_image.h`](engine/vendor/stb/stb_image.h) |
| [`sheredom/subprocess.h`](https://github.com/sheredom/subprocess.h) | Vendored header | Neil Henning (`sheredom`) | Unlicense / Public Domain | [`engine/vendor/sheredom/subprocess.h`](engine/vendor/sheredom/subprocess.h) |

> **Runtime modifications:** Only `ggml-cpu` and `ggml-vulkan` backends are retained in `engine/`. `vulkan-1.dll` is delay-loaded and guarded via `LoadLibraryA("vulkan-1.dll")` in `ggml_backend_vk_reg()` so hosts without Vulkan drivers fall back seamlessly to portable AVX2 CPU execution.

---

## Bundled Model & Synthesis Teacher

| Model | Role | Copyright / Publisher | License | Modifications |
| :--- | :--- | :--- | :--- | :--- |
| [`Qwen/Qwen3-1.7B`](https://huggingface.co/Qwen/Qwen3-1.7B) | Base model for bundled `model.gguf` | Qwen Team, Alibaba Cloud / Alibaba Group | Apache License 2.0 ([`LICENSES/Apache-2.0.txt`](LICENSES/Apache-2.0.txt)) | Unsloth QLoRA fine-tuning (EN/TR email & news summarization, sensitive journalism, grounded Q&A) + domain `imatrix`-calibrated `IQ4_XS` GGUF quantization |
| [`Qwen/Qwen2.5-7B-Instruct-AWQ`](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-AWQ) | Offline synthetic target teacher (not bundled) | Qwen Team, Alibaba Cloud / Alibaba Group | Apache License 2.0 | None (used only during offline dataset synthesis) |

---

## Public Training & Evaluation Data Sources

All fine-tuning and evaluation datasets were built strictly from public sources and synthetic EN/TR examples — **zero private user emails, messages, or documents** were read or used.

- [`abisee/cnn_dailymail`](https://huggingface.co/datasets/abisee/cnn_dailymail) (`3.0.0`) — public news article corpus
- [`fancyzhx/ag_news`](https://huggingface.co/datasets/fancyzhx/ag_news) — public news topic corpus
- [`SetFit/bbc-news`](https://huggingface.co/datasets/SetFit/bbc-news) — public news article corpus
- [`Yale-LILY/aeslc`](https://huggingface.co/datasets/Yale-LILY/aeslc) — public annotated email corpus
- Public Turkish news datasets (referenced in [`training/prepare_sources.py`](training/prepare_sources.py))
- Synthetic EN/TR business/IT/security emails, sensitive journalistic reports, and grounded Q&A prompts generated specifically for this repository

Datasets are excluded from this repository and release bundles; only the trained model weights and reproducible generation scripts are distributed.
