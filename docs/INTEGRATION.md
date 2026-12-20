# Drop-In Blackbox Integration Guide (`KerkenezDev/summarization-engine`)

`KerkenezDev/summarization-engine` packages the **stripped, pinned AVX2 + Vulkan `llama-server.exe`** together with the **single shipped fine-tuned `model.gguf` (`IQ4_XS`)**, legal notices, and a declarative **`bundle.json`** contract so **KerkenezMail** and **KerkenezNews** can treat local AI summarization as a zero-config, one-click drop-in blackbox.

## Shared Install Path & Bundle Layout

Shared suite install directory:

```text
%LOCALAPPDATA%\Programs\Kerkenez\SummarizationEngine\
```

Contents:

```text
SummarizationEngine/
├── llama-server.exe         # Stripped b10000 single-file binary (AVX2 + delay-loaded Vulkan)
├── model.gguf               # Fine-tuned Qwen3-1.7B IQ4_XS (imatrix-calibrated, 963.58 MB)
├── bundle.json              # Machine-readable launch, port, SHA-256, license & sampling contract
├── run-blackbox.ps1         # Optional one-click local launcher
├── LICENSE                  # MIT License (Kerkenez Summarization Engine code/scripts/prompts)
├── NOTICE                   # Required Apache 2.0 & MIT attribution/modification notice
├── LICENSE-APACHE-2.0.txt   # Full Apache License 2.0 text (for bundled Qwen3-1.7B derivative)
├── THIRD_PARTY_NOTICES.md   # Full third-party component & dataset attribution table
├── LICENSE.llama.cpp        # Upstream llama.cpp MIT license
└── SHA256SUMS.txt           # Integrity checksums for every file in the bundle
```

## On-Demand Install & Update Contract (GitHub Releases)

Both **KerkenezMail** and **KerkenezNews** share the single installation under `%LOCALAPPDATA%\Programs\Kerkenez\SummarizationEngine\`:

1. **Check for Engine Update (on-demand button):**
   - Query `GET https://api.github.com/repos/KerkenezDev/summarization-engine/releases/latest` (HTTPS only, `User-Agent` required).
   - Compare the remote release `tag_name` (normalized, stripping leading `v`) against `engine_version` in the locally installed `bundle.json`.
2. **Install / Update Engine (one-click button):**
   - Download `kerkenez-summarization-engine-win-x64.zip` and `kerkenez-summarization-engine-win-x64.zip.sha256` over HTTPS from the matching GitHub Release.
   - Verify the zip's SHA-256 digest in constant time before extracting.
   - Stop any running engine process owned by the app, extract into a staging folder, and atomically swap into `%LOCALAPPDATA%\Programs\Kerkenez\SummarizationEngine\`.
   - Select `"KerkenezEngine"` automatically once installed.

## Simplified Host App Settings Contract

When **`KerkenezEngine`** (the first and default AI backend option) is selected, host apps hide low-level `llama.cpp` knobs and expose only:

- **Status & Install / Update button:** *Install Engine* when missing, or installed version + *Check for Engine Update* / *Update Engine*.
- **Run On:** `GPU (Vulkan — Auto CPU Fallback)` (`default_args`) or `CPU Only` (`cpu_fallback_args`).
- **Battery Saver Mode:** Automatically respected — local inference is suspended and the engine stopped when on battery power with Battery Saver enabled.
- **Keep model in memory after loaded:** When checked, stays warm on localhost; when unchecked, unloads immediately after summarization / Ask More completes.
- **News only — Summarize articles at launch:** Automatically runs summarization over unsummarized articles after startup feeds load (respects Battery Saver & user cancel).
- **Max input characters:** Uses sensible model defaults from `bundle.json` (`recommended_max_chars`: **`12000`** for Mail, **`14000`** for News) with an optional user override / Unlimited toggle.
- **Server Port:** Defaults to **`18787`** (shared between Mail and News, avoids common `8080` conflicts); still editable by the user.
- **Hidden / skipped for `KerkenezEngine`:** `Temperature`, `Max Generation Tokens`, raw model path / `-ngl` / `-c` / URL fields, and News `Batch Summarize` (force `batchSize = 1`).

## Launch, Readiness & Shared Reuse

1. **Launch:** Read `bundle.json`, substitute `{model}`, `{host}`, `{port}` in `default_args` (GPU) or `cpu_fallback_args` (CPU).
   - Default port: **`18787`** (`default_host`: `127.0.0.1`).
   - Bind spawned process to a **Windows Job Object** (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`) so exiting the app always frees RAM/VRAM.
2. **Readiness Check:** Poll `GET http://{host}:{port}{health_endpoint}` (`/health`) and require **HTTP 200 AND JSON `status == "ok"`** (reject `"loading model"`, `"status":"loading"`, and `"status":"error"`).
3. **Shared Server Reuse:** If both `KerkenezMail` and `KerkenezNews` are open, either app checks `/health` first and reuses the running `18787` instance without killing an externally owned process on shutdown.
4. **Recommended Per-Task Sampling (from `bundle.json`):**
   - `mail_summary`: `temperature: 0.2`, `max_tokens: 256`
   - `news_summary`: `temperature: 0.2`, `max_tokens: 320`
   - `news_batch`: `temperature: 0.2`, `max_tokens: 768` *(used only on backends that enable batching)*
   - `ask_more`: `temperature: 0.0`, `max_tokens: 1024`, `stream: true`
5. **Optional GBNF Grammars:** `configs/grammars/mail_summary.gbnf` and `configs/grammars/news_summary.gbnf` can be passed in the JSON payload as `"grammar"` when hard structural locking is desired.

## Optimized System Prompts

Use the concise prompts in `configs/prompts/`:
- `mail_summary.system.txt` (replaces verbose duplicated prompt + Reasoning Rule 4)
- `mail_ask_more.system.txt` (removes Reasoning Rule 5)
- `news_summary.system.txt` (eliminates 100% duplication with user prompt)
- `news_batch.system.txt` (fixes contradiction between single-article prompt and batch `=== ARTICLE {N} ===` markers)
- `news_ask_more.system.txt` (removes Reasoning Rule 5)

## Hardware Fallback Guarantee

- Compiled with `-DGGML_NATIVE=OFF -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_AVX512=OFF`.
- `vulkan-1.dll` is linked with `/DELAYLOAD:vulkan-1.dll` and guarded by `LoadLibraryA("vulkan-1.dll")` inside `ggml_backend_vk_reg()`.
- If a user runs on a machine without Vulkan drivers, `llama-server.exe` skips GPU registration and runs cleanly on portable AVX2 CPU without crashing.
