#Requires -Version 5.1
<#
.SYNOPSIS
    Benchmarks candidate ggml-org/llama.cpp releases on this machine across:
      - Vulkan dGPU (e.g. RTX 5070 Laptop GPU)
      - Vulkan iGPU (e.g. AMD Radeon 610M)
      - CPU-only AVX2 (-ngl 0 -t 8)
      - Live llama-server cold-start latency + /health readiness
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$ModelPath,
    [string[]]$Tags = @("b9000", "b10000", "b11000", "b12000", "b13548"),
    [int]$Threads = 8,
    [int]$Port = 18080,
    [string]$OutJson = "docs/results/bench_releases.json",
    [switch]$SkipServerEval
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path $PSScriptRoot -Parent
$BenchRoot = Join-Path $RepoRoot ".bench"
New-Item -ItemType Directory -Force -Path $BenchRoot | Out-Null

if (-not (Test-Path $ModelPath)) {
    throw "Model not found: $ModelPath"
}
$ModelFull = (Resolve-Path $ModelPath).Path
$ModelName = Split-Path $ModelFull -Leaf
Write-Host "=== Benchmarking $ModelName across tags: $($Tags -join ', ') ==="

$results = @()

foreach ($tag in $Tags) {
    $tagDir = Join-Path $BenchRoot $tag
    $zipPath = Join-Path $BenchRoot "llama-$tag-bin-win-vulkan-x64.zip"
    if (-not (Test-Path (Join-Path $tagDir "llama-bench.exe"))) {
        New-Item -ItemType Directory -Force -Path $tagDir | Out-Null
        if (-not (Test-Path $zipPath)) {
            $downloaded = $false
            for ($try = 1; $try -le 3; $try++) {
                Write-Host "[$tag] Downloading llama-$tag-bin-win-vulkan-x64.zip (attempt $try/3)..."
                gh release download $tag --repo ggml-org/llama.cpp --pattern "llama-$tag-bin-win-vulkan-x64.zip" --dir $BenchRoot --clobber
                if ($LASTEXITCODE -eq 0 -and (Test-Path $zipPath)) { $downloaded = $true; break }
                Start-Sleep -Seconds 3
            }
            if (-not $downloaded) {
                Write-Warning "[$tag] Failed to download release zip after 3 attempts; skipping."
                continue
            }
        }
        Write-Host "[$tag] Extracting..."
        Expand-Archive -Path $zipPath -DestinationPath $tagDir -Force
    }

    $benchExe = Get-ChildItem $tagDir -Filter "llama-bench.exe" -Recurse | Select-Object -First 1
    $serverExe = Get-ChildItem $tagDir -Filter "llama-server.exe" -Recurse | Select-Object -First 1
    if (-not $benchExe -or -not $serverExe) {
        Write-Warning "[$tag] Missing llama-bench.exe or llama-server.exe; skipping."
        continue
    }

    $totalSizeMb = [math]::Round(((Get-ChildItem $tagDir -File -Recurse | Measure-Object Length -Sum).Sum / 1MB), 2)
    $serverSizeMb = [math]::Round(($serverExe.Length / 1MB), 2)
    Write-Host "`n[$tag] Total unpacked=$totalSizeMb MB | llama-server=$serverSizeMb MB"

    # Discover Vulkan devices
    $devList = & $benchExe.FullName --list-devices 2>&1 | Out-String
    Write-Host "[$tag] Devices:`n$devList"

    $vkDevices = @()
    foreach ($line in ($devList -split "`r?`n")) {
        if ($line -match "^\s*(Vulkan\d+)\s*:\s*(.+)$") {
            $vkDevices += [PSCustomObject]@{ Id = $matches[1].Trim(); Name = $matches[2].Trim() }
        }
    }

    $entry = [ordered]@{
        tag            = $tag
        model          = $ModelName
        unpacked_mb    = $totalSizeMb
        server_exe_mb  = $serverSizeMb
        vulkan_devices = $vkDevices
        benchmarks     = @{}
        server_startup_ms = $null
        server_peak_ram_mb = $null
    }

    # 1. CPU-only AVX2
    Write-Host "[$tag] Running CPU AVX2 (-ngl 0 -t $Threads)..."
    try {
        $cpuOut = & $benchExe.FullName -m $ModelFull -ngl 0 -t $Threads -p 512,2048 -n 128 -r 2 -o json 2>$null | Out-String
        $entry.benchmarks["cpu_avx2"] = ($cpuOut | ConvertFrom-Json)
    } catch {
        Write-Warning "[$tag] CPU bench failed: $_"
        $entry.benchmarks["cpu_avx2"] = @{ error = "$_" }
    }

    # 2. Each Vulkan device
    foreach ($dev in $vkDevices) {
        Write-Host "[$tag] Running Vulkan $($dev.Id) ($($dev.Name))..."
        try {
            $env:GGML_VK_VISIBLE_DEVICES = ($dev.Id -replace "^Vulkan", "")
            $vkOut = & $benchExe.FullName -m $ModelFull -ngl 99 -fa 1 -p 512,2048 -n 128 -r 2 -o json 2>$null | Out-String
            Remove-Item Env:\GGML_VK_VISIBLE_DEVICES -ErrorAction SilentlyContinue
            $entry.benchmarks[$dev.Id] = ($vkOut | ConvertFrom-Json)
        } catch {
            Remove-Item Env:\GGML_VK_VISIBLE_DEVICES -ErrorAction SilentlyContinue
            Write-Warning "[$tag] $($dev.Id) bench failed: $_"
            $entry.benchmarks[$dev.Id] = @{ error = "$_" }
        }
    }

    # 3. Live llama-server cold-start test
    Write-Host "[$tag] Testing live llama-server cold start on port $Port..."
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $proc = $null
    try {
        $srvArgs = @("-m", $ModelFull, "--host", "127.0.0.1", "--port", "$Port", "-ngl", "99", "-c", "8192", "--parallel", "1", "--flash-attn", "on", "--cache-type-k", "q8_0", "--cache-type-v", "q8_0", "--no-webui", "-lv", "0")
        $proc = Start-Process -FilePath $serverExe.FullName -ArgumentList $srvArgs -PassThru -WindowStyle Hidden
        $ready = $false
        $deadline = (Get-Date).AddSeconds(45)
        while ((Get-Date) -lt $deadline) {
            if ($proc.HasExited) { throw "Exited with code $($proc.ExitCode)" }
            try {
                $r = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 2 -ErrorAction Stop
                if ($r.status -eq "ok") { $ready = $true; break }
            } catch { }
            Start-Sleep -Milliseconds 150
        }
        $sw.Stop()
        if ($ready) {
            $entry.server_startup_ms = $sw.ElapsedMilliseconds
            $proc.Refresh()
            $entry.server_peak_ram_mb = [math]::Round(($proc.WorkingSet64 / 1MB), 1)
            Write-Host "[$tag] Server ready in $($sw.ElapsedMilliseconds) ms | RAM=$($entry.server_peak_ram_mb) MB"
            if (-not $SkipServerEval) {
                $evalOut = Join-Path $RepoRoot "docs/results/eval_${tag}.json"
                python (Join-Path $RepoRoot "eval/evaluate.py") --endpoint "http://127.0.0.1:$Port/v1/chat/completions" --label "llama_$tag" --out $evalOut
                if ($LASTEXITCODE -eq 0 -and (Test-Path $evalOut)) {
                    $ev = Get-Content $evalOut -Raw | ConvertFrom-Json
                    $entry.eval_metrics = $ev.metrics
                }
            }
        } else {
            $entry.server_error = "Timed out waiting for /health"
        }
    } catch {
        $entry.server_error = "$_"
        Write-Warning "[$tag] Server test failed: $_"
    } finally {
        if ($proc -and -not $proc.HasExited) {
            Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
            Start-Sleep -Milliseconds 400
        }
    }

    $results += $entry
}

$outFull = Join-Path $RepoRoot $OutJson
New-Item -ItemType Directory -Force -Path (Split-Path $outFull -Parent) | Out-Null
$results | ConvertTo-Json -Depth 10 | Set-Content -Path $outFull -Encoding UTF8
Write-Host "`n=== Saved benchmark report to $outFull ==="
