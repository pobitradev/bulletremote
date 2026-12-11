"""Smart Scan: touch-like navigation with numbered markers.

FULL-SCREEN scan via direct UI Automation (agent/uia.py, comtypes):
every visible top-level window - foreground, popups/dialogs/
notifications (e.g. Chrome's "Restore pages?" bubble with its
cross), other open windows and the taskbar. Elements are merged,
deduped by rect+name, prioritized foreground + popups first.

v4.3: DESKTOP-HOST RECLASSIFICATION - some Windows 11 builds expose
the desktop icon host under a top-level window class other than
Progman/WorkerW, so it was scanned as an ordinary priority-2 window
(cap 12): its icons got marked as non-desktop duplicates alongside
the grid markers (44 spots for 21 icons) and desktop_grid was
starved of calibration anchors. Now a full-screen-ish window whose
items name system icons or >=2 Desktop-folder items is recognised
as the desktop host: its items become calibration anchors only
(never marked), and any leftover non-desktop background items
overlapping a desktop grid cell are stripped.
v4.0: DESKTOP GRID CELLS ONLY - UIA desktop elements are never
marked (duplicates/gaps by construction in v3.1-v3.9); count =
folder items + system icons, one number per grid cell,
column-major, UIA used only to calibrate grid geometry.
v3.8: DEEP DESKTOP SCAN - every UIA icon kept, registry Desktop path, folder+grid only adds missed icons. v3.7: DESKTOP VIA FOLDER + GRID - UIA alone missed whole columns,
so desktop icons come from enumerating the Desktop folders and
placing every item on the icon grid calibrated from UIA-detected
icons (agent/desktop_grid.py); system icons keep UIA positions.
v3.4: yellow beside-icon markers with arrow (Pobitra's design).
v3.3: DESKTOP COMPLETE + VISIBLE MARKERS - every desktop
icon/folder/file/app is marked (no thinning, no cap can drop a
desktop item; only icons actually covered by a window are skipped),
and badges are opaque black with white bold numbers + thick white
outline so they read on any background. Thinning applies only
inside Explorer list views / dense windows.
v3.2: SMART DENSITY - one marker per meaningful target. Explorer
details view gave 123 markers (name+size+type+date per row, unreadable
on phone). Now: header/metadata columns skipped, each file/folder row
collapses to ONE marker on its name, tiny decorations and duplicate
children dropped, total cap ~60, foreground first, taskbar minimal,
desktop icons all marked when the desktop is actually visible.
v3.1: EVERYTHING clickable gets a number - the desktop pass walks
all UIA control types (folders/files/system icons Explorer exposes
as DataItem/Custom/Text were missed before), caps raised, shell
(desktop/taskbar) scanned before other windows so it is never
starved, and markers are small semi-transparent badges offset to
the element's top-left corner so icon + name stay visible.

v3.0 simplified UI (Pobitra's order): NO long name list. The
screenshot carries a number badge on every tappable spot; below it
only the 10 most-likely-needed spots are buttons (ranked by keyword:
sign up / log in / search / address / submit / next / close... plus
foreground priority), with Next/More paging through the ranked list.
Any other spot: the user just TYPES its number as a message
(e.g. 22) and that spot gets tapped, then the screen re-scans.

deps.py auto-installs comtypes if missing.
"""
import re
import time

from . import desktop_grid, input_control, tasks, uia, window_control

HAS_UIA = uia.HAS_UIA

PAGE_SIZE = 24          # legacy page size (kept for compatibility)
TOP_SIZE = 10           # smart-priority buttons shown in front (v3.0)
_MAX_NON_DESKTOP = 60   # dense windows only; desktop NEVER capped out (v3.3)

# Fallback names for unnamed-but-clickable elements (e.g. icon buttons).
_TYPE_NAMES = {
    "Button": "Button", "Hyperlink": "Link", "Edit": "Text field",
    "ComboBox": "Dropdown", "CheckBox": "Checkbox",
    "RadioButton": "Option", "MenuItem": "Menu item",
    "TabItem": "Tab", "ListItem": "Item", "TreeItem": "Item",
    "SplitButton": "Button", "DataItem": "Item",
    "HeaderItem": "Item", "Custom": "Item", "Text": "Item",
    "Image": "Item",
}
# Window classes that are shell surfaces, scanned but deprioritized
# (taskbar / tray / desktop icons) - still tappable by number.
_SHELL_CLASSES = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                  "Progman", "WorkerW", "SHELLDLL_DefView",
                  "NotifyIconOverflowWindow"}
# Per-window element caps so one huge window cannot flood the scan.
_CAP_FOREGROUND = 44
_CAP_POPUP = 24
_CAP_OTHER = 12
_CAP_SHELL = 10         # taskbar: minimal (v3.2)
_CAP_DESKTOP = 400      # every desktop icon gets a number (v3.3)
_DESKTOP_CLASSES = {"Progman", "WorkerW", "SHELLDLL_DefView"}
# Names that only appear as desktop system icons (v4.3 host check).
_SYSTEM_ICON_NAMES = {"recycle bin", "this pc", "my computer",
                      "network", "control panel", "user's files"}

# Last scan: [{name, name_raw, type, rect, center, is_field,
#              runtime_id, hwnd, window_title, priority}]
_cache = []
_window_title = ""
_scan_at = 0.0
SCAN_TTL_SECONDS = 180


def _clean(name, limit=30):
    name = " ".join(str(name or "").split()).strip()
    return name[:limit - 1] + "…" if len(name) > limit else name


def _window_priority(win, fg_hwnd, screen_w, screen_h):
    """0=foreground, 1=popup/dialog, 2=other window, 3=shell surface.

    Returns (priority, hwnd, title, cap, is_desktop) or None to
    skip the window (minimized / off-screen / invisible).
    """
    left, top, right, bottom = win["rect"]
    # Minimized windows sit far off-screen; skip anything not visible.
    if right <= 0 or bottom <= 0 or left >= screen_w or top >= screen_h:
        return None
    if right - left <= 2 or bottom - top <= 2:
        return None
    hwnd, title, cls = win["hwnd"], _clean(win["title"], 60), \
        win["class_name"]
    is_desktop = cls in _DESKTOP_CLASSES
    if is_desktop:
        # Desktop is shell even when it is the foreground window:
        # it needs the all-types pass + the big cap, not fg rules.
        return 3, hwnd, title or "Desktop", _CAP_DESKTOP, True
    if hwnd and hwnd == fg_hwnd:
        return 0, hwnd, title, _CAP_FOREGROUND, False
    if cls in _SHELL_CLASSES:
        return 3, hwnd, title or "Taskbar", _CAP_SHELL, False
    # Popup/dialog heuristic: dialog class, or a small window.
    small = (right - left) < screen_w * 0.6 and \
        (bottom - top) < screen_h * 0.6
    if cls == "#32770" or small:
        return 1, hwnd, title, _CAP_POPUP, False
    return 2, hwnd, title, _CAP_OTHER, False


def _add_item(items, seen, data, hwnd, title, priority,
              screen_w, screen_h, desktop=False):
    """Validate + dedupe + append one element. True if added.

    Dedupe is by runtime id, then exact name+rect - never by coarse
    grid buckets, which could merge two distinct neighbouring icons.
    """
    left, top, right, bottom = data["rect"]
    width, height = right - left, bottom - top
    if width <= 2 or height <= 2:
        return False
    if width > screen_w or height > screen_h:
        return False  # full-window container, not a tap target
    cx, cy = data["center"]
    if not (0 <= cx < screen_w and 0 <= cy < screen_h):
        return False  # off-screen (scrolled away / other monitor)
    name = _clean(data["name_raw"]) or (
        "Desktop icon" if desktop
        else _TYPE_NAMES.get(data["type"], "Item"))
    rid = data.get("runtime_id") or ()
    if rid and ("rid", rid) in seen:
        return False
    key = (name.lower(), left, top, right, bottom)
    if key in seen:
        return False
    # Same name whose centre sits inside an already-marked item is
    # the same icon seen twice (icon + its label element).
    for it in items:
        if it["name"].lower() != name.lower():
            continue
        l, t, r, b = it["rect"]
        if l - 4 <= cx <= r + 4 and t - 4 <= cy <= b + 4:
            return False
        icx, icy = it["center"]
        if abs(icx - cx) <= 6 and abs(icy - cy) <= 6:
            return False
        # Icon + its name label below it: same name, columns overlap,
        # small vertical gap - one icon, not two tap targets. BUT
        # two same-type items (e.g. two folders both named "TSB"
        # stacked in one desktop column) are DISTINCT icons and
        # must both be marked (v3.3) - only merge when one side is
        # a label-like element (Text/Image) or types differ.
        overlap_x = min(r, right) - max(l, left)
        gap_y = max(t - bottom, top - b, 0)
        label_like = (data["type"] in ("Text", "Image")
                      or it["type"] in ("Text", "Image")
                      or data["type"] != it["type"])
        if (label_like
                and overlap_x > 0.4 * min(r - l, right - left)
                and gap_y <= 40):
            return False
    seen.add(key)
    if rid:
        seen.add(("rid", rid))
    items.append({
        "name": name, "name_raw": data["name_raw"],
        "type": data["type"], "rect": data["rect"],
        "center": data["center"], "is_field": data["is_field"],
        "runtime_id": rid, "hwnd": hwnd,
        "window_title": title, "priority": priority,
        "desktop": desktop,
    })
    return True


def _scan_desktop(session, win_el, hwnd, title, cap,
                  screen_w, screen_h, seen):
    """EVERY desktop icon/folder/file gets a number (v3.1).

    Explorer does not expose all desktop icons as ListItems: some
    folders, files and system icons (This PC, boot.img, a plain
    folder like TSB) arrive as DataItem/Custom/Text/Image, and some
    visible icons are even flagged offscreen. So: walk ALL
    descendants, keep named icon-sized elements whose rect is really
    on screen. Containers (List/Pane/Group/Window, huge rects) and
    unnamed decorations are skipped; icon+label duplicates merge by
    name+overlap in _add_item, preferring the larger (icon) rect by
    sorting biggest-first within each name.
    """
    cands = []
    for el in session.find_all_descendants(win_el, limit=20000):
        data = uia.element_data_any(el)
        if data is None:
            continue
        # v3.3: do NOT skip Group/Pane - on some Windows builds app
        # shortcuts (YouTube, Telegram Web, Edge...) are exposed as
        # icon-sized Group/Pane/Custom elements and were silently
        # missed. Only true containers are skipped, and the size
        # filter below rejects any container that slips through.
        if data["type"] in ("List", "Window", "Menu", "MenuBar",
                            "ToolBar", "Tab", "Tree", "DataGrid",
                            "Table", "Document", "ScrollBar",
                            "StatusBar", "TitleBar", "Header",
                            "Separator", "ToolTip"):
            continue
        left, top, right, bottom = data["rect"]
        width, height = right - left, bottom - top
        # Icon cell (generous, for large icons / display scaling):
        # a name label alone is shorter; both are acceptable tap
        # targets (double-clicking the label opens the icon too).
        if not (12 <= width <= 340 and 10 <= height <= 320):
            continue
        if not data["name_raw"]:
            # Unnamed but icon-sized and icon-typed: still a real
            # desktop icon on some builds - mark it (v3.3). Small
            # unnamed decorations stay skipped.
            if data["type"] not in ("ListItem", "DataItem",
                                    "Custom", "Group", "Pane"):
                continue
            if not (32 <= width <= 280 and 32 <= height <= 280):
                continue
        cx, cy = data["center"]
        if not (0 <= cx < screen_w and 0 <= cy < screen_h):
            continue
        cands.append(data)
    # Clickable types first, then larger rects (the icon itself
    # before its label), so merged duplicates keep the best target.
    cands.sort(key=lambda d: (not d["name_raw"],
                              d["type"] not in uia.TYPE_NAMES,
                              -(d["rect"][2] - d["rect"][0]) *
                              (d["rect"][3] - d["rect"][1])))
    items = []
    for data in cands:
        if len(items) >= cap:
            break
        _add_item(items, seen, data, hwnd, title, 3,
                  screen_w, screen_h, desktop=True)
    return items


def _scan_window(session, win_el, priority, hwnd, title, cap,
                 screen_w, screen_h, seen, is_desktop=False):
    if is_desktop:
        return _scan_desktop(session, win_el, hwnd, title, cap,
                             screen_w, screen_h, seen)
    items = []
    for el in session.find_clickable(win_el, limit=cap * 12):
        if len(items) >= cap:
            break
        data = uia.element_data(el)
        if data is None:
            continue
        _add_item(items, seen, data, hwnd, title, priority,
                  screen_w, screen_h)
    return items


def _looks_like_desktop_host(found, win_rect, screen_w, screen_h):
    """True when a window is really the desktop icon host (v4.3).

    Some Windows 11 builds host desktop icons in a top-level window
    whose class is not Progman/WorkerW. Scanned as an ordinary
    window, its icons were marked a second time next to the grid
    markers. Recognition: the window covers most of the screen,
    most of its items are icon-sized (not Explorer detail rows),
    and the item names include a desktop system icon or at least
    two items that live in the Desktop folders.
    """
    if not found:
        return False
    left, top, right, bottom = win_rect
    if (right - left) < screen_w * 0.8 or \
            (bottom - top) < screen_h * 0.8:
        return False
    icon_sized = sum(
        1 for it in found
        if it["rect"][2] - it["rect"][0] <= 340
        and it["rect"][3] - it["rect"][1] <= 320)
    if icon_sized < max(1, int(len(found) * 0.7)):
        return False
    names = {(it.get("name_raw") or it.get("name") or "")
             .strip().lower() for it in found}
    if names & _SYSTEM_ICON_NAMES:
        return True
    try:
        folder_names = {it["name"].strip().lower()
                        for it in desktop_grid.folder_items()}
    except Exception:
        folder_names = set()
    return len(names & folder_names) >= 2


def _reclassify_as_desktop(found):
    """Turn host-window items into desktop calibration anchors.

    They feed desktop_grid geometry/system-icon naming only and are
    discarded before marking, so they can never duplicate a grid
    marker.
    """
    for it in found:
        it["desktop"] = True
        it["priority"] = 3
        it["window_title"] = "Desktop"
    return found


def _strip_desktop_overlaps(items):
    """Drop background items sitting on a desktop grid cell (v4.3).

    Safety net for any duplicate that still slips through as a
    non-desktop priority-2/3 item (e.g. a second shell surface
    reporting the same icons): if its centre lands on a marked
    desktop cell, the grid marker already covers that icon.
    Foreground/popup items (priority 0/1) are real UI the user is
    looking at and are never stripped.
    """
    cells = [it["rect"] for it in items if it.get("desktop")]
    if not cells:
        return items
    kept = []
    for it in items:
        if it.get("desktop") or it.get("priority", 2) in (0, 1):
            kept.append(it)
            continue
        cx, cy = it["center"]
        if any(l - 12 <= cx <= r + 12 and t - 12 <= cy <= b + 12
               for l, t, r, b in cells):
            continue
        kept.append(it)
    return kept


# --- v3.2: smart density (one marker per meaningful target) ---
_METADATA_RES = [re.compile(pat, re.IGNORECASE) for pat in (
    r"^\d+(\.\d+)?\s*(kb|mb|gb|tb|bytes?|b)$",          # size column
    r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}.*$",              # date column
    r"^\d{4}-\d{2}-\d{2}.*$",
    r"^(file folder|folder|application|shortcut|system file)$",
    r"^[\w .+()-]+ file$",                                # "JSON File" type col
    r"^(name|size|type|date modified|date created|modified|"
    r"attributes|owner|total size|free space)$",           # column headers
    r"^\d+$",                                             # bare numbers
)]


def _is_metadata(item):
    if item["type"] == "HeaderItem":
        return True
    name = (item.get("name_raw") or "").strip()
    return bool(name) and any(r.match(name) for r in _METADATA_RES)


def _thin(items):
    """Collapse clutter to one marker per meaningful target (v3.2).

    - metadata columns (size/type/date/header) dropped
    - tiny decorations (<18x14) dropped, fields/buttons exempt-ish
    - file/folder ROW = one marker: ListItem/DataItem cells sharing
      a row band in the same window keep only the leftmost (the name)
    - duplicate children: an element whose centre sits inside a
      bigger kept element of the same window is dropped
    Desktop icons are exempt from row/containment thinning.
    """
    kept = []
    for it in items:
        if it.get("desktop"):
            kept.append(it)
            continue
        if _is_metadata(it):
            continue
        l, t, r, b = it["rect"]
        if (r - l) < 18 or (b - t) < 14:
            if it["type"] not in ("Button", "Edit", "CheckBox"):
                continue
            if (r - l) < 12 or (b - t) < 10:
                continue
        kept.append(it)
    # Row collapse: sort row-cells left-to-right, keep first per band.
    out, rows = [], []
    for it in kept:
        # Only wide row-cells collapse; narrow icon-view items in a
        # grid row are distinct targets and must all stay marked.
        if (it["type"] in ("ListItem", "DataItem")
                and not it.get("desktop")
                and it["rect"][2] - it["rect"][0] >= 150):
            rows.append(it)
        else:
            out.append(it)
    rows.sort(key=lambda it: (it["hwnd"], it["rect"][1], it["rect"][0]))
    bands = []  # (hwnd, top, bottom)
    for it in rows:
        l, t, r, b = it["rect"]
        dup = False
        for hwnd, bt, bb in bands:
            if hwnd != it["hwnd"]:
                continue
            overlap = min(b, bb) - max(t, bt)
            if overlap > 0.6 * min(b - t, bb - bt):
                dup = True
                break
        if not dup:
            bands.append((it["hwnd"], t, b))
            out.append(it)
    # Containment: drop children inside a bigger kept element
    # (e.g. cells inside a full-width row, label inside a button).
    out.sort(key=lambda it: -((it["rect"][2] - it["rect"][0]) *
                              (it["rect"][3] - it["rect"][1])))
    final = []
    for it in out:
        if it.get("desktop") or it["is_field"]:
            final.append(it)
            continue
        cx, cy = it["center"]
        area = (it["rect"][2] - it["rect"][0]) * (it["rect"][3] - it["rect"][1])
        inside = False
        for big in final:
            if big["hwnd"] != it["hwnd"] or big.get("desktop"):
                continue
            l, t, r, b = big["rect"]
            big_area = (r - l) * (b - t)
            if l <= cx <= r and t <= cy <= b and area < 0.5 * big_area:
                inside = True
                break
        if not inside:
            final.append(it)
    return final


def _dedupe_desktop(items):
    """v3.9 safety net: strictly ONE marker per desktop icon.

    Desktop items whose centres are within 40px, or whose rects
    overlap by more than half the smaller rect, are the same icon
    reported twice (UIA icon+label, or UIA+folder grid fill).
    Keep the best: named, icon-typed, largest rect. Non-desktop
    items pass through untouched.
    """
    def rank(it):
        l, t, r, b = it["rect"]
        return (bool((it.get("name_raw") or "").strip()),
                it.get("type") in ("ListItem", "DataItem", "Custom",
                                   "Group", "Pane", "Button"),
                it.get("type") not in ("Text", "Image"),
                (r - l) * (b - t))
    desk = sorted((it for it in items if it.get("desktop")),
                  key=rank, reverse=True)
    kept = []
    for it in desk:
        cx, cy = it["center"]
        l, t, r, b = it["rect"]
        dup = False
        for k in kept:
            kx, ky = k["center"]
            if abs(cx - kx) <= 40 and abs(cy - ky) <= 40:
                dup = True
                break
            kl, kt, kr, kb = k["rect"]
            ox = min(r, kr) - max(l, kl)
            oy = min(b, kb) - max(t, kt)
            if ox > 0 and oy > 0:
                smaller = min((r - l) * (b - t), (kr - kl) * (kb - kt))
                if smaller > 0 and ox * oy > 0.5 * smaller:
                    dup = True
                    break
        if not dup:
            kept.append(it)
    return [it for it in items if not it.get("desktop")] + kept



def _sort_key(it):
    """Display/numbering order.

    Foreground/popups/other windows: reading order. Desktop:
    COLUMN-MAJOR by grid cell (down column 1, then column 2...)
    so marker numbers follow Explorer's icon order. Taskbar
    (other priority-3 shell) after desktop, reading order.
    """
    if it.get("desktop") and it.get("cell"):
        col, row = it["cell"]
        return (it["priority"], 0, col, row)
    group = 1 if it.get("priority") == 3 else 0
    return (it["priority"], group, it["rect"][1] // 28,
            it["rect"][0])


def _merge_desktop_grid(items, cover_rects, screen_w, screen_h):
    """Replace raw desktop items with grid markers; final list.

    Desktop = GRID CELLS ONLY: UIA desktop/host items are discarded
    for marking; they only calibrated the grid inside
    desktop_grid. One number per cell, column-major, duplicates
    impossible. Leftover non-desktop background duplicates on a
    grid cell are stripped (v4.3). Dense windows cap at
    _MAX_NON_DESKTOP; desktop markers are never capped out.
    """
    try:
        desk_items = desktop_grid.build_desktop_items(
            [it for it in items if it.get("desktop")],
            screen_w, screen_h)
        items = [it for it in items if not it.get("desktop")]
        items.extend(desk_items)
    except Exception as exc:
        # Never fall back to the raw UIA desktop list: it contains
        # icon/label/wrapper duplicates and is the source of the
        # duplicate-number + missing-column regression. Fail closed
        # for desktop markers, while leaving other window targets.
        tasks.log("Desktop grid scan failed; suppressing raw UIA "
                  f"desktop markers to avoid duplicates: {exc}")
        items = [it for it in items if not it.get("desktop")]
    # Covered desktop icons are not visible/clickable - skip only
    # those; every VISIBLE desktop icon stays marked.
    if cover_rects:
        items = [it for it in items
                 if not it.get("desktop") or not any(
                     l <= it["center"][0] <= r
                     and t <= it["center"][1] <= b
                     for l, t, r, b in cover_rects)]
    items = _strip_desktop_overlaps(items)
    items = _dedupe_desktop(items)
    items = _thin(items)
    items.sort(key=_sort_key)
    non_desk = [it for it in items if not it.get("desktop")]
    desk = [it for it in items if it.get("desktop")]
    merged = non_desk[:_MAX_NON_DESKTOP] + desk
    merged.sort(key=_sort_key)
    return merged


def scan():
    """Full-screen scan. Returns (elements, summary, error).

    Scans all visible top-level windows (foreground, popups/dialogs,
    other windows, taskbar), merges + dedupes, prioritizes foreground
    and popups first; dense windows cap at 60, desktop icons are
    never capped out (v3.3). Reading order within each priority.
    """
    global _cache, _window_title, _scan_at
    if not uia.HAS_UIA:
        return [], "", "comtypes is not installed yet."
    try:
        screen_w, screen_h = input_control.screen_size()
        try:
            fg_hwnd = int(window_control.foreground_hwnd() or 0)
        except Exception:
            fg_hwnd = 0
        items, seen, scanned, fg_title = [], set(), 0, ""
        cover_rects = []
        with uia._Session() as session:
            ranked = []
            for win_el in session.top_windows():
                win = uia.window_data(win_el)
                if win is None:
                    continue
                meta = _window_priority(win, fg_hwnd, screen_w, screen_h)
                if meta is not None:
                    ranked.append((meta[0], win_el, meta[1], meta[2],
                                   meta[3], meta[4], win["rect"]))
            # Collection order: foreground, popups, SHELL (desktop +
            # taskbar - never starved by a huge app window), then
            # other windows. Display order is sorted afterwards.
            order = {0: 0, 1: 1, 3: 2, 2: 3}
            ranked.sort(key=lambda r: order.get(r[0], 4))
            fg_title = next((t for p, _w, _h, t, _c, _d, _r in ranked
                             if p == 0), "")
            # v3.3: desktop is NEVER dropped wholesale. A big
            # foreground window only removes OTHER windows (clutter
            # behind it); desktop icons stay, and only the ones
            # actually covered by a window are filtered out below.
            fg_big = any(
                (r[6][2] - r[6][0]) * (r[6][3] - r[6][1])
                > 0.65 * screen_w * screen_h
                for r in ranked if r[0] == 0)
            if fg_big:
                ranked = [r for r in ranked if r[0] != 2]
            # Only foreground/popup windows can cover desktop icons.
            # Background/other windows (incl. cloaked ones UIA still
            # lists with a full-screen rect) must NOT filter icons
            # out - that silently ate whole columns (v3.8).
            cover_rects = [r[6] for r in ranked if r[0] in (0, 1)]
            for priority, win_el, hwnd, title, cap, is_desk, rect in ranked:
                found = _scan_window(session, win_el, priority, hwnd,
                                     title, cap, screen_w, screen_h,
                                     seen, is_desktop=is_desk)
                if not is_desk and _looks_like_desktop_host(
                        found, rect, screen_w, screen_h):
                    # v4.3: this "window" is the desktop icon host
                    # under an unknown class. Re-scan it with the
                    # all-types desktop pass (the ordinary cap of
                    # 12 starved grid calibration) and keep its
                    # items as anchors only - never marked. A fresh
                    # seen-set is used because the first pass
                    # already registered these elements.
                    tasks.log("Desktop host window reclassified "
                              f"(class/title: {title!r}); using its "
                              "icons as grid anchors only")
                    deep = _scan_desktop(session, win_el, hwnd,
                                         "Desktop", _CAP_DESKTOP,
                                         screen_w, screen_h, set())
                    found = _reclassify_as_desktop(deep or found)
                    if priority in (0, 1) and rect in cover_rects:
                        # The host itself must not "cover" its icons.
                        cover_rects.remove(rect)
                if found:
                    scanned += 1
                    items.extend(found)
        _cache = _merge_desktop_grid(items, cover_rects,
                                     screen_w, screen_h)
        _scan_at = time.time()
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


# --- v3.0: smart-priority ranking for the 10 front buttons ---
# (pattern, weight): things a remote user most likely needs next.
_KEYWORD_WEIGHTS = [
    (r"sign\s*up|create account|register|join", 100),
    (r"log\s*in|sign\s*in", 100),
    (r"search", 95),
    (r"address|url|omnibox", 90),
    (r"submit|send|post|publish", 85),
    (r"next|continue|proceed|get started", 85),
    (r"close|dismiss|cancel|no thanks|skip", 80),
    (r"^(ok|yes|allow|accept|agree|done|save|apply|confirm)$", 80),
    (r"email|e-mail|username|user name|phone|mobile", 75),
    (r"password", 75),
    (r"download|install|update now", 70),
    (r"play|watch|open|launch|start", 65),
    (r"buy|checkout|pay|order|add to cart", 65),
    (r"back|previous", 55),
    (r"menu|settings|more options", 45),
]
_KEYWORD_RES = [(re.compile(p, re.IGNORECASE), w)
                for p, w in _KEYWORD_WEIGHTS]
_GENERIC_NAMES = {"button", "link", "text field", "dropdown",
                  "checkbox", "option", "menu item", "tab", "item"}


def priority_score(item):
    """Higher = more likely needed. Keyword + foreground + field."""
    name = (item.get("name_raw") or item.get("name") or "").strip()
    score = 0
    for pattern, weight in _KEYWORD_RES:
        if pattern.search(name):
            score = max(score, weight)
    # Foreground first, then popups; taskbar/desktop last.
    score += {0: 40, 1: 30, 2: 10, 3: -20}.get(item.get("priority", 2), 0)
    if item.get("is_field"):
        score += 15  # fields are usually the next step (search/login)
    if not name or name.lower() in _GENERIC_NAMES:
        score -= 25  # unnamed icon buttons are a guess, rank them low
    if item.get("type") in ("Button", "Hyperlink", "Edit"):
        score += 5
    return score


def ranked_indices():
    """Cache indices sorted most-likely-needed first (stable)."""
    return sorted(range(len(_cache)),
                  key=lambda i: (-priority_score(_cache[i]), i))


def top_page_count():
    return max(1, (len(_cache) + TOP_SIZE - 1) // TOP_SIZE)


def top_items(page=0):
    """[(global_index, marker_number, item), ...] - the 10 front buttons.

    Marker numbers are global (index + 1) and match the badges drawn
    on the screenshot, so typing that number taps the same spot.
    """
    page = max(0, min(page, top_page_count() - 1))
    ranked = ranked_indices()
    start = page * TOP_SIZE
    return [(i, i + 1, _cache[i])
            for i in ranked[start:start + TOP_SIZE]]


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


def click_cached(index, force_double=False):
    """Tap element from the last scan. Returns its dict.

    If the element belongs to a window that is not in front, that
    window is brought to the front first. The element is re-found in
    a fresh UIA session and invoked (fields get focus); if that
    fails, a plain mouse click at the center is the fallback.
    """
    if index < 0 or index >= len(_cache) or (time.time() - _scan_at > SCAN_TTL_SECONDS):
        raise IndexError("That scan is old. Tap Smart Scan again.")
    item = _cache[index]
    cx, cy = item["center"]
    hwnd = item.get("hwnd") or 0
    if hwnd and not item.get("desktop") and not force_double:
        try:
            if int(window_control.foreground_hwnd() or 0) != hwnd:
                window_control.bring_to_front(hwnd)
                time.sleep(0.4)
        except Exception:
            pass
    is_desktop = bool(item.get("desktop")) or (item.get("window_title") or "").strip().lower() in ("desktop", "program manager")
    if is_desktop or force_double:
        # Desktop icon/folder/file: double-click opens it (single
        # click only selects). Invoke would only SELECT some icons.
        # force_double = owner's explicit Double mode for Explorer
        # files etc. Move, settle briefly, then a real double-click.
        input_control.move_to(cx, cy)
        time.sleep(0.05)
        input_control.click("left", 2)
        return item
    if uia.invoke_item(item) and not item["is_field"]:
        return item
    # Fields (and invoke failures): real mouse click so the cursor
    # lands inside / on the spot.
    input_control.move_to(cx, cy)
    input_control.click("left", 1)
    return item
