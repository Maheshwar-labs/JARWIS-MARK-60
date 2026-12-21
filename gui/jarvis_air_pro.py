from __future__ import annotations
import ctypes, math, subprocess, sys, threading, time, webbrowser
from collections import deque
from pathlib import Path
from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QColor, QCursor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QWidget

def _beep(f: int = 1150, ms: int = 20) -> None:
    def _r():
        try:
            import winsound
            winsound.Beep(f, ms)
        except Exception:
            pass
    threading.Thread(target=_r, daemon=True).start()

class TypingYieldAndHotkey:
    def __init__(self, yield_s: float = 1.5) -> None:
        self.yield_s, self.enabled, self._until, self._hk = float(yield_s), True, 0.0, 0.0
        self._vks = list(range(8, 16)) + [32] + list(range(37, 41)) + list(range(48, 91)) + list(range(186, 223))
    def poll(self) -> tuple[bool, bool]:
        if sys.platform != 'win32': return False, False
        now, u32 = time.monotonic(), ctypes.windll.user32
        c, a, g = bool(u32.GetAsyncKeyState(17) & 0x8000), bool(u32.GetAsyncKeyState(18) & 0x8000), bool(u32.GetAsyncKeyState(71) & 0x8000)
        if c and a and g and (now - self._hk) > 0.85:
            self._hk, self.enabled = now, not self.enabled
            _beep(1250 if self.enabled else 520, 40)
            return True, False
        if not (c and a):
            for vk in self._vks:
                if u32.GetAsyncKeyState(vk) & 0x8000:
                    self._until = now + self.yield_s
                    break
        return False, (now < self._until)

class WindowThrowDetector:
    def __init__(self) -> None:
        self._hist: deque[tuple[float, float, float]] = deque(maxlen=10)
        self._prev, self._cd = 'HOVER', 0.0
    def update(self, lm, state: str, invert_x: bool = True) -> str | None:
        now, act = time.monotonic(), None
        if lm and len(lm) >= 10:
            wx, wy = float(lm[9][0]), float(lm[9][1])
            if state == 'DRAG': self._hist.append((now, wx, wy))
            elif self._prev == 'DRAG' and now > self._cd and len(self._hist) >= 2:
                t0, x0, y0 = self._hist[0]
                if 0.02 <= (now - t0) <= 0.35:
                    dx, dy = (-(wx - x0) if invert_x else (wx - x0)), (wy - y0)
                    if abs(dx) >= abs(dy) and abs(dx) > 0.13: act = 'snap_right' if dx > 0 else 'snap_left'
                    elif abs(dy) > 0.12: act = 'maximize' if dy < 0 else 'minimize'
                self._hist.clear()
                if act: self._cd = now + 1.1; _beep(1380, 22)
            else: self._hist.clear()
        else: self._hist.clear()
        self._prev = state
        return act
    @staticmethod
    def execute(act: str) -> str:
        import pyautogui
        m = {'snap_left': (('win', 'left'), 'Window Thrown: Snap Left'), 'snap_right': (('win', 'right'), 'Window Thrown: Snap Right'), 'maximize': (('win', 'up'), 'Window Thrown: Maximize'), 'minimize': (('win', 'down'), 'Window Thrown: Minimize')}
        if act in m: pyautogui.hotkey(*m[act][0]); return m[act][1]
        return ''

class StarkRadialMenu(QWidget):
    ITEMS = [('CIRCLE ASK', 'circle_ask'), ('CHROME', 'chrome'), ('VS CODE', 'vscode'), ('HEAD MODE', 'head_mode'), ('WHATSAPP', 'whatsapp'), ('SHOT', 'screenshot')]
    def __init__(self) -> None:
        super().__init__()
        self._sz, self._ctr, self._hov, self._hs, self._pa, self._ps, self._cd = 240, (0, 0), -1, 0.0, None, 0.0, 0.0
        self.setFixedSize(self._sz, self._sz)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    def _palm(self, lm) -> bool:
        return bool(lm and len(lm) >= 21 and sum(1 for t, p in ((8, 6), (12, 10), (16, 14), (20, 18)) if lm[t][1] < lm[p][1] - 0.025) == 4)
    def update_menu(self, lm, state: str, paused: bool, pill: str = '') -> tuple[str | None, str]:
        now = time.monotonic()
        if paused:
            if self.isVisible(): self.hide(); self._cd = now + 1.0
            self._pa = None; return None, ''
        if not self.isVisible():
            if now > self._cd and state == 'HOVER' and self._palm(lm):
                cx, cy = float(lm[9][0]), float(lm[9][1])
                if self._pa is None or math.hypot(cx - self._pa[0], cy - self._pa[1]) > 0.035: self._pa, self._ps = (cx, cy), now
                elif (now - self._ps) >= 1.15:
                    pos = QCursor.pos(); self._ctr, self._hov, self._hs, self._pa = (pos.x(), pos.y()), -1, 0.0, None
                    self.move(pos.x() - self._sz // 2, pos.y() - self._sz // 2); self.show(); self.update(); _beep(980, 25)
            else: self._pa = None
            return None, ''
        pos = QCursor.pos(); dx, dy = pos.x() - self._ctr[0], pos.y() - self._ctr[1]; dist = math.hypot(dx, dy)
        if dist > 155: self.hide(); self._cd = now + 0.8; return None, ''
        if dist >= 30:
            idx = divmod(int(divmod(math.degrees(math.atan2(dy, dx)) + 120.0, 360.0)[1] // 60.0), len(self.ITEMS))[1]
            if idx != self._hov: self._hov, self._hs = idx, now
            self.update()
            if state == 'PINCH_ARMED' or (pill and 'CLICK' in pill.upper()) or (now - self._hs) >= 0.70:
                lbl, aid = self.ITEMS[idx]; self.hide(); self._cd = now + 1.5; _beep(1450, 28); return aid, lbl
        elif self._hov != -1: self._hov = -1; self.update()
        return None, ''
    @staticmethod
    def run_builtin(aid: str) -> str:
        try:
            cf = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
            if aid == 'chrome': subprocess.Popen(['cmd', '/c', 'start', '', 'chrome'], creationflags=cf); return 'Radial: Chrome'
            if aid == 'vscode': subprocess.Popen(['cmd', '/c', 'start', '', 'code'], creationflags=cf); return 'Radial: VS Code'
            if aid in ('whatsapp', 'telegram', 'chrome', 'vscode'):
                from core.smart_launcher import launch_smart
                return f'Radial: {launch_smart(aid)}'
            if aid == 'screenshot':
                d = Path.home() / 'Pictures' / 'JARVIS_Screenshots'; d.mkdir(parents=True, exist_ok=True)
                fp = d / f'jarvis_air_{int(time.time())}.png'
                from PIL import ImageGrab
                ImageGrab.grab().save(str(fp)); return f'Radial: Saved {fp.name}'
        except Exception as e: return f'Radial Err: {e}'
        return ''
    def paintEvent(self, _ev) -> None:
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); c = self._sz // 2
        p.setBrush(QColor(8, 16, 28, 205)); p.setPen(QPen(QColor(0, 229, 255, 160), 2.0)); p.drawEllipse(12, 12, self._sz - 24, self._sz - 24)
        p.setBrush(QColor(12, 24, 40, 225)); p.drawEllipse(c - 30, c - 30, 60, 60); p.setFont(QFont('Consolas', 8, QFont.Weight.Bold))
        rect = QRectF(14, 14, self._sz - 28, self._sz - 28)
        for i, (lbl, _) in enumerate(self.ITEMS):
            if i == self._hov: p.setBrush(QColor(0, 229, 255, 75)); p.setPen(QPen(QColor('#00E5FF'), 2.2)); p.drawPie(rect, int((60 - i * 60) * 16), 960)
            rad = math.radians(-90 + i * 60); tx, ty = int(c + math.cos(rad) * 74), int(c + math.sin(rad) * 74)
            p.setPen(QColor('#FFFFFF') if i == self._hov else QColor('#80E8FF')); p.drawText(QRectF(tx - 38, ty - 12, 76, 24), Qt.AlignmentFlag.AlignCenter, lbl)
        p.setPen(QColor('#00E5FF')); p.drawText(QRectF(c - 28, c - 12, 56, 24), Qt.AlignmentFlag.AlignCenter, 'STARK')

class AirProHub:
    def __init__(self) -> None:
        self.hotkey, self.thrower, self.radial = TypingYieldAndHotkey(1.5), WindowThrowDetector(), StarkRadialMenu()
        self.circle, self.head, self.head_mode, self.last_circle = None, None, False, None
        self._hk_h, self._hk_c, self._csx, self._csy = 0.0, 0.0, None, None
    def _get_circle(self):
        if self.circle is None:
            from gui.jarvis_circle_ask import CircleToAskOverlay
            self.circle = CircleToAskOverlay()
        return self.circle
    def hide_overlays(self, reticle=None) -> None:
        if self.radial.isVisible(): self.radial.hide()
        if self.circle is not None and self.circle.active: self.circle.cancel()
        if reticle is not None and reticle.isVisible(): reticle.hide()
    def shutdown(self, reticle=None) -> None:
        self.hide_overlays(reticle); self.head_mode = False
        if self.head is not None: self.head.close(); self.head = None
    def pre_frame(self, rgb, toast_cb, status_cb, reticle=None) -> str:
        toggled, yielding = self.hotkey.poll()
        if toggled:
            if not self.hotkey.enabled: self.hide_overlays(reticle); toast_cb('Air Control: PAUSED (Ctrl+Alt+G)')
            else: toast_cb('Air Control: ACTIVE (Ctrl+Alt+G)')
        if sys.platform == 'win32':
            now, u32 = time.monotonic(), ctypes.windll.user32
            ca = bool(u32.GetAsyncKeyState(17) & 0x8000) and bool(u32.GetAsyncKeyState(18) & 0x8000)
            if ca and (u32.GetAsyncKeyState(72) & 0x8000) and (now - self._hk_h) > 0.85:
                self._hk_h, self.head_mode = now, not self.head_mode; self.hide_overlays(reticle)
                if self.head_mode: _beep(1320, 35); toast_cb('Head Mode ON (Ctrl+Alt+H to exit)')
                else:
                    if self.head is not None: self.head.close(); self.head = None
                    _beep(880, 35); toast_cb('Hand Mode Restored')
            elif ca and (u32.GetAsyncKeyState(67) & 0x8000) and (now - self._hk_c) > 0.85:
                self._hk_c = now; ov = self._get_circle()
                if ov.active: ov.cancel(); toast_cb('Circle-to-Ask Cancelled')
                else: self.hide_overlays(reticle); ov.start(); _beep(1100, 30); toast_cb('Circle-to-Ask: Pinch & Draw')
        if not self.hotkey.enabled: status_cb('Air Control OFF (Ctrl+Alt+G)', 'lost'); return 'SKIP'
        if yielding:
            if reticle is not None and reticle.isVisible(): reticle.hide()
            return 'SKIP'
        if self.head_mode:
            if self.head is None:
                from gui.jarvis_head_mode import HeadPointerController
                self.head = HeadPointerController()
            st, msg = self.head.process_rgb(rgb)
            if msg: toast_cb(msg)
            status_cb(st, 'searching' if 'Searching' in st else 'tracking'); return 'HEAD_DONE'
        return 'RUN_HAND'
    def handle_circle(self, lm, invert_x: bool, toast_cb) -> bool:
        if self.circle is None or not self.circle.active: return False
        if lm and len(lm) >= 21:
            ix = (1.0 - float(lm[8][0])) if invert_x else float(lm[8][0]); iy = float(lm[8][1])
            nx, ny = max(0.0, min(1.0, (ix - 0.1) / 0.8)), max(0.0, min(1.0, (iy - 0.1) / 0.8))
            u32 = ctypes.windll.user32; tx, ty = nx * (u32.GetSystemMetrics(0) - 1), ny * (u32.GetSystemMetrics(1) - 1)
            if self._csx is None: self._csx, self._csy = tx, ty
            else: self._csx += (tx - self._csx) * 0.45; self._csy += (ty - self._csy) * 0.45
            u32.SetCursorPos(int(self._csx), int(self._csy))
            ps = max(1e-4, math.hypot(lm[9][0] - lm[0][0], lm[9][1] - lm[0][1]))
            pinch = (math.hypot(lm[8][0] - lm[4][0], lm[8][1] - lm[4][1]) / ps) < 0.32
            fist = sum(1 for t, p in ((8, 6), (12, 10), (16, 14), (20, 18)) if lm[t][1] > lm[p][1]) >= 3
            fp = self.circle.feed(pinching=pinch, paused=fist)
            if fp is not None: self.last_circle, self._csx = fp, None; _beep(1550, 35); toast_cb(f'Circle-to-Ask Saved: {fp.name}')
        else: self.circle.feed(pinching=False, paused=False)
        return True
    def post_hand(self, lm, state: str, paused: bool, pill: str, invert_x: bool, toast_cb, reticle=None) -> bool:
        aid, _ = self.radial.update_menu(lm, state, paused, pill)
        if aid:
            if aid == 'circle_ask': self.hide_overlays(reticle); self._get_circle().start(); toast_cb('Circle-to-Ask: Pinch & Draw')
            elif aid == 'head_mode': self.head_mode = True; self.hide_overlays(reticle); toast_cb('Head Mode ON (Ctrl+Alt+H to exit)')
            else:
                res = StarkRadialMenu.run_builtin(aid)
                if res: toast_cb(res)
        if self.radial.isVisible():
            if reticle is not None and reticle.isVisible(): reticle.hide()
            return True
        if not paused:
            act = self.thrower.update(lm, state, invert_x=invert_x)
            if act:
                msg = WindowThrowDetector.execute(act)
                if msg: toast_cb(msg)
        return False
