"""About dialog for MMSH FREIGHT INTELLIGENCE PRO."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import __app_name__, __organization__, __version__
from app.services.backup_service import get_dependency_versions
from app.ui.theme import load_mmsh_logo_pixmap


class AboutDialog(QDialog):
    """Displays official MMSH branding, version, and dependency information."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"About {__app_name__}")
        self.setMinimumWidth(460)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        logo_frame = QFrame()
        logo_frame.setFixedSize(148, 148)
        logo_frame.setStyleSheet(
            "background-color: #000000; border: 2px solid #7C3AED; border-radius: 16px;"
        )
        logo_lay = QVBoxLayout(logo_frame)
        logo_lay.setContentsMargins(6, 6, 6, 6)
        logo_lbl = QLabel()
        logo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pix = load_mmsh_logo_pixmap(132, 132)
        if not pix.isNull():
            logo_lbl.setPixmap(pix)
        logo_lay.addWidget(logo_lbl)
        root.addWidget(logo_frame, alignment=Qt.AlignmentFlag.AlignCenter)

        title = QLabel(__app_name__)
        title.setObjectName("PageTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(title)

        org = QLabel(f"{__organization__} • Since 2019 • Version {__version__}")
        org.setObjectName("BadgeAccent")
        org.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(org, alignment=Qt.AlignmentFlag.AlignCenter)

        desc = QLabel(
            "Native desktop logistics intelligence platform for freight rate analytics, "
            "authorized Telegram group management, and controlled campaign scheduling."
        )
        desc.setObjectName("SecondaryLabel")
        desc.setWordWrap(True)
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(desc)

        deps = ", ".join(f"{n} {v}" for n, v in get_dependency_versions())
        tech = QLabel(f"Python {sys.version.split()[0]} • {deps}")
        tech.setObjectName("MutedLabel")
        tech.setWordWrap(True)
        tech.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(tech)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.setObjectName("PrimaryButton")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        btn_row.addStretch(1)
        root.addLayout(btn_row)
