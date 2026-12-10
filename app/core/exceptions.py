"""Application domain exceptions and global exception hook."""

from __future__ import annotations

import logging
import sys
import traceback
from types import TracebackType
from typing import Type

from PySide6.QtWidgets import QApplication, QMessageBox

logger = logging.getLogger("freight_intelligence.exceptions")


class AppError(Exception):
    """Base exception for Freight Intelligence Pro."""


class DatabaseError(AppError):
    """Raised when a database initialization or query operation fails."""


class ConfigurationError(AppError):
    """Raised when configuration loading or validation fails."""


class IntegrationError(AppError):
    """Raised when an external integration (e.g., Telegram) encounters a controlled error."""


def install_global_exception_hook() -> None:
    """Install a global sys.excepthook that logs uncaught errors and alerts the user."""

    def _handle_exception(
        exc_type: Type[BaseException],
        exc_value: BaseException,
        exc_tb: TracebackType | None,
    ) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return

        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.critical("Unhandled application exception:\n%s", tb_text)

        app = QApplication.instance()
        if app is not None:
            QMessageBox.critical(
                None,
                "Unexpected Application Error",
                f"An unexpected error occurred:\n\n{exc_value}\n\n"
                "Details have been written to the application log.",
            )

    sys.excepthook = _handle_exception
