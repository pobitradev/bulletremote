"""Telegram handlers: live control card + all remote actions.

v2.0 design - ONE persistent photo message per chat:
  top    = live PC screen (photo auto-edited every few seconds)
  bottom = inline buttons; navigation only swaps caption + keyboard
           (edit_message_caption / edit_reply_markup), so the screen
           on top never disappears while controlling.

Only the configured Telegram user ID can do anything.
"""
import asyncio
import io
import os
import subprocess
import time
import webbrowser
from datetime import datetime

from telegram import InputMediaPhoto
from telegram.error import BadRequest, RetryAfter, TelegramError
from telegram.ext import CallbackQueryHandler, CommandHandler, MessageHandler, filters

from . import (apps_detect, deps, input_control, menus, message_store,
               smart_scan, ui_click, runtime_state, screenshot,
               system_info, tasks, updater, window_control)
from .config import save_config

# Live card state per chat:
# {message_id, task, hash, caption, markup, live}
_cards = {}
_scroll_tasks = {}
_last_action = {"text": "—", "at": None}
_cfg = None  # set by register(); used by send_live_card() from main.py

# v3.6 update awareness: newest version seen on GitHub (None = up to
# date / unknown). Checked in the background on any button click
# (throttled) and automatically every 30 min. When set, the main
# card shows a banner + Update button FIRST until he updates.
# No extra messages are ever sent for this - banner only, no spam.
_update_state = {"available": None, "last_check": 0.0,
                 "checking": False, "watch_task": None,
                 "changelog": ""}
_UPDATE_CLICK_THROTTLE = 120   # click-triggered check: max 1 / 2 min
_UPDATE_PERIODIC = 1800        # automatic check: every 30 min


# v4.7 typed shortcuts: "ctrl+v", "control + c", "alt+tab", "win+d"
# typed as a message press that combo on the PC. Strict allowlist
# (modifiers + one known key) - never a shell, never arbitrary text.
_SHORTCUT_MODS = {"ctrl": "ctrl", "control": "ctrl", "alt": "alt",
                  "shift": "shift", "win": "win", "windows": "win",
                  "cmd": "win", "super": "win"}
_SHORTCUT_KEYS = (
    {chr(c) for c in range(ord("a"), ord("z") + 1)}
    | {str(d) for d in range(10)}
    | {f"f{n}" for n in range(1, 13)}
    | {"tab", "esc", "escape", "enter", "space", "backspace",
       "delete", "home", "end", "pageup", "pagedown", "up", "down",
       "left", "right", "plus", "minus", "printscreen"})
_SHORTCUT_KEY_ALIAS = {"escape": "esc"}


def parse_shortcut(text):
    """'ctrl+v' -> ['ctrl', 'v']; None if not an allowed combo.

    Needs at least one modifier and exactly one final key, so
    ordinary typed text is never mistaken for a shortcut."""
    raw = (text or "").strip().lower()
    if not raw or len(raw) > 40:
        return None
    parts = [p for p in raw.replace("+", " ").split() if p]
    if len(parts) < 2 or len(parts) > 4:
        return None
    mods, key = parts[:-1], parts[-1]
    if any(p not in _SHORTCUT_MODS for p in mods):
        return None
    if key not in _SHORTCUT_KEYS:
        return None
    combo = [_SHORTCUT_MODS[p] for p in mods]
    if len(set(combo)) != len(combo):
        return None
    combo.append(_SHORTCUT_KEY_ALIAS.get(key, key))
    return combo


def _authorized(cfg, user_id):
    return user_id == cfg.get("allowed_user_id")


async def _guard(cfg, update):
    user = update.effective_user
    if user and _authorized(cfg, user.id):
        return True
    uid = user.id if user else "?"
    tasks.log(f"Unauthorized access blocked: user_id={uid}")
    return False


def _esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def _interval(cfg):
    """Still-screen heartbeat seconds (v3.5 variable refresh).
    Movement always sends instantly; this is only how often a
    still screen proves it is alive. Default 10s."""
    try:
        return max(8, min(30, int(cfg.get("live_interval_seconds", 10))))
    except (TypeError, ValueError):
        return 10


def _mouse_step(cfg):
    try:
        step = int(cfg.get("mouse_step", 40))
    except (TypeError, ValueError):
        step = 40
    return step if step in menus.MOUSE_STEPS else 40


def _mouse_speed(cfg):
    speed = cfg.get("mouse_speed", "normal")
    return speed if speed in menus.MOUSE_SPEEDS else "normal"


def _mouse_menu(context):
    return menus.mouse_menu(
        step=_mouse_step(_cfg or {}), speed=_mouse_speed(_cfg or {}),
        dragging=bool(context.user_data.get("mouse_dragging")),
        live_on=_live_on())


def _mouse_settings_menu(context):
    return menus.mouse_settings_menu(
        step=_mouse_step(_cfg or {}), speed=_mouse_speed(_cfg or {}))


def _auto_clean(cfg):
    return bool(cfg.get("auto_clean_chat", True))


def _live_on():
    """Live auto-refresh ON/OFF (v3.0 toggle, remembered in config)."""
    return bool((_cfg or {}).get("live_on", True))


def _update_available():
    """Newer version string if one is known, else None."""
    version = _update_state.get("available")
    if version and updater.is_newer(version, updater.current_version()):
        return version
    return None


def _update_banner():
    version = _update_available()
    if not version:
        return ""
    banner = f"🆕 <b>New update arrived — v{_esc(version)}</b>\n"
    notes = (_update_state.get("changelog") or "").strip()
    if notes:  # what changed, right in the banner (v4.7)
        lines = [ln.strip("- ").strip()
                 for ln in notes.splitlines() if ln.strip()][:4]
        banner += "".join(f"• {_esc(ln[:70])}\n" for ln in lines)
    return banner


def _main_markup():
    return menus.main_card(_live_on(), _update_available())


def _settings_markup():
    return menus.settings_menu(_interval(_cfg), _auto_clean(_cfg),
                               _live_on())


def _zoom(cfg):
    view = cfg.get("zoom_view", "full")
    return view if view in screenshot.ZOOM_VIEWS else "full"


def _main_caption(cfg):
    info = window_control.foreground_info()
    title = info["title"]
    title = title if len(title) <= 55 else title[:54] + "…"
    app = info["process"].replace(".exe", "") if info["process"] else ""
    front = ""
    if title:
        front = f"\n📱 Front app: <b>{_esc(app or title)}</b>"
        if app and title.lower() != app:
            front += f" — {_esc(title)}"
    zoom = _zoom(cfg)
    zoom_note = "" if zoom == "full" else f" · 🔍 Zoom: {zoom}"
    banner = _update_banner()
    if _live_on():
        return (banner + f"🔴 <b>LIVE</b> · BulletRemote v{updater.current_version()} · "
                f"{datetime.now():%I:%M %p}{front}\n"
                f"Live refresh every 5s{zoom_note} · auto-off after 10 min idle. Control below 👇")
    return (banner + f"📸 <b>SCREENSHOT mode</b> · BulletRemote "
            f"v{updater.current_version()} · "
            f"{datetime.now():%I:%M %p}{front}\n"
            f"Live is OFF{zoom_note}. Tap 📸 SS for a fresh screen; "
            "after every click a new screenshot comes automatically 👇")


def _view_rect(cfg):
    view = _zoom(cfg)
    rect = None
    if view == "window":
        rect = window_control.foreground_info()["rect"]
    return view, rect


async def _capture(cfg):
    view, rect = _view_rect(cfg)
    # Zoom crops are smaller on screen, so send them sharper.
    width = cfg["screenshot_max_width"] if view == "full" else 1600
    quality = cfg["screenshot_jpeg_quality"] if view == "full" else 88
    return await asyncio.to_thread(
        screenshot.capture_frame, width, quality, view, rect)


async def _edit_card_photo(bot, chat_id, force=False):
    """Edit the card photo with a fresh screenshot (hash-skip if same)."""
    state = _cards.get(chat_id)
    if not state:
        return False
    if state.get("scan"):
        return False  # Smart Scan owns the photo (numbered markers)
    data, digest = await _capture(_cfg)
    if state.get("main_view"):
        # Caption rides along with the next real photo edit; a
        # caption-only change must NEVER spend a Telegram edit
        # (v3.4 bug: clock seconds forced an edit every cycle).
        state["caption"] = _main_caption(_cfg)[:1024]
    if not force and not screenshot.signatures_changed(
            state.get("hash"), digest):
        return False
    try:
        await bot.edit_message_media(
            chat_id=chat_id, message_id=state["message_id"],
            media=InputMediaPhoto(media=io.BytesIO(data),
                                  caption=state["caption"],
                                  parse_mode="HTML"),
            reply_markup=state["markup"],
        )
        state["hash"] = digest
        state["last_edit_at"] = time.monotonic()
        return True
    except RetryAfter as e:
        state["retry_until"] = time.monotonic() + e.retry_after + 1
        tasks.log(f"Telegram rate limit: pausing edits "
                  f"{e.retry_after + 1}s")
        return False
    except BadRequest as e:
        if "not modified" in str(e).lower():
            state["hash"] = digest
            return False
        if "not found" in str(e).lower() or "message to edit" in str(e).lower():
            _stop_card(chat_id)  # card message was deleted
        return False
    except TelegramError:
        return False


# v4.4: live screen DURING Smart Scan. Fixed safe interval -
# Pobitra found variable-only refresh unreliable (screen looked
# frozen while scanning). Every 3s the scan re-runs and the SAME
# message is edited with fresh markers, so numbers stay correct
# when windows open/close or pages change. Coalesced: one refresh
# at a time, generation guard so a tap's fresh scan always wins,
# RetryAfter respected - Telegram API stays safe.
_SCAN_LIVE_INTERVAL = 5.0
_LIVE_FIXED_INTERVAL = 5.0
_LIVE_MAX_SECONDS = 600  # 10 min continuous, then auto-off (v4.5)


def _live_expired(now, last_interaction, max_seconds=_LIVE_MAX_SECONDS):
    """True when live ran 10 min with no interaction (pure)."""
    return bool(last_interaction) and now - last_interaction >= max_seconds


def _touch_live(chat_id, now=None):
    """Any interaction resets the 10-min live timer."""
    state = _cards.get(chat_id)
    if state:
        state["last_interaction_at"] = now or time.monotonic()


def _region_filter(elements, rect):
    """[(local_number, global_idx, item)] whose centre is in rect."""
    out = []
    for idx, it in enumerate(elements):
        cx, cy = it["center"]
        if rect[0] <= cx < rect[2] and rect[1] <= cy < rect[3]:
            out.append((len(out) + 1, idx, it))
    return out


def _region_caption_markup(elements, region, rect, note=None):
    found = _region_filter(elements, rect)
    label = screenshot.REGION_LABELS.get(region, region)
    caption = (f"🔎 <b>Region Scan — {label}</b> · {len(found)} spots 👆\n"
               "Zoomed crop. <b>Type the number</b> you see (e.g. <b>5</b>) "
               "and send — it clicks the real spot on the PC.\n"
               "🔎 Region Scan again = full screen first, then pick "
               "another region.\n"
               f"🔴 live {datetime.now():%I:%M:%S %p} · "
               "🟡 tap · 🔵 text field (tap, then type)")
    if note:
        caption = note + "\n" + caption
    markup = menus.region_scan_menu(region=region, live_on=_live_on())
    return caption[:1024], markup, found


def _live_due(now, last, interval=_SCAN_LIVE_INTERVAL):
    """Fixed-interval due check (pure, unit-tested)."""
    return now - (last or 0) >= interval


def _scan_caption_markup(elements, title, page=0, note=None,
                         double_next=False):
    """Scan caption + persistent controls (v4.7): no number
    buttons - he types the number he sees on the screenshot."""
    caption = (f"🎯 <b>Smart Scan</b> — {len(elements)} tappable "
               f"spots 👆\n"
               "<b>Type the number</b> you see (e.g. <b>22</b>) "
               "and send — it gets tapped. "
               "Shortcuts work too: send <b>ctrl+v</b>.\n"
               f"🖥️ {_esc(title or 'Full screen')} · "
               f"🔴 live {datetime.now():%I:%M:%S %p}\n"
               "🟡 yellow badge = tap · 🔵 blue badge = text field "
               "(tap, then type)")
    if note:
        caption = note + "\n" + caption
    return caption[:1024], menus.scan_menu(double_next=double_next, live_on=_live_on()), 0


async def _refresh_scan_live(bot, chat_id):
    """Re-scan + edit the same card with fresh markers (v4.4)."""
    state = _cards.get(chat_id)
    if not state or not state.get("scan") or state.get("scan_busy"):
        return False
    if time.monotonic() < state.get("retry_until", 0):
        return False
    state["scan_busy"] = True
    gen = state.get("scan_gen", 0)
    try:
        elements, title, err = await asyncio.to_thread(smart_scan.scan)
        state = _cards.get(chat_id)
        if (not state or not state.get("scan")
                or state.get("scan_gen", 0) != gen):
            return False  # user acted meanwhile; their scan wins
        if err or not elements:
            tasks.log(f"Live scan refresh skipped: {err or 'empty'}")
            state["last_scan_edit_at"] = time.monotonic()
            return False
        region = state.get("scan_region")
        if region:
            sw, sh = input_control.screen_size()
            rect = screenshot.region_rect(region, sw, sh)
            found = _region_filter(elements, rect)
            markers = [(num, it["rect"], it["is_field"],
                        bool(it.get("desktop")))
                       for num, _idx, it in found]
            data = await asyncio.to_thread(
                screenshot.capture_region_scan_frame, markers, rect)
        else:
            markers = [(i + 1, it["rect"], it["is_field"],
                        bool(it.get("desktop")))
                       for i, it in enumerate(elements)]
            data = await asyncio.to_thread(
                screenshot.capture_scan_frame, markers)
        state = _cards.get(chat_id)
        if (not state or not state.get("scan")
                or state.get("scan_gen", 0) != gen):
            return False
        if region:
            caption, markup, found = _region_caption_markup(
                elements, region, rect)
            state["region_map"] = [idx for _n, idx, _it in found]
            page = 0
        else:
            caption, markup, page = _scan_caption_markup(
                elements, title, state.get("scan_page", 0),
                double_next=bool(state.get("double_next")))
        # v4.6 mode preservation: if owner is in D-Pad (or another
        # preserved interaction mode), live refresh edits ONLY the
        # photo/markers - never swaps their keyboard back to scan
        # buttons or another page.
        if state.get("mode") in ("scan_dpad", "dpad", "mouse", "keys",
                                 "region_choose", "scan_shortcuts",
                                 "scan_type"):
            caption = state.get("caption") or caption
            markup = state.get("markup") or markup
            page = state.get("scan_page", page)
        try:
            await bot.edit_message_media(
                chat_id=chat_id, message_id=state["message_id"],
                media=InputMediaPhoto(media=io.BytesIO(data),
                                      caption=caption,
                                      parse_mode="HTML"),
                reply_markup=markup)
        except BadRequest as e:
            if "not modified" not in str(e).lower():
                return False
        except RetryAfter as e:
            state["retry_until"] = time.monotonic() + e.retry_after + 1
            tasks.log(f"Telegram rate limit: pausing edits "
                      f"{e.retry_after + 1}s")
            return False
        state["caption"] = caption
        state["markup"] = markup
        state["scan_page"] = page
        state["last_scan_edit_at"] = time.monotonic()
        state["last_edit_at"] = time.monotonic()
        return True
    except Exception as e:
        tasks.log(f"Live scan refresh error (continuing): {e}")
        return False
    finally:
        state = _cards.get(chat_id)
        if state:
            state["scan_busy"] = False


# v3.5 variable refresh tuning:
_POLL_SECONDS = 0.5        # local screen check (nothing sent)
_MIN_EDIT_GAP = 5.0        # continuous change (movie/moving):
                           # never edit faster than this - API safe
_INSTANT_AFTER_STILL = 4.0  # first change after stillness this
                           # long goes out immediately, no gap wait


async def _auto_off_live(bot, chat_id):
    """10 min continuous live with no interaction: pause live to
    protect the Telegram rate limit, warn + Resume button on top."""
    state = _cards.get(chat_id)
    if not state:
        return
    state["live"] = False
    state["live_auto_off"] = True
    state["scan"] = False
    state["scan_region"] = None
    tasks.log("Live auto-off after 10 min (rate-limit protection)")
    caption = ("⏸️ <b>Live paused</b> — it ran 10 minutes without "
               "interaction, so it stopped itself to protect the "
               "Telegram rate limit.\n"
               "Tap <b>▶️ Resume Live</b> on top to continue 👇")
    state["caption"] = caption
    state["markup"] = menus.main_card(
        True, _update_available(), resume=True)
    state["main_view"] = True
    try:
        await bot.edit_message_caption(
            chat_id=chat_id, message_id=state["message_id"],
            caption=caption, parse_mode="HTML",
            reply_markup=state["markup"])
    except RetryAfter as e:
        state["retry_until"] = time.monotonic() + e.retry_after + 1
    except TelegramError:
        pass


async def _live_loop(bot, chat_id):
    """Variable refresh rate (Pobitra's design, v3.5).

    Checks the screen locally every ~0.7s (masked signature:
    taskbar clock/speed meter ignored). Still screen: refresh
    rate is effectively zero - one heartbeat edit every ~10s.
    Any click/cursor move/window open: screenshot goes out
    instantly. Continuous change (he keeps moving, or a movie
    plays): edits are capped at one per 2.5s, always the latest
    frame, so Telegram never rate-blocks the bot. When he stops,
    it stops.
    """
    try:
        while True:
            await asyncio.sleep(_POLL_SECONDS)
            state = _cards.get(chat_id)
            if not state or not state.get("live"):
                break
            if _live_on() and _live_expired(
                    time.monotonic(),
                    state.get("last_interaction_at")):
                await _auto_off_live(bot, chat_id)
                break
            if state.get("scan"):
                # v4.4: live DURING scan - fresh markers every 3s.
                if _live_on() and _live_due(
                        time.monotonic(),
                        state.get("last_scan_edit_at", 0)):
                    await _refresh_scan_live(bot, chat_id)
                continue
            try:
                now = time.monotonic()
                if now < state.get("retry_until", 0):
                    continue
                last_edit = state.get("last_edit_at", 0)
                view, rect = _view_rect(_cfg)
                probe = await asyncio.to_thread(
                    screenshot.probe_signature, view, rect)
                changed = screenshot.signatures_changed(
                    state.get("hash"), probe)
                if changed:
                    still_for = now - state.get("last_change_at",
                                                last_edit)
                    gap_ok = now - last_edit >= _MIN_EDIT_GAP
                    if gap_ok:
                        # Recaptures inside, so the frame sent is
                        # always the latest (queue-latest).
                        if await _edit_card_photo(bot, chat_id,
                                                  force=True):
                            state["last_change_at"] = time.monotonic()
                    # else: change is queued - next polls send the
                    # newest frame once the safe gap passes.
                elif _live_due(now, last_edit, _LIVE_FIXED_INTERVAL):
                    # v4.4 fixed 3s heartbeat: screen visibly live
                    # even when still (variable-only felt frozen).
                    await _edit_card_photo(bot, chat_id, force=True)
            except Exception as e:
                tasks.log(f"Live loop error (continuing): {e}")
    except asyncio.CancelledError:
        pass


def _delete_user_msg(bot, update):
    """Track + delete the owner's command/text message (auto-clean)."""
    msg = update.effective_message
    if msg is None or not _auto_clean(_cfg):
        return
    message_store.track_user_message(msg)

    async def _later():
        await asyncio.sleep(1)
        await message_store.delete_message(bot, msg.chat.id,
                                           msg.message_id)
    asyncio.create_task(_later())


async def _cleanup_loop(bot, chat_id):
    """Every ~3 min: delete tracked bot + user messages older than
    2 min, keeping only the live card and the latest result."""
    try:
        while chat_id in _cards:
            await asyncio.sleep(180)
            if chat_id not in _cards or not _auto_clean(_cfg):
                continue
            try:
                state = _cards.get(chat_id)
                keep = [state["message_id"]] if state else []
                deleted, failed = await message_store.cleanup_periodic(
                    bot, chat_id, keep_ids=keep, older_than=120)
                if deleted or failed:
                    tasks.log(
                        f"Auto-clean: {deleted} old messages deleted, "
                        f"{failed} failed (may be older than 48h)")
            except Exception as e:
                tasks.log(f"Auto-clean error (continuing): {e}")
    except asyncio.CancelledError:
        pass


def _stop_card(chat_id):
    state = _cards.pop(chat_id, None)
    if state and state.get("task"):
        state["task"].cancel()
    if state and state.get("cleanup_task"):
        state["cleanup_task"].cancel()


def _ensure_loop(bot, chat_id):
    state = _cards.get(chat_id)
    if state and state.get("live") and (
            not state.get("task") or state["task"].done()):
        state["task"] = asyncio.create_task(_live_loop(bot, chat_id))


async def send_live_card(bot, chat_id, caption=None):
    """Send a fresh live card and start its refresh loop (if Live ON)."""
    _stop_card(chat_id)
    caption = caption or _main_caption(_cfg)
    banner = _update_banner()
    if banner and not caption.startswith("🆕"):
        caption = banner + caption
    if not _live_on():
        caption = caption.replace(
            "Live screen on top",
            "Screenshot mode (Live OFF) — tap 📸 SS for a fresh screen")
    markup = _main_markup()
    try:
        data, digest = await _capture(_cfg)
        msg = await bot.send_photo(
            chat_id, photo=io.BytesIO(data), caption=caption,
            parse_mode="HTML", reply_markup=markup)
    except Exception as e:  # screenshot failed (locked screen etc.)
        tasks.log(f"Screenshot failed, sending text card: {e}")
        msg = await bot.send_message(
            chat_id, caption + "\n⚠️ Screenshot unavailable right now "
            "(is the PC locked?). Tap Refresh in a moment.",
            parse_mode="HTML", reply_markup=markup)
        digest = None
    message_store.track_message(msg)
    _cards[chat_id] = {"message_id": msg.message_id, "task": None,
                       "hash": digest, "caption": caption,
                       "last_edit_at": time.monotonic(),
                       "last_change_at": time.monotonic(),
                       "markup": markup, "live": _live_on(),
                       "last_interaction_at": time.monotonic(),
                       "live_auto_off": False,
                       "main_view": _is_main_caption(caption),
                       "cleanup_task": asyncio.create_task(
                           _cleanup_loop(bot, chat_id))}
    _ensure_loop(bot, chat_id)
    return msg


def _is_main_caption(caption):
    """Main-card caption? (v3.6: an update banner may precede it.)"""
    return ("🔴 <b>LIVE</b>" in caption
            or "📸 <b>SCREENSHOT" in caption
            or caption.startswith(("🔴", "📸", "🆕")))


async def _show(bot, chat_id, caption, markup, mode=None):
    """Swap caption + bottom keyboard on the card; photo stays on top."""
    state = _cards.get(chat_id)
    if not state:
        return await send_live_card(bot, chat_id, caption)
    state["caption"] = caption[:1024]
    state["markup"] = markup
    if mode is not None:
        state["mode"] = mode
    state["main_view"] = _is_main_caption(caption)
    try:
        await bot.edit_message_caption(
            chat_id=chat_id, message_id=state["message_id"],
            caption=state["caption"], parse_mode="HTML",
            reply_markup=markup)
    except BadRequest as e:
        if "not modified" in str(e).lower():
            pass
        elif "no caption" in str(e).lower() or "not found" in str(e).lower():
            # Card is a text message or was deleted -> send a fresh card.
            await send_live_card(bot, chat_id, caption)
            state = _cards.get(chat_id)
            if state:
                state["markup"] = markup
                try:
                    await bot.edit_message_reply_markup(
                        chat_id=chat_id, message_id=state["message_id"],
                        reply_markup=markup)
                except TelegramError:
                    pass
    except RetryAfter as e:
        await asyncio.sleep(e.retry_after + 1)
    except TelegramError:
        pass
    return None


_refresh_tasks = {}


def _post_action_refresh(bot, chat_id, delay=2.0):
    """After an action, refresh the screen so the result is visible.

    Coalesced (v3.8): rapid taps (mouse pad) cancel the pending
    refresh and schedule ONE latest-frame edit, instead of a queue
    of photo edits flooding Telegram / lagging the buttons."""
    old_task = _refresh_tasks.get(chat_id)
    if old_task and not old_task.done():
        old_task.cancel()

    async def _later():
        try:
            await asyncio.sleep(delay)
            await _edit_card_photo(bot, chat_id, force=True)
        except asyncio.CancelledError:
            pass
    _refresh_tasks[chat_id] = asyncio.create_task(_later())


async def _fresh_card(bot, chat_id, caption=None):
    """Delete old tracked bot messages, then send a fresh live card."""
    _stop_card(chat_id)
    deleted, failed = await message_store.cleanup(bot, chat_id)
    if deleted or failed:
        tasks.log(f"Chat cleanup: {deleted} old bot messages deleted, "
                  f"{failed} failed (may be older than 48h)")
    return await send_live_card(bot, chat_id, caption)


def _open_path(path):
    if os.path.sep in path or ":" in path:
        os.startfile(os.path.expandvars(path))  # Windows only
    else:
        subprocess.Popen([path], shell=False)


def _progress_bar(pct):
    if pct is None:
        return "▓▓▓▓▓░░░░░"
    filled = max(0, min(10, round(pct / 10)))
    return "▓" * filled + "░" * (10 - filled)


async def ensure_deps(bot, chat_id, announce=True, only=None):
    """Install missing packages; report progress + real reasons.

    Returns (ok, result) where result is deps.install_packages()'s dict
    (installed / failed[(name, reason, tail)] / already_ok). When
    nothing is missing, ok=True and no message is sent.
    """
    missing = await asyncio.to_thread(deps.missing_packages, only)
    if not missing:
        return True, {"installed": [], "failed": [],
                      "already_ok": [n for n, _ in deps.PACKAGES]}
    names = ", ".join(n for n, _ in missing)
    tasks.log(f"Auto-installing missing packages: {names}")
    msg = None
    if announce and chat_id:
        try:
            msg = message_store.track_message(await bot.send_message(
                chat_id,
                f"📦 Installing missing packages ({names})...\n"
                "This happens once; controls keep working meanwhile."))
        except TelegramError:
            msg = None

    loop = asyncio.get_running_loop()
    last_edit = [0.0]

    def _progress(text):
        # Called from the install thread; edit the progress message
        # at most every 2 seconds (Telegram rate limits).
        if not msg:
            return
        now = time.monotonic()
        if now - last_edit[0] < 2:
            return
        last_edit[0] = now

        async def _edit():
            try:
                await bot.edit_message_text(
                    text, chat_id=chat_id, message_id=msg.message_id)
            except TelegramError:
                pass
        asyncio.run_coroutine_threadsafe(_edit(), loop)

    result = await asyncio.to_thread(
        deps.install_packages, only, _progress)
    await asyncio.to_thread(deps.reload_feature_modules)
    installed, failed = result["installed"], result["failed"]
    tasks.log(f"Auto-install done: installed={installed} "
              f"failed={[(n, r) for n, r, _ in failed]}")
    for name, reason, tail in failed:
        tasks.log(f"Install failed {name}: {reason} | pip tail: {tail[-400:]}")
    if msg:
        try:
            if failed:
                lines = [f"⚠️ Could not install {name}.\nReason: {reason}"
                         for name, reason, _ in failed]
                if installed:
                    lines.append(f"✅ Installed OK: {', '.join(installed)}")
                lines.append("Check the PC internet, then tap "
                             "Settings → 📦 Fix / Install Packages to retry.")
                text = "\n\n".join(lines)
            else:
                text = (f"✅ Packages installed: {', '.join(installed)}.\n"
                        "Smart Scan and Click by Name are ready 🎯👆")
            await bot.edit_message_text(text, chat_id=chat_id,
                                        message_id=msg.message_id)
        except TelegramError:
            pass
    return not failed, result


def _deps_fail_text(feature, result):
    """Plain-English failure caption with the real install reason."""
    failed = (result or {}).get("failed") or []
    if failed:
        name, reason, _tail = failed[0]
        return (f"⚠️ <b>{feature}</b> needs the <b>{_esc(name)}</b> "
                f"package, and installing it failed.\n"
                f"Reason: {_esc(reason)}\n"
                "Check the PC internet, then tap Retry install.")
    return (f"⚠️ <b>{feature}</b> package is still not available.\n"
            "Tap Retry install to try again.")


def start_dep_check(bot, chat_id):
    """Fire-and-forget dep check for startup / update restart."""
    async def _run():
        try:
            await ensure_deps(bot, chat_id)
        except Exception as e:
            tasks.log(f"Dep auto-install error: {e}")
    asyncio.create_task(_run())


async def _refresh_card_for_update(bot, chat_id):
    """Show/hide the update banner on the card, in place.

    Only when the card is on the main view - never yank Pobitra
    out of a submenu or Smart Scan; the banner is waiting on the
    main card when he goes back. One caption edit, no new message.
    """
    state = _cards.get(chat_id)
    if not state or state.get("scan") or not state.get("main_view"):
        return
    await _show(bot, chat_id, _main_caption(_cfg), _main_markup())


async def _check_update_bg(bot, chat_id):
    """One background GitHub VERSION check (never blocks a tap)."""
    _update_state["checking"] = True
    _update_state["last_check"] = time.monotonic()
    try:
        remote = await asyncio.to_thread(
            updater.check_remote_version, 10)
    except Exception as e:
        # Offline / GitHub hiccup: keep the previous state, stay quiet.
        tasks.log(f"Update awareness check failed (ignored): {e}")
        return
    finally:
        _update_state["checking"] = False
    local = updater.current_version()
    available = remote if updater.is_newer(remote, local) else None
    if available == _update_state.get("available"):
        return  # nothing changed - no edit, no spam
    _update_state["available"] = available
    _update_state["changelog"] = ""
    if available:
        try:
            _update_state["changelog"] = await asyncio.to_thread(
                updater.fetch_changelog_section, available, 10)
        except Exception:
            pass  # banner without notes beats no banner
    if available:
        tasks.log(f"Update awareness: v{available} available "
                   f"(running v{local}) - banner on main card")
    await _refresh_card_for_update(bot, chat_id)


def _maybe_check_update(bot, chat_id, force=False):
    """Fire-and-forget update check, throttled to 1 per 2 min
    for click-triggered checks (periodic passes force=True)."""
    if _update_state.get("checking"):
        return
    if not force and (time.monotonic() - _update_state["last_check"]
                      < _UPDATE_CLICK_THROTTLE):
        return
    asyncio.create_task(_check_update_bg(bot, chat_id))


def start_update_watch(bot, chat_id):
    """Automatic check every 30 min (plus one shortly after start),
    so the banner appears even if no button is tapped. Idempotent."""
    task = _update_state.get("watch_task")
    if task and not task.done():
        return

    async def _watch():
        await asyncio.sleep(60)  # let startup settle first
        while True:
            _maybe_check_update(bot, chat_id, force=True)
            await asyncio.sleep(_UPDATE_PERIODIC)

    _update_state["watch_task"] = asyncio.create_task(_watch())


def register(app, cfg):
    global _cfg
    _cfg = cfg

    async def start(update, context):
        if not await _guard(cfg, update):
            return
        _delete_user_msg(context.bot, update)
        await _fresh_card(
            context.bot, update.effective_chat.id,
            f"🖥 <b>BulletRemote v{updater.current_version()}</b> ready!\n"
            "Live screen on top, control buttons below 👇")

    async def _show_scan(bot, chat_id, context, page=0, rescan=True,
                         note=None, region=None, markup_override=None,
                         mode_override=None):
        """Smart Scan: numbered markers on screen + matching buttons."""
        state = _cards.get(chat_id)
        if not smart_scan.HAS_UIA:
            await _show(bot, chat_id,
                        "🎯 <b>Smart Scan</b>\n📦 Installing its package "
                        "(comtypes) automatically - progress below, "
                        "then the scan continues by itself...",
                        _main_markup())
            ok, result = await ensure_deps(bot, chat_id, only=["comtypes"])
            if not ok or not smart_scan.HAS_UIA:
                if state:
                    state["scan"] = False
                await _show(bot, chat_id,
                            "🎯 " + _deps_fail_text("Smart Scan", result),
                            menus.deps_retry_menu("smart_scan"))
                return
        if rescan:
            elements, title, err = await asyncio.to_thread(smart_scan.scan)
        else:
            elements, title, err = (smart_scan.cached(),
                                    smart_scan.window_title(), None)
            if not elements:
                err = "That scan is old. Tap Smart Scan again."
        if err:
            if state:
                state["scan"] = False
            await _show(bot, chat_id,
                        f"🎯 <b>Smart Scan</b>\n{_esc(err)}",
                        menus.scan_fail_menu())
            _post_action_refresh(bot, chat_id, delay=1)
            return
        if region:
            sw, sh = input_control.screen_size()
            rect = screenshot.region_rect(region, sw, sh)
            caption, markup, found = _region_caption_markup(
                elements, region, rect, note=note)
            if not found:
                if state:
                    state["scan"] = False
                await _show(bot, chat_id,
                            "🔎 <b>Region Scan</b>\nNothing tappable "
                            "in that region. Try another region or "
                            "Full Smart Scan.", menus.region_menu(live_on=_live_on()))
                return
            markers = [(num, it["rect"], it["is_field"],
                        bool(it.get("desktop")))
                       for num, _idx, it in found]
            region_map = [idx for _n, idx, _it in found]
        else:
            caption, markup, page = _scan_caption_markup(
                elements, title, page, note=note,
                double_next=bool((state or {}).get("double_next")))
            markers = [(i + 1, it["rect"], it["is_field"],
                        bool(it.get("desktop")))
                       for i, it in enumerate(elements)]
            region_map = None
        context.user_data["scan_page"] = page
        try:
            if region:
                data = await asyncio.to_thread(
                    screenshot.capture_region_scan_frame, markers, rect)
            else:
                data = await asyncio.to_thread(
                    screenshot.capture_scan_frame, markers)
        except Exception as e:
            if state:
                state["scan"] = False
            await _show(bot, chat_id,
                        "🎯 <b>Smart Scan</b>\nScreenshot failed "
                        f"({_esc(e)}). Is the PC locked?",
                        menus.scan_fail_menu())
            return
        if not state:
            await send_live_card(bot, chat_id)
            state = _cards.get(chat_id)
        state["scan"] = True
        state["mode"] = mode_override or "scan"
        if markup_override is not None:
            markup = markup_override
        state["scan_region"] = region
        state["region_map"] = region_map
        state["scan_page"] = page
        state["scan_gen"] = state.get("scan_gen", 0) + 1
        state["last_scan_edit_at"] = time.monotonic()
        state["caption"] = caption[:1024]
        state["markup"] = markup
        state["main_view"] = False
        state["hash"] = None
        try:
            await bot.edit_message_media(
                chat_id=chat_id, message_id=state["message_id"],
                media=InputMediaPhoto(media=io.BytesIO(data),
                                      caption=state["caption"],
                                      parse_mode="HTML"),
                reply_markup=markup)
        except BadRequest as e:
            if "not modified" in str(e).lower():
                pass
            else:  # card deleted / text card -> fresh photo card
                _stop_card(chat_id)
                msg = await bot.send_photo(
                    chat_id, photo=io.BytesIO(data),
                    caption=state["caption"], parse_mode="HTML",
                    reply_markup=markup)
                message_store.track_message(msg)
                _cards[chat_id] = {"message_id": msg.message_id,
                                   "task": None, "hash": None,
                                   "caption": caption[:1024],
                                   "markup": markup, "live": _live_on(),
                                   "last_interaction_at": time.monotonic(),
                                   "main_view": False, "scan": True,
                                   "scan_page": page,
                                   "last_scan_edit_at": time.monotonic()}
                _ensure_loop(bot, chat_id)
        except RetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except TelegramError:
            pass
        tasks.log(f"Smart Scan{' region=' + region if region else ''}: "
                  f"{len(elements)} elements, window: {title}")

    async def _scan_tap(bot, chat_id, context, idx, region=None):
        """Tap scan element idx (button or typed number), then re-scan."""
        _st = _cards.get(chat_id)
        force_double = bool(_st and _st.get("double_next"))
        if _st:
            _st["double_next"] = False
            _st["scan_gen"] = _st.get("scan_gen", 0) + 1
            _st["scan_busy"] = True
        try:
            item = await asyncio.to_thread(
                smart_scan.click_cached, idx, force_double)
        finally:
            _st = _cards.get(chat_id)
            if _st:
                _st["scan_busy"] = False
        tasks.log(f"Smart Scan tap #{idx + 1}: {item['name']} "
                  f"({item['type']})")
        if item["is_field"]:
            state = _cards.get(chat_id)
            if state:
                state["scan"] = True  # stay in Scan mode (v4.7)
                state["mode"] = "scan_type"
            context.user_data["awaiting"] = "type"
            await _show(
                bot, chat_id,
                f"⌨️ <b>{_esc(item['name'])}</b> selected 👆\n"
                "Now send your text here in a message — it will "
                "be typed into that field (or send <b>ctrl+v</b> "
                "to paste). Then tap the big "
                "✅ Search / Enter button to submit.",
                menus.type_menu(in_scan=True, region=region, live_on=_live_on()),
                mode="scan_type")
            _post_action_refresh(bot, chat_id, delay=1)
        else:
            await asyncio.sleep(2)  # let the page react
            await _show_scan(
                bot, chat_id, context, page=0, region=region,
                note=f"👆 Tapped <b>{_esc(item['name'])}</b> — "
                     "fresh scan 👇")

    async def on_callback(update, context):
        if not await _guard(cfg, update):
            await update.callback_query.answer("Access denied.", show_alert=True)
            return
        q = update.callback_query
        await q.answer()
        message_store.track_message(q.message)
        data = q.data or ""
        if data == "retry":
            data = context.user_data.get("last_callback", "menu")
        elif data not in ("noop",):
            context.user_data["last_callback"] = data
        chat = q.message.chat
        chat_id = chat.id
        bot = context.bot
        if data != "noop":
            _touch_live(chat_id)
            _last_action["text"] = data
            _last_action["at"] = datetime.now()

        # v3.6 update awareness: any button tap may trigger a
        # background VERSION check (throttled, non-blocking), and
        # makes sure the 30-min watcher is running.
        start_update_watch(bot, chat_id)
        if data not in ("update", "update_confirm"):
            _maybe_check_update(bot, chat_id)

        # If the tapped message is a photo and we have no card state
        # (e.g. after agent restart), adopt it as the live card.
        if chat_id not in _cards and q.message.photo:
            _cards[chat_id] = {"message_id": q.message.message_id,
                               "task": None, "hash": None,
                               "last_edit_at": 0, "last_change_at": 0,
                               "caption": _main_caption(cfg),
                               "markup": _main_markup(), "live": _live_on(),
                               "last_interaction_at": time.monotonic()}
            _ensure_loop(bot, chat_id)

        # Leaving Smart Scan for any other menu resumes the live
        # photo. Type / Shortcuts / keys are Scan-mode controls
        # (v4.7) - they must NOT kick him out of Scan mode.
        _scan_safe = ("smart_scan", "type_text", "type_mode_enter",
                      "type_mode_plain", "shortcuts", "shortcut_type",
                      "enter_ok", "refresh", "ss", "live_toggle",
                      "start_live", "stop_live", "resume_live")
        if (not data.startswith(("scan", "region", "shortcuts_page:",
                                 "hotkey:", "key:"))
                and data not in _scan_safe):
            state = _cards.get(chat_id)
            if state and state.get("scan"):
                state["scan"] = False
                state["scan_region"] = None
                if state.get("mode") in ("scan", "scan_dpad"):
                    state["mode"] = None
                _post_action_refresh(bot, chat_id, delay=1)

        try:
            if data == "menu":
                await _show(bot, chat_id, _main_caption(cfg), _main_markup())

            elif data in ("refresh", "ss"):
                # 🔄 Refresh (v4.8, top row everywhere): instantly
                # show the CURRENT PC state WITHOUT leaving the
                # current mode - in Scan it re-scans (markers stay
                # correct, D-Pad/type/shortcuts keyboards stay),
                # elsewhere it force-refreshes the photo in place.
                # Does NOT change the Live on/off setting.
                state = _cards.get(chat_id)
                if state and state.get("scan"):
                    state["retry_until"] = 0
                    ok = await _refresh_scan_live(bot, chat_id)
                    if not ok and not state.get("scan_busy"):
                        await _show_scan(
                            bot, chat_id, context, page=0,
                            region=state.get("scan_region"))
                elif state:
                    if state.get("main_view"):
                        await _show(bot, chat_id, _main_caption(cfg),
                                    _main_markup())
                    await _edit_card_photo(bot, chat_id, force=True)
                else:
                    await _show(bot, chat_id, _main_caption(cfg),
                                _main_markup())
                    await _edit_card_photo(bot, chat_id, force=True)

            elif data in ("live_toggle", "start_live", "stop_live"):
                # 🔴/⚪ Live on/off (v3.0). OFF = screenshot-only mode:
                # no auto-refresh, SS button + a fresh screenshot
                # after every click action.
                if data == "start_live":
                    cfg["live_on"] = True
                elif data == "stop_live":
                    cfg["live_on"] = False
                else:
                    cfg["live_on"] = not _live_on()
                save_config(cfg)
                state = _cards.get(chat_id)
                if state:
                    state["live"] = _live_on()
                    state["live_auto_off"] = False
                    _touch_live(chat_id)
                    if _live_on():
                        _ensure_loop(bot, chat_id)
                    elif state.get("task"):
                        state["task"].cancel()
                        state["task"] = None
                tasks.log(f"Live {'ON' if _live_on() else 'OFF'}")
                # v4.8: toggling Live from the top row must not
                # kick him out of Scan/D-Pad/Mouse mode.
                _st = _cards.get(chat_id) or {}
                if _st.get("scan") and _st.get("mode") == "scan_dpad":
                    await _show(
                        bot, chat_id, _st.get("caption") or "🎮 D-Pad",
                        menus.scan_dpad_menu(
                            region=_st.get("scan_region"),
                            live_on=_live_on()), mode="scan_dpad")
                    await _refresh_scan_live(bot, chat_id)
                elif _st.get("scan"):
                    await _show_scan(
                        bot, chat_id, context, page=0, rescan=False,
                        region=_st.get("scan_region"))
                elif _st.get("mode") == "mouse":
                    await _show(bot, chat_id,
                                _st.get("caption") or "🖱️ Mouse",
                                _mouse_menu(context), mode="mouse")
                    await _edit_card_photo(bot, chat_id, force=True)
                elif _st.get("mode") == "keys":
                    await _show(bot, chat_id,
                                _st.get("caption") or "🎮 D-Pad",
                                menus.keys_menu(live_on=_live_on()),
                                mode="keys")
                    await _edit_card_photo(bot, chat_id, force=True)
                else:
                    await _show(bot, chat_id, _main_caption(cfg),
                                _main_markup())
                    await _edit_card_photo(bot, chat_id, force=True)

            # ---------------- v2.3: Enter / Zoom / More / This App ----
            elif data == "enter_ok":
                await asyncio.to_thread(input_control.press_key, "enter")
                tasks.log("Enter/OK pressed")
                await _show(bot, chat_id,
                            "✅ <b>Enter pressed</b> — watch the screen 👆",
                            _main_markup())
                _post_action_refresh(bot, chat_id, delay=1)

            # ---------------- v2.4: Smart Scan ----------------
            elif data == "resume_live":
                cfg["live_on"] = True
                save_config(cfg)
                state = _cards.get(chat_id)
                if state:
                    state["live"] = True
                    state["live_auto_off"] = False
                    _touch_live(chat_id)
                    _ensure_loop(bot, chat_id)
                tasks.log("Live resumed by owner")
                await _show(bot, chat_id, _main_caption(cfg),
                            _main_markup())
                await _edit_card_photo(bot, chat_id, force=True)

            elif data == "smart_scan":
                await _show_scan(bot, chat_id, context, page=0)

            elif data == "region_menu":
                _st = _cards.get(chat_id) or {}
                await _show(bot, chat_id,
                            "🔎 <b>Region Scan</b> — the full numbered "
                            "screen is above 👆 Pick a part of it; "
                            "it zooms in with numbers, typing a "
                            "number clicks the real spot:",
                            menus.region_menu(live_on=_live_on()),
                            mode="region_choose"
                            if _st.get("scan") else None)

            elif data == "region_again":
                # v4.7: from inside a region, FIRST show the FULL
                # numbered screen, region choices below it - so he
                # can see where to go next instead of guessing.
                await _show_scan(
                    bot, chat_id, context, page=0, region=None,
                    note="🖥️ <b>Full screen</b> — now pick the next "
                         "region below 👇 (or type a number here)",
                    markup_override=menus.region_menu(live_on=_live_on()),
                    mode_override="region_choose")

            elif data.startswith("region_scan:"):
                await _show_scan(bot, chat_id, context, page=0,
                                 region=data.split(":", 1)[1])

            elif data.startswith("region_tap:"):
                _r, region, idx = data.split(":", 2)
                await _scan_tap(bot, chat_id, context, int(idx),
                                region=region)

            elif data.startswith("scan_page:"):
                await _show_scan(bot, chat_id, context,
                                 page=int(data.split(":")[1]),
                                 rescan=False)

            elif data.startswith("scan_tap:"):
                await _scan_tap(bot, chat_id, context,
                                int(data.split(":")[1]))

            elif data == "scan_double_toggle":
                state = _cards.get(chat_id)
                if state:
                    state["double_next"] = not state.get("double_next")
                await _show_scan(
                    bot, chat_id, context,
                    page=context.user_data.get("scan_page", 0),
                    rescan=False,
                    region=(state or {}).get("scan_region"),
                    note=("🖱️🖱️ <b>Double-click ON</b> — next number "
                          "tap double-clicks (opens files/icons)."
                          if state and state.get("double_next") else
                          "🖱️ Double-click off — desktop icons still "
                          "double-click automatically."))

            elif data == "scan_dpad":
                # v3.2: D-pad inside Smart Scan - markers stay on
                # the photo, only caption + buttons swap.
                state = _cards.get(chat_id)
                if state:
                    state["scan"] = True
                    state["mode"] = "scan_dpad"
                await _show(
                    bot, chat_id,
                    "🎮 <b>D-Pad navigation</b> — arrows move the "
                    "selection on the PC, ⏎ OK opens it.\n"
                    "Live screen keeps refreshing; D-Pad stays. "
                    "🎯 Smart Scan below returns to scan controls.",
                    menus.scan_dpad_menu(
                        region=(state or {}).get("scan_region"),
                        live_on=_live_on()),
                    mode="scan_dpad")

            elif data.startswith("scan_key:"):
                name = data.split(":", 1)[1]
                await asyncio.to_thread(input_control.press_key, name)
                tasks.log(f"Scan D-Pad key: {name}")
                if name == "enter":
                    await asyncio.sleep(1.5)
                    state = _cards.get(chat_id)
                    if state:
                        state["mode"] = "scan_dpad"
                        state["last_scan_edit_at"] = 0
                    await _refresh_scan_live(bot, chat_id)

            elif data == "scan_back":
                _st = _cards.get(chat_id) or {}
                await _show_scan(
                    bot, chat_id, context,
                    page=context.user_data.get("scan_page", 0),
                    rescan=False, region=_st.get("scan_region"))

            elif data == "scan_exit":
                state = _cards.get(chat_id)
                if state:
                    state["scan"] = False
                    state["scan_region"] = None
                await _show(bot, chat_id, _main_caption(cfg),
                            _main_markup())
                await _edit_card_photo(bot, chat_id, force=True)

            elif data == "more":
                await _show(bot, chat_id, "➕ <b>More</b> — pick an option:",
                            menus.more_menu(_live_on()))

            elif data == "zoom_menu":
                await _show(bot, chat_id,
                            "🔍 <b>Zoom view</b> — make the screen bigger "
                            "on your phone. Current: "
                            f"<b>{_zoom(cfg)}</b>",
                            menus.zoom_menu(_zoom(cfg)))

            elif data.startswith("zoom:"):
                cfg["zoom_view"] = data.split(":", 1)[1]
                save_config(cfg)
                tasks.log(f"Zoom view: {_zoom(cfg)}")
                await _show(bot, chat_id,
                            f"🔍 Zoom: <b>{_zoom(cfg)}</b> — screen "
                            "updated 👆", menus.zoom_menu(_zoom(cfg)))
                await _edit_card_photo(bot, chat_id, force=True)

            elif data == "this_app":
                info = await asyncio.to_thread(
                    window_control.foreground_info)
                proc, title = info["process"], info["title"]
                browsers = ("chrome.exe", "msedge.exe", "firefox.exe",
                            "brave.exe", "opera.exe", "vivaldi.exe")
                if proc in browsers:
                    name, markup = "Browser", menus.browser_app_menu()
                elif proc == "explorer.exe":
                    name, markup = "File Explorer", menus.explorer_app_menu()
                else:
                    name = proc.replace(".exe", "") or title or "this app"
                    markup = menus.generic_app_menu()
                await _show(bot, chat_id,
                            f"📱 <b>This App: {_esc(name)}</b>\n"
                            f"🪟 {_esc(title or '—')}\n"
                            "Controls for the front app, phone-style 👇",
                            markup)

            elif data.startswith("ctx:"):
                await _do_ctx(bot, chat_id, context, data[4:])

            elif data == "type_mode_enter":
                context.user_data["awaiting"] = "type_enter"
                await _show(bot, chat_id,
                            "⌨️ Send your text now — I will type it and "
                            "press <b>Enter</b> for you ✅",
                            menus.type_menu(live_on=_live_on()))

            elif data == "type_mode_plain":
                context.user_data["awaiting"] = "type"
                await _show(bot, chat_id,
                            "⌨️ Send your text now — typed only, no Enter. "
                            "Tap ✅ Search / Enter when ready.",
                            menus.type_menu(live_on=_live_on()))

            # ---------------- Apps (one tap open, v3.0 scan) ----------------
            elif data in ("apps", "apps_refresh") or \
                    data.startswith("apps_page:"):
                refresh = data == "apps_refresh"
                page = int(data.split(":")[1]) \
                    if data.startswith("apps_page:") else 0
                apps = await asyncio.to_thread(
                    apps_detect.scan_apps, cfg, refresh)
                for a in apps:
                    a["running"] = bool(a.get("process_name")) and \
                        system_info.is_running(a["process_name"])
                context.user_data["apps"] = apps
                pages = max(1, (len(apps) + menus.APPS_PAGE_SIZE - 1)
                            // menus.APPS_PAGE_SIZE)
                page = max(0, min(page, pages - 1))
                if not apps:
                    await _show(bot, chat_id,
                                "🚀 <b>Apps</b>\nNo apps found on this PC. "
                                "Tap Refresh Apps to scan again.",
                                _main_markup())
                else:
                    note = "🔄 Re-scanned the PC. " if refresh else ""
                    await _show(
                        bot, chat_id,
                        f"🚀 <b>Apps</b> — {note}{len(apps)} apps found "
                        f"(Start Menu + Desktop), page {page + 1}/{pages}.\n"
                        "One tap opens it. 🟢 = already running.\n"
                        "New app installed? Tap 🔄 Refresh Apps.",
                        menus.apps_menu(apps, page, pages))

            elif data in ("projects", "projects_refresh") or \
                    data.startswith("projects_page:"):
                refresh = data == "projects_refresh"
                page = int(data.split(":")[1]) \
                    if data.startswith("projects_page:") else 0
                projects = await asyncio.to_thread(
                    apps_detect.scan_python_projects, cfg, refresh)
                context.user_data["projects"] = projects
                pages = max(1, (len(projects)
                                + menus.PROJECTS_PAGE_SIZE - 1)
                            // menus.PROJECTS_PAGE_SIZE)
                page = max(0, min(page, pages - 1))
                if not projects:
                    await _show(
                        bot, chat_id,
                        "🐍 <b>Python Projects</b>\nNo project folders "
                        "with .py files found on Desktop / Documents / "
                        "home. Tap 🔄 Refresh Projects after adding one.",
                        menus.projects_menu([], 0, 1))
                else:
                    note = "🔄 Re-scanned. " if refresh else ""
                    await _show(
                        bot, chat_id,
                        f"🐍 <b>Python Projects</b> — {note}"
                        f"{len(projects)} found, page {page + 1}/{pages}.\n"
                        "Tap a project to run it (main.py first). "
                        "It runs in background; result arrives here.",
                        menus.projects_menu(projects, page, pages))

            elif data.startswith("project:"):
                proj = context.user_data["projects"][
                    int(data.split(":")[1])]

                async def _project_done(sid, lbl, code, dur, out):
                    status = "✅" if code == 0 else "❌"
                    message_store.track_message(await chat.send_message(
                        f"{status} <b>{_esc(lbl)}</b> finished\n"
                        f"Exit code: {code} · Time: {dur:.1f}s\n\n"
                        f"<pre>{_esc(out)}</pre>", parse_mode="HTML"))
                    _post_action_refresh(bot, chat_id, delay=1)

                try:
                    # timeout=0: projects/bots run until stopped -
                    # never auto-killed (v3.2 independence fix).
                    sid = await tasks.start_script(
                        proj["folder"], proj["entry"],
                        f"{proj['name']} ({proj['entry']})",
                        0, _project_done)
                    tasks.log(f"Python project run: {proj['name']} "
                              f"({proj['entry']}) #{sid}")
                    await _show(
                        bot, chat_id,
                        f"🐍 <b>{_esc(proj['name'])}</b> running "
                        f"(<code>{_esc(proj['entry'])}</code>, #{sid}).\n"
                        "It runs independently - other projects/bots "
                        "keep running too. Stop it: "
                        "More → Scripts → Running Scripts.",
                        _main_markup())
                    _post_action_refresh(bot, chat_id, delay=2)
                except Exception as e:
                    await _show(bot, chat_id,
                                f"❌ Could not run "
                                f"<b>{_esc(proj['name'])}</b>: {_esc(e)}",
                                _main_markup())

            elif data.startswith("app:"):
                a = context.user_data["apps"][int(data.split(":")[1])]
                try:
                    await asyncio.to_thread(_open_path, a["path"])
                    tasks.log(f"App open: {a['name']}")
                    await _show(bot, chat_id,
                                f"✅ <b>{_esc(a['name'])}</b> opening... "
                                "watch the screen 👆", _main_markup())
                    _post_action_refresh(bot, chat_id)
                except Exception as e:
                    await _show(bot, chat_id,
                                f"❌ {_esc(a['name'])} could not be opened: {_esc(e)}",
                                _main_markup())

            elif data == "apps_close" or \
                    data.startswith("apps_close_page:"):
                page = int(data.split(":")[1]) \
                    if data.startswith("apps_close_page:") else 0
                apps = context.user_data.get("apps", [])
                await _show(bot, chat_id,
                            "⏹ <b>Close an app</b> — tap to close:",
                            menus.apps_close_menu(apps, page))

            elif data.startswith("app_close_ask:"):
                idx = int(data.split(":")[1])
                a = context.user_data["apps"][idx]
                await _show(bot, chat_id,
                            f"⚠️ Close <b>{_esc(a['name'])}</b>? "
                            "Unsaved work may be lost.",
                            menus.confirm_menu(f"app_close:{idx}",
                                               "⏹ Yes, close it", back="apps"))

            elif data.startswith("app_close:"):
                a = context.user_data["apps"][int(data.split(":")[1])]
                n = system_info.close_by_process_name(a.get("process_name", ""))
                tasks.log(f"App close: {a['name']} ({n} process)")
                await _show(bot, chat_id,
                            f"⏹ <b>{_esc(a['name'])}</b> closed ({n} process).",
                            _main_markup())
                _post_action_refresh(bot, chat_id)

            # ---------------- Scripts ----------------
            elif data == "scripts" or data.startswith("scripts_page:"):
                page = int(data.split(":")[1]) \
                    if data.startswith("scripts_page:") else 0
                items = tasks.list_all_scripts(cfg)
                context.user_data["script_items"] = items
                if not items:
                    await _show(
                        bot, chat_id,
                        "🐍 <b>Scripts</b>\nNo .py / .js / .bat files found in "
                        f"<code>{_esc(cfg.get('scripts_folder'))}</code> or Desktop.",
                        _main_markup())
                else:
                    await _show(bot, chat_id,
                                "🐍 <b>Scripts</b> — tap to run:",
                                menus.scripts_menu(
                                    [i[0] for i in items], page))

            elif data.startswith("script:"):
                idx = int(data.split(":")[1])
                label = context.user_data["script_items"][idx][0]
                await _show(bot, chat_id,
                            f"⚠️ Run <b>{_esc(label)}</b>?",
                            menus.confirm_menu(f"script_run:{idx}",
                                               "▶️ Yes, run it", back="scripts"))

            elif data.startswith("script_run:"):
                idx = int(data.split(":")[1])
                label, folder, name = context.user_data["script_items"][idx]

                async def _script_done(sid, lbl, code, dur, out):
                    status = "✅" if code == 0 else "❌"
                    message_store.track_message(await chat.send_message(
                        f"{status} <b>{_esc(lbl)}</b> finished\n"
                        f"Exit code: {code} · Time: {dur:.1f}s\n\n"
                        f"<pre>{_esc(out)}</pre>", parse_mode="HTML"))
                    _post_action_refresh(bot, chat_id, delay=1)

                try:
                    sid = await tasks.start_script(
                        folder, name, label,
                        int(cfg.get("script_timeout_seconds", 300)),
                        _script_done)
                    await _show(bot, chat_id,
                                f"▶️ <b>{_esc(label)}</b> started in background "
                                f"(#{sid}).\nMenus and live screen keep working. "
                                "Result will arrive here when done.\n"
                                "Stop it anytime: Scripts → Running Scripts.",
                                _main_markup())
                    _post_action_refresh(bot, chat_id, delay=2)
                except Exception as e:
                    await _show(bot, chat_id,
                                f"❌ Could not start <b>{_esc(label)}</b>: {_esc(e)}",
                                _main_markup())

            elif data == "scripts_running" or \
                    data.startswith("scripts_running_page:"):
                page = int(data.split(":")[1]) \
                    if data.startswith("scripts_running_page:") else 0
                running = tasks.list_running()
                await _show(bot, chat_id,
                            "▶️ <b>Running Scripts</b>" if running else
                            "▶️ <b>Running Scripts</b>\nNothing is running now.",
                            menus.running_scripts_menu(running, page))

            elif data.startswith("script_stop:"):
                sid = int(data.split(":")[1])
                ok = await tasks.stop_script(sid)
                await _show(bot, chat_id,
                            "⏹️ Script stop requested." if ok else
                            "That script already finished.",
                            menus.running_scripts_menu(tasks.list_running()))

            # ---------------- Browser ----------------
            elif data == "browser":
                await _show(bot, chat_id,
                            "🌐 <b>Browser</b> — tap a site to open it:",
                            menus.browser_menu())

            elif data.startswith("url:"):
                key = data.split(":", 1)[1]
                url = dict((k, u) for _, k, u in menus.QUICK_SITES)[key]
                await asyncio.to_thread(webbrowser.open, url)
                tasks.log(f"Browser open: {url}")
                await _show(bot, chat_id,
                            f"🌐 Opening <b>{_esc(url)}</b>... watch the screen 👆",
                            _main_markup())
                _post_action_refresh(bot, chat_id, delay=3)

            elif data == "url_custom":
                context.user_data["awaiting"] = "url"
                await _show(bot, chat_id,
                            "🔗 Send the URL in a message now "
                            "(e.g. youtube.com) and I will open it.",
                            _main_markup())

            # ---------------- Type text / keys / mouse ----------------
            elif data == "type_text":
                context.user_data["awaiting"] = "type"
                _st = _cards.get(chat_id) or {}
                _in_scan = bool(_st.get("scan"))
                await _show(bot, chat_id,
                            "⌨️ <b>Type Text</b>\n"
                            "Send your text here in a message — it "
                            "will be typed into the focused field 👆\n"
                            "Shortcut commands work too: send "
                            "<b>ctrl+v</b>, <b>alt+tab</b>, <b>win+d</b>.\n"
                            "After typing, tap the big ✅ Search / "
                            "Enter button to submit.",
                            menus.type_menu(
                                in_scan=_in_scan,
                                region=_st.get("scan_region"),
                                live_on=_live_on()),
                            mode="scan_type" if _in_scan else None)

            elif data == "keys":
                await _show(bot, chat_id,
                            "🎮 <b>D-Pad</b> — navigate like a controller:",
                            menus.keys_menu(live_on=_live_on()), mode="keys")

            elif data == "keys_more":
                await _show(bot, chat_id,
                            "➕ <b>More Keys</b> — media, volume, Ctrl:",
                            menus.keys_more_menu())

            elif data == "shortcuts" or data.startswith("shortcuts_page:"):
                page = int(data.split(":")[1]) \
                    if data.startswith("shortcuts_page:") else 0
                _st = _cards.get(chat_id) or {}
                _in_scan = bool(_st.get("scan"))
                _size = 9 if _in_scan else menus.SHORTCUTS_PAGE_SIZE
                pages = max(1, (len(menus.SHORTCUTS) + _size - 1)
                            // _size)
                await _show(
                    bot, chat_id,
                    f"⚡ <b>Shortcuts</b> — page {page + 1}/{pages}, "
                    "most used first. Tap one, it presses on the "
                    "PC 👆\nOr just <b>type it</b>: send "
                    "<b>ctrl+v</b> / <b>alt+tab</b> / <b>win+d</b>.",
                    menus.shortcuts_menu(page, in_scan=_in_scan, live_on=_live_on()),
                    mode="scan_shortcuts" if _in_scan else None)

            elif data == "shortcut_type":
                context.user_data["awaiting"] = "shortcut"
                _st = _cards.get(chat_id) or {}
                _in_scan = bool(_st.get("scan"))
                await _show(
                    bot, chat_id,
                    "⌨️ <b>Type a shortcut</b> and send it:\n"
                    "<b>ctrl+v</b> paste · <b>ctrl+c</b> copy · "
                    "<b>ctrl+z</b> undo\n"
                    "<b>alt+tab</b> switch app · <b>win+d</b> "
                    "desktop · <b>win+e</b> Explorer\n"
                    "Modifiers: ctrl / alt / shift / win + one key.",
                    menus.shortcuts_menu(0, in_scan=_in_scan, live_on=_live_on()),
                    mode="scan_shortcuts" if _in_scan else None)

            elif data.startswith("key:"):
                name = data.split(":", 1)[1]
                await asyncio.to_thread(input_control.press_key, name)
                tasks.log(f"Key press: {name}")
                _st = _cards.get(chat_id) or {}
                if _st.get("scan"):
                    _st["last_scan_edit_at"] = 0
                else:
                    _post_action_refresh(bot, chat_id, delay=0.7)

            elif data.startswith("hotkey:"):
                combo = data.split(":", 1)[1].split("+")
                await asyncio.to_thread(input_control.hotkey, *combo)
                tasks.log(f"Hotkey: {'+'.join(combo)}")
                _st = _cards.get(chat_id) or {}
                if _st.get("scan"):
                    _st["last_scan_edit_at"] = 0
                else:
                    _post_action_refresh(bot, chat_id, delay=0.7)

            elif data == "mouse":
                await _show(
                    bot, chat_id,
                    "🖱️ <b>Mouse Pad</b> — red circle = cursor 👆\n"
                    "Tap a direction to glide there (same direction "
                    "again = faster 🚀), centre = Click.\n"
                    "Step/speed/scroll live in ⚙️ Mouse Settings; "
                    "🔒 Drag Lock holds the button to drag things.",
                    _mouse_menu(context), mode="mouse")

            elif data == "mouse_settings":
                await _show(bot, chat_id,
                            "⚙️ <b>Mouse Settings</b> — step size, "
                            "glide speed, scroll, zones:",
                            _mouse_settings_menu(context))

            elif data.startswith("mpreset:"):
                presets = {"fine": (5, "slow"), "normal": (40, "normal"),
                           "fast": (120, "fast")}
                step, speed = presets.get(data.split(":", 1)[1],
                                          (40, "normal"))
                cfg["mouse_step"], cfg["mouse_speed"] = step, speed
                save_config(cfg)
                await _show(bot, chat_id,
                            f"⚙️ <b>Mouse preset: {data.split(':',1)[1]}</b>"
                            f" — step {step}px, glide {speed} 👆",
                            _mouse_settings_menu(context))

            elif data.startswith("mstep:"):
                cfg["mouse_step"] = int(data.split(":")[1])
                save_config(cfg)
                await _show(bot, chat_id,
                            f"⚙️ <b>Mouse Settings</b> — step "
                            f"<b>{cfg['mouse_step']}px</b> per tap 👆",
                            _mouse_settings_menu(context))

            elif data.startswith("mspeed:"):
                cfg["mouse_speed"] = data.split(":")[1]
                save_config(cfg)
                await _show(bot, chat_id,
                            f"⚙️ <b>Mouse Settings</b> — glide speed "
                            f"<b>{cfg['mouse_speed']}</b> 👆",
                            _mouse_settings_menu(context))

            elif data == "mdrag":
                if context.user_data.get("mouse_dragging"):
                    await asyncio.to_thread(input_control.mouse_up)
                    context.user_data["mouse_dragging"] = False
                    text = "🔓 Drag released — dropped there 👆"
                else:
                    await asyncio.to_thread(input_control.mouse_down)
                    context.user_data["mouse_dragging"] = True
                    text = ("🔒 <b>Drag locked</b> — button held. "
                            "Tap directions to drag, then "
                            "🔓 Release Drag to drop 👆")
                tasks.log("Mouse drag lock toggled")
                await _show(bot, chat_id, text, _mouse_menu(context))
                _post_action_refresh(bot, chat_id, delay=1)

            elif data.startswith("mrepeat:"):
                times = int(data.split(":")[1])
                last = context.user_data.get("last_nudge")
                if last:
                    dx, dy = last
                    for _ in range(times):
                        await asyncio.to_thread(
                            input_control.smooth_nudge, dx, dy,
                            _mouse_speed(cfg))
                _post_action_refresh(bot, chat_id, delay=1)

            elif data.startswith("zone:"):
                c, r = int(data[5]), int(data[6])
                await asyncio.to_thread(input_control.move_to_zone, c, r)
                _post_action_refresh(bot, chat_id, delay=1)

            elif data.startswith("click:"):
                kind = data.split(":", 1)[1]
                if context.user_data.get("mouse_dragging"):
                    await asyncio.to_thread(input_control.mouse_up)
                    context.user_data["mouse_dragging"] = False
                if kind == "double":
                    await asyncio.to_thread(input_control.click, "left", 2)
                else:
                    await asyncio.to_thread(input_control.click, kind, 1)
                tasks.log(f"Mouse click: {kind}")
                _post_action_refresh(bot, chat_id, delay=1)

            elif data == "scroll_menu":
                await _show(bot, chat_id,
                            "↕️ <b>Scroll</b> — tap, page, or timed "
                            "auto-scroll (3/5/10s):",
                            menus.scroll_menu(
                                chat_id in _scroll_tasks))

            elif data == "scroll_stop":
                task = _scroll_tasks.pop(chat_id, None)
                if task:
                    task.cancel()
                await _show(bot, chat_id, "⏹️ <b>Scroll stopped</b>",
                            menus.scroll_menu(False))
                _post_action_refresh(bot, chat_id, delay=1)

            elif data.startswith("tscroll:"):
                _t, direction, secs = data.split(":")
                secs = max(1, min(10, int(secs)))
                old = _scroll_tasks.pop(chat_id, None)
                if old:
                    old.cancel()
                async def _timed_scroll(direction=direction, secs=secs):
                    try:
                        end = time.monotonic() + secs
                        amount = 3 if direction == "up" else -3
                        while time.monotonic() < end:
                            await asyncio.to_thread(
                                input_control.scroll, amount)
                            await asyncio.sleep(0.5)
                    except asyncio.CancelledError:
                        pass
                    finally:
                        _scroll_tasks.pop(chat_id, None)
                        _post_action_refresh(bot, chat_id, delay=1)
                _scroll_tasks[chat_id] = asyncio.create_task(
                    _timed_scroll())
                tasks.log(f"Timed scroll {direction} {secs}s")
                await _show(bot, chat_id,
                            f"↕️ <b>Scrolling {direction} for {secs}s</b>"
                            " — tap ⏹️ Stop Scroll to stop early.",
                            menus.scroll_menu(True))

            elif data.startswith("scroll:"):
                amount = 5 if data.endswith("up") else -5
                await asyncio.to_thread(input_control.scroll, amount)
                _post_action_refresh(bot, chat_id, delay=1)

            elif data == "noop":
                pass

            elif data.startswith("nudge:"):
                _, dx, dy = data.split(":")
                dx, dy = int(dx), int(dy)
                # Smart acceleration: same direction tapped again
                # quickly glides further (x1 -> x1.6 -> x2.4 -> x3.5),
                # like flicking a touchpad. New direction = reset.
                import time as _time
                now = _time.time()
                last = context.user_data.get("last_nudge")
                streak = context.user_data.get("nudge_streak", 0)
                if (last == (dx, dy)
                        and now - context.user_data.get(
                            "last_nudge_at", 0) < 3.0):
                    streak = min(streak + 1, 3)
                else:
                    streak = 0
                factor = (1, 1.4, 1.9, 2.5)[streak]
                context.user_data["last_nudge"] = (dx, dy)
                context.user_data["nudge_streak"] = streak
                context.user_data["last_nudge_at"] = now
                await asyncio.to_thread(
                    input_control.smooth_nudge,
                    int(dx * factor), int(dy * factor),
                    _mouse_speed(cfg))
                _post_action_refresh(bot, chat_id, delay=0.6)

            elif data == "click_name":
                if not ui_click.HAS_UIA:
                    await _show(bot, chat_id,
                                "👆 <b>Click by Name</b>\n"
                                "📦 Installing its package (comtypes) "
                                "automatically - progress below, then "
                                "the list appears by itself...",
                                _mouse_menu(context))
                    ok, result = await ensure_deps(
                        bot, chat_id, only=["comtypes"])
                    if not ok or not ui_click.HAS_UIA:
                        await _show(
                            bot, chat_id,
                            "👆 " + _deps_fail_text("Click by Name", result),
                            menus.deps_retry_menu("click_name", back="mouse"))
                        _post_action_refresh(bot, chat_id, delay=1)
                        return
                groups, title, err = await asyncio.to_thread(
                    ui_click.list_clickable)
                if err:
                    await _show(bot, chat_id,
                                f"👆 <b>Click by Name</b>\n{_esc(err)}",
                                _mouse_menu(context))
                else:
                    context.user_data["click_groups"] = groups
                    await _show(
                        bot, chat_id,
                        f"👆 <b>Click by Name</b> — tap a name, it gets "
                        f"clicked on the PC.\n🪟 Front window: "
                        f"<b>{_esc(title or 'unknown')}</b>",
                        menus.click_name_menu(groups))

            elif data.startswith("click_name_page:"):
                page = int(data.split(":")[1])
                await _show(bot, chat_id,
                            "👆 <b>Click by Name</b> — tap a name:",
                            menus.click_name_menu(
                                context.user_data.get("click_groups", []),
                                page))

            elif data == "click_search":
                context.user_data["awaiting"] = "click_search"
                await _show(bot, chat_id,
                            "🔍 Send part of a button/link name now "
                            "(e.g. <b>you</b> for YouTube) and I will "
                            "filter the list.",
                            _mouse_menu(context))

            elif data.startswith("click_el:"):
                idx = int(data.split(":")[1])
                try:
                    name = await asyncio.to_thread(ui_click.click_named, idx)
                    tasks.log(f"Click by name: {name}")
                    await _show(bot, chat_id,
                                f"👆 Clicked <b>{_esc(name)}</b> — watch the screen 👆",
                                _mouse_menu(context))
                except Exception as e:
                    await _show(bot, chat_id,
                                f"❌ Click failed: {_esc(e)}", _mouse_menu(context))
                _post_action_refresh(bot, chat_id, delay=1)

            # ---------------- Windows (corner controls) ----------------
            elif data == "windows" or data.startswith("windows_page:"):
                page = int(data.split(":")[1]) \
                    if data.startswith("windows_page:") else 0
                if data == "windows":
                    wins = await asyncio.to_thread(
                        window_control.list_windows)
                    context.user_data["windows"] = wins
                else:
                    wins = context.user_data.get("windows", [])
                front = window_control.foreground_title()
                await _show(
                    bot, chat_id,
                    f"🪟 <b>Windows</b>\nFront: <b>{_esc(front or '—')}</b>\n"
                    "Top buttons control the front window. "
                    "Tap a window name to bring it front:",
                    menus.windows_menu(
                        wins, front,
                        window_control.is_maximized_foreground(), page))

            elif data.startswith("win_focus:"):
                idx = int(data.split(":")[1])
                hwnd, title = context.user_data["windows"][idx]
                await asyncio.to_thread(window_control.bring_to_front, hwnd)
                tasks.log(f"Window to front: {title}")
                await _show(bot, chat_id,
                            f"🪟 <b>{_esc(title)}</b> brought to front 👆",
                            _main_markup())
                _post_action_refresh(bot, chat_id, delay=1)

            elif data == "win_min":
                title = await asyncio.to_thread(
                    window_control.minimize_foreground)
                tasks.log(f"Window minimize: {title}")
                await _show(bot, chat_id,
                            f"➖ Minimized <b>{_esc(title)}</b>",
                            _main_markup())
                _post_action_refresh(bot, chat_id, delay=1)

            elif data == "win_max":
                title, maximized = await asyncio.to_thread(
                    window_control.toggle_maximize_foreground)
                tasks.log(f"Window {'maximize' if maximized else 'restore'}: {title}")
                await _show(bot, chat_id,
                            f"{'🗖 Maximized' if maximized else '🗗 Restored'} "
                            f"<b>{_esc(title)}</b>", _main_markup())
                _post_action_refresh(bot, chat_id, delay=1)

            elif data == "win_restore":
                title = await asyncio.to_thread(
                    window_control.restore_foreground)
                tasks.log(f"Window restore: {title}")
                await _show(bot, chat_id,
                            f"🗗 Restored <b>{_esc(title)}</b>",
                            _main_markup())
                _post_action_refresh(bot, chat_id, delay=1)

            elif data == "win_close_ask":
                front = window_control.foreground_title()
                await _show(bot, chat_id,
                            f"⚠️ Close <b>{_esc(front)}</b>? "
                            "Unsaved work may be lost.",
                            menus.confirm_menu("win_close",
                                               "✖️ Yes, close it",
                                               back="windows"))

            elif data == "win_close":
                title = await asyncio.to_thread(
                    window_control.close_foreground)
                tasks.log(f"Window close: {title}")
                await _show(bot, chat_id,
                            f"✖️ Closing <b>{_esc(title)}</b>...",
                            _main_markup())
                _post_action_refresh(bot, chat_id, delay=1)

            elif data == "win_desktop":
                await asyncio.to_thread(input_control.hotkey, "win", "d")
                await _show(bot, chat_id, "🖥️ Desktop shown 👆",
                            _main_markup())
                _post_action_refresh(bot, chat_id, delay=1)

            elif data == "win_taskview":
                await asyncio.to_thread(input_control.hotkey, "win", "tab")
                await _show(bot, chat_id,
                            "🗂️ Task View open — use D-Pad arrows + Enter "
                            "in Keys, or tap Windows again.",
                            _main_markup())
                _post_action_refresh(bot, chat_id, delay=1)

            # ---------------- Navigation paths ----------------
            elif data == "navigate":
                await _show(bot, chat_id,
                            "🧭 <b>Navigate</b> — one tap does the whole "
                            "path, no mouse needed:",
                            menus.navigate_menu())

            elif data.startswith("nav:"):
                await _do_nav(bot, chat, chat_id, context, data[4:])

            # ---------------- System ----------------
            elif data == "system":
                await _show(bot, chat_id,
                            "🖥 <b>System</b> — pick an option:",
                            menus.system_menu())

            elif data == "live_status":
                cpu, ram_used, ram_total, ram_pct = \
                    await asyncio.to_thread(system_info.live_status)
                info = await asyncio.to_thread(
                    window_control.foreground_info)
                state = _cards.get(chat_id) or {}
                live_txt = ("paused (auto-off)" if state.get("live_auto_off")
                            else "ON" if _live_on() else "OFF")
                last = _last_action["text"]
                at = _last_action["at"]
                await _show(
                    bot, chat_id,
                    "📊 <b>Live Status</b>\n"
                    "🟢 PC online · BulletRemote "
                    f"v{updater.current_version()}\n"
                    f"🔴 Live: <b>{live_txt}</b> (5s refresh, "
                    "10 min auto-off)\n"
                    f"🪟 Active: <b>{_esc(info['title'] or '—')}</b>\n"
                    f"⚙️ CPU <b>{cpu:.0f}%</b> · RAM "
                    f"<b>{ram_used}/{ram_total} GB</b> ({ram_pct:.0f}%)\n"
                    f"👆 Last action: <b>{_esc(last)}</b>"
                    + (f" · {at:%I:%M:%S %p}" if at else ""),
                    menus.live_status_menu())

            elif data == "status":
                text = await asyncio.to_thread(system_info.system_status)
                await _show(bot, chat_id,
                            text + f"\nBulletRemote: <b>v{updater.current_version()}</b>",
                            menus.system_menu())

            elif data == "processes":
                procs = system_info.top_processes(10)
                context.user_data["procs"] = procs
                labels = [f"{name} · {mem} MB" for _, name, mem in procs]
                await _show(bot, chat_id,
                            "⚙️ <b>Top Processes</b> (by RAM) — tap to close:",
                            menus.list_menu(labels, "proc", back="system"))

            elif data.startswith("list_page:"):
                _lp, prefix, page_s, back = data.split(":", 3)
                if prefix == "proc":
                    labels = [f"{name} · {mem} MB" for _, name, mem
                              in context.user_data.get("procs", [])]
                    title = "⚙️ <b>Top Processes</b> (by RAM) — tap to close:"
                else:
                    labels = [f["name"] for f in cfg.get("files", [])]
                    title = "📁 <b>Files / Folders</b> — tap to open:"
                await _show(bot, chat_id, title,
                            menus.list_menu(labels, prefix, back=back,
                                            page=int(page_s)))

            elif data.startswith("proc:"):
                idx = int(data.split(":")[1])
                pid, name, mem = context.user_data["procs"][idx]
                await _show(bot, chat_id,
                            f"⚠️ Close <b>{_esc(name)}</b> (PID {pid})?",
                            menus.confirm_menu(f"proc_kill:{idx}",
                                               "⏹ Yes, close it",
                                               back="processes"))

            elif data.startswith("proc_kill:"):
                idx = int(data.split(":")[1])
                pid, name, mem = context.user_data["procs"][idx]
                try:
                    killed = await asyncio.to_thread(system_info.kill_process, pid)
                    tasks.log(f"Process kill: {killed} PID {pid}")
                    await _show(bot, chat_id, f"⏹ {_esc(killed)} closed.",
                                _main_markup())
                    _post_action_refresh(bot, chat_id, delay=1)
                except Exception as e:
                    await _show(bot, chat_id,
                                f"❌ Could not close it: {_esc(e)}",
                                _main_markup())

            elif data == "files":
                labels = [f["name"] for f in cfg.get("files", [])]
                await _show(bot, chat_id,
                            "📁 <b>Files / Folders</b> — tap to open:",
                            menus.list_menu(labels, "file", back="system"))

            elif data.startswith("file:"):
                f = cfg["files"][int(data.split(":")[1])]
                try:
                    await asyncio.to_thread(_open_path, f["path"])
                    tasks.log(f"File/folder open: {f['name']}")
                    await _show(bot, chat_id,
                                f"📁 <b>{_esc(f['name'])}</b> opening... 👆",
                                _main_markup())
                    _post_action_refresh(bot, chat_id)
                except Exception as e:
                    await _show(bot, chat_id,
                                f"❌ Could not open it: {_esc(e)}",
                                _main_markup())

            elif data == "log":
                await _show(bot, chat_id,
                            f"📜 <b>Task Log</b>\n\n<pre>{_esc(tasks.recent_log(10))}</pre>",
                            menus.system_menu())

            # ---------------- Power ----------------
            elif data == "power":
                await _show(bot, chat_id,
                            "🔌 <b>Power</b> — careful, these affect the whole PC:",
                            menus.power_menu())

            elif data.startswith("power:"):
                action = data.split(":", 1)[1]
                labels = {"lock": "🔒 Lock the PC", "sleep": "😴 Put PC to sleep",
                          "restart": "🔄 Restart the PC",
                          "shutdown": "🔴 Shut down the PC"}
                await _show(bot, chat_id,
                            f"⚠️ {labels[action]}?",
                            menus.confirm_menu(f"power_do:{action}",
                                               "✅ Yes", back="power"))

            elif data.startswith("power_do:"):
                action = data.split(":", 1)[1]
                if action in ("restart", "shutdown"):
                    # Double confirmation for destructive power actions.
                    await _show(
                        bot, chat_id,
                        f"🚨 <b>Really {action} the PC?</b>\n"
                        "Unsaved work will be lost and BulletRemote will go offline"
                        + (" until the PC is back on." if action == "restart"
                           else " until you turn the PC on again."),
                        menus.confirm_menu(f"power_final:{action}",
                                           f"🚨 Yes, {action} now", back="power"))
                else:
                    await _do_power(bot, chat_id, action)

            elif data.startswith("power_final:"):
                await _do_power(bot, chat_id, data.split(":", 1)[1])

            # ---------------- Settings ----------------
            elif data == "settings":
                status = await asyncio.to_thread(deps.package_status)
                pkg_lines = " · ".join(
                    f"{'✅' if ok else '❌'} {name}" for name, ok in status)
                await _show(bot, chat_id,
                            f"🔧 <b>Settings</b>\n\n"
                            f"Version: <b>v{updater.current_version()}</b>\n"
                            f"Smart refresh (still heartbeat "
                            f"{_interval(cfg)}s) · "
                            f"Auto-clean: "
                            f"{'ON' if _auto_clean(cfg) else 'OFF'}\n"
                            f"Scripts folder: <code>{_esc(cfg.get('scripts_folder'))}</code>\n"
                            f"Packages: {pkg_lines}",
                            _settings_markup())

            elif data == "fix_packages":
                missing = await asyncio.to_thread(deps.missing_packages)
                if not missing:
                    await _show(bot, chat_id,
                                "📦 <b>Packages</b>\n✅ Everything is "
                                "installed - Smart Scan and Click by "
                                "Name are ready 🎯👆",
                                _settings_markup())
                else:
                    names = ", ".join(n for n, _ in missing)
                    await _show(bot, chat_id,
                                f"📦 <b>Fix / Install Packages</b>\n"
                                f"Installing: <b>{_esc(names)}</b>\n"
                                "Progress messages below - this can "
                                "take a minute...",
                                _settings_markup())
                    ok, result = await ensure_deps(bot, chat_id)
                    if ok:
                        await _show(
                            bot, chat_id,
                            "📦 <b>Packages fixed</b> ✅\n"
                            f"Installed: {_esc(', '.join(result['installed']))}\n"
                            "Smart Scan and Click by Name are ready 🎯👆",
                            _settings_markup())
                    else:
                        await _show(
                            bot, chat_id,
                            "📦 " + _deps_fail_text("Packages", result),
                            menus.deps_retry_menu("fix_packages",
                                                  back="settings"))

            elif data == "interval_menu":
                await _show(bot, chat_id,
                            "⏱ <b>Still-screen heartbeat</b>\n"
                            "Movement always sends instantly. This is "
                            "only how often a still screen refreshes "
                            "by itself:",
                            menus.interval_menu(_interval(cfg)))

            elif data.startswith("interval:"):
                cfg["live_interval_seconds"] = int(data.split(":")[1])
                save_config(cfg)
                tasks.log(f"Still heartbeat set to {_interval(cfg)}s")
                await _show(bot, chat_id,
                            f"✅ Still-screen heartbeat: "
                            f"<b>{_interval(cfg)}s</b> "
                            "(movement stays instant).",
                            _settings_markup())

            elif data == "auto_clean_toggle":
                cfg["auto_clean_chat"] = not _auto_clean(cfg)
                save_config(cfg)
                tasks.log(f"Auto-clean chat: "
                          f"{'ON' if _auto_clean(cfg) else 'OFF'}")
                await _show(bot, chat_id,
                            "🧼 <b>Auto-clean chat: "
                            f"{'ON' if _auto_clean(cfg) else 'OFF'}</b>\n"
                            + ("Old bot messages and your command "
                               "messages will be deleted automatically, "
                               "keeping only the live card and the "
                               "latest result."
                               if _auto_clean(cfg) else
                               "Messages will stay in the chat. "
                               "Use 🧹 Clean Chat anytime."),
                            _settings_markup())

            elif data == "clean_chat":
                await _fresh_card(
                    bot, chat_id,
                    f"🧹 Chat cleaned. <b>BulletRemote "
                    f"v{updater.current_version()}</b> live card 👇")
                tasks.log("Old bot messages deleted via Clean Chat button")

            elif data == "stop_agent":
                await _show(bot, chat_id,
                            "🛑 <b>Stop the BulletRemote agent?</b>\n\n"
                            "The bot will go offline and will not respond until "
                            "you start it again on the PC with START.bat "
                            "(or by restarting the PC if auto-start is on).",
                            menus.confirm_menu("stop_confirm",
                                               "🛑 Yes, stop agent",
                                               back="settings"))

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

            # ---------------- Update with progress ----------------
            elif data == "update":
                await _update_check(bot, chat, chat_id)

            elif data == "update_confirm":
                await _update_run(bot, chat, chat_id, context)

        except BadRequest:
            pass
        except Exception as e:
            tasks.log(f"Handler error ({data}): {e}")
            try:
                message_store.track_message(await chat.send_message(
                    "❌ <b>That did not work.</b>\n"
                    f"Reason: {_esc(e)}\n"
                    "Tap Retry to try the same action again, or Back "
                    "for the main menu.", parse_mode="HTML",
                    reply_markup=menus.error_menu()))
            except TelegramError:
                pass

    async def _do_ctx(bot, chat_id, context, action):
        """Context actions for the front app (browser / explorer)."""
        async def keys(*combo):
            await asyncio.to_thread(input_control.hotkey, *combo)

        async def done(note, markup):
            await _show(bot, chat_id, note, markup)
            _post_action_refresh(bot, chat_id, delay=1)

        browser = menus.browser_app_menu
        explorer = menus.explorer_app_menu
        simple = {
            "b_back": (("alt", "left"), "⬅️ Browser: back.", browser),
            "b_fwd": (("alt", "right"), "➡️ Browser: forward.", browser),
            "b_reload": (("ctrl", "r"), "🔄 Page reloading 👆", browser),
            "b_newtab": (("ctrl", "t"), "➕ New tab open.", browser),
            "b_closetab": (("ctrl", "w"), "✖️ Tab closed.", browser),
            "b_nexttab": (("ctrl", "tab"), "➡️ Next tab.", browser),
            "b_prevtab": (("ctrl", "shift", "tab"), "⬅️ Previous tab.", browser),
            "b_zoomin": (("ctrl", "plus"), "➕ Page zoomed in.", browser),
            "b_zoomout": (("ctrl", "minus"), "➖ Page zoomed out.", browser),
            "b_bookmarks": (("ctrl", "shift", "b"),
                            "⭐ Bookmarks bar toggled.", browser),
            "e_back": (("alt", "left"), "⬅️ Explorer: back.", explorer),
            "e_up": (("alt", "up"), "⬆️ Explorer: up one folder.", explorer),
            "e_newfolder": (("ctrl", "shift", "n"),
                            "➕ New folder created — type its name, "
                            "then ✅ Enter.", explorer),
            "e_copy": (("ctrl", "c"), "📋 Copied.", explorer),
            "e_paste": (("ctrl", "v"), "📌 Pasted 👆", explorer),
        }
        if action in simple:
            combo, note, markup = simple[action]
            await keys(*combo)
            tasks.log(f"Context action: {action}")
            if action == "e_newfolder":
                context.user_data["awaiting"] = "type_enter"
                await done(note, menus.type_menu(live_on=_live_on()))
            else:
                await done(note, markup())
            return
        if action in ("b_addr", "b_find", "e_addr"):
            combo = {"b_addr": ("ctrl", "l"), "b_find": ("ctrl", "f"),
                     "e_addr": ("alt", "d")}[action]
            await keys(*combo)
            context.user_data["awaiting"] = "type_enter"
            notes = {
                "b_addr": "🔗 Address bar ready. Send a site or search "
                          "now — typed + Enter for you ✅",
                "b_find": "🔍 Find in page. Send the word to find — "
                          "typed + Enter ✅",
                "e_addr": "📍 Explorer address ready. Send a folder "
                          "path — typed + Enter ✅",
            }
            await done(notes[action], menus.type_menu(live_on=_live_on()))
            return
        if action == "e_rename":
            await asyncio.to_thread(input_control.press_key, "f2")
            context.user_data["awaiting"] = "type_enter"
            await done("✏️ Renaming — send the new name, typed + "
                       "Enter ✅", menus.type_menu(live_on=_live_on()))
            return
        if action == "e_delete_ask":
            await _show(bot, chat_id,
                        "⚠️ Delete the selected file/folder in Explorer? "
                        "It goes to the Recycle Bin.",
                        menus.confirm_menu("ctx:e_delete",
                                           "🗑️ Yes, delete",
                                           back="this_app"))
            return
        if action == "e_delete":
            await asyncio.to_thread(input_control.press_key, "delete")
            tasks.log("Explorer delete (selected item)")
            await done("🗑️ Deleted (Recycle Bin) 👆", explorer())
            return
        await done("That action is not available here.", _main_markup())

    async def _do_nav(bot, chat, chat_id, context, action):
        """One-tap navigation chains (browser / explorer / folders)."""
        async def keys(*combo):
            await asyncio.to_thread(input_control.hotkey, *combo)

        if action == "chrome_addr":
            apps = await asyncio.to_thread(apps_detect.detect_apps, cfg)
            chrome = next((a for a in apps if a["name"] == "Chrome"), None)
            try:
                if chrome:
                    await asyncio.to_thread(_open_path, chrome["path"])
                else:
                    await asyncio.to_thread(webbrowser.open, "about:blank")
            except Exception as e:
                await _show(bot, chat_id,
                            f"❌ Chrome could not be opened: {_esc(e)}",
                            _main_markup())
                return
            await asyncio.sleep(2.5)
            await keys("ctrl", "l")
            context.user_data["awaiting"] = "type_enter"
            tasks.log("Nav: Chrome + address bar")
            await _show(bot, chat_id,
                        "🌐 Chrome open, address bar ready.\n"
                        "Send a site name or search now "
                        "(e.g. <b>youtube.com</b>) — I will type it and "
                        "press Enter.",
                        menus.type_menu(live_on=_live_on()))
            _post_action_refresh(bot, chat_id, delay=1)
            return

        if action.startswith("folder:"):
            name = action.split(":", 1)[1]
            path = os.path.join(os.path.expanduser("~"), name)
            try:
                await asyncio.to_thread(_open_path, path)
                tasks.log(f"Nav: Explorer {name}")
                await _show(bot, chat_id,
                            f"📁 <b>{_esc(name)}</b> open in Explorer 👆\n"
                            "Use D-Pad (Keys) or Click by Name inside.",
                            menus.navigate_menu())
            except Exception as e:
                await _show(bot, chat_id,
                            f"❌ Could not open {name}: {_esc(e)}",
                            menus.navigate_menu())
            _post_action_refresh(bot, chat_id, delay=2)
            return

        chains = {
            "tab_new": (("ctrl", "t"), "➕ New tab open. Send a site via "
                        "Navigate → Chrome + address bar, or Type Text."),
            "tab_close": (("ctrl", "w"), "✖️ Tab closed."),
            "tab_next": (("ctrl", "tab"), "➡️ Next tab."),
            "tab_prev": (("ctrl", "shift", "tab"), "⬅️ Previous tab."),
            "tab_address": (("ctrl", "l"), "🔗 Address bar selected. "
                            "Use Type Text, then Enter in Keys."),
            "exp_back": (("alt", "left"), "⬅️ Explorer: back."),
            "exp_up": (("alt", "up"), "⬆️ Explorer: up one folder."),
            "exp_address": (("alt", "d"), "📍 Explorer address bar selected. "
                            "Use Type Text, then Enter in Keys."),
        }
        if action in chains:
            combo, note = chains[action]
            await keys(*combo)
            tasks.log(f"Nav: {action}")
            if action in ("tab_address", "exp_address"):
                context.user_data["awaiting"] = "type_enter"
                note += "\nOr just send the address/site here now 👇"
            await _show(bot, chat_id, note, menus.navigate_menu())
            _post_action_refresh(bot, chat_id, delay=1)


    async def _do_power(bot, chat_id, action):
        cmds = {
            "lock": ["rundll32.exe", "user32.dll,LockWorkStation"],
            "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
            "restart": ["shutdown", "/r", "/t", "5"],
            "shutdown": ["shutdown", "/s", "/t", "5"],
        }
        tasks.log(f"Power action: {action}")
        notes = {
            "lock": "🔒 PC locked. Live screen will pause until you unlock it.",
            "sleep": "😴 PC is going to sleep. BulletRemote will be offline "
                     "until the PC wakes.",
            "restart": "🔄 PC restarting in 5 seconds. BulletRemote will "
                       "message you when it is back online.",
            "shutdown": "🔴 PC shutting down in 5 seconds. Goodbye!",
        }
        await _show(bot, chat_id, notes[action], _main_markup())
        await asyncio.sleep(1)
        try:
            subprocess.Popen(cmds[action], shell=False)
        except Exception as e:
            tasks.log(f"Power action failed ({action}): {e}")

    async def _update_check(bot, chat, chat_id):
        msg = message_store.track_message(await chat.send_message(
            "⬆️ <b>Update</b>\n🔍 Step 1/4: Checking GitHub for a new version...",
            parse_mode="HTML"))
        try:
            remote = await asyncio.to_thread(updater.check_remote_version)
        except Exception as e:
            tasks.log(f"Update check fail: {e}")
            await bot.edit_message_text(
                f"❌ Update check failed: {_esc(e)}\n"
                "This may be an internet/GitHub problem. "
                "The current version keeps running.",
                chat_id=chat_id, message_id=msg.message_id)
            return
        local = updater.current_version()
        _update_state["available"] = (
            remote if updater.is_newer(remote, local) else None)
        _update_state["last_check"] = time.monotonic()
        if not updater.is_newer(remote, local):
            await bot.edit_message_text(
                f"✅ You are already on the latest version: <b>v{local}</b>",
                chat_id=chat_id, message_id=msg.message_id, parse_mode="HTML")
        else:
            await bot.edit_message_text(
                f"⬆️ New version available: <b>v{local} → v{remote}</b>\n\n"
                "Updating downloads the new code from GitHub and restarts "
                "the agent, in place, in this same master folder. "
                "config.json and logs stay untouched, a backup is kept "
                "inside the folder, and old BulletRemote-v* folders on "
                "the Desktop are cleaned up.",
                chat_id=chat_id, message_id=msg.message_id, parse_mode="HTML",
                reply_markup=menus.confirm_menu("update_confirm",
                                                "⬆️ Yes, update"))

    async def _update_run(bot, chat, chat_id, context):
        msg = message_store.track_message(await chat.send_message(
            "⬆️ <b>Updating BulletRemote</b>\n"
            "✅ Step 1/4: Checked\n"
            "⬇️ Step 2/4: Downloading from GitHub...\n"
            f"{_progress_bar(0)} 0%", parse_mode="HTML"))
        loop = asyncio.get_running_loop()
        last_edit = [0.0]

        async def _edit_progress(text):
            now = time.monotonic()
            if now - last_edit[0] < 2.0:
                return  # throttle: edit at most every 2 seconds
            last_edit[0] = now
            try:
                await bot.edit_message_text(
                    text, chat_id=chat_id, message_id=msg.message_id,
                    parse_mode="HTML")
            except TelegramError:
                pass

        def progress_cb(stage, pct, detail):
            if stage == "downloading":
                pct_text = f"{pct}%" if pct is not None else "..."
                text = ("⬆️ <b>Updating BulletRemote</b>\n"
                        "✅ Step 1/4: Checked\n"
                        f"⬇️ Step 2/4: Downloading... {_esc(detail)}\n"
                        f"{_progress_bar(pct)} {pct_text}")
            else:
                text = ("⬆️ <b>Updating BulletRemote</b>\n"
                        "✅ Step 1/4: Checked\n"
                        "✅ Step 2/4: Downloaded\n"
                        f"🛠 Step 3/4: Installing... {_esc(detail)}\n"
                        f"{_progress_bar(None)}")
            loop.call_soon_threadsafe(
                lambda: asyncio.create_task(_edit_progress(text)))

        try:
            result = await asyncio.to_thread(updater.perform_update, progress_cb)
        except Exception as e:
            tasks.log(f"Update failed, current version keeps running: {e}")
            await bot.edit_message_text(
                f"❌ Update failed: {_esc(e)}\n"
                "No worries — the current version is still running; "
                "the agent did not stop.",
                chat_id=chat_id, message_id=msg.message_id)
            return
        tasks.log(f"Update done: v{result['old_version']} -> "
                  f"v{result['new_version']} (backup: {result['backup']})")
        _update_state["available"] = None
        updater.write_update_notice(chat_id, result["old_version"],
                                    result["new_version"])
        note = ""
        cleaned = result.get("cleaned_folders") or []
        if cleaned:
            note += (f"\n🧹 Cleaned {len(cleaned)} old version "
                     "folder(s) from Desktop — only the master "
                     "folder remains.")
        if result["requirements_changed"] and not result["pip_ok"]:
            note += ("\n⚠️ Installing new packages ran into a problem. "
                    "If the agent does not run, execute "
                    "pip install -r requirements.txt on the PC.")
        await bot.edit_message_text(
            "⬆️ <b>Updating BulletRemote</b>\n"
            "✅ Step 1/4: Checked\n✅ Step 2/4: Downloaded\n"
            "✅ Step 3/4: Installed\n"
            f"🔄 Step 4/4: Restarting... v{result['old_version']} → "
            f"<b>v{result['new_version']}</b>{note}\n"
            "Old messages will be cleaned and a fresh live card will appear...",
            chat_id=chat_id, message_id=msg.message_id, parse_mode="HTML")

        async def _restart():
            await asyncio.sleep(1)
            updater.restart_agent()

        asyncio.create_task(_restart())

    async def on_text(update, context):
        if not await _guard(cfg, update):
            return
        _delete_user_msg(context.bot, update)
        chat_id = update.effective_chat.id
        _touch_live(chat_id)
        mode = context.user_data.pop("awaiting", None)
        text = (update.message.text or "").strip()
        combo = parse_shortcut(text) if mode in (
            None, "type", "type_enter", "shortcut") else None
        if combo:
            # v4.7: typed shortcut command, e.g. "ctrl+v".
            await asyncio.to_thread(input_control.hotkey, *combo)
            tasks.log(f"Typed shortcut: {'+'.join(combo)}")
            _st = _cards.get(chat_id) or {}
            if _st.get("scan"):
                _st["last_scan_edit_at"] = 0
                await _show(
                    context.bot, chat_id,
                    f"⚡ <b>{_esc('+'.join(combo))}</b> pressed 👆\n"
                    "Type a scan number, another shortcut "
                    "(ctrl+v), or use the controls below.",
                    menus.region_scan_menu(
                        region=_st.get("scan_region"),
                        live_on=_live_on())
                    if _st.get("scan_region") else menus.scan_menu(
                        double_next=bool(_st.get("double_next")),
                        live_on=_live_on()),
                    mode="scan")
            else:
                await _show(context.bot, chat_id,
                            f"⚡ <b>{_esc('+'.join(combo))}</b> "
                            "pressed 👆", _main_markup())
                _post_action_refresh(context.bot, chat_id, delay=0.7)
        elif mode == "shortcut" and text:
            _st = _cards.get(chat_id) or {}
            await _show(
                context.bot, chat_id,
                f"⚡ <b>{_esc(text[:40])}</b> is not a shortcut I "
                "know. Use ctrl / alt / shift / win + one key, "
                "e.g. <b>ctrl+v</b>, <b>alt+tab</b>, <b>win+d</b>.",
                menus.shortcuts_menu(
                    0, in_scan=bool(_st.get("scan")),
                    live_on=_live_on()),
                mode="scan_shortcuts" if _st.get("scan") else None)
        elif mode == "url" and text:
            url = text if text.startswith(("http://", "https://")) \
                else "https://" + text
            await asyncio.to_thread(webbrowser.open, url)
            tasks.log(f"Browser open: {url}")
            await _show(context.bot, chat_id,
                        f"🌐 Opening <b>{_esc(url)}</b>... watch the screen 👆",
                        _main_markup())
            _post_action_refresh(context.bot, chat_id, delay=3)
        elif mode == "click_search" and text:
            groups = ui_click.search_cached(text)
            context.user_data["click_groups"] = groups
            if not groups:
                await _show(context.bot, chat_id,
                            f"🔍 Nothing matching <b>{_esc(text)}</b> in "
                            "the last list. Tap Refresh list to re-read "
                            "the front window.",
                            menus.click_name_menu([]))
            else:
                await _show(context.bot, chat_id,
                            f"🔍 Matches for <b>{_esc(text)}</b> — tap one:",
                            menus.click_name_menu(groups))
        elif mode == "type_enter" and text:
            try:
                await asyncio.to_thread(input_control.type_text, text)
                await asyncio.sleep(0.3)
                await asyncio.to_thread(input_control.press_key, "enter")
                tasks.log(f"Typed + Enter ({len(text)} chars)")
                await _show(context.bot, chat_id,
                            f"🌐 Opening <b>{_esc(text)}</b>... watch the "
                            "screen 👆", _main_markup())
            except Exception as e:
                await _show(context.bot, chat_id,
                            f"❌ Typing failed: {_esc(e)}", _main_markup())
            _post_action_refresh(context.bot, chat_id, delay=2)
        elif mode == "type" and text:
            try:
                method = await asyncio.to_thread(input_control.type_text, text)
                tasks.log(f"Typed text ({method}, {len(text)} chars)")
                _st = _cards.get(chat_id) or {}
                await _show(context.bot, chat_id,
                            f"⌨️ Typed <b>{_esc(text[:60])}</b> 👆\n"
                            "Tap ✅ Search / Enter to submit, or type more.",
                            menus.type_done_menu(
                                in_scan=bool(_st.get("scan")),
                                region=_st.get("scan_region"),
                                live_on=_live_on()),
                            mode="scan_type" if _st.get("scan") else None)
            except Exception as e:
                await _show(context.bot, chat_id,
                            f"❌ Typing failed: {_esc(e)}", _main_markup())
            _post_action_refresh(context.bot, chat_id, delay=1)
        elif (not mode and text.isdigit()
              and (_cards.get(chat_id) or {}).get("scan")):
            # Smart Scan: typing a marker number taps that spot (v3.0).
            number = int(text)
            _st = _cards.get(chat_id) or {}
            region = _st.get("scan_region")
            region_map = _st.get("region_map") or []
            total = len(region_map) if region else len(smart_scan.cached())
            if 1 <= number <= total:
                try:
                    await _scan_tap(
                        context.bot, chat_id, context,
                        region_map[number - 1] if region else number - 1,
                        region=region)
                except Exception as e:
                    await _show(context.bot, chat_id,
                                f"❌ Tap #{number} failed: {_esc(e)}\n"
                                "Tap 🎯 Smart Scan for a fresh scan.",
                                menus.scan_fail_menu())
            else:
                await _show(context.bot, chat_id,
                            f"🎯 Number <b>{number}</b> is not on this "
                            f"scan (spots are 1–{total}).\n"
                            "Look at the screenshot and type a number "
                            "you see, or tap 🎯 Smart Scan to re-scan.",
                            menus.region_scan_menu(
                                region=region, live_on=_live_on())
                            if region else menus.scan_menu(
                                double_next=bool(
                                    _st.get("double_next")),
                                live_on=_live_on()),
                            mode="scan")
        else:
            if chat_id not in _cards:
                await send_live_card(context.bot, chat_id)
            else:
                await _show(context.bot, chat_id, _main_caption(cfg),
                            _main_markup())

    app.add_handler(CommandHandler(["start", "menu"], start))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
