#Requires -Version 5.1
<#
.SYNOPSIS
    Launches the Kerkenez Summarization Engine drop-in blackbox bundle using bundle.json.
.EXAMPLE
    .\run-blackbox.ps1
    .\run-blackbox.ps1 -BundleDir .\dist\summarization-engine -Port 18787 -CpuOnly
#>
param(
    [string]$BundleDir = "",
    [string]$HostAddr = "",
    [int]$Port = 0,
    [switch]$CpuOnly,
    [int]$TimeoutSeconds = 45
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($BundleDir)) {
    if (Test-Path (Join-Path $PSScriptRoot "bundle.json")) {
        $BundleDir = $PSScriptRoot
    } else {
        $BundleDir = Join-Path (Split-Path $PSScriptRoot -Parent) "dist\summarization-engine"
    }
}

$manifestPath = Join-Path $BundleDir "bundle.json"
if (-not (Test-Path $manifestPath)) {
    throw "bundle.json not found at: $manifestPath"
}

$manifest = Get-Content $manifestPath -Raw | ConvertFrom-Json
$exePath = Join-Path $BundleDir $manifest.binary
$modelPath = Join-Path $BundleDir $manifest.model

if (-not (Test-Path $exePath)) { throw "Engine binary missing: $exePath" }
if (-not (Test-Path $modelPath)) { throw "Model file missing: $modelPath" }

$bindHost = if ($HostAddr) { $HostAddr } else { $manifest.default_host }
$bindPort = if ($Port -gt 0) { $Port } else { [int]$manifest.default_port }
$rawArgs = if ($CpuOnly) { $manifest.cpu_fallback_args } else { $manifest.default_args }

$resolvedArgs = $rawArgs | ForEach-Object {
    $_.Replace("{model}", $modelPath).Replace("{host}", $bindHost).Replace("{port}", "$bindPort")
}

Write-Host "[blackbox] Starting $($manifest.binary) ($($manifest.model_id) / $($manifest.quant)) on http://$bindHost`:$bindPort (CpuOnly=$($CpuOnly.IsPresent))"
$proc = Start-Process -FilePath $exePath -ArgumentList $resolvedArgs -PassThru -WindowStyle Hidden

$healthUrl = "http://$bindHost`:$bindPort$($manifest.health_endpoint)"
$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
while ((Get-Date) -lt $deadline) {
    if ($proc.HasExited) {
        throw "Engine exited early with code $($proc.ExitCode)"
    }
    try {
        $resp = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 2 -ErrorAction Stop
        if ($resp.status -eq "ok") {
            Write-Host "[blackbox] READY (PID=$($proc.Id)) -> http://$bindHost`:$bindPort$($manifest.chat_endpoint)"
            return
        }
    } catch { }
    Start-Sleep -Milliseconds 300
}

try { Stop-Process -Id $proc.Id -Force } catch { }
throw "Timed out waiting for engine health check at $healthUrl"
