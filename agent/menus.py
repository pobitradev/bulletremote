"""Inline keyboards for the BulletRemote live control card.

The card is ONE photo message: live screen on top, buttons below.
Navigation only swaps the keyboard (edit_reply_markup) + caption, so
the screen photo on top never disappears.
"""
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

B = InlineKeyboardButton


def _back():
    return [B("⬅️ Back", callback_data="menu")]


def main_card(live_on=True, update_version=None):
    """Main card arranged by Pobitra's real use (v3.5):
    1st = live screen + number navigation (Smart Scan),
    2nd = typing, then shortcuts/mouse; optional info (system,
    hardware, network) lives behind More.

    v3.6 update awareness: when a newer version is known, the
    Update button sits FIRST, above everything, until updated."""
    live_btn = (B("🔴 Live: ON — tap to stop", callback_data="live_toggle")
                if live_on else
                B("⚪ Live: OFF — tap to start", callback_data="live_toggle"))
    rows = []
    if update_version:
        rows.append([B(f"🆕 Update to v{update_version}",
                       callback_data="update")])
    rows += [
        [B("🎯 Smart Scan — tap by number", callback_data="smart_scan")],
        [live_btn,
         B("📸 SS Screenshot", callback_data="ss")],
        [B("⌨️ Type Text", callback_data="type_text"),
         B("✅ Enter / OK", callback_data="enter_ok")],
        [B("⚡ Shortcuts", callback_data="shortcuts"),
         B("🖱️ Mouse", callback_data="mouse"),
         B("🎮 D-Pad", callback_data="keys")],
        [B("🚀 Apps", callback_data="apps"),
         B("🌐 Browser", callback_data="browser"),
         B("📱 This App", callback_data="this_app")],
        [B("🪟 Windows", callback_data="windows"),
         B("🔍 Zoom", callback_data="zoom_menu"),
         B("🧭 Navigate", callback_data="navigate")],
        [B("➕ More", callback_data="more")],
    ]
    return InlineKeyboardMarkup(rows)


# v3.5: shortcut buttons, 10 per page, most-used first.
SHORTCUTS = [
    ("📌 Ctrl+V Paste", "hotkey:ctrl+v"),
    ("📋 Ctrl+C Copy", "hotkey:ctrl+c"),
    ("↩️ Ctrl+Z Undo", "hotkey:ctrl+z"),
    ("🗂️ Win+V Clipboard", "hotkey:win+v"),
    ("✂️ Ctrl+X Cut", "hotkey:ctrl+x"),
    ("☑️ Ctrl+A All", "hotkey:ctrl+a"),
    ("💾 Ctrl+S Save", "hotkey:ctrl+s"),
    ("🔀 Alt+Tab Switch", "hotkey:alt+tab"),
    ("🖥️ Win+D Desktop", "hotkey:win+d"),
    ("Esc", "key:esc"),
    ("⏎ Enter", "key:enter"),
    ("Tab", "key:tab"),
    ("🔍 Ctrl+F Find", "hotkey:ctrl+f"),
    ("➕ Ctrl+T New Tab", "hotkey:ctrl+t"),
    ("✖️ Ctrl+W Close Tab", "hotkey:ctrl+w"),
    ("📁 Win+E Explorer", "hotkey:win+e"),
    ("🔒 Win+L Lock", "hotkey:win+l"),
    ("❌ Alt+F4 Close", "hotkey:alt+f4"),
    ("⚙️ Ctrl+Shift+Esc", "hotkey:ctrl+shift+esc"),
    ("📷 PrtSc", "key:printscreen"),
]
SHORTCUTS_PAGE_SIZE = 10


def shortcuts_menu(page=0):
    pages = max(1, (len(SHORTCUTS) + SHORTCUTS_PAGE_SIZE - 1)
                // SHORTCUTS_PAGE_SIZE)
    page = max(0, min(page, pages - 1))
    items = SHORTCUTS[page * SHORTCUTS_PAGE_SIZE:
                      (page + 1) * SHORTCUTS_PAGE_SIZE]
    rows, row = [], []
    for label, cb in items:
        row.append(B(label, callback_data=cb))
        if len(row) == 2:
            rows.append(row); row = []
    if row:
        rows.append(row)
    nav = []
    if page > 0:
        nav.append(B("⬅️ Prev", callback_data=f"shortcuts_page:{page - 1}"))
    if page < pages - 1:
        nav.append(B("Next ➡️", callback_data=f"shortcuts_page:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append(_back())
    return InlineKeyboardMarkup(rows)


def more_menu(live_on=True):
    return InlineKeyboardMarkup([
        [B("🐍 Scripts", callback_data="scripts"),
         B("🖥️ System", callback_data="system")],
        [B("🔌 Power", callback_data="power"),
         B("🔧 Settings", callback_data="settings")],
        [B("⬆️ Update", callback_data="update"),
         B("📸 SS Screenshot", callback_data="ss")],
        [B("⏹️ Stop Live" if live_on else "🔴 Start Live",
           callback_data="live_toggle")],
        _back(),
    ])


ZOOM_LABELS = [("full", "🖥️ Full"), ("top", "⬆️ Top"),
               ("bottom", "⬇️ Bottom"), ("left", "⬅️ Left"),
               ("right", "➡️ Right"), ("center", "🎯 Center"),
               ("window", "🪟 Window only")]


def zoom_menu(current="full"):
    rows, row = [], []
    for key, label in ZOOM_LABELS:
        mark = "✅ " if key == current else ""
        row.append(B(mark + label, callback_data=f"zoom:{key}"))
        if len(row) == 2:
            rows.append(row); row = []
    if row:
        rows.append(row)
    rows.append(_back())
    return InlineKeyboardMarkup(rows)


def type_menu():
    """Shown while waiting for typed text - big Enter always available."""
    return InlineKeyboardMarkup([
        [B("✅ Search / Enter", callback_data="enter_ok")],
        [B("⌨️ Send text + Enter", callback_data="type_mode_enter"),
         B("⌨️ Send text only", callback_data="type_mode_plain")],
        _back(),
    ])


def type_done_menu():
    return InlineKeyboardMarkup([
        [B("✅ Search / Enter", callback_data="enter_ok")],
        [B("⌨️ Type more", callback_data="type_text"),
         B("📱 This App", callback_data="this_app")],
        _back(),
    ])


def error_menu():
    return InlineKeyboardMarkup([
        [B("🔄 Retry", callback_data="retry")],
        _back(),
    ])


def browser_app_menu():
    return InlineKeyboardMarkup([
        [B("✅ Search / Enter", callback_data="enter_ok")],
        [B("🔗 Address Bar", callback_data="ctx:b_addr"),
         B("🔍 Find in Page", callback_data="ctx:b_find")],
        [B("⬅️ Back", callback_data="ctx:b_back"),
         B("➡️ Forward", callback_data="ctx:b_fwd"),
         B("🔄 Reload", callback_data="ctx:b_reload")],
        [B("➕ New Tab", callback_data="ctx:b_newtab"),
         B("✖️ Close Tab", callback_data="ctx:b_closetab")],
        [B("⬅️ Prev Tab", callback_data="ctx:b_prevtab"),
         B("➡️ Next Tab", callback_data="ctx:b_nexttab")],
        [B("➖ Page Zoom -", callback_data="ctx:b_zoomout"),
         B("➕ Page Zoom +", callback_data="ctx:b_zoomin"),
         B("⭐ Bookmarks Bar", callback_data="ctx:b_bookmarks")],
        [B("🎯 Smart Scan", callback_data="smart_scan"),
         B("👆 Click by Name", callback_data="click_name")],
        [B("⌨️ Type Text", callback_data="type_text")],
        _back(),
    ])


def explorer_app_menu():
    return InlineKeyboardMarkup([
        [B("✅ Enter / Open", callback_data="enter_ok")],
        [B("⬅️ Back", callback_data="ctx:e_back"),
         B("⬆️ Up Folder", callback_data="ctx:e_up"),
         B("📍 Address", callback_data="ctx:e_addr")],
        [B("📁 Downloads", callback_data="nav:folder:Downloads"),
         B("📁 Desktop", callback_data="nav:folder:Desktop"),
         B("📁 Documents", callback_data="nav:folder:Documents")],
        [B("➕ New Folder", callback_data="ctx:e_newfolder"),
         B("✏️ Rename", callback_data="ctx:e_rename"),
         B("🗑️ Delete", callback_data="ctx:e_delete_ask")],
        [B("📋 Copy", callback_data="ctx:e_copy"),
         B("📌 Paste", callback_data="ctx:e_paste"),
         B("👆 Click by Name", callback_data="click_name")],
        [B("🎯 Smart Scan", callback_data="smart_scan"),
         B("🎮 D-Pad", callback_data="keys")],
        [B("⌨️ Type Text", callback_data="type_text")],
        _back(),
    ])


def generic_app_menu():
    return InlineKeyboardMarkup([
        [B("✅ Enter / OK", callback_data="enter_ok")],
        [B("➖ Minimize", callback_data="win_min"),
         B("🗖 Maximize", callback_data="win_max"),
         B("✖️ Close", callback_data="win_close_ask")],
        [B("🎯 Smart Scan", callback_data="smart_scan"),
         B("👆 Click by Name", callback_data="click_name")],
        [B("⌨️ Type Text", callback_data="type_text"),
         B("🎮 D-Pad", callback_data="keys"),
         B("🖱️ Mouse", callback_data="mouse")],
        _back(),
    ])


def stopped_card():
    return InlineKeyboardMarkup([
        [B("🔴 Start Live", callback_data="live_toggle"),
         B("📸 SS Screenshot", callback_data="ss")],
        [B("🔧 Settings", callback_data="settings"),
         B("⬆️ Update", callback_data="update")],
    ])


APPS_PAGE_SIZE = 14     # 7 rows of 2
PROJECTS_PAGE_SIZE = 14


def _page_nav(page, pages, prefix):
    nav = []
    if page > 0:
        nav.append(B("⬅️ Prev", callback_data=f"{prefix}:{page - 1}"))
    if page < pages - 1:
        nav.append(B("Next ➡️", callback_data=f"{prefix}:{page + 1}"))
    return nav


def apps_menu(apps, page=0, pages=1):
    """One tap opens the app. Paged; Refresh rescans the PC (v3.0)."""
    rows, row = [], []
    start = page * APPS_PAGE_SIZE
    for i, a in enumerate(apps[start:start + APPS_PAGE_SIZE], start):
        dot = "🟢" if a.get("running") else "⚪"
        label = a["name"] if len(a["name"]) <= 24 else a["name"][:23] + "…"
        row.append(B(f"{a.get('emoji','🚀')} {label} {dot}",
                     callback_data=f"app:{i}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    nav = _page_nav(page, pages, "apps_page")
    if nav:
        rows.append(nav)
    rows.append([B("🔄 Refresh Apps", callback_data="apps_refresh"),
                 B("🐍 Python Projects", callback_data="projects")])
    rows.append([B("⏹️ Close an app", callback_data="apps_close")])
    rows.append(_back())
    return InlineKeyboardMarkup(rows)


def projects_menu(projects, page=0, pages=1):
    """Python projects: tap runs the entry file in background."""
    rows, row = [], []
    start = page * PROJECTS_PAGE_SIZE
    for i, p in enumerate(projects[start:start + PROJECTS_PAGE_SIZE], start):
        label = p["name"] if len(p["name"]) <= 24 else p["name"][:23] + "…"
        row.append(B(f"🐍 {label}", callback_data=f"project:{i}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    nav = _page_nav(page, pages, "projects_page")
    if nav:
        rows.append(nav)
    rows.append([B("🔄 Refresh Projects", callback_data="projects_refresh"),
                 B("🚀 Apps", callback_data="apps")])
    rows.append(_back())
    return InlineKeyboardMarkup(rows)


def apps_close_menu(apps):
    rows = [[B(f"⏹ {a['name']}", callback_data=f"app_close_ask:{i}")]
            for i, a in enumerate(apps) if a.get("running")]
    if not rows:
        rows = [[B("(no listed app is running)", callback_data="apps")]]
    rows.append([B("⬅️ Back", callback_data="apps")])
    return InlineKeyboardMarkup(rows)


def scripts_menu(labels):
    rows, row = [], []
    for i, label in enumerate(labels):
        row.append(B(f"▶️ {label}", callback_data=f"script:{i}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([B("▶️ Running Scripts", callback_data="scripts_running")])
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
         B(QUICK_SITES[1][0], callback_data="url:youtube")],
        [B(QUICK_SITES[2][0], callback_data="url:facebook"),
         B(QUICK_SITES[3][0], callback_data="url:gmail")],
        [B("🔗 Custom URL", callback_data="url_custom"),
         B("🌐 Chrome + address bar", callback_data="nav:chrome_addr")],
        [B("➕ New Tab", callback_data="nav:tab_new"),
         B("✖️ Close Tab", callback_data="nav:tab_close"),
         B("🔗 Address Bar", callback_data="nav:tab_address")],
        _back(),
    ])


def keys_menu():
    """Controller-style D-pad + shortcuts."""
    E = B("·", callback_data="noop")
    return InlineKeyboardMarkup([
        [E, B("⬆️", callback_data="key:up"), E],
        [B("⬅️", callback_data="key:left"),
         B("⏎ Enter", callback_data="key:enter"),
         B("➡️", callback_data="key:right")],
        [E, B("⬇️", callback_data="key:down"), E],
        [B("Esc", callback_data="key:esc"),
         B("Tab", callback_data="key:tab"),
         B("Space", callback_data="key:space"),
         B("⌫ Back", callback_data="key:backspace")],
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
        [B("⚡ All Shortcuts", callback_data="shortcuts")],
        _back(),
    ])


MOUSE_STEPS = (5, 15, 40, 120, 300)
MOUSE_STEP_LABELS = {5: "Fine 5", 15: "Small 15", 40: "Med 40",
                     120: "Large 120", 300: "Huge 300"}
MOUSE_SPEEDS = ("slow", "normal", "fast")


def mouse_menu(step=40, speed="normal", dragging=False):
    """Smart gesture mouse pad (v3.4).

    8-direction pad moving `step` px per tap with a smooth glide;
    repeated same-direction taps accelerate. Step size and glide
    speed are selectable and remembered. Centre = Click. Drag
    lock holds the left button so direction taps drag things.
    """
    if step not in MOUSE_STEPS:
        step = 40
    if speed not in MOUSE_SPEEDS:
        speed = "normal"
    d = step
    diag = max(1, int(step * 0.72))
    rows = [
        [B("↖️", callback_data=f"nudge:{-diag}:{-diag}"),
         B("⬆️", callback_data=f"nudge:0:{-d}"),
         B("↗️", callback_data=f"nudge:{diag}:{-diag}")],
        [B("⬅️", callback_data=f"nudge:{-d}:0"),
         B("🖱️ Click", callback_data="click:left"),
         B("➡️", callback_data=f"nudge:{d}:0")],
        [B("↙️", callback_data=f"nudge:{-diag}:{diag}"),
         B("⬇️", callback_data=f"nudge:0:{d}"),
         B("↘️", callback_data=f"nudge:{diag}:{diag}")],
        [B(f"{'✅ ' if n == step else ''}{MOUSE_STEP_LABELS[n]}",
           callback_data=f"mstep:{n}") for n in MOUSE_STEPS],
        [B(f"{'✅ ' if sp == speed else ''}🐢 Slow" if sp == "slow"
           else f"{'✅ ' if sp == speed else ''}🚶 Normal" if sp == "normal"
           else f"{'✅ ' if sp == speed else ''}🚀 Fast",
           callback_data=f"mspeed:{sp}") for sp in MOUSE_SPEEDS],
        [B("🖱️🖱️ Double", callback_data="click:double"),
         B("🖱️ Right", callback_data="click:right"),
         B("🔓 Release Drag" if dragging else "🔒 Drag Lock",
           callback_data="mdrag")],
        [B("↻ Repeat ×3", callback_data="mrepeat:3"),
         B("↻ Repeat ×5", callback_data="mrepeat:5"),
         B("👆 Click by Name", callback_data="click_name")],
        [B("⬆️ Scroll Up", callback_data="scroll:up"),
         B("⬇️ Scroll Down", callback_data="scroll:down")],
        [B("↖️ Zone", callback_data="zone:00"),
         B("⏺️ Centre", callback_data="zone:11"),
         B("↘️ Zone", callback_data="zone:22")],
        _back(),
    ]
    return InlineKeyboardMarkup(rows)


def running_scripts_menu(running):
    rows = [[B(f"⏹️ Stop: {label} ({int(secs)}s)",
                callback_data=f"script_stop:{sid}")]
            for sid, label, secs in running]
    if not rows:
        rows = [[B("(no script is running)", callback_data="scripts")]]
    rows.append([B("🔄 Refresh list", callback_data="scripts_running")])
    rows.append([B("⬅️ Back", callback_data="scripts")])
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
    return InlineKeyboardMarkup([
        [B(f"⏱ Still-screen heartbeat: {interval}s",
           callback_data="interval_menu"),
         B("🔍 Zoom view", callback_data="zoom_menu")],
        [B("🔴 Live: ON — tap to stop" if live_on
           else "⚪ Live: OFF — tap to start",
           callback_data="live_toggle"),
         B("📸 SS Screenshot", callback_data="ss")],
        [B("📦 Fix / Install Packages", callback_data="fix_packages")],
        [B("⬆️ Update Check", callback_data="update"),
         B("🧹 Clean Chat", callback_data="clean_chat")],
        [B(f"🧼 Auto-clean chat: {'ON' if auto_clean else 'OFF'}",
           callback_data="auto_clean_toggle")],
        [B("🛑 Stop Agent", callback_data="stop_agent")],
        _back(),
    ])


def deps_retry_menu(retry_callback="fix_packages", back="menu"):
    """Shown when a package install failed: retry the same action."""
    return InlineKeyboardMarkup([
        [B("🔄 Retry install", callback_data=retry_callback)],
        [B("📦 Fix / Install Packages", callback_data="fix_packages")],
        [B("⬅️ Back", callback_data=back)],
    ])


def interval_menu(current):
    """v3.5 variable refresh: movement always sends instantly;
    this only sets how often a STILL screen sends a heartbeat."""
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


def list_menu(items, prefix, back="menu"):
    rows = [[B(label, callback_data=f"{prefix}:{i}")]
            for i, label in enumerate(items)]
    rows.append([B("⬅️ Back", callback_data=back)])
    return InlineKeyboardMarkup(rows)


# --- legacy names kept for compatibility ---
def main_menu(live_on=False):
    return main_card(live_on)


def back_menu():
    return InlineKeyboardMarkup([_back()])


# --- v2.2: windows, click-by-name groups, navigation paths ---

def windows_menu(windows, foreground_title="", maximized=False):
    """Corner controls for front window + tap a window to bring it front."""
    rows = [
        [B("➖ Minimize", callback_data="win_min"),
         B("🗗 Restore" if maximized else "🗖 Maximize",
           callback_data="win_max"),
         B("✖️ Close", callback_data="win_close_ask")],
        [B("🖥️ Show Desktop", callback_data="win_desktop"),
         B("🗂️ Task View", callback_data="win_taskview"),
         B("🔄 Refresh", callback_data="windows")],
    ]
    for i, (_hwnd, title) in enumerate(windows):
        mark = "▶️ " if title == foreground_title else ""
        label = title if len(title) <= 42 else title[:41] + "…"
        rows.append([B(f"{mark}{label}", callback_data=f"win_focus:{i}")])
    rows.append(_back())
    return InlineKeyboardMarkup(rows)


def click_name_menu(groups):
    """Grouped, numbered element buttons + refresh/search."""
    rows = []
    n = 0
    for label, entries in groups:
        rows.append([B(f"— {label} —", callback_data="noop")])
        row = []
        for idx, name in entries:
            n += 1
            row.append(B(f"{n}. {name}", callback_data=f"click_el:{idx}"))
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
    rows.append([B("🔄 Refresh list", callback_data="click_name"),
                 B("🔍 Search by name", callback_data="click_search")])
    rows.append([B("⬅️ Back", callback_data="mouse")])
    return InlineKeyboardMarkup(rows)


def navigate_menu():
    """One-tap action chains - no mouse needed."""
    return InlineKeyboardMarkup([
        [B("🌐 Chrome + address bar", callback_data="nav:chrome_addr")],
        [B("📁 Downloads", callback_data="nav:folder:Downloads"),
         B("📁 Desktop", callback_data="nav:folder:Desktop"),
         B("📁 Documents", callback_data="nav:folder:Documents")],
        [B("➕ New Tab", callback_data="nav:tab_new"),
         B("✖️ Close Tab", callback_data="nav:tab_close")],
        [B("⬅️ Prev Tab", callback_data="nav:tab_prev"),
         B("➡️ Next Tab", callback_data="nav:tab_next"),
         B("🔗 Address Bar", callback_data="nav:tab_address")],
        [B("⬅️ Explorer Back", callback_data="nav:exp_back"),
         B("⬆️ Up Folder", callback_data="nav:exp_up"),
         B("📍 Explorer Address", callback_data="nav:exp_address")],
        _back(),
    ])


# --- v2.4: Smart Scan touch navigation ---

def scan_menu(items, page=0, pages=1):
    """v3.0: only the 10 most-likely-needed spots as buttons.

    items: [(global_index, marker_number, name, is_field), ...]
    Every other spot is tapped by TYPING its marker number.
    Next/More pages through the ranked list, 10 at a time.
    """
    rows, row = [], []
    for idx, number, name, is_field in items:
        label = name if len(name) <= 20 else name[:19] + "…"
        icon = "⌨️ " if is_field else ""
        row.append(B(f"{number} · {icon}{label}",
                     callback_data=f"scan_tap:{idx}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    nav = []
    if page > 0:
        nav.append(B("⬅️ Prev", callback_data=f"scan_page:{page - 1}"))
    nav.append(B("🔄 Re-scan", callback_data="smart_scan"))
    if page < pages - 1:
        nav.append(B("Next / More ➡️",
                     callback_data=f"scan_page:{page + 1}"))
    rows.append(nav)
    rows.append([B("🎮 D-Pad navigation", callback_data="scan_dpad")])
    rows.append([B("✖️ Exit Smart Scan", callback_data="scan_exit")])
    return InlineKeyboardMarkup(rows)


def scan_dpad_menu():
    """D-pad INSIDE Smart Scan (v3.2): keyboard navigation when
    numbers are hard to read. Back returns to the scan buttons."""
    E = B("·", callback_data="noop")
    return InlineKeyboardMarkup([
        [E, B("⬆️ Up", callback_data="scan_key:up"), E],
        [B("⬅️ Left", callback_data="scan_key:left"),
         B("⏎ OK", callback_data="scan_key:enter"),
         B("➡️ Right", callback_data="scan_key:right")],
        [E, B("⬇️ Down", callback_data="scan_key:down"), E],
        [B("Esc", callback_data="scan_key:esc"),
         B("Tab", callback_data="scan_key:tab"),
         B("⌫ Backspace", callback_data="scan_key:backspace")],
        [B("🔄 Re-scan screen", callback_data="smart_scan")],
        [B("⬅️ Back to Smart Scan", callback_data="scan_back")],
    ])


def scan_fail_menu():
    return InlineKeyboardMarkup([
        [B("🔄 Try Smart Scan again", callback_data="smart_scan")],
        [B("👆 Click by Name", callback_data="click_name"),
         B("🎮 D-Pad", callback_data="keys")],
        _back(),
    ])
