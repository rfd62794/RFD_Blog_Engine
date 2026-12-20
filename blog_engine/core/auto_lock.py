"""
blog_engine/core/auto_lock.py

An exclusive lock for `auto publish-due`: one O_CREAT|O_EXCL lock file in the auto data dir
holding pid, start time and a nonce. A stale lock (its pid is dead) is reclaimed by an
atomic rename to a unique name, then a fresh create; only one racer wins the rename. Same
style as the switch and ledger files: plain files, no dependency.
"""

import json
import os
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

LOCK_FILE = "publish.lock"
_UNREADABLE_GRACE = 60      # seconds an empty/garbled lock is trusted to be mid-write


class LockBusy(Exception):
    """Another live run holds the lock."""


def pid_alive(pid) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    if sys.platform == "win32":     # os.kill(pid, 0) would TERMINATE the process on Windows
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)   # QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.windll.kernel32.GetLastError() == 5            # access denied: it exists
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259                            # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _is_stale(path, held, alive) -> bool:
    if not isinstance(held, dict):      # empty or garbled: a creator may be mid-write
        try:
            return time.time() - path.stat().st_mtime > _UNREADABLE_GRACE
        except OSError:
            return False
    return not alive(held.get("pid"))


def _reclaim(path, held, alive) -> bool:
    """Move a stale lock aside. A short-lived O_EXCL guard keeps reclaimers one at a time, and
    the lock is re-read inside it, so a FRESH lock created meanwhile is never moved."""
    guard = path.with_name(LOCK_FILE + ".reclaim")
    try:
        os.close(os.open(guard, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        try:
            if time.time() - guard.stat().st_mtime > _UNREADABLE_GRACE:
                guard.unlink(missing_ok=True)       # a reclaimer that crashed
        except OSError:
            pass
        return False
    try:
        if _read(path) != held:
            return False
        grave = path.with_name(f"{LOCK_FILE}.stale.{uuid.uuid4().hex}")
        try:
            os.replace(path, grave)                 # atomic rename, then the caller creates
        except OSError:
            return False
        grave.unlink(missing_ok=True)
        return True
    finally:
        guard.unlink(missing_ok=True)


def acquire(auto_dir, alive=pid_alive) -> str:
    """Take the lock and return our nonce, or raise LockBusy."""
    Path(auto_dir).mkdir(parents=True, exist_ok=True)
    path = Path(auto_dir) / LOCK_FILE
    nonce = uuid.uuid4().hex
    body = json.dumps({"pid": os.getpid(), "start": time.time(), "nonce": nonce})
    for _ in range(20):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            held = _read(path)
            if held is None and not path.exists():
                continue                            # released between our create and our read
            if not _is_stale(path, held, alive):
                raise LockBusy(str(path))
            if not _reclaim(path, held, alive):
                time.sleep(0.01)
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        return nonce
    raise LockBusy(str(path))


def release(auto_dir, nonce) -> None:
    path = Path(auto_dir) / LOCK_FILE
    held = _read(path)
    if isinstance(held, dict) and held.get("nonce") == nonce:
        path.unlink(missing_ok=True)


@contextmanager
def exclusive(auto_dir, alive=pid_alive):
    nonce = acquire(auto_dir, alive)
    try:
        yield
    finally:
        release(auto_dir, nonce)
