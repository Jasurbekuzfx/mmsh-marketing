"""Groups Manager view using a virtualized QTableView for instant rendering with thousands of groups."""

from __future__ import annotations

import os
from typing import Any, Optional

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.database.models import TelegramGroup
from app.database.telegram_repository import TelegramGroupFilter
from app.services.telegram_service import TelegramService


class _SyncGroupsThread(QThread):
    succeeded = Signal(int)
    failed = Signal(object)

    def __init__(
        self,
        service: TelegramService,
        account_id: int,
        api_id: Optional[int],
        api_hash: Optional[str],
    ) -> None:
        super().__init__()
        self._service = service
        self._account_id = account_id
        self._api_id = api_id
        self._api_hash = api_hash

    def run(self) -> None:
        try:
            cnt = self._service.sync_account_groups(
                self._account_id,
                api_id=self._api_id,
                api_hash=self._api_hash,
            )
            self.succeeded.emit(cnt)
        except Exception as exc:
            self.failed.emit(exc)


class GroupsTableModel(QAbstractTableModel):
    """Virtualized table model with clickable checkboxes for 5,000+ groups."""

    check_toggled = Signal(int, bool)

    HEADERS = (
        "ID",
        "Tanlash",
        "Group Name",
        "Group ID",
        "Type",
        "Members",
        "Username / Link",
        "Can Post",
        "Category",
        "Notes",
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._groups: list[TelegramGroup] = []

    def set_groups(self, groups: list[TelegramGroup]) -> None:
        self.beginResetModel()
        self._groups = list(groups)
        self.endResetModel()

    def group_at(self, row: int) -> Optional[TelegramGroup]:
        if 0 <= row < len(self._groups):
            return self._groups[row]
        return None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # type: ignore[override]
        return 0 if parent.isValid() else len(self._groups)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # type: ignore[override]
        return 0 if parent.isValid() else len(self.HEADERS)

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:  # type: ignore[override]
        base = super().flags(index)
        if index.isValid() and index.column() == 1:
            return base | Qt.ItemFlag.ItemIsUserCheckable
        return base

    def headerData(  # type: ignore[override]
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:  # type: ignore[override]
        if not index.isValid():
            return None
        g = self._groups[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.UserRole:
            return g.id

        if col == 1 and role == Qt.ItemDataRole.CheckStateRole:
            return Qt.CheckState.Checked if g.is_selected else Qt.CheckState.Unchecked

        if role != Qt.ItemDataRole.DisplayRole:
            return None

        if col == 0:
            return str(g.id or "")
        if col == 1:
            return "Ha" if g.is_selected else "Yo'q"
        if col == 2:
            return g.title
        if col == 3:
            return str(g.tg_group_id)
        if col == 4:
            return g.group_type
        if col == 5:
            return str(g.member_count) if g.member_count > 0 else "—"
        if col == 6:
            return f"@{g.username}" if g.username else (g.invite_link or "Private")
        if col == 7:
            return "Yes" if g.can_send_messages else "Restricted"
        if col == 8:
            return g.category
        if col == 9:
            return g.notes
        return None

    def setData(  # type: ignore[override]
        self,
        index: QModelIndex,
        value: Any,
        role: int = Qt.ItemDataRole.EditRole,
    ) -> bool:
        if not index.isValid() or index.column() != 1 or role != Qt.ItemDataRole.CheckStateRole:
            return False
        g = self._groups[index.row()]
        if g.id is None:
            return False
        checked = Qt.CheckState(value) == Qt.CheckState.Checked
        g.is_selected = checked
        self.dataChanged.emit(index, index, [Qt.ItemDataRole.CheckStateRole, Qt.ItemDataRole.DisplayRole])
        self.check_toggled.emit(g.id, checked)
        return True


class _EditGroupMetadataDialog(QDialog):
    """Dialog to assign a user-defined category and notes to a Telegram group."""

    def __init__(self, group: TelegramGroup, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Edit Group: {group.title}")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self._cat_input = QLineEdit(group.category)
        self._cat_input.setPlaceholderText("e.g. Central Asia Freight, Cold Chain, Europe")
        self._notes_input = QLineEdit(group.notes)
        self._notes_input.setPlaceholderText("Optional notes or posting rules")
        form.addRow("Category", self._cat_input)
        form.addRow("Notes", self._notes_input)
        layout.addLayout(form)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("SecondaryButton")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save")
        save.setObjectName("PrimaryButton")
        save.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(save)
        layout.addLayout(btns)

    @property
    def category(self) -> str:
        return self._cat_input.text().strip() or "general"

    @property
    def notes(self) -> str:
        return self._notes_input.text().strip()


class GroupsManagerView(QWidget):
    """Manage synchronized Telegram groups, categories, notes, and bulk selection."""

    view_group_requested = Signal(int)

    def __init__(
        self,
        service: TelegramService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._sync_thread: Optional[_SyncGroupsThread] = None
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(200)
        self._search_timer.timeout.connect(self.refresh)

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
        title = QLabel("Groups Manager")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Synchronize, categorize, filter, and select authorized Telegram groups"
        )
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        self._sync_account_combo = QComboBox()
        self._sync_account_combo.setMinimumWidth(200)
        header.addWidget(self._sync_account_combo)

        self._sync_btn = QPushButton("Sync Group List")
        self._sync_btn.setObjectName("PrimaryButton")
        self._sync_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sync_btn.clicked.connect(self._on_sync_groups)
        header.addWidget(self._sync_btn)
        root.addLayout(header)

        # Filters Card
        filter_card = QFrame()
        filter_card.setObjectName("PanelCard")
        f_grid = QGridLayout(filter_card)
        f_grid.setContentsMargins(16, 14, 16, 14)
        f_grid.setHorizontalSpacing(10)
        f_grid.setVerticalSpacing(8)

        self._f_search = QLineEdit()
        self._f_search.setPlaceholderText("Qidirish (nom, @username, kategoriya)...")
        self._f_search.textChanged.connect(lambda _t: self._search_timer.start())

        self._f_type = QComboBox()
        self._f_type.addItems(["ALL", "group", "supergroup", "channel"])

        self._f_category = QComboBox()
        self._f_category.addItem("ALL")

        self._f_can_post = QComboBox()
        self._f_can_post.addItems(["All Permissions", "Can Post", "Restricted"])

        self._f_selected = QComboBox()
        self._f_selected.addItems(["All Selection", "Selected Only", "Unselected Only"])

        apply_btn = QPushButton("Apply")
        apply_btn.setObjectName("PrimaryButton")
        apply_btn.clicked.connect(self.refresh)

        reset_btn = QPushButton("Reset")
        reset_btn.setObjectName("SecondaryButton")
        reset_btn.clicked.connect(self._reset_filters)

        f_grid.addWidget(self._f_search, 0, 0, 1, 2)
        f_grid.addWidget(self._f_type, 0, 2)
        f_grid.addWidget(self._f_category, 0, 3)
        f_grid.addWidget(self._f_can_post, 0, 4)
        f_grid.addWidget(self._f_selected, 0, 5)

        btn_wrap = QHBoxLayout()
        btn_wrap.addWidget(apply_btn)
        btn_wrap.addWidget(reset_btn)
        f_grid.addLayout(btn_wrap, 0, 6)

        root.addWidget(filter_card)

        # Action Toolbar + Virtualized Table
        table_card = QFrame()
        table_card.setObjectName("PanelCard")
        t_layout = QVBoxLayout(table_card)
        t_layout.setContentsMargins(18, 16, 18, 16)
        t_layout.setSpacing(10)

        actions = QHBoxLayout()
        self._count_lbl = QLabel("0 groups")
        self._count_lbl.setObjectName("SectionTitle")
        actions.addWidget(self._count_lbl)
        actions.addStretch(1)

        self._select_btn = QPushButton("Belgilash (Select)")
        self._select_btn.setObjectName("PrimaryButton")
        self._select_btn.clicked.connect(lambda: self._on_bulk_select(True))

        self._select_all_btn = QPushButton("Hammasini belgilash")
        self._select_all_btn.setObjectName("SecondaryButton")
        self._select_all_btn.clicked.connect(self._on_select_all_visible)

        self._deselect_btn = QPushButton("Bekor qilish (Deselect)")
        self._deselect_btn.setObjectName("SecondaryButton")
        self._deselect_btn.clicked.connect(lambda: self._on_bulk_select(False))

        self._edit_meta_btn = QPushButton("Category & Notes")
        self._edit_meta_btn.setObjectName("SecondaryButton")
        self._edit_meta_btn.clicked.connect(self._on_edit_metadata)

        self._details_btn = QPushButton("View Details")
        self._details_btn.setObjectName("SecondaryButton")
        self._details_btn.clicked.connect(self._on_view_details)

        for b in (
            self._select_btn,
            self._select_all_btn,
            self._deselect_btn,
            self._edit_meta_btn,
            self._details_btn,
        ):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            actions.addWidget(b)
        t_layout.addLayout(actions)

        self._model = GroupsTableModel(self)
        self._model.check_toggled.connect(self._on_checkbox_toggled)
        self._table = QTableView()
        self._table.setModel(self._model)
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(32)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self._table.horizontalHeader().setStretchLastSection(True)

        # Fixed initial widths avoid expensive O(N) cell measurement
        col_widths = (55, 75, 250, 115, 95, 80, 150, 90, 110)
        for idx, w in enumerate(col_widths):
            self._table.setColumnWidth(idx, w)

        self._table.setMinimumHeight(340)
        self._table.doubleClicked.connect(self._on_toggle_double_click)
        t_layout.addWidget(self._table)

        tip = QLabel(
            "Maslahat: Shift yoki Ctrl tugmasi bilan bir nechta guruhni belgilab, bittada 'Belgilash (Select)' bosishingiz mumkin."
        )
        tip.setObjectName("MutedLabel")
        t_layout.addWidget(tip)

        root.addWidget(table_card, 1)
        scroll.setWidget(container)
        outer.addWidget(scroll)

    def _reset_filters(self) -> None:
        self._f_search.clear()
        self._f_type.setCurrentIndex(0)
        self._f_category.setCurrentIndex(0)
        self._f_can_post.setCurrentIndex(0)
        self._f_selected.setCurrentIndex(0)
        self.refresh()

    def _build_filter(self) -> TelegramGroupFilter:
        can_post_idx = self._f_can_post.currentIndex()
        can_post = True if can_post_idx == 1 else (False if can_post_idx == 2 else None)

        sel_idx = self._f_selected.currentIndex()
        sel_only = True if sel_idx == 1 else (False if sel_idx == 2 else None)

        return TelegramGroupFilter(
            search_text=self._f_search.text(),
            group_type=self._f_type.currentText(),
            category=self._f_category.currentText(),
            can_post_only=can_post,
            selected_only=sel_only,
        )

    def refresh(self) -> None:
        prev_acc = self._sync_account_combo.currentData()
        self._sync_account_combo.clear()
        for acc in self._service.list_accounts():
            label = f"{acc.full_name or acc.label} ({acc.phone_masked})"
            self._sync_account_combo.addItem(label, acc.id)
        if prev_acc is not None:
            idx = self._sync_account_combo.findData(prev_acc)
            if idx >= 0:
                self._sync_account_combo.setCurrentIndex(idx)

        prev_cat = self._f_category.currentText()
        cats = self._service.get_group_categories()
        self._f_category.clear()
        self._f_category.addItem("ALL")
        self._f_category.addItems(cats)
        cat_idx = self._f_category.findText(prev_cat)
        if cat_idx >= 0:
            self._f_category.setCurrentIndex(cat_idx)

        groups = self._service.list_groups(self._build_filter())
        self._count_lbl.setText(f"{len(groups):,} groups")
        self._model.set_groups(groups)

    def _selected_group_ids(self) -> list[int]:
        sel_model = self._table.selectionModel()
        if sel_model is None:
            return []
        ids: list[int] = []
        for idx in sel_model.selectedRows():
            g = self._model.group_at(idx.row())
            if g is not None and g.id is not None:
                ids.append(g.id)
        return ids

    def _selected_group_id(self) -> Optional[int]:
        ids = self._selected_group_ids()
        return ids[0] if ids else None

    def _on_sync_groups(self) -> None:
        acc_id = self._sync_account_combo.currentData()
        if acc_id is None:
            QMessageBox.information(
                self,
                "No Account",
                "Connect an authorized Telegram account in Telegram Ulash first.",
            )
            return

        env_id = os.environ.get("TELEGRAM_API_ID", "").strip()
        api_id = int(env_id) if env_id.isdigit() else None
        api_hash = os.environ.get("TELEGRAM_API_HASH", "").strip() or None

        self._sync_btn.setEnabled(False)
        self._sync_btn.setText("Syncing...")

        self._sync_thread = _SyncGroupsThread(self._service, int(acc_id), api_id, api_hash)
        self._sync_thread.succeeded.connect(self._on_sync_done)
        self._sync_thread.failed.connect(self._on_sync_error)
        self._sync_thread.start()

    def _on_sync_done(self, count: int) -> None:
        self._sync_btn.setEnabled(True)
        self._sync_btn.setText("Sync Group List")
        self.refresh()
        QMessageBox.information(self, "Sync Complete", f"Synchronized {count} groups.")

    def _on_sync_error(self, exc: Exception) -> None:
        self._sync_btn.setEnabled(True)
        self._sync_btn.setText("Sync Group List")
        QMessageBox.warning(self, "Group Sync Error", str(exc))

    def _on_checkbox_toggled(self, group_id: int, checked: bool) -> None:
        self._service.set_groups_selected([group_id], checked)

    def _on_select_all_visible(self) -> None:
        ids = [
            g.id
            for row in range(self._model.rowCount())
            if (g := self._model.group_at(row)) is not None and g.id is not None
        ]
        if not ids:
            return
        self._service.set_groups_selected(ids, True)
        self.refresh()

    def _on_bulk_select(self, selected: bool) -> None:
        ids = self._selected_group_ids()
        if not ids:
            QMessageBox.information(self, "No Selection", "Kamida bitta guruhni tanlang.")
            return
        self._service.set_groups_selected(ids, selected)
        self.refresh()

    def _on_toggle_double_click(self, index: QModelIndex) -> None:
        g = self._model.group_at(index.row())
        if g is not None and g.id is not None:
            self._service.set_groups_selected([g.id], not g.is_selected)
            self.refresh()

    def _on_edit_metadata(self) -> None:
        gid = self._selected_group_id()
        if gid is None:
            QMessageBox.information(self, "No Selection", "Please select a group row.")
            return
        group = self._service.get_group(gid)
        if group is None:
            return
        dlg = _EditGroupMetadataDialog(group, self)
        if dlg.exec():
            self._service.update_group_metadata(gid, dlg.category, dlg.notes)
            self.refresh()

    def _on_view_details(self) -> None:
        gid = self._selected_group_id()
        if gid is None:
            QMessageBox.information(self, "No Selection", "Please select a group row.")
            return
        self.view_group_requested.emit(gid)
