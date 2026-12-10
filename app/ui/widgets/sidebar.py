"""Smooth collapsible navigation sidebar."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.ui.theme import load_mmsh_logo_pixmap


@dataclass(frozen=True, slots=True)
class NavItem:
    key: str
    title: str
    icon_text: str
    advanced: bool = False


class SidebarWidget(QWidget):
    """Collapsible navigation sidebar with active route indicator."""

    route_selected = Signal(str)
    collapse_toggled = Signal(bool)

    EXPANDED_WIDTH = 246
    COLLAPSED_WIDTH = 68

    def __init__(
        self,
        items: Sequence[NavItem],
        collapsed: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self._items = list(items)
        self._buttons: dict[str, QPushButton] = {}
        self._collapsed = collapsed
        self._show_advanced = False
        self._active_key: str = ""

        initial_width = self.COLLAPSED_WIDTH if collapsed else self.EXPANDED_WIDTH
        self.setMinimumWidth(initial_width)
        self.setMaximumWidth(initial_width)

        self._anim_min = QPropertyAnimation(self, b"minimumWidth", self)
        self._anim_max = QPropertyAnimation(self, b"maximumWidth", self)
        for anim in (self._anim_min, self._anim_max):
            anim.setDuration(200)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 14, 10, 12)
        root.setSpacing(10)

        # Brand header
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(4, 2, 4, 6)
        brand_row.setSpacing(10)

        self._logo_badge = QLabel()
        self._logo_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._logo_badge.setFixedSize(42, 42)
        self._logo_badge.setStyleSheet(
            "background-color: #000000; border: 1px solid #7C3AED; border-radius: 9px; padding: 2px;"
        )
        logo_pix = load_mmsh_logo_pixmap(38, 38)
        if not logo_pix.isNull():
            self._logo_badge.setPixmap(logo_pix)
        else:
            self._logo_badge.setText("MMSH")
        brand_row.addWidget(self._logo_badge)

        self._brand_text_wrap = QWidget()
        brand_text_layout = QVBoxLayout(self._brand_text_wrap)
        brand_text_layout.setContentsMargins(0, 0, 0, 0)
        brand_text_layout.setSpacing(0)

        brand_title = QLabel("MMSH FREIGHT")
        brand_title.setObjectName("BrandTitle")
        brand_sub = QLabel("INTELLIGENCE PRO")
        brand_sub.setObjectName("BrandSubtitle")
        brand_text_layout.addWidget(brand_title)
        brand_text_layout.addWidget(brand_sub)
        brand_row.addWidget(self._brand_text_wrap, 1)

        root.addLayout(brand_row)

        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFixedHeight(1)
        root.addWidget(divider)

        # Scrollable nav list
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        nav_container = QWidget()
        nav_layout = QVBoxLayout(nav_container)
        nav_layout.setContentsMargins(0, 4, 0, 4)
        nav_layout.setSpacing(4)

        for item in self._items:
            btn = QPushButton()
            btn.setObjectName("NavButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.setToolTip(item.title)
            btn.clicked.connect(lambda _checked=False, k=item.key: self.route_selected.emit(k))
            self._buttons[item.key] = btn
            nav_layout.addWidget(btn)

        nav_layout.addStretch(1)
        scroll.setWidget(nav_container)
        root.addWidget(scroll, 1)

        # Toggle advanced modules visibility
        self._more_btn = QPushButton()
        self._more_btn.setObjectName("SecondaryButton")
        self._more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._more_btn.clicked.connect(self._toggle_advanced)
        root.addWidget(self._more_btn)

        # Collapse toggle button
        self._collapse_btn = QPushButton()
        self._collapse_btn.setObjectName("SecondaryButton")
        self._collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._collapse_btn.clicked.connect(self.toggle_collapse)
        root.addWidget(self._collapse_btn)

        self._sync_labels()

    def _toggle_advanced(self) -> None:
        self._show_advanced = not self._show_advanced
        self._sync_labels()

    def set_active_route(self, key: str) -> None:
        self._active_key = key
        for btn_key, btn in self._buttons.items():
            btn.setProperty("active", "true" if btn_key == key else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def toggle_collapse(self) -> None:
        self._collapsed = not self._collapsed
        target = self.COLLAPSED_WIDTH if self._collapsed else self.EXPANDED_WIDTH
        self._anim_min.stop()
        self._anim_max.stop()
        self._anim_min.setStartValue(self.width())
        self._anim_min.setEndValue(target)
        self._anim_max.setStartValue(self.width())
        self._anim_max.setEndValue(target)
        self._anim_min.start()
        self._anim_max.start()
        self._sync_labels()
        self.collapse_toggled.emit(self._collapsed)

    def _sync_labels(self) -> None:
        self._brand_text_wrap.setVisible(not self._collapsed)
        for item in self._items:
            btn = self._buttons[item.key]
            btn.setVisible(self._show_advanced or not item.advanced)
            if self._collapsed:
                btn.setText(item.icon_text)
                btn.setStyleSheet("text-align: center; padding: 10px 0px;")
            else:
                btn.setText(f"  {item.icon_text}   {item.title}")
                btn.setStyleSheet("")
        if self._collapsed:
            self._more_btn.setText("⋯")
            self._collapse_btn.setText("»")
        else:
            self._more_btn.setText(
                "▴  Sodda rejim" if self._show_advanced else "⋯  Barcha bo'limlar"
            )
            self._collapse_btn.setText("«  Yig'ish")
