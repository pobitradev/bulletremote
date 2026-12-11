"""Smart Scan: touch-like navigation with numbered markers.

v2.6 FULL-SCREEN scan: every visible top-level window is scanned via
pywinauto/UIA - the foreground window, popups/dialogs/notifications
(e.g. Chrome's "Restore pages?" bubble with its cross), other open
windows and the taskbar. Elements are merged, deduped by rect+name,
and prioritized foreground + popups first, so page 1 holds what the
user most likely wants to tap. The screenshot gets a numbered badge
on each element and the card shows matching number buttons below:
tap a number = tap that spot on the PC (its window is brought to the
front first if needed), then the screen is re-scanned automatically.
Like touching a phone screen.

deps.py auto-installs pywinauto if missing.
"""
import time

from . import input_control, window_control

try:
    from pywinauto import Desktop
    HAS_PYWINAUTO = True
except Exception:
    Desktop = None
    HAS_PYWINAUTO = False

PAGE_SIZE = 24          # elements (markers) per scan page
_MAX_TOTAL = PAGE_SIZE * 4   # 96 across all windows

_CLICKABLE = {
    "Button", "Hyperlink", "Edit", "ComboBox", "CheckBox",
    "RadioButton", "MenuItem", "TabItem", "ListItem", "TreeItem",
    "SplitButton",
}
_FIELD_TYPES = {"Edit", "ComboBox"}
# Fallback names for unnamed-but-clickable elements (e.g. icon buttons).
_TYPE_NAMES = {
    "Button": "Button", "Hyperlink": "Link", "Edit": "Text field",
    "ComboBox": "Dropdown", "CheckBox": "Checkbox",
    "RadioButton": "Option", "MenuItem": "Menu item",
    "TabItem": "Tab", "ListItem": "Item", "TreeItem": "Item",
    "SplitButton": "Button",
}
# Window classes that are shell surfaces, scanned but deprioritized
# (taskbar / tray / desktop icons) - still tappable by number.
_SHELL_CLASSES = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                  "Progman", "WorkerW", "NotifyIconOverflowWindow"}
# Per-window element caps so one huge window cannot flood the scan.
_CAP_FOREGROUND = 64
_CAP_POPUP = 32
_CAP_OTHER = 16
_CAP_SHELL = 24

# Last scan: [{name, type, rect, center, is_field, element,
#              hwnd, window_title, priority}]
_cache = []
_window_title = ""


def _clean(name, limit=30):
    name = " ".join(str(name or "").split()).strip()
    return name[:limit - 1] + "…" if len(name) > limit else name


def _window_priority(win, fg_hwnd, screen_w, screen_h):
    """0=foreground, 1=popup/dialog, 2=other window, 3=shell surface.

    Returns (priority, hwnd, title, cap) or None to skip the window
    (minimized / off-screen / invisible).
    """
    try:
        info = win.element_info
        hwnd = int(info.handle or 0)
        title = _clean(win.window_text(), 60)
        cls = info.class_name or ""
        rect = info.rectangle
        left, top = int(rect.left), int(rect.top)
        right, bottom = int(rect.right), int(rect.bottom)
    except Exception:
        return None
    # Minimized windows sit far off-screen; skip anything not visible.
    if right <= 0 or bottom <= 0 or left >= screen_w or top >= screen_h:
        return None
    if right - left <= 2 or bottom - top <= 2:
        return None
    try:
        if not win.is_visible():
            return None
    except Exception:
        pass
    if hwnd and hwnd == fg_hwnd:
        return 0, hwnd, title, _CAP_FOREGROUND
    if cls in _SHELL_CLASSES:
        return 3, hwnd, title or "Taskbar", _CAP_SHELL
    # Popup/dialog heuristic: dialog class, or a window much smaller
    # than the screen that is not a normal app window title-wise.
    small = (right - left) < screen_w * 0.6 and \
        (bottom - top) < screen_h * 0.6
    if cls == "#32770" or (small and info.control_type == "Window"):
        return 1, hwnd, title, _CAP_POPUP
    return 2, hwnd, title, _CAP_OTHER


def _top_level_windows(desktop):
    """All visible top-level windows + taskbar, best effort."""
    wins = []
    try:
        wins = list(desktop.windows())
    except Exception:
        wins = []
    # Taskbar/tray are not always in windows(); add explicitly.
    seen_hwnds = set()
    for w in wins:
        try:
            seen_hwnds.add(int(w.element_info.handle or 0))
        except Exception:
            pass
    for cls in ("Shell_TrayWnd", "NotifyIconOverflowWindow"):
        try:
            w = desktop.window(class_name=cls)
            hwnd = int(w.element_info.handle or 0)
            if hwnd and hwnd not in seen_hwnds:
                wins.append(w)
                seen_hwnds.add(hwnd)
        except Exception:
            pass
    if not wins:  # fallback: at least the foreground window
        try:
            wins = [desktop.window(active_only=True)]
        except Exception:
            wins = []
    return wins


def _scan_window(win, priority, hwnd, title, cap, screen_w, screen_h,
                 seen):
    items = []
    try:
        descendants = win.descendants()
    except Exception:
        return items
    for el in descendants:
        if len(items) >= cap:
            break
        try:
            info = el.element_info
            ctype = info.control_type
            if ctype not in _CLICKABLE:
                continue
            rect = info.rectangle
            left, top = int(rect.left), int(rect.top)
            right, bottom = int(rect.right), int(rect.bottom)
            width, height = right - left, bottom - top
            if width <= 2 or height <= 2:
                continue
            if width > screen_w or height > screen_h:
                continue  # full-window container, not a tap target
            cx, cy = (left + right) // 2, (top + bottom) // 2
            if not (0 <= cx < screen_w and 0 <= cy < screen_h):
                continue  # off-screen (scrolled away / other monitor)
            if getattr(info, "is_offscreen", False):
                continue
            try:
                if not el.is_visible():
                    continue
            except Exception:
                pass
            name = _clean(info.name) or _TYPE_NAMES.get(ctype, ctype)
            key = (name.lower(), left // 4, top // 4,
                   right // 4, bottom // 4)
            if key in seen:
                continue
            seen.add(key)
            items.append({
                "name": name, "type": ctype,
                "rect": (left, top, right, bottom),
                "center": (cx, cy),
                "is_field": ctype in _FIELD_TYPES,
                "element": el,
                "hwnd": hwnd,
                "window_title": title,
                "priority": priority,
            })
        except Exception:
            continue
    return items


def scan():
    """Full-screen scan. Returns (elements, summary, error).

    Scans all visible top-level windows (foreground, popups/dialogs,
    other windows, taskbar), merges + dedupes, prioritizes foreground
    and popups first, caps at 96. Reading order within each priority.
    """
    global _cache, _window_title
    if not HAS_PYWINAUTO:
        return [], "", "pywinauto is not installed yet."
    try:
        desktop = Desktop(backend="uia")
        screen_w, screen_h = input_control.screen_size()
        try:
            fg_hwnd = int(window_control.foreground_hwnd() or 0)
        except Exception:
            fg_hwnd = 0
        ranked = []
        for win in _top_level_windows(desktop):
            meta = _window_priority(win, fg_hwnd, screen_w, screen_h)
            if meta is not None:
                ranked.append((meta[0], win, meta[1], meta[2], meta[3]))
        ranked.sort(key=lambda r: r[0])
        items, seen, scanned = [], set(), 0
        for priority, win, hwnd, title, cap in ranked:
            found = _scan_window(win, priority, hwnd, title, cap,
                                 screen_w, screen_h, seen)
            if found:
                scanned += 1
                items.extend(found)
            if len(items) >= _MAX_TOTAL * 2:
                break
        # Foreground + popups first; reading order inside each group.
        items.sort(key=lambda it: (it["priority"],
                                   it["rect"][1] // 28, it["rect"][0]))
        _cache = items[:_MAX_TOTAL]
        fg_title = next((t for p, _w, _h, t, _c in ranked if p == 0), "")
        _window_title = (f"Full screen · {scanned} window"
                         f"{'s' if scanned != 1 else ''}"
                         + (f" · front: {fg_title}" if fg_title else ""))
        if not _cache:
            return [], _window_title, (
                "Smart Scan found nothing tappable on the screen. "
                "Some apps and websites hide their buttons from scanning "
                "- use Click by Name or the D-Pad there instead.")
        return _cache, _window_title, None
    except Exception as e:
        return [], _window_title, (
            f"Smart Scan could not read the screen: {e}")


def cached():
    return _cache


def window_title():
    return _window_title


def page_count():
    return max(1, (len(_cache) + PAGE_SIZE - 1) // PAGE_SIZE)


def page_items(page):
    """[(global_index, local_number, item), ...] for one scan page."""
    page = max(0, min(page, page_count() - 1))
    start = page * PAGE_SIZE
    return [(i, n + 1, _cache[i])
            for n, i in enumerate(range(start,
                                        min(start + PAGE_SIZE,
                                            len(_cache))))]


def click_cached(index):
    """Tap element from the last scan. Returns its dict.

    If the element belongs to a window that is not in front, that
    window is brought to the front first. Fields get a real mouse
    click so the cursor lands inside for typing; other elements try
    the invoke pattern first, then click_input, then a plain mouse
    click at the center.
    """
    if index < 0 or index >= len(_cache):
        raise IndexError("That scan is old. Tap Smart Scan again.")
    item = _cache[index]
    el = item["element"]
    cx, cy = item["center"]
    hwnd = item.get("hwnd") or 0
    if hwnd:
        try:
            if int(window_control.foreground_hwnd() or 0) != hwnd:
                window_control.bring_to_front(hwnd)
                time.sleep(0.4)
        except Exception:
            pass
    if item["is_field"]:
        try:
            el.click_input()
            return item
        except Exception:
            input_control.move_to(cx, cy)
            input_control.click("left", 1)
            return item
    try:
        el.invoke()
        return item
    except Exception:
        pass
    try:
        el.click_input()
        return item
    except Exception:
        pass
    input_control.move_to(cx, cy)
    input_control.click("left", 1)
    return item
