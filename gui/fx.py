"""Animated boot, avatar particle assembly, liquid glass overlays, and floating lens launcher."""
import math, random, time
from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient, QPolygonF
from PyQt6.QtWidgets import QApplication, QWidget
from gui.theme import C
from gui.style import px_font

def _a(c, a):
    q = QColor(c); q.setAlpha(max(0, min(255, int(a)))); return q

class Splash(QWidget):
    SECONDS = 3.4
    def __init__(self, parent):
        super().__init__(parent)
        self.t0 = time.monotonic(); self.setGeometry(parent.rect())
        self.timer = QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(16)
        self.show(); self.raise_()

    def tick(self):
        if time.monotonic() - self.t0 > self.SECONDS:
            self.timer.stop(); self.hide(); self.deleteLater()
        else:
            self.setGeometry(self.parentWidget().rect()); self.update()

    def mousePressEvent(self, _):
        self.t0 -= self.SECONDS

    def paintEvent(self, _):
        t = time.monotonic() - self.t0; k = min(1, t / 2.8)
        e = 1 - (1 - k) ** 4                                           # frenata dolce
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(max(0, min(1, (self.SECONDS - t) / .6)))
        p.fillRect(self.rect(), QColor(1, 3, 9))
        col, cx, cy = QColor(C.PRI), self.width() / 2, self.height() * .42
        S = min(self.width(), self.height())
        R = S * .30 * e + 1
        g = QRadialGradient(cx, cy, R * 1.25); g.setColorAt(0, _a(col, 200 * e)); g.setColorAt(.15, _a(col, 90)); g.setColorAt(.7, _a(col, 22)); g.setColorAt(1, _a(col, 0))
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(g); p.drawEllipse(QPointF(cx, cy), R * 1.25, R * 1.25)
        p.setBrush(Qt.BrushStyle.NoBrush)
        # anelli che si disegnano uno dopo l'altro, ognuno con il suo ritardo
        for i, (f, spd) in enumerate(((.30, 70), (.46, -45), (.62, 28), (.80, -16), (.98, 9))):
            ki = max(0.0, min(1.0, (t - i * .22) / 1.1)); ei = 1 - (1 - ki) ** 3
            if ei <= 0: continue
            r = R * f
            hot = i == 1
            p.setPen(QPen(_a(QColor("#ffb45a") if hot else col.lighter(130), 70 + 150 * ei), 1.3 if i % 2 else 2.0))
            for seg in range(3):                                      # tre archi per anello
                st = (t * spd + seg * 120) % 360
                p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), int(st * 16), int((20 + 70 * ei) * 16))
            p.setPen(QPen(_a(col, 38 * ei), 1)); p.drawEllipse(QPointF(cx, cy), r, r)
        # tacche della scala, che compaiono in giro
        p.setPen(QPen(_a(col, 120 * e), 1))
        n = int(90 * e)
        for j in range(n):
            a = j / 90 * math.tau + t * .15; r0 = R * 1.06; r1 = r0 + (7 if j % 5 == 0 else 3)
            p.drawLine(QPointF(cx + math.cos(a) * r0, cy + math.sin(a) * r0), QPointF(cx + math.cos(a) * r1, cy + math.sin(a) * r1))
        # punto centrale che pulsa
        pulse = 1 + .25 * math.sin(t * 5)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor("white")); p.drawEllipse(QPointF(cx, cy), 5 * e * pulse, 5 * e * pulse)
        # scritta: le lettere compaiono una a una
        y = cy + S * .34
        word = "J A R V I S"; shown = max(0.0, min(1.0, (t - .9) / 1.2)) * len(word)
        p.setFont(px_font(40, spacing=14))
        for ci, ch in enumerate(word):
            al = max(0.0, min(1.0, shown - ci))
            if al <= 0 or ch == " ": continue
            p.setPen(_a(QColor("white"), 255 * al))
            adv = p.fontMetrics().horizontalAdvance(word[:ci]) - p.fontMetrics().horizontalAdvance(word) / 2
            p.drawText(QRectF(cx + adv, y + (1 - al) * 8, 80, 60), Qt.AlignmentFlag.AlignLeft, ch)
        la = max(0.0, min(1.0, (t - 1.7) / .6))
        p.setPen(_a(col, 200 * la)); p.setFont(px_font(11, spacing=6))
        p.drawText(QRectF(0, y + 62, self.width(), 20), Qt.AlignmentFlag.AlignCenter, "INITIALISING SYSTEMS")
        bar = 1 - (1 - k) ** 2
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(_a(col, 45)); p.drawRect(QRectF(cx - 160, y + 92, 320, 2))
        p.setBrush(col); p.drawRect(QRectF(cx - 160, y + 92, 320 * bar, 2))

def assemble(widget, cx, cy, r, t0):
    """Particles converge with staggered delays as the centerpiece emerges."""
    k = (time.monotonic() - t0) / 2.6
    if k >= 1:
        return
    k = max(0.0, k)
    p = QPainter(widget); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    fade = 1 - max(0.0, min(1.0, (k - .15) / .85)) ** 1.5                # velo scuro che si alza piano
    g = QRadialGradient(cx, cy, r * 1.4)
    bg = QColor(C.BG); g.setColorAt(0, _a(bg, 255 * fade)); g.setColorAt(.8, _a(bg, 240 * fade)); g.setColorAt(1, _a(bg, 0))
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(g); p.drawEllipse(QPointF(cx, cy), r * 1.4, r * 1.4)
    rng, col = random.Random(3), QColor(C.PRI).lighter(150)
    for i in range(520):
        a, d = rng.uniform(0, 6.283), math.sqrt(rng.random()) * r
        delay = rng.random() * .45                                          # arrivano scaglionate
        ki = max(0.0, min(1.0, (k - delay) / .55)); ei = 1 - (1 - ki) ** 3
        far = 1 + (1 - ei) * rng.uniform(1.2, 3.2)
        spin = a + (1 - ei) * 1.6
        al = math.sin(min(1.0, ki * 1.15) * math.pi) ** .7 if ki > 0 else 0   # compaiono, arrivano, si fondono
        if al <= 0.02: continue
        p.setBrush(_a(col, 230 * al))
        sz = 1.2 + 1.2 * (1 - ei)
        p.drawEllipse(QPointF(cx + math.cos(spin) * d * far, cy + math.sin(spin) * d * far), sz, sz)
    ek = 1 - (1 - min(1.0, k * 1.2)) ** 3
    p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(QPen(_a(col, 190 * (1 - k)), 1.6))
    p.drawEllipse(QPointF(cx, cy), r * 1.5 * ek, r * 1.5 * ek)

class _Glass(QObject):
    """Liquid glass styling for floating overlays (Memory, Look, Plugins, Setup...)."""
    def eventFilter(self, w, ev):
        if ev.type() == QEvent.Type.Show and isinstance(w, QWidget):
            name = type(w).__name__
            if name.endswith(("Overlay", "ClipboardPanel", "ConfirmBanner")) and not w.property("glass"):
                w.setProperty("glass", True)
                if not w.objectName():
                    w.setObjectName(name)
                c, b = QColor(C.PRI), QColor(C.BG)
                rgb = f"{c.red()},{c.green()},{c.blue()}"
                w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                w.setStyleSheet(w.styleSheet() + f"""
                  QWidget#{w.objectName()} {{ background: qlineargradient(x1:0,y1:0,x2:0.6,y2:1,
                    stop:0 rgba({rgb},85), stop:0.12 rgba({b.red()},{b.green()},{b.blue()},238),
                    stop:0.8 rgba({b.red()},{b.green()},{b.blue()},242), stop:1 rgba({rgb},60));
                    border: 1px solid rgba(255,255,255,75); border-radius: 26px; }}""")
        return False

_filter = None
def install_glass():
    global _filter
    if _filter is None:
        _filter = _Glass(); QApplication.instance().installEventFilter(_filter)

def start_lens():
    """Starts the floating Screen Lens engine and orb using the loaded module if available."""
    import importlib, sys, threading
    def go():
        try:
            mod = next((m for m in list(sys.modules.values())
                        if str(getattr(m, "__file__", "")).endswith("screen_lens.py")), None)
            mod = mod or importlib.import_module("plugins.screen_lens")
            print(f"[ScreenLens] {mod._start()}")
        except Exception as e:                                    # noqa: BLE001
            print(f"[ScreenLens] failed to start: {e!r}")
    threading.Thread(target=go, daemon=True).start()
