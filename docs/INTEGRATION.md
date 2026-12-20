# Drop-In Blackbox Integration Guide (`KerkenezDev/summarization-engine`)

`KerkenezDev/summarization-engine` packages the **stripped, pinned AVX2 + Vulkan `llama-server.exe`** together with the **fine-tuned `model.gguf`** and a declarative **`bundle.json`** contract so **KerkenezMail** and **KerkenezNews** can treat local AI summarization as a zero-config, one-click drop-in blackbox.

## Bundle Layout

```text
summarization-engine/
├── llama-server.exe       # Stripped b10000 single-file binary (AVX2 + delay-loaded Vulkan)
├── model.gguf             # imatrix-quantized fine-tuned GGUF
├── bundle.json            # Machine-readable launch, health, SHA-256 & sampling contract
├── run-blackbox.ps1       # Optional one-click local launcher
├── LICENSE.llama.cpp      # Preserved upstream MIT license
└── SHA256SUMS.txt         # Integrity checksums for every file
```

## One-Click Host App Workflow (Mail / News)

1. **Install / Update:** Download the latest release zip from `KerkenezDev/summarization-engine`, verify `SHA256SUMS.txt`, and unpack into `%LOCALAPPDATA%\Kerkenez\summarization-engine\`.
2. **Launch:** Read `bundle.json`:
   - Resolve `binary`, `model`, `default_host` (`127.0.0.1`), `default_port` (`8080`).
   - Substitute `{model}`, `{host}`, `{port}` in `default_args` (or `cpu_fallback_args` if user disables GPU or Vulkan is unavailable).
   - Bind spawned process to a **Windows Job Object** (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`) so exiting the app always frees RAM/VRAM.
3. **Readiness Check:** Poll `GET http://{host}:{port}{health_endpoint}` (`/health`) and require **HTTP 200 AND JSON `status == "ok"`** (do not treat `"loading model"` HTTP 503 as ready).
4. **Shared Server Reuse:** If `KerkenezMail` and `KerkenezNews` are both open, either app checks `/health` first and reuses the already-running port-`8080` instance seamlessly.
5. **Recommended Per-Task Request Settings (from `bundle.json`):**
   - `mail_summary`: `temperature: 0.2`, `max_tokens: 256`
   - `news_summary`: `temperature: 0.2`, `max_tokens: 320`
   - `news_batch`: `temperature: 0.2`, `max_tokens: 768`
   - `ask_more`: `temperature: 0.0`, `max_tokens: 1024`, `stream: true`
6. **Optional GBNF Grammars:** `configs/grammars/mail_summary.gbnf` and `configs/grammars/news_summary.gbnf` can be passed in the JSON payload as `"grammar"` when 100% hard structural locking is desired.

## Optimized System Prompts

Use the concise prompts in `configs/prompts/`:
- `mail_summary.system.txt` (replaces verbose duplicated prompt + Reasoning Rule 4)
- `mail_ask_more.system.txt` (removes Reasoning Rule 5)
- `news_summary.system.txt` (eliminates 100% duplication with user prompt)
- `news_batch.system.txt` (fixes direct contradiction between single-article prompt and batch `=== ARTICLE {N} ===` markers!)
- `news_ask_more.system.txt` (removes Reasoning Rule 5)

## Hardware Fallback Guarantee

- Compiled with `-DGGML_NATIVE=OFF -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_AVX512=OFF`.
- `vulkan-1.dll` is linked with `/DELAYLOAD:vulkan-1.dll` and guarded by `LoadLibraryA("vulkan-1.dll")` inside `ggml_backend_vk_reg()`.
- If a user runs on a machine without Vulkan drivers (old VM, headless server, stripped driver), `llama-server.exe` does **not** crash on startup — it skips GPU registration and runs cleanly on AVX2 CPU.
