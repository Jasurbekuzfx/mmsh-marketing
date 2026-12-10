"""Sending History audit trail view."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.services.campaign_service import CampaignService


class SendingHistoryView(QWidget):
    """Displays full local dispatch audit log with campaign and status filtering."""

    def __init__(
        self,
        campaign_service: CampaignService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = campaign_service
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(16)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Sending History")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Audit log of campaign dispatches, message IDs, skipped groups, and safety pauses"
        )
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.setObjectName("PrimaryButton")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self.refresh)
        header.addWidget(refresh_btn)
        root.addLayout(header)

        filter_card = QFrame()
        filter_card.setObjectName("PanelCard")
        f_row = QHBoxLayout(filter_card)
        f_row.setContentsMargins(16, 12, 16, 12)
        f_row.setSpacing(10)

        self._campaign_filter = QComboBox()
        self._campaign_filter.setMinimumWidth(200)
        self._status_filter = QComboBox()
        self._status_filter.addItems(["ALL", "PENDING", "SENT", "FAILED", "SKIPPED", "PAUSED"])
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search group name, error code, or detail...")

        apply_btn = QPushButton("Filter")
        apply_btn.setObjectName("PrimaryButton")
        apply_btn.clicked.connect(self.refresh)

        f_row.addWidget(QLabel("Campaign:"))
        f_row.addWidget(self._campaign_filter)
        f_row.addWidget(QLabel("Status:"))
        f_row.addWidget(self._status_filter)
        f_row.addWidget(self._search, 1)
        f_row.addWidget(apply_btn)
        root.addWidget(filter_card)

        table_card = QFrame()
        table_card.setObjectName("PanelCard")
        t_layout = QVBoxLayout(table_card)
        t_layout.setContentsMargins(18, 16, 18, 16)

        self._table = QTableWidget(0, 9)
        self._table.setHorizontalHeaderLabels(
            [
                "ID",
                "Campaign ID",
                "Group ID",
                "Group Name",
                "Account ID",
                "Message ID",
                "Timestamp",
                "Status",
                "Error / Details",
            ]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setStretchLastSection(True)
        t_layout.addWidget(self._table)
        root.addWidget(table_card, 1)

    def filter_by_campaign(self, campaign_id: int) -> None:
        self.refresh(selected_campaign_id=campaign_id)

    def refresh(self, selected_campaign_id: Optional[int] = None) -> None:
        prev_cid = selected_campaign_id if selected_campaign_id is not None else self._campaign_filter.currentData()
        self._campaign_filter.blockSignals(True)
        self._campaign_filter.clear()
        self._campaign_filter.addItem("All Campaigns", None)
        for c in self._service.list_campaigns():
            self._campaign_filter.addItem(f"#{c.id} — {c.name}", c.id)
        if prev_cid is not None:
            idx = self._campaign_filter.findData(prev_cid)
            if idx >= 0:
                self._campaign_filter.setCurrentIndex(idx)
        self._campaign_filter.blockSignals(False)

        cid = self._campaign_filter.currentData()
        records = self._service.list_history(
            campaign_id=cid,
            status=self._status_filter.currentText(),
            search_text=self._search.text(),
        )
        self._table.setRowCount(len(records))
        for r_idx, rec in enumerate(records):
            err_detail = f"[{rec.error_code}] {rec.detail}" if rec.error_code else rec.detail
            vals = [
                str(rec.id or ""),
                str(rec.campaign_id or "—"),
                str(rec.group_id or "—"),
                rec.group_name,
                str(rec.account_id or "—"),
                str(rec.tg_message_id) if rec.tg_message_id else "—",
                rec.sent_at or "",
                rec.status,
                err_detail,
            ]
            for c_idx, val in enumerate(vals):
                self._table.setItem(r_idx, c_idx, QTableWidgetItem(val))
