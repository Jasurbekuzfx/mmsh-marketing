"""Application settings service coordinating config file and SQLite settings."""

from __future__ import annotations

from app.core.config import AppConfig
from app.database.connection import DatabaseManager
from app.database.repositories import SettingsRepository


class SettingsService:
    """Manages persisted user preferences across config.json and SQLite."""

    def __init__(self, config: AppConfig, db: DatabaseManager) -> None:
        self._config = config
        self._repo = SettingsRepository(db)

    @property
    def theme(self) -> str:
        return self._config.theme

    def set_theme(self, theme_name: str) -> None:
        normalized = "light" if theme_name.lower() == "light" else "dark"
        self._config.theme = normalized
        self._config.save()
        self._repo.set("theme", normalized)

    @property
    def sidebar_collapsed(self) -> bool:
        return self._config.sidebar_collapsed

    def set_sidebar_collapsed(self, collapsed: bool) -> None:
        self._config.sidebar_collapsed = collapsed
        self._config.save()
        self._repo.set("sidebar_collapsed", "1" if collapsed else "0")

    def save_window_size(self, width: int, height: int) -> None:
        self._config.window_width = max(1024, width)
        self._config.window_height = max(680, height)
        self._config.save()
