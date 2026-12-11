"""Inline keyboards for the BulletRemote live control card.

The card is ONE photo message: live screen on top, buttons below.
Navigation only swaps the keyboard (edit_reply_markup) + caption, so
the screen photo on top never disappears.

v3.9 COMPACT MENUS: every keyboard is at most ~5 rows so the PC
screen photo stays big and visible on the phone. Extras that used
to stack into giant keyboards (mouse step/speed/scroll/zone, D-Pad
media keys, long app/window/name lists) now live on sub-pages or
paginated lists - every function is still reachable, nothing was
removed.
"""
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

B = InlineKeyboardButton


def _live_row(live_on=True):
    """v4.8 (Pobitra): Live ON/OFF + Refresh at the VERY TOP of
    every main control keyboard, so he can always see/toggle the
    live screen and instantly refresh to the current PC state."""
    return [B("🔴 Live ON" if live_on else "⚪ Live OFF",
              callback_data="live_toggle"),
            B("🔄 Refresh", callback_data="refresh")]


def _back():
    return [B("⬅️ Back", callback_data="menu")]


def _rows(items, per_row):
    """Chunk a flat button list into rows of `per_row`."""
    return [items[i:i + per_row]
            for i in range(0, len(items), per_row)]


def _page_nav(page, pages, prefix):
    nav = []
    if page > 0:
        nav.append(B("⬅️ Prev", callback_data=f"{prefix}:{page - 1}"))
    if page < pages - 1:
        nav.append(B("Next ➡️", callback_data=f"{prefix}:{page + 1}"))
    return nav


def _clamp_page(page, pages):
    return max(0, min(page, max(1, pages) - 1))


def main_card(live_on=True, update_version=None, resume=False):
    """Simple main card: few buttons only, so the PC screen photo
    shows BIG. Everything else lives in More. Update button still
    sits FIRST when an update is known."""
    # v4.8: Live + Refresh first row, always. Resume/Update below.
    rows = [_live_row(live_on)]
    if resume:
        rows.append([B("▶️ Resume Live", callback_data="resume_live")])
    elif update_version:
        rows.append([B(f"🆕 Update to v{update_version}",
                       callback_data="update")])
    rows += [
        [B("🎯 Smart Scan", callback_data="smart_scan"),
         B("🔎 Region Scan", callback_data="region_menu")],
        [B("⌨️ Type", callback_data="type_text"),
         B("🖱️ Mouse", callback_data="mouse")],
        [B("⚡ Shortcuts", callback_data="shortcuts"),
         B("⚙️ Settings / More", callback_data="more")],
    ]
    return InlineKeyboardMarkup(rows)


# Shortcuts, 10 per page, most-used first (v3.5). v3.9: 3 compact
# columns so a page is 4 rows + one nav/back row.
SHORTCUTS = [
    ("📌 Ctrl+V", "hotkey:ctrl+v"),
    ("📋 Ctrl+C", "hotkey:ctrl+c"),
    ("↩️ Ctrl+Z", "hotkey:ctrl+z"),
    ("🗂️ Win+V Clip", "hotkey:win+v"),
    ("✂️ Ctrl+X", "hotkey:ctrl+x"),
    ("☑️ Ctrl+A", "hotkey:ctrl+a"),
    ("💾 Ctrl+S", "hotkey:ctrl+s"),
    ("🔀 Alt+Tab", "hotkey:alt+tab"),
    ("🖥️ Win+D", "hotkey:win+d"),
    ("Esc", "key:esc"),
    ("⏎ Enter", "key:enter"),
    ("Tab", "key:tab"),
    ("🔍 Ctrl+F", "hotkey:ctrl+f"),
    ("➕ Ctrl+T", "hotkey:ctrl+t"),
    ("✖️ Ctrl+W", "hotkey:ctrl+w"),
    ("📁 Win+E", "hotkey:win+e"),
    ("🔒 Win+L", "hotkey:win+l"),
    ("❌ Alt+F4", "hotkey:alt+f4"),
    ("⚙️ Task Mgr", "hotkey:ctrl+shift+esc"),
    ("📷 PrtSc", "key:printscreen"),
]
SHORTCUTS_PAGE_SIZE = 10


def shortcuts_menu(page=0, in_scan=False, live_on=True):
    """Preset shortcuts + typed-command entry (v4.7).

    In Scan mode the persistent scan controls stay at the bottom
    (page shrinks to 9 so the keyboard stays <=5 rows)."""
    size = 6 if in_scan else 9
    pages = max(1, (len(SHORTCUTS) + size - 1) // size)
    page = _clamp_page(page, pages)
    items = SHORTCUTS[page * size:(page + 1) * size]
    rows = [_live_row(live_on)] + _rows(
        [B(label, callback_data=cb) for label, cb in items], 3)
    rows.append(_page_nav(page, pages, "shortcuts_page")
                + [B("⌨️ Type: ctrl+v", callback_data="shortcut_type")])
    if in_scan:
        rows.append(_scan_controls_row())
    else:
        rows[-1] += _back()
    return InlineKeyboardMarkup(rows[:5])


def _scan_controls_row(region=None):
    """Persistent Scan-mode controls (v4.7): always reachable."""
    return [B("🎯 Smart Scan", callback_data="smart_scan"),
            B("🔎 Region Scan",
              callback_data="region_again" if region else "region_menu"),
            B("🎮 D-Pad", callback_data="scan_dpad"),
            B("⌨️ Type", callback_data="type_text")]


def more_menu(live_on=True):
    """Everything secondary; Live+Refresh on top (v4.8)."""
    return InlineKeyboardMarkup([
        _live_row(live_on),
        [B("🚀 Apps", callback_data="apps"),
         B("🌐 Browser", callback_data="browser"),
         B("📱 This App", callback_data="this_app"),
         B("🎮 D-Pad", callback_data="keys")],
        [B("🪟 Windows", callback_data="windows"),
         B("🔍 Zoom", callback_data="zoom_menu"),
         B("🧭 Navigate", callback_data="navigate"),
         B("↕️ Scroll", callback_data="scroll_menu")],
        [B("📊 Status", callback_data="live_status"),
         B("🐍 Scripts", callback_data="scripts"),
         B("🖥️ System", callback_data="system"),
         B("🔌 Power", callback_data="power")],
        [B("🔧 Settings", callback_data="settings"),
         B("⬆️ Update", callback_data="update")] + _back(),
    ])


ZOOM_LABELS = [("full", "🖥️ Full"), ("top", "⬆️ Top"),
               ("bottom", "⬇️ Bottom"), ("left", "⬅️ Left"),
               ("right", "➡️ Right"), ("center", "🎯 Center"),
               ("window", "🪟 Window")]


def zoom_menu(current="full"):
    btns = [B(("✅ " if key == current else "") + label,
              callback_data=f"zoom:{key}")
            for key, label in ZOOM_LABELS]
    return InlineKeyboardMarkup(_rows(btns, 3) + [_back()])


def type_menu(in_scan=False, region=None, live_on=True):
    """Shown while waiting for typed text - big Enter always available.
    In Scan mode the persistent scan controls stay (v4.7)."""
    rows = [
        _live_row(live_on),
        [B("✅ Search / Enter", callback_data="enter_ok")],
        [B("⌨️ Send text + Enter", callback_data="type_mode_enter"),
         B("⌨️ Send text only", callback_data="type_mode_plain")],
    ]
    rows.append(_scan_controls_row(region) if in_scan else _back())
    return InlineKeyboardMarkup(rows)


def type_done_menu(in_scan=False, region=None, live_on=True):
    rows = [
        _live_row(live_on),
        [B("✅ Search / Enter", callback_data="enter_ok")],
        [B("⌨️ Type more", callback_data="type_text"),
         B("📱 This App", callback_data="this_app")],
    ]
    rows.append(_scan_controls_row(region) if in_scan else _back())
    return InlineKeyboardMarkup(rows)


def error_menu():
    return InlineKeyboardMarkup([
        [B("🔄 Retry", callback_data="retry")],
        _back(),
    ])


def browser_app_menu():
    """Compact (v3.9): all browser actions in 5 rows."""
    return InlineKeyboardMarkup([
        [B("✅ Enter", callback_data="enter_ok"),
         B("🔗 Address", callback_data="ctx:b_addr"),
         B("🔍 Find", callback_data="ctx:b_find")],
        [B("⬅️ Back", callback_data="ctx:b_back"),
         B("➡️ Fwd", callback_data="ctx:b_fwd"),
         B("🔄 Reload", callback_data="ctx:b_reload")],
        [B("➕ New Tab", callback_data="ctx:b_newtab"),
         B("✖️ Close Tab", callback_data="ctx:b_closetab"),
         B("⬅️ Prev Tab", callback_data="ctx:b_prevtab"),
         B("➡️ Next Tab", callback_data="ctx:b_nexttab")],
        [B("➖ Zoom -", callback_data="ctx:b_zoomout"),
         B("➕ Zoom +", callback_data="ctx:b_zoomin"),
         B("⭐ Bookmarks", callback_data="ctx:b_bookmarks")],
        [B("🎯 Scan", callback_data="smart_scan"),
         B("👆 By Name", callback_data="click_name"),
         B("⌨️ Type", callback_data="type_text")] + _back(),
    ])


def explorer_app_menu():
    """Compact (v3.9): all Explorer actions in 5 rows."""
    return InlineKeyboardMarkup([
        [B("✅ Open", callback_data="enter_ok"),
         B("⬅️ Back", callback_data="ctx:e_back"),
         B("⬆️ Up", callback_data="ctx:e_up"),
         B("📍 Address", callback_data="ctx:e_addr")],
        [B("📁 Downloads", callback_data="nav:folder:Downloads"),
         B("📁 Desktop", callback_data="nav:folder:Desktop"),
         B("📁 Documents", callback_data="nav:folder:Documents")],
        [B("➕ New Folder", callback_data="ctx:e_newfolder"),
         B("✏️ Rename", callback_data="ctx:e_rename"),
         B("🗑️ Delete", callback_data="ctx:e_delete_ask")],
        [B("📋 Copy", callback_data="ctx:e_copy"),
         B("📌 Paste", callback_data="ctx:e_paste"),
         B("👆 By Name", callback_data="click_name")],
        [B("🎯 Scan", callback_data="smart_scan"),
         B("🎮 D-Pad", callback_data="keys"),
         B("⌨️ Type", callback_data="type_text")] + _back(),
    ])


def generic_app_menu():
    return InlineKeyboardMarkup([
        [B("✅ Enter / OK", callback_data="enter_ok")],
        [B("➖ Minimize", callback_data="win_min"),
         B("🗖 Maximize", callback_data="win_max"),
         B("✖️ Close", callback_data="win_close_ask")],
        [B("🎯 Smart Scan", callback_data="smart_scan"),
         B("👆 Click by Name", callback_data="click_name")],
        [B("⌨️ Type", callback_data="type_text"),
         B("🎮 D-Pad", callback_data="keys"),
         B("🖱️ Mouse", callback_data="mouse")],
        _back(),
    ])


def stopped_card():
    return InlineKeyboardMarkup([
        [B("🔴 Start Live", callback_data="live_toggle"),
         B("🔄 Refresh", callback_data="refresh")],
        [B("🔧 Settings", callback_data="settings"),
         B("⬆️ Update", callback_data="update")],
    ])


# v3.9: smaller pages so keyboards stay ~5 rows; paging covers all.
APPS_PAGE_SIZE = 6       # 3 rows of 2 + 2 control rows
PROJECTS_PAGE_SIZE = 6
LIST_PAGE_SIZE = 6


def apps_menu(apps, page=0, pages=1):
    """One tap opens the app. Paged; Refresh rescans the PC."""
    page = _clamp_page(page, pages)
    start = page * APPS_PAGE_SIZE
    btns = []
    for i, a in enumerate(apps[start:start + APPS_PAGE_SIZE], start):
        dot = "🟢" if a.get("running") else "⚪"
        label = a["name"] if len(a["name"]) <= 24 else a["name"][:23] + "…"
        btns.append(B(f"{a.get('emoji','🚀')} {label} {dot}",
                      callback_data=f"app:{i}"))
    rows = _rows(btns, 2)
    rows.append(_page_nav(page, pages, "apps_page")
                + [B("🔄 Refresh", callback_data="apps_refresh")])
    rows.append([B("🐍 Projects", callback_data="projects"),
                 B("⏹️ Close app", callback_data="apps_close")] + _back())
    return InlineKeyboardMarkup(rows)


def projects_menu(projects, page=0, pages=1):
    """Python projects: tap runs the entry file in background."""
    page = _clamp_page(page, pages)
    start = page * PROJECTS_PAGE_SIZE
    btns = []
    for i, p in enumerate(projects[start:start + PROJECTS_PAGE_SIZE], start):
        label = p["name"] if len(p["name"]) <= 24 else p["name"][:23] + "…"
        btns.append(B(f"🐍 {label}", callback_data=f"project:{i}"))
    rows = _rows(btns, 2)
    rows.append(_page_nav(page, pages, "projects_page")
                + [B("🔄 Refresh", callback_data="projects_refresh")])
    rows.append([B("🚀 Apps", callback_data="apps")] + _back())
    return InlineKeyboardMarkup(rows)


def apps_close_menu(apps, page=0):
    running = [(i, a) for i, a in enumerate(apps) if a.get("running")]
    pages = max(1, (len(running) + LIST_PAGE_SIZE - 1) // LIST_PAGE_SIZE)
    page = _clamp_page(page, pages)
    chunk = running[page * LIST_PAGE_SIZE:(page + 1) * LIST_PAGE_SIZE]
    btns = [B(f"⏹ {a['name']}", callback_data=f"app_close_ask:{i}")
            for i, a in chunk]
    rows = _rows(btns, 2) if btns else [
        [B("(no listed app is running)", callback_data="apps")]]
    rows.append(_page_nav(page, pages, "apps_close_page")
                + [B("⬅️ Back", callback_data="apps")])
    return InlineKeyboardMarkup(rows)


def scripts_menu(labels, page=0):
    pages = max(1, (len(labels) + LIST_PAGE_SIZE - 1) // LIST_PAGE_SIZE)
    page = _clamp_page(page, pages)
    start = page * LIST_PAGE_SIZE
    btns = [B(f"▶️ {label}", callback_data=f"script:{i}")
            for i, label in enumerate(
                labels[start:start + LIST_PAGE_SIZE], start)]
    rows = _rows(btns, 2)
    rows.append(_page_nav(page, pages, "scripts_page")
                + [B("▶️ Running", callback_data="scripts_running")])
    rows.append(_back())
    return InlineKeyboardMarkup(rows)


QUICK_SITES = [
    ("🔍 Google", "google", "https://www.google.com"),
    ("▶️ YouTube", "youtube", "https://www.youtube.com"),
    ("📘 Facebook", "facebook", "https://www.facebook.com"),
    ("✉️ Gmail", "gmail", "https://mail.google.com"),
]


def browser_menu():
    return InlineKeyboardMarkup([
        [B(QUICK_SITES[0][0], callback_data="url:google"),
         B(QUICK_SITES[1][0], callback_data="url:youtube"),
         B(QUICK_SITES[2][0], callback_data="url:facebook"),
         B(QUICK_SITES[3][0], callback_data="url:gmail")],
        [B("🔗 Custom URL", callback_data="url_custom"),
         B("🌐 Chrome + address", callback_data="nav:chrome_addr")],
        [B("➕ New Tab", callback_data="nav:tab_new"),
         B("✖️ Close Tab", callback_data="nav:tab_close"),
         B("🔗 Address Bar", callback_data="nav:tab_address")],
        _back(),
    ])


def keys_menu(live_on=True):
    """Compact D-pad; Live+Refresh on top (v4.8). Media/volume/
    Ctrl combos live on the More Keys sub-page."""
    return InlineKeyboardMarkup([
        _live_row(live_on),
        [B("⬅️", callback_data="key:left"),
         B("⬆️", callback_data="key:up"),
         B("➡️", callback_data="key:right")],
        [B("Esc", callback_data="key:esc"),
         B("⏎ Enter", callback_data="key:enter"),
         B("Tab", callback_data="key:tab")],
        [B("⌫ Back", callback_data="key:backspace"),
         B("⬇️", callback_data="key:down"),
         B("Space", callback_data="key:space")],
        [B("➕ More Keys", callback_data="keys_more")] + _back(),
    ])


def keys_more_menu():
    """D-Pad extras sub-page (v3.9): nothing removed, just moved."""
    return InlineKeyboardMarkup([
        [B("Alt+Tab", callback_data="hotkey:alt+tab"),
         B("Win", callback_data="key:win"),
         B("F5 Refresh", callback_data="key:f5")],
        [B("Ctrl+C", callback_data="hotkey:ctrl+c"),
         B("Ctrl+V", callback_data="hotkey:ctrl+v"),
         B("Ctrl+A", callback_data="hotkey:ctrl+a"),
         B("Ctrl+Z", callback_data="hotkey:ctrl+z")],
        [B("🔉 Vol -", callback_data="key:volumedown"),
         B("🔊 Vol +", callback_data="key:volumeup"),
         B("🔇 Mute", callback_data="key:volumemute")],
        [B("⏮️ Prev", callback_data="key:prevtrack"),
         B("▶️ Play/Pause", callback_data="key:playpause"),
         B("⏭️ Next", callback_data="key:nexttrack")],
        [B("⚡ Shortcuts", callback_data="shortcuts"),
         B("⬅️ D-Pad", callback_data="keys")],
    ])


MOUSE_STEPS = (5, 15, 40, 120, 300)
MOUSE_STEP_LABELS = {5: "Fine 5", 15: "Small 15", 40: "Med 40",
                     120: "Large 120", 300: "Huge 300"}
MOUSE_SPEEDS = ("slow", "normal", "fast")


def mouse_menu(step=40, speed="normal", dragging=False, live_on=True):
    """Compact gesture mouse pad (v3.9).

    3x3 direction pad + Click, one Double/Right/Drag row, then
    Settings/Back - 5 rows total so the PC screen stays visible.
    Step size, glide speed, scroll, zones, repeat and Click by
    Name live on the Mouse Settings sub-page.
    """
    if step not in MOUSE_STEPS:
        step = 40
    d = step
    diag = max(1, int(step * 0.72))
    rows = [
        _live_row(live_on),
        [B("↖️", callback_data=f"nudge:{-diag}:{-diag}"),
         B("⬆️", callback_data=f"nudge:0:{-d}"),
         B("↗️", callback_data=f"nudge:{diag}:{-diag}")],
        [B("⬅️", callback_data=f"nudge:{-d}:0"),
         B("🖱️ Click", callback_data="click:left"),
         B("➡️", callback_data=f"nudge:{d}:0")],
        [B("↙️", callback_data=f"nudge:{-diag}:{diag}"),
         B("⬇️", callback_data=f"nudge:0:{d}"),
         B("↘️", callback_data=f"nudge:{diag}:{diag}")],
        [B("🖱️🖱️ Double", callback_data="click:double"),
         B("🖱️ Right", callback_data="click:right"),
         B("🔓 Release" if dragging else "🔒 Drag",
           callback_data="mdrag"),
         B("⚙️ Settings", callback_data="mouse_settings")] + _back(),
    ]
    return InlineKeyboardMarkup(rows)


def mouse_settings_menu(step=40, speed="normal"):
    """Mouse extras sub-page (v3.9): step/speed/scroll/zone/repeat."""
    if step not in MOUSE_STEPS:
        step = 40
    if speed not in MOUSE_SPEEDS:
        speed = "normal"
    speed_labels = {"slow": "🐢 Slow", "normal": "🚶 Normal",
                    "fast": "🚀 Fast"}
    preset = ("fine" if (step, speed) == (5, "slow") else
              "fast" if (step, speed) == (120, "fast") else
              "normal" if (step, speed) == (40, "normal") else "")
    return InlineKeyboardMarkup([
        [B(f"{'✅ ' if preset == k else ''}{label}",
           callback_data=f"mpreset:{k}")
         for k, label in (("fine", "🐢 Fine"), ("normal", "🚶 Normal"),
                          ("fast", "🚀 Fast"))],
        [B(f"{'✅ ' if n == step else ''}{MOUSE_STEP_LABELS[n]}",
           callback_data=f"mstep:{n}") for n in MOUSE_STEPS],
        [B("⬆️ Scroll", callback_data="scroll:up"),
         B("⬇️ Scroll", callback_data="scroll:down"),
         B("↻ ×3", callback_data="mrepeat:3"),
         B("↻ ×5", callback_data="mrepeat:5")],
        [B("↖️ Zone", callback_data="zone:00"),
         B("⏺️ Centre", callback_data="zone:11"),
         B("↘️ Zone", callback_data="zone:22")],
        [B("⬅️ Mouse Pad", callback_data="mouse")],
    ])


def running_scripts_menu(running, page=0):
    pages = max(1, (len(running) + LIST_PAGE_SIZE - 1) // LIST_PAGE_SIZE)
    page = _clamp_page(page, pages)
    chunk = running[page * LIST_PAGE_SIZE:(page + 1) * LIST_PAGE_SIZE]
    btns = [B(f"⏹️ {label[:18]} ({int(secs)}s)",
              callback_data=f"script_stop:{sid}")
            for sid, label, secs in chunk]
    rows = _rows(btns, 2)
    if not rows:
        rows = [[B("(no script is running)", callback_data="scripts")]]
    rows.append(_page_nav(page, pages, "scripts_running_page")
                + [B("🔄 Refresh", callback_data="scripts_running"),
                   B("⬅️ Back", callback_data="scripts")])
    return InlineKeyboardMarkup(rows)


def system_menu():
    return InlineKeyboardMarkup([
        [B("📊 Status", callback_data="status"),
         B("⚙️ Processes", callback_data="processes")],
        [B("📁 Files", callback_data="files"),
         B("📜 Task Log", callback_data="log")],
        _back(),
    ])


def power_menu():
    return InlineKeyboardMarkup([
        [B("🔒 Lock PC", callback_data="power:lock"),
         B("😴 Sleep", callback_data="power:sleep")],
        [B("🔄 Restart", callback_data="power:restart"),
         B("🔴 Shutdown", callback_data="power:shutdown")],
        _back(),
    ])


def settings_menu(interval, auto_clean=True, live_on=True):
    """Live+Refresh on top (v4.8), grouped into 5 rows."""
    return InlineKeyboardMarkup([
        _live_row(live_on),
        [B(f"💓 Heartbeat {interval}s", callback_data="interval_menu"),
         B("🔍 Zoom", callback_data="zoom_menu")],
        [B("📦 Fix Packages", callback_data="fix_packages"),
         B("⬆️ Update Check", callback_data="update")],
        [B("🧹 Clean Chat", callback_data="clean_chat"),
         B(f"🧼 Auto-clean: {'ON' if auto_clean else 'OFF'}",
           callback_data="auto_clean_toggle")],
        [B("🛑 Stop Agent", callback_data="stop_agent")] + _back(),
    ])


def deps_retry_menu(retry_callback="fix_packages", back="menu"):
    """Shown when a package install failed: retry the same action."""
    return InlineKeyboardMarkup([
        [B("🔄 Retry install", callback_data=retry_callback)],
        [B("📦 Fix / Install Packages", callback_data="fix_packages")],
        [B("⬅️ Back", callback_data=back)],
    ])


def interval_menu(current):
    """Variable refresh: movement always sends instantly; this only
    sets how often a STILL screen sends a heartbeat."""
    rows = [[
        B(f"{'✅ ' if current == 8 else ''}💓 Every 8s",
          callback_data="interval:8"),
        B(f"{'✅ ' if current == 10 else ''}💓 Every 10s",
          callback_data="interval:10"),
        B(f"{'✅ ' if current == 15 else ''}💓 Every 15s",
          callback_data="interval:15"),
    ]]
    rows.append([B("⬅️ Back", callback_data="settings")])
    return InlineKeyboardMarkup(rows)


def confirm_menu(action, label="✅ Yes, do it", back="menu"):
    return InlineKeyboardMarkup([
        [B(label, callback_data=action),
         B("❌ No", callback_data=back)],
    ])


def list_menu(items, prefix, back="menu", page=0):
    """Paginated generic list (v3.9): 6 per page, 2 columns."""
    pages = max(1, (len(items) + LIST_PAGE_SIZE - 1) // LIST_PAGE_SIZE)
    page = _clamp_page(page, pages)
    start = page * LIST_PAGE_SIZE
    btns = [B(label, callback_data=f"{prefix}:{i}")
            for i, label in enumerate(
                items[start:start + LIST_PAGE_SIZE], start)]
    rows = _rows(btns, 2)
    nav = []
    if page > 0:
        nav.append(B("⬅️ Prev",
                     callback_data=f"list_page:{prefix}:{page - 1}:{back}"))
    if page < pages - 1:
        nav.append(B("Next ➡️",
                     callback_data=f"list_page:{prefix}:{page + 1}:{back}"))
    rows.append(nav + [B("⬅️ Back", callback_data=back)])
    return InlineKeyboardMarkup(rows)


# --- legacy names kept for compatibility ---
def main_menu(live_on=False):
    return main_card(live_on)


def back_menu():
    return InlineKeyboardMarkup([_back()])


WINDOWS_PAGE_SIZE = 2   # titles are long: 1 per row, 2 per page


def windows_menu(windows, foreground_title="", maximized=False, page=0):
    """Compact (v3.9): front-window controls + paged window list."""
    pages = max(1, (len(windows) + WINDOWS_PAGE_SIZE - 1)
                // WINDOWS_PAGE_SIZE)
    page = _clamp_page(page, pages)
    rows = [
        [B("➖ Minimize", callback_data="win_min"),
         B("🗖 Maximize", callback_data="win_max"),
         B("🗗 Restore", callback_data="win_restore"),
         B("✖️ Close", callback_data="win_close_ask")],
        [B("🖥️ Desktop", callback_data="win_desktop"),
         B("🗂️ Task View", callback_data="win_taskview"),
         B("🔄 Refresh", callback_data="windows")],
    ]
    start = page * WINDOWS_PAGE_SIZE
    for i, (_hwnd, title) in enumerate(
            windows[start:start + WINDOWS_PAGE_SIZE], start):
        mark = "▶️ " if title == foreground_title else ""
        label = title if len(title) <= 42 else title[:41] + "…"
        rows.append([B(f"{mark}{label}", callback_data=f"win_focus:{i}")])
    rows.append(_page_nav(page, pages, "windows_page") + _back())
    return InlineKeyboardMarkup(rows)


CLICK_NAME_PAGE_SIZE = 6


def click_name_menu(groups, page=0):
    """Paginated element buttons (v3.9): flat numbered list, 6/page.

    groups: [(group_label, [(idx, name), ...]), ...] as before;
    numbering stays global across pages.
    """
    flat = [(idx, name) for _label, entries in groups
            for idx, name in entries]
    pages = max(1, (len(flat) + CLICK_NAME_PAGE_SIZE - 1)
                // CLICK_NAME_PAGE_SIZE)
    page = _clamp_page(page, pages)
    start = page * CLICK_NAME_PAGE_SIZE
    btns = []
    for n, (idx, name) in enumerate(
            flat[start:start + CLICK_NAME_PAGE_SIZE], start + 1):
        label = name if len(name) <= 22 else name[:21] + "…"
        btns.append(B(f"{n}. {label}", callback_data=f"click_el:{idx}"))
    rows = _rows(btns, 2)
    if not rows:
        rows = [[B("(nothing found — Refresh)", callback_data="click_name")]]
    rows.append(_page_nav(page, pages, "click_name_page")
                + [B("🔄 Refresh", callback_data="click_name"),
                   B("🔍 Search", callback_data="click_search")])
    rows.append([B("⬅️ Back", callback_data="mouse")])
    return InlineKeyboardMarkup(rows)


def navigate_menu():
    """One-tap action chains, compact (v3.9)."""
    return InlineKeyboardMarkup([
        [B("🌐 Chrome + address bar", callback_data="nav:chrome_addr")],
        [B("📁 Downloads", callback_data="nav:folder:Downloads"),
         B("📁 Desktop", callback_data="nav:folder:Desktop"),
         B("📁 Documents", callback_data="nav:folder:Documents")],
        [B("➕ New Tab", callback_data="nav:tab_new"),
         B("✖️ Close Tab", callback_data="nav:tab_close"),
         B("🔗 Address", callback_data="nav:tab_address")],
        [B("⬅️ Prev Tab", callback_data="nav:tab_prev"),
         B("➡️ Next Tab", callback_data="nav:tab_next")],
        [B("⬅️ Explorer Back", callback_data="nav:exp_back"),
         B("⬆️ Up Folder", callback_data="nav:exp_up"),
         B("📍 Exp. Address", callback_data="nav:exp_address")] + _back(),
    ])


def scan_menu(items=None, page=0, pages=1, double_next=False, live_on=True):
    """Scan mode controls (v4.7, Pobitra's final UX).

    NO number buttons: he reads the number on the screenshot and
    TYPES it. Persistent bottom controls only - Smart Scan,
    Region Scan, D-Pad, Type, Shortcuts - so the screen photo
    stays big and clean. (items/page kept for old callers.)"""
    return InlineKeyboardMarkup([
        _live_row(live_on),
        _scan_controls_row(),
        [B("⚡ Shortcuts", callback_data="shortcuts"),
         B("🖱️🖱️ Double: " + ("ON" if double_next else "off"),
           callback_data="scan_double_toggle"),
         B("✖️ Exit Scan", callback_data="scan_exit")],
    ])


def scan_dpad_menu(region=None, live_on=True):
    """D-pad INSIDE Scan mode; Live+Refresh on top (v4.8),
    5 rows. Live refresh never swaps this keyboard away."""
    return InlineKeyboardMarkup([
        _live_row(live_on),
        [B("⬅️ Left", callback_data="scan_key:left"),
         B("⬆️ Up", callback_data="scan_key:up"),
         B("➡️ Right", callback_data="scan_key:right")],
        [B("Esc", callback_data="scan_key:esc"),
         B("⏎ OK", callback_data="scan_key:enter"),
         B("Tab", callback_data="scan_key:tab")],
        [B("⌫ Back", callback_data="scan_key:backspace"),
         B("⬇️ Down", callback_data="scan_key:down"),
         B("⚡ Shortcuts", callback_data="shortcuts")],
        _scan_controls_row(region),
    ])


def scan_fail_menu():
    return InlineKeyboardMarkup([
        [B("🔄 Try Smart Scan again", callback_data="smart_scan")],
        [B("🔎 Region Scan", callback_data="region_menu"),
         B("🎮 D-Pad", callback_data="keys")],
        _back(),
    ])


def region_menu(live_on=True):
    """Region choices. Shown over the FULL numbered scan (v4.7)
    so he can see the whole screen before picking a region."""
    return InlineKeyboardMarkup([
        _live_row(live_on),
        [B("↖️ Top-Left", callback_data="region_scan:tl"),
         B("↗️ Top-Right", callback_data="region_scan:tr")],
        [B("↙️ Bottom-Left", callback_data="region_scan:bl"),
         B("↘️ Bottom-Right", callback_data="region_scan:br")],
        [B("⬆️ Top", callback_data="region_scan:top"),
         B("🎯 Center", callback_data="region_scan:center"),
         B("⬇️ Bottom", callback_data="region_scan:bottom")],
        [B("🎯 Full Smart Scan", callback_data="smart_scan")] + _back(),
    ])


def region_scan_menu(items=None, region=None, double_next=False, live_on=True):
    """Region Scan controls (v4.7): no number buttons, type the
    number. 🔎 Region Scan again first shows the FULL numbered
    screen so another region can be chosen by sight."""
    return InlineKeyboardMarkup([
        _live_row(live_on),
        _scan_controls_row(region),
        [B("⚡ Shortcuts", callback_data="shortcuts"),
         B("🖱️🖱️ Double: " + ("ON" if double_next else "off"),
           callback_data="scan_double_toggle"),
         B("✖️ Exit Scan", callback_data="scan_exit")],
    ])


def scroll_menu(scrolling=False):
    """Timed scroll presets + page scroll (max 5 rows)."""
    rows = [
        [B("⬆️ Up", callback_data="scroll:up"),
         B("⬇️ Down", callback_data="scroll:down")],
        [B("⏫ Page Up", callback_data="key:pageup"),
         B("⏬ Page Down", callback_data="key:pagedown")],
        [B("⬇️ Scroll 3s", callback_data="tscroll:down:3"),
         B("⬇️ Scroll 5s", callback_data="tscroll:down:5"),
         B("⬇️ Scroll 10s", callback_data="tscroll:down:10")],
        [B("⬆️ Scroll 3s", callback_data="tscroll:up:3"),
         B("⬆️ Scroll 5s", callback_data="tscroll:up:5"),
         B("⬆️ Scroll 10s", callback_data="tscroll:up:10")],
    ]
    if scrolling:
        rows.append([B("⏹️ Stop Scroll", callback_data="scroll_stop")]
                    + _back())
    else:
        rows.append(_back())
    return InlineKeyboardMarkup(rows)


def live_status_menu():
    return InlineKeyboardMarkup([
        [B("🔄 Refresh Status", callback_data="live_status"),
         B("🪟 Windows", callback_data="windows")],
        _back(),
    ])
