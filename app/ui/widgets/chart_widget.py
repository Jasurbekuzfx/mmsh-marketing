"""Interactive custom-painted trend chart widget."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QToolTip, QWidget

from app.ui.theme import DARK_THEME, ThemePalette


class FreightTrendChart(QWidget):
    """Interactive area/line chart displaying freight price trends from SQLite."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._series: list[tuple[str, float]] = []
        self._palette: ThemePalette = DARK_THEME
        self._point_coords: list[tuple[QPointF, str, float]] = []
        self._hovered_index: int = -1
        self.setMinimumHeight(220)
        self.setMouseTracking(True)

    def set_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_series(self, series: list[tuple[str, float]]) -> None:
        self._series = list(series)
        self._hovered_index = -1
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        closest_idx = -1
        min_dist = 18.0
        for idx, (pt, _label, _val) in enumerate(self._point_coords):
            dist = ((pt.x() - pos.x()) ** 2 + (pt.y() - pos.y()) ** 2) ** 0.5
            if dist < min_dist:
                min_dist = dist
                closest_idx = idx

        if closest_idx != self._hovered_index:
            self._hovered_index = closest_idx
            self.update()

        if closest_idx >= 0:
            _pt, label, val = self._point_coords[closest_idx]
            QToolTip.showText(
                event.globalPosition().toPoint(),
                f"{label}\nAvg Rate: ${val:,.2f}",
                self,
            )
        else:
            QToolTip.hideText()

        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered_index = -1
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        p = self._palette
        rect = self.rect()
        pad_left, pad_right, pad_top, pad_bottom = 54, 20, 18, 32
        plot_rect = QRectF(
            pad_left,
            pad_top,
            max(10.0, rect.width() - pad_left - pad_right),
            max(10.0, rect.height() - pad_top - pad_bottom),
        )

        if not self._series:
            painter.setPen(QColor(p.text_muted))
            painter.drawText(
                rect,
                Qt.AlignmentFlag.AlignCenter,
                "No freight rate records in SQLite yet.\n"
                "Import or enter freight rates in the Freight Price Analyzer module to visualize trends.",
            )
            self._point_coords.clear()
            return

        values = [v for _, v in self._series]
        min_v = min(values)
        max_v = max(values)
        if min_v == max_v:
            min_v = max(0.0, min_v * 0.85)
            max_v = max_v * 1.15 if max_v > 0 else 100.0
        else:
            span = max_v - min_v
            min_v = max(0.0, min_v - span * 0.12)
            max_v = max_v + span * 0.12

        # Grid lines + Y-axis labels
        grid_pen = QPen(QColor(p.chart_grid), 1, Qt.PenStyle.DashLine)
        text_pen = QPen(QColor(p.text_muted))
        steps = 4
        for i in range(steps + 1):
            frac = i / steps
            y = plot_rect.bottom() - frac * plot_rect.height()
            painter.setPen(grid_pen)
            painter.drawLine(QPointF(plot_rect.left(), y), QPointF(plot_rect.right(), y))

            val = min_v + frac * (max_v - min_v)
            painter.setPen(text_pen)
            painter.drawText(
                QRectF(4, y - 10, pad_left - 10, 20),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"${val:,.0f}",
            )

        # Compute point coordinates
        count = len(self._series)
        coords: list[tuple[QPointF, str, float]] = []
        for idx, (label, val) in enumerate(self._series):
            x = (
                plot_rect.center().x()
                if count == 1
                else plot_rect.left() + (idx / (count - 1)) * plot_rect.width()
            )
            norm = (val - min_v) / (max_v - min_v)
            y = plot_rect.bottom() - norm * plot_rect.height()
            coords.append((QPointF(x, y), label, val))
        self._point_coords = coords

        # Area fill
        if count >= 2:
            area_path = QPainterPath()
            area_path.moveTo(coords[0][0].x(), plot_rect.bottom())
            for pt, _, _ in coords:
                area_path.lineTo(pt)
            area_path.lineTo(coords[-1][0].x(), plot_rect.bottom())
            area_path.closeSubpath()

            accent_color = QColor(p.accent)
            grad = QLinearGradient(0, plot_rect.top(), 0, plot_rect.bottom())
            top_c = QColor(accent_color)
            top_c.setAlpha(95)
            bot_c = QColor(accent_color)
            bot_c.setAlpha(8)
            grad.setColorAt(0.0, top_c)
            grad.setColorAt(1.0, bot_c)
            painter.fillPath(area_path, QBrush(grad))

            line_path = QPainterPath()
            line_path.moveTo(coords[0][0])
            for pt, _, _ in coords[1:]:
                line_path.lineTo(pt)
            painter.setPen(QPen(QColor(p.accent), 2.5))
            painter.drawPath(line_path)

        # Points and X-axis labels
        for idx, (pt, label, _val) in enumerate(coords):
            is_hovered = idx == self._hovered_index
            radius = 6.0 if is_hovered else 4.0
            painter.setPen(QPen(QColor(p.bg_card), 2.0))
            painter.setBrush(QColor(p.accent_hover if is_hovered else p.accent))
            painter.drawEllipse(pt, radius, radius)

            if count <= 7 or idx in (0, count - 1) or idx % 2 == 0:
                painter.setPen(text_pen)
                painter.drawText(
                    QRectF(pt.x() - 36, plot_rect.bottom() + 6, 72, 20),
                    Qt.AlignmentFlag.AlignCenter,
                    label[-5:] if len(label) >= 10 else label,
                )
