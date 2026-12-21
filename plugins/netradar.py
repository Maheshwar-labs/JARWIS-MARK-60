"""Network Radar: live scanner for devices connected to your local Wi-Fi / LAN."""
import concurrent.futures as cf, ipaddress, math, platform, re, socket, subprocess, threading, time

PLUGIN = {"level": "basic", "label": "Network Radar", "name": "netradar",
          "description": "Opens the live Network Radar showing devices connected to your local Wi-Fi/LAN. action=open or close.",
          "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING", "enum": ["open", "close"]}}, "required": ["action"]}}
WIN = platform.system() == "Windows"

def _cmd(args):
    return subprocess.run(args, capture_output=True, text=True, errors="ignore", timeout=15,
                          creationflags=0x08000000 if WIN else 0)

def my_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("10.255.255.255", 1)); return s.getsockname()[0]

def ping(ip):
    r = _cmd(["ping", "-n", "1", "-w", "600", ip] if WIN else ["ping", "-c", "1", "-W", "1", ip])
    m = re.search(r"(?:time|durata)[=<]\s*([\d.,]+)\s*ms", r.stdout, re.I)
    return (ip, float(m.group(1).replace(",", "."))) if r.returncode == 0 and m else None

def scan():
    me = my_ip()
    if not ipaddress.ip_address(me).is_private:
        raise RuntimeError("Not connected to a private local network; scan aborted.")
    hosts = [str(h) for h in ipaddress.ip_network(me + "/24", strict=False).hosts()]
    with cf.ThreadPoolExecutor(48) as ex:
        found = [f for f in ex.map(ping, hosts) if f]
    arp = dict((ip, mac) for ip, mac in re.findall(r"(\d+\.\d+\.\d+\.\d+)\)?\s+(?:at\s+)?((?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2})", _cmd(["arp", "-a"]).stdout, re.I))
    out = []
    for ip, ms in found:
        try:
            name = socket.gethostbyaddr(ip)[0].split(".")[0]
        except OSError:
            name = "Device"
        out.append({"ip": ip, "ms": ms, "name": "Questo PC" if ip == me else name, "mac": arp.get(ip, "")})
    return me, out

def make_window():
    from PyQt6.QtCore import Qt, QTimer, QPointF, QRectF
    from PyQt6.QtGui import QColor, QPainter, QPen, QConicalGradient, QLinearGradient, QFont
    from PyQt6.QtWidgets import QWidget
    try:
        from gui.theme import C
        from gui.style import load_fonts
        load_fonts(); pri, bg = C.PRI, C.BG
    except Exception:
        pri, bg = "#0a6cff", "#020611"

    class Radar(QWidget):
        def __init__(self):
            super().__init__(); self.setWindowTitle("Network Radar"); self.resize(1100, 660)
            self.devices, self.status, self.busy = [], "", False
            self.timer = QTimer(self); self.timer.timeout.connect(self.update); self.timer.start(33)

        def rescan(self):
            if self.busy:
                return
            self.busy, self.status = True, "Scanning local network..."
            def work():
                try:
                    me, found = scan(); self.devices = found
                    self.status = f"{len(found)} devices online · Your IP {me}"
                except Exception as e:                        # noqa: BLE001
                    self.status = f"Error: {e}"
                self.busy = False
            threading.Thread(target=work, daemon=True).start()

        def mousePressEvent(self, _):
            self.rescan()

        def paintEvent(self, _):
            p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
            c = QColor(pri); W, H = self.width(), self.height(); t = time.monotonic()
            def a(n, base=c):
                q = QColor(base); q.setAlpha(n); return q
            def font(px, bold=False):
                f = QFont("Outfit"); f.setPixelSize(px); f.setBold(bold); p.setFont(f)
            def glass(r):
                g = QLinearGradient(r.topLeft(), r.bottomRight()); g.setColorAt(0, a(70)); g.setColorAt(.25, QColor(255, 255, 255, 10)); g.setColorAt(1, a(30))
                p.setPen(QPen(QColor(255, 255, 255, 60), 1)); p.setBrush(g); p.drawRoundedRect(r, 24, 24)
            p.fillRect(self.rect(), QColor(bg))
            glass(QRectF(12, 12, W - 24, H - 24))
            p.setPen(QColor("white")); font(30, True); p.drawText(40, 62, "NETWORK RADAR")
            p.setPen(a(255, c.lighter(160))); font(14); p.drawText(40, 88, self.status + "   ·   click to rescan")
            cx, cy, R = W * .29, H * .56, min(W * .23, H * .36)
            sweep = QConicalGradient(cx, cy, -t * 90 % 360); sweep.setColorAt(0, a(150)); sweep.setColorAt(.2, a(0)); sweep.setColorAt(1, a(0))
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(sweep); p.drawEllipse(QPointF(cx, cy), R, R)
            p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(QPen(a(130), 1.2))
            for k in (.33, .66, 1):
                p.drawEllipse(QPointF(cx, cy), R * k, R * k)
            p.drawLine(QPointF(cx - R, cy), QPointF(cx + R, cy)); p.drawLine(QPointF(cx, cy - R), QPointF(cx, cy + R))
            glass(QRectF(W * .56, 110, W * .41, H - 140))
            top = max(1.0, max((d["ms"] for d in self.devices), default=1))
            step = min(46, (H - 170) / max(1, len(self.devices)))
            for i, d in enumerate(self.devices):
                ang = int(d["ip"].split(".")[-1]) / 255 * math.tau
                dist = R * (0 if d["name"] == "Questo PC" else .25 + .7 * d["ms"] / top)
                pt = QPointF(cx + math.cos(ang) * dist, cy + math.sin(ang) * dist)
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(a(70)); p.drawEllipse(pt, 12, 12); p.setBrush(QColor("white")); p.drawEllipse(pt, 4, 4)
                y = 130 + i * step
                if y < H - 45:
                    p.setPen(QColor("white")); font(14, True); p.drawText(QPointF(W * .58, y + 12), d["name"][:28])
                    p.setPen(a(255, c.lighter(170))); font(12)
                    p.drawText(QPointF(W * .58, y + 28), d["mac"]); p.drawText(QPointF(W * .82, y + 12), f'{d["ip"]}  ·  {d["ms"]:g} ms')
    return Radar()

_win = None

def run(parameters: dict, player=None) -> str:
    from plugins.obsidian_brain import _gui
    close = parameters.get("action") == "close"
    def job():
        global _win
        if close:
            if _win:
                _win.hide()
            return
        _win = _win or make_window(); _win.show(); _win.raise_(); _win.rescan()
    try:
        _gui(job)
        return "Network Radar closed." if close else "Network Radar opened and scanning your local network."
    except Exception as e:                                    # noqa: BLE001
        return f"Network Radar error: {e}"
