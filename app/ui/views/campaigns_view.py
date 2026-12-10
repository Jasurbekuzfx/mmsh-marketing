"""Advertising Campaigns Dashboard & Execution Monitor view."""

from __future__ import annotations

import os
import threading
from typing import Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.services.campaign_service import (
    CampaignService,
    CampaignValidationError,
    ExecutionResult,
)
from app.services.telegram_service import TelegramService
from app.services.template_service import TemplateService
from app.ui.views.campaign_dialog import CampaignDialog, CampaignPreviewDialog
from app.ui.widgets.stat_card import StatCard


class _CampaignWorker(QThread):
    progress = Signal(int, int, str)
    finished_result = Signal(object)
    failed = Signal(object)

    def __init__(
        self,
        service: CampaignService,
        campaign_id: int,
        api_id: Optional[int],
        api_hash: Optional[str],
        stop_event: threading.Event,
        pause_event: threading.Event,
    ) -> None:
        super().__init__()
        self._service = service
        self._campaign_id = campaign_id
        self._api_id = api_id
        self._api_hash = api_hash
        self._stop_event = stop_event
        self._pause_event = pause_event

    def run(self) -> None:
        try:
            camp = self._service.get_campaign(self._campaign_id)
            delay_s = float(camp.interval_seconds) if camp else 0.0
            res = self._service.execute_campaign(
                self._campaign_id,
                api_id=self._api_id,
                api_hash=self._api_hash,
                stop_event=self._stop_event,
                pause_event=self._pause_event,
                delay_seconds=delay_s,
                on_progress=lambda i, t, msg: self.progress.emit(i, t, msg),
            )
            self.finished_result.emit(res)
        except Exception as exc:
            self.failed.emit(exc)


class CampaignsView(QWidget):
    """Campaigns Dashboard, Execution Monitor, and Emergency Stop controls."""

    view_history_requested = Signal(int)

    def __init__(
        self,
        campaign_service: CampaignService,
        telegram_service: TelegramService,
        template_service: TemplateService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = campaign_service
        self._tg_service = telegram_service
        self._tpl_service = template_service

        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._worker: Optional[_CampaignWorker] = None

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

        # Top Header + Emergency Stop
        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Advertising Campaigns")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Controlled, permission-checked campaign dispatch with FloodWait protection"
        )
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        self._emergency_btn = QPushButton("EMERGENCY STOP")
        self._emergency_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._emergency_btn.setStyleSheet(
            "background-color: #DC2626; color: #FFFFFF; border: none; "
            "border-radius: 8px; padding: 9px 16px; font-weight: 700;"
        )
        self._emergency_btn.clicked.connect(self._on_emergency_stop)
        header.addWidget(self._emergency_btn)

        create_btn = QPushButton("+ Create Campaign")
        create_btn.setObjectName("PrimaryButton")
        create_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        create_btn.clicked.connect(self._on_create)
        header.addWidget(create_btn)
        root.addLayout(header)

        # KPI Cards
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(12)
        self._kpi_total = StatCard("Total Campaigns", "0", "Configured campaigns", "Campaigns")
        self._kpi_running = StatCard("Running", "0", "Currently dispatching", "Active")
        self._kpi_sent = StatCard("Messages Sent", "0", "Recorded SENT dispatches", "History")
        self._kpi_review = StatCard("Review Required", "0", "Paused by FloodWait/limits", "Safety")
        for idx, card in enumerate(
            (self._kpi_total, self._kpi_running, self._kpi_sent, self._kpi_review)
        ):
            kpi_grid.addWidget(card, 0, idx)
            kpi_grid.setColumnStretch(idx, 1)
        root.addLayout(kpi_grid)

        # Campaigns Table Card
        table_card = QFrame()
        table_card.setObjectName("PanelCard")
        t_layout = QVBoxLayout(table_card)
        t_layout.setContentsMargins(18, 16, 18, 16)
        t_layout.setSpacing(10)

        actions = QHBoxLayout()
        for label, slot, is_primary in (
            ("Edit", self._on_edit, False),
            ("Duplicate", self._on_duplicate, False),
            ("Preview", self._on_preview, False),
            ("Start", self._on_start, True),
            ("Pause", self._on_pause, False),
            ("Stop", self._on_stop, False),
            ("Clear Review", self._on_clear_review, False),
            ("View History", self._on_view_history, False),
        ):
            btn = QPushButton(label)
            btn.setObjectName("PrimaryButton" if is_primary else "SecondaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(slot)
            actions.addWidget(btn)
        actions.addStretch(1)
        t_layout.addLayout(actions)

        self._table = QTableWidget(0, 8)
        self._table.setHorizontalHeaderLabels(
            [
                "ID",
                "Campaign Name",
                "Account ID",
                "Template ID",
                "Status",
                "Manual Review",
                "Created",
                "Last Executed",
            ]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setMinimumHeight(230)
        t_layout.addWidget(self._table)
        root.addWidget(table_card)

        # Execution Monitor Card
        mon_card = QFrame()
        mon_card.setObjectName("PanelCard")
        mon_layout = QVBoxLayout(mon_card)
        mon_layout.setContentsMargins(18, 16, 18, 16)
        mon_layout.setSpacing(10)

        mon_header = QHBoxLayout()
        mon_title = QLabel("Campaign Execution Monitor")
        mon_title.setObjectName("SectionTitle")
        self._mon_status = QLabel("Idle")
        self._mon_status.setObjectName("BadgeAccent")
        mon_header.addWidget(mon_title)
        mon_header.addStretch(1)
        mon_header.addWidget(self._mon_status)
        mon_layout.addLayout(mon_header)

        self._progress = QProgressBar()
        self._progress.setValue(0)
        mon_layout.addWidget(self._progress)

        self._mon_log = QPlainTextEdit()
        self._mon_log.setReadOnly(True)
        self._mon_log.setMaximumHeight(140)
        self._mon_log.setPlaceholderText("Live dispatch events will appear here during campaign execution...")
        mon_layout.addWidget(self._mon_log)

        root.addWidget(mon_card)
        scroll.setWidget(container)
        outer.addWidget(scroll)

    def _selected_campaign_id(self) -> Optional[int]:
        row = self._table.currentRow()
        if row < 0:
            return None
        item = self._table.item(row, 0)
        return int(item.text()) if item and item.text().isdigit() else None

    def _on_create(self) -> None:
        dlg = CampaignDialog(self._service, self._tg_service, self._tpl_service, parent=self)
        if dlg.exec():
            self.refresh()

    def _on_edit(self) -> None:
        cid = self._selected_campaign_id()
        if cid is None:
            QMessageBox.information(self, "No Selection", "Select a campaign to edit.")
            return
        camp = self._service.get_campaign(cid)
        if camp is None:
            return
        dlg = CampaignDialog(self._service, self._tg_service, self._tpl_service, existing=camp, parent=self)
        if dlg.exec():
            self.refresh()

    def _on_duplicate(self) -> None:
        cid = self._selected_campaign_id()
        if cid is None:
            QMessageBox.information(self, "No Selection", "Select a campaign to duplicate.")
            return
        self._service.duplicate_campaign(cid)
        self.refresh()

    def _on_preview(self) -> None:
        cid = self._selected_campaign_id()
        if cid is None:
            QMessageBox.information(self, "No Selection", "Select a campaign to preview.")
            return
        try:
            preview = self._service.preview_campaign(cid)
        except CampaignValidationError as exc:
            QMessageBox.warning(self, "Preview Unavailable", str(exc))
            return
        CampaignPreviewDialog(preview, confirm_mode=False, parent=self).exec()

    def _on_start(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            QMessageBox.warning(self, "Execution Active", "Another campaign is currently running.")
            return
        cid = self._selected_campaign_id()
        if cid is None:
            QMessageBox.information(self, "No Selection", "Select a campaign to start.")
            return
        try:
            preview = self._service.preview_campaign(cid)
        except CampaignValidationError as exc:
            QMessageBox.warning(self, "Cannot Start", str(exc))
            return

        if preview.campaign.requires_manual_review:
            QMessageBox.warning(
                self,
                "Manual Review Required",
                f"This campaign was paused due to a safety limit:\n{preview.campaign.pause_reason}\n\n"
                "Review the Sending History and click 'Clear Review' before resuming.",
            )
            return

        confirm_dlg = CampaignPreviewDialog(preview, confirm_mode=True, parent=self)
        if not confirm_dlg.exec():
            return

        env_id = os.environ.get("TELEGRAM_API_ID", "").strip()
        api_id = int(env_id) if env_id.isdigit() else None
        api_hash = os.environ.get("TELEGRAM_API_HASH", "").strip() or None

        self._stop_event.clear()
        self._pause_event.clear()
        self._progress.setValue(0)
        self._mon_log.clear()
        self._mon_status.setText(f"Running #{cid}")

        self._worker = _CampaignWorker(
            self._service, cid, api_id, api_hash, self._stop_event, self._pause_event
        )
        self._worker.progress.connect(self._on_worker_progress)
        self._worker.finished_result.connect(self._on_worker_finished)
        self._worker.failed.connect(self._on_worker_failed)
        self._worker.start()
        self.refresh()

    def _on_worker_progress(self, idx: int, total: int, msg: str) -> None:
        pct = int((idx / max(1, total)) * 100)
        self._progress.setValue(pct)
        self._mon_log.appendPlainText(msg)

    def _on_worker_finished(self, res: ExecutionResult) -> None:
        self._mon_status.setText(res.final_status)
        self._mon_log.appendPlainText(
            f"Finished: status={res.final_status}, sent={res.sent_count}, "
            f"skipped={res.skipped_count}, failed={res.failed_count}"
        )
        if res.paused_reason:
            self._mon_log.appendPlainText(f"Reason: {res.paused_reason}")
        self.refresh()

    def _on_worker_failed(self, exc: Exception) -> None:
        self._mon_status.setText("Error")
        self._mon_log.appendPlainText(f"Error: {exc}")
        QMessageBox.warning(self, "Campaign Execution Error", str(exc))
        self.refresh()

    def _on_pause(self) -> None:
        self._pause_event.set()
        cid = self._selected_campaign_id()
        if cid is not None:
            self._service.pause_campaign(cid)
            self.refresh()

    def _on_stop(self) -> None:
        self._stop_event.set()
        cid = self._selected_campaign_id()
        if cid is not None:
            self._service.stop_campaign(cid)
            self.refresh()

    def _on_clear_review(self) -> None:
        cid = self._selected_campaign_id()
        if cid is None:
            return
        self._service.clear_manual_review(cid)
        self.refresh()

    def _on_emergency_stop(self) -> None:
        self._stop_event.set()
        for c in self._service.list_campaigns():
            if c.status == "RUNNING" and c.id is not None:
                self._service.stop_campaign(c.id, reason="Global Emergency Stop")
        self._mon_status.setText("EMERGENCY STOPPED")
        self._mon_log.appendPlainText("GLOBAL EMERGENCY STOP TRIGGERED.")
        self.refresh()

    def _on_view_history(self) -> None:
        cid = self._selected_campaign_id()
        if cid is not None:
            self.view_history_requested.emit(cid)

    def refresh(self) -> None:
        campaigns = self._service.list_campaigns()
        history = self._service.list_history()
        sent_total = sum(1 for h in history if h.status == "SENT")
        running_cnt = sum(1 for c in campaigns if c.status == "RUNNING")
        review_cnt = sum(1 for c in campaigns if c.requires_manual_review)

        self._kpi_total.update_data(str(len(campaigns)), "Configured campaigns")
        self._kpi_running.update_data(str(running_cnt), "Currently dispatching")
        self._kpi_sent.update_data(str(sent_total), "Total SENT dispatches")
        self._kpi_review.update_data(str(review_cnt), "Paused by safety limits")

        self._table.setRowCount(len(campaigns))
        for r_idx, c in enumerate(campaigns):
            vals = [
                str(c.id or ""),
                c.name,
                str(c.account_id or "—"),
                str(c.template_id or "—"),
                c.status,
                "YES — Review" if c.requires_manual_review else "No",
                c.created_at or "",
                c.last_executed_at or "Never",
            ]
            for c_idx, val in enumerate(vals):
                self._table.setItem(r_idx, c_idx, QTableWidgetItem(val))
