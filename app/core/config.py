"""Application configuration and PyInstaller-safe path management."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


def get_bundle_dir() -> Path:
    """Return the base directory for bundled read-only resources."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent.parent


def get_app_data_dir() -> Path:
    """Return the writable per-user data directory for database, logs, and config."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    app_dir = base / "FreightIntelligencePro"
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir


@dataclass
class AppConfig:
    """Persisted application configuration."""

    theme: str = "dark"
    sidebar_collapsed: bool = False
    default_currency: str = "USD"
    timezone: str = "Asia/Tashkent"
    mmsh_board_url: str = "https://mmsh-board-backend.onrender.com"
    custom_contact_phone: str = ""
    group_interval_minutes: int = 0
    repeat_cycle_minutes: int = 0
    window_width: int = 1380
    window_height: int = 860
    log_level: str = "INFO"

    @property
    def data_dir(self) -> Path:
        return get_app_data_dir()

    @property
    def db_path(self) -> Path:
        return self.data_dir / "freight_intelligence.db"

    @property
    def logs_dir(self) -> Path:
        path = self.data_dir / "logs"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def sessions_dir(self) -> Path:
        path = self.data_dir / "sessions"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def config_file(self) -> Path:
        return self.data_dir / "config.json"

    def save(self) -> None:
        """Persist user configuration to JSON."""
        serializable: dict[str, Any] = asdict(self)
        self.config_file.write_text(json.dumps(serializable, indent=2), encoding="utf-8")

    @classmethod
    def load(cls) -> "AppConfig":
        """Load configuration from disk or return defaults."""
        cfg = cls()
        if cfg.config_file.exists():
            try:
                raw = json.loads(cfg.config_file.read_text(encoding="utf-8"))
                raw_url = str(raw.get("mmsh_board_url", cfg.mmsh_board_url)).strip()
                if not raw_url or raw_url == "http://localhost:4000" or "vercel.app" in raw_url:
                    raw_url = cfg.mmsh_board_url
                return cls(
                    theme=str(raw.get("theme", cfg.theme)),
                    sidebar_collapsed=bool(raw.get("sidebar_collapsed", cfg.sidebar_collapsed)),
                    default_currency=str(raw.get("default_currency", cfg.default_currency)),
                    timezone=str(raw.get("timezone", cfg.timezone)),
                    mmsh_board_url=raw_url,
                    custom_contact_phone=str(raw.get("custom_contact_phone", cfg.custom_contact_phone)),
                    group_interval_minutes=max(0, int(raw.get("group_interval_minutes", cfg.group_interval_minutes))),
                    repeat_cycle_minutes=max(0, int(raw.get("repeat_cycle_minutes", cfg.repeat_cycle_minutes))),
                    window_width=int(raw.get("window_width", cfg.window_width)),
                    window_height=int(raw.get("window_height", cfg.window_height)),
                    log_level=str(raw.get("log_level", cfg.log_level)),
                )
            except (json.JSONDecodeError, TypeError, ValueError):
                return cfg
        return cfg
