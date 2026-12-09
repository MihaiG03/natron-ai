"""Watcher settings, persisted outside the install directory.

Kept in %APPDATA%\\NatronAIV2\\watcher.json so the installed program folder
stays read-only for normal users - writing into Program Files is one of the
behaviours that makes an installer look suspicious to endpoint protection.
"""

import json
import os

from . import branding, log

# Override with the NATRONAI_QUEUE_DIR environment variable; otherwise a
# per-user folder under Documents is used.
DEFAULT_QUEUE_DIR = os.environ.get("NATRONAI_QUEUE_DIR") or os.path.join(
    os.path.expanduser("~"), "Documents", "NatronAI", "_queue").replace("\\", "/")

LOG_NAME = "natron_ai_watcher.log"

DEFAULTS = {
    # The watcher is autonomous by design: it arms itself when Natron starts.
    # Turning the panel toggle off writes False here and that choice sticks.
    "watcher_enabled": True,
    "queue_dir": DEFAULT_QUEUE_DIR,
    "poll_interval_sec": 1.0,
    "ffmpeg_path": "",
    "keep_png_sequence": False,
    "strip_pictographs": True,
    "recover_stale_after_sec": 21600,
}


def config_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, branding.APP_ID)


def config_path():
    return os.path.join(config_dir(), "watcher.json")


def load():
    settings = dict(DEFAULTS)
    path = config_path()
    try:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8-sig") as fh:
                stored = json.load(fh)
            if isinstance(stored, dict):
                for key in DEFAULTS:
                    if key in stored:
                        settings[key] = stored[key]
    except Exception as exc:
        log.warn("could not read %s (%s); using defaults" % (path, exc))
    settings["poll_interval_sec"] = max(0.25, float(settings["poll_interval_sec"]))
    return settings


def save(settings):
    path = config_path()
    try:
        directory = os.path.dirname(path)
        if not os.path.isdir(directory):
            os.makedirs(directory)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({k: settings.get(k, DEFAULTS[k]) for k in DEFAULTS},
                      fh, indent=2)
        return True
    except Exception as exc:
        log.error("could not write %s: %s" % (path, exc))
        return False
