"""Glowing cyan-gold particle humanoid bust with live voice animation."""
import math, time
import numpy as np
from PyQt6.QtCore import QPointF, Qt
from gui.style import px_font
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient

CY, CY2, GOLD = QColor(40, 200, 255), QColor(190, 245, 255), QColor(255, 174, 40)
# contorno sinistro/destro rilevato dalla foto (pixel)
L = [(337,32),(305,38),(278,55),(252,95),(236,140),(224,200),(226,250),(240,285),(250,318),(262,350),(264,375),(248,405),(215,428),(165,450),(115,480),(80,515),(60,550)]
R = [(337,32),(372,38),(402,57),(430,95),(446,140),(458,200),(455,250),(440,285),(425,318),(410,350),(410,378),(428,405),(462,425),(515,442),(560,468),(592,505),(610,550)]
JAW = [(236,210),(252,285),(280,340),(310,372),(338,383),(366,372),(396,340),(424,285),(446,210)]

def _a(c, a):
    q = QColor(c); q.setAlpha(max(0, min(255, int(a)))); return q

def _along(pts, n, rng, spread):
    p = np.array(pts, float); d = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    s = rng.uniform(0, d[-1], n)
    return np.c_[np.interp(s, d, p[:, 0]), np.interp(s, d, p[:, 1])] + rng.normal(0, spread, (n, 2))

def _build():
    rng = np.random.default_rng(4)
    rim = lambda n, s: np.vstack([_along(L, n, rng, s), _along(R, n, rng, s), _along(JAW, n // 2, rng, s)])
    core, halo, dust = rim(1100, 2.2), rim(420, 9), rim(180, 24)
    rows = []
    ys = np.array([p[1] for p in JAW[:5]]); xl = np.array([p[0] for p in JAW[:5]])
    for y0 in range(58, 372, 9):                             # linee orizzontali del volto
        x0 = np.interp(y0, [p[1] for p in L[:8]], [p[0] for p in L[:8]]) if y0 < 285 else np.interp(y0, ys[1:], xl[1:])
        half = 337 - x0 - 6
        x = np.arange(-half, half, 2.9)
        y = y0 + 11 * (1 - (x / max(half, 1)) ** 2) + 1.6 * np.sin(x * .09 + y0) + rng.normal(0, .7, len(x))
        rows.append(np.c_[x + 337, y])
    xs_l, ys_l = [p[0] for p in L[11:]][::-1], [p[1] for p in L[11:]][::-1]
    for y0 in range(408, 552, 10):
        x0 = float(np.interp(y0, ys_l[::-1], xs_l[::-1]))
        x = np.arange(x0 + 10, 674 - x0 - 10, 5.0)
        u = (x - 337) / max(1.0, 337 - x0)
        y = y0 + 20 * u ** 2 + 2 * np.sin(x * .05 + y0)
        keep = (np.abs(x - 337) > 22) & (rng.random(len(x)) > .25)
        rows.append(np.c_[x[keep], y[keep]])
    veins = []
    def grow(x, y, ang, depth):
        pts = [(x, y)]
        for _ in range(9):
            ang += rng.normal(0, .22); x += math.sin(ang) * 7; y += math.cos(ang) * 7; pts.append((x, y))
        veins.append(np.array(pts))
        if depth:
            grow(x, y, ang - .6, depth - 1); grow(x, y, ang + .5, depth - 1)
    for sx, a in ((305, -.25), (338, 0), (372, .25)):
        grow(sx, 385, a, 2)
    return core, halo, dust, np.vstack(rows), veins

_DATA, _state = None, {"v": 0.0, "t": time.monotonic(), "turn": 0.0, "breath": 0.0}

def _smooth(x):                                              # smoothstep
    x = max(0.0, min(1.0, x)); return x * x * (3 - 2 * x)

def paint(p, cx, cy, r, t, energy):
    global _DATA
    _DATA = _DATA or _build()
    core, halo, dust, rows, veins = _DATA
    now = time.monotonic(); dt = min(.1, now - _state["t"]); _state["t"] = now
    target = max(0.0, min(1.0, energy * 1.6)) if energy > 0 else 0.0
    rate = 14 if target > _state["v"] else 4.5                # attacco rapido, rilascio lento: la voce "respira"
    _state["v"] += (target - _state["v"]) * min(1, dt * rate)
    v = _state["v"]
    syll = .5 + .5 * math.sin(t * 5.4 + .9 * math.sin(t * 1.3))        # sillabe: morbide, senza spigoli
    syll2 = .5 + .5 * math.sin(t * 8.7 + 1.7 * math.sin(t * .9))
    voice = v * (.30 + .70 * syll * (.55 + .45 * syll2))
    S = r / 250; breathe = math.sin(t * 1.4) * 2; turn = math.sin(t * .5) * 7
    def tr(a, depth=1.0):
        q = np.empty_like(a)
        head = np.clip((420 - a[:, 1]) / 120, 0, 1)
        q[:, 0] = cx + (a[:, 0] - 337 + turn * head * depth) * S
        q[:, 1] = cy + (a[:, 1] - 295 + breathe * head - voice * 5 * head) * S
        return QPolygonF([QPointF(x, y) for x, y in q.tolist()])
    p.save(); p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    def dots(a, col, alpha, w, depth=1.0):
        pen = QPen(_a(col, alpha), max(1.0, w * S)); pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen); p.drawPoints(tr(a, depth))
    # onda lenta che attraversa il contorno (flusso), al posto del tremolio punto per punto
    shim = np.c_[np.sin(t * 1.1 + core[:, 1] * .035 + core[:, 0] * .02), np.cos(t * .9 + core[:, 0] * .03 - core[:, 1] * .02)] * (.9 + 2.2 * voice)
    for side in (L, R, JAW):                                  # alone morbido del bordo
        for w, al in ((34, 12), (18, 22), (8, 38)):
            p.setPen(QPen(_a(CY, al * (1 + .5 * voice)), w * S, cap=Qt.PenCapStyle.RoundCap)); p.drawPolyline(tr(np.array(side, float)))
    dots(halo + shim[:len(halo)] * 2, CY, 90, 3.0)
    for b in range(6):                                        # 6 gruppi, ognuno con il suo ciclo: nascono, salgono, svaniscono
        ph = (t * .07 + b / 6) % 1
        grp = dust[b::6].copy(); grp[:, 1] -= ph * 46; grp[:, 0] += math.sin(t * .6 + b) * 3
        dots(grp, CY, 110 * math.sin(math.pi * ph) ** 1.3, 2.4)
    dots(core + shim, CY, 170, 3.6)
    dots(core[::4] + shim[::4], CY2, 220, 2.6)
    # volto: onde che partono dal nucleo quando parla, la bocca si apre
    c = np.array([337.0, 240.0]); dist = np.hypot(*(rows - c).T)
    face = rows.copy()
    face[:, 1] += np.sin(dist * .11 - t * 13) * 5 * voice * np.exp(-dist / 130)
    mouth = np.exp(-(((rows[:, 0] - 337) / 42) ** 2 + ((rows[:, 1] - 312) / 20) ** 2))
    face[:, 1] += np.where(rows[:, 1] > 310, 1, -1) * mouth * 17 * voice
    su = (t * .16) % 1; scan = 50 + 320 * (.5 - .5 * math.cos(su * math.pi)); scan_a = math.sin(su * math.pi)
    u = (face[:, 0] - 337) / 112
    face[:, 0] += turn * 2.2 * np.sqrt(np.clip(1 - u * u, 0, 1)) * (face[:, 1] < 380)    # volume 3D
    dots(face, CY, 125, 2.7, 1.6)
    dots(face[np.abs(face[:, 1] - scan) < 18], CY, 70 * scan_a, 4.2, 1.6)
    dots(face[np.abs(face[:, 1] - scan) < 8], CY2, 210 * scan_a, 3.0, 1.6)
    # nucleo dorato a griglia
    rad = 46 + 22 * voice + 2 * math.sin(t * 2.2)
    centre = QPointF(cx + turn * S * 1.8, cy + (240 - 295 + breathe - voice * 5) * S)
    g = QRadialGradient(centre, rad * 1.7 * S); g.setColorAt(0, _a(GOLD, 150 + 80 * voice)); g.setColorAt(.45, _a(GOLD, 70)); g.setColorAt(1, _a(GOLD, 0))
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(g); p.drawEllipse(centre, rad * 1.7 * S, rad * 1.7 * S)
    gx, gy = np.meshgrid(np.arange(-rad, rad, 5.0), np.arange(-rad, rad, 5.0))
    d = np.hypot(gx, gy); keep = d < rad * (.93 + .07 * np.sin(np.arctan2(gy, gx) * 3 + t * 3))
    grid = np.c_[gx[keep] + 337, gy[keep] + 240]
    dots(grid, GOLD, 190, 3.4, 1.8)
    dots(grid[d[keep] < rad * .45], QColor(255, 230, 150), 180, 3.0, 1.8)
    # collo e petto: venature con impulsi
    for i, vein in enumerate(veins):
        dense = np.vstack([vein[:-1] + (vein[1:] - vein[:-1]) * k for k in (0, .33, .66)])
        dots(dense, GOLD if i % 2 else CY, 55 + 50 * voice, 2.2, 0)
        n = len(vein) - 1
        pos = (t * (.55 + 1.2 * voice) + i * .37) % 1 * n
        for tail in range(5):                                 # testa + coda sfumata
            q = pos - tail * .35
            if q < 0: continue
            k0 = int(q); f = q - k0
            pt = vein[k0] + (vein[min(k0 + 1, n)] - vein[k0]) * f
            dots(pt[None, :], GOLD, 255 * (1 - tail / 5) ** 1.6, 6.5 - tail, 0)
    _tech(p, cx, cy, r, t, voice, turn * S)
    p.restore()
    # collegamenti HUD ai lati
    p.setPen(QPen(_a(CY, 90), 1.2)); p.setBrush(Qt.BrushStyle.NoBrush)
    for side, ys in ((-1, (-.45, -.1, .3)), (1, (.35,))):
        for k in ys:
            a = QPointF(cx + side * r * 1.05, cy + k * r); b = QPointF(cx + side * r * 1.55, cy + k * r)
            p.drawLine(a, b); p.drawEllipse(a, 4, 4)

def _tech(p, cx, cy, r, t, voice, sway):
    """Anelli olografici in 3D, spettro vocale, proiettore e letture dati."""
    p.setBrush(Qt.BrushStyle.NoBrush)
    head = QPointF(cx + sway, cy - r * .36)
    for k, (rx, tilt, spd, col) in enumerate(((1.08, -.20, .9, CY), (1.22, .14, -.6, GOLD), (1.38, -.05, .4, CY))):
        ry = rx * .2
        def at(a):
            x, y = math.cos(a) * rx * r * .82, math.sin(a) * ry * r
            return QPointF(head.x() + x * math.cos(tilt) - y * math.sin(tilt), head.y() + (k - 1) * r * .16 + x * math.sin(tilt) + y * math.cos(tilt))
        for seg in range(3):                                      # archi segmentati: davanti più luminosi
            a0 = t * spd + seg * 2.094
            for j in range(22):
                a = a0 + j * .06
                front = math.sin(a) > 0
                p.setPen(QPen(_a(col, (170 if front else 45) * (j / 22)), 2.2 if front else 1))
                p.drawLine(at(a), at(a + .065))
            tip = at(a0 + 22 * .06)
            p.setPen(QPen(_a(CY2, 240), 5, cap=Qt.PenCapStyle.RoundCap)); p.drawPoint(tip)
    core = QPointF(cx + sway * 1.8, cy - r * .22)                 # spettro vocale attorno al nucleo
    for i in range(72):
        a = i / 72 * math.tau
        h = voice * abs(math.sin(i * .7 + t * 11) * math.sin(i * .23 - t * 6)) * r * .2
        d0 = r * .25
        p.setPen(QPen(_a(GOLD, 60 + 190 * voice), 2))
        p.drawLine(QPointF(core.x() + math.cos(a) * d0, core.y() + math.sin(a) * d0),
                   QPointF(core.x() + math.cos(a) * (d0 + 2 + h), core.y() + math.sin(a) * (d0 + 2 + h)))
    base = QPointF(cx, cy + r * 1.08)                             # proiettore
    for i in range(4):
        k = (t * .5 + i / 4) % 1
        p.setPen(QPen(_a(CY, 170 * (1 - k)), 1.6)); p.drawEllipse(base, r * (.25 + k * 1.1), r * (.04 + k * .16))
    for i in range(40):                                           # particelle di dati in salita
        k = (t * (.12 + (i % 5) * .03) + i * .137) % 1
        x = cx + math.sin(i * 7.3) * r * 1.25
        y = cy + r * (1.05 - 2.1 * k)
        p.setPen(QPen(_a(GOLD if i % 6 == 0 else CY, 170 * math.sin(math.pi * k)), 2)); p.drawLine(QPointF(x, y), QPointF(x, y + 7))
    p.setFont(px_font(11))
    reads = (("VOICE", f"{int(voice * 100):02d}%"), ("CORE", f"{98 + .8 * math.sin(t * .4):.1f}%"), ("SYNC", "ACTIVE" if voice > .05 else "STANDBY"))
    for i, (name, val) in enumerate(reads):
        x, y = min(cx + r * 1.12, p.device().width() - 175), cy - r * .55 + i * r * .2      # resta dentro la finestra
        p.setPen(QPen(_a(CY, 120), 1)); p.drawLine(QPointF(x - r * .28, y + r * .1), QPointF(x - 6, y)); p.drawLine(QPointF(x, y + 5), QPointF(x + 90, y + 5))
        p.setPen(_a(CY, 170)); p.drawText(QPointF(x, y), name)
        p.setPen(_a(CY2, 240)); p.drawText(QPointF(x + 66, y), val)
