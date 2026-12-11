"""Simplified MMSH Logistics Dashboard with Quick Start/Stop Distribution controls."""

from __future__ import annotations

import os
import threading
from typing import Callable, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.core.config import AppConfig
from app.services.board_sync_service import BoardSyncService
from app.services.campaign_service import (
    CampaignService,
    CampaignValidationError,
    ExecutionResult,
)
from app.services.dashboard_service import DashboardService
from app.services.telegram_service import TelegramService
from app.services.template_service import TemplateService
from app.ui.theme import ThemePalette, load_mmsh_logo_pixmap
from app.ui.views.campaign_dialog import CampaignPreviewDialog
from app.ui.widgets.data_table import DataTableWidget
from app.ui.widgets.stat_card import StatCard


class _DashWorker(QThread):
    progress = Signal(int, int, str)
    succeeded = Signal(object)
    failed = Signal(object)

    def __init__(self, fn: Callable[[], object], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            self.succeeded.emit(self._fn())
        except Exception as exc:
            self.failed.emit(exc)


class DashboardView(QWidget):
    """Main Logistics & Operations Dashboard with 1-click Start/Stop distribution."""

    open_board_requested = Signal()

    def __init__(
        self,
        dashboard_service: DashboardService,
        config: Optional[AppConfig] = None,
        board_service: Optional[BoardSyncService] = None,
        telegram_service: Optional[TelegramService] = None,
        template_service: Optional[TemplateService] = None,
        campaign_service: Optional[CampaignService] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = dashboard_service
        self._config = config
        self._board = board_service
        self._tg = telegram_service
        self._tpl = template_service
        self._campaigns = campaign_service

        self._stop_event = threading.Event()
        self._worker: Optional[_DashWorker] = None

        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(18)

        # Header
        header_row = QHBoxLayout()
        header_row.setSpacing(12)

        dash_logo = QLabel()
        dash_logo.setFixedSize(56, 56)
        dash_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dash_logo.setStyleSheet(
            "background-color: #000000; border: 1px solid #7C3AED; border-radius: 10px; padding: 2px;"
        )
        dash_pix = load_mmsh_logo_pixmap(50, 50)
        if not dash_pix.isNull():
            dash_logo.setPixmap(dash_pix)
        header_row.addWidget(dash_logo)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("MMSH FREIGHT INTELLIGENCE PRO")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Asosiy boshqaruv paneli — holat, tezkor tarqatish va oxirgi amallar")
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header_row.addLayout(title_col, 1)

        self._refresh_btn = QPushButton("Yangilash")
        self._refresh_btn.setObjectName("SecondaryButton")
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.clicked.connect(self.refresh)
        header_row.addWidget(self._refresh_btn)
        root.addLayout(header_row)

        # 4 Clean KPI Cards
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(14)

        self._card_accounts = StatCard(
            "Telegram Hisob", "0 / 0", "Ulangan / Jami hisoblar", "Telegram"
        )
        self._card_groups = StatCard(
            "Tanlangan Guruhlar", "0 / 0", "Yuborishga tayyor / Jami", "Guruhlar"
        )
        self._card_board = StatCard(
            "MMSH Board Yuklari", "0", "Yangi yuklar soni", "Board"
        )
        self._card_sent = StatCard(
            "Yuborilgan Reklamalar", "0", "Jami muvaffaqiyatli yuborilgan", "Tarix"
        )

        for idx, card in enumerate(
            (self._card_accounts, self._card_groups, self._card_board, self._card_sent)
        ):
            kpi_grid.addWidget(card, 0, idx)
            kpi_grid.setColumnStretch(idx, 1)
        root.addLayout(kpi_grid)

        # Quick Dispatch Control Card
        ctrl_card = QFrame()
        ctrl_card.setObjectName("PanelCard")
        ctrl_lay = QVBoxLayout(ctrl_card)
        ctrl_lay.setContentsMargins(18, 16, 18, 16)
        ctrl_lay.setSpacing(12)

        ctrl_hdr = QHBoxLayout()
        ctrl_title = QLabel("Tezkor Tarqatish Boshqaruvi")
        ctrl_title.setObjectName("SectionTitle")
        self._dispatch_badge = QLabel("Tayyor")
        self._dispatch_badge.setObjectName("BadgeAccent")
        ctrl_hdr.addWidget(ctrl_title)
        ctrl_hdr.addStretch(1)
        ctrl_hdr.addWidget(self._dispatch_badge)
        ctrl_lay.addLayout(ctrl_hdr)

        ctrl_grid = QGridLayout()
        ctrl_grid.setSpacing(10)

        self._acc_combo = QComboBox()
        self._contact_input = QLineEdit(self._config.custom_contact_phone if self._config else "")
        self._contact_input.setPlaceholderText("+998901234567 — O'z telefon raqamingiz")
        self._contact_input.editingFinished.connect(self._save_contact)

        self._interval_spin = QSpinBox()
        self._interval_spin.setRange(0, 60)
        self._interval_spin.setSpecialValueText("Tezkor (birdan)")
        self._interval_spin.setValue(max(0, self._config.group_interval_minutes) if self._config else 0)
        self._interval_spin.setSuffix(" daq")
        self._interval_spin.setToolTip("Guruhlar orasidagi kutish vaqti (0 = birdaniga tez tarqatish)")
        self._interval_spin.valueChanged.connect(self._save_interval)

        self._repeat_spin = QSpinBox()
        self._repeat_spin.setRange(0, 1440)
        self._repeat_spin.setValue(max(0, self._config.repeat_cycle_minutes) if self._config else 0)
        self._repeat_spin.setSpecialValueText("1 marta")
        self._repeat_spin.setSuffix(" daq")
        self._repeat_spin.setToolTip("Barcha guruhlarga yuborib bo'lgach, o'sha guruhlarga qayta tashlash oralig'i (0 = faqat 1 marta)")
        self._repeat_spin.valueChanged.connect(self._save_repeat)

        ctrl_grid.addWidget(QLabel("Telegram Hisob:"), 0, 0)
        ctrl_grid.addWidget(self._acc_combo, 0, 1)
        ctrl_grid.addWidget(QLabel("Sizning raqamingiz:"), 0, 2)
        ctrl_grid.addWidget(self._contact_input, 0, 3, 1, 3)

        ctrl_grid.addWidget(QLabel("Guruh oralig'i:"), 1, 0)
        ctrl_grid.addWidget(self._interval_spin, 1, 1)
        ctrl_grid.addWidget(QLabel("Qayta tarqatish:"), 1, 2)
        ctrl_grid.addWidget(self._repeat_spin, 1, 3)
        ctrl_lay.addLayout(ctrl_grid)

        btn_row = QHBoxLayout()
        self._start_btn = QPushButton("▶  Tarqatishni Boshlash")
        self._start_btn.setObjectName("PrimaryButton")
        self._start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_btn.clicked.connect(self._on_start_distribution)

        self._stop_btn = QPushButton("■  To'xtatish (STOP)")
        self._stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stop_btn.setStyleSheet(
            "background-color: #DC2626; color: #FFFFFF; border: none; "
            "border-radius: 8px; padding: 8px 16px; font-weight: 700;"
        )
        self._stop_btn.setEnabled(False)
        self._stop_btn.clicked.connect(self._on_stop_distribution)

        open_board_btn = QPushButton("Yuklarni tanlash (MMSH Board)")
        open_board_btn.setObjectName("SecondaryButton")
        open_board_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_board_btn.clicked.connect(self.open_board_requested.emit)

        btn_row.addWidget(self._start_btn)
        btn_row.addWidget(self._stop_btn)
        btn_row.addWidget(open_board_btn)
        btn_row.addStretch(1)
        ctrl_lay.addLayout(btn_row)

        self._progress = QProgressBar()
        self._progress.setValue(0)
        ctrl_lay.addWidget(self._progress)

        self._status_lbl = QLabel(
            "MMSH Board'dan yuklarni olib, tanlangan guruhlarga belgilangan daqiqa oralig'ida tarqatadi."
        )
        self._status_lbl.setObjectName("MutedLabel")
        ctrl_lay.addWidget(self._status_lbl)

        root.addWidget(ctrl_card)

        # Recent Activity Log
        logs_card = QFrame()
        logs_card.setObjectName("PanelCard")
        logs_layout = QVBoxLayout(logs_card)
        logs_layout.setContentsMargins(18, 16, 18, 16)
        logs_layout.setSpacing(10)
        logs_title = QLabel("Oxirgi Amallar Jurnali")
        logs_title.setObjectName("SectionTitle")
        logs_layout.addWidget(logs_title)

        self._logs_table = DataTableWidget(
            headers=["Vaqt", "Bo'lim", "Daraja", "Xabar"],
            empty_message="Hozircha amallar qayd etilmagan.",
        )
        logs_layout.addWidget(self._logs_table, 1)
        root.addWidget(logs_card, 1)

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def apply_theme(self, _palette: ThemePalette) -> None:
        pass

    def _save_contact(self) -> str:
        val = self._contact_input.text().strip()
        if self._config is not None and val != self._config.custom_contact_phone:
            self._config.custom_contact_phone = val
            self._config.save()
        return val

    def _save_interval(self, val: int) -> None:
        if self._config is not None and val != self._config.group_interval_minutes:
            self._config.group_interval_minutes = int(val)
            self._config.save()

    def _save_repeat(self, val: int) -> None:
        if self._config is not None and val != self._config.repeat_cycle_minutes:
            self._config.repeat_cycle_minutes = int(val)
            self._config.save()

    def _on_start_distribution(self) -> None:
        if not (self._board and self._campaigns and self._tpl and self._config):
            return
        if self._worker is not None and self._worker.isRunning():
            QMessageBox.information(self, "Jarayon faol", "Tarqatish allaqachon ishlamoqda.")
            return

        self._start_btn.setEnabled(False)
        self._dispatch_badge.setText("Yuklar olinmoqda...")
        self._status_lbl.setText("MMSH Board'dan faol yuklar yuklanmoqda...")

        url = self._config.mmsh_board_url

        def _prepare():
            self._board.sync_loads(url)
            return self._board.list_selected_loads()

        self._worker = _DashWorker(_prepare, self)
        self._worker.succeeded.connect(self._on_loads_prepared)
        self._worker.failed.connect(self._on_dispatch_error)
        self._worker.start()

    def _on_loads_prepared(self, loads) -> None:
        if not loads:
            self._start_btn.setEnabled(True)
            self._dispatch_badge.setText("Yuk tanlanmagan")
            self._status_lbl.setText(
                "Avval 'MMSH Board (Yuklar)' bo'limida tarqatish kerak bo'lgan yuklarni belgilang."
            )
            QMessageBox.information(
                self,
                "Yuklar tanlanmagan",
                "Tarqatish uchun 'MMSH Board (Yuklar)' bo'limida kamida 1 ta yukni belgilang (checkbox).",
            )
            return

        bids = [c.board_cargo_id for c in loads]
        contact = self._save_contact()
        interval_min = self._interval_spin.value()
        default_tpl = self._tpl.ensure_default_template()

        try:
            camp = self._board.create_combined_campaign_for_loads(
                bids,
                account_id=self._acc_combo.currentData(),
                template_id=default_tpl.id,
                contact_override=contact,
                interval_minutes=interval_min,
            )
            preview = self._campaigns.preview_campaign(camp.id)
        except CampaignValidationError as exc:
            self._start_btn.setEnabled(True)
            self._dispatch_badge.setText("Xato")
            QMessageBox.warning(self, "Tarqatish", str(exc))
            return

        if not preview.eligible_groups:
            self._start_btn.setEnabled(True)
            self._dispatch_badge.setText("Guruh tanlanmagan")
            QMessageBox.warning(
                self,
                "Guruhlar tanlanmagan",
                "Guruhlar bo'limiga o'tib kamida 1 ta guruhni belgilang.",
            )
            return

        dlg = CampaignPreviewDialog(preview, confirm_mode=True, parent=self)
        if not dlg.exec():
            self._start_btn.setEnabled(True)
            self._dispatch_badge.setText("Bekor qilindi")
            return

        self._stop_event.clear()
        self._stop_btn.setEnabled(True)
        self._progress.setValue(0)
        self._dispatch_badge.setText("Tarqatilmoqda...")
        self._status_lbl.setText(f"{len(preview.eligible_groups)} ta guruhga yuborilmoqda...")

        env_id = os.environ.get("TELEGRAM_API_ID", "").strip()
        api_id = int(env_id) if env_id.isdigit() else None
        api_hash = os.environ.get("TELEGRAM_API_HASH", "").strip() or None

        repeat_min = self._repeat_spin.value()
        account_id = self._acc_combo.currentData()
        url = self._config.mmsh_board_url

        def _run_dispatch() -> ExecutionResult:
            current_camp = camp
            current_bids = bids
            last_res: Optional[ExecutionResult] = None

            while True:
                res = self._campaigns.execute_campaign(
                    current_camp.id,
                    api_id=api_id,
                    api_hash=api_hash,
                    stop_event=self._stop_event,
                    delay_seconds=float(current_camp.interval_seconds),
                    on_progress=lambda i, t, msg: self._worker.progress.emit(i, t, msg) if self._worker else None,
                )
                last_res = res
                if res.sent_count > 0:
                    self._board.mark_distributed(current_bids)

                if repeat_min <= 0 or res.final_status in ("PAUSED", "STOPPED") or self._stop_event.is_set():
                    break

                if self._worker:
                    self._worker.progress.emit(
                        100,
                        100,
                        f"Sikl tugadi (yuborildi={res.sent_count}). {repeat_min} daqiqadan keyin qayta tarqatiladi...",
                    )
                if self._stop_event.wait(timeout=float(repeat_min * 60)):
                    break

                # Refresh loads from MMSH Board and keep only user-selected loads
                self._board.sync_loads(url)
                next_loads = self._board.list_selected_loads()
                if not next_loads:
                    break
                current_bids = [c.board_cargo_id for c in next_loads]
                current_camp = self._board.create_combined_campaign_for_loads(
                    current_bids,
                    account_id=account_id,
                    template_id=default_tpl.id,
                    contact_override=contact,
                    interval_minutes=interval_min,
                )

            return last_res

        self._worker = _DashWorker(_run_dispatch, self)
        self._worker.progress.connect(self._on_progress)
        self._worker.succeeded.connect(self._on_dispatch_done)
        self._worker.failed.connect(self._on_dispatch_error)
        self._worker.start()

    def _on_progress(self, idx: int, total: int, msg: str) -> None:
        self._progress.setValue(int((idx / max(1, total)) * 100))
        self._status_lbl.setText(msg)

    def _on_dispatch_done(self, res: ExecutionResult) -> None:
        self._start_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)
        self._dispatch_badge.setText(res.final_status)
        self._status_lbl.setText(
            f"Yakunlandi: Yuborildi={res.sent_count}, O'tkazildi={res.skipped_count}, Xato={res.failed_count}"
        )
        self.refresh()

    def _on_dispatch_error(self, exc: Exception) -> None:
        self._start_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)
        self._dispatch_badge.setText("Xato")
        self._status_lbl.setText(str(exc))
        QMessageBox.warning(self, "Xatolik", str(exc))

    def _on_stop_distribution(self) -> None:
        self._stop_event.set()
        self._stop_btn.setEnabled(False)
        self._dispatch_badge.setText("To'xtatilmoqda...")
        self._status_lbl.setText("Foydalanuvchi tomonidan to'xtatildi.")

    def refresh(self) -> None:
        summary = self._service.load_summary()
        self._card_accounts.update_data(
            f"{summary.active_accounts} / {summary.total_accounts}",
            "Ulangan / Jami hisoblar",
            "Telegram",
        )
        self._card_groups.update_data(
            f"{summary.selected_groups} / {summary.total_groups}",
            "Tanlangan / Jami guruhlar",
            "Guruhlar",
        )
        self._card_board.update_data(
            f"{summary.board_loads_new} / {summary.board_loads_total}",
            "Yangi / Jami yuklar",
            "Board",
        )
        self._card_sent.update_data(
            f"{summary.messages_sent_total:,}",
            "Jami yuborilgan xabarlar",
            "Tarix",
        )

        if self._tg is not None:
            prev_acc = self._acc_combo.currentData()
            self._acc_combo.clear()
            accounts = sorted(
                self._tg.list_accounts(),
                key=lambda a: (0 if a.status == "connected" else 1, -(a.id or 0)),
            )
            for a in accounts:
                self._acc_combo.addItem(f"{a.full_name or a.label} ({a.phone_masked})", a.id)
            if prev_acc is not None:
                idx = self._acc_combo.findData(prev_acc)
                if idx >= 0:
                    self._acc_combo.setCurrentIndex(idx)

        if self._config is not None:
            self._contact_input.setText(self._config.custom_contact_phone)
            self._interval_spin.blockSignals(True)
            self._interval_spin.setValue(max(0, self._config.group_interval_minutes))
            self._interval_spin.blockSignals(False)
            self._repeat_spin.blockSignals(True)
            self._repeat_spin.setValue(max(0, self._config.repeat_cycle_minutes))
            self._repeat_spin.blockSignals(False)

        logs = self._service.load_recent_activity()
        self._logs_table.set_rows(
            [
                (
                    entry.created_at or "",
                    entry.module,
                    entry.level,
                    entry.message,
                )
                for entry in logs
            ]
        )
