"""Lente sullo schermo: cerchi col cursore, Jarvis guarda, risponde in un pannello, fa quiz e ti guida con cerchio + linea.

  • Scia luminosa che segue il cursore (clic e tastiera passano attraverso: non disturba nulla).
  • TIENI PREMUTO il tasto di disegno (default: Shift destro) e muovi il mouse: ciò che cerchi/sottolinei resta evidenziato.
    Intanto chiedi a Jarvis a voce («cos'è questo?», «traduci», «fammi un quiz su questo») o scrivi nella barra che compare.
  • Risposta in un pannello vicino alla zona; da lì puoi fare domande di approfondimento o lanciare un quiz.
  • «Guidami: come faccio a...»: un cerchio pulsante sul punto giusto, con una linea verso un fumetto; quando clicchi passa
    da solo al passo dopo, rianalizzando lo schermo. Resta lì finché non finisci o dici stop.
Tasti: Esc cancella tutto, F9 mette in pausa/riprende la lente (cambiabili nelle impostazioni).
Il contenuto dello schermo è trattato come dato, mai come istruzioni. Su Windows l'overlay è escluso dagli screenshot.
"""
import ctypes, math, re, sys, threading, time
from collections import deque
from types import SimpleNamespace
from plugins import _lens_core as lc
from plugins import _screen_agent as sa

_NS = "screen_lens"

PLUGIN_SETTINGS = {
    "namespace": _NS,
    "title": "SCREEN LENS ENGINE",
    "fields": [
        {"key": "draw_key", "label": "Hold key to circle / draw on screen", "type": "text",
         "placeholder": "rshift (also: ralt, caps, f8, menu, mouse4, ctrl+shift; comma-separated)"},
        {"key": "toggle_key", "label": "Pause / Resume Lens hotkey", "type": "text", "placeholder": "f9"},
        {"key": "accent", "label": "Cursor trail colour (hex)", "type": "text", "placeholder": "#36c8ff"},
        {"key": "trail", "label": "Show glowing trail behind cursor", "type": "toggle", "default": True},
        {"key": "auto_bar", "label": "Show quick-ask bar after circling", "type": "toggle", "default": True},
    ],
}

PLUGIN = {
    "level": "basic",
    "label": "Screen Lens",
    "name": "screen_lens",
    "description": (
        "YOU CAN draw, underline, circle, highlight, build 3D models, and point directly on the user's screen: ALWAYS use "
        "this tool for screen drawing or visual guidance. For draw/underline/highlight/circle/diagram requests use action=visual "
        "with the full request in topic. Screen overlay runs continuously on desktop (Right Shift + drag to circle). "
        "action=show/hide toggles the floating orb; action=start/stop toggles the lens engine; action=ask analyzes what the user "
        "circled or the full screen and displays an answer card; action=quiz opens an interactive quiz on screen; "
        "action=guide gives live step-by-step on-screen click guidance; action=next/stop_guide/clear/status manage the overlay."
    ),
    "brief": "Floating screen lens overlay: circle-to-ask, live desktop drawing, 3D diagrams, interactive quizzes, and step-by-step screen guide.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["start", "stop", "ask", "quiz", "visual", "guide", "next", "stop_guide", "clear", "status", "hide", "show"]},
            "question": {"type": "STRING", "description": "For ask: the user's question verbatim"},
            "topic": {"type": "STRING", "description": "For quiz or visual: topic or drawing prompt (optional)"},
            "count": {"type": "INTEGER", "description": "For quiz: number of questions 3-8 (default 4)"},
            "goal": {"type": "STRING", "description": "For guide: what the user wants to accomplish"},
        },
        "required": ["action"],
    },
}

REGION_TTL = 40.0        # quanto tempo resta valida una zona cerchiata (s)
MAX_STEPS = 14           # tetto ai passi di una guida
_qt_calls = set()

# ───────────────────────────── impostazioni ─────────────────────────────

def _setting(key, default=""):
    try:
        from memory.config_manager import get_plugin_setting
        v = get_plugin_setting(_NS, key, default)
    except Exception:
        return default
    return default if v in (None, "") else v

def _bool(key, default=True):
    v = _setting(key, default)
    return v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "on", "yes")

# ───────────────────────────── Qt dal thread del plugin ─────────────────────────────

def _gui(job, timeout: float = 8.0):
    """Esegue `job` nel thread dell'interfaccia (come fanno radio e stream)."""
    from PyQt6.QtCore import QObject, QThread, Qt, pyqtSignal, pyqtSlot
    from PyQt6.QtGui import QGuiApplication
    app = QGuiApplication.instance()
    if app is None:
        raise RuntimeError("GUI application not available")
    if app.thread() is QThread.currentThread():
        return job()

    class _Call(QObject):
        fire = pyqtSignal()

        def __init__(self):
            super().__init__()
            self.done, self.result, self.error = threading.Event(), None, None

        @pyqtSlot()
        def run(self):
            try:
                self.result = job()
            except Exception as exc:                                 # noqa: BLE001
                self.error = exc
            finally:
                self.done.set()
                _qt_calls.discard(self)

    call = _Call()
    call.moveToThread(app.thread())
    call.fire.connect(call.run, Qt.ConnectionType.QueuedConnection)
    _qt_calls.add(call)
    call.fire.emit()
    if not call.done.wait(timeout):
        return None
    if call.error:
        raise call.error
    return call.result

# ───────────────────────────── tasti e mouse globali ─────────────────────────────

_VK = {"rctrl": 0xA3, "lctrl": 0xA2, "ralt": 0xA5, "lalt": 0xA4, "rshift": 0xA1, "lshift": 0xA0, "esc": 0x1B, "caps": 0x14, "space": 0x20,
       "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "tab": 0x09, "menu": 0x5D, "rwin": 0x5C, "lwin": 0x5B, "insert": 0x2D, "delete": 0x2E,
       "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "scroll": 0x91, "pause": 0x13, "numlock": 0x90,
       # tasti del mouse (utile: il tasto laterale non disturba la tastiera)
       "mouse3": 0x04, "mouse4": 0x05, "mouse5": 0x06}
# nomi alternativi accettati nelle impostazioni
_ALIAS = {"rightshift": "rshift", "shift_r": "rshift", "shiftdx": "rshift", "right shift": "rshift", "leftshift": "lshift", "shift_l": "lshift",
          "rightctrl": "rctrl", "ctrl_r": "rctrl", "leftctrl": "lctrl", "ctrl_l": "lctrl", "rightalt": "ralt", "alt_r": "ralt", "altgr": "ralt",
          "alt_gr": "ralt", "leftalt": "lalt", "alt_l": "lalt", "capslock": "caps", "caps_lock": "caps", "ins": "insert", "del": "delete",
          "pgup": "pageup", "pgdn": "pagedown", "page_up": "pageup", "page_down": "pagedown", "scrolllock": "scroll", "scroll_lock": "scroll",
          "menu key": "menu", "middle": "mouse3", "mouse_middle": "mouse3", "back": "mouse4", "side1": "mouse4", "side2": "mouse5", "forward": "mouse5",
          "num_lock": "numlock", "cmd_r": "rwin", "cmd": "lwin", "win": "lwin"}
DEFAULT_DRAW_KEY = "rshift"

def norm_key(name: str) -> str:
    n = (name or "").strip().lower()
    return _ALIAS.get(n, n)

def parse_keys(spec: str) -> list:
    """«rshift, f8, mouse4» -> tre alternative (basta una); «ctrl+shift» -> combinazione (servono tutte).
    Ritorna una lista di gruppi: ogni gruppo è la lista di tasti da tenere premuti insieme."""
    groups = []
    for alt in re.split(r"[,;/|]", spec or ""):
        keys = [norm_key(k) for k in alt.split("+") if k.strip()]
        if keys and all(vk_code(k) for k in keys):
            groups.append(keys)
    return groups or [[DEFAULT_DRAW_KEY]]

def vk_code(name: str):
    n = norm_key(name)
    if n in _VK:
        return _VK[n]
    m = re.fullmatch(r"f(\d{1,2})", n)
    if m and 1 <= int(m.group(1)) <= 12:
        return 0x70 + int(m.group(1)) - 1
    return ord(n.upper()) if len(n) == 1 and n.isalnum() else None

class Input:
    """Stato di tasti e clic sinistro. Windows: lettura diretta (nessuna dipendenza). Altrove: pynput."""
    def __init__(self, draw_key=DEFAULT_DRAW_KEY, toggle_key="f9"):
        self.draw_key, self.toggle_key = draw_key, norm_key(toggle_key) or "f9"
        self.draw_groups = parse_keys(draw_key)
        self._prev = {}
        self._down, self._click, self._lb = set(), None, False
        self._listeners = []
        if sys.platform != "win32":
            from pynput import keyboard, mouse
            def name(k):
                return getattr(k, "name", None) or (k.char.lower() if getattr(k, "char", None) else "")
            def key_name(k):
                return norm_key(name(k))
            _btn = {"middle": "mouse3", "x1": "mouse4", "x2": "mouse5", "back": "mouse4", "forward": "mouse5"}
            def on_click(x, y, b, pressed):
                bn = _btn.get(getattr(b, "name", ""), "")
                if bn:
                    (self._down.add if pressed else self._down.discard)(bn)
                if pressed and b == mouse.Button.left:
                    self._click = (x, y)
            kl = keyboard.Listener(on_press=lambda k: self._down.add(key_name(k)),
                                   on_release=lambda k: self._down.discard(key_name(k)))
            ml = mouse.Listener(on_click=on_click)
            for l in (kl, ml):
                l.daemon = True; l.start(); self._listeners.append(l)

    def _held(self, key: str) -> bool:
        key = norm_key(key)
        if sys.platform == "win32":
            code = vk_code(key)
            return bool(code and ctypes.windll.user32.GetAsyncKeyState(code) & 0x8000)
        if key in ("shift", "ctrl", "alt"):                      # versione generica: vale destro o sinistro
            return any(k in self._down for k in (key, "l" + key, "r" + key, key + "_l", key + "_r"))
        return key in self._down

    def poll(self) -> dict:
        draw = any(all(self._held(k) for k in g) for g in self.draw_groups)
        out = {"draw": draw, "toggle": False, "esc": False, "click": None}
        for k, key in (("toggle", self.toggle_key), ("esc", "esc")):
            now = self._held(key)
            out[k] = now and not self._prev.get(k, False)
            self._prev[k] = now
        if sys.platform == "win32":
            lb = bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
            out["click"] = True if lb and not self._lb else None
            self._lb = lb
        else:
            out["click"], self._click = self._click, None
        return out

    def close(self):
        for l in self._listeners:
            try: l.stop()
            except Exception: pass

# ───────────────────────────── interfaccia ─────────────────────────────

_ui = {}

def _classes():
    if _ui:
        return SimpleNamespace(**_ui)
    from PyQt6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
    from plugins import _lens_holo as holo
    from PyQt6.QtGui import QColor, QCursor, QFont, QPainter, QPainterPath, QPen, QPolygonF
    from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QStackedWidget, QTextBrowser, QVBoxLayout, QWidget)

    OVERLAY_FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool |
                     Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
    CARD_FLAGS = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
    LIFE = 0.75                                                       # secondi di vita della scia

    def excluded_from_capture(w) -> bool:
        """Windows 10+: la finestra non compare negli screenshot, così Jarvis vede lo schermo pulito."""
        if sys.platform != "win32":
            return False
        try:
            return bool(ctypes.windll.user32.SetWindowDisplayAffinity(int(w.winId()), 0x11))
        except Exception:
            return False

    CSS = """
    #card{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 rgba(70,80,104,238),stop:0.14 rgba(12,20,40,240),stop:1 rgba(4,9,22,246));border:1px solid rgba(255,255,255,80);border-radius:22px}
    QLabel{color:#eef8ff;font-family:'Outfit','Segoe UI';font-size:14px} #title{font-weight:700;font-size:16px;color:%(acc)s}
    QTextBrowser{background:transparent;color:#eef8ff;border:none;font-size:14px}
    QPushButton{background:rgba(255,255,255,14);color:#eef8ff;border:1px solid rgba(255,255,255,30);border-radius:13px;padding:9px 14px;font-size:14px;text-align:left}
    QPushButton:hover{background:rgba(255,255,255,40);border-color:%(acc)s} QPushButton:focus{border-color:%(acc)s} QPushButton:disabled{color:#b8c8d8}
    #x{border:none;background:transparent;font-size:16px;padding:0 4px;text-align:center}
    QLineEdit{background:rgba(0,0,0,70);color:#fff;border:1px solid rgba(94,231,255,90);border-radius:13px;padding:9px 12px;font-size:14px}
    """

    class Overlay(QWidget):
        """Livello trasparente a schermo intero: scia, tratti, cerchi guida. Non riceve mai input."""
        def __init__(self, geom, inp, accent, trail_on, cb):
            super().__init__(None, OVERLAY_FLAGS)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.setGeometry(*geom)
            self.inp, self.cb, self.trail_on, self.acc = inp, cb, trail_on, QColor(accent)
            self.trail, self.cur, self.strokes, self.marks = deque(maxlen=160), [], [], []
            self.drawing, self.paused, self._last = False, False, None
            self.sketch, self.sketch_born = [], 0.0
            self.art, self.orb = None, None
            self.voice, self.speak_until, self.level = False, 0.0, 0.0
            self.timer = QTimer(self)
            self.timer.timeout.connect(self._tick)
            self.timer.start(16)

        # -- stato
        def local(self, gx, gy):
            g = self.geometry()
            return gx - g.x(), gy - g.y()

        def pin_stroke(self, pts):
            self.strokes = (self.strokes + [{"pts": list(pts), "born": time.monotonic()}])[-3:]
            self.update()

        def clear_strokes(self):
            self.strokes = []; self.update()

        def set_mark(self, kind, num, x, y, r, text):
            self.marks = [m for m in self.marks if m["kind"] != kind] + [{"kind": kind, "num": num, "x": x, "y": y, "r": r, "text": text, "born": time.monotonic()}]
            self.update()

        def clear_marks(self, kind=None):
            self.marks = [m for m in self.marks if kind and m["kind"] != kind]; self.update()

        def set_sketch(self, shapes):
            self.sketch, self.sketch_born = shapes, time.monotonic(); self.update()

        def clear_sketch(self):
            self.sketch, self.art = [], None; self.update()

        def speak(self, seconds):
            if self.orb:
                self.orb.speak_until = time.monotonic() + seconds

        # -- ciclo
        def _tick(self):
            now = time.monotonic()
            st = self.inp.poll()
            if st["toggle"]:
                self.paused = not self.paused
                self.trail.clear(); self.cur = []; self.drawing = False
            if st["esc"]:
                self.cb["clear"]()
            pos = QCursor.pos()
            p = self.local(pos.x(), pos.y())
            moved = self._last is None or math.dist(p, self._last) > 1.5
            self._last = p
            if not self.paused:
                if self.trail_on and moved and st["draw"]:
                    self.trail.append((p[0], p[1], now))
                if st["draw"]:
                    if not self.drawing:
                        self.drawing, self.cur = True, [p]
                    elif moved:
                        self.cur.append(p)
                elif self.drawing:
                    self.drawing, pts, self.cur = False, self.cur, []
                    self.cb["stroke"](pts)
                if st["click"]:
                    c = st["click"]
                    self.cb["click"](*(p if c is True else self.local(*c)))
            self.update()  # mantiene animate mascotte e schema

        # -- disegno
        def _glow(self, qp, pts, w_glow, w_core, a_glow, a_core, color=None):
            c = color or self.acc
            for w, a in ((w_glow, a_glow), (w_core, a_core)):
                pen = QPen(QColor(c.red(), c.green(), c.blue(), a)); pen.setWidthF(w)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap); pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                qp.setPen(pen)
                qp.drawPolyline(QPolygonF([QPointF(x, y) for x, y in pts]))

        def paintEvent(self, _):
            qp = QPainter(self)
            qp.setRenderHint(QPainter.RenderHint.Antialiasing)
            now = time.monotonic()
            live = [q for q in self.trail if now - q[2] < LIFE]
            self.trail = deque(live, maxlen=160)
            for i in range(1, len(live)):
                a = max(0.0, 1 - (now - live[i][2]) / LIFE)
                for w, al in ((3 + 9 * a, int(60 * a)), (1.5 + 2.5 * a, int(235 * a))):
                    pen = QPen(QColor(self.acc.red(), self.acc.green(), self.acc.blue(), al)); pen.setWidthF(w)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap); qp.setPen(pen)
                    qp.drawLine(QPointF(live[i - 1][0], live[i - 1][1]), QPointF(live[i][0], live[i][1]))
            for s in self.strokes:
                if len(s["pts"]) > 1:
                    self._glow(qp, s["pts"], 11, 3.4, 70, 235, QColor("#ffd23d"))
            if len(self.cur) > 1:
                self._glow(qp, self.cur, 13, 4, 90, 255, QColor("#ffd23d"))
            for m in self.marks:
                self._mark(qp, m, now)
            self._holo(qp, now)
            if self.paused:
                qp.setPen(QColor(255, 255, 255, 190)); qp.setFont(QFont("Outfit", 10))
                qp.drawText(QRectF(0, 8, self.width(), 24), Qt.AlignmentFlag.AlignHCenter, "Lente in pausa · premi di nuovo il tasto pausa")
            qp.end()

        def set_art(self, parts, title, notes):
            self.sketch, self.art, self.sketch_born = [], (parts, title, notes), time.monotonic()

        def _art(self, qp, now):
            from plugins._lens_art import paint_art
            parts, title, notes = self.art
            w = min(900, self.width() - 80); h = w * .75
            if h > self.height() - 220:
                h = self.height() - 220; w = h / .75
            x, y = (self.width() - w) / 2, (self.height() - h - 130) / 2 + 20
            qp.setPen(QPen(QColor(255, 255, 255, 80), 1.2)); qp.setBrush(QColor(10, 16, 30, 244))
            qp.drawRoundedRect(QRectF(x - 18, y - 46, w + 36, h + 150), 24, 24)
            qp.setPen(QColor("white")); qp.setFont(QFont("Outfit", 15, QFont.Weight.DemiBold))
            qp.drawText(QRectF(x, y - 38, w, 30), Qt.AlignmentFlag.AlignCenter, title)
            tip = paint_art(qp, parts, QRectF(x, y, w, h), now - self.sketch_born)
            qp.setPen(QColor("#dbeafe")); qp.setFont(QFont("Outfit", 11))
            qp.drawText(QRectF(x, y + h + 10, w, 86), int(Qt.TextFlag.TextWordWrap), notes)
            return tip

        def _holo(self, qp, now):
            """Disegni e tentacolo: parte dall'icona fluttuante."""
            o = self.orb
            W, H = self.width(), self.height()
            tip = holo.sketch(qp, self.sketch, now - self.sketch_born, W, H, holo.ORANGE) if self.sketch else None
            if self.art:
                tip = self._art(qp, now)
            born = self.sketch_born
            if tip is None and self.marks:
                m = self.marks[-1]
                tip, born = QPointF(m["x"], m["y"] + max(14.0, m["r"])), m.get("born", 0)
            if tip is not None and o is not None and o.isVisible():
                c = o.center(); g = self.geometry()
                holo.tentacle(qp, QPointF(c.x() - g.x() - 16, c.y() - g.y()), tip, 1.0 if (self.art or self.sketch) and now - born > .7 else (now - born) / .7, now,
                              holo.mix(holo.CYAN, holo.ORANGE, o.level))

        def _mark(self, qp, m, now):
            x, y, r = m["x"], m["y"], max(14.0, m["r"])
            pulse = 1 + .07 * math.sin(now * 5.5)
            ring = QColor(self.acc)
            for w, a in ((11, 55), (3.2, 255)):
                pen = QPen(QColor(ring.red(), ring.green(), ring.blue(), a)); pen.setWidthF(w); qp.setPen(pen)
                qp.setBrush(Qt.BrushStyle.NoBrush)
                qp.drawEllipse(QPointF(x, y), r * pulse, r * pulse)
            qp.setPen(Qt.PenStyle.NoPen); qp.setBrush(QColor(ring.red(), ring.green(), ring.blue(), 255))
            qp.drawEllipse(QPointF(x, y), 3.5, 3.5)
            font = QFont("Outfit", 11); qp.setFont(font)
            bw = 270
            tr = qp.fontMetrics().boundingRect(QRect(0, 0, bw - 52, 600), Qt.TextFlag.TextWordWrap, m["text"])
            bh = max(46, tr.height() + 22)
            bx, by = lc.place_callout(x, y, bw, bh, self.width(), self.height(), gap=r + 60)
            # linea guida: dal bordo del cerchio al punto del fumetto più vicino
            tx, ty = max(bx, min(bx + bw, x)), max(by, min(by + bh, y))
            d = math.dist((x, y), (tx, ty)) or 1
            sx, sy = x + (tx - x) / d * r * pulse, y + (ty - y) / d * r * pulse
            for w, a in ((7, 50), (2.2, 255)):
                pen = QPen(QColor(ring.red(), ring.green(), ring.blue(), a)); pen.setWidthF(w); pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                qp.setPen(pen); qp.drawLine(QPointF(sx, sy), QPointF(tx, ty))
            path = QPainterPath(); path.addRoundedRect(QRectF(bx, by, bw, bh), 12, 12)
            qp.setPen(QPen(ring, 1.6)); qp.setBrush(QColor(9, 14, 30, 238)); qp.drawPath(path)
            qp.setPen(Qt.PenStyle.NoPen); qp.setBrush(ring)
            qp.drawEllipse(QPointF(bx + 20, by + bh / 2), 12, 12)
            qp.setPen(QColor(5, 10, 24)); qp.setFont(QFont("Outfit", 10, QFont.Weight.Bold))
            qp.drawText(QRectF(bx + 8, by + bh / 2 - 12, 24, 24), Qt.AlignmentFlag.AlignCenter, str(m["num"]) if m["num"] else "!")
            qp.setPen(QColor("#e8f4ff")); qp.setFont(font)
            qp.drawText(QRectF(bx + 40, by + 10, bw - 52, bh - 14), int(Qt.TextFlag.TextWordWrap), m["text"])

    class _Card(QWidget):
        """Base per pannello e barra guida: scheda scura, trascinabile, sempre in primo piano."""
        def __init__(self, accent):
            super().__init__(None, CARD_FLAGS)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.acc, self._drag, self._affinity = accent, None, False
            outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0)
            self.card = QFrame(); self.card.setObjectName("card")
            outer.addWidget(self.card)
            self.body = QVBoxLayout(self.card); self.body.setContentsMargins(14, 10, 14, 12); self.body.setSpacing(8)
            self.setStyleSheet(CSS % {"acc": accent})

        def showEvent(self, e):
            super().showEvent(e)
            if not self._affinity:
                self._affinity = True; excluded_from_capture(self)

        def mousePressEvent(self, e):
            if e.button() == Qt.MouseButton.LeftButton:
                self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

        def mouseMoveEvent(self, e):
            if self._drag is not None:
                self.move(e.globalPosition().toPoint() - self._drag)

        def mouseReleaseEvent(self, e):
            self._drag = None

    class Panel(_Card):
        """Risposte, domande di approfondimento e quiz."""
        def __init__(self, accent, cb):
            super().__init__(accent)
            self.cb = cb
            self.setFixedWidth(440)
            head = QHBoxLayout()
            self.title = QLabel("Screen Lens"); self.title.setObjectName("title"); self.title.setWordWrap(True)
            x = QPushButton("✕"); x.setObjectName("x"); x.clicked.connect(self.cb["close"])
            head.addWidget(self.title, 1); head.addWidget(x)
            self.body.addLayout(head)
            self.stack = QStackedWidget()
            self.answer = QTextBrowser(); self.answer.setOpenExternalLinks(True); self.answer.setMinimumHeight(60)
            self.quiz_page = QWidget(); qv = QVBoxLayout(self.quiz_page); qv.setContentsMargins(0, 0, 0, 0); qv.setSpacing(6)
            self.qprog, self.qtext = QLabel(""), QLabel(""); self.qtext.setWordWrap(True)
            self.qopts = [QPushButton("") for _ in range(4)]
            for b in self.qopts: b.setMinimumHeight(34)
            self.qfeed = QLabel(""); self.qfeed.setWordWrap(True)
            self.qnext = QPushButton("Next ›"); self.qnext.clicked.connect(self._next)
            for w in (self.qprog, self.qtext, *self.qopts, self.qfeed, self.qnext):
                qv.addWidget(w)
            for i, b in enumerate(self.qopts):
                b.clicked.connect(lambda _=False, i=i: self._pick(i))
            self.stack.addWidget(self.answer); self.stack.addWidget(self.quiz_page)
            self.body.addWidget(self.stack)
            self.follow = QWidget(); fv = QVBoxLayout(self.follow); fv.setContentsMargins(0, 0, 0, 0); fv.setSpacing(4)
            self.fbtn = [QPushButton("") for _ in range(2)]
            for b in self.fbtn:
                b.clicked.connect(lambda _=False, b=b: self.cb["ask"](b.property("q"))); fv.addWidget(b)
            self.body.addWidget(self.follow)
            row = QHBoxLayout()
            self.edit = QLineEdit(); self.edit.setPlaceholderText("Ask about this region...")
            self.edit.returnPressed.connect(self._submit)
            go = QPushButton("➤"); go.setFixedWidth(36); go.clicked.connect(self._submit)
            row.addWidget(self.edit, 1); row.addWidget(go)
            self.input_row = QWidget(); self.input_row.setLayout(row); row.setContentsMargins(0, 0, 0, 0)
            self.body.addWidget(self.input_row)
            self.quiz_btn = QPushButton("Quiz me on this"); self.quiz_btn.clicked.connect(lambda: self.cb["quiz"]())
            self.body.addWidget(self.quiz_btn)
            self.hide_timer = QTimer(self); self.hide_timer.setSingleShot(True); self.hide_timer.timeout.connect(self.hide)
            self.quiz, self.qi, self.score, self.locked = None, 0, 0, False

        def _submit(self):
            t = self.edit.text().strip()
            if t:
                self.edit.clear(); self.cb["ask"](t)

        def place(self, region, geom):
            """Vicino alla zona (a destra, altrimenti a sinistra, altrimenti sotto), dentro lo schermo."""
            self.adjustSize()
            gx, gy, gw, gh = geom
            w, h = self.width(), self.height()
            if region:
                x0, y0, x1, y1 = region
                x = x1 + 16 if x1 + 16 + w < gw else (x0 - 16 - w if x0 - 16 - w > 0 else gw - w - 16)
                y = y0 if y0 + h < gh else gh - h - 16
            else:
                x, y = gw - w - 24, 60
            self.move(int(gx + max(8, min(gw - w - 8, x))), int(gy + max(8, min(gh - h - 8, y))))

        def _fit(self):
            """Altezza = contenuto (lo stack prenderebbe quella della pagina più alta, quiz compreso)."""
            if self.stack.currentIndex() == 0:
                doc = self.answer.document(); doc.setTextWidth(self.width() - 44)
                self.answer.setFixedHeight(max(44, min(340, int(doc.size().height()) + 14)))
                self.stack.setFixedHeight(self.answer.height())
            else:
                w, h = self.width() - 30, 0
                for wd in (self.qprog, self.qtext, *self.qopts, self.qfeed, self.qnext):
                    if wd.isVisibleTo(self.quiz_page):
                        h += (wd.heightForWidth(w) if wd.hasHeightForWidth() else max(wd.sizeHint().height(), wd.minimumHeight())) + 6
                self.stack.setFixedHeight(max(120, h + 4))
            self.adjustSize()

        def _mode(self, bar=False, quiz=False):
            self.stack.setVisible(not bar); self.stack.setCurrentIndex(1 if quiz else 0)
            self.follow.setVisible(not bar and not quiz and any(b.property("q") for b in self.fbtn))
            self.input_row.setVisible(not quiz); self.quiz_btn.setVisible(not quiz and not bar)
            if not bar: self._fit()

        def show_bar(self, region, geom):
            self.hide_timer.stop(); self.title.setText("Ask JARVIS about this area")
            self._mode(bar=True); self.place(region, geom); self.show(); self.hide_timer.start(15000)

        def show_thinking(self, question, region, geom):
            self.hide_timer.stop(); self.title.setText(question[:120] or "Analyzing screen...")
            self.answer.setMarkdown("_Analyzing screen..._"); [b.setProperty("q", "") for b in self.fbtn]
            self._mode(); self.place(region, geom); self.show()

        def show_answer(self, question, md, followups, region, geom):
            self.hide_timer.stop(); self.title.setText(question[:120] or "Answer")
            self.answer.setMarkdown(md)
            for b, q in zip(self.fbtn, list(followups[:2]) + ["", ""]):
                b.setProperty("q", q); b.setText("↪ " + q if q else ""); b.setVisible(bool(q))
            self._mode(); self._fit(); self.place(region, geom); self.show()

        # -- quiz
        def show_quiz(self, quiz, region, geom):
            self.hide_timer.stop(); self.quiz, self.qi, self.score = quiz, 0, 0
            self.title.setText("🎓 " + quiz["title"]); self._mode(quiz=True); self._question(); self.move(int(geom[0] + (geom[2] - self.width()) / 2), int(geom[1] + geom[3] * .18)); self.show()

        def _question(self):
            q = self.quiz["questions"][self.qi]; self.locked = False
            self.qprog.setText(f"Question {self.qi + 1} of {len(self.quiz['questions'])}  ·  Score {self.score}")
            self.qtext.setText(q["q"]); self.qfeed.setText(""); self.qnext.setVisible(False)
            for b, t in zip(self.qopts, q["options"]):
                b.setText(t); b.setObjectName(""); b.setEnabled(True); b.setVisible(True); b.setStyleSheet("")
            self._fit()

        def _pick(self, i):
            if self.locked or not self.quiz:
                return
            self.locked = True
            q = self.quiz["questions"][self.qi]
            good = i == q["answer"]
            self.score += good
            for k, b in enumerate(self.qopts):
                if k == q["answer"]:
                    b.setStyleSheet("background:rgba(61,255,176,80);border-color:#3dffb0")
                elif k == i:
                    b.setStyleSheet("background:rgba(255,106,77,80);border-color:#ff6a4d")
            self.qfeed.setText(("✅ Correct! " if good else "❌ Not quite. ") + q["explanation"])
            last = self.qi == len(self.quiz["questions"]) - 1
            self.qnext.setText("See Results" if last else "Next ›"); self.qnext.setVisible(True); self._fit()

        def _next(self):
            self.qi += 1
            if self.qi < len(self.quiz["questions"]):
                return self._question()
            n = len(self.quiz["questions"])
            self.qprog.setText("Quiz Complete"); self.qtext.setText(f"Score: {self.score} / {n}")
            for b in self.qopts: b.setVisible(False)
            self.qfeed.setText("Perfect score!" if self.score == n else "Nice job — try again to master it!" if self.score * 2 >= n else "Quick review recommended — ask me to explain any missed concept.")
            self.qnext.setVisible(False); self.cb["quiz_done"](self.score, n); self._fit()

    class Hud(_Card):
        """Piccola barra in basso durante la guida: istruzione corrente + Fatto / Salta / Stop."""
        def __init__(self, accent, cb):
            super().__init__(accent)
            self.setFixedWidth(560)
            self.label = QLabel(""); self.label.setWordWrap(True)
            row = QHBoxLayout()
            for text, key in (("✓ Done", "next"), ("Skip ›", "next"), ("■ Stop", "stop")):
                b = QPushButton(text); b.clicked.connect(lambda _=False, k=key: cb[k]()); row.addWidget(b)
            self.body.addWidget(self.label); self.body.addLayout(row)

        def show_step(self, n, text, geom):
            self.label.setText(f"<b>Step {n}</b> — {text}"); self.adjustSize()
            gx, gy, gw, gh = geom
            self.move(int(gx + (gw - self.width()) / 2), int(gy + gh - self.height() - 48)); self.show()

    _ui.update(Overlay=Overlay, Panel=Panel, Hud=Hud, excluded=excluded_from_capture)
    return SimpleNamespace(**_ui)

# ───────────────────────────── controllo ─────────────────────────────

class Lens:
    def __init__(self):
        self.reset()

    def reset(self):
        self.overlay = self.panel = self.hud = self.inp = self.orb = None
        self.geom = (0, 0, 1920, 1080)
        self.excluded = False
        self.region = None                      # {"box": (x0,y0,x1,y1) logici, "kind", "t"}
        self.history = []                       # ultime domande e risposte per gli approfondimenti
        self.quiz_result = None
        self.guide = {"on": False, "n": 0, "goal": "", "evt": threading.Event(), "why": "", "target": None, "thread": None}
        self.busy = False

    @property
    def active(self):
        return self.overlay is not None

_L = Lens()

def _geom_of(screen):
    g = screen.geometry()
    return (g.x(), g.y(), g.width(), g.height())

def _on_stroke(pts):
    kind = lc.classify_stroke(pts)
    if kind == "none":
        return
    _, _, w, h = _L.geom
    box = lc.region_for(pts, kind, w, h)
    _L.region = {"box": box, "kind": kind, "t": time.monotonic()}
    _L.overlay.pin_stroke(pts)
    if _bool("auto_bar", True) and not _L.guide["on"]:
        _L.panel.show_bar(box, _L.geom)

def _on_clear():
    _L.overlay.clear_strokes(); _L.overlay.clear_marks(); _L.overlay.clear_sketch(); _L.region = None
    if not _L.guide["on"]:
        _L.panel.hide()

def _on_click(x, y):
    g, t = _L.guide, _L.guide["target"]
    if g["on"] and t and lc.hit(x, y, t[0], t[1], t[2]):
        g["why"] = "click"; g["evt"].set()

def _start() -> str:
    from PyQt6.QtGui import QGuiApplication
    if _L.active:
        return "Screen Lens is already active."
    ui = _classes()
    def build():
        screen = QGuiApplication.primaryScreen()
        _L.geom = _geom_of(screen)
        from plugins._lens_dock import theme
        accent = str(_setting("accent", "") or theme()[0])
        _L.inp = Input(str(_setting("draw_key", "") or DEFAULT_DRAW_KEY), str(_setting("toggle_key", "f9") or "f9"))
        cb = {"stroke": _on_stroke, "click": _on_click, "clear": _on_clear}
        _L.overlay = ui.Overlay(_L.geom, _L.inp, accent, _bool("trail", True), cb)
        _L.overlay.show()
        _L.panel = ui.Panel(accent, {"close": lambda: (_L.panel.hide(), _L.overlay.clear_strokes()), "ask": lambda q: _thread(ask, q),
                                     "quiz": lambda: _thread(quiz, "", 4), "quiz_done": lambda s, n: setattr(_L, "quiz_result", (s, n))})
        _L.hud = ui.Hud(accent, {"next": _guide_next, "stop": lambda: _thread(stop_guide)})
        _L.excluded = ui.excluded(_L.overlay)
        from plugins._lens_dock import Orb
        _L.orb = Orb(ask, visual, lambda: _thread(_stop))
        _L.overlay.orb = _L.orb
        ui.excluded(_L.orb); ui.excluded(_L.orb.chat)
        _L.orb.show()
    _gui(build)
    key = " or ".join("+".join(g) for g in _L.inp.draw_groups) if _L.inp else DEFAULT_DRAW_KEY
    return f"Screen Lens active. Hold [{key}] and drag to circle anything on screen; press Esc to clear."

def _stop() -> str:
    if not _L.active:
        return "Screen Lens is not active."
    stop_guide(quiet=True)
    def kill():
        _L.inp.close()
        _L.orb.close_all(); _L.orb.deleteLater()
        for w in (_L.overlay, _L.panel, _L.hud):
            w.hide(); w.deleteLater()
    _gui(kill)
    _L.reset()
    return "Screen Lens stopped."

def _on_gui_thread() -> bool:
    try:
        from PyQt6.QtCore import QThread
        from PyQt6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        return app is not None and app.thread() is QThread.currentThread()
    except Exception:
        return False

def _thread(fn, *a):
    threading.Thread(target=lambda: fn(*a), daemon=True).start()

# ───────────────────────────── vista ─────────────────────────────

def _grab():
    """Immagine PIL dello schermo principale senza i nostri overlay."""
    hidden = []
    if not _L.excluded:
        def hide():
            for w in (_L.overlay, _L.panel, _L.hud):
                if w.isVisible():
                    hidden.append(w); w.hide()
        _gui(hide)
        if hidden:
            time.sleep(.15)
    try:
        import mss
        from PIL import Image
        with mss.mss() as s:
            raw = s.grab(s.monitors[1])
        return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    finally:
        if hidden:
            _gui(lambda: [w.show() for w in hidden])

def _jpeg(img, max_w=1600) -> bytes:
    import io
    if img.width > max_w:
        img = img.resize((max_w, round(img.height * max_w / img.width)))
    b = io.BytesIO(); img.save(b, "JPEG", quality=85)
    return b.getvalue()

def _crop(img, box):
    _, _, gw, gh = _L.geom
    sx, sy = img.width / gw, img.height / gh
    c = img.crop((int(box[0] * sx), int(box[1] * sy), int(box[2] * sx), int(box[3] * sy)))
    if c.width < 500:                                           # i ritagli piccoli si leggono meglio ingranditi
        k = 500 / max(1, c.width); c = c.resize((500, max(1, round(c.height * k))))
    return c

def _fresh_region():
    end = time.monotonic() + 10
    while _L.overlay and _L.overlay.drawing and time.monotonic() < end:
        time.sleep(.1)                                          # sta ancora cerchiando: aspetto che finisca
    r = _L.region
    return r if r and time.monotonic() - r["t"] < REGION_TTL else None

def _images(region):
    img = _grab()
    full = [_jpeg(img, 1920)]
    if region:
        full.append(_jpeg(_crop(img, region["box"]), 1200))
    return full

# ───────────────────────────── azioni ─────────────────────────────

def _ensure():
    if not _L.active:
        _start()

def ask(question: str) -> str:
    question = " ".join(str(question or "").split())[:400]
    if not question:
        return "What would you like to know about what is on your screen?"
    if re.search(r"\b(draw|sketch|diagram|illustrate|highlight|underline|circle)\b|\b(show|create)\b.*\b(diagram|mindmap|visual|3d model)\b", question, re.I):
        return visual(question)
    _ensure()
    region = _fresh_region()
    box = region["box"] if region else None
    _gui(lambda: _L.panel.show_thinking(question, box, _L.geom))
    try:
        imgs = _images(region)
        _, _, gw, gh = _L.geom
        hist = "".join(f"Previous Q: {q}\nA: {a}\n" for q, a in _L.history[-3:])
        prompt = lc.ASK.format(
            crop_note=(f"Image 2: zoomed crop of the CIRCLED region (box {lc.norm_box(box, gw, gh)} out of 1000 in Image 1)."
                       if region else "No region circled: analyze the full screen and active window."),
            question=lc.safe(question), history=("Conversation so far:\n" + hist) if hist else "",
            where="in the circled area" if region else "on screen")
        r = sa.ask(prompt, imgs, timeout_s=45)
        answer = str(r.get("answer") or "").strip()[:1800] or "I could not clearly read that area — try circling a little closer."
        follow = [str(f)[:90] for f in (r.get("followups") or []) if isinstance(f, str)][:2]
        _L.history = (_L.history + [(question, answer[:400])])[-6:]
        p = r.get("pointer")
        def show():
            _L.panel.show_answer(question, answer, follow, box, _L.geom)
            _L.overlay.speak(min(14.0, len(answer) / 15))
            if isinstance(p, dict) and p.get("x") is not None and p.get("y") is not None:
                try:
                    px, py = lc.from_norm(p["x"], p["y"], gw, gh)
                    _L.overlay.set_mark("pointer", 0, px, py, 30, str(p.get("label") or "Here")[:90])
                except (TypeError, ValueError):
                    pass
        _gui(show)
        return answer
    except sa.ScreenError as e:
        _gui(lambda: _L.panel.hide()); return str(e)

def visual(topic: str = "") -> str:
    """Crea una rappresentazione visuale direttamente sul desktop Windows."""
    topic = " ".join(str(topic or "").split())[:240]
    mark_only = bool(re.search(r"underline|highlight|circle|point|mark", topic, re.I))
    _ensure(); region = _fresh_region(); box = region["box"] if region else None
    _gui(lambda: _L.panel.show_thinking("Preparing visual overlay...", box, _L.geom))
    from plugins import _lens_art as art, _lens_check as check
    if re.search(r"\b3\s?d\b|three[- ]dimensional", str(topic), re.I):
        return model_3d(topic, box)
    prompt = (check.ART + "Explain by drawing directly on the user's screen in English. Request: " + lc.safe(topic) +
              ". Image 1: full screen; optional Image 2 is the circled crop. If referring to visible elements, "
              "highlight them in place; otherwise draw a clean diagram near center (x 150-800, y 150-750) without overlapping shapes. "
              "3 to 10 ordered shapes. Coordinates 0-1000. "
              "" + art.DRAW + "type: box|circle|underline|arrow. box/circle use x,y,w,h; arrow/underline use x,y,x2,y2. "
              "label = short description. " + lc.DATA_RULE +
              (" Request marks items ALREADY on screen: use ONLY shapes (underline, box, circle, arrow), never parts." if mark_only else "") +
              ' Reply ONLY with JSON: {"title":"","shapes":[{"type":"box","x":200,"y":200,"w":180,"h":90,"label":""}]}')
    try:
        images = _images(region)
        raw = sa.ask(prompt, images, timeout_s=120)
        parts = art.clean_art(raw.get("parts")) if isinstance(raw, dict) else []
        if parts:
            _gui(lambda: _L.panel.show_thinking("Refining diagram...", box, _L.geom))
            try:
                pic = _gui(lambda: art.png(parts))
                new = sa.ask(art.DRAW + f"Soggetto: {lc.safe(topic)}. L'immagine è il tuo disegno: correggi anatomia, "
                             "proporzioni, parti mancanti ed etichette sbagliate. Rispondi SOLO con il JSON completo.", pic, timeout_s=120)
                better = art.clean_art(new.get("parts"))
                if len(better) >= len(parts) * .7:
                    raw, parts = new, better
            except Exception as e:                                # noqa: BLE001
                print(f"[ScreenLens] review skipped: {e}")
            title, notes = str(raw.get("title") or topic)[:80], str(raw.get("notes") or "")[:600]
            def show():
                _L.panel.hide(); _L.overlay.set_art(parts, title, notes)
                _L.overlay.speak(sum(q["len"] for q in parts) / art.speed(parts))
            _gui(show)
            return f"{title}: {notes} (Press Esc to clear)"
        shapes = holo_shapes(raw.get("shapes") if isinstance(raw, dict) else None)
        if shapes and images and images[0]:
            shapes = check.review_shapes(sa.ask, lc.safe(topic), images[0], shapes, holo_shapes)
        if not shapes:
            raise sa.ScreenError("Could not generate that diagram — try a more specific description.")
        def show():
            _L.panel.hide()
            _L.overlay.set_sketch(shapes)
            _L.overlay.speak(len(shapes) * 1.1 + 1)
        _gui(show)
        return str(raw.get("title") or "Visual") + ": " + " ".join(x["label"] for x in shapes if x["label"]) + " (Press Esc to clear)"
    except sa.ScreenError as e:
        _gui(lambda: _L.panel.hide()); return str(e)

def model_3d(topic, box):
    from plugins import _lens_art as art
    try:
        raw = sa.ask(art.MODEL.format(t=lc.safe(topic)), None, timeout_s=120)
        parts = art.clean_model(raw.get("parts"))
        if not parts:
            raise sa.ScreenError("Could not build that 3D model.")
        title = str(raw.get("title") or topic)[:60]
        def show():
            _L.panel.hide(); _L.viewer = art.Viewer(title, parts); _L.viewer.show()
        _gui(show)
        return f"3D model of {title} opened — drag to rotate."
    except sa.ScreenError as e:
        _gui(lambda: _L.panel.hide()); return str(e)

def holo_shapes(raw):
    from plugins._lens_holo import clean_shapes
    return clean_shapes(raw)

def set_speaking(on: bool):
    if _L.orb:
        _L.orb.voice = bool(on)

def set_icon(visible: bool) -> str:
    _ensure()
    _gui(lambda: _L.orb.set_visible(visible))
    return "Floating orb visible." if visible else "Floating orb hidden — restore from the system tray or LENS dock button."

def safe_svg(text):
    """SVG del modello: niente risorse esterne né entità."""
    t = str(text or "").strip()
    bad = re.search(r"<!|<image|<script|<foreignObject|href\s*=\s*[\"'](?!#)|url\(\s*[\"']?(?!#)", t, re.I)
    return t if t.startswith("<svg") and len(t) < 150000 and not bad else None

def quiz(topic: str = "", count: int = 4) -> str:
    topic = " ".join(str(topic or "").split())[:200]
    count = max(3, min(8, int(count or 4)))
    _ensure()
    region = _fresh_region()
    box = region["box"] if region else None
    _gui(lambda: _L.panel.show_thinking("Generating interactive quiz...", box, _L.geom))
    try:
        use_screen = bool(region) or not topic
        prompt = lc.QUIZ.format(n=count, topic=lc.safe(topic) or "what is shown on screen",
                                source=("Image 1: full screen; " + ("Image 2: circled region (base the quiz on it).\n" if region else "base the quiz on visible content.\n"))
                                if use_screen else "")
        raw = sa.ask(prompt, _images(region) if use_screen else None, timeout_s=50)
        import random
        q = lc.normalize_quiz(raw, count, random.Random())
        if not q:
            _gui(lambda: _L.panel.hide()); return "Could not build a valid quiz — try specifying a clearer topic."
        _L.quiz_result = None
        _gui(lambda: _L.panel.show_quiz(q, box, _L.geom))
        return f"Quiz ready: {len(q['questions'])} questions on screen ({q['title']})."
    except sa.ScreenError as e:
        _gui(lambda: _L.panel.hide()); return str(e)

# ── guida
def _guide_next():
    g = _L.guide
    if g["on"]:
        g["why"] = "manual"; g["evt"].set()

def stop_guide(quiet=False) -> str:
    g = _L.guide
    was = g["on"]
    g["on"] = False; g["why"] = "stop"; g["evt"].set(); g["target"] = None
    th = g.get("thread")
    if th and th.is_alive() and th is not threading.current_thread() and not _on_gui_thread():
        th.join(2.5)                                   # il thread della guida ripulisce da sé: aspetto che finisca
    if _L.active:
        _gui(lambda: (_L.overlay.clear_marks("guide"), _L.hud.hide()))
    return "" if quiet else ("Screen guide stopped." if was else "No active guide running.")

def _guide_loop(goal: str):
    g, done_steps, blind = _L.guide, [], 0
    try:
        for n in range(1, MAX_STEPS + 1):
            if not g["on"]:
                return
            img = _grab()
            _, _, gw, gh = _L.geom
            raw = sa.ask(lc.GUIDE.format(goal=lc.safe(goal), history=("; ".join(done_steps[-6:]) or "(none yet: starting now)")), _jpeg(img), timeout_s=40)
            if not g["on"]:
                return
            st = lc.parse_step(raw)
            if st.done:
                _gui(lambda: (_L.overlay.clear_marks("guide"), _L.hud.show_step(n, "✅ Done! Goal achieved.", _L.geom)))
                time.sleep(4); _gui(_L.hud.hide); g["on"] = False
                return
            if st.has_target:
                blind = 0
                px, py = lc.from_norm(st.x, st.y, gw, gh)
                r = st.r / 1000 * gw
                g["target"] = (px, py, r)
                _gui(lambda: (_L.overlay.set_mark("guide", n, px, py, r, st.say or st.label or "Here"), _L.hud.show_step(n, st.say, _L.geom)))
            else:
                blind += 1; g["target"] = None
                _gui(lambda: (_L.overlay.clear_marks("guide"), _L.hud.show_step(n, (st.say or "Element not visible yet") + " (click Done once ready)", _L.geom)))
                if blind >= 3:
                    _gui(lambda: _L.hud.show_step(n, "Could not locate the target on screen — tell me what you see to continue.", _L.geom))
                    time.sleep(5); return
            done_steps.append(st.say or st.label)
            g["evt"].clear(); g["why"] = ""
            if not g["on"]:                    # uno Stop arrivato un attimo prima del clear() non va perso
                return
            g["evt"].wait(timeout=180)
            if not g["on"]:
                return
            time.sleep(1.0 if g["why"] == "click" else .3)          # lascio all'interfaccia il tempo di cambiare
    except sa.ScreenError as e:
        _gui(lambda: _L.hud.show_step(0, str(e), _L.geom)); time.sleep(4)
    except Exception as e:                                            # noqa: BLE001
        print(f"[ScreenLens] guide error: {type(e).__name__}: {e}")
    finally:
        g["on"] = False; g["target"] = None
        if _L.active:
            _gui(lambda: (_L.overlay.clear_marks("guide"), _L.hud.hide()))

def guide(goal: str) -> str:
    goal = " ".join(str(goal or "").split())[:300]
    if not goal:
        return "Tell me what you want to do and I will guide you step by step."
    _ensure()
    stop_guide(quiet=True)
    g = _L.guide
    g.update(on=True, n=0, goal=goal, target=None, why="")
    g["thread"] = threading.Thread(target=_guide_loop, args=(goal,), daemon=True)
    g["thread"].start()
    return f"Guiding you: {goal}. Follow the glowing circle on screen — it advances automatically when you click."

def status() -> str:
    parts = ["Screen Lens active." if _L.active else "Screen Lens inactive."]
    if _L.active:
        r = _L.region
        parts.append("Circled region ready." if r and time.monotonic() - r["t"] < REGION_TTL else "No recent circled region.")
        if _L.guide["on"]:
            parts.append(f"Active guide: {_L.guide['goal']}.")
    if _L.quiz_result:
        parts.append(f"Last quiz score: {_L.quiz_result[0]} / {_L.quiz_result[1]}.")
    return " ".join(parts)

def run(parameters: dict, player=None) -> str:
    action = str(parameters.get("action") or "").lower()
    try:
        if action == "start":
            return _start()
        if action == "stop":
            return _stop()
        if action == "ask":
            return ask(parameters.get("question"))
        if action == "quiz":
            return quiz(parameters.get("topic"), parameters.get("count") or 4)
        if action == "visual":
            return visual(parameters.get("topic") or parameters.get("question") or "")
        if action == "guide":
            return guide(parameters.get("goal"))
        if action == "next":
            if not _L.guide["on"]:
                return "No active guide running."
            _guide_next(); return "Next step."
        if action == "stop_guide":
            return stop_guide()
        if action == "clear":
            if _L.active:
                _gui(_on_clear)
            return "Screen overlay cleared."
        if action in ("hide", "show"):
            return set_icon(action == "show")
        if action == "status":
            return status()
        return f"Unknown action: {action or '(empty)'}."
    except ImportError as e:
        return f"Missing dependency ({e.name}): Screen Lens requires PyQt6, mss, Pillow" + (" and pynput" if sys.platform != "win32" else "") + "."
    except sa.Aborted:
        return "Interrupted."
    except Exception as e:                                            # noqa: BLE001
        return f"Screen Lens error: {type(e).__name__}: {e}"
