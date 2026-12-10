"""Styled interactive table widget with search filtering and sorting."""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


class DataTableWidget(QWidget):
    """Interactive searchable and sortable data table."""

    def __init__(
        self,
        headers: Sequence[str],
        empty_message: str = "No records found.",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._headers = list(headers)
        self._empty_message = empty_message

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        filter_row = QHBoxLayout()
        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Filter rows...")
        self._search_input.textChanged.connect(self._apply_filter)
        filter_row.addWidget(self._search_input)

        self._count_label = QLabel("0 rows")
        self._count_label.setObjectName("MutedLabel")
        filter_row.addWidget(self._count_label)
        layout.addLayout(filter_row)

        self._table = QTableWidget(0, len(self._headers))
        self._table.setHorizontalHeaderLabels(self._headers)
        self._table.setAlternatingRowColors(True)
        self._table.setSortingEnabled(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self._table, 1)

        self._empty_label = QLabel(self._empty_message)
        self._empty_label.setObjectName("MutedLabel")
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._empty_label)

        self.set_rows([])

    def set_rows(self, rows: Sequence[Sequence[str]]) -> None:
        self._table.setSortingEnabled(False)
        self._table.setRowCount(len(rows))
        for r_idx, row in enumerate(rows):
            for c_idx, cell in enumerate(row):
                item = QTableWidgetItem(str(cell))
                self._table.setItem(r_idx, c_idx, item)
        self._table.setSortingEnabled(True)

        has_rows = len(rows) > 0
        self._table.setVisible(has_rows)
        self._empty_label.setVisible(not has_rows)
        self._count_label.setText(f"{len(rows)} rows")
        self._apply_filter(self._search_input.text())

    def _apply_filter(self, query: str) -> None:
        needle = query.strip().lower()
        visible_count = 0
        for r_idx in range(self._table.rowCount()):
            if not needle:
                self._table.setRowHidden(r_idx, False)
                visible_count += 1
                continue
            match = any(
                needle in (self._table.item(r_idx, c_idx).text().lower() if self._table.item(r_idx, c_idx) else "")
                for c_idx in range(self._table.columnCount())
            )
            self._table.setRowHidden(r_idx, not match)
            if match:
                visible_count += 1
        self._count_label.setText(f"{visible_count} rows")
