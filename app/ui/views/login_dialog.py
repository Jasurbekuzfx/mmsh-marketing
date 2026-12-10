"""Application startup Login Dialog for MMSH FREIGHT INTELLIGENCE PRO."""

from __future__ import annotations

import hashlib
import hmac

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import __app_name__
from app.ui.theme import load_mmsh_logo_pixmap

_EXPECTED_USER = "mmsh"
_PASSWORD_SALT = "mmsh_fip_2019"
# Precomputed SHA-256 of f"{_PASSWORD_SALT}:mmsh2019"
_EXPECTED_PASS_HASH = hashlib.sha256(f"{_PASSWORD_SALT}:mmsh2019".encode("utf-8")).hexdigest()


def verify_app_credentials(username: str, password: str) -> bool:
    """Verify application login credentials using constant-time hash comparison."""
    clean_user = username.strip()
    if not clean_user or not password:
        return False
    user_ok = hmac.compare_digest(clean_user, _EXPECTED_USER)
    candidate_hash = hashlib.sha256(f"{_PASSWORD_SALT}:{password}".encode("utf-8")).hexdigest()
    pass_ok = hmac.compare_digest(candidate_hash, _EXPECTED_PASS_HASH)
    return user_ok and pass_ok


class LoginDialog(QDialog):
    """Startup authentication dialog for MMSH FREIGHT INTELLIGENCE PRO."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{__app_name__} — Kirish")
        self.setFixedSize(420, 440)
        self.setModal(True)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)

        logo_frame = QFrame()
        logo_frame.setFixedSize(112, 112)
        logo_frame.setStyleSheet(
            "background-color: #000000; border: 2px solid #7C3AED; border-radius: 14px;"
        )
        logo_lay = QVBoxLayout(logo_frame)
        logo_lay.setContentsMargins(4, 4, 4, 4)
        logo_lbl = QLabel()
        logo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pix = load_mmsh_logo_pixmap(100, 100)
        if not pix.isNull():
            logo_lbl.setPixmap(pix)
        logo_lay.addWidget(logo_lbl)
        root.addWidget(logo_frame, alignment=Qt.AlignmentFlag.AlignCenter)

        title = QLabel(__app_name__)
        title.setObjectName("SectionTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(title)

        sub = QLabel("Davom etish uchun login va parolni kiriting")
        sub.setObjectName("MutedLabel")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(sub)

        self._user_input = QLineEdit()
        self._user_input.setPlaceholderText("Login")
        self._user_input.returnPressed.connect(self._on_login)

        self._pass_input = QLineEdit()
        self._pass_input.setPlaceholderText("Parol")
        self._pass_input.setEchoMode(QLineEdit.EchoMode.Password)
        self._pass_input.returnPressed.connect(self._on_login)

        self._error_lbl = QLabel("")
        self._error_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._error_lbl.setStyleSheet("color: #EF4444; font-weight: 600; font-size: 12px;")
        self._error_lbl.setVisible(False)

        root.addWidget(self._user_input)
        root.addWidget(self._pass_input)
        root.addWidget(self._error_lbl)

        btn_row = QHBoxLayout()
        cancel_btn = QPushButton("Chiqish")
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)

        login_btn = QPushButton("Kirish")
        login_btn.setObjectName("PrimaryButton")
        login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        login_btn.setDefault(True)
        login_btn.clicked.connect(self._on_login)

        btn_row.addWidget(cancel_btn, 1)
        btn_row.addWidget(login_btn, 2)
        root.addLayout(btn_row)

        self._user_input.setFocus()

    def _on_login(self) -> None:
        if verify_app_credentials(self._user_input.text(), self._pass_input.text()):
            self.accept()
            return
        self._error_lbl.setText("Login yoki parol noto'g'ri!")
        self._error_lbl.setVisible(True)
        self._pass_input.clear()
        self._pass_input.setFocus()
