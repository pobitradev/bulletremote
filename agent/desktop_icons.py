"""Desktop icons via the Windows SysListView32 (v3.4).

UI Automation enumeration of the desktop misses icons (Pobitra's
right-column icons never got numbers, v3.1-v3.3). The desktop is
really an Explorer ListView control, so ask IT directly:

    Progman / WorkerW -> SHELLDLL_DefView -> SysListView32
    LVM_GETITEMCOUNT / LVM_GETITEMPOSITION / LVM_GETITEMRECT /
    LVM_GETITEMTEXTW

Item text/rect/position are read through cross-process memory
(OpenProcess + VirtualAllocEx + Read/WriteProcessMemory), the
standard technique for ListView controls in another process.
Every icon Explorer shows is returned with name + screen rect;
Smart Scan merges these (authoritative) with the UIA desktop pass
and dedupes. Any failure returns [] and UIA remains the fallback.

Windows-only; on other platforms returns [].
"""
import sys

_LVM_GETITEMCOUNT = 0x1004
_LVM_GETITEMRECT = 0x100E
_LVM_GETITEMPOSITION = 0x1010
_LVM_GETITEMTEXTW = 0x1073
_LVIR_BOUNDS = 0
_LVIF_TEXT = 0x0001

_PROCESS_ACCESS = 0x0008 | 0x0010 | 0x0020 | 0x0400  # VM_OP|VM_READ|VM_WRITE|QUERY
_MEM_COMMIT_RESERVE = 0x1000 | 0x2000
_PAGE_READWRITE = 0x04
_SMTO_ABORTIFHUNG = 0x0002
_REMOTE_SIZE = 8192
_TEXT_OFFSET = 1024          # remote buffer: LVITEM/RECT/POINT at 0,
_TEXT_CHARS = 512            # wide-char text at _TEXT_OFFSET


def _find_desktop_listview(user32):
    """HWND of the desktop SysListView32, or 0."""
    import ctypes
    from ctypes import wintypes

    def child(parent, cls):
        return user32.FindWindowExW(parent, None, cls, None)

    # Classic layout: Progman -> SHELLDLL_DefView -> SysListView32.
    progman = user32.FindWindowW("Progman", None)
    if progman:
        defview = child(progman, "SHELLDLL_DefView")
        if defview:
            lv = child(defview, "SysListView32")
            if lv:
                return lv
    # Wallpaper-worker layout: one of several WorkerW windows hosts
    # SHELLDLL_DefView. Enumerate top-level windows to find it.
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def enum_cb(hwnd, _lparam):
        defview = child(hwnd, "SHELLDLL_DefView")
        if defview:
            lv = child(defview, "SysListView32")
            if lv:
                found.append(lv)
                return False
        return True

    user32.EnumWindows(enum_cb, 0)
    return found[0] if found else 0


def _send(user32, hwnd, msg, wparam, lparam, timeout_ms=1500):
    """SendMessageTimeoutW; returns result or None on timeout/fail."""
    import ctypes
    from ctypes import wintypes
    result = ctypes.c_size_t(0)
    ok = user32.SendMessageTimeoutW(
        hwnd, msg, wparam, lparam, _SMTO_ABORTIFHUNG,
        timeout_ms, ctypes.byref(result))
    return int(result.value) if ok else None


def list_desktop_icons():
    """[{name, rect, center}, ...] for EVERY desktop icon, or [].

    rect is the icon area (bounds trimmed to the icon part, label
    below stays uncovered); center is the icon centre for the
    double-click. Screen coordinates.
    """
    if sys.platform != "win32":
        return []
    try:
        return _list_desktop_icons()
    except Exception:
        return []


def _list_desktop_icons():
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    # Pointer-sized signatures (HWND/handles are not 32-bit ints).
    user32.FindWindowW.restype = wintypes.HWND
    user32.FindWindowExW.restype = wintypes.HWND
    user32.SendMessageTimeoutW.restype = wintypes.LRESULT
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.VirtualAllocEx.restype = ctypes.c_void_p

    hwnd = _find_desktop_listview(user32)
    if not hwnd:
        return []
    count = _send(user32, hwnd, _LVM_GETITEMCOUNT, 0, 0)
    if not count or count < 0 or count > 2000:
        return []

    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return []
    process = kernel32.OpenProcess(_PROCESS_ACCESS, False, pid.value)
    if not process:
        return []
    remote = None
    try:
        remote = kernel32.VirtualAllocEx(
            process, None, _REMOTE_SIZE,
            _MEM_COMMIT_RESERVE, _PAGE_READWRITE)
        if not remote:
            return []
        remote = int(remote)

        def write_remote(offset, data):
            written = ctypes.c_size_t(0)
            ok = kernel32.WriteProcessMemory(
                process, ctypes.c_void_p(remote + offset), data,
                len(data), ctypes.byref(written))
            return bool(ok) and written.value == len(data)

        def read_remote(offset, size):
            buf = ctypes.create_string_buffer(size)
            read = ctypes.c_size_t(0)
            ok = kernel32.ReadProcessMemory(
                process, ctypes.c_void_p(remote + offset), buf,
                size, ctypes.byref(read))
            return buf.raw[:read.value] if ok else b""

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long),
                        ("bottom", ctypes.c_long)]

        class LVITEMW(ctypes.Structure):
            # Layout must match Explorer's (64-bit Windows). pszText
            # is a pointer into the remote buffer.
            _fields_ = [("mask", ctypes.c_uint),
                        ("iItem", ctypes.c_int),
                        ("iSubItem", ctypes.c_int),
                        ("state", ctypes.c_uint),
                        ("stateMask", ctypes.c_uint),
                        ("pszText", ctypes.c_void_p),
                        ("cchTextMax", ctypes.c_int),
                        ("iImage", ctypes.c_int),
                        ("lParam", ctypes.c_ssize_t),
                        ("iIndent", ctypes.c_int),
                        ("iGroupId", ctypes.c_int),
                        ("cColumns", ctypes.c_uint),
                        ("puColumns", ctypes.c_void_p),
                        ("piColFmt", ctypes.c_void_p),
                        ("iGroup", ctypes.c_int)]

        origin = POINT(0, 0)
        user32.ClientToScreen(hwnd, ctypes.byref(origin))

        icons = []
        for index in range(count):
            # --- bounds (exact cell rect, client coords) ---
            rect = RECT(_LVIR_BOUNDS, 0, 0, 0)
            if not write_remote(0, bytes(rect)):
                continue
            got = _send(user32, hwnd, _LVM_GETITEMRECT, index, remote)
            bounds = None
            if got:
                raw = read_remote(0, ctypes.sizeof(RECT))
                if len(raw) == ctypes.sizeof(RECT):
                    r = RECT.from_buffer_copy(raw)
                    if r.right > r.left and r.bottom > r.top:
                        bounds = (r.left, r.top, r.right, r.bottom)
            if bounds is None:
                # --- fallback: item position (icon top-left) ---
                if not write_remote(0, bytes(POINT(0, 0))):
                    continue
                if not _send(user32, hwnd, _LVM_GETITEMPOSITION,
                             index, remote):
                    continue
                raw = read_remote(0, ctypes.sizeof(POINT))
                if len(raw) != ctypes.sizeof(POINT):
                    continue
                pt = POINT.from_buffer_copy(raw)
                bounds = (pt.x, pt.y, pt.x + 48, pt.y + 48)
            left = bounds[0] + origin.x
            top = bounds[1] + origin.y
            right = bounds[2] + origin.x
            bottom = bounds[3] + origin.y
            # Icon part only (label sits below): marker beside the
            # icon, click on the icon, name never covered.
            icon_bottom = min(bottom, top + 64)
            # --- name ---
            item = LVITEMW()
            item.mask = _LVIF_TEXT
            item.iItem = index
            item.iSubItem = 0
            item.pszText = remote + _TEXT_OFFSET
            item.cchTextMax = _TEXT_CHARS
            name = ""
            if write_remote(0, bytes(item)) and _send(
                    user32, hwnd, _LVM_GETITEMTEXTW, index, remote):
                raw = read_remote(_TEXT_OFFSET, _TEXT_CHARS * 2)
                name = raw.decode("utf-16-le", "ignore") \
                    .split("\x00", 1)[0].strip()
            icons.append({
                "name": name or "Desktop icon",
                "rect": (left, top, right, icon_bottom),
                "center": ((left + right) // 2,
                           (top + icon_bottom) // 2),
                "hwnd": int(hwnd),
            })
        return icons
    finally:
        if remote:
            kernel32.VirtualFreeEx(process, ctypes.c_void_p(remote),
                                   0, 0x8000)  # MEM_RELEASE
        kernel32.CloseHandle(process)
