"""Security & Settings view for preferences, encryption status, logs, and backup/restore."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app import __app_name__, __version__
from app.core.config import AppConfig
from app.services.backup_service import (
    BackupService,
    BackupValidationError,
    get_dependency_versions,
)
from app.services.settings_service import SettingsService
from app.ui.theme import ThemeManager


class SettingsView(QWidget):
    """Application preferences, security diagnostics, log management, and backup/restore."""

    database_restored = Signal()

    def __init__(
        self,
        config: AppConfig,
        theme_manager: ThemeManager,
        settings_service: SettingsService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._theme_manager = theme_manager
        self._settings = settings_service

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

        title = QLabel("Security & Settings")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Preferences, session encryption status, log management, and validated database backups"
        )
        subtitle.setObjectName("PageSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        # Preferences Card
        pref_card = QFrame()
        pref_card.setObjectName("PanelCard")
        pref_layout = QVBoxLayout(pref_card)
        pref_layout.setContentsMargins(18, 16, 18, 16)
        pref_layout.setSpacing(10)

        pref_title = QLabel("Application Preferences")
        pref_title.setObjectName("SectionTitle")
        pref_layout.addWidget(pref_title)

        form = QFormLayout()
        self._theme_combo = QComboBox()
        self._theme_combo.addItems(["dark", "light"])
        self._theme_combo.setCurrentText(self._config.theme)

        self._tz_combo = QComboBox()
        self._tz_combo.setEditable(True)
        self._tz_combo.addItems(["Asia/Tashkent", "UTC", "Europe/Moscow", "Asia/Almaty"])
        self._tz_combo.setCurrentText(self._config.timezone)

        self._curr_combo = QComboBox()
        self._curr_combo.addItems(["USD", "EUR", "RUB", "UZS", "KZT", "CNY", "TRY"])
        self._curr_combo.setCurrentText(self._config.default_currency)

        save_pref_btn = QPushButton("Save Preferences")
        save_pref_btn.setObjectName("PrimaryButton")
        save_pref_btn.clicked.connect(self._on_save_preferences)

        form.addRow("Theme", self._theme_combo)
        form.addRow("Default Timezone", self._tz_combo)
        form.addRow("Default Currency", self._curr_combo)
        pref_layout.addLayout(form)
        pref_layout.addWidget(save_pref_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        root.addWidget(pref_card)

        # Security & Storage Status Card
        sec_card = QFrame()
        sec_card.setObjectName("PanelCard")
        sec_layout = QFormLayout(sec_card)
        sec_layout.setContentsMargins(18, 16, 18, 16)
        sec_layout.setSpacing(10)

        self._db_loc_lbl = QLabel(str(self._config.db_path))
        self._sess_loc_lbl = QLabel()
        self._enc_status_lbl = QLabel()
        self._version_lbl = QLabel(f"{__app_name__} v{__version__} (Python {sys.version.split()[0]})")
        self._deps_lbl = QLabel()
        self._deps_lbl.setWordWrap(True)

        sec_layout.addRow(QLabel("<b>Security & Storage</b>"), QLabel(""))
        sec_layout.addRow("Database Location:", self._db_loc_lbl)
        sec_layout.addRow("Session Storage:", self._sess_loc_lbl)
        sec_layout.addRow("Encryption Status:", self._enc_status_lbl)
        sec_layout.addRow("Application Version:", self._version_lbl)
        sec_layout.addRow("Dependencies:", self._deps_lbl)
        root.addWidget(sec_card)

        # Backup & Restore Card
        bak_card = QFrame()
        bak_card.setObjectName("PanelCard")
        bak_layout = QVBoxLayout(bak_card)
        bak_layout.setContentsMargins(18, 16, 18, 16)
        bak_layout.setSpacing(10)

        bak_title = QLabel("Database Backup & Restoration")
        bak_title.setObjectName("SectionTitle")
        bak_layout.addWidget(bak_title)

        bak_btns = QHBoxLayout()
        create_bak_btn = QPushButton("Create Backup (.zip)")
        create_bak_btn.setObjectName("PrimaryButton")
        create_bak_btn.clicked.connect(self._on_create_backup)

        restore_bak_btn = QPushButton("Restore Backup (.zip)")
        restore_bak_btn.setObjectName("SecondaryButton")
        restore_bak_btn.clicked.connect(self._on_restore_backup)

        bak_btns.addWidget(create_bak_btn)
        bak_btns.addWidget(restore_bak_btn)
        bak_btns.addStretch(1)
        bak_layout.addLayout(bak_btns)
        root.addWidget(bak_card)

        # Log Management Card
        log_card = QFrame()
        log_card.setObjectName("PanelCard")
        log_layout = QVBoxLayout(log_card)
        log_layout.setContentsMargins(18, 16, 18, 16)
        log_layout.setSpacing(10)

        log_hdr = QHBoxLayout()
        log_title = QLabel("Application Log Viewer")
        log_title.setObjectName("SectionTitle")
        log_hdr.addWidget(log_title)
        log_hdr.addStretch(1)

        refresh_log_btn = QPushButton("Refresh Logs")
        refresh_log_btn.setObjectName("SecondaryButton")
        refresh_log_btn.clicked.connect(self._load_log_tail)

        clear_log_btn = QPushButton("Clear Log File")
        clear_log_btn.setObjectName("SecondaryButton")
        clear_log_btn.clicked.connect(self._clear_logs)

        log_hdr.addWidget(refresh_log_btn)
        log_hdr.addWidget(clear_log_btn)
        log_layout.addLayout(log_hdr)

        self._log_box = QPlainTextEdit()
        self._log_box.setReadOnly(True)
        self._log_box.setMinimumHeight(180)
        log_layout.addWidget(self._log_box)
        root.addWidget(log_card)

        scroll.setWidget(container)
        outer.addWidget(scroll)

    def _on_save_preferences(self) -> None:
        chosen_theme = self._theme_combo.currentText()
        if chosen_theme != self._theme_manager.palette.name:
            app = QApplication.instance()
            if isinstance(app, QApplication):
                self._theme_manager.toggle(app)
        self._settings.set_theme(chosen_theme)
        self._config.timezone = self._tz_combo.currentText().strip() or "Asia/Tashkent"
        self._config.default_currency = self._curr_combo.currentText()
        self._config.save()
        QMessageBox.information(self, "Preferences Saved", "Application preferences updated.")

    def _on_create_backup(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Create Database Backup",
            "freight_intelligence_backup.zip",
            "Backup Archive (*.zip)",
        )
        if not path:
            return
        if not path.lower().endswith(".zip"):
            path += ".zip"
        try:
            saved = BackupService.create_backup(
                db_path=self._config.db_path,
                config_path=self._config.config_file,
                output_zip=Path(path),
            )
            QMessageBox.information(self, "Backup Created", f"Backup saved cleanly to:\n{saved}")
        except BackupValidationError as exc:
            QMessageBox.warning(self, "Backup Failed", str(exc))

    def _on_restore_backup(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Backup Archive",
            "",
            "Backup Archive (*.zip)",
        )
        if not path:
            return
        try:
            manifest = BackupService.validate_backup(Path(path))
        except BackupValidationError as exc:
            QMessageBox.warning(self, "Invalid Backup", str(exc))
            return

        reply = QMessageBox.question(
            self,
            "Confirm Database Restore",
            f"Restore backup created at {manifest.get('created_at_utc', 'unknown')}?\n\n"
            "This will overwrite your current SQLite database and configuration.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            BackupService.restore_backup(
                zip_path=Path(path),
                target_db_path=self._config.db_path,
                target_config_path=self._config.config_file,
            )
            self.database_restored.emit()
            QMessageBox.information(
                self,
                "Restore Complete",
                "Database and configuration restored. Restart the application if needed.",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Restore Error", str(exc))

    def _load_log_tail(self) -> None:
        log_file = self._config.logs_dir / "freight_intelligence.log"
        if not log_file.exists():
            self._log_box.setPlainText("No log file found.")
            return
        lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
        self._log_box.setPlainText("\n".join(lines[-120:]))

    def _clear_logs(self) -> None:
        log_file = self._config.logs_dir / "freight_intelligence.log"
        if QMessageBox.question(self, "Clear Logs", "Truncate the current log file?") == QMessageBox.StandardButton.Yes:
            log_file.write_text("", encoding="utf-8")
            self._load_log_tail()

    def refresh(self) -> None:
        self._theme_combo.setCurrentText(self._theme_manager.palette.name)
        enc_files = list(self._config.sessions_dir.glob("*.enc"))
        key_exists = (self._config.sessions_dir / ".session.key").exists()
        self._sess_loc_lbl.setText(f"{self._config.sessions_dir} ({len(enc_files)} encrypted session(s))")
        self._enc_status_lbl.setText(
            "Fernet At-Rest Encryption Active (Key Present)"
            if key_exists
            else "Fernet Ready (Key generated on first session)"
        )
        deps_str = ", ".join(f"{name} {ver}" for name, ver in get_dependency_versions())
        self._deps_lbl.setText(deps_str)
        self._load_log_tail()
