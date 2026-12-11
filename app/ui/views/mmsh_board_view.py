"""MMSH Board integration view for fetching active loads, combining, overriding contact, and 1-click distributing."""

from __future__ import annotations

import os
import threading
from typing import Callable, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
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
from app.services.telegram_service import TelegramService
from app.services.template_service import TemplateService
from app.ui.views.campaign_dialog import CampaignPreviewDialog


class _BoardWorker(QThread):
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


class MMSHBoardView(QWidget):
    """Fetch active cargos from MMSH Board, combine selected loads, override contact, and distribute."""

    campaign_created = Signal(int)

    def __init__(
        self,
        config: AppConfig,
        board_service: BoardSyncService,
        telegram_service: TelegramService,
        template_service: TemplateService,
        campaign_service: CampaignService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._service = board_service
        self._tg = telegram_service
        self._tpl = template_service
        self._campaigns = campaign_service
        self._worker: Optional[_BoardWorker] = None
        self._stop_event = threading.Event()
        self._populating_table = False

        # Ensure a ready-to-use default template exists on first launch
        self._tpl.ensure_default_template()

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
        title = QLabel("MMSH Board — Tezkor Yuk Tarqatish")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Yuklarni tanlang, birlashtiring, o'z raqamingizni kiriting va 1 klikda Telegram guruhlarga tarqating"
        )
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        self._groups_badge = QLabel("0 guruh tanlangan")
        self._groups_badge.setObjectName("BadgeAccent")
        header.addWidget(self._groups_badge)

        self._conn_badge = QLabel("Tayyor")
        self._conn_badge.setObjectName("BadgeAccent")
        header.addWidget(self._conn_badge)

        self._server_toggle_btn = QPushButton("Server")
        self._server_toggle_btn.setObjectName("SecondaryButton")
        self._server_toggle_btn.setCheckable(True)
        self._server_toggle_btn.toggled.connect(lambda ch: self._server_row.setVisible(ch))
        header.addWidget(self._server_toggle_btn)
        root.addLayout(header)

        # Connection & Dispatch Settings Card
        conn_card = QFrame()
        conn_card.setObjectName("PanelCard")
        card_v = QVBoxLayout(conn_card)
        card_v.setContentsMargins(18, 16, 18, 16)
        card_v.setSpacing(10)

        # Hidden Server URL row (pre-configured to https://mmsh-board-backend.onrender.com)
        self._server_row = QWidget()
        self._server_row.setVisible(False)
        srv_lay = QHBoxLayout(self._server_row)
        srv_lay.setContentsMargins(0, 0, 0, 0)
        self._url_input = QLineEdit(self._config.mmsh_board_url)
        self._test_btn = QPushButton("Test Connection")
        self._test_btn.setObjectName("SecondaryButton")
        self._test_btn.clicked.connect(self._on_test_connection)
        srv_lay.addWidget(QLabel("Backend API:"))
        srv_lay.addWidget(self._url_input, 1)
        srv_lay.addWidget(self._test_btn)
        card_v.addWidget(self._server_row)

        grid = QGridLayout()
        grid.setSpacing(10)

        self._fetch_btn = QPushButton("Yuklarni yangilash")
        self._fetch_btn.setObjectName("PrimaryButton")
        self._fetch_btn.clicked.connect(self._on_fetch_loads)

        self._account_combo = QComboBox()
        self._template_combo = QComboBox()
        self._status_filter = QComboBox()
        self._status_filter.addItems(["ALL", "NEW", "CAMPAIGN_CREATED", "DISTRIBUTED", "SKIPPED"])
        self._status_filter.currentTextChanged.connect(self.refresh)

        self._contact_input = QLineEdit(self._config.custom_contact_phone)
        self._contact_input.setPlaceholderText(
            "+998901234567 — O'z telefon raqamingiz (bo'sh qolsa yukdagi raqam qoladi)"
        )
        self._contact_input.editingFinished.connect(self._save_contact_phone)

        self._interval_spin = QSpinBox()
        self._interval_spin.setRange(0, 60)
        self._interval_spin.setSpecialValueText("Tezkor (birdan)")
        self._interval_spin.setValue(max(0, self._config.group_interval_minutes))
        self._interval_spin.setSuffix(" daq")
        self._interval_spin.setToolTip("Har bir guruhga yuborilgandan keyin keyingi guruhgacha kutish vaqti (0 = birdaniga tez)")
        self._interval_spin.valueChanged.connect(self._save_interval_minutes)

        self._repeat_spin = QSpinBox()
        self._repeat_spin.setRange(0, 1440)
        self._repeat_spin.setValue(max(0, self._config.repeat_cycle_minutes))
        self._repeat_spin.setSpecialValueText("1 marta")
        self._repeat_spin.setSuffix(" daq")
        self._repeat_spin.setToolTip("Barcha guruhlarga yuborib bo'lgach, o'sha guruhlarga qayta tashlash oralig'i (0 = faqat 1 marta)")
        self._repeat_spin.valueChanged.connect(self._save_repeat_minutes)

        grid.addWidget(QLabel("Telegram Hisob:"), 0, 0)
        grid.addWidget(self._account_combo, 0, 1)
        grid.addWidget(QLabel("Shablon:"), 0, 2)
        grid.addWidget(self._template_combo, 0, 3)
        grid.addWidget(self._status_filter, 0, 4)
        grid.addWidget(self._fetch_btn, 0, 5)

        grid.addWidget(QLabel("Sizning raqamingiz:"), 1, 0)
        grid.addWidget(self._contact_input, 1, 1)
        grid.addWidget(QLabel("Guruh oralig'i:"), 1, 2)
        grid.addWidget(self._interval_spin, 1, 3)
        grid.addWidget(QLabel("Qayta tarqatish:"), 1, 4)
        grid.addWidget(self._repeat_spin, 1, 5)

        card_v.addLayout(grid)
        root.addWidget(conn_card)

        # Loads Table Card
        table_card = QFrame()
        table_card.setObjectName("PanelCard")
        t_lay = QVBoxLayout(table_card)
        t_lay.setContentsMargins(18, 16, 18, 16)
        t_lay.setSpacing(10)

        actions = QHBoxLayout()
        self._count_lbl = QLabel("0 loads")
        self._count_lbl.setObjectName("SectionTitle")
        actions.addWidget(self._count_lbl)

        sel_all_btn = QPushButton("Select All")
        sel_all_btn.setObjectName("SecondaryButton")
        sel_all_btn.clicked.connect(lambda: self._set_all_checked(True))

        clear_sel_btn = QPushButton("Clear")
        clear_sel_btn.setObjectName("SecondaryButton")
        clear_sel_btn.clicked.connect(lambda: self._set_all_checked(False))

        actions.addWidget(sel_all_btn)
        actions.addWidget(clear_sel_btn)
        actions.addStretch(1)

        self._distribute_btn = QPushButton("Tanlangan yuklarni birlashtirib tarqatish")
        self._distribute_btn.setObjectName("PrimaryButton")
        self._distribute_btn.clicked.connect(self._on_combine_and_distribute)

        self._stop_btn = QPushButton("To'xtatish (STOP)")
        self._stop_btn.setStyleSheet(
            "background-color: #DC2626; color: #FFFFFF; border: none; "
            "border-radius: 8px; padding: 7px 14px; font-weight: 700;"
        )
        self._stop_btn.setEnabled(False)
        self._stop_btn.clicked.connect(self._on_stop_dispatch)

        draft_btn = QPushButton("Save Draft Only")
        draft_btn.setObjectName("SecondaryButton")
        draft_btn.clicked.connect(self._on_create_draft_only)

        skip_btn = QPushButton("Mark Skipped")
        skip_btn.setObjectName("SecondaryButton")
        skip_btn.clicked.connect(self._on_skip_selected)

        for b in (self._distribute_btn, self._stop_btn, draft_btn, skip_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            actions.addWidget(b)
        t_lay.addLayout(actions)

        self._live_status_lbl = QLabel("")
        self._live_status_lbl.setObjectName("BadgeAccent")
        self._live_status_lbl.setVisible(False)
        t_lay.addWidget(self._live_status_lbl)

        self._table = QTableWidget(0, 11)
        self._table.setHorizontalHeaderLabels(
            [
                "Tanlash",
                "Code",
                "Origin",
                "Destination",
                "Cargo",
                "Truck",
                "Weight",
                "Price",
                "Loading Date",
                "Original Phone",
                "Status",
            ]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setMinimumHeight(320)
        self._table.itemChanged.connect(self._on_table_item_changed)
        t_lay.addWidget(self._table)

        note = QLabel(
            "Eslatma: Tarqatish uchun Groups Manager bo'limida kamida 1 ta guruhni belgilab qo'ying. "
            "Bir nechta yukni belgilab 'Tanlangan yuklarni birlashtirib tarqatish' bossangiz, barchasi bitta reklama xabariga birlashtirilib siz kiritgan raqam bilan yuboriladi."
        )
        note.setObjectName("MutedLabel")
        note.setWordWrap(True)
        t_lay.addWidget(note)

        root.addWidget(table_card, 1)
        scroll.setWidget(container)
        outer.addWidget(scroll)

    def _save_url(self) -> str:
        url = self._url_input.text().strip()
        if url and url != self._config.mmsh_board_url:
            self._config.mmsh_board_url = url
            self._config.save()
        return url

    def _save_contact_phone(self) -> str:
        phone = self._contact_input.text().strip()
        if phone != self._config.custom_contact_phone:
            self._config.custom_contact_phone = phone
            self._config.save()
        return phone

    def _save_interval_minutes(self, value: int) -> None:
        if value != self._config.group_interval_minutes:
            self._config.group_interval_minutes = int(value)
            self._config.save()

    def _save_repeat_minutes(self, value: int) -> None:
        if value != self._config.repeat_cycle_minutes:
            self._config.repeat_cycle_minutes = int(value)
            self._config.save()

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if self._populating_table or item.column() != 0:
            return
        bid = item.data(Qt.ItemDataRole.UserRole)
        if bid:
            self._service.set_cargo_selected(str(bid), item.checkState() == Qt.CheckState.Checked)

    def _set_all_checked(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        ids: list[str] = []
        self._populating_table = True
        try:
            for r in range(self._table.rowCount()):
                item = self._table.item(r, 0)
                if item is not None:
                    item.setCheckState(state)
                    bid = item.data(Qt.ItemDataRole.UserRole)
                    if bid:
                        ids.append(str(bid))
        finally:
            self._populating_table = False
        self._service.set_cargos_selected(ids, checked)

    def _checked_board_ids(self) -> list[str]:
        ids: list[str] = []
        for r in range(self._table.rowCount()):
            item = self._table.item(r, 0)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                bid = item.data(Qt.ItemDataRole.UserRole)
                if bid:
                    ids.append(str(bid))
        if not ids:
            row = self._table.currentRow()
            if row >= 0:
                item = self._table.item(row, 0)
                if item is not None and item.data(Qt.ItemDataRole.UserRole):
                    ids.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return ids

    def _on_test_connection(self) -> None:
        url = self._save_url()
        self._test_btn.setEnabled(False)
        self._conn_badge.setText("Checking...")

        self._worker = _BoardWorker(lambda: self._service.test_connection(url), self)
        self._worker.succeeded.connect(self._on_test_ok)
        self._worker.failed.connect(self._on_worker_err)
        self._worker.start()

    def _on_test_ok(self, data: dict) -> None:
        self._test_btn.setEnabled(True)
        status = data.get("status", "ok")
        self._conn_badge.setText(f"Connected ({status})")
        QMessageBox.information(
            self,
            "MMSH Board Connected",
            f"Service: {data.get('service', 'MMSH BOARD API')}\nStatus: {status}",
        )

    def _on_fetch_loads(self) -> None:
        url = self._save_url()
        self._fetch_btn.setEnabled(False)
        self._conn_badge.setText("Fetching...")

        self._worker = _BoardWorker(lambda: self._service.sync_loads(url), self)
        self._worker.succeeded.connect(self._on_fetch_ok)
        self._worker.failed.connect(self._on_worker_err)
        self._worker.start()

    def _on_fetch_ok(self, res: tuple[int, int]) -> None:
        total, added = res
        self._fetch_btn.setEnabled(True)
        self._conn_badge.setText(f"Synced ({total} active)")
        self.refresh()
        QMessageBox.information(
            self,
            "MMSH Board Sync Complete",
            f"Fetched {total} active loads ({added} new).",
        )

    def _on_worker_err(self, exc: Exception) -> None:
        self._test_btn.setEnabled(True)
        self._fetch_btn.setEnabled(True)
        self._distribute_btn.setEnabled(True)
        self._conn_badge.setText("Error")
        QMessageBox.warning(self, "MMSH Board Error", str(exc))

    def _on_create_draft_only(self) -> None:
        bids = self._checked_board_ids()
        if not bids:
            QMessageBox.information(self, "No Selection", "Kamida bitta yukni belgilang.")
            return
        contact = self._save_contact_phone()
        interval_min = self._interval_spin.value()
        try:
            camp = self._service.create_combined_campaign_for_loads(
                bids,
                account_id=self._account_combo.currentData(),
                template_id=self._template_combo.currentData(),
                contact_override=contact,
                interval_minutes=interval_min,
            )
        except CampaignValidationError as exc:
            QMessageBox.warning(self, "Validation", str(exc))
            return
        self.refresh()
        if camp.id is not None:
            self.campaign_created.emit(camp.id)
            QMessageBox.information(self, "Draft Saved", f"Kampaniya yaratildi: {camp.name}")

    def _on_combine_and_distribute(self) -> None:
        bids = self._checked_board_ids()
        if not bids:
            QMessageBox.information(self, "Yuk tanlanmagan", "Kamida bitta yukni belgilang.")
            return
        contact = self._save_contact_phone()
        interval_min = self._interval_spin.value()
        try:
            camp = self._service.create_combined_campaign_for_loads(
                bids,
                account_id=self._account_combo.currentData(),
                template_id=self._template_combo.currentData(),
                contact_override=contact,
                interval_minutes=interval_min,
            )
            preview = self._campaigns.preview_campaign(camp.id)
        except CampaignValidationError as exc:
            QMessageBox.warning(self, "Tarqatishga tayyor emas", str(exc))
            return

        if not preview.eligible_groups:
            QMessageBox.warning(
                self,
                "Guruh tanlanmagan",
                "Yuborish uchun mos guruh yo'q.\n\n"
                "Groups Manager bo'limiga o'tib, kerakli guruhlarni 'Select / Deselect' tugmasi bilan belgilang.",
            )
            return

        dlg = CampaignPreviewDialog(preview, confirm_mode=True, parent=self)
        if not dlg.exec():
            return

        self._stop_event.clear()
        self._distribute_btn.setEnabled(False)
        self._stop_btn.setEnabled(True)
        self._distribute_btn.setText("Yuborilmoqda...")
        self._live_status_lbl.setText("Tarqatish boshlanmoqda...")
        self._live_status_lbl.setVisible(True)

        env_id = os.environ.get("TELEGRAM_API_ID", "").strip()
        api_id = int(env_id) if env_id.isdigit() else None
        api_hash = os.environ.get("TELEGRAM_API_HASH", "").strip() or None

        repeat_min = self._repeat_spin.value()
        account_id = self._account_combo.currentData()
        template_id = self._template_combo.currentData()

        def _dispatch() -> ExecutionResult:
            current_camp = camp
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
                    self._service.mark_distributed(bids)
                if repeat_min <= 0 or res.final_status in ("PAUSED", "STOPPED") or self._stop_event.is_set():
                    break
                if self._worker:
                    self._worker.progress.emit(100, 100, f"Sikl tugadi. {repeat_min} daqdan keyin qayta tarqatiladi...")
                if self._stop_event.wait(timeout=float(repeat_min * 60)):
                    break
                current_camp = self._service.create_combined_campaign_for_loads(
                    bids,
                    account_id=account_id,
                    template_id=template_id,
                    contact_override=contact,
                    interval_minutes=interval_min,
                )
            return last_res

        self._worker = _BoardWorker(_dispatch, self)
        self._worker.progress.connect(self._on_dispatch_progress)
        self._worker.succeeded.connect(self._on_dispatch_done)
        self._worker.failed.connect(self._on_worker_err)
        self._worker.start()

    def _on_dispatch_progress(self, idx: int, total: int, msg: str) -> None:
        self._live_status_lbl.setText(f"[{idx}/{total}] {msg}")
        self._live_status_lbl.setVisible(True)

    def _on_stop_dispatch(self) -> None:
        self._stop_event.set()
        self._stop_btn.setEnabled(False)
        self._live_status_lbl.setText("To'xtatilmoqda...")

    def _on_dispatch_done(self, res: ExecutionResult) -> None:
        self._distribute_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)
        self._distribute_btn.setText("Tanlangan yuklarni birlashtirib tarqatish")
        self._live_status_lbl.setText(
            f"Yakunlandi: {res.final_status} | Yuborildi: {res.sent_count} | Xato: {res.failed_count}"
        )
        self.refresh()
        self.campaign_created.emit(res.campaign_id)
        msg = (
            f"Holat: {res.final_status}\n"
            f"Yuborildi: {res.sent_count}\n"
            f"O'tkazib yuborildi: {res.skipped_count}\n"
            f"Xato: {res.failed_count}"
        )
        if res.paused_reason:
            msg += f"\n\nSabab: {res.paused_reason}"
        QMessageBox.information(self, "Tarqatish yakunlandi", msg)

    def _on_skip_selected(self) -> None:
        for bid in self._checked_board_ids():
            self._service.mark_skipped(bid)
        self.refresh()

    def refresh(self) -> None:
        eligible_cnt = len(self._service.get_eligible_groups())
        self._groups_badge.setText(f"{eligible_cnt} guruh tanlangan")

        prev_acc = self._account_combo.currentData()
        self._account_combo.clear()
        accounts = sorted(
            self._tg.list_accounts(),
            key=lambda a: (0 if a.status == "connected" else 1, -(a.id or 0)),
        )
        for a in accounts:
            self._account_combo.addItem(f"{a.full_name or a.label} ({a.phone_masked})", a.id)
        if prev_acc is not None:
            idx = self._account_combo.findData(prev_acc)
            if idx >= 0:
                self._account_combo.setCurrentIndex(idx)

        prev_tpl = self._template_combo.currentData()
        self._template_combo.clear()
        for t in self._tpl.list_templates():
            self._template_combo.addItem(f"{t.name} ({t.category})", t.id)
        if prev_tpl is not None:
            idx = self._template_combo.findData(prev_tpl)
            if idx >= 0:
                self._template_combo.setCurrentIndex(idx)

        loads = self._service.list_loads(self._status_filter.currentText())
        self._count_lbl.setText(f"{len(loads)} loads")
        self._populating_table = True
        try:
            self._table.setRowCount(len(loads))
            for r_idx, item in enumerate(loads):
                chk_item = QTableWidgetItem()
                chk_item.setFlags(
                    Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                )
                chk_item.setCheckState(
                    Qt.CheckState.Checked if item.is_selected else Qt.CheckState.Unchecked
                )
                chk_item.setData(Qt.ItemDataRole.UserRole, item.board_cargo_id)
                self._table.setItem(r_idx, 0, chk_item)

                status_str = (
                    f"{item.status} (#{item.campaign_id})"
                    if item.campaign_id is not None
                    else item.status
                )
                vals = [
                    item.code,
                    item.origin,
                    item.destination,
                    item.cargo_type,
                    item.truck_type,
                    item.weight,
                    item.price or "—",
                    item.loading_date,
                    item.phone,
                    status_str,
                ]
                for c_idx, val in enumerate(vals, start=1):
                    self._table.setItem(r_idx, c_idx, QTableWidgetItem(val))
        finally:
            self._populating_table = False
