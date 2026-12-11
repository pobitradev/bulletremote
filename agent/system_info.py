"""System status + process helpers (psutil)."""
import time
import psutil


def _gb(n):
    return round(n / (1024 ** 3), 1)


def system_status():
    cpu = psutil.cpu_percent(interval=0.5)
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage("C:\\" if psutil.WINDOWS else "/")
    up = int(time.time() - psutil.boot_time())
    h, m = up // 3600, (up % 3600) // 60
    return (
        "🖥 <b>System Status</b>\n\n"
        f"CPU: <b>{cpu:.0f}%</b>\n"
        f"RAM: <b>{_gb(vm.used)} / {_gb(vm.total)} GB</b> ({vm.percent:.0f}%)\n"
        f"Disk C: <b>{_gb(disk.used)} / {_gb(disk.total)} GB</b> ({disk.percent:.0f}%)\n"
        f"Uptime: <b>{h}h {m}m</b>\n"
        f"Battery: {_battery()}"
    )


def _battery():
    try:
        b = psutil.sensors_battery()
        if b is None:
            return "N/A"
        return f"{b.percent:.0f}%" + (" (charging)" if b.power_plugged else "")
    except Exception:
        return "N/A"


def top_processes(limit=10):
    procs = []
    for p in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            mem = p.info["memory_info"].rss if p.info["memory_info"] else 0
            procs.append((mem, p.info["pid"], p.info["name"] or "?"))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    procs.sort(reverse=True)
    return [(pid, name, round(mem / (1024 ** 2))) for mem, pid, name in procs[:limit]]


def kill_process(pid):
    p = psutil.Process(pid)
    name = p.name()
    p.terminate()
    try:
        p.wait(timeout=5)
    except psutil.TimeoutExpired:
        p.kill()
    return name


def close_by_process_name(process_name):
    count = 0
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info["name"] or "").lower() == process_name.lower():
                p.terminate()
                count += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return count


def is_running(process_name):
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info["name"] or "").lower() == process_name.lower():
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return False


def live_status():
    """Compact CPU/RAM for Live Status (short sample, non-blocking-ish)."""
    cpu = psutil.cpu_percent(interval=0.2)
    vm = psutil.virtual_memory()
    return cpu, _gb(vm.used), _gb(vm.total), vm.percent
