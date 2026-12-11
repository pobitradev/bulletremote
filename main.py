"""BulletRemote v2.8 - Telegram-controlled Windows PC remote agent.

First run: console setup wizard (bot token + your Telegram user ID).
After setup: runs quietly in background (use run-hidden.vbs / Startup).
No UI. Only the configured Telegram user ID can control the PC.
"""
import os
import sys

_BASE = os.path.dirname(os.path.abspath(__file__))
# Project-local vendor/ first: packages installed there always import.
sys.path.insert(0, os.path.join(_BASE, "vendor"))
sys.path.insert(0, _BASE)

# v2.8: register vendor DLL folders (pywin32_system32 etc.) before
# anything imports pywinauto/win32 - fixes "DLL load failed win32ui".
def _register_dll_dirs():
    vendor = os.path.join(_BASE, "vendor")
    cands = [vendor, os.path.join(vendor, "pywin32_system32"),
             os.path.join(vendor, "win32"),
             os.path.join(vendor, "win32", "lib")]
    try:
        for root, dirs, files in os.walk(vendor):
            if root[len(vendor):].count(os.sep) >= 2:
                dirs[:] = []
            if any(f.lower().endswith(".dll") for f in files):
                cands.append(root)
    except Exception:
        pass
    parts = os.environ.get("PATH", "").split(os.pathsep)
    for d in cands:
        if not os.path.isdir(d):
            continue
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(d)
            except Exception:
                pass
        if d not in parts:
            parts.insert(0, d)
    os.environ["PATH"] = os.pathsep.join(parts)


_register_dll_dirs()

from telegram import BotCommand
from telegram.ext import Application

from agent import handlers, menus, message_store, runtime_state, tasks, updater
from agent.config import DEFAULTS, load_config, save_config


def setup_wizard():
    print("=" * 52)
    print(f"  BulletRemote v{updater.current_version()} - First Time Setup")
    print("=" * 52)
    print("\n1) Create a bot with @BotFather on Telegram and copy its token.")
    print("2) Send /start to @userinfobot to get your Telegram user ID.\n")
    token = input("Paste your bot token: ").strip()
    while not token or ":" not in token:
        token = input("Enter a valid bot token (format 123456:ABC...): ").strip()
    uid = input("Your Telegram user ID (number): ").strip()
    while not uid.isdigit():
        uid = input("User ID must be a number. Try again: ").strip()
    scripts = input("Scripts folder path (press Enter to set it later in config.json): ").strip()

    cfg = dict(DEFAULTS)
    cfg.update({
        "bot_token": token,
        "allowed_user_id": int(uid),
        "scripts_folder": scripts,
        "apps": [
            {"name": "Chrome",
             "path": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
             "process_name": "chrome.exe"},
            {"name": "Notepad", "path": "notepad.exe", "process_name": "notepad.exe"},
        ],
        "files": [
            {"name": "Downloads", "path": os.path.expanduser(r"~\Downloads")},
            {"name": "Documents", "path": os.path.expanduser(r"~\Documents")},
            {"name": "Desktop", "path": os.path.expanduser(r"~\Desktop")},
        ],
    })
    save_config(cfg)
    print("\n✅ config.json saved.")
    print("Run install-startup.bat once and the agent will start in the background whenever the PC turns on.")
    print("Open your bot on Telegram and send /start to open the menu.\n")
    return cfg


async def _post_init(app):
    await app.bot.set_my_commands([
        BotCommand("start", "Open the BulletRemote menu"),
        BotCommand("menu", "Show the main menu"),
    ])
    tasks.log(f"BulletRemote v{updater.current_version()} agent started")
    notice = updater.pop_update_notice()
    if notice:
        try:
            # Update-restart cleanup: delete the old version's bot messages and
            # send a fresh main menu with the new features.
            deleted, failed = await message_store.cleanup(
                app.bot, notice["chat_id"])
            tasks.log(f"Update cleanup: {deleted} old bot messages deleted, "
                      f"{failed} failed (may be older than 48h)")
            await handlers.send_live_card(
                app.bot, notice["chat_id"],
                f"🎉 Update complete! BulletRemote is now "
                f"<b>v{updater.current_version()}</b> "
                f"(previously v{notice.get('old_version', '?')}).\n"
                "🔴 Live screen on top, new controls below 👇")
        except Exception as e:
            tasks.log(f"Could not send update notice: {e}")
        handlers.start_dep_check(app.bot, notice["chat_id"])
    else:
        # Normal startup: tell the owner the background agent is alive,
        # so there is no guessing whether it is running.
        chat_id = app.bot_data.get("allowed_user_id")
        if chat_id:
            try:
                await handlers.send_live_card(
                    app.bot, chat_id,
                    f"🟢 PC online — BulletRemote "
                    f"v{updater.current_version()} is running\n"
                    "🔴 Live screen on top, control below 👇")
            except Exception as e:
                tasks.log(f"Could not send startup message: {e}")
            handlers.start_dep_check(app.bot, chat_id)


def main():
    cfg = load_config()
    if cfg is None:
        cfg = setup_wizard()
    if not cfg.get("bot_token") or not cfg.get("allowed_user_id"):
        print("bot_token / allowed_user_id missing in config.json. Delete the file and run setup again.")
        return
    app = Application.builder().token(cfg["bot_token"]).concurrent_updates(True).post_init(_post_init).build()
    app.bot_data["allowed_user_id"] = cfg["allowed_user_id"]
    handlers.register(app, cfg)
    tasks.log("Agent polling start")
    runtime_state.write_state(updater.current_version())
    try:
        app.run_polling(drop_pending_updates=True)
    finally:
        runtime_state.clear_state()


if __name__ == "__main__":
    main()
