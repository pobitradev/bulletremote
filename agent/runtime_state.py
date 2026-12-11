"""PID + status files so the user can always see/stop the agent.

agent.pid  - process ID of the running agent (used by STOP.bat)
status.txt - version, start time, folder path (human readable)
Both live in the project root, are gitignored, and are never overwritten
by the updater.
"""
import os
from datetime import datetime

from .config import BASE_DIR

PID_PATH = os.path.join(BASE_DIR, "agent.pid")
STATUS_PATH = os.path.join(BASE_DIR, "status.txt")


def write_state(version):
    try:
        with open(PID_PATH, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        with open(STATUS_PATH, "w", encoding="utf-8") as f:
            f.write("BulletRemote agent is RUNNING\n")
            f.write(f"Version : {version}\n")
            f.write(f"PID     : {os.getpid()}\n")
            f.write(f"Started : {datetime.now():%Y-%m-%d %H:%M:%S}\n")
            f.write(f"Folder  : {BASE_DIR}\n")
            f.write("Stop it with STOP.bat in this folder, or Settings -> Stop Agent in Telegram.\n")
    except OSError:
        pass


def clear_state():
    for path in (PID_PATH, STATUS_PATH):
        try:
            os.remove(path)
        except OSError:
            pass
