"""Modal dialog for adding or editing a FreightRate record."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.database.models import FreightRate
from app.services.freight_service import (
    CURRENCIES,
    VEHICLE_TYPES,
    FreightValidationError,
    validate_and_build_rate,
)


class FreightRateDialog(QDialog):
    """Form dialog for creating or editing a freight rate record."""

    def __init__(
        self,
        rate: Optional[FreightRate] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._existing = rate
        self._validated_rate: Optional[FreightRate] = None

        self.setWindowTitle("Edit Freight Rate" if rate else "Add Freight Rate")
        self.setMinimumWidth(620)
        self.setModal(True)

        self._build_ui()
        if rate is not None:
            self._populate(rate)
        self._update_price_per_ton()

    @property
    def result_rate(self) -> Optional[FreightRate]:
        return self._validated_rate

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)

        # Origin fields
        self._o_country = QLineEdit()
        self._o_country.setPlaceholderText("e.g. Uzbekistan")
        self._o_region = QLineEdit()
        self._o_region.setPlaceholderText("e.g. Tashkent Region")
        self._o_city = QLineEdit()
        self._o_city.setPlaceholderText("e.g. Tashkent")

        # Destination fields
        self._d_country = QLineEdit()
        self._d_country.setPlaceholderText("e.g. Kazakhstan")
        self._d_region = QLineEdit()
        self._d_region.setPlaceholderText("e.g. Almaty Region")
        self._d_city = QLineEdit()
        self._d_city.setPlaceholderText("e.g. Almaty")

        grid.addWidget(QLabel("Origin Country *"), 0, 0)
        grid.addWidget(self._o_country, 0, 1)
        grid.addWidget(QLabel("Destination Country *"), 0, 2)
        grid.addWidget(self._d_country, 0, 3)

        grid.addWidget(QLabel("Origin Region"), 1, 0)
        grid.addWidget(self._o_region, 1, 1)
        grid.addWidget(QLabel("Destination Region"), 1, 2)
        grid.addWidget(self._d_region, 1, 3)

        grid.addWidget(QLabel("Origin City *"), 2, 0)
        grid.addWidget(self._o_city, 2, 1)
        grid.addWidget(QLabel("Destination City *"), 2, 2)
        grid.addWidget(self._d_city, 2, 3)

        root.addLayout(grid)

        form = QFormLayout()
        form.setSpacing(10)

        self._vehicle = QComboBox()
        self._vehicle.addItems(list(VEHICLE_TYPES))

        self._cargo = QLineEdit()
        self._cargo.setPlaceholderText("e.g. Fresh Produce, Electronics, Textiles")

        self._weight = QDoubleSpinBox()
        self._weight.setRange(0.0, 100000.0)
        self._weight.setDecimals(2)
        self._weight.setValue(20.0)
        self._weight.valueChanged.connect(self._update_price_per_ton)

        self._volume = QDoubleSpinBox()
        self._volume.setRange(0.0, 100000.0)
        self._volume.setDecimals(2)
        self._volume.setValue(82.0)

        self._price = QDoubleSpinBox()
        self._price.setRange(0.0, 1000000000.0)
        self._price.setDecimals(2)
        self._price.setValue(1500.0)
        self._price.valueChanged.connect(self._update_price_per_ton)

        self._currency = QComboBox()
        self._currency.addItems(list(CURRENCIES))
        self._currency.currentTextChanged.connect(self._update_price_per_ton)

        self._price_per_ton_lbl = QLabel("0.00")
        self._price_per_ton_lbl.setObjectName("BadgeAccent")

        self._rate_date = QDateEdit()
        self._rate_date.setCalendarPopup(True)
        self._rate_date.setDisplayFormat("yyyy-MM-dd")
        self._rate_date.setDate(QDate.currentDate())

        self._source = QLineEdit("manual")
        self._notes = QLineEdit()
        self._notes.setPlaceholderText("Optional carrier, corridor, or contract notes")

        form.addRow("Vehicle Type *", self._vehicle)
        form.addRow("Cargo Type *", self._cargo)

        wv_row = QHBoxLayout()
        wv_row.addWidget(self._weight)
        wv_row.addWidget(QLabel("Volume (m³)"))
        wv_row.addWidget(self._volume)
        form.addRow("Weight (tons)", wv_row)

        pc_row = QHBoxLayout()
        pc_row.addWidget(self._price, 2)
        pc_row.addWidget(self._currency, 1)
        pc_row.addWidget(self._price_per_ton_lbl)
        form.addRow("Price & Currency *", pc_row)

        form.addRow("Loading Date *", self._rate_date)
        form.addRow("Data Source", self._source)
        form.addRow("Notes", self._notes)

        root.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.clicked.connect(self.reject)

        save_btn = QPushButton("Save Rate")
        save_btn.setObjectName("PrimaryButton")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._on_save)

        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        root.addLayout(btn_row)

    def _populate(self, r: FreightRate) -> None:
        self._o_country.setText(r.origin_country)
        self._o_region.setText(r.origin_region)
        self._o_city.setText(r.origin_city or r.origin)
        self._d_country.setText(r.destination_country)
        self._d_region.setText(r.destination_region)
        self._d_city.setText(r.destination_city or r.destination)

        idx_v = self._vehicle.findText(r.vehicle_type)
        if idx_v >= 0:
            self._vehicle.setCurrentIndex(idx_v)
        self._cargo.setText(r.cargo_type)
        self._weight.setValue(r.weight_tons)
        self._volume.setValue(r.volume_m3)
        self._price.setValue(r.price)

        idx_c = self._currency.findText(r.currency)
        if idx_c >= 0:
            self._currency.setCurrentIndex(idx_c)

        qdate = QDate.fromString(r.rate_date, "yyyy-MM-dd")
        if qdate.isValid():
            self._rate_date.setDate(qdate)
        self._source.setText(r.source)
        self._notes.setText(r.notes)

    def _update_price_per_ton(self) -> None:
        w = self._weight.value()
        p = self._price.value()
        curr = self._currency.currentText()
        ppt = (p / w) if w > 0 else 0.0
        self._price_per_ton_lbl.setText(f"{ppt:,.2f} {curr}/t")

    def _on_save(self) -> None:
        try:
            self._validated_rate = validate_and_build_rate(
                rate_id=self._existing.id if self._existing else None,
                origin_country=self._o_country.text(),
                origin_region=self._o_region.text(),
                origin_city=self._o_city.text(),
                destination_country=self._d_country.text(),
                destination_region=self._d_region.text(),
                destination_city=self._d_city.text(),
                vehicle_type=self._vehicle.currentText(),
                cargo_type=self._cargo.text(),
                weight_tons=self._weight.value(),
                volume_m3=self._volume.value(),
                price=self._price.value(),
                currency=self._currency.currentText(),
                rate_date=self._rate_date.date().toString("yyyy-MM-dd"),
                source=self._source.text(),
                notes=self._notes.text(),
            )
        except FreightValidationError as exc:
            QMessageBox.warning(self, "Validation Error", str(exc))
            return

        self.accept()
