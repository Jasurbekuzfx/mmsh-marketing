"""Dashboard view displaying live SQLite KPIs, trend chart, and activity tables."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.services.dashboard_service import DashboardService
from app.ui.theme import ThemePalette, load_mmsh_logo_pixmap
from app.ui.widgets.chart_widget import FreightTrendChart
from app.ui.widgets.data_table import DataTableWidget
from app.ui.widgets.stat_card import StatCard


class DashboardView(QWidget):
    """Main Logistics & Operations Dashboard."""

    def __init__(
        self,
        dashboard_service: DashboardService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = dashboard_service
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

        # Header bar inside dashboard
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
        title = QLabel("MMSH FREIGHT INTELLIGENCE PRO — Dashboard")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Live operational metrics, freight rate trends, and local SQLite diagnostics")
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header_row.addLayout(title_col, 1)

        self._refresh_btn = QPushButton("Refresh Data")
        self._refresh_btn.setObjectName("PrimaryButton")
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.clicked.connect(self.refresh)
        header_row.addWidget(self._refresh_btn)
        root.addLayout(header_row)

        # KPI Stat Cards (2x2 or 4-across responsive grid)
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(14)

        self._card_accounts = StatCard(
            "Telegram Accounts", "0 / 0", "Connected / Total accounts", "Telethon"
        )
        self._card_groups = StatCard(
            "Managed Groups", "0 / 0", "Active / Total groups", "Permissions"
        )
        self._card_rates = StatCard(
            "Freight Rate Records", "0", "No average rate yet", "Analyzer"
        )
        self._card_campaigns = StatCard(
            "Active Campaigns", "0", "0 total messages sent", "Rate-Limited"
        )

        kpi_grid.addWidget(self._card_accounts, 0, 0)
        kpi_grid.addWidget(self._card_groups, 0, 1)
        kpi_grid.addWidget(self._card_rates, 0, 2)
        kpi_grid.addWidget(self._card_campaigns, 0, 3)
        for col in range(4):
            kpi_grid.setColumnStretch(col, 1)
        root.addLayout(kpi_grid)

        # Middle row: Trend Chart + SQLite Diagnostics
        mid_row = QHBoxLayout()
        mid_row.setSpacing(14)

        chart_card = QFrame()
        chart_card.setObjectName("PanelCard")
        chart_layout = QVBoxLayout(chart_card)
        chart_layout.setContentsMargins(18, 16, 18, 16)
        chart_layout.setSpacing(10)

        chart_header = QHBoxLayout()
        chart_title = QLabel("Freight Price Trend (Average Rate by Date)")
        chart_title.setObjectName("SectionTitle")
        chart_badge = QLabel("Interactive")
        chart_badge.setObjectName("BadgeAccent")
        chart_header.addWidget(chart_title)
        chart_header.addStretch(1)
        chart_header.addWidget(chart_badge)
        chart_layout.addLayout(chart_header)

        self._trend_chart = FreightTrendChart()
        chart_layout.addWidget(self._trend_chart, 1)
        mid_row.addWidget(chart_card, 3)

        diag_card = QFrame()
        diag_card.setObjectName("PanelCard")
        diag_layout = QVBoxLayout(diag_card)
        diag_layout.setContentsMargins(18, 16, 18, 16)
        diag_layout.setSpacing(10)

        diag_title = QLabel("SQLite Storage Diagnostics")
        diag_title.setObjectName("SectionTitle")
        diag_layout.addWidget(diag_title)

        self._diag_table = DataTableWidget(
            headers=["Table", "Records"],
            empty_message="No tables initialized.",
        )
        diag_layout.addWidget(self._diag_table, 1)
        mid_row.addWidget(diag_card, 2)
        root.addLayout(mid_row)

        # Bottom row: Recent Freight Rates + Recent Activity Logs
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(14)

        rates_card = QFrame()
        rates_card.setObjectName("PanelCard")
        rates_layout = QVBoxLayout(rates_card)
        rates_layout.setContentsMargins(18, 16, 18, 16)
        rates_layout.setSpacing(10)
        rates_title = QLabel("Recent Freight Rates")
        rates_title.setObjectName("SectionTitle")
        rates_layout.addWidget(rates_title)

        self._rates_table = DataTableWidget(
            headers=["Route", "Vehicle", "Cargo", "Price", "Date"],
            empty_message="No freight rates recorded yet.",
        )
        rates_layout.addWidget(self._rates_table, 1)
        bottom_row.addWidget(rates_card, 1)

        logs_card = QFrame()
        logs_card.setObjectName("PanelCard")
        logs_layout = QVBoxLayout(logs_card)
        logs_layout.setContentsMargins(18, 16, 18, 16)
        logs_layout.setSpacing(10)
        logs_title = QLabel("Recent System & Activity Log")
        logs_title.setObjectName("SectionTitle")
        logs_layout.addWidget(logs_title)

        self._logs_table = DataTableWidget(
            headers=["Time", "Module", "Level", "Message"],
            empty_message="No activity logged yet.",
        )
        logs_layout.addWidget(self._logs_table, 1)
        bottom_row.addWidget(logs_card, 1)

        root.addLayout(bottom_row, 1)
        scroll.setWidget(content)
        outer.addWidget(scroll)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._trend_chart.set_theme(palette)

    def refresh(self) -> None:
        """Reload all dashboard cards, charts, and tables from SQLite."""
        summary = self._service.load_summary()
        self._card_accounts.update_data(
            f"{summary.active_accounts} / {summary.total_accounts}",
            "Connected / Total authorized accounts",
            "Telethon",
        )
        self._card_groups.update_data(
            f"{summary.active_groups} / {summary.total_groups}",
            "Active / Total managed groups",
            "Permissions",
        )
        avg_text = (
            f"Avg: ${summary.avg_freight_price:,.2f}"
            if summary.avg_freight_price is not None
            else "No freight rates entered yet"
        )
        self._card_rates.update_data(
            f"{summary.freight_records:,}",
            avg_text,
            "Analyzer",
        )
        self._card_campaigns.update_data(
            f"{summary.active_campaigns}",
            f"{summary.messages_sent_total:,} total messages sent",
            "Rate-Limited",
        )

        self._trend_chart.set_series(self._service.load_rate_trend())

        diagnostics = self._service.load_diagnostics()
        self._diag_table.set_rows([(tbl, str(cnt)) for tbl, cnt in diagnostics.items()])

        rates = self._service.load_recent_rates()
        self._rates_table.set_rows(
            [
                (
                    f"{r.origin} → {r.destination}",
                    r.vehicle_type,
                    r.cargo_type,
                    f"{r.price:,.2f} {r.currency}",
                    r.rate_date,
                )
                for r in rates
            ]
        )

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
