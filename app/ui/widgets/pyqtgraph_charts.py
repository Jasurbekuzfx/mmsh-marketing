"""PyQtGraph chart widgets for Freight Price Analyzer."""

from __future__ import annotations

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QVBoxLayout, QWidget

from app.ui.theme import DARK_THEME, ThemePalette

pg.setConfigOptions(antialias=True)


class LineTrendPlotWidget(QWidget):
    """PyQtGraph line/area chart for historical and monthly freight price trends."""

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = title
        self._palette: ThemePalette = DARK_THEME
        self._series: list[tuple[str, float]] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._plot = pg.PlotWidget()
        self._plot.setMinimumHeight(230)
        self._plot.setMouseEnabled(x=False, y=False)
        self._plot.hideButtons()
        self._plot.showGrid(x=True, y=True, alpha=0.25)
        layout.addWidget(self._plot)

        self._empty_text = pg.TextItem("No data available for current filter.", anchor=(0.5, 0.5))
        self.apply_theme(self._palette)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._plot.setBackground(palette.bg_card)
        axis_pen = pg.mkPen(color=palette.border_strong, width=1)
        text_color = QColor(palette.text_secondary)
        for side in ("left", "bottom"):
            ax = self._plot.getAxis(side)
            ax.setPen(axis_pen)
            ax.setTextPen(text_color)
        if self._title:
            self._plot.setTitle(self._title, color=palette.text_primary, size="10pt")
        self._empty_text.setColor(QColor(palette.text_muted))
        self._redraw()

    def set_series(self, series: list[tuple[str, float]]) -> None:
        self._series = list(series)
        self._redraw()

    def _redraw(self) -> None:
        self._plot.clear()
        p = self._palette

        if not self._series:
            self._plot.addItem(self._empty_text)
            self._empty_text.setPos(0.5, 0.5)
            self._plot.setXRange(0, 1)
            self._plot.setYRange(0, 1)
            self._plot.getAxis("bottom").setTicks([])
            return

        xs = list(range(len(self._series)))
        ys = [val for _, val in self._series]
        ticks = [
            (i, label[-7:] if len(label) > 10 else label)
            for i, (label, _) in enumerate(self._series)
        ]
        # Thin out ticks if many points
        if len(ticks) > 8:
            step = max(1, len(ticks) // 6)
            ticks = [t for idx, t in enumerate(ticks) if idx % step == 0 or idx == len(ticks) - 1]
        self._plot.getAxis("bottom").setTicks([ticks])

        pen = pg.mkPen(color=p.accent, width=2.5)
        self._plot.plot(
            xs,
            ys,
            pen=pen,
            symbol="o",
            symbolSize=7,
            symbolBrush=pg.mkBrush(p.accent_hover),
            symbolPen=pg.mkPen(p.bg_card, width=1.5),
        )
        self._plot.enableAutoRange()


class BarComparisonPlotWidget(QWidget):
    """PyQtGraph bar chart for vehicle type and route price comparisons."""

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = title
        self._palette: ThemePalette = DARK_THEME
        self._bars: list[tuple[str, float]] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._plot = pg.PlotWidget()
        self._plot.setMinimumHeight(230)
        self._plot.setMouseEnabled(x=False, y=False)
        self._plot.hideButtons()
        self._plot.showGrid(x=False, y=True, alpha=0.25)
        layout.addWidget(self._plot)

        self._empty_text = pg.TextItem("No data available for current filter.", anchor=(0.5, 0.5))
        self.apply_theme(self._palette)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._plot.setBackground(palette.bg_card)
        axis_pen = pg.mkPen(color=palette.border_strong, width=1)
        text_color = QColor(palette.text_secondary)
        for side in ("left", "bottom"):
            ax = self._plot.getAxis(side)
            ax.setPen(axis_pen)
            ax.setTextPen(text_color)
        if self._title:
            self._plot.setTitle(self._title, color=palette.text_primary, size="10pt")
        self._empty_text.setColor(QColor(palette.text_muted))
        self._redraw()

    def set_bars(self, bars: list[tuple[str, float]]) -> None:
        self._bars = list(bars)
        self._redraw()

    def _redraw(self) -> None:
        self._plot.clear()
        p = self._palette

        if not self._bars or all(v == 0 for _, v in self._bars):
            self._plot.addItem(self._empty_text)
            self._empty_text.setPos(0.5, 0.5)
            self._plot.setXRange(0, 1)
            self._plot.setYRange(0, 1)
            self._plot.getAxis("bottom").setTicks([])
            return

        xs = list(range(len(self._bars)))
        heights = [val for _, val in self._bars]
        ticks = [
            (i, (lbl[:14] + "…") if len(lbl) > 15 else lbl)
            for i, (lbl, _) in enumerate(self._bars)
        ]
        self._plot.getAxis("bottom").setTicks([ticks])

        bar_item = pg.BarGraphItem(
            x=xs,
            height=heights,
            width=0.55,
            brush=pg.mkBrush(p.accent),
            pen=pg.mkPen(p.accent_hover, width=1),
        )
        self._plot.addItem(bar_item)
        self._plot.enableAutoRange()
