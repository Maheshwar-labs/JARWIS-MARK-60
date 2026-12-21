from __future__ import annotations
import time
from pathlib import Path
from PyQt6.QtCore import Qt, QRect
from PyQt6.QtGui import QColor, QCursor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication, QWidget

class CircleToAskOverlay(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.active, self._pts, self._drawing, self._t0 = False, [], False, 0.0
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    def start(self) -> None:
        scr = QApplication.primaryScreen()
        if scr: self.setGeometry(scr.geometry())
        self.active, self._pts, self._drawing, self._t0 = True, [], False, time.monotonic()
        self.show(); self.update()
    def cancel(self) -> None:
        self.active, self._pts, self._drawing = False, [], False
        self.hide()
    def feed(self, pinching: bool, paused: bool = False) -> Path | None:
        if not self.active: return None
        now = time.monotonic()
        if paused or (now - self._t0) > 15.0: self.cancel(); return None
        pos = QCursor.pos()
        if pinching:
            self._drawing, self._t0 = True, now
            pt = (pos.x(), pos.y())
            if not self._pts or abs(pt[0] - self._pts[-1][0]) + abs(pt[1] - self._pts[-1][1]) >= 4:
                self._pts.append(pt); self.update()
            return None
        if self._drawing:
            pts = list(self._pts); self.cancel()
            if len(pts) < 5: return None
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            x1, y1, x2, y2 = max(0, min(xs) - 16), max(0, min(ys) - 16), max(xs) + 16, max(ys) + 16
            if (x2 - x1) < 32 or (y2 - y1) < 32: return None
            try:
                from PIL import ImageGrab
                d = Path.home() / 'Pictures' / 'JARVIS_CircleAsk'; d.mkdir(parents=True, exist_ok=True)
                fp = d / f'circle_{int(time.time())}.png'
                ImageGrab.grab(bbox=(x1, y1, x2, y2)).save(str(fp)); return fp
            except Exception: return None
        return None
    def paintEvent(self, _ev) -> None:
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(0, 229, 255, 180), 3.0)); p.drawRect(self.rect().adjusted(2, 2, -2, -2))
        p.setBrush(QColor(8, 16, 28, 220)); p.setPen(QPen(QColor('#00E5FF'), 1.5))
        box = QRect(self.width() // 2 - 230, 18, 460, 36); p.drawRoundedRect(box, 10, 10)
        p.setFont(QFont('Consolas', 9, QFont.Weight.Bold)); p.setPen(QColor('#00F0FF'))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, 'CIRCLE TO ASK JARVIS: PINCH & DRAW (FIST = CANCEL)')
        if len(self._pts) >= 2:
            path = QPainterPath(); path.moveTo(self._pts[0][0], self._pts[0][1])
            for x, y in self._pts[1:]: path.lineTo(x, y)
            p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(QPen(QColor(0, 229, 255, 90), 10.0)); p.drawPath(path)
            p.setPen(QPen(QColor('#00F0FF'), 3.5)); p.drawPath(path)
