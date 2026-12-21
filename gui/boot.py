"""Cinematic boot sequence: particle vortex, flash, HUD rings, glitch title, iris reveal."""
import math, random, time
from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient
from PyQt6.QtWidgets import QWidget
from gui.theme import C
from gui.style import px_font

LOG = ("Neural Core", "Long-Term Memory", "Voice Synthesis", "Screen Lens Engine", "Network & Sensors", "Holographic Interface")

def _a(c, a):
    q = QColor(c); q.setAlpha(max(0, min(255, int(a)))); return q

def _ease(a, b, t):
    k = max(0.0, min(1.0, (t - a) / (b - a))); return 1 - (1 - k) ** 3

class Splash(QWidget):
    SECONDS = 5.4
    def __init__(self, parent):
        super().__init__(parent)
        rng = random.Random(9)
        self.parts = [(rng.uniform(0, math.tau), rng.uniform(.5, 1.3), rng.uniform(0, .45), rng.random()) for _ in range(650)]
        self.t0 = time.monotonic(); self.setGeometry(parent.rect())
        self.timer = QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(16)
        self.show(); self.raise_()

    def tick(self):
        if time.monotonic() - self.t0 > self.SECONDS:
            self.timer.stop(); self.hide(); self.deleteLater()
        else:
            self.setGeometry(self.parentWidget().rect()); self.update()

    def mousePressEvent(self, _):
        self.t0 = time.monotonic() - 4.4

    def paintEvent(self, _):
        t = time.monotonic() - self.t0
        W, H = self.width(), self.height(); cx, cy = W / 2, H * .45; m = min(W, H)
        col, hot = QColor(C.PRI), QColor(C.PRI).lighter(175)
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        iris = _ease(4.4, 5.4, t) * math.hypot(W, H)
        if iris > 0:                                                    # apertura sull'interfaccia
            hole = QPainterPath(); hole.addRect(QRectF(self.rect())); hole.addEllipse(QPointF(cx, cy), iris, iris)
            p.setClipPath(hole)
        p.fillRect(self.rect(), QColor(1, 2, 7))
        # griglia a esagoni che si accende a onda
        wave = (t - 1.25) * m * .9
        if wave > 0:
            s = 34
            for row in range(int(H / (s * .87)) + 2):
                for c in range(int(W / s) + 2):
                    x, y = c * s + (row % 2) * s / 2, row * s * .87
                    al = 130 * math.exp(-((math.hypot(x - cx, y - cy) - wave) / 70) ** 2) + 12
                    p.setPen(Qt.PenStyle.NoPen); p.setBrush(_a(col, al)); p.drawEllipse(QPointF(x, y), 1.6, 1.6)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        rng = random.Random(21)                                         # circuiti che portano energia al centro
        fade = 1 - _ease(3.8, 4.4, t)
        for i in range(34):
            side = -1 if i % 2 else 1
            y0 = rng.uniform(0, H); x0 = cx + side * W / 2
            x1 = cx + side * rng.uniform(m * .45, max(m * .46, W * .42)); y1 = y0 + (cy - y0) * rng.uniform(.4, .8)
            pts = [QPointF(x0, y0), QPointF(x1 + side * abs(y1 - y0) * .5, y0), QPointF(x1, y1), QPointF(cx + side * m * .4, y1)]
            k = _ease(.1 + rng.random() * .8, 1.6 + rng.random(), t) * 3
            for j in range(3):
                if k > j:
                    a, b = pts[j], pts[j + 1]; f = min(1, k - j)
                    p.setPen(QPen(_a(col, 75 * fade), 1.3)); p.drawLine(a, a + (b - a) * f)
            seg = (t * 1.3 + i * .29) % 1 * 3; j = int(seg)
            if k >= 3:
                p.setPen(QPen(_a(hot, 255 * fade), 5, cap=Qt.PenCapStyle.RoundCap)); p.drawPoint(pts[j] + (pts[j + 1] - pts[j]) * (seg - j))
        sweep = _ease(1.6, 2.2, t) * fade                               # radar
        for j in range(50):
            p.setPen(QPen(_a(col, 110 * sweep * (1 - j / 50)), 3))
            a = t * 3.2 - j * .022
            p.drawLine(QPointF(cx, cy), QPointF(cx + math.cos(a) * m * .36, cy + math.sin(a) * m * .36))
        b = _ease(.2, 1.4, t) * fade; mg = 24 + (1 - b) * 200           # parentesi angolari
        p.setPen(QPen(_a(hot, 220 * b), 3))
        for x, sx in ((mg, 1), (W - mg, -1)):
            for yy, sy in ((mg, 1), (H - mg, -1)):
                p.drawLine(QPointF(x, yy), QPointF(x + sx * 70, yy)); p.drawLine(QPointF(x, yy), QPointF(x, yy + sy * 70))
        if t < 1.9:                                                     # particle vortex trails
            for ang, dist, delay, hue in self.parts:
                pts = []
                for back in (0, .07):
                    k = max(0.0, min(1.0, (t - delay - back) / (1.35 - delay)))
                    d = (1 - k ** 2) * m * dist + 4; a = ang + k * k * 5
                    pts.append(QPointF(cx + math.cos(a) * d, cy + math.sin(a) * d * .7))
                p.setPen(QPen(_a(hot if hue > .8 else col, 255 * min(1, t * 2) * (1 - _ease(1.3, 1.9, t))), 1.8)); p.drawLine(*pts)
        boom = _ease(1.3, 2.2, t)
        flash = math.exp(-((t - 1.35) / .14) ** 2)
        R = m * .25
        g = QRadialGradient(cx, cy, R * (1.1 + 2 * flash))
        g.setColorAt(0, _a(QColor("white"), 255 * max(flash, .55 * boom))); g.setColorAt(.1, _a(hot, 200 * max(flash, boom)))
        g.setColorAt(.4, _a(col, 90 * max(flash, boom * .7))); g.setColorAt(1, _a(col, 0))
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(g); p.drawEllipse(QPointF(cx, cy), R * 3, R * 3)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if boom > 0:
            p.setPen(QPen(_a(hot, 255 * (1 - boom)), 3)); p.drawEllipse(QPointF(cx, cy), m * boom, m * boom)
            for i, (rad, width, span, gap, spd) in enumerate(((.42, 2, 100, 3, 40), (.62, 7, 26, 3, -70), (.82, 1.5, 3, 40, 18), (1.0, 2.5, 55, 2, -30), (1.2, 1, 2, 90, 9))):
                e = _ease(1.35 + i * .13, 2.5 + i * .13, t); r = R * rad * (.6 + .4 * e)
                p.setPen(QPen(_a(QColor("#ffb04a") if i == 3 else col.lighter(130), 220 * e), width))
                for n in range(int(360 / (span / max(1, gap) if gap > 3 else span + 18))):
                    step = 360 / int(360 / (span / max(1, gap) if gap > 3 else span + 18))
                    length = (1.2 if gap > 3 else step - 12) * e
                    p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), int(((n * step + t * spd) % 360) * 16), int(length * 16))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        # titolo che si decodifica
        y = cy + R * 1.35
        p.setFont(px_font(46))
        for i, ch in enumerate("JARVIS"):
            start = 1.7 + i * .16
            if t > start:
                shown = ch if t > start + .5 else random.choice("ABCDEFGHKLMNPRSTVXZ0123456789#%")
                box = QRectF(cx - 180 + i * 60, y, 60, 60)
                if shown != ch or math.sin(t * 23 + i) > .985:            # disturbo cromatico
                    for dx, c in ((-4, QColor(255, 40, 90, 170)), (4, QColor(40, 220, 255, 170))):
                        p.setPen(c); p.drawText(box.translated(dx, 0), Qt.AlignmentFlag.AlignCenter, shown)
                p.setPen(QColor("white") if shown == ch else hot)
                p.drawText(QRectF(cx - 180 + i * 60, y, 60, 60), Qt.AlignmentFlag.AlignCenter, shown)
        done = _ease(2.0, 4.3, t)
        p.fillRect(QRectF(cx - 180, y + 72, 360, 2), _a(col, 50 * _ease(1.8, 2.2, t)))
        p.fillRect(QRectF(cx - 180, y + 72, 360 * done, 2), hot)
        p.setFont(px_font(13)); p.setPen(_a(hot, 255 * _ease(1.9, 2.3, t)))
        p.drawText(QRectF(cx - 180, y + 80, 360, 22), Qt.AlignmentFlag.AlignCenter, f"{int(done * 100)} %" if done < 1 else "SYSTEMS ONLINE")
        for i, line in enumerate(LOG):
            n = int((t - 1.9 - i * .32) * 45)
            if n > 0:
                p.setPen(_a(hot, 220)); p.drawText(QPointF(36, H - 160 + i * 24), "› " + line[:n])
                if n > len(line) + 8:
                    p.setPen(QColor("#3dffb0")); p.drawText(QPointF(270, H - 160 + i * 24), "OK")
        if 0 < iris:
            p.setClipping(False); p.setPen(QPen(_a(hot, 255 * (1 - _ease(4.4, 5.4, t))), 4)); p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), iris, iris)
