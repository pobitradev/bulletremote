"""Click-by-name: tap an element's name instead of moving the mouse.

Lists clickable elements in the foreground window, grouped
(Buttons / Links / Fields / Items), with the window title, clean
numbered names, refresh and search-by-typing. Uses direct UI
Automation via comtypes (agent/uia.py); deps.py auto-installs
comtypes if missing.
"""
from . import input_control, uia, window_control

HAS_UIA = uia.HAS_UIA

# Last listed elements: [{name, name_raw, type, group, rect, center,
#                         is_field, runtime_id, hwnd}]
_cache = []
_window_title = ""

_GROUPS = [
    ("🔘 Buttons", ("Button", "MenuItem", "TabItem", "CheckBox",
                    "RadioButton", "SplitButton")),
    ("🔗 Links", ("Hyperlink",)),
    ("⌨️ Fields", ("Edit", "ComboBox")),
    ("📋 Items", ("ListItem", "TreeItem")),
]
_TYPE_TO_GROUP = {t: g for g, types in _GROUPS for t in types}


def _clean(name):
    name = " ".join(str(name).split()).strip()
    return name[:38] + "…" if len(name) > 39 else name


def list_clickable(limit=30):
    """Return (groups, window_title, error).

    groups: [(group_label, [(cache_index, clean_name), ...]), ...]
    """
    global _cache, _window_title
    if not uia.HAS_UIA:
        return [], "", "comtypes is not installed yet."
    try:
        hwnd = int(window_control.foreground_hwnd() or 0)
        _window_title = (window_control.foreground_title() or "").strip()
        items, seen = [], set()
        with uia._Session() as session:
            win_el = session.element_from_hwnd(hwnd) if hwnd else None
            if win_el is None:
                win_el = session.uia.GetRootElement()
            for el in session.find_clickable(win_el, limit=limit * 8):
                data = uia.element_data(el)
                if data is None:
                    continue
                group = _TYPE_TO_GROUP.get(data["type"])
                if not group:
                    continue
                name = _clean(data["name_raw"])
                if not name:
                    continue
                left, top, right, bottom = data["rect"]
                if right - left <= 0 or bottom - top <= 0:
                    continue
                key = (group, name.lower())
                if key in seen:
                    continue
                seen.add(key)
                items.append({
                    "name": name, "name_raw": data["name_raw"],
                    "type": data["type"], "group": group,
                    "rect": data["rect"], "center": data["center"],
                    "is_field": data["is_field"],
                    "runtime_id": data["runtime_id"], "hwnd": hwnd,
                })
                if len(items) >= limit:
                    break
        _cache = items
        if not items:
            return [], _window_title, (
                "No named buttons/links found in the front window. "
                "Some apps (games, custom-drawn) hide their elements - "
                "use the Mouse pad or D-Pad there.")
        return _grouped(items), _window_title, None
    except Exception as e:
        return [], _window_title, f"Could not read the front window: {e}"


def _grouped(items):
    groups = []
    for label, _types in _GROUPS:
        entries = [(i, it["name"]) for i, it in enumerate(items)
                   if it["group"] == label]
        if entries:
            groups.append((label, entries))
    return groups


def search_cached(query):
    """Filter the last list by part of a name. Returns grouped entries."""
    q = (query or "").strip().lower()
    if not q:
        return _grouped(_cache)
    hits = [it for it in _cache if q in it["name"].lower()]
    # Keep original cache indexes so click_named still works.
    groups = []
    for label, _types in _GROUPS:
        entries = [(i, it["name"]) for i, it in enumerate(_cache)
                   if it in hits and it["group"] == label]
        if entries:
            groups.append((label, entries))
    return groups


def cached_count():
    return len(_cache)


def click_named(index):
    """Click element from the last list_clickable() call."""
    if index < 0 or index >= len(_cache):
        raise IndexError("That element list is old. Open Click by Name again.")
    item = _cache[index]
    if uia.invoke_item(item) and not item["is_field"]:
        return item["name"]
    cx, cy = item["center"]
    input_control.move_to(cx, cy)
    input_control.click("left", 1)
    return item["name"]
