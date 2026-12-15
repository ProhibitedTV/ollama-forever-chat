"""Conservative local supervisor lease recovery after a proven reboot.

A crashed supervisor can leave live children on the same boot. Never reclaim
on PID absence alone. No processes are killed by this module.
"""
from contextlib import closing,contextmanager
import json
import os
from pathlib import Path
import sqlite3
import sys
import uuid


class LeaseBusy(RuntimeError):
    pass


def boot_marker():
    """Return a local boot marker, or None when it cannot be obtained."""
    try:
        if sys.platform=="win32":
            import ctypes
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r"SOFTWARE\Microsoft\Cryptography",
                                0,winreg.KEY_READ|winreg.KEY_WOW64_64KEY) as key:
                machine=str(uuid.UUID(winreg.QueryValueEx(key,"MachineGuid")[0]))
            tick=ctypes.windll.kernel32.GetTickCount64
            tick.restype=ctypes.c_ulonglong
            return {"kind":"windows_uptime_ms","machine":machine,"value":int(tick())}
        if sys.platform.startswith("linux"):
            machine=Path("/etc/machine-id").read_text(encoding="ascii").strip()
            if len(machine)!=32 or any(c not in "0123456789abcdef" for c in machine):return None
            boot=str(uuid.UUID(Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()))
            return {"kind":"linux_boot_id","machine":machine,"value":boot}
    except (OSError,ValueError,AttributeError,TypeError):pass
    return None


def reboot_proven(old,new):
    if not isinstance(old,dict) or not isinstance(new,dict):return False
    if set(old)!=set(new) or set(old)!={"kind","machine","value"}:return False
    if not isinstance(old["machine"],str) or not old["machine"] or old["machine"]!=new["machine"] or old["kind"]!=new["kind"]:return False
    if old["kind"]=="linux_boot_id":
        try:return uuid.UUID(old["value"])!=uuid.UUID(new["value"])
        except (ValueError,TypeError,AttributeError):return False
    if old["kind"]=="windows_uptime_ms":
        # Only a strictly smaller kernel uptime proves a restart here.
        # If the new boot has already run longer, do not guess.
        a,b=old["value"],new["value"]
        return type(a) is int and type(b) is int and 0<=b and b+1000<a<2**64
    return False


def read_marker(path):
    try:
        if path.is_symlink() or not path.is_file():return None
        with path.open("rb") as f:raw=f.read(4097)
        if len(raw)>4096:return None
        data=json.loads(raw)
        if (not isinstance(data,dict) or set(data)!={"schema","pid","boot"}
                or data["schema"]!=1 or type(data["pid"]) is not int or data["pid"]<=0):return None
        return data["boot"]
    except (OSError,ValueError,TypeError):return None


@contextmanager
def acquire(health,*,marker=boot_marker):
    """Serialize lease acquisition and hold an OS-released guard for the run.

    Caller removes the durable lease only after confirming children stopped.
    An exception or process crash otherwise leaves it for conservative recovery.
    """
    health=Path(health).resolve()
    lease=health.with_name(health.name+".lock")
    guard=health.with_name(health.name+".lease-guard.sqlite3")
    if guard.is_symlink() or (guard.exists() and not guard.is_file()):
        raise LeaseBusy("Invalid supervisor guard path")
    with closing(sqlite3.connect(guard,timeout=0,isolation_level=None)) as db:
        try:db.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:raise LeaseBusy("Another supervisor holds the guard") from exc
        try:
            current=marker()
            if lease.exists() or lease.is_symlink():
                if not reboot_proven(read_marker(lease),current):
                    raise LeaseBusy("Existing lease; previous children must be verified")
                lease.unlink()
            try:
                with lease.open("x",encoding="ascii") as f:
                    json.dump({"schema":1,"pid":os.getpid(),"boot":current},f)
                    f.flush()
                    os.fsync(f.fileno())
            except FileExistsError as exc:raise LeaseBusy("Another supervisor holds the lease") from exc
            yield lease
        finally:db.rollback()
