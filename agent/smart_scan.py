"""Smart Scan: touch-like navigation with numbered markers.

Scans the foreground window's UI Automation tree (pywinauto) for
clickable elements - buttons, links, text fields, checkboxes, menu
items, tabs, window corner buttons (close/min/max). The screenshot
gets a numbered badge on each element and the card shows matching
number buttons below: tap a number = tap that spot on the PC, then
the page is re-scanned automatically. Like touching a phone screen.

deps.py auto-installs pywinauto if missing.
"""
from . import input_control

try:
    from pywinauto import Desktop
    HAS_PYWINAUTO = True
except Exception:
    Desktop = None
    HAS_PYWINAUTO = False

PAGE_SIZE = 24          # elements (markers) per scan page
_MAX_TOTAL = PAGE_SIZE * 4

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

# Last scan: [{name, type, rect, center, is_field, element}]
_cache = []
_window_title = ""


def _clean(name, limit=30):
    name = " ".join(str(name or "").split()).strip()
    return name[:limit - 1] + "…" if len(name) > limit else name


def scan():
    """Scan the foreground window. Returns (elements, title, error).

    elements: cached dicts sorted top-to-bottom, left-to-right,
    visible/on-screen only, deduped, capped at _MAX_TOTAL.
    """
    global _cache, _window_title
    if not HAS_PYWINAUTO:
        return [], "", "pywinauto is not installed yet."
    try:
        win = Desktop(backend="uia").window(active_only=True)
        try:
            _window_title = (win.window_text() or "").strip()
        except Exception:
            _window_title = ""
        screen_w, screen_h = input_control.screen_size()
        items, seen = [], set()
        for el in win.descendants():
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
                })
            except Exception:
                continue
        # Reading order: rows of ~28px, then left-to-right.
        items.sort(key=lambda it: (it["rect"][1] // 28, it["rect"][0]))
        _cache = items[:_MAX_TOTAL]
        if not _cache:
            return [], _window_title, (
                "Smart Scan found nothing tappable in the front window. "
                "Some apps and websites hide their buttons from scanning "
                "- use Click by Name or the D-Pad there instead.")
        return _cache, _window_title, None
    except Exception as e:
        return [], _window_title, (
            f"Smart Scan could not read the front window: {e}")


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

    Fields get a real mouse click so the cursor lands inside for
    typing; other elements try the invoke pattern first, then a
    click_input, then a plain mouse click at the center.
    """
    if index < 0 or index >= len(_cache):
        raise IndexError("That scan is old. Tap Smart Scan again.")
    item = _cache[index]
    el = item["element"]
    cx, cy = item["center"]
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
