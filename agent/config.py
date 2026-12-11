"""Config loading, saving and first-run setup wizard."""
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
EXAMPLE_PATH = os.path.join(BASE_DIR, "config.example.json")

DEFAULTS = {
    "screenshot_max_width": 1280,
    "screenshot_jpeg_quality": 70,
    "live_interval_seconds": 10,  # still-screen heartbeat (v3.5 variable refresh)
    "mouse_speed": "normal",
    "mouse_step": 40,
    "live_on": True,
    "zoom_view": "full",
    "auto_clean_chat": True,
    "scripts_folder": os.path.join(os.path.expanduser("~"), "Scripts"),
    "script_timeout_seconds": 300,
    "apps": [],
    "files": [],
}


def load_config():
    if not os.path.exists(CONFIG_PATH):
        return None
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    for k, v in DEFAULTS.items():
        cfg.setdefault(k, v)
    # v3.5 one-time migration: variable refresh. Movement sends
    # instantly; live_interval_seconds is now only the still-screen
    # heartbeat (10s). Afterwards the Settings choice sticks.
    if not cfg.get("live_variable_migrated"):
        cfg["live_interval_seconds"] = 10
        cfg["live_variable_migrated"] = True
        try:
            save_config(cfg)
        except Exception:
            pass
    return cfg


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def run_setup_wizard():
    print("=" * 56)
    print("  BulletRemote - First Run Setup")
    print("=" * 56)
    print("1) Create a bot with @BotFather on Telegram and copy its token.")
    print("2) Message @userinfobot to get your user ID.")
    print()
    token = input("Bot token: ").strip()
    while not token or ":" not in token:
        token = input("Enter a valid bot token: ").strip()
    while True:
        raw = input("Your Telegram user ID (number): ").strip()
        if raw.isdigit():
            user_id = int(raw)
            break
        print("User ID must be a number.")
    scripts = input("Scripts folder path [Enter = ~/Scripts]: ").strip()
    cfg = dict(DEFAULTS)
    cfg["bot_token"] = token
    cfg["allowed_user_id"] = user_id
    if scripts:
        cfg["scripts_folder"] = scripts
    # Seed example apps/files the user can edit later in config.json
    home = os.path.expanduser("~")
    cfg["apps"] = [
        {"name": "Chrome", "path": r"C:\Program Files\Google\Chrome\Application\chrome.exe", "process_name": "chrome.exe"},
        {"name": "Notepad", "path": "notepad.exe", "process_name": "notepad.exe"},
    ]
    cfg["files"] = [
        {"name": "Downloads", "path": os.path.join(home, "Downloads")},
        {"name": "Documents", "path": os.path.join(home, "Documents")},
        {"name": "Desktop", "path": os.path.join(home, "Desktop")},
    ]
    save_config(cfg)
    print()
    print("Config saved:", CONFIG_PATH)
    print("You can edit the apps/files lists in config.json.")
    ans = input("Add to Windows Startup? (y/n) [y]: ").strip().lower()
    if ans in ("", "y", "yes"):
        install_startup()
    print("Setup complete. Starting the agent...")
    return cfg


def install_startup():
    """Create a hidden VBS launcher in the Windows Startup folder."""
    if sys.platform != "win32":
        print("Startup install is only available on Windows.")
        return False
    startup = os.path.join(
        os.environ.get("APPDATA", ""),
        r"Microsoft\Windows\Start Menu\Programs\Startup",
    )
    os.makedirs(startup, exist_ok=True)
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pythonw):
        pythonw = sys.executable
    main_py = os.path.join(BASE_DIR, "main.py")
    vbs_path = os.path.join(startup, "BulletRemote.vbs")
    content = (
        'Set sh = CreateObject("WScript.Shell")\r\n'
        f'sh.CurrentDirectory = "{BASE_DIR}"\r\n'
        f'sh.Run """{pythonw}"" ""{main_py}""", 0, False\r\n'
    )
    with open(vbs_path, "w", encoding="utf-8") as f:
        f.write(content)
    print("Added to Startup:", vbs_path)
    return True
