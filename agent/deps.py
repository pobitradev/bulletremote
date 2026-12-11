"""Robust auto-install of missing Python packages (v2.7: vendor folder).

Why this exists: on the user's PC, packages never actually got
installed by the old quiet pip call, so Smart Scan / Click by Name
kept saying "not installed yet" with no reason given. v2.9: Smart
Scan uses comtypes (Windows' own UIAutomationCore.dll) - no extra native
DLLs involved at all.

v2.5 rules:
- Install with ``sys.executable -m pip`` (the exact Python running the
  agent - a bare ``pip`` on PATH may belong to another Python).
- If pip itself is missing, bootstrap it with ``ensurepip``.
- Try a normal install, then ``--user``, then one plain retry.
- Capture pip's output; on failure keep the error tail and turn it
  into a plain-English reason for Telegram (never fail silently).
- Verify by really importing the package afterwards (find_spec alone
  can succeed for a broken install).
- One install at a time (lock), so startup + a button tap can't race.
"""
import importlib
import importlib.util
import os
import subprocess
import sys
import threading

# import name -> pip requirement
PACKAGES = [
    ("comtypes", "comtypes>=1.2.0"),
    ("pyautogui", "pyautogui>=0.9.54"),
    ("psutil", "psutil>=5.9"),
    ("PIL", "Pillow>=10.0"),
    ("certifi", "certifi>=2024.0"),
]

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENDOR_DIR = os.path.join(PROJECT_DIR, "vendor")


def ensure_vendor_path():
    """Put project-local vendor/ first on sys.path (v2.7).

    Packages installed with pip --target vendor live inside the project
    folder, so this Python always finds them - fixing "installed, but
    Python still cannot import it" when pip put them somewhere else.
    """
    if VENDOR_DIR not in sys.path:
        sys.path.insert(0, VENDOR_DIR)
    return VENDOR_DIR



_INSTALL_LOCK = threading.Lock()
_PIP_TIMEOUT = 600


LAST_IMPORT_ERROR = {}


def is_available(import_name):
    """True only if the package really imports."""
    ensure_vendor_path()
    try:
        importlib.invalidate_caches()
        if importlib.util.find_spec(import_name) is None:
            return False
        importlib.import_module(import_name)
        LAST_IMPORT_ERROR.pop(import_name, None)
        return True
    except Exception as e:
        LAST_IMPORT_ERROR[import_name] = f"{type(e).__name__}: {e}"
        return False


def missing_packages(only=None):
    """[(import_name, requirement)] for packages not importable.

    only: optional iterable of import names to limit the check to.
    """
    wanted = set(only) if only else None
    return [(name, req) for name, req in PACKAGES
            if (wanted is None or name in wanted)
            and not is_available(name)]


def package_status():
    """[(import_name, available_bool)] for every known package."""
    return [(name, is_available(name)) for name, _ in PACKAGES]


def _tail(text, limit=900):
    text = (text or "").strip()
    return text[-limit:] if len(text) > limit else text


def plain_reason(error_text):
    """Turn raw pip output into a short plain-English reason."""
    low = (error_text or "").lower()
    if not low:
        return "pip gave no error message."
    if "no module named pip" in low:
        return "pip itself is missing from this Python."
    if any(s in low for s in ("could not find a version",
                              "no matching distribution")):
        return ("pip could not find the package - usually no internet "
                "on the PC, or PyPI is unreachable.")
    if any(s in low for s in ("temporary failure in name resolution",
                              "getaddrinfo failed", "name or service not known",
                              "network is unreachable", "connectionerror",
                              "newconnectionerror", "read timed out",
                              "connecttimeout", "timed out")):
        return "Network problem - the PC could not reach the internet/PyPI."
    if "ssl" in low or "certificate" in low:
        return "SSL/certificate problem while downloading from PyPI."
    if any(s in low for s in ("permission denied", "access is denied",
                              "externally-managed-environment",
                              "could not install packages due to an oserror")):
        return ("Windows/Python refused the install (permission). "
                "The --user fallback was also tried.")
    if "microsoft visual c++" in low or "failed building wheel" in low:
        return "The package failed to build on this PC."
    if "dll load failed" in low:
        return ("A Windows DLL file could not be loaded. "
                "Retrying the install usually fixes it.")
    if "importerror" in low or "modulenotfounderror" in low:
        return "Installed, but Python still cannot import it."
    # Fallback: last meaningful line of pip's own words.
    lines = [ln.strip() for ln in error_text.splitlines() if ln.strip()]
    return lines[-1][:220] if lines else "Unknown pip error."


def _run(cmd, timeout=_PIP_TIMEOUT):
    """Run a command, return (returncode, combined_output)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout)
        return r.returncode, ((r.stdout or "") + "\n" + (r.stderr or ""))
    except subprocess.TimeoutExpired as e:
        out = ((e.stdout or b"").decode(errors="replace")
               if isinstance(e.stdout, bytes) else (e.stdout or ""))
        return -1, out + f"\nTimed out after {timeout}s."
    except Exception as e:  # e.g. executable vanished
        return -1, f"{type(e).__name__}: {e}"


def _ensure_pip(progress_cb=None):
    """Bootstrap pip with ensurepip if `python -m pip` is missing."""
    code, out = _run([sys.executable, "-m", "pip", "--version"], timeout=60)
    if code == 0:
        return True, ""
    if progress_cb:
        _notify(progress_cb, "pip is missing - setting it up first...")
    code, out = _run([sys.executable, "-m", "ensurepip", "--upgrade"],
                     timeout=300)
    if code != 0:
        # ensurepip without --upgrade sometimes works where upgrade fails.
        code, out2 = _run([sys.executable, "-m", "ensurepip"], timeout=300)
        out = out + "\n" + out2
    code2, out2 = _run([sys.executable, "-m", "pip", "--version"], timeout=60)
    return code2 == 0, _tail(out + "\n" + out2)


def _notify(progress_cb, message):
    if progress_cb:
        try:
            progress_cb(message)
        except Exception:
            pass


def _install_one(import_name, req, progress_cb=None):
    """Install one package. Returns (ok, reason, error_tail)."""
    ok, pip_err = _ensure_pip(progress_cb)
    if not ok:
        return False, plain_reason(pip_err), pip_err

    base = [sys.executable, "-m", "pip", "install",
            "--disable-pip-version-check", "--no-input"]
    os.makedirs(VENDOR_DIR, exist_ok=True)
    ensure_vendor_path()
    attempts = [
        ("vendor folder", base + ["--upgrade", "--target", VENDOR_DIR, req]),
        ("normal", base + [req]),
        ("--user", base + ["--user", req]),
        ("vendor retry", base + ["--upgrade", "--target", VENDOR_DIR, req]),
    ]
    last_out = ""
    for label, cmd in attempts:
        if label != "vendor folder":
            _notify(progress_cb,
                    f"{import_name}: trying again ({label})...")
        code, out = _run(cmd)
        last_out = out
        ensure_vendor_path()
        importlib.invalidate_caches()
        if code == 0 and is_available(import_name):
            return True, "", ""
        if code == 0 and not is_available(import_name):
            # pip says success but import fails: one --user shot may
            # place it where this Python actually looks; loop covers it.
            err = LAST_IMPORT_ERROR.get(import_name, "unknown import error")
            last_out = out + f"\nImportError: {import_name}: {err}"
    return False, plain_reason(last_out), _tail(last_out)


def install_packages(only=None, progress_cb=None):
    """Install missing packages (all, or only the named import names).

    Blocking - call from a thread. progress_cb(message) gets plain
    English progress lines. Returns a dict:
      {installed: [names], failed: [(name, reason, error_tail)],
       already_ok: [names]}
    """
    with _INSTALL_LOCK:
        wanted = [name for name, _ in PACKAGES
                  if only is None or name in set(only)]
        missing = missing_packages(only=wanted)
        already_ok = [n for n in wanted
                      if n not in {m for m, _ in missing}]
        installed, failed = [], []
        total = len(missing)
        for i, (import_name, req) in enumerate(missing, 1):
            _notify(progress_cb,
                    f"📦 Installing {import_name} ({i}/{total})...\n"
                    "This can take a minute. Controls keep working.")
            ok, reason, tail = _install_one(import_name, req, progress_cb)
            if ok:
                installed.append(import_name)
                _notify(progress_cb, f"✅ {import_name} installed.")
            else:
                failed.append((import_name, reason, tail))
                detail = LAST_IMPORT_ERROR.get(import_name, "")
                _notify(progress_cb,
                        f"⚠️ {import_name} could not be installed.\n"
                        f"Reason: {reason}"
                        + (f"\nExact error: {detail}" if detail else ""))
        if installed:
            reload_feature_modules()
        return {"installed": installed, "failed": failed,
                "already_ok": already_ok}


def install_missing(progress_cb=None):
    """Backwards-compatible wrapper: returns (installed, failed_names)."""
    result = install_packages(progress_cb=progress_cb)
    return result["installed"], [n for n, _, _ in result["failed"]]


def reload_feature_modules():
    """Reload modules that cache optional-dependency availability.

    Returns {module_name: has_uia} for the Smart Scan features.
    """
    from . import input_control, smart_scan, ui_click, uia
    for mod in (input_control, uia, ui_click, smart_scan):
        try:
            importlib.reload(mod)
        except Exception:
            pass
    return {"ui_click": bool(getattr(ui_click, "HAS_UIA", False)),
            "smart_scan": bool(getattr(smart_scan, "HAS_UIA", False))}
