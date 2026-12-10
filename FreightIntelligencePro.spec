# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for FREIGHT INTELLIGENCE PRO (One-Folder Windows Build)."""

import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

hidden_imports = []
binaries = []
datas = [("assets", "assets")]

for pkg in ("app", "pyqtgraph", "telethon", "cryptography", "openpyxl", "qrcode", "PIL"):
    hidden_imports.extend(collect_submodules(pkg))

# Collect PySide6 Qt plugins, QML/style plugins, and binaries reliably
pyside_datas, pyside_bins, pyside_hidden = collect_all("PySide6")
datas.extend(pyside_datas)
binaries.extend(pyside_bins)
hidden_imports.extend(pyside_hidden)

# Include zoneinfo tzdata if installed on Windows
try:
    tz_datas, tz_bins, tz_hidden = collect_all("tzdata")
    datas.extend(tz_datas)
    binaries.extend(tz_bins)
    hidden_imports.extend(tz_hidden)
except Exception:
    pass

icon_file = str(Path("assets/icons/freight_intelligence.ico")) if sys.platform == "win32" else None
version_file = "version_info.txt" if sys.platform == "win32" and Path("version_info.txt").exists() else None

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=sorted(set(hidden_imports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["PySide6.QtWebEngine", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MMSH_Freight_Intelligence_Pro",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_file,
    version=version_file,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MMSH_Freight_Intelligence_Pro",
)
