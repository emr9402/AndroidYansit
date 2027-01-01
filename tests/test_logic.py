import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import adb_manager as am
import gestures as g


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


if __name__ == "__main__":
    unittest.main()
