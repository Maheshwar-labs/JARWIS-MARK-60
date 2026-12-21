"""Screen Lens graphics: floating holographic orb, pointer beam, and animated sketches (QPainter)."""
import math
from PyQt6.QtCore import QPointF, QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient

CYAN, ORANGE = QColor("#5ee7ff"), QColor("#ff9a2e")
STEP = 1.1   # secondi per disegnare una forma

def col(c, a):
    return QColor(c.red(), c.green(), c.blue(), max(0, min(255, int(a))))

def mix(a, b, k):
    return QColor(*(int(x + (y - x) * k) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))

def pen(qp, c, a, w):
    p = QPen(col(c, a), w); p.setCapStyle(Qt.PenCapStyle.RoundCap); p.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    qp.setPen(p); qp.setBrush(Qt.BrushStyle.NoBrush)

def orb(qp, x, y, t, level, c):
    """Sfera 3D olografica. level 0..1 = quanto sta parlando."""
    y += math.sin(t * 2) * 6
    voice = level * (.5 + .5 * abs(math.sin(t * 11) * math.sin(t * 7.3)))
    R = 34 + voice * 8
    g = QRadialGradient(x, y, R * 2)
    g.setColorAt(0, col(c, 120 + 80 * voice)); g.setColorAt(.45, col(c, 40)); g.setColorAt(1, col(c, 0))
    qp.setPen(Qt.PenStyle.NoPen); qp.setBrush(g); qp.drawEllipse(QPointF(x, y), R * 2, R * 2)
    qp.setBrush(QColor(6, 14, 30, 190)); qp.drawEllipse(QPointF(x, y), R, R)
    spin = t * (.7 + 1.8 * level)
    for i in range(130):                                   # points on sphere (Fibonacci spiral)
        py = 1 - 2 * (i + .5) / 130
        rr, th = math.sqrt(1 - py * py), i * 2.39996 + spin
        px, pz = math.cos(th) * rr, math.sin(th) * rr
        k = 1 + voice * .18 * math.sin(py * 9 + t * 14)     # la voce increspa la superficie
        d = (pz + 1) / 2
        qp.setPen(Qt.PenStyle.NoPen); qp.setBrush(col(c, 40 + 215 * d))
        qp.drawEllipse(QPointF(x + px * R * k, y + (py * .97 + pz * .12) * R * k), .7 + 1.4 * d, .7 + 1.4 * d)
    for i, tilt in enumerate((-24, 32)):                    # anelli orbitali
        qp.save(); qp.translate(x, y); qp.rotate(tilt + math.sin(t + i) * 7)
        pen(qp, c, 150, 1.3)
        a0 = int((t * (70 + 120 * level) * (1 if i else -1)) % 360) * 16
        qp.drawArc(QRectF(-R * 1.45, -R * .42, R * 2.9, R * .84), a0, 250 * 16); qp.restore()
    qp.setPen(Qt.PenStyle.NoPen); qp.setBrush(col(c, 70))   # base del proiettore
    qp.drawEllipse(QPointF(x, y + 62 - math.sin(t * 2) * 6), 24, 4)
    return QPointF(x - R * .7, y + R * .5)

def tentacle(qp, a, b, k, t, c):
    """Tentacolo affusolato da a verso b, allungato della frazione k."""
    k = max(0.0, min(1.0, k)); k = 1 - (1 - k) ** 3
    if k <= 0:
        return
    dx, dy = b.x() - a.x(), b.y() - a.y(); d = math.hypot(dx, dy) or 1
    nx, ny = -dy / d, dx / d
    n, prev, tip = 44, a, a
    for i in range(1, n + 1):
        u = i / n * k
        wave = math.sin(u * 9 - t * 6) * min(34, d * .09) * math.sin(math.pi * i / n)
        tip = QPointF(a.x() + dx * u + nx * wave, a.y() + dy * u + ny * wave)
        w = 2 + 9 * (1 - i / n)
        for extra, al in ((9, 35), (0, 235)):
            pen(qp, c, al, w + extra); qp.drawLine(prev, tip)
        if i % 5 == 0 and i < n:                            # ventose luminose
            qp.setPen(Qt.PenStyle.NoPen); qp.setBrush(QColor(255, 255, 255, 190)); qp.drawEllipse(tip, w * .22, w * .22)
        prev = tip
    qp.setPen(Qt.PenStyle.NoPen); qp.setBrush(col(c, 90)); qp.drawEllipse(tip, 11, 11)
    qp.setBrush(QColor(255, 255, 255)); qp.drawEllipse(tip, 3.5, 3.5)

def outline(s, W, H):
    """Punti del tratto di una forma (coordinate modello 0-1000)."""
    x, y, w, h = s["x"] * W / 1000, s["y"] * H / 1000, s["w"] * W / 1000, s["h"] * H / 1000
    kind = s["type"]
    if kind == "circle":
        return [QPointF(x + w / 2 + math.cos(i / 40 * 6.5 - 1.6) * w / 2,
                        y + h / 2 + math.sin(i / 40 * 6.5 - 1.6) * h / 2) for i in range(41)]
    if kind in ("arrow", "underline"):
        x2, y2 = s["x2"] * W / 1000, s["y2"] * H / 1000
        pts = [QPointF(x + (x2 - x) * i / 20, y + (y2 - y) * i / 20) for i in range(21)]
        if kind == "arrow":
            ang = math.atan2(y2 - y, x2 - x)
            for da in (2.6, -2.6):
                pts += [QPointF(x2 + 16 * math.cos(ang + da), y2 + 16 * math.sin(ang + da)), QPointF(x2, y2)]
        return pts
    c = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
    return [QPointF(ax + (bx - ax) * i / 10, ay + (by - ay) * i / 10) for (ax, ay), (bx, by) in zip(c, c[1:]) for i in range(11)]

def sketch(qp, shapes, age, W, H, c):
    """Disegna le forme una dopo l'altra. Ritorna la punta della 'penna' mentre disegna."""
    tip = None
    for i, s in enumerate(shapes):
        k = (age - i * STEP) / (STEP * .8)
        if k <= 0:
            break
        pts = outline(s, W, H)
        shown = pts[:max(2, int(len(pts) * min(1, k)))]
        path = QPainterPath(shown[0])
        for p in shown[1:]:
            path.lineTo(p)
        if s["type"] in ("box", "circle") and k >= 1:
            qp.setPen(Qt.PenStyle.NoPen); qp.setBrush(col(c, 26)); qp.drawPath(path)
        for wdt, al in ((12, 45), (3, 255)):
            pen(qp, c, al, wdt); qp.drawPath(path)
        if k < 1:
            tip = shown[-1]
        elif s.get("label"):
            label(qp, s, i + 1, W, H, c)
    return tip

def label(qp, s, n, W, H, c):
    x, y = s["x"] * W / 1000, s["y"] * H / 1000
    bottom = y + s["h"] * H / 1000
    if s["type"] in ("arrow", "underline"):
        x, y = (x + s["x2"] * W / 1000) / 2, (y + s["y2"] * H / 1000) / 2; bottom = y
    qp.setFont(QFont("Outfit", 11))
    text = f'{n}.  {s["label"]}'
    tr = qp.fontMetrics().boundingRect(QRect(0, 0, 250, 400), Qt.TextFlag.TextWordWrap, text)
    bw, bh = tr.width() + 26, tr.height() + 18
    bx = max(8, min(W - bw - 8, x))
    by = bottom + 10 if bottom + bh + 18 < H else y - bh - 10
    r = QRectF(bx, max(8, by), bw, bh)
    pen(qp, c, 190, 1.2); qp.setBrush(QColor(7, 14, 30, 240)); qp.drawRoundedRect(r, 11, 11)
    qp.setPen(QColor("#f1f9ff")); qp.drawText(r.adjusted(13, 9, -10, -6), int(Qt.TextFlag.TextWordWrap), text)

def clean_shapes(raw):
    """Valida le forme del modello: numeri nel range 0-1000, massimo 12."""
    out = []
    for s in (raw if isinstance(raw, list) else [])[:12]:
        if not isinstance(s, dict) or s.get("type") not in ("box", "circle", "arrow", "underline", "text"):
            continue
        try:
            n = {k: max(0.0, min(1000.0, float(s.get(k, d)))) for k, d in (("x", None), ("y", None), ("w", 120), ("h", 70), ("x2", 0), ("y2", 0))}
        except (TypeError, ValueError):
            continue
        out.append({**n, "type": "box" if s["type"] == "text" else s["type"], "label": str(s.get("label") or "")[:120]})
    return out
