# Building FREIGHT INTELLIGENCE PRO for Windows (10 / 11 64-bit)

> **Important:** A Linux-built PyInstaller binary is a Linux ELF executable, not a Windows `.exe`. Run the packaging steps below on a **Windows 10/11 64-bit** machine or a Windows CI runner (see `.github/workflows/build-windows.yml`).

## Prerequisites (Windows)

1. **Python 3.12+** (64-bit) installed with `pip` and `venv`.
2. **Inno Setup 6** (`ISCC.exe` available in `PATH` or `C:\Program Files (x86)\Inno Setup 6\ISCC.exe`).
3. **Visual C++ Redistributable** (standard on Windows 10/11).

## One-Folder Production Build (Recommended)

Run the automated PowerShell script or execute the steps manually:

```powershell
.\scripts\build_windows.ps1
```

Manual steps in PowerShell:

```powershell
python -m venv .venv_win
.\.venv_win\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

# Run automated test suite before packaging
python -m pytest -v

# Build one-folder distribution (dist\MMSH_Freight_Intelligence_Pro\MMSH_Freight_Intelligence_Pro.exe)
pyinstaller --clean --noconfirm FreightIntelligencePro.spec
```

## Optional One-File Portable Build

```powershell
pyinstaller --clean --noconfirm FreightIntelligencePro_OneFile.spec
```

This produces `dist\FreightIntelligencePro_Portable.exe`.

## Building the Windows Installer (Inno Setup)

After `dist\FreightIntelligencePro\` is built:

```powershell
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" `
  /DMyAppVersion=0.1.0 `
  /DMyAppPublisher="MMSH" `
  installer\FreightIntelligencePro.iss
```

Output installer: `Installer\MMSH_Freight_Intelligence_Pro_Setup.exe`.

## Windows 10 / 11 Smoke Test Checklist

After building on Windows, verify the packaged `dist\FreightIntelligencePro\FreightIntelligencePro.exe` and the installed application:

1. Launch `FreightIntelligencePro.exe` (no Python installed on target machine).
2. Confirm `%LOCALAPPDATA%\FreightIntelligencePro\freight_intelligence.db` is created and initialized.
3. Navigate all 11 sidebar routes (`Dashboard` through `Security & Settings`).
4. Toggle Dark Navy ↔ Light theme.
5. Add/edit/filter a freight rate and verify PyQtGraph charts render.
6. Export an Excel `.xlsx` report from Freight Price Analyzer and Analytics & Reports.
7. Create and validate a `.zip` database backup in Security & Settings.
8. Verify encrypted Telegram session directory `%LOCALAPPDATA%\FreightIntelligencePro\sessions\`.
