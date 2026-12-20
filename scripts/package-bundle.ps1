#Requires -Version 5.1
<#
.SYNOPSIS
    Assembles a drop-in blackbox release folder (dist/summarization-engine/) containing
    the stripped llama-server binary, pinned model.gguf, bundle.json, LICENSE, and SHA256SUMS.txt.
#>
param(
    [string]$EngineDir = "build/release",
    [string]$ModelPath = "",
    [string]$ModelId = "kerkenez-sum-qwen3-1.7b",
    [string]$Quant = "IQ4_XS",
    [string]$EngineVersion = "1.0.0",
    [int]$DefaultPort = 18787,
    [string]$UpstreamTag = "",
    [string]$OutDir = "dist/summarization-engine"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path $PSScriptRoot -Parent

$engineFull = if ([System.IO.Path]::IsPathRooted($EngineDir)) { $EngineDir } else { Join-Path $RepoRoot $EngineDir }
$outFull = if ([System.IO.Path]::IsPathRooted($OutDir)) { $OutDir } else { Join-Path $RepoRoot $OutDir }

$exeSrc = Join-Path $engineFull "llama-server.exe"
if (-not (Test-Path $exeSrc)) { throw "Built engine not found: $exeSrc" }

if (Test-Path $outFull) { Remove-Item -Recurse -Force $outFull }
New-Item -ItemType Directory -Force -Path $outFull | Out-Null

# Copy engine binary (+ any companion DLLs if dynamic build)
Copy-Item $exeSrc -Destination $outFull
Get-ChildItem $engineFull -Filter "*.dll" -ErrorAction SilentlyContinue | Copy-Item -Destination $outFull

# Copy legal notices, licenses & run helper
$legalFiles = @(
    @{ Src = "LICENSE";                 Dst = "LICENSE" },
    @{ Src = "NOTICE";                  Dst = "NOTICE" },
    @{ Src = "LICENSES/Apache-2.0.txt"; Dst = "LICENSE-APACHE-2.0.txt" },
    @{ Src = "THIRD_PARTY_NOTICES.md";  Dst = "THIRD_PARTY_NOTICES.md" },
    @{ Src = "engine/LICENSE";          Dst = "LICENSE.llama.cpp" }
)
foreach ($lf in $legalFiles) {
    $srcPath = Join-Path $RepoRoot $lf.Src
    if (-not (Test-Path $srcPath)) { throw "Required legal file missing: $srcPath" }
    Copy-Item $srcPath -Destination (Join-Path $outFull $lf.Dst)
}
Copy-Item (Join-Path $PSScriptRoot "run-blackbox.ps1") -Destination $outFull

# Read upstream tag if omitted
if (-not $UpstreamTag) {
    $verFile = Join-Path $RepoRoot "engine/UPSTREAM_VERSION.txt"
    if (Test-Path $verFile) {
        $line = Get-Content $verFile | Where-Object { $_ -match "^tag=" } | Select-Object -First 1
        if ($line) { $UpstreamTag = ($line -replace "^tag=", "").Trim() }
    }
}

$exeHash = (Get-FileHash (Join-Path $outFull "llama-server.exe") -Algorithm SHA256).Hash.ToLowerInvariant()
$exeSizeMb = [math]::Round(((Get-Item (Join-Path $outFull "llama-server.exe")).Length / 1MB), 2)

$modelFileName = "model.gguf"
$modelHash = $null
$modelSizeMb = $null
if ($ModelPath) {
    $modelFull = if ([System.IO.Path]::IsPathRooted($ModelPath)) { $ModelPath } else { Join-Path $RepoRoot $ModelPath }
    if (-not (Test-Path $modelFull)) { throw "Model file not found: $modelFull" }
    Copy-Item $modelFull -Destination (Join-Path $outFull $modelFileName)
    $modelHash = (Get-FileHash (Join-Path $outFull $modelFileName) -Algorithm SHA256).Hash.ToLowerInvariant()
    $modelSizeMb = [math]::Round(((Get-Item (Join-Path $outFull $modelFileName)).Length / 1MB), 2)
}

$bundle = [ordered]@{
    schema_version        = 1
    repo                  = "KerkenezDev/summarization-engine"
    engine_version        = $EngineVersion
    upstream_llama_cpp_tag = $UpstreamTag
    binary                = "llama-server.exe"
    binary_sha256         = $exeHash
    binary_size_mb        = $exeSizeMb
    model                 = $modelFileName
    model_id              = $ModelId
    quant                 = $Quant
    model_sha256          = $modelHash
    model_size_mb         = $modelSizeMb
    health_endpoint       = "/health"
    chat_endpoint         = "/v1/chat/completions"
    default_host             = "127.0.0.1"
    default_port             = $DefaultPort
    install_dir_localappdata = "Programs\Kerkenez\SummarizationEngine"
    licenses = [ordered]@{
        code        = "MIT"
        runtime     = "MIT"
        model       = "Apache-2.0"
        notice_file = "NOTICE"
    }
    default_args             = @("-m", "{model}", "--host", "{host}", "--port", "{port}", "-ngl", "99", "-c", "8192", "--parallel", "1", "--flash-attn", "on", "--cache-type-k", "q8_0", "--cache-type-v", "q8_0", "--reasoning", "off", "--no-webui", "-lv", "0")
    cpu_fallback_args        = @("-m", "{model}", "--host", "{host}", "--port", "{port}", "-ngl", "0", "-c", "8192", "--parallel", "1", "--flash-attn", "on", "--cache-type-k", "q8_0", "--cache-type-v", "q8_0", "--reasoning", "off", "--no-webui", "-lv", "0")
    hardware_requirements = [ordered]@{
        cpu_isa     = "AVX2"
        gpu_api     = "Vulkan 1.2+ (optional; automatic AVX2 CPU fallback)"
        min_ram_mb  = 3072
        min_vram_mb = 1800
    }
    capabilities = @("mail_summary", "news_summary", "news_batch", "ask_more_mail", "ask_more_news")
    recommended_max_chars = [ordered]@{
        mail = 12000
        news = 14000
    }
    recommended_sampling = [ordered]@{
        mail_summary  = @{ temperature = 0.2; max_tokens = 256 }
        news_summary  = @{ temperature = 0.2; max_tokens = 320 }
        news_batch    = @{ temperature = 0.2; max_tokens = 768 }
        ask_more      = @{ temperature = 0.0; max_tokens = 1024 }
    }
}

$bundle | ConvertTo-Json -Depth 6 | Set-Content -Path (Join-Path $outFull "bundle.json") -Encoding UTF8

# Write SHA256SUMS.txt
$sums = Get-ChildItem $outFull -File | Where-Object { $_.Name -ne "SHA256SUMS.txt" } | Sort-Object Name | ForEach-Object {
    $h = (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    "$h  $($_.Name)"
}
$sums | Set-Content -Path (Join-Path $outFull "SHA256SUMS.txt") -Encoding UTF8

Write-Host "[package] Assembled drop-in blackbox bundle at $outFull"
Get-ChildItem $outFull -File | Select-Object Name, @{N='MB';E={[math]::Round($_.Length/1MB,2)}} | Format-Table -AutoSize
