"""Analytics & Reports dashboard view with PyQtGraph charts and multi-sheet Excel export."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.services.analytics_service import AnalyticsFilter, AnalyticsReport, AnalyticsService
from app.services.campaign_service import CampaignService
from app.services.excel_export_service import export_analytics_report_xlsx
from app.services.telegram_service import TelegramService
from app.ui.theme import ThemePalette
from app.ui.widgets.pyqtgraph_charts import BarComparisonPlotWidget, LineTrendPlotWidget
from app.ui.widgets.stat_card import StatCard


class AnalyticsView(QWidget):
    """Operational Analytics & Reports dashboard."""

    def __init__(
        self,
        analytics_service: AnalyticsService,
        telegram_service: TelegramService,
        campaign_service: CampaignService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._analytics = analytics_service
        self._tg = telegram_service
        self._campaigns = campaign_service
        self._last_report: Optional[AnalyticsReport] = None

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
        title = QLabel("Analytics & Reports")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Campaign performance, group delivery rates, freight trends, and Excel reporting"
        )
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        export_btn = QPushButton("Export Excel Report (.xlsx)")
        export_btn.setObjectName("PrimaryButton")
        export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        export_btn.clicked.connect(self._on_export_excel)
        header.addWidget(export_btn)
        root.addLayout(header)

        # Filters
        filter_card = QFrame()
        filter_card.setObjectName("PanelCard")
        f_grid = QGridLayout(filter_card)
        f_grid.setContentsMargins(16, 12, 16, 12)
        f_grid.setSpacing(10)

        self._from_chk = QCheckBox("From")
        self._from_date = QDateEdit(QDate.currentDate().addMonths(-1))
        self._from_date.setCalendarPopup(True)
        self._from_date.setDisplayFormat("yyyy-MM-dd")
        self._from_date.setEnabled(False)
        self._from_chk.toggled.connect(self._from_date.setEnabled)

        self._to_chk = QCheckBox("To")
        self._to_date = QDateEdit(QDate.currentDate())
        self._to_date.setCalendarPopup(True)
        self._to_date.setDisplayFormat("yyyy-MM-dd")
        self._to_date.setEnabled(False)
        self._to_chk.toggled.connect(self._to_date.setEnabled)

        self._acc_combo = QComboBox()
        self._camp_combo = QComboBox()
        self._grp_combo = QComboBox()
        self._status_combo = QComboBox()
        self._status_combo.addItems(["ALL", "SENT", "FAILED", "SKIPPED", "PAUSED"])

        apply_btn = QPushButton("Apply")
        apply_btn.setObjectName("PrimaryButton")
        apply_btn.clicked.connect(self.refresh)
        reset_btn = QPushButton("Reset")
        reset_btn.setObjectName("SecondaryButton")
        reset_btn.clicked.connect(self._reset_filters)

        d1 = QHBoxLayout()
        d1.addWidget(self._from_chk)
        d1.addWidget(self._from_date)
        d2 = QHBoxLayout()
        d2.addWidget(self._to_chk)
        d2.addWidget(self._to_date)

        f_grid.addLayout(d1, 0, 0)
        f_grid.addLayout(d2, 0, 1)
        f_grid.addWidget(self._acc_combo, 0, 2)
        f_grid.addWidget(self._camp_combo, 0, 3)
        f_grid.addWidget(self._grp_combo, 0, 4)
        f_grid.addWidget(self._status_combo, 0, 5)
        f_grid.addWidget(apply_btn, 0, 6)
        f_grid.addWidget(reset_btn, 0, 7)
        root.addWidget(filter_card)

        # KPI Cards
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(12)
        self._kpi_camps = StatCard("Campaigns", "0", "Active: 0 • Completed: 0")
        self._kpi_sent = StatCard("Sent Messages", "0", "Successful deliveries")
        self._kpi_failed = StatCard("Failed / Skipped", "0 / 0", "Rejected or skipped")
        self._kpi_rate = StatCard("Success Rate", "0.0%", "Sent / (Sent + Failed)")
        for idx, card in enumerate((self._kpi_camps, self._kpi_sent, self._kpi_failed, self._kpi_rate)):
            kpi_grid.addWidget(card, 0, idx)
            kpi_grid.setColumnStretch(idx, 1)
        root.addLayout(kpi_grid)

        # Charts Row 1: Daily Activity, Monthly Performance, Sent vs Failed
        c_row1 = QHBoxLayout()
        c_row1.setSpacing(12)
        self._daily_chart = LineTrendPlotWidget("Daily Sending Activity")
        self._monthly_chart = BarComparisonPlotWidget("Monthly Campaign Performance")
        self._outcome_chart = BarComparisonPlotWidget("Successful vs Failed Messages")
        c_row1.addWidget(self._daily_chart, 1)
        c_row1.addWidget(self._monthly_chart, 1)
        c_row1.addWidget(self._outcome_chart, 1)
        root.addLayout(c_row1)

        # Charts Row 2: Group Performance Comparison, Freight Price Trends
        c_row2 = QHBoxLayout()
        c_row2.setSpacing(12)
        self._group_chart = BarComparisonPlotWidget("Group Performance Comparison (Sent)")
        self._freight_chart = LineTrendPlotWidget("Freight Price Trends")
        c_row2.addWidget(self._group_chart, 1)
        c_row2.addWidget(self._freight_chart, 1)
        root.addLayout(c_row2)

        # Tables Row: Campaign Performance & Group Performance
        t_row = QHBoxLayout()
        t_row.setSpacing(12)

        camp_card = QFrame()
        camp_card.setObjectName("PanelCard")
        c_lay = QVBoxLayout(camp_card)
        c_lay.setContentsMargins(16, 14, 16, 14)
        c_lay.addWidget(QLabel("Campaign Performance"))
        self._camp_table = QTableWidget(0, 5)
        self._camp_table.setHorizontalHeaderLabels(["Campaign", "Status", "Sent", "Failed", "Skipped"])
        self._camp_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._camp_table.verticalHeader().setVisible(False)
        self._camp_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._camp_table.setMinimumHeight(200)
        c_lay.addWidget(self._camp_table)

        grp_card = QFrame()
        grp_card.setObjectName("PanelCard")
        g_lay = QVBoxLayout(grp_card)
        g_lay.setContentsMargins(16, 14, 16, 14)
        g_lay.addWidget(QLabel("Group Performance"))
        self._grp_table = QTableWidget(0, 4)
        self._grp_table.setHorizontalHeaderLabels(["Group", "Sent", "Failed", "Skipped"])
        self._grp_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._grp_table.verticalHeader().setVisible(False)
        self._grp_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._grp_table.setMinimumHeight(200)
        g_lay.addWidget(self._grp_table)

        t_row.addWidget(camp_card, 1)
        t_row.addWidget(grp_card, 1)
        root.addLayout(t_row)

        scroll.setWidget(container)
        outer.addWidget(scroll)

    def apply_theme(self, palette: ThemePalette) -> None:
        for ch in (
            self._daily_chart,
            self._monthly_chart,
            self._outcome_chart,
            self._group_chart,
            self._freight_chart,
        ):
            ch.apply_theme(palette)

    def _reset_filters(self) -> None:
        self._from_chk.setChecked(False)
        self._to_chk.setChecked(False)
        self._acc_combo.setCurrentIndex(0)
        self._camp_combo.setCurrentIndex(0)
        self._grp_combo.setCurrentIndex(0)
        self._status_combo.setCurrentIndex(0)
        self.refresh()

    def _populate_filter_combos(self) -> None:
        prev_acc = self._acc_combo.currentData()
        self._acc_combo.blockSignals(True)
        self._acc_combo.clear()
        self._acc_combo.addItem("All Accounts", None)
        for a in self._tg.list_accounts():
            self._acc_combo.addItem(f"{a.full_name or a.label} ({a.phone_masked})", a.id)
        if prev_acc is not None:
            idx = self._acc_combo.findData(prev_acc)
            if idx >= 0:
                self._acc_combo.setCurrentIndex(idx)
        self._acc_combo.blockSignals(False)

        prev_camp = self._camp_combo.currentData()
        self._camp_combo.blockSignals(True)
        self._camp_combo.clear()
        self._camp_combo.addItem("All Campaigns", None)
        for c in self._campaigns.list_campaigns():
            self._camp_combo.addItem(f"#{c.id} {c.name}", c.id)
        if prev_camp is not None:
            idx = self._camp_combo.findData(prev_camp)
            if idx >= 0:
                self._camp_combo.setCurrentIndex(idx)
        self._camp_combo.blockSignals(False)

        prev_grp = self._grp_combo.currentData()
        self._grp_combo.blockSignals(True)
        self._grp_combo.clear()
        self._grp_combo.addItem("All Groups", None)
        for g in self._tg.list_groups():
            self._grp_combo.addItem(g.title, g.id)
        if prev_grp is not None:
            idx = self._grp_combo.findData(prev_grp)
            if idx >= 0:
                self._grp_combo.setCurrentIndex(idx)
        self._grp_combo.blockSignals(False)

    def refresh(self) -> None:
        self._populate_filter_combos()
        flt = AnalyticsFilter(
            date_from=self._from_date.date().toString("yyyy-MM-dd") if self._from_chk.isChecked() else "",
            date_to=self._to_date.date().toString("yyyy-MM-dd") if self._to_chk.isChecked() else "",
            account_id=self._acc_combo.currentData(),
            campaign_id=self._camp_combo.currentData(),
            group_id=self._grp_combo.currentData(),
            status=self._status_combo.currentText(),
        )
        rep = self._analytics.generate_report(flt)
        self._last_report = rep

        self._kpi_camps.update_data(
            str(rep.total_campaigns),
            f"Active: {rep.active_campaigns} • Completed: {rep.completed_campaigns}",
        )
        self._kpi_sent.update_data(str(rep.total_sent), "Successful deliveries")
        self._kpi_failed.update_data(
            f"{rep.total_failed} / {rep.total_skipped}",
            "Failed / Skipped dispatches",
        )
        self._kpi_rate.update_data(f"{rep.success_rate:.1f}%", "Sent / (Sent + Failed)")

        self._daily_chart.set_series([(d, float(v)) for d, v in rep.daily_activity])
        self._monthly_chart.set_bars([(m, float(v)) for m, v in rep.monthly_performance])
        self._outcome_chart.set_bars(
            [("Sent", float(rep.total_sent)), ("Failed", float(rep.total_failed))]
        )
        self._group_chart.set_bars(
            [(g.group_name, float(g.sent)) for g in rep.group_performance[:8]]
        )
        self._freight_chart.set_series(rep.freight_price_trends)

        self._camp_table.setRowCount(len(rep.campaign_performance))
        for r_idx, row in enumerate(rep.campaign_performance):
            for c_idx, val in enumerate(
                [row.campaign_name, row.status, str(row.sent), str(row.failed), str(row.skipped)]
            ):
                self._camp_table.setItem(r_idx, c_idx, QTableWidgetItem(val))

        self._grp_table.setRowCount(len(rep.group_performance))
        for r_idx, row in enumerate(rep.group_performance):
            for c_idx, val in enumerate(
                [row.group_name, str(row.sent), str(row.failed), str(row.skipped)]
            ):
                self._grp_table.setItem(r_idx, c_idx, QTableWidgetItem(val))

    def _on_export_excel(self) -> None:
        if self._last_report is None:
            self.refresh()
        assert self._last_report is not None
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Analytics Report",
            "freight_intelligence_analytics.xlsx",
            "Excel Workbook (*.xlsx)",
        )
        if not path:
            return
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        saved = export_analytics_report_xlsx(Path(path), self._last_report)
        QMessageBox.information(self, "Export Complete", f"Analytics report saved to:\n{saved}")
