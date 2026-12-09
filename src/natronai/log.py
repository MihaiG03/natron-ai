"""Logging for the watcher engine.

Writes to <queue>/natronai_watcher.log and mirrors to stdout so the headless
launcher shows activity in the console. Deliberately dependency-free: this
module has to import inside Natron's embedded interpreter, where third-party
packages are not available.
"""

import os
import sys
import threading
import time

_lock = threading.Lock()
_logfile = None
_listeners = []


def set_logfile(path):
    """Point the log at a file. Failure to open is non-fatal."""
    global _logfile
    with _lock:
        _logfile = None
        try:
            d = os.path.dirname(path)
            if d and not os.path.isdir(d):
                os.makedirs(d)
            _logfile = open(path, "a", encoding="utf-8")
        except Exception:
            _logfile = None


def add_listener(fn):
    """Register fn(level, message) - used by the GUI panel for its status line."""
    if fn not in _listeners:
        _listeners.append(fn)


def remove_listener(fn):
    if fn in _listeners:
        _listeners.remove(fn)


def _emit(level, msg):
    line = "%s [%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), level, msg)
    with _lock:
        try:
            sys.stdout.write(line + "\n")
            sys.stdout.flush()
        except Exception:
            pass
        if _logfile is not None:
            try:
                _logfile.write(line + "\n")
                _logfile.flush()
            except Exception:
                pass
    for fn in list(_listeners):
        try:
            fn(level, msg)
        except Exception:
            pass


def info(msg):
    _emit("INFO", msg)


def warn(msg):
    _emit("WARN", msg)


def error(msg):
    _emit("ERROR", msg)
