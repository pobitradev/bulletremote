"""Task log + authorized script runner. No arbitrary shell commands."""
import asyncio
import os
import sys
import time
from datetime import datetime

from .config import BASE_DIR

LOG_PATH = os.path.join(BASE_DIR, "bulletremote.log")
_recent = []


def log(message):
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {message}"
    _recent.append(line)
    del _recent[:-50]
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
    return line


def recent_log(n=15):
    return "\n".join(_recent[-n:]) or "(log is empty)"


def list_scripts(folder):
    if not folder or not os.path.isdir(folder):
        return []
    out = []
    for name in sorted(os.listdir(folder)):
        if name.lower().endswith((".py", ".js", ".bat")):
            out.append(name)
    return out[:30]


async def run_script(folder, name, timeout=300):
    """Run one authorized .py/.js file from the configured folder only."""
    path = os.path.join(folder, name)
    # Safety: resolved path must stay inside the scripts folder
    if os.path.commonpath([os.path.abspath(path), os.path.abspath(folder)]) != os.path.abspath(folder):
        return None, 0, "Blocked: path is outside the scripts folder."
    if name.lower().endswith(".py"):
        cmd = [sys.executable, path]
    elif name.lower().endswith(".js"):
        cmd = ["node", path]
    elif name.lower().endswith(".bat"):
        cmd = ["cmd", "/c", path]
    else:
        return None, 0, "Only .py / .js / .bat scripts can be run."
    start = time.time()
    log(f"Script start: {name}")
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=folder,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            dur = time.time() - start
            log(f"Script timeout: {name} ({dur:.0f}s)")
            return None, dur, f"Timeout ({timeout}s) - script was stopped."
        dur = time.time() - start
        text = out.decode("utf-8", errors="replace").strip()
        log(f"Script done: {name} exit={proc.returncode} ({dur:.1f}s)")
        return proc.returncode, dur, text[-3000:] or "(no output)"
    except FileNotFoundError as e:
        return None, time.time() - start, f"Runner not found: {e}"


def list_all_scripts(cfg):
    """Scripts from the configured folder + Desktop.

    Returns [(label, folder, name)] - label shows source for Desktop ones.
    """
    out, seen = [], set()
    folders = [(cfg.get("scripts_folder", ""), "")]
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    if os.path.abspath(desktop) != os.path.abspath(folders[0][0] or "."):
        folders.append((desktop, " (Desktop)"))
    for folder, suffix in folders:
        for name in list_scripts(folder):
            full = os.path.abspath(os.path.join(folder, name))
            if full in seen:
                continue
            seen.add(full)
            out.append((name + suffix, folder, name))
    return out[:40]


# ---------------- background script manager (v2.1 freeze fix) ----------------
# Scripts run as independent asyncio tasks; handlers return immediately,
# so menus/live card never block behind a running script.
_running = {}  # id -> {label, proc, started, task}
_next_id = [1]


def _script_cmd(folder, name):
    path = os.path.join(folder, name)
    if os.path.commonpath([os.path.abspath(path), os.path.abspath(folder)]) != os.path.abspath(folder):
        raise ValueError("Blocked: path is outside the scripts folder.")
    if name.lower().endswith(".py"):
        return [sys.executable, path]
    if name.lower().endswith(".js"):
        return ["node", path]
    if name.lower().endswith(".bat"):
        return ["cmd", "/c", path]
    raise ValueError("Only .py / .js / .bat scripts can be run.")


async def start_script(folder, name, label, timeout, on_done):
    """Start script in background; on_done(id,label,code,dur,output) awaited later."""
    cmd = _script_cmd(folder, name)
    sid = _next_id[0]; _next_id[0] += 1
    proc = await asyncio.create_subprocess_exec(
        *cmd, cwd=folder, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT)
    entry = {"label": label, "proc": proc, "started": time.time(), "task": None}
    _running[sid] = entry
    log(f"Script start (bg #{sid}): {label} pid={proc.pid}")

    async def _wait():
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            code = proc.returncode
            text = out.decode("utf-8", errors="replace").strip()[-3000:] or "(no output)"
        except asyncio.TimeoutError:
            await stop_script(sid)
            code, text = None, f"Timeout ({timeout}s) - script was stopped."
        except asyncio.CancelledError:
            code, text = None, "Script was stopped from Telegram."
        except Exception as e:
            code, text = None, f"Script error: {e}"
        dur = time.time() - entry["started"]
        _running.pop(sid, None)
        log(f"Script done (bg #{sid}): {label} exit={code} ({dur:.1f}s)")
        try:
            await on_done(sid, label, code, dur, text)
        except Exception as e:
            log(f"Script result report failed: {e}")

    entry["task"] = asyncio.create_task(_wait())
    return sid


def list_running():
    now = time.time()
    return [(sid, e["label"], now - e["started"]) for sid, e in _running.items()]


async def stop_script(sid):
    entry = _running.get(sid)
    if not entry:
        return False
    proc = entry["proc"]
    try:
        import psutil
        parent = psutil.Process(proc.pid)
        for child in parent.children(recursive=True):
            try: child.kill()
            except Exception: pass
        parent.kill()
    except Exception:
        try: proc.kill()
        except Exception: pass
    log(f"Script stopped (bg #{sid}): {entry['label']}")
    return True
