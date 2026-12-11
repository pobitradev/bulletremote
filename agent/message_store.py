"""Track bot-sent message IDs so old menus/status can be cleaned up.

State lives in .bot_messages.json next to config.json. It is local state:
gitignored, and the updater never overwrites or backs it up (see
updater.PRESERVE_NAMES), so tracked IDs survive an update + restart and
the new process can delete the old version's messages.

Telegram limitation: a bot can only delete messages younger than 48 hours.
Older ones fail with BadRequest; cleanup is best effort and ignores them.
v2.6 aggressive cleanup: bot messages AND the user's own command/text
messages (private chat only, after handling) are tracked and deleted,
periodically and on demand, keeping only the live card + latest result.
"""
import asyncio
import json
import os
import time

from telegram.error import RetryAfter, TelegramError

from .config import BASE_DIR

STATE_PATH = os.path.join(BASE_DIR, ".bot_messages.json")
MAX_PER_CHAT = 200  # keep the state file small; oldest entries drop off


def _load():
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data):
    try:
        tmp = STATE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, STATE_PATH)  # atomic: no half-written state file
    except OSError:
        pass


def track(chat_id, message_id, kind="bot"):
    """Remember a message. Safe to call repeatedly for edits.

    kind is "bot" (sent by the bot) or "user" (the owner's command /
    text message, deleted after handling when auto-clean is on).
    """
    if chat_id is None or message_id is None:
        return
    data = _load()
    entries = data.setdefault(str(chat_id), [])
    if any(e.get("id") == message_id for e in entries):
        return
    entries.append({"id": int(message_id), "ts": int(time.time()),
                    "kind": kind})
    del entries[:-MAX_PER_CHAT]
    _save(data)


def untrack(chat_id, message_id):
    data = _load()
    entries = [e for e in data.get(str(chat_id), [])
               if e.get("id") != message_id]
    if entries:
        data[str(chat_id)] = entries
    else:
        data.pop(str(chat_id), None)
    _save(data)


def track_user_message(message):
    """Track the owner's message so cleanup can delete it later."""
    if message is not None:
        try:
            track(message.chat.id, message.message_id, kind="user")
        except AttributeError:
            pass
    return message


async def delete_message(bot, chat_id, message_id):
    """Best-effort single delete; untracks on success. Returns bool."""
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
        untrack(chat_id, message_id)
        return True
    except RetryAfter as e:
        await asyncio.sleep(e.retry_after + 1)
        try:
            await bot.delete_message(chat_id=chat_id,
                                     message_id=message_id)
            untrack(chat_id, message_id)
            return True
        except TelegramError:
            return False
    except TelegramError:
        return False


def latest_bot_id(chat_id, exclude=()):
    """Most recent tracked bot message id (the latest result)."""
    skip = set(exclude)
    for e in reversed(_load().get(str(chat_id), [])):
        if e.get("kind", "bot") == "bot" and e.get("id") not in skip:
            return e["id"]
    return None


def track_message(message):
    """Track a telegram.Message object (or None) and return it unchanged."""
    if message is not None:
        try:
            track(message.chat.id, message.message_id)
        except AttributeError:
            pass
    return message


def tracked_ids(chat_id):
    return [e["id"] for e in _load().get(str(chat_id), []) if "id" in e]


async def cleanup(bot, chat_id, keep_ids=()):
    """Delete tracked bot messages in a chat, best effort.

    Messages older than 48h cannot be deleted by Telegram and are skipped
    silently. State for the chat is cleared either way (retrying a >48h
    message can never succeed), except ids in keep_ids. Returns
    (deleted, failed) counts.
    """
    keep = set(keep_ids)
    ids = [mid for mid in tracked_ids(chat_id) if mid not in keep]
    deleted = failed = 0
    for mid in ids:
        try:
            await bot.delete_message(chat_id=chat_id, message_id=mid)
            deleted += 1
        except RetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
            try:
                await bot.delete_message(chat_id=chat_id, message_id=mid)
                deleted += 1
            except TelegramError:
                failed += 1
        except TelegramError:
            failed += 1  # >48h old, already deleted, etc. - ignore
    data = _load()
    remaining = [e for e in data.get(str(chat_id), []) if e.get("id") in keep]
    if remaining:
        data[str(chat_id)] = remaining
    else:
        data.pop(str(chat_id), None)
    _save(data)
    return deleted, failed


async def cleanup_periodic(bot, chat_id, keep_ids=(), older_than=120):
    """Delete tracked messages older than `older_than` seconds.

    Keeps keep_ids (the live card) plus the latest bot result message,
    so the chat stays down to card + newest outcome. Best effort;
    >48h messages fail silently and are dropped from tracking.
    Returns (deleted, failed).
    """
    keep = set(keep_ids)
    latest = latest_bot_id(chat_id, exclude=keep)
    if latest is not None:
        keep.add(latest)
    cutoff = int(time.time()) - older_than
    entries = _load().get(str(chat_id), [])
    targets = [e["id"] for e in entries
               if e.get("id") not in keep
               and int(e.get("ts", 0)) <= cutoff]
    deleted = failed = 0
    for mid in targets:
        if await delete_message(bot, chat_id, mid):
            deleted += 1
        else:
            failed += 1
            untrack(chat_id, mid)  # >48h / already gone: never retry
    return deleted, failed
