"""AndroidYansit - AMOLED siyah Android ekran yansıtma ve kontrol uygulaması."""
import os
import threading
import webbrowser
from tkinter import filedialog

import customtkinter as ctk

import adb_manager as am
import gestures
import updater

try:
    import windnd  # Windows'ta sürükle-bırak
    HAS_DND = True
except Exception:
    HAS_DND = False

ctk.set_appearance_mode("dark")

BLACK, CARD, ACCENT, ACCENT_H = "#000000", "#0d0d0d", "#2f6bff", "#4a80ff"
DANGER, DANGER_H, MUTED = "#c62828", "#e53935", "#8a8a8a"
GREEN = "#43a047"

BaseTk = ctk.CTk


class App(BaseTk):
    def __init__(self):
        super().__init__()
        self.title(f"AndroidYansit v{updater.APP_VERSION}")
        self.geometry("600x880")
        self.minsize(560, 620)
        self.configure(fg_color=BLACK)
        self.mgr = am.ADBManager()
        self.devices = []
        self._dev_snapshot = None
        self._closing = False
        self.bridge_vars = []
        self.opt = {"full": False, "kb": True, "uhid_mouse": False,
                    "smart_q": True, "swipe_mode": False, "max_size": 0,
                    "game": False}
        self.pin_value = ""
        self._build()
        for v in (self.var_game, self.var_full, self.var_kb, self.var_uhid_mouse,
                  self.var_q, self.var_swipe):
            v.trace_add("write", self._sync_opts)
        self.pin.bind("<KeyRelease>", self._sync_opts)
        self._sync_opts()
        self.monitor = (self.winfo_screenwidth(), self.winfo_screenheight())
        self.hooks = gestures.InputHooks(self.mgr, lambda: self.opt, self.say)
        self.hooks.start()
        self._transfer_lock = threading.Lock()
        self.after(500, self._hook_drop)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.bg(self._startup)

    # ---------- UI ----------
    def btn(self, parent, text, cmd, color=CARD, hover="#1a1a1a", **kw):
        kw.setdefault("height", 40)
        return ctk.CTkButton(parent, text=text, command=cmd, fg_color=color,
                             hover_color=hover, corner_radius=10,
                             border_width=1, border_color="#1f1f1f", **kw)

    def card(self, title, parent=None):
        f = ctk.CTkFrame(parent or self.body, fg_color=CARD, corner_radius=14,
                         border_width=1, border_color="#1a1a1a")
        f.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(f, text=title, text_color=MUTED,
                     font=ctk.CTkFont(size=12, weight="bold")
                     ).pack(anchor="w", padx=14, pady=(10, 4))
        return f

    def _build(self):
        ctk.CTkLabel(self, text="AndroidYansit",
                     font=ctk.CTkFont(size=26, weight="bold")
                     ).pack(pady=(16, 0))

        self.update_bar = ctk.CTkFrame(self, fg_color="#1b5e20", corner_radius=10)
        self.update_lbl = ctk.CTkLabel(self.update_bar, text="Güncelleme Mevcut")
        self.update_lbl.pack(side="left", padx=12, pady=6)
        self.update_btn = ctk.CTkButton(self.update_bar, text="Güncelle", width=90,
                                        fg_color="#43a047", hover_color="#66bb6a")
        self.update_btn.pack(side="right", padx=8, pady=6)

        # alt sabit çubuk
        self.status = ctk.CTkLabel(self, text="Hazır", text_color=MUTED,
                                   wraplength=520)
        self.status.pack(side="bottom", pady=6)
        self.btn(self, "GÜVENLİ ÇIKIŞ", lambda: self.bg(self.safe_exit),
                 DANGER, DANGER_H, height=48,
                 font=ctk.CTkFont(size=15, weight="bold")
                 ).pack(side="bottom", fill="x", padx=16, pady=(10, 4))

        # sekmeli gövde
        self.tabs = ctk.CTkTabview(
            self, fg_color=BLACK,
            segmented_button_fg_color="#111",
            segmented_button_selected_color=ACCENT,
            segmented_button_selected_hover_color=ACCENT_H,
            segmented_button_unselected_color="#141414",
            segmented_button_unselected_hover_color="#1f1f1f",
        )
        self.tabs.pack(fill="both", expand=True, padx=6, pady=(4, 0))
        tab_mirror = self.tabs.add("Yansıtma")
        tab_bridge = self.tabs.add("Cihazdan Cihaza")

        self.body = ctk.CTkScrollableFrame(tab_mirror, fg_color=BLACK)
        self.body.pack(fill="both", expand=True)
        self.bridge_body = ctk.CTkScrollableFrame(tab_bridge, fg_color=BLACK)
        self.bridge_body.pack(fill="both", expand=True)

        self._build_mirror_tab()
        self._build_bridge_tab()

    def _build_mirror_tab(self):
        c = self.card("CİHAZLAR")
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(0, 6))
        self.dev_menu = ctk.CTkOptionMenu(
            row, values=["Cihaz yok"], fg_color="#111", button_color="#1c1c1c",
            button_hover_color="#262626", dropdown_fg_color="#111", height=38)
        self.dev_menu.pack(side="left", fill="x", expand=True)
        self.btn(row, "Yenile", lambda: self.bg(self.refresh), width=80
                 ).pack(side="left", padx=(8, 0))
        self.dev_list_frame = ctk.CTkFrame(c, fg_color="transparent")
        self.dev_list_frame.pack(fill="x", padx=14, pady=(0, 10))

        c = self.card("YANSIT (USB)")
        self.btn(c, "Normal Yansıt", lambda: self.bg(self.mirror, []),
                 ACCENT, ACCENT_H).pack(fill="x", padx=14, pady=3)
        self.btn(c, "Telefon Ekranı Kapalı Yansıt",
                 lambda: self.bg(self.mirror, ["--turn-screen-off", "--stay-awake"])
                 ).pack(fill="x", padx=14, pady=3)
        self.var_game = ctk.BooleanVar(value=False)
        self.var_full = ctk.BooleanVar(value=False)
        self.var_kb = ctk.BooleanVar(value=True)
        self.var_uhid_mouse = ctk.BooleanVar(value=False)
        self.var_q = ctk.BooleanVar(value=True)
        self.var_swipe = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(c, text="Oyun Modu (Fare Kilidi + Düşük Gecikme)",
                      variable=self.var_game, progress_color="#e53935"
                      ).pack(anchor="w", padx=16, pady=(6, 0))
        ctk.CTkLabel(c, text="Fare kilidini açmak için Sol Alt tuşuna basın. "
                     "Oyun Modu açıkken Q tuşu normal tuş olarak oyuna gider.",
                     text_color=MUTED, wraplength=470, justify="left"
                     ).pack(anchor="w", padx=16, pady=(0, 6))
        for text, var in (
                ("Tam Ekran Başlat (--fullscreen)", self.var_full),
                ("Fiziksel klavye modu (sanal klavye açılmasın)", self.var_kb),
                ("Fareyi de UHID yap (--mouse=uhid)", self.var_uhid_mouse),
                ("Akıllı Q: yazmıyorken Q = Ana ekran", self.var_q),
                ("Touchpad 2 parmak kaydırma -> dokunmatik swipe", self.var_swipe)):
            ctk.CTkSwitch(c, text=text, variable=var, progress_color=ACCENT
                          ).pack(anchor="w", padx=16, pady=3)
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=16, pady=(6, 2))
        ctk.CTkLabel(r, text="Maksimum Çözünürlük (tablet için)", text_color=MUTED
                     ).pack(side="left")
        self.res_menu = ctk.CTkOptionMenu(
            r, values=["Orijinal", "1920p", "1280p"], width=110, fg_color="#111",
            button_color="#1c1c1c", button_hover_color="#262626",
            dropdown_fg_color="#111", command=self._sync_opts)
        self.res_menu.pack(side="right")
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=14, pady=(6, 4))
        self.btn(r, "Tam Ekran Aç/Kapat (Alt+F)", self.toggle_full
                 ).pack(side="left", expand=True, fill="x", padx=2)
        self.btn(r, "Uygulama Çekmecesi", lambda: self.bg(self.drawer)
                 ).pack(side="left", expand=True, fill="x", padx=2)
        ctk.CTkLabel(c, text="Kısayollar (yansıtma penceresi odaktayken):\n"
                     "Alt+F tam ekran · Ctrl+Alt+H ana ekran · Ctrl+Alt+A uygulama "
                     "çekmecesi\n3 parmak yukarı: Windows Ayarları > Touchpad > "
                     "3 parmak > Özel > Yukarı = Ctrl+Alt+H",
                     text_color=MUTED, justify="left", wraplength=470
                     ).pack(anchor="w", padx=16, pady=(2, 12))

        c = self.card("KİLİT AÇ (PIN GÖNDER)")
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=14, pady=(0, 6))
        self.pin = ctk.CTkEntry(r, placeholder_text="PIN", show="•", height=40,
                                fg_color="#111", border_color="#1f1f1f")
        self.pin.pack(side="left", fill="x", expand=True)
        self.pin.bind("<Return>", lambda e: self.bg(self.unlock))
        self.btn(r, "Kilidi Aç", lambda: self.bg(self.unlock), ACCENT, ACCENT_H,
                 width=110).pack(side="left", padx=(8, 0))
        ctk.CTkLabel(c, text="Samsung kilit ekranı yansıtmada siyah görünse de PIN "
                     "adb ile gönderilir. PIN kaydedilmez.", text_color=MUTED,
                     wraplength=470, justify="left"
                     ).pack(anchor="w", padx=16, pady=(0, 10))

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

        c = self.card("DOSYA / APK")
        self.send_target = ctk.CTkSegmentedButton(
            c, values=["Sadece Seçili Cihaza", "Bağlı Tüm Cihazlara"],
            fg_color="#111", selected_color=ACCENT,
            selected_hover_color=ACCENT_H, unselected_color="#141414",
            unselected_hover_color="#1f1f1f")
        self.send_target.set("Sadece Seçili Cihaza")
        self.send_target.pack(fill="x", padx=14, pady=(0, 6))
        self.drop = ctk.CTkLabel(
            c, text="⬇  Dosya / APK Sürükle veya Seç\n"
            "(.apk kurulur, diğerleri İndirilenler'e gönderilir)" if HAS_DND
            else "Sürükle-bırak için 'windnd' gerekli (Windows).\n"
            "Yine de 'Dosya Gönder' ile seçebilirsiniz.",
            height=90, fg_color="#080808", corner_radius=12, text_color="#b0b0b0",
            border_width=2, border_color=ACCENT, justify="center")
        self.drop.pack(fill="x", padx=14, pady=3)
        self.drop.bind("<Button-1>", lambda e: self.pick_files())
        self.btn(c, "Dosya Gönder", self.pick_files, ACCENT, ACCENT_H
                 ).pack(fill="x", padx=14, pady=3)
        self.btn(c, "Ekran Görüntüsü Al", lambda: self.bg(self.shot)
                 ).pack(fill="x", padx=14, pady=(3, 12))

        c = self.card("AYARLAR")
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=14, pady=(0, 4))
        self.token_entry = ctk.CTkEntry(
            r, placeholder_text="GitHub Token (opsiyonel, private repo için)",
            show="•", height=38, fg_color="#111", border_color="#1f1f1f")
        self.token_entry.pack(side="left", fill="x", expand=True)
        tok = updater.get_token()
        if tok:
            self.token_entry.insert(0, tok)
        self.btn(r, "Kaydet", self.save_token, width=80
                 ).pack(side="left", padx=(8, 0))
        ctk.CTkLabel(c, text=f"Sürüm {updater.APP_VERSION} · repo {updater.GITHUB_REPO}",
                     text_color=MUTED).pack(anchor="w", padx=16, pady=(0, 10))

    def _build_bridge_tab(self):
        c = self.card("CİHAZDAN CİHAZA AKTAR (PC KÖPRÜ MODU)", parent=self.bridge_body)
        ctk.CTkLabel(c, text="Kaynak Cihaz", text_color=MUTED
                     ).pack(anchor="w", padx=14, pady=(2, 2))
        self.src_menu = ctk.CTkOptionMenu(
            c, values=["Cihaz yok"], fg_color="#111", button_color="#1c1c1c",
            button_hover_color="#262626", dropdown_fg_color="#111", height=38)
        self.src_menu.pack(fill="x", padx=14, pady=(0, 6))

        ctk.CTkLabel(c, text="Hedef Cihaz", text_color=MUTED
                     ).pack(anchor="w", padx=14, pady=(2, 2))
        self.dst_menu = ctk.CTkOptionMenu(
            c, values=["Cihaz yok"], fg_color="#111", button_color="#1c1c1c",
            button_hover_color="#262626", dropdown_fg_color="#111", height=38)
        self.dst_menu.pack(fill="x", padx=14, pady=(0, 12))

        c = self.card("KAYNAK KLASÖR VE DOSYALAR", parent=self.bridge_body)
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=14, pady=(0, 6))
        self.bridge_dir = ctk.CTkComboBox(
            r, values=["/sdcard/Download/", "/sdcard/DCIM/Camera/"],
            fg_color="#111", button_color="#1c1c1c",
            button_hover_color="#262626", dropdown_fg_color="#111", height=38)
        self.bridge_dir.set("/sdcard/Download/")
        self.bridge_dir.pack(side="left", fill="x", expand=True)
        self.btn(r, "Listele", lambda: self.bg(self.list_bridge_files), width=90
                 ).pack(side="left", padx=(8, 0))

        r2 = ctk.CTkFrame(c, fg_color="transparent")
        r2.pack(fill="x", padx=14, pady=(0, 4))
        self.btn(r2, "Tümünü Seç", lambda: self._set_all_bridge(True), height=32
                 ).pack(side="left", expand=True, fill="x", padx=(0, 3))
        self.btn(r2, "Temizle", lambda: self._set_all_bridge(False), height=32
                 ).pack(side="left", expand=True, fill="x", padx=(3, 0))

        self.bridge_files_frame = ctk.CTkScrollableFrame(
            c, fg_color="#080808", height=220, corner_radius=10)
        self.bridge_files_frame.pack(fill="x", padx=14, pady=(2, 12))
        ctk.CTkLabel(self.bridge_files_frame,
                     text="Dosyaları görmek için 'Listele'ye basın.",
                     text_color=MUTED).pack(anchor="w", padx=8, pady=8)

        c = self.card("AKTARIM", parent=self.bridge_body)
        self.var_bridge_apk = ctk.BooleanVar(value=True)
        ctk.CTkSwitch(c, text="APK dosyalarını hedef cihaza doğrudan kur (install -r)",
                      variable=self.var_bridge_apk, progress_color=ACCENT
                      ).pack(anchor="w", padx=16, pady=(2, 8))
        self.btn(c, "Hedef Cihaza Aktar", lambda: self.bg(self.run_bridge),
                 ACCENT, ACCENT_H, height=44
                 ).pack(fill="x", padx=14, pady=(0, 8))
        self.bridge_status = ctk.CTkLabel(
            c, text="Aktarım bitince PC'deki geçici dosyalar otomatik silinir.",
            text_color=MUTED, wraplength=470, justify="left")
        self.bridge_status.pack(anchor="w", padx=16, pady=(0, 12))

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

    def bridge_say(self, msg):
        self.ui(lambda: self.bridge_status.configure(text=msg))
        self.say(msg)

    def _serial_from_value(self, v):
        for s, label, st in self.devices:
            if v.startswith(label) and v.endswith(f"[{s}]"):
                return s
        return None

    def serial(self):
        s = self._serial_from_value(self.dev_menu.get())
        if not s:
            self.say("Önce bir cihaz seçin / bağlayın.")
        return s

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
        self.update_lbl.configure(
            text=f"Yeni Sürüm Mevcut — {info['version']}",
            font=ctk.CTkFont(weight="bold"))
        self.update_btn.configure(
            command=lambda: self.bg(self.do_update, info))
        self.update_bar.pack(fill="x", padx=16, pady=(6, 0), after=self.winfo_children()[0])

    def _render_device_rows(self, snapshot):
        if snapshot == self._dev_snapshot:
            return
        self._dev_snapshot = snapshot
        for w in self.dev_list_frame.winfo_children():
            w.destroy()
        if not snapshot:
            ctk.CTkLabel(self.dev_list_frame, text="Bağlı USB cihaz yok.",
                         text_color=MUTED).pack(anchor="w", padx=4, pady=2)
            return
        for serial, label, running in snapshot:
            row = ctk.CTkFrame(self.dev_list_frame, fg_color="#111",
                               corner_radius=10)
            row.pack(fill="x", pady=2)
            state_txt = "● Yansıtılıyor" if running else "○ Hazır"
            state_col = GREEN if running else MUTED
            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, padx=10, pady=6)
            ctk.CTkLabel(info, text=f"{label} [{serial}]", anchor="w",
                         font=ctk.CTkFont(size=12, weight="bold")
                         ).pack(anchor="w")
            ctk.CTkLabel(info, text=state_txt, text_color=state_col, anchor="w",
                         font=ctk.CTkFont(size=11)).pack(anchor="w")
            stop_btn = self.btn(
                row, "Durdur", lambda s=serial: self.bg(self.stop_device, s),
                DANGER if running else "#1a1a1a",
                DANGER_H if running else "#1a1a1a",
                width=74, height=32)
            if not running:
                stop_btn.configure(state="disabled", text_color=MUTED)
            stop_btn.pack(side="right", padx=8, pady=6)

    def refresh(self, quiet=False):
        devs = self.mgr.list_devices()
        # seçim için yalnızca hazır cihazlar
        ready = [d for d in devs if d[2] == "device"]
        self.devices = ready
        vals = [f"{l} [{s}]" for s, l, st in ready] or ["Cihaz yok"]
        snapshot = tuple(
            (s, l, self.mgr.scrcpy_running(s)) for s, l, st in ready
        )

        def apply():
            cur = self.dev_menu.get()
            self.dev_menu.configure(values=vals)
            if cur not in vals:
                self.dev_menu.set(vals[0])
            cur_src = self.src_menu.get()
            cur_dst = self.dst_menu.get()
            self.src_menu.configure(values=vals)
            self.dst_menu.configure(values=vals)
            if cur_src not in vals:
                self.src_menu.set(vals[0])
            if cur_dst not in vals:
                self.dst_menu.set(vals[1] if len(vals) > 1 else vals[0])
            self._render_device_rows(snapshot)

        self.ui(apply)
        if not quiet:
            self.say(f"{len(ready)} cihaz bulundu." if ready
                     else "Cihaz bulunamadı. USB hata ayıklamayı açın.")

    def mirror(self, extra):
        s = self.serial()
        if not s:
            return
        o = self.opt
        self.mgr.start_scrcpy(
            s, extra, hw_keyboard=o["kb"],
            uhid_mouse=o["uhid_mouse"], fullscreen=o["full"],
            max_size=o["max_size"], monitor=self.monitor, game=o["game"])
        self.say(f"Yansıtma başlatıldı: {self.mgr.device_model(s)}")
        self.refresh(quiet=True)

    def stop_device(self, serial):
        self.mgr.stop_scrcpy(serial)
        self.say(f"Durduruldu: {self.mgr.device_model(serial)}")
        self.refresh(quiet=True)

    def unlock(self):
        s = self.serial()
        if not s:
            return
        pin = self.pin_value
        self.say("PIN gönderiliyor...")
        ok, msg = self.mgr.unlock_with_pin(s, pin)
        self.say(msg)

    def toggle_full(self):
        s = self.serial()
        if not s:
            return
        title = self.mgr.window_titles.get(s) or self.mgr.window_title(s)
        if not gestures.toggle_fullscreen(title):
            self.say("Yansıtma penceresi bulunamadı (önce yansıtmayı başlatın).")

    def drawer(self):
        s = self.serial()
        if s:
            self.mgr.swipe(s, "up", app_drawer=True)

    def _sync_opts(self, *_):
        self.opt = {"full": self.var_full.get(), "kb": self.var_kb.get(),
                    "uhid_mouse": self.var_uhid_mouse.get(),
                    "game": self.var_game.get(),
                    "smart_q": self.var_q.get() and not self.var_game.get(),
                    "swipe_mode": self.var_swipe.get(),
                    "max_size": {"1920p": 1920, "1280p": 1280}.get(
                        self.res_menu.get(), 0)}
        self.pin_value = self.pin.get()

    def key(self, code):
        s = self.serial()
        if s:
            self.mgr.keyevent(s, code)

    # ---------- dosya aktarma ----------
    def _hook_drop(self):
        if not HAS_DND:
            return
        try:
            windnd.hook_dropfiles(self, func=self.on_drop, force_unicode=True)
        except TypeError:  # eski windnd: force_unicode yok, bytes gelir
            windnd.hook_dropfiles(self, func=self.on_drop)
        except Exception as e:
            self.say(f"Sürükle-bırak etkinleştirilemedi: {e}")

    def on_drop(self, files):
        paths = [am.decode_drop_path(f) for f in files]
        self.bg(self.transfer, paths)

    def pick_files(self):
        paths = filedialog.askopenfilenames(title="Gönderilecek dosya / APK seç")
        if paths:
            self.bg(self.transfer, list(paths))

    def transfer(self, paths):
        all_mode = self.send_target.get() == "Bağlı Tüm Cihazlara"
        if all_mode:
            targets = [s for s, _l, _st in self.devices]
            if not targets:
                self.say("Bağlı cihaz yok.")
                return
        else:
            s = self.serial()
            if not s:
                return
            targets = [s]
        with self._transfer_lock:
            n = len(paths)
            ok_total = 0
            fail_total = 0
            for s in targets:
                model = self.mgr.device_model(s)
                for i, p in enumerate(paths, 1):
                    name = os.path.basename(p)
                    verb = "Kuruluyor" if p.lower().endswith(".apk") else "Gönderiliyor"
                    self.say(f"[{i}/{n}] {model} · {verb}: {name}")
                    try:
                        ok, msg = self.mgr.send_file(s, p)
                    except Exception as e:
                        ok, msg = False, f"{name}: hata {e}"
                    if ok:
                        ok_total += 1
                    else:
                        fail_total += 1
                    self.say(("✔ " if ok else "✖ ") + f"{model} · {msg}")
            if len(targets) > 1:
                self.say(f"Toplu aktarım bitti: {ok_total} başarılı, {fail_total} hatalı.")

    # ---------- cihazdan cihaza köprü ----------
    def _set_all_bridge(self, value):
        for _name, var in self.bridge_vars:
            var.set(value)

    def list_bridge_files(self):
        src = self._serial_from_value(self.src_menu.get())
        if not src:
            self.bridge_say("Önce bir kaynak cihaz seçin.")
            return
        remote_dir = self.bridge_dir.get().strip() or am.DOWNLOAD_DIR
        self.bridge_say(f"Listeleniyor: {remote_dir}")
        files = self.mgr.list_remote_files(src, remote_dir)

        def render():
            self.bridge_vars = []
            for w in self.bridge_files_frame.winfo_children():
                w.destroy()
            if not files:
                ctk.CTkLabel(self.bridge_files_frame,
                             text="Bu klasörde dosya bulunamadı.",
                             text_color=MUTED).pack(anchor="w", padx=8, pady=8)
                return
            for name in files:
                var = ctk.BooleanVar(value=False)
                ctk.CTkCheckBox(
                    self.bridge_files_frame, text=name, variable=var,
                    fg_color=ACCENT, hover_color=ACCENT_H
                ).pack(anchor="w", padx=6, pady=3)
                self.bridge_vars.append((name, var))

        self.ui(render)
        self.bridge_say(f"{len(files)} dosya bulundu ({remote_dir}).")

    def run_bridge(self):
        src = self._serial_from_value(self.src_menu.get())
        dst = self._serial_from_value(self.dst_menu.get())
        if not src or not dst:
            self.bridge_say("Kaynak ve hedef cihaz seçilmelidir.")
            return
        if src == dst:
            self.bridge_say("Kaynak ve hedef cihaz aynı olamaz.")
            return
        selected = [name for name, var in self.bridge_vars if var.get()]
        if not selected:
            self.bridge_say("Aktarmak için en az bir dosya seçin.")
            return
        remote_dir = self.bridge_dir.get().strip() or am.DOWNLOAD_DIR
        install_apks = self.var_bridge_apk.get()
        with self._transfer_lock:
            ok_count, total, errors = self.mgr.bridge_transfer(
                src, dst, remote_dir, selected,
                install_apks=install_apks, progress=self.bridge_say)
        if errors:
            self.bridge_say(
                f"Bitti: {ok_count}/{total} başarılı. İlk hata: {errors[0]}"
            )
        else:
            self.bridge_say(
                f"✔ {ok_count}/{total} dosya aktarıldı ve geçici dosyalar silindi."
            )

    def save_token(self):
        updater.set_token(self.token_entry.get())
        self.say("Token kaydedildi. Güncelleme kontrol ediliyor...")
        self.bg(self.check_update)

    def check_update(self):
        info = updater.check_for_update()
        if info:
            self.ui(self.show_update, info)
        else:
            self.say("Güncelleme yok (ya da erişilemedi).")

    def do_update(self, info):
        try:
            self.say("Güncelleme indiriliyor...")
            path = updater.download_update(
                info, progress=lambda p: self.say(f"Güncelleme indiriliyor... %{p}"))
            if updater.apply_update(path):
                self.say("Yeniden başlatılıyor...")
                self.ui(self.on_close)
                import time; time.sleep(1.5)
                os._exit(0)
            else:
                self.say(f"İndirildi: {path} (kaynaktan çalışırken otomatik "
                         "değiştirme yok; exe sürümünde çalışır)")
        except Exception as e:
            self.say(f"Güncelleme hatası: {e}")

    def shot(self):
        s = self.serial()
        if s:
            p = self.mgr.screenshot(s)
            self.say(f"Kaydedildi: {p}" if p else "Ekran görüntüsü alınamadı.")

    def safe_exit(self):
        self.say("Güvenli çıkış yapılıyor...")
        self.mgr.safe_shutdown()
        self.refresh(quiet=True)
        self.say("Tüm bağlantılar kapatıldı.")

    def on_close(self):
        self._closing = True
        try:
            self.hooks.stop()
            self.mgr.safe_shutdown()
        finally:
            self.destroy()


if __name__ == "__main__":
    App().mainloop()
