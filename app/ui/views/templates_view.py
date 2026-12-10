"""Message Templates Manager view with dynamic placeholders and live preview."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.services.template_service import (
    TEMPLATE_PLACEHOLDERS,
    TemplateService,
    TemplateValidationError,
    render_template_text,
)

_SAMPLE_PREVIEW_VARS = {
    "origin": "Tashkent, Uzbekistan",
    "destination": "Almaty, Kazakhstan",
    "cargo": "Fresh Produce",
    "weight": "20 t",
    "vehicle": "REFRIGERATOR",
    "price": "2,400 USD",
    "loading_date": "2026-12-15",
    "contact": "@dispatch_uz",
}


class MessageTemplatesView(QWidget):
    """Create, edit, duplicate, preview, and delete freight message templates."""

    def __init__(
        self,
        service: TemplateService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._editing_id: Optional[int] = None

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
        title = QLabel("Message Templates")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Build reusable logistics templates with dynamic placeholders and live preview"
        )
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        new_btn = QPushButton("+ New Template")
        new_btn.setObjectName("PrimaryButton")
        new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_btn.clicked.connect(self._on_new)
        header.addWidget(new_btn)
        root.addLayout(header)

        body_row = QHBoxLayout()
        body_row.setSpacing(16)

        # Left: Templates Table
        left_card = QFrame()
        left_card.setObjectName("PanelCard")
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(16, 16, 16, 16)
        left_layout.setSpacing(10)

        search_row = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search templates...")
        self._search.textChanged.connect(self.refresh)
        search_row.addWidget(self._search)
        left_layout.addLayout(search_row)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["ID", "Name", "Category", "Updated"])
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.itemSelectionChanged.connect(self._on_select_row)
        left_layout.addWidget(self._table, 1)

        left_btns = QHBoxLayout()
        dup_btn = QPushButton("Duplicate")
        dup_btn.setObjectName("SecondaryButton")
        dup_btn.clicked.connect(self._on_duplicate)
        del_btn = QPushButton("Delete")
        del_btn.setObjectName("SecondaryButton")
        del_btn.clicked.connect(self._on_delete)
        left_btns.addWidget(dup_btn)
        left_btns.addWidget(del_btn)
        left_layout.addLayout(left_btns)

        body_row.addWidget(left_card, 2)

        # Right: Editor & Preview
        right_card = QFrame()
        right_card.setObjectName("PanelCard")
        right_layout = QVBoxLayout(right_card)
        right_layout.setContentsMargins(18, 16, 18, 16)
        right_layout.setSpacing(12)

        form_grid = QGridLayout()
        form_grid.setSpacing(10)
        self._name_input = QLineEdit()
        self._name_input.setPlaceholderText("e.g. Tashkent-Almaty Reefer Offer")
        self._cat_input = QLineEdit("freight")
        self._cat_input.setPlaceholderText("e.g. freight, capacity, urgent")
        self._desc_input = QLineEdit()
        self._desc_input.setPlaceholderText("Optional template description")

        form_grid.addWidget(QLabel("Template Name *"), 0, 0)
        form_grid.addWidget(self._name_input, 0, 1)
        form_grid.addWidget(QLabel("Category"), 0, 2)
        form_grid.addWidget(self._cat_input, 0, 3)
        form_grid.addWidget(QLabel("Description"), 1, 0)
        form_grid.addWidget(self._desc_input, 1, 1, 1, 3)
        right_layout.addLayout(form_grid)

        # Placeholder buttons
        ph_label = QLabel("Insert Dynamic Placeholder:")
        ph_label.setObjectName("MutedLabel")
        right_layout.addWidget(ph_label)

        ph_row = QHBoxLayout()
        ph_row.setSpacing(6)
        for ph in TEMPLATE_PLACEHOLDERS:
            btn = QPushButton(f"{{{ph}}}")
            btn.setObjectName("SecondaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, p=ph: self._insert_placeholder(p))
            ph_row.addWidget(btn)
        right_layout.addLayout(ph_row)

        self._body_edit = QPlainTextEdit()
        self._body_edit.setPlaceholderText(
            "Enter formatted message text using placeholders like {origin}, {destination}, {cargo}, {weight}, {vehicle}, {price}, {loading_date}, {contact}..."
        )
        self._body_edit.setMinimumHeight(140)
        self._body_edit.textChanged.connect(self._update_preview)
        right_layout.addWidget(self._body_edit)

        meta_row = QHBoxLayout()
        self._char_count_lbl = QLabel("0 characters")
        self._char_count_lbl.setObjectName("BadgeAccent")
        meta_row.addWidget(self._char_count_lbl)
        meta_row.addStretch(1)

        save_btn = QPushButton("Save Template")
        save_btn.setObjectName("PrimaryButton")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._on_save)
        meta_row.addWidget(save_btn)
        right_layout.addLayout(meta_row)

        prev_title = QLabel("Live Template Preview (Sample Values)")
        prev_title.setObjectName("SectionTitle")
        right_layout.addWidget(prev_title)

        self._preview_box = QPlainTextEdit()
        self._preview_box.setReadOnly(True)
        self._preview_box.setMinimumHeight(110)
        right_layout.addWidget(self._preview_box)

        body_row.addWidget(right_card, 3)
        root.addLayout(body_row, 1)

        scroll.setWidget(container)
        outer.addWidget(scroll)
        self._update_preview()

    def _insert_placeholder(self, name: str) -> None:
        self._body_edit.insertPlainText(f"{{{name}}}")
        self._body_edit.setFocus()

    def _update_preview(self) -> None:
        raw = self._body_edit.toPlainText()
        self._char_count_lbl.setText(f"{len(raw)} characters")
        self._preview_box.setPlainText(render_template_text(raw, _SAMPLE_PREVIEW_VARS))

    def _on_new(self) -> None:
        self._editing_id = None
        self._table.clearSelection()
        self._name_input.clear()
        self._desc_input.clear()
        self._cat_input.setText("freight")
        self._body_edit.clear()
        self._name_input.setFocus()

    def _on_select_row(self) -> None:
        row = self._table.currentRow()
        if row < 0:
            return
        item = self._table.item(row, 0)
        if item is None or not item.text().isdigit():
            return
        tpl = self._service.get_template(int(item.text()))
        if tpl is None:
            return
        self._editing_id = tpl.id
        self._name_input.setText(tpl.name)
        self._cat_input.setText(tpl.category)
        self._desc_input.setText(tpl.description)
        self._body_edit.setPlainText(tpl.body)

    def _on_save(self) -> None:
        try:
            if self._editing_id is None:
                created = self._service.create_template(
                    name=self._name_input.text(),
                    description=self._desc_input.text(),
                    category=self._cat_input.text(),
                    body=self._body_edit.toPlainText(),
                )
                self._editing_id = created.id
            else:
                self._service.update_template(
                    self._editing_id,
                    name=self._name_input.text(),
                    description=self._desc_input.text(),
                    category=self._cat_input.text(),
                    body=self._body_edit.toPlainText(),
                )
        except TemplateValidationError as exc:
            QMessageBox.warning(self, "Template Validation", str(exc))
            return
        except Exception as exc:
            QMessageBox.warning(self, "Error", str(exc))
            return

        self.refresh()

    def _on_duplicate(self) -> None:
        if self._editing_id is None:
            QMessageBox.information(self, "No Selection", "Select a template to duplicate.")
            return
        dup = self._service.duplicate_template(self._editing_id)
        self._editing_id = dup.id
        self.refresh()

    def _on_delete(self) -> None:
        if self._editing_id is None:
            QMessageBox.information(self, "No Selection", "Select a template to delete.")
            return
        reply = QMessageBox.question(
            self,
            "Delete Template",
            "Delete the selected message template?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._service.delete_template(self._editing_id)
            self._on_new()
            self.refresh()

    def refresh(self) -> None:
        templates = self._service.list_templates(self._search.text())
        self._table.setRowCount(len(templates))
        for r_idx, t in enumerate(templates):
            vals = [str(t.id or ""), t.name, t.category, t.updated_at or ""]
            for c_idx, val in enumerate(vals):
                self._table.setItem(r_idx, c_idx, QTableWidgetItem(val))
