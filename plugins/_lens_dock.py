"""Icona fluttuante cliccabile, chat in stile JARVIS e icona nell'area di notifica."""
import math, threading, time
from PyQt6.QtCore import Qt, QTimer, QPointF
from PyQt6.QtGui import QAction, QCursor, QIcon, QPainter, QPixmap, QGuiApplication
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QSystemTrayIcon, QVBoxLayout, QWidget
from plugins import _lens_holo as holo

FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool |
         Qt.WindowType.NoDropShadowWindowHint)

def theme():
    """Colori e font dell'interfaccia di JARVIS, con ripiego se non ci sono."""
    try:
        from gui.style import load_fonts
        load_fonts()
    except Exception:
        pass
    try:
        from gui.theme import C
        return C.PRI, C.BG
    except Exception:
        return "#5ee7ff", "#060b18"

def jarvis():
    for w in QApplication.topLevelWidgets():
        if getattr(w, "on_text_command", None):
            return w
    return None

class Chat(QWidget):
    def __init__(self, ask, draw):
        super().__init__(None, FLAGS)
        self.ask, self.draw = ask, draw
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        acc, bg = theme()
        card = QFrame(); card.setObjectName("card")
        QVBoxLayout(self).addWidget(card)
        v = QVBoxLayout(card); v.setContentsMargins(18, 14, 18, 16); v.setSpacing(10)
        title = QLabel("Ask JARVIS"); title.setObjectName("t"); v.addWidget(title)
        self.edit = QLineEdit(); self.edit.setPlaceholderText("Ask anything or run a command...")
        self.edit.returnPressed.connect(self.send); v.addWidget(self.edit)
        row = QHBoxLayout()
        for text, fn in (("Send", self.send), ("Analyze Screen", lambda: self.use(self.ask)), ("Draw / Diagram", lambda: self.use(self.draw))):
            b = QPushButton(text); b.clicked.connect(lambda _=False, f=fn: f()); row.addWidget(b)
        v.addLayout(row)
        self.setFixedWidth(440)
        self.setStyleSheet(f"""*{{font-family:'Outfit','Segoe UI';font-size:14px;color:#fff}}
          #card{{background:qlineargradient(x1:0,y1:0,x2:0.4,y2:1,stop:0 rgba(58,66,84,240),stop:1 {bg});border:1px solid rgba(255,255,255,70);border-radius:22px}}
          #t{{font-size:16px;font-weight:600}}
          QLineEdit{{background:rgba(0,0,0,90);border:1px solid rgba(255,255,255,50);border-radius:14px;padding:10px 12px}}
          QLineEdit:focus{{border-color:{acc}}}
          QPushButton{{background:rgba(255,255,255,20);border:1px solid rgba(255,255,255,40);border-radius:14px;padding:8px 12px}}
          QPushButton:hover{{border-color:{acc};background:rgba(255,255,255,40)}}""")

    def use(self, fn):
        t = self.edit.text().strip()
        if t:
            self.edit.clear(); self.hide()
            threading.Thread(target=fn, args=(t,), daemon=True).start()

    def send(self):
        win, t = jarvis(), self.edit.text().strip()
        if not win:
            return self.use(self.ask)
        if t:
            log = getattr(win, "_log", None)
            if log:
                log.append_log(f"You: {t}")
            self.use(win.on_text_command)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.hide()

class Orb(QWidget):
    SIZE = 104

    def __init__(self, ask, draw, quit_lens):
        super().__init__(None, FLAGS | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        from PyQt6.QtGui import QColor
        holo.CYAN = QColor(theme()[0])
        self.resize(self.SIZE, self.SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.level, self.voice, self.speak_until = 0.0, False, 0.0
        self.follow, self.press, self.dragged = True, None, False
        self.chat = Chat(ask, draw)
        g = QGuiApplication.primaryScreen().availableGeometry()
        self.move(g.right() - self.SIZE - 20, g.bottom() - self.SIZE - 20)
        pm = QPixmap(96, 96); pm.fill(Qt.GlobalColor.transparent)
        q = QPainter(pm); q.setRenderHint(QPainter.RenderHint.Antialiasing)
        holo.orb(q, 48, 48, 0, 0, holo.CYAN); q.end()
        self.tray = QSystemTrayIcon(QIcon(pm), self)
        self.tray.setToolTip("JARVIS Screen Lens: click to show or hide")
        menu = QMenu()
        fol = QAction("Follow Cursor", menu, checkable=True); fol.setChecked(True)
        fol.toggled.connect(lambda v: setattr(self, "follow", v))
        menu.addAction("Ask JARVIS", self.open_chat); menu.addAction(fol); menu.addAction("Hide / Show Orb", self.toggle); menu.addAction("Turn Off Lens", quit_lens)
        acc, bg = theme()
        menu.setStyleSheet(f"QMenu{{background:{bg};color:#fff;border:1px solid rgba(255,255,255,60);border-radius:12px;padding:6px;font:14px 'Outfit'}}"
                           f"QMenu::item{{padding:9px 22px;border-radius:8px}}QMenu::item:selected{{background:{acc}}}")
        self.menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: r == QSystemTrayIcon.ActivationReason.Trigger and self.toggle())
        self.tray.show()
        self.timer = QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(16)

    def toggle(self):
        self.set_visible(not self.isVisible())

    def set_visible(self, on):
        self.setVisible(on)
        if not on:
            self.chat.hide()

    def center(self):
        return QPointF(self.x() + self.SIZE / 2, self.y() + self.SIZE / 2)

    def talking(self):
        hud = getattr(jarvis(), "hud", None)         # voce reale di JARVIS
        return self.voice or bool(getattr(hud, "speaking", False)) or time.monotonic() < self.speak_until

    def tick(self):
        self.level += ((1.0 if self.talking() else 0.0) - self.level) * .12
        if self.follow and self.isVisible() and self.press is None and not self.chat.isVisible():
            m, c = QCursor.pos(), self.center()
            if math.hypot(m.x() - c.x(), m.y() - c.y()) > 260:          # vicino al mouse resta ferma, così la clicchi
                g = QGuiApplication.primaryScreen().availableGeometry()
                tx = max(g.left(), min(g.right() - self.SIZE, m.x() + 90))
                ty = max(g.top(), min(g.bottom() - self.SIZE, m.y() + 60))
                self.move(int(self.x() + (tx - self.x()) * .045), int(self.y() + (ty - self.y()) * .045))
        self.update()

    def paintEvent(self, _):
        q = QPainter(self); q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.translate(self.SIZE / 2, self.SIZE / 2 - 4); q.scale(.62, .62)
        holo.orb(q, 0, 0, time.monotonic(), self.level, holo.mix(holo.CYAN, holo.ORANGE, self.level))
        q.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            return self.menu.popup(e.globalPosition().toPoint())
        self.press, self.dragged = e.globalPosition().toPoint() - self.pos(), False

    def mouseMoveEvent(self, e):
        if self.press is not None:
            new = e.globalPosition().toPoint() - self.press
            if self.dragged or (new - self.pos()).manhattanLength() > 6:
                self.dragged = True; self.move(new)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            if not self.dragged:
                if self.chat.isVisible():
                    self.chat.hide()
                else:
                    self.open_chat()
            self.press = None

    def open_chat(self):
                    self.set_visible(True)
                    self.chat.adjustSize()
                    g = QGuiApplication.primaryScreen().availableGeometry()
                    x = max(g.left(), min(g.right() - self.chat.width(), self.x() + self.SIZE - self.chat.width()))
                    y = self.y() - self.chat.height()
                    self.chat.move(x, y if y > g.top() else self.y() + self.SIZE)
                    self.chat.show(); self.chat.activateWindow(); self.chat.edit.setFocus()

    def close_all(self):
        self.timer.stop(); self.tray.hide(); self.chat.close(); self.close()
