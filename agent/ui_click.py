"""Click-by-name: list clickable elements in the foreground window.

Uses pywinauto (UI Automation) when available; otherwise returns a
clear unavailable message so the handler can tell the user.
"""
try:
    from pywinauto import Desktop
    HAS_PYWINAUTO = True
except Exception:
    Desktop = None
    HAS_PYWINAUTO = False

_cache = []  # last listed elements, index = button index


def list_clickable(limit=24):
    """Return (names, error). Names are button labels for Telegram."""
    global _cache
    if not HAS_PYWINAUTO:
        return [], ("Click-by-name needs the pywinauto package. "
                    "Run: pip install pywinauto  (or use Update, it installs automatically)")
    try:
        win = Desktop(backend="uia").window(active_only=True)
        names, elems = [], []
        for el in win.descendants():
            try:
                info = el.element_info
                name = (info.name or "").strip()
                if not name or len(name) > 40:
                    continue
                if info.control_type not in ("Button", "Hyperlink", "MenuItem",
                                             "TabItem", "ListItem", "CheckBox",
                                             "RadioButton", "Edit", "ComboBox"):
                    continue
                rect = info.rectangle
                if rect.width() <= 0 or rect.height() <= 0:
                    continue
                if name in names:
                    continue
                names.append(name)
                elems.append(el)
                if len(names) >= limit:
                    break
            except Exception:
                continue
        _cache = elems
        if not names:
            return [], "No clickable elements found in the front window."
        return names, None
    except Exception as e:
        return [], f"Could not read the front window: {e}"


def click_named(index):
    """Click element from the last list_clickable() call."""
    if index >= len(_cache):
        raise IndexError("That element list is old. Open Click by Name again.")
    el = _cache[index]
    try:
        el.click_input()
    except Exception:
        el.invoke()
    return (el.element_info.name or "element").strip()
