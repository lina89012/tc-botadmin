Set-Location $PSScriptRoot

Write-Host "==================================================" -ForegroundColor Cyan
Write-Host " Obuchenie ML-modeli klassifikatora zayavok" -ForegroundColor Cyan
Write-Host "==================================================" -ForegroundColor Cyan

# Find Python
$python = $null
if (Test-Path ".venv\Scripts\python.exe") {
    $python = ".venv\Scripts\python.exe"
    Write-Host "[OK] Python: .venv" -ForegroundColor Green
} elseif (Test-Path "env\Scripts\python.exe") {
    $python = "env\Scripts\python.exe"
    Write-Host "[OK] Python: env" -ForegroundColor Green
} else {
    $python = "python"
    Write-Host "[OK] Python: system" -ForegroundColor Yellow
}

& $python --version

# Install scikit-learn
Write-Host "`n[1/3] Installing scikit-learn and joblib..." -ForegroundColor Yellow
& $python -m pip install "scikit-learn>=1.4.0" "joblib>=1.3.0" --quiet
if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERROR] pip install failed" -ForegroundColor Red
    Read-Host "Press Enter to exit"
    exit 1
}
Write-Host "[OK] Dependencies installed" -ForegroundColor Green

# Create ml_data dir
Write-Host "`n[2/3] Preparing ml_data directory..." -ForegroundColor Yellow
New-Item -ItemType Directory -Force -Path "ml_data" | Out-Null
Write-Host "[OK] Directory ready" -ForegroundColor Green

# Run training
Write-Host "`n[3/3] Running training..." -ForegroundColor Yellow
Write-Host "==================================================" -ForegroundColor Cyan

& $python -m app.ml.train

if ($LASTEXITCODE -eq 0) {
    Write-Host "`n==================================================" -ForegroundColor Green
    Write-Host " Done! Model saved to ml_data\model.joblib" -ForegroundColor Green
    Write-Host "==================================================" -ForegroundColor Green
} else {
    Write-Host "`n[ERROR] Training failed with code $LASTEXITCODE" -ForegroundColor Red
}

Read-Host "`nPress Enter to exit"
