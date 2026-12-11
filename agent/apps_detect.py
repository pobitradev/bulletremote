"""Installed-apps + Python-projects scanning for one-tap opening (v3.0).

Apps come from, in priority order:
  1. config.json custom apps (user's own list wins)
  2. known common apps (install paths / registry App Paths / PATH)
  3. Start Menu shortcuts (.lnk, user + all users, recursive)
  4. Desktop icons (.lnk / .exe, user + public + OneDrive Desktop)
Deduped by name; uninstallers/help/readme shortcuts are skipped.
Tap = open (os.startfile handles .lnk and .exe alike).

Python projects: folders under Desktop / Documents / home (one level
deep) containing main.py (preferred entry) or other .py files.
BulletRemote's own master folder is excluded.

Both lists are cached; Refresh rescans so newly installed apps /
new projects appear without restarting the agent.
"""
import os
import re
import shutil
import time

from .config import BASE_DIR

# name, emoji, process_name, candidate paths, registry exe name
_KNOWN = [
    ("Chrome", "🌐", "chrome.exe",
     [r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
      r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
      r"%LocalAppData%\Google\Chrome\Application\chrome.exe"], "chrome.exe"),
    ("Edge", "🌐", "msedge.exe",
     [r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
      r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"], "msedge.exe"),
    ("Firefox", "🦊", "firefox.exe",
     [r"%ProgramFiles%\Mozilla Firefox\firefox.exe",
      r"%ProgramFiles(x86)%\Mozilla Firefox\firefox.exe"], "firefox.exe"),
    ("VS Code", "💻", "Code.exe",
     [r"%LocalAppData%\Programs\Microsoft VS Code\Code.exe",
      r"%ProgramFiles%\Microsoft VS Code\Code.exe"], "Code.exe"),
    ("Telegram", "✈️", "Telegram.exe",
     [r"%AppData%\Telegram Desktop\Telegram.exe"], "Telegram.exe"),
    ("WhatsApp", "💬", "WhatsApp.exe",
     [r"%LocalAppData%\WhatsApp\WhatsApp.exe"], "WhatsApp.exe"),
    ("File Explorer", "📁", "explorer.exe",
     [r"%WINDIR%\explorer.exe"], "explorer.exe"),
    ("Notepad", "📝", "notepad.exe",
     [r"%WINDIR%\System32\notepad.exe", r"%WINDIR%\notepad.exe"], "notepad.exe"),
    ("Calculator", "🧮", "CalculatorApp.exe",
     [r"%WINDIR%\System32\calc.exe"], "calc.exe"),
    ("Paint", "🎨", "mspaint.exe",
     [r"%WINDIR%\System32\mspaint.exe"], "mspaint.exe"),
    ("VLC", "🎬", "vlc.exe",
     [r"%ProgramFiles%\VideoLAN\VLC\vlc.exe",
      r"%ProgramFiles(x86)%\VideoLAN\VLC\vlc.exe"], "vlc.exe"),
    ("Spotify", "🎵", "Spotify.exe",
     [r"%AppData%\Spotify\Spotify.exe",
      r"%LocalAppData%\Microsoft\WindowsApps\Spotify.exe"], "Spotify.exe"),
]

# Shortcut names that are never the app itself.
_SKIP_NAME_RE = re.compile(
    r"uninstall|unins000|remove .*only|help|readme|read me|"
    r"documentation|manual|website|home ?page|support|"
    r"license|changelog|release notes|what'?s new|"
    r"safe mode|command prompt|powershell|"
    r"^(administrative tools|windows tools|accessibility|"
    r"system tools|maintenance|startup)$",
    re.IGNORECASE)

_MAX_APPS = 240
_MAX_PROJECTS = 60

_apps_cache = {"at": 0.0, "items": None}
_projects_cache = {"at": 0.0, "items": None}


def _registry_app_path(exe_name):
    """Look up HKLM/HKCU App Paths for an exe; return path or None."""
    try:
        import winreg
    except ImportError:
        return None
    subkey = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + exe_name
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, subkey) as key:
                value, _ = winreg.QueryValueEx(key, None)
                if value and os.path.exists(value.strip('"')):
                    return value.strip('"')
        except OSError:
            continue
    return None


def _find(candidates, exe_name):
    for raw in candidates:
        path = os.path.expandvars(raw)
        if os.path.exists(path):
            return path
    found = _registry_app_path(exe_name)
    if found:
        return found
    return shutil.which(exe_name)


def _shortcut_roots():
    """(folder, recursive, source_label) places apps leave shortcuts."""
    home = os.path.expanduser("~")
    appdata = os.environ.get("APPDATA", os.path.join(home, "AppData", "Roaming"))
    programdata = os.environ.get("ProgramData", r"C:\ProgramData")
    public = os.environ.get("PUBLIC", r"C:\Users\Public")
    return [
        (os.path.join(appdata, r"Microsoft\Windows\Start Menu\Programs"),
         True, "Start Menu"),
        (os.path.join(programdata, r"Microsoft\Windows\Start Menu\Programs"),
         True, "Start Menu"),
        (os.path.join(home, "Desktop"), False, "Desktop"),
        (os.path.join(home, "OneDrive", "Desktop"), False, "Desktop"),
        (os.path.join(public, "Desktop"), False, "Desktop"),
    ]


def _scan_shortcuts(add):
    """Feed every .lnk/.exe shortcut into add(name, path, source)."""
    for root, recursive, source in _shortcut_roots():
        if not os.path.isdir(root):
            continue
        if recursive:
            walker = os.walk(root)
        else:
            walker = [(root, [], os.listdir(root))] \
                if os.path.isdir(root) else []
        for dirpath, dirnames, filenames in walker:
            # Never descend into the Startup folder (auto-start entries).
            dirnames[:] = [d for d in dirnames
                           if d.lower() != "startup"]
            for filename in filenames:
                lower = filename.lower()
                if not lower.endswith((".lnk", ".exe")):
                    continue
                name = os.path.splitext(filename)[0].strip()
                if not name or _SKIP_NAME_RE.search(name):
                    continue
                # Desktop .exe files that are installers are not apps.
                if lower.endswith(".exe") and re.search(
                        r"setup|install|update", name, re.IGNORECASE):
                    continue
                add(name, os.path.join(dirpath, filename), source)


def scan_apps(cfg, refresh=False):
    """All apps on this PC: [{name, emoji, path, process_name, source}].

    Cached after the first scan; refresh=True rescans (new apps appear).
    Config + known apps first, then the rest alphabetically.
    """
    if not refresh and _apps_cache["items"] is not None:
        return _apps_cache["items"]
    apps, seen = [], set()

    def add(name, path, source, emoji="🚀", process_name=""):
        key = name.strip().lower()
        if not key or key in seen or len(apps) >= _MAX_APPS:
            return
        seen.add(key)
        if not process_name and path.lower().endswith(".exe"):
            process_name = os.path.basename(path)
        apps.append({"name": name.strip(), "emoji": emoji, "path": path,
                     "process_name": process_name, "source": source})

    # 1. Custom apps from config (user's own list wins).
    for a in cfg.get("apps", []):
        name = (a.get("name") or "").strip()
        path = a.get("path") or ""
        if not name:
            continue
        if os.path.sep in path or ":" in path:
            if not os.path.exists(os.path.expandvars(path)):
                continue
            path = os.path.expandvars(path)
        elif not shutil.which(path):
            continue
        add(name, path, "My list", process_name=a.get("process_name", ""))

    # 2. Known common apps that actually exist.
    for name, emoji, proc, candidates, exe in _KNOWN:
        path = _find(candidates, exe)
        if path:
            add(name, path, "Installed", emoji=emoji, process_name=proc)

    # 3. Start Menu + Desktop shortcuts, alphabetical.
    found = []
    _scan_shortcuts(lambda n, p, s: found.append((n, p, s)))
    for name, path, source in sorted(found, key=lambda t: t[0].lower()):
        add(name, path, source)

    _apps_cache.update(at=time.time(), items=apps)
    return apps


def detect_apps(cfg):
    """Backwards-compatible alias (cached full scan)."""
    return scan_apps(cfg)


# ---------------- Python projects ----------------

_ENTRY_PREFERENCE = ("main.py", "app.py", "run.py", "bot.py", "start.py")
_SKIP_DIRS = {"appdata", "vendor", "node_modules", "__pycache__",
              ".git", ".venv", "venv", "site-packages"}


def _project_entry(folder):
    """Entry .py for a folder, or None if it is not a Python project."""
    try:
        names = os.listdir(folder)
    except OSError:
        return None, 0
    py_files = [n for n in names
                if n.lower().endswith(".py")
                and os.path.isfile(os.path.join(folder, n))]
    if not py_files:
        return None, 0
    lower = {n.lower(): n for n in py_files}
    for pref in _ENTRY_PREFERENCE:
        if pref in lower:
            return lower[pref], len(py_files)
    return sorted(py_files)[0], len(py_files)


def scan_python_projects(cfg, refresh=False):
    """[{name, folder, entry, py_count}] under Desktop/Documents/home.

    One level deep, plus the configured scripts folder itself.
    BulletRemote's own master folder is never listed.
    """
    if not refresh and _projects_cache["items"] is not None:
        return _projects_cache["items"]
    home = os.path.expanduser("~")
    master = os.path.normcase(os.path.abspath(BASE_DIR))
    roots = [os.path.join(home, "Desktop"),
             os.path.join(home, "OneDrive", "Desktop"),
             os.path.join(home, "Documents"), home]
    projects, seen = [], set()

    def consider(folder):
        real = os.path.normcase(os.path.abspath(folder))
        if real in seen or real == master:
            return
        seen.add(real)
        entry, count = _project_entry(folder)
        if entry:
            projects.append({
                "name": os.path.basename(folder.rstrip(os.sep)) or folder,
                "folder": folder, "entry": entry, "py_count": count})

    scripts_folder = cfg.get("scripts_folder") or ""
    if scripts_folder and os.path.isdir(scripts_folder):
        consider(scripts_folder)
    for root in roots:
        try:
            names = sorted(os.listdir(root))
        except OSError:
            continue
        for name in names:
            if name.startswith(".") or name.lower() in _SKIP_DIRS:
                continue
            path = os.path.join(root, name)
            if os.path.isdir(path):
                consider(path)
            if len(projects) >= _MAX_PROJECTS:
                break
    projects.sort(key=lambda p: p["name"].lower())
    _projects_cache.update(at=time.time(), items=projects[:_MAX_PROJECTS])
    return _projects_cache["items"]
