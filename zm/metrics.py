from __future__ import annotations

import os
import sys
import time
from datetime import datetime

from . import menus


def get_system_uptime():
    """Return system uptime in seconds, formatted duration string, and boot timestamp."""
    seconds = None
    if os.path.exists("/proc/uptime"):
        try:
            with open("/proc/uptime") as f:
                seconds = float(f.readline().split()[0])
        except Exception:
            pass

    if seconds is None and sys.platform == "win32":
        try:
            import ctypes
            ms = ctypes.windll.kernel32.GetTickCount64()
            seconds = ms / 1000.0
        except Exception:
            pass

    if seconds is None:
        return {"seconds": 0, "formatted": "N/A", "boot_time": "N/A"}

    total_secs = int(seconds)
    days = total_secs // 86400
    hours = (total_secs % 86400) // 3600
    minutes = (total_secs % 3600) // 60
    secs = total_secs % 60

    parts = []
    if days > 0:
        parts.append(f"{days}d")
    if hours > 0 or days > 0:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    formatted = " ".join(parts) if parts else f"{secs}s"

    try:
        boot_dt = datetime.fromtimestamp(time.time() - seconds).strftime("%Y-%m-%d %H:%M")
    except Exception:
        boot_dt = "N/A"

    return {
        "seconds": total_secs,
        "formatted": formatted,
        "boot_time": boot_dt
    }


def get_ram_usage():
    """Return RAM usage: percent, used_gb, total_gb, free_gb, formatted string."""
    if os.path.exists("/proc/meminfo"):
        try:
            mem = {}
            with open("/proc/meminfo") as f:
                for line in f:
                    parts = line.split(":")
                    if len(parts) == 2:
                        mem[parts[0].strip()] = int(parts[1].strip().split()[0])
            total_kb = mem.get("MemTotal", 0)
            avail_kb = mem.get("MemAvailable", mem.get("MemFree", 0) + mem.get("Buffers", 0) + mem.get("Cached", 0))
            used_kb = max(0, total_kb - avail_kb)
            if total_kb > 0:
                percent = round((used_kb / total_kb) * 100, 1)
                total_gb = round(total_kb / (1024 * 1024), 2)
                used_gb = round(used_kb / (1024 * 1024), 2)
                free_gb = round(avail_kb / (1024 * 1024), 2)
                return {
                    "percent": percent,
                    "used_gb": used_gb,
                    "total_gb": total_gb,
                    "free_gb": free_gb,
                    "formatted": f"{used_gb} GB / {total_gb} GB"
                }
        except Exception:
            pass

    if sys.platform == "win32":
        try:
            import ctypes
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ('dwLength', ctypes.c_ulong),
                    ('dwMemoryLoad', ctypes.c_ulong),
                    ('ullTotalPhys', ctypes.c_ulonglong),
                    ('ullAvailPhys', ctypes.c_ulonglong),
                    ('ullTotalPageFile', ctypes.c_ulonglong),
                    ('ullAvailPageFile', ctypes.c_ulonglong),
                    ('ullTotalVirtual', ctypes.c_ulonglong),
                    ('ullAvailVirtual', ctypes.c_ulonglong),
                    ('ullAvailExtendedVirtual', ctypes.c_ulonglong),
                ]
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            total_gb = round(stat.ullTotalPhys / (1024**3), 2)
            avail_gb = round(stat.ullAvailPhys / (1024**3), 2)
            used_gb = round(max(0.0, total_gb - avail_gb), 2)
            percent = float(stat.dwMemoryLoad)
            return {
                "percent": percent,
                "used_gb": used_gb,
                "total_gb": total_gb,
                "free_gb": avail_gb,
                "formatted": f"{used_gb} GB / {total_gb} GB"
            }
        except Exception:
            pass

    return {
        "percent": 0.0,
        "used_gb": 0.0,
        "total_gb": 0.0,
        "free_gb": 0.0,
        "formatted": "N/A"
    }


def get_cpu_usage():
    """Return CPU usage: percent, cores count, load average, and load string."""
    cores = os.cpu_count() or 1
    percent = 0.0
    load_avg = [0.0, 0.0, 0.0]

    if os.path.exists("/proc/loadavg"):
        try:
            with open("/proc/loadavg") as f:
                load_parts = f.read().split()[:3]
                load_avg = [round(float(x), 2) for x in load_parts]
        except Exception:
            pass

    if os.path.exists("/proc/stat"):
        try:
            with open("/proc/stat") as f:
                first_line = f.readline()
            if first_line.startswith("cpu "):
                fields = [float(x) for x in first_line.split()[1:8]]
                idle = fields[3] + fields[4]
                total = sum(fields)
                if menus._last_cpu_sample is not None:
                    prev_idle, prev_total = menus._last_cpu_sample
                    idle_delta = idle - prev_idle
                    total_delta = total - prev_total
                    if total_delta > 0:
                        percent = round(100.0 * (1.0 - (idle_delta / total_delta)), 1)
                        percent = max(0.0, min(100.0, percent))
                else:
                    time.sleep(0.05)
                    with open("/proc/stat") as f2:
                        second_line = f2.readline()
                    fields2 = [float(x) for x in second_line.split()[1:8]]
                    idle2 = fields2[3] + fields2[4]
                    total2 = sum(fields2)
                    total_delta = total2 - total
                    idle_delta = idle2 - idle
                    if total_delta > 0:
                        percent = round(100.0 * (1.0 - (idle_delta / total_delta)), 1)
                        percent = max(0.0, min(100.0, percent))
                    idle, total = idle2, total2
                menus._last_cpu_sample = (idle, total)
        except Exception:
            pass
    elif sys.platform == "win32":
        try:
            import ctypes
            class FILETIME(ctypes.Structure):
                _fields_ = [("dwLowDateTime", ctypes.c_uint), ("dwHighDateTime", ctypes.c_uint)]
            def to_int(ft):
                return (ft.dwHighDateTime << 32) + ft.dwLowDateTime
            idle_ft, kernel_ft, user_ft = FILETIME(), FILETIME(), FILETIME()
            if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle_ft), ctypes.byref(kernel_ft), ctypes.byref(user_ft)):
                idle = to_int(idle_ft)
                kernel = to_int(kernel_ft)
                user = to_int(user_ft)
                total = kernel + user
                if menus._last_cpu_sample is not None:
                    prev_idle, prev_total = menus._last_cpu_sample
                    idle_delta = idle - prev_idle
                    total_delta = total - prev_total
                    if total_delta > 0:
                        percent = round(100.0 * (1.0 - (idle_delta / total_delta)), 1)
                        percent = max(0.0, min(100.0, percent))
                menus._last_cpu_sample = (idle, total)
        except Exception:
            pass

    load_str = f"{load_avg[0]:.2f}, {load_avg[1]:.2f}, {load_avg[2]:.2f}"
    return {
        "percent": percent,
        "cores": cores,
        "load_avg": load_avg,
        "load_str": load_str,
        "formatted": f"{percent}%"
    }
