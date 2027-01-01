"""adb ve scrcpy yönetimi: otomatik indirme, cihaz algılama, güvenli çıkış."""
import io
import os
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime

import requests

BASE_DIR = (
    os.path.dirname(os.path.abspath(sys.executable))
    if getattr(sys, "frozen", False)
    else os.path.dirname(os.path.abspath(__file__))
)
TOOLS_DIR = os.path.join(BASE_DIR, "tools")
IS_WIN = os.name == "nt"
EXE = ".exe" if IS_WIN else ""
CREATE_NO_WINDOW = 0x08000000 if IS_WIN else 0
SCRCPY_API = "https://api.github.com/repos/Genymobile/scrcpy/releases/latest"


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
    # tek üst klasör varsa içeriği tools/ köküne taşı
    entries = os.listdir(TOOLS_DIR)
    if len(entries) == 1 and os.path.isdir(os.path.join(TOOLS_DIR, entries[0])):
        sub = os.path.join(TOOLS_DIR, entries[0])
        for f in os.listdir(sub):
            shutil.move(os.path.join(sub, f), os.path.join(TOOLS_DIR, f))
        os.rmdir(sub)
    progress("Araçlar hazır.")
    return tools_ready()


class ADBManager:
    def __init__(self):
        self.scrcpy_proc = None
        self.wireless_active = False
        self.wireless_addr = None

    # ---- yardımcılar ----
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

    # ---- cihazlar ----
    def list_devices(self):
        """[(serial, açıklama, durum)] döner."""
        code, out = self.run_adb("devices", "-l")
        devs = []
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) < 2 or line.startswith("*"):
                continue
            serial, state = parts[0], parts[1]
            m = re.search(r"model:(\S+)", line)
            model = m.group(1) if m else "Android"
            kind = "Wi-Fi" if ":" in serial else "USB"
            devs.append((serial, f"{model} ({kind})", state))
        return devs

    def get_device_ip(self, serial):
        code, out = self.run_adb("shell", "ip", "route", serial=serial)
        m = re.search(r"wlan0.*?src (\d+\.\d+\.\d+\.\d+)", out)
        if m:
            return m.group(1)
        code, out = self.run_adb("shell", "ip", "-f", "inet", "addr", "show",
                                 "wlan0", serial=serial)
        m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", out)
        return m.group(1) if m else None

    # ---- scrcpy ----
    def start_scrcpy(self, serial, extra=None):
        self.stop_scrcpy()
        cmd = [self.scrcpy, "-s", serial] + (extra or [])
        self.scrcpy_proc = subprocess.Popen(
            cmd, creationflags=CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop_scrcpy(self):
        p = self.scrcpy_proc
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                p.kill()
        self.scrcpy_proc = None

    # ---- kablosuz ----
    def switch_to_wifi(self, serial):
        ip = self.get_device_ip(serial)
        if not ip:
            return False, "Cihazın Wi-Fi IP adresi bulunamadı."
        self.run_adb("tcpip", "5555", serial=serial)
        import time
        time.sleep(2)
        code, out = self.run_adb("connect", f"{ip}:5555")
        ok = "connected" in out.lower() and "cannot" not in out.lower()
        if ok:
            self.wireless_active = True
            self.wireless_addr = f"{ip}:5555"
        return ok, out

    def safe_shutdown(self):
        """scrcpy'yi kapat, 5555 portunu kapat, adb disconnect."""
        self.stop_scrcpy()
        if self.wireless_active:
            target = self.wireless_addr
            self.run_adb("usb", serial=target, timeout=8)
            self.run_adb("disconnect", target or "", timeout=8)
        self.run_adb("disconnect", timeout=8)
        self.wireless_active = False
        self.wireless_addr = None

    # ---- kontrol ----
    def keyevent(self, serial, code):
        return self.run_adb("shell", "input", "keyevent", str(code), serial=serial)

    def install_apk(self, serial, path):
        return self.run_adb("install", "-r", path, serial=serial, timeout=300)

    def screenshot(self, serial, out_dir=None):
        out_dir = out_dir or os.path.join(os.path.expanduser("~"), "Pictures")
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(
            out_dir, f"android_{datetime.now():%Y%m%d_%H%M%S}.png")
        cmd = [self.adb, "-s", serial, "exec-out", "screencap", "-p"]
        p = subprocess.run(cmd, capture_output=True, timeout=30,
                           creationflags=CREATE_NO_WINDOW)
        if p.returncode != 0 or not p.stdout:
            return None
        with open(path, "wb") as f:
            f.write(p.stdout)
        return path
