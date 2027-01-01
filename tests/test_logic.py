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
        x1, y1, x2, y2 = am.swipe_coords(1080, 2400, "left", landscape=True)
        self.assertEqual(y1, 540); self.assertGreater(x1, x2)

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
