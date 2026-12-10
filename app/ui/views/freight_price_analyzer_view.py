"""Freight Price Analyzer module view."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QDate, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QFileDialog,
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
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.config import AppConfig
from app.database.freight_repository import FreightRateFilter
from app.database.models import FreightRate
from app.services.board_sync_service import BoardSyncService
from app.services.excel_export_service import export_freight_report_xlsx
from app.services.freight_service import CURRENCIES, VEHICLE_TYPES, FreightPriceService
from app.ui.theme import ThemePalette
from app.ui.widgets.pyqtgraph_charts import BarComparisonPlotWidget, LineTrendPlotWidget
from app.ui.widgets.stat_card import StatCard
from app.ui.views.freight_rate_dialog import FreightRateDialog


class _ImportPricesWorker(QThread):
    succeeded = Signal(int)
    failed = Signal(object)

    def __init__(self, fn: Callable[[], int], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            self.succeeded.emit(self._fn())
        except Exception as exc:
            self.failed.emit(exc)


class FreightPriceAnalyzerView(QWidget):
    """Complete Freight Price Analyzer module with CRUD, analytics, charts, and Excel export."""

    def __init__(
        self,
        service: FreightPriceService,
        config: Optional[AppConfig] = None,
        board_service: Optional[BoardSyncService] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._config = config
        self._board = board_service
        self._import_worker: Optional[_ImportPricesWorker] = None
        self._current_rates: list[FreightRate] = []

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

        # Action Header
        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Freight Price Analyzer")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Manage freight rate datasets, compare routes & vehicles, and export Excel analytics"
        )
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        self._import_btn = QPushButton("Board'dan narxlarni olish")
        self._import_btn.setObjectName("PrimaryButton")
        self._import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._import_btn.clicked.connect(self._on_import_from_board)
        self._import_btn.setVisible(self._board is not None)

        self._add_btn = QPushButton("+ Add Rate")
        self._add_btn.setObjectName("PrimaryButton")
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.clicked.connect(self._on_add_rate)

        self._edit_btn = QPushButton("Edit Selected")
        self._edit_btn.setObjectName("SecondaryButton")
        self._edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._edit_btn.clicked.connect(self._on_edit_selected)

        self._delete_btn = QPushButton("Delete Selected")
        self._delete_btn.setObjectName("SecondaryButton")
        self._delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._delete_btn.clicked.connect(self._on_delete_selected)

        self._export_btn = QPushButton("Export Excel (.xlsx)")
        self._export_btn.setObjectName("PrimaryButton")
        self._export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._export_btn.clicked.connect(self._on_export_excel)

        for btn in (self._import_btn, self._add_btn, self._edit_btn, self._delete_btn, self._export_btn):
            header.addWidget(btn)
        root.addLayout(header)

        # Filter Panel
        filter_card = QFrame()
        filter_card.setObjectName("PanelCard")
        filter_layout = QGridLayout(filter_card)
        filter_layout.setContentsMargins(16, 14, 16, 14)
        filter_layout.setHorizontalSpacing(10)
        filter_layout.setVerticalSpacing(8)

        self._f_search = QLineEdit()
        self._f_search.setPlaceholderText("Search route, cargo, source, notes...")

        self._f_origin = QLineEdit()
        self._f_origin.setPlaceholderText("Origin (city/region/country)")

        self._f_dest = QLineEdit()
        self._f_dest.setPlaceholderText("Destination (city/region/country)")

        self._f_vehicle = QComboBox()
        self._f_vehicle.addItems(["ALL", *VEHICLE_TYPES])

        self._f_cargo = QLineEdit()
        self._f_cargo.setPlaceholderText("Cargo type")

        self._f_currency = QComboBox()
        self._f_currency.addItems(["ALL", *CURRENCIES])

        self._f_date_from_chk = QCheckBox("From")
        self._f_date_from = QDateEdit(QDate.currentDate().addMonths(-3))
        self._f_date_from.setCalendarPopup(True)
        self._f_date_from.setDisplayFormat("yyyy-MM-dd")
        self._f_date_from.setEnabled(False)
        self._f_date_from_chk.toggled.connect(self._f_date_from.setEnabled)

        self._f_date_to_chk = QCheckBox("To")
        self._f_date_to = QDateEdit(QDate.currentDate())
        self._f_date_to.setCalendarPopup(True)
        self._f_date_to.setDisplayFormat("yyyy-MM-dd")
        self._f_date_to.setEnabled(False)
        self._f_date_to_chk.toggled.connect(self._f_date_to.setEnabled)

        self._f_min_weight = QDoubleSpinBox()
        self._f_min_weight.setRange(0.0, 100000.0)
        self._f_min_weight.setPrefix("Min t: ")
        self._f_min_weight.setValue(0.0)

        self._f_max_weight = QDoubleSpinBox()
        self._f_max_weight.setRange(0.0, 100000.0)
        self._f_max_weight.setPrefix("Max t: ")
        self._f_max_weight.setValue(0.0)
        self._f_max_weight.setToolTip("0 means no upper weight limit")

        apply_btn = QPushButton("Apply Filters")
        apply_btn.setObjectName("PrimaryButton")
        apply_btn.clicked.connect(self.refresh)

        reset_btn = QPushButton("Reset")
        reset_btn.setObjectName("SecondaryButton")
        reset_btn.clicked.connect(self._reset_filters)

        filter_layout.addWidget(self._f_search, 0, 0, 1, 2)
        filter_layout.addWidget(self._f_origin, 0, 2)
        filter_layout.addWidget(self._f_dest, 0, 3)
        filter_layout.addWidget(self._f_vehicle, 0, 4)
        filter_layout.addWidget(self._f_currency, 0, 5)

        date_from_wrap = QHBoxLayout()
        date_from_wrap.setSpacing(4)
        date_from_wrap.addWidget(self._f_date_from_chk)
        date_from_wrap.addWidget(self._f_date_from)

        date_to_wrap = QHBoxLayout()
        date_to_wrap.setSpacing(4)
        date_to_wrap.addWidget(self._f_date_to_chk)
        date_to_wrap.addWidget(self._f_date_to)

        filter_layout.addWidget(self._f_cargo, 1, 0)
        filter_layout.addLayout(date_from_wrap, 1, 1)
        filter_layout.addLayout(date_to_wrap, 1, 2)
        filter_layout.addWidget(self._f_min_weight, 1, 3)
        filter_layout.addWidget(self._f_max_weight, 1, 4)

        f_btn_wrap = QHBoxLayout()
        f_btn_wrap.addWidget(apply_btn)
        f_btn_wrap.addWidget(reset_btn)
        filter_layout.addLayout(f_btn_wrap, 1, 5)

        root.addWidget(filter_card)

        # KPI Cards
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(12)
        self._kpi_count = StatCard("Yuklar soni", "0", "Filtrdagi yozuvlar", "Records")
        self._kpi_avg = StatCard("O'rtacha Narx", "0.00", "Filtrlangan yozuvlar", "Avg")
        self._kpi_median = StatCard("Median Narx", "0.00", "O'rta qiymat", "Median")
        self._kpi_max = StatCard("Eng Yuqori Narx", "0.00", "Eng qimmat yo'nalish", "MAX")
        self._kpi_min = StatCard("Eng Past Narx", "0.00", "Eng arzon yo'nalish", "MIN")
        self._kpi_per_ton = StatCard("1 Tonna Narxi", "0.00", "O'rtacha narx / tonna", "Per Ton")

        cards = (
            self._kpi_count,
            self._kpi_avg,
            self._kpi_median,
            self._kpi_max,
            self._kpi_min,
            self._kpi_per_ton,
        )
        for idx, card in enumerate(cards):
            kpi_grid.addWidget(card, 0, idx)
            kpi_grid.setColumnStretch(idx, 1)
        root.addLayout(kpi_grid)

        # Tabs: Records & Trends | Vehicle & Route Charts | Route Analysis
        self._tabs = QTabWidget()
        root.addWidget(self._tabs, 1)

        # Tab 1: Records & Time Trends
        tab_records = QWidget()
        t1_layout = QVBoxLayout(tab_records)
        t1_layout.setContentsMargins(14, 14, 14, 14)
        t1_layout.setSpacing(12)

        self._table = QTableWidget(0, 14)
        self._table.setHorizontalHeaderLabels(
            [
                "ID",
                "Origin",
                "Destination",
                "Vehicle",
                "Cargo",
                "Weight (t)",
                "Volume (m³)",
                "Price",
                "Currency",
                "Price / Ton",
                "Loading Date",
                "Source",
                "Notes",
                "Created At",
            ]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setSortingEnabled(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setMinimumHeight(250)
        self._table.doubleClicked.connect(self._on_edit_selected)
        t1_layout.addWidget(self._table, 2)

        trend_row = QHBoxLayout()
        trend_row.setSpacing(12)
        self._hist_chart = LineTrendPlotWidget("Historical Price Line Chart")
        self._monthly_chart = LineTrendPlotWidget("Monthly Price Trend Chart")
        trend_row.addWidget(self._hist_chart, 1)
        trend_row.addWidget(self._monthly_chart, 1)
        t1_layout.addLayout(trend_row, 1)

        self._tabs.addTab(tab_records, "Rates & Price Trends")

        # Tab 2: Vehicle & Route Comparison
        tab_compare = QWidget()
        t2_layout = QVBoxLayout(tab_compare)
        t2_layout.setContentsMargins(14, 14, 14, 14)
        t2_layout.setSpacing(12)

        bar_row = QHBoxLayout()
        bar_row.setSpacing(12)
        self._vehicle_bar_chart = BarComparisonPlotWidget("Vehicle Comparison (Avg Price)")
        self._route_bar_chart = BarComparisonPlotWidget("Top Routes Comparison (Avg Price)")
        bar_row.addWidget(self._vehicle_bar_chart, 1)
        bar_row.addWidget(self._route_bar_chart, 1)
        t2_layout.addLayout(bar_row, 1)

        self._vehicle_table = QTableWidget(0, 7)
        self._vehicle_table.setHorizontalHeaderLabels(
            ["Vehicle Type", "Records", "Avg Price", "Median Price", "Min Price", "Max Price", "Avg Price / Ton"]
        )
        self._vehicle_table.setAlternatingRowColors(True)
        self._vehicle_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._vehicle_table.verticalHeader().setVisible(False)
        self._vehicle_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._vehicle_table.setMaximumHeight(220)
        t2_layout.addWidget(self._vehicle_table)

        self._tabs.addTab(tab_compare, "Vehicle & Route Comparison")

        # Tab 3: Route Analysis
        tab_route = QWidget()
        t3_layout = QVBoxLayout(tab_route)
        t3_layout.setContentsMargins(14, 14, 14, 14)
        t3_layout.setSpacing(12)

        route_controls = QHBoxLayout()
        self._ra_origin = QComboBox()
        self._ra_origin.setEditable(True)
        self._ra_origin.setPlaceholderText("Select or type origin...")
        self._ra_dest = QComboBox()
        self._ra_dest.setEditable(True)
        self._ra_dest.setPlaceholderText("Select or type destination...")
        ra_btn = QPushButton("Analyze Route")
        ra_btn.setObjectName("PrimaryButton")
        ra_btn.clicked.connect(self._run_route_analysis)

        route_controls.addWidget(QLabel("Origin:"))
        route_controls.addWidget(self._ra_origin, 1)
        route_controls.addWidget(QLabel("Destination:"))
        route_controls.addWidget(self._ra_dest, 1)
        route_controls.addWidget(ra_btn)
        t3_layout.addLayout(route_controls)

        ra_kpi_row = QHBoxLayout()
        ra_kpi_row.setSpacing(12)
        self._ra_avg = StatCard("Route Avg Price", "0.00", "Selected corridor average")
        self._ra_minmax = StatCard("Lowest / Highest", "0 / 0", "Route min to max")
        self._ra_count = StatCard("Route Records", "0", "Matching shipments")
        ra_kpi_row.addWidget(self._ra_avg)
        ra_kpi_row.addWidget(self._ra_minmax)
        ra_kpi_row.addWidget(self._ra_count)
        t3_layout.addLayout(ra_kpi_row)

        ra_bottom = QHBoxLayout()
        ra_bottom.setSpacing(12)
        self._ra_chart = LineTrendPlotWidget("Route Historical Price Trend")
        self._ra_vehicle_table = QTableWidget(0, 5)
        self._ra_vehicle_table.setHorizontalHeaderLabels(
            ["Vehicle", "Records", "Avg Price", "Min Price", "Max Price"]
        )
        self._ra_vehicle_table.setAlternatingRowColors(True)
        self._ra_vehicle_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._ra_vehicle_table.verticalHeader().setVisible(False)
        self._ra_vehicle_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        ra_bottom.addWidget(self._ra_chart, 3)
        ra_bottom.addWidget(self._ra_vehicle_table, 2)
        t3_layout.addLayout(ra_bottom, 1)

        self._tabs.addTab(tab_route, "Route Analysis")

        scroll.setWidget(container)
        outer.addWidget(scroll)

    def apply_theme(self, palette: ThemePalette) -> None:
        for chart in (
            self._hist_chart,
            self._monthly_chart,
            self._vehicle_bar_chart,
            self._route_bar_chart,
            self._ra_chart,
        ):
            chart.apply_theme(palette)

    def _build_filter(self) -> FreightRateFilter:
        min_w = self._f_min_weight.value()
        max_w = self._f_max_weight.value()
        return FreightRateFilter(
            search_text=self._f_search.text(),
            origin=self._f_origin.text(),
            destination=self._f_dest.text(),
            vehicle_type=self._f_vehicle.currentText(),
            cargo_type=self._f_cargo.text(),
            currency=self._f_currency.currentText(),
            date_from=(
                self._f_date_from.date().toString("yyyy-MM-dd")
                if self._f_date_from_chk.isChecked()
                else ""
            ),
            date_to=(
                self._f_date_to.date().toString("yyyy-MM-dd")
                if self._f_date_to_chk.isChecked()
                else ""
            ),
            min_weight=min_w if min_w > 0 else None,
            max_weight=max_w if max_w > 0 else None,
        )

    def _reset_filters(self) -> None:
        self._f_search.clear()
        self._f_origin.clear()
        self._f_dest.clear()
        self._f_cargo.clear()
        self._f_vehicle.setCurrentIndex(0)
        self._f_currency.setCurrentIndex(0)
        self._f_date_from_chk.setChecked(False)
        self._f_date_to_chk.setChecked(False)
        self._f_min_weight.setValue(0.0)
        self._f_max_weight.setValue(0.0)
        self.refresh()

    def refresh(self) -> None:
        rates = self._service.list_rates(self._build_filter())
        self._current_rates = rates

        # Update main table
        self._table.setSortingEnabled(False)
        self._table.setRowCount(len(rates))
        for row_idx, r in enumerate(rates):
            ppt = r.price_per_ton if r.price_per_ton > 0 else (r.price / r.weight_tons if r.weight_tons > 0 else 0.0)
            cells = [
                str(r.id or ""),
                r.origin,
                r.destination,
                r.vehicle_type,
                r.cargo_type,
                f"{r.weight_tons:,.2f}",
                f"{r.volume_m3:,.2f}",
                f"{r.price:,.2f}",
                r.currency,
                f"{ppt:,.2f}",
                r.rate_date,
                r.source,
                r.notes,
                r.created_at or "",
            ]
            for col_idx, val in enumerate(cells):
                item = QTableWidgetItem(val)
                if col_idx == 0 and r.id is not None:
                    item.setData(Qt.ItemDataRole.UserRole, r.id)
                self._table.setItem(row_idx, col_idx, item)
        self._table.setSortingEnabled(True)

        # Update KPIs
        summary = self._service.compute_summary(rates)
        self._kpi_count.update_data(f"{summary.count:,}", "Filtrdagi yozuvlar", summary.currency_label)
        self._kpi_avg.update_data(f"{summary.avg_price:,.2f}", f"Valyuta: {summary.currency_label}", "Avg")
        self._kpi_median.update_data(f"{summary.median_price:,.2f}", "50% o'rta qiymat", "Median")

        max_rate = max(rates, key=lambda r: r.price, default=None)
        min_rate = min(rates, key=lambda r: r.price, default=None)
        self._kpi_max.update_data(
            f"{summary.max_price:,.2f}",
            f"{max_rate.origin} -> {max_rate.destination} ({max_rate.currency})" if max_rate else "Ma'lumot yo'q",
            "MAX",
        )
        self._kpi_min.update_data(
            f"{summary.min_price:,.2f}",
            f"{min_rate.origin} -> {min_rate.destination} ({min_rate.currency})" if min_rate else "Ma'lumot yo'q",
            "MIN",
        )
        self._kpi_per_ton.update_data(f"{summary.avg_price_per_ton:,.2f}", "O'rtacha 1 tonna narxi", "Per Ton")

        # Update Charts
        self._hist_chart.set_series(self._service.compute_historical_series(rates))
        self._monthly_chart.set_series(self._service.compute_monthly_trend(rates))

        v_stats = self._service.compute_vehicle_comparison(rates)
        self._vehicle_bar_chart.set_bars([(v.vehicle_type, v.avg_price) for v in v_stats])
        self._populate_vehicle_table(v_stats)

        r_stats = self._service.compute_route_comparison(rates, limit=8)
        self._route_bar_chart.set_bars([(r.route, r.avg_price) for r in r_stats])

        # Refresh Route Analysis dropdown options
        distinct = self._service.get_filter_options()
        prev_o = self._ra_origin.currentText()
        prev_d = self._ra_dest.currentText()
        self._ra_origin.clear()
        self._ra_origin.addItem("")
        self._ra_origin.addItems(distinct["origins"])
        self._ra_origin.setCurrentText(prev_o)
        self._ra_dest.clear()
        self._ra_dest.addItem("")
        self._ra_dest.addItems(distinct["destinations"])
        self._ra_dest.setCurrentText(prev_d)

        self._run_route_analysis()

    def _populate_vehicle_table(self, stats) -> None:
        self._vehicle_table.setRowCount(len(stats))
        for r_idx, item in enumerate(stats):
            vals = [
                item.vehicle_type,
                str(item.count),
                f"{item.avg_price:,.2f}",
                f"{item.median_price:,.2f}",
                f"{item.min_price:,.2f}",
                f"{item.max_price:,.2f}",
                f"{item.avg_price_per_ton:,.2f}",
            ]
            for c_idx, val in enumerate(vals):
                self._vehicle_table.setItem(r_idx, c_idx, QTableWidgetItem(val))

    def _run_route_analysis(self) -> None:
        summary, v_stats, hist = self._service.analyze_route(
            self._current_rates,
            self._ra_origin.currentText(),
            self._ra_dest.currentText(),
        )
        self._ra_avg.update_data(f"{summary.avg_price:,.2f}", f"Currency: {summary.currency_label}")
        self._ra_minmax.update_data(
            f"{summary.min_price:,.0f} / {summary.max_price:,.0f}",
            "Lowest / Highest",
        )
        self._ra_count.update_data(f"{summary.count:,}", "Matching shipments")
        self._ra_chart.set_series(hist)

        self._ra_vehicle_table.setRowCount(len(v_stats))
        for r_idx, item in enumerate(v_stats):
            vals = [
                item.vehicle_type,
                str(item.count),
                f"{item.avg_price:,.2f}",
                f"{item.min_price:,.2f}",
                f"{item.max_price:,.2f}",
            ]
            for c_idx, val in enumerate(vals):
                self._ra_vehicle_table.setItem(r_idx, c_idx, QTableWidgetItem(val))

    def _selected_rate_id(self) -> Optional[int]:
        row = self._table.currentRow()
        if row < 0:
            return None
        id_item = self._table.item(row, 0)
        if id_item is None:
            return None
        val = id_item.data(Qt.ItemDataRole.UserRole)
        return int(val) if val is not None else None

    def _on_add_rate(self) -> None:
        dlg = FreightRateDialog(parent=self)
        if dlg.exec() and dlg.result_rate is not None:
            r = dlg.result_rate
            self._service.create_rate(
                origin_country=r.origin_country,
                origin_region=r.origin_region,
                origin_city=r.origin_city,
                destination_country=r.destination_country,
                destination_region=r.destination_region,
                destination_city=r.destination_city,
                vehicle_type=r.vehicle_type,
                cargo_type=r.cargo_type,
                weight_tons=r.weight_tons,
                volume_m3=r.volume_m3,
                price=r.price,
                currency=r.currency,
                rate_date=r.rate_date,
                source=r.source,
                notes=r.notes,
            )
            self.refresh()

    def _on_edit_selected(self) -> None:
        rate_id = self._selected_rate_id()
        if rate_id is None:
            QMessageBox.information(self, "No Selection", "Please select a freight rate row to edit.")
            return
        existing = self._service.get_rate(rate_id)
        if existing is None:
            QMessageBox.warning(self, "Not Found", "The selected record no longer exists.")
            self.refresh()
            return

        dlg = FreightRateDialog(rate=existing, parent=self)
        if dlg.exec() and dlg.result_rate is not None:
            r = dlg.result_rate
            self._service.update_rate(
                rate_id,
                origin_country=r.origin_country,
                origin_region=r.origin_region,
                origin_city=r.origin_city,
                destination_country=r.destination_country,
                destination_region=r.destination_region,
                destination_city=r.destination_city,
                vehicle_type=r.vehicle_type,
                cargo_type=r.cargo_type,
                weight_tons=r.weight_tons,
                volume_m3=r.volume_m3,
                price=r.price,
                currency=r.currency,
                rate_date=r.rate_date,
                source=r.source,
                notes=r.notes,
            )
            self.refresh()

    def _on_delete_selected(self) -> None:
        rate_id = self._selected_rate_id()
        if rate_id is None:
            QMessageBox.information(self, "No Selection", "Please select a freight rate row to delete.")
            return
        reply = QMessageBox.question(
            self,
            "Confirm Delete",
            f"Delete freight rate record #{rate_id}? This action cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._service.delete_rate(rate_id)
            self.refresh()

    def _on_export_excel(self) -> None:
        default_name = "freight_price_analysis.xlsx"
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Freight Price Analysis",
            default_name,
            "Excel Workbook (*.xlsx)",
        )
        if not file_path:
            return
        if not file_path.lower().endswith(".xlsx"):
            file_path += ".xlsx"

        summary = self._service.compute_summary(self._current_rates)
        v_stats = self._service.compute_vehicle_comparison(self._current_rates)
        r_stats = self._service.compute_route_comparison(self._current_rates, limit=20)
        saved = export_freight_report_xlsx(
            output_path=Path(file_path),
            rates=self._current_rates,
            summary=summary,
            vehicle_stats=v_stats,
            route_stats=r_stats,
        )
        QMessageBox.information(
            self,
            "Export Complete",
            f"Exported {len(self._current_rates)} records to:\n{saved}",
        )

    def _on_import_from_board(self) -> None:
        if self._board is None or self._config is None:
            return
        self._import_btn.setEnabled(False)
        self._import_btn.setText("Yuklanmoqda...")
        url = self._config.mmsh_board_url
        self._import_worker = _ImportPricesWorker(lambda: self._board.import_prices_to_analyzer(url), self)
        self._import_worker.succeeded.connect(self._on_import_done)
        self._import_worker.failed.connect(self._on_import_err)
        self._import_worker.start()

    def _on_import_done(self, count: int) -> None:
        self._import_btn.setEnabled(True)
        self._import_btn.setText("Board'dan narxlarni olish")
        self.refresh()
        QMessageBox.information(
            self,
            "Narxlar yuklandi",
            f"MMSH Board'dan {count} ta yangi narx tahlilga qo'shildi.",
        )

    def _on_import_err(self, exc: Exception) -> None:
        self._import_btn.setEnabled(True)
        self._import_btn.setText("Board'dan narxlarni olish")
        QMessageBox.warning(self, "Xatolik", str(exc))
