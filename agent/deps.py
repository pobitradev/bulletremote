"""Auto-install missing Python packages - no manual pip for the user.

On startup (and after an update restart) the agent checks the packages
its features need and pip-installs any that are missing in the
background, reporting progress to Telegram. This fixes e.g. Click by
Name failing because pywinauto never got installed during an update.
"""
import importlib
import importlib.util
import subprocess
import sys

# import name -> pip requirement
PACKAGES = [
    ("pywinauto", "pywinauto>=0.6.8"),
    ("pyautogui", "pyautogui>=0.9.54"),
    ("psutil", "psutil>=5.9"),
    ("PIL", "Pillow>=10.0"),
    ("certifi", "certifi>=2024.0"),
]


def missing_packages():
    """[(import_name, requirement)] for packages not importable."""
    out = []
    for import_name, req in PACKAGES:
        try:
            if importlib.util.find_spec(import_name) is None:
                out.append((import_name, req))
        except Exception:
            out.append((import_name, req))
    return out


def install_missing(progress_cb=None):
    """pip-install every missing package. Returns (installed, failed).

    progress_cb(message) is called before each install (sync callback).
    Blocking - call from a thread.
    """
    missing = missing_packages()
    installed, failed = [], []
    for import_name, req in missing:
        if progress_cb:
            try:
                progress_cb(f"Installing {import_name}...")
            except Exception:
                pass
        try:
            r = subprocess.run(
                [sys.executable, "-m", "pip", "install", "--quiet", req],
                capture_output=True, text=True, timeout=600)
            importlib.invalidate_caches()
            if r.returncode == 0 and importlib.util.find_spec(import_name):
                installed.append(import_name)
            else:
                failed.append(import_name)
        except Exception:
            failed.append(import_name)
    return installed, failed


def reload_feature_modules():
    """Reload modules that cache optional-dependency availability."""
    from . import input_control, smart_scan, ui_click
    for mod in (ui_click, smart_scan, input_control):
        try:
            importlib.reload(mod)
        except Exception:
            pass
