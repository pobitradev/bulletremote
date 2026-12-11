"""Window controls via raw Win32 (ctypes) - no extra dependencies.

List open windows, bring one to front, minimize / maximize / restore /
close the foreground window - the corner buttons of a window, as
Telegram buttons, so the mouse is rarely needed.
"""
import sys

IS_WINDOWS = sys.platform == "win32"

SW_MINIMIZE = 6
SW_MAXIMIZE = 3
SW_RESTORE = 9
WM_CLOSE = 0x0010
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
GWL_EXSTYLE = -20


def _u32():
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    u.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
    u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.GetForegroundWindow.restype = wintypes.HWND
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u.SetForegroundWindow.argtypes = [wintypes.HWND]
    u.BringWindowToTop.argtypes = [wintypes.HWND]
    u.IsIconic.argtypes = [wintypes.HWND]
    u.IsZoomed.argtypes = [wintypes.HWND]
    u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                               wintypes.WPARAM, wintypes.LPARAM]
    try:
        u.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
        u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    except AttributeError:
        pass
    return u


def _title(u, hwnd):
    n = u.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    import ctypes
    buf = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value.strip()


def foreground_hwnd():
    if not IS_WINDOWS:
        return None
    try:
        return _u32().GetForegroundWindow() or None
    except Exception:
        return None


def foreground_title():
    """Title of the front window, '' if unknown / not Windows."""
    if not IS_WINDOWS:
        return ""
    try:
        u = _u32()
        hwnd = u.GetForegroundWindow()
        return _title(u, hwnd) if hwnd else ""
    except Exception:
        return ""


def list_windows(limit=20):
    """[(hwnd, title)] for visible top-level windows, front first."""
    if not IS_WINDOWS:
        return []
    import ctypes
    from ctypes import wintypes
    u = _u32()
    found = []
    fg = u.GetForegroundWindow()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _cb(hwnd, _lparam):
        try:
            if not u.IsWindowVisible(hwnd):
                return True
            title = _title(u, hwnd)
            if not title:
                return True
            try:
                ex = u.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
                if (ex & WS_EX_TOOLWINDOW) and not (ex & WS_EX_APPWINDOW):
                    return True
            except Exception:
                pass
            found.append((int(hwnd), title))
        except Exception:
            pass
        return True

    u.EnumWindows(_cb, 0)
    # De-duplicate by hwnd, foreground window first.
    seen, out = set(), []
    for hwnd, title in sorted(found, key=lambda x: x[0] != fg):
        if hwnd in seen:
            continue
        seen.add(hwnd)
        out.append((hwnd, title))
        if len(out) >= limit:
            break
    return out


def bring_to_front(hwnd):
    u = _u32()
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, SW_RESTORE)
    u.BringWindowToTop(hwnd)
    ok = u.SetForegroundWindow(hwnd)
    if not ok:
        # Windows sometimes refuses foreground switches; Alt tap unlocks it.
        try:
            from . import input_control
            input_control.press_key("alt")
            u.SetForegroundWindow(hwnd)
        except Exception:
            pass
    return _title(u, hwnd)


def minimize_foreground():
    u = _u32()
    hwnd = u.GetForegroundWindow()
    title = _title(u, hwnd)
    u.ShowWindow(hwnd, SW_MINIMIZE)
    return title


def toggle_maximize_foreground():
    """Maximize if normal, restore if maximized. Returns (title, maximized)."""
    u = _u32()
    hwnd = u.GetForegroundWindow()
    title = _title(u, hwnd)
    if u.IsZoomed(hwnd):
        u.ShowWindow(hwnd, SW_RESTORE)
        return title, False
    u.ShowWindow(hwnd, SW_MAXIMIZE)
    return title, True


def close_foreground():
    """Ask the front window to close (same as clicking the X corner)."""
    u = _u32()
    hwnd = u.GetForegroundWindow()
    title = _title(u, hwnd)
    u.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    return title


def is_maximized_foreground():
    if not IS_WINDOWS:
        return False
    try:
        u = _u32()
        return bool(u.IsZoomed(u.GetForegroundWindow()))
    except Exception:
        return False


def foreground_info():
    """{title, process, rect, maximized} for the front window."""
    info = {"title": "", "process": "", "rect": None, "maximized": False}
    if not IS_WINDOWS:
        return info
    try:
        import ctypes
        from ctypes import wintypes
        u = _u32()
        hwnd = u.GetForegroundWindow()
        if not hwnd:
            return info
        info["title"] = _title(u, hwnd)
        info["maximized"] = bool(u.IsZoomed(hwnd))
        rect = wintypes.RECT()
        if u.GetWindowRect(hwnd, ctypes.byref(rect)):
            info["rect"] = (rect.left, rect.top, rect.right, rect.bottom)
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value:
            try:
                import psutil
                info["process"] = psutil.Process(pid.value).name().lower()
            except Exception:
                pass
    except Exception:
        pass
    return info


def restore_foreground():
    """Restore front window from maximized/minimized. Returns title."""
    u = _u32()
    hwnd = u.GetForegroundWindow()
    title = _title(u, hwnd)
    u.ShowWindow(hwnd, SW_RESTORE)
    return title
