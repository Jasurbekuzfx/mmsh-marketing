"""Telegram Accounts module view with official Telethon authorization."""

from __future__ import annotations

import os
from typing import Callable, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.integrations.telegram_gateway import TwoFactorRequiredError
from app.services.telegram_service import TelegramService
from app.ui.theme import load_mmsh_logo_pixmap


class _WorkerThread(QThread):
    """Runs blocking Telethon calls off the Qt UI thread."""

    succeeded = Signal(object)
    failed = Signal(object)

    def __init__(self, fn: Callable[[], object], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            result = self._fn()
            self.succeeded.emit(result)
        except Exception as exc:
            self.failed.emit(exc)


class TelegramAccountsView(QWidget):
    """Manage authorized Telegram accounts and encrypted Telethon sessions."""

    groups_synced = Signal()

    def __init__(
        self,
        service: TelegramService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._pending_session_name: Optional[str] = None
        self._worker: Optional[_WorkerThread] = None

        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        root = QVBoxLayout(container)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(16)

        # Header
        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Telegram Accounts")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Authorize owned Telegram accounts via official Telethon MTProto with encrypted sessions"
        )
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        self._status_badge = QLabel("Idle")
        self._status_badge.setObjectName("BadgeAccent")
        header.addWidget(self._status_badge)
        root.addLayout(header)

        # Connection Form Card
        auth_card = QFrame()
        auth_card.setObjectName("PanelCard")
        auth_layout = QVBoxLayout(auth_card)
        auth_layout.setContentsMargins(18, 16, 18, 16)
        auth_layout.setSpacing(12)

        auth_header = QHBoxLayout()
        auth_header.setSpacing(12)
        login_logo = QLabel()
        login_logo.setFixedSize(56, 56)
        login_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        login_logo.setStyleSheet(
            "background-color: #000000; border: 1px solid #7C3AED; border-radius: 10px; padding: 2px;"
        )
        login_pix = load_mmsh_logo_pixmap(50, 50)
        if not login_pix.isNull():
            login_logo.setPixmap(login_pix)
        auth_header.addWidget(login_logo)

        auth_title_col = QVBoxLayout()
        auth_title = QLabel("MMSH Telegram Account Login")
        auth_title.setObjectName("SectionTitle")
        auth_sub = QLabel("Official Telethon MTProto authentication with encrypted session storage")
        auth_sub.setObjectName("MutedLabel")
        auth_title_col.addWidget(auth_title)
        auth_title_col.addWidget(auth_sub)
        auth_header.addLayout(auth_title_col, 1)
        auth_layout.addLayout(auth_header)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)

        self._label_input = QLineEdit()
        self._label_input.setPlaceholderText("Optional account label (e.g. Dispatch Primary)")

        self._phone_input = QLineEdit()
        self._phone_input.setPlaceholderText("+998901234567")

        self._api_id_input = QLineEdit()
        self._api_id_input.setPlaceholderText("Telegram API ID (or env TELEGRAM_API_ID)")
        env_id = os.environ.get("TELEGRAM_API_ID", "").strip()
        if env_id:
            self._api_id_input.setText(env_id)

        self._api_hash_input = QLineEdit()
        self._api_hash_input.setEchoMode(QLineEdit.EchoMode.Password)
        self._api_hash_input.setPlaceholderText("Telegram API Hash (never stored in DB)")
        env_hash = os.environ.get("TELEGRAM_API_HASH", "").strip()
        if env_hash:
            self._api_hash_input.setText(env_hash)

        self._code_input = QLineEdit()
        self._code_input.setEchoMode(QLineEdit.EchoMode.Password)
        self._code_input.setPlaceholderText("Login code from Telegram")
        self._code_input.setEnabled(False)

        self._2fa_input = QLineEdit()
        self._2fa_input.setEchoMode(QLineEdit.EchoMode.Password)
        self._2fa_input.setPlaceholderText("Optional 2FA cloud password")
        self._2fa_input.setEnabled(False)

        grid.addWidget(QLabel("Account Label"), 0, 0)
        grid.addWidget(self._label_input, 0, 1)
        grid.addWidget(QLabel("Phone Number *"), 0, 2)
        grid.addWidget(self._phone_input, 0, 3)

        grid.addWidget(QLabel("API ID *"), 1, 0)
        grid.addWidget(self._api_id_input, 1, 1)
        grid.addWidget(QLabel("API Hash *"), 1, 2)
        grid.addWidget(self._api_hash_input, 1, 3)

        grid.addWidget(QLabel("Login Code"), 2, 0)
        grid.addWidget(self._code_input, 2, 1)
        grid.addWidget(QLabel("2FA Password"), 2, 2)
        grid.addWidget(self._2fa_input, 2, 3)

        auth_layout.addLayout(grid)

        btn_row = QHBoxLayout()
        self._req_code_btn = QPushButton("Request Login Code")
        self._req_code_btn.setObjectName("PrimaryButton")
        self._req_code_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._req_code_btn.clicked.connect(self._on_request_code)

        self._verify_btn = QPushButton("Verify & Connect")
        self._verify_btn.setObjectName("PrimaryButton")
        self._verify_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._verify_btn.setEnabled(False)
        self._verify_btn.clicked.connect(self._on_verify_code)

        self._state_lbl = QLabel(
            "Enter your international phone number and Telegram API credentials to request a login code."
        )
        self._state_lbl.setObjectName("MutedLabel")
        self._state_lbl.setWordWrap(True)

        btn_row.addWidget(self._req_code_btn)
        btn_row.addWidget(self._verify_btn)
        btn_row.addWidget(self._state_lbl, 1)
        auth_layout.addLayout(btn_row)
        root.addWidget(auth_card)

        # Accounts Table Card
        table_card = QFrame()
        table_card.setObjectName("PanelCard")
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(18, 16, 18, 16)
        table_layout.setSpacing(10)

        tbl_header = QHBoxLayout()
        tbl_title = QLabel("Authorized Accounts")
        tbl_title.setObjectName("SectionTitle")
        tbl_header.addWidget(tbl_title)
        tbl_header.addStretch(1)

        self._sync_btn = QPushButton("Sync Groups")
        self._sync_btn.setObjectName("PrimaryButton")
        self._sync_btn.clicked.connect(self._on_sync_selected)

        self._disconnect_btn = QPushButton("Disconnect")
        self._disconnect_btn.setObjectName("SecondaryButton")
        self._disconnect_btn.clicked.connect(self._on_disconnect_selected)

        self._remove_btn = QPushButton("Remove Account")
        self._remove_btn.setObjectName("SecondaryButton")
        self._remove_btn.clicked.connect(self._on_remove_selected)

        for b in (self._sync_btn, self._disconnect_btn, self._remove_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            tbl_header.addWidget(b)
        table_layout.addLayout(tbl_header)

        self._table = QTableWidget(0, 8)
        self._table.setHorizontalHeaderLabels(
            [
                "ID",
                "Account Name",
                "Phone (Masked)",
                "Telegram User ID",
                "Username",
                "Status",
                "Last Sync",
                "Last Error",
            ]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setMinimumHeight(260)
        table_layout.addWidget(self._table)

        root.addWidget(table_card, 1)
        scroll.setWidget(container)
        outer.addWidget(scroll)

    def _parse_api_credentials(self) -> tuple[Optional[int], Optional[str]]:
        raw_id = self._api_id_input.text().strip()
        api_id = int(raw_id) if raw_id.isdigit() else None
        api_hash = self._api_hash_input.text().strip() or None
        return api_id, api_hash

    def _set_busy(self, busy: bool, status_text: str) -> None:
        self._status_badge.setText(status_text)
        self._req_code_btn.setEnabled(not busy)
        self._sync_btn.setEnabled(not busy)
        self._disconnect_btn.setEnabled(not busy)
        self._remove_btn.setEnabled(not busy)
        if busy:
            self._verify_btn.setEnabled(False)
        elif self._pending_session_name is not None:
            self._verify_btn.setEnabled(True)

    def _on_request_code(self) -> None:
        phone = self._phone_input.text().strip()
        label = self._label_input.text().strip()
        api_id, api_hash = self._parse_api_credentials()

        self._set_busy(True, "Requesting Code...")
        self._state_lbl.setText("Contacting Telegram servers...")

        def _task():
            return self._service.request_login_code(
                phone_number=phone,
                label=label,
                api_id=api_id,
                api_hash=api_hash,
            )

        self._worker = _WorkerThread(_task, self)
        self._worker.succeeded.connect(self._on_code_requested)
        self._worker.failed.connect(self._on_auth_failed)
        self._worker.start()

    def _on_code_requested(self, account) -> None:
        self._pending_session_name = account.session_name
        self._code_input.setEnabled(True)
        self._2fa_input.setEnabled(True)
        self._verify_btn.setEnabled(True)
        self._set_busy(False, "Awaiting Code")
        self._state_lbl.setText(
            f"Login code requested for {account.phone_masked}. Enter the code (and 2FA password if enabled)."
        )
        self.refresh()

    def _on_verify_code(self) -> None:
        if not self._pending_session_name:
            return
        code = self._code_input.text().strip()
        password = self._2fa_input.text() or None
        session_name = self._pending_session_name

        self._set_busy(True, "Verifying...")
        self._state_lbl.setText("Verifying Telegram authorization...")

        def _task():
            return self._service.verify_login_code(
                session_name=session_name,
                code=code,
                password_2fa=password,
            )

        self._worker = _WorkerThread(_task, self)
        self._worker.succeeded.connect(self._on_verified)
        self._worker.failed.connect(self._on_auth_failed)
        self._worker.start()

    def _on_verified(self, account) -> None:
        self._pending_session_name = None
        self._code_input.clear()
        self._2fa_input.clear()
        self._code_input.setEnabled(False)
        self._2fa_input.setEnabled(False)
        self._verify_btn.setEnabled(False)
        self._set_busy(False, "Connected")
        self._state_lbl.setText(
            f"Connected as {account.full_name} ({account.phone_masked}). Encrypted session saved."
        )
        self.refresh()

    def _on_auth_failed(self, exc: Exception) -> None:
        if isinstance(exc, TwoFactorRequiredError):
            self._set_busy(False, "2FA Required")
            self._2fa_input.setEnabled(True)
            self._2fa_input.setFocus()
            self._verify_btn.setEnabled(True)
            self._state_lbl.setText(str(exc))
            self.refresh()
            return

        self._set_busy(False, "Error")
        self._state_lbl.setText(str(exc))
        QMessageBox.warning(self, "Telegram Connection", str(exc))
        self.refresh()

    def _selected_account_id(self) -> Optional[int]:
        row = self._table.currentRow()
        if row < 0:
            return None
        item = self._table.item(row, 0)
        return int(item.text()) if item and item.text().isdigit() else None

    def _on_sync_selected(self) -> None:
        acc_id = self._selected_account_id()
        if acc_id is None:
            QMessageBox.information(self, "No Selection", "Select an account row to sync groups.")
            return
        api_id, api_hash = self._parse_api_credentials()
        self._set_busy(True, "Syncing Groups...")

        def _task():
            return self._service.sync_account_groups(acc_id, api_id=api_id, api_hash=api_hash)

        self._worker = _WorkerThread(_task, self)
        self._worker.succeeded.connect(self._on_sync_done)
        self._worker.failed.connect(self._on_auth_failed)
        self._worker.start()

    def _on_sync_done(self, count: int) -> None:
        self._set_busy(False, "Synced")
        self._state_lbl.setText(f"Synchronized {count} groups/channels.")
        self.refresh()
        self.groups_synced.emit()

    def _on_disconnect_selected(self) -> None:
        acc_id = self._selected_account_id()
        if acc_id is None:
            QMessageBox.information(self, "No Selection", "Select an account row to disconnect.")
            return
        self._service.disconnect_account(acc_id, remove_session=False)
        self._state_lbl.setText("Account disconnected and encrypted session cleared.")
        self.refresh()

    def _on_remove_selected(self) -> None:
        acc_id = self._selected_account_id()
        if acc_id is None:
            QMessageBox.information(self, "No Selection", "Select an account row to remove.")
            return
        reply = QMessageBox.question(
            self,
            "Remove Account",
            "Remove this account and its synced group metadata?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._service.disconnect_account(acc_id, remove_session=True)
            self.refresh()
            self.groups_synced.emit()

    def refresh(self) -> None:
        accounts = self._service.list_accounts()
        self._table.setRowCount(len(accounts))
        for r_idx, acc in enumerate(accounts):
            display_name = acc.full_name or acc.label
            username = f"@{acc.username}" if acc.username else "—"
            vals = [
                str(acc.id or ""),
                display_name,
                acc.phone_masked,
                str(acc.tg_user_id) if acc.tg_user_id else "—",
                username,
                acc.status,
                acc.last_sync_at or "Never",
                acc.last_error,
            ]
            for c_idx, val in enumerate(vals):
                self._table.setItem(r_idx, c_idx, QTableWidgetItem(val))
