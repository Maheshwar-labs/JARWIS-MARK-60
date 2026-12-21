"""gui/custom_holo.py — Lightweight audio-reactive holographic image avatars for JARVIS Mark 60."""
from __future__ import annotations

import math
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush, QColor, QLinearGradient, QPainter, QPainterPath,
    QPen, QPixmap, QRadialGradient,
)

ASSETS_DIR = Path(__file__).with_name("assets")

AVATAR_FILES = {
    "tricore": ASSETS_DIR / "avatar_tricore.jpg",
    "bust": ASSETS_DIR / "avatar_bust.jpg",
    "particle": ASSETS_DIR / "avatar_particle.jpg",
}


class CustomHoloAvatar:
    """Renders a custom image inside a circular holographic HUD with live animations."""

    TOP = 1.15
    BOTTOM = 1.15
    REACH = 1.12

    def __init__(self, key: str) -> None:
        self.key = key
        self.path = AVATAR_FILES.get(key, ASSETS_DIR / f"avatar_{key}.jpg")
        self._src: QPixmap | None = None
        self._scaled: QPixmap | None = None
        self._scaled_size: int = 0
        self._t: float = 0.0
        self._amp: float = 0.0
        self._speaking: bool = False
        self._thinking: bool = False
        self._muted: bool = False
        self._load_image()

    def _load_image(self) -> None:
        if self.path.exists():
            pm = QPixmap(str(self.path))
            if not pm.isNull():
                self._src = pm

    def step(
        self,
        dt: float,
        speaking: bool = False,
        thinking: bool = False,
        muted: bool = False,
        motion: float = 1.0,
        amp: float = 0.0,
    ) -> None:
        speed = 1.0 + (1.4 if speaking else (0.9 if thinking else 0.0))
        self._t += dt * max(0.2, motion) * speed
        self._amp += (max(0.0, min(1.0, amp)) - self._amp) * min(1.0, dt * 14.0)
        self._speaking = speaking
        self._thinking = thinking
        self._muted = muted

    def _get_scaled(self, diameter: int) -> QPixmap | None:
        if self._src is None:
            self._load_image()
            if self._src is None:
                return None
        d = max(64, int(diameter))
        if self._scaled is None or abs(self._scaled_size - d) > 6:
            self._scaled = self._src.scaled(
                d, d,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._scaled_size = d
        return self._scaled

    def paint(self, p: QPainter, cx: float, cy: float, r: float) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        # Breathing + audio-reactive scale pulse
        breath = 1.0 + 0.018 * math.sin(self._t * 2.2)
        voice_boost = 1.0 + (self._amp * 0.075 if self._speaking else self._amp * 0.025)
        rad = r * breath * voice_boost

        # Dynamic accent colors (Electric Cyan + Gold)
        cyan = QColor(0, 215, 255)
        gold = QColor(255, 190, 45)
        if self._muted:
            cyan = QColor(120, 140, 160)
            gold = QColor(160, 140, 100)
        elif self._thinking:
            cyan = QColor(90, 170, 255)

        # 1. Outer ambient neon glow (pulses with voice)
        glow_r = rad * (1.28 + self._amp * 0.22)
        glow = QRadialGradient(QPointF(cx, cy), glow_r)
        g_alpha = int(75 + self._amp * 110)
        glow.setColorAt(0.55, QColor(cyan.red(), cyan.green(), cyan.blue(), g_alpha))
        glow.setColorAt(0.82, QColor(gold.red(), gold.green(), gold.blue(), int(g_alpha * 0.45)))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(QPointF(cx, cy), glow_r, glow_r)

        # 2. Clipped circular avatar image
        clip = QPainterPath()
        clip.addEllipse(QPointF(cx, cy), rad, rad)
        p.save()
        p.setClipPath(clip)

        pm = self._get_scaled(int(rad * 2.02))
        if pm is not None:
            px = cx - pm.width() / 2.0
            py = cy - pm.height() / 2.0
            p.drawPixmap(QPointF(px, py), pm)
        else:
            p.fillPath(clip, QColor(8, 16, 28))
            p.setPen(QColor(cyan))
            p.drawText(
                QRectF(cx - rad, cy - 20, rad * 2, 40),
                Qt.AlignmentFlag.AlignCenter,
                f"Put {self.path.name}\nin gui/assets/",
            )

        # 3. Holographic scanline sweep across the avatar
        scan_y = cy - rad + ((self._t * 68.0) % (rad * 2.4)) - rad * 0.2
        scan_h = rad * 0.22
        scan_grad = QLinearGradient(cx, scan_y - scan_h, cx, scan_y + scan_h)
        s_alpha = int(55 + self._amp * 75)
        scan_grad.setColorAt(0.0, QColor(0, 225, 255, 0))
        scan_grad.setColorAt(0.5, QColor(120, 240, 255, s_alpha))
        scan_grad.setColorAt(1.0, QColor(0, 225, 255, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(scan_grad))
        p.drawRect(QRectF(cx - rad, scan_y - scan_h, rad * 2.0, scan_h * 2.0))

        # 4. Soft inner edge vignette so avatar melts into HUD
        vig = QRadialGradient(QPointF(cx, cy), rad)
        vig.setColorAt(0.76, QColor(0, 0, 0, 0))
        vig.setColorAt(1.0, QColor(0, 12, 24, 175))
        p.setBrush(QBrush(vig))
        p.drawEllipse(QPointF(cx, cy), rad, rad)
        p.restore()

        # 5. Counter-rotating HUD tech rings
        ring_a_r = rad * 1.06
        rect_a = QRectF(cx - ring_a_r, cy - ring_a_r, ring_a_r * 2, ring_a_r * 2)
        pen_a = QPen(QColor(cyan.red(), cyan.green(), cyan.blue(), 200), 2.2)
        pen_a.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_a)
        p.setBrush(Qt.BrushStyle.NoBrush)
        base_deg = (self._t * 38.0) % 360.0
        for start in (0, 120, 240):
            p.drawArc(rect_a, int((base_deg + start) * 16), int(72 * 16))

        ring_b_r = rad * 1.13
        rect_b = QRectF(cx - ring_b_r, cy - ring_b_r, ring_b_r * 2, ring_b_r * 2)
        pen_b = QPen(QColor(gold.red(), gold.green(), gold.blue(), int(150 + self._amp * 95)), 1.6)
        pen_b.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen_b)
        rev_deg = (-self._t * 52.0) % 360.0
        for start in (30, 210):
            p.drawArc(rect_b, int((rev_deg + start) * 16), int(110 * 16))

        # 6. Orbiting energy sparks
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(8):
            ang = self._t * (0.9 + (i % 3) * 0.35) + i * (math.pi / 4.0)
            orbit_r = rad * (1.09 + 0.08 * math.sin(self._t * 2.0 + i))
            sx = cx + math.cos(ang) * orbit_r
            sy = cy + math.sin(ang) * orbit_r
            sz = 2.0 + (self._amp * 2.5 if i % 2 == 0 else 0.8)
            col = gold if i % 2 == 0 else cyan
            p.setBrush(QColor(col.red(), col.green(), col.blue(), 220))
            p.drawEllipse(QPointF(sx, sy), sz, sz)

        p.restore()
