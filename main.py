"""Application entry point for Freight Intelligence Pro."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from app import __app_name__, __organization__
from app.core.config import AppConfig, get_bundle_dir
from app.core.exceptions import install_global_exception_hook
from app.core.logger import setup_logging
from app.database.connection import DatabaseManager
from app.services.settings_service import SettingsService
from app.ui.main_window import MainWindow
from app.ui.theme import ThemeManager
from app.ui.views.login_dialog import LoginDialog


def main() -> int:
    install_global_exception_hook()

    config = AppConfig.load()
    logger = setup_logging(config.logs_dir, config.log_level)
    logger.info("Starting %s", __app_name__)

    db = DatabaseManager(config.db_path)
    db.initialize()

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setOrganizationName(__organization__)

    icon_name = "freight_intelligence.ico" if sys.platform == "win32" else "freight_intelligence.png"
    icon_path = get_bundle_dir() / "assets" / "icons" / icon_name
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    theme_manager = ThemeManager(initial_theme=config.theme)
    theme_manager.apply(app)

    login_dlg = LoginDialog()
    if login_dlg.exec() != LoginDialog.DialogCode.Accepted:
        logger.info("Login cancelled by user; exiting %s", __app_name__)
        return 0

    settings_service = SettingsService(config=config, db=db)
    window = MainWindow(
        config=config,
        db=db,
        theme_manager=theme_manager,
        settings_service=settings_service,
    )
    window.show()

    exit_code = app.exec()
    logger.info("Exiting %s with code %d", __app_name__, exit_code)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
