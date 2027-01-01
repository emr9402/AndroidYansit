"""Windows'a özel global giriş dinleyicileri (yalnızca scrcpy penceresi
odaktayken etkin):

* Akıllı Q tuşu: yazı yazılmıyorsa Q -> Ana ekran (keyevent 3)
* Touchpad 2 parmak kaydırmayı `adb shell input swipe`'e çevirme (isteğe bağlı)
  -> One UI ana ekranında 2 parmakla yukarı = uygulama çekmecesi
* Ctrl+Alt+H  -> Ana ekran   (Windows 3 parmak yukarı hareketine atanabilir)
* Ctrl+Alt+A  -> Uygulama çekmecesi
"""
import ctypes
import threading
import time

import adb_manager as am

try:
    from pynput import keyboard, mouse
    HAS_PYNPUT = True
except Exception:  # Linux'ta ekran yoksa ya da paket yoksa
    HAS_PYNPUT = False

WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_MOUSEWHEEL, WM_MOUSEHWHEEL = 0x020A, 0x020E
VK_Q, VK_H, VK_A = 0x51, 0x48, 0x41
VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN, VK_F = 0x10, 0x11, 0x12, 0x5B, 0x5C, 0x46


# ------------------------------------------------------ Windows yardımcıları
def _user32():
    return ctypes.windll.user32 if am.IS_WIN else None


def foreground_title():
    u = _user32()
    if not u:
        return ""
    hwnd = u.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(256)
    u.GetWindowTextW(hwnd, buf, 256)
    return buf.value


def foreground_is_mirror():
    return foreground_title() == am.WINDOW_TITLE


def key_down(vk):
    u = _user32()
    return bool(u and u.GetAsyncKeyState(vk) & 0x8000)


def toggle_fullscreen(title=None):
    """scrcpy penceresini öne getirip Alt+F (scrcpy'nin tam ekran kısayolu) yollar."""
    u = _user32()
    if not u or not title:
        return False
    hwnd = u.FindWindowW(None, title)
    if not hwnd:
        return False
    u.ShowWindow(hwnd, 9)  # SW_RESTORE
    u.SetForegroundWindow(hwnd)
    time.sleep(0.15)
    KEYUP = 0x0002
    u.keybd_event(VK_MENU, 0, 0, 0)
    u.keybd_event(VK_F, 0, 0, 0)
    u.keybd_event(VK_F, 0, KEYUP, 0)
    u.keybd_event(VK_MENU, 0, KEYUP, 0)
    return True


# ----------------------------------------------------- kaydırma biriktirici
class SwipeAccumulator:
    """Touchpad tekerlek olaylarını biriktirir; hareket bitince (boşta kalınca)
    tek bir yön döndürür. Parmak yönü: pozitif dy = parmak aşağı."""

    def __init__(self, idle=0.15, threshold=100):
        self.idle, self.threshold = idle, threshold
        self.dx = self.dy = 0
        self.last = 0.0
        self.lock = threading.Lock()

    def add(self, dx, dy, now=None):
        with self.lock:
            self.dx += dx
            self.dy += dy
            self.last = time.time() if now is None else now

    def pop(self, now=None):
        now = time.time() if now is None else now
        with self.lock:
            if (self.dx == 0 and self.dy == 0) or now - self.last < self.idle:
                return None
            dx, dy = self.dx, self.dy
            self.dx = self.dy = 0
        if max(abs(dx), abs(dy)) < self.threshold:
            return None
        if abs(dy) >= abs(dx):
            return "down" if dy > 0 else "up"
        return "right" if dx > 0 else "left"


def wheel_to_finger(kind, delta):
    """Tekerlek deltasını (dx, dy) parmak hareketine çevirir.
    Dikey: tekerlek aşağı (negatif) = içerik yukarı = parmak yukarı (dy<0).
    Yatay: tekerlek sağa (pozitif) = içerik sola = parmak sola (dx<0)."""
    return (-delta, 0) if kind == "h" else (0, delta)


# -------------------------------------------------------------- dinleyiciler
class InputHooks:
    def __init__(self, mgr, options, on_status=lambda m: None):
        """options: {'smart_q': bool, 'swipe_mode': bool} döndüren callable."""
        self.mgr = mgr
        self.options, self.say = options, on_status
        self.typing = {}
        self.acc = SwipeAccumulator()
        self._stop = threading.Event()
        self._q_down = False
        self._kb = self._ms = None

    def _focused_serial(self):
        return self.mgr.serial_for_title(foreground_title())

    def _run(self, fn, *a):
        threading.Thread(target=fn, args=a, daemon=True).start()

    def _home(self, serial):
        if serial:
            self.mgr.keyevent(serial, 3)

    def _drawer(self, serial):
        if serial:
            self.mgr.swipe(serial, "up", app_drawer=True)

    # -- klavye --
    def _kb_filter(self, msg, data):
        try:
            return self._kb_filter_inner(msg, data)
        except Exception as e:  # listener'ı asla düşürme
            if e.__class__.__name__ == "SuppressException" or \
                    e.__class__.__module__.startswith("pynput"):
                raise
            return True

    def _kb_filter_inner(self, msg, data):
        if msg not in (WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP):
            return True
        s = self._focused_serial()
        if not s:
            return True
        down = msg in (WM_KEYDOWN, WM_SYSKEYDOWN)
        vk = data.vkCode
        ctrl_alt = key_down(VK_CONTROL) and key_down(VK_MENU)
        if ctrl_alt and vk in (VK_H, VK_A):
            if down:
                self._run(self._home if vk == VK_H else self._drawer, s)
            self._kb.suppress_event()
        if vk == VK_Q and self.options().get("smart_q"):
            if not down and self._q_down:       # bastırdığımız Q'nun bırakılması
                self._q_down = False
                self._kb.suppress_event()
            plain = not (key_down(VK_SHIFT) or key_down(VK_CONTROL)
                         or key_down(VK_MENU) or key_down(VK_LWIN)
                         or key_down(VK_RWIN))
            if down and plain and not self.typing.get(s, False):
                if not self._q_down:
                    self._run(self._home, s)
                self._q_down = True
                self._kb.suppress_event()
        return True

    # -- fare / touchpad --
    def _ms_filter(self, msg, data):
        try:
            return self._ms_filter_inner(msg, data)
        except Exception as e:
            if e.__class__.__module__.startswith("pynput"):
                raise
            return True

    def _ms_filter_inner(self, msg, data):
        if msg not in (WM_MOUSEWHEEL, WM_MOUSEHWHEEL):
            return True
        if not (self.options().get("swipe_mode") and self._focused_serial()):
            return True
        delta = ctypes.c_short((data.mouseData >> 16) & 0xFFFF).value
        dx, dy = wheel_to_finger("h" if msg == WM_MOUSEHWHEEL else "v", delta)
        self.acc.add(dx, dy)
        self._ms.suppress_event()
        return True

    # -- arka plan döngüleri --
    def _loop(self):
        last_poll = 0.0
        while not self._stop.is_set():
            time.sleep(0.05)
            d = self.acc.pop()
            if d:
                s = self._focused_serial()
                if s:
                    self._run(self.mgr.swipe, s, d)
            if self.options().get("smart_q") and time.time() - last_poll > 0.5:
                s = self._focused_serial()
                if s:
                    last_poll = time.time()
                    self.typing[s] = self.mgr.is_typing(s)

    def start(self):
        if not (HAS_PYNPUT and am.IS_WIN):
            self.say("Kısayollar yalnızca Windows'ta etkin.")
            return False
        self._kb = keyboard.Listener(win32_event_filter=self._kb_filter)
        self._ms = mouse.Listener(win32_event_filter=self._ms_filter)
        self._kb.start()
        self._ms.start()
        self._run(self._loop)
        return True

    def stop(self):
        self._stop.set()
        for l in (self._kb, self._ms):
            if l:
                l.stop()
