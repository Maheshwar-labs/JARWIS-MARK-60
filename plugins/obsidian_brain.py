"""3D Brain: visualizes Obsidian vault notes and JARVIS memories as an interactive 3D constellation."""
import json, math, os, random, re, threading, urllib.parse
from pathlib import Path

PLUGIN = {
    "level": "basic", "label": "3D Brain", "name": "obsidian_brain",
    "description": "Opens the interactive 3D Brain constellation for Obsidian notes and memory. action=open (optional query highlights matches), action=close.",
    "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "enum": ["open", "close"]},
        "query": {"type": "STRING", "description": "Optional search text to highlight matching notes"}}, "required": ["action"]},
}
PLUGIN_SETTINGS = {"namespace": "obsidian_brain", "title": "3D BRAIN", "fields": [
    {"key": "vault", "label": "Obsidian Vault Folder", "type": "text", "placeholder": r"C:\Users\tu\Documents\Vault"}]}

CFG_FILE = Path.home() / ".jarvis_brain.json"
DEFAULTS = {"vault": "", "color": "#2ee6a6", "back": "stars", "motion": "calm", "glow": 70, "sphere": True, "labels": False}

def load_cfg():
    try:
        return {**DEFAULTS, **json.loads(CFG_FILE.read_text("utf-8"))}
    except (OSError, ValueError, TypeError):
        return dict(DEFAULTS)

def save_cfg(cfg):
    try:
        CFG_FILE.write_text(json.dumps(cfg), "utf-8")
    except OSError:
        pass

def scan(vault, limit=600):
    """(note, collegamenti) dai file .md e dai [[link]]. Tiene le note più collegate."""
    root = Path(vault)
    notes = []
    for dp, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for f in files:
            if f.lower().endswith(".md"):
                p = Path(dp) / f
                try:
                    text = p.read_text("utf-8", errors="ignore")[:20000]
                except OSError:
                    continue
                rel = p.relative_to(root)
                notes.append({"name": p.stem, "path": str(p), "group": rel.parts[0] if len(rel.parts) > 1 else "note", "text": text})
    ids = {n["name"].lower(): i for i, n in enumerate(notes)}
    links = set()
    for i, n in enumerate(notes):
        for t in re.findall(r"\[\[([^\]|#]+)", n["text"]):
            j = ids.get(t.strip().split("/")[-1].lower())
            if j is not None and j != i:
                links.add((min(i, j), max(i, j)))
    deg = [0] * len(notes)
    for a, b in links:
        deg[a] += 1; deg[b] += 1
    keep = sorted(range(len(notes)), key=lambda i: -deg[i])[:limit]
    new = {old: k for k, old in enumerate(keep)}
    return [{**notes[i], "deg": deg[i]} for i in keep], [(new[a], new[b]) for a, b in links if a in new and b in new]

def layout(notes):
    """Ogni cartella diventa un grappolo sulla superficie esterna."""
    rng = random.Random(7)
    groups = sorted({n["group"] for n in notes})
    centers = {}
    for i, g in enumerate(groups):
        y = 1 - 2 * (i + .5) / len(groups); r = math.sqrt(1 - y * y); a = i * 2.39996
        centers[g] = (1.4 * r * math.cos(a), 1.4 * y, 1.4 * r * math.sin(a))
    return [tuple(c + rng.gauss(0, .2) for c in centers[n["group"]]) for n in notes]

def icosphere(level=3):
    f = (1 + 5 ** .5) / 2
    def unit(p):
        d = math.sqrt(sum(c * c for c in p)); return tuple(c / d for c in p)
    v = [unit(p) for p in [(-1,f,0),(1,f,0),(-1,-f,0),(1,-f,0),(0,-1,f),(0,1,f),(0,-1,-f),(0,1,-f),(f,0,-1),(f,0,1),(-f,0,-1),(-f,0,1)]]
    faces = [(0,11,5),(0,5,1),(0,1,7),(0,7,10),(0,10,11),(1,5,9),(5,11,4),(11,10,2),(10,7,6),(7,1,8),
             (3,9,4),(3,4,2),(3,2,6),(3,6,8),(3,8,9),(4,9,5),(2,4,11),(6,2,10),(8,6,7),(9,8,1)]
    for _ in range(level):
        cache, out = {}, []
        def mid(a, b):
            k = (min(a, b), max(a, b))
            if k not in cache:
                cache[k] = len(v); v.append(unit(tuple(x + y for x, y in zip(v[a], v[b]))))
            return cache[k]
        for a, b, c in faces:
            x, y, z = mid(a, b), mid(b, c), mid(c, a)
            out += [(a, x, z), (b, y, x), (c, z, y), (x, y, z)]
        faces = out
    return v, list({(min(a, b), max(a, b)) for t in faces for a, b in zip(t, t[1:] + t[:1])})

def make_window(cfg):
    from PyQt6.QtCore import Qt, QTimer, QPointF, QLineF, QUrl
    from PyQt6.QtGui import QColor, QPainter, QPen, QRadialGradient, QDesktopServices
    from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QComboBox, QSlider,
                                 QCheckBox, QLineEdit, QTextBrowser, QColorDialog, QFileDialog, QFrame)

    class View(QWidget):
        def __init__(self, side):
            super().__init__(); self.side = side
            self.setMouseTracking(True); self.setMinimumSize(500, 400)
            self.yaw, self.pitch, self.zoom, self.t = .4, -.25, 1.0, 0.0
            self.drag = self.hover = self.sel = None
            self.moved, self.query, self.screen_pts = 0, "", []
            self.verts, self.edges = icosphere()
            rng = random.Random(1)
            self.stars = [(rng.random(), rng.random(), rng.uniform(.5, 1.8), rng.randint(40, 170)) for _ in range(260)]
            self.reload()
            self.timer = QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(33)

        def reload(self):
            v = cfg["vault"]
            self.notes, self.links = scan(v) if v and Path(v).is_dir() else ([], [])
            self.pos = layout(self.notes); self.sel = self.hover = None; self.screen_pts = []

        def tick(self):
            speed = {"full": 1.0, "calm": 0.35, "still": 0, "pieno": 1.0, "calmo": 0.35, "fermo": 0}.get(cfg["motion"], 0.35)
            self.t += .033 * speed
            if self.drag is None:
                self.yaw += .004 * speed
            if self.isVisible():
                self.update()

        def project(self, p, scale):
            x, y, z = p
            cy, sy, cp, sp = math.cos(self.yaw), math.sin(self.yaw), math.cos(self.pitch), math.sin(self.pitch)
            x, z = x * cy + z * sy, -x * sy + z * cy
            y, z = y * cp - z * sp, y * sp + z * cp
            k = 4 / (4 - z)
            return QPointF(self.width() / 2 + x * scale * k, self.height() / 2 + y * scale * k), z, k

        def paintEvent(self, _):
            q = QPainter(self); q.setRenderHint(QPainter.RenderHint.Antialiasing)
            W, H = self.width(), self.height(); acc = QColor(cfg["color"]); glow = cfg["glow"] / 100
            def c(a, base=acc):
                return QColor(base.red(), base.green(), base.blue(), max(0, min(255, int(a))))
            q.fillRect(self.rect(), QColor(3, 6, 12))
            if cfg["back"] in ("stars", "stelle"):
                q.setPen(Qt.PenStyle.NoPen)
                for x, y, r, a in self.stars:
                    q.setBrush(QColor(200, 225, 255, a)); q.drawEllipse(QPointF(x * W, y * H), r * .8, r * .8)
            elif cfg["back"] in ("grid", "griglia"):
                q.setPen(QPen(c(22), 1))
                for x in range(0, W, 40): q.drawLine(x, 0, x, H)
                for y in range(0, H, 40): q.drawLine(0, y, W, y)
            S = min(W, H) * .27 * self.zoom
            if cfg["sphere"]:
                g = QRadialGradient(W / 2, H / 2, S * 1.5)
                g.setColorAt(0, c(30 * glow)); g.setColorAt(.65, c(70 * glow)); g.setColorAt(1, c(0))
                q.setPen(Qt.PenStyle.NoPen); q.setBrush(g); q.drawEllipse(QPointF(W / 2, H / 2), S * 1.5, S * 1.5)
                pts = []
                for x, y, z in self.verts:
                    k = 1 + .025 * math.sin(x * 5 + self.t * 2) * math.sin(y * 4 - self.t * 1.4)
                    pts.append(self.project((x * k, y * k, z * k), S))
                near, far = [], []
                for a, b in self.edges:
                    (near if pts[a][1] + pts[b][1] > 0 else far).append(QLineF(pts[a][0], pts[b][0]))
                q.setPen(QPen(c(35), .7)); q.drawLines(far)
                q.setPen(QPen(c(85), .8)); q.drawLines(near)
            self.screen_pts = [self.project(p, S) for p in self.pos]
            hues = {g: QColor.fromHsv((160 + i * 67) % 360, 130, 255) for i, g in enumerate(sorted({n["group"] for n in self.notes}))}
            focus = self.hover if self.hover is not None else self.sel
            near_focus = {focus} | {b if a == focus else a for a, b in self.links if focus in (a, b)}
            for a, b in self.links:
                hot = focus is not None and focus in (a, b)
                q.setPen(QPen(c(220 if hot else 55, hues[self.notes[a]["group"]]), 1.6 if hot else .8))
                q.drawLine(self.screen_pts[a][0], self.screen_pts[b][0])
            for i in sorted(range(len(self.notes)), key=lambda i: self.screen_pts[i][1]):
                p, z, k = self.screen_pts[i]; n = self.notes[i]; hue = hues[n["group"]]
                match = not self.query or self.query in (n["name"] + " " + n["text"]).lower()
                alpha = (170 + 60 * z) if match else 30
                r = (2.2 + min(5, n["deg"] * .5)) * k * min(1.8, self.zoom ** .5)
                if match and glow:
                    halo = QRadialGradient(p, r * 4)
                    halo.setColorAt(0, c(120 * glow, hue)); halo.setColorAt(1, c(0, hue))
                    q.setPen(Qt.PenStyle.NoPen); q.setBrush(halo); q.drawEllipse(p, r * 4, r * 4)
                q.setPen(Qt.PenStyle.NoPen); q.setBrush(c(alpha, hue)); q.drawEllipse(p, r, r)
                if i in near_focus or (match and (self.query or cfg["labels"])):
                    q.setPen(c(235 if z > 0 else 130, QColor("white"))); q.drawText(p + QPointF(r + 5, 4), n["name"][:40])
            if not self.notes:
                q.setPen(QColor("white"))
                q.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Select your Obsidian vault folder using Choose Vault.")
            q.end()

        def pick(self, pos):
            best = [(math.hypot(p.x() - pos.x(), p.y() - pos.y()), i) for i, (p, _, _) in enumerate(self.screen_pts)]
            d, i = min(best, default=(99, None))
            return i if d < 12 else None

        def mousePressEvent(self, e):
            self.drag, self.moved = e.position(), 0

        def mouseMoveEvent(self, e):
            p = e.position()
            if self.drag is None:
                self.hover = self.pick(p)
            else:
                d = p - self.drag; self.drag = p; self.moved += abs(d.x()) + abs(d.y())
                self.yaw += d.x() * .008; self.pitch = max(-1.4, min(1.4, self.pitch - d.y() * .008))
            self.update()

        def mouseReleaseEvent(self, e):
            if self.moved < 5:
                self.sel = self.pick(e.position()); self.side.show_note(self.notes[self.sel] if self.sel is not None else None)
            self.drag = None

        def mouseDoubleClickEvent(self, e):
            i = self.pick(e.position())
            if i is not None:
                QDesktopServices.openUrl(QUrl("obsidian://open?path=" + urllib.parse.quote(self.notes[i]["path"], safe="")))

        def wheelEvent(self, e):
            self.zoom = max(.3, min(5.0, self.zoom * 1.0015 ** e.angleDelta().y())); self.update()

    class Window(QWidget):
        def __init__(self):
            super().__init__(); self.setWindowTitle("JARVIS · 3D Brain"); self.resize(1200, 760)
            row = QHBoxLayout(self); row.setContentsMargins(10, 10, 10, 10); row.setSpacing(10)
            side = QFrame(); side.setObjectName("side"); side.setFixedWidth(290)
            col = QVBoxLayout(side); col.setContentsMargins(16, 16, 16, 16); col.setSpacing(9)
            self.count = QLabel()
            self.search = QLineEdit(); self.search.setPlaceholderText("Search notes & memory...")
            self.note = QTextBrowser(); self.note.setOpenLinks(False)
            self.view = View(self)
            self.search.textChanged.connect(lambda t: (setattr(self.view, "query", t.lower().strip()), self.view.update()))
            for w in (self.count, self.search, self.note):
                col.addWidget(w, 1 if w is self.note else 0)
            for key, title, opts in (("back", "Backdrop", ["stars", "grid", "clean"]), ("motion", "Motion", ["full", "calm", "still"])):
                box = QComboBox(); box.addItems(opts); box.setCurrentText(cfg[key])
                box.currentTextChanged.connect(lambda v, k=key: self.set(k, v))
                col.addWidget(QLabel(title)); col.addWidget(box)
            sl = QSlider(Qt.Orientation.Horizontal); sl.setRange(0, 100); sl.setValue(cfg["glow"])
            sl.valueChanged.connect(lambda v: self.set("glow", v))
            col.addWidget(QLabel("Glow")); col.addWidget(sl)
            for key, title in (("sphere", "Show Sphere"), ("labels", "Show All Labels")):
                cb = QCheckBox(title); cb.setChecked(cfg[key]); cb.toggled.connect(lambda v, k=key: self.set(k, v)); col.addWidget(cb)
            for title, fn in (("Accent Colour", self.color), ("Choose Vault", self.vault), ("Refresh Notes", self.refresh)):
                b = QPushButton(title); b.clicked.connect(lambda _=False, f=fn: f()); col.addWidget(b)
            row.addWidget(side); row.addWidget(self.view, 1)
            self.style(); self.refresh(); self.show_note(None)

        def style(self):
            a = cfg["color"]
            self.setStyleSheet(f"""QWidget{{background:#05080f;color:#e9f4ff;font:13px 'Segoe UI'}}
              #side{{background:#0c111c;border:1px solid #1d2738;border-radius:18px}} #side *{{background:transparent}}
              QLineEdit,QTextBrowser,QComboBox,QPushButton{{border:1px solid #243149;border-radius:10px;padding:7px}}
              QComboBox QAbstractItemView{{background:#0c111c}}
              QPushButton:hover,QLineEdit:focus,QComboBox:focus{{border-color:{a}}}""")

        def set(self, key, value):
            cfg[key] = value; save_cfg(cfg); self.view.update()

        def color(self):
            col = QColorDialog.getColor()
            if col.isValid():
                self.set("color", col.name()); self.style()

        def vault(self):
            d = QFileDialog.getExistingDirectory(self, "Choose Obsidian Vault Folder", cfg["vault"])
            if d:
                self.set("vault", d); self.refresh()

        def refresh(self):
            self.view.reload()
            self.count.setText(f"{len(self.view.notes)} note, {len(self.view.links)} collegamenti")

        def show_note(self, n):
            if n:
                self.note.setPlainText(n["name"] + "\n\n" + n["text"][:2500])
            else:
                self.note.setPlainText("Drag to rotate, scroll to zoom.\nClick a note to preview it, double-click to open in Obsidian.")

    return Window()

_win, _calls = None, []

def _gui(job):
    """Esegue job nel thread dell'interfaccia."""
    from PyQt6.QtCore import QObject, QThread, QEvent, QCoreApplication
    app = QCoreApplication.instance()
    if app is None:
        raise RuntimeError("Interfaccia non disponibile")
    if QThread.currentThread() is app.thread():
        return job()
    done, box = threading.Event(), {}
    class Runner(QObject):
        def event(self, e):
            if e.type() == QEvent.Type.User:
                try:
                    job()
                except Exception as exc:                      # noqa: BLE001
                    box["err"] = exc
                done.set(); return True
            return super().event(e)
    r = Runner(); r.moveToThread(app.thread()); _calls.append(r)
    QCoreApplication.postEvent(r, QEvent(QEvent.Type.User))
    if not done.wait(30):
        raise RuntimeError("L'interfaccia non risponde")
    if "err" in box:
        raise box["err"]

def open_brain(query=""):
    global _win
    cfg = load_cfg()
    if not cfg["vault"]:
        try:
            from memory.config_manager import get_plugin_setting
            cfg["vault"] = get_plugin_setting("obsidian_brain", "vault", "") or ""
        except Exception:
            pass
    def show():
        global _win
        if _win is None:
            _win = make_window(cfg)
        _win.search.setText(query); _win.show(); _win.raise_()
    _gui(show)

def run(parameters: dict, player=None) -> str:
    try:
        if parameters.get("action") == "close":
            if _win:
                _gui(_win.hide)
            return "3D Brain closed."
        open_brain(str(parameters.get("query") or ""))
        return "3D Brain opened."
    except Exception as e:                                    # noqa: BLE001
        return f"3D Brain error: {e}"

if __name__ == "__main__":                                    # prova senza JARVIS
    from PyQt6.QtWidgets import QApplication
    app = QApplication([])
    open_brain()
    app.exec()
