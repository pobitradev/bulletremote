"""Click-by-name: tap an element's name instead of moving the mouse.

Lists clickable elements in the foreground window, grouped
(Buttons / Links / Fields / Items), with the window title, clean
numbered names, refresh and search-by-typing. Uses pywinauto
(UI Automation); deps.py auto-installs it if missing.
"""
try:
    from pywinauto import Desktop
    HAS_PYWINAUTO = True
except Exception:
    Desktop = None
    HAS_PYWINAUTO = False

# Last listed elements: [{name, group, element}], index = button index.
_cache = []
_window_title = ""

_GROUPS = [
    ("🔘 Buttons", ("Button", "MenuItem", "TabItem", "CheckBox", "RadioButton")),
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
    if not HAS_PYWINAUTO:
        return [], "", "pywinauto is not installed yet."
    try:
        win = Desktop(backend="uia").window(active_only=True)
        try:
            _window_title = (win.window_text() or "").strip()
        except Exception:
            _window_title = ""
        items, seen = [], set()
        for el in win.descendants():
            try:
                info = el.element_info
                group = _TYPE_TO_GROUP.get(info.control_type)
                if not group:
                    continue
                name = _clean(info.name or "")
                if not name:
                    continue
                rect = info.rectangle
                if rect.width() <= 0 or rect.height() <= 0:
                    continue
                key = (group, name.lower())
                if key in seen:
                    continue
                seen.add(key)
                items.append({"name": name, "group": group, "element": el})
                if len(items) >= limit:
                    break
            except Exception:
                continue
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
    el = _cache[index]["element"]
    try:
        el.click_input()
    except Exception:
        el.invoke()
    return _cache[index]["name"]
