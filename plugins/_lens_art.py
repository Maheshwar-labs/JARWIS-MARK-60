"""Disegno tratto per tratto (la penna è il tentacolo) e modelli 3D a solidi."""
import math, re, time
from PyQt6.QtCore import Qt, QTimer, QPointF, QRectF, QBuffer, QIODevice
from PyQt6.QtGui import QLinearGradient, QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import QWidget

DRAW = ('If asked to illustrate an object, organ, scene, or mechanism, do NOT use shapes — reply with '
        '{"title":"","notes":"","parts":[{"d":"M 100 100 C ...","fill":"#aa3344","stroke":"#ffffff","label":"","glow":false}]}. '
        'Canvas 800x600. Path d uses ONLY M L H V C Q Z commands. 25 to 90 ordered parts: '
        'silhouette, internal structures, details, shadows, highlights. Label only main parts; '
        'keep subject between x 190 and 610 (labels align automatically on sides). Always include the focal element, '
        'use smooth Bezier curves, and set glow=true for light-emitting elements. ')

def parse_path(d):
    tok = re.findall(r"[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?", str(d)[:4000])
    path, i, cmd, x, y, sx, sy = QPainterPath(), 0, "", 0.0, 0.0, 0.0, 0.0
    need = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "Q": 4}
    while i < len(tok):
        if tok[i].isalpha():
            cmd = tok[i]; i += 1
            if cmd in "Zz":
                path.closeSubpath(); x, y = sx, sy
                continue
        u = cmd.upper()
        if u not in need or i + need[u] > len(tok):
            return None
        try:
            v = [max(-2000.0, min(2000.0, float(t))) for t in tok[i:i + need[u]]]
        except ValueError:
            return None
        i += need[u]; rel = cmd.islower()
        if u == "H":   v = [v[0] + (x if rel else 0), y]; u = "L"
        elif u == "V": v = [x, v[0] + (y if rel else 0)]; u = "L"
        elif rel:      v = [n + (x if j % 2 == 0 else y) for j, n in enumerate(v)]
        if u == "M":
            path.moveTo(*v); sx, sy = v; cmd = "l" if rel else "L"
        elif u == "L": path.lineTo(*v)
        elif u == "C": path.cubicTo(*v)
        else:          path.quadTo(*v)
        x, y = v[-2], v[-1]
    return path if path.elementCount() > 1 else None

def clean_art(raw):
    out = []
    for q in (raw if isinstance(raw, list) else [])[:120]:
        path = parse_path(q.get("d")) if isinstance(q, dict) else None
        if path is None:
            continue
        try:
            lx, ly = float(q.get("lx") or 0), float(q.get("ly") or 0)
        except (TypeError, ValueError):
            lx = ly = 0.0
        out.append({"path": path, "fill": QColor(str(q.get("fill") or "")), "stroke": QColor(str(q.get("stroke") or "")),
                    "label": str(q.get("label") or "")[:26], "glow": bool(q.get("glow")), "lx": lx, "ly": ly, "len": max(30.0, path.length())})
    return out

def speed(parts):
    """Unità al secondo: l'intero disegno dura fra 6 e 22 secondi."""
    total = sum(q["len"] for q in parts)
    return total / max(6.0, min(22.0, total / 800))

def paint_art(qp, parts, rect, age):
    """Disegna fino all'istante age; ritorna la punta della penna."""
    s = rect.width() / 800
    qp.save(); qp.translate(rect.topLeft()); qp.scale(s, s)
    left, v, tip, done = age * speed(parts), speed(parts), None, []
    for q in parts:
        if left <= 0:
            break
        col = q["stroke"] if q["stroke"].isValid() else QColor("#e8f4ff")
        pen = QPen(col, 2.2); pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        if left >= q["len"]:
            fade = min(1.0, (left - q["len"]) / (v * .5))
            if q["fill"].isValid():
                f = QColor(q["fill"]); f.setAlphaF(f.alphaF() * fade)
                box = q["path"].boundingRect()
                g = QLinearGradient(box.topLeft(), box.bottomRight())      # luce dall'alto: dà volume
                g.setColorAt(0, f.lighter(145)); g.setColorAt(.5, f); g.setColorAt(1, f.darker(165))
                qp.fillPath(q["path"], g)
            if q["glow"]:
                for wd, al in ((22, 14), (13, 24), (6, 40)):
                    c = QColor(col); c.setAlpha(int(al * fade)); qp.strokePath(q["path"], QPen(c, wd))
            if q["stroke"].isValid():
                qp.strokePath(q["path"], pen)
            done.append(q)
        else:
            k, n = left / q["len"], 60
            pts = [q["path"].pointAtPercent(q["path"].percentAtLength(q["path"].length() * k * j / n)) for j in range(n + 1)]
            qp.setPen(pen); qp.drawPolyline(QPolygonF(pts))
            tip = QPointF(rect.x() + pts[-1].x() * s, rect.y() + pts[-1].y() * s)
        left -= q["len"]
    qp.setFont(QFont("Outfit", 11))
    for right in (False, True):                        # etichette in due colonne, mai sovrapposte
        side = sorted((q for q in done if q["label"] and (q["path"].boundingRect().center().x() >= 400) == right),
                      key=lambda q: q["path"].boundingRect().center().y())[:11]
        y = 30.0
        for n, q in enumerate(side):
            at = q["path"].boundingRect().center()
            y = min(max(y, at.y()), 575 - (len(side) - 1 - n) * 40)
            w = qp.fontMetrics().horizontalAdvance(q["label"]) + 20
            box = QRectF(792 - w if right else 8, y - 15, w, 30)
            qp.setPen(QPen(QColor(255, 255, 255, 110), 1))
            qp.drawLine(at, QPointF(box.left() if right else box.right(), y))
            qp.setBrush(QColor(8, 14, 28, 235)); qp.drawRoundedRect(box, 15, 15)
            qp.setPen(QColor("white")); qp.drawText(box, Qt.AlignmentFlag.AlignCenter, q["label"])
            qp.setBrush(Qt.BrushStyle.NoBrush); y += 40
    qp.restore()
    return tip

def png(parts):
    img = QImage(1200, 900, QImage.Format.Format_RGB32); img.fill(QColor(10, 16, 30))
    p = QPainter(img); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    paint_art(p, parts, QRectF(0, 0, 1200, 900), 1e6); p.end()
    buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly); img.save(buf, "JPG", 92)
    return bytes(buf.data())

# ── 3D ───────────────────────────────────────────────────────────────────────
MODEL = ('Build an accurate 3D solid model of: {t}. Reply ONLY with JSON {{"title":"","parts":[...]}} containing 15-70 parts. '
         'Parte: {{"type":"sphere|cylinder|cone|box|torus|tube","pos":[x,y,z],"size":[sx,sy,sz],"rot":[rx,ry,rz],'
         '"points":[[x,y,z],...],"radius":0.3,"color":"#rrggbb","label":""}}. Coordinate da -10 a 10, y verso l\'alto, size = '
         'dimensioni totali, asse di cylinder/cone lungo y, rot in gradi. tube segue points (vasi, cavi, rami curvi). '
         'Rispetta proporzioni e posizioni reali.')

def _rot(v, r):
    x, y, z = v
    for axis, a in enumerate(r):
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        if axis == 0:   y, z = y * c - z * s, y * s + z * c
        elif axis == 1: x, z = x * c + z * s, -x * s + z * c
        else:           x, y = x * c - y * s, x * s + y * c
    return x, y, z

def _grid(rows):
    return [(a[i], a[i + 1], b[i + 1], b[i]) for a, b in zip(rows, rows[1:]) for i in range(len(a) - 1)]

def mesh(q):
    """Facce (quadrilateri) di un solido."""
    num = lambda v, d: [max(-20.0, min(20.0, float(n))) for n in (v or d)][:3]
    kind, n, tau = q.get("type"), 18, math.tau
    pos, size, rot = num(q.get("pos"), [0, 0, 0]), num(q.get("size"), [1, 1, 1]), num(q.get("rot"), [0, 0, 0])
    hx, hy, hz = (s / 2 for s in size)
    ring = [i / n * tau for i in range(n + 1)]
    if kind == "tube":
        pts, r = [num(a, [0, 0, 0]) for a in (q.get("points") or [])[:30]], min(3.0, float(q.get("radius") or .3))
        rows = []
        for i, c in enumerate(pts):
            a, b = pts[max(0, i - 1)], pts[min(len(pts) - 1, i + 1)]
            d = [b[j] - a[j] for j in range(3)]; m = math.hypot(*d) or 1; d = [v / m for v in d]
            ref = (0, 0, 1) if abs(d[2]) < .9 else (1, 0, 0)
            u = [d[1] * ref[2] - d[2] * ref[1], d[2] * ref[0] - d[0] * ref[2], d[0] * ref[1] - d[1] * ref[0]]
            m = math.hypot(*u) or 1; u = [v / m for v in u]
            w = [d[1] * u[2] - d[2] * u[1], d[2] * u[0] - d[0] * u[2], d[0] * u[1] - d[1] * u[0]]
            rows.append([tuple(c[j] + r * (math.cos(t) * u[j] + math.sin(t) * w[j]) for j in range(3)) for t in ring])
        return _grid(rows)
    if kind == "sphere":
        faces = _grid([[(hx * math.sin(p) * math.cos(t), hy * math.cos(p), hz * math.sin(p) * math.sin(t)) for t in ring]
                       for p in (j / 12 * math.pi for j in range(13))])
    elif kind in ("cylinder", "cone"):
        top = 0 if kind == "cone" else 1
        faces = _grid([[(hx * k * math.cos(t), y, hz * k * math.sin(t)) for t in ring]
                       for y, k in ((hy, 0), (hy, top), (-hy, 1), (-hy, 0))])
    elif kind == "torus":
        faces = _grid([[(hx * (.75 + .25 * math.cos(p)) * math.cos(t), hy * math.sin(p), hz * (.75 + .25 * math.cos(p)) * math.sin(t))
                        for t in ring] for p in (j / 10 * tau for j in range(11))])
    elif kind == "box":
        c = [(sx * hx, sy * hy, sz * hz) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
        faces = [tuple(c[i] for i in f) for f in ((0,1,3,2),(4,5,7,6),(0,1,5,4),(2,3,7,6),(0,2,6,4),(1,3,7,5))]
    else:
        return []
    return [tuple(tuple(a + b for a, b in zip(_rot(v, rot), pos)) for v in f) for f in faces]

def clean_model(raw):
    out = []
    for q in (raw if isinstance(raw, list) else [])[:70]:
        try:
            faces = mesh(q)
        except (TypeError, ValueError, AttributeError, IndexError):
            continue
        if faces:
            col = QColor(str(q.get("color") or ""))
            out.append((faces, col if col.isValid() else QColor("#4aa8ff"), str(q.get("label") or "")[:40]))
    return out

class Viewer(QWidget):
    def __init__(self, title, parts):
        super().__init__(None, Qt.WindowType.WindowStaysOnTopHint)
        self.parts, self.title, self.born = parts, title, time.monotonic()
        self.yaw, self.pitch, self.zoom, self.drag = .5, .3, 1.0, None
        v = [p for f, _, _ in parts for q in f for p in q]
        self.mid = [(max(a) + min(a)) / 2 for a in zip(*v)]
        self.radius = max(math.dist(p, self.mid) for p in v) or 1
        self.setWindowTitle(title); self.resize(900, 720)
        self.timer = QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(33)

    def tick(self):
        if not self.isVisible():
            return self.timer.stop()
        if self.drag is None:
            self.yaw += .008
        self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(5, 10, 22))
        S = min(self.width(), self.height()) * .42 / self.radius * self.zoom
        cy_, sy_, cp, sp = math.cos(self.yaw), math.sin(self.yaw), math.cos(self.pitch), math.sin(self.pitch)
        def view(v):
            x, y, z = (a - m for a, m in zip(v, self.mid))
            x, z = x * cy_ + z * sy_, -x * sy_ + z * cy_
            return x, y * cp - z * sp, y * sp + z * cp
        shown = self.parts[:int((time.monotonic() - self.born) / .25) + 1]
        faces, tags = [], []
        for f, col, label in shown:
            seen = [[view(v) for v in q] for q in f]
            faces += [(sum(v[2] for v in q) / 4, q, col) for q in seen]
            if label:
                flat = [v for q in seen for v in q]
                tags.append(([sum(a) / len(flat) for a in zip(*flat)], label))
        for _, q, col in sorted(faces, key=lambda f: f[0]):
            a = [q[2][i] - q[0][i] for i in range(3)]; b = [q[3][i] - q[1][i] for i in range(3)]
            n = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
            m = math.hypot(*n) or 1
            light = abs(-.35 * n[0] + .55 * n[1] + .76 * n[2]) / m
            c = col.darker(int(230 - 140 * light))
            p.setPen(QPen(c, 1)); p.setBrush(c)
            p.drawPolygon(QPolygonF([QPointF(self.width() / 2 + v[0] * S, self.height() / 2 - v[1] * S) for v in q]))
        p.setFont(QFont("Outfit", 11))
        for i, (c, label) in enumerate(tags):
            at = QPointF(self.width() / 2 + c[0] * S, self.height() / 2 - c[1] * S)
            end = QPointF(20, 70 + i * 24)
            p.setPen(QPen(QColor(255, 255, 255, 70), 1)); p.drawLine(end + QPointF(150, -4), at)
            p.setPen(QColor("white")); p.drawText(end, label)
        p.setFont(QFont("Outfit", 18, QFont.Weight.DemiBold)); p.drawText(20, 36, self.title)

    def mousePressEvent(self, e):
        self.drag = e.position()

    def mouseMoveEvent(self, e):
        if self.drag is not None:
            d = e.position() - self.drag; self.drag = e.position()
            self.yaw += d.x() * .01; self.pitch = max(-1.5, min(1.5, self.pitch + d.y() * .01))

    def mouseReleaseEvent(self, _):
        self.drag = None

    def wheelEvent(self, e):
        self.zoom = max(.3, min(6, self.zoom * 1.0015 ** e.angleDelta().y()))
