"""MMSH Board integration view for fetching active loads and creating Telegram campaigns."""

from __future__ import annotations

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
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.config import AppConfig
from app.services.board_sync_service import BoardSyncService
from app.services.campaign_service import CampaignService, CampaignValidationError
from app.services.telegram_service import TelegramService
from app.services.template_service import TemplateService
from app.ui.views.campaign_dialog import CampaignPreviewDialog


class _BoardWorker(QThread):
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
    """Fetch active cargos from MMSH Board and turn them into controlled Telegram campaigns."""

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
        title = QLabel("MMSH Board Sync")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Pull active loads from MMSH BOARD (/api/cargos/board) and distribute via Telegram campaigns"
        )
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        self._conn_badge = QLabel("Not Checked")
        self._conn_badge.setObjectName("BadgeAccent")
        header.addWidget(self._conn_badge)
        root.addLayout(header)

        # Connection & Defaults Card
        conn_card = QFrame()
        conn_card.setObjectName("PanelCard")
        grid = QGridLayout(conn_card)
        grid.setContentsMargins(18, 16, 18, 16)
        grid.setSpacing(10)

        self._url_input = QLineEdit(self._config.mmsh_board_url)
        self._url_input.setPlaceholderText("http://localhost:4000 or https://your-mmsh-board-url")

        self._test_btn = QPushButton("Test Connection")
        self._test_btn.setObjectName("SecondaryButton")
        self._test_btn.clicked.connect(self._on_test_connection)

        self._fetch_btn = QPushButton("Fetch Active Loads")
        self._fetch_btn.setObjectName("PrimaryButton")
        self._fetch_btn.clicked.connect(self._on_fetch_loads)

        self._account_combo = QComboBox()
        self._template_combo = QComboBox()
        self._status_filter = QComboBox()
        self._status_filter.addItems(["ALL", "NEW", "CAMPAIGN_CREATED", "DISTRIBUTED", "SKIPPED"])
        self._status_filter.currentTextChanged.connect(self.refresh)

        grid.addWidget(QLabel("MMSH Board URL:"), 0, 0)
        grid.addWidget(self._url_input, 0, 1, 1, 3)
        grid.addWidget(self._test_btn, 0, 4)
        grid.addWidget(self._fetch_btn, 0, 5)

        grid.addWidget(QLabel("Default Account:"), 1, 0)
        grid.addWidget(self._account_combo, 1, 1)
        grid.addWidget(QLabel("Default Template:"), 1, 2)
        grid.addWidget(self._template_combo, 1, 3)
        grid.addWidget(QLabel("Filter:"), 1, 4)
        grid.addWidget(self._status_filter, 1, 5)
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
        actions.addStretch(1)

        create_camp_btn = QPushButton("Create Campaign for Selected")
        create_camp_btn.setObjectName("PrimaryButton")
        create_camp_btn.clicked.connect(self._on_create_campaign)

        preview_btn = QPushButton("Create & Preview")
        preview_btn.setObjectName("SecondaryButton")
        preview_btn.clicked.connect(lambda: self._on_create_campaign(preview_after=True))

        skip_btn = QPushButton("Mark Skipped")
        skip_btn.setObjectName("SecondaryButton")
        skip_btn.clicked.connect(self._on_skip_selected)

        for b in (create_camp_btn, preview_btn, skip_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            actions.addWidget(b)
        t_lay.addLayout(actions)

        self._table = QTableWidget(0, 10)
        self._table.setHorizontalHeaderLabels(
            [
                "Board ID",
                "Code",
                "Origin",
                "Destination",
                "Cargo",
                "Truck",
                "Weight",
                "Price",
                "Loading Date",
                "Status / Campaign",
            ]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setMinimumHeight(320)
        t_lay.addWidget(self._table)

        note = QLabel(
            "Note: Campaigns created from MMSH Board use your selected & promotional-permitted groups from Groups Manager."
        )
        note.setObjectName("MutedLabel")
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
        self._conn_badge.setText("Connection Error")
        QMessageBox.warning(self, "MMSH Board Error", str(exc))

    def _selected_board_id(self) -> Optional[str]:
        row = self._table.currentRow()
        if row < 0:
            return None
        item = self._table.item(row, 0)
        return item.text() if item else None

    def _on_create_campaign(self, preview_after: bool = False) -> None:
        bid = self._selected_board_id()
        if not bid:
            QMessageBox.information(self, "No Selection", "Select a load row first.")
            return
        acc_id = self._account_combo.currentData()
        tpl_id = self._template_combo.currentData()
        try:
            camp = self._service.create_campaign_for_load(
                bid,
                account_id=acc_id,
                template_id=tpl_id,
            )
        except CampaignValidationError as exc:
            QMessageBox.warning(self, "Campaign Validation", str(exc))
            return

        self.refresh()
        if camp.id is not None:
            self.campaign_created.emit(camp.id)
            if preview_after:
                preview = self._campaigns.preview_campaign(camp.id)
                CampaignPreviewDialog(preview, confirm_mode=False, parent=self).exec()
            else:
                QMessageBox.information(
                    self,
                    "Campaign Created",
                    f"Created campaign '{camp.name}' (#{camp.id}). You can review and start it in Advertising Campaigns.",
                )

    def _on_skip_selected(self) -> None:
        bid = self._selected_board_id()
        if bid:
            self._service.mark_skipped(bid)
            self.refresh()

    def refresh(self) -> None:
        prev_acc = self._account_combo.currentData()
        self._account_combo.clear()
        for a in self._tg.list_accounts():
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
        self._table.setRowCount(len(loads))
        for r_idx, item in enumerate(loads):
            status_str = (
                f"{item.status} (#{item.campaign_id})"
                if item.campaign_id is not None
                else item.status
            )
            vals = [
                item.board_cargo_id,
                item.code,
                item.origin,
                item.destination,
                item.cargo_type,
                item.truck_type,
                item.weight,
                item.price or "—",
                item.loading_date,
                status_str,
            ]
            for c_idx, val in enumerate(vals):
                self._table.setItem(r_idx, c_idx, QTableWidgetItem(val))
