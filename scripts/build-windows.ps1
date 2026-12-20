#Requires -Version 5.1
<#
.SYNOPSIS
    Builds the stripped, portable AVX2 + Vulkan Kerkenez Summarization Engine (llama-server.exe)
    on Windows using MSVC 2022, Ninja, and the Vulkan SDK.
#>
param(
    [string]$BuildDir = "build/win-x64",
    [string]$OutDir = "build/release",
    [switch]$BuildBench,
    [switch]$Clean
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path $PSScriptRoot -Parent
$EngineSrc = Join-Path $RepoRoot "engine"
$BuildFull = if ([System.IO.Path]::IsPathRooted($BuildDir)) { $BuildDir } else { Join-Path $RepoRoot $BuildDir }
$OutFull = if ([System.IO.Path]::IsPathRooted($OutDir)) { $OutDir } else { Join-Path $RepoRoot $OutDir }

# 1. Locate Vulkan SDK
$vkSdk = $env:VULKAN_SDK
if (-not $vkSdk -or -not (Test-Path (Join-Path $vkSdk "Bin\glslc.exe"))) {
    $vkRoot = "C:\VulkanSDK"
    if (Test-Path $vkRoot) {
        $latest = Get-ChildItem $vkRoot -Directory | Sort-Object Name -Descending | Select-Object -First 1
        if ($latest -and (Test-Path (Join-Path $latest.FullName "Bin\glslc.exe"))) {
            $vkSdk = $latest.FullName
        }
    }
}
if (-not $vkSdk -or -not (Test-Path (Join-Path $vkSdk "Bin\glslc.exe"))) {
    throw "Vulkan SDK not found! Install KhronosGroup.VulkanSDK (e.g. winget install KhronosGroup.VulkanSDK)."
}
Write-Host "[build] Using Vulkan SDK: $vkSdk"

# 2. Locate Visual Studio vcvars64.bat (vswhere first, then common VS 2022 paths)
$vcvars = $null
$vswhere = "C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe"
if (Test-Path $vswhere) {
    $vsInstall = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath | Select-Object -First 1
    if ($vsInstall) {
        $candidate = Join-Path $vsInstall "VC\Auxiliary\Build\vcvars64.bat"
        if (Test-Path $candidate) { $vcvars = $candidate }
    }
}
if (-not $vcvars) {
    $vcvarsCandidates = @(
        "C:\Program Files\Microsoft Visual Studio\2022\Enterprise\VC\Auxiliary\Build\vcvars64.bat",
        "C:\Program Files\Microsoft Visual Studio\2022\Professional\VC\Auxiliary\Build\vcvars64.bat",
        "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat",
        "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
    )
    $vcvars = $vcvarsCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $vcvars) {
    throw "Visual Studio vcvars64.bat not found! Install Visual Studio Build Tools with C++ workload."
}
Write-Host "[build] Using MSVC env: $vcvars"

if ($Clean -and (Test-Path $BuildFull)) {
    Remove-Item -Recurse -Force $BuildFull
}

$benchOpt = if ($BuildBench) { "ON" } else { "OFF" }
$targets = if ($BuildBench) { "llama-server llama-bench" } else { "llama-server" }

# Also check Ninja path (WinGet WinLibs / VS bundled)
$ninjaOpt = ""
if (Get-Command ninja -ErrorAction SilentlyContinue) {
    $ninjaOpt = "-G Ninja"
}

$cmakeLine = (
    "cmake -S `"$EngineSrc`" -B `"$BuildFull`" $ninjaOpt " +
    "-DCMAKE_BUILD_TYPE=Release " +
    "-DBUILD_SHARED_LIBS=OFF " +
    "-DGGML_NATIVE=OFF " +
    "-DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_AVX512=OFF " +
    "-DGGML_VULKAN=ON " +
    "-DGGML_OPENMP=ON " +
    "-DGGML_BACKEND_DL=OFF " +
    "-DLLAMA_BUILD_TESTS=OFF " +
    "-DLLAMA_BUILD_EXAMPLES=OFF " +
    "-DLLAMA_BUILD_TOOLS=ON " +
    "-DLLAMA_BUILD_SERVER=ON " +
    "-DLLAMA_BUILD_APP=OFF " +
    "-DLLAMA_BUILD_UI=OFF " +
    "-DLLAMA_USE_PREBUILT_UI=OFF " +
    "-DLLAMA_OPENSSL=OFF " +
    "-DLLAMA_TOOLS_INSTALL=OFF " +
    "-DLLAMA_TESTS_INSTALL=OFF " +
    "-DKERKENEZ_BUILD_BENCH=$benchOpt " +
    "-DCMAKE_EXE_LINKER_FLAGS=`"/DELAYLOAD:vulkan-1.dll delayimp.lib`""
)

$cmdLines = @(
    "@echo off",
    "set VULKAN_SDK=$vkSdk",
    "set PATH=$vkSdk\Bin;%PATH%",
    "call `"$vcvars`" >nul",
    "if errorlevel 1 exit /b %errorlevel%",
    $cmakeLine,
    "if errorlevel 1 exit /b %errorlevel%",
    "cmake --build `"$BuildFull`" --config Release --target $targets",
    "if errorlevel 1 exit /b %errorlevel%"
)

$tmpBat = Join-Path $env:TEMP "kerkenez_build_engine.bat"
$cmdLines -join "`r`n" | Set-Content -Path $tmpBat -Encoding ASCII
try {
    & cmd.exe /c "`"$tmpBat`""
    if ($LASTEXITCODE -ne 0) {
        throw "Engine build failed with exit code $LASTEXITCODE"
    }
} finally {
    Remove-Item $tmpBat -Force -ErrorAction SilentlyContinue
}

# Collect output
New-Item -ItemType Directory -Force -Path $OutFull | Out-Null
$builtExe = Get-ChildItem $BuildFull -Filter "llama-server.exe" -Recurse | Select-Object -First 1
if (-not $builtExe) { throw "llama-server.exe not found under $BuildFull" }
Copy-Item $builtExe.FullName -Destination (Join-Path $OutFull "llama-server.exe") -Force

if ($BuildBench) {
    $builtBench = Get-ChildItem $BuildFull -Filter "llama-bench.exe" -Recurse | Select-Object -First 1
    if ($builtBench) { Copy-Item $builtBench.FullName -Destination (Join-Path $OutFull "llama-bench.exe") -Force }
}

$exeOut = Join-Path $OutFull "llama-server.exe"
$mb = [math]::Round(((Get-Item $exeOut).Length / 1MB), 2)
Write-Host "`n[build] SUCCESS -> $exeOut ($mb MB)"

# Audit DLL dependencies via dumpbin
$dumpCmd = "@echo off`r`ncall `"$vcvars`" >nul`r`ndumpbin /dependents `"$exeOut`""
$tmpDump = Join-Path $env:TEMP "kerkenez_dumpbin.bat"
$dumpCmd | Set-Content -Path $tmpDump -Encoding ASCII
try {
    Write-Host "`n[build] DLL dependencies (dumpbin /dependents):"
    & cmd.exe /c "`"$tmpDump`""
} finally {
    Remove-Item $tmpDump -Force -ErrorAction SilentlyContinue
}
