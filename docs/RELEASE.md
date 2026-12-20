# Release Runbook (`KerkenezDev/summarization-engine`)

Releases are built and published **exclusively via GitHub Actions** ([`.github/workflows/build-and-release.yml`](../.github/workflows/build-and-release.yml)) — never upload local build binaries to GitHub Releases.

## Single Shipped Model Policy

Only the winning **`IQ4_XS`** model is shipped in release bundles:

- **File:** `kerkenez-sum-qwen3-1.7b-IQ4_XS.gguf` (packaged inside the bundle as `model.gguf`)
- **Size:** `963.58 MB` (`1,010,389,184` bytes)
- **SHA-256:** `f17306dc32773c417160c6fce92a1c86a6bff602c800b50798980e6cadc31f41`
- **License:** Apache License 2.0 (derivative of `Qwen/Qwen3-1.7B`)

`Q4_K_M` and other local experiments are intentionally excluded from user releases.

## 1. Push Repository to GitHub

```powershell
git remote add origin https://github.com/KerkenezDev/summarization-engine.git
git push -u origin main
```

## 2. Host `model.gguf` & Configure Repository Variables

The `IQ4_XS` GGUF (`963.58 MB`) is gitignored and fetched by CI during release packaging with strict SHA-256 verification.

1. Upload `models/kerkenez-sum-qwen3-1.7b-IQ4_XS.gguf` to your immutable artifact host (e.g. Cloudflare R2 bucket, Hugging Face model repo, or a dedicated GitHub Release asset URL — must be direct HTTPS downloadable without interactive auth).
2. In **GitHub Repo → Settings → Secrets and variables → Actions → Variables**, set:
   - `MODEL_GGUF_URL` = `<direct HTTPS URL to kerkenez-sum-qwen3-1.7b-IQ4_XS.gguf>`
   - `MODEL_GGUF_SHA256` = `f17306dc32773c417160c6fce92a1c86a6bff602c800b50798980e6cadc31f41`
   - *(Optional)* `MODEL_ID` = `kerkenez-sum-qwen3-1.7b` (already the workflow default)
   - *(Optional)* `MODEL_QUANT` = `IQ4_XS` (already the workflow default)

Alternatively, pass `model_url` and `model_sha256` manually when triggering `workflow_dispatch`.

## 3. Tag & Publish Release (`v1.0.0`)

```powershell
git tag -a v1.0.0 -m "Kerkenez Summarization Engine v1.0.0 (b10000 AVX2+Vulkan + Qwen3-1.7B IQ4_XS)"
git push origin v1.0.0
```

Wait for the GitHub Actions workflow to complete (`gh run watch`), then verify the published release assets:

```powershell
gh release view v1.0.0 --repo KerkenezDev/summarization-engine
```

Expected assets attached to `v1.0.0`:
- `kerkenez-summarization-engine-win-x64.zip` (engine + `model.gguf` + `bundle.json` + legal notices + `SHA256SUMS.txt`)
- `kerkenez-summarization-engine-win-x64.zip.sha256` (verified by KerkenezMail & KerkenezNews before extraction)
- `bundle.json`
- `SHA256SUMS.txt`
- `kerkenez-summarization-engine-linux-x64.tar.gz` (Linux AVX2+Vulkan runtime + legal notices + `SHA256SUMS.txt`)
- `kerkenez-summarization-engine-linux-x64.tar.gz.sha256`

## 4. Pre-Tag Legal & Integrity Checklist

- [ ] `LICENSE` present (MIT, `Copyright (c) 2026 Ahmet İsmail Eraslan`)
- [ ] `LICENSES/Apache-2.0.txt` present (verbatim Apache License 2.0)
- [ ] `NOTICE` present (Qwen3-1.7B Apache 2.0 attribution + modifications + `llama.cpp` MIT notice)
- [ ] `THIRD_PARTY_NOTICES.md` present (all vendored libs, teacher model, public datasets)
- [ ] `configs/bundle.json` matches `default_port: 18787`, `quant: "IQ4_XS"`, and `model_sha256`
- [ ] No `.gguf`, `.exe`, `build/`, `dist/`, `.bench/`, or private data tracked in git
- [ ] Release zip size is under GitHub Releases' 2 GiB single-asset limit (~1.02 GB expected)
