"""AndroidYansit - AMOLED siyah Android ekran yansıtma ve kontrol uygulaması."""
import os
import threading
import webbrowser

import customtkinter as ctk

import adb_manager as am
import updater

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except Exception:
    HAS_DND = False

ctk.set_appearance_mode("dark")

BLACK, CARD, ACCENT, ACCENT_H = "#000000", "#0d0d0d", "#2f6bff", "#4a80ff"
DANGER, DANGER_H, MUTED = "#c62828", "#e53935", "#8a8a8a"

BaseTk = ctk.CTk


class App(BaseTk):
    def __init__(self):
        super().__init__()
        if HAS_DND:
            try:  # tkinterdnd2'yi CTk penceresine yükle
                self.TkdndVersion = TkinterDnD._require(self)
            except Exception:
                pass
        self.title(f"AndroidYansit v{updater.CURRENT_VERSION}")
        self.geometry("560x780")
        self.minsize(520, 700)
        self.configure(fg_color=BLACK)
        self.mgr = am.ADBManager()
        self.devices = []
        self._closing = False
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.bg(self._startup)

    # ---------- UI ----------
    def btn(self, parent, text, cmd, color=CARD, hover="#1a1a1a", **kw):
        kw.setdefault("height", 40)
        return ctk.CTkButton(parent, text=text, command=cmd, fg_color=color,
                             hover_color=hover, corner_radius=10,
                             border_width=1, border_color="#1f1f1f", **kw)

    def card(self, title):
        f = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14,
                         border_width=1, border_color="#1a1a1a")
        f.pack(fill="x", padx=16, pady=6)
        ctk.CTkLabel(f, text=title, text_color=MUTED,
                     font=ctk.CTkFont(size=12, weight="bold")
                     ).pack(anchor="w", padx=14, pady=(10, 4))
        return f

    def _build(self):
        ctk.CTkLabel(self, text="AndroidYansit",
                     font=ctk.CTkFont(size=26, weight="bold")
                     ).pack(pady=(16, 0))

        self.update_bar = ctk.CTkFrame(self, fg_color="#14301a", corner_radius=10)
        self.update_lbl = ctk.CTkLabel(self.update_bar, text="Güncelleme Mevcut")
        self.update_lbl.pack(side="left", padx=12, pady=6)
        self.update_btn = ctk.CTkButton(self.update_bar, text="İndir", width=70,
                                        fg_color="#2e7d32", hover_color="#388e3c")
        self.update_btn.pack(side="right", padx=8, pady=6)

        c = self.card("CİHAZLAR")
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(0, 12))
        self.dev_menu = ctk.CTkOptionMenu(
            row, values=["Cihaz yok"], fg_color="#111", button_color="#1c1c1c",
            button_hover_color="#262626", dropdown_fg_color="#111", height=38)
        self.dev_menu.pack(side="left", fill="x", expand=True)
        self.btn(row, "Yenile", lambda: self.bg(self.refresh), width=80
                 ).pack(side="left", padx=(8, 0))

        c = self.card("YANSIT")
        self.btn(c, "Normal Yansıt", lambda: self.bg(self.mirror, []),
                 ACCENT, ACCENT_H).pack(fill="x", padx=14, pady=3)
        self.btn(c, "Telefon Ekranı Kapalı Yansıt",
                 lambda: self.bg(self.mirror, ["--turn-screen-off", "--stay-awake"])
                 ).pack(fill="x", padx=14, pady=3)
        self.btn(c, "Kablosuz (Wi-Fi) Geçiş Yap", lambda: self.bg(self.wifi)
                 ).pack(fill="x", padx=14, pady=(3, 12))

        c = self.card("KONTROL")
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=14, pady=3)
        for t, code in (("Ekranı Uyandır", 224), ("Kilitle / Uyut", 223)):
            self.btn(r, t, lambda k=code: self.bg(self.key, k)
                     ).pack(side="left", expand=True, fill="x", padx=2)
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=14, pady=(3, 12))
        for t, code in (("◀ Geri", 4), ("● Ana Ekran", 3), ("▣ Son Uyg.", 187)):
            self.btn(r, t, lambda k=code: self.bg(self.key, k)
                     ).pack(side="left", expand=True, fill="x", padx=2)

        c = self.card("GELİŞTİRİCİ")
        self.drop = ctk.CTkLabel(
            c, text="APK dosyasını buraya sürükleyip bırakın" if HAS_DND
            else "APK sürükle-bırak için tkinterdnd2 gerekli",
            height=70, fg_color="#080808", corner_radius=10, text_color=MUTED)
        self.drop.pack(fill="x", padx=14, pady=3)
        if HAS_DND:
            try:
                self.drop.drop_target_register(DND_FILES)
                self.drop.dnd_bind("<<Drop>>", self.on_drop)
            except Exception:
                pass
        self.btn(c, "Ekran Görüntüsü Al", lambda: self.bg(self.shot)
                 ).pack(fill="x", padx=14, pady=(3, 12))

        self.btn(self, "GÜVENLİ ÇIKIŞ", lambda: self.bg(self.safe_exit),
                 DANGER, DANGER_H, height=48,
                 font=ctk.CTkFont(size=15, weight="bold")
                 ).pack(fill="x", padx=16, pady=(10, 4))
        self.status = ctk.CTkLabel(self, text="Hazır", text_color=MUTED,
                                   wraplength=500)
        self.status.pack(pady=6)

    # ---------- yardımcılar ----------
    def bg(self, fn, *a):
        threading.Thread(target=fn, args=a, daemon=True).start()

    def ui(self, fn, *a):
        if not self._closing:
            try:
                self.after(0, fn, *a)
            except Exception:
                pass

    def say(self, msg):
        self.ui(lambda: self.status.configure(text=msg))

    def serial(self):
        v = self.dev_menu.get()
        for s, label, st in self.devices:
            if v.startswith(label) and v.endswith(f"[{s}]"):
                return s
        self.say("Önce bir cihaz seçin / bağlayın.")
        return None

    # ---------- işlemler ----------
    def _startup(self):
        if not am.tools_ready():
            try:
                am.download_tools(self.say)
            except Exception as e:
                self.say(f"Araç indirme hatası: {e}")
        self.refresh()
        self.bg(self._poll)
        info = updater.check_for_update()
        if info:
            self.ui(self.show_update, info)

    def _poll(self):
        import time
        while not self._closing:
            time.sleep(5)
            try:
                self.refresh(quiet=True)
            except Exception:
                pass

    def show_update(self, info):
        self.update_lbl.configure(text=f"Güncelleme Mevcut: {info['version']}")
        self.update_btn.configure(command=lambda: webbrowser.open(info["url"]))
        self.update_bar.pack(fill="x", padx=16, pady=(6, 0), after=self.winfo_children()[0])

    def refresh(self, quiet=False):
        devs = self.mgr.list_devices()
        self.devices = devs
        vals = [f"{l} [{s}]" if st == "device" else f"{l} [{s}] ({st})"
                for s, l, st in devs]
        # seçim için yalnızca hazır cihazlar
        self.devices = [d for d in devs if d[2] == "device"]
        vals = [f"{l} [{s}]" for s, l, st in self.devices] or ["Cihaz yok"]
        cur = self.dev_menu.get()
        def apply():
            self.dev_menu.configure(values=vals)
            if cur not in vals:
                self.dev_menu.set(vals[0])
        self.ui(apply)
        if not quiet:
            self.say(f"{len(self.devices)} cihaz bulundu." if self.devices
                     else "Cihaz bulunamadı. USB hata ayıklamayı açın.")

    def mirror(self, extra):
        s = self.serial()
        if s:
            self.mgr.start_scrcpy(s, extra)
            self.say("Yansıtma başlatıldı.")

    def wifi(self):
        s = self.serial()
        if not s:
            return
        self.say("Kablosuz bağlantı kuruluyor...")
        ok, out = self.mgr.switch_to_wifi(s)
        self.say(("Wi-Fi bağlandı: " if ok else "Hata: ") + out)
        self.refresh(quiet=True)

    def key(self, code):
        s = self.serial()
        if s:
            self.mgr.keyevent(s, code)

    def on_drop(self, event):
        paths = self.tk.splitlist(event.data)
        for p in paths:
            if p.lower().endswith(".apk"):
                self.bg(self.install, p)

    def install(self, path):
        s = self.serial()
        if s:
            self.say(f"Kuruluyor: {os.path.basename(path)}")
            _, out = self.mgr.install_apk(s, path)
            self.say(out.splitlines()[-1] if out else "Bitti")

    def shot(self):
        s = self.serial()
        if s:
            p = self.mgr.screenshot(s)
            self.say(f"Kaydedildi: {p}" if p else "Ekran görüntüsü alınamadı.")

    def safe_exit(self):
        self.say("Güvenli çıkış yapılıyor...")
        self.mgr.safe_shutdown()
        self.say("Bağlantılar kapatıldı.")

    def on_close(self):
        self._closing = True
        try:
            self.mgr.safe_shutdown()
        finally:
            self.destroy()


if __name__ == "__main__":
    App().mainloop()
