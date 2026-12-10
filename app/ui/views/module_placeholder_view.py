"""Honest module status view for modules scheduled in subsequent phases."""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget


class ModulePlaceholderView(QWidget):
    """Displays module scope and database readiness without fake controls."""

    def __init__(
        self,
        title: str,
        description: str,
        capabilities: Sequence[str],
        db_tables: Sequence[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._build_ui(title, description, capabilities, db_tables)

    def _build_ui(
        self,
        title: str,
        description: str,
        capabilities: Sequence[str],
        db_tables: Sequence[str],
    ) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        header = QHBoxLayout()
        title_lbl = QLabel(title)
        title_lbl.setObjectName("PageTitle")
        badge = QLabel("Shell Ready • Next Phase")
        badge.setObjectName("BadgeAccent")
        header.addWidget(title_lbl)
        header.addStretch(1)
        header.addWidget(badge)
        root.addLayout(header)

        desc_lbl = QLabel(description)
        desc_lbl.setObjectName("PageSubtitle")
        desc_lbl.setWordWrap(True)
        root.addWidget(desc_lbl)

        card = QFrame()
        card.setObjectName("PanelCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 18, 20, 18)
        card_layout.setSpacing(10)

        cap_title = QLabel("Planned Module Capabilities")
        cap_title.setObjectName("SectionTitle")
        card_layout.addWidget(cap_title)

        for cap in capabilities:
            item = QLabel(f"•  {cap}")
            item.setObjectName("SecondaryLabel")
            item.setWordWrap(True)
            card_layout.addWidget(item)

        if db_tables:
            db_title = QLabel("Initialized SQLite Tables")
            db_title.setObjectName("SectionTitle")
            db_title.setContentsMargins(0, 10, 0, 0)
            card_layout.addWidget(db_title)
            tables_lbl = QLabel(", ".join(db_tables))
            tables_lbl.setObjectName("MutedLabel")
            tables_lbl.setWordWrap(True)
            card_layout.addWidget(tables_lbl)

        note = QLabel(
            "This module's route, navigation, and database schema are initialized. "
            "Interactive controls will be added in the next implementation phase."
        )
        note.setObjectName("MutedLabel")
        note.setWordWrap(True)
        note.setAlignment(Qt.AlignmentFlag.AlignLeft)
        note.setContentsMargins(0, 8, 0, 0)
        card_layout.addWidget(note)

        root.addWidget(card)
        root.addStretch(1)
