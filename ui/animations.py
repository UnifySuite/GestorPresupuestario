"""
Custom smooth PyQt6 animated widgets for Structure 5:
- AnimatedProgressBar: smooth 0->target pill bar
- AnimatedDonutChart: smooth sweeping donut chart for Fijo / Personal / Ahorro
- AnimatedStack: smooth cross-fade page transitions (cleanly detaches opacity effect after animation)
- ThemeToggleSwitch: pill switch with animated sliding thumb for Claro / Oscuro
- ToastBanner: floating auto-dismissing feedback toast
- FlowLayout: responsive wrapping layout for category chips inside the Focus Deck
"""
from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    pyqtProperty,
)
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QWidget,
)

from ui.styles import get_palette


# ---------------------------------------------------------------------------
# 1. Animated Rounded Progress Bar
# ---------------------------------------------------------------------------
class AnimatedProgressBar(QWidget):
    def __init__(self, target_pct: float = 0.0, color: str = "#3B82F6", height: int = 10, parent=None):
        super().__init__(parent)
        self._progress: float = 0.0
        self._color = color
        self.setFixedHeight(height)

        self._anim = QPropertyAnimation(self, b"progress", self)
        self._anim.setDuration(520)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        if target_pct > 0:
            QTimer.singleShot(25, lambda: self.animate_to(target_pct))

    def get_progress(self) -> float:
        return self._progress

    def set_progress(self, val: float):
        self._progress = max(0.0, min(100.0, float(val)))
        self.update()

    progress = pyqtProperty(float, fget=get_progress, fset=set_progress)

    def set_color(self, color: str):
        self._color = color
        self.update()

    def animate_to(self, pct: float):
        clamped = max(0.0, min(100.0, float(pct)))
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(clamped)
        self._anim.start()

    def paintEvent(self, event):
        p = get_palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        w = self.width()
        h = self.height()
        r = h / 2.0

        # Track
        painter.setBrush(QColor(p["surface_2"]))
        painter.drawRoundedRect(QRectF(0, 0, w, h), r, r)

        # Fill
        if self._progress > 0:
            fill_w = max(h, (self._progress / 100.0) * w)
            painter.setBrush(QColor(self._color))
            painter.drawRoundedRect(QRectF(0, 0, min(w, fill_w), h), r, r)


# ---------------------------------------------------------------------------
# 2. Animated Donut Chart (Gasto Fijo / Gasto Personal / Ahorro)
# ---------------------------------------------------------------------------
class AnimatedDonutChart(QWidget):
    def __init__(
        self,
        segments: list[tuple[str, float, str]],
        center_title: str = "",
        center_sub: str = "",
        size: int = 152,
        parent=None,
    ):
        super().__init__(parent)
        self.segments = segments  # [(label, value, hex_color)]
        self.center_title = center_title
        self.center_sub = center_sub
        self._sweep_factor: float = 0.0
        self.setFixedSize(size, size)

        self._anim = QPropertyAnimation(self, b"sweepFactor", self)
        self._anim.setDuration(680)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        QTimer.singleShot(35, self.play)

    def get_sweep(self) -> float:
        return self._sweep_factor

    def set_sweep(self, val: float):
        self._sweep_factor = max(0.0, min(1.0, float(val)))
        self.update()

    sweepFactor = pyqtProperty(float, fget=get_sweep, fset=set_sweep)

    def play(self):
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()

    def paintEvent(self, event):
        pal = get_palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        stroke = 14
        margin = stroke / 2 + 4
        rect = QRectF(margin, margin, self.width() - margin * 2, self.height() - margin * 2)

        # Background ring
        bg_pen = QPen(QColor(pal["surface_2"]), stroke, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
        painter.setPen(bg_pen)
        painter.drawEllipse(rect)

        total = sum(max(0.0, v) for _, v, _ in self.segments)
        if total > 0 and self._sweep_factor > 0:
            start_angle = 90.0 * 16.0  # 12 o'clock
            for _, val, color_hex in self.segments:
                if val <= 0:
                    continue
                span = -(val / total) * 360.0 * 16.0 * self._sweep_factor
                pen = QPen(QColor(color_hex), stroke, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
                painter.setPen(pen)
                painter.drawArc(rect, int(start_angle), int(span))
                start_angle += span

        # Center text
        painter.setPen(QColor(pal["text"]))
        painter.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
        painter.drawText(QRectF(0, self.height() * 0.34, self.width(), 24), Qt.AlignmentFlag.AlignCenter, self.center_title)

        painter.setPen(QColor(pal["muted"]))
        painter.setFont(QFont("Segoe UI", 9))
        painter.drawText(QRectF(0, self.height() * 0.54, self.width(), 18), Qt.AlignmentFlag.AlignCenter, self.center_sub)


# ---------------------------------------------------------------------------
# 3. Animated Stacked Widget (Smooth Fade Transition)
# ---------------------------------------------------------------------------
class AnimatedStack(QStackedWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._anim: QPropertyAnimation | None = None

    def setCurrentIndexAnimated(self, index: int):
        if index < 0 or index >= self.count():
            return
        if index == self.currentIndex():
            return

        super().setCurrentIndex(index)
        widget = self.currentWidget()
        if not widget:
            return

        # Clean up any previous running animation
        if self._anim is not None:
            try:
                self._anim.stop()
            except RuntimeError:
                pass

        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(0.0)
        widget.setGraphicsEffect(effect)

        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(210)
        anim.setStartValue(0.15)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def _cleanup():
            try:
                if widget.graphicsEffect() is effect:
                    widget.setGraphicsEffect(None)
            except RuntimeError:
                pass

        anim.finished.connect(_cleanup)
        self._anim = anim
        anim.start()


# ---------------------------------------------------------------------------
# 4. Animated Light / Dark Pill Toggle Switch
# ---------------------------------------------------------------------------
class ThemeToggleSwitch(QPushButton):
    def __init__(self, is_light: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(is_light)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(98, 30)
        self._thumb_pos: float = 1.0 if is_light else 0.0

        self._anim = QPropertyAnimation(self, b"thumbPos", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.Type.OutBack)
        self.toggled.connect(self._on_toggled)

    def get_thumb(self) -> float:
        return self._thumb_pos

    def set_thumb(self, val: float):
        self._thumb_pos = float(val)
        self.update()

    thumbPos = pyqtProperty(float, fget=get_thumb, fset=set_thumb)

    def _on_toggled(self, checked: bool):
        self._anim.stop()
        self._anim.setStartValue(self._thumb_pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def paintEvent(self, event):
        pal = get_palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        # Outer pill
        painter.setBrush(QColor(pal["surface"]))
        painter.setPen(QPen(QColor(pal["border_strong"]), 1))
        painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), h / 2, h / 2)

        # Mini switch track on right side
        tw, th = 34, 18
        tx = w - tw - 7
        ty = (h - th) / 2
        track_col = QColor(pal["accent"]) if self.isChecked() else QColor(pal["border_strong"])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track_col)
        painter.drawRoundedRect(QRectF(tx, ty, tw, th), th / 2, th / 2)

        # Animated thumb
        r = 14
        min_x = tx + 2
        max_x = tx + tw - r - 2
        cx = min_x + (max_x - min_x) * max(0.0, min(1.0, self._thumb_pos))
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(cx, ty + 2, r, r))

        # Mode label on left
        painter.setPen(QColor(pal["text"]))
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        lbl = "Claro" if self.isChecked() else "Oscuro"
        painter.drawText(QRectF(10, 0, tx - 12, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, lbl)


# ---------------------------------------------------------------------------
# 5. Floating Toast Notification Banner
# ---------------------------------------------------------------------------
class ToastBanner(QFrame):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setVisible(False)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 9, 14, 9)
        self.lbl = QLabel("")
        self.lbl.setStyleSheet("font-size: 12px; font-weight: 600;")
        lay.addWidget(self.lbl)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self._anim: QPropertyAnimation | None = None

    def show_message(self, text: str, duration_ms: int = 2300):
        self.lbl.setText(text)
        self.adjustSize()
        self._reposition()
        self.setVisible(True)
        self.raise_()

        effect = QGraphicsOpacityEffect(self)
        effect.setOpacity(0.0)
        self.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(180)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim = anim
        anim.start()

        self._timer.start(duration_ms)

    def _reposition(self):
        p = self.parentWidget()
        if not p:
            return
        x = max(16, p.width() - self.width() - 24)
        self.move(x, 62)

    def _fade_out(self):
        effect = self.graphicsEffect()
        if not isinstance(effect, QGraphicsOpacityEffect):
            effect = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(200)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.finished.connect(lambda: self.setVisible(False))
        self._anim = anim
        anim.start()


# ---------------------------------------------------------------------------
# 6. Helper: Fly-out card animation for Focus Deck
# ---------------------------------------------------------------------------
def animate_widget_fly_out(widget: QWidget, on_done: Callable):
    """Smoothly fade and slide a card out to the right, then invoke on_done."""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(1.0)
    widget.setGraphicsEffect(effect)

    fade = QPropertyAnimation(effect, b"opacity", widget)
    fade.setDuration(200)
    fade.setStartValue(1.0)
    fade.setEndValue(0.0)
    fade.setEasingCurve(QEasingCurve.Type.OutCubic)

    slide = QPropertyAnimation(widget, b"pos", widget)
    slide.setDuration(200)
    start_pos = widget.pos()
    slide.setStartValue(start_pos)
    slide.setEndValue(QPoint(start_pos.x() + 64, start_pos.y()))
    slide.setEasingCurve(QEasingCurve.Type.OutCubic)

    # Keep references alive on the widget until finished
    widget._fly_anims = (fade, slide)
    fade.finished.connect(on_done)
    fade.start()
    slide.start()


# ---------------------------------------------------------------------------
# 7. Responsive FlowLayout (for Category Chips)
# ---------------------------------------------------------------------------
class FlowLayout(QLayout):
    def __init__(self, parent=None, margin: int = 0, h_spacing: int = 7, v_spacing: int = 7):
        super().__init__(parent)
        self._items = []
        self._h_space = h_spacing
        self._v_space = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = eff.x()
        y = eff.y()
        line_h = 0

        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + self._h_space
            if next_x - self._h_space > eff.right() and line_h > 0:
                x = eff.x()
                y = y + line_h + self._v_space
                next_x = x + hint.width() + self._h_space
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_h = max(line_h, hint.height())

        return y + line_h - rect.y() + m.bottom()
