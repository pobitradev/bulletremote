"""BulletRemote v3.6 - Telegram-controlled Windows PC remote agent.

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
    # ONE master folder (v3.0): delete old BulletRemote-v* version
    # folders left on the Desktop by older installers.
    cleaned = updater.cleanup_old_version_folders()
    if cleaned:
        tasks.log(f"Cleaned old version folders: {', '.join(cleaned)}")
    clean_note = (f"\n🧹 Removed {len(cleaned)} old version folder(s) "
                  "from Desktop — only this master folder remains."
                  if cleaned else "")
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
                "🔴 Live screen on top, new controls below 👇"
                + clean_note)
        except Exception as e:
            tasks.log(f"Could not send update notice: {e}")
        handlers.start_dep_check(app.bot, notice["chat_id"])
        handlers.start_update_watch(app.bot, notice["chat_id"])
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
                    "🔴 Live screen on top, control below 👇"
                    + clean_note)
            except Exception as e:
                tasks.log(f"Could not send startup message: {e}")
            handlers.start_dep_check(app.bot, chat_id)
            handlers.start_update_watch(app.bot, chat_id)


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
