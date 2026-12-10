"""Modern KPI dashboard card widget."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget


class StatCard(QFrame):
    """Reusable KPI summary card for the Dashboard."""

    def __init__(
        self,
        title: str,
        value: str,
        subtitle: str,
        badge_text: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("StatCard")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        self._title_label = QLabel(title)
        self._title_label.setObjectName("MetricTitle")
        top_row.addWidget(self._title_label)
        top_row.addStretch(1)

        self._badge_label = QLabel(badge_text)
        self._badge_label.setObjectName("BadgeAccent")
        self._badge_label.setVisible(bool(badge_text))
        top_row.addWidget(self._badge_label)
        layout.addLayout(top_row)

        self._value_label = QLabel(value)
        self._value_label.setObjectName("MetricValue")
        self._value_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._value_label)

        self._subtitle_label = QLabel(subtitle)
        self._subtitle_label.setObjectName("MutedLabel")
        self._subtitle_label.setWordWrap(True)
        layout.addWidget(self._subtitle_label)

    def update_data(self, value: str, subtitle: str, badge_text: str = "") -> None:
        self._value_label.setText(value)
        self._subtitle_label.setText(subtitle)
        self._badge_label.setText(badge_text)
        self._badge_label.setVisible(bool(badge_text))
