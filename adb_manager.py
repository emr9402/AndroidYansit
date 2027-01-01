"""adb ve scrcpy yönetimi (USB odaklı): indirme, cihaz algılama, kilit açma,
fiziksel klavye modu, kaydırma/jest komutları ve güvenli çıkış."""
import io
import os
import re
import shutil
import shlex
import subprocess
import sys
import time
from urllib.parse import quote
import zipfile
from datetime import datetime

import requests

# PyInstaller --onefile'da __file__ geçici klasörde olur; exe'nin yanını kullan
BASE_DIR = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
            else os.path.dirname(os.path.abspath(__file__)))
TOOLS_DIR = os.path.join(BASE_DIR, "tools")
IS_WIN = os.name == "nt"
EXE = ".exe" if IS_WIN else ""
CREATE_NO_WINDOW = 0x08000000 if IS_WIN else 0
SCRCPY_API = "https://api.github.com/repos/Genymobile/scrcpy/releases/latest"
GAME_FLAGS = ["--max-fps=60", "--video-bit-rate=8M", "--turn-screen-off",
              "--stay-awake"]  # + --mouse=uhid --keyboard=uhid (build içinde)
WINDOW_TITLE = "AndroidYansit-Mirror"  # scrcpy penceresini tanımak için


# ---------------------------------------------------------------- araçlar
def _find_tool(name):
    """tools/ içinde (alt klasör dahil) araç ara."""
    for root, _dirs, files in os.walk(TOOLS_DIR):
        if name + EXE in files:
            return os.path.join(root, name + EXE)
    return None


def tools_ready():
    return bool(_find_tool("adb") and _find_tool("scrcpy"))


def download_tools(progress=lambda msg: None):
    """scrcpy Windows x64 paketini (adb dahil) indirip tools/ içine çıkarır."""
    if tools_ready():
        return True
    progress("scrcpy sürümü sorgulanıyor...")
    asset = None
    try:
        rel = requests.get(SCRCPY_API, timeout=15).json()
        asset = next(
            (a for a in rel.get("assets", [])
             if re.match(r"scrcpy-win64-.*\.zip$", a["name"])), None)
    except Exception:
        pass
    if not asset:
        # Yedek: API limiti dolduysa /releases/latest yönlendirmesinden etiketi al
        resp = requests.head(
            "https://github.com/Genymobile/scrcpy/releases/latest",
            allow_redirects=False, timeout=15)
        tag = resp.headers.get("Location", "").rstrip("/").split("/")[-1]
        if not tag.startswith("v"):
            raise RuntimeError("Windows 64-bit scrcpy paketi bulunamadı.")
        name = f"scrcpy-win64-{tag}.zip"
        asset = {"name": name, "browser_download_url":
                 f"https://github.com/Genymobile/scrcpy/releases/download/{tag}/{name}"}
    progress(f"{asset['name']} indiriliyor...")
    buf = io.BytesIO()
    with requests.get(asset["browser_download_url"], stream=True, timeout=30) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        done = 0
        for chunk in r.iter_content(262144):
            buf.write(chunk)
            done += len(chunk)
            if total:
                progress(f"İndiriliyor... %{done * 100 // total}")
    progress("Dosyalar çıkarılıyor...")
    os.makedirs(TOOLS_DIR, exist_ok=True)
    with zipfile.ZipFile(buf) as z:
        z.extractall(TOOLS_DIR)
    entries = os.listdir(TOOLS_DIR)
    if len(entries) == 1 and os.path.isdir(os.path.join(TOOLS_DIR, entries[0])):
        sub = os.path.join(TOOLS_DIR, entries[0])
        for f in os.listdir(sub):
            shutil.move(os.path.join(sub, f), os.path.join(TOOLS_DIR, f))
        os.rmdir(sub)
    progress("Araçlar hazır.")
    return tools_ready()


# ------------------------------------------------------- saf yardımcılar
def validate_pin(pin):
    """PIN yalnızca rakam olmalı (shell'e güvenli geçirmek için)."""
    return bool(pin) and pin.isdigit() and len(pin) <= 16


def parse_typing_state(dumpsys_out):
    """`dumpsys input_method` çıktısından 'şu an yazı yazılıyor mu' tahmini.

    - mInputShown=true  -> sanal klavye açık
    - Fiziksel klavye modunda (show_ime_with_hard_keyboard=0) klavye hiç
      görünmez; bu yüzden odaktaki editörün EditorInfo.inputType değeri
      de kontrol edilir (0x0 = yazı alanı yok).
    """
    if re.search(r"mInputShown=true", dumpsys_out) or \
            re.search(r"isInputViewShown=true", dumpsys_out):
        return True
    for m in re.finditer(
            r"(?:mCurAttribute|mCurEditorInfo|EditorInfo)[^\n]*?inputType=0x([0-9a-fA-F]+)",
            dumpsys_out):
        if int(m.group(1), 16) != 0:
            return True
    # Yeni Android sürümlerinde bilgi alt satırda olabilir
    for m in re.finditer(r"^\s*inputType=0x([0-9a-fA-F]+)", dumpsys_out, re.M):
        if int(m.group(1), 16) != 0:
            return True
    return False


DOWNLOAD_DIR = "/sdcard/Download/"


def media_scan_cmd(filename):
    """Samsung Galeri'de anında görünmesi için MEDIA_SCANNER_SCAN_FILE komutu.
    Uzak kabuk ayrıştırdığı için URI yüzde-kodlanır ve tırnaklanır."""
    uri = "file://" + DOWNLOAD_DIR + quote(filename)
    return ["am", "broadcast", "-a",
            "android.intent.action.MEDIA_SCANNER_SCAN_FILE", "-d",
            shlex.quote(uri)]


def decode_drop_path(raw):
    """windnd'den gelen yolu (bytes ya da str) güvenle str'e çevirir."""
    if isinstance(raw, str):
        return raw
    for enc in ("utf-8", "mbcs", "cp1254", "latin-1"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def parse_wm_size(out):
    """`wm size` çıktısından (w, h) - 'Override size' varsa o öncelikli.
    Değer cihazın DOĞAL yönündedir (telefonda genelde dikey, tablette yatay)."""
    over = re.search(r"Override size:\s*(\d+)x(\d+)", out)
    phys = re.search(r"Physical size:\s*(\d+)x(\d+)", out)
    m = over or phys or re.search(r"(\d+)x(\d+)", out)
    return (int(m.group(1)), int(m.group(2))) if m else None


def parse_rotation(*outputs):
    """Ekran dönüşü 0..3 (1 ve 3 = doğal yönden 90° dönmüş).
    dumpsys input (SurfaceOrientation) ya da dumpsys window çıktısından okur."""
    for out in outputs:
        m = re.search(r"SurfaceOrientation:\s*(\d)", out or "")
        if m:
            return int(m.group(1))
        m = re.search(r"mCurrentRotation=(?:ROTATION_)?(\d+)", out or "")
        if m:
            v = int(m.group(1))
            return v // 90 if v >= 90 else v
    return 0


def effective_size(w, h, rotation):
    """Doğal boyutu anlık yöne göre uyarlar (1/3 dönüşte w<->h)."""
    return (h, w) if rotation in (1, 3) else (w, h)


def swipe_coords(w, h, direction, app_drawer=False, unlock=False):
    """Anlık (yönü uyarlanmış) w, h'ye göre yüzdeli (x1, y1, x2, y2) üretir.

    direction: 'up' | 'down' | 'left' | 'right' (PARMAĞIN gittiği yön).
    unlock=True: kilit ekranı için x=W*0.5, Y: H*0.85 -> H*0.25.
    """
    cx, cy = w // 2, h // 2
    if direction == "up":
        if unlock:
            a, b = 0.85, 0.25
        else:
            a, b = (0.88, 0.30) if app_drawer else (0.75, 0.25)
        return cx, int(h * a), cx, int(h * b)
    if direction == "down":
        return cx, int(h * 0.25), cx, int(h * 0.75)
    if direction == "left":
        return int(w * 0.80), cy, int(w * 0.20), cy
    if direction == "right":
        return int(w * 0.20), cy, int(w * 0.80), cy
    raise ValueError(direction)


def fit_window(dev_w, dev_h, scr_w, scr_h, margin=0.9):
    """Cihaz en-boy oranını koruyarak monitöre sığan pencere boyutu.
    Görev çubuğu/başlık için ekranın %margin'ini kullanır."""
    max_w, max_h = int(scr_w * margin), int(scr_h * margin)
    scale = min(max_w / dev_w, max_h / dev_h, 1.0)
    return max(200, int(dev_w * scale)), max(200, int(dev_h * scale))


def device_label(model, characteristics=""):
    kind = "Tablet" if "tablet" in (characteristics or "").lower() else "Telefon"
    return f"{model} · {kind} (USB)"


# ------------------------------------------------------------- yönetici
class ADBManager:
    def __init__(self):
        self.scrcpy_proc = None
        self.serial = None
        self._ime_changed = False
        self._size_cache = (0, None, None)
        self._names = {}

    @property
    def adb(self):
        return _find_tool("adb") or "adb"

    @property
    def scrcpy(self):
        return _find_tool("scrcpy") or "scrcpy"

    def run_adb(self, *args, serial=None, timeout=30):
        cmd = [self.adb]
        if serial:
            cmd += ["-s", serial]
        cmd += list(args)
        try:
            p = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=timeout, creationflags=CREATE_NO_WINDOW)
            return p.returncode, (p.stdout + p.stderr).strip()
        except FileNotFoundError:
            return 1, "adb bulunamadı."
        except subprocess.TimeoutExpired:
            return 1, "Zaman aşımı."

    # ---- cihazlar (yalnızca USB) ----
    def list_devices(self):
        """[(serial, açıklama, durum)] - sadece USB bağlı cihazlar."""
        code, out = self.run_adb("devices", "-l")
        devs = []
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) < 2 or line.startswith("*"):
                continue
            serial, state = parts[0], parts[1]
            if ":" in serial or serial.startswith("emulator"):
                continue  # Wi-Fi / emülatör hariç
            devs.append((serial, self.device_name(serial, line) if state == "device"
                         else f"{serial} (USB)", state))
        return devs

    def device_name(self, serial, devices_line=""):
        """ro.product.model ile net model adı (telefon/tablet), önbellekli."""
        if serial in self._names:
            return self._names[serial]
        _, model = self.run_adb("shell", "getprop", "ro.product.model",
                                serial=serial, timeout=5)
        model = model.strip().splitlines()[-1] if model.strip() else ""
        if not model or "error" in model.lower():
            m = re.search(r"model:(\S+)", devices_line)
            model = m.group(1).replace("_", " ") if m else "Android"
        _, chars = self.run_adb("shell", "getprop", "ro.build.characteristics",
                                serial=serial, timeout=5)
        name = device_label(model, chars)
        self._names[serial] = name
        return name

    # ---- scrcpy ----
    def build_scrcpy_cmd(self, serial, usb_count=1, extra=None, hw_keyboard=True,
                         uhid_mouse=False, fullscreen=False, max_size=0,
                         window=None, game=False):
        if game:  # Oyun Modu: fare/klavye UHID zorunlu
            hw_keyboard = uhid_mouse = True
            extra = list(extra or []) + GAME_FLAGS
        cmd = [self.scrcpy]
        cmd += ["-d"] if usb_count <= 1 else ["-s", serial]
        cmd += ["--window-title", WINDOW_TITLE,
                "--push-target=/sdcard/Download/"]
        if hw_keyboard:
            cmd.append("--keyboard=uhid")
        if uhid_mouse:
            cmd.append("--mouse=uhid")
        if max_size:
            cmd += ["-m", str(max_size)]
        if fullscreen:
            cmd.append("--fullscreen")
        elif window:
            cmd += ["--window-width", str(window[0]),
                    "--window-height", str(window[1])]
        out = list(cmd)
        for a in extra or []:  # tekrarlayan parametreleri ele
            if a not in out:
                out.append(a)
        return out

    def start_scrcpy(self, serial, usb_count=1, extra=None, hw_keyboard=True,
                     uhid_mouse=False, fullscreen=False, max_size=0,
                     monitor=None, game=False):
        """monitor: (genişlik, yükseklik) px - yatay cihazlarda pencereyi sığdırır."""
        self.stop_scrcpy()
        self.serial = serial
        hw_keyboard = hw_keyboard or game
        if hw_keyboard:
            # Sanal klavye, fiziksel klavye varken açılmasın
            self.run_adb("shell", "settings", "put", "secure",
                         "show_ime_with_hard_keyboard", "0", serial=serial)
            self._ime_changed = True
        window = None
        if monitor and not fullscreen:
            self._size_cache = (0, None, None)
            dw, dh = self.screen_info(serial)
            if dw > dh:  # yatay başlayan tablet/telefon
                window = fit_window(dw, dh, *monitor)
        cmd = self.build_scrcpy_cmd(serial, usb_count, extra, hw_keyboard,
                                    uhid_mouse, fullscreen, max_size, window, game)
        self.scrcpy_proc = subprocess.Popen(
            cmd, creationflags=CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return cmd

    def scrcpy_running(self):
        return bool(self.scrcpy_proc and self.scrcpy_proc.poll() is None)

    def stop_scrcpy(self):
        p = self.scrcpy_proc
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                p.kill()
        self.scrcpy_proc = None
        if self._ime_changed and self.serial:
            # Ayarı eski haline getir
            self.run_adb("shell", "settings", "put", "secure",
                         "show_ime_with_hard_keyboard", "1",
                         serial=self.serial, timeout=8)
        self._ime_changed = False

    def safe_shutdown(self):
        self.stop_scrcpy()

    # ---- kontrol ----
    def keyevent(self, serial, code):
        return self.run_adb("shell", "input", "keyevent", str(code), serial=serial)

    def unlock_with_pin(self, serial, pin):
        """Uyandır -> yukarı kaydır -> PIN yaz -> Enter."""
        if not validate_pin(pin):
            return False, "PIN yalnızca rakamlardan oluşmalı."
        self.run_adb("shell", "input", "keyevent", "224", serial=serial)
        time.sleep(0.6)
        self.swipe(serial, "up", unlock=True, fresh=True)
        time.sleep(0.6)
        self.run_adb("shell", "input", "text", pin, serial=serial)
        time.sleep(0.2)
        self.run_adb("shell", "input", "keyevent", "66", serial=serial)
        return True, "PIN gönderildi."

    def is_typing(self, serial):
        code, out = self.run_adb("shell", "dumpsys", "input_method",
                                 serial=serial, timeout=5)
        return code == 0 and parse_typing_state(out)

    def screen_info(self, serial, fresh=False):
        """(w, h) - ANLIK yöne göre (yatay ise genişlik>yükseklik). 2 sn önbellekli."""
        t, ser, val = self._size_cache
        if not fresh and val and ser == serial and time.time() - t < 2:
            return val
        _, out = self.run_adb("shell", "wm", "size", serial=serial, timeout=5)
        size = parse_wm_size(out) or (1080, 2340)
        _, o2 = self.run_adb("shell", "dumpsys", "input", serial=serial, timeout=5)
        rot = parse_rotation(o2)
        if "SurfaceOrientation" not in o2:
            _, o3 = self.run_adb("shell", "dumpsys", "window", "displays",
                                 serial=serial, timeout=5)
            rot = parse_rotation(o3)
        val = effective_size(size[0], size[1], rot)
        self._size_cache = (time.time(), serial, val)
        return val

    def swipe(self, serial, direction, app_drawer=False, duration=200,
              unlock=False, fresh=False):
        w, h = self.screen_info(serial, fresh=fresh)
        x1, y1, x2, y2 = swipe_coords(w, h, direction, app_drawer, unlock)
        return self.run_adb("shell", "input", "swipe", str(x1), str(y1),
                            str(x2), str(y2), str(duration), serial=serial)

    def send_file(self, serial, path):
        """.apk ise kurar, değilse /sdcard/Download/'a gönderip galeriye tarat.
        (başarılı mı, mesaj) döner."""
        name = os.path.basename(path)
        if not os.path.exists(path):
            return False, f"Dosya bulunamadı: {name}"
        if path.lower().endswith(".apk"):
            code, out = self.install_apk(serial, path)
            return code == 0 and "Success" in out, \
                f"{name}: " + (out.splitlines()[-1] if out else "bitti")
        code, out = self.run_adb("push", path, DOWNLOAD_DIR, serial=serial,
                                 timeout=1800)
        if code != 0:
            return False, f"{name}: gönderilemedi ({out.splitlines()[-1] if out else ''})"
        self.run_adb("shell", *media_scan_cmd(name), serial=serial, timeout=15)
        return True, f"{name}: İndirilenler'e gönderildi."

    def install_apk(self, serial, path):
        return self.run_adb("install", "-r", path, serial=serial, timeout=300)

    def screenshot(self, serial, out_dir=None):
        out_dir = out_dir or os.path.join(os.path.expanduser("~"), "Pictures")
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(
            out_dir, f"android_{datetime.now():%Y%m%d_%H%M%S}.png")
        p = subprocess.run([self.adb, "-s", serial, "exec-out", "screencap", "-p"],
                           capture_output=True, timeout=30,
                           creationflags=CREATE_NO_WINDOW)
        if p.returncode != 0 or not p.stdout:
            return None
        with open(path, "wb") as f:
            f.write(p.stdout)
        return path
