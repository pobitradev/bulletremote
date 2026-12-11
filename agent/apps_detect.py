"""Auto-detect common installed Windows apps for one-tap opening.

Detection order per app: known install paths (env-var expanded),
Windows registry "App Paths", then PATH lookup. Only apps that
actually exist on this PC are returned. Custom apps from config.json
are merged in (config wins on name clash).
"""
import os
import shutil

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


def detect_apps(cfg):
    """Return [{name, emoji, path, process_name}] for apps present on PC."""
    apps = []
    seen = set()
    # Custom apps from config first (user's own list wins).
    for a in cfg.get("apps", []):
        name = a.get("name", "").strip()
        path = a.get("path", "")
        if not name or name.lower() in seen:
            continue
        if os.path.sep in path or ":" in path:
            if not os.path.exists(os.path.expandvars(path)):
                continue
            path = os.path.expandvars(path)
        elif not shutil.which(path):
            continue
        seen.add(name.lower())
        apps.append({"name": name, "emoji": "🚀", "path": path,
                     "process_name": a.get("process_name", "")})
    for name, emoji, proc, candidates, exe in _KNOWN:
        if name.lower() in seen:
            continue
        path = _find(candidates, exe)
        if path:
            seen.add(name.lower())
            apps.append({"name": name, "emoji": emoji, "path": path,
                         "process_name": proc})
    return apps
