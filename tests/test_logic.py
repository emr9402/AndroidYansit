import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import adb_manager as am
import gestures as g
import tempfile
import updater as u


class T(unittest.TestCase):
    def test_pin(self):
        self.assertTrue(am.validate_pin("1234"))
        for bad in ("", "12a4", "1; rm -rf /", "1 2", "1" * 17):
            self.assertFalse(am.validate_pin(bad))

    def test_typing_state(self):
        self.assertTrue(am.parse_typing_state("  mInputShown=true\n"))
        self.assertFalse(am.parse_typing_state("  mInputShown=false\n"))
        self.assertTrue(am.parse_typing_state(
            "mCurAttribute=EditorInfo{inputType=0x20001 imeOptions=0x0}"))
        self.assertFalse(am.parse_typing_state(
            "mInputShown=false\nmCurAttribute=EditorInfo{inputType=0x0}"))

    def test_scrcpy_cmd(self):
        m = am.ADBManager()
        c = m.build_scrcpy_cmd("S1", 1, hw_keyboard=True, uhid_mouse=True, fullscreen=True)
        for a in ("-d", "--keyboard=uhid", "--mouse=uhid", "--fullscreen"):
            self.assertIn(a, c)
        c = m.build_scrcpy_cmd("S1", 2, hw_keyboard=False)
        self.assertIn("-s", c); self.assertNotIn("-d", c); self.assertNotIn("--keyboard=uhid", c)

    def test_swipe_coords(self):
        x1, y1, x2, y2 = am.swipe_coords(1080, 2400, "up")
        self.assertGreater(y1, y2)
        # kilit kaydırma: X=W*0.5, Y H*0.85 -> H*0.25 (tablet 2560x1600 yatay)
        self.assertEqual(am.swipe_coords(2560, 1600, "up", unlock=True),
                         (1280, 1360, 1280, 400))
        x1, y1, x2, y2 = am.swipe_coords(2560, 1600, "left")
        self.assertEqual(y1, 800); self.assertGreater(x1, x2)

    def test_size_and_rotation(self):
        out = "Physical size: 1600x2560\nOverride size: 1200x1920\n"
        self.assertEqual(am.parse_wm_size(out), (1200, 1920))
        self.assertEqual(am.parse_wm_size("Physical size: 1080x2340"), (1080, 2340))
        self.assertIsNone(am.parse_wm_size("error"))
        self.assertEqual(am.parse_rotation("  SurfaceOrientation: 1"), 1)
        self.assertEqual(am.parse_rotation("", "mCurrentRotation=ROTATION_270"), 3)
        self.assertEqual(am.parse_rotation("nothing"), 0)
        # telefon (doğal dikey) yatayda; tablet (doğal yatay) dikeyde
        self.assertEqual(am.effective_size(1080, 2340, 1), (2340, 1080))
        self.assertEqual(am.effective_size(1080, 2340, 0), (1080, 2340))
        self.assertEqual(am.effective_size(2560, 1600, 0), (2560, 1600))
        self.assertEqual(am.effective_size(2560, 1600, 3), (1600, 2560))

    def test_screen_info_and_unlock_swipe(self):
        m = am.ADBManager(); calls = []
        def fake(*a, **k):
            calls.append(a)
            if a[:2] == ("shell", "wm"): return 0, "Physical size: 2560x1600"
            if a[:2] == ("shell", "dumpsys"): return 0, "SurfaceOrientation: 0"
            return 0, ""
        m.run_adb = fake
        self.assertEqual(m.screen_info("T"), (2560, 1600))
        calls.clear(); m.swipe("T", "up", unlock=True, fresh=True)
        self.assertEqual(calls[-1], ("shell", "input", "swipe", "1280", "1360",
                                     "1280", "400", "200"))

    def test_fit_window_and_cmd(self):
        w, h = am.fit_window(2560, 1600, 1920, 1080)
        self.assertLessEqual(w, 1920); self.assertLessEqual(h, 1080)
        self.assertAlmostEqual(w / h, 2560 / 1600, places=1)
        self.assertEqual(am.fit_window(800, 600, 1920, 1080), (800, 600))  # büyütme yok
        mm = am.ADBManager()
        c = mm.build_scrcpy_cmd("S", 1, max_size=1920, window=(1500, 900))
        self.assertIn("-m", c); self.assertEqual(c[c.index("-m") + 1], "1920")
        self.assertIn("--window-width", c)
        c = mm.build_scrcpy_cmd("S", 1, fullscreen=True, window=(1500, 900))
        self.assertIn("--fullscreen", c); self.assertNotIn("--window-width", c)
        self.assertNotIn("-m", mm.build_scrcpy_cmd("S", 1))

    def test_game_mode(self):
        m = am.ADBManager()
        c = m.build_scrcpy_cmd("S", 1, extra=["--turn-screen-off", "--stay-awake"],
                               hw_keyboard=False, game=True)
        for a in ("--mouse=uhid", "--keyboard=uhid", "--max-fps=60",
                  "--video-bit-rate=8M", "--turn-screen-off", "--stay-awake"):
            self.assertEqual(c.count(a), 1, a)
        c = m.build_scrcpy_cmd("S", 1, hw_keyboard=False)
        self.assertNotIn("--max-fps=60", c); self.assertNotIn("--mouse=uhid", c)

    def test_device_name(self):
        self.assertEqual(am.device_label("SM-X700", "tablet"), "SM-X700 · Tablet (USB)")
        self.assertEqual(am.device_label("SM-S918B", "default"), "SM-S918B · Telefon (USB)")
        m = am.ADBManager()
        def fake(*a, **k):
            if a[:3] == ("shell", "getprop", "ro.product.model"): return 0, "SM-X700"
            if a[:3] == ("shell", "getprop", "ro.build.characteristics"): return 0, "tablet,nosdcard"
            if a[0] == "devices": return 0, "List of devices attached\nR9 device usb:1 model:SM_X700\n"
            return 0, ""
        m.run_adb = fake
        self.assertEqual(m.list_devices(), [("R9", "SM-X700 · Tablet (USB)", "device")])

    def test_accumulator(self):
        a = g.SwipeAccumulator(idle=0.1, threshold=100)
        dx, dy = g.wheel_to_finger("v", -120); a.add(dx, dy, now=0); a.add(dx, dy, now=0.05)
        self.assertIsNone(a.pop(now=0.08))      # hâlâ hareket ediyor
        self.assertEqual(a.pop(now=0.3), "up")  # bitti: 2 parmak yukarı
        self.assertIsNone(a.pop(now=0.5))
        dx, dy = g.wheel_to_finger("h", 120); a.add(dx, dy, now=1)
        self.assertEqual(a.pop(now=2), "left")
        a.add(0, 30, now=3); self.assertIsNone(a.pop(now=4))  # eşik altı

    def test_scrcpy_push_target(self):
        c = am.ADBManager().build_scrcpy_cmd("S1", 1)
        self.assertIn("--push-target=/sdcard/Download/", c)

    def test_decode_drop(self):
        self.assertEqual(am.decode_drop_path("C:\\x\\a b.apk"), "C:\\x\\a b.apk")
        tr = "Çalışma ığüşöç.png"
        self.assertEqual(am.decode_drop_path(tr.encode("utf-8")), tr)

    def test_send_file(self):
        m = am.ADBManager(); calls = []
        m.run_adb = lambda *a, **k: (calls.append(a) or (0, "Success"))
        d = tempfile.mkdtemp()
        apk = os.path.join(d, "uygulama dosyası.apk"); open(apk, "w").close()
        img = os.path.join(d, "Fotoğraf 1.jpg"); open(img, "w").close()
        ok, _ = m.send_file("S", apk)
        self.assertTrue(ok); self.assertEqual(calls[-1][:2], ("install", "-r"))
        calls.clear()
        ok, _ = m.send_file("S", img)
        self.assertTrue(ok)
        self.assertEqual(calls[0], ("push", img, "/sdcard/Download/"))
        sc = calls[1]
        self.assertEqual(sc[0], "shell")
        self.assertIn("android.intent.action.MEDIA_SCANNER_SCAN_FILE", sc)
        self.assertEqual(sc[-1], "file:///sdcard/Download/Foto%C4%9Fraf%201.jpg")
        self.assertFalse(m.send_file("S", os.path.join(d, "yok.txt"))[0])

    def test_updater(self):
        self.assertTrue(u.is_newer("v1.0.2", "1.0.1"))
        self.assertTrue(u.is_newer("1.10.0", "1.9.9"))
        self.assertFalse(u.is_newer("v1.0.1", "1.0.1"))
        rel = {"assets": [{"name": "x.zip"}, {"name": "AndroidYansit.exe", "url": "U"}]}
        self.assertEqual(u.pick_asset(rel)["url"], "U")
        self.assertIsNone(u.pick_asset({"assets": []}))
        bat = u.build_update_script(r"C:\Temp\yeni.exe", r"C:\Uygulama Klasörü\AndroidYansit.exe",
                                    os.path.join(tempfile.mkdtemp(), "u.bat"))
        txt = open(bat, encoding="utf-8").read()
        self.assertIn('copy /y "C:\\Temp\\yeni.exe" "C:\\Uygulama Klasörü\\AndroidYansit.exe"', txt)
        self.assertIn('start "" "C:\\Uygulama Klasörü\\AndroidYansit.exe"', txt)
        self.assertFalse(u.apply_update("x"))  # exe değilken kendini değiştirmez


if __name__ == "__main__":
    unittest.main()
