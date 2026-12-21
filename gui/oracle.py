"""gui/oracle.py — The ORACLE glowing holographic bust centrepiece.

Uses the high-resolution cyan-gold particle bust (`gui/assets/oracle_face.jpg`)
composited additively onto the JARVIS HUD (pure black melts invisibly into the
backdrop) and brings it to life in the image's exact pixel coordinates:

  * subtle breathing float + voice-driven additive bloom swell;
  * blazing golden core flare & crosshair rays locked to the head's central sun
    (510, 369) that surge in sync with JARVIS's real voice amplitude;
  * expanding voice-beat shockwave rings radiating from the core;
  * tilted cyan orbital rings + racing comets around the head (speed up when
    THINKING or SPEAKING);
  * golden neural energy pulses flowing up the chest & neck circuit pathways;
  * soft holographic scanline sweep + rising cyan/gold quantum sparks.

Engineered to stay silky-smooth on CPU (Intel i3 / 8 GB RAM): the image is
scaled once per window size and blitted 1:1 with a lightweight adaptive quality
governor.
"""
from __future__ import annotations

import math
import time
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush, QColor, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient,
)

_ASSET = Path(__file__).with_name("assets") / "oracle_face.jpg"

# Calibrated 1024x1024 image coordinate system
_SW, _SH = 1024.0, 1024.0
_CX, _CY = 510.0, 369.0     # Exact center of the golden core in oracle_face.jpg
_HR = 222.0                 # Head radius at _CY (unit scale reference)

# Tilted cyan telemetry orbits around the head: (cy, rx, ry, speed, direction, phase)
_ORBITS = (
    (_CY - 22.0, 295.0, 62.0, 0.55, 1, 0.4),
    (_CY + 4.0,  330.0, 74.0, 0.72, -1, 2.3),
    (_CY + 34.0, 278.0, 56.0, 0.48, 1, 4.1),
)

# Golden neural circuit branches along spine, neck, and shoulders (in 1024x1024 coords)
_CIRCUITS = (
    [(510.0, 995.0), (510.0, 845.0), (510.0, 740.0), (478.0, 680.0), (446.0, 610.0), (442.0, 540.0)],
    [(510.0, 995.0), (510.0, 845.0), (510.0, 740.0), (542.0, 680.0), (574.0, 610.0), (578.0, 540.0)],
    [(510.0, 870.0), (430.0, 815.0), (335.0, 780.0), (225.0, 765.0)],
    [(510.0, 870.0), (590.0, 815.0), (685.0, 780.0), (795.0, 765.0)],
)

_N_SPARKS = 44
_CYAN = QColor(42, 214, 255)
_CYAN_HOT = QColor(195, 248, 255)
_GOLD = QColor(255, 192, 46)
_GOLD_HOT = QColor(255, 246, 200)


def _alpha(col: QColor, a: float) -> QColor:
    c = QColor(col)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
    )


def _path_point(pts: list[tuple[float, float]], frac: float) -> tuple[float, float]:
    """Interpolate a point at 0..1 along a polyline."""
    frac = max(0.0, min(1.0, frac))
    segs = [math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1)]
    total = sum(segs) or 1.0
    d = frac * total
    for i, ln in enumerate(segs):
        if d <= ln or i == len(segs) - 1:
            u = d / max(1e-6, ln)
            return (
                pts[i][0] + (pts[i + 1][0] - pts[i][0]) * u,
                pts[i][1] + (pts[i + 1][1] - pts[i][1]) * u,
            )
        d -= ln
    return pts[-1]


class OracleHolo:
    """State + high-FPS additive hologram renderer for `oracle_face.jpg`."""

    TOP = _CY / _HR               # ~1.66 above golden core
    BOTTOM = (_SH - _CY) / _HR    # ~2.95 below golden core (shoulders)
    WIDE = _SW / 2.0 / _HR        # ~2.31 either side
    REACH = 1.85

    def __init__(self) -> None:
        self.ok = False
        self._src = QPixmap(str(_ASSET)) if _ASSET.exists() else QPixmap()
        try:
            self.ok = bool(_ASSET.exists()) and not self._src.isNull()
        except Exception:
            self.ok = False

        rng = np.random.default_rng(14)
        self._sp_x = rng.uniform(90.0, _SW - 90.0, _N_SPARKS)
        self._sp_y = rng.uniform(60.0, _SH - 40.0, _N_SPARKS)
        self._sp_v = rng.uniform(18.0, 56.0, _N_SPARKS)
        self._sp_ph = rng.uniform(0.0, math.tau, _N_SPARKS)
        self._sp_gold = rng.random(_N_SPARKS) < 0.28

        self.spin = 0.0
        self._t = 0.0
        self._thinking = False
        self._kb = 1.0
        self._waves: list[float] = []
        self._since_wave = 9.0
        self._amp_prev = 0.0
        self.quality = 1.0
        self._ema = 0.008
        self._frames = 0

        self._scaled: QPixmap | None = None
        self._bloom: QPixmap | None = None
        self._key = None
        self._want = None
        self._want_t = 0.0

    def step(
        self,
        dt: float,
        speaking: bool,
        thinking: bool,
        muted: bool,
        motion: float = 1.0,
        amp: float = 0.0,
    ) -> None:
        dt = min(0.10, max(0.0, dt)) * max(0.0, motion)
        self._thinking = thinking
        rate = 0.18 if muted else 1.0 + (1.7 if thinking else 0.0) + (0.85 if speaking else 0.0)
        self.spin += dt * rate
        self._t += dt
        target = 0.35 if muted else 1.0
        self._kb += (target - self._kb) * min(1.0, dt * 4.5)

        # Voice beat shockwaves + calm idle pulse
        self._since_wave += dt
        rising = amp > 0.38 and amp > self._amp_prev + 0.035
        if not muted and ((rising and self._since_wave > 0.28) or self._since_wave > 3.1):
            self._waves = (self._waves + [0.0])[-4:]
            self._since_wave = 0.0
        self._amp_prev = amp
        self._waves = [w + dt for w in self._waves if w + dt < 1.9]

        # Rising quantum sparks
        boost = 1.0 + 1.4 * amp + (0.9 if thinking else 0.0)
        self._sp_y -= self._sp_v * dt * boost
        gone = self._sp_y < 40.0
        if gone.any():
            self._sp_y[gone] += (_SH - 80.0)

    def _rebuild(self, k: float, dpr: float) -> None:
        pw = max(64, int(round(_SW * k * dpr)))
        ph = max(64, int(round(_SH * k * dpr)))
        sc = self._src.scaled(
            pw, ph,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        sc.setDevicePixelRatio(dpr)
        self._scaled = sc
        # Cheap blurred bloom copy (downscale to ~110px, scaled back smoothly by QPainter)
        self._bloom = self._src.scaled(
            110, 110,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    def paint(
        self,
        p: QPainter,
        cx: float,
        cy: float,
        r: float,
        main: QColor,
        acc: QColor,
        white: QColor,
        amp: float,
        live: bool,
        glow: float = 1.0,
        bounds=None,
    ) -> None:
        if not self.ok:
            return
        t0 = time.perf_counter()
        amp = max(0.0, min(1.0, float(amp)))
        k = max(0.05, r / _HR)
        tm, spin, q, kb = self._t, self.spin, self.quality, self._kb

        dev = p.device()
        dpr = float(dev.devicePixelRatioF()) if dev is not None else 1.0

        # Subtle floating levitation bob
        bob = math.sin(tm * 1.45) * 4.5 * k
        x0 = cx - _CX * k
        y0 = cy - _CY * k + bob
        tw, th = _SW * k, _SH * k

        key = (round(k, 3), dpr)
        stale = False
        if self._scaled is None:
            self._rebuild(k, dpr)
            self._key = key
        elif key != self._key:
            if self._want != key:
                self._want, self._want_t = key, t0
            if t0 - self._want_t > 0.25:
                self._rebuild(k, dpr)
                self._key = key
            else:
                stale = True

        Plus = QPainter.CompositionMode.CompositionMode_Plus
        glow_k = min(1.4, max(0.0, glow))
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        # 1. Base holographic image (pure black melts invisibly into HUD via Plus mode)
        p.setCompositionMode(Plus)
        p.setOpacity(0.62 + 0.38 * kb)
        if stale:
            p.drawPixmap(QRectF(x0, y0, tw, th), self._scaled,
                         QRectF(0, 0, self._scaled.width(), self._scaled.height()))
        else:
            p.drawPixmap(QPointF(x0, y0), self._scaled)

        # 2. Voice-reactive soft additive bloom swell
        if q >= 0.45 and self._bloom is not None:
            op = (0.18 + 0.58 * amp + 0.05 * math.sin(tm * 1.9)) * kb * glow_k
            p.setOpacity(max(0.0, min(0.95, op)))
            p.drawPixmap(QRectF(x0, y0, tw, th), self._bloom,
                         QRectF(0, 0, self._bloom.width(), self._bloom.height()))
        p.setOpacity(1.0)

        # 3. Live FX locked to the 1024x1024 image coordinate system
        p.translate(x0, y0)
        p.scale(k, k)

        # 3a. Blazing Golden Core Flare + Breathing Heartbeat
        pulse = 1.0 + 0.10 * math.sin(tm * 2.6) + 0.55 * amp
        core_r = (115.0 + 95.0 * amp) * pulse
        cg = QRadialGradient(_CX, _CY, core_r)
        cg.setColorAt(0.00, _alpha(_GOLD_HOT, min(1.0, (0.55 + 0.45 * amp) * kb * glow_k)))
        cg.setColorAt(0.26, _alpha(_GOLD, min(1.0, (0.45 + 0.42 * amp) * kb * glow_k)))
        cg.setColorAt(0.62, _alpha(_GOLD, (0.12 + 0.18 * amp) * kb * glow_k))
        cg.setColorAt(1.00, _alpha(_GOLD, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(cg))
        p.drawEllipse(QPointF(_CX, _CY), core_r, core_r)

        # 3b. Horizontal & Vertical Lens Crosshair Rays (widen when speaking)
        ray_h = 260.0 + 210.0 * amp
        ray_v = 175.0 + 110.0 * amp
        hg = QLinearGradient(_CX - ray_h, _CY, _CX + ray_h, _CY)
        hg.setColorAt(0.0, _alpha(_CYAN, 0.0))
        hg.setColorAt(0.32, _alpha(_GOLD, (0.22 + 0.35 * amp) * kb))
        hg.setColorAt(0.50, _alpha(_GOLD_HOT, (0.50 + 0.45 * amp) * kb))
        hg.setColorAt(0.68, _alpha(_GOLD, (0.22 + 0.35 * amp) * kb))
        hg.setColorAt(1.0, _alpha(_CYAN, 0.0))
        p.setPen(QPen(QBrush(hg), 2.0 + 2.4 * amp))
        p.drawLine(QLineF(_CX - ray_h, _CY, _CX + ray_h, _CY))

        vg = QLinearGradient(_CX, _CY - ray_v, _CX, _CY + ray_v)
        vg.setColorAt(0.0, _alpha(_CYAN, 0.0))
        vg.setColorAt(0.50, _alpha(_GOLD_HOT, (0.35 + 0.40 * amp) * kb))
        vg.setColorAt(1.0, _alpha(_CYAN, 0.0))
        p.setPen(QPen(QBrush(vg), 1.6 + 1.6 * amp))
        p.drawLine(QLineF(_CX, _CY - ray_v, _CX, _CY + ray_v))

        # 3c. Rotating Golden Concentric HUD Arcs right around the eye/core
        p.setBrush(Qt.BrushStyle.NoBrush)
        for rad, spd, span, w_pen in ((64.0, 62.0, 95, 2.0), (96.0, -44.0, 68, 1.5), (132.0, 28.0, 52, 1.2)):
            st = (spin * spd) % 360.0
            a_col = _alpha(_GOLD_HOT if rad < 80 else _GOLD, (0.42 + 0.45 * amp) * kb)
            p.setPen(QPen(a_col, w_pen))
            for seg in range(3):
                p.drawArc(
                    QRectF(_CX - rad, _CY - rad, 2.0 * rad, 2.0 * rad),
                    int((st + seg * 120.0) * 16),
                    int((span + 22.0 * amp) * 16),
                )

        # 3d. Voice-Beat Expanding Shockwave Ripples from the Core
        for age in self._waves:
            u = age / 1.9
            wr = 52.0 + u * 290.0
            fade = (1.0 - u) ** 1.6 * (0.55 + 0.45 * amp) * kb
            p.setPen(QPen(_alpha(_mix(_GOLD, _CYAN, u), fade), max(0.8, 3.0 * (1.0 - u))))
            p.drawEllipse(QPointF(_CX, _CY), wr, wr)

        # 3e. Orbiting Cyan Head Telemetry Rings + Racing Comets
        for oy, rx, ry, spd, dr, ph in _ORBITS:
            p.setPen(QPen(_alpha(_CYAN, (0.14 + 0.16 * amp) * kb), 1.2))
            p.drawEllipse(QPointF(_CX, oy), rx, ry)
            th0 = ph + dr * spd * (1.0 + 0.9 * amp) * spin
            steps = 10 if q >= 0.5 else 6
            for s in range(steps):
                a0 = th0 - dr * 0.065 * s
                a1 = th0 - dr * 0.065 * (s + 1)
                c_pen = QPen(_alpha(_CYAN_HOT if s < 2 else _CYAN, 0.85 * (1.0 - s / steps) * kb),
                             max(1.0, 3.6 - 0.3 * s))
                c_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(c_pen)
                p.drawLine(QLineF(_CX + rx * math.cos(a0), oy + ry * math.sin(a0),
                                  _CX + rx * math.cos(a1), oy + ry * math.sin(a1)))

        # 3f. Golden Neural Energy Packets flowing up the chest & neck circuits
        p.setPen(Qt.PenStyle.NoPen)
        c_speed = 0.36 + 0.45 * amp + (0.35 if self._thinking else 0.0)
        for ci, pts in enumerate(_CIRCUITS):
            for k_idx in range(2):
                frac = (tm * c_speed + ci * 0.23 + k_idx * 0.5) % 1.0
                px, py = _path_point(pts, frac)
                fade = math.sin(frac * math.pi) * (0.65 + 0.35 * amp) * kb
                pg = QRadialGradient(px, py, 14.0 + 8.0 * amp)
                pg.setColorAt(0.0, _alpha(_GOLD_HOT, fade))
                pg.setColorAt(0.4, _alpha(_GOLD, fade * 0.7))
                pg.setColorAt(1.0, _alpha(_GOLD, 0.0))
                p.setBrush(QBrush(pg))
                p.drawEllipse(QPointF(px, py), 14.0 + 8.0 * amp, 14.0 + 8.0 * amp)

        # 3g. Soft Holographic Scanline Sweep
        scan_y = 60.0 + ((tm * (78.0 + 45.0 * amp)) % (_SH - 120.0))
        sg = QLinearGradient(120.0, scan_y, _SW - 120.0, scan_y)
        sg.setColorAt(0.0, _alpha(_CYAN, 0.0))
        sg.setColorAt(0.5, _alpha(_CYAN_HOT, (0.20 + 0.25 * amp) * kb))
        sg.setColorAt(1.0, _alpha(_CYAN, 0.0))
        p.setPen(QPen(QBrush(sg), 2.2))
        p.drawLine(QLineF(120.0, scan_y, _SW - 120.0, scan_y))

        # 3h. Rising Quantum Sparks
        n_sp = _N_SPARKS if q >= 0.6 else _N_SPARKS // 2
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(n_sp):
            sx = float(self._sp_x[i] + math.sin(tm * 1.1 + self._sp_ph[i]) * 10.0)
            sy = float(self._sp_y[i])
            twk = 0.45 + 0.55 * math.sin(tm * 3.8 + self._sp_ph[i])
            edge_fade = min(1.0, min(sy / 140.0, (_SH - sy) / 140.0))
            col = _GOLD_HOT if self._sp_gold[i] else _CYAN_HOT
            sz = (1.8 + 1.4 * amp) * (1.2 if self._sp_gold[i] else 1.0)
            p.setBrush(_alpha(col, twk * edge_fade * 0.78 * kb))
            p.drawEllipse(QPointF(sx, sy), sz, sz)

        p.restore()

        # Adaptive quality governor (keeps i3 smooth at high FPS)
        dt_f = time.perf_counter() - t0
        self._ema = self._ema * 0.9 + dt_f * 0.1
        self._frames += 1
        if self._frames % 30 == 0:
            if self._ema > 0.022 and self.quality > 0.4:
                self.quality = max(0.4, self.quality - 0.15)
            elif self._ema < 0.011 and self.quality < 1.0:
                self.quality = min(1.0, self.quality + 0.10)
