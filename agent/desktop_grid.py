"""Desktop icons via GRID CELLS ONLY (v4.3).

Fundamental change after repeated duplicate/missing markers
(v3.1-v3.9): the UIA desktop element list is NOT used for
marking at all. UIA reports the same icon several times
(icon + label + wrapper) and misses others, so any merge of
that list produces duplicates in one column and gaps in
another. Instead:

1. COUNT the icons: Desktop-folder items (registry / user /
   Public / OneDrive) + system icons present (Recycle Bin /
   This PC, detected by name in UIA; estimated as 2 when UIA
   names none and the folder count alone would be short).
2. CALIBRATE the grid (origin + spacing) from UIA-detected
   icon centres - geometry only, never the element list.
3. MARK exactly one number per grid cell, column-major
   (top to bottom, then next column - Explorer's order).
   One marker per cell by construction: duplicates are
   impossible, and no column can be skipped.

Tap = double-click at the cell centre (smart_scan.click_cached).
Pure filesystem + geometry: no other-process access of any kind.
"""
import os
import statistics
import sys

from . import tasks

_SYSTEM_ICONS = {"recycle bin", "this pc", "my computer",
                 "network", "control panel", "user's files"}
_SKIP_FILES = {"desktop.ini"}
_STRIP_EXTS = (".lnk", ".url", ".website")


def _registry_desktop_dirs():
    """Real Desktop path(s) from the registry (v3.8).

    Root cause of missing icons: the Desktop is often REDIRECTED
    (OneDrive Known Folder Move, or a custom location) so
    ~/Desktop is empty/partial while Explorer shows icons from
    elsewhere. The registry knows the true path - ask it first.
    """
    paths = []
    if sys.platform != "win32":
        return paths
    try:
        import winreg
    except Exception:
        return paths
    queries = [
        (winreg.HKEY_CURRENT_USER,
         r"Software\Microsoft\Windows\CurrentVersion\Explorer"
         r"\User Shell Folders", "Desktop"),
        (winreg.HKEY_CURRENT_USER,
         r"Software\Microsoft\Windows\CurrentVersion\Explorer"
         r"\Shell Folders", "Desktop"),
        (winreg.HKEY_LOCAL_MACHINE,
         r"Software\Microsoft\Windows\CurrentVersion\Explorer"
         r"\User Shell Folders", "Common Desktop"),
        (winreg.HKEY_LOCAL_MACHINE,
         r"Software\Microsoft\Windows\CurrentVersion\Explorer"
         r"\Shell Folders", "Common Desktop"),
    ]
    for hive, key, value in queries:
        try:
            with winreg.OpenKey(hive, key) as k:
                raw, _kind = winreg.QueryValueEx(k, value)
            if raw:
                paths.append(os.path.expandvars(str(raw)))
        except Exception:
            continue
    return paths


def desktop_dirs():
    """Existing Desktop folders: registry first, then every known
    location (user, OneDrive consumer/commercial, Public), deduped."""
    home = os.path.expanduser("~")
    public = os.environ.get("PUBLIC", r"C:\Users\Public")
    candidates = list(_registry_desktop_dirs())
    candidates.append(os.path.join(home, "Desktop"))
    for env in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        base = os.environ.get(env)
        if base:
            candidates.append(os.path.join(base, "Desktop"))
    candidates.append(os.path.join(home, "OneDrive", "Desktop"))
    profile = os.environ.get("USERPROFILE")
    if profile:
        candidates.append(os.path.join(profile, "Desktop"))
    candidates.append(os.path.join(public, "Desktop"))
    dirs, seen = [], set()
    for path in candidates:
        try:
            path = os.path.expandvars(path)
            key = os.path.normcase(os.path.realpath(path))
        except OSError:
            continue
        if key not in seen and os.path.isdir(path):
            seen.add(key)
            dirs.append(path)
    return dirs


def _display_name(filename):
    low = filename.lower()
    for ext in _STRIP_EXTS:
        if low.endswith(ext):
            return filename[: -len(ext)]
    return filename


def folder_items():
    """[{name, path}] for every item on the Desktop folders.

    Sorted by display name (Explorer's usual auto-arrange order),
    which is also the column-major fill order for missed icons.
    """
    items, seen_paths = [], set()
    for folder in desktop_dirs():
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            if entry.name.lower() in _SKIP_FILES:
                continue
            try:
                real = os.path.normcase(os.path.realpath(entry.path))
            except OSError:
                real = os.path.normcase(entry.path)
            if real in seen_paths:
                continue
            seen_paths.add(real)
            items.append({"name": _display_name(entry.name),
                          "path": entry.path})
    items.sort(key=lambda it: it["name"].lower())
    return items


def _clusters(values, tol=34):
    """Sorted cluster centres of near-equal coordinates."""
    centres = []
    for v in sorted(values):
        if centres and v - centres[-1][-1] <= tol:
            centres[-1].append(v)
        else:
            centres.append([v])
    return [statistics.median(c) for c in centres]


def _spacing(centres, fallback):
    diffs = [b - a for a, b in zip(centres, centres[1:])
             if 40 <= b - a <= 260]
    return statistics.median(diffs) if diffs else fallback


_SYSTEM_ORDER = ("recycle bin", "this pc", "my computer",
                 "network", "control panel", "user's files")
_SYSTEM_LABELS = {"recycle bin": "Recycle Bin", "this pc": "This PC",
                  "my computer": "This PC", "network": "Network",
                  "control panel": "Control Panel",
                  "user's files": "User's Files"}


def _system_icon_names(uia_items):
    """System icons present, by NAME only (positions ignored)."""
    found = set()
    for it in uia_items:
        name = (it.get("name_raw") or it.get("name") or "") \
            .strip().lower()
        if name in _SYSTEM_ICONS:
            found.add(name)
    return [_SYSTEM_LABELS[n] for n in _SYSTEM_ORDER if n in found]


def _filter_icon_anchors(uia_items, screen_w, screen_h):
    """Clean icon-level anchors for grid geometry (v4.3).

    UIA reports each icon several times: the icon element plus its
    name label (Text) and picture (Image) below/inside it. Label
    centres sit ~half a cell below the icon centre, so letting
    them into calibration splits one grid row into two bands and
    shrinks the measured row spacing. When real container/icon
    elements exist, Text/Image sub-elements are dropped; they are
    kept only as a last resort when nothing else was detected.
    """
    raw = [it for it in uia_items
           if it.get("center")
           and 0 <= it["center"][0] < screen_w
           and 0 <= it["center"][1] < screen_h
           and (it.get("name_raw") or it.get("name") or "").strip()]
    containers = [it for it in raw
                  if it.get("type") not in ("Text", "Image")]
    return containers if len(containers) >= 2 else raw


def _calibrate(uia_items, screen_w, screen_h):
    """Grid origin/spacing/cell size from UIA icon centres.

    Geometry only: the element list itself is never marked.
    Falls back to standard Windows icon metrics when UIA
    detected nothing usable.
    """
    anchors = _filter_icon_anchors(uia_items, screen_w, screen_h)
    if not anchors:
        return 52, 52, 104, 104, 84, 96
    cols = _clusters([it["center"][0] for it in anchors])
    rows = _clusters([it["center"][1] for it in anchors])
    origin_x, origin_y = cols[0], rows[0]
    spacing_x = _spacing(cols, 0)
    spacing_y = _spacing(rows, 0)
    # One detected column/row gives no spacing on that axis:
    # borrow the other axis, else standard metrics.
    if not spacing_x:
        spacing_x = spacing_y or 104
    if not spacing_y:
        spacing_y = spacing_x or 104
    widths = [it["rect"][2] - it["rect"][0] for it in anchors
              if it.get("rect")]
    heights = [it["rect"][3] - it["rect"][1] for it in anchors
               if it.get("rect")]
    cell_w = max(56, min(110, int(spacing_x) - 8,
                         statistics.median(widths) if widths else 84))
    cell_h = max(56, min(120, int(spacing_y) - 8,
                         statistics.median(heights) if heights else 96))
    return origin_x, origin_y, spacing_x, spacing_y, cell_w, cell_h


def build_desktop_items(uia_items, screen_w, screen_h):
    """One scan item per desktop grid cell, column-major (v4.0).

    Count = folder items + system icons present (estimated 2 -
    Recycle Bin + This PC - when UIA names none). UIA desktop
    elements are used ONLY to calibrate grid geometry and to
    name system icons; they are never marked themselves, so
    duplicate markers are impossible by construction.
    """
    folder = folder_items()
    system = _system_icon_names(uia_items)
    if not system and folder:
        # UIA named no system icon; Recycle Bin + This PC are
        # almost always shown, and the folder count alone would
        # be short by those two cells.
        system = ["Recycle Bin", "This PC"]
    names = system + [it["name"] for it in folder]
    if not names:
        return []
    (origin_x, origin_y, spacing_x, spacing_y,
     cell_w, cell_h) = _calibrate(uia_items, screen_w, screen_h)
    # Rows that fit above the taskbar (~56px reserved at bottom);
    # e.g. 1080p, origin ~52, spacing ~140 -> 7 rows.
    # Estimate the actual occupied row count from robustly clustered
    # UIA centres. UIA exposes icon, label and wrapper rectangles; using
    # their raw count/median spacing used to split one row into several
    # bands and shift every subsequent column. The grid is column-major.
    anchors = _filter_icon_anchors(uia_items, screen_w, screen_h)
    y_centres = _clusters([it["center"][1] for it in anchors], tol=34)
    rows_per_col = len(y_centres)
    if rows_per_col < 2:
        rows_per_col = max(1, int((screen_h - 56 - origin_y)
                                  // spacing_y) + 1)
    # A centre is valid only while the complete cell remains onscreen.
    max_col = max(0, int((screen_w - 24 - origin_x) // spacing_x))
    result = []
    capacity = (max_col + 1) * rows_per_col
    if len(names) > capacity:
        tasks.log(f"Desktop grid capacity {capacity} < item count {len(names)}; "
                  "using conservative screen-fit spacing")
    for index, name in enumerate(names[:capacity]):
        col, row = divmod(index, rows_per_col)
        cx = int(origin_x + col * spacing_x)
        cy = int(origin_y + row * spacing_y)
        rect = (int(cx - cell_w / 2), int(cy - cell_h / 2),
                int(cx + cell_w / 2), int(cy + cell_h / 2))
        item = _scan_item(name, rect, (cx, cy))
        item["cell"] = (col, row)
        result.append(item)
    tasks.log(f"Desktop grid scan: {len(folder)} folder items from "
              f"{len(desktop_dirs())} folder(s) + {len(system)} "
              f"system = {len(names)} icons, {rows_per_col} "
              f"rows/col, {len(result)} cells marked")
    return result


def _scan_item(name, rect, center):
    return {
        "name": name[:29] + "…" if len(name) > 30 else name,
        "name_raw": name, "type": "ListItem",
        "rect": tuple(rect), "center": tuple(center),
        "is_field": False, "runtime_id": (), "hwnd": 0,
        "window_title": "Desktop", "priority": 3, "desktop": True,
    }
