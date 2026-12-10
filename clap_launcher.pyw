"""ULTRA CLAP LAUNCHER - 4 triggers only:
   "Hey Jarvis" | "Wake up Jarvis" | 2 claps | 2 chutki
Test mode (opens nothing):  python clap_launcher.pyw --test
"""
from __future__ import annotations
import ctypes, json, os, queue, subprocess, sys, threading, time
from collections import deque
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
(ROOT / "logs").mkdir(exist_ok=True)
RATE, BLOCK = 16000, 512                  # 32 ms per block

# ---- tuning (check with --test) ----
MIN_HF = 0.45          # share of energy above 1.5 kHz (door slam is low)
MAX_TAIL = 0.40        # sound must die fast (speech/music do not)
GAP = (0.16, 0.80)     # seconds between the two hits
KEY_QUIET = 0.8        # ignore claps this long around keyboard / mouse use
WAKE_SCORE = 0.5       # openwakeword "hey jarvis"
VOSK_CONF = 0.80
PHRASES = ("hey jarvis", "wake up jarvis")
TEST = "--test" in sys.argv

def log(msg):
    line = f"{time.strftime('%H:%M:%S')}  {msg}"
    try:
        with open(ROOT / "logs" / "clap_launcher.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
        if sys.stdout: print(line, flush=True)
    except Exception:
        pass

class LASTINPUT(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

def user_active() -> bool:
    """CLIPBOARD SAFE: no key hooks, no key reading, no clipboard calls.
    Windows only tells us HOW LONG AGO the keyboard/mouse was last used."""
    if sys.platform != "win32": return False
    info = LASTINPUT(ctypes.sizeof(LASTINPUT), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)): return False
    idle = (ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF
    return idle < 100

PROFILE = ROOT / "config" / "clap_ultra_profile.json"
PRESETS = {"low": (0.145, 0.66), "normal": (0.09, 0.56), "high": (0.06, 0.48)}

class Profile:
    """Your own clap / chutki sound (tray > Train)."""
    def __init__(self):
        self.data = {"sensitivity": "normal"}
        try: self.data.update(json.loads(PROFILE.read_text(encoding="utf-8")))
        except Exception: pass

    def save(self):
        try:
            PROFILE.parent.mkdir(exist_ok=True)
            PROFILE.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        except Exception as e:
            log(f"profile not saved: {e!r}")

    def learn(self, kind, samples):
        self.data[kind + "_template"] = {
            k: float(np.median([f[k] for f in samples])) for k in samples[0]}
        self.save()

class ClapDetector:
    """2 short, bright, similar impulses = trigger. A 3rd one cancels."""
    def __init__(self, profile=None):
        self.profile = profile or Profile()
        self.learn = None                       # list while training
        self._freqs = np.fft.rfftfreq(512, 1.0 / RATE).astype(np.float32)
        self._low_mask = (self._freqs >= 80) & (self._freqs < 800)
        self._mid_mask = (self._freqs >= 800) & (self._freqs < 2500)
        self._high_mask = (self._freqs >= 2500) & (self._freqs <= 7500)
        self._valid_mask = self._freqs >= 80
        self._win = np.hanning(512).astype(np.float32)
        self.floor = 0.005
        self.prev = deque(maxlen=3)
        self.cap = None
        self.hits = []
        self.key_at = -9.0

    def feed(self, x, now, key=False):
        if key:
            self.key_at, self.hits, self.cap = now, [], None
        rms = float(np.sqrt(np.mean(x * x)))
        peak = float(np.max(np.abs(x)))
        if self.cap is not None:
            self.cap.append(x.copy())
            if len(self.cap) == 5:
                blocks, self.cap = self.cap, None
                self._judge(blocks, now - 4 * BLOCK / RATE)
        elif (peak >= max(PRESETS[self.profile.data["sensitivity"]][0], self.floor * 6) and now - self.key_at > KEY_QUIET
              and (not self.prev or min(self.prev) < peak * 0.12)):
            self.cap = [x.copy()]
        else:
            self.floor = min(0.05, 0.97 * self.floor + 0.03 * rms)
        self.prev.append(rms)
        # wait after hit 2, so a 3rd knock or a key press can cancel it
        if self.hits and self.cap is None and now - self.hits[-1][0] > GAP[1] + 0.05:
            hits, self.hits = self.hits, []
            if len(hits) == 2:
                (t1, p1, c1), (t2, p2, c2) = hits
                if TEST: log(dict(gap=round(t2-t1,2),level=round(max(p1,p2)/min(p1,p2),1),freqdiff=round(abs(c1-c2)/max(c1,c2),2)))
                if (GAP[0] <= t2 - t1 <= GAP[1] and max(p1, p2) / min(p1, p2) < 6.0
                        and abs(c1 - c2) / max(c1, c2) < 0.65):
                    return "chutki" if (c1 + c2) / 2 > 3000 else "clap"
        return None

    def _judge(self, blocks, t):
        sig = np.concatenate(blocks)
        i = int(np.argmax(np.abs(sig)))
        seg = sig[max(0, i - 128): max(0, i - 128) + 1024]
        power = np.abs(np.fft.rfft(seg, 1024)) ** 2
        f = np.fft.rfftfreq(1024, 1 / RATE)
        total = float(power[f > 40].sum()) + 1e-12
        hf = float(power[f > 1500].sum()) / total
        centroid = float((f * power)[f > 40].sum()) / total
        level = [float(np.sqrt(np.mean(b * b))) for b in blocks]
        tail = max(level[3:]) / (max(level[:3]) + 1e-9)
        peak = float(np.abs(sig).max())
        start = max(0, i - 64)
        feats = self._extract_features(sig[start:start + 512])
        score, _ = self._score_impulse(feats)
        ok = (hf >= MIN_HF and tail <= MAX_TAIL
              and score >= PRESETS[self.profile.data["sensitivity"]][1])
        ok = ok or (peak >= 0.5 and hf >= 0.12 and centroid >= 900 and tail <= 0.25 and score >= 0.40)
        if TEST:
            log(f"impulse {'OK ' if ok else 'NO '} peak={peak:.2f} hf={hf:.2f} "
                f"score={score:.2f} tail={tail:.2f} freq={centroid:.0f}")
        if self.learn is not None:
            if ok: self.learn.append(feats)
            return
        if ok: self.hits.append((t, peak, centroid))
        else: self.hits = []

    def _extract_features(self, x: np.ndarray) -> dict[str, float]:
        if x.size != 512:
            buf = np.zeros(512, dtype=np.float32)
            n = min(512, x.size)
            buf[:n] = x[:n]
            x = buf

        peak = float(np.max(np.abs(x)))
        rms = float(np.sqrt(np.mean(x * x)) + 1e-7)
        crest = peak / rms

        xc = x - float(np.mean(x))
        m2 = float(np.mean(xc * xc)) + 1e-12
        m4 = float(np.mean(xc * xc * xc * xc))
        kurtosis = min(60.0, m4 / (m2 * m2))

        abs_x = np.abs(x)
        peak_idx = int(np.argmax(abs_x))
        above_15 = np.where(abs_x[:peak_idx + 1] >= (0.15 * peak))[0]
        rise_samples = max(1, peak_idx - int(above_15[0])) if len(above_15) > 0 else 1
        attack = min(1.0, (peak / rise_samples) * 8.0)

        signs = np.signbit(x)
        zcr = float(np.mean(signs[1:] != signs[:-1]))

        mag = np.abs(np.fft.rfft(xc * self._win)) + 1e-8
        v_mag = mag[self._valid_mask]
        v_freqs = self._freqs[self._valid_mask]
        mag_sum = float(np.sum(v_mag))

        centroid_khz = float(np.sum(v_freqs * v_mag) / mag_sum) / 1000.0
        geo_mean = float(np.exp(np.mean(np.log(v_mag))))
        flatness = geo_mean / (float(np.mean(v_mag)) + 1e-8)

        lo = float(np.sum(mag[self._low_mask]))
        mid = float(np.sum(mag[self._mid_mask]))
        hi = float(np.sum(mag[self._high_mask]))
        tot = lo + mid + hi + 1e-7
        hf_ratio = (0.4 * mid + hi) / tot

        return {
            "peak": peak, "rms": rms, "crest": crest, "kurtosis": kurtosis,
            "attack": attack, "zcr": zcr, "centroid_khz": centroid_khz,
            "flatness": flatness, "hf_ratio": hf_ratio,
        }

    def _template_similarity(self, f: dict[str, float], tpl: dict[str, float]) -> float:
        scales = {"crest": 2.5, "kurtosis": 15.0, "centroid_khz": 2.0, "flatness": 0.25, "hf_ratio": 0.45}
        diffs = [abs(float(f[k]) - float(tpl[k])) / sc for k, sc in scales.items() if k in tpl and k in f]
        if not diffs:
            return 0.0
        dist = sum(diffs) / len(diffs)
        return max(-0.08, min(0.14, 0.14 - 0.12 * dist))

    def _score_impulse(self, f: dict[str, float]) -> tuple[float, str]:
        s_hf = min(1.0, max(0.0, (f["hf_ratio"] - 0.22) / 0.45))
        s_crest = min(1.0, max(0.0, (f["crest"] - 2.2) / 2.2))
        s_kurt = min(1.0, max(0.0, (f["kurtosis"] - 5.0) / 18.0))
        s_cent = min(1.0, max(0.0, (f["centroid_khz"] - 1.0) / 2.2))
        s_flat = min(1.0, max(0.0, (f["flatness"] - 0.04) / 0.25))
        s_att = min(1.0, max(0.0, f["attack"]))

        score = 0.26 * s_hf + 0.22 * s_crest + 0.18 * s_kurt + 0.14 * s_cent + 0.10 * s_flat + 0.10 * s_att
        imp_type = "chutki" if f["centroid_khz"] >= 2.6 else "clap"
        if self.profile:
            best_bonus = 0.0
            for slot, label in (("clap_template", "clap"), ("snap_template", "chutki")):
                tpl = self.profile.data.get(slot)
                if isinstance(tpl, dict):
                    b = self._template_similarity(f, tpl)
                    if b > best_bonus:
                        best_bonus = b
                        imp_type = label
            score = min(1.0, max(0.0, score + best_bonus))
        return round(score, 3), imp_type

class VoiceWake:
    """Both phrases, offline. openwakeword = 'hey jarvis', Vosk = both."""
    def __init__(self, on_wake):
        self.on_wake, self.q = on_wake, queue.Queue(maxsize=100)
        self.oww = self.vosk = None
        try:
            from openwakeword.model import Model
            self.oww = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
        except Exception as e:
            log(f"openwakeword off: {e!r}")
        try:
            import vosk
            vosk.SetLogLevel(-1)
            self.vosk = vosk.KaldiRecognizer(vosk.Model(lang="en-us"), RATE,
                                             json.dumps([*PHRASES, "[unk]"]))
            self.vosk.SetWords(True)
        except Exception as e:
            log(f"vosk off ('wake up jarvis' will not work): {e!r}")
        threading.Thread(target=self._run, daemon=True).start()

    def feed(self, pcm):
        try: self.q.put_nowait(pcm)
        except queue.Full: pass

    def reset(self):
        self.feed(None)

    def _run(self):
        buf = np.zeros(0, np.int16)
        while True:
            pcm = self.q.get()
            try:
                if pcm is None:
                    buf = buf[:0]
                    if self.oww: self.oww.reset()
                    if self.vosk: self.vosk.Reset()
                    continue
                if self.oww:
                    buf = np.concatenate([buf, pcm])
                    while len(buf) >= 1280:
                        score = max(self.oww.predict(buf[:1280]).values())
                        buf = buf[1280:]
                        if score >= WAKE_SCORE:
                            self.oww.reset()
                            self.on_wake("hey jarvis")
                if self.vosk and self.vosk.AcceptWaveform(pcm.tobytes()):
                    words = json.loads(self.vosk.Result()).get("result", [])
                    if TEST and words: log(dict(heard=[list(w.values()) for w in words]))
                    for p in PHRASES:
                        tail = words[-len(p.split()):]
                        if ([w["word"] for w in tail] == p.split()
                                and min(w["conf"] for w in tail) >= VOSK_CONF):
                            self.on_wake(p)
                            break
            except Exception as e:
                log(f"voice error: {e!r}")

def jarvis_running(skip=0) -> bool:
    import psutil
    for p in psutil.process_iter(["name"]):
        try:
            if skip and (p.pid == skip or p.ppid() == skip):
                continue
            if (p.info["name"] or "").lower().startswith("python") and any(
                    c.endswith("main.py") for c in p.cmdline()) and Path(p.cwd()) == ROOT:
                return True
        except Exception:
            pass
    return False

def python_exe():
    w = Path(sys.executable).with_name("pythonw.exe")
    return str(w) if w.exists() else sys.executable

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
def autostart(on=None) -> bool:
    if sys.platform != "win32": return False
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_ALL_ACCESS) as k:
        if on:
            winreg.SetValueEx(k, "JARVIS_ClapLauncher", 0, winreg.REG_SZ,
                              f'"{python_exe()}" "{Path(__file__).resolve()}"')
        elif on is False:
            try: winreg.DeleteValue(k, "JARVIS_ClapLauncher")
            except FileNotFoundError: pass
        try:
            winreg.QueryValueEx(k, "JARVIS_ClapLauncher")
            return True
        except FileNotFoundError:
            return False

def listen(on_trigger):
    import sounddevice as sd
    device = None
    try:
        from memory.config_manager import get_input_device
        name = get_input_device()
        device = next((i for i, d in enumerate(sd.query_devices())
                       if name and d["max_input_channels"] and d["name"] == name), None)
    except Exception:
        pass
    clap, voice = ClapDetector(), VoiceWake(on_trigger)
    beat = [time.monotonic()]
    def callback(data, frames, info, status):
        x = data[:, 0]
        beat[0] = time.monotonic()
        kind = clap.feed(x, time.monotonic(), user_active())
        if kind: on_trigger(f"2 {kind}")
        voice.feed((np.clip(x, -1, 1) * 32767).astype(np.int16))
    def make():
        voice.reset()
        clap.hits, clap.cap = [], None
        s = sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                           blocksize=BLOCK, device=device, callback=callback)
        s.start()
        return s
    make.clap, make.beat = clap, beat
    return make

def main():
    if TEST:
        make = listen(lambda why: log(f">>> TRIGGER: {why}"))
        stream = make()
        log("TEST MODE - clap / chutki / bolo. Ctrl+C to stop.")
        while True: time.sleep(1)

    from PyQt6.QtCore import QObject, QTimer, pyqtSignal
    from PyQt6.QtGui import QIcon
    from PyQt6.QtNetwork import QLocalServer
    from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
    from core import clap_ipc

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    if clap_ipc.ask("show") is not None:
        return 0                                   # already running

    class Bridge(QObject):
        trigger = pyqtSignal(str)
    bridge = Bridge()
    state = {"stream": None, "paused": False, "running": False, "launched": 0.0,
             "standby": None, "fails": 0}
    make = listen(bridge.trigger.emit)

    def mic(on):
        try:
            if on and state["stream"] is None:
                state["stream"] = make()
            elif not on and state["stream"] is not None:
                s, state["stream"] = state["stream"], None
                s.stop(); s.close()
        except Exception as e:
            log(f"mic error: {e!r}")

    def settings():
        try:
            from memory.config_manager import get_clap_launcher
            return get_clap_launcher()
        except Exception:
            return {}

    def spawn(standby):
        env = dict(os.environ, PYTHONIOENCODING="utf-8",
                   JARVIS_WELCOME="1" if settings().get("greet", True) else "0")
        env.pop("JARVIS_STANDBY", None)
        if standby: env["JARVIS_STANDBY"] = "1"
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        with open(ROOT / "logs" / "jarvis.log", "a", encoding="utf-8") as out:
            return subprocess.Popen(
                [python_exe(), str(ROOT / "main.py")], cwd=str(ROOT), env=env,
                stdin=subprocess.PIPE if standby else subprocess.DEVNULL,
                stdout=out, stderr=subprocess.STDOUT, creationflags=flags)

    def standby_alive():
        return state["standby"] is not None and state["standby"].poll() is None

    def ensure_standby():
        if standby_alive() or state["fails"] >= 3 or not settings().get("preload", True):
            return
        if state["standby"] is not None: state["fails"] += 1     # it died
        state["standby"] = spawn(True)

    def launch(why):
        if state["running"] or time.monotonic() - state["launched"] < 8:
            return
        log(f"opening JARVIS ({why})")
        mic(False)
        warm = standby_alive()
        if warm:
            try:
                state["standby"].stdin.write(b"go\n"); state["standby"].stdin.flush()
            except OSError:
                warm = False
        if not warm: spawn(False)
        state.update(running=True, launched=time.monotonic(), standby=None)

    bridge.trigger.connect(lambda why: None if state["paused"] else launch(why))

    def poll():
        if time.monotonic() - state["launched"] < 8: return
        sb = state["standby"]
        state["running"] = jarvis_running(sb.pid if sb else 0)
        if state["stream"] is not None and time.monotonic() - make.beat[0] > 4:
            log("mic stalled, reopening")
            mic(False)
        mic(not state["running"] and not state["paused"])
        if not state["running"]: ensure_standby()

    timer = QTimer(); timer.timeout.connect(poll); timer.start(3000)

    ico = ROOT / "config" / "jarvis.ico"
    tray = QSystemTrayIcon(QIcon(str(ico)) if ico.exists() else
                           app.style().standardIcon(app.style().StandardPixmap.SP_MediaPlay))
    tray.setToolTip('JARVIS: "Hey Jarvis" / "Wake up Jarvis" / 2 clap / 2 chutki')
    menu = QMenu()
    pause = menu.addAction("Pause"); pause.setCheckable(True)
    pause.toggled.connect(lambda on: (state.update(paused=on), mic(not on and not state["running"])))
    clap = make.clap
    def train(kind):
        if state["stream"] is None: return
        clap.learn, clap.hits = [], []
        tray.showMessage("JARVIS", f"Ab 5 baar {kind} karo, 1-1 second ruk kar")
        def done():
            got, clap.learn = clap.learn, None
            if got and len(got) >= 3: clap.profile.learn(kind, got)
            tray.showMessage("JARVIS", f"{kind}: {'saved' if got and len(got) >= 3 else 'dobara try karo'}")
        QTimer.singleShot(10000, done)

    def sensitivity(level):
        clap.profile.data["sensitivity"] = level
        clap.profile.save()

    menu.addAction("Train taali (5x)").triggered.connect(lambda: train("clap"))
    menu.addAction("Train chutki (5x)").triggered.connect(lambda: train("snap"))
    sub_menu = menu.addMenu("Sensitivity")
    for level in PRESETS:
        sub_menu.addAction(level).triggered.connect(lambda _=False, v=level: sensitivity(v))
    auto = menu.addAction("Start when I log in"); auto.setCheckable(True)
    auto.setChecked(autostart()); auto.toggled.connect(autostart)
    menu.addAction("Quit").triggered.connect(app.quit)
    tray.setContextMenu(menu); tray.show()

    server = QLocalServer()
    QLocalServer.removeServer(clap_ipc.server_name())
    server.listen(clap_ipc.server_name())
    def connection():
        sock = server.nextPendingConnection()
        def answer():
            cmd = bytes(sock.readAll()).decode(errors="replace").strip()
            reply = {"ping": "pong", "show": "ok", "quit": "ok"}.get(cmd, "?")
            if cmd == "status":
                reply = json.dumps({"listening": state["stream"] is not None,
                                    "paused": state["paused"], "jarvis": state["running"],
                                    "pattern": "2", "preloaded": standby_alive()})
            sock.write((reply + "\n").encode()); sock.flush(); sock.disconnectFromServer()
            if cmd == "quit": QTimer.singleShot(200, app.quit)
        sock.readyRead.connect(answer)
    server.newConnection.connect(connection)

    def cleanup():
        if standby_alive(): state["standby"].stdin.close()     # standby exits itself

    app.aboutToQuit.connect(cleanup)
    poll()
    return app.exec()

if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        log(f"crash: {e!r}")
        raise
