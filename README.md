# Freight Intelligence Pro

A native Windows desktop logistics intelligence application built with **Python 3.12+** and **PySide6**, using **SQLite** for local persistence and **PyInstaller** for standalone `.exe` packaging.

## Architecture

```text
.
├── main.py                         # Application entry point & global error hook
├── requirements.txt                # Python dependencies
├── FreightIntelligencePro.spec     # PyInstaller Windows build specification
└── app/
    ├── core/                       # Configuration, rotating logging, domain exceptions
    ├── database/                   # SQLite connection manager, schema, models, repositories
    ├── services/                   # Business logic services (Dashboard, Settings)
    ├── integrations/               # External integrations (Telethon in Phase 2)
    └── ui/                         # PySide6 desktop UI, Dark Navy/Light themes, router, widgets, views
```

## Running Locally

```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

## Packaging for Windows (PyInstaller)

On Windows:

```powershell
pyinstaller FreightIntelligencePro.spec
```

The distributable application will be generated in `dist/FreightIntelligencePro/`.
User data (SQLite database, config, logs, and Telethon sessions) is stored in `%LOCALAPPDATA%\FreightIntelligencePro\` on Windows (or `~/.local/share/FreightIntelligencePro/` on Linux).

## Current Phase Status

- **Phase 1 (Application Shell — Complete):**
  - Main window with responsive layout and status bar
  - Smooth collapsible sidebar navigation across all 11 modules
  - Lazy module router (`ModuleRouter`)
  - Dark Navy + Purple and Light theme switcher with persistence
  - SQLite database initialization and schema creation
  - Live Dashboard reading KPIs, rate trends, diagnostics, and activity logs from SQLite
