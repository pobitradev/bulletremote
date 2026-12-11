"""Keyboard / mouse / typing control for the live card.

Primary: pyautogui (in requirements.txt). If it is missing or fails to
import, falls back to raw Win32 calls via ctypes (keybd_event,
mouse_event, SetCursorPos, clipboard + Ctrl+V for typing), so control
still works even if the pyautogui install failed.

Typing goes to whichever window currently has focus on the PC.
"""
import time

try:
    import pyautogui
    pyautogui.FAILSAFE = False
    pyautogui.PAUSE = 0.005
except Exception:  # not installed / no display / import error
    pyautogui = None

HAS_PYAUTOGUI = pyautogui is not None

# Virtual-key codes for the ctypes fallback.
_VK = {
    "enter": 0x0D, "esc": 0x1B, "tab": 0x09, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "alt": 0x12, "ctrl": 0x11, "shift": 0x10, "win": 0x5B,
    "c": 0x43, "v": 0x56, "x": 0x58, "a": 0x41, "z": 0x5A, "s": 0x53,
    **{chr(c): c - 32 for c in range(ord("a"), ord("z") + 1)},
    **{str(d): 0x30 + d for d in range(10)},
    "f2": 0x71, "f5": 0x74, "plus": 0xBB, "minus": 0xBD, "f11": 0x7A,
    "printscreen": 0x2C,
    **{f"f{n}": 0x6F + n for n in range(1, 13)},
    "volumeup": 0xAF, "volumedown": 0xAE, "volumemute": 0xAD,
    "playpause": 0xB3, "nexttrack": 0xB0, "prevtrack": 0xB1,
}
_KEYEVENTF_KEYUP = 0x0002
_MOUSE = {"left_down": 0x0002, "left_up": 0x0004,
          "right_down": 0x0008, "right_up": 0x0010, "wheel": 0x0800}


def _user32():
    import ctypes
    return ctypes.windll.user32


def screen_size():
    if HAS_PYAUTOGUI:
        try:
            w, h = pyautogui.size()
            return int(w), int(h)
        except Exception:
            pass
    try:
        u = _user32()
        return u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    except Exception:
        return 1920, 1080


# ---------------- keyboard ----------------

def _ctypes_key(name, down=True):
    u = _user32()
    u.keybd_event(_VK[name], 0, 0 if down else _KEYEVENTF_KEYUP, 0)


def press_key(name):
    """Press one named key, e.g. 'enter', 'esc', 'volumeup'."""
    if HAS_PYAUTOGUI:
        pyautogui.press({"plus": "+", "minus": "-"}.get(name, name))
    else:
        _ctypes_key(name, True)
        _ctypes_key(name, False)


def hotkey(*names):
    """Press a combo, e.g. hotkey('alt', 'tab'), hotkey('ctrl', 'c')."""
    if HAS_PYAUTOGUI:
        pyautogui.hotkey(*[{"plus": "+", "minus": "-"}.get(n, n)
                           for n in names])
        return
    for n in names:
        _ctypes_key(n, True)
        time.sleep(0.03)
    for n in reversed(names):
        _ctypes_key(n, False)


# ---------------- typing ----------------

def _set_clipboard(text):
    """Put unicode text on the Windows clipboard via ctypes."""
    import ctypes
    from ctypes import wintypes
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002
    kernel32 = ctypes.windll.kernel32
    user32 = ctypes.windll.user32
    data = text.encode("utf-16-le") + b"\x00\x00"
    handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not handle:
        raise OSError("GlobalAlloc failed")
    ptr = kernel32.GlobalLock(handle)
    ctypes.memmove(ptr, data, len(data))
    kernel32.GlobalUnlock(handle)
    if not user32.OpenClipboard(None):
        raise OSError("OpenClipboard failed")
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            raise OSError("SetClipboardData failed")
    finally:
        user32.CloseClipboard()
    _ = wintypes  # keep import meaningful for type checkers


def type_text(text):
    """Type text into the focused window. Returns method used.

    Clipboard-paste is used for anything non-ASCII or long (fast and
    reliable, works for Bengali); short ASCII goes through real key
    presses when pyautogui is available.
    """
    if not text:
        return "empty"
    if HAS_PYAUTOGUI and text.isascii() and len(text) <= 200 and "\n" not in text:
        pyautogui.typewrite(text, interval=0.01)
        return "keys"
    _set_clipboard(text)
    time.sleep(0.05)
    hotkey("ctrl", "v")
    return "paste"


# ---------------- mouse ----------------

def move_to(x, y):
    if HAS_PYAUTOGUI:
        pyautogui.moveTo(int(x), int(y), duration=0.15)
    else:
        _user32().SetCursorPos(int(x), int(y))


def glide_to(x, y, speed="normal"):
    """Smooth ease-in-out glide to an absolute point (v3.5)."""
    pos = cursor_pos()
    if pos is None:
        move_to(x, y)
        return
    smooth_nudge(int(x) - pos[0], int(y) - pos[1], speed)


def move_to_zone(col, row):
    """Move cursor to center of a 3x3 screen zone (col,row in 0..2)."""
    w, h = screen_size()
    x = int(w * (col + 0.5) / 3)
    y = int(h * (row + 0.5) / 3)
    glide_to(x, y)
    return x, y


def nudge(dx, dy):
    if HAS_PYAUTOGUI:
        pyautogui.moveRel(int(dx), int(dy), duration=0.1)
    else:
        import ctypes

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        pt = POINT()
        _user32().GetCursorPos(ctypes.byref(pt))
        move_to(pt.x + dx, pt.y + dy)


def click(button="left", clicks=1):
    if HAS_PYAUTOGUI:
        if clicks == 2:
            pyautogui.doubleClick(button=button, interval=0.08)
        else:
            pyautogui.click(button=button, clicks=clicks, interval=0.08)
        return
    u = _user32()
    for _ in range(clicks):
        u.mouse_event(_MOUSE[f"{button}_down"], 0, 0, 0, 0)
        u.mouse_event(_MOUSE[f"{button}_up"], 0, 0, 0, 0)
        time.sleep(0.08)


def scroll(amount):
    """Positive = scroll up, negative = down (notches)."""
    if HAS_PYAUTOGUI:
        pyautogui.scroll(int(amount) * 3)
    else:
        _user32().mouse_event(_MOUSE["wheel"], 0, 0, int(amount) * 120, 0)


def cursor_pos():
    """Current cursor (x, y) or None."""
    try:
        import ctypes

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        pt = POINT()
        _user32().GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y
    except Exception:
        return None


# Glide duration per speed setting (v3.4 mouse pad).
_SPEED_SECONDS = {"slow": 0.45, "normal": 0.25, "fast": 0.10}


def _set_cursor(x, y):
    """Direct SetCursorPos (fast, no per-step pause); pyautogui
    only as fallback. Returns True if the cursor really moved."""
    try:
        return bool(_user32().SetCursorPos(int(x), int(y)))
    except Exception:
        pass
    if HAS_PYAUTOGUI:
        try:
            pyautogui.moveTo(int(x), int(y), duration=0)
            return True
        except Exception:
            return False
    return False


def smooth_nudge(dx, dy, speed="normal"):
    """Gesture-style glide: cursor accelerates then settles (v3.8).

    Reliable every tap: direct SetCursorPos steps (pyautogui's
    per-call pause made rapid taps lag/queue), clamped to the
    screen, and the final position is set EXACTLY so small nudges
    never fall short. Works while drag-lock holds the button.
    """
    dx, dy = int(dx), int(dy)
    if not dx and not dy:
        return cursor_pos()
    pos = cursor_pos()
    if pos is None:
        nudge(dx, dy)
        return None
    x0, y0 = pos
    w, h = screen_size()
    tx = max(0, min(w - 1, x0 + dx))
    ty = max(0, min(h - 1, y0 + dy))
    dx, dy = tx - x0, ty - y0
    dist = max(abs(dx), abs(dy))
    if dist == 0:
        return pos
    total = _SPEED_SECONDS.get(speed, 0.25) * max(0.4, min(1.5, dist / 140))
    steps = max(4, min(36, dist // 3))
    for i in range(1, steps + 1):
        t = i / steps
        ease = t * t * (3 - 2 * t)  # smoothstep
        _set_cursor(int(x0 + dx * ease), int(y0 + dy * ease))
        if i < steps:
            time.sleep(total / steps)
    _set_cursor(tx, ty)  # exact finish, every tap counts
    return cursor_pos()


def mouse_down(button="left"):
    """Press and HOLD a mouse button (drag lock)."""
    if HAS_PYAUTOGUI:
        pyautogui.mouseDown(button=button)
    else:
        _user32().mouse_event(_MOUSE[f"{button}_down"], 0, 0, 0, 0)


def mouse_up(button="left"):
    """Release a held mouse button (drag lock off)."""
    if HAS_PYAUTOGUI:
        pyautogui.mouseUp(button=button)
    else:
        _user32().mouse_event(_MOUSE[f"{button}_up"], 0, 0, 0, 0)
