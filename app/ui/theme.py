"""Theme system supporting Dark Navy + Purple and Light themes."""

from __future__ import annotations

from dataclasses import dataclass
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QPalette, QPixmap
from PySide6.QtWidgets import QApplication

from app.core.config import get_bundle_dir


def load_mmsh_logo_pixmap(width: int, height: int) -> QPixmap:
    """Load the original MMSH logo PNG preserving aspect ratio and quality."""
    logo_path = get_bundle_dir() / "assets" / "icons" / "mmsh_logo.png"
    if not logo_path.exists():
        return QPixmap()
    pix = QPixmap(str(logo_path))
    if pix.isNull():
        return pix
    return pix.scaled(
        width,
        height,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


@dataclass(frozen=True, slots=True)
class ThemePalette:
    name: str
    bg_window: str
    bg_sidebar: str
    bg_surface: str
    bg_card: str
    bg_elevated: str
    bg_input: str
    border: str
    border_strong: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_soft: str
    accent_text: str
    success: str
    warning: str
    danger: str
    info: str
    chart_grid: str


DARK_THEME = ThemePalette(
    name="dark",
    bg_window="#0B1120",
    bg_sidebar="#0F172A",
    bg_surface="#111827",
    bg_card="#162033",
    bg_elevated="#1E293B",
    bg_input="#0F172A",
    border="#23304A",
    border_strong="#334155",
    text_primary="#F8FAFC",
    text_secondary="#94A3B8",
    text_muted="#64748B",
    accent="#7C3AED",
    accent_hover="#8B5CF6",
    accent_pressed="#6D28D9",
    accent_soft="#2E1065",
    accent_text="#C4B5FD",
    success="#10B981",
    warning="#F59E0B",
    danger="#EF4444",
    info="#38BDF8",
    chart_grid="#1E293B",
)

LIGHT_THEME = ThemePalette(
    name="light",
    bg_window="#F3F5FA",
    bg_sidebar="#FFFFFF",
    bg_surface="#FFFFFF",
    bg_card="#FFFFFF",
    bg_elevated="#F1F5F9",
    bg_input="#F8FAFC",
    border="#E2E8F0",
    border_strong="#CBD5E1",
    text_primary="#0F172A",
    text_secondary="#475569",
    text_muted="#64748B",
    accent="#6D28D9",
    accent_hover="#7C3AED",
    accent_pressed="#5B21B6",
    accent_soft="#EDE9FE",
    accent_text="#5B21B6",
    success="#059669",
    warning="#D97706",
    danger="#DC2626",
    info="#0284C7",
    chart_grid="#E2E8F0",
)


def build_stylesheet(p: ThemePalette) -> str:
    """Generate application-wide QSS for the given ThemePalette."""
    return f"""
    QMainWindow, QWidget#CentralRoot {{
        background-color: {p.bg_window};
        color: {p.text_primary};
        font-family: "Segoe UI", "Inter", "Cantarell", "Noto Sans", sans-serif;
        font-size: 13px;
    }}

    QWidget#Sidebar {{
        background-color: {p.bg_sidebar};
        border-right: 1px solid {p.border};
    }}

    QWidget#TopHeader {{
        background-color: {p.bg_surface};
        border-bottom: 1px solid {p.border};
    }}

    QFrame#StatCard, QFrame#PanelCard {{
        background-color: {p.bg_card};
        border: 1px solid {p.border};
        border-radius: 12px;
    }}

    QFrame#StatCard:hover {{
        border: 1px solid {p.accent};
    }}

    QLabel#PageTitle {{
        font-size: 20px;
        font-weight: 700;
        color: {p.text_primary};
    }}

    QLabel#PageSubtitle {{
        font-size: 12px;
        color: {p.text_secondary};
    }}

    QLabel#SectionTitle {{
        font-size: 15px;
        font-weight: 600;
        color: {p.text_primary};
    }}

    QLabel#BrandTitle {{
        font-size: 14px;
        font-weight: 700;
        letter-spacing: 0.6px;
        color: {p.text_primary};
    }}

    QLabel#BrandSubtitle {{
        font-size: 11px;
        color: {p.accent_text};
        font-weight: 600;
    }}

    QLabel#MutedLabel {{
        color: {p.text_muted};
        font-size: 12px;
    }}

    QLabel#SecondaryLabel {{
        color: {p.text_secondary};
        font-size: 12px;
    }}

    QLabel#MetricValue {{
        font-size: 26px;
        font-weight: 700;
        color: {p.text_primary};
    }}

    QLabel#MetricTitle {{
        font-size: 12px;
        font-weight: 600;
        color: {p.text_secondary};
    }}

    QLabel#BadgeAccent {{
        background-color: {p.accent_soft};
        color: {p.accent_text};
        border-radius: 6px;
        padding: 3px 8px;
        font-size: 11px;
        font-weight: 600;
    }}

    QPushButton#NavButton {{
        background-color: transparent;
        color: {p.text_secondary};
        border: none;
        border-radius: 8px;
        padding: 10px 12px;
        text-align: left;
        font-size: 13px;
        font-weight: 500;
    }}

    QPushButton#NavButton:hover {{
        background-color: {p.bg_elevated};
        color: {p.text_primary};
    }}

    QPushButton#NavButton[active="true"] {{
        background-color: {p.accent_soft};
        color: {p.accent_text};
        font-weight: 600;
        border-left: 3px solid {p.accent};
    }}

    QPushButton#PrimaryButton {{
        background-color: {p.accent};
        color: #FFFFFF;
        border: none;
        border-radius: 8px;
        padding: 8px 14px;
        font-weight: 600;
    }}

    QPushButton#PrimaryButton:hover {{
        background-color: {p.accent_hover};
    }}

    QPushButton#PrimaryButton:pressed {{
        background-color: {p.accent_pressed};
    }}

    QPushButton#SecondaryButton {{
        background-color: {p.bg_elevated};
        color: {p.text_primary};
        border: 1px solid {p.border};
        border-radius: 8px;
        padding: 7px 12px;
        font-weight: 500;
    }}

    QPushButton#SecondaryButton:hover {{
        border: 1px solid {p.accent};
    }}

    QLineEdit, QComboBox, QDoubleSpinBox, QDateEdit, QSpinBox, QPlainTextEdit, QTextEdit {{
        background-color: {p.bg_input};
        color: {p.text_primary};
        border: 1px solid {p.border};
        border-radius: 8px;
        padding: 7px 10px;
        selection-background-color: {p.accent};
    }}

    QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QDateEdit:focus, QSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{
        border: 1px solid {p.accent};
    }}

    QProgressBar {{
        background-color: {p.bg_input};
        border: 1px solid {p.border};
        border-radius: 6px;
        text-align: center;
        color: {p.text_primary};
    }}

    QProgressBar::chunk {{
        background-color: {p.accent};
        border-radius: 5px;
    }}

    QDialog {{
        background-color: {p.bg_surface};
        color: {p.text_primary};
    }}

    QTabWidget::pane {{
        border: 1px solid {p.border};
        border-radius: 10px;
        background-color: {p.bg_card};
        top: -1px;
    }}

    QTabBar::tab {{
        background-color: {p.bg_elevated};
        color: {p.text_secondary};
        border: 1px solid {p.border};
        border-bottom: none;
        border-top-left-radius: 8px;
        border-top-right-radius: 8px;
        padding: 8px 16px;
        margin-right: 4px;
        font-weight: 600;
    }}

    QTabBar::tab:selected {{
        background-color: {p.bg_card};
        color: {p.accent_text};
        border-bottom: 2px solid {p.accent};
    }}

    QTableWidget, QTableView {{
        background-color: {p.bg_card};
        color: {p.text_primary};
        gridline-color: {p.border};
        border: 1px solid {p.border};
        border-radius: 8px;
        selection-background-color: {p.accent_soft};
        selection-color: {p.accent_text};
        alternate-background-color: {p.bg_elevated};
    }}

    QHeaderView::section {{
        background-color: {p.bg_elevated};
        color: {p.text_secondary};
        border: none;
        border-bottom: 1px solid {p.border};
        padding: 8px 10px;
        font-weight: 600;
        font-size: 12px;
    }}

    QScrollArea {{
        border: none;
        background-color: transparent;
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 0px;
    }}

    QScrollBar::handle:vertical {{
        background: {p.border_strong};
        border-radius: 4px;
        min-height: 24px;
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}

    QStatusBar {{
        background-color: {p.bg_surface};
        color: {p.text_secondary};
        border-top: 1px solid {p.border};
        font-size: 12px;
    }}
    """


class ThemeManager(QObject):
    """Manages active theme state and notifies widgets on theme changes."""

    theme_changed = Signal(object)

    def __init__(self, initial_theme: str = "dark") -> None:
        super().__init__()
        self._palette = LIGHT_THEME if initial_theme == "light" else DARK_THEME

    @property
    def palette(self) -> ThemePalette:
        return self._palette

    @property
    def is_dark(self) -> bool:
        return self._palette.name == "dark"

    def apply(self, app: QApplication) -> None:
        """Apply current palette and QSS to the QApplication."""
        p = self._palette
        qt_palette = QPalette()
        qt_palette.setColor(QPalette.ColorRole.Window, QColor(p.bg_window))
        qt_palette.setColor(QPalette.ColorRole.WindowText, QColor(p.text_primary))
        qt_palette.setColor(QPalette.ColorRole.Base, QColor(p.bg_card))
        qt_palette.setColor(QPalette.ColorRole.AlternateBase, QColor(p.bg_elevated))
        qt_palette.setColor(QPalette.ColorRole.Text, QColor(p.text_primary))
        qt_palette.setColor(QPalette.ColorRole.Button, QColor(p.bg_elevated))
        qt_palette.setColor(QPalette.ColorRole.ButtonText, QColor(p.text_primary))
        qt_palette.setColor(QPalette.ColorRole.Highlight, QColor(p.accent))
        qt_palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
        app.setPalette(qt_palette)
        app.setStyleSheet(build_stylesheet(p))
        self.theme_changed.emit(p)

    def toggle(self, app: QApplication) -> str:
        """Switch between dark and light themes and return the new theme name."""
        self._palette = LIGHT_THEME if self.is_dark else DARK_THEME
        self.apply(app)
        return self._palette.name
