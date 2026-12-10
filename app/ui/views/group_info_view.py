"""Group Information view displaying detailed metadata for a selected Telegram group."""

from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from app.services.telegram_service import TelegramService


class GroupInfoView(QWidget):
    """Read-only detailed metadata inspector for synchronized Telegram groups."""

    def __init__(
        self,
        service: TelegramService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(16)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Group Information")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Inspect synchronized group metadata, permissions, and slow-mode constraints"
        )
        subtitle.setObjectName("PageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        self._selector = QComboBox()
        self._selector.setMinimumWidth(280)
        self._selector.currentIndexChanged.connect(self._on_group_changed)
        header.addWidget(self._selector)
        root.addLayout(header)

        card = QFrame()
        card.setObjectName("PanelCard")
        form = QFormLayout(card)
        form.setContentsMargins(22, 20, 22, 20)
        form.setSpacing(12)

        self._fields: dict[str, QLabel] = {}
        labels = [
            ("title", "Group Name"),
            ("tg_group_id", "Telegram Group ID"),
            ("group_type", "Group Type"),
            ("member_count", "Member Count"),
            ("link", "Username / Public Link"),
            ("can_send", "Can Post Messages"),
            ("slow_mode", "Slow Mode Cooldown"),
            ("selected", "Selected"),
            ("category", "Category"),
            ("notes", "Notes"),
            ("updated_at", "Last Updated"),
        ]
        for key, caption in labels:
            lbl = QLabel("—")
            lbl.setObjectName("SecondaryLabel")
            lbl.setWordWrap(True)
            self._fields[key] = lbl
            form.addRow(QLabel(f"{caption}:"), lbl)

        root.addWidget(card)
        root.addStretch(1)

    def select_group(self, group_id: int) -> None:
        self.refresh(selected_group_id=group_id)

    def refresh(self, selected_group_id: Optional[int] = None) -> None:
        prev_id = selected_group_id or self._selector.currentData()
        groups = self._service.list_groups()

        self._selector.setUpdatesEnabled(False)
        self._selector.blockSignals(True)
        self._selector.clear()
        for g in groups[:500]:
            self._selector.addItem(f"{g.title} ({g.group_type})", g.id)
        if prev_id is not None:
            idx = self._selector.findData(prev_id)
            if idx >= 0:
                self._selector.setCurrentIndex(idx)
            else:
                g_exact = self._service.get_group(int(prev_id))
                if g_exact is not None:
                    self._selector.insertItem(0, f"{g_exact.title} ({g_exact.group_type})", g_exact.id)
                    self._selector.setCurrentIndex(0)
        self._selector.blockSignals(False)
        self._selector.setUpdatesEnabled(True)
        self._on_group_changed()

    def _on_group_changed(self) -> None:
        gid = self._selector.currentData()
        if gid is None:
            for lbl in self._fields.values():
                lbl.setText("—")
            return
        g = self._service.get_group(int(gid))
        if g is None:
            return
        self._fields["title"].setText(g.title)
        self._fields["tg_group_id"].setText(str(g.tg_group_id))
        self._fields["group_type"].setText(g.group_type)
        self._fields["member_count"].setText(str(g.member_count) if g.member_count > 0 else "Unavailable")
        self._fields["link"].setText(
            f"@{g.username} ({g.invite_link})" if g.username else (g.invite_link or "Private / No public link")
        )
        self._fields["can_send"].setText("Yes" if g.can_send_messages else "No (Restricted)")
        self._fields["slow_mode"].setText(f"{g.slow_mode_seconds}s" if g.slow_mode_seconds > 0 else "None")
        self._fields["selected"].setText("Yes" if g.is_selected else "No")
        self._fields["category"].setText(g.category)
        self._fields["notes"].setText(g.notes or "—")
        self._fields["updated_at"].setText(g.updated_at or "—")
