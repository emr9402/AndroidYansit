"""GitHub Releases üzerinden sürüm kontrolü ve tek tıkla kendini güncelleme."""
import json
import os
import re
import subprocess
import sys
import tempfile

import requests

# ---- Yapılandırma (ileride kolayca değiştirilebilir) ----
GITHUB_REPO = "emr9402/AndroidYansit"
ASSET_NAME = "AndroidYansit.exe"
APP_VERSION = "1.0.1"  # Tek sürüm sabiti (build.yml de buradan okur)

API = "https://api.github.com"
CONFIG_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"),
                          "AndroidYansit")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")


# ---- Ayarlar (opsiyonel GitHub token) ----
def load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_config(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f)


def get_token():
    return load_config().get("github_token", "").strip()


def set_token(token):
    cfg = load_config()
    cfg["github_token"] = (token or "").strip()
    save_config(cfg)


# ---- Sürüm kontrolü ----
def _parse(v):
    parts = []
    for p in v.strip().lstrip("vV").split("."):
        digits = "".join(c for c in p if c.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def is_newer(tag, current=APP_VERSION):
    return bool(tag) and _parse(tag) > _parse(current)


def _headers(token, accept="application/vnd.github+json"):
    h = {"Accept": accept, "User-Agent": "AndroidYansit-Updater"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def pick_asset(release, name=ASSET_NAME):
    for a in release.get("assets", []):
        if a.get("name", "").lower() == name.lower():
            return a
    return None


def check_for_update(repo=GITHUB_REPO, current=APP_VERSION, token=None):
    """Yeni sürüm varsa {'version','url','notes','asset'} döner, yoksa None."""
    token = get_token() if token is None else token
    try:
        r = requests.get(f"{API}/repos/{repo}/releases/latest",
                         headers=_headers(token), timeout=8)
        if r.status_code != 200:
            return None
        data = r.json()
        tag = data.get("tag_name", "")
        asset = pick_asset(data)
        if is_newer(tag, current) and asset:
            return {"version": tag, "url": data.get("html_url", ""),
                    "notes": data.get("body", ""), "asset": asset}
    except Exception:
        pass
    return None


# ---- İndirme ve uygulama ----
def download_update(info, token=None, progress=lambda pct: None):
    """Yeni exe'yi geçici klasöre indirir, yolunu döndürür."""
    token = get_token() if token is None else token
    asset = info["asset"]
    # Private repolarda API URL'si + octet-stream gerekir; public'te de çalışır.
    url = asset["url"] if token else asset["browser_download_url"]
    accept = "application/octet-stream"
    dest_dir = tempfile.mkdtemp(prefix="androidyansit_update_")
    dest = os.path.join(dest_dir, ASSET_NAME)
    with requests.get(url, headers=_headers(token, accept), stream=True,
                      timeout=30, allow_redirects=True) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0)) or asset.get("size", 0)
        done = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_content(262144):
                f.write(chunk)
                done += len(chunk)
                if total:
                    progress(min(100, done * 100 // total))
    if os.path.getsize(dest) < 1024 * 100:
        raise RuntimeError("İndirilen dosya geçersiz görünüyor.")
    return dest


def is_frozen():
    return bool(getattr(sys, "frozen", False))


def build_update_script(new_exe, target_exe, bat_path=None):
    """Eski exe kapanınca üzerine yazıp yeniden başlatan .bat oluşturur."""
    bat_path = bat_path or os.path.join(tempfile.gettempdir(),
                                        "androidyansit_update.bat")
    script = f'''@echo off
chcp 65001 >nul
set /a tries=0
timeout /t 2 /nobreak >nul
:retry
copy /y "{new_exe}" "{target_exe}" >nul 2>&1
if not errorlevel 1 goto ok
set /a tries+=1
if %tries% GEQ 30 goto fail
timeout /t 1 /nobreak >nul
goto retry
:ok
start "" "{target_exe}"
del /f /q "{new_exe}" >nul 2>&1
(goto) 2>nul & del /f /q "%~f0"
:fail
exit /b 1
'''
    with open(bat_path, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(script)
    return bat_path


def apply_update(new_exe):
    """.bat'i başlatır. True dönerse uygulama hemen kapanmalıdır."""
    if not is_frozen():
        return False  # Kaynaktan çalışırken exe yok; sadece indirme sayfası açılır
    bat = build_update_script(new_exe, sys.executable)
    flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED | NEW_GROUP | NO_WINDOW
    subprocess.Popen(["cmd", "/c", bat], creationflags=flags, close_fds=True)
    return True
