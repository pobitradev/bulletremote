"""Telegram-triggered auto-update from GitHub (stdlib only, no git needed).

Flow: download repo zip from codeload.github.com -> validate -> backup of
the current code INSIDE the master folder (.backup/, only the newest is
kept) -> copy new files over IN PLACE (config.json and log/task files are
never touched) -> pip install if requirements changed -> caller restarts
the agent. Any failure before the copy step leaves the old code running
untouched; a failure during copy rolls back from the backup.

ONE master folder rule (v3.0): an update never creates a new version
folder. Old BulletRemote-v* / bulletremote-v* folders left on the Desktop
(or next to the master folder) by older installers are cleaned up on
startup and after every update - see cleanup_old_version_folders().
"""
import json
import os
import py_compile
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from datetime import datetime

from .config import BASE_DIR

REPO = "pobitradev/bulletremote"
BRANCH = "main"
ZIP_URL = f"https://codeload.github.com/{REPO}/zip/refs/heads/{BRANCH}"
VERSION_URL = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/VERSION"
CHANGELOG_URL = (f"https://raw.githubusercontent.com/{REPO}/"
                 f"{BRANCH}/CHANGELOG.md")

VERSION_PATH = os.path.join(BASE_DIR, "VERSION")
NOTICE_PATH = os.path.join(BASE_DIR, ".update_notice.json")

# Files/dirs in the install folder that an update must never overwrite/delete.
PRESERVE_NAMES = {"vendor", ".backup", "config.json", ".update_notice.json", ".bot_messages.json", "agent.pid", "status.txt"}
SKIP_DIRS = {"__pycache__", ".git", "vendor", ".backup"}
USER_AGENT = "BulletRemote-Updater"


def _ssl_context():
    """HTTPS context using certifi's CA bundle when available.

    Microsoft Store Python on Windows often cannot find the system CA store,
    which made update downloads fail with CERTIFICATE_VERIFY_FAILED.
    certifi ships its own bundle; fall back to the default context if the
    package is not installed.
    """
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def current_version():
    try:
        with open(VERSION_PATH, "r", encoding="utf-8") as f:
            return f.read().strip() or "1.0"
    except OSError:
        return "1.0"


def _version_tuple(text):
    parts = []
    for piece in str(text).strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def is_newer(remote, local):
    return _version_tuple(remote) > _version_tuple(local)


# --- v3.0: ONE master folder, clean up old version folders ---
# Matches BulletRemote-v2.9, bulletremote-v3.0, BulletRemote-2.9,
# bulletremote_backup-20261211-173000 style leftovers. Deliberately
# strict: a plain "BulletRemote" (the master) never matches.
_OLD_FOLDER_RE = re.compile(
    r"^bulletremote[-_ ]?(?:v\d+(?:\.\d+)*|backup[-_].+)$", re.IGNORECASE)


def _looks_like_bulletremote(path):
    """Safety marker: only delete folders that really are BulletRemote
    copies (have main.py + agent/), never a user folder that merely
    happens to share the name pattern."""
    return (os.path.isfile(os.path.join(path, "main.py"))
            and os.path.isdir(os.path.join(path, "agent")))


def cleanup_old_version_folders(extra_roots=None):
    """Delete old BulletRemote-v* version folders; return removed names.

    Scans the Desktop (incl. OneDrive Desktop) and the folder NEXT TO
    the master folder. Safety rules, all must hold:
    - name matches BulletRemote-v<version> / bulletremote-backup-* exactly
    - it is a folder containing main.py + agent/ (a real old copy)
    - it is NOT the running master folder and NOT an ancestor of it
    User files and every other folder are never touched.
    """
    home = os.path.expanduser("~")
    roots = [os.path.join(home, "Desktop"),
             os.path.join(home, "OneDrive", "Desktop"),
             os.path.dirname(BASE_DIR.rstrip(os.sep))]
    if extra_roots:
        roots.extend(extra_roots)
    master = os.path.normcase(os.path.abspath(BASE_DIR))
    removed, seen = [], set()
    for root in roots:
        try:
            names = os.listdir(root)
        except OSError:
            continue
        for name in names:
            if not _OLD_FOLDER_RE.match(name):
                continue
            path = os.path.join(root, name)
            real = os.path.normcase(os.path.abspath(path))
            if real in seen or real == master:
                continue
            seen.add(real)
            # Never delete an ancestor of the running master folder.
            if master.startswith(real + os.sep):
                continue
            if not os.path.isdir(path) or os.path.islink(path):
                continue
            if not _looks_like_bulletremote(path):
                continue
            try:
                shutil.rmtree(path)
                removed.append(name)
            except OSError:
                pass  # locked file etc. - retry next startup/update
    return removed


def _no_cache_headers():
    return {"User-Agent": USER_AGENT,
            "Cache-Control": "no-cache", "Pragma": "no-cache"}


def check_remote_version(timeout=15):
    """Return the VERSION string on GitHub main. Raises on network failure.

    Cache-bypass (v2.9): raw.githubusercontent.com caches for ~5 min,
    which made the bot say "already latest" right after a push. A
    timestamp query + no-cache headers fetch the fresh file.
    """
    url = f"{VERSION_URL}?t={int(time.time())}"
    req = urllib.request.Request(url, headers=_no_cache_headers())
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
        return resp.read().decode("utf-8", errors="replace").strip()


def fetch_changelog_section(version, timeout=10):
    """Bullet lines under '## v<version>' in remote CHANGELOG.md.

    Returns '' on any failure - the update banner then simply
    shows without notes (v4.7)."""
    import urllib.request
    url = f"{CHANGELOG_URL}?t={int(time.time())}"
    req = urllib.request.Request(url, headers=_no_cache_headers())
    with urllib.request.urlopen(
            req, timeout=timeout, context=_ssl_context()) as resp:
        text = resp.read().decode("utf-8", "replace")
    lines, inside = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line.strip().lstrip("# ").strip() == f"v{version}"
            continue
        if inside and line.strip():
            lines.append(line.strip())
    return "\n".join(lines[:6])


def _download_zip(dest_path, timeout=120, progress_cb=None):
    """Chunked download; progress_cb(percent_or_None, done_bytes, total)."""
    url = f"{ZIP_URL}?t={int(time.time())}"
    req = urllib.request.Request(url, headers=_no_cache_headers())
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp, \
            open(dest_path, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(64 * 1024)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if progress_cb:
                pct = int(done * 100 / total) if total else None
                try:
                    progress_cb(pct, done, total)
                except Exception:
                    pass  # progress reporting must never break the update


def _find_repo_root(extract_dir):
    """codeload zips contain one top folder, e.g. bulletremote-main/."""
    entries = [os.path.join(extract_dir, e) for e in os.listdir(extract_dir)]
    dirs = [e for e in entries if os.path.isdir(e)]
    root = dirs[0] if len(dirs) == 1 else extract_dir
    if not os.path.isfile(os.path.join(root, "main.py")):
        raise ValueError("Downloaded zip has no main.py — update aborted.")
    return root


def _validate_python_files(root):
    """Compile-check every .py in the download BEFORE touching live code."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name.endswith(".py"):
                path = os.path.join(dirpath, name)
                py_compile.compile(
                    path,
                    cfile=os.path.join(tempfile.gettempdir(),
                                       "bulletremote_check.pyc"),
                    doraise=True,
                )


def _read_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def _make_backup():
    """Copy of the current code INSIDE the master folder (.backup/).

    v3.0: backups used to be created next to the install folder, which
    littered the Desktop with BulletRemote-backup-* folders. Now the
    backup lives inside the one master folder and only the newest is
    kept. config.json/logs are excluded (they stay in place anyway, and
    excluding them avoids extra copies of the bot token).
    """
    backup_root = os.path.join(BASE_DIR, ".backup")
    os.makedirs(backup_root, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = os.path.join(backup_root, f"backup-{stamp}")
    n = 2
    while os.path.exists(backup):  # two updates in the same second
        backup = os.path.join(backup_root, f"backup-{stamp}-{n}")
        n += 1

    def ignore(_dir, names):
        return [n for n in names
                if n in SKIP_DIRS or n in PRESERVE_NAMES or n.endswith(".log")]

    shutil.copytree(BASE_DIR, backup, ignore=ignore)
    # Keep only the newest backup.
    try:
        for name in os.listdir(backup_root):
            old = os.path.join(backup_root, name)
            if old != backup and os.path.isdir(old):
                shutil.rmtree(old, ignore_errors=True)
    except OSError:
        pass
    return backup


def _copy_over(src_root, dest_root):
    for dirpath, dirnames, filenames in os.walk(src_root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        rel = os.path.relpath(dirpath, src_root)
        target_dir = dest_root if rel == "." else os.path.join(dest_root, rel)
        os.makedirs(target_dir, exist_ok=True)
        for name in filenames:
            if name in PRESERVE_NAMES or name.endswith(".log"):
                continue  # never overwrite config / logs, even if in repo
            shutil.copy2(os.path.join(dirpath, name),
                         os.path.join(target_dir, name))


def _pip_install():
    """Best effort: install requirements with the same Python. Returns (ok, tail)."""
    req = os.path.join(BASE_DIR, "requirements.txt")
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "-r", req],
            capture_output=True, text=True, timeout=600, cwd=BASE_DIR,
        )
        tail = (proc.stdout + proc.stderr).strip()[-500:]
        return proc.returncode == 0, tail
    except Exception as e:  # pip missing, timeout, etc. - never fatal here
        return False, str(e)


def perform_update(progress_cb=None):
    """Download + install the latest code. Returns a result dict.

    Raises on failure; in that case the old code is left running (download /
    validation failures happen before anything is touched, copy failures
    roll back from the timestamped backup).

    progress_cb(stage, percent, detail) is called from this thread with
    stage in {"downloading", "installing"}; percent is 0-100 or None.
    """
    old_version = current_version()
    tmp = tempfile.mkdtemp(prefix="bulletremote-update-")
    backup = None
    try:
        zip_path = os.path.join(tmp, "bulletremote.zip")
        _download_zip(zip_path, progress_cb=(
            (lambda pct, done, total: progress_cb(
                "downloading", pct,
                f"{done / 1024:.0f} KB" + (f" / {total / 1024:.0f} KB" if total else "")))
            if progress_cb else None))
        extract_dir = os.path.join(tmp, "extracted")
        with zipfile.ZipFile(zip_path) as zf:
            # Guard against path traversal in a malicious/corrupt zip.
            for member in zf.namelist():
                dest = os.path.abspath(os.path.join(extract_dir, member))
                if not dest.startswith(os.path.abspath(extract_dir) + os.sep):
                    raise ValueError("Zip contains an unsafe path — update aborted.")
            zf.extractall(extract_dir)

        if progress_cb:
            progress_cb("installing", None, "Extracting and validating...")
        root = _find_repo_root(extract_dir)
        new_version = (_read_bytes(os.path.join(root, "VERSION")) or b"") \
            .decode("utf-8", errors="replace").strip() or "?"
        _validate_python_files(root)

        old_req = _read_bytes(os.path.join(BASE_DIR, "requirements.txt"))
        new_req = _read_bytes(os.path.join(root, "requirements.txt"))
        requirements_changed = new_req is not None and new_req != old_req

        if progress_cb:
            progress_cb("installing", None, "Backing up current version...")
        backup = _make_backup()
        try:
            _copy_over(root, BASE_DIR)
        except Exception:
            _copy_over(backup, BASE_DIR)  # rollback to previous code
            raise

        pip_ok, pip_tail = (True, "")
        if requirements_changed:
            if progress_cb:
                progress_cb("installing", None, "Installing new packages (pip)...")
            pip_ok, pip_tail = _pip_install()

        # ONE master folder: remove old version folders from Desktop.
        cleaned = cleanup_old_version_folders()

        return {
            "old_version": old_version,
            "new_version": new_version,
            "backup": backup,
            "cleaned_folders": cleaned,
            "requirements_changed": requirements_changed,
            "pip_ok": pip_ok,
            "pip_tail": pip_tail,
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def write_update_notice(chat_id, old_version, new_version):
    """Remember where to send the 'update done' message after restart."""
    try:
        with open(NOTICE_PATH, "w", encoding="utf-8") as f:
            json.dump({"chat_id": chat_id, "old_version": old_version,
                       "new_version": new_version}, f)
    except OSError:
        pass


def pop_update_notice():
    try:
        with open(NOTICE_PATH, "r", encoding="utf-8") as f:
            notice = json.load(f)
        os.remove(NOTICE_PATH)
        return notice
    except (OSError, ValueError):
        return None


def restart_agent():
    """Start a fresh copy of the agent, then exit this process.

    subprocess + exit is used instead of os.execv because execv is unreliable
    for pythonw/background processes on Windows.
    """
    main_py = os.path.join(BASE_DIR, "main.py")
    kwargs = {"cwd": BASE_DIR, "close_fds": True}
    if sys.platform == "win32":
        kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen([sys.executable, main_py], **kwargs)
    os._exit(0)
