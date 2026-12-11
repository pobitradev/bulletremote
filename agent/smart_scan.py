"""Smart Scan: touch-like navigation with numbered markers.

FULL-SCREEN scan via direct UI Automation (agent/uia.py, comtypes):
every visible top-level window - foreground, popups/dialogs/
notifications (e.g. Chrome's "Restore pages?" bubble with its
cross), other open windows and the taskbar. Elements are merged,
deduped by rect+name, prioritized foreground + popups first. The
screenshot gets a numbered badge on each element and the card shows
matching number buttons below: tap a number = tap that spot on the
PC (its window is brought to the front first if needed), then the
screen is re-scanned automatically. Like touching a phone screen.

deps.py auto-installs comtypes if missing.
"""
import time

from . import input_control, uia, window_control

HAS_UIA = uia.HAS_UIA

PAGE_SIZE = 24          # elements (markers) per scan page
_MAX_TOTAL = PAGE_SIZE * 4   # 96 across all windows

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

# Last scan: [{name, name_raw, type, rect, center, is_field,
#              runtime_id, hwnd, window_title, priority}]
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
    left, top, right, bottom = win["rect"]
    # Minimized windows sit far off-screen; skip anything not visible.
    if right <= 0 or bottom <= 0 or left >= screen_w or top >= screen_h:
        return None
    if right - left <= 2 or bottom - top <= 2:
        return None
    hwnd, title, cls = win["hwnd"], _clean(win["title"], 60), \
        win["class_name"]
    if hwnd and hwnd == fg_hwnd:
        return 0, hwnd, title, _CAP_FOREGROUND
    if cls in _SHELL_CLASSES:
        return 3, hwnd, title or "Taskbar", _CAP_SHELL
    # Popup/dialog heuristic: dialog class, or a small window.
    small = (right - left) < screen_w * 0.6 and \
        (bottom - top) < screen_h * 0.6
    if cls == "#32770" or small:
        return 1, hwnd, title, _CAP_POPUP
    return 2, hwnd, title, _CAP_OTHER


def _scan_window(session, win_el, priority, hwnd, title, cap,
                 screen_w, screen_h, seen):
    items = []
    for el in session.find_clickable(win_el, limit=cap * 8):
        if len(items) >= cap:
            break
        data = uia.element_data(el)
        if data is None:
            continue
        left, top, right, bottom = data["rect"]
        width, height = right - left, bottom - top
        if width <= 2 or height <= 2:
            continue
        if width > screen_w or height > screen_h:
            continue  # full-window container, not a tap target
        cx, cy = data["center"]
        if not (0 <= cx < screen_w and 0 <= cy < screen_h):
            continue  # off-screen (scrolled away / other monitor)
        name = _clean(data["name_raw"]) or \
            _TYPE_NAMES.get(data["type"], data["type"])
        key = (name.lower(), left // 4, top // 4, right // 4, bottom // 4)
        if key in seen:
            continue
        seen.add(key)
        items.append({
            "name": name, "name_raw": data["name_raw"],
            "type": data["type"], "rect": data["rect"],
            "center": data["center"], "is_field": data["is_field"],
            "runtime_id": data["runtime_id"], "hwnd": hwnd,
            "window_title": title, "priority": priority,
        })
    return items


def scan():
    """Full-screen scan. Returns (elements, summary, error).

    Scans all visible top-level windows (foreground, popups/dialogs,
    other windows, taskbar), merges + dedupes, prioritizes foreground
    and popups first, caps at 96. Reading order within each priority.
    """
    global _cache, _window_title
    if not uia.HAS_UIA:
        return [], "", "comtypes is not installed yet."
    try:
        screen_w, screen_h = input_control.screen_size()
        try:
            fg_hwnd = int(window_control.foreground_hwnd() or 0)
        except Exception:
            fg_hwnd = 0
        items, seen, scanned, fg_title = [], set(), 0, ""
        with uia._Session() as session:
            ranked = []
            for win_el in session.top_windows():
                win = uia.window_data(win_el)
                if win is None:
                    continue
                meta = _window_priority(win, fg_hwnd, screen_w, screen_h)
                if meta is not None:
                    ranked.append((meta[0], win_el, meta[1], meta[2],
                                   meta[3]))
            ranked.sort(key=lambda r: r[0])
            fg_title = next((t for p, _w, _h, t, _c in ranked if p == 0),
                            "")
            for priority, win_el, hwnd, title, cap in ranked:
                found = _scan_window(session, win_el, priority, hwnd,
                                     title, cap, screen_w, screen_h, seen)
                if found:
                    scanned += 1
                    items.extend(found)
                if len(items) >= _MAX_TOTAL * 2:
                    break
        # Foreground + popups first; reading order inside each group.
        items.sort(key=lambda it: (it["priority"],
                                   it["rect"][1] // 28, it["rect"][0]))
        _cache = items[:_MAX_TOTAL]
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
    window is brought to the front first. The element is re-found in
    a fresh UIA session and invoked (fields get focus); if that
    fails, a plain mouse click at the center is the fallback.
    """
    if index < 0 or index >= len(_cache):
        raise IndexError("That scan is old. Tap Smart Scan again.")
    item = _cache[index]
    cx, cy = item["center"]
    hwnd = item.get("hwnd") or 0
    if hwnd:
        try:
            if int(window_control.foreground_hwnd() or 0) != hwnd:
                window_control.bring_to_front(hwnd)
                time.sleep(0.4)
        except Exception:
            pass
    if uia.invoke_item(item) and not item["is_field"]:
        return item
    # Fields (and invoke failures): real mouse click so the cursor
    # lands inside / on the spot.
    input_control.move_to(cx, cy)
    input_control.click("left", 1)
    return item
