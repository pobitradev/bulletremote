"""Desktop icons via folder enumeration + icon grid (v3.8).

UI Automation alone misses some desktop icons (Pobitra's whole
third column never got numbers, v3.1-v3.6). So Smart Scan now:

1. Enumerates the Desktop folders (user, Public, OneDrive) - every
   file / folder / shortcut Explorer can show is in that list.
2. Calibrates the icon grid (origin + spacing) from the desktop
   icons UIA *did* detect, matching them to folder items by name.
3. Explorer arranges icons column-major (top to bottom, then the
   next column), so folder items UIA missed fill the remaining
   grid cells in that order - the missing column gets numbers.
4. System icons that are not folder items (Recycle Bin, This PC)
   are kept from UIA at their detected positions.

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


def _clusters(values, tol=42):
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


def build_desktop_items(uia_items, screen_w, screen_h):
    """Complete desktop item list for Smart Scan.

    uia_items: desktop items UIA detected (dicts with name/center/
    rect). Returns scan-item dicts for EVERY desktop icon, or
    uia_items unchanged when folder enumeration finds nothing
    (non-Windows / no Desktop folder - UIA remains the fallback).
    """
    folder = folder_items()
    if not folder:
        return uia_items
    anchors = [it for it in uia_items
               if (it.get("name_raw") or it.get("name") or "").strip()
               and (it.get("name") or "").lower() != "desktop icon"]
    # --- calibrate grid from detected icons ---
    if anchors:
        cols = _clusters([it["center"][0] for it in anchors])
        rows = _clusters([it["center"][1] for it in anchors])
        origin_x, origin_y = cols[0], rows[0]
        spacing_x = _spacing(cols, 104)
        spacing_y = _spacing(rows, 104)
        widths = [it["rect"][2] - it["rect"][0] for it in anchors]
        heights = [it["rect"][3] - it["rect"][1] for it in anchors]
        cell_w = max(56, min(110, statistics.median(widths)))
        cell_h = max(56, min(120, statistics.median(heights)))
    else:
        origin_x = origin_y = 52
        spacing_x = spacing_y = 104
        cell_w, cell_h = 84, 96
    # Rows that fit above the taskbar (~56px reserved at bottom).
    fit_rows = int((screen_h - 56 - origin_y) // spacing_y) + 1
    rows_per_col = max(1, fit_rows)
    if anchors:
        # If icons spill into a second column, the first column is
        # full: its anchor count IS the rows-per-column (taskbar /
        # scaling make the geometric fit overestimate).
        col_counts = {}
        for it in anchors:
            c = round((it["center"][0] - origin_x) / spacing_x)
            col_counts[c] = col_counts.get(c, 0) + 1
        if len(col_counts) >= 2 and max(col_counts.values()) >= 3:
            # Fullest detected column = rows per column (the first
            # column may itself be partially detected).
            rows_per_col = max(col_counts.values())

    def cell_of(center):
        col = max(0, round((center[0] - origin_x) / spacing_x))
        row = max(0, round((center[1] - origin_y) / spacing_y))
        return col, row

    # --- v3.8 ROOT-CAUSE FIX: keep EVERY UIA-detected icon ---
    # v3.7 built the result from folder items + system icons only
    # and silently DROPPED UIA icons whose name was not in the
    # folder list (redirected Desktop / name mismatch) - that is
    # why whole columns kept losing their numbers. Now UIA icons
    # are the base (exact positions), and folder items UIA missed
    # only ADD grid-filled numbers. Nothing detected is dropped.
    # v3.9 STRICT ONE MARKER PER ICON: UIA often reports the same
    # desktop icon 2-3 times (icon + label + group wrapper, sometimes
    # with different names/types). Merge by grid CELL: keep only the
    # best representative per cell (named, icon-typed, largest rect).
    def _anchor_rank(it):
        l, t, r, b = it["rect"]
        named = bool((it.get("name_raw") or "").strip())
        icon_typed = it.get("type") in ("ListItem", "DataItem",
                                        "Custom", "Group", "Pane",
                                        "Button", "Hyperlink")
        label_like = it.get("type") in ("Text", "Image")
        return (named, icon_typed, not label_like, (r - l) * (b - t))
    best_by_cell = {}
    for it in uia_items:
        if not it.get("center"):
            continue
        cell = cell_of(it["center"])
        cur = best_by_cell.get(cell)
        if cur is None or _anchor_rank(it) > _anchor_rank(cur):
            best_by_cell[cell] = it
    result, occupied = [], set(best_by_cell)
    anchors = [best_by_cell[c] for c in sorted(
        best_by_cell, key=lambda c: (c[0], c[1]))]
    for anchor in anchors:
        result.append(dict(anchor))
    anchor_names = {}
    for anchor in anchors:
        for key in ((anchor.get("name_raw") or "").strip().lower(),
                    (anchor.get("name") or "").strip().lower()
                    .rstrip("…")):
            if key:
                anchor_names[key] = anchor_names.get(key, 0) + 1
    unmatched = []
    for item in folder:
        key = item["name"].strip().lower()
        if anchor_names.get(key, 0) > 0:
            anchor_names[key] -= 1  # already marked at exact spot
        else:
            unmatched.append(item)
    # --- fill remaining cells column-major with missed items ---
    col = row = 0
    max_col = max(0, int((screen_w - origin_x) // spacing_x))
    for item in unmatched:
        while (col, row) in occupied:
            row += 1
            if row >= rows_per_col:
                row, col = 0, col + 1
        if col > max_col:
            break  # no visible cell left; logged below
        occupied.add((col, row))
        cx = int(origin_x + col * spacing_x)
        cy = int(origin_y + row * spacing_y)
        rect = (int(cx - cell_w / 2), int(cy - cell_h / 2),
                int(cx + cell_w / 2), int(cy + cell_h / 2))
        result.append(_scan_item(item["name"], rect, (cx, cy)))
        row += 1
        if row >= rows_per_col:
            row, col = 0, col + 1
    tasks.log(f"Desktop scan: {len(folder)} folder items from "
              f"{len(desktop_dirs())} folder(s), {len(anchors)} UIA "
              f"anchors kept, {len(unmatched)} filled by grid, "
              f"{len(result)} icons marked")
    return result


def _scan_item(name, rect, center):
    return {
        "name": name[:29] + "…" if len(name) > 30 else name,
        "name_raw": name, "type": "ListItem",
        "rect": tuple(rect), "center": tuple(center),
        "is_field": False, "runtime_id": (), "hwnd": 0,
        "window_title": "Desktop", "priority": 3, "desktop": True,
    }
