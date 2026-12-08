# Konstitutsiya AI v3 — Zaryadlash Qurilmasi (AC) Ulanganda QLoRA SFT v3 Trening va Eksport Skripti
param([switch]$SkipBatteryCheck = $false)

$ErrorActionPreference = "Stop"
$Root = "d:\model10101"
Set-Location $Root
$env:PYTHONPATH = "$Root\backend"
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"

$bat = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue
if (-not $SkipBatteryCheck -and $bat -and $bat.BatteryStatus -eq 1 -and $bat.EstimatedChargeRemaining -lt 40) {
    throw "Noutbuk quvvatga ulanmagan ($($bat.EstimatedChargeRemaining)%). Avval AC adapterga ulang yoki -SkipBatteryCheck bering."
}

Write-Host "[1/4] GPU VRAMni bo'shatish (Ollama modellarni to'xtatish)..." -ForegroundColor Cyan
$prevEAP = $ErrorActionPreference
$ErrorActionPreference = "Continue"
ollama stop konstitutsiya-uz-ft:2b-q6 2>$null | Out-Null
ollama stop konstitutsiya-uz-ft:4b 2>$null | Out-Null
$ErrorActionPreference = $prevEAP

Write-Host "[2/4] Continual Anti-Overfit QLoRA SFT v3 treningi (~2,393 misol)..." -ForegroundColor Green
& "$Root\.venv\Scripts\python.exe" "$Root\backend\scripts\train_qlora_qwen35_2b.py" `
    --base-model "$Root\models\merged\konstitutsiya-qwen35-2b-ft" `
    --data-prefix sft_v3 `
    --out-dir "$Root\models\qwen35_2b_lora_v3" `
    --max-steps 130 `
    --eval-steps 26 `
    --grad-accum 8 `
    --lr 9.5e-5
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[3/4] GGUF Q6_K eksport va Ollama (konstitutsiya-uz-ft:2b-v3-q6)..." -ForegroundColor Green
& "$Root\.venv\Scripts\python.exe" "$Root\backend\scripts\export_qwen35_to_ollama.py" `
    --q6 --force `
    --base-model "$Root\models\merged\konstitutsiya-qwen35-2b-ft" `
    --lora-dir "$Root\models\qwen35_2b_lora_v3" `
    --merged-dir "$Root\models\merged\konstitutsiya-qwen35-2b-v3" `
    --gguf-stem "konstitutsiya-qwen35-2b-v3" `
    --model-tag "konstitutsiya-uz-ft:2b-v3-q6" `
    --modelfile "$Root\Modelfile.2b.v3.q6"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[4/4] Etalon-40 va V3 76-savollik murakkab benchmarklar..." -ForegroundColor Yellow
& "$Root\.venv\Scripts\python.exe" "$Root\backend\scripts\cli_benchmark.py" --model konstitutsiya-uz-ft:2b-v3-q6 --limit 40 --offline-strict
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& "$Root\.venv\Scripts\python.exe" "$Root\backend\scripts\eval_competition_v3.py" --model konstitutsiya-uz-ft:2b-v3-q6 --offline-strict --out eval_v3_post_sft3_2b.json
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
