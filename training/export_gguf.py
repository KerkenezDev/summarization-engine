#!/usr/bin/env python3
"""Convert merged HF BF16/FP16 model -> F16 GGUF -> imatrix -> Q4_K_M / IQ4_XS / Q5_K_M.

Uses prebuilt ggml-org/llama.cpp b10000 Linux x64 binaries (3s download vs long compile),
with automatic fallback to a minimal CPU-only CMake build if needed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import tarfile
import urllib.request
from pathlib import Path

PREBUILT_URL = "https://github.com/ggml-org/llama.cpp/releases/download/b10000/llama-b10000-bin-ubuntu-x64.tar.gz"


def run(cmd: list[str], cwd: str | None = None, env: dict[str, str] | None = None) -> None:
    print(f"$ {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, check=True, cwd=cwd, env=env)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_converter(repo_dir: Path) -> Path:
    converter = repo_dir / "convert_hf_to_gguf.py"
    if not converter.exists():
        run(["git", "clone", "--depth", "1", "--branch", "b10000", "https://github.com/ggml-org/llama.cpp.git", str(repo_dir)])
    return converter


def find_bin(root: Path, name: str) -> Path | None:
    matches = list(root.rglob(name))
    for m in matches:
        if m.is_file():
            return m
    return None


def ensure_binaries(repo_dir: Path, bin_dir: Path) -> tuple[Path, Path, dict[str, str]]:
    env = os.environ.copy()
    quant = find_bin(bin_dir, "llama-quantize")
    imatrix = find_bin(bin_dir, "llama-imatrix")

    if not (quant and imatrix):
        bin_dir.mkdir(parents=True, exist_ok=True)
        tar_path = bin_dir / "llama-b10000-bin-ubuntu-x64.tar.gz"
        try:
            print(f"[export] Downloading prebuilt {PREBUILT_URL}...", flush=True)
            urllib.request.urlretrieve(PREBUILT_URL, str(tar_path))
            with tarfile.open(tar_path, "r:gz") as tf:
                tf.extractall(bin_dir)
            quant = find_bin(bin_dir, "llama-quantize")
            imatrix = find_bin(bin_dir, "llama-imatrix")
            if quant and imatrix:
                quant.chmod(0o755)
                imatrix.chmod(0o755)
                lib_dir = str(quant.parent)
                env["LD_LIBRARY_PATH"] = f"{lib_dir}:{env.get('LD_LIBRARY_PATH', '')}".rstrip(":")
                # Smoke test glibc compatibility
                subprocess.run([str(quant), "--version"], check=True, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                print(f"[export] Prebuilt b10000 binaries ready in {lib_dir}", flush=True)
                return quant, imatrix, env
        except Exception as exc:
            print(f"[export] Prebuilt binary unavailable/incompatible ({exc}); falling back to CPU CMake build...", flush=True)

    # Fallback: minimal CPU-only build (fast, no nvcc)
    build_dir = repo_dir / "build-cpu"
    quant = find_bin(build_dir, "llama-quantize")
    imatrix = find_bin(build_dir, "llama-imatrix")
    if not (quant and imatrix):
        run([
            "cmake", "-S", str(repo_dir), "-B", str(build_dir),
            "-DCMAKE_BUILD_TYPE=Release",
            "-DGGML_CUDA=OFF",
            "-DLLAMA_BUILD_TESTS=OFF",
            "-DLLAMA_BUILD_EXAMPLES=OFF",
            "-DLLAMA_BUILD_SERVER=OFF",
            "-DLLAMA_BUILD_APP=OFF",
            "-DLLAMA_OPENSSL=OFF",
        ])
        run([
            "cmake", "--build", str(build_dir), "--config", "Release",
            "--target", "llama-quantize", "llama-imatrix", "-j", "2",
        ])
        quant = find_bin(build_dir, "llama-quantize")
        imatrix = find_bin(build_dir, "llama-imatrix")
    if not (quant and imatrix):
        raise RuntimeError("Failed to locate llama-quantize / llama-imatrix")
    lib_dir = str(quant.parent)
    env["LD_LIBRARY_PATH"] = f"{lib_dir}:{env.get('LD_LIBRARY_PATH', '')}".rstrip(":")
    return quant, imatrix, env


def build_calibration_text(val_file: Path, out_txt: Path, max_samples: int = 160) -> None:
    rows = [json.loads(l) for l in val_file.read_text(encoding="utf-8").splitlines() if l.strip()]
    chunks = []
    for r in rows[:max_samples]:
        parts = [f"[{m['role'].upper()}]\n{m['content']}" for m in r["messages"]]
        chunks.append("\n\n".join(parts))
    out_txt.write_text("\n\n---\n\n".join(chunks), encoding="utf-8")
    print(f"[export] Calibration text: {len(chunks)} samples -> {out_txt} ({out_txt.stat().st_size // 1024} KB)", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--merged-dir", required=True)
    ap.add_argument("--name", required=True, help="Output base name, e.g. kerkenez-sum-qwen3-1.7b")
    ap.add_argument("--val-file", default="/content/data/val.jsonl")
    ap.add_argument("--out-dir", default="/content/exports")
    ap.add_argument("--quants", nargs="+", default=["Q4_K_M", "IQ4_XS", "Q5_K_M"])
    ap.add_argument("--llama-dir", default="/content/llama.cpp")
    ap.add_argument("--bin-dir", default="/content/llama-bin")
    args = ap.parse_args()

    llama_dir = Path(args.llama_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    converter = ensure_converter(llama_dir)
    quant_bin, imatrix_bin, env = ensure_binaries(llama_dir, Path(args.bin_dir))

    f16_gguf = out_dir / f"{args.name}-f16.gguf"
    if not f16_gguf.exists():
        run([
            "python3", str(converter),
            args.merged_dir, "--outtype", "f16", "--outfile", str(f16_gguf),
        ])

    calib_txt = out_dir / "calibration_kerkenez.txt"
    if not calib_txt.exists():
        build_calibration_text(Path(args.val_file), calib_txt, max_samples=160)

    imatrix_dat = out_dir / f"{args.name}.imatrix.dat"
    if not imatrix_dat.exists():
        run([
            str(imatrix_bin),
            "-m", str(f16_gguf),
            "-f", str(calib_txt),
            "-ngl", "0",
            "-c", "512",
            "--chunks", "24",
            "-o", str(imatrix_dat),
        ], env=env)

    manifest = []
    for q in args.quants:
        q_out = out_dir / f"{args.name}-{q}.gguf"
        if not q_out.exists():
            run([
                str(quant_bin),
                "--imatrix", str(imatrix_dat),
                str(f16_gguf),
                str(q_out),
                q,
            ], env=env)
        size_mb = round(q_out.stat().st_size / (1024 * 1024), 2)
        digest = sha256_file(q_out)
        manifest.append({"file": q_out.name, "quant": q, "size_mb": size_mb, "sha256": digest})
        print(f"  -> {q_out.name}: {size_mb} MB | sha256={digest}", flush=True)

    if f16_gguf.exists() and manifest:
        f16_gguf.unlink()

    (out_dir / f"{args.name}.manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[export] Wrote manifest to {out_dir / f'{args.name}.manifest.json'}", flush=True)


if __name__ == "__main__":
    main()
