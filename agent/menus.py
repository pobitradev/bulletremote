"""Inline keyboards for the BulletRemote live control card.

The card is ONE photo message: live screen on top, buttons below.
Navigation only swaps the keyboard (edit_reply_markup) + caption, so
the screen photo on top never disappears.
"""
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

B = InlineKeyboardButton


def _back():
    return [B("⬅️ Back", callback_data="menu")]


def main_card():
    """Main live-card keyboard."""
    return InlineKeyboardMarkup([
        [B("🔄 Refresh", callback_data="refresh"),
         B("🚀 Apps", callback_data="apps"),
         B("🐍 Scripts", callback_data="scripts")],
        [B("🌐 Browser", callback_data="browser"),
         B("⌨️ Type Text", callback_data="type_text"),
         B("🎹 Keys", callback_data="keys")],
        [B("🖱️ Mouse", callback_data="mouse"),
         B("🖥️ System", callback_data="system"),
         B("🔌 Power", callback_data="power")],
        [B("🔧 Settings", callback_data="settings"),
         B("⬆️ Update", callback_data="update"),
         B("⏹️ Stop Live", callback_data="stop_live")],
    ])


def stopped_card():
    return InlineKeyboardMarkup([
        [B("🔴 Start Live", callback_data="start_live"),
         B("📸 Screenshot", callback_data="refresh")],
        [B("🔧 Settings", callback_data="settings"),
         B("⬆️ Update", callback_data="update")],
    ])


def apps_menu(apps):
    """One tap opens the app. apps: list of dicts with name/emoji/running."""
    rows, row = [], []
    for i, a in enumerate(apps):
        dot = "🟢" if a.get("running") else "⚪"
        row.append(B(f"{a.get('emoji','🚀')} {a['name']} {dot}",
                     callback_data=f"app:{i}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([B("⏹️ Close an app", callback_data="apps_close")])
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
        [B("🔗 Custom URL", callback_data="url_custom")],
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
        _back(),
    ])


def mouse_menu():
    """3x3 zones + fine nudge pad + click-by-name."""
    rows = []
    arrows = [["↖️", "⬆️", "↗️"], ["⬅️", "⏺️", "➡️"], ["↙️", "⬇️", "↘️"]]
    for r in range(3):
        rows.append([B(arrows[r][c], callback_data=f"zone:{c}{r}")
                     for c in range(3)])
    rows.append([B("👆 Click by Name", callback_data="click_name")])
    rows.append([B("·", callback_data="noop"),
                 B("↑ 40", callback_data="nudge:0:-40"),
                 B("·", callback_data="noop")])
    rows.append([B("← 40", callback_data="nudge:-40:0"),
                 B("🖱️ Click", callback_data="click:left"),
                 B("40 →", callback_data="nudge:40:0")])
    rows.append([B("·", callback_data="noop"),
                 B("↓ 40", callback_data="nudge:0:40"),
                 B("·", callback_data="noop")])
    rows.append([B("🖱️🖱️ Double", callback_data="click:double"),
                 B("🖱️ Right", callback_data="click:right")])
    rows.append([B("⬆️ Scroll Up", callback_data="scroll:up"),
                 B("⬇️ Scroll Down", callback_data="scroll:down")])
    rows.append(_back())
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


def settings_menu(interval):
    return InlineKeyboardMarkup([
        [B(f"⏱ Live refresh: {interval}s", callback_data="interval_menu")],
        [B("⬆️ Update Check", callback_data="update"),
         B("🧹 Clean Chat", callback_data="clean_chat")],
        [B("🛑 Stop Agent", callback_data="stop_agent")],
        _back(),
    ])


def interval_menu(current):
    rows, row = [], []
    for n in (3, 4, 5, 7, 10):
        mark = "✅ " if n == current else ""
        row.append(B(f"{mark}{n}s", callback_data=f"interval:{n}"))
    rows.append(row)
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
    return main_card() if live_on else stopped_card()


def back_menu():
    return InlineKeyboardMarkup([_back()])
