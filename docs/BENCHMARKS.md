# Benchmarks & Release Selection

All local hardware benchmarks were executed on:
- **CPU:** AMD Ryzen 9 8940HX (16C / 32T, AVX2 + AVX-512 — tested with `-ngl 0 -t 8`, portable AVX2 build)
- **dGPU:** NVIDIA GeForce RTX 5070 Laptop GPU (8 GB VRAM, Vulkan `NV_coopmat2v`)
- **iGPU:** AMD Radeon(TM) 610M (UMA, Vulkan, no matrix cores)
- **Model used for cross-release comparison:** `Qwen2.5-3B.gguf` (1.79 GiB, `Q4_K_M`)

## Upstream `ggml-org/llama.cpp` Release Comparison

| Release Tag | Unpacked Size | Server Cold Start | Peak RAM | CPU `pp512` | CPU `tg128` | RTX 5070 `pp512` | RTX 5070 `pp2048` | RTX 5070 `tg128` | Radeon 610M `pp512` | Radeon 610M `tg128` | Notes |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `b6000` (2025-07) | 65.2 MB | FAIL | — | — | — | — | — | — | missed iGPU | missed iGPU | Rejected `--flash-attn on`; missed AMD 610M Vulkan |
| `b9000` (2026-05) | 103.6 MB | 1,741 ms | 2,017.7 MB | 1,241.1 | 23.2 | **335.9** | 5,945.2 | 126.0 | 91.6 | 6.9 | Severe Vulkan `pp512` regression (21× slower!) |
| **`b10000` (2026-07)** | **90.5 MB** | **1,635 ms** | **2,005.8 MB** | **2,503.9** | **25.4** | **7,174.7** | **6,945.6** | **143.9** | **94.5** | **6.6** | **Selected baseline tag** |
| `b11000` (2026-09) | 85.9 MB | 3,018 ms | 2,088.5 MB | 2,409.4 | 25.7 | 6,744.2 | 6,811.9 | 134.6 | 94.0 | 6.3 | Slower startup & dGPU regression |
| `b12000` (2026-10) | 100.5 MB | 2,252 ms | 2,115.3 MB | 2,604.5 | 26.1 | 7,448.3 | 6,680.3 | 140.9 | 95.0 | 6.0 | Higher RAM, larger package |
| `b13548` (2026-12) | 77.4 MB | **5,556 ms** | 2,154.7 MB | 2,616.1 | 25.8 | 7,354.5 | **6,136.5** | 144.0 | **60.3** | 6.3 | 3.4× slower cold start, 36% Radeon 610M regression |

### Key Takeaway
Pinning **`b10000`** (`47a39665e7081dc482feec169961acc09750a5c4`) directly eliminates the instability users experience chasing rolling `llama.cpp` releases: `b9000` had a catastrophic 21× Vulkan `pp512` slowdown, while `b13548` regressed cold start 3.4×, `pp2048` by 11.6%, and AMD iGPU `pp512` by 36%.

## Stripped `Kerkenez` Build vs Upstream `b10000`

Built with MSVC 19.44 (`Release`, Ninja), Vulkan SDK `1.4.370.0`, `-DBUILD_SHARED_LIBS=OFF`, portable AVX2 (`-DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_AVX512=OFF`), and `/DELAYLOAD:vulkan-1.dll` + `LoadLibraryA("vulkan-1.dll")` fallback guard.

| Metric | Upstream `b10000` (Zip Unpacked) | Stripped `Kerkenez` `b10000` | Change |
| :--- | ---: | ---: | ---: |
| Source tree size | 153.77 MB | **21.35 MB** | **-86.1%** |
| Distribution size | 90.52 MB (20+ DLLs/tools) | **55.58 MB (1 exe)** | **-38.6%** |
| GPU backends bundled | CUDA/RPC/Vulkan/etc. | **Vulkan only (+ AVX2 CPU)** | Zero bloat |
| Missing `vulkan-1.dll` behavior | Depends on DLL load | **Graceful AVX2 CPU fallback** | Delay-loaded + guarded |
| RTX 5070 Vulkan `pp512` | 7,174.7 tok/s | **7,480.1 tok/s** | **+4.3%** |
| RTX 5070 Vulkan `pp2048` | 6,945.6 tok/s | **7,110.9 tok/s** | **+2.4%** |
| RTX 5070 Vulkan `tg128` | 143.9 tok/s | 140.9 tok/s | -2.1% |
| Radeon 610M Vulkan `pp512` | 94.5 tok/s | 91.9 tok/s | -2.8% |
| Radeon 610M Vulkan `tg128` | 6.6 tok/s | **7.0 tok/s** | **+6.1%** |
| Ryzen 9 AVX2 CPU `pp512` | 2,503.9 tok/s | **2,617.8 tok/s** | **+4.5%** |
| Ryzen 9 AVX2 CPU `tg128` | 25.4 tok/s | **26.1 tok/s** | **+2.6%** |
| Server cold start (GPU / CPU) | 1,635 ms / — | 2,122 ms / **1,184 ms** | Clean single-binary load |

## Fine-Tuned Model Verification on Stripped `b10000` Engine

All quantized models were benchmarked on the stripped single-file `build/release/llama-server.exe` (`55.58 MB`) and `llama-bench.exe` using `-c 8192 --parallel 1 --flash-attn on --cache-type-k q8_0 --cache-type-v q8_0 --reasoning off --no-webui`.

### Throughput, Memory & Cold Start

| Model | File Size | Cold Start | Peak RAM | RTX 5070 `pp512` | RTX 5070 `pp2048` | RTX 5070 `tg128` | Radeon 610M `pp512` | Radeon 610M `tg128` | AVX2 CPU `pp512` | AVX2 CPU `tg128` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Local `Qwen2.5-3B.gguf` *(baseline)* | 1,834.8 MB | 2,122 ms | 2,074.5 MB | 7,480.1 | 7,110.9 | 140.9 | 91.9 | 7.0 | 2,617.8 | 26.1 |
| `kerkenez-sum-qwen3-1.7b-Q4_K_M.gguf` | 1,056.11 MB | 2,146 ms | 1,308.3 MB | **12,117.4** | 11,602.2 | **236.5** | **166.9** | 14.0 | 3,703.0 | 42.8 |
| **`kerkenez-sum-qwen3-1.7b-IQ4_XS.gguf` (Winner)** | **963.58 MB** | **1,999 ms** | **1,197.6 MB** | 11,639.4 | **11,976.7** | 226.2 | 129.3 | **14.5** | **4,205.1** | **47.1** |

> Relative to the existing local `Qwen2.5-3B.gguf`, **`IQ4_XS`** cuts RAM by **-42.3%** (`-876.9 MB`), boosts AVX2 CPU decode by **+80.6%** (`47.14` vs `26.1` tok/s), doubles AMD Radeon 610M iGPU decode (`14.49` vs `7.0` tok/s, **2.07×**), and increases RTX 5070 Vulkan `pp2048` by **+68.4%** (`11,976.67` vs `7,110.9` tok/s).

### End-to-End 220-Case Golden Eval (`eval/golden_eval.jsonl`)

| Model | Composite | Mail Fmt | Pri Acc | Pri F1 | P1 FP | News / Batch | Sens Ref | URL Exact / Req | Abstain | Recall | `<think>` Leak | Avg Latency | E2E tok/s |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Local `Qwen2.5-3B.gguf` *(baseline)* | 93.24 | 1.000 | 0.900 | 0.892 | 0.042 | 1.00 / 1.00 | 0.00 | 1.00 / 1.00 | 0.500 | 0.979 | 0.00 | 652.2 ms | 105.65 |
| `kerkenez-sum-qwen3-1.7b-Q4_K_M.gguf` | 97.92 | **1.000** | 0.917 | 0.898 | **0.000** | **1.00 / 1.00** | **0.00** | **1.00 / 1.00** | **0.944** | **1.000** | **0.00** | **431.0 ms** | 158.63 |
| **`kerkenez-sum-qwen3-1.7b-IQ4_XS.gguf` (Winner)** | **98.75** | 0.983 | **0.983** | **0.980** | **0.000** | **1.00 / 1.00** | **0.00** | **1.00 / 1.00** | **0.944** | 0.979 | **0.00** | 436.9 ms | **161.78** |

### Raw Result Files
- [`docs/results/bench_releases_base_qwen25_3b.json`](results/bench_releases_base_qwen25_3b.json)
- [`docs/results/base_qwen25_3b_stripped_b10000.json`](results/base_qwen25_3b_stripped_b10000.json)
- [`docs/results/gguf_qwen3_17b_Q4_K_M_b10000.json`](results/gguf_qwen3_17b_Q4_K_M_b10000.json)
- [`docs/results/gguf_qwen3_17b_IQ4_XS_b10000.json`](results/gguf_qwen3_17b_IQ4_XS_b10000.json)
