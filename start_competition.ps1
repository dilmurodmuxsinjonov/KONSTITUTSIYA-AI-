# Konstitutsiya AI Challenge — Musobaqa Kuni Ishga Tushirish Skripti
param(
    [switch]$OfflineLock = $true,
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$Root = "d:\model10101"
Set-Location $Root

Write-Host "=== KONSTITUTSIYA AI CHALLENGE — LOKAL AGENT ===" -ForegroundColor Green

# 1. Start local Ollama daemon if not already running
$ollamaExe = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
if (-not (Test-Path $ollamaExe)) {
    $ollamaExe = (Get-Command ollama -ErrorAction SilentlyContinue).Source
}
if (-not $ollamaExe) {
    throw "Ollama topilmadi! Avval Ollama o'rnatilganligiga ishonch hosil qiling."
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

# 3. Launch FastAPI backend + Offline UI
Write-Host "[3/3] Agent serveri http://127.0.0.1:$Port manzilida ishga tushirilmoqda..." -ForegroundColor Cyan
Start-Job -ScriptBlock {
    Start-Sleep -Seconds 5
    Start-Process "http://127.0.0.1:$using:Port"
} | Out-Null

$env:PYTHONPATH = "$Root\backend"
& "$Root\.venv\Scripts\uvicorn.exe" app.main:app --host 127.0.0.1 --port $Port --app-dir "$Root\backend"
