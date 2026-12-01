"""KRT log collector (Maya-side, one per Maya session).

Listens to everything Maya prints (Script Editor output: print / warning / error / tracebacks) through
OpenMaya's MCommandMessage callback, keeps the last lines in memory with a time stamp and the gap to the
previous line (so a delay shows up as a big "+x.xs"), and appends the KRT-related lines + every error to a
daily text file in Documents/KRT_Logs so they survive a crash.

Nothing here changes what Maya prints; it only listens.
"""
import os
import sys
import time
import threading
import collections
import datetime

try:
    import maya.api.OpenMaya as _om2
except Exception:               # not inside Maya (tests)
    _om2 = None

INFO, WARN, ERROR = "INFO", "WARN", "ERROR"
LEVEL_RANK = {INFO: 0, WARN: 1, ERROR: 2}

_BUF = collections.deque(maxlen=10000)
_LOCK = threading.Lock()
_STATE = {"seq": 0, "last_t": None, "installed": False, "file": None, "file_day": ""}


def log_dir():
    d = os.path.join(os.path.expanduser("~"), "Documents", "KRT_Logs")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return d


def _write_file(line):
    try:
        day = datetime.date.today().strftime("%Y%m%d")
        if _STATE["file"] is None or _STATE["file_day"] != day:
            if _STATE["file"] is not None:
                try:
                    _STATE["file"].close()
                except Exception:
                    pass
            path = os.path.join(log_dir(), "krt_log_%s.txt" % day)
            _STATE["file"] = open(path, "a", encoding="utf-8", errors="replace")
            _STATE["file_day"] = day
        _STATE["file"].write(line + "\n")
        _STATE["file"].flush()
    except Exception:
        pass


def current_log_file():
    return os.path.join(log_dir(), "krt_log_%s.txt" % datetime.date.today().strftime("%Y%m%d"))


def _rotate(keep=14):
    try:
        files = sorted(f for f in os.listdir(log_dir()) if f.startswith("krt_log_") and f.endswith(".txt"))
        for f in files[:-keep]:
            try:
                os.remove(os.path.join(log_dir(), f))
            except Exception:
                pass
    except Exception:
        pass


def fmt(entry):
    """entry -> one plain-text line"""
    _seq, ts, level, text, _krt, dt = entry
    return "%s  +%5.2fs  %-5s  %s" % (time.strftime("%H:%M:%S", time.localtime(ts)) + (".%03d" % int((ts % 1) * 1000)),
                                      dt, level, text)


def add(text, level=INFO, force_krt=False):
    """Add one line (split on newlines). Returns nothing; never raises."""
    try:
        for part in str(text).replace("\r", "").split("\n"):
            part = part.rstrip()
            if not part:
                continue
            is_krt = force_krt or ("KRT" in part) or ("[BUILD]" in part) or level == ERROR
            now = time.time()
            with _LOCK:
                _STATE["seq"] += 1
                last = _STATE["last_t"]
                dt = (now - last) if last else 0.0
                _STATE["last_t"] = now
                entry = (_STATE["seq"], now, level, part, is_krt, dt)
                _BUF.append(entry)
            if is_krt:
                _write_file(fmt(entry))
    except Exception:
        pass


def entries(since_seq=0):
    with _LOCK:
        if not _BUF:
            return []
        if since_seq <= 0:
            return list(_BUF)
        out = []
        for e in reversed(_BUF):
            if e[0] <= since_seq:
                break
            out.append(e)
        out.reverse()
        return out


def last_seq():
    return _STATE["seq"]


def clear():
    with _LOCK:
        _BUF.clear()


def buffer_size():
    return len(_BUF)


def _on_output(message, message_type, _client):
    try:
        mt = int(message_type)
    except Exception:
        mt = 0
    # OpenMaya.MCommandMessage: kWarning = 3, kError = 4, kStackTrace = 6
    if mt in (4, 6):
        level = ERROR
    elif mt == 3 or str(message).lstrip("# ").lower().startswith("warning"):
        level = WARN
    elif str(message).lstrip("# ").lower().startswith("error"):
        level = ERROR
    else:
        level = INFO
    add(message, level)


def install():
    """Start listening (safe to call many times, also after a KRT reload)."""
    if _STATE["installed"]:
        return
    _STATE["installed"] = True
    _rotate()
    if _om2 is not None:
        try:
            main = sys.modules.get("__main__")
            old = getattr(main, "__krt_log_cb__", None)
            if old is not None:
                try:
                    _om2.MMessage.removeCallback(old)
                except Exception:
                    pass
            cb = _om2.MCommandMessage.addCommandOutputCallback(_on_output)
            if main is not None:
                main.__krt_log_cb__ = cb
        except Exception:
            pass
    try:
        import maya.cmds as cmds
        mv = cmds.about(version=True)
    except Exception:
        mv = "?"
    try:
        from .. import __version__ as kv
    except Exception:
        kv = "?"
    add("KRT log started - KRT %s, Maya %s, Python %s" % (kv, mv, sys.version.split()[0]), INFO, force_krt=True)
