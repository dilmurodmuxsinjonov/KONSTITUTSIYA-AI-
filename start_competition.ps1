# Konstitutsiya AI Challenge — Musobaqa Kuni Ishga Tushirish Skripti (Lokal va Portable USB)
param(
    [switch]$OfflineLock = $true,
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$Root = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
Set-Location $Root

Write-Host "=== KONSTITUTSIYA AI CHALLENGE — LOKAL AGENT ===" -ForegroundColor Green

# 1. Resolve portable USB or system Ollama runtime + models directory
$portableModelsDir = Join-Path $Root "runtime\ollama_models"
if (Test-Path $portableModelsDir) {
    $env:OLLAMA_MODELS = $portableModelsDir
}

$ollamaExe = Join-Path $Root "runtime\ollama\ollama.exe"
if (-not (Test-Path $ollamaExe)) {
    $ollamaExe = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
}
if (-not (Test-Path $ollamaExe)) {
    $cmd = Get-Command ollama -ErrorAction SilentlyContinue
    if ($cmd) { $ollamaExe = $cmd.Source }
}
if (-not $ollamaExe -or -not (Test-Path $ollamaExe)) {
    throw "Ollama topilmadi! Avval Ollama o'rnatilganligiga yoki runtime\ollama mavjudligiga ishonch hosil qiling."
}

$ollamaRunning = Get-Process -Name "ollama" -ErrorAction SilentlyContinue
if (-not $ollamaRunning) {
    Write-Host "[1/3] Lokal Ollama serveri ishga tushirilmoqda..." -ForegroundColor Cyan
    Start-Process -FilePath $ollamaExe -ArgumentList "serve" -WindowStyle Hidden
    Start-Sleep -Seconds 3
}

# 2. Set strict offline environment flags
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
if ($OfflineLock) {
    $env:COMPETITION_MODE = "true"
    Write-Host "[2/3] Qat'iy Oflayn Xavfsizlik Qulfi (Air-Gap) YOQILDI." -ForegroundColor Yellow
} else {
    $env:COMPETITION_MODE = "false"
}

# 3. Resolve portable USB Python or local .venv and launch FastAPI + Offline UI
$portablePyDir = Join-Path $Root "runtime\python"
$pythonExe = Join-Path $portablePyDir "python.exe"
if (Test-Path $pythonExe) {
    $env:PYTHONHOME = $portablePyDir
    $env:PATH = "$portablePyDir;$portablePyDir\Scripts;$env:PATH"
} elseif (Test-Path "$Root\.venv\Scripts\python.exe") {
    $pythonExe = "$Root\.venv\Scripts\python.exe"
} else {
    $pythonExe = "python"
}

Write-Host "[3/3] Agent serveri http://127.0.0.1:$Port manzilida ishga tushirilmoqda..." -ForegroundColor Cyan
$env:PYTHONPATH = "$Root\backend"
$dbPath = Join-Path $Root "data\db\konstitutsiya_2026.db"
if (-not (Test-Path $dbPath)) {
    Write-Host "[KB] Vektor baza topilmadi — lokal manbalardan qurilmoqda (build_kb.py)..." -ForegroundColor Yellow
    & $pythonExe "$Root\backend\scripts\build_kb.py"
}
Start-Job -ScriptBlock {
    Start-Sleep -Seconds 5
    Start-Process "http://127.0.0.1:$using:Port"
} | Out-Null

& $pythonExe -m uvicorn app.main:app --host 127.0.0.1 --port $Port --app-dir "$Root\backend"
