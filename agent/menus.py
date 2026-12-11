"""Premium inline-keyboard menus."""
from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def main_menu(live_on=False):
    live_label = "⏹ Live Preview Stop" if live_on else "🔴 Live Preview"
    live_cb = "live_stop" if live_on else "live_start"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📸 Screenshot", callback_data="screenshot"),
         InlineKeyboardButton(live_label, callback_data=live_cb)],
        [InlineKeyboardButton("🚀 Apps", callback_data="apps"),
         InlineKeyboardButton("🐍 Scripts", callback_data="scripts")],
        [InlineKeyboardButton("🌐 Browser", callback_data="browser"),
         InlineKeyboardButton("🖥 System Status", callback_data="status")],
        [InlineKeyboardButton("⚙️ Processes", callback_data="processes"),
         InlineKeyboardButton("📁 Files", callback_data="files")],
        [InlineKeyboardButton("📜 Task Log", callback_data="log"),
         InlineKeyboardButton("🔧 Settings", callback_data="settings")],
        [InlineKeyboardButton("⬆️ Update", callback_data="update")],
    ])


def settings_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬆️ Update Check", callback_data="update")],
        [InlineKeyboardButton("🧹 Clean Chat", callback_data="clean_chat")],
        [InlineKeyboardButton("🛑 Stop Agent", callback_data="stop_agent")],
        [InlineKeyboardButton("⬅️ Main Menu", callback_data="menu")],
    ])


def back_menu():
    return InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Main Menu", callback_data="menu")]])


def confirm_menu(action, label="✅ Yes, do it"):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(label, callback_data=action),
         InlineKeyboardButton("❌ No", callback_data="menu")],
    ])


def list_menu(items, prefix, back=True):
    rows = [[InlineKeyboardButton(label, callback_data=f"{prefix}:{i}")]
            for i, label in enumerate(items)]
    if back:
        rows.append([InlineKeyboardButton("⬅️ Main Menu", callback_data="menu")])
    return InlineKeyboardMarkup(rows)
