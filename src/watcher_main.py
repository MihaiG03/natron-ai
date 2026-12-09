"""Headless watcher entry point.

    NatronRenderer.exe -t watcher_main.py

Configuration arrives through the environment (NATRONAI_QUEUE_DIR,
NATRONAI_ONCE, NATRONAI_HOME) because NatronRenderer parses its own command
line and rejects flags it does not know. This script blocks until the watcher
stops, so the interpreter prompt is never reached.
"""

import os
import sys


def _natronai_bootstrap():
    candidates = []
    home = os.environ.get("NATRONAI_HOME")
    if home:
        candidates.append(home)
    try:
        candidates.append(os.path.dirname(os.path.abspath(__file__)))
    except NameError:
        pass
    for entry in (os.environ.get("NATRON_PLUGIN_PATH") or "").split(os.pathsep):
        if entry.strip():
            candidates.append(entry.strip())
    candidates.append(os.getcwd())

    for candidate in candidates:
        try:
            if os.path.isdir(os.path.join(candidate, "natronai")):
                root = os.path.abspath(candidate)
                if root not in sys.path:
                    sys.path.insert(0, root)
                return root
        except Exception:
            continue
    return None


if _natronai_bootstrap() is None:
    sys.stderr.write("Natron AI V2: engine folder not found; set NATRONAI_HOME\n")
    sys.exit(2)

import NatronEngine

from natronai import headless

_code = headless.main(NatronEngine.natron.getInstance(0), sys.argv[1:])
sys.exit(_code)
