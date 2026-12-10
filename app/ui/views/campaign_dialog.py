"""Campaign Creation/Edit Dialog and Campaign Preview Confirmation Dialog."""

from __future__ import annotations

import json
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.database.models import Campaign, TelegramGroup
from app.database.telegram_repository import TelegramGroupFilter
from app.services.campaign_service import CampaignPreview, CampaignService, CampaignValidationError
from app.services.telegram_service import TelegramService
from app.services.template_service import TEMPLATE_PLACEHOLDERS, TemplateService


class CampaignDialog(QDialog):
    """Create or edit an advertising campaign with group selection and placeholder values."""

    def __init__(
        self,
        campaign_service: CampaignService,
        telegram_service: TelegramService,
        template_service: TemplateService,
        existing: Optional[Campaign] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._campaign_service = campaign_service
        self._telegram_service = telegram_service
        self._template_service = template_service
        self._existing = existing
        self._saved_campaign: Optional[Campaign] = None

        self._included_ids: set[int] = set()
        self._excluded_ids: set[int] = set()
        self._all_groups: list[TelegramGroup] = []

        self.setWindowTitle("Edit Campaign" if existing else "Create Advertising Campaign")
        self.setMinimumSize(820, 660)
        self._build_ui()
        self._load_initial_data()

    @property
    def saved_campaign(self) -> Optional[Campaign]:
        return self._saved_campaign

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        top_form = QGridLayout()
        top_form.setSpacing(10)

        self._name_input = QLineEdit()
        self._name_input.setPlaceholderText("e.g. Weekly Tashkent-Almaty Reefer Capacity")

        self._account_combo = QComboBox()
        self._template_combo = QComboBox()

        self._daily_limit = QSpinBox()
        self._daily_limit.setRange(1, 200)
        self._daily_limit.setValue(30)

        self._interval_min = QSpinBox()
        self._interval_min.setRange(1, 120)
        self._interval_min.setValue(2)
        self._interval_min.setSuffix(" daq")

        top_form.addWidget(QLabel("Campaign Name *"), 0, 0)
        top_form.addWidget(self._name_input, 0, 1, 1, 3)
        top_form.addWidget(QLabel("Telegram Account *"), 1, 0)
        top_form.addWidget(self._account_combo, 1, 1)
        top_form.addWidget(QLabel("Message Template *"), 1, 2)
        top_form.addWidget(self._template_combo, 1, 3)
        top_form.addWidget(QLabel("Daily Limit"), 2, 0)
        top_form.addWidget(self._daily_limit, 2, 1)
        top_form.addWidget(QLabel("Oraliq (daqiqa)"), 2, 2)
        top_form.addWidget(self._interval_min, 2, 3)
        root.addLayout(top_form)

        # Placeholder values
        ph_title = QLabel("Dynamic Message Placeholders")
        ph_title.setObjectName("SectionTitle")
        root.addWidget(ph_title)

        ph_grid = QGridLayout()
        ph_grid.setSpacing(8)
        self._payload_inputs: dict[str, QLineEdit] = {}
        for idx, ph in enumerate(TEMPLATE_PLACEHOLDERS):
            inp = QLineEdit()
            inp.setPlaceholderText(f"{{{ph}}}")
            self._payload_inputs[ph] = inp
            row = idx // 2
            col = (idx % 2) * 2
            ph_grid.addWidget(QLabel(ph.replace("_", " ").title()), row, col)
            ph_grid.addWidget(inp, row, col + 1)
        root.addLayout(ph_grid)

        # Group Selection Section
        grp_header = QHBoxLayout()
        grp_title = QLabel("Target Group Selection (Authorized & Promotional-Permitted Only)")
        grp_title.setObjectName("SectionTitle")
        self._selected_count_lbl = QLabel("0 selected")
        self._selected_count_lbl.setObjectName("BadgeAccent")
        grp_header.addWidget(grp_title)
        grp_header.addStretch(1)
        grp_header.addWidget(self._selected_count_lbl)
        root.addLayout(grp_header)

        filter_row = QHBoxLayout()
        self._grp_cat_filter = QComboBox()
        self._grp_cat_filter.addItem("ALL")
        self._grp_cat_filter.currentTextChanged.connect(self._render_group_table)

        self._grp_perm_only = QCheckBox("Can Post Only")
        self._grp_perm_only.toggled.connect(self._render_group_table)

        sel_cat_btn = QPushButton("Select Category")
        sel_cat_btn.setObjectName("SecondaryButton")
        sel_cat_btn.clicked.connect(self._select_by_category)

        permit_btn = QPushButton("Toggle Permits Promo")
        permit_btn.setObjectName("SecondaryButton")
        permit_btn.clicked.connect(self._toggle_promo_permission)

        exclude_btn = QPushButton("Toggle Exclude")
        exclude_btn.setObjectName("SecondaryButton")
        exclude_btn.clicked.connect(self._toggle_exclude_selected)

        filter_row.addWidget(QLabel("Category:"))
        filter_row.addWidget(self._grp_cat_filter)
        filter_row.addWidget(self._grp_perm_only)
        filter_row.addStretch(1)
        filter_row.addWidget(sel_cat_btn)
        filter_row.addWidget(permit_btn)
        filter_row.addWidget(exclude_btn)
        root.addLayout(filter_row)

        self._grp_table = QTableWidget(0, 7)
        self._grp_table.setHorizontalHeaderLabels(
            ["ID", "Selected", "Excluded", "Group Name", "Category", "Can Post", "Permits Promo"]
        )
        self._grp_table.setAlternatingRowColors(True)
        self._grp_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._grp_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._grp_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._grp_table.verticalHeader().setVisible(False)
        self._grp_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._grp_table.horizontalHeader().setStretchLastSection(True)
        self._grp_table.doubleClicked.connect(self._toggle_include_row)
        root.addWidget(self._grp_table, 1)

        btn_row = QHBoxLayout()
        toggle_btn = QPushButton("Include / Uninclude Row")
        toggle_btn.setObjectName("SecondaryButton")
        toggle_btn.clicked.connect(self._toggle_include_row)
        btn_row.addWidget(toggle_btn)
        btn_row.addStretch(1)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("SecondaryButton")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save Campaign")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        root.addLayout(btn_row)

    def _load_initial_data(self) -> None:
        for acc in self._telegram_service.list_accounts():
            lbl = f"{acc.full_name or acc.label} ({acc.phone_masked}) [{acc.status}]"
            self._account_combo.addItem(lbl, acc.id)

        for tpl in self._template_service.list_templates():
            self._template_combo.addItem(f"{tpl.name} ({tpl.category})", tpl.id)

        cats = self._telegram_service.get_group_categories()
        self._grp_cat_filter.addItems(cats)

        if self._existing is not None:
            self._name_input.setText(self._existing.name)
            self._daily_limit.setValue(self._existing.daily_limit)
            self._interval_min.setValue(max(1, round(self._existing.interval_seconds / 60)))

            if self._existing.account_id is not None:
                idx = self._account_combo.findData(self._existing.account_id)
                if idx >= 0:
                    self._account_combo.setCurrentIndex(idx)
            if self._existing.template_id is not None:
                idx = self._template_combo.findData(self._existing.template_id)
                if idx >= 0:
                    self._template_combo.setCurrentIndex(idx)

            try:
                payload = json.loads(self._existing.payload_json or "{}")
            except json.JSONDecodeError:
                payload = {}
            for k, inp in self._payload_inputs.items():
                if k in payload:
                    inp.setText(str(payload[k]))

            for grp, is_exc in self._campaign_service.get_campaign_group_links(self._existing.id):
                if grp.id is not None:
                    if is_exc:
                        self._excluded_ids.add(grp.id)
                    else:
                        self._included_ids.add(grp.id)

        self._render_group_table()

    def _render_group_table(self) -> None:
        cat = self._grp_cat_filter.currentText()
        can_post = True if self._grp_perm_only.isChecked() else None
        self._all_groups = self._telegram_service.list_groups(
            TelegramGroupFilter(category=cat, can_post_only=can_post)
        )
        self._grp_table.setRowCount(len(self._all_groups))
        for r_idx, g in enumerate(self._all_groups):
            gid = g.id or 0
            vals = [
                str(gid),
                "Yes" if gid in self._included_ids else "No",
                "Excluded" if gid in self._excluded_ids else "—",
                g.title,
                g.category,
                "Yes" if g.can_send_messages else "No",
                "Yes" if g.permits_promotional else "No",
            ]
            for c_idx, val in enumerate(vals):
                self._grp_table.setItem(r_idx, c_idx, QTableWidgetItem(val))
        self._selected_count_lbl.setText(f"{len(self._included_ids)} selected")

    def _current_group_id(self) -> Optional[int]:
        row = self._grp_table.currentRow()
        if row < 0:
            return None
        item = self._grp_table.item(row, 0)
        return int(item.text()) if item and item.text().isdigit() else None

    def _toggle_include_row(self) -> None:
        gid = self._current_group_id()
        if gid is None:
            return
        if gid in self._included_ids:
            self._included_ids.remove(gid)
        else:
            self._included_ids.add(gid)
            self._excluded_ids.discard(gid)
        self._render_group_table()

    def _toggle_exclude_selected(self) -> None:
        gid = self._current_group_id()
        if gid is None:
            return
        if gid in self._excluded_ids:
            self._excluded_ids.remove(gid)
        else:
            self._excluded_ids.add(gid)
            self._included_ids.discard(gid)
        self._render_group_table()

    def _select_by_category(self) -> None:
        for g in self._all_groups:
            if g.id is not None and g.can_send_messages and g.permits_promotional and g.id not in self._excluded_ids:
                self._included_ids.add(g.id)
        self._render_group_table()

    def _toggle_promo_permission(self) -> None:
        gid = self._current_group_id()
        if gid is None:
            return
        grp = self._telegram_service.get_group(gid)
        if grp is not None:
            self._campaign_service.set_group_promotional_permission(gid, not grp.permits_promotional)
            self._render_group_table()

    def _on_save(self) -> None:
        payload = {k: inp.text().strip() for k, inp in self._payload_inputs.items()}
        account_id = self._account_combo.currentData()
        template_id = self._template_combo.currentData()

        try:
            if self._existing is None:
                self._saved_campaign = self._campaign_service.create_campaign(
                    name=self._name_input.text(),
                    account_id=account_id,
                    template_id=template_id,
                    payload=payload,
                    included_group_ids=sorted(self._included_ids),
                    excluded_group_ids=sorted(self._excluded_ids),
                    daily_limit=self._daily_limit.value(),
                    interval_seconds=self._interval_min.value() * 60,
                )
            else:
                self._saved_campaign = self._campaign_service.update_campaign(
                    self._existing.id,
                    name=self._name_input.text(),
                    account_id=account_id,
                    template_id=template_id,
                    payload=payload,
                    included_group_ids=sorted(self._included_ids),
                    excluded_group_ids=sorted(self._excluded_ids),
                    daily_limit=self._daily_limit.value(),
                    interval_seconds=self._interval_min.value() * 60,
                )
        except CampaignValidationError as exc:
            QMessageBox.warning(self, "Campaign Validation", str(exc))
            return
        self.accept()


class CampaignPreviewDialog(QDialog):
    """Displays exact rendered message and eligible/skipped groups for explicit confirmation."""

    def __init__(
        self,
        preview: CampaignPreview,
        confirm_mode: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Campaign Preview: {preview.campaign.name}")
        self.setMinimumSize(640, 520)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        msg_lbl = QLabel("Exact Message to Send:")
        msg_lbl.setObjectName("SectionTitle")
        root.addWidget(msg_lbl)

        msg_box = QPlainTextEdit(preview.rendered_message)
        msg_box.setReadOnly(True)
        msg_box.setMaximumHeight(160)
        root.addWidget(msg_box)

        summary_lbl = QLabel(
            f"Eligible Groups: {len(preview.eligible_groups)}   •   "
            f"Skipped / Restricted: {len(preview.skipped_groups)}"
        )
        summary_lbl.setObjectName("BadgeAccent")
        root.addWidget(summary_lbl)

        tbl = QTableWidget(len(preview.eligible_groups) + len(preview.skipped_groups), 3)
        tbl.setHorizontalHeaderLabels(["Group Name", "Eligibility", "Reason / Status"])
        tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tbl.verticalHeader().setVisible(False)
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        row_idx = 0
        for g in preview.eligible_groups:
            tbl.setItem(row_idx, 0, QTableWidgetItem(g.title))
            tbl.setItem(row_idx, 1, QTableWidgetItem("ELIGIBLE"))
            tbl.setItem(row_idx, 2, QTableWidgetItem("Authorized & promotional permitted"))
            row_idx += 1
        for g, reason in preview.skipped_groups:
            tbl.setItem(row_idx, 0, QTableWidgetItem(g.title))
            tbl.setItem(row_idx, 1, QTableWidgetItem("SKIPPED"))
            tbl.setItem(row_idx, 2, QTableWidgetItem(reason))
            row_idx += 1
        root.addWidget(tbl, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        close_btn = QPushButton("Cancel" if confirm_mode else "Close")
        close_btn.setObjectName("SecondaryButton")
        close_btn.clicked.connect(self.reject)
        btns.addWidget(close_btn)

        if confirm_mode:
            confirm_btn = QPushButton("Confirm & Start Sending")
            confirm_btn.setObjectName("PrimaryButton")
            confirm_btn.clicked.connect(self.accept)
            btns.addWidget(confirm_btn)

        root.addLayout(btns)
