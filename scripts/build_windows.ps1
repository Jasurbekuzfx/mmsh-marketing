# Windows Build & Installer Script for FREIGHT INTELLIGENCE PRO
param(
    [string]$Version = "0.1.0",
    [string]$Publisher = "Freight Intelligence",
    [switch]$OneFile
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path ".venv_win")) {
    python -m venv .venv_win
}

& ".\.venv_win\Scripts\Activate.ps1"
python -m pip install --upgrade pip
pip install -r requirements.txt

Write-Host "Running automated test suite..."
python -m pytest -v

Write-Host "Building one-folder PyInstaller distribution..."
pyinstaller --clean --noconfirm FreightIntelligencePro.spec

if ($OneFile) {
    Write-Host "Building optional one-file portable executable..."
    pyinstaller --clean --noconfirm FreightIntelligencePro_OneFile.spec
}

$iscc = Get-Command iscc -ErrorAction SilentlyContinue
if (-not $iscc) {
    $defaultIscc = "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    if (Test-Path $defaultIscc) {
        $iscc = $defaultIscc
    }
}

if ($iscc) {
    Write-Host "Building Inno Setup installer..."
    & $iscc "/DMyAppVersion=$Version" "/DMyAppPublisher=$Publisher" "installer\FreightIntelligencePro.iss"
} else {
    Write-Warning "Inno Setup (ISCC.exe) not found. Skipping installer creation."
}
