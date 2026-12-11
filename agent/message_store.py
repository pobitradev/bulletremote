"""Track bot-sent message IDs so old menus/status can be cleaned up.

State lives in .bot_messages.json next to config.json. It is local state:
gitignored, and the updater never overwrites or backs it up (see
updater.PRESERVE_NAMES), so tracked IDs survive an update + restart and
the new process can delete the old version's messages.

Telegram limitation: a bot can only delete messages younger than 48 hours.
Older ones fail with BadRequest; cleanup is best effort and ignores them.
Only messages the bot itself sent (and tracked here) are ever deleted -
the user's own messages are never touched.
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


def track(chat_id, message_id):
    """Remember a bot-sent message. Safe to call repeatedly for edits."""
    if chat_id is None or message_id is None:
        return
    data = _load()
    entries = data.setdefault(str(chat_id), [])
    if any(e.get("id") == message_id for e in entries):
        return
    entries.append({"id": int(message_id), "ts": int(time.time())})
    del entries[:-MAX_PER_CHAT]
    _save(data)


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
