from __future__ import annotations
import math, threading, time
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QCursor, QPainter, QPen
from PyQt6.QtWidgets import QWidget

def _tick_sound(freq: int = 1250, ms: int = 16) -> None:
    def _play():
        try:
            import winsound
            winsound.Beep(freq, ms)
        except Exception:
            pass
    threading.Thread(target=_play, daemon=True).start()

class GestureReticleHUD(QWidget):
    COLORS = {'HOVER': '#00E5FF', 'PINCH_ARMED': '#FFD600', 'DRAG': '#FF3D00', 'WRIST_DIAL': '#D500F9', 'PAUSED': '#78909C', 'CLICK': '#00E676'}
    def __init__(self) -> None:
        super().__init__()
        self._size, self._state, self._flash_until, self._last_seen = 42, 'HOVER', 0.0, 0.0
        self._dwell_progress, self._dwell_anchor, self._dwell_start, self._dwell_cooldown = 0.0, None, 0.0, 0.0
        self.dwell_enabled = True
        self.setFixedSize(self._size, self._size)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._idle_timer = QTimer(self); self._idle_timer.timeout.connect(self._check_idle); self._idle_timer.start(250)
    def update_state(self, state: str = 'HOVER', paused: bool = False, pill: str = '', active: bool = True) -> bool:
        now = time.monotonic()
        if not active:
            self._dwell_progress, self._dwell_anchor = 0.0, None
            if self.isVisible() and (now - self._last_seen) > 1.0: self.hide()
            return False
        self._last_seen = now
        if pill and any(k in pill.upper() for k in ('CLICK', 'RIGHT', 'DOUBLE')):
            self._flash_until, self._dwell_cooldown = now + 0.22, now + 0.9
            _tick_sound(1450 if 'RIGHT' in pill.upper() else 1200, 16)
        self._state = 'PAUSED' if paused else (state or 'HOVER')
        pos = QCursor.pos()
        self.move(pos.x() - self._size // 2, pos.y() - self._size // 2)
        dwell_fired = False
        if self.dwell_enabled and self._state == 'HOVER' and now > self._dwell_cooldown:
            if self._dwell_anchor is None or math.hypot(pos.x() - self._dwell_anchor[0], pos.y() - self._dwell_anchor[1]) > 7:
                self._dwell_anchor, self._dwell_start, self._dwell_progress = (pos.x(), pos.y()), now, 0.0
            else:
                el = now - self._dwell_start
                if el >= 0.45:
                    self._dwell_progress = min(1.0, (el - 0.45) / 0.85)
                    if self._dwell_progress >= 1.0:
                        dwell_fired = True; self._flash_until = now + 0.24; self._dwell_cooldown = now + 1.5
                        self._dwell_progress, self._dwell_anchor = 0.0, None; _tick_sound(1350, 18)
        else:
            self._dwell_progress, self._dwell_anchor = 0.0, None
        if not self.isVisible(): self.show()
        self.update()
        return dwell_fired
    def _check_idle(self) -> None:
        if self.isVisible() and (time.monotonic() - self._last_seen) > 1.2: self.hide()
    def paintEvent(self, _ev) -> None:
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        flashing = time.monotonic() < self._flash_until
        col = QColor(self.COLORS['CLICK'] if flashing else self.COLORS.get(self._state, '#00E5FF'))
        glow = QColor(col); glow.setAlpha(70)
        p.setPen(QPen(glow, 5.0)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawEllipse(6, 6, self._size - 12, self._size - 12)
        p.setPen(QPen(col, 2.2)); r = 10 if (flashing or self._state in ('PINCH_ARMED', 'DRAG')) else 12; c = self._size // 2
        p.drawEllipse(c - r, c - r, r * 2, r * 2)
        if self._dwell_progress > 0.02:
            p.setPen(QPen(QColor('#00E676'), 3.0))
            p.drawArc(4, 4, self._size - 8, self._size - 8, 90 * 16, -int(self._dwell_progress * 360 * 16))
        if flashing or self._state == 'DRAG':
            p.setBrush(col); p.setPen(Qt.PenStyle.NoPen); p.drawEllipse(c - 3, c - 3, 6, 6)
