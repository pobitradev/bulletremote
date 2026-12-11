"""Telegram handlers: menus, screenshot, live preview, apps, scripts, files."""
import asyncio
import os
import subprocess
import webbrowser
from datetime import datetime

from telegram import InputMediaPhoto
from telegram.error import BadRequest, RetryAfter, TelegramError
from telegram.ext import CallbackQueryHandler, CommandHandler, MessageHandler, filters

from . import menus, message_store, runtime_state, screenshot, system_info, tasks, updater

# Live preview state per chat: {"task": asyncio.Task, "message_id": int}
_live = {}


def _authorized(cfg, user_id):
    return user_id == cfg.get("allowed_user_id")


async def _guard(cfg, update):
    user = update.effective_user
    if user and _authorized(cfg, user.id):
        return True
    uid = user.id if user else "?"
    tasks.log(f"Unauthorized access blocked: user_id={uid}")
    return False


def _caption():
    return f"🖥 {datetime.now():%d %b %Y, %I:%M:%S %p}"


async def _send_screenshot(cfg, chat, reply_markup=None):
    buf = screenshot.capture_jpeg(cfg["screenshot_max_width"], cfg["screenshot_jpeg_quality"])
    msg = await chat.send_photo(photo=buf, caption=_caption(), reply_markup=reply_markup)
    return message_store.track_message(msg)


def _stop_live(chat_id):
    state = _live.pop(chat_id, None)
    if state:
        state["task"].cancel()


async def _fresh_menu(bot, chat_id, text):
    """Delete old tracked bot messages, then send a fresh main menu."""
    _stop_live(chat_id)
    deleted, failed = await message_store.cleanup(bot, chat_id)
    if deleted or failed:
        tasks.log(f"Chat cleanup: {deleted} old bot messages deleted, {failed} failed (may be older than 48h)")
    msg = await bot.send_message(chat_id, text, parse_mode="HTML",
                                 reply_markup=menus.main_menu(False))
    return message_store.track_message(msg)


async def _live_loop(cfg, context, chat_id, message_id):
    interval = max(5, int(cfg.get("live_interval_seconds", 7)))
    stop_kb = menus.InlineKeyboardMarkup(
        [[menus.InlineKeyboardButton("⏹ Live Stop", callback_data="live_stop")]])
    try:
        while chat_id in _live:
            await asyncio.sleep(interval)
            if chat_id not in _live:
                break
            try:
                buf = screenshot.capture_jpeg(cfg["screenshot_max_width"],
                                              cfg["screenshot_jpeg_quality"])
                await context.bot.edit_message_media(
                    chat_id=chat_id, message_id=message_id,
                    media=InputMediaPhoto(media=buf, caption="🔴 LIVE " + _caption()),
                    reply_markup=stop_kb,
                )
            except RetryAfter as e:
                await asyncio.sleep(e.retry_after + 1)
            except BadRequest:
                continue  # e.g. media not modified / message gone briefly
            except TelegramError:
                continue
    except asyncio.CancelledError:
        pass


def register(app, cfg):
    async def start(update, context):
        if not await _guard(cfg, update):
            return
        # /start = fresh start: delete old bot messages, show a new menu.
        await _fresh_menu(
            context.bot, update.effective_chat.id,
            f"🖥 <b>BulletRemote v{updater.current_version()}</b> ready!\n"
            "Control your PC from here. Pick an option from the menu 👇")

    async def on_callback(update, context):
        if not await _guard(cfg, update):
            await update.callback_query.answer("Access denied.", show_alert=True)
            return
        q = update.callback_query
        await q.answer()
        message_store.track_message(q.message)  # track menu/status message
        data = q.data or ""
        chat = q.message.chat
        chat_id = chat.id

        try:
            if data == "menu":
                await q.edit_message_text("🖥 <b>BulletRemote Menu</b>", parse_mode="HTML",
                                          reply_markup=menus.main_menu(chat_id in _live))

            elif data == "screenshot":
                await _send_screenshot(cfg, chat, menus.back_menu())
                tasks.log("Screenshot sent")

            elif data == "live_start":
                if chat_id in _live:
                    await q.edit_message_text("🔴 Live preview is already running.",
                                              reply_markup=menus.main_menu(True))
                    return
                msg = await _send_screenshot(cfg, chat)
                task = asyncio.create_task(_live_loop(cfg, context, chat_id, msg.message_id))
                _live[chat_id] = {"task": task, "message_id": msg.message_id}
                tasks.log("Live preview start")
                message_store.track_message(await chat.send_message(
                    f"🔴 Live preview running (every {cfg['live_interval_seconds']}s). "
                    "Tap below to stop 👇",
                    reply_markup=menus.InlineKeyboardMarkup(
                        [[menus.InlineKeyboardButton("⏹ Live Stop", callback_data="live_stop")]])))

            elif data == "live_stop":
                state = _live.pop(chat_id, None)
                if state:
                    state["task"].cancel()
                tasks.log("Live preview stop")
                await q.edit_message_text("⏹ Live preview stopped.", reply_markup=menus.main_menu(False))

            elif data == "apps":
                labels = []
                for a in cfg.get("apps", []):
                    running = system_info.is_running(a.get("process_name", ""))
                    labels.append(("🟢 " if running else "⚪ ") + a["name"])
                await q.edit_message_text("🚀 <b>Apps</b> — tap to open:",
                                          parse_mode="HTML",
                                          reply_markup=menus.list_menu(labels, "app"))

            elif data.startswith("app:"):
                idx = int(data.split(":")[1])
                a = cfg["apps"][idx]
                await q.edit_message_text(
                    f"🚀 <b>{a['name']}</b>\nWhat would you like to do?", parse_mode="HTML",
                    reply_markup=menus.InlineKeyboardMarkup([
                        [menus.InlineKeyboardButton("▶️ Open", callback_data=f"app_open:{idx}"),
                         menus.InlineKeyboardButton("⏹ Close", callback_data=f"app_close_ask:{idx}")],
                        [menus.InlineKeyboardButton("⬅️ Main Menu", callback_data="menu")],
                    ]))

            elif data.startswith("app_open:"):
                a = cfg["apps"][int(data.split(":")[1])]
                try:
                    if os.path.sep in a["path"] or ":" in a["path"]:
                        os.startfile(a["path"])  # Windows only
                    else:
                        subprocess.Popen([a["path"]], shell=False)
                    tasks.log(f"App open: {a['name']}")
                    await q.edit_message_text(f"✅ {a['name']} opened.",
                                              reply_markup=menus.back_menu())
                except Exception as e:
                    await q.edit_message_text(f"❌ {a['name']} could not be opened: {e}",
                                              reply_markup=menus.back_menu())

            elif data.startswith("app_close_ask:"):
                idx = int(data.split(":")[1])
                a = cfg["apps"][idx]
                await q.edit_message_text(
                    f"⚠️ <b>{a['name']}</b> Close it? Unsaved work may be lost.",
                    parse_mode="HTML",
                    reply_markup=menus.confirm_menu(f"app_close:{idx}", "⏹ Yes, close it"))

            elif data.startswith("app_close:"):
                a = cfg["apps"][int(data.split(":")[1])]
                n = system_info.close_by_process_name(a.get("process_name", ""))
                tasks.log(f"App close: {a['name']} ({n} process)")
                await q.edit_message_text(f"⏹ {a['name']} closed ({n} process).",
                                          reply_markup=menus.back_menu())

            elif data == "scripts":
                names = tasks.list_scripts(cfg.get("scripts_folder", ""))
                if not names:
                    await q.edit_message_text(
                        "🐍 Scripts folder is empty or not found.\n"
                        f"Folder: <code>{cfg.get('scripts_folder')}</code>\n"
                        "Set scripts_folder in config.json and put .py/.js files there.",
                        parse_mode="HTML", reply_markup=menus.back_menu())
                else:
                    context.user_data["script_names"] = names
                    await q.edit_message_text("🐍 <b>Scripts</b> — tap to run:",
                                              parse_mode="HTML",
                                              reply_markup=menus.list_menu(names, "script"))

            elif data.startswith("script:"):
                idx = int(data.split(":")[1])
                name = context.user_data.get("script_names", [])[idx]
                await q.edit_message_text(
                    f"⚠️ <b>{name}</b> Run it?", parse_mode="HTML",
                    reply_markup=menus.confirm_menu(f"script_run:{idx}", "▶️ Yes, run it"))

            elif data.startswith("script_run:"):
                idx = int(data.split(":")[1])
                name = context.user_data.get("script_names", [])[idx]
                await q.edit_message_text(f"⏳ <b>{name}</b> running...", parse_mode="HTML")
                code, dur, out = await tasks.run_script(
                    cfg["scripts_folder"], name, int(cfg.get("script_timeout_seconds", 300)))
                status = "✅" if code == 0 else "❌"
                message_store.track_message(await chat.send_message(
                    f"{status} <b>{name}</b>\nExit code: {code} · Time: {dur:.1f}s\n\n"
                    f"<pre>{_esc(out)}</pre>", parse_mode="HTML",
                    reply_markup=menus.back_menu()))

            elif data == "browser":
                context.user_data["awaiting_url"] = True
                await q.edit_message_text(
                    "🌐 Which URL should I open? Send the link in a message (starting with https://).",
                    reply_markup=menus.back_menu())

            elif data == "status":
                await q.edit_message_text(
                    system_info.system_status()
                    + f"\nBulletRemote: <b>v{updater.current_version()}</b>",
                    parse_mode="HTML", reply_markup=menus.back_menu())

            elif data == "processes":
                procs = system_info.top_processes(10)
                context.user_data["procs"] = procs
                labels = [f"{name} · {mem} MB" for _, name, mem in procs]
                await q.edit_message_text("⚙️ <b>Top Processes</b> (by RAM) — tap to close:",
                                          parse_mode="HTML",
                                          reply_markup=menus.list_menu(labels, "proc"))

            elif data.startswith("proc:"):
                idx = int(data.split(":")[1])
                pid, name, mem = context.user_data["procs"][idx]
                await q.edit_message_text(
                    f"⚠️ <b>{name}</b> (PID {pid}) Close it?", parse_mode="HTML",
                    reply_markup=menus.confirm_menu(f"proc_kill:{idx}", "⏹ Yes, close it"))

            elif data.startswith("proc_kill:"):
                idx = int(data.split(":")[1])
                pid, name, mem = context.user_data["procs"][idx]
                try:
                    killed = system_info.kill_process(pid)
                    tasks.log(f"Process kill: {killed} PID {pid}")
                    await q.edit_message_text(f"⏹ {killed} closed.",
                                              reply_markup=menus.back_menu())
                except Exception as e:
                    await q.edit_message_text(f"❌ Could not close it: {e}",
                                              reply_markup=menus.back_menu())

            elif data == "files":
                labels = [f["name"] for f in cfg.get("files", [])]
                await q.edit_message_text("📁 <b>Files / Folders</b> — tap to open:",
                                          parse_mode="HTML",
                                          reply_markup=menus.list_menu(labels, "file"))

            elif data.startswith("file:"):
                f = cfg["files"][int(data.split(":")[1])]
                try:
                    os.startfile(f["path"])  # Windows only
                    tasks.log(f"File/folder open: {f['name']}")
                    await q.edit_message_text(f"📁 {f['name']} opened.",
                                              reply_markup=menus.back_menu())
                except Exception as e:
                    await q.edit_message_text(f"❌ Could not open it: {e}",
                                              reply_markup=menus.back_menu())

            elif data == "log":
                await q.edit_message_text(f"📜 <b>Task Log</b>\n\n<pre>{_esc(tasks.recent_log())}</pre>",
                                          parse_mode="HTML", reply_markup=menus.back_menu())

            elif data == "settings":
                await q.edit_message_text(
                    f"🔧 <b>Settings</b>\n\nVersion: <b>v{updater.current_version()}</b>\n"
                    f"Live interval: {cfg['live_interval_seconds']}s\n"
                    f"Screenshot width: {cfg['screenshot_max_width']}px · quality {cfg['screenshot_jpeg_quality']}\n"
                    f"Scripts folder: <code>{cfg.get('scripts_folder')}</code>\n\n"
                    "To change these, edit config.json on the PC and restart the agent.",
                    parse_mode="HTML", reply_markup=menus.settings_menu())

            elif data == "clean_chat":
                await _fresh_menu(
                    context.bot, chat_id,
                    f"🧹 Chat cleaned. <b>BulletRemote v{updater.current_version()}</b> menu 👇")
                tasks.log("Old bot messages deleted via Clean Chat button")

            elif data == "stop_agent":
                await q.edit_message_text(
                    "🛑 <b>Stop the BulletRemote agent?</b>\n\n"
                    "The bot will go offline and will not respond until you start it again "
                    "on the PC with START.bat (or by restarting the PC if auto-start is on).",
                    parse_mode="HTML",
                    reply_markup=menus.confirm_menu("stop_confirm", "🛑 Yes, stop agent"))

            elif data == "stop_confirm":
                tasks.log("Agent stopped from Telegram (Settings -> Stop Agent)")
                message_store.track_message(await chat.send_message(
                    "👋 BulletRemote agent is stopping now. Goodbye!\n"
                    "Start it again anytime with START.bat on the PC."))

                async def _shutdown():
                    await asyncio.sleep(1)
                    runtime_state.clear_state()
                    os._exit(0)

                asyncio.create_task(_shutdown())

            elif data == "update":
                await q.edit_message_text("⬆️ Checking GitHub for a new version...")
                try:
                    remote = await asyncio.to_thread(updater.check_remote_version)
                except Exception as e:
                    tasks.log(f"Update check fail: {e}")
                    await q.edit_message_text(
                        f"❌ Update check failed: {e}\n"
                        "This may be an internet/GitHub problem. The current version keeps running.",
                        reply_markup=menus.back_menu())
                    return
                local = updater.current_version()
                if not updater.is_newer(remote, local):
                    await q.edit_message_text(
                        f"✅ You are already on the latest version: <b>v{local}</b>",
                        parse_mode="HTML", reply_markup=menus.back_menu())
                else:
                    await q.edit_message_text(
                        f"⬆️ New version available: <b>v{local} → v{remote}</b>\n\n"
                        "Updating downloads the new code from GitHub and restarts the agent. "
                        "config.json and logs stay untouched, and a backup of the old code is kept.",
                        parse_mode="HTML",
                        reply_markup=menus.confirm_menu("update_confirm", "⬆️ Yes, update"))

            elif data == "update_confirm":
                await q.edit_message_text(
                    "⬇️ Updating... downloading code from GitHub, please wait.")
                try:
                    result = await asyncio.to_thread(updater.perform_update)
                except Exception as e:
                    tasks.log(f"Update failed, current version keeps running: {e}")
                    message_store.track_message(await chat.send_message(
                        f"❌ Update failed: {e}\n"
                        "No worries — the current version is still running; the agent did not stop.",
                        reply_markup=menus.back_menu()))
                    return
                tasks.log(f"Update done: v{result['old_version']} -> "
                          f"v{result['new_version']} (backup: {result['backup']})")
                updater.write_update_notice(chat_id, result["old_version"],
                                            result["new_version"])
                note = ""
                if result["requirements_changed"] and not result["pip_ok"]:
                    note = ("\n⚠️ Installing new requirements ran into a problem. "
                            "If the agent does not run, execute pip install -r requirements.txt on the PC.")
                message_store.track_message(await chat.send_message(
                    f"✅ Update complete: <b>v{result['old_version']} → "
                    f"v{result['new_version']}</b>{note}\n"
                    "The agent is restarting now; old messages will be cleaned and a fresh menu will appear...",
                    parse_mode="HTML"))

                async def _restart():
                    await asyncio.sleep(1)
                    updater.restart_agent()

                asyncio.create_task(_restart())
        except BadRequest:
            pass
        except Exception as e:
            tasks.log(f"Handler error ({data}): {e}")
            try:
                message_store.track_message(await chat.send_message(
                    f"❌ Something went wrong: {e}", reply_markup=menus.back_menu()))
            except TelegramError:
                pass

    async def on_text(update, context):
        if not await _guard(cfg, update):
            return
        if context.user_data.pop("awaiting_url", False):
            url = (update.message.text or "").strip()
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            webbrowser.open(url)
            tasks.log(f"Browser open: {url}")
            message_store.track_message(await update.message.reply_text(
                f"🌐 Opened: {url}", reply_markup=menus.back_menu()))
        else:
            message_store.track_message(await update.message.reply_text(
                "Pick an option from the menu 👇",
                reply_markup=menus.main_menu(update.effective_chat.id in _live)))

    app.add_handler(CommandHandler(["start", "menu"], start))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))


def _esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
