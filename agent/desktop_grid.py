"""Desktop icons via folder enumeration + icon grid (v3.7).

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

from . import tasks

_SYSTEM_ICONS = {"recycle bin", "this pc", "my computer",
                 "network", "control panel", "user's files"}
_SKIP_FILES = {"desktop.ini"}
_STRIP_EXTS = (".lnk", ".url", ".website")


def desktop_dirs():
    """Existing Desktop folders: user, OneDrive, Public (deduped)."""
    home = os.path.expanduser("~")
    public = os.environ.get("PUBLIC", r"C:\Users\Public")
    onedrive = os.environ.get("OneDrive") or os.path.join(home, "OneDrive")
    dirs, seen = [], set()
    for path in (os.path.join(home, "Desktop"),
                 os.path.join(onedrive, "Desktop"),
                 os.path.join(public, "Desktop")):
        try:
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
    items = []
    for folder in desktop_dirs():
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            if entry.name.lower() in _SKIP_FILES:
                continue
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
        if len(col_counts) >= 2 and col_counts.get(0, 0) >= 3:
            rows_per_col = col_counts[0]

    def cell_of(center):
        col = max(0, round((center[0] - origin_x) / spacing_x))
        row = max(0, round((center[1] - origin_y) / spacing_y))
        return col, row

    # --- match folder items to detected positions by name ---
    by_name = {}
    for it in anchors:
        key = (it.get("name_raw") or it["name"]).strip().lower()
        by_name.setdefault(key, []).append(it)
        short = it["name"].strip().lower().rstrip("…")
        if short != key:
            by_name.setdefault(short, []).append(it)
    occupied, matched_anchor_ids = set(), set()
    result, unmatched = [], []
    for item in folder:
        queue = by_name.get(item["name"].strip().lower()) or []
        anchor = next((a for a in queue
                       if id(a) not in matched_anchor_ids), None)
        if anchor is None:
            unmatched.append(item)
            continue
        matched_anchor_ids.add(id(anchor))
        occupied.add(cell_of(anchor["center"]))
        result.append(_scan_item(item["name"], anchor["rect"],
                                 anchor["center"]))
    # System icons (Recycle Bin / This PC / ...) are not folder
    # items: keep their UIA position, reserve their cell.
    for anchor in anchors:
        name = (anchor.get("name_raw") or anchor["name"]).strip()
        if id(anchor) in matched_anchor_ids:
            continue
        if name.lower() in _SYSTEM_ICONS:
            matched_anchor_ids.add(id(anchor))
            occupied.add(cell_of(anchor["center"]))
            result.append(_scan_item(name, anchor["rect"],
                                     anchor["center"]))
    # --- fill remaining cells column-major with missed items ---
    col = row = 0
    for item in unmatched:
        while (col, row) in occupied:
            row += 1
            if row >= rows_per_col:
                row, col = 0, col + 1
        occupied.add((col, row))
        cx = int(origin_x + col * spacing_x)
        cy = int(origin_y + row * spacing_y)
        rect = (int(cx - cell_w / 2), int(cy - cell_h / 2),
                int(cx + cell_w / 2), int(cy + cell_h / 2))
        result.append(_scan_item(item["name"], rect, (cx, cy)))
        row += 1
        if row >= rows_per_col:
            row, col = 0, col + 1
    tasks.log(f"Desktop scan: {len(folder)} folder items, "
              f"{len(anchors)} UIA anchors, {len(unmatched)} filled "
              f"by grid, {len(result)} icons marked")
    return result


def _scan_item(name, rect, center):
    return {
        "name": name[:29] + "…" if len(name) > 30 else name,
        "name_raw": name, "type": "ListItem",
        "rect": tuple(rect), "center": tuple(center),
        "is_field": False, "runtime_id": (), "hwnd": 0,
        "window_title": "Desktop", "priority": 3, "desktop": True,
    }
